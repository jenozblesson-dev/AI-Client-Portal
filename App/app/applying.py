"""POR-6 for a new person: an application with a photo ID and a proof of address.

Nobody is looked up here. This file does not know the door file or a drawer, so no page can tell if we know the person already. A draft is only in the memory of this
program. The papers go straight to the CRM. After the application was sent, only its number stays, with the date of birth and the phone number for the look at its status."""
import hashlib
import re
import secrets
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from app import application_form, reading
from app.allowed import OPTIONS, PRODUCTS
from app.connections import NoAnswer
from app.contact import looks_right
from app.record import POR_6
from app.rules import in_words, rule, text
from app.signing import Wrong
from app.withdrawal import in_pounds

PENSION, ISA, ACCOUNT = PRODUCTS
KINDS, WAYS = ("One single payment", "Monthly payment", "Transfer from another provider"), ("Email", "Phone", "Letter")
PHOTO, PROOF = "Photo ID", "Proof of address"
READ = {"full_name": PHOTO, "date_of_birth": PHOTO, "address": PROOF}  # which paper says what
PERSON = {"full_name": "full name", "date_of_birth": "date of birth", "address": "home address with postcode", "country": "country where you live", "nationality": "nationality", "job": "job", "phone": "phone number"}
REST = {"email": "email address", "first_amount": "amount of the first payment", "amount": "total amount", "money_from": "where the money comes from", "ni_number": "National Insurance number"}
CHOICES = {"option": ("investment option", OPTIONS), "first_kind": ("kind of the first payment", KINDS), "prefers": ("how we contact you", WAYS)}
TICKS = {"over_18": "I am 18 or over.", "in_uk": "I live in the United Kingdom for tax purposes.", "within_limit": "I will stay within the yearly limit of 20,000 pounds across all my ISAs."}
NO_NI = "no_ni"
LONGEST = {"money_from": 200, "address": 90}
MOST_DRAFTS = 500


class Paused(Exception):
    """Too many in the last hour."""


@dataclass
class Draft:
    browser: str
    until: datetime
    product: str = ""
    people: int = 1
    papers: list = field(default_factory=list)  # [{"file", "type", "place"}]
    papers_at: datetime = None
    read: dict = None  # {box: value}, once it is settled
    in_time: bool = True
    typed: dict = None
    ready: bool = False  # the form had no gap
    tokens: list = field(default_factory=list)
    sent: str = ""  # the number of the application. Everything else is empty then


def fits(name, both):
    """One value on which both tools agree and which has the right form, or nothing."""
    first, second = (" ".join(one.split()) if isinstance(one, str) else "" for one in both)
    if not first or first.casefold() != second.casefold() and name != "address":
        return ""
    if name == "address":
        parts = reading.boxes(both)
        return ", ".join(parts.values()) if all(parts.values()) else ""
    if name == "date_of_birth":
        return first if born_right(first, date.max) else ""
    return first if len(first) <= 60 and len(first.split()) <= 6 and re.fullmatch(r"[^\W\d_]+(?:(?:[ '-]|\. )[^\W\d_]+)*", first) else ""


def born_right(words, today):
    try:
        return re.fullmatch(r"\d{4}-\d\d-\d\d", words) and date(1900, 1, 1) <= date.fromisoformat(words) < min(today, date(2100, 1, 1))
    except ValueError:
        return False


def digits(phone):
    return re.sub(r"\D", "", phone)


def ni_number(words):
    """QQ 12 34 56 C, however it was typed, or nothing."""
    plain = re.sub(r"\s", "", words).upper()
    return " ".join((plain[:2], plain[2:4], plain[4:6], plain[6:8], plain[8])) if re.fullmatch(r"[A-Z]{2}\d{6}[A-D]", plain) else ""


def money(words):
    amount = in_pounds(words)
    return f"{amount:,.0f}" if amount == amount.to_integral() else f"{amount:,.2f}"


def tax_year(day):
    first = day.year if (day.month, day.day) >= (4, 6) else day.year - 1
    return f"{first} to {first + 1}"


def fields(draft):
    """The names of all boxes of this application."""
    return [f"{name}{place}" for place in range(1, draft.people + 1) for name in PERSON] + list(REST) + list(CHOICES) + [NO_NI, *TICKS]


