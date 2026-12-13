from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status

from ..schemas import (
    CctvCreateRequest,
    CctvProbeRequest,
    CctvProbeResponse,
    CurrentSessionStatusSchema,
    PantauSemarCatalogResponse,
    SourcesListResponse,
    StartSessionRequest,
    UploadVideoResponse,
    VideoSourceItemSchema,
)
from ..services.session_manager import (
    ExternalCatalogError,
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


@router.get("/sources/preview")
def get_source_preview(
    source: str = Query(..., min_length=1, max_length=1024),
    source_type: str = Query(default="auto"),
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> Response:
    try:
        jpeg = manager.get_source_preview_jpeg(source, source_type)
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidSourceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-cache"},
    )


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


@router.post("/sources/cctv/probe", response_model=CctvProbeResponse)
def probe_cctv_source(
    payload: CctvProbeRequest,
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> CctvProbeResponse:
    try:
        return manager.probe_cctv_stream(payload.stream_url)
    except InvalidSourceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/sources/cctv",
    response_model=VideoSourceItemSchema,
    status_code=status.HTTP_201_CREATED,
)
def create_cctv_source(
    payload: CctvCreateRequest,
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> VideoSourceItemSchema:
    try:
        return manager.add_cctv_source(payload)
    except InvalidSourceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.delete("/sources/cctv/{cctv_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_cctv_source(
    cctv_id: int,
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> Response:
    try:
        manager.remove_cctv_source(cctv_id)
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sources/pantausemar", response_model=PantauSemarCatalogResponse)
def list_pantausemar_sources(
    category: str = Query(default="lalin", min_length=1, max_length=32),
    page: int = Query(default=1, ge=1, le=100),
    q: str | None = Query(default=None, max_length=100),
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> PantauSemarCatalogResponse:
    try:
        return manager.list_pantausemar_cameras(category=category, page=page, q=q)
    except ExternalCatalogError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

