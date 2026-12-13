from .routes_analytics import router as analytics_router
from .routes_config import router as config_router
from .routes_sessions import router as sessions_router
from .routes_stream import router as stream_router

__all__ = [
    "analytics_router",
    "config_router",
    "sessions_router",
    "stream_router",
]
