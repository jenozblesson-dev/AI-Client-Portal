"""A request for money: the checks of the form, the page to read, a new code, and the sending to core admin.

All checks run here, whatever the page in the browser said. Nothing is kept to be sent later. Each form has a number of its own, and core admin
takes the same number only once."""
import re
import secrets
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from app import updates
from app.allowed import BANK_ACCOUNT
from app.connections import NotPossible
from app.rules import rule, text

FIELDS = ("account", "amount", "everything", "same_day", "pension_wise")
SCAM = "told"  # the answer to the question about a caller. It is never kept, so it is asked each time
WISE = ("Book it for me", "I had one", "No, thank you")
BANK_FIELD = re.compile(r"bank|sort|iban|payee|account.?(number|name)", re.I)
REFUSALS = {"account": "form_account", "amount": "amount_too_high", "too young": "pension_too_young", "same day": "same_day_no"}
COUNTS, CALL_FIRST = "The sign-in counts", "Call first"
STOPPABLE = ("Received", "Being checked", "Approved", "Came back")
MOST_OPEN = 1000  # forms that wait for a code at the same time
PENSION = "Personal Pension"


class Gone(Exception):
    """This form does not exist for this client, or it is from another day."""


@dataclass
class Prepared:
    """A form that was checked. The client can read it and has not sent it yet."""
    client: str
    asked: dict
    estimate: dict
    at: datetime
    code_token: str = ""
    confirmed: bool = False  # the right code was typed
    number: str = ""  # from core admin
    lock: threading.Lock = field(default_factory=threading.Lock)


def fields(form):
    """Only these fields are read. A field such as "client" is not looked at."""
    return {name: str(form.get(name) or "").strip() for name in FIELDS}


def names_a_bank_account(form):
    return any(BANK_FIELD.search(name) for name in form if name not in FIELDS)


def _account(drawer, typed):
    return next((one for one in drawer["accounts"] if one["account"] == typed["account"]), None)


def waits(account):
    """For its first money."""
    return not account["opened"]


def first_from_pension(drawer):
    """The client is old enough and has not taken money from the pension yet, so Pension Wise is offered."""
    pension = drawer["pension"] or {}
    return bool(pension.get("old_enough")) and not pension["first_money_taken_on"]


def in_pounds(words):
    """What a client typed, or 0 when it is no amount."""
    amount = re.sub(r"[£,\s]", "", words)
    return Decimal(amount).quantize(Decimal("0.01")) if re.fullmatch(r"\d{1,12}(\.\d{1,2})?", amount) else Decimal(0)


def problem(drawer, typed, told, today):
    """The sentence for the client when the form cannot go on, or None."""
    account = _account(drawer, typed)
    if not account or waits(account):
        return text("form_account", today)  # the same for the account of somebody else and for one that does not exist
    pension = account["product"] == PENSION
    if pension and not (drawer["pension"] or {}).get("old_enough"):
        return text("pension_too_young", today)
    if not typed["everything"]:
        if not in_pounds(typed["amount"]):
            return text("form_amount", today)
        if in_pounds(typed["amount"]) > Decimal(account["total"]):
            return text("amount_too_high", today)
    if told != "no" or pension and first_from_pension(drawer) and typed["pension_wise"] not in WISE:
        return text("form_answers", today)
    return None


