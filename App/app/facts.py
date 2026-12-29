"""The client facts: 28 sentences about how things work. One is used only with the approval of its owner and of headcompliance, each not older than 12 months.

The test copy may also use a sentence without any approval that was compared with the documents. This is no approval, and the page "Texts and facts" says so."""
import hashlib
import json
import math
from datetime import date

from app.model import settings
from app.rules import DATA, FILES as WATCHED, RULES, fill, rule_names

CHECKED = "Compared with the documents for the test copy. Nobody at Fernhaven Wealth has approved it."
COMPLIANCE = "headcompliance"
FIXED_FOR = {"bank_new": "CF05", "auto_checks": "CF28"}  # a fixed text that stands in for a fact, as long as this fact is approved
NEEDS_RISK = ("CF17", "CF18")  # facts about the options stand beside the sentence about the value


def fingerprint(words):
    return hashlib.sha256(words.encode()).hexdigest()


def load(folder=DATA, test_copy=None):
    """Each fact also gets "checked": the day on which its sentence was checked for the test copy, or None. A changed sentence has no check any more."""
    test_copy = settings().get("test_copy") is True if test_copy is None else test_copy
    file = folder / "test-copy-checks.json"
    checks = json.loads(file.read_text(encoding="utf-8")) if test_copy and file.exists() else {"day": None, "facts": {}}
    facts = json.loads((folder / "client-facts.json").read_text(encoding="utf-8"))
    return [fact | {"checked": checks["day"] if checks["facts"].get(fact["id"]) == fingerprint(fact["text"]) else None} for fact in facts]


FACTS = load()
WATCHED["client-facts.json"] = lambda _: FACTS.__setitem__(slice(None), load())  # the door changes this file while the portal runs


def _a_year_later(day):
    day = date.fromisoformat(day)
    return day.replace(year=day.year + 1, day=28 if (day.month, day.day) == (2, 29) else day.day)


def approved_until(fact, today):
    """The last day of the approval, or None when one of the two is missing."""
    ends = []
    for who in {fact["document_owner"], COMPLIANCE}:
        days = [_a_year_later(yes["day"]) for yes in fact["approved"] if yes["who"] == who and yes["day"] <= f"{today}"]
        if not days:
            return None
        ends.append(max(days))
    return min(ends)


def used_until(fact, today):
    """The last day on which this fact may be used, or None. The check for the test copy counts only while nobody has ever approved the fact."""
    if fact["approved"] or not fact.get("checked"):
        return approved_until(fact, today)
    return _a_year_later(fact["checked"])


def usable(today, facts=FACTS):
    """{id: sentence} with the numbers of today. A fact whose number is not known yet is left out."""
    found = {}
    for fact in facts:
        if (used_until(fact, today) or date.min) >= today and all(name in RULES for name in rule_names(fact["text"])):
            words = fill(fact["text"], today)
            if words:
                found[fact["id"]] = words
    return found


class Finder:
    """Finds the facts that are nearest to a question by their meaning. The numbers for each sentence are worked out once."""
    def __init__(self, facts=FACTS):
        self.facts, self.meanings = facts, {}

    def nearest(self, turn, question, today, most):
        """[(id, sentence)], the nearest first."""
        there = usable(today, self.facts)
        if not there:
            return []
        new = [words for words in there.values() if words not in self.meanings]
        asked, *found = turn.meaning([question, *new])
        self.meanings |= dict(zip(new, found))
        return sorted(there.items(), key=lambda one: -_alike(asked, self.meanings[one[1]]))[:most]


def _alike(one, other):
    length = math.sqrt(sum(a * a for a in one)) * math.sqrt(sum(b * b for b in other))
    return sum(a * b for a, b in zip(one, other)) / length if length else 0.0
