"""Removes private details before a message leaves our server."""

import re

from app.agent.address import mentions_address
from app.agent.rules import Phrases, clean, words

LINK = re.compile(r"https?://\S+|www\.\S+", re.I)
EMAIL_OR_UPI = re.compile(r"[\w.\-+]+@[\w.\-]+")
LONG_NUMBER = re.compile(r"\+?\(?\d(?:[\s\-()]*\d){3,}|\d(?:[\s\-().]*\d){6,}")
_DIGIT_WORD = (
    r"(?:zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple|shunya|ek|do|teen|char"
    r"|chaar|paanch|panch|chhe|che|saat|aath|nau|शून्य|एक|दो|तीन|चार|पांच|पाँच|छह|छः|सात|आठ|नौ"
    r"|பூஜ்யம்|ஒன்று|இரண்டு|மூன்று|நான்கு|ஐந்து|ஆறு|ஏழு|எட்டு|ஒன்பது)"
)
SPOKEN_NUMBER = re.compile(rf"(?<!\w){_DIGIT_WORD}(?:[\s,\-]+{_DIGIT_WORD}){{4,}}(?!\w)", re.I)

# Names we do not have on file, found by the words around them.
_NAME = r"[^\s\d,.;:!?।\[\]]+"
SAYS_NAME = re.compile(
    rf"((?:my|his|her)\s+name\s+is|mera\s+naam|मेरा\s+नाम|என்\s+பெயர்|en\s+peyar)\s+({_NAME})", re.I
)
_CAPITALISED = r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*"
NEAR_NAME = re.compile(
    r"\b((?i:this\s+is|i\s+am|i'm|ask\s+for|contact|call|give\s+it\s+to|with|brother|sister|wife"
    r"|husband|son|daughter|father|mother|uncle|aunty|friend|neighbou?r|guard|mr|mrs|ms|shri|smt)"
    rf"\.?)\s+({_CAPITALISED})"
)
BEFORE_TITLE = re.compile(
    rf"\b({_CAPITALISED})(?=\s+(?i:ji|bhai|bhaiya|sir|madam|uncle|aunty|anna|akka)\b)"
)
NOT_NAMES = set(
    words(
        "monday tuesday wednesday thursday friday saturday sunday today tomorrow morning "
        "afternoon evening night january february march april may june july august september "
        "october november december not out at in on the my please sorry yes no ok hi hello "
        "dear upi dellivery busy away free available travelling interested waiting home office "
        "thanks thank kal parso aaj haan nahi arre are"
    )
)

# Wider than the words the address parser uses: here a false alarm costs little.
PLACE_WORDS = Phrases(
    """chowk|chauk|bazaar|bazar|market|mandir|temple|masjid|mosque|church|gurudwara
    marg|vihar|enclave|ward|taluk|tehsil|district|post office|bus stand|bus stop|metro
    phase|wing|gate no|h no|hno|house no|door|shop no|opposite|behind|beside|ke paas|ke saamne
    ke samne|ke peeche|ke piche|चौक|बाज़ार|बाजार|मंदिर|मस्जिद|मार्ग|विहार|के पास|के सामने
    के पीछे|मोहल्ला|कोयिल|கோயில்|கோவில்|கடை|எதிரில்|பக்கத்தில்|பின்னால்|சாலை
    kovil|pakkathula|kitta"""
)
HOUSE_NUMBER = re.compile(r"(?<!\w)(?:#\s*\d+|[a-z]{1,2}-?\d{1,4}|\d{1,4}-?[a-d])(?!\w)", re.I)


def mask(text: str, *private: str) -> str:
    """Replace contact details, long numbers, names and any known private words."""
    text = LINK.sub("[LINK]", text)
    text = EMAIL_OR_UPI.sub("[CONTACT]", text)
    text = LONG_NUMBER.sub("[NUMBER]", text)
    text = SPOKEN_NUMBER.sub("[NUMBER]", text)
    for value in private:
        for word in re.split(r"[\s,]+", value):
            if len(word) >= 3 and word.lower() not in NOT_NAMES:
                text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", "[PRIVATE]", text, flags=re.I)
    text = SAYS_NAME.sub(r"\1 [PRIVATE]", text)
    text = NEAR_NAME.sub(lambda m: f"{m[1]} {_hide(m[2])}", text)
    return BEFORE_TITLE.sub(lambda m: _hide(m[1]), text)


def _hide(name: str) -> str:
    """Keep ordinary capitalised words, such as "call Monday"."""
    return " ".join(w if w.lower() in NOT_NAMES else "[PRIVATE]" for w in name.split())


def may_contain_address(text: str, question: str) -> bool:
    """Such a message is never sent to AI, even masked: free-form addresses cannot be
    masked reliably."""
    return (
        question in ("address", "line1", "landmark", "pincode")
        or mentions_address(text)
        or PLACE_WORDS.found(words(clean(text)))
        or bool(HOUSE_NUMBER.search(text))
    )
