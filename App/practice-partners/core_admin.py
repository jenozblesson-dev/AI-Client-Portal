"""A practice partner: it stands in for core admin. It has the real matters inside, such as a stop, a stage and a reason, and
hands over only what the list of allowed fields names.

It answers two calls of the portal: a sum before anything is sent, and a request for money. Each minute it writes its part of every drawer."""
import copy
import hashlib
import hmac
import io
import json
import threading
import time
from calendar import monthrange
from contextlib import suppress
from datetime import date, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from reportlab.pdfgen import canvas

from common import DATA, practice_files, put, read

PART = ("accounts", "movements", "requests", "bank", "pension", "checking")
PENSION = "Personal Pension"
DAYS = {"Stocks and Shares ISA": "days_isa", "Investment Account": "days_investment", PENSION: "days_pension"}
HOLIDAYS = {"2026-12-25", "2026-12-28", "2027-01-01", "2027-03-26", "2027-03-29", "2027-05-03", "2027-05-31", "2027-08-30", "2027-12-27", "2027-12-28", "2028-01-03", "2028-04-14", "2028-04-17", "2028-05-01",
            "2028-05-29", "2028-08-28", "2028-12-25", "2028-12-26", "2029-01-01", "2029-03-30", "2029-04-02", "2029-05-07", "2029-05-28", "2029-08-27", "2029-12-25", "2029-12-26"}
TAX_CODES = {"FW2002": "BR"}  # all others: the emergency code
FREE_A_MONTH, BANDS = Decimal("1047.50"), [(Decimal("3141.67"), 20), (Decimal("7286.67"), 40), (None, 45)]
# Stage inside, and the word for the client. A stop is not a stage here, so it cannot change the word
NO_BANK = "Waiting for the client"  # here only for a missing bank account
SEES = {NO_BANK: "Received", "Needs Customer Services": "Being checked", "Ready to approve": "Being checked", "Waiting for the second approval": "Being checked",
        "With Payments": "Approved", "Paid": "Paid", "Came back": "Came back", "Ended": "Ended"}
PENNY = Decimal("0.01")


def nearest(amount):
    return amount.quantize(PENNY, ROUND_HALF_UP)


def working_day(day):
    return day.weekday() < 5 and str(day) not in HOLIDAYS


def later(day, count):
    while count:
        day += timedelta(1)
        count -= working_day(day)
    return day


def pension_tax(amount, code):
    left = amount - nearest(amount / 4)
    if code == "BR":
        return nearest(left * 20 / 100)
    left, tax = max(Decimal(0), left - FREE_A_MONTH), Decimal(0)
    for size, percent in BANDS:
        part = min(left, size) if size else left
        tax, left = tax + part * percent / 100, left - part
    return nearest(tax)


def confirmation(words):
    out = io.BytesIO()
    page = canvas.Canvas(out, invariant=1)
    page.setTitle("Payment confirmation")
    page.drawString(60, 760, "Payment confirmation")
    page.drawString(60, 730, words)
    page.drawString(60, 700, "Made-up company and data. Personal project.")
    page.save()
    return out.getvalue()


