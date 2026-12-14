"""Redis Pub/Sub adapter for short-lived committed realtime event hints."""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from redis.asyncio import Redis


@dataclass(frozen=True, slots=True)
class LiveEventHint:
    stream_type: str
    stream_id: str
    seq: int
    event_id: str
    kind: str
    actor_id: str | None = None

    @property
    def stream(self) -> str:
        return f"{self.stream_type}:{self.stream_id}"

    def to_json(self) -> str:
        return json.dumps(
            {
                "stream_type": self.stream_type,
                "stream_id": self.stream_id,
                "seq": self.seq,
                "event_id": self.event_id,
                "kind": self.kind,
                "actor_id": self.actor_id,
            }
        )

    @classmethod
    def from_json(cls, raw: str | bytes) -> LiveEventHint | None:
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                return None
            stype = str(data["stream_type"])
            sid = str(UUID(str(data["stream_id"])))
            seq = int(data["seq"])
            eid = str(UUID(str(data["event_id"])))
            kind = str(data["kind"])
            actor_raw = data.get("actor_id")
            actor_id = str(UUID(str(actor_raw))) if actor_raw is not None else None
            if stype not in {"user", "circle"} or seq < 1 or not kind:
                return None
            return cls(
                stream_type=stype,
                stream_id=sid,
                seq=seq,
                event_id=eid,
                kind=kind,
                actor_id=actor_id,
            )
        except Exception:
            return None


def channel_for_stream(stream_type: str, stream_id: str | UUID) -> str:
    return f"rise:events:{stream_type}:{stream_id}"


async def publish_live_hint(client: Redis, hint: LiveEventHint) -> None:
    """Publish a short-lived hint after DB commit. Never carries private content."""
    await client.publish(channel_for_stream(hint.stream_type, hint.stream_id), hint.to_json())
