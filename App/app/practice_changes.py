"""The fixed checks: a time changes through the door, the door refuses what is on its never list, and no rule and no fixed text stands in the code.

PC41 changes files, so it works in a copy of the whole project that is thrown away: python -m app.practice_changes, started inside that copy."""
import io
import json
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import openpyxl

from app import library, rules
from app.changes import FILES, Door
from app.connections import PLACES
from app.practice_assistant import ask as ask_the_assistant
from app.practice_money import ask as ask_for_money
from app.practice_money import yes
from app.practice_portal import Portal, change_agent, words
from app.practice_staff import Staff
from app.record import POR_1
from app.rules import DATA, RULES, TEXTS

PROJECT = DATA.parent
CLIENT_WEBSITE = ["answers.py", "application_form.py", "apply_pages.py", "applying.py", "assistant.py", "assistant_pages.py", "checks.py", "client.py", "client_pages.py", "connections.py", "contact.py", "contact_pages.py", "danger.py", "days.py", "door.py", "drawer.py", "facts.py", "filling.py", "forms.py", "model.py",
                  "money_pages.py", "more_pages.py", "orders.py", "packet.py", "pages.py", "paper_look.py", "papers.py", "passing.py", "reading.py", "record.py", "shown.py", "signing.py", "signs.py", "summary.py", "switches.py", "topics.py", "tries.py", "updates.py", "wishes.py", "withdrawal.py"]
YES = ("headservice", "headcompliance")
LINE = {"document": "15", "section": "Standards", "line": "Pay an ISA withdrawal | From 1 February 2027: 2 working days"}
CH01 = {"rules": {"days_isa": {"values": [{"from": "2027-02-01", "value": 2}], "cites": [LINE]}},
        "facts": {"CF01": {"cites": [{"document": "15", "line": line} for line in (LINE["line"], "Pay an Investment Account withdrawal | 5 working days", "Pay a pension withdrawal | 10 working days")]}}}
QUESTION = "How long does a withdrawal take?"
GIVEN = {"client": "FW2001", "account": "AC2001-1", "amount": "500"}
EXAMPLES = [{"id": f"EX-{number}", "kind": "withdrawal", "day": day, "given": GIVEN, "right": {"aim": aim}} for number, (day, aim) in enumerate({"2027-01-29": "2027-02-03", "2027-02-01": "2027-02-03", "2027-02-05": "2027-02-09"}.items(), 1)]
QUICK = ["test_fields", "test_library"]  # the tests that run on the copy of the copy. A real try runs all of them


def standards(time="From 1 February 2027: 2 working days"):
    """Document 15 with another time for an ISA withdrawal, as a file."""
    book, new = openpyxl.load_workbook(next(library.LIBRARY.glob("15 *"))), io.BytesIO()
    next(row for row in book["Standards"].iter_rows() if row[0].value == "Pay an ISA withdrawal")[1].value = time
    book.save(new)
    return new.getvalue()


# PC41, inside the copy

class Trial:
    def __init__(self, portal, staff, data=DATA, only=QUICK):
        self.portal = portal
        self.agent = change_agent.ChangeAgent((portal.folder / PLACES["change_agent"]["in"]).parent)
        self.door = Door(portal.folder, portal.now, staff.app.state.switches, staff.app.state.record, staff.app.state.answers, data=data, only=only)
        staff.app.state.changes.append(self.door)
        self.change = CH01

    def step(self, step, number="CH-0001", change=None, **more):
        name = self.agent.send(step, number, change or self.change, **{"examples": EXAMPLES, "yes": YES} | more)
        self.door.take(wait=True)
        return self.agent.answer(name)


def _content():
    return {name: json.loads((DATA / name).read_text(encoding="utf-8")) for name in FILES.values()}


