import json
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from app.core.http.boundary import PROTECTED, PUBLIC, WEB_PUBLIC, require_current
from app.core.http.contracts import ROOT, artifacts
from app.core.http.wire import Cursors, Envelope, Page, PageRequest, Position, Resource
from app.domains.challenges.wire import AttemptView
from app.domains.media.intents.wire import UploadStatusResponse
from app.main import create_app, create_internal_app


def test_openapi_and_fixtures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    app = create_app()
    internal = create_internal_app()
    expected_public = {
        ("POST", "/v1/auth/register"),
        ("POST", "/v1/auth/otp/send"),
        ("POST", "/v1/auth/verify"),
        ("POST", "/v1/auth/login"),
        ("POST", "/v1/auth/refresh"),
        ("POST", "/v1/auth/password/request"),
        ("POST", "/v1/auth/password/verify"),
        ("POST", "/v1/auth/password/confirm"),
        ("GET", "/v1/erasure/receipts/{receipt_token}"),
        ("GET", "/v1/erasure-status"),
    }
    expected_web_public = {
        ("GET", "/delete-account"),
        ("POST", "/delete-account/request"),
        ("POST", "/delete-account/verify"),
        ("POST", "/delete-account/confirm"),
    }
    expected_protected = {
        ("POST", "/v1/auth/logout"),
        ("POST", "/v1/auth/logout-all"),
        ("GET", "/v1/me"),
        ("PATCH", "/v1/me"),
        ("POST", "/v1/reports"),
        ("PUT", "/v1/blocks/{principal}"),
        ("DELETE", "/v1/blocks/{principal}"),
        ("GET", "/v1/blocks"),
        ("POST", "/v1/circles"),
        ("GET", "/v1/circles"),
        ("GET", "/v1/circles/{circle_id}"),
        ("POST", "/v1/join-requests"),
        ("GET", "/v1/me/join-requests"),
        ("DELETE", "/v1/join-requests/{request_id}"),
        ("POST", "/v1/circles/{circle_id}/rotate-secret"),
        ("GET", "/v1/circles/{circle_id}/members"),
        ("GET", "/v1/circles/{circle_id}/requests"),
        ("POST", "/v1/join-requests/{request_id}/decision"),
        ("POST", "/v1/circles/{circle_id}/leave"),
        ("POST", "/v1/circles/{circle_id}/remove"),
        ("POST", "/v1/circles/{circle_id}/transfer"),
        ("POST", "/v1/transfers/{offer_id}/accept"),
        ("GET", "/v1/me/transfers"),
        ("POST", "/v1/circles/{circle_id}/disband"),
        ("GET", "/v1/inbox"),
        ("POST", "/v1/inbox/{item_id}/read"),
        ("GET", "/v1/me/notification-preferences"),
        ("PUT", "/v1/me/notification-preferences"),
        ("PUT", "/v1/me/devices/{installation}"),
        ("DELETE", "/v1/me/devices/{installation}"),
        ("GET", "/v1/sync"),
        ("GET", "/v1/circles/{circle_id}/messages"),
        ("POST", "/v1/circles/{circle_id}/messages"),
        ("DELETE", "/v1/messages/{message_id}"),
        ("PUT", "/v1/messages/{message_id}/reaction"),
        ("DELETE", "/v1/messages/{message_id}/reaction"),
        ("POST", "/v1/goals"),
        ("GET", "/v1/goals"),
        ("GET", "/v1/goals/{goal_id}"),
        ("PATCH", "/v1/goals/{goal_id}"),
        ("DELETE", "/v1/goals/{goal_id}"),
        ("GET", "/v1/goals/{goal_id}/history"),
        ("GET", "/v1/me/today"),
        ("POST", "/v1/goals/{goal_id}/logs"),
        ("PATCH", "/v1/logs/{log_id}"),
        ("DELETE", "/v1/logs/{log_id}"),
        ("GET", "/v1/me/feed"),
        ("POST", "/v1/circles/{circle_id}/contracts"),
        ("GET", "/v1/me/contracts"),
        ("POST", "/v1/contracts/{contract_id}/accept"),
        ("POST", "/v1/contracts/{contract_id}/decline"),
        ("POST", "/v1/contracts/{contract_id}/revoke"),
        ("POST", "/v1/contracts/{contract_id}/replace"),
        ("GET", "/v1/me/hidden-apps"),
        ("PUT", "/v1/me/hidden-apps"),
        ("GET", "/v1/me/availability"),
        ("PUT", "/v1/me/availability"),
        ("GET", "/v1/me/assignments"),
        ("POST", "/v1/contracts/{contract_id}/nudges"),
        ("GET", "/v1/me/support"),
        ("GET", "/v1/me/intervention-rules"),
        ("PUT", "/v1/me/intervention-rules"),
        ("GET", "/v1/me/episodes"),
        ("POST", "/v1/episodes/{episode_id}/dismiss"),
        ("POST", "/v1/circles/{circle_id}/challenges"),
        ("GET", "/v1/me/challenges"),
        ("GET", "/v1/attempts/{attempt_id}"),
        ("POST", "/v1/attempts/{attempt_id}/decision"),
        ("POST", "/v1/attempts/{attempt_id}/submit"),
        ("POST", "/v1/attempts/{attempt_id}/review"),
        ("POST", "/v1/attempts/{attempt_id}/uploads"),
        ("POST", "/v1/uploads/{intent_id}/confirm"),
        ("GET", "/v1/uploads/{intent_id}"),
        ("POST", "/v1/attempts/{attempt_id}/view-grants"),
        ("GET", "/v1/media/view/{opaque}"),
        ("POST", "/v1/views/{grant_id}/confirm"),
        ("POST", "/v1/attempts/{attempt_id}/disputes"),
        ("GET", "/v1/attempts/{attempt_id}/disputes"),
        ("GET", "/v1/disputes/{case_id}"),
        ("PUT", "/v1/disputes/{case_id}/statement"),
        ("GET", "/v1/me/scores/{score_date}"),
        ("GET", "/v1/circles/{circle_id}/rankings"),
        ("GET", "/v1/circles/{circle_id}/rankings/weeks"),
        ("GET", "/v1/me/progression"),
        ("POST", "/v1/circles/{circle_id}/teams"),
        ("GET", "/v1/me/team-invites"),
        ("POST", "/v1/team-invites/{invite_id}/decision"),
        ("POST", "/v1/circles/{circle_id}/rituals"),
        ("GET", "/v1/me/rituals"),
        ("POST", "/v1/rituals/{ritual_id}/decision"),
        ("POST", "/v1/rituals/{ritual_id}/cancel"),
        ("POST", "/v1/occurrences/{occurrence_id}/check-in"),
        ("GET", "/v1/me/deletion-impact"),
        ("POST", "/v1/me/deletion"),
    }
    assert set(PUBLIC) == expected_public
    assert set(WEB_PUBLIC) == expected_web_public
    assert set(PROTECTED) == expected_protected
    assert set(app.openapi()["paths"]) == {
        path for _, path in (expected_public | expected_protected)
    }
    assert internal.openapi()["paths"] == {}
    generated = artifacts(app)
    assert generated == artifacts(create_app())
    for name, content in generated.items():
        assert (ROOT / name).read_bytes() == content
    examples = json.loads(generated["errors.json"])
    assert {400, 401, 403, 404, 409, 410, 413, 415, 422, 429, 500, 503} <= set(map(int, examples))
    for body in examples.values():
        assert Envelope.model_validate_json(json.dumps(body)).error.fields == []
    page = Page[Resource].model_validate_json(generated["page.json"])
    assert page.next_cursor is None and page.items[0].version == 1
    assert page.server_time.utcoffset() == timedelta(0)
    # Fail on incompatible schema changes affecting required components or headers.
    spec = json.loads(generated["openapi.json"])
    assert {"Envelope", "Error", "PageRequest", "Resource", "ResourcePage"} <= set(
        spec["components"]["schemas"]
    )
    assert "Retry-After" in spec["components"]["responses"]["rate_limited"]["headers"]


