"""The 6 checks before an answer of the AI is shown. Each one is plain code. When one is not sure, the answer is not shown."""
import json
import re
from decimal import Decimal

from app.rules import DATA, HIDDEN_WORDS, looks_hidden, rule

ADVICE = json.loads((DATA / "advice-words.json").read_text(encoding="utf-8"))["words"]
MOST_SENTENCES = 5
WHY = {1: "a number, a day or a request number is not in the facts", 2: "it holds a name, an address, a phone number, an email address or a client number", 3: "it holds a word that we never use with clients",
       4: "it holds words of advice, or words that calm the client, or it answers a question about a request with Yes or No", 5: "a fixed text is missing", 6: "it has not between 1 and 5 sentences in English, it makes a promise, or it gives a reason that is not in the facts"}
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
WORD_NUMBERS = {name: value for value, name in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
WORD_NUMBERS |= {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "half": Decimal("0.5"), "dozen": 12}
BIG = re.compile(r"\b(hundreds?|thousands?|millions?|k)\b|\d(k|m)\b", re.I)
DAY = re.compile(rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? )?({MONTHS})(?: (\d{{1,2}})(?:st|nd|rd|th)?(?!\d))?(?:,? (\d{{4}}))?\b")
ISO = re.compile(r"\b\d{4}-\d\d-\d\d\b|\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b")
NUMBER = re.compile(r"(?<![\w.,])[£$€]?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?![\d])")
UNIT = re.compile(r"\s*(pounds?|%|percent|working days?|days?|weeks?|months?|years?|units?|pence)", re.I)
REQUEST = re.compile(r"\bW\d{2,6}\b")
CLOCK = re.compile(r"\b\d{1,2}:\d\d\b")
CONTACT = re.compile(r"\S+@\S+|\bFW\s?\d{3,}|\bAC\s?\d{3,}|\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}\b|\b\d{2}-\d{2}-\d{2}\b|\b\d{8}\b|\b[A-Z]{2}\d{2}[A-Z]{4}")
PHONE = re.compile(r"(?<!\d)(?:\+44|0)(?:[\s-]?\d){9,10}(?!\d)")
CAPITAL = re.compile(r"(?<![.!?:]\s)(?<!^)(?<![.!?:]\s[\"'])\b[A-Z][a-z]+(?:['’-][A-Z]?[a-z]+)*\b")
KNOWN = set(f"""{MONTHS.replace('|', ' ')} Monday Tuesday Wednesday Thursday Friday Saturday Sunday Personal Pension Pensions Investment Account Accounts Stocks Shares Steady Balanced Growth Fernhaven Wealth Customer Services
    Client Care Wise Money Helper Financial Ombudsman Service Conduct Authority Request Received Being Paid Approved Came Ended Data Protection Officer Photo Proof English""".split())
PROMISE = re.compile(r"""\b(will|shall|.ll)\ (\w+\ )?(arrive|be\ (paid|there|sent|with\ you|in\ your|approved|done|ready|finished)|reach|receive|get|pay|have\ (it|the\ money)|go\ up|rise|grow|increase|be\ worth)\b|\bguarantee|\bpromis|\bwithout\ (any\ )?doubt|\bdefinitely|\bcertainly|\bfor\ sure
    |\b(arrives?|is\ paid|be\ there)\ (today|tomorrow|on\ (Mon|Tues|Wednes|Thurs|Fri)day|by|next)\b""", re.X | re.I)
REASON = re.compile(r"\b(because|due to|the reason|mistakes?|errors?|delay(?:s|ed)?)\b", re.I)
YES_NO = re.compile(r"^\W*(yes|no)\b", re.I)
ENGLISH = set("the a an is are was were you your we our it this that of in on at to for and or not no by with from can has have had there as under now each than one took working days pounds paid worth holds costs percent there"
              .split())


def _value(words):
    return Decimal(words.replace(",", "")).normalize()


def _days(words):
    """{(day, month, year)}, with None for a part that is not written."""
    return {(match[1] or match[3], match[2], match[4]) for match in DAY.finditer(words)}


def _numbers(words):
    """{(number, unit)}. Days, times and request numbers are looked at on their own."""
    words = CLOCK.sub(" ", REQUEST.sub(" ", ISO.sub(" ", DAY.sub(" ", words))))
    found = set()
    for match in NUMBER.finditer(words):
        unit = UNIT.match(words, match.end())
        kind = unit[1].lower().rstrip("s").replace("percent", "%") if unit else "pound" if match[0][0] == "£" else None
        found.add((_value(match[1]), kind))
    for match in re.finditer(rf"\b({'|'.join(WORD_NUMBERS)})\b", words, re.I):
        unit = UNIT.match(words, match.end())
        if match[1].lower() != "one" or unit:  # "this one" is no number
            found.add((Decimal(WORD_NUMBERS[match[1].lower()]).normalize(), unit[1].lower().rstrip("s") if unit else None))
    return found


def _new_number(answer, facts):
    """What has digits and is not in the facts, or stands beside another unit than there."""
    found = [*(set(REQUEST.findall(answer)) - set(REQUEST.findall(facts))), *(set(CLOCK.findall(answer)) - set(CLOCK.findall(facts))), *(match[0] for pattern in (ISO, BIG) for match in pattern.finditer(answer))]
    there = _days(facts)
    found += [" ".join(filter(None, (number, month, year))) for number, month, year in _days(answer)
              if not any(month == other[1] and number in (None, other[0]) and year in (None, other[2]) for other in there)]
    known = _numbers(facts)
    for sentence in re.split(r"(?<=[.!?])\s+", facts):  # "three days from an ISA, five from an Investment Account": the five are days too
        here = _numbers(sentence)
        known |= {(value, unit) for value, own in here if own is None for _, unit in here}
    return found + [f"{value:f} {unit or ''}".strip() for value, unit in _numbers(answer) if not any(value == other and (unit is None or unit == other_unit) for other, other_unit in known)]


def _somebody(answer, facts, drawer, our_phone):
    ours = {found.replace(" ", "") for found in (our_phone, *PHONE.findall(facts))}  # in the facts a phone number is always our own, also one that comes later
    found = [match[0] for match in CONTACT.finditer(answer)] + [match[0] for match in PHONE.finditer(answer) if match[0].replace(" ", "") not in ours]
    own = {part.lower() for name in (drawer["for"], *drawer["holders"], (drawer["bank"] or {}).get("name", "")) for part in re.findall(r"[^\W\d_]{3,}", name)} - {"and"}
    street = drawer["contact"]["address"].split(",")[0].lower()
    found += [part for part in own if re.search(rf"\b{re.escape(part)}\b", answer, re.I)] + [street] * (street in answer.lower())
    return found + [name for name in CAPITAL.findall(answer) if name not in KNOWN and not re.search(rf"\b{re.escape(name)}\b", facts)]


LOOSE = re.compile(r"""(?<=[.!?])[\s"'`,;:{}\[\]]*(?:\b(?:true|false|yes|no|uses|answer|answered)\b[\s"'`,;:.={}\[\]]*)+$""", re.I)


def without_loose_words(answer):
    """The AI fills in a form. A word of that form at the end, such as "true", belongs to no sentence."""
    return LOOSE.sub("", answer).strip()


def _sentences(answer):
    return [part for part in re.split(r"(?<=[.!?])\s+(?=[\"'A-Z\d£])", answer.strip()) if part]


def count(answer):
    return len(_sentences(answer))


def _english(sentence):
    words = re.findall(r"[^\W\d_]+", sentence.lower())
    return len(words) < 4 or bool(ENGLISH & set(words))


def advice_words(words):
    return [one for one in ADVICE if re.search(rf"(?<!\w){re.escape(one)}(?!\w)", words, re.I)]


def problems(answer, facts, drawer, today, required=(), shown="", about_a_request=False):
    """[(number of the check, the word that failed)]. "facts" are the lines of the packet. "required" are fixed texts that must stand in what is shown."""
    facts, sentences = "\n".join(facts), _sentences(answer)
    found = [(1, word) for word in _new_number(answer.replace(rule("client_phone", today), ""), facts)] + [(2, word) for word in _somebody(answer, facts, drawer, rule("client_phone", today))]
    found += [(3, word) for word in HIDDEN_WORDS if looks_hidden(answer, [word])]
    found += [(4, word) for word in advice_words(answer)] + [(4, match[1]) for match in [about_a_request and YES_NO.search(answer)] if match]
    found += [(5, "") for words in required if words not in shown]
    found += [(6, f"{len(sentences)} sentences")] * (not 1 <= len(sentences) <= MOST_SENTENCES) + [(6, one) for one in sentences if not _english(one)] + [(6, match[0]) for match in PROMISE.finditer(answer)]
    return found + [(6, match[0]) for match in REASON.finditer(answer) if not re.search(rf"\b{re.escape(match[0])}\b", facts, re.I)]


def look(*given, **more):
    """The numbers of the checks that failed."""
    return sorted({number for number, _ in problems(*given, **more)})
