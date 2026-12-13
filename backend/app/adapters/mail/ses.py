"""AWS SESv2 adapter port backed by boto3."""

from __future__ import annotations

import asyncio
from typing import Any

import boto3  # type: ignore[import-untyped]

from app.adapters.mail.port import MailDeliveryError


class SesMailAdapter:
    def __init__(self, *, region: str, sender: str, client: Any = None) -> None:
        self.region = region
        self.sender = sender
        self._client = client

    async def send_otp(self, recipient: str, code: str, purpose: str) -> None:
        client = self._client or boto3.client("sesv2", region_name=self.region)

        def _send() -> None:
            client.send_email(
                FromEmailAddress=self.sender,
                Destination={"ToAddresses": [recipient]},
                Content={
                    "Simple": {
                        "Subject": {"Data": "RiseCircle verification code", "Charset": "UTF-8"},
                        "Body": {
                            "Text": {
                                "Data": (
                                    f"Your verification code ({purpose}) is: {code}\n"
                                    "It expires in 10 minutes."
                                ),
                                "Charset": "UTF-8",
                            }
                        },
                    }
                },
            )

        try:
            async with asyncio.timeout(10):
                await asyncio.to_thread(_send)
        except TimeoutError:
            raise
        except Exception:
            raise MailDeliveryError("ses delivery failed") from None
