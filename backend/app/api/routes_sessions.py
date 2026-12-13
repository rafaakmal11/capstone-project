from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from ..schemas import (
    CurrentSessionStatusSchema,
    SourcesListResponse,
    StartSessionRequest,
    UploadVideoResponse,
)
from ..services.session_manager import (
    InvalidSourceError,
    SourceNotFoundError,
    TrafficSessionManager,
)
from .deps import get_session_manager

router = APIRouter(prefix="/api", tags=["sessions"])


@router.get("/sessions/current", response_model=CurrentSessionStatusSchema)
def get_current_session(
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> CurrentSessionStatusSchema:
    return manager.get_live_status()


@router.post("/sessions/start", response_model=CurrentSessionStatusSchema)
def start_session(
    payload: StartSessionRequest,
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> CurrentSessionStatusSchema:
    try:
        return manager.start_session(payload)
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidSourceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/sessions/stop", response_model=CurrentSessionStatusSchema)
def stop_session(
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> CurrentSessionStatusSchema:
    return manager.stop_session()


@router.post("/sessions/reset", response_model=CurrentSessionStatusSchema)
def reset_session(
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> CurrentSessionStatusSchema:
    return manager.reset_session()


@router.get("/sources", response_model=SourcesListResponse)
def list_sources(
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> SourcesListResponse:
    return SourcesListResponse(sources=manager.list_sources())


@router.post(
    "/sources/upload",
    response_model=UploadVideoResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_video_source(
    file: UploadFile = File(...),
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> UploadVideoResponse:
    try:
        return manager.save_uploaded_video(file.filename or "upload.mp4", file.file)
    except InvalidSourceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    finally:
        file.file.close()