def gaps(draft, today):
    """What is missing or not right, in the words of the page, in the order of the page."""
    typed, found = draft.typed, []
    for place in range(1, draft.people + 1):
        for name, words in PERSON.items():
            value = typed[f"{name}{place}"]
            right = {"date_of_birth": lambda: born_right(value, today), "address": lambda: looks_right("address", value), "phone": lambda: looks_right("phone", value)}.get(name, lambda: len(value) >= 2)()
            if not right:
                found.append(words + (f" of person {place}" if draft.people > 1 else ""))
    found += [REST["email"]] if not looks_right("email", typed["email"]) else []
    found += [words for name, (words, options) in CHOICES.items() if typed[name] not in options]
    found += [REST[name] for name in ("first_amount", "amount") if in_pounds(typed[name]) <= Decimal(0)]
    found += [REST["money_from"]] if len(typed["money_from"]) < 3 else []
    if draft.product != ACCOUNT and bool(ni_number(typed["ni_number"])) == (typed[NO_NI] == "yes"):
        found.append(REST["ni_number"])
    if draft.product == ISA and not all(typed[name] == "yes" for name in TICKS):
        found.append("the three lines for an ISA")
    return found


def not_shown(draft):
    """The boxes with a letter that our form cannot show."""
    names = {f"{name}{place}": words for place in range(1, draft.people + 1) for name, words in PERSON.items()} | REST
    return [words for name, words in names.items() if not application_form.can_show(draft.typed[name])]


def answers(draft, today):
    """In the words of the company's own form."""
    typed, signed_on = draft.typed, in_words(today)
    people = [{name: in_words(typed[f"{name}{place}"]) if name == "date_of_birth" else typed[f"{name}{place}"] for name in PERSON if name != "phone"} for place in range(1, draft.people + 1)]
    isa = draft.product == ISA
    return {"client_type": "Joint clients" if draft.people > 1 else "Individual", "product": draft.product, "option": typed["option"], "first_kind": typed["first_kind"], "first_amount": money(typed["first_amount"]),
            "amount": money(typed["amount"]), "money_from": typed["money_from"], "main_contact": people[0]["full_name"] if draft.people > 1 else "", "phone": typed["phone1"], "email": typed["email"],
            "letters_to": "My home address", "prefers": typed["prefers"], "how_met": "I applied by post or online", "people": people, "signed": [(one["full_name"], signed_on) for one in people],
            "ni_number": ni_number(typed["ni_number"]) if draft.product != ACCOUNT else "", "no_ni_number": draft.product != ACCOUNT and typed[NO_NI] == "yes",
            "tax_year": tax_year(today) if isa else "", "isa_declaration": isa}


