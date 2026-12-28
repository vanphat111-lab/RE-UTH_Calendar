"""payOS SDK with exactly one HTTP attempt per operation."""

from urllib.parse import urlsplit

import httpx
from payos import AsyncPayOS, ConnectionTimeoutError, PayOSError, TooManyRequestsError
from payos.types import CreatePaymentLinkRequest

from uth_core.modules.payments import PaymentError

REDIRECT = "https://t.me/uth_calendar_bot"


class PayOSGateway:
    def __init__(self, http: httpx.AsyncClient, client_id: str, api_key: str, checksum_key: str):
        self.sdk = AsyncPayOS(
            client_id=client_id,
            api_key=api_key,
            checksum_key=checksum_key,
            http_client=http,
            base_url="https://api-merchant.payos.vn",
            timeout=10,
            max_retries=0,
        )

    async def create(self, code: int, amount: int, description: str, expires: int) -> str:
        data = CreatePaymentLinkRequest(
            order_code=code,
            amount=amount,
            description=description,
            return_url=REDIRECT,
            cancel_url=REDIRECT,
            expired_at=expires,
        )
        try:
            link = await self.sdk.payment_requests.create(data)
            target = urlsplit(link.checkout_url)
            if (
                link.order_code != code
                or link.amount != amount
                or link.currency != "VND"
                or target.scheme != "https"
                or not target.hostname
                or target.username
            ):
                raise PaymentError("PAYOS_INVALID_RESPONSE")
            return link.checkout_url
        except (ConnectionTimeoutError, httpx.TimeoutException):
            raise PaymentError("PAYOS_CREATE_TIMEOUT", 504) from None
        except TooManyRequestsError:
            raise PaymentError("PAYOS_RATE_LIMITED", 429) from None
        except (PayOSError, httpx.HTTPError, ValueError, TypeError, AttributeError):
            raise PaymentError("PAYOS_CREATE_FAILED") from None

    async def status(self, code: int, amount: int) -> str:
        try:
            link = await self.sdk.payment_requests.get(code)
            if link.order_code != code or link.amount != amount:
                raise PaymentError("PAYOS_ORDER_MISMATCH")
            return link.status
        except (PayOSError, httpx.HTTPError, ValueError, TypeError, AttributeError):
            raise PaymentError("PAYOS_CHECK_FAILED") from None