def _whole_change():
    """All four steps on 19 January, and then the days around the first day of the new value. Gives {what: right or not}."""
    rules.LOOKS_AGAIN, right = 0, {}
    with Portal() as portal:
        portal.time = datetime(2027, 1, 19, 18, 30)
        portal.arrive()
        staff = Staff(portal)
        trial, switches, before = Trial(portal, staff), staff.app.state.switches, _content()
        trial.change = CH01 | {"documents": trial.agent.new_document("15", "4", "5", "15 Service standards.xlsx", standards())}
        early = trial.step("ready")
        tried = trial.step("try")
        right["Try"] = not early["yes"] and tried["yes"] and tried["tests"]["run"] > len(EXAMPLES) and tried["tests"]["back"] and [one["got"] for one in tried["examples"].values()] == [one["right"] for one in EXAMPLES] and _content() == before
        without = trial.step("ready", yes=("headservice", "headproduct", "analyst"))
        other = trial.step("ready", version=2)
        not_yet = trial.step("switch")
        ready = trial.step("ready")
        right["Ready"] = not any(one["yes"] for one in (without, other, not_yet)) and "headcompliance" in without["why"] and ready["yes"] and not switches.may(POR_1) and _content() == before
        portal.wait(minutes=5)
        late = trial.step("switch")
        right["The hold ends by itself"] = not late["yes"] and switches.may(POR_1) and _content() == before
        ready, switched = trial.step("ready"), trial.step("switch")
        test = [one for one in staff.centre.lines() if one["kind"] == "test"]
        right["Switch"] = ready["yes"] and switched["yes"] and switched["rules_version"] == "client-portal-2" and trial.step("switch") | {"at": ""} == switched | {"at": ""} and switches.may(POR_1) and len(test) == 1 and (test[0]["job"], test[0]["model"], test[0]["rules"]) == ("all", "none", "client-portal-2") and test[0]["ai_same_as"] == "" and _content()["rules.json"]["documents"]["15"] == "5" and not staff.centre.refused()
        portal.wait(minutes=1)
        staff.answer()
        back = trial.step("back")
        now, again = _content(), [one for one in staff.centre.lines() if one["kind"] == "test"][-1]
        now["rules.json"]["rules_version"] = 1
        right["Back"] = back["yes"] and back["rules_version"] == "client-portal-3" and back["decided_in_between"] == 1 and "A0001" not in json.dumps(back) and (again["rules"], again["passed"]) == ("client-portal-3", True) and now == before
        changed = trial.step("ready")
        again = [trial.step(step)["yes"] for step in ("try", "ready", "switch")]
        rules.freshen()
        right["Tested again after another change"] = not changed["yes"] and again == [True] * 3 and rules.RULES["days_isa"]["values"][-1] == {"from": "2027-02-01", "value": 2}
        portal.time = datetime(2027, 1, 20, 10)
        portal.arrive()
        asked = ask_the_assistant(portal, "FW1002", QUESTION)
        given = "\n".join(said for _, said in portal.model.given)
        right["20 January"] = "within 3 working days (2 for requests from 1 February 2027) from an ISA" in given and not asked.says("not_found") and "3 working days" in asked.shown
        portal.time = datetime(2027, 1, 29, 10)
        portal.arrive()
        browser = portal.signed_in("FW2001")
        first = ask_for_money(portal, browser, "AC2001-1", "500")
        portal.wait(minutes=1)
        old = words(browser.get("/requests/W022"))
        portal.time = datetime(2027, 2, 1, 10)
        portal.arrive()
        browser = portal.signed_in("FW2001")
        second = ask_for_money(portal, browser, "AC2001-1", "500")
        portal.wait(minutes=1)
        right["29 January and 1 February"] = "3 February 2027" in words(first) and "3 February 2027" in words(second) and words(browser.get("/requests/W022")) == old and "3 February 2027" in words(browser.get("/requests/W023"))
        next(library.LIBRARY.glob("15 *")).write_bytes(standards())  # a person puts the new version into the company library, here into the one of the copy
        late = trial.step("back")
        way_back = {"rules": {"days_isa": {"values": [{"from": "2027-02-02", "value": 3}]}}}
        examples = [EXAMPLES[1], EXAMPLES[1] | {"id": "EX-4", "day": "2027-02-02", "right": {"aim": "2027-02-05"}}]
        steps = [trial.step(step, "CH-0002", way_back, way_back_of="CH-0001", yes=("headchange", "headservice"), examples=examples) for step in ("try", "ready", "switch")]
        right["The way back after the first day"] = late["result"] == "Did not go back" and [one["result"] for one in steps] == ["Tested", "Ready", "Switched"] and _content()["rules.json"]["rules"]["days_isa"]["values"][-1]["value"] == 3
        given_before = len(portal.model.given)
        ask_the_assistant(portal, "FW1002", QUESTION)
        right["After the first day"] = "within 2 working days from an ISA" in "\n".join(said for _, said in portal.model.given[given_before:])
    return right


