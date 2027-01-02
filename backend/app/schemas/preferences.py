from typing import Annotated, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.input_rules import IgnoredUrlPatterns, text_rule
from app.schemas.scan import ScanMode

NOTIFY_SEVERITY_CHOICES = (
    "critical",
    "serious",
    "moderate",
    "minor",
    "high",
    "medium",
    "low",
)


class AppPreferencesBase(BaseModel):
    ai_provider: str = "openai"
    ai_model: str = "gpt-4o"
    active_suggestion_provider: str = "openai"
    auto_generate_suggestions: bool = True
    
    default_scan_mode: str = "multi"
    default_page_limit: int = Field(default=5, ge=1, le=500)
    crawl_depth: int = Field(default=3, ge=1, le=10)
    request_delay_ms: int = Field(default=250, ge=0, le=5000)
    page_timeout_ms: int = Field(default=15000, ge=1000, le=60000)
    ignored_url_patterns: list[str] = Field(default_factory=lambda: ["/logout", "/admin", "*.pdf"])
    stay_within_domain: bool = True
    respect_robots_txt: bool = True
    skip_previously_scanned_pages: bool = True
    
    wcag_standard: str = "wcag21aa"
    include_best_practices: bool = True
    fail_on_experimental: bool = False
    
    email_notifications: bool = False
    email_address: str | None = None
    notify_on_scan_complete: bool = True
    notify_on_scan_failed: bool = True
    notify_on_high_severity: bool = False
    weekly_summary: bool = False

    notify_score_threshold_enabled: bool = False
    notify_score_threshold: int = Field(default=70, ge=0, le=100)
    notify_severities: list[str] = Field(default_factory=lambda: ["high"])
    
    theme: str = "light"
    reduced_motion: bool = False
    high_contrast: bool = False
    density: str = "comfortable"

    @field_validator("notify_severities")
    @classmethod
    def normalize_notify_severities(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        for entry in value:
            severity = str(entry).strip().lower()
            if severity not in NOTIFY_SEVERITY_CHOICES:
                raise ValueError(
                    "notify_severities may only contain "
                    + ", ".join(NOTIFY_SEVERITY_CHOICES)
                    + "."
                )
            if severity not in normalized:
                normalized.append(severity)
        return normalized


class AppPreferencesUpdate(AppPreferencesBase):
    """What may be saved. The answer is less strict, so that settings saved by an
    older version can still be read."""

    ai_provider: Annotated[str, text_rule("The AI provider", max_length=64)] = "openai"
    ai_model: Annotated[str, text_rule("The AI model", max_length=128)] = "gpt-4o"
    active_suggestion_provider: Annotated[
        str, text_rule("The AI provider", max_length=64)
    ] = "openai"
    default_scan_mode: ScanMode = "multi"
    ignored_url_patterns: IgnoredUrlPatterns = Field(
        default_factory=lambda: ["/logout", "/admin", "*.pdf"]
    )
    wcag_standard: Annotated[str, text_rule("The WCAG standard", max_length=32)] = "wcag21aa"
    email_address: (
        Annotated[str, text_rule("The email address", max_length=255)] | None
    ) = None
    theme: Annotated[str, text_rule("The theme", max_length=32)] = "light"
    density: Annotated[str, text_rule("The density", max_length=32)] = "comfortable"
    api_key: Annotated[str, text_rule("The API key", max_length=512)] | None = None
    clear_api_key: bool = False


class AppPreferencesResponse(AppPreferencesBase):
    has_api_key: bool = False  # Tells frontend if a key is currently configured

    model_config = ConfigDict(from_attributes=True)

    @field_validator("default_scan_mode")
    @classmethod
    def show_the_mode_that_scans_use(cls, value: str) -> str:
        """Older versions could save "sitemap", which scans treat as "single"."""
        return value if value in get_args(ScanMode) else "single"
