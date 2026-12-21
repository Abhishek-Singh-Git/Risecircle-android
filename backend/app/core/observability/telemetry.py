"""Sanitized telemetry exporter and S68 alert evaluator (zero PII/secret egress)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

_REDACTED = "[REDACTED]"
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-~+/]+=*")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_ARGON_RE = re.compile(r"\$argon2[a-z]+\$[^\s\"']+")
_MEDIA_PATH_RE = re.compile(r"\b(?:quarantine|sanitized)/[^\s\"']+")
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)

_SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "cookie",
        "password",
        "password_hash",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "receipt_token",
        "otp",
        "email",
        "sql_params",
        "sql_args",
        "media_path",
        "object_key",
        "sanitized_key",
        "usage_apps",
        "raw_payload",
    }
)

_ALLOWED_METRIC_LABELS = frozenset({"env", "workload", "route_template", "status_class", "job"})

AlertName = Literal[
    "http_5xx_high",
    "db_pool_high",
    "ws_drops_high",
    "critical_job_failed",
    "purge_breach",
    "ledger_mismatch",
]


def scrub_text(value: str) -> str:
    """Scrub credentials, hashes, emails, media paths, and raw UUIDs from text."""
    out = _BEARER_RE.sub(f"Bearer {_REDACTED}", value)
    out = _JWT_RE.sub(_REDACTED, out)
    out = _ARGON_RE.sub(_REDACTED, out)
    out = _EMAIL_RE.sub(_REDACTED, out)
    out = _MEDIA_PATH_RE.sub(_REDACTED, out)
    out = _UUID_RE.sub(_REDACTED, out)
    return out


def sanitize_event(
    event: Mapping[str, object],
    *,
    request_id: str | None = None,
) -> dict[str, object]:
    """Return a sanitized copy preserving request_id while stripping PII/secret fields."""
    cleaned: dict[str, object] = {}
    for key, val in event.items():
        lowered = key.lower()
        if lowered == "request_id":
            cleaned["request_id"] = str(val)
            continue
        if lowered in _SENSITIVE_KEYS:
            cleaned[key] = _REDACTED
        elif isinstance(val, str):
            cleaned[key] = scrub_text(val)
        elif isinstance(val, (int, float, bool)) or val is None:
            cleaned[key] = val
        else:
            cleaned[key] = scrub_text(str(val))
    if request_id is not None:
        cleaned["request_id"] = request_id
    return cleaned


def filter_metric_labels(labels: Mapping[str, str]) -> dict[str, str]:
    """Drop high-cardinality labels (e.g., user_id, email, attempt_id) before export."""
    return {k: v for k, v in labels.items() if k in _ALLOWED_METRIC_LABELS}


@dataclass(slots=True)
class MetricsSnapshot:
    http_5xx_ratio_5m: float = 0.0
    db_pool_utilization_5m: float = 0.0
    ws_drop_ratio_5m: float = 0.0
    critical_job_failures: int = 0
    purge_breaches: int = 0
    ledger_mismatches: int = 0


@dataclass(frozen=True, slots=True)
class Alert:
    name: AlertName
    severity: Literal["warning", "critical"]
    summary: str
    occurred_at: datetime


@dataclass(slots=True)
class AlertEvaluator:
    """Evaluates S68/D22 alert thresholds with storm deduplication and recovery tracking."""

    dedup_window: timedelta = timedelta(minutes=15)
    _active: dict[AlertName, datetime] = field(default_factory=dict)

    def evaluate(self, snap: MetricsSnapshot, *, now: datetime | None = None) -> list[Alert]:
        ts = now or datetime.now(UTC)
        triggered: list[tuple[AlertName, Literal["warning", "critical"], str]] = []
        if snap.http_5xx_ratio_5m > 0.01:
            triggered.append(("http_5xx_high", "warning", "5xx rate > 1% for 5m"))
        if snap.db_pool_utilization_5m >= 0.80:
            triggered.append(("db_pool_high", "warning", "DB pool utilization >= 80% for 5m"))
        if snap.ws_drop_ratio_5m > 0.10:
            triggered.append(("ws_drops_high", "warning", "unexpected socket drops > 10% in 5m"))
        if snap.critical_job_failures > 0:
            triggered.append(("critical_job_failed", "critical", "critical job failure"))
        if snap.purge_breaches > 0:
            triggered.append(("purge_breach", "critical", "media purge SLA breach"))
        if snap.ledger_mismatches > 0:
            triggered.append(("ledger_mismatch", "critical", "score ledger mismatch"))

        active_names = {name for name, _, _ in triggered}
        for resolved in list(self._active):
            if resolved not in active_names:
                del self._active[resolved]

        emitted: list[Alert] = []
        for name, severity, summary in triggered:
            last_sent = self._active.get(name)
            if last_sent is not None and (ts - last_sent) < self.dedup_window:
                continue
            self._active[name] = ts
            emitted.append(Alert(name=name, severity=severity, summary=summary, occurred_at=ts))
        return emitted


class FailOpenTelemetrySink:
    """In-memory local sink that swallows collector outages without breaking requests."""

    def __init__(self, *, max_items: int = 500, offline: bool = False) -> None:
        self._max_items = max_items
        self.offline = offline
        self.events: list[dict[str, object]] = []

    def emit(self, event: Mapping[str, object], *, request_id: str | None = None) -> bool:
        if self.offline:
            return False
        sanitized = sanitize_event(event, request_id=request_id)
        if len(self.events) >= self._max_items:
            self.events.pop(0)
        self.events.append(sanitized)
        return True
