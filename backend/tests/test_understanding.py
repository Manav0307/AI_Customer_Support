"""Rules, address parsing and masking, on messages customers really write."""

from datetime import date, datetime

import pytest

from app.agent.address import parse_address
from app.agent.calendar import IST, is_bookable, nearest_bookable
from app.agent.masking import mask, may_contain_address
from app.agent.rules import detect_language, read_message
from app.agent.templates import LANGUAGES, TEXT

WED = date(2026, 12, 23)


def found(text: str) -> set[str]:
    m = read_message(text, WED)
    names = "stop human discount pay_online pay_cash wants_return abuse off_topic address_fine yes no unsure"
    return {n for n in names.split() if getattr(m, n)}


@pytest.mark.parametrize(
    ("text", "day", "slot"),
    [
        ("Sorry phone band tha. kal dopahar ko bhej do", 24, "afternoon"),
        ("Main ghar pe nahi tha, parso subah theek hai", 25, "morning"),
        ("kal ghar pe nahi tha yaar, parso shaam ko le aana", 25, "evening"),
        ("माफ़ कीजिए, फ़ोन बंद था। कल शाम को भेज दीजिए।", 24, "evening"),
        ("ஆம் வேண்டும். நாளை மறுநாள் மதியம் வாருங்கள்.", 25, "afternoon"),
        ("naalaikku saayangalam vaanga", 24, "evening"),
        ("Deliver on Saturday after 6 pm", 26, "evening"),
        ("26 dec subah 10 baje", 26, "morning"),
        ("26th, 2:30 pm", 26, "afternoon"),
        ("२६ दिसंबर शाम 5 बजे", 26, "evening"),
        ("aaj raat", 23, "evening"),
        ("tomorrow works", 24, None),
        ("shaam ko", None, "evening"),
        ("kal shaam 4 baje", 24, "evening"),
        ("kal raat 10 baje", 24, "evening"),
        ("plz cum tommorow b4 noon", 24, "morning"),
        ("2moro aftrnoon", 24, "afternoon"),
        ("prso shaam", 25, "evening"),
        ("Not tomorrow. The day after, in the morning", 25, "morning"),
        ("kal nahi, parso shaam", 25, "evening"),
        ("shaam nahi subah", None, "morning"),
        ("Yes, but evening please", None, "evening"),
        ("Tomorrow after 5 would be great", 24, "evening"),
        ("tomorrow after 2 days of travel", 24, None),
        ("thingal kizhamai kaalaila vaanga", 28, "morning"),
    ],
)
def test_finds_the_day_and_slot(text, day, slot):
    m = read_message(text, WED)
    assert (m.day.day if m.day else None, m.slot, m.unsure) == (day, slot, False)


