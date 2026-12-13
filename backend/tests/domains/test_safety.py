"""Unit tests for safety DTO bounds, target resolver fail-closed, and UGC policy registry."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domains.safety.registry import (
    TargetNotVisibleError,
    UgcPolicy,
    UnregisteredPolicyError,
    clear_target_resolvers,
    clear_ugc_policies,
    enforce_ugc_policy,
    register_target_resolver,
    register_ugc_policy,
    resolve_report_target,
)
from app.domains.safety.wire import ReportCreateRequest


def test_report_dto_bounds_and_blank_reason_rejected() -> None:
    req = ReportCreateRequest(kind="circle_msg", target_id=str(uuid4()), reason="  harassment  ")
    assert req.reason == "harassment"

    with pytest.raises(ValidationError):
        ReportCreateRequest(kind="circle_msg", target_id=str(uuid4()), reason="   ")
    with pytest.raises(ValidationError):
        ReportCreateRequest(kind="INVALID", target_id=str(uuid4()), reason="spam")
    with pytest.raises(ValidationError):
        ReportCreateRequest(kind="circle_msg", target_id=str(uuid4()), reason="x" * 501)


def test_unregistered_ugc_and_target_resolvers_fail_closed() -> None:
    clear_target_resolvers()
    clear_ugc_policies()

    async def _run() -> None:
        session = AsyncMock()
        with pytest.raises(UnregisteredPolicyError):
            await resolve_report_target(session, uuid4(), "unknown_kind", uuid4())
        with pytest.raises(UnregisteredPolicyError):
            await enforce_ugc_policy(session, uuid4(), "unregistered_ugc")

        async def _invisible(_s: object, _r: object, _t: object) -> None:
            return None

        register_target_resolver("circle_msg", _invisible)
        with pytest.raises(TargetNotVisibleError):
            await resolve_report_target(session, uuid4(), "circle_msg", uuid4())

        with pytest.raises(ValueError, match="report_kind"):
            register_ugc_policy(UgcPolicy(kind="chat_message", report_kind=""))

    asyncio.run(_run())
    clear_target_resolvers()
    clear_ugc_policies()