class Applying:
    def __init__(self, database, clock, signing, crm, reader, switches):
        self.database, self.clock, self.signing, self.crm, self.reader, self.switches = database, clock, signing, crm, reader, switches
        self.lock, self.drafts, self.times = threading.RLock(), {}, {}  # {secret of the cookie: Draft} and {(what, who): [times]}
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS applications (number TEXT, born TEXT, phone TEXT, at TEXT)")

    # Limits. They count in memory, by a fingerprint of the phone number and a random number of the browser

    def _used(self, what, who):
        first = self.clock() - timedelta(hours=1)
        self.times = {key: kept for key, times in self.times.items() if (kept := [at for at in times if first < at <= self.clock()])}
        return len(self.times.get((what, who), []))

    def _use(self, what, who, many=1):
        with self.lock:
            if self._used(what, who) + many > rule(what, self.clock()):
                raise Paused
            self.times.setdefault((what, who), []).extend([self.clock()] * many)

    # The draft

    def start(self, browser, product, people):
        """Gives the secret for the cookie."""
        now, secret = self.clock(), secrets.token_urlsafe(32)
        with self.lock:
            self.drafts = {key: one for key, one in self.drafts.items() if now < one.until}
            while len(self.drafts) >= MOST_DRAFTS:
                self.drafts.pop(next(iter(self.drafts)))
            self.drafts[secret] = Draft(browser or secrets.token_urlsafe(16), self._until(), product, people)
        return secret

    def _until(self):
        return self.clock() + timedelta(minutes=rule("application_minutes", self.clock()))

    def draft(self, secret):
        with self.lock:
            found = self.drafts.get(secret)
            if not found or self.clock() >= found.until:
                self.drafts.pop(secret, None)
                return None
            found.until = self._until()
            return found

    # The papers

    def take_papers(self, draft, files):
        """files: [(type, place, name, data, ending)]. They go to the CRM at once and are not kept here."""
        self._use("application_papers_an_hour", draft.browser, len(files))
        now = self.clock()
        draft.papers = [{"type": kind, "place": place, "file": self.crm.application_paper(now, name, data, ending, kind)} for kind, place, name, data, ending in files]
        draft.papers_at, draft.read, draft.typed, draft.ready, draft.in_time = now, None, None, False, True

    def look(self, draft):
        """What the CRM read, or None while it still reads. After the time is over it stays over."""
        if draft.read is not None:
            return draft.read
        if not self.switches.may(POR_6):
            draft.read = {}
            return draft.read
        found, waits = {}, False
        for paper in draft.papers:
            try:
                values = self.reader.values(paper["file"])
            except NoAnswer:
                values = None
            waits = waits or values is None
            for name, kind in READ.items():
                if kind == paper["type"] and values and name in values:
                    found[f"{name}{paper['place']}"] = fits(name, values[name])
        if waits and (self.clock() - draft.papers_at).total_seconds() < rule("paper_read_seconds", self.clock()):
            return None
        draft.in_time, draft.read = not waits, {name: value for name, value in found.items() if value}
        return draft.read

    def type(self, draft, typed):
        """Keeps what was typed. Gives (the gaps, the boxes with letters that the form cannot show, two people with one phone)."""
        today = self.clock().date()
        draft.typed = {name: " ".join(typed.get(name, "").split())[:LONGEST.get(name.rstrip("12"), 60)] for name in fields(draft)}
        found = gaps(draft, today), not_shown(draft), draft.people > 1 and digits(draft.typed["phone1"]) == digits(draft.typed["phone2"])
        draft.ready = not any(found)
        return found

    # The signature

    @staticmethod
    def _key(kind, words):
        return f"{kind} {hashlib.sha256(words.encode()).hexdigest()[:32]}"

    def send_codes(self, draft):
        phones = [draft.typed[f"phone{place}"] for place in range(1, draft.people + 1)]
        with self.lock:
            if self._used("applications_an_hour", draft.browser) >= rule("applications_an_hour", self.clock()):
                raise Paused
            for phone in phones:
                self._use("application_codes_an_hour", self._key("phone", digits(phone)))
        draft.tokens = [self.signing.code_for(self._key("phone", digits(phone)), phone, "apply_code_message") for phone in phones]

    def send(self, draft, codes):
        """Every person's code must be right. Then the form and one item go to the CRM."""
        with self.lock:
            if draft.sent:
                return
            tokens, draft.tokens = draft.tokens, []
            if not tokens:
                raise Wrong
            for place, (token, code) in enumerate(zip(tokens, codes, strict=True), 1):
                self.signing.check_code_for(self._key("phone", digits(draft.typed[f"phone{place}"])), token, code)
            self._use("applications_an_hour", draft.browser)
            now, number = self.clock(), f"P{secrets.randbelow(10 ** 8):08}"
            names = {place: draft.typed[f"full_name{place}"] for place in range(1, draft.people + 1)}
            with self.database.change() as db:
                db.execute("DELETE FROM applications WHERE at < ?", [(now - timedelta(days=rule("application_keep_days", now))).isoformat()])
                for place in names:
                    db.execute("INSERT INTO applications VALUES (?, ?, ?, ?)", [number, draft.typed[f"date_of_birth{place}"], draft.typed[f"phone{place}"], now.isoformat()])
            self.crm.application(now, number, application_form.drawn(answers(draft, now.date())), [{"file": one["file"], "type": one["type"], "person": names[one["place"]]} for one in draft.papers])
            draft.sent, draft.typed, draft.read, draft.papers = number, None, None, []

    # How far it is

    def ask_status(self, number, born):
        """The same answer for every number. A code goes out only when the two belong together."""
        number = number.strip().upper()[:20]
        key = self._key("application", number)
        self._use("application_codes_an_hour", key)
        first = (self.clock() - timedelta(days=rule("application_keep_days", self.clock()))).isoformat()
        found = self.database.rows("SELECT phone FROM applications WHERE number = ? AND born = ? AND at >= ?", [number, born.strip(), first])
        return f"{number}|{self.signing.code_for(key, found[0]['phone'] if found else None, 'apply_look_message')}"

    def status(self, token, code):
        """(word, papers that we need). NoAnswer when the CRM says nothing, or something that we do not know."""
        number, _, token = (token or "").partition("|")
        self.signing.check_code_for(self._key("application", number), token, code)
        return self.reader.status(number)


def shown_status(word, papers, today):
    """The word, and one fixed sentence for some of them."""
    if word == "We need something from you":
        return word, text("apply_need_papers", today, what=", ".join(papers)) if papers else text("apply_read_message", today)
    return word, text("apply_checked", today) if word == "Being checked" else ""
