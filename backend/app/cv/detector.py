import os
from pathlib import Path

os.environ["YOLO_AUTOINSTALL"] = "False"
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
_DEFAULT_CFG_DIR = Path(__file__).resolve().parents[2] / ".ultralytics_cfg"
os.environ.setdefault("YOLO_CONFIG_DIR", str(_DEFAULT_CFG_DIR))

import numpy as np
import onnxruntime as ort
import torch
from ultralytics import YOLO
from ultralytics.utils.downloads import attempt_download_asset

from .types import (
    COCO_CLASS_TO_CATEGORY,
    COCO_VEHICLE_CLASS_IDS,
    Detection,
    DetectionConfig,
)

DEFAULT_MODELS_DIR = Path(__file__).resolve().parents[2] / "models"


class DetectionEngine:
    def __init__(
        self,
        config: DetectionConfig | None = None,
        models_dir: Path | None = None,
        auto_download: bool = True,
    ) -> None:
        self._config = config or DetectionConfig()
        self._models_dir = (models_dir or DEFAULT_MODELS_DIR).resolve()
        self._models_dir.mkdir(parents=True, exist_ok=True)
        self._auto_download = auto_download
        self._model: YOLO | None = None
        self._active_provider = "uninitialized"
        self._device = "cpu"
        self._loaded_key: tuple[str, bool, bool, int] | None = None
        self._ensure_model_loaded()

    @property
    def config(self) -> DetectionConfig:
        return self._config

    @property
    def active_provider(self) -> str:
        return self._active_provider

    def update_config(self, new_config: DetectionConfig) -> None:
        reload_needed = self._loaded_key != (
            new_config.model_name,
            new_config.prefer_directml,
            new_config.prefer_mps,
            new_config.imgsz,
        )
        self._config = new_config
        if reload_needed:
            self._ensure_model_loaded()

    def _resolve_weights(self) -> tuple[Path, str, str]:
        pt_path = self._models_dir / f"{self._config.model_name}.pt"
        onnx_path = self._models_dir / f"{self._config.model_name}.onnx"

        if (
            not pt_path.exists()
            and self._auto_download
            and not (onnx_path.exists() and self._config.imgsz == 640 and not torch.cuda.is_available())
        ):
            attempt_download_asset(str(pt_path))

        if torch.cuda.is_available() and pt_path.exists():
            return pt_path, "CUDA", "cuda:0"

        if (
            self._config.prefer_mps
            and hasattr(torch.backends, "mps")
            and torch.backends.mps.is_available()
            and pt_path.exists()
        ):
            return pt_path, "AppleMPS", "mps"

        available_ort = ort.get_available_providers()
        if self._config.prefer_directml and "DmlExecutionProvider" in available_ort:
            # ONNX exports in this repo use fixed static spatial dimensions; export per imgsz if missing.
            sized_onnx = (
                onnx_path
                if self._config.imgsz == 640
                else self._models_dir / f"{self._config.model_name}_{self._config.imgsz}.onnx"
            )
            if not sized_onnx.exists() and pt_path.exists():
                exported = Path(YOLO(str(pt_path)).export(format="onnx", imgsz=self._config.imgsz))
                if exported.resolve() != sized_onnx.resolve():
                    exported.replace(sized_onnx)
            if sized_onnx.exists():
                return sized_onnx, "DmlExecutionProvider", "cpu"

        if pt_path.exists():
            return pt_path, "PyTorchCPU", "cpu"
        if onnx_path.exists() and self._config.imgsz == 640:
            return onnx_path, "CPUExecutionProvider", "cpu"
        raise FileNotFoundError(
            f"Model weights not found in {self._models_dir} for preset '{self._config.model_name}'"
        )

    def _ensure_model_loaded(self) -> None:
        weights_path, provider, device = self._resolve_weights()
        self._model = YOLO(str(weights_path), task="detect")
        self._active_provider = provider
        self._device = device
        self._loaded_key = (
            self._config.model_name,
            self._config.prefer_directml,
            self._config.prefer_mps,
            self._config.imgsz,
        )

    def _run_yolo(self, frame: np.ndarray, query_conf: float) -> list[Detection]:
        if self._model is None:
            self._ensure_model_loaded()
        assert self._model is not None

        orig_session = ort.InferenceSession
        if self._active_provider == "DmlExecutionProvider":
            # Attach DirectML explicitly when Ultralytics lazily instantiates its ONNX Runtime session.
            ort.InferenceSession = lambda *a, **kw: orig_session(
                *a, **{**kw, "providers": ["DmlExecutionProvider", "CPUExecutionProvider"]}
            )
        try:
            predict_kwargs: dict[str, object] = {
                "imgsz": self._config.imgsz,
                "conf": query_conf,
                "classes": COCO_VEHICLE_CLASS_IDS,
                "verbose": False,
            }
            if self._active_provider in ("CUDA", "AppleMPS", "PyTorchCPU"):
                predict_kwargs["device"] = self._device

            try:
                res = self._model.predict(frame, **predict_kwargs)[0]
            except RuntimeError:
                if self._device != "mps":
                    raise
                # Fall back to CPU once if an MPS operator fails on this host/input.
                self._device = "cpu"
                self._active_provider = "PyTorchCPU"
                predict_kwargs["device"] = "cpu"
                res = self._model.predict(frame, **predict_kwargs)[0]
        finally:
            ort.InferenceSession = orig_session

        boxes = res.boxes
        if len(boxes) == 0:
            return []

        xyxy_arr = boxes.xyxy.cpu().numpy()
        conf_arr = boxes.conf.cpu().numpy()
        cls_arr = boxes.cls.cpu().numpy().astype(int)

        detections: list[Detection] = []
        for idx in range(len(xyxy_arr)):
            cid = int(cls_arr[idx])
            category = COCO_CLASS_TO_CATEGORY.get(cid)
            if category is None:
                continue
            x1, y1, x2, y2 = (float(v) for v in xyxy_arr[idx])
            if x2 <= x1 or y2 <= y1:
                continue
            detections.append(
                Detection(
                    bbox_xyxy=(x1, y1, x2, y2),
                    confidence=float(conf_arr[idx]),
                    class_id=cid,
                    category=category,
                )
            )
        return detections

    def detect(self, frame: np.ndarray, conf_threshold: float | None = None) -> list[Detection]:
        thresh = self._config.conf_threshold if conf_threshold is None else conf_threshold
        return self._run_yolo(frame, query_conf=thresh)

    def detect_for_tracker(
        self,
        frame: np.ndarray,
        high_conf_threshold: float | None = None,
        low_conf_floor: float = 0.12,
    ) -> list[Detection]:
        high = self._config.conf_threshold if high_conf_threshold is None else high_conf_threshold
        query_conf = min(high, low_conf_floor)
        return self._run_yolo(frame, query_conf=query_conf)