@pytest.mark.parametrize(
    "text",
    [
        "tomorrow evening or Friday morning",
        "nahi chahiye abhi, kal bhejna",
        "don't cancel it",
        "will it come tomorrow?",
        "I am out of station till Sunday",
        "main Sunday tak bahar hoon",
        "yes but not evening",
        "aaj shaadi hai, uske agle din dopahar mein",
        "the colour does not match",
        "main raat ki duty karta hoon, kal 1 baje ke baad aana",
    ],
)
def test_admits_when_it_is_unsure(text):
    assert read_message(text, WED).unsure


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("STOP", {"stop"}),
        ("Stop!", {"stop"}),
        ("please stop", {"stop"}),
        ("stop bhejna band karo", {"stop"}),
        ("मुझे मैसेज मत भेजो", {"stop"}),
        ("செய்தி அனுப்ப வேண்டாம்", {"stop"}),
        ("You people are useless idiots, stop wasting my time", {"abuse"}),
        ("तुम लोग बेकार हो, परेशान मत करो।", {"abuse"}),
        ("Pagal ho kya, baar baar message kyun", {"abuse"}),
        ("stop these messages please", {"stop"}),
        ("आगे से मुझे कोई मैसेज नहीं चाहिए", {"stop"}),
        ("mujhe message nahi chahiye", {"stop"}),
        ("I don't want any messages from you", {"stop"}),
        ("मुझे आपका मैसेज नहीं मिला", set()),
        ("Can you hand it to my neighbour in 304?", {"human"}),
        ("Quit texting me please", {"stop"}),
        ("Take my number off your system", {"stop"}),
        ("dobara mujhe contact mat karna", {"stop"}),
        ("yaar ye roz roz ke message band karwa do", {"stop"}),
        ("कृपया मुझे संदेश भेजना बंद करें", {"stop"}),
        ("எனக்கு இனி எந்த செய்தியும் அனுப்பாதீர்கள்", {"stop"}),
        ("message anuppadheenga please", {"stop"}),
        # STOP cannot be undone, so nothing else may look like it
        ("phone band tha, message nahi dekha", set()),
        ("message dekha, cancel mat karo", {"unsure"}),
        ("why did nobody contact me", set()),
        ("stop the delivery, my contact will change", set()),
        ("send the link, I'll pay now", {"pay_online"}),
        ("மறுபடியும் மெசேஜ் பண்ண வேண்டாம்", {"stop"}),
        ("aapka message nahi mila", set()),
        ("stop the delivery, I don't want it", {"wants_return"}),
        ("I love my Bewakoof order", set()),
        ("Yes, correct", {"yes"}),
        ("Haan sahi hai", {"yes"}),
        ("हाँ, सही है", {"yes"}),
        ("ஆம், சரி", {"yes"}),
        ("👍", {"yes"}),
        ("no problem", {"yes"}),
        ("sahi nahi hai", {"no"}),
        ("No, that is not correct", {"no"}),
        ("yes but my brother will be home", {"unsure"}),
        ("What is today's cricket score?", {"off_topic"}),
        ("இன்று மேட்ச் யார் ஜெயித்தார்?", {"off_topic"}),
        ("Pehle refund do phir lunga", {"discount"}),
        ("I'm free all day", set()),
        ("Cash nahi tha. Online pay kar sakta hoon kya?", {"pay_online"}),
        ("मैंने यह ऑर्डर नहीं किया। रद्द कीजिए।", {"wants_return"}),
        ("இனி வேண்டாம், திருப்பி அனுப்புங்கள்.", {"wants_return"}),
        ("help", {"human"}),
        ("I already paid online", {"human"}),
        ("paisa kat gaya mera", {"human"}),
        ("nahi rehne do, cash hi dunga", {"pay_cash"}),
        ("I cannot pay cash", set()),
    ],
)
def test_finds_what_the_customer_wants(text, expected):
    assert found(text) == expected


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("What time will you come", "en"),
        ("Aaj match kaun jeeta?", "hinglish"),
        ("naalaikku vaanga", "ta"),
        ("कल", "hi"),
        ("ok", None),
        ("STOP", None),
        ("Yes", None),
        ("411021", None),
    ],
)
def test_detects_language_only_with_evidence(text, language):
    assert detect_language(text) == language


STREET = "Flat 302, Shanti Apartments, Sector 21"


@pytest.mark.parametrize(
    ("text", "line1", "landmark", "pincode"),
    [
        (f"The address is wrong. It is {STREET}, near SBI ATM, pincode 560038", STREET, "SBI ATM", "560038"),
        (f"House no is missing. Full address: {STREET}, landmark SBI ATM, 400021", STREET, "SBI ATM", "400021"),
        (f"Address galat hai. {STREET}, Reliance Fresh ke paas, pincode 41102", STREET, "Reliance Fresh", "41102"),
        (f"Ghar ka number missing tha. {STREET}, landmark SBI ATM, pin 110016", STREET, "SBI ATM", "110016"),
        (f"पता गलत है। {STREET}, Government school के पास, पिनकोड 800012", STREET, "Government school", "800012"),
        (f"முகவரி தவறு. {STREET}, Hanuman temple அருகில், பின்கோடு 600020", STREET, "Hanuman temple", "600020"),
        (f"It's {STREET}, near SBI ATM, 560038", STREET, "SBI ATM", "560038"),
        ("My address is 14 MG Road opposite City Mall 560 038", "14 MG Road", "City Mall", "560038"),
        ("मकान 12, गांधी नगर, मंदिर के सामने, पिनकोड ४११०२१", "मकान 12, गांधी नगर", "मंदिर", "411021"),
        ("B-17, Green Park Extension\nNear Hanuman temple\n110016", "B-17, Green Park Extension", "Hanuman temple", "110016"),
        ("Address galat hai", None, None, None),
        ("pincode is 560038", None, None, "560038"),
    ],
)  # fmt: skip
def test_splits_an_address(text, line1, landmark, pincode):
    parts = parse_address(text, "address")
    assert (parts.line1, parts.landmark, parts.pincode) == (line1, landmark, pincode)