class CoreAdmin:
    def __init__(self, clock, rules=None, key="", documents_key=""):
        self.key = hashlib.sha256(key.encode()).digest() if key else None  # only a fingerprint
        self.documents_key = hashlib.sha256(documents_key.encode()).digest() if documents_key else None
        self.told_us = set()  # clients who gave a bank account that is not confirmed yet
        self.documents, self.papers, self.by_person = [], {}, set()  # finished files for clients. by_person: a person writes to them, so no file is made
        self.clock, self.rules = clock, rules  # without rules it reads the file each time, because the door of the portal changes it
        self.lock, self.next, self.by_key = threading.RLock(), 22, {}
        self.clients = {client: {part: whole[part] for part in PART} for client, whole in practice_files().items()}
        for facts in self.clients.values():
            for one in facts["requests"]:
                one.setdefault("tax", None)
        self.old_enough = {line["client"]: line["date_of_birth"] for line in read(DATA / "practice-door.json")}
        self.inside = {client: {"payments stopped": False, "charges stopped": False} for client in self.clients}
        self.stages = {"W014": {"stage": "Needs Customer Services", "hold": False}, "W020": {"stage": "Waiting for the second approval", "hold": False}}
        self.answers = True  # a test can close core admin, or make it slow
        self.slow = 0

    def rule(self, name, day):
        begun = [one for one in (self.rules or read(DATA / "rules.json")["rules"])[name]["values"] if (one["from"] or "") <= str(day)[:10]]
        return max(begun, key=lambda one: one["from"] or "")["value"]

    # What happens inside. A person would do this in the real tool

    def request(self, number):
        return next((client, one) for client, facts in self.clients.items() for one in facts["requests"] if one["number"] == number)

    def stop(self, client, what="payments"):
        """A stop of the MLRO. It holds each request that is not paid."""
        self.inside[client][f"{what} stopped"] = True
        if what == "payments":
            for one in self.clients[client]["requests"]:
                if one["number"] in self.stages:
                    self.stages[one["number"]]["hold"] = True

    def stage(self, number, stage, reason=None):
        self.stages[number] |= {"stage": stage, "reason": reason}

    def pay(self, number):
        client, one = self.request(number)
        account = self._account(client, one["account"])
        amount = Decimal(one["asked"])
        invested = Decimal(account["invested"]) - amount
        account |= {"invested": f"{invested}", "units": f"{(invested / Decimal(account['price'])).quantize(Decimal('0.0001'))}", "total": f"{invested + Decimal(account['cash'])}"}
        tax = pension_tax(amount, TAX_CODES.get(client)) if account["product"] == PENSION else Decimal(0)
        day = str(self.clock().date())
        for kind, part in (("Tax for HMRC", tax), ("Withdrawal", amount - tax)):
            if part:
                self.clients[client]["movements"].insert(0, {"day": day, "kind": kind, "account": one["account"], "amount": f"-{part}", "request": number})
        one |= {"paid_on": day, "paid": f"{amount - tax}", "tax": f"{tax}" if tax else None}
        self.stage(number, "Paid")
        if client not in self.by_person:
            document = f"D-{len(self.documents) + 1:04}"
            self.documents.append({"document_id": document, "client_id": client, "account": one["account"], "kind": "Payment confirmation", "made_on": day})
            self.papers[document] = confirmation(f"We paid {amount - tax} pounds to your bank account ending {self.clients[client]['bank']['last4']} on {day}." + (f" {tax} pounds of tax went to HMRC." if tax else ""))

    def new_price(self, option, price, day):
        for facts in self.clients.values():
            for one in facts["accounts"]:
                if one["option"] == option:
                    invested = nearest(Decimal(one["units"]) * Decimal(price))
                    one |= {"price": price, "price_day": day, "invested": f"{invested}", "total": f"{invested + Decimal(one['cash'])}"}

    def confirm_mistake(self, client, movement):
        """Customer Services has confirmed a possible mistake of ours in this line."""
        self.clients[client]["checking"].append({name: movement[name] for name in ("day", "account", "kind", "amount")})

    # What a client may see

    def part(self, client):
        now = self.clock()
        facts = copy.deepcopy(self.clients[client])
        for one in facts["requests"]:
            one["needed"] = []
            if one["number"] in self.stages:
                one["step"] = SEES[self.stages[one["number"]]["stage"]]
                one["needed"] = ["bank account"] if self.stages[one["number"]]["stage"] == NO_BANK and client not in self.told_us else []
                one["late"] = one["step"] in ("Received", "Being checked", "Approved") and now.date() >= later(date.fromisoformat(one["aim"]), 1)
        return {"format": 1, "client": client, "made_at": f"{now:%Y-%m-%dT%H:%M}"} | facts

    def send(self, inbox):
        with self.lock:
            for client in self.clients:
                put(inbox / "core-admin" / f"{client}.json", self.part(client))

    # The two calls

    def _account(self, client, number):
        return next((one for one in self.clients.get(client, {"accounts": []})["accounts"] if one["account"] == number), None)

    def _month(self, amount, product, day):
        rates = self.rule("yearly_investment" if product == "Investment Account" else "yearly_pension_isa", day)
        parts = min(amount, Decimal(100000)), max(Decimal(0), min(amount, Decimal(500000)) - 100000), max(Decimal(0), amount - 500000)
        return (sum(part * Decimal(str(rate)) / 100 for part, rate in zip(parts, rates)) / 12).quantize(PENNY, ROUND_DOWN)

    def _open_charges(self, client, account, day):
        """The charge of December, when it was not taken, and the part of this month. Together in one line: a second line would say that an older charge is missing."""
        before = account["values"][0]
        ended = date.fromisoformat(before["day"])
        taken = any(move["kind"] == "Charge: monthly charge" for move in self.clients[client]["movements"])
        old = Decimal(0) if taken else self._month(Decimal(before["total"]), account["product"], ended)
        part = (self._month(Decimal(account["total"]), account["product"], day) * day.day / monthrange(day.year, day.month)[1]).quantize(PENNY, ROUND_DOWN)
        return [{"kind": "monthly charge", "until": f"{day}", "amount": f"{old + part}"}]

    def _took_this_month(self, client, account, now):
        """Money left this pension already in the same tax month, which goes from the 6th to the 5th."""
        first = (now.date() if now.day >= 6 else now.date().replace(day=1) - timedelta(1)).replace(day=6)
        return any(one["account"] == account["account"] and one["paid_on"] and one["paid_on"] >= f"{first}" for one in self.clients[client]["requests"])

    def estimate(self, asked):
        """The sum and the day, or why it is not possible. Nothing is saved."""
        now = self.clock()
        client, account = asked["client"], self._account(asked["client"], asked["account"])
        if not account:
            return {"not_possible": "account"}
        born = date.fromisoformat(self.old_enough[client]) if self.old_enough.get(client) else None
        if account["product"] == PENSION and (not born or now.date() < born.replace(year=born.year + self.rule("pension_age", now))):
            return {"not_possible": "too young"}
        total, everything = Decimal(account["total"]), asked["amount"] == "everything"
        charges = self._open_charges(client, account, now.date())
        asked_before = sum(Decimal(one["asked"]) for one in self.clients[client]["requests"] if one["account"] == account["account"] and self.stages.get(one["number"], {}).get("stage") not in (None, "Paid", "Ended"))
        most = total - asked_before - sum(Decimal(one["amount"]) for one in charges)
        charges, amount = (charges, most) if everything else ([], Decimal(asked["amount"]))
        if not 0 < amount <= most:
            return {"not_possible": "amount"}
        if asked["same_day"]:
            cost = Decimal(self.rule("same_day_charge", now))
            if not working_day(now.date()) or f"{now:%H:%M}" >= self.rule("same_day_before", now) or everything or amount + cost > most:
                return {"not_possible": "same day"}
            charges.append({"kind": "same-day payment", "until": None, "amount": f"{cost:.2f}"})
        own_way = account["product"] == PENSION and self._took_this_month(client, account, now)  # the simple rule for tax does not fit
        tax = pension_tax(amount, TAX_CODES.get(client)) if account["product"] == PENSION else Decimal("0.00")
        aim = now.date() if asked["same_day"] else later(now.date(), self.rule(DAYS[account["product"]], now))
        return {"before_tax": f"{amount}", "charges": charges, "tax": None if own_way else f"{tax}", "for_client": None if own_way else f"{amount - tax}", "aim": f"{aim}"}

    def take(self, asked):
        """The number comes first and the checks after it, so the answer is the same whatever the checks find."""
        with self.lock:
            if asked["form"] in self.by_key:
                return self.by_key[asked["form"]]
            found = self.estimate(asked)
            if "not_possible" in found:
                return found
            number, self.next = f"W{self.next:03}", self.next + 1
            self.by_key[asked["form"]] = answer = {"number": number, "aim": found["aim"]}
            self.clients[asked["client"]]["requests"].insert(0, {
                "number": number, "account": asked["account"], "asked": found["before_tax"], "asked_on": f"{self.clock():%Y-%m-%d}", "same_day": asked["same_day"], "step": "Received",
                "aim": found["aim"], "paid_on": None, "paid": None, "late": False, "needed": []})
            ready = asked["proof"] == "The sign-in counts" and not asked["other_holder_must_agree"]
            self.stages[number] = {"stage": "Needs Customer Services" if not ready else "Ready to approve" if self.clients[asked["client"]]["bank"] else NO_BANK, "hold": self.inside[asked["client"]]["payments stopped"], "proof": asked["proof"],
                                   "other_holder_must_agree": asked["other_holder_must_agree"], "pension_wise": asked["pension_wise"]}
            return answer

    def serve(self, host, port):
        core = self

        class Calls(BaseHTTPRequestHandler):
            def do_POST(self):
                given = hashlib.sha256(self.headers.get("Authorization", "").removeprefix("Bearer ").encode()).digest()
                if not core.key or not hmac.compare_digest(given, core.key):
                    return self.answer(401, {"error": "not allowed"})  # before anything is read
                asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if not core.answers or self.path not in ("/estimate", "/requests"):
                    self.send_error(503)
                    return
                answer = core.estimate(asked) if self.path == "/estimate" else core.take(asked)
                if core.slow and self.path == "/requests":
                    time.sleep(core.slow)  # the request is booked, and the answer comes late
                self.answer(200, answer)

            def do_GET(self):
                given = hashlib.sha256(self.headers.get("Authorization", "").removeprefix("Bearer ").encode()).digest()
                if not core.documents_key or not hmac.compare_digest(given, core.documents_key):
                    return self.answer(401, {"error": "not allowed"})
                if not core.answers:
                    return self.send_error(503)
                if self.path == "/link/documents":
                    return self.answer(200, {"documents": core.documents})
                paper = core.papers.get(self.path.removeprefix("/link/documents/"))
                return self.answer(200, paper, "application/pdf") if paper else self.answer(404, {"error": "not found"})

            def answer(self, status, words, kind="application/json"):
                answer = words if isinstance(words, bytes) else json.dumps(words).encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                with suppress(OSError):  # the portal may have gone away
                    self.wfile.write(answer)

            def log_message(self, *_):
                pass
        server = ThreadingHTTPServer((host, port), Calls)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return server
