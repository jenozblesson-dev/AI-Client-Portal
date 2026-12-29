"""A practice partner: it stands in for the control centre. It reads the portal's record with its own
rules, and it can send the order "off". It shares no code with the portal."""
import hashlib
import json
import re
from datetime import datetime

from common import again

FIRST = "0" * 64
JOBS = ("POR-1", "POR-2", "POR-3", "POR-4", "POR-5")
ALWAYS = {"format", "line", "tool", "time", "kind", "job", "before", "code"}
KINDS = {  # the fields that must be there, and those that may be there
    "alone": ({"item", "did", "from", "checks", "made_by", "model", "rules", "second_check"}, set()), "suggestion": ({"item", "suggested", "from", "decided", "who", "seconds", "made_by", "model", "rules"}, {"instead"}),
    "check": ({"about", "result", "who"}, {"mistake"}), "undo": ({"about", "who"}, {"why", "mistake"}), "switch": ({"on", "who"}, {"reason", "order"}),
    "test": ({"set", "right", "of", "passed", "model", "rules"}, {"target", "run_on", "pretend", "finished", "set_size", "ai_same_as"}), "day": ({"alone", "suggestions", "sentences", "not_shown"}, set())}
MISTAKES = ("Wrong client", "Should have gone to a person", "Money or bank account wrong", "Told something to the wrong person", "Wrong detail", "Something missing", "Wrong words", "Too late", "Other")
ITEM = re.compile(r"[A-Z]{1,3}(-[A-Z])?-?\d{3,6}(-\d{1,2})*")
NOT_HERE = {"client number": r"\bFW\d{4}\b", "account": r"\bAC\d{4}|\b\d{8}\b", "phone": r"\b0\d{4} ?\d{6}\b|\b\d{4} \d{3} \d{4}\b", "email": r"\S+@\S+\.\w+",
            "hidden matter": r"\bon hold\b|suspicio|launder|\bAML\b|\bMLRO\b|sanction|hidden matter|risk rating", "words of a client": r"\?|\bmy\b|\bI\b"}


def code_of(line):
    return hashlib.sha256(json.dumps({name: value for name, value in line.items() if name != "code"}, sort_keys=True).encode()).hexdigest()


class ControlCentre:
    def __init__(self, clock, record, orders, staff):
        self.clock, self.record, self.orders, self.staff = clock, record, orders, {*staff, "control centre", "client"}
        self.last, self.number = FIRST, 0

    def lines(self):
        return [json.loads(raw) for raw in self.record.read_text(encoding="utf-8").splitlines()] if self.record.exists() else []

    def refused(self):
        """[(number of the line, why)]. Empty when every line can be taken in."""
        bad, before, alone, lines = [], FIRST, {}, self.lines()
        for place, line in enumerate(lines, 1):
            why, (must, may) = [], KINDS.get(line.get("kind"), (set(), set()))
            if line["line"] != place or line["before"] != before or line["code"] != code_of(line):
                why.append("a gap, or a code that does not fit")
            if line["format"] != 2 or line["tool"] != "portal" or line["job"] not in ({"day": ("all",), "test": ("all", *JOBS)}.get(line["kind"], JOBS)) or datetime.fromisoformat(line["time"]) > self.clock():
                why.append("format, tool, job or time")
            if not must or not ALWAYS | must <= set(line) <= ALWAYS | must | may:
                why.append("fields")
            if "item" in line and not ITEM.fullmatch(line["item"]) or "mistake" in line and line["mistake"] not in MISTAKES or "who" in line and line["who"] not in self.staff:
                why.append("a value that is not in the list")
            if line["kind"] == "test" and ((line["model"] == "none") != ("ai_same_as" in line) or not re.fullmatch(r"(client-portal-\d+)?", line.get("ai_same_as", ""))):
                why.append("without a model, a test names the version that passed with it, or nothing")
            if line["kind"] in ("check", "undo") and line["about"] not in alone:
                why.append("about a line that does not exist")
            words = " ".join(f"{value}" for name, value in line.items() if name not in ("before", "code"))
            why += [what for what, form in NOT_HERE.items() if re.search(form, words, re.I if what == "hidden matter" else 0)]
            if any(len(value) > 160 for value in line.values() if isinstance(value, str)):
                why.append("too long")
            if line["kind"] == "day" and [line["alone"], line["suggestions"]] != [sum(one["kind"] == kind for one in self._since_the_last_day(lines, place)) for kind in ("alone", "suggestion")]:
                why.append("the counts of the day are not right")
            if line["kind"] == "alone":
                alone[line["line"]] = line
            before = line["code"]
            bad += [(place, reason) for reason in why]
        return bad

    @staticmethod
    def _since_the_last_day(lines, place):
        for back in range(place - 2, -1, -1):
            if lines[back]["kind"] == "day":
                return lines[back + 1:place - 1]
        return lines[:place - 1]

    def order_off(self, job, reason="A mistake", **changed):
        """The only word that an order can hold is off. A test can send a wrong one."""
        self.number += 1
        order = {"number": f"O-{self.number:04}", "tool": "portal", "job": job, "switch": "off", "by": "headcompliance", "reason": reason, "time": f"{self.clock():%Y-%m-%dT%H:%M:%S}", "before": self.last} | changed
        order["code"] = self.last = code_of(order)
        self.orders.parent.mkdir(parents=True, exist_ok=True)
        with again(self.orders, lambda: open(self.orders, "a", encoding="utf-8", newline="\n")) as file:
            file.write(json.dumps(order) + "\n")
        return order["number"]
