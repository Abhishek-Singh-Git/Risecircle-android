"""S68 unit tests: secret canary scrubbing, bounded labels, alerts, dedup, recovery, fail-open."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.observability.telemetry import (
    AlertEvaluator,
    FailOpenTelemetrySink,
    MetricsSnapshot,
    filter_metric_labels,
    sanitize_event,
)


def test_canary_scrubbing_preserves_request_id() -> None:
    raw = {
        "request_id": "req-12345",
        "email": "canary@example.invalid",
        "authorization": "Bearer eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxIn0.sig",
        "password_hash": "$argon2id$v=19$m=65536,t=3,p=1$abc$def",
        "sql_args": "('secret@example.invalid',)",
        "object_key": "quarantine/u1/a1/k1",
        "msg": (
            "failed for user 11111111-2222-3333-4444-555555555555 "
            "email canary@example.invalid path sanitized/u1/a1/img.jpg"
        ),
    }
    clean = sanitize_event(raw)
    assert clean["request_id"] == "req-12345"
    serialized = str(clean)
    assert "canary@example.invalid" not in serialized
    assert "eyJhbGciOiJSUzI1NiJ9" not in serialized
    assert "$argon2id$" not in serialized
    assert "quarantine/u1/a1/k1" not in serialized
    assert "sanitized/u1/a1/img.jpg" not in serialized
    assert "11111111-2222-3333-4444-555555555555" not in serialized


def test_high_cardinality_labels_are_dropped() -> None:
    labels = {
        "env": "staging",
        "workload": "api",
        "user_id": "u-secret",
        "email": "x@example.invalid",
        "attempt_id": "att-1",
    }
    assert filter_metric_labels(labels) == {"env": "staging", "workload": "api"}


def test_alerts_dedup_and_recover() -> None:
    t0 = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    ev = AlertEvaluator(dedup_window=timedelta(minutes=15))
    bad = MetricsSnapshot(
        http_5xx_ratio_5m=0.02,
        db_pool_utilization_5m=0.85,
        ws_drop_ratio_5m=0.15,
        critical_job_failures=1,
        purge_breaches=1,
        ledger_mismatches=1,
    )
    first = ev.evaluate(bad, now=t0)
    assert len(first) == 6
    # Suppressed during dedup window (alert storm protection)
    assert ev.evaluate(bad, now=t0 + timedelta(minutes=5)) == []
    # Re-emits after dedup window if still firing
    assert len(ev.evaluate(bad, now=t0 + timedelta(minutes=16))) == 6
    # Recovers cleanly when healthy, then fires again if fault recurs
    assert ev.evaluate(MetricsSnapshot(), now=t0 + timedelta(minutes=17)) == []
    assert len(ev.evaluate(bad, now=t0 + timedelta(minutes=18))) == 6


def test_fail_open_sink_handles_collector_outage() -> None:
    sink = FailOpenTelemetrySink(offline=True)
    assert sink.emit({"msg": "hello"}, request_id="r1") is False
    assert sink.events == []
    sink.offline = False
    assert sink.emit({"msg": "ok", "email": "a@example.invalid"}, request_id="r2") is True
    assert len(sink.events) == 1
    assert sink.events[0]["request_id"] == "r2"
    assert sink.events[0]["email"] == "[REDACTED]"
