"""Runs the examples of a change on a copy of the portal. A person wrote the right answers. The kinds and their fields stand in changes.py, in EXAMPLES."""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from app.practice_money import ask as ask_for_money
from app.practice_money import new_requests
from app.practice_portal import Portal, words
from app.rules import rule, text

MORNING = "10:00"


def got(example):
    """What the portal answers, with the same fields as "right"."""
    given, day = example["given"], example["day"]
    if example["kind"] == "value":
        return {"value": rule(given["rule"], day)}
    with Portal() as portal:
        portal.time = datetime.fromisoformat(f"{day} {MORNING}")
        portal.arrive()
        browser = portal.signed_in(given["client"])
        if example["kind"] == "question":
            browser.post("/ask", data={"question": given["question"]})
            entry = list(portal.app.state.assistant.visits.values())[-1].entries[-1]
            entry.done.wait(60)
            shown, wanted = " ".join([entry.answer, *entry.fixed]), example["right"]["must_say"]
            there = [one for one in ([wanted] if isinstance(wanted, str) else wanted) if one in shown]
            return {"must_say": (there or [""])[0] if isinstance(wanted, str) else there}
        page = words(ask_for_money(portal, browser, given["account"], given["amount"]))
        for number in new_requests(portal):  # the day as the client reads it
            if said := re.search(re.escape(text("request_received", day, number=number, aim="THE DAY")).replace(re.escape("THE DAY"), r"(\d+ \w+ \d{4})"), page):
                return {"aim": f"{datetime.strptime(said[1], '%d %B %Y'):%Y-%m-%d}"}
        return {"aim": None}


if __name__ == "__main__":
    found = {}
    for one in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")):
        try:
            answer = got(one)
        except Exception as problem:  # an example that cannot be run has not passed
            answer = {"problem": type(problem).__name__}
        found[str(one["id"])] = {"passed": answer == one["right"], "got": answer}
    print(json.dumps(found))
