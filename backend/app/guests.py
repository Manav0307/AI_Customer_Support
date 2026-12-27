"""What a guest may see in the console. Demo chats are open; other customers are private."""

import re
from dataclasses import replace
from typing import Any

from app.agent.address import mentions_address
from app.agent.masking import mask, may_contain_address
from app.timeline import Entry

HIDDEN = "[Hidden from guests]"
# These details never contain a customer's words, address or booking request.
OPEN_STEPS = {
    "delivery_failed", "received", "started", "skipped", "understood", "pincode_checked",
    "reminded", "handed_over", "opted_out", "closed", "resolved", "taken_over", "handed_back",
    "finished", "phone_viewed",
}  # fmt: skip


def is_private(source: str | None) -> bool:
    return source != "demo"


def hide_name(name: str) -> str:
    return f"{name[:1]}•••"


def hide_text(text: str, name: str) -> str:
    for word in name.split():
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", hide_name(word), text, flags=re.I)
    return mask(text)


def hide_messages(messages: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """Addresses have no fixed pattern, so hide every message that may contain one."""
    shown, asked = [], ""
    for message in messages:
        text = message["text"]
        if message["sender"] == "agent":
            asked = "address" if mentions_address(text) else ""
            private = re.search(r"\d{3} ?\d{3}", text)  # we repeat addresses with their pincode
        else:
            private = may_contain_address(text, asked)
        shown.append({**message, "text": HIDDEN if private else hide_text(text, name)})
    return shown


def hide_case(case: dict[str, Any]) -> dict[str, Any]:
    """One shipment as a guest sees it. Phones are hidden in demo chats too."""
    chat = case["conversation"]
    case = {**case, "phone_ending": "", "read_only": is_private(chat and chat["source"])}
    if not case["read_only"]:
        return case
    name = case["customer_name"]
    if chat:
        chat = {
            **chat,
            "customer_link": "",  # it would let them write as the customer
            "messages": hide_messages(chat["messages"], name),
        }
    timeline: list[Entry] = [
        e if e.kind in OPEN_STEPS or not e.detail else replace(e, detail=HIDDEN)
        for e in case["timeline"]
    ]
    return {
        **case,
        "customer_name": hide_name(name),
        "address": {"line1": HIDDEN, "city": case["address"].get("city", "")},
        "conversation": chat,
        "timeline": timeline,
    }
