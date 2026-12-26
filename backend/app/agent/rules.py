"""Understands clear messages without AI, in English, Hinglish, Hindi and Tamil.

Anything that could be read two ways is marked `unsure`, so the AI model or a
question to the customer decides, never a guess.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

DIGITS = {ord(c): str(i % 10) for i, c in enumerate("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯")}
SPLIT = re.compile(r"[^\w\u0900-\u097f\u0b80-\u0bff]+|_")
CLAUSE = re.compile(
    r"[.,!?;।\n]+|\b(?:but|lekin|magar)\b|(?<!\S)(?:लेकिन|मगर|पर|ஆனால்)(?!\S)", re.IGNORECASE
)
YES_EMOJI = re.compile("[👍👌✅🙏🆗]")


def clean(text: str) -> str:
    """One consistent form: ASCII digits, lower case, no apostrophes."""
    text = unicodedata.normalize("NFC", text).translate(DIGITS).lower()
    return re.sub(r"['’`\u200b-\u200d]", "", text)


def words(text: str) -> list[str]:
    return [w for w in SPLIT.split(text) if w]


class Phrases:
    """Matches whole words or phrases. A trailing * matches any ending."""

    def __init__(self, text: str) -> None:
        self._items = []
        for item in filter(None, (i.strip() for i in re.split(r"[|\n]", text))):
            tokens = " ".join(words(clean(item.rstrip("*"))))
            self._items.append(f" {tokens}" + ("" if item.endswith("*") else " "))
        self.tokens = {word for item in self._items for word in item.split()}

    def found(self, tokens: list[str]) -> bool:
        padded = f" {' '.join(tokens)} "
        return any(item in padded for item in self._items)


YES = set(
    words(
        "yes yeah yep yup ya y ok okay okey k sure correct right fine done confirm confirmed "
        "perfect great good alright haan han haa ha haanji ji theek thik sahi bilkul pakka accha "
        "acha हाँ हां जी ठीक सही बिल्कुल बिलकुल पक्का अच्छा ஆம் ஆமா ஆமாம் சரி ஓகே aama aamaa ama "
        "amaam sari seri"
    )
)
NO = set(
    words(
        "no nope nah not nahi nahin na wrong incorrect galat नहीं नही ना गलत இல்லை இல்ல வேண்டாம் "
        "தவறு illa illai venda vendam"
    )
)
FILLER = set(
    words(
        "hai h he please pls plz sir madam bhai bhaiya it is its that thats this all the i thank "
        "thanks you u dhanyavad shukriya है हैं भाई धन्यवाद शुक्रिया தான் நன்றி nandri go ahead kar "
        "do kardo कर दो दीजिए karo to so very much ab"
    )
)
GREETING = set(words("hi hello hey namaste vanakkam नमस्ते வணக்கம்"))
NO_PROBLEM = set(words("problem issue worries koi baat कोई बात பரவாயில்லை"))
NOT_A_NO = Phrases("no problem|no issue|no worries|koi baat nahi|कोई बात नहीं|பரவாயில்லை")

STOP_WORD = re.compile(
    r"\W*(?:please\s+|pls\s+)?(?:stop|unsubscribe|opt\s*out|स्टॉप|ஸ்டாப்|நிறுத்து|நிறுத்துங்கள்)"
    r"(?:\s+(?:please|pls))?\W*"
)
STOP_MESSAGES = Phrases(
    """stop messag*|stop msg*|stop calling|stop now|stop all|stop everything|stop sending|stop texting|stop contacting|stop whatsapp*
    dont message|dont msg|dont text|dont contact|do not message|do not contact|do not text
    never message|never text|never contact|unsubscribe|opt me out|remove my number
    stop bhejna|message band kar*|msg band kar*|message mat|msg mat|bhejna band kar*
    message bhejna band|dobara message mat|मैसेज मत|मैसेज बंद|मैसेज भेजना बंद|संदेश मत|मैसेज न करें
    मैसेज ना करें|செய்தி அனுப்ப வேண்டாம்|செய்தி அனுப்பாதீர்கள்|மெசேஜ் அனுப்ப வேண்டாம்
    मैसेज नहीं चाहिए|संदेश नहीं चाहिए|मैसेज न भेज*|मैसेज ना भेज*|मैसेज नहीं भेज*|संदेश न भेज*
    message nahi chahiye|messages nahi chahiye|msg nahi chahiye|message na bhej*|message na kar*
    no more message*|no more msg*|no more texts|take my number off*|take me off|remove me from|dont want message*|dont want any message*|dont want more message*
    dont want your message*|do not want message*|do not want any message*|dont send message*
    dont send me message*|dont send any*|do not send message*|do not send me*
    மெசேஜ் வேண்டாம்|செய்தி வேண்டாம்|மெசேஜ் வேணாம்|மெசேஜ் அனுப்பாதீங்க
    மெசேஜ் அனுப்பாதீர்கள்|மெசேஜ் பண்ணாதீங்க|message pannadheenga|message panna vendam"""
)
NOT_STOP = Phrases("dont stop|do not stop|why did you stop|never stop")
MESSAGE_WORD = Phrases(
    "message*|msg*|sms|text|texts|texting|whatsapp*|contact|मैसेज*|मेसेज*|संदेश*|மெசேஜ*|மெசேஜ்*|செய்தி*"
)
NO_MORE = Phrases(
    """stop|quit|mat|मत|vendam|venam|வேண்டாம்|வேணாம்|band kar*|band kr*|बंद कर*
    அனுப்பாதீ*|அனுப்பாதே*|anuppadh*|anuppath*|anupadh*|pannadh*|பண்ணாதீ*"""
)
# "I saw the message, do not cancel" is about the order
NOT_ABOUT_MESSAGES = {"cancel", "return", "wapas", "कैंसिल", "रद्द", "वापस"}
HUMAN = Phrases(
    """customer care|customer support|human|real person|talk to someone|talk to a person
    speak to someone|speak to a person|talk to agent|live agent|executive|your manager|supervisor
    to my neighbo*|to the neighbo*|with my neighbo*|with the neighbo*|to the guard|with the guard
    padosi ko|guard ko|watchman ko|पड़ोसी को|गार्ड को
    insaan|insan|kisi se baat|kisi aadmi|baat karao|baat karni hai|किसी से बात|इंसान|अधिकारी
    மனிதரிடம்|யாரிடமாவது பேச|பேச வேண்டும்"""
)
ALREADY_PAID = Phrases(
    """already paid|already did payment|payment already|i have paid|i paid|paid already
    already pay kar*|pay kar diya|payment kar diya|payment ho gaya|payment ho chuka|paise kat gaye
    paisa kat gaya|पेमेंट कर दिया|भुगतान कर दिया|पेमेंट हो गया|भुगतान हो गया|पैसे कट गए
    ஏற்கனவே பணம்|பணம் கட்டிட்டேன்|பணம் செலுத்திவிட்டேன்"""
)
DISCOUNT = Phrases(
    """discount*|refund*|cashback|money back|coupon*|free delivery|for free|price kam|kam price
    paise wapas|paisa wapas|छूट|डिस्काउंट|रिफंड|कैशबैक|पैसे वापस|தள்ளுபடி*|டிஸ்கவுண்ட்|ரீஃபண்ட்
    பணத்தை திருப்பி|பணம் திரும்ப"""
)
PAY_ONLINE = Phrases(
    """online|pay now|send the link|send link|send me the link|link bhej*|लिंक भेज*|upi|scanner|scan code|gpay|g pay|google pay|phonepe|phone pe|paytm|payment link|pay link|prepaid
    netbanking|net banking|qr code|by card|ऑनलाइन|यूपीआई|गूगल पे|फोनपे|पेमेंट लिंक|ஆன்லைன*|யுபிஐ|ஜிபே
    ஜீபே|கூகுள் பே"""
)
PAY_CASH = Phrases(
    """cash hi|cash dunga|cash dungi|cash denge|cash de dunga|cash de dungi|pay cash|pay in cash|pay by cash
    give cash|cash on delivery|cash only|कैश ही|कैश दूंगा|कैश दूँगा|कैश दूंगी|कैश दूँगी|नकद ही|नकद दूंगा
    नकद दूँगा|नकद दूंगी|नकद दूँगी|கேஷ் தர*|ரொக்கமா*|cash thar*"""
)
NOT_PAY_CASH = Phrases("cant pay|cannot pay|dont pay|not pay|no cash|cash nahi|कैश नहीं|नकद नहीं")
NOT_PAY_ONLINE = Phrases(
    """already|paid|ordered online|order online|online order*|online nahi|not online|no online
    kar diya|ho gaya|kat gaya|कर दिया|हो गया|कट गया|नहीं कर|செலுத்திவிட்டேன்|கட்டிட்டேன்|not pay|cant pay
    cannot pay|dont pay|scam|fraud"""
)
RETURN = Phrases(
    """never ordered|didnt order|did not order|not ordered|havent ordered|not my order|cancel*
    dont want|do not want|not interested|no longer need|no longer want|dont need|do not need
    return it|return the|send it back|take it back|order nahi ki*|order hi nahi ki*
    nahi chahiye|nahin chahiye|zarurat nahi*|jarurat nahi*|ज़रूरत नहीं|जरूरत नहीं|தேவையில்லை|nahi mangwaya|nahi mangaya|wapas le jao|wapas bhej*|wapas kar*
    नहीं चाहिए|ऑर्डर नहीं किया|ऑर्डर ही नहीं किया|नहीं मंगवाया|वापस ले जा*|वापस भेज*|वापस कर*|रद्द*
    कैंसिल*|ஆர்டர் செய்யவில்லை|ஆர்டர் பண்ணல*|ரத்து*|கேன்சல்*|வேண்டாம்|திருப்பி அனுப்பு*|vendam|venda"""
)
NOT_RETURN = Phrases(
    """dont cancel|do not cancel|not cancel|cancel mat|cancel nahi|dont return|do not return
    return mat|wapas mat|रद्द मत|कैंसिल मत|वापस मत|ரத்து செய்ய வேண்டாம்|கேன்சல் பண்ண வேண்டாம்
    why cancel*|cancel kyu*|who cancel*"""
)
WANT = Phrases(
    """i want it|i want the|want my|want this|need it|need my|deliver it|send it|please deliver
    try again|chahiye|bhej do|bhejdo|bhej dijiye|le aao|le aana|aa jao|चाहिए|भेज दो|भेज दें|भेज दीजिए|ले आओ
    आ जाइए|வேண்டும்|அனுப்புங்கள்|வாருங்கள்|கொண்டு வாருங்கள்|venum|vaanga|anuppunga"""
)
ABUSE = Phrases(
    """idiot*|useless|stupid|go to hell|fool*|bastard*|fuck*|shit*|worst|wasting my time
    waste my time|waste of time|nonsense|shut up|moron*|rubbish|pathetic|dont disturb|bekaar|bekar
    pagal|bakwas|dimaag mat|dimag mat|dimag kharab|dimaag kharab|baar baar|bar bar|pareshan mat
    chutiy*|madarch*|bhench*|behench*|harami*|kutte|gadhe|kamine|nikamme|बेकार|पागल|बकवास|परेशान मत
    दिमाग मत|दिमाग खराब|बार बार|कुत्ते|हरामी|निकम्मे|गधे|பயனற்ற*|தொல்லை*|தொந்தரவு*|முட்டாள்*"""
)
OFF_TOPIC = Phrases(
    """cricket|match|score|weather|joke|movie|election|good phone|accha phone|acha phone|who won
    kaun jeeta|recommend|petrol|मैच|क्रिकेट|मौसम|फिल्म|चुटकुला|மேட்ச்|கிரிக்கெட்|வானிலை"""
)
ADDRESS_FINE = Phrases(
    """address is correct|address is right|address is fine|address correct|same address
    address sahi*|address theek*|address thik*|wahi address|address same|पता सही|पता ठीक|वही पता
    முகவரி சரி*|அதே முகவரி|address sari*"""
)
BUT = Phrases("but|lekin|magar|except|instead|लेकिन|मगर|ஆனால்|aana|aanaal")

SLOTS = {
    "morning": Phrases(
        """morning|mrng|subah|subha|savere|sawere|before noon|सुबह|सवेरे|காலை|காலையில்|காலைல|kaalai*
        kaalaila"""
    ),
    "afternoon": Phrases(
        "afternoon|aftrnoon|afternon|dopahar|dopeher|dopahr|noon|lunch|after lunch|दोपहर|மதியம்|பிற்பகல்|madhiyam|mathiyam"
    ),
    "evening": Phrases(
        """evening|evng|shaam|sham|shyam|raat|night|tonight|शाम|रात|மாலை|மாலையில்|சாயங்காலம்|சாயந்திரம்
        இரவு|maalai|saayangalam|sayangalam|saayandhiram"""
    ),
}

DAY_AFTER = Phrases(
    """day after tomorrow|the day after|day after tmrw|parso|parson|parsu|prso|परसों|परसो|நாளை மறுநாள்
    நாளைமறுநாள்|மறுநாள்|naalai marunaal|nalai marunal"""
)
TOMORROW = Phrases(
    """tomorrow|2moro|2morrow|2mrw|tomoro|tmrw|tmr|tomorow|tommorow|tommorrow|kal|कल|நாளை|நாளைக்கு|naalai|naalaikku|naalaiku
    nalaiku|nalaikku|nalai"""
)
TODAY = Phrases("today|tonight|aaj|आज|இன்று|இன்னைக்கு|innaiku|innaikku|indru")
THREE_DAYS = Phrases(
    """in 3 days|after 3 days|in three days|3 din baad|teen din baad|3 दिन बाद|तीन दिन बाद|narso
    மூன்று நாள்|3 நாள்"""
)
TOO_LATE = Phrases(
    """next week|next month|agle hafte|agle mahine|अगले हफ्ते|अगले महीने|அடுத்த வாரம்|அடுத்த மாதம்
    after a week|ek hafte baad|adutha vaaram"""
)
WEEKDAYS = [
    Phrases("monday|mon|thingal|thingal kizhamai|somvar|somwar|सोमवार|திங்கள்*|திங்கட்கிழமை"),
    Phrases("tuesday|sevvai|mangalvar|mangalwar|मंगलवार|செவ்வாய்*"),
    Phrases("wednesday|budhan|pudhan|budhvar|budhwar|बुधवार|புதன்*"),
    Phrases("thursday|viyazhan|guruvar|guruwar|गुरुवार|வியாழன்|வியாழக்கிழமை"),
    Phrases("friday|velli|shukravar|shukrawar|शुक्रवार|வெள்ளி|வெள்ளிக்கிழமை"),
    Phrases("saturday|sani kizhamai|shanivar|shaniwar|शनिवार|சனி|சனிக்கிழமை"),
    Phrases("sunday|nyayiru|ravivar|raviwar|itvar|itwar|रविवार|इतवार|ஞாயிறு|ஞாயிற்றுக்கிழமை"),
]
PAST = Phrases(
    """tha|thi|the ghar|थ|था|थी|थे|was|wasnt|yesterday|gaya tha|aaya tha|came|called|இருந்தேன்|வந்த*
    வரவில்லை"""
)
NEXT_DAY = Phrases(
    "agle din|next day|day after that|following day|अगले दिन|उसके बाद वाले दिन|அடுத்த நாள்|adutha naal"
)
NEGATED = set(words("not nahi nahin mat नहीं मत no except இல்லை வேண்டாம் vendam illa"))

MONTHS = {
    m: i
    for i, names in enumerate(
        """jan january जनवरी ஜனவரி|feb february फरवरी பிப்ரவரி|mar march मार्च மார்ச்
        apr april अप्रैल ஏப்ரல்|may मई மே|jun june जून ஜூன்|jul july जुलाई ஜூலை|aug august अगस्त ஆகஸ்ட்
        sep sept september सितंबर செப்டம்பர்|oct october अक्टूबर அக்டோபர்|nov november नवंबर நவம்பர்
        dec december दिसंबर டிசம்பர்""".replace("\n", "|").split("|"),
        start=1,
    )
    for m in names.split()
}
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_WITH_MONTH = re.compile(
    rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s*({_MONTH})(?!\w)|(?<!\w)({_MONTH})\s*(\d{{1,2}})(?!\d)"
)
DAY_NUMBER = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th|\s*(?:tarikh|taareekh|तारीख|தேதி))(?!\w)")
# "after 5" has no am or pm. "tak" and "till" are left out: they may mean "I am away until".
BARE_HOUR = re.compile(
    r"\b(?:after|around|at|by|before)\s+(\d{1,2})(?!\s*(?:\d|days?\b|din\b))(?!\w)"
)
BEFORE_NOON = re.compile(r"\b(?:before|b4)\s+(?:noon|lunch|12)\b")
UNTIL_BEFORE = {"till", "until", "til"}
UNTIL_AFTER = {"tak", "तक", "வரை", "varai"}
TIME = re.compile(
    r"(?<!\d)(\d{1,2})(?::\d\d)?\s*(am|pm|a\.m|p\.m|baje|bje|बजे|o ?clock|மணி\S*|mani\w*)"
)

HINGLISH = set(
    words(
        "nahi nahin haan hai hain ka ki ke ko karo kardo bhai kal parso chahiye mera meri mujhe kya "
        "bhej bhejo ghar subah shaam dopahar theek thik aaj tha hoon hun mat aana jao aao sahi galat "
        "wapas toh lunga pehle phir ek batao kaun abhi yaar paisa nahi kiya baad raat accha acha "
        "bhaiya paas wala wale ne diya liya raha rahi gaya gayi karna karwa dena maange prso subha bhejdo krdo bekaar tum log kyun kyu"
    )
)
TANGLISH = set(
    words(
        "naalai naalaikku naalaiku nalaiku nalaikku vaanga venum vendam venda illa illai sari seri "
        "aama aamaa kaalai kaalaila maalai saayangalam sayangalam enakku panna pannunga irukku "
        "iruppen anuppunga innaiku nandri vanakkam"
    )
)
ENGLISH = set(
    words(
        "the is i im my me it please and tomorrow today want deliver delivery evening morning "
        "afternoon come you not address near ordered order never this did have send can will was "
        "wrong missing correct here after before when where what give"
    )
)

# Every word the rules know. Another word next to a day may be a mistyped time.
AGAIN = set(words("again dobara दोबारा மீண்டும்"))
KNOWN = set().union(
    YES, NO, FILLER, AGAIN, GREETING, HINGLISH, TANGLISH, ENGLISH, *(p.tokens for p in SLOTS.values()),
    *(p.tokens for p in WEEKDAYS), *(p.tokens for p in (DAY_AFTER, TOMORROW, TODAY, WANT)),
)  # fmt: skip


def detect_language(text: str) -> str | None:
    """None when the message is too short to tell, such as "ok" or "STOP"."""
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    found = set(words(clean(text)))
    tamil, hindi, english = (len(found & s) for s in (TANGLISH, HINGLISH, ENGLISH))
    if tamil and tamil >= hindi:
        return "ta"
    if hindi and hindi * 2 >= english:
        return "hinglish"
    return "en" if english else None


@dataclass
class Message:
    """What the rules found in one message."""

    stop: bool = False
    human: bool = False
    discount: bool = False
    pay_online: bool = False
    pay_cash: bool = False
    wants_return: bool = False
    wants_delivery: bool = False
    abuse: bool = False
    off_topic: bool = False
    address_fine: bool = False
    yes: bool = False
    no: bool = False
    greeting: bool = False
    day: date | None = None
    too_late: bool = False
    slot: str | None = None
    language: str | None = None
    wants_address: bool = False
    unsure: bool = False
    tokens: list[str] = field(default_factory=list)

    @property
    def partial(self) -> bool:
        """The rules caught one detail of a longer message and may have missed the rest."""
        one_detail = bool(self.day) != bool(self.slot) or (
            self.wants_delivery and not (self.day or self.slot or self.pay_online)
        )
        return one_detail and (len(self.tokens) >= 5 or not KNOWN.issuperset(self.tokens))

    @property
    def understood(self) -> bool:
        return not self.unsure and any(
            (
                self.stop, self.human, self.discount, self.pay_online, self.pay_cash, self.wants_return,
                self.wants_delivery, self.abuse, self.off_topic, self.address_fine, self.yes,
                self.no, self.greeting, self.day, self.too_late, self.slot,
            )
        )  # fmt: skip


def read_message(text: str, today: date) -> Message:
    plain = clean(text)
    tokens = words(plain)
    m = Message(language=detect_language(text), tokens=tokens)
    asks_to_stop = STOP_MESSAGES.found(tokens) or _no_more_messages(tokens)
    if STOP_WORD.fullmatch(plain) or (asks_to_stop and not NOT_STOP.found(tokens)):
        m.stop = True
        return m

    days, too_late, negated = _find_days(plain, today)
    slots = _find_slots(plain, tokens)
    m.too_late = too_late
    m.day = next(iter(days)) if len(days) == 1 else None
    m.slot = next(iter(slots)) if len(slots) == 1 else None
    if len(days) > 1 or len(slots) > 1 or (days and too_late):
        m.day = m.slot = None
        m.unsure = True

    m.human = HUMAN.found(tokens) or ALREADY_PAID.found(tokens) or tokens in (["help"], ["agent"])
    m.discount = DISCOUNT.found(tokens)
    m.abuse = ABUSE.found(tokens)
    m.address_fine = ADDRESS_FINE.found(tokens)
    m.off_topic = OFF_TOPIC.found(tokens) and not m.slot
    if m.off_topic and NEGATED & set(tokens):
        m.off_topic = False  # "It does not match the picture" is a complaint
        m.unsure = True
    if NEXT_DAY.found(tokens):  # the day after which day?
        m.unsure = True
    if m.off_topic:
        m.day = None  # "Who won today's match?" is not a delivery date

    if PAY_ONLINE.found(tokens):
        m.pay_online = not NOT_PAY_ONLINE.found(tokens)
        m.unsure |= not m.pay_online and not m.human
    m.pay_cash = PAY_CASH.found(tokens) and not m.pay_online and not NOT_PAY_CASH.found(tokens)
    if RETURN.found(tokens) and tokens not in (["வேண்டாம்"], ["vendam"], ["venda"]):
        m.wants_return = not NOT_RETURN.found(tokens)
        # "Don't want it now, bring it tomorrow" is not a return.
        if not m.wants_return or m.day or m.slot or m.pay_online or too_late:
            m.wants_return = False
            m.unsure = True
    m.wants_delivery = not RETURN.found(tokens) and WANT.found(tokens)

    _find_yes_or_no(m, text, tokens)
    if negated and not (m.day or m.slot or m.no):
        m.unsure = True
    if not slots and any(phrases.found(tokens) for phrases in SLOTS.values()):
        m.unsure = True  # "yes, but not evening" rules a slot out without choosing one
    if (m.day or m.slot) and "?" in text and not (m.day and m.slot):
        m.unsure = True  # "Will it come tomorrow?" asks something else
    return m


def _no_more_messages(tokens: list[str]) -> bool:
    """ "Stop these messages": both ideas, close together."""
    places = [i for i, token in enumerate(tokens) if MESSAGE_WORD.found([token])]
    for i, token in enumerate(tokens):
        pair = [token, *tokens[i + 1 : i + 2]]
        if NO_MORE.found([token]) or (NO_MORE.found(pair) and not NO_MORE.found(pair[1:])):
            about_order = i > 0 and tokens[i - 1] in NOT_ABOUT_MESSAGES
            if not about_order and any(0 < abs(i - place) <= 3 for place in places):
                return True
    return False


def _find_yes_or_no(m: Message, text: str, tokens: list[str]) -> None:
    found = set(tokens)
    if not tokens:
        m.yes = bool(YES_EMOJI.search(text))
    elif found <= YES | NO | FILLER | GREETING | NO_PROBLEM:
        # Only yes/no words, so nothing else can hide in the message.
        if found & NO and not NOT_A_NO.found(tokens):
            m.no = True
        elif found & YES or YES_EMOJI.search(text) or NOT_A_NO.found(tokens):
            m.yes = True
        elif found & GREETING:
            m.greeting = True
    elif found & YES and BUT.found(tokens) and not (m.day or m.slot):
        m.unsure = True


def _find_days(plain: str, today: date) -> tuple[set[date], bool, bool]:
    """Days the customer wants, without days they rule out or mention from the past."""
    days: set[date] = set()
    negated = False
    for clause in filter(None, (c.strip() for c in CLAUSE.split(plain))):
        tokens = words(clause)
        found = _days_in(clause, tokens, today)
        if not found:
            continue
        if PAST.found(tokens):
            continue
        # "Away till Sunday" does not say which day they want.
        if NEGATED & set(tokens) or UNTIL_BEFORE & set(tokens) or _day_then_until(tokens, today):
            negated = True
            continue
        days |= found
    return days, TOO_LATE.found(words(plain)), negated


def _day_then_until(tokens: list[str], today: date) -> bool:
    return any(
        token in UNTIL_AFTER and _days_in(tokens[i - 1], [tokens[i - 1]], today)
        for i, token in enumerate(tokens)
        if i
    )


def _days_in(clause: str, tokens: list[str], today: date) -> set[date]:
    if DAY_AFTER.found(tokens):  # contains "tomorrow", so check it first
        return {today + timedelta(days=2)}
    found = set()
    if THREE_DAYS.found(tokens):
        found.add(today + timedelta(days=3))
    if TOMORROW.found(tokens):
        found.add(today + timedelta(days=1))
    if TODAY.found(tokens):
        found.add(today)
    for number, names in enumerate(WEEKDAYS):
        if names.found(tokens):
            found.add(today + timedelta(days=(number - today.weekday()) % 7))
    for match in DATE_WITH_MONTH.finditer(clause):
        day, month = match[1] or match[4], match[2] or match[3]
        found |= _calendar_day(int(day), MONTHS[month], today)
    if not DATE_WITH_MONTH.search(clause):
        for match in DAY_NUMBER.finditer(clause):
            found |= _calendar_day(int(match[1]), None, today)
    return found


def _calendar_day(day: int, month: int | None, today: date) -> set[date]:
    """The next date that matches, up to a year ahead."""
    for offset in range(366):
        candidate = today + timedelta(days=offset)
        if candidate.day == day and month in (None, candidate.month):
            return {candidate}
    return set()


def _find_slots(plain: str, tokens: list[str]) -> set[str]:
    if BEFORE_NOON.search(plain):
        return {"morning"}
    found = {name for name, phrases in SLOTS.items() if phrases.found(tokens)}
    if found:
        clock = {int(match[1]) for match in TIME.finditer(plain)}
        if len(found) == 1 and clock and not any(_fits(hour, *found) for hour in clock):
            return set(SLOTS)  # "I work nights, come after 1": the two do not agree
        return _without_negated(plain, found)
    for match in TIME.finditer(plain):
        hour, unit = int(match[1]), match[2]
        if not 1 <= hour <= 23:
            continue
        if unit.startswith("p") and hour < 12:
            hour += 12
        elif not unit.startswith("a") and hour < 8:
            hour += 12  # nobody means 5 at night
        found.add(_slot_of(hour))
    if not found and (match := BARE_HOUR.search(plain)) and 1 <= int(match[1]) <= 12:
        hour = int(match[1])
        found.add(_slot_of(hour + 12 if hour < 8 else hour))
    return found


def _fits(hour: int, slot: str) -> bool:
    """Whether an hour without am or pm can belong to the slot. People say "4 in the evening"."""
    return any(
        {"morning": 5 <= h < 12, "afternoon": 12 <= h < 17, "evening": 16 <= h <= 24}[slot]
        for h in (hour, hour + 12)
    )


def _slot_of(hour: int) -> str:
    return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"


def _without_negated(plain: str, found: set[str]) -> set[str]:
    """ "Shaam nahi, subah" means morning only."""
    kept = set(found)
    tokens = words(plain)
    for name in found:
        for i, token in enumerate(tokens):
            if SLOTS[name].found([token]):
                after = tokens[i + 1] if i + 1 < len(tokens) else ""
                before = tokens[i - 1] if i else ""
                if after in NEGATED or before == "not":
                    kept.discard(name)
    return kept
