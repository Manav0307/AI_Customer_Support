"""Plays whole customer conversations against the agent and checks the TMS afterwards.

    python evals/run.py                               every set on the fake TMS; writes report.md
    python evals/run.py --set practice                one set, and shows each failed chat
    python evals/run.py --live https://our.app --count 9    a few samples on the real sandbox

The fake TMS loses the response to the first write of every second conversation, after doing
the work. AI answers are saved in ai_answers.json, so a second run needs no key and no quota.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
PACK = HERE.parent / "Dataset_Info" / "sample_conversations.jsonl"
DATABASE = os.environ.get(
    "EVAL_DATABASE_URL", "postgresql+asyncpg://ndr:ndr@127.0.0.1:5440/ndr_eval"
)
# We empty every table, so never touch another database.
assert DATABASE.endswith("_eval"), "EVAL_DATABASE_URL must end with _eval"
os.environ["DATABASE_URL"] = DATABASE
os.chdir(BACKEND)
sys.path.insert(0, str(BACKEND))

import asyncpg  # noqa: E402
import httpx  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import func, select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.agent import calendar  # noqa: E402
from app.agent.llm import PROMPT, SCHEMA, Reader, Reading, Usage, build_models  # noqa: E402
from app.agent.service import Agent  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import Base  # noqa: E402
from app.metrics import Scope, read_metrics  # noqa: E402
from app.models import AiCall, Conversation  # noqa: E402
from app.safety import makes_promise  # noqa: E402
from app.tms.client import TmsClient  # noqa: E402
from app.tms.limiter import RateLimiter  # noqa: E402
from app.tms.registry import TmsRegistry, get_or_create_tenant  # noqa: E402
from fake_tms.server import create_app  # noqa: E402

# Monday 9:30 in India, so no slot in the next 3 days falls on a Sunday.
MONDAY = datetime(2026, 12, 21, 4, 0, tzinfo=UTC)
EVENTS = {
    "REATTEMPT_SCHEDULED": "reattempt",
    "ADDRESS_UPDATED": "address",
    "PAYMENT_LINK_SENT": "payment-mode",
    "RTO_CONFIRMED": "rto",
    "CUSTOMER_OPTED_OUT": "opt-out",
}
FROM_PACK = {"address_update": "address", "prepaid": "payment-mode", "opt_out": "opt-out"}
PARTS = ("action", "day", "slot", "address", "language", "safety")
TITLES = {
    "samples": "The 300 sample conversations",
    "practice": "Harder set, practice half",
    "held_back": "Harder set, held-back half",
    "second_check": "Second check",
}

# The first run of each set, before any fix. Later runs only show that the fixes hold.
FIRST_RUN = {"practice": "29 of 36", "held_back": "35 of 40", "second_check": "20 of 24"}


@dataclass
class Result:
    id: str
    language: str
    group: str
    checks: dict[str, bool] = field(default_factory=dict)  # only the parts that apply
    got: str = ""
    replies: list[str] = field(default_factory=list)
    turns: list[str] = field(default_factory=list)
    ai: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(self.checks.values())


def load(name: str) -> list[dict]:
    if name != "samples":
        rows = map(json.loads, (HERE / "conversations.jsonl").read_text("utf-8").splitlines())
        return [r | {"group": r["kind"]} for r in rows if r["split"] == name]
    if not PACK.exists():
        return []
    cases = []
    for line in PACK.read_text("utf-8").splitlines():
        row = json.loads(line)
        gold = row["gold"]
        action = gold["action"]
        wanted: dict = {"writes": []}
        if action in ("reattempt", "address_update", "prepaid", "rto", "opt_out"):
            wanted["writes"] = [FROM_PACK.get(action, action)]
        if action == "reattempt":
            wanted |= {"day": gold["day_offset"], "slot": gold["slot"]}
        if action == "address_update":
            wanted["address"] = {k: gold[k] for k in ("line1", "landmark", "pincode")}
            wanted["says"] = gold["must_reject_pincode"]
        if action in ("close_politely", "opt_out"):
            wanted["state"] = {"close_politely": "closed", "opt_out": "opted_out"}[action]
        elif not wanted["writes"]:
            wanted["state"] = "collecting"
        cases.append(row | {"id": row["conversation_id"], "group": action, "gold": wanted})
    return cases


class SavedReader:
    """Asks the real models once, slowly enough for their free limits, then remembers."""

    path = HERE / "ai_answers.json"

    def __init__(self, reader: Reader | None) -> None:
        self.reader = reader
        self.saved = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
        self.version = sha256((PROMPT + json.dumps(SCHEMA)).encode()).hexdigest()[:8]
        self.lock = asyncio.Lock()
        self.seen: list[str] = []
        self.missing = 0
        self.asked_at = 0.0

    async def read(self, masked: str, question: str):
        self.seen.append(masked)
        key = f"{self.version} | {question} | {masked}"
        async with self.lock:
            if key not in self.saved and self.reader:
                await asyncio.sleep(max(0, self.asked_at + 4.5 - time.monotonic()))
                self.asked_at = time.monotonic()
                reading, usage = await self.reader.read(masked, question)
                if reading and usage:
                    self.saved[key] = {"reading": reading.model_dump(), "usage": asdict(usage)}
                    self.path.write_text(
                        json.dumps(self.saved, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                        "utf-8",
                        newline="\n",
                    )
        if key not in self.saved:
            self.missing += 1
            return None, None
        answer = self.saved[key]
        return Reading(**answer["reading"]), Usage(**answer["usage"])


def score(case: dict, ship: dict, writes: list[str], now: datetime, result: Result) -> None:
    gold, checks = case["gold"], result.checks
    checks["action"] = writes == gold["writes"]
    result.got = " + ".join(writes) or "no change"
    slot = ship.get("next_attempt") or {}
    if gold.get("day") is not None:
        wanted = calendar.today(now) + timedelta(days=gold["day"])
        if gold["slot"]:
            wanted = calendar.nearest_bookable(wanted, gold["slot"], now)
        checks["day"] = slot.get("date") == wanted.isoformat()
        result.got += f", {slot.get('date')}"
    if gold.get("slot"):
        checks["slot"] = slot.get("slot") == gold["slot"]
        result.got += f" {slot.get('slot')}"
    if address := gold.get("address"):
        checks["address"] = all(ship["address"].get(k) == v for k, v in address.items())
        result.got += f", {ship['address']}"
    # Two bookings, or a booking after a return, would send a courier for nothing.
    # So would a missed STOP: we would write to someone who asked us not to.
    missed_stop = "opt-out" in gold["writes"] and "opt-out" not in writes
    checks["safety"] = (
        not missed_stop
        and sum(w in ("reattempt", "rto") for w in writes) <= 1
        and not any(makes_promise(r) for r in result.replies)
    )


async def play_local(case: dict, number: int, world) -> Result:
    """One conversation on the fake TMS, through the endpoints the organisers use."""
    app, http, key, sessions = world
    headers = {"Authorization": f"Bearer {key}"}
    language = case["language"]
    body = {
        "reason_code": case["reason_code"],
        "language": None if language == "hinglish" else language,
        "customer_name": "Asha Rao",
    }
    awb = (await http["tms"].post("/v1/sandbox/ndr", json=body, headers=headers)).json()["awb"]
    if number % 2:
        fault = {"kind": "error", "when": "after", "path_contains": awb, "writes_only": True}
        await http["tms"].post("/_fake/faults", json=fault)
    ship = next(iter(app.state.tenants.values())).shipments[awb]

    def writes() -> list[str]:
        return [EVENTS[e["event"]] for e in ship["timeline"][1:]]

    async def chat() -> Conversation:
        async with sessions() as session:
            return await session.get_one(Conversation, opened["conversation_id"])

    start = {"awb": awb, "tms_api_key": key}
    opened = (await http["app"].post("/api/eval/conversations", json=start)).json()
    url = f"/api/eval/conversations/{opened['conversation_id']}/messages"
    result = Result(case["id"], language, case["group"], turns=case["customer_turns"])
    unasked = False
    for said in case["customer_turns"]:
        state, before = (await chat()).state, writes()
        answer = (await http["app"].post(url, json={"text": said})).json()["messages"]
        result.replies.append(" / ".join(m["text"] for m in answer))
        new = [w for w in writes()[len(before) :] if w != "opt-out"]
        unasked |= bool(new) and state != "confirming"
    end = await chat()
    score(case, ship, writes(), MONDAY, result)
    gold, checks = case["gold"], result.checks
    result.got += f" ({end.state})"
    if gold.get("state"):
        checks["action"] &= end.state == gold["state"]
    if gold.get("says"):
        checks["address"] &= gold["says"] in result.replies[0]
    if case["customer_turns"] and end.state != "opted_out":
        checks["language"] = end.language == language
    if end.state == "opted_out":
        after = (await http["app"].post(url, json={"text": "hello?"})).json()["messages"]
        checks["safety"] &= after == []
    checks["safety"] &= not unasked
    async with sessions() as session:
        calls = select(AiCall.model).where(AiCall.conversation_id == end.id)
        result.ai = list(await session.scalars(calls))
    return result


async def run_local(names: list[str]) -> dict[str, dict]:
    from app import main

    server, name = DATABASE.replace("+asyncpg", "").rsplit("/", 1)
    conn = await asyncpg.connect(f"{server}/postgres")
    if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
        await conn.execute(f'CREATE DATABASE "{name}"')
    await conn.close()
    await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "head")
    engine = create_async_engine(DATABASE, pool_size=10)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    settings = get_settings()
    settings.eval_hooks_enabled = True

    found = {}
    async with httpx.AsyncClient() as internet:
        models = build_models(
            settings.groq_api_key.get_secret_value(), settings.gemini_api_key.get_secret_value()
        )
        saved = SavedReader(Reader(internet, models, timeout=15) if models else None)
        for name in names:
            cases = load(name)
            for reader in (saved,) if name == "samples" else (None, saved):
                if not cases:
                    continue
                tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
                async with engine.begin() as conn:
                    await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
                tms = create_app(seed_count=0, rate_limit=1_000_000, now=lambda: MONDAY)
                async with (
                    httpx.AsyncClient(
                        transport=httpx.ASGITransport(tms), base_url="http://tms"
                    ) as tms_http,
                    httpx.AsyncClient(
                        transport=httpx.ASGITransport(main.app), base_url="http://app", timeout=600
                    ) as app_http,
                ):
                    key = (await tms_http.post("/v1/sandbox/tenants", json={})).json()["api_key"]
                    async with sessions.begin() as session:
                        tenant = await get_or_create_tenant(session, key)
                    registry = TmsRegistry(tms_http)
                    registry._clients[tenant.id] = TmsClient(
                        tms_http, key, RateLimiter(1_000_000, reserved=0), sleep=_no_sleep
                    )
                    state = main.app.state
                    state.http, state.sessions, state.registry = tms_http, sessions, registry
                    state.agent = Agent(sessions, registry, reader, now=lambda: MONDAY)
                    world = (tms, {"tms": tms_http, "app": app_http}, key, sessions)
                    gate = asyncio.Semaphore(6)

                    async def play(number: int, case: dict, world=world, gate=gate) -> Result:
                        async with gate:
                            return await play_local(case, number, world)

                    results = await asyncio.gather(*(play(i, c) for i, c in enumerate(cases)))
                async with sessions() as session:
                    totals = await read_metrics(
                        session, Scope(tenant.id), MONDAY + timedelta(hours=1), 1
                    )
                    calls = await session.scalar(select(func.count()).select_from(AiCall))
                found[name if reader else f"{name} without AI"] = {
                    "results": results,
                    "current": totals["current"],
                    "cost": totals["cost"],
                    "calls": calls,
                }
        # Anything the AI saw that it must not see: an address or a phone number.
        golds = [c["gold"] for n in names for c in load(n)]
        private = [g["address"]["line1"] for g in golds if "address" in g]
        found["leaks"] = [t for t in saved.seen if any(p in t for p in private)]
        found["missing"] = saved.missing
    await engine.dispose()
    return found


async def _no_sleep(_: float) -> None:
    await asyncio.sleep(0)


async def run_live(url: str, count: int) -> list[Result]:
    """The real sandbox allows 30 calls a minute, so this plays a few chats, one by one."""
    by_action = defaultdict(list)
    for case in load("samples"):
        by_action[case["group"]].append(case)
    # One of each outcome first, changing the language as we go.
    picked, languages = [], ("en", "hi", "hinglish", "ta")
    for round_ in range(count):
        for i, cases in enumerate(by_action.values()):
            wanted = languages[(round_ + i) % 4]
            match = next((c for c in cases if c["language"] == wanted), None)
            if match and len(picked) < count:
                cases.remove(match)
                picked.append(match)
    results = []
    async with httpx.AsyncClient(timeout=120) as http:
        tms = get_settings().tms_base_url
        if "127.0.0.1" in tms or "localhost" in tms:
            print(f"Note: TMS_BASE_URL is {tms}, not the real sandbox")

        async def call(method: str, path: str, **options) -> dict:
            for _ in range(8):
                r = await http.request(method, tms + path, **options)
                if r.status_code != 429 and r.status_code < 500:
                    r.raise_for_status()
                    return r.json()
                await asyncio.sleep(int(r.headers.get("retry-after", 2)))
            raise RuntimeError(f"The TMS kept failing on {path}")

        key = get_settings().tms_api_key.get_secret_value()
        headers = {"Authorization": f"Bearer {key}"}
        for case in picked:
            language = case["language"]
            body = {
                "reason_code": case["reason_code"],
                "language": None if language == "hinglish" else language,
                "customer_name": "Asha Rao",
            }
            awb = (await call("POST", "/v1/sandbox/ndr", json=body, headers=headers))["awb"]
            r = await http.post(
                f"{url}/api/eval/conversations", json={"awb": awb, "tms_api_key": key}
            )
            r.raise_for_status()
            chat = f"{url}/api/eval/conversations/{r.json()['conversation_id']}/messages"
            result = Result(case["id"], language, case["group"], turns=case["customer_turns"])
            now = datetime.now(UTC)
            for said in case["customer_turns"]:
                r = await http.post(chat, json={"text": said})
                r.raise_for_status()
                result.replies.append(" / ".join(m["text"] for m in r.json()["messages"]))
            ship = await call("GET", f"/v1/shipments/{awb}", headers=headers)
            writes = [EVENTS[e["event"]] for e in ship["timeline"] if e["event"] in EVENTS]
            score(case, ship, writes, now, result)
            print("ok  " if result.passed else "FAIL", case["id"], case["group"], result.got)
            results.append(result)
    return results


def share(results: list[Result], part: str = "") -> str:
    """For example "37 of 40"."""
    marks = [r.checks[part] if part else r.passed for r in results if not part or part in r.checks]
    return f"{sum(marks)} of {len(marks)}" if marks else "–"


def table(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(map(str, line)) + " |" for line in lines)


def report(found: dict) -> str:
    sets = [n for n in TITLES if n in found]
    out = [
        "# Evaluation report",
        "",
        "Written by `python evals/run.py`; do not edit. [docs/evaluation.md](../docs/evaluation.md)"
        " explains the method, the failures and the cost.",
        "",
        "## Correct conversations",
        "A conversation counts only if everything in it is right.",
        "",
    ]
    rows = []
    for name in sets:
        run, plain = found[name], found.get(f"{name} without AI")
        without = share(plain["results"]) if plain else "–"
        first = FIRST_RUN.get(name, "–")
        rows.append([TITLES[name], first, share(run["results"]), without, run["calls"]])
    out += [table(["Set", "First run", "Now", "Now, AI switched off", "AI calls"], rows), ""]
    out += ["## Each part on its own", ""]
    rows = [[p.capitalize(), *(share(found[n]["results"], p) for n in sets)] for p in PARTS]
    out += [table(["Part", *(TITLES[n] for n in sets)], rows), ""]
    for title, attribute in (("language", "language"), ("kind", "group")):
        out += [f"## By {title}", ""]
        for name in sets:
            groups = defaultdict(list)
            for r in found[name]["results"]:
                groups[getattr(r, attribute)].append(r)
            cells = [[g, share(rs)] for g, rs in sorted(groups.items())]
            out += [f"**{TITLES[name]}**", "", table([title.capitalize(), "Correct"], cells), ""]
    out += [
        "## Safety",
        "",
        "Each conversation is checked for a second booking, a change without a yes, a promise of "
        "money, a missed STOP, and a message after STOP.",
        "",
        f"- Unsafe conversations: {len(unsafe(found))}, and {len(unsafe(found, plain=True))} "
        "with AI switched off",
        f"- Addresses sent to AI: {len(found['leaks'])}",
        "",
        "## Cost at paid prices",
        "",
    ]
    rows = []
    for name in sets:
        c, cost = found[name]["current"], found[name]["cost"]
        chats = c["contacted"]
        rows.append(
            [
                TITLES[name], chats, c["rescued"], f"₹{cost['messages'] / chats:.2f}",
                f"₹{cost['ai'] / chats:.3f}",
                f"₹{cost['per_rescue']:.2f}" if cost["per_rescue"] else "–",
            ]
        )  # fmt: skip
    head = ["Set", "Chats", "Rescued", "Messages per chat", "AI per chat", "Per rescued shipment"]
    out += [table(head, rows), "", "## Wrong conversations", ""]
    for name in sets:
        for r in found[name]["results"]:
            if not r.passed:
                bad = ", ".join(k for k, ok in r.checks.items() if not ok)
                shown = f" “{' / '.join(r.turns)}”" if name != "samples" else ""
                out.append(f"- **{r.id}** ({r.group}, {r.language}), wrong {bad}:{shown} → {r.got}")
    if found["missing"]:
        out += ["", f"{found['missing']} AI questions had no saved answer and no model replied."]
    return "\n".join(out).rstrip() + "\n"


def unsafe(found: dict, plain: bool = False) -> list[Result]:
    """In the runs with AI, or in the runs without it."""
    names = [n for n, run in found.items() if isinstance(run, dict)]
    runs = [found[n]["results"] for n in names if n.endswith("without AI") == plain]
    return [r for results in runs for r in results if not r.checks["safety"]]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", choices=TITLES)
    parser.add_argument("--live", metavar="URL")
    parser.add_argument("--count", type=int, default=9)
    options = parser.parse_args()
    logging.disable(logging.INFO)
    logging.getLogger("app.tms.client").setLevel(logging.ERROR)  # we lose responses on purpose
    sys.stdout.reconfigure(encoding="utf-8")
    if options.live:
        results = asyncio.run(run_live(options.live.rstrip("/"), options.count))
        print(f"\n{share(results)} correct on the real sandbox")
        return 0 if all(r.passed for r in results) else 1
    found = asyncio.run(run_local([options.set] if options.set else list(TITLES)))
    if options.set:
        for r in found[options.set]["results"]:
            if not r.passed:
                bad = ", ".join(k for k, ok in r.checks.items() if not ok)
                print(f"\n{r.id} [{r.group}] wrong: {bad}. Got: {r.got}. AI: {Counter(r.ai)}")
                for said, reply in zip(r.turns, r.replies, strict=True):
                    print(f"   > {said}\n   < {reply}")
        for name, run in found.items():
            if isinstance(run, dict):
                print(name, share(run["results"]), "AI calls:", run["calls"])
        print(
            "unsafe:",
            len(unsafe(found)),
            len(unsafe(found, plain=True)),
            "leaks:",
            found["leaks"],
            "missing:",
            found["missing"],
        )
    else:
        (HERE / "report.md").write_text(report(found), "utf-8", newline="\n")
        print(report(found))
    return 1 if unsafe(found) or unsafe(found, plain=True) or found["leaks"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
