import asyncio
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse

from ..config import AppSettings
from ..services.session_manager import TrafficSessionManager
from .deps import get_session_manager, get_settings, get_ws_session_manager, get_ws_settings

router = APIRouter(tags=["stream"])


@router.get("/api/stream/frame")
def get_latest_frame(
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> Response:
    jpeg, frame_seq, _ = manager.get_latest_frame()
    if jpeg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No annotated video frame is available yet.",
        )
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "X-Frame-Seq": str(frame_seq),
        },
    )


@router.get("/api/stream/video")
async def stream_mjpeg_video(
    request: Request,
    fps: float | None = Query(default=None, ge=1.0, le=60.0),
    max_frames: int | None = Query(default=None, ge=1, le=1000),
    settings: AppSettings = Depends(get_settings),
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> StreamingResponse:
    interval = 1.0 / (fps or settings.stream_fps)

    async def _frame_generator() -> AsyncGenerator[bytes, None]:
        sent = 0
        last_seq = -1
        idle_ticks = 0

        while not await request.is_disconnected():
            if max_frames is not None and sent >= max_frames:
                break

            jpeg, frame_seq, worker_status = manager.get_latest_frame()
            if jpeg is not None and (frame_seq != last_seq or sent == 0):
                header = (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii")
                )
                yield header + jpeg + b"\r\n"
                last_seq = frame_seq
                sent += 1
                idle_ticks = 0
            else:
                idle_ticks += 1
                if max_frames is not None and worker_status in ("completed", "stopped", "error", "idle"):
                    if sent > 0 or idle_ticks >= 20:
                        break

            await asyncio.sleep(interval)

    return StreamingResponse(
        _frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
            "Connection": "keep-alive",
        },
    )


@router.websocket("/ws/live")
async def live_telemetry_ws(
    websocket: WebSocket,
    settings: AppSettings = Depends(get_ws_settings),
    manager: TrafficSessionManager = Depends(get_ws_session_manager),
) -> None:
    await websocket.accept()
    interval = 1.0 / settings.ws_broadcast_hz
    try:
        # Push current snapshot immediately on connect so dashboard hydrates without waiting.
        await websocket.send_json(manager.get_live_status().model_dump(mode="json"))

        while True:
            try:
                client_msg = await asyncio.wait_for(websocket.receive_text(), timeout=interval)
                if client_msg.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
            except asyncio.TimeoutError:
                await websocket.send_json(manager.get_live_status().model_dump(mode="json"))
    except WebSocketDisconnect:
        return
