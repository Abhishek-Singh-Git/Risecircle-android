"""Fail-closed ASGI request boundary. Keep secrets and raw paths out of logs."""

import asyncio
import json
import logging
import math
import re
import time
from typing import Annotated, Never
from uuid import UUID, uuid4

import jwt as pyjwt
from fastapi import Header, Request
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.db.runtime import Database
from app.core.http.wire import ERRORS, Resource, envelope
from app.core.limits.service import Action, Admission, RateLimited, Withdrawal
from app.core.security.context import Actor, verify_live_session
from app.core.security.jwt import JwtKeySet

LOG = logging.getLogger("risecircle.http")
LOG.setLevel(logging.INFO)
if not LOG.handlers:
    LOG.addHandler(logging.StreamHandler())
MAX_BYTES = 65536
MAX_FORM_BYTES = 8192
PUBLIC: dict[tuple[str, str], Action | Withdrawal] = {
    ("POST", "/v1/auth/register"): Action("auth.register", seconds=3600, ip=10),
    ("POST", "/v1/auth/otp/send"): Action("auth.otp.send", seconds=3600, ip=10),
    ("POST", "/v1/auth/verify"): Action("auth.verify", seconds=900, ip=20),
    ("POST", "/v1/auth/login"): Action("auth.login", seconds=900, ip=30),
    ("POST", "/v1/auth/refresh"): Action("auth.refresh", seconds=900, ip=30),
    ("POST", "/v1/auth/password/request"): Action("auth.password.request", seconds=3600, ip=10),
    ("POST", "/v1/auth/password/verify"): Action("auth.password.verify", seconds=900, ip=20),
    ("POST", "/v1/auth/password/confirm"): Action("auth.password.confirm", seconds=900, ip=20),
    ("GET", "/v1/erasure/receipts/{receipt_token}"): Action("erasure.receipt", seconds=60, ip=60),
    ("GET", "/v1/erasure-status"): Action("erasure.status", seconds=60, ip=60),
}
WEB_PUBLIC: dict[tuple[str, str], Action | Withdrawal] = {
    ("GET", "/delete-account"): Action("erasure.web.page", seconds=60, ip=60),
    ("POST", "/delete-account/request"): Action("erasure.web.request", seconds=3600, ip=10),
    ("POST", "/delete-account/verify"): Action("erasure.web.verify", seconds=900, ip=20),
    ("POST", "/delete-account/confirm"): Action("erasure.web.confirm", seconds=900, ip=20),
}
WEB_FORM_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/delete-account/request"),
        ("POST", "/delete-account/verify"),
        ("POST", "/delete-account/confirm"),
    }
)
PROTECTED: dict[tuple[str, str], Action | Withdrawal] = {
    ("POST", "/v1/auth/logout"): Withdrawal.REVOKE,
    ("POST", "/v1/auth/logout-all"): Withdrawal.REVOKE,
    ("GET", "/v1/me"): Action("me.read", seconds=60, actor=120, ip=60),
    ("PATCH", "/v1/me"): Action("me.write", seconds=60, actor=30, ip=60),
    ("POST", "/v1/reports"): Action("safety.report", seconds=3600, actor=10, ip=20),
    ("PUT", "/v1/blocks/{principal}"): Action("safety.block.put", seconds=60, actor=60, ip=60),
    ("DELETE", "/v1/blocks/{principal}"): Action(
        "safety.block.delete", seconds=60, actor=60, ip=60
    ),
    ("GET", "/v1/blocks"): Action("safety.block.list", seconds=60, actor=120, ip=60),
    ("POST", "/v1/circles"): Action("circles.create", seconds=3600, actor=10, ip=20),
    ("GET", "/v1/circles"): Action("circles.list", seconds=60, actor=120, ip=60),
    ("GET", "/v1/circles/{circle_id}"): Action("circles.read", seconds=60, actor=120, ip=60),
    ("POST", "/v1/join-requests"): Action("circles.join_request", seconds=900, actor=5, ip=20),
    ("GET", "/v1/me/join-requests"): Action(
        "circles.join_request.list", seconds=60, actor=120, ip=60
    ),
    ("DELETE", "/v1/join-requests/{request_id}"): Action(
        "circles.join_request.withdraw", seconds=60, actor=60, ip=60
    ),
    ("POST", "/v1/circles/{circle_id}/rotate-secret"): Action(
        "circles.rotate_secret", seconds=3600, actor=10, ip=20
    ),
    ("GET", "/v1/circles/{circle_id}/members"): Action(
        "circles.members.list", seconds=60, actor=120, ip=60
    ),
    ("GET", "/v1/circles/{circle_id}/requests"): Action(
        "circles.requests.list", seconds=60, actor=120, ip=60
    ),
    ("POST", "/v1/join-requests/{request_id}/decision"): Action(
        "circles.join_request.decide", seconds=60, actor=60, ip=60
    ),
    ("POST", "/v1/circles/{circle_id}/leave"): Action("circles.leave", seconds=60, actor=30, ip=60),
    ("POST", "/v1/circles/{circle_id}/remove"): Action(
        "circles.remove", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/circles/{circle_id}/transfer"): Action(
        "circles.transfer.offer", seconds=3600, actor=20, ip=40
    ),
    ("POST", "/v1/transfers/{offer_id}/accept"): Action(
        "circles.transfer.accept", seconds=3600, actor=20, ip=40
    ),
    ("GET", "/v1/me/transfers"): Action("circles.transfers.list", seconds=60, actor=120, ip=60),
    ("POST", "/v1/circles/{circle_id}/disband"): Action(
        "circles.disband", seconds=3600, actor=10, ip=20
    ),
    ("GET", "/v1/inbox"): Action("notifications.inbox.list", seconds=60, actor=120, ip=60),
    ("POST", "/v1/inbox/{item_id}/read"): Action(
        "notifications.inbox.read", seconds=60, actor=120, ip=60
    ),
    ("GET", "/v1/me/notification-preferences"): Action(
        "notifications.prefs.read", seconds=60, actor=120, ip=60
    ),
    ("PUT", "/v1/me/notification-preferences"): Action(
        "notifications.prefs.write", seconds=60, actor=30, ip=60
    ),
    ("PUT", "/v1/me/devices/{installation}"): Action("devices.bind", seconds=60, actor=30, ip=60),
    ("DELETE", "/v1/me/devices/{installation}"): Action(
        "devices.unbind", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/sync"): Action("sync.read", seconds=60, actor=120, ip=60),
    ("GET", "/v1/circles/{circle_id}/messages"): Action(
        "chat.messages.list", seconds=60, actor=120, ip=60
    ),
    ("POST", "/v1/circles/{circle_id}/messages"): Action(
        "chat.messages.create", seconds=60, actor=30, ip=60
    ),
    ("DELETE", "/v1/messages/{message_id}"): Action(
        "chat.messages.delete", seconds=60, actor=30, ip=60
    ),
    ("PUT", "/v1/messages/{message_id}/reaction"): Action(
        "chat.reactions.write", seconds=60, actor=30, ip=60
    ),
    ("DELETE", "/v1/messages/{message_id}/reaction"): Action(
        "chat.reactions.write", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/goals"): Action("goals.create", seconds=60, actor=30, ip=60),
    ("GET", "/v1/goals"): Action("goals.list", seconds=60, actor=120, ip=60),
    ("GET", "/v1/goals/{goal_id}"): Action("goals.read", seconds=60, actor=120, ip=60),
    ("PATCH", "/v1/goals/{goal_id}"): Action("goals.update", seconds=60, actor=30, ip=60),
    ("DELETE", "/v1/goals/{goal_id}"): Action("goals.delete", seconds=60, actor=30, ip=60),
    ("GET", "/v1/goals/{goal_id}/history"): Action(
        "goals.history.read", seconds=60, actor=120, ip=60
    ),
    ("GET", "/v1/me/today"): Action("goals.today", seconds=60, actor=120, ip=60),
    ("POST", "/v1/goals/{goal_id}/logs"): Action(
        "activity.log.create", seconds=60, actor=60, ip=60
    ),
    ("PATCH", "/v1/logs/{log_id}"): Action("activity.log.patch", seconds=60, actor=60, ip=60),
    ("DELETE", "/v1/logs/{log_id}"): Action("activity.log.delete", seconds=60, actor=60, ip=60),
    ("GET", "/v1/me/feed"): Action("activity.feed.read", seconds=60, actor=120, ip=60),
    ("POST", "/v1/circles/{circle_id}/contracts"): Action(
        "consent.contract.offer", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/me/contracts"): Action("consent.contract.list", seconds=60, actor=120, ip=60),
    ("POST", "/v1/contracts/{contract_id}/accept"): Action(
        "consent.contract.decide", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/contracts/{contract_id}/decline"): Action(
        "consent.contract.decide", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/contracts/{contract_id}/revoke"): Action(
        "consent.contract.revoke", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/contracts/{contract_id}/replace"): Action(
        "consent.contract.replace", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/me/hidden-apps"): Action("consent.hidden_apps.read", seconds=60, actor=120, ip=60),
    ("PUT", "/v1/me/hidden-apps"): Action("consent.hidden_apps.write", seconds=60, actor=30, ip=60),
    ("GET", "/v1/me/availability"): Action(
        "partners.availability.read", seconds=60, actor=120, ip=60
    ),
    ("PUT", "/v1/me/availability"): Action(
        "partners.availability.write", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/me/assignments"): Action(
        "partners.assignments.list", seconds=60, actor=120, ip=60
    ),
    ("POST", "/v1/contracts/{contract_id}/nudges"): Action(
        "support.nudge.send", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/me/support"): Action("support.read", seconds=60, actor=120, ip=60),
    ("GET", "/v1/me/intervention-rules"): Action(
        "interventions.rules.read", seconds=60, actor=120, ip=60
    ),
    ("PUT", "/v1/me/intervention-rules"): Action(
        "interventions.rules.write", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/me/episodes"): Action("interventions.episodes.list", seconds=60, actor=120, ip=60),
    ("POST", "/v1/episodes/{episode_id}/dismiss"): Action(
        "interventions.episode.dismiss", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/circles/{circle_id}/challenges"): Action(
        "challenges.create", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/me/challenges"): Action("challenges.list", seconds=60, actor=120, ip=60),
    ("GET", "/v1/attempts/{attempt_id}"): Action(
        "challenges.attempt.read", seconds=60, actor=120, ip=60
    ),
    ("POST", "/v1/attempts/{attempt_id}/decision"): Action(
        "challenges.decide", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/attempts/{attempt_id}/submit"): Action(
        "challenges.attempt.submit", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/attempts/{attempt_id}/review"): Action(
        "challenges.attempt.review", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/attempts/{attempt_id}/uploads"): Action(
        "media.intent.create", seconds=60, actor=5, ip=20
    ),
    ("POST", "/v1/uploads/{intent_id}/confirm"): Action(
        "media.intent.confirm", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/uploads/{intent_id}"): Action("media.intent.status", seconds=60, actor=120, ip=60),
    ("POST", "/v1/attempts/{attempt_id}/view-grants"): Action(
        "media.view.grant", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/media/view/{opaque}"): Action("media.view.redeem", seconds=60, actor=30, ip=60),
    ("POST", "/v1/views/{grant_id}/confirm"): Action(
        "media.view.confirm", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/attempts/{attempt_id}/disputes"): Action(
        "disputes.open", seconds=60, actor=20, ip=40
    ),
    ("GET", "/v1/attempts/{attempt_id}/disputes"): Action(
        "disputes.read", seconds=60, actor=120, ip=60
    ),
    ("GET", "/v1/disputes/{case_id}"): Action("disputes.read", seconds=60, actor=120, ip=60),
    ("PUT", "/v1/disputes/{case_id}/statement"): Action(
        "disputes.statement", seconds=60, actor=20, ip=40
    ),
    ("GET", "/v1/me/scores/{score_date}"): Action(
        "competition.daily.read", seconds=60, actor=120, ip=60
    ),
    ("GET", "/v1/circles/{circle_id}/rankings"): Action(
        "competition.rankings.read", seconds=60, actor=120, ip=60
    ),
    ("GET", "/v1/circles/{circle_id}/rankings/weeks"): Action(
        "competition.weeks.list", seconds=60, actor=120, ip=60
    ),
    ("GET", "/v1/me/progression"): Action(
        "competition.progression.read", seconds=60, actor=120, ip=60
    ),
    ("POST", "/v1/circles/{circle_id}/teams"): Action(
        "competition.teams.create", seconds=60, actor=20, ip=40
    ),
    ("GET", "/v1/me/team-invites"): Action(
        "competition.team_invites.list", seconds=60, actor=120, ip=60
    ),
    ("POST", "/v1/team-invites/{invite_id}/decision"): Action(
        "competition.team_invites.decide", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/circles/{circle_id}/rituals"): Action(
        "rituals.create", seconds=60, actor=20, ip=40
    ),
    ("GET", "/v1/me/rituals"): Action("rituals.list", seconds=60, actor=120, ip=60),
    ("POST", "/v1/rituals/{ritual_id}/decision"): Action(
        "rituals.decide", seconds=60, actor=30, ip=60
    ),
    ("POST", "/v1/rituals/{ritual_id}/cancel"): Action(
        "rituals.cancel", seconds=60, actor=20, ip=40
    ),
    ("POST", "/v1/occurrences/{occurrence_id}/check-in"): Action(
        "rituals.checkin", seconds=60, actor=30, ip=60
    ),
    ("GET", "/v1/me/deletion-impact"): Action("erasure.impact", seconds=60, actor=30, ip=60),
    ("POST", "/v1/me/deletion"): Action("erasure.request", seconds=3600, actor=5, ip=10),
}
HEALTH = frozenset({("GET", "/internal/live"), ("GET", "/internal/ready")})
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _route_key(method: str, path: str) -> tuple[str, str]:
    if path.startswith("/v1/blocks/"):
        tail = path.removeprefix("/v1/blocks/")
        if _UUID_RE.fullmatch(tail):
            return (method, "/v1/blocks/{principal}")
    elif path.startswith("/v1/circles/"):
        tail = path.removeprefix("/v1/circles/")
        for suffix in (
            "/rotate-secret",
            "/members",
            "/requests",
            "/leave",
            "/remove",
            "/transfer",
            "/disband",
            "/messages",
            "/contracts",
            "/challenges",
            "/rankings",
            "/rankings/weeks",
            "/teams",
            "/rituals",
        ):
            if tail.endswith(suffix):
                cid = tail.removesuffix(suffix)
                if _UUID_RE.fullmatch(cid):
                    return (method, f"/v1/circles/{{circle_id}}{suffix}")
        if _UUID_RE.fullmatch(tail):
            return (method, "/v1/circles/{circle_id}")
    elif path.startswith("/v1/team-invites/"):
        tail = path.removeprefix("/v1/team-invites/")
        if tail.endswith("/decision"):
            iid = tail.removesuffix("/decision")
            if _UUID_RE.fullmatch(iid):
                return (method, "/v1/team-invites/{invite_id}/decision")
    elif path.startswith("/v1/rituals/"):
        tail = path.removeprefix("/v1/rituals/")
        for suffix in ("/decision", "/cancel"):
            if tail.endswith(suffix):
                rid = tail.removesuffix(suffix)
                if _UUID_RE.fullmatch(rid):
                    return (method, f"/v1/rituals/{{ritual_id}}{suffix}")
    elif path.startswith("/v1/occurrences/"):
        tail = path.removeprefix("/v1/occurrences/")
        if tail.endswith("/check-in"):
            oid = tail.removesuffix("/check-in")
            if _UUID_RE.fullmatch(oid):
                return (method, "/v1/occurrences/{occurrence_id}/check-in")
    elif path.startswith("/v1/erasure/receipts/"):
        tail = path.removeprefix("/v1/erasure/receipts/")
        if tail and "/" not in tail and len(tail) <= 128:
            return (method, "/v1/erasure/receipts/{receipt_token}")
    elif path.startswith("/v1/join-requests/"):
        tail = path.removeprefix("/v1/join-requests/")
        if tail.endswith("/decision"):
            rid = tail.removesuffix("/decision")
            if _UUID_RE.fullmatch(rid):
                return (method, "/v1/join-requests/{request_id}/decision")
        elif _UUID_RE.fullmatch(tail):
            return (method, "/v1/join-requests/{request_id}")
    elif path.startswith("/v1/transfers/"):
        tail = path.removeprefix("/v1/transfers/")
        if tail.endswith("/accept"):
            oid = tail.removesuffix("/accept")
            if _UUID_RE.fullmatch(oid):
                return (method, "/v1/transfers/{offer_id}/accept")
    elif path.startswith("/v1/inbox/"):
        tail = path.removeprefix("/v1/inbox/")
        if tail.endswith("/read"):
            iid = tail.removesuffix("/read")
            if _UUID_RE.fullmatch(iid):
                return (method, "/v1/inbox/{item_id}/read")
    elif path.startswith("/v1/me/devices/"):
        tail = path.removeprefix("/v1/me/devices/")
        if tail and "/" not in tail and len(tail) <= 128:
            return (method, "/v1/me/devices/{installation}")
    elif path.startswith("/v1/me/scores/"):
        tail = path.removeprefix("/v1/me/scores/")
        if tail and "/" not in tail and len(tail) <= 16:
            return (method, "/v1/me/scores/{score_date}")
    elif path.startswith("/v1/messages/"):
        tail = path.removeprefix("/v1/messages/")
        if tail.endswith("/reaction"):
            mid = tail.removesuffix("/reaction")
            if _UUID_RE.fullmatch(mid):
                return (method, "/v1/messages/{message_id}/reaction")
        elif _UUID_RE.fullmatch(tail):
            return (method, "/v1/messages/{message_id}")
    elif path.startswith("/v1/goals/"):
        tail = path.removeprefix("/v1/goals/")
        if tail.endswith("/logs"):
            gid = tail.removesuffix("/logs")
            if _UUID_RE.fullmatch(gid):
                return (method, "/v1/goals/{goal_id}/logs")
        elif tail.endswith("/history"):
            gid = tail.removesuffix("/history")
            if _UUID_RE.fullmatch(gid):
                return (method, "/v1/goals/{goal_id}/history")
        elif _UUID_RE.fullmatch(tail):
            return (method, "/v1/goals/{goal_id}")
    elif path.startswith("/v1/logs/"):
        tail = path.removeprefix("/v1/logs/")
        if _UUID_RE.fullmatch(tail):
            return (method, "/v1/logs/{log_id}")
    elif path.startswith("/v1/contracts/"):
        tail = path.removeprefix("/v1/contracts/")
        for suffix in ("/accept", "/decline", "/revoke", "/replace", "/nudges"):
            if tail.endswith(suffix):
                cid = tail.removesuffix(suffix)
                if _UUID_RE.fullmatch(cid):
                    return (method, f"/v1/contracts/{{contract_id}}{suffix}")
    elif path.startswith("/v1/episodes/"):
        tail = path.removeprefix("/v1/episodes/")
        if tail.endswith("/dismiss"):
            eid = tail.removesuffix("/dismiss")
            if _UUID_RE.fullmatch(eid):
                return (method, "/v1/episodes/{episode_id}/dismiss")
    elif path.startswith("/v1/attempts/"):
        tail = path.removeprefix("/v1/attempts/")
        if tail.endswith("/decision"):
            aid = tail.removesuffix("/decision")
            if _UUID_RE.fullmatch(aid):
                return (method, "/v1/attempts/{attempt_id}/decision")
        elif tail.endswith("/uploads"):
            aid = tail.removesuffix("/uploads")
            if _UUID_RE.fullmatch(aid):
                return (method, "/v1/attempts/{attempt_id}/uploads")
        elif tail.endswith("/submit"):
            aid = tail.removesuffix("/submit")
            if _UUID_RE.fullmatch(aid):
                return (method, "/v1/attempts/{attempt_id}/submit")
        elif tail.endswith("/review"):
            aid = tail.removesuffix("/review")
            if _UUID_RE.fullmatch(aid):
                return (method, "/v1/attempts/{attempt_id}/review")
        elif tail.endswith("/view-grants"):
            aid = tail.removesuffix("/view-grants")
            if _UUID_RE.fullmatch(aid):
                return (method, "/v1/attempts/{attempt_id}/view-grants")
        elif tail.endswith("/disputes"):
            aid = tail.removesuffix("/disputes")
            if _UUID_RE.fullmatch(aid):
                return (method, "/v1/attempts/{attempt_id}/disputes")
        elif _UUID_RE.fullmatch(tail):
            return (method, "/v1/attempts/{attempt_id}")
    elif path.startswith("/v1/uploads/"):
        tail = path.removeprefix("/v1/uploads/")
        if tail.endswith("/confirm"):
            iid = tail.removesuffix("/confirm")
            if _UUID_RE.fullmatch(iid):
                return (method, "/v1/uploads/{intent_id}/confirm")
        elif _UUID_RE.fullmatch(tail):
            return (method, "/v1/uploads/{intent_id}")
    elif path.startswith("/v1/media/view/"):
        tail = path.removeprefix("/v1/media/view/")
        if tail and "/" not in tail and len(tail) <= 128:
            return (method, "/v1/media/view/{opaque}")
    elif path.startswith("/v1/views/"):
        tail = path.removeprefix("/v1/views/")
        if tail.endswith("/confirm"):
            gid = tail.removesuffix("/confirm")
            if _UUID_RE.fullmatch(gid):
                return (method, "/v1/views/{grant_id}/confirm")
    elif path.startswith("/v1/disputes/"):
        tail = path.removeprefix("/v1/disputes/")
        if tail.endswith("/statement"):
            cid = tail.removesuffix("/statement")
            if _UUID_RE.fullmatch(cid):
                return (method, "/v1/disputes/{case_id}/statement")
        elif _UUID_RE.fullmatch(tail):
            return (method, "/v1/disputes/{case_id}")
    return (method, path)


def error(status: int, request_id: UUID) -> JSONResponse:
    code = status if status in ERRORS else 500
    return JSONResponse(envelope(code, request_id).model_dump(mode="json"), status_code=code)


def failure(exc: Exception, request_id: UUID) -> JSONResponse:
    code = exc.status_code if isinstance(exc, HTTPException) else 500
    response = error(503 if isinstance(exc, TimeoutError) else code, request_id)
    if isinstance(exc, RateLimited):
        response.headers["Retry-After"] = str(exc.seconds)
    elif isinstance(exc, HTTPException) and code == 429 and exc.headers:
        delay = exc.headers.get("Retry-After", "")
        if delay.isascii() and delay.isdecimal() and delay.lstrip("0"):
            response.headers["Retry-After"] = delay
    return response


async def http_error(request: Request, exc: Exception) -> JSONResponse:
    return failure(exc, request.state.request_id)


async def invalid(request: Request, exc: Exception) -> JSONResponse:
    return error(422, request.state.request_id)


def _constant(_: str) -> Never:
    raise ValueError


def _float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError
    return number


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


async def _body(request: Request, *, allow_form: bool = False) -> bytes:
    limit = MAX_FORM_BYTES if allow_form else MAX_BYTES
    lengths = request.headers.getlist("content-length")
    if lengths:
        if (
            len(lengths) != 1
            or not re.fullmatch("[0-9]{1,19}", lengths[0])
            or "transfer-encoding" in request.headers
        ):
            raise HTTPException(400)
        if int(lengths[0]) > limit:
            raise HTTPException(413)
    data = bytearray()
    async with asyncio.timeout(5):
        async for chunk in request.stream():
            if len(data) + len(chunk) > limit:
                raise HTTPException(413)
            data.extend(chunk)
    if lengths and int(lengths[0]) != len(data):
        raise HTTPException(400)
    if data:
        types = request.headers.getlist("content-type")
        expected_type = "application/x-www-form-urlencoded" if allow_form else "application/json"
        if (
            len(types) != 1
            or types[0].partition(";")[0].strip().lower() != expected_type
            or "content-encoding" in request.headers
        ):
            raise HTTPException(415)
        if request.method in {"GET", "HEAD"}:
            raise HTTPException(400)
        if not allow_form:
            try:
                json.loads(
                    data.decode("utf-8"),
                    parse_constant=_constant,
                    parse_float=_float,
                    object_pairs_hook=_object,
                )
            except (ValueError, RecursionError):
                raise HTTPException(400) from None
    return bytes(data)


class Boundary:
    def __init__(
        self,
        app: ASGIApp,
        host: str,
        allowed: frozenset[tuple[str, str]],
        actions: dict[tuple[str, str], Action | Withdrawal] | None = None,
        protected: frozenset[tuple[str, str]] = frozenset(),
    ) -> None:
        self.app = app
        self.host = host
        self.allowed = allowed
        self.actions = actions
        self.protected = protected

    async def _handle_websocket(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("path") != "/v1/events" or not self.protected:
            await send({"type": "websocket.close", "code": 1008})
            return
        query_raw = scope.get("query_string", b"").decode("latin-1").lower()
        if any(k in query_raw for k in ("token=", "access_token=", "jwt=", "auth=", "bearer=")):
            await send({"type": "websocket.close", "code": 4401})
            return
        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])
        }
        host = headers.get("host", "").lower()
        if not re.fullmatch(re.escape(self.host) + r"(?::[0-9]{1,5})?", host):
            await send({"type": "websocket.close", "code": 1008})
            return
        auth_header = headers.get("authorization", "")
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            await send({"type": "websocket.close", "code": 4401})
            return
        app = scope.get("app")
        keys = getattr(getattr(app, "state", None), "jwt_keys", None) or JwtKeySet.from_env()
        try:
            claims = keys.verify_access(token)
        except HTTPException:
            await send({"type": "websocket.close", "code": 4401})
            return
        db = getattr(getattr(app, "state", None), "database", None)
        if not isinstance(db, Database):
            await send({"type": "websocket.close", "code": 1011})
            return
        actor = Actor(claims.subject)
        if not await verify_live_session(db, actor, claims.session_id):
            await send({"type": "websocket.close", "code": 4401})
            return
        raw_claims = pyjwt.decode(token, options={"verify_signature": False})
        state = scope.setdefault("state", {})
        state["ws_actor"] = actor
        state["ws_session_id"] = claims.session_id
        state["ws_exp"] = float(raw_claims["exp"])
        await self.app(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await self._handle_websocket(scope, receive, send)
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.monotonic()
        request = Request(scope, receive)
        request_id = uuid4()
        request.state.request_id = request_id
        status = 499
        started = False

        async def respond(message: Message) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = [
                    (k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"
                ]
                message["headers"] = [*headers, (b"x-request-id", str(request_id).encode())]
            await send(message)

        try:
            hosts = request.headers.getlist("host")
            if len(hosts) != 1 or not re.fullmatch(
                re.escape(self.host) + r"(?::[0-9]{1,5})?", hosts[0].lower()
            ):
                raise HTTPException(400)
            path = scope["path"]
            key = _route_key(request.method, path)
            if key not in self.allowed:
                raise HTTPException(401 if path == "/v1" or path.startswith("/v1/") else 404)
            if key in self.protected:
                auth_headers = request.headers.getlist("authorization")
                if len(auth_headers) != 1:
                    raise HTTPException(401)
                scheme, _, token = auth_headers[0].partition(" ")
                if scheme.lower() != "bearer" or not token:
                    raise HTTPException(401)
                keys = getattr(request.app.state, "jwt_keys", None) or JwtKeySet.from_env()
                claims = keys.verify_access(token)
                db = getattr(request.app.state, "database", None)
                if not isinstance(db, Database):
                    raise HTTPException(503)
                actor = Actor(claims.subject)
                if not await verify_live_session(db, actor, claims.session_id):
                    raise HTTPException(401)
                scope["verified_actor"] = actor
                scope["verified_session"] = claims.session_id
            if self.actions is not None:
                admission = getattr(request.app.state, "admission", None)
                if not isinstance(admission, Admission):
                    raise HTTPException(503)
                await admission.admit(request, self.actions[key])
            data = await _body(request, allow_form=(key in WEB_FORM_ROUTES))
            delivered = False

            async def replay() -> Message:
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": data, "more_body": False}

            await self.app(scope, replay, respond)
        except ClientDisconnect:
            return
        except Exception as exc:
            if started:
                raise RuntimeError("response interrupted") from None
            await failure(exc, request_id)(scope, receive, respond)
        finally:
            LOG.info(
                json.dumps(
                    {
                        "request_id": str(request_id),
                        "user_id": None,
                        "circle_id": None,
                        "route": getattr(scope.get("route"), "path", None),
                        "latency_ms": round((time.monotonic() - start) * 1000, 3),
                        "status": status,
                    },
                    separators=(",", ":"),
                )
            )


def write_key(request: Request, idempotency_key: Annotated[str, Header(max_length=36)]) -> UUID:
    if len(request.headers.getlist("idempotency-key")) != 1:
        raise HTTPException(400)
    try:
        key = UUID(idempotency_key)
    except ValueError:
        raise HTTPException(422) from None
    if str(key) != idempotency_key.lower():
        raise HTTPException(422)
    return key


def require_current(expected: Resource, current: Resource) -> None:
    """Compare in the owning service transaction before a conditional write."""
    if expected.id != current.id or expected.version != current.version:
        raise HTTPException(409)
