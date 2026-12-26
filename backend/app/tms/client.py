"""The only code that talks to the TMS."""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.tms.limiter import RateLimiter

log = logging.getLogger(__name__)

ACTIONS = ("reattempt", "address", "payment-mode", "rto", "opt-out")


class TmsError(Exception):
    pass


class TmsUnavailable(TmsError):
    """We got no usable answer. A write may or may not have happened."""


class TmsRejected(TmsError):
    """The TMS understood the request and refused it. Retrying will not help."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code


class TmsClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str,
        limiter: RateLimiter,
        *,
        timeout: float = 8,
        max_attempts: int = 4,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._http = http
        self._api_key = api_key
        self._limiter = limiter
        self._timeout = timeout
        self._max_attempts = max_attempts
        self._sleep = sleep

    async def list_ndrs(self, page: int, *, status: str = "open") -> dict[str, Any]:
        params = {"status": status, "page": page, "per_page": 50}
        return await self._request("GET", "/v1/ndr", params=params, urgent=False)

    async def find_ndrs(self, awb: str, *, urgent: bool = True) -> list[dict[str, Any]]:
        body = await self._request("GET", "/v1/ndr", params={"awb": awb}, urgent=urgent)
        return body["data"]

    async def get_shipment(
        self, awb: str, *, urgent: bool = True, problems: list[str] | None = None
    ) -> dict[str, Any]:
        return await self._request("GET", f"/v1/shipments/{awb}", urgent=urgent, problems=problems)

    async def check_pincode(self, pincode: str) -> dict[str, Any]:
        # Anything but ASCII digits reaches a different route in the TMS.
        if not (pincode.isascii() and pincode.isdigit() and len(pincode) == 6):
            return {"pincode": pincode, "valid": False, "serviceable": False}
        return await self._request("GET", f"/v1/pincodes/{pincode}")

    async def create_test_ndr(self, reason: str, language: str | None, name: str) -> dict[str, Any]:
        """Sandbox only. A retry may create a spare NDR, which does no harm."""
        body = {"reason_code": reason, "language": language, "customer_name": name}
        return await self._request("POST", "/v1/sandbox/ndr", json=body)

    async def register_webhook(self, url: str) -> dict[str, Any]:
        return await self._request("POST", "/v1/webhooks", json={"url": url}, urgent=False)

    async def write(
        self,
        awb: str,
        action: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str,
        problems: list[str] | None = None,
    ) -> dict[str, Any]:
        """Change a shipment. The key must be saved first and reused on every retry.

        Each failed try is added to `problems`, for the shipment's timeline.
        """
        if action not in ACTIONS:
            raise ValueError(f"Unknown TMS action: {action}")
        body = await self._request(
            "POST",
            f"/v1/shipments/{awb}/{action}",
            json=payload,
            headers={"Idempotency-Key": idempotency_key},
            problems=problems,
        )
        if body.get("awb") != awb:
            # The TMS answers a reused key with another shipment's result.
            raise TmsRejected(200, "WRONG_SHIPMENT", f"asked about {awb}, got another shipment")
        return body

    async def _request(
        self,
        method: str,
        path: str,
        *,
        urgent: bool = True,
        headers: dict | None = None,
        problems: list[str] | None = None,
        **kwargs,
    ) -> dict[str, Any]:
        headers = {**(headers or {}), "Authorization": f"Bearer {self._api_key}"}
        problem = ""
        for attempt in range(1, self._max_attempts + 1):
            await self._limiter.acquire(urgent=urgent)
            try:
                # httpx times each network step separately; this limits the whole request.
                async with asyncio.timeout(self._timeout):
                    response = await self._http.request(method, path, headers=headers, **kwargs)
                if response.status_code < 400:
                    return response.json()
                if response.status_code == 429:
                    problem = "rate limited"
                    self._limiter.pause(_retry_after(response))
                elif response.status_code >= 500:
                    problem = f"status {response.status_code}"
                else:
                    raise _rejection(response)
            except (httpx.TransportError, TimeoutError, ValueError) as exc:
                problem = type(exc).__name__
            if problems is not None:
                problems.append(problem)
            log.warning("TMS %s %s failed, attempt %d: %s", method, path, attempt, problem)
            if attempt < self._max_attempts and problem != "rate limited":
                await self._sleep(random.uniform(0.2, 0.5 * 2**attempt))
        raise TmsUnavailable(f"{method} {path}: {problem}")


def _retry_after(response: httpx.Response) -> float:
    try:
        return min(max(float(response.headers["retry-after"]), 0), 60)
    except (KeyError, ValueError):
        return 5


def _rejection(response: httpx.Response) -> TmsRejected:
    try:
        error = response.json()["error"]
        return TmsRejected(response.status_code, error["code"], error["message"])
    except (ValueError, KeyError, TypeError):
        return TmsRejected(response.status_code, "UNKNOWN", "unreadable error")
