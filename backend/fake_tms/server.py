"""Local copy of the Dellivery TMS sandbox with faults we can switch on.

Behaviour matches what we measured on the real sandbox (docs/tms-notes.md).
tests/test_tms_contract.py runs the same checks against both.
"""

import asyncio
import contextlib
import os
import random
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

IST = ZoneInfo("Asia/Kolkata")
RATE_LIMIT = 30
WINDOW_SECONDS = 60
MAX_PER_PAGE = 50
MIN_LINE1 = 5

CITIES = {"Mumbai": "400", "Delhi": "110", "Chennai": "600", "Lucknow": "226", "Pune": "411"}
SERVICEABLE_PREFIXES = {*CITIES.values(), "560", "500", "641", "800", "302"}
REASONS = {
    "CUSTOMER_NOT_REACHABLE": "Phone switched off, no answer at door",
    "ADDRESS_ISSUE": "Could not locate, landmark needed",
    "FUTURE_DELIVERY_REQUESTED": "Customer asked to come later",
    "CUSTOMER_REFUSED": "Refused at door",
    "COD_NOT_READY": "Customer did not have cash",
}


class Fault(BaseModel):
    """One planned failure.

    before: fail without doing the work. after: do the work, then lose the response.
    """

    kind: Literal["error", "hang", "rate_limit"]
    when: Literal["before", "after"] = "before"
    seconds: float = 60
    path_contains: str = ""
    writes_only: bool = False
    times: int = Field(default=1, ge=1)


@dataclass
class Tenant:
    ndrs: list[dict[str, Any]] = field(default_factory=list)
    shipments: dict[str, dict[str, Any]] = field(default_factory=dict)
    idempotency: dict[str, tuple[int, dict[str, Any]]] = field(default_factory=dict)
    window: int = 0
    calls_in_window: int = 0
    webhooks: list[str] = field(default_factory=list)


class TmsError(Exception):
    def __init__(
        self, status: int, code: str, message: str, retry_after: int | None = None
    ) -> None:
        self.status = status
        self.retry_after = retry_after
        self.body = {"error": {"code": code, "message": message}}


def rate_limited(retry_after: int) -> TmsError:
    return TmsError(429, "RATE_LIMITED", "Too many requests", retry_after)


