from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.outbox.events import Event
from app.jobs.queue import jitter
from app.jobs.registry import DOMAINS, EVENTS, installed


def test_domain_declarations() -> None:
    domains = Path(__file__).resolve().parents[2] / "app/domains"
    assert {p.stem for p in domains.glob("*") if not p.name.startswith(("_", "."))} == set(DOMAINS)
    for domain in DOMAINS.values():
        assert all(
            value.strip()
            for value in (
                domain.deletion,
                domain.retention,
                domain.authorization,
                domain.moderation,
            )
        )
        assert domain.jobs and all(domain.jobs)
    assert all(consumers and len(set(consumers)) == len(consumers) for consumers in EVENTS.values())
    assert {"lifecycle.deletion", "lifecycle.retention"} <= set(installed())


def test_event() -> None:
    event = Event.model_validate_json(
        (Path(__file__).resolve().parents[3] / "quality/fixtures/jobs/event.json").read_bytes()
    )
    with pytest.raises(ValidationError):
        Event.model_validate({**event.model_dump(), "proof": "forbidden"})
    assert all(1 <= jitter(i) <= 300 for i in range(1, 9))
