from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import analytics_router, config_router, sessions_router, stream_router
from .api.deps import get_session_manager, get_settings
from .config import AppSettings
from .cv.pipeline_worker import TrafficPipeline
from .cv.types import PipelineConfig
from .db.database import create_db_engine, create_session_factory, init_db
from .db.stats_manager import StatisticsManager
from .schemas import HealthResponse
from .services.session_manager import TrafficSessionManager


def create_app(
    settings: AppSettings | None = None,
    pipeline_factory: Callable[[PipelineConfig], TrafficPipeline] | None = None,
) -> FastAPI:
    app_settings = settings or AppSettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app_settings.ensure_directories()
        engine = create_db_engine(app_settings.database_url)
        init_db(engine)
        session_factory = create_session_factory(engine)
        stats_manager = StatisticsManager(
            session_factory=session_factory,
            flush_interval_sec=app_settings.stats_flush_interval_sec,
        )
        session_manager = TrafficSessionManager(
            settings=app_settings,
            stats_manager=stats_manager,
            pipeline_factory=pipeline_factory,
        )

        app.state.settings = app_settings
        app.state.db_engine = engine
        app.state.stats_manager = stats_manager
        app.state.session_manager = session_manager
        try:
            yield
        finally:
            session_manager.shutdown()
            engine.dispose()

    app = FastAPI(
        title=app_settings.app_name,
        version="0.3.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=HealthResponse, tags=["health"])
    def health_check(
        cfg: AppSettings = Depends(get_settings),
        manager: TrafficSessionManager = Depends(get_session_manager),
    ) -> HealthResponse:
        live = manager.get_live_status()
        return HealthResponse(
            status="ok",
            app_name=cfg.app_name,
            worker_status=live.status,
            active_session_id=live.session_id,
            database="ok",
        )

    app.include_router(sessions_router)
    app.include_router(config_router)
    app.include_router(analytics_router)
    app.include_router(stream_router)
    return app


app = create_app()
