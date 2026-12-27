"""Pulls the address out of a chat message on our own server. It never goes to AI."""

import re
from dataclasses import dataclass
from datetime import date

from app.agent.rules import Phrases, clean, read_message, words

_PIN_WORD = (
    r"(?:pin\s*code|pincode|pin\s*no|pin|postal\s*code|zip"
    r"|पिन\s*कोड|पिनकोड|पिन|பின்\s*கோடு|பின்கோடு|பின்)"
)
PIN_LABELLED = re.compile(
    _PIN_WORD + r"[\s:.\-=]*(?:is|hai|है|no|number)?[\s:.\-=]*(\d[\d ]{1,8}\d)"
)
PIN_PLAIN = re.compile(r"(?<![\d\-/])(\d{6}|\d{3} \d{3})(?![\d\-/])")
PIN_WRONG_LENGTH = re.compile(r"(?<![\d\-/])(\d{5}|\d{7})(?![\d\-/])")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")

_END = r"(?=\s*(?:[,;\n।]|\.(?:\s|$)|$))"
LANDMARKS = [
    re.compile(r"(?<!\w)(?:landmark|लैंडमार्क|லேண்ட்மார்க்)[\s:\-]*(?:is|hai|है)?\s*(.+?)" + _END, re.I),
    re.compile(
        r"(?:^|(?<=[,;\n।.]))\s*([^,;\n।]+?)\s+(?:ke\s+(?:paas|pas|saamne|samne|peeche|piche|bagal)"
        r"|के\s+(?:पास|सामने|पीछे|बगल)|அருகில்|பக்கத்தில்|எதிரில்|kitta|pakkathula)(?!\w)(?:\s+(?:hai|है))?",
        re.I,
    ),
    re.compile(
        r"(?<!\w)(?:near\s*by|near\s+to|near|opposite|opp\.?|behind|next\s+to|beside)\s+(.+?)"
        + _END,
        re.I,
    ),
]
ADDRESS_WORDS = Phrases(
    """address*|flat|house|plot|door no|apartment*|apt|floor|road|street|lane|gali|nagar|colony
    sector|society|block|cross|main road|building|tower|villa|near|landmark|pincode|pin code|pin
    makan|ghar ka number|ghar number|पता|मकान|फ्लैट|गली|रोड|कॉलोनी|नगर|पिनकोड|पिन|लैंडमार्क|முகவரி
    வீடு|தெரு|நகர்|பின்கோடு|அருகில்|veedu|theru"""
)
COMPLAINT = Phrases(
    """wrong|missing|incomplete|incorrect|not correct|galat|adhura|missing tha|galat hai|गलत|अधूरा
    नहीं था|தவறு|முழுமையாக இல்லை|sorry|maaf*|माफ*|மன்னிக்கவும்|change|update|please|hi|hello"""
)
LEAD = re.compile(
    r"^\s*(?:it['’]?s|(?:i|we)\s+(?:live|stay)\s+(?:at|in))\s+|"
    r"^\s*(?:(?:it|this|the|my|our|new|full|correct|right|complete|actual|sahi|naya|pura|poora|mera|सही"
    r"|नया|पूरा|मेरा|சரியான|புதிய|முழு|என்)\s+)*(?:address|पता|முகவரி|it)?\s*(?:is|hai|है|:|-)?\s+",
    re.I,
)
LEAD_LABEL = re.compile(
    r"^.*?(?:address|पता|முகவரி)\s*(?:is|hai|है)?\s*:\s*|^(?:it|this)\s+is\s+", re.I
)

# First three pincode digits of the cities Dellivery serves in this pilot.
CITIES = {
    "400": "Mumbai", "110": "Delhi", "600": "Chennai", "560": "Bengaluru", "500": "Hyderabad",
    "411": "Pune", "226": "Lucknow", "800": "Patna", "641": "Coimbatore", "302": "Jaipur",
}  # fmt: skip


@dataclass
class AddressParts:
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None  # as typed, so it may have the wrong length

    def __bool__(self) -> bool:
        return bool(self.line1 or self.landmark or self.pincode)


def city_for(pincode: str) -> str | None:
    return CITIES.get(pincode[:3])


