"""The numbers of the rules, from data/rules.json, and the sentences that a client can read, from data/texts.json. Both have start dates.
No number of a rule and no such sentence stands anywhere else in the code."""
import json
import re
import time
from datetime import date
from pathlib import Path

GAP = r"\{([\w.]+)\}"
UNITS = r"%| (?:working days?|pounds|percent|weeks?|months?|years?)\b"
ASKED = "the day on which the client asked"
DATA = Path(__file__).resolve().parent.parent / "data"
WHOLE = json.loads((DATA / "rules.json").read_text(encoding="utf-8"))
RULES = WHOLE["rules"]
TEXTS = json.loads((DATA / "texts.json").read_text(encoding="utf-8"))
HIDDEN_WORDS = json.loads((DATA / "hidden-words.json").read_text(encoding="utf-8"))["words"]


FILES = {"rules.json": lambda new: (RULES.update(new["rules"]), WHOLE.update(rules_version=new["rules_version"])), "texts.json": lambda new: TEXTS.update(new)}  # and the facts, from facts.py
LOOKS_AGAIN = 1.0  # seconds


def _times():
    return {name: (DATA / name).stat().st_mtime_ns for name in FILES}


_seen = {"at": time.monotonic(), "times": _times()}


def freshen():
    """The door changes the files while the portal runs. No name ever goes away, so a page that is being made right now still finds everything."""
    if time.monotonic() - _seen["at"] < LOOKS_AGAIN:
        return
    _seen["at"], times = time.monotonic(), _times()
    for name in FILES:
        if times[name] != _seen["times"].get(name):
            FILES[name](json.loads((DATA / name).read_text(encoding="utf-8")))
    _seen["times"] = times


def rules_version():
    """As it stands in the record for the control centre and in the answers to the change agent."""
    freshen()
    return f"client-portal-{WHOLE['rules_version']}"


def in_words(day):
    """2027-01-04 becomes 4 January 2027."""
    day = date.fromisoformat(f"{day}"[:10])
    return f"{day.day} {day:%B %Y}"


def _counting(entries, day):
    """The entry that counts on this day. Without a start date it counts from the beginning."""
    begun = [entry for entry in entries if (entry["from"] or "") <= f"{day}"[:10]]
    return max(begun, key=lambda entry: entry["from"] or "")


def rule(name, day):
    freshen()
    return _counting(RULES[name]["values"], day)["value"]


def _coming(name, part, day):
    """What stands behind a number that will change: "3 working days (2 for requests from 1 February 2027)". A client sees it only when a line of a document names the
    first day of the new value."""
    new = min((entry for entry in RULES[name]["values"] if (entry["from"] or "") > f"{day}"[:10]), key=lambda entry: entry["from"], default=None)
    if not new or new["value"] is None or not any(in_words(new["from"]) in cite["line"] for cite in RULES[name]["cites"]):
        return ""
    value = new["value"][int(part) - 1] if part.isdigit() else new["value"]
    return " " + text("change_for_requests" if RULES[name]["counts_by"] == ASKED else "change_from", day, value=_written(value), day=in_words(new["from"]))


def _written(value):
    return f"{value:,}" if isinstance(value, int) else str(value)


def _next(name, day):
    """The next value of a rule after this day, with its first day."""
    return min((entry for entry in RULES[name]["values"] if (entry["from"] or "") > f"{day}"[:10]), key=lambda entry: entry["from"])


def rule_names(words):
    return {gap.partition(".")[0] for gap in re.findall(GAP, words)}


def fill(words, day, /, **gaps):
    """{pension_age} is the value of that rule today, {pension_age.next} the coming one, {pension_age.next_day} its first day, and {yearly_investment.1} the first of
    several. The other gaps are given by the caller. None when a value is not known."""
    missing = []

    def value_of(gap):
        (rule_name, _, part), unit = gap[1].partition("."), gap[2] or ""
        if rule_name in gaps:
            return f"{gaps[rule_name]}{unit}"
        if part == "next_day":
            return in_words(_next(rule_name, day)["from"]) + unit
        value = _next(rule_name, day)["value"] if part == "next" else rule(rule_name, day)
        if part.isdigit():
            value = value[int(part) - 1]
        if value is None:
            missing.append(rule_name)
        says_it_itself = f"{{{rule_name}.next" in words
        return _written(value) + unit + ("" if says_it_itself else _coming(rule_name, part, day))
    filled = re.sub(f"{GAP}({UNITS})?", value_of, words)
    return None if missing else filled


def shown(name, day):
    """One value on a page, with the coming one behind it."""
    return fill(f"{{{name}}}", day)


def text(name, day, /, **gaps):
    """A sentence in the words of this day."""
    freshen()
    return fill(_counting(TEXTS[name]["words"], day)["text"], day, **gaps)


def looks_hidden(words, hidden=HIDDEN_WORDS):
    """True when the words hold something from hidden-words.json. "PEP" is not found inside "Pepper", but "sanction" is found in "sanctions"."""
    return any(re.search(rf"(?<!\w){re.escape(word)}" + (r"(?!\w)" if word.isupper() else ""), words, re.I) for word in hidden)
