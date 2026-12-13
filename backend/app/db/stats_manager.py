from collections import Counter
import csv
from dataclasses import dataclass, field
from datetime import date, datetime, time as dt_time, timezone
import io
import json
import threading
import time
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session, sessionmaker

from ..cv.types import FrameAnalysisResult, LineCrossingEvent
from .models import CctvSource, CrossingEvent, MonitoringSession, TrafficSnapshot

ALL_CONDITIONS: tuple[str, ...] = (
    "Low / Smooth",
    "Medium / Moderate",
    "High / Congested",
)


def utc_now_naive() -> datetime:
    """Return current UTC timestamp without tzinfo to match SQLite storage consistently."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def format_utc_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.isoformat(timespec="seconds") + "Z"


def _date_bounds(
    start_date: date | None,
    end_date: date | None,
) -> tuple[datetime | None, datetime | None]:
    start_dt = datetime.combine(start_date, dt_time.min) if start_date else None
    end_dt = datetime.combine(end_date, dt_time.max) if end_date else None
    return start_dt, end_dt


@dataclass
class _SessionAccumulator:
    session_id: int
    last_flush_monotonic: float = field(default_factory=time.monotonic)
    last_flushed_frame_index: int | None = None
    last_flushed_total: int = 0
    last_flushed_incoming: int = 0
    last_flushed_outgoing: int = 0

    frame_count: int = 0
    sum_detected: int = 0
    sum_vehicles_in_roi: int = 0
    sum_occupancy: float = 0.0
    sum_raw_density: float = 0.0
    sum_smoothed_density: float = 0.0
    sum_rolling_density: float = 0.0
    sum_inference_fps: float = 0.0
    latest_result: FrameAnalysisResult | None = None
    pending_crossings: list[LineCrossingEvent] = field(default_factory=list)
    persisted_crossing_keys: set[tuple[str, int, str]] = field(default_factory=set)

    def clear_window(self) -> None:
        self.frame_count = 0
        self.sum_detected = 0
        self.sum_vehicles_in_roi = 0
        self.sum_occupancy = 0.0
        self.sum_raw_density = 0.0
        self.sum_smoothed_density = 0.0
        self.sum_rolling_density = 0.0
        self.sum_inference_fps = 0.0
        self.pending_crossings.clear()


class StatisticsManager:
    """Aggregates frame-level CV results into periodic SQLite snapshots and serves historical queries."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        flush_interval_sec: float = 5.0,
    ) -> None:
        self._session_factory = session_factory
        self._flush_interval_sec = max(0.1, float(flush_interval_sec))
        self._lock = threading.Lock()
        self._accumulators: dict[int, _SessionAccumulator] = {}

    @property
    def flush_interval_sec(self) -> float:
        return self._flush_interval_sec

    def create_session(
        self,
        name: str,
        source_type: str,
        source_label: str,
        source_path: str,
        model_name: str,
        config_dict: dict[str, Any],
    ) -> MonitoringSession:
        now = utc_now_naive()
        record = MonitoringSession(
            name=name,
            source_type=source_type,
            source_label=source_label,
            source_path=source_path,
            model_name=model_name,
            status="running",
            started_at=now,
            config_json=json.dumps(config_dict),
        )
        with self._session_factory() as db:
            db.add(record)
            db.commit()
            db.refresh(record)

        with self._lock:
            self._accumulators[record.id] = _SessionAccumulator(session_id=record.id)
        return record

    def record_frame(self, session_id: int, result: FrameAnalysisResult) -> bool:
        with self._lock:
            acc = self._accumulators.get(session_id)
            if acc is None:
                acc = _SessionAccumulator(session_id=session_id)
                self._accumulators[session_id] = acc

            acc.frame_count += 1
            acc.sum_detected += result.current_detected_count
            acc.sum_vehicles_in_roi += result.traffic.vehicles_in_roi
            acc.sum_occupancy += result.traffic.roi_occupancy_ratio
            acc.sum_raw_density += result.traffic.raw_density_score
            acc.sum_smoothed_density += result.traffic.smoothed_density_score
            acc.sum_rolling_density += result.traffic.rolling_density_score
            acc.sum_inference_fps += result.inference_fps
            acc.latest_result = result
            if result.new_crossings:
                acc.pending_crossings.extend(result.new_crossings)

            elapsed = time.monotonic() - acc.last_flush_monotonic
            if elapsed >= self._flush_interval_sec:
                return self._flush_locked(acc)
            return False

    def flush(self, session_id: int) -> bool:
        with self._lock:
            acc = self._accumulators.get(session_id)
            if acc is None:
                return False
            return self._flush_locked(acc)

    def _flush_locked(self, acc: _SessionAccumulator) -> bool:
        if acc.frame_count == 0 or acc.latest_result is None:
            return False

        latest = acc.latest_result
        if acc.last_flushed_frame_index == latest.frame_index:
            acc.clear_window()
            return False

        n = float(acc.frame_count)
        now = utc_now_naive()

        interval_total = max(0, latest.counts.total_counted - acc.last_flushed_total)
        interval_in = max(0, latest.counts.incoming_count - acc.last_flushed_incoming)
        interval_out = max(0, latest.counts.outgoing_count - acc.last_flushed_outgoing)

        avg_detected = int(round(acc.sum_detected / n))
        avg_roi_vehicles = int(round(acc.sum_vehicles_in_roi / n))
        avg_occ = round(acc.sum_occupancy / n, 4)
        avg_raw = round(acc.sum_raw_density / n, 2)
        avg_smoothed = round(acc.sum_smoothed_density / n, 2)
        avg_rolling = round(acc.sum_rolling_density / n, 2)
        avg_fps = round(acc.sum_inference_fps / n, 2)

        snapshot = TrafficSnapshot(
            session_id=acc.session_id,
            recorded_at=now,
            video_timestamp_sec=round(latest.timestamp_sec, 4),
            frame_index=latest.frame_index,
            current_detected_count=avg_detected,
            vehicles_in_roi=avg_roi_vehicles,
            roi_occupancy_ratio=avg_occ,
            raw_density_score=avg_raw,
            smoothed_density_score=avg_smoothed,
            rolling_density_score=avg_rolling,
            traffic_condition=latest.traffic.traffic_condition,
            inference_fps=avg_fps,
            total_counted=latest.counts.total_counted,
            incoming_count=latest.counts.incoming_count,
            outgoing_count=latest.counts.outgoing_count,
            car_count=latest.counts.by_category["car"],
            motorcycle_count=latest.counts.by_category["motorcycle"],
            bus_count=latest.counts.by_category["bus"],
            truck_count=latest.counts.by_category["truck"],
            incoming_car_count=latest.counts.incoming_by_category["car"],
            incoming_motorcycle_count=latest.counts.incoming_by_category["motorcycle"],
            incoming_bus_count=latest.counts.incoming_by_category["bus"],
            incoming_truck_count=latest.counts.incoming_by_category["truck"],
            outgoing_car_count=latest.counts.outgoing_by_category["car"],
            outgoing_motorcycle_count=latest.counts.outgoing_by_category["motorcycle"],
            outgoing_bus_count=latest.counts.outgoing_by_category["bus"],
            outgoing_truck_count=latest.counts.outgoing_by_category["truck"],
            interval_total_counted=interval_total,
            interval_incoming_count=interval_in,
            interval_outgoing_count=interval_out,
        )

        new_crossing_rows: list[CrossingEvent] = []
        for evt in acc.pending_crossings:
            key = (evt.line_id, evt.track_id, evt.direction)
            if key in acc.persisted_crossing_keys:
                continue
            acc.persisted_crossing_keys.add(key)
            new_crossing_rows.append(
                CrossingEvent(
                    session_id=acc.session_id,
                    recorded_at=now,
                    line_id=evt.line_id,
                    track_id=evt.track_id,
                    category=evt.category,
                    direction=evt.direction,
                    frame_index=evt.frame_index,
                    video_timestamp_sec=round(evt.timestamp_sec, 4),
                )
            )

        with self._session_factory() as db:
            db.add(snapshot)
            if new_crossing_rows:
                db.add_all(new_crossing_rows)

            session_row = db.get(MonitoringSession, acc.session_id)
            if session_row is not None:
                session_row.model_name = latest.model_name
                session_row.total_counted = latest.counts.total_counted
                session_row.incoming_count = latest.counts.incoming_count
                session_row.outgoing_count = latest.counts.outgoing_count
                session_row.car_count = latest.counts.by_category["car"]
                session_row.motorcycle_count = latest.counts.by_category["motorcycle"]
                session_row.bus_count = latest.counts.by_category["bus"]
                session_row.truck_count = latest.counts.by_category["truck"]
                if avg_rolling > session_row.peak_density_score:
                    session_row.peak_density_score = avg_rolling
                session_row.dominant_condition = latest.traffic.traffic_condition

            db.commit()

        acc.last_flushed_frame_index = latest.frame_index
        acc.last_flushed_total = latest.counts.total_counted
        acc.last_flushed_incoming = latest.counts.incoming_count
        acc.last_flushed_outgoing = latest.counts.outgoing_count
        acc.last_flush_monotonic = time.monotonic()
        acc.clear_window()
        return True

    def close_session(
        self,
        session_id: int,
        status: str,
        error_message: str | None = None,
    ) -> MonitoringSession | None:
        with self._lock:
            acc = self._accumulators.get(session_id)
            if acc is not None:
                self._flush_locked(acc)
            self._accumulators.pop(session_id, None)

        with self._session_factory() as db:
            session_row = db.get(MonitoringSession, session_id)
            if session_row is None:
                return None

            snaps = list(
                db.scalars(
                    select(TrafficSnapshot)
                    .where(TrafficSnapshot.session_id == session_id)
                    .order_by(TrafficSnapshot.recorded_at, TrafficSnapshot.id)
                )
            )
            if snaps:
                densities = [s.rolling_density_score for s in snaps]
                session_row.avg_density_score = round(sum(densities) / len(densities), 2)
                session_row.peak_density_score = round(max(densities), 2)
                cond_counts = Counter(s.traffic_condition for s in snaps)
                session_row.dominant_condition = cond_counts.most_common(1)[0][0]
                last_snap = snaps[-1]
                session_row.total_counted = last_snap.total_counted
                session_row.incoming_count = last_snap.incoming_count
                session_row.outgoing_count = last_snap.outgoing_count
                session_row.car_count = last_snap.car_count
                session_row.motorcycle_count = last_snap.motorcycle_count
                session_row.bus_count = last_snap.bus_count
                session_row.truck_count = last_snap.truck_count

            session_row.status = status
            if error_message is not None:
                session_row.error_message = error_message
            session_row.ended_at = utc_now_naive()
            db.commit()
            db.refresh(session_row)
            return session_row

    def list_sessions(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MonitoringSession]:
        start_dt, end_dt = _date_bounds(start_date, end_date)
        stmt = select(MonitoringSession)
        if start_dt is not None:
            stmt = stmt.where(MonitoringSession.started_at >= start_dt)
        if end_dt is not None:
            stmt = stmt.where(MonitoringSession.started_at <= end_dt)
        stmt = stmt.order_by(desc(MonitoringSession.started_at), desc(MonitoringSession.id))
        stmt = stmt.offset(offset).limit(limit)

        with self._session_factory() as db:
            return list(db.scalars(stmt))

    def get_session(self, session_id: int) -> MonitoringSession | None:
        with self._session_factory() as db:
            return db.get(MonitoringSession, session_id)

    def delete_session(self, session_id: int) -> bool:
        with self._lock:
            self._accumulators.pop(session_id, None)
        with self._session_factory() as db:
            row = db.get(MonitoringSession, session_id)
            if row is None:
                return False
            db.delete(row)
            db.commit()
            return True

    def query_snapshots(
        self,
        session_id: int | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int = 2000,
    ) -> list[TrafficSnapshot]:
        start_dt, end_dt = _date_bounds(start_date, end_date)
        stmt = select(TrafficSnapshot)
        if session_id is not None:
            stmt = stmt.where(TrafficSnapshot.session_id == session_id)
        if start_dt is not None:
            stmt = stmt.where(TrafficSnapshot.recorded_at >= start_dt)
        if end_dt is not None:
            stmt = stmt.where(TrafficSnapshot.recorded_at <= end_dt)
        stmt = stmt.order_by(TrafficSnapshot.recorded_at, TrafficSnapshot.id).limit(limit)

        with self._session_factory() as db:
            return list(db.scalars(stmt))

    def get_analytics_summary(
        self,
        session_id: int | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> dict[str, Any]:
        snaps = self.query_snapshots(
            session_id=session_id,
            start_date=start_date,
            end_date=end_date,
            limit=5000,
        )

        # Group snapshots by session and read each session's latest snapshot so cumulative
        # counters are never double-counted across multiple periodic snapshots.
        latest_by_session: dict[int, TrafficSnapshot] = {}
        for snap in snaps:
            latest_by_session[snap.session_id] = snap

        total_counted = sum(s.total_counted for s in latest_by_session.values())
        incoming_count = sum(s.incoming_count for s in latest_by_session.values())
        outgoing_count = sum(s.outgoing_count for s in latest_by_session.values())
        by_category = {
            "car": sum(s.car_count for s in latest_by_session.values()),
            "motorcycle": sum(s.motorcycle_count for s in latest_by_session.values()),
            "bus": sum(s.bus_count for s in latest_by_session.values()),
            "truck": sum(s.truck_count for s in latest_by_session.values()),
        }

        total_snapshots = len(snaps)
        if total_snapshots > 0:
            avg_density = round(sum(s.rolling_density_score for s in snaps) / total_snapshots, 2)
            peak_density = round(max(s.rolling_density_score for s in snaps), 2)
            avg_occupancy = round(sum(s.roi_occupancy_ratio for s in snaps) / total_snapshots, 4)
        else:
            avg_density = 0.0
            peak_density = 0.0
            avg_occupancy = 0.0

        cond_counter = Counter(s.traffic_condition for s in snaps)
        condition_distribution = [
            {
                "condition": cond,
                "count": cond_counter.get(cond, 0),
                "percentage": round((cond_counter.get(cond, 0) / total_snapshots) * 100.0, 2)
                if total_snapshots > 0
                else 0.0,
            }
            for cond in ALL_CONDITIONS
        ]

        timeline = [
            {
                "id": s.id,
                "session_id": s.session_id,
                "recorded_at": format_utc_iso(s.recorded_at),
                "video_timestamp_sec": s.video_timestamp_sec,
                "frame_index": s.frame_index,
                "current_detected_count": s.current_detected_count,
                "vehicles_in_roi": s.vehicles_in_roi,
                "roi_occupancy_ratio": s.roi_occupancy_ratio,
                "raw_density_score": s.raw_density_score,
                "smoothed_density_score": s.smoothed_density_score,
                "rolling_density_score": s.rolling_density_score,
                "traffic_condition": s.traffic_condition,
                "inference_fps": s.inference_fps,
                "total_counted": s.total_counted,
                "incoming_count": s.incoming_count,
                "outgoing_count": s.outgoing_count,
                "interval_total_counted": s.interval_total_counted,
                "interval_incoming_count": s.interval_incoming_count,
                "interval_outgoing_count": s.interval_outgoing_count,
                "car_count": s.car_count,
                "motorcycle_count": s.motorcycle_count,
                "bus_count": s.bus_count,
                "truck_count": s.truck_count,
            }
            for s in snaps
        ]

        return {
            "total_sessions": len(latest_by_session),
            "total_snapshots": total_snapshots,
            "total_counted": total_counted,
            "incoming_count": incoming_count,
            "outgoing_count": outgoing_count,
            "by_category": by_category,
            "avg_density_score": avg_density,
            "peak_density_score": peak_density,
            "avg_occupancy_ratio": avg_occupancy,
            "condition_distribution": condition_distribution,
            "timeline": timeline,
        }

    def export_csv(
        self,
        session_id: int | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> str:
        start_dt, end_dt = _date_bounds(start_date, end_date)
        stmt = select(TrafficSnapshot, MonitoringSession.name).join(
            MonitoringSession, TrafficSnapshot.session_id == MonitoringSession.id
        )
        if session_id is not None:
            stmt = stmt.where(TrafficSnapshot.session_id == session_id)
        if start_dt is not None:
            stmt = stmt.where(TrafficSnapshot.recorded_at >= start_dt)
        if end_dt is not None:
            stmt = stmt.where(TrafficSnapshot.recorded_at <= end_dt)
        stmt = stmt.order_by(TrafficSnapshot.recorded_at, TrafficSnapshot.id)

        fieldnames = [
            "snapshot_id",
            "session_id",
            "session_name",
            "recorded_at",
            "video_timestamp_sec",
            "frame_index",
            "current_detected_count",
            "vehicles_in_roi",
            "roi_occupancy_ratio",
            "raw_density_score",
            "smoothed_density_score",
            "rolling_density_score",
            "traffic_condition",
            "inference_fps",
            "total_counted",
            "incoming_count",
            "outgoing_count",
            "interval_total_counted",
            "interval_incoming_count",
            "interval_outgoing_count",
            "car_count",
            "motorcycle_count",
            "bus_count",
            "truck_count",
        ]

        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()

        with self._session_factory() as db:
            rows = db.execute(stmt).all()
            for snap, session_name in rows:
                writer.writerow(
                    {
                        "snapshot_id": snap.id,
                        "session_id": snap.session_id,
                        "session_name": session_name,
                        "recorded_at": format_utc_iso(snap.recorded_at),
                        "video_timestamp_sec": snap.video_timestamp_sec,
                        "frame_index": snap.frame_index,
                        "current_detected_count": snap.current_detected_count,
                        "vehicles_in_roi": snap.vehicles_in_roi,
                        "roi_occupancy_ratio": snap.roi_occupancy_ratio,
                        "raw_density_score": snap.raw_density_score,
                        "smoothed_density_score": snap.smoothed_density_score,
                        "rolling_density_score": snap.rolling_density_score,
                        "traffic_condition": snap.traffic_condition,
                        "inference_fps": snap.inference_fps,
                        "total_counted": snap.total_counted,
                        "incoming_count": snap.incoming_count,
                        "outgoing_count": snap.outgoing_count,
                        "interval_total_counted": snap.interval_total_counted,
                        "interval_incoming_count": snap.interval_incoming_count,
                        "interval_outgoing_count": snap.interval_outgoing_count,
                        "car_count": snap.car_count,
                        "motorcycle_count": snap.motorcycle_count,
                        "bus_count": snap.bus_count,
                        "truck_count": snap.truck_count,
                    }
                )

        return buf.getvalue()

    def list_cctv_sources(self) -> list[CctvSource]:
        stmt = select(CctvSource).order_by(desc(CctvSource.created_at), desc(CctvSource.id))
        with self._session_factory() as db:
            return list(db.scalars(stmt).all())

    def get_cctv_source(self, cctv_id: int) -> CctvSource | None:
        with self._session_factory() as db:
            return db.get(CctvSource, cctv_id)

    def create_cctv_source(self, name: str, stream_url: str) -> CctvSource:
        record = CctvSource(
            name=name.strip(),
            stream_url=stream_url.strip(),
            created_at=utc_now_naive(),
        )
        with self._session_factory() as db:
            db.add(record)
            db.commit()
            db.refresh(record)
        return record

    def delete_cctv_source(self, cctv_id: int) -> bool:
        with self._session_factory() as db:
            row = db.get(CctvSource, cctv_id)
            if row is None:
                return False
            db.delete(row)
            db.commit()
            return True