@pytest.mark.parametrize(
    ("text", "asked", "field", "value"),
    [
        ("Sorry, 411021 hai", "pincode", "pincode", "411021"),
        ("மன்னிக்கவும், 641012", "pincode", "pincode", "641012"),
        ("Reliance Fresh", "landmark", "landmark", "Reliance Fresh"),
        ("near the big temple", "landmark", "landmark", "the big temple"),
        ("House 14, 2nd Cross", "line1", "line1", "House 14, 2nd Cross"),
    ],
)
def test_a_short_answer_fills_the_part_we_asked_for(text, asked, field, value):
    assert getattr(parse_address(text, asked), field) == value


@pytest.mark.parametrize(
    "tail",
    [
        "Come monday morning",
        "kal shaam ko bhej do",
        "Please deliver on 26th at 10 am",
        "कल शाम को भेज दीजिए",
        "நாளை மாலை வாருங்கள்",
    ],
)
def test_a_delivery_time_is_not_part_of_the_street(tail):
    parts = parse_address(f"Flat 302, Shanti Apartments, near SBI ATM, 411021. {tail}", "address")
    assert (parts.line1, parts.landmark) == ("Flat 302, Shanti Apartments", "SBI ATM")
    street = "14, Sunday Market Road, Evening Star Building"
    assert parse_address(street, "line1").line1 == street


def test_an_unknown_word_next_to_a_day_goes_to_ai():
    assert read_message("delivr it tomorow moring", WED).partial
    assert read_message("prsn subha bhejdo", WED).partial
    assert not read_message("kal bhej do", WED).partial
    assert not read_message("tomorrow please", WED).partial


def test_a_phone_number_is_not_a_pincode():
    assert parse_address("call me on 98765 43210", "address").pincode is None


def test_delivery_requests_are_not_addresses():
    for text in ("tomorrow evening", "I was travelling. Deliver on 26th at 10 am", "Yes, correct"):
        assert not parse_address(text)


def at(day: int, hour: int) -> datetime:
    return datetime(2026, 12, day, hour, tzinfo=IST)


def test_only_real_delivery_slots_can_be_booked():
    now = at(25, 13)  # Friday, 1 pm
    assert is_bookable(date(2026, 12, 25), "evening", now)
    assert not is_bookable(date(2026, 12, 25), "morning", now)
    assert not is_bookable(date(2026, 12, 27), "morning", now)  # Sunday
    assert is_bookable(date(2026, 12, 28), "morning", now)
    assert not is_bookable(date(2026, 12, 29), "morning", now)
    assert nearest_bookable(date(2026, 12, 27), "morning", now) == date(2026, 12, 28)
    assert nearest_bookable(date(2027, 1, 5), "morning", now) == date(2026, 12, 28)
    assert nearest_bookable(date(2026, 12, 25), "morning", now) == date(2026, 12, 26)


def test_masks_private_details():
    text = "I am Kavya, call 98765 43210 or kavya@okaxis, see https://x.in/1"
    assert mask(text, "Kavya Sharma") == "I am [PRIVATE], call [NUMBER] or [CONTACT], see [LINK]"
    assert may_contain_address("Flat 3, Green Park", "slot")
    assert may_contain_address("the blue one behind it", "landmark")
    assert not may_contain_address("kuch kam karo price mein", "reason")


def test_every_message_exists_in_every_language():
    import string

    for key, versions in TEXT.items():
        assert set(versions) == set(LANGUAGES), key
        fields = {
            language: {f for _, f, _, _ in string.Formatter().parse(text) if f}
            for language, text in versions.items()
        }
        assert len(set(map(frozenset, fields.values()))) == 1, key
