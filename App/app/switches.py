"""May this job of the AI work alone now? One place answers this.

The control centre can only say "off", in its own file. headservice switches a job on again, with one of three reasons."""
import json
import re
from datetime import timedelta

from app import tries
from app.record import POR_1, POR_2, POR_3, POR_5, POR_6, TOOL, fingerprint

JOBS = {POR_1: "Answers a client's question", POR_2: "Fills in a form from a client's sentence", POR_3: "Passes on a message about danger, pressure, a complaint, bad news or personal data",
        POR_5: "Shows our staff which messages may be urgent. A person reads all of them",
        POR_6: "Fills in an address from a paper that the client sent. The CRM's reader reads the paper, and the client checks the boxes"}
REASONS_ON = ("The cause is fixed", "It was no mistake", "Tested again")
REASON_OFF = "Switched off by a person"
CONTROL_CENTRE = "control centre"


NEED_A_TRY = (POR_1, POR_2, POR_6)
WAITS = {POR_1: "Not in use, mark not reached", POR_2: "Not in use, mark not reached", POR_6: "Not in use, not tested with the CRM's reader yet"}


class Switches:
    def __init__(self, database, clock, record, orders, passed=tries.passed):
        """"passed" says if a try with the real model was passed for a job. In the practice sets it always says yes."""
        self.database, self.clock, self.record, self.orders, self.was_passed = database, clock, record, orders, passed
        with database.change() as db:
            db.execute("CREATE TABLE IF NOT EXISTS switches (id INTEGER PRIMARY KEY, job TEXT, is_on INTEGER, who TEXT, reason TEXT, order_number TEXT, at TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS hold (until TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS stop (since TEXT)")

    def may(self, job):
        self.read_orders()
        return self.passed(job) and self._last(job)["is_on"] and not self.is_held() and not self.is_stopped()

    def passed(self, job):
        return job not in NEED_A_TRY or self.was_passed(job)

    # While a change goes live (changes.py) no job works alone. After these minutes the portal goes on by itself

    def hold(self, minutes):
        until = (self.clock() + timedelta(minutes=minutes)).isoformat()
        with self.database.change() as db:
            db.execute("DELETE FROM hold")
            db.execute("INSERT INTO hold VALUES (?)", [until])
        return until

    def is_held(self):
        found = self.database.rows("SELECT until FROM hold")
        return bool(found) and self.clock().isoformat() < found[0]["until"]

    def go_on(self):
        with self.database.change() as db:
            db.execute("DELETE FROM hold")

    # When a change could not be taken back, no job works alone until the next change is live. Nobody can switch it on before

    def stop(self):
        if not self.is_stopped():
            with self.database.change() as db:
                db.execute("INSERT INTO stop VALUES (?)", [self.clock().isoformat()])

    def is_stopped(self):
        return bool(self.database.rows("SELECT since FROM stop"))

    def end_stop(self):
        with self.database.change() as db:
            db.execute("DELETE FROM stop")

    def _last(self, job):
        found = self.database.rows("SELECT * FROM switches WHERE job = ? ORDER BY id DESC LIMIT 1", [job])
        return found[0] | {"is_on": bool(found[0]["is_on"])} if found else {"is_on": True, "who": "", "reason": "", "at": ""}

    def state(self):
        self.read_orders()
        return {job: self._last(job) | ({} if self.passed(job) else {"is_on": False, "waits": WAITS[job]}) | ({"note": tries.about_the_look()} if job == POR_5 else {}) for job in JOBS}

    def read_orders(self):
        """Each order counts once. An order that says anything else than off, or whose code does not fit, is not followed."""
        try:
            lines = self.orders.read_text(encoding="utf-8").split("\n")[:-1]  # the last part has no end yet, so somebody is still writing it
        except OSError:
            return
        done = {row["order_number"] for row in self.database.rows("SELECT order_number FROM switches WHERE order_number IS NOT NULL")}
        for words in lines:
            try:
                order = json.loads(words)
                number, right = order["number"], order["code"] == fingerprint(order) and order["tool"] == TOOL and order["job"] in JOBS and order["switch"] == "off"
            except (ValueError, KeyError, TypeError):
                continue
            if right and re.fullmatch(r"O-\d{4,}", str(number)) and number not in done:
                done.add(number)
                self._save(order["job"], False, CONTROL_CENTRE, str(order.get("reason") or "Order of the control centre")[:100], number)

    def turn(self, job, on, who, reason):
        """The page has looked at who asks. A job that is on already stays as it is."""
        if job in JOBS and self._last(job)["is_on"] != on and (not on or reason in REASONS_ON):
            self._save(job, on, who, reason if on else REASON_OFF, None)

    def _save(self, job, on, who, reason, order):
        now = self.clock()
        with self.database.change() as db:
            if order and db.execute("SELECT 1 FROM switches WHERE order_number = ?", [order]).fetchone():
                return  # the other program was faster
            db.execute("INSERT INTO switches (job, is_on, who, reason, order_number, at) VALUES (?, ?, ?, ?, ?, ?)", [job, on, who, reason, order, now.isoformat()])
        self.record.add(now, "switch", job, on=on, who=who, reason=reason, **({"order": order} if order else {}))
