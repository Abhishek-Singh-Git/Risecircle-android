"""Transactional email delivery port and configuration selector."""

from __future__ import annotations

import os
from typing import Protocol

from app.core.config import ConfigurationError, Environment, load_settings


class MailDeliveryError(RuntimeError):
    """Sanitized mail delivery failure without recipient or code details."""


class MailPort(Protocol):
    async def send_otp(self, recipient: str, code: str, purpose: str) -> None: ...


def build_mail_adapter() -> MailPort:
    settings = load_settings()
    mode = os.getenv(
        "MAIL_ADAPTER",
        "smtp" if settings.environment in {Environment.LOCAL, Environment.TEST} else "ses",
    )
    if mode == "smtp":
        if settings.environment not in {Environment.LOCAL, Environment.TEST}:
            raise ConfigurationError("SMTP adapter permitted only in local/test")
        from app.adapters.mail.smtp import SmtpMailAdapter

        host = os.getenv("MAIL_SMTP_HOST", "127.0.0.1")
        port = int(os.getenv("MAIL_SMTP_PORT", "1025"))
        sender = os.getenv("MAIL_FROM", "no-reply@risecircle.local")
        return SmtpMailAdapter(host=host, port=port, sender=sender)
    if mode == "ses":
        from app.adapters.mail.ses import SesMailAdapter

        region = os.getenv("AWS_REGION", "")
        sender = os.getenv("MAIL_FROM", "")
        if not region or not sender:
            raise ConfigurationError("SES adapter requires AWS_REGION and MAIL_FROM")
        return SesMailAdapter(region=region, sender=sender)
    if mode == "resend":
        from app.adapters.mail.resend import ResendMailAdapter

        api_key = (os.getenv("RESEND_API_KEY") or "").strip()
        sender = (os.getenv("MAIL_FROM") or "").strip()
        if not api_key or not sender:
            raise ConfigurationError("Resend adapter requires RESEND_API_KEY and MAIL_FROM")
        return ResendMailAdapter(api_key=api_key, sender=sender)
    raise ConfigurationError("invalid MAIL_ADAPTER")
