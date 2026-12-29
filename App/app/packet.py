"""The packet for one question: short sentences made by code from the client's own drawer. The AI sees nothing else of a client.

No name, address, phone number, email address, bank account, account number or client number is ever put into it. Code shows those itself."""
from dataclasses import dataclass
from decimal import Decimal

from app.allowed import CHARGE, CHARGE_BACK, PRODUCTS
from app.days import working_days
from app.pages import day, number, pounds
from app.rules import text
from app.withdrawal import PENSION, waits

DETAILS = ("name", "postal address", "phone number", "email address", "bank account")  # shown by code from "My details", never given to the AI
SUMS = ("none", "total taken out", "total paid in", "total of charges", "difference since the last day of last year", "working days that a request took")
NO_PRODUCT = "not named"
MOVED = {"Withdrawal": "we paid out", "Payment in": "you paid in", "Tax relief": "tax relief came in for", "Transfer in": "a transfer came in with", "Transfer out": "a transfer went out with",
         "Tax for HMRC": "we paid tax to HMRC of", "Withdrawal returned": "a withdrawal came back with"}


@dataclass(frozen=True)
class Line:
    words: str  # a sentence for the AI, and for the page below the answer
    source: str


def size(amount):
    return pounds(f"{abs(Decimal(amount)):.2f}")


def _accounts(drawer, product):
    found = []
    named = [one for one in drawer["accounts"] if one["product"] == product]
    if product != NO_PRODUCT and not named:
        found.append(f"There is no {'pension' if product == PENSION else product} under this client number.")
    for one in named or drawer["accounts"]:
        if waits(one):
            found.append(f"{one['product']}: this account waits for its first payment.")
            continue
        found.append(f"{one['product']}: it is worth {pounds(one['total'])}, at the price of {day(one['price_day'])}.")
        found.append(f"{one['product']}: it holds {number(one['units'])} units at {pounds(one['price'])} each, in the option {one['option']}. It was opened on {day(one['opened'])}.")
        if float(one["cash"]):
            found.append(f"{one['product']}: {pounds(one['invested'])} are invested, and {pounds(one['cash'])} are there as cash.")
        found += [f"{one['product']}: on {day(old['day'])} it was worth {pounds(old['total'])}." for old in one["values"]]
    return found


def _requests(drawer, product):
    asked = [one for one in drawer["requests"] if product == NO_PRODUCT or _product(drawer, one["account"]) == product] or drawer["requests"]
    if not asked:
        return ["There is no request to take money out in the record."]
    found = ["We cannot see which holder asked."] if len(drawer["holders"]) > 1 else []
    for one in sorted(asked, key=lambda one: (one["asked_on"], one["number"]), reverse=True):
        words = f"Request {one['number']}: you asked for {pounds(one['asked'])} on {day(one['asked_on'])}{' as a same-day payment' if one['same_day'] else ''}, the step is {one['step']}, and we aimed to pay by {day(one['aim'])}."
        if one["step"] == "Paid" and one["paid_on"]:
            words += f" We paid {pounds(one['paid'] or one['asked'])} on {day(one['paid_on'])}."
            missing = Decimal(one["asked"]) - Decimal(one["paid"] or one["asked"]) - Decimal(one["tax"] or 0)
            if one["tax"]:
                words += f" The tax was {pounds(one['tax'])}."
            if missing > 0:
                words += f" The difference is {size(missing)}." + (" It stands in your account as cash." if any(Decimal(there["cash"]) >= missing for there in drawer["accounts"] if there["account"] == one["account"]) else "")
        found.append(words)
    return found


def _product(drawer, account):
    return next((one["product"] for one in drawer["accounts"] if one["account"] == account), "closed account")


def _is_charge(move):
    return move["kind"].startswith((CHARGE, CHARGE_BACK))


MONEY_IN, MONEY_OUT = ("Payment in", "Transfer in", "Tax relief", "Transfer out"), ("Withdrawal", "Withdrawal returned", "Tax for HMRC")
SAME_DAY = f"{CHARGE}same-day payment"


def _moved(drawer, kinds):
    return [f"On {day(move['day'])} {MOVED[move['kind']]} {size(move['amount'])}, {_product(drawer, move['account'])}." for move in _newest(drawer) if move["kind"] in kinds]


def _charges(drawer, only=None):
    found = [f"On {day(move['day'])} there was {'a charge for' if move['kind'].startswith(CHARGE) else 'a charge given back for'} {move['kind'].partition(': ')[2]} of {size(move['amount'])}." for move in _newest(drawer) if _is_charge(move) and only in (None, move["kind"])]
    return found if found or only else ["There is no single charge in the record. The yearly charge of last year is not in the portal."]


