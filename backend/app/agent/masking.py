"""Removes private details before a message leaves our server."""

import re

from app.agent.address import mentions_address

LINK = re.compile(r"https?://\S+|www\.\S+", re.I)
EMAIL_OR_UPI = re.compile(r"[\w.\-+]+@[\w.\-]+")
LONG_NUMBER = re.compile(r"\+?\d(?:[\s\-]?\d){3,}")


def mask(text: str, *private: str) -> str:
    """Replace contact details, long numbers and any known private words."""
    text = LINK.sub("[LINK]", text)
    text = EMAIL_OR_UPI.sub("[CONTACT]", text)
    text = LONG_NUMBER.sub("[NUMBER]", text)
    for value in private:
        for word in re.split(r"[\s,]+", value):
            if len(word) >= 3:
                text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", "[PRIVATE]", text, flags=re.I)
    return text


def may_contain_address(text: str, question: str) -> bool:
    """Such a message is never sent to AI, even masked: free-form addresses cannot be
    masked reliably."""
    return question in ("address", "line1", "landmark", "pincode") or mentions_address(text)