class Withdrawals:
    def __init__(self, database, clock, signing, core, crm):
        self.database, self.clock, self.signing, self.core, self.crm = database, clock, signing, core, crm
        self.prepared, self.lock = {}, threading.Lock()  # {number of the form: Prepared}
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS sent (client TEXT, number TEXT, account TEXT, asked TEXT, same_day INTEGER, aim TEXT, joint INTEGER, at TEXT, PRIMARY KEY (client, number))")
            db.execute("CREATE TABLE IF NOT EXISTS callers (client TEXT, at TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS problems (day TEXT, words TEXT, PRIMARY KEY (day, words))")
            db.execute("CREATE TABLE IF NOT EXISTS stops (client TEXT, number TEXT, at TEXT, PRIMARY KEY (client, number))")

    def told_by_a_caller(self, session, typed):
        """The question in the form was answered with yes. Nothing is sent to core admin. Client Care and the team leader get the case."""
        self.call_first(session)
        self.crm.send("case", session.client, self.clock(), to=["clientcare", "teamleader"], what="The client says that somebody asked them to move money, or told them what to write.",
                      account=typed["account"][:20], amount="everything" if typed["everything"] else typed["amount"][:20])

    def call_first(self, session):
        """For the days of phone_changed_days a person calls before money leaves, and the client is not told."""
        with self.database.change() as db:
            db.execute("INSERT INTO callers VALUES (?, ?)", [session.client, self.clock().isoformat()])
        with self.lock:  # a form that waits for its code cannot be sent any more
            self.prepared = {key: one for key, one in self.prepared.items() if one.client != session.client}

    def key_refused(self):
        """For the Home page of headservice and admin, once a day and without the client."""
        with self.database.change() as db:
            db.execute("INSERT OR IGNORE INTO problems VALUES (?, ?)", [f"{self.clock():%Y-%m-%d}", "The portal and core admin were not started together."])

    def _told_lately(self, session):
        now = self.clock()
        first = f"{(now - timedelta(days=rule('phone_changed_days', now))).date()}"
        return bool(self.database.rows("SELECT 1 FROM callers WHERE client = ? AND at >= ?", [session.client, first]))

    def prepare(self, session, drawer, typed):
        """Core admin works out the sum. Gives the number of the form. Raises Closed, NoAnswer or NotPossible."""
        now = self.clock()
        pension = _account(drawer, typed)["product"] == PENSION
        asked = {"client": session.client, "account": typed["account"], "amount": "everything" if typed["everything"] else f"{in_pounds(typed["amount"])}", "same_day": typed["same_day"] == "yes",
                 "pension_wise": typed["pension_wise"] if pension and first_from_pension(drawer) else None, "other_holder_must_agree": len(drawer["holders"]) > 1}
        one, key = Prepared(session.client, asked, self.core.estimate(asked), now), secrets.token_urlsafe(24)
        with self.lock:
            while len(self.prepared) >= MOST_OPEN:
                self.prepared.pop(next(iter(self.prepared)))
            self.prepared[key] = one
        return key, one

    def _own(self, session, key):
        one = self.prepared.get(key)
        if not one or one.client != session.client or one.at.date() != self.clock().date():
            raise Gone
        return one

    def send_code(self, session, key):
        one = self._own(session, key)
        one.code_token = self.signing.new_code(session)

    def send(self, session, key, code):
        """Gives the number of the request. A second click waits for the first one and gets the same number. Raises Wrong, Pause, Gone, or what core admin
        said. When nobody knows if a request arrived, the same form can be sent again: core admin knows its number."""
        one = self._own(session, key)
        with one.lock:
            if one.number:
                return one.number
            if not one.confirmed:
                self.signing.check_new_code(session, one.code_token, code)
                one.confirmed = True
            proof = COUNTS if self.signing.counts_as_proof(session) and not self._told_lately(session) else CALL_FIRST
            try:
                number, aim = self.core.send(one.asked | {"form": key, "proof": proof})
            except NotPossible:
                one.confirmed = False
                raise
            with self.database.change() as db:
                db.execute("INSERT INTO sent VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [session.client, number, one.asked["account"], one.estimate["before_tax"], one.asked["same_day"], aim,
                                                                                one.asked["other_holder_must_agree"], self.clock().isoformat()])
                updates.add(db, session.client, self.clock(), updates.ASKED_FOR_MONEY, number)
            one.number = number
            return number

    def sent(self, session, number):
        """What the confirmation shows, or None."""
        found = self.database.rows("SELECT * FROM sent WHERE client = ? AND number = ?", [session.client, number])
        return found[0] if found else None

    def with_new_ones(self, session, drawer):
        """The drawer comes once a minute. Until then a request that core admin has taken is shown as received."""
        now = self.clock()
        there = {one["number"] for one in drawer["requests"]}
        since = (now - timedelta(minutes=rule("drawer_old_minutes", now))).isoformat()
        new = [{"number": one["number"], "account": one["account"], "asked": one["asked"], "asked_on": one["at"][:10], "same_day": bool(one["same_day"]), "step": "Received", "aim": one["aim"],
                "paid_on": None, "paid": None, "tax": None, "late": False, "needed": [] if drawer["bank"] else [BANK_ACCOUNT]}
               for one in self.database.rows("SELECT * FROM sent WHERE client = ? AND at >= ? ORDER BY at DESC", [session.client, since]) if one["number"] not in there]
        return drawer | {"requests": new + drawer["requests"]}

    def stop(self, session, request):
        """ "I changed my mind". One message for each request, whatever its step is. The page never says if it can still be stopped."""
        now = self.clock()
        with self.database.change() as db:
            new = db.execute("INSERT OR IGNORE INTO stops VALUES (?, ?, ?)", [session.client, request["number"], now.isoformat()]).rowcount
        if new:
            self.crm.send("stop", session.client, now, to=["service"], what="The client asks to stop a request.", number=request["number"])

    def asked_to_stop(self, session, number):
        return bool(self.database.rows("SELECT 1 FROM stops WHERE client = ? AND number = ?", [session.client, number]))
