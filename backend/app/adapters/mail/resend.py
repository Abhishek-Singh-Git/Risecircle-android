"""Resend HTTPS transactional email adapter backed by httpx."""

from __future__ import annotations

import httpx

from app.adapters.mail.port import MailDeliveryError

_RESEND_URL = "https://api.resend.com/emails"


class ResendMailAdapter:
    def __init__(
        self,
        *,
        api_key: str,
        sender: str,
        endpoint_url: str = _RESEND_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self.sender = sender
        self._endpoint_url = endpoint_url
        self._transport = transport

    async def send_otp(self, recipient: str, code: str, purpose: str) -> None:
        payload = {
            "from": self.sender,
            "to": [recipient],
            "subject": "RiseCircle verification code",
            "text": (f"Your verification code ({purpose}) is: {code}\nIt expires in 10 minutes."),
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=10.0, transport=self._transport) as client:
                resp = await client.post(self._endpoint_url, json=payload, headers=headers)
        except httpx.TimeoutException:
            raise TimeoutError("resend delivery timed out") from None
        except Exception:
            raise MailDeliveryError("resend delivery failed") from None
        if not 200 <= resp.status_code < 300:
            raise MailDeliveryError("resend delivery failed")
