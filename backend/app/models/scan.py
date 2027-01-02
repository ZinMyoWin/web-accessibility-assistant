from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ScanRun(Base):
    __tablename__ = "scan_runs"
    # Created by migrations 059 and 075. Listed here so that a new automatic
    # migration does not remove them.
    __table_args__ = (
        sa.Index("ix_scan_runs_user_id_started_at", "user_id", "started_at"),
        sa.Index("ix_scan_runs_status_started_at", "status", "started_at"),
        sa.Index("ix_scan_runs_status_heartbeat_at", "status", "heartbeat_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    requested_url: Mapped[str] = mapped_column(sa.Text)
    final_url: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    status: Mapped[str] = mapped_column(sa.String(32))
    mode: Mapped[str] = mapped_column(sa.String(32), default="single")
    page_limit: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    pages_scanned: Mapped[int] = mapped_column(sa.Integer, default=0)
    pages_skipped: Mapped[int] = mapped_column(sa.Integer, default=0, nullable=True)
    scanned_page_urls: Mapped[list[str] | None] = mapped_column(sa.JSON, nullable=True)
    skipped_page_urls: Mapped[list[str] | None] = mapped_column(sa.JSON, nullable=True)
    # Pages that were found but could not be checked: [{"url": ..., "reason": ...}]
    unscanned_pages: Mapped[list[dict[str, str]] | None] = mapped_column(sa.JSON, nullable=True)
    queued_page_urls: Mapped[list[str] | None] = mapped_column(sa.JSON, nullable=True)
    excluded_page_urls: Mapped[list[str] | None] = mapped_column(sa.JSON, nullable=True)
    current_page_url: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    scan_options: Mapped[dict[str, object] | None] = mapped_column(sa.JSON, nullable=True)
    worker_attempts: Mapped[int] = mapped_column(sa.Integer, default=0)
    max_worker_attempts: Mapped[int] = mapped_column(sa.Integer, default=3)
    worker_id: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    duration_seconds: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    total_issues: Mapped[int] = mapped_column(sa.Integer, default=0)
    high_count: Mapped[int] = mapped_column(sa.Integer, default=0)
    medium_count: Mapped[int] = mapped_column(sa.Integer, default=0)
    low_count: Mapped[int] = mapped_column(sa.Integer, default=0)
    score: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(sa.Text, nullable=True)

    issues: Mapped[list["ScanIssueRecord"]] = relationship(
        back_populates="scan_run",
        cascade="all, delete-orphan",
        order_by="ScanIssueRecord.position",
    )


class ScanIssueRecord(Base):
    __tablename__ = "scan_issues"
    __table_args__ = (
        sa.Index("ix_scan_issues_scan_run_id_position", "scan_run_id", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scan_run_id: Mapped[uuid.UUID] = mapped_column(
        sa.ForeignKey("scan_runs.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(sa.Integer)
    rule_id: Mapped[str] = mapped_column(sa.String(128))
    severity: Mapped[str] = mapped_column(sa.String(32))
    element: Mapped[str] = mapped_column(sa.Text)
    message: Mapped[str] = mapped_column(sa.Text)
    recommendation: Mapped[str] = mapped_column(sa.Text)
    line: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    column: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    source_hint: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    dom_path: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    text_preview: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    screenshot_data_url: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    page_url: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    wcag_criteria: Mapped[list[str] | None] = mapped_column(sa.JSON, nullable=True)
    source: Mapped[str | None] = mapped_column(sa.String(32), nullable=True)

    scan_run: Mapped[ScanRun] = relationship(back_populates="issues")