def _newest(drawer):
    return sorted(drawer["movements"], key=lambda move: move["day"], reverse=True)


def _pension(drawer):
    pension = drawer["pension"]
    if not pension:
        return []
    found = ["You can take money from your pension now." if pension["old_enough"] else f"You can take money from your pension from {day(pension['can_take_from'])}."]
    return found + ([f"You took money from it for the first time on {day(pension['first_money_taken_on'])}."] if pension["first_money_taken_on"] else [])


def _messages(drawer):
    there = drawer["messages"]
    return [f"There {'is 1 message' if len(there) == 1 else f'are {len(there)} messages'}. The newest is of {day(there[-1]['day'])}."] if there else ["There is no message yet."]


def _papers(drawer):
    return [f"We need this paper from you: {one['kind']}, since {day(one['since'])}." for one in drawer["papers_needed"]] or ["We need no paper from you now."]


def address_changed(drawer):
    changed = drawer["contact"]["address_changed_on"]
    return f"Your address was changed on {day(changed)}." if changed else "The record shows no change of your address."


def _total(drawer, what, year=None):
    """A sum made by code, so the AI never works anything out."""
    moves = [move for move in drawer["movements"] if not year or move["day"].startswith(f"{year}")]
    when = f" in {year}" if year else ""
    if what == "total taken out":
        return f"Together you took out {size(sum(Decimal(move['amount']) for move in moves if move['kind'] in ('Withdrawal', 'Withdrawal returned')))}{when}."
    if what == "total paid in":
        return f"Together {size(sum(Decimal(move['amount']) for move in moves if move['kind'] in ('Payment in', 'Transfer in', 'Tax relief')))} came in{when}."
    return f"The single charges in the record are together {size(sum(Decimal(move['amount']) for move in moves if _is_charge(move)))}{when}."


def _differences(drawer, product):
    there = [one for one in drawer["accounts"] if one["product"] == product] or drawer["accounts"]
    return [f"{one['product']}: the difference since {day(old['day'])} is {size(Decimal(one['total']) - Decimal(old['total']))}, {'more' if Decimal(one['total']) >= Decimal(old['total']) else 'less'} than then."
            for one in there if not waits(one) for old in one["values"][-1:]]


def _took(drawer):
    """Working days are left out when the bank holidays of a year are not known yet."""
    took = {one["number"]: working_days(one["asked_on"], one["paid_on"]) for one in sorted(drawer["requests"], key=lambda one: one["asked_on"], reverse=True) if one["paid_on"]}
    return [f"Request {number} took {days} working days." for number, days in took.items() if days is not None]


def _years(drawer, kinds):
    return sorted({move["day"][:4] for move in drawer["movements"] if move["kind"].startswith(kinds)}, reverse=True)


SUM_OF = {"withdrawal": ("total taken out", ("Withdrawal",)), "money in": ("total paid in", ("Payment in", "Transfer in", "Tax relief")), "charge": ("total of charges", (CHARGE, CHARGE_BACK))}


def of_client(drawer, part, product, year):
    """All own facts of one part, each with the page that it is from. The AI cannot ask for too few."""
    product = product if product in PRODUCTS else NO_PRODUCT
    price = next((one["price_day"] for one in drawer["accounts"] if one["price_day"]), None)
    accounts = f"My money, price of {day(price)}" if price else "My money"
    if part == "value":
        found = [(accounts, _accounts(drawer, product) + _differences(drawer, product)), ("My money, pension", _pension(drawer) if product in (NO_PRODUCT, PENSION) else [])]
    elif part == "withdrawal":
        found = [("My money", _requests(drawer, product) + _took(drawer)), ("My money, payments", _moved(drawer, MONEY_OUT)), ("My money, charges", _charges(drawer, SAME_DAY))]
    elif part == "money in":
        found = [("My money, payments", _moved(drawer, MONEY_IN) or ["There is no payment in and no transfer in the record."])]
    elif part == "charge":
        found = [("My money, charges", _charges(drawer))]
    else:
        found = [("Messages", _messages(drawer) + _papers(drawer))]
    if part in SUM_OF:
        what, kinds = SUM_OF[part]
        years = _years(drawer, kinds)
        asked = f"{year}" if isinstance(year, int) and 1900 < year < 2200 else None
        found.insert(0 if asked in years else 1, (found[0][0], [_total(drawer, what, one) for one in ([asked] if asked in years else years)]))
    return [Line(words, source) for source, lines in found for words in lines]


def late(drawer, today, facts):
    """The sentence about a request that takes longer, word for word, when one of these facts is about it."""
    return [text("request_late", today, aim=day(one["aim"])) for one in drawer["requests"] if one["late"] and any(fact.startswith(f"Request {one['number']}:") for fact in facts)]
