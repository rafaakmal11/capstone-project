from fastapi import APIRouter, Depends

from ..schemas import PipelineConfigSchema, PipelineConfigUpdateSchema
from ..services.session_manager import TrafficSessionManager
from .deps import get_session_manager

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("", response_model=PipelineConfigSchema)
def get_config(
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> PipelineConfigSchema:
    return manager.get_config()


@router.put("", response_model=PipelineConfigSchema)
def update_config(
    payload: PipelineConfigUpdateSchema,
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> PipelineConfigSchema:
    return manager.update_config(payload)


@router.post("/reset", response_model=PipelineConfigSchema)
def reset_config(
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> PipelineConfigSchema:
    return manager.reset_config()
