from datetime import UTC, datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
import sqlalchemy as sa

from app.models.base import Base


# JSONB on PostgreSQL, portable JSON elsewhere (used by the SQLite unit tests).
JSON_TYPE = sa.JSON().with_variant(JSONB(), "postgresql")


class AppPreferences(Base):
    __tablename__ = "app_preferences"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        sa.Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=True,
    )

    # AI Provider
    ai_provider = Column(String, default="openai")
    encrypted_api_key = Column(Text, nullable=True)
    ai_model = Column(String, default="gpt-4o")
    active_suggestion_provider = Column(String, default="openai")
    auto_generate_suggestions = Column(Boolean, default=True)

    # Crawl Defaults
    default_scan_mode = Column(String, default="multi")
    default_page_limit = Column(Integer, default=5)
    crawl_depth = Column(Integer, default=3)
    request_delay_ms = Column(Integer, default=250)
    page_timeout_ms = Column(Integer, default=15000)
    ignored_url_patterns = Column(JSON_TYPE, default=["/logout", "/admin", "*.pdf"])
    stay_within_domain = Column(Boolean, default=True)
    respect_robots_txt = Column(Boolean, default=True)
    skip_previously_scanned_pages = Column(Boolean, default=True)

    # WCAG Standard
    wcag_standard = Column(String, default="wcag21aa")
    include_best_practices = Column(Boolean, default=True)
    fail_on_experimental = Column(Boolean, default=False)

    # Notifications
    email_notifications = Column(Boolean, default=False)
    email_address = Column(String, nullable=True)
    notify_on_scan_complete = Column(Boolean, default=True)
    notify_on_scan_failed = Column(Boolean, default=True)
    notify_on_high_severity = Column(Boolean, default=False)
    weekly_summary = Column(Boolean, default=False)

    # Notification thresholds (delivery is handled by the frontend; the backend
    # only persists the user's choices so scans can be filtered client-side).
    notify_score_threshold_enabled = Column(Boolean, default=False, nullable=False)
    notify_score_threshold = Column(Integer, default=70, nullable=False)
    notify_severities = Column(JSON_TYPE, default=["high"], nullable=False)

    # Appearance
    theme = Column(String, default="light")
    reduced_motion = Column(Boolean, default=False)
    high_contrast = Column(Boolean, default=False)
    density = Column(String, default="comfortable")

    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
