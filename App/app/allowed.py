"""The list of what a drawer may hold, field by field, with the allowed values.

What is not on this list does not pass. When a value is wrong, the last good one stays, so a page never shows a gap. Each problem goes to
one of two lists. A field or a value that hints at a hidden matter is told to the MLRO only, and to nobody else."""
import re
from datetime import date

from app.rules import looks_hidden

STEPS = ("Received", "Being checked", "Approved", "Paid", "Came back", "Ended")
PRODUCTS = ("Personal Pension", "Stocks and Shares ISA", "Investment Account")
OPTIONS = ("Steady", "Balanced", "Growth")
PAPERS = ("Photo ID", "Proof of address")
# The steps of a complaint that a client may read, and the text for each. "Complaint received" and "Complaint closed" are not here on purpose
COMPLAINT_STEPS = {"Acknowledgement sent": "complaint_confirmed", "Question sent, waiting for the client": "complaint_question", "Client replied": "complaint_replied",
                   "Waiting for a decision": "complaint_deciding", "Final letter sent": "complaint_letter"}
CHARGE, CHARGE_BACK = "Charge: ", "Charge given back: "
CHARGES = ("monthly charge", "same-day payment", "paper statements", "copy of an old statement", "opening an account")
# Core admin owns this list. Nothing else may arrive
KINDS = ("Payment in", "Withdrawal", "Tax for HMRC", "Withdrawal returned", "Tax relief", "Transfer in", "Transfer out",
         *(CHARGE + name for name in CHARGES), *(CHARGE_BACK + name for name in CHARGES))
# Parts of field names that say that something hidden arrived. The name of any other unknown field is told to headservice and admin
HIDDEN_FIELDS = ("rating", "risk", "stage", "hold", "stop", "freeze", "frozen", "reason", "approv", "warning", "sign", "note", "screen",
                 "review", "suspic", "double", "duplicate", "pep", "aml", "wealth", "alert", "flag", "limit", "staff")



def one_of(*values):
    return lambda value: value in values and type(value) is type(values[0])


def like(pattern):
    return lambda value: isinstance(value, str) and re.fullmatch(pattern, value) is not None


def day(value):
    try:
        return isinstance(value, str) and len(value) == 10 and bool(date.fromisoformat(value))
    except ValueError:
        return False


def words(value):
    return isinstance(value, str) and 0 < len(value) <= 300


def or_none(check):
    return lambda value: value is None or check(value)


yes_or_no = one_of(True, False)
pounds, units, price = like(r"-?\d{1,12}\.\d\d"), like(r"\d{1,12}\.\d{4}"), like(r"\d{1,6}\.\d{4}")
client_number, account_number, request_number = like(r"FW\d{4}"), like(r"AC\d{4}-\d{1,2}"), like(r"W\d{3,6}")
minute = like(r"\d{4}-\d\d-\d\dT\d\d:\d\d")


class List:
    """Many of the same. The key finds the last good version of one of them. With "stays", one that was there does not disappear because
    its new version is wrong. With "closed", a wrong value in one of these fields is a hint, so only the MLRO is told."""
    def __init__(self, shape, *key, stays=False, closed=()):
        self.shape, self.key, self.stays, self.closed = shape, key, stays, closed