def without_city(line1: str, city: str) -> str:
    """The city has its own field, so "Linking Road, Mumbai" becomes "Linking Road"."""
    kept = [p for p in line1.split(", ") if p.casefold() != city.casefold()]
    return ", ".join(kept) or line1


def mentions_address(text: str) -> bool:
    plain = clean(text)
    return bool(ADDRESS_WORDS.found(words(plain)) or PIN_PLAIN.search(plain))


def parse_address(text: str, waiting_for: str = "") -> AddressParts:
    """Split a message into house and street, landmark and pincode.

    `waiting_for` is the part we just asked about: then the whole reply is that part.
    """
    text = _ascii_digits(text).strip()
    rest = PHONE.sub(" ", text)
    parts = AddressParts()

    rest, parts.pincode = _take_pincode(rest, expecting=waiting_for == "pincode")
    if waiting_for == "pincode" and parts.pincode and len(words(rest)) <= 4:
        return parts

    for pattern in LANDMARKS:
        if match := pattern.search(rest):
            parts.landmark = _tidy(match[1])
            rest = rest[: match.start()] + ", " + rest[match.end() :]
            break

    line = _street(rest)
    if waiting_for == "landmark" and not parts.landmark and line:
        parts.landmark = _tidy(re.sub(r"^\s*(?:it\s+is|its)\s+", "", line, flags=re.I))
    elif line and (parts or waiting_for in ("address", "line1") or _looks_like_street(line)):
        parts.line1 = line
    return parts


def _ascii_digits(text: str) -> str:
    # clean() also lowers case, which would spoil names, so convert only the digits.
    return "".join(clean(c) if c.isdigit() else c for c in text)


def _take_pincode(text: str, expecting: bool) -> tuple[str, str | None]:
    lowered = text.lower()
    if len(lowered) != len(text):  # rare letters change length when lowered
        lowered = text
    match = PIN_LABELLED.search(lowered)
    if not match:
        plain = list(PIN_PLAIN.finditer(lowered)) or list(PIN_WRONG_LENGTH.finditer(lowered))
        match = plain[-1] if plain else None
    if not match and expecting:
        match = re.search(r"(?<!\d)(\d{3,9})(?!\d)", lowered)
    if not match:
        # Remove a bare label such as "pincode:" so it does not end up in the street.
        return re.sub(_PIN_WORD + r"\s*[:\-]?\s*$", "", text, flags=re.I), None
    return text[: match.start()] + ", " + text[match.end() :], match[1].replace(" ", "")


def _street(text: str) -> str | None:
    """What remains, without sentences such as "The address is wrong."."""
    text = LEAD_LABEL.sub("", text) if ":" in text else text
    kept = []
    for sentence in re.split(r"(?<=[^\s.])[.।!?](?=\s|$)|\n", text):
        pieces = []
        for piece in sentence.split(","):
            piece = LEAD.sub("", f" {piece} ").strip() if not pieces and not kept else piece.strip()
            tokens = words(clean(piece))
            if not tokens or _is_delivery_time(piece, tokens):
                continue
            if not any(c.isdigit() for c in piece) and _is_talk(tokens):
                continue
            pieces.append(piece)
        if pieces:
            kept.append(", ".join(pieces))
    line = _tidy(", ".join(kept))
    return line if line and len(line) >= 3 else None


def _is_delivery_time(piece: str, tokens: list[str]) -> bool:
    """ "Come Monday morning" after an address. "Sunday Market Road" stays."""
    if ADDRESS_WORDS.found(tokens):
        return False
    found = read_message(piece, date(2026, 1, 5))  # only whether there is a day matters
    return bool((found.day and found.slot) or (found.wants_delivery and (found.day or found.slot)))


def _is_talk(tokens: list[str]) -> bool:
    if COMPLAINT.found(tokens):
        return True
    small = set(
        words("hai h है yes haan ha ji ok it is the and please at in sahi correct my address")
    )
    return set(tokens) <= small


def _looks_like_street(line: str) -> bool:
    return any(c.isdigit() for c in line) and ADDRESS_WORDS.found(words(clean(line)))


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(?:\s*,\s*)+", ", ", text)
    return text.strip(" ,.;:-।")
