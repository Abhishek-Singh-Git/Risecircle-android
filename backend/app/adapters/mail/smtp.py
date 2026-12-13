"""Local Mailpit SMTP adapter for isolated development and testing."""

from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage

from app.adapters.mail.port import MailDeliveryError


class SmtpMailAdapter:
    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 1025,
        sender: str = "no-reply@risecircle.local",
    ) -> None:
        self.host = host
        self.port = port
        self.sender = sender

    async def send_otp(self, recipient: str, code: str, purpose: str) -> None:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = recipient
        msg["Subject"] = "RiseCircle verification code"
        msg.set_content(f"Your verification code ({purpose}) is: {code}\nIt expires in 10 minutes.")

        def _send() -> None:
            with smtplib.SMTP(self.host, self.port, timeout=5) as smtp:
                smtp.send_message(msg)

        try:
            async with asyncio.timeout(10):
                await asyncio.to_thread(_send)
        except TimeoutError:
            raise
        except Exception:
            raise MailDeliveryError("smtp delivery failed") from None
