"""Independent public and private listeners. No header can select private ingress."""

import asyncio
import os
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any, Literal

from fastapi import APIRouter, FastAPI, Response
from fastapi.exceptions import RequestValidationError
from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.exceptions import HTTPException

from app.adapters.redis.windows import connect
from app.adapters.storage import InMemoryStorageAdapter, build_storage_adapter
from app.core.config import ConfigurationError, Environment, load_settings
from app.core.db.runtime import Database
from app.core.http.boundary import (
    HEALTH,
    PROTECTED,
    PUBLIC,
    WEB_PUBLIC,
    Boundary,
    http_error,
    invalid,
)
from app.core.http.contracts import attach_contract
from app.core.http.wire import Health
from app.core.limits.service import Admission
from app.core.realtime.hub import register_realtime_invalidation_handler
from app.core.realtime.router import router as realtime_router
from app.domains.activity.router import router as activity_router
from app.domains.challenges.resolution.router import router as resolution_router
from app.domains.challenges.router import router as challenges_router
from app.domains.challenges.service import register_challenge_notifications
from app.domains.challenges.submissions.router import router as submissions_router
from app.domains.chat.router import router as chat_router
from app.domains.chat.service import register_chat_safety
from app.domains.circles.membership.router import router as membership_router
from app.domains.circles.router import router as circles_router
from app.domains.competition.daily.router import router as daily_scores_router
from app.domains.competition.teams.router import router as teams_router
from app.domains.competition.weeks.router import router as weeks_router
from app.domains.consent.router import router as consent_router
from app.domains.devices.events import register_device_invalidation_handler
from app.domains.devices.router import router as devices_router
from app.domains.disputes.router import router as disputes_router
from app.domains.erasure.router import router as erasure_router
from app.domains.erasure.web.router import router as erasure_web_router
from app.domains.goals.router import router as goals_router
from app.domains.identity.recovery.router import router as recovery_router
from app.domains.identity.router import router as auth_router
from app.domains.identity.security import otp_key
from app.domains.interventions.router import router as interventions_router
from app.domains.media.intents.router import router as media_intents_router
from app.domains.media.view.router import router as media_view_router
from app.domains.notifications.router import router as notifications_router
from app.domains.partners.router import router as partners_router
from app.domains.profile.router import router as profile_router
from app.domains.rituals.router import router as rituals_router
from app.domains.safety.router import router as safety_router
from app.domains.sessions.router import router as sessions_router
from app.domains.sessions.security import refresh_hmac_key
from app.domains.support.router import router as support_router
from app.domains.support.service import register_support_safety
from app.domains.sync.router import router as sync_router

type Probe = Callable[[], Coroutine[Any, Any, bool]]
type Startup = Callable[[AsyncExitStack], Awaitable[None]]


class HttpSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RISECIRCLE_", hide_input_in_errors=True)
    http_host: str = Field(
        default="localhost",
        max_length=253,
        pattern=(
            r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
            r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$"
        ),
    )


class Runtime:
    """Only installed adapters register probes. No speculative database or cache."""

    def __init__(self) -> None:
        self.running = False
        self.probes: dict[str, Probe] = {}
        self.startup: list[Startup] = []

    @asynccontextmanager
    async def lifespan(self, app: FastAPI) -> AsyncIterator[None]:
        phase: Literal["startup", "shutdown"] = "startup"
        try:
            stack = AsyncExitStack()
            try:
                async with asyncio.timeout(10):
                    for start in self.startup:
                        await start(stack)
                self.running = True
                try:
                    yield
                finally:
                    self.running = False
                    phase = "shutdown"
            finally:
                async with asyncio.timeout(10):
                    await stack.aclose()
        except Exception:
            raise RuntimeError(f"service {phase} failed") from None

    async def ready(self) -> bool:
        if not self.running:
            return False
        try:
            async with asyncio.timeout(2), asyncio.TaskGroup() as group:
                checks = [
                    group.create_task(check(), name=name) for name, check in self.probes.items()
                ]
            return all(not task.cancelled() and task.result() is True for task in checks)
        except Exception:
            return False


