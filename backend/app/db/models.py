from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class MonitoringSession(Base):
    __tablename__ = "monitoring_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_label: Mapped[str] = mapped_column(String(255), nullable=False)
    source_path: Mapped[str] = mapped_column(String(512), nullable=False)
    model_name: Mapped[str] = mapped_column(String(32), nullable=False, default="yolov8n")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="running", index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    total_counted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incoming_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outgoing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    car_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    motorcycle_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bus_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    truck_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    avg_density_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    peak_density_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    dominant_condition: Mapped[str] = mapped_column(String(32), nullable=False, default="Low / Smooth")

    snapshots: Mapped[list["TrafficSnapshot"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    crossing_events: Mapped[list["CrossingEvent"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class TrafficSnapshot(Base):
    __tablename__ = "traffic_snapshots"
    __table_args__ = (
        UniqueConstraint("session_id", "frame_index", name="uq_snapshot_session_frame"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("monitoring_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    video_timestamp_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    current_detected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    vehicles_in_roi: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    roi_occupancy_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    raw_density_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    smoothed_density_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    rolling_density_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    traffic_condition: Mapped[str] = mapped_column(String(32), nullable=False, default="Low / Smooth")
    inference_fps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    total_counted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incoming_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outgoing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    car_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    motorcycle_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bus_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    truck_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    incoming_car_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incoming_motorcycle_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incoming_bus_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incoming_truck_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    outgoing_car_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outgoing_motorcycle_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outgoing_bus_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outgoing_truck_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    interval_total_counted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    interval_incoming_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    interval_outgoing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    session: Mapped["MonitoringSession"] = relationship(back_populates="snapshots")


class CrossingEvent(Base):
    __tablename__ = "crossing_events"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "line_id",
            "track_id",
            "direction",
            name="uq_crossing_session_line_track_dir",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("monitoring_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    line_id: Mapped[str] = mapped_column(String(64), nullable=False)
    track_id: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    video_timestamp_sec: Mapped[float] = mapped_column(Float, nullable=False)

    session: Mapped["MonitoringSession"] = relationship(back_populates="crossing_events")


class CctvSource(Base):
    __tablename__ = "cctv_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    stream_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)