def test_versions() -> None:
    row = Resource(id=uuid4(), version=2)
    require_current(row, row)
    for other in (Resource(id=uuid4(), version=2), Resource(id=row.id, version=1)):
        with pytest.raises(HTTPException) as failure:
            require_current(row, other)
        assert failure.value.status_code == 409
    for version in [True, 0, 1.5, "1", 2**63]:
        with pytest.raises(ValidationError):
            Resource.model_validate({"id": row.id, "version": version})


def test_instant_and_page_bounds() -> None:
    instant = datetime.fromisoformat("2026-12-13T05:30:00+05:30")
    assert (
        Position(time=instant, id=uuid4()).model_dump(mode="json")["time"] == "2026-12-13T00:00:00Z"
    )
    with pytest.raises(ValidationError):
        Position(time=instant.replace(tzinfo=None), id=uuid4())
    assert PageRequest().limit == 20 and PageRequest(limit=50).limit == 50
    with pytest.raises(ValidationError):
        PageRequest(cursor="x" * 513)
    with pytest.raises(ValidationError):
        Page[Resource](
            items=[Resource(id=uuid4(), version=1)] * 51, next_cursor=None, server_time=instant
        )


def test_actor_filter_expiry_and_tampering() -> None:
    signer = Cursors(secrets.token_bytes(32))
    actor = uuid4()
    now = datetime(2026, 12, 13, tzinfo=UTC)
    filters = {"route": "probe", "scope": "a"}
    position = Position(time=now, id=uuid4())
    token = signer.issue(position, actor, filters, now)
    assert signer.read(token, actor, {"scope": "a", "route": "probe"}, now) == position
    assert signer.read(token, actor, filters, now) == position
    with pytest.raises(ValueError):
        signer.read(token, uuid4(), filters, now)
    with pytest.raises(ValueError):
        signer.read(token, actor, {"route": "other"}, now)
    with pytest.raises(ValueError):
        signer.read(token, actor, filters, now + timedelta(minutes=15))
    for bad in ("", token + "=", token[:-4], ("B" if token[0] == "A" else "A") + token[1:]):
        with pytest.raises(ValueError, match="invalid cursor"):
            signer.read(bad, actor, filters, now)