def utc_text(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def pincode_info(pincode: str) -> dict[str, Any]:
    valid = len(pincode) == 6 and pincode.isascii() and pincode.isdigit()
    return {
        "pincode": pincode,
        "valid": valid,
        "serviceable": valid and pincode[:3] in SERVICEABLE_PREFIXES,
    }


def create_app(
    *,
    seed_count: int = 2000,
    error_rate: float = 0.0,
    rate_limit: int = RATE_LIMIT,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    dev_key: str | None = None,
    webhook_client: httpx.AsyncClient | None = None,
    webhook_drop_rate: float = 0.0,
) -> FastAPI:
    app = FastAPI(title="Fake Dellivery TMS")
    tenants: dict[str, Tenant] = {}
    faults: list[Fault] = []
    app.state.tenants = tenants
    app.state.faults = faults
    app.state.drop_webhooks = webhook_drop_rate
    # The real format is not documented, so this one is a guess. Tests replace it.
    app.state.webhook_body = lambda ndr: {"event": "ndr.created", "data": ndr}
    app.state.sending = set()

    async def send_webhook(url: str, ndr: dict[str, Any]) -> None:
        async with contextlib.AsyncExitStack() as stack:
            client = webhook_client or await stack.enter_async_context(httpx.AsyncClient())
            with contextlib.suppress(httpx.HTTPError):  # sent once, never repeated
                await client.post(url, json=app.state.webhook_body(ndr), timeout=5)

    def announce(tenant: Tenant, ndr: dict[str, Any]) -> None:
        for url in tenant.webhooks:
            if url and random.random() >= app.state.drop_webhooks:
                task = asyncio.create_task(send_webhook(url, ndr))
                app.state.sending.add(task)
                task.add_done_callback(app.state.sending.discard)

    def add_ndr(tenant: Tenant, ndr: dict[str, Any]) -> None:
        tenant.ndrs.append(ndr)
        tenant.shipments[ndr["awb"]] = {
            "awb": ndr["awb"],
            "brand": ndr["brand"],
            "status": "NDR",
            "payment_mode": ndr["payment_mode"],
            "cod_amount": ndr["cod_amount"],
            "address": dict(ndr["address"]),
            "next_attempt": None,
            "opted_out": False,
            "timeline": [
                {
                    "at": ndr["attempted_at"],
                    "event": "DELIVERY_FAILED",
                    "detail": ndr["reason_code"],
                }
            ],
        }

    def seed(tenant: Tenant, prefix: str) -> None:
        rng = random.Random(7)
        for i in range(seed_count):
            city = rng.choice(list(CITIES))
            reason = rng.choice(list(REASONS))
            add_ndr(
                tenant,
                {
                    "ndr_id": f"NDR{prefix}{i + 1:05}",
                    "awb": f"DLV{prefix}{100000 + i}",
                    "brand": rng.choice(["boAt", "Plum", "Snitch", "Wakefit", "Mamaearth"]),
                    "reason_code": reason,
                    "courier_remark": REASONS[reason],
                    "attempt_no": rng.choice([1, 2]),
                    "attempted_at": utc_text(now() - timedelta(minutes=rng.randint(1, 7200))),
                    "payment_mode": "COD",
                    "cod_amount": rng.choice([299, 599, 899, 1249]),
                    "customer": {
                        "name": f"Test Customer {i + 1}",
                        "phone": f"90000{i:05}",
                        "preferred_language": rng.choice(["en", "hi", "ta", None]),
                    },
                    "address": {
                        "line1": f"{rng.randint(1, 400)}, Test Road",
                        "city": city,
                        "pincode": f"{CITIES[city]}{rng.randint(1, 99):03}",
                    },
                    "items": [{"sku": f"SKU{1000 + i}", "name": "Kurta", "qty": 1}],
                },
            )

    def authenticate(request: Request) -> Tenant:
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if token not in tenants:
            raise TmsError(401, "UNAUTHORIZED", "Missing or invalid API key")
        return tenants[token]

    def check_rate(tenant: Tenant) -> None:
        # The real limit resets at the start of each clock minute.
        window, elapsed = divmod(now().timestamp(), WINDOW_SECONDS)
        if window != tenant.window:
            tenant.window, tenant.calls_in_window = int(window), 0
        if tenant.calls_in_window >= rate_limit:
            raise rate_limited(WINDOW_SECONDS - int(elapsed))
        tenant.calls_in_window += 1

    def take_fault(request: Request) -> Fault | None:
        for fault in faults:
            if fault.path_contains not in request.url.path:
                continue
            if fault.writes_only and request.method != "POST":
                continue
            fault.times -= 1
            if fault.times == 0:
                faults.remove(fault)
            return fault
        if random.random() < error_rate:
            return Fault(kind="error")
        return None

    async def fail(fault: Fault) -> None:
        if fault.kind == "rate_limit":
            raise rate_limited(1)
        if fault.kind == "hang":
            await asyncio.sleep(fault.seconds)
        raise TmsError(500, "INTERNAL", "Upstream timeout")

    async def handle(request: Request, work: Callable[[Tenant], tuple[int, dict[str, Any]]]):
        """Shared path for every authenticated call: auth, limit, faults, work."""
        tenant = authenticate(request)
        check_rate(tenant)
        fault = take_fault(request)
        if fault and fault.when == "before":
            await fail(fault)
        status, body = work(tenant)
        if fault:
            await fail(fault)
        return JSONResponse(body, status_code=status)

    @app.exception_handler(TmsError)
    async def on_tms_error(_: Request, exc: TmsError) -> JSONResponse:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        return JSONResponse(exc.body, status_code=exc.status, headers=headers)

    # Test controls. The real TMS has no such routes.
    @app.post("/_fake/faults", status_code=204)
    async def add_fault(fault: Fault) -> None:
        faults.append(fault)

    @app.delete("/_fake/faults", status_code=204)
    async def clear_faults() -> None:
        faults.clear()

    @app.post("/v1/sandbox/tenants", status_code=201)
    async def create_tenant() -> dict[str, Any]:
        key = f"tms_{secrets.token_hex(16)}"
        tenants[key] = Tenant()
        seed(tenants[key], secrets.token_hex(2).upper())
        return {
            "tenant_id": f"t{secrets.token_hex(4)}",
            "api_key": key,
            "ndr_events": seed_count,
        }

    @app.post("/v1/sandbox/ndr")
    async def create_ndr(request: Request):
        body = await request.json()

        def work(tenant: Tenant):
            suffix = secrets.token_hex(4).upper()
            ndr = {
                "ndr_id": f"NDRS{suffix}",
                "awb": f"DLVS{suffix}",
                "brand": "Wakefit",
                # The real sandbox accepts any reason and always uses this remark.
                "reason_code": body.get("reason_code", "CUSTOMER_NOT_REACHABLE"),
                "courier_remark": "Phone switched off, no answer at door",
                "attempt_no": 2,
                "attempted_at": utc_text(now()),
                "payment_mode": "COD",
                "cod_amount": 399,
                "customer": {
                    "name": body.get("customer_name", "Test Customer"),
                    # Every fresh NDR shares one phone, as in the real sandbox.
                    "phone": "9000000000",
                    "preferred_language": body.get("language"),
                },
                "address": {"line1": "108, Civil Lines", "city": "Mumbai", "pincode": "400013"},
                "items": [{"sku": "SKU8413", "name": "Kurta", "qty": 1}],
            }
            add_ndr(tenant, ndr)
            announce(tenant, ndr)
            return 201, ndr

        return await handle(request, work)

    def ndr_is_open(tenant: Tenant, ndr: dict[str, Any]) -> bool:
        return tenant.shipments[ndr["awb"]]["status"] == "NDR"

    @app.get("/v1/ndr")
    async def list_ndrs(
        request: Request,
        status: str | None = None,
        awb: str | None = None,
        page: int = 1,
        per_page: int = 50,
    ):
        def work(tenant: Tenant):
            rows = [n for n in tenant.ndrs if awb is None or n["awb"] == awb]
            if awb is not None:
                items = [
                    {**n, "status": "open" if ndr_is_open(tenant, n) else "closed"} for n in rows
                ]
                return 200, {
                    "data": items,
                    "page": 1,
                    "per_page": 1,
                    "total": len(items),
                    "next_page": None,
                }
            if status in ("open", "closed"):
                rows = [n for n in rows if ndr_is_open(tenant, n) == (status == "open")]
            size = max(1, min(per_page, MAX_PER_PAGE))
            start = (page - 1) * size
            return 200, {
                "data": rows[start : start + size],
                "page": page,
                "per_page": size,
                "total": len(rows),
                "next_page": page + 1 if start + size < len(rows) else None,
            }

        return await handle(request, work)

    def find(tenant: Tenant, awb: str) -> dict[str, Any]:
        if awb not in tenant.shipments:
            raise TmsError(404, "NOT_FOUND", "No such shipment")
        return tenant.shipments[awb]

    @app.get("/v1/shipments/{awb}")
    async def get_shipment(request: Request, awb: str):
        return await handle(request, lambda tenant: (200, find(tenant, awb)))

    @app.get("/v1/pincodes/{pincode}")
    async def get_pincode(request: Request, pincode: str):
        def work(_: Tenant):
            if not pincode.isdigit():
                raise TmsError(404, "NOT_FOUND", "No such route")
            return 200, pincode_info(pincode)

        return await handle(request, work)

    @app.post("/v1/webhooks")
    async def add_webhook(request: Request):
        body = await request.json()

        def work(tenant: Tenant):
            tenant.webhooks.append(body.get("url", ""))
            return 200, body

        return await handle(request, work)

    def reattempt(ship: dict[str, Any], body: dict[str, Any]) -> tuple[str, str]:
        today = now().astimezone(IST).date()
        last = today + timedelta(days=3)
        try:
            day = date.fromisoformat(str(body.get("date")))
        except ValueError:
            day = None
        if day is None or not today <= day <= last:
            raise TmsError(422, "BAD_DATE", f"date must be between {today} and {last}")
        if day.weekday() == 6:
            raise TmsError(422, "SUNDAY", "No deliveries on Sunday")
        slot = body.get("slot")
        if slot not in ("morning", "afternoon", "evening"):
            raise TmsError(422, "BAD_SLOT", "slot must be morning, afternoon or evening")
        ship["next_attempt"] = {"date": day.isoformat(), "slot": slot}
        ship["status"] = "REATTEMPT_SCHEDULED"
        note = f": {body['note']}" if body.get("note") else ""
        return "REATTEMPT_SCHEDULED", f"{day} {slot}{note}"

    def update_address(ship: dict[str, Any], body: dict[str, Any]) -> tuple[str, str]:
        if len(body.get("line1") or "") < MIN_LINE1:
            raise TmsError(422, "BAD_ADDRESS", "line1 is required")
        info = pincode_info(str(body.get("pincode")))
        if not info["valid"]:
            raise TmsError(422, "BAD_PINCODE", "pincode must be 6 digits")
        if not info["serviceable"]:
            raise TmsError(422, "NOT_SERVICEABLE", "We do not deliver to this pincode")
        fields = ("line1", "landmark", "city", "pincode")
        ship["address"] = {k: body[k] for k in fields if body.get(k)}
        return "ADDRESS_UPDATED", f"{body['line1']}, {body['pincode']}"

    def switch_payment(ship: dict[str, Any], body: dict[str, Any]) -> tuple[str, str]:
        if body.get("mode") != "prepaid":
            raise TmsError(422, "BAD_MODE", "Only prepaid is supported")
        ship["payment_mode"] = "PREPAID_PENDING"
        ship["payment_link"] = f"https://pay.dellivery.example/{ship['awb']}"
        return "PAYMENT_LINK_SENT", ship["payment_link"]

    def confirm_rto(ship: dict[str, Any], body: dict[str, Any]) -> tuple[str, str]:
        ship["status"] = "RTO_CONFIRMED"
        return "RTO_CONFIRMED", body.get("reason", "")

    def opt_out(ship: dict[str, Any], _: dict[str, Any]) -> tuple[str, str]:
        ship["opted_out"] = True
        return "CUSTOMER_OPTED_OUT", ""

    actions = {
        "reattempt": reattempt,
        "address": update_address,
        "payment-mode": switch_payment,
        "rto": confirm_rto,
        "opt-out": opt_out,
    }

    @app.post("/v1/shipments/{awb}/{action}")
    async def write(request: Request, awb: str, action: str):
        body = await request.json()
        key = request.headers.get("idempotency-key")

        def work(tenant: Tenant):
            # The real TMS looks up the key alone, even for another shipment or action.
            if key and key in tenant.idempotency:
                return tenant.idempotency[key]
            if action not in actions:
                raise TmsError(404, "NOT_FOUND", "No such route")
            ship = find(tenant, awb)
            if ship["opted_out"] and action != "opt-out":
                raise TmsError(409, "OPTED_OUT", "Customer opted out of messages")
            event, detail = actions[action](ship, body)
            ship["timeline"].append({"at": utc_text(now()), "event": event, "detail": detail})
            result = {
                "awb": awb,
                "status": ship["status"],
                "next_attempt": ship["next_attempt"],
                "address": ship["address"],
                "payment_mode": ship["payment_mode"],
                "payment_link": ship.get("payment_link"),
                "opted_out": ship["opted_out"],
            }
            if key:
                tenant.idempotency[key] = (200, result)
            return 200, result

        return await handle(request, work)

    if dev_key:
        # A fixed key and fixed shipment numbers, so restarts do not confuse local work.
        tenants[dev_key] = Tenant()
        seed(tenants[dev_key], "DEV")
    return app


app = create_app(
    error_rate=float(os.environ.get("FAKE_TMS_ERROR_RATE", "0")),
    dev_key=os.environ.get("FAKE_TMS_DEV_KEY"),
    webhook_drop_rate=float(os.environ.get("FAKE_TMS_WEBHOOK_DROP_RATE", "0")),
)