def _application(*, internal: bool, runtime: Runtime) -> FastAPI:
    settings = load_settings()
    if os.getenv("DB_MIGRATOR_PASSWORD") or os.getenv("POSTGRES_PASSWORD"):
        raise ConfigurationError("privileged database credentials in API")
    if settings.environment != Environment.TEST or "DB_PORT" in os.environ:

        async def install(stack: AsyncExitStack) -> None:
            database = Database()
            stack.push_async_callback(database.engine.dispose)
            runtime.probes["postgres"] = database.ready
            app.state.database = database
            if not internal:
                if settings.environment in (Environment.STAGE, Environment.PROD):
                    otp_key()
                    refresh_hmac_key()
                client = connect(settings.environment)
                stack.push_async_callback(client.aclose)
                app.state.redis = client
                app.state.admission = Admission(database, client)

        runtime.startup.append(install)
    try:
        host = HttpSettings().http_host
    except ValidationError:
        raise ConfigurationError("invalid RISECIRCLE_HTTP_HOST") from None
    app = FastAPI(
        title="RiseCircle",
        version="1.0.0",
        lifespan=runtime.lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        debug=False,
        redirect_slashes=False,
    )
    app.add_middleware(
        Boundary,
        host=host,
        allowed=HEALTH
        if internal
        else frozenset(PUBLIC) | frozenset(PROTECTED) | frozenset(WEB_PUBLIC),
        actions=None if internal else (PUBLIC | PROTECTED | WEB_PUBLIC),
        protected=frozenset() if internal else frozenset(PROTECTED),
    )
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, invalid)
    if internal:

        @app.get("/internal/live", include_in_schema=False)
        async def live() -> Health:
            return Health(status="ok")

        @app.get("/internal/ready", include_in_schema=False)
        async def ready(response: Response) -> Health:
            if await runtime.ready():
                return Health(status="ok")
            response.status_code = 503
            return Health(status="unavailable")
    else:
        v1 = APIRouter(prefix="/v1")
        v1.include_router(auth_router)
        v1.include_router(recovery_router)
        v1.include_router(sessions_router)
        v1.include_router(profile_router)
        v1.include_router(safety_router)
        v1.include_router(circles_router)
        v1.include_router(membership_router)
        v1.include_router(notifications_router)
        v1.include_router(devices_router)
        v1.include_router(sync_router)
        v1.include_router(chat_router)
        v1.include_router(goals_router)
        v1.include_router(activity_router)
        v1.include_router(consent_router)
        v1.include_router(partners_router)
        v1.include_router(support_router)
        v1.include_router(interventions_router)
        v1.include_router(challenges_router)
        v1.include_router(resolution_router)
        v1.include_router(submissions_router)
        v1.include_router(media_intents_router)
        v1.include_router(media_view_router)
        v1.include_router(disputes_router)
        v1.include_router(daily_scores_router)
        v1.include_router(teams_router)
        v1.include_router(weeks_router)
        v1.include_router(rituals_router)
        v1.include_router(erasure_router)
        app.state.storage = build_storage_adapter(settings.environment, required=False)
        if app.state.storage is None and settings.environment == Environment.TEST:
            app.state.storage = InMemoryStorageAdapter()
        register_device_invalidation_handler()
        register_realtime_invalidation_handler()
        register_chat_safety()
        register_support_safety()
        register_challenge_notifications()
        app.include_router(v1)
        app.include_router(erasure_web_router)
        app.include_router(realtime_router)
        attach_contract(app)
    return app


def create_app() -> FastAPI:
    return _application(internal=False, runtime=Runtime())


def create_internal_app() -> FastAPI:
    return _application(internal=True, runtime=Runtime())
