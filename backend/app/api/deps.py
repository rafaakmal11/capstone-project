from fastapi import Request, WebSocket

from ..config import AppSettings
from ..db.stats_manager import StatisticsManager
from ..services.session_manager import TrafficSessionManager


def get_settings(request: Request) -> AppSettings:
    return request.app.state.settings


def get_stats_manager(request: Request) -> StatisticsManager:
    return request.app.state.stats_manager


def get_session_manager(request: Request) -> TrafficSessionManager:
    return request.app.state.session_manager


def get_ws_settings(websocket: WebSocket) -> AppSettings:
    return websocket.app.state.settings


def get_ws_session_manager(websocket: WebSocket) -> TrafficSessionManager:
    return websocket.app.state.session_manager