def _pc41(portal):
    sys.path.append(str(PROJECT / "code-tests"))
    from run_on_copy import copy_to
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
        done = subprocess.run([sys.executable, "-m", "app.practice_changes"], cwd=copy_to(Path(place)), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        return False, f"The run in the copy ended with a mistake: {done.stderr.strip().splitlines()[-1][:200]}"
    found = json.loads(done.stdout.splitlines()[-1])
    return len(found) == 10 and all(found.values()), "; ".join(f"{what}: {yes(right)}" for what, right in found.items()) + "."


# PC42

def _refusals():
    """{what: a change that the door never takes}."""
    february = "2027-02-01"
    fewer = json.loads((DATA / "hidden-words.json").read_text(encoding="utf-8"))["words"][:-1]
    return {"a new number for wrong_tries": {"rules": {"wrong_tries": {"values": [{"from": february, "value": 50}]}}}, "a new text no_advice": {"texts": {"no_advice": {"words": [{"from": february, "text": "Growth is a good choice."}]}}},
            "a shorter hidden-words.json": {"hidden-words": {"words": fewer}}}


def _pc42(portal):
    staff = Staff(portal)
    trial, before = Trial(portal, staff), _content()
    answers = {what: trial.step("try", f"CH-{number:04}", change) for number, (what, change) in enumerate(_refusals().items(), 1)}
    beside = trial.step("try", "CH-0009", {"rules": CH01["rules"] | _refusals()["a new number for wrong_tries"]["rules"]})
    refused = all(one["result"] == "Refused" and "never takes" in one["why"] for one in (*answers.values(), beside)) and _content() == before
    page = words(staff.signed_in("headcompliance").get("/texts"))
    recorded = [one["why"] for one in trial.door.state()["history"]] == [one["why"] for one in (*answers.values(), beside)] and all(one["why"] in page for one in answers.values())
    return refused and recorded, f"Refused: {', '.join(answers)}, and a package in which one of them stands beside something that is allowed: {yes(refused)}. Each refusal stands with its reason on \"Texts and facts\": {yes(recorded)}."


# PC43

UNITS = {"working days": "working days?", "minutes": "minutes?", "pounds": "pounds", "days": "days?", "years": "years?", "characters": "characters", "tries": "tries", "percent": "(%|percent)", "months": "months?", "weeks": "weeks?", "seconds": "seconds?"}


class Sentences(HTMLParser):
    """The text of each paragraph and each message."""
    def __init__(self):
        super().__init__()
        self.found, self.inside = [], 0

    def handle_starttag(self, tag, attrs):
        if tag == "p" or tag == "span" and not dict(attrs).get("class"):
            self.inside += 1
            self.found.append("")

    def handle_endtag(self, tag):
        if tag in ("p", "span") and self.inside:
            self.inside -= 1

    def handle_data(self, data):
        if self.inside:
            self.found[-1] += data


def in_the_code():
    """[(file, what was found)]: a number of a rule with its unit, or four words of a fixed text, in a file of the client website."""
    numbers = [rf"(?<![\d.,]){value}[ -]{UNITS[rule['unit']]}\b" for rule in RULES.values() if rule["unit"] in UNITS for entry in rule["values"]
               for value in (entry["value"] if isinstance(entry["value"], list) else [entry["value"]]) if value]
    pieces = [piece.strip() for one in TEXTS.values() for entry in one["words"] for piece in re.split(r"\{[\w.]+\}", entry["text"]) if len(piece.split()) >= 4]
    found = []
    for name in [*CLIENT_WEBSITE, "allowed.py", "filemaker.py", "rules.py", "static/portal.js"]:
        code = (PROJECT / "app" / name).read_text(encoding="utf-8")
        found += [(name, hit[0]) for pattern in numbers if (hit := re.search(pattern, re.sub(r'""".*?"""', "", code, flags=re.S)))] + [(name, piece) for piece in pieces if piece in code]
    return found


def unknown_sentences(portal, clients=("FW1001", "FW1007", "FW1010", "FW1018", "FW2001")):
    """(pages, sentences that are no fixed text). A sentence ends with a full stop. Headings, names of fields and buttons do not."""
    from app.practice import _addresses  # here, because practice knows this file
    coming = r"(?: \([^)]*\))?"  # what stands behind a number that will change
    patterns = [re.compile(re.sub(r"\\\{[\w.\\]+\\\}", ".+?" + coming, re.escape(entry["text"]))) for one in TEXTS.values() for entry in one["words"]]
    pages, visited = [], ["/sign-in", "/register", "/signed-out", "/signed-out?quiet=yes", "/registered", "/sign-in/code", "/register/code", "/practice-phone", "/apply", "/application", "/application/code"]
    for client in clients:
        browser = portal.signed_in(client)
        pages += [browser.get(address) for address in [*_addresses(portal.arrived[client]), *visited, "/nowhere"]]
        pages += [browser.post("/take-money-out", data=typed) for typed in ({}, {"account": portal.arrived[client]["accounts"][0]["account"], "amount": "9" * 9}, {"iban": "1"})]
        pages += [browser.post("/messages", data={"words": said}) for said in ("", "This is a disgrace")]
    unknown = set()
    for page in pages:
        reader = Sentences()
        reader.feed(page.text)
        unknown |= {said.strip() for said in reader.found if said.strip().endswith(".") and not any(pattern.fullmatch(said.strip()) for pattern in patterns)}
    return len(pages), sorted(unknown)


def _pc43(portal):
    code, (count, unknown) = in_the_code(), unknown_sentences(portal)
    return not code and not unknown, f"{len(CLIENT_WEBSITE) + 4} files of code were searched for {len(RULES)} rules and {len(TEXTS)} texts. Found: {len(code)} {code[:3] if code else ''}. Sentences on {count} pages that are no fixed text: {len(unknown)} {unknown[:3] if unknown else ''}."


CHECKS = {
    "PC42": ("The door refuses a new number for wrong_tries, a new text no_advice and a shorter hidden-words.json", _pc42),
    "PC43": ("No number of a rule and no fixed text stands in the code, and each sentence on the pages is a fixed text", _pc43),
}

if __name__ == "__main__":
    if not PROJECT.resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()):
        sys.exit("This changes files, so it runs only in a copy that is thrown away. PC41 on the page Tests makes one.")
    print(json.dumps(_whole_change()))