def test_proof_status_is_additive_and_does_not_expose_storage() -> None:
    fixture = json.loads((ROOT / "proof-ready.json").read_bytes())
    status = UploadStatusResponse.model_validate(fixture)
    assert status.state == "ready"
    assert status.asset_id is not None and status.asset_id != status.intent_id
    assert not {"url", "object_key", "sanitized_key", "owner_id"}.intersection(fixture)
    del fixture["asset_id"]
    assert UploadStatusResponse.model_validate(fixture).asset_id is None
    schema = json.loads((ROOT / "openapi.json").read_bytes())["components"]["schemas"]
    assert "asset_id" not in schema["UploadStatusResponse"]["required"]
    assert "asset_id" in schema["SubmitProofRequest"]["required"]


def test_attempt_criteria_wire() -> None:
    attempt = AttemptView(
        attempt_id=uuid4(),
        challenge_id=uuid4(),
        circle_id=uuid4(),
        participant_id=uuid4(),
        reviewer_id=uuid4(),
        mode="manual_proof",
        state="invited",
        version=1,
        conditions="Photo",
        deadline=datetime.now(UTC),
    )
    legacy = attempt.model_dump(exclude_none=True)
    assert AttemptView.model_validate(legacy).required_unit is None
    assert attempt.model_dump()["target_amount"] is None
    rule = dict(legacy, mode="log_rule", required_unit="minutes", target_amount=30)
    assert AttemptView.model_validate(rule).model_dump(exclude_none=True) == rule
    for invalid in ({"target_amount": 0}, {"target_amount": 10001}, {"required_unit": ""}):
        with pytest.raises(ValidationError):
            AttemptView.model_validate(rule | invalid)
