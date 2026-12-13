from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sqlite3
import threading
import time

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest

from app.cv.video_input import (
    VideoSourceError,
    redact_stream_url,
    summarize_stream_label,
    validate_and_redact_stream_url,
)
from app.services.pantausemar import parse_pantausemar_html
from test_api_routes import _install_synthetic_detector, _make_test_app

PANTAU_HTML = """
<div>Menampilkan 2 stream aktif</div>
<article class="stream-card">
  <h3 class="stream-title">BANGKONG</h3>
  <span class="stream-chip">Aktif</span>
  <video data-src="https://livepantau.semarangkota.go.id/aaaa-1111/index.m3u8"></video>
</article>
<article class="stream-card">
  <h3 class="stream-title">KALIBANTENG &amp; SIMPANG</h3>
  <span class="stream-chip">Aktif</span>
  <video data-src="https://livepantau.semarangkota.go.id/bbbb-2222/index.m3u8"></video>
</article>
<article class="stream-card"><h3 class="stream-title">NO STREAM</h3></article>
<a href="?uuid=x&page=2">2</a>
<a href="http://h/dashboard?uuid=x&amp;page=14">14</a>
"""


def test_redact_never_leaks_password() -> None:
    raw = "rtsp://admin:s3cret@192.168.1.64:554/Streaming/Channels/101"
    masked = redact_stream_url(raw)
    assert "s3cret" not in masked
    assert masked == "rtsp://admin:***@192.168.1.64:554/Streaming/Channels/101"
    label = summarize_stream_label(raw)
    assert "s3cret" not in label and "admin" not in label


@pytest.mark.parametrize(
    "bad",
    ["", "ftp://host/video", "rtsp://", "rtsp://host:99999/x", "rtsp://host/a b", "file:///etc/passwd"],
)
def test_invalid_stream_urls_are_rejected(bad: str) -> None:
    with pytest.raises(VideoSourceError):
        validate_and_redact_stream_url(bad)


def test_parse_pantausemar_html_extracts_cameras() -> None:
    res = parse_pantausemar_html(PANTAU_HTML, category_key="lalin", page=1)
    assert [c.title for c in res.cameras] == ["BANGKONG", "KALIBANTENG & SIMPANG"]
    assert res.cameras[0].stream_url == "https://livepantau.semarangkota.go.id/aaaa-1111/index.m3u8"
    assert res.cameras[0].id == "aaaa-1111"
    assert res.total_streams == 2
    assert res.total_pages == 14


class _MjpegHandler(BaseHTTPRequestHandler):
    def log_message(self, *args, **kwargs) -> None:
        return

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        try:
            for idx in range(400):
                frame = np.zeros((360, 640, 3), dtype=np.uint8)
                y_top = 40 + (idx % 16) * 16
                cv2.rectangle(frame, (260, y_top), (340, y_top + 60), (220, 220, 220), -1)
                ok, buf = cv2.imencode(".jpg", frame)
                assert ok
                body = buf.tobytes()
                self.wfile.write(
                    b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                    + str(len(body)).encode()
                    + b"\r\n\r\n"
                    + body
                    + b"\r\n"
                )
                self.wfile.flush()
                time.sleep(0.04)
        except (BrokenPipeError, ConnectionResetError):
            return


@pytest.fixture()
def http_clip_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MjpegHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/video"
    finally:
        server.shutdown()
        server.server_close()


def test_cctv_crud_probe_and_session_over_http(monkeypatch, tmp_path: Path, http_clip_server: str) -> None:
    _install_synthetic_detector(monkeypatch)
    app, settings = _make_test_app(tmp_path)
    secret_url = http_clip_server.replace("http://", "http://viewer:topsecret@")

    with TestClient(app) as client:
        probe = client.post("/api/sources/cctv/probe", json={"stream_url": secret_url})
        assert probe.status_code == 200, probe.text
        body = probe.json()
        assert body["reachable"] is True
        assert body["metadata"]["width"] == 640 and body["metadata"]["is_network_stream"] is True
        assert "topsecret" not in probe.text

        created = client.post("/api/sources/cctv", json={"name": "Test Cam", "stream_url": secret_url})
        assert created.status_code == 201, created.text
        item = created.json()
        assert item["source_type"] == "cctv" and item["source"].startswith("cctv:")
        assert "topsecret" not in created.text

        listed = client.get("/api/sources")
        assert "topsecret" not in listed.text
        assert any(s["id"] == item["id"] and s["label"] == "Test Cam" for s in listed.json()["sources"])

        started = client.post(
            "/api/sessions/start",
            json={"source": item["source"], "source_type": "cctv", "name": "Test Cam", "loop_file": False},
        )
        assert started.status_code == 200, started.text
        assert started.json()["source_type"] == "cctv"
        assert started.json()["source_label"] == "Test Cam"

        deadline = time.time() + 10
        seq = 0
        while time.time() < deadline and seq == 0:
            seq = client.get("/api/sessions/current").json()["frame_seq"]
            time.sleep(0.1)
        assert seq > 0
        client.post("/api/sessions/stop")

        deleted = client.delete(f"/api/sources/cctv/{item['id'].split(':')[1]}")
        assert deleted.status_code == 204
        assert client.delete(f"/api/sources/cctv/{item['id'].split(':')[1]}").status_code == 404

    with sqlite3.connect(settings.database_url.replace("sqlite:///", "")) as conn:
        rows = conn.execute("SELECT source_path, source_label FROM monitoring_sessions").fetchall()
    assert rows
    for path, label in rows:
        assert "topsecret" not in path and "topsecret" not in label


def test_cctv_rejects_bad_inputs(monkeypatch, tmp_path: Path) -> None:
    _install_synthetic_detector(monkeypatch)
    app, _ = _make_test_app(tmp_path)
    with TestClient(app) as client:
        r = client.post("/api/sources/cctv/probe", json={"stream_url": "ftp://x/y"})
        assert r.status_code == 400

        r = client.post(
            "/api/sources/cctv/probe",
            json={"stream_url": "https://pantausemar.semarangkota.go.id/dashboard"},
        )
        assert r.status_code == 400 and "PANTAUSEMAR" in r.json()["detail"]

        r = client.post(
            "/api/sources/cctv",
            json={"name": "Dead", "stream_url": "http://127.0.0.1:9/none.mp4", "verify_connection": True},
        )
        assert r.status_code == 400

        r = client.post("/api/sessions/start", json={"source": "cctv:999", "source_type": "cctv"})
        assert r.status_code == 404


def test_pantausemar_endpoint_uses_catalog_service(monkeypatch, tmp_path: Path) -> None:
    _install_synthetic_detector(monkeypatch)
    from app.services import pantausemar as pm

    monkeypatch.setattr(
        pm.PantauSemarCatalogService,
        "_fetch_page",
        lambda self, category_key, page: parse_pantausemar_html(PANTAU_HTML, category_key, page),
    )
    app, _ = _make_test_app(tmp_path)
    with TestClient(app) as client:
        r = client.get("/api/sources/pantausemar", params={"category": "lalin", "page": 1})
        assert r.status_code == 200
        body = r.json()
        assert len(body["cameras"]) == 2 and len(body["categories"]) >= 3

        r = client.get("/api/sources/pantausemar", params={"q": "kalibanteng"})
        assert [c["title"] for c in r.json()["cameras"]] == ["KALIBANTENG & SIMPANG"]