BANK_ACCOUNT = "bank account"
NEEDED = (BANK_ACCOUNT, "amount")  # what a request may wait for from the client
DRAWER = {
    "format": one_of(1), "client": client_number, "made_at": minute, "for": words, "holders": lambda value: isinstance(value, list) and bool(value) and all(map(words, value)),
    "accounts": List({"account": account_number, "product": one_of(*PRODUCTS), "option": or_none(one_of(*OPTIONS)), "opened": or_none(day), "units": units, "price": or_none(price), "price_day": or_none(day),
                      "invested": pounds, "cash": pounds, "total": pounds, "values": List({"day": day, "total": pounds}, "day")}, "account", stays=True),
    "movements": List({"day": day, "kind": one_of(*KINDS), "account": account_number, "amount": pounds, "request": or_none(request_number)}, "day", "account", "amount", "request", stays=True),
    "requests": List({"number": request_number, "account": account_number, "asked": pounds, "asked_on": day, "same_day": yes_or_no, "step": one_of(*STEPS), "aim": day,
                      "paid_on": or_none(day), "paid": or_none(pounds), "tax": or_none(pounds), "late": yes_or_no, "needed": lambda value: isinstance(value, list) and all(one in NEEDED for one in value)},
                     "number", stays=True, closed=("step", "needed")),
    "contact": {"email": words, "phone": words, "address": words, "address_changed_on": or_none(day)},
    "bank": {"name": words, "last4": like(r"\d{4}")},
    "messages": List({"day": day, "from": one_of("client", "us"), "words": lambda value: isinstance(value, str) and bool(value.strip())}, "day", "from", "words"),
    "papers_needed": List({"kind": one_of(*PAPERS), "since": day}, "kind", closed=("kind",)),
    "complaints": List({"number": like(r"CMP-\d{4,6}"), "day": day, "update": one_of(*COMPLAINT_STEPS)}, "number"),
    "pension": or_none(lambda value: isinstance(value, dict)),  # looked at again below
    "checking": List({"day": day, "account": account_number, "kind": one_of(*KINDS), "amount": pounds}, "day", "account", "kind", "amount"),  # the line of a confirmed mistake
}
CRM_PART, CORE_PART = ("for", "holders", "contact", "messages", "papers_needed", "complaints"), ("accounts", "movements", "requests", "bank", "pension", "checking")
PENSION = {"old_enough": yes_or_no, "can_take_from": day, "first_money_taken_on": or_none(day)}
DOOR = {"client": client_number, "date_of_birth": or_none(day), "phone": or_none(words), "phone_changed_on": or_none(day), "may_register": yes_or_no}
SAFE_START = {"step": "Received", "needed": []}  # the step is true for each request that has a number
MAY_BE_MISSING = {"tax": None, "needed": []}  # what counts then
COMES_LATER = {"complaints": []}  # the CRM does not send it yet, and a drawer of version 1 has none
MAY_BE_EMPTY = ("bank",)  # there is no confirmed bank account now


class Refused(Exception):
    """There is no good value for a field that every drawer needs."""


class Cleaner:
    def __init__(self):
        self.for_mlro, self.for_service, self.closed = [], [], ()

    def clean(self, value, shape, last):
        """The value with allowed fields only. "last" is the last good version of the same thing, or None."""
        if not isinstance(value, dict):
            self.for_service.append("A part of a file has a wrong form.")
            if last is None:
                raise Refused
            return last
        last = last or {}
        for name in value.keys() - shape.keys():
            self._unknown(name)
        return {name: self._field(name, value, check, last) for name, check in shape.items()}

    def _unknown(self, name):
        if looks_hidden(name) or any(part in name.lower() for part in HIDDEN_FIELDS):
            self.for_mlro.append(f"A field with the name {name} arrived. It was dropped.")
        else:
            self.for_service.append(f"An unknown field with the name {name} arrived. It was dropped.")

    def _field(self, name, whole, check, last):
        value = whole.get(name)
        if name in MAY_BE_EMPTY and name in whole and value is None:
            return None
        if isinstance(check, dict):
            return self.clean(value, check, last.get(name))
        if isinstance(check, List):
            return self._many(name, value, check, last.get(name))
        if name in whole and check(value):
            return self.clean(value, PENSION, last.get(name)) if name == "pension" and value else value
        if name in MAY_BE_MISSING and name not in whole:
            return MAY_BE_MISSING[name]
        self._wrong(name, value)
        if name in last:
            return last[name]
        if name in SAFE_START:
            return SAFE_START[name]
        raise Refused

    def _wrong(self, name, value):
        if name in self.closed or value is not None and looks_hidden(str(value)):
            self.for_mlro.append(f"The field {name} arrived with a value that a client must not see. It was dropped.")
        else:
            self.for_service.append(f"The field {name} is missing or has a wrong form.")

    def _many(self, name, items, check, last):
        if not isinstance(items, list):
            self.for_service.append(f"The field {name} is missing or has a wrong form.")
            if last is None:
                raise Refused
            return last
        good = {self._key(item, check): item for item in last or []}
        kept, self.closed = [], check.closed
        for item in items:
            try:
                kept.append(self.clean(item, check.shape, good.get(self._key(item, check))))
            except Refused:
                pass  # nothing good is known about it, so it is left out
        self.closed = ()
        if check.stays and len(kept) < len(items):
            there = {self._key(item, check) for item in kept}
            kept += [item for key, item in good.items() if key not in there]
        return kept

    @staticmethod
    def _key(item, check):
        return tuple(str(item.get(part)) for part in check.key) if isinstance(item, dict) else None
