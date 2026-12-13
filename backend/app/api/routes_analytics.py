from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..db.stats_manager import StatisticsManager
from ..schemas import (
    AnalyticsSummarySchema,
    SessionSummarySchema,
    SnapshotRecordSchema,
)
from ..services.session_manager import TrafficSessionManager
from .deps import get_session_manager, get_stats_manager

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _validate_date_range(start_date: date | None, end_date: date | None) -> None:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date must be earlier than or equal to end_date",
        )


@router.get("/sessions", response_model=list[SessionSummarySchema])
def list_sessions(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    stats: StatisticsManager = Depends(get_stats_manager),
) -> list[SessionSummarySchema]:
    _validate_date_range(start_date, end_date)
    rows = stats.list_sessions(
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )
    return [SessionSummarySchema.from_orm_row(r) for r in rows]


@router.get("/sessions/{session_id}", response_model=SessionSummarySchema)
def get_session(
    session_id: int,
    stats: StatisticsManager = Depends(get_stats_manager),
) -> SessionSummarySchema:
    row = stats.get_session(session_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Monitoring session {session_id} not found",
        )
    return SessionSummarySchema.from_orm_row(row)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: int,
    stats: StatisticsManager = Depends(get_stats_manager),
    manager: TrafficSessionManager = Depends(get_session_manager),
) -> Response:
    if manager.active_session_id == session_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete the currently active monitoring session; stop it first.",
        )
    deleted = stats.delete_session(session_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Monitoring session {session_id} not found",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/summary", response_model=AnalyticsSummarySchema)
def get_analytics_summary(
    session_id: int | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    stats: StatisticsManager = Depends(get_stats_manager),
) -> AnalyticsSummarySchema:
    _validate_date_range(start_date, end_date)
    data = stats.get_analytics_summary(
        session_id=session_id,
        start_date=start_date,
        end_date=end_date,
    )
    return AnalyticsSummarySchema(**data)


@router.get("/snapshots", response_model=list[SnapshotRecordSchema])
def list_snapshots(
    session_id: int | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    stats: StatisticsManager = Depends(get_stats_manager),
) -> list[SnapshotRecordSchema]:
    _validate_date_range(start_date, end_date)
    rows = stats.query_snapshots(
        session_id=session_id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )
    return [SnapshotRecordSchema.from_orm_row(r) for r in rows]


@router.get("/export/csv")
def export_analytics_csv(
    session_id: int | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    stats: StatisticsManager = Depends(get_stats_manager),
) -> Response:
    _validate_date_range(start_date, end_date)
    csv_body = stats.export_csv(
        session_id=session_id,
        start_date=start_date,
        end_date=end_date,
    )
    filename = f"traffic_analytics_session_{session_id}.csv" if session_id is not None else "traffic_analytics.csv"
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
