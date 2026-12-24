import asyncio
import io
import ssl
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage.local import LocalStorage, configured_storage, digest
from app.core.config import ConfigurationError
from app.core.db.runtime import Database
from app.core.outbox.events import Event
from app.jobs.queue import Lease, dispatch
from app.jobs.registry import installed


@pytest.mark.asyncio
async def test_isolated_put(proof_tls: ssl.SSLContext, tmp_path: Path) -> None:
    api = configured_storage()
    assert api is not None
    worker = LocalStorage(tmp_path)
    body = b"synthetic payload"
    key = "quarantine/test"
    grant = api.sign_conditional_put(
        key=key, content_type="image/jpeg", content_length=len(body), sha256_b64=digest(body)
    )
    assert key not in grant.url
    expired = api.sign_conditional_put(
        key=key + "2",
        content_type="image/jpeg",
        content_length=len(body),
        sha256_b64=digest(body),
        expires_seconds=-1,
    )
    url, headers = grant.url, grant.required_headers
    async with AsyncClient(verify=proof_tls, trust_env=False) as client:

        async def put(target: str, **extra: str) -> int:
            return (await client.put(target, content=body, headers=headers | extra)).status_code

        assert await put(expired.url) == 403
        assert await put(url + "x") == 403
        assert await put(url + "?test") == 403
        assert await put(url, Host="localhost") == 403
        assert await put(url, Authorization="invalid") == 403
        assert await put(url, Cookie="test=1") == 403
        assert await put(url, **{"Content-Type": "image/png"}) == 400
        assert await put(url, **{"If-None-Match": "invalid"}) == 400
        assert await put(url, **{"x-amz-checksum-sha256": "invalid"}) == 400
        wrong = await client.put(url, content=b"x" * len(body), headers=headers)
        assert wrong.status_code == 400
        assert worker.head_object(key=key) is None
        assert sorted(await asyncio.gather(put(url), put(url))) == [200, 412]
        assert worker.get_quarantine_bytes(key=key) == body
        assert (await client.get(url)).status_code == 405
        worker.delete_object(key=key)
        assert await put(url) == 403
        assert api.head_object(key=key) is None
        worker.put_sanitized_bytes(key="sanitized/test", data=body, content_type="image/jpeg")
        assert api.get_quarantine_bytes(key="sanitized/test") == body


def test_local_store_is_opt_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RISE_LOCAL_PROOF_DIR", raising=False)
    assert configured_storage() is None
    monkeypatch.setenv("RISE_LOCAL_PROOF_DIR", str(tmp_path))
    monkeypatch.setenv("APP_ENV", "stage")
    with pytest.raises(ConfigurationError):
        configured_storage()
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_registered_delivery_and_settlement(
    proof_tls: ssl.SSLContext, tmp_path: Path
) -> None:
    # Use real HTTPS, storage, registry, dispatcher and sanitizer. Stub PostgreSQL only.
    api = configured_storage()
    assert api is not None
    worker = LocalStorage(tmp_path)
    iid, owner, attempt = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    key = f"quarantine/{owner}/{attempt}/{iid}"
    image = io.BytesIO()
    Image.new("RGB", (32, 32), "green").save(image, format="JPEG")
    data = image.getvalue()
    grant = api.sign_conditional_put(
        key=key, content_type="image/jpeg", content_length=len(data), sha256_b64=digest(data)
    )
    async with AsyncClient(verify=proof_tls, trust_env=False) as client:
        response = await client.put(grant.url, content=data, headers=grant.required_headers)
        assert response.status_code == 200

    session = AsyncMock(spec=AsyncSession)
    db = MagicMock(spec=Database)
    db.transaction.return_value.__aenter__.return_value = session
    row = SimpleNamespace(
        owner_id=owner,
        attempt_id=attempt,
        object_key=key,
        mime_type="image/jpeg",
        state="confirmed",
        deadline=now + timedelta(days=1),
    )
    session.execute.return_value = MagicMock()
    session.execute.return_value.first.side_effect = [row, SimpleNamespace(state="validating")]
    session.scalar.return_value = "ready"
    event = Event(
        event_id=uuid4(),
        stream=iid,
        resource_id=iid,
        seq=1,
        version=1,
        occurred_at=now,
        kind="media.validation.requested",
    )
    lease = Lease(uuid4(), uuid4(), "media.validation.process", 1, event)
    handlers = installed(media=(db, worker))
    with patch("app.jobs.queue.settle", new_callable=AsyncMock, return_value=True) as settle:
        await dispatch(db, lease, handlers)
        assert [c.args[2] for c in settle.await_args_list] == ["heartbeat", "finish"]
        assert api.head_object(key=key) is None
        assets = [
            c.args[1]["skey"]
            for c in session.execute.await_args_list
            if "INSERT INTO media.media_assets" in str(c.args[0])
        ]
        assert len(assets) == 1 and api.head_object(key=assets[0]) is not None
        settle.reset_mock()
        session.scalar.return_value = "confirmed"
        await dispatch(db, lease, installed())
        assert [c.args[2] for c in settle.await_args_list] == ["heartbeat", "fail"]
        settle.reset_mock()
        invalid = event.model_copy(update={"stream": uuid4()})
        await dispatch(db, Lease(uuid4(), uuid4(), lease.handler, 1, invalid), handlers)
        assert [c.args[2] for c in settle.await_args_list] == ["fail"]
