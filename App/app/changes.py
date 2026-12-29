"""The door for changes of rules, texts, client facts and the documents behind them: Try, Ready?, Switch and Back.

All tools share the form of a package and of an answer: change-package.md of the change agent, form 1. A package is a file in the folder "in" of the change agent. The
answer goes into its folder "out", under the same name. The portal decides alone what it takes: a package that holds one thing from the never list is refused as a whole.
Until the change agent is there, a practice partner writes the packages."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path

from app import checks, files, library
from app.connections import PLACES
from app.facts import COMPLIANCE
from app.model import settings
from app.record import POR_1, POR_2
from app.rules import DATA, GAP, looks_hidden, rule
from app.shown import Shown

FORM, TOOL = 1, "client-portal"
STEPS = ("try", "ready", "switch", "back")
PARTS = ("id", "version", "tool", "change", "examples", "way_back_of")  # what people say yes to
FILES = {"rules": "rules.json", "texts": "texts.json", "facts": "client-facts.json"}
NEVER_TEXTS = ("no_advice", "own_checks", "other_person", "request_late", "charge_not_there", "request_ended", "request_back", "scam_question", "scam_stop")
NEVER_DOCUMENTS = ("08", "20", "24")
HEAD_SERVICE, HEAD_CHANGE = "headservice", "headchange"  # headservice owns the portal
OWNERS = {"01": "headpeople", "02": "headpeople", "03": "headpeople", "04": "headfinance", "05": "headproduct", "06": "headproduct", "07": "headproduct", "09": "headnewbusiness", "10": "mlro", "11": HEAD_SERVICE, "12": HEAD_SERVICE,
          "13": HEAD_SERVICE, "14": HEAD_SERVICE, "15": HEAD_SERVICE, "16": "mlro", "17": "mlro", "18": "dpo", "19": COMPLIANCE, "21": HEAD_CHANGE, "22": HEAD_CHANGE, "23": HEAD_CHANGE, "25": "mlro", "26": "mlro", "27": "payments", "28": COMPLIANCE}
EXAMPLES = {
    "withdrawal": {"what": "A client asks for money. On which day do we aim to pay?", "given": {"client": "Practice client", "account": "Account", "amount": "Amount in pounds"}, "right": {"aim": "The day that the client reads"}},
    "question": {"what": "A client asks the assistant. What must stand in the answer?", "given": {"client": "Practice client", "question": "The question"}, "right": {"must_say": "Words that must be there"}},
    "value": {"what": "Which value of a rule counts on this day?", "given": {"rule": "Name of the rule"}, "right": {"value": "The value"}}}


def _asks(question):
    return {"client": "FW1002", "question": question}


SAMPLES = {  # {kind: {rule: a situation that proves it}}, without a day and without the right answer. All other rules are proved by the kind "value"
    "withdrawal": {"days_isa": {"client": "FW2001", "account": "AC2001-1", "amount": "500"}, "days_investment": {"client": "FW2003", "account": "AC2003-1", "amount": "500"}, "days_pension": {"client": "FW2002", "account": "AC2002-1", "amount": "500"}},
    "question": {"transfer_charge": _asks("What does it cost to move an old pension to you?"), "same_day_charge": _asks("Can I get my money today?"), "same_day_before": _asks("Can I get my money today?"), "tax_free_part": _asks("How much of my pension can I take tax free?"),
                 "tax_free_most": _asks("How much of my pension can I take tax free?"), "isa_year": _asks("How much can I pay into my ISA this year?"), "yearly_pension_isa": _asks("What do you charge a year?"), "company_shares": _asks("What is the difference between Balanced and Growth?"),
                 "phone_hours": _asks("When can I call you?"), "client_phone": _asks("When can I call you?")}}
NEEDS_EXAMPLES = 2  # one on the last day of the old value and one on the first day of the new one
LONGEST_TEST = 30 * 60  # seconds
SET_NAME = "Code tests with changed rules"
RESULT = {"try": ("Tested", "Test failed"), "ready": ("Ready", "Not ready"), "switch": ("Switched", "Not switched"), "back": ("Went back", "Did not go back")}
NOTHING_TO_UNDO = "Nothing to undo"
AI_CODE = ("assistant.py", "checks.py", "facts.py", "filling.py", "model.py", "orders.py", "packet.py", "signs.py", "topics.py")  # the instructions for the AI model, and everything that puts words into them
AI_TEXTS = ("change_for_requests", "change_from")  # they can stand inside a client fact
AI_SETS = {"questions": (POR_1, "64 practice questions"), "forms": (POR_2, "18 practice sentences")}  # they run with the real model when a client fact changes, because the model reads the facts


class Refused(Exception):
    """Why the portal does not take this package."""


def fingerprint(package):
    """Of everything that people say yes to. A changed value, word, example or document makes another one."""
    return hashlib.sha256(json.dumps({name: package.get(name) for name in PARTS}, sort_keys=True).encode()).hexdigest()


def _of_files(places):
    found = hashlib.sha256()
    for file in sorted(places):
        found.update(file.name.encode() + b"\0" + file.read_bytes() + b"\0")
    return found.hexdigest()


def read_data(data):
    return {part: json.loads((data / name).read_text(encoding="utf-8")) for part, name in FILES.items()}


# What the door takes

def look(change, now, today, documents=None):
    """Raises Refused with the reason. "now" is what the portal has: rules, texts and facts. "documents" is the folder with the new versions of the documents that this package names."""
    if not isinstance(change, dict) or not change:
        raise Refused("The package changes nothing")
    if unknown := set(change) - set(FILES) - {"documents"}:
        raise Refused(f"The door never takes this from outside: {', '.join(sorted(unknown))[:200]}")
    if not any(change.values()):
        raise Refused("The package changes nothing")
    for part, check in (("rules", _look_at_rule), ("texts", _look_at_text), ("facts", _look_at_fact), ("documents", _look_at_document)):
        wanted = change.get(part, {})
        if not isinstance(wanted, dict) or not all(isinstance(one, dict) and one for one in wanted.values()):
            raise Refused(f"The part {part} is not whole")
        for name, one in wanted.items():
            check(name, one, now, today)
    if change.get("documents"):
        named = library.lines_named(with_change(now, change, 0, []))
        for number, one in change["documents"].items():
            _look_at_the_file(number, one, documents, named.get(number, []))


def _look_at_document(number, one, now, today):
    versions = now["rules"]["documents"]
    if number in NEVER_DOCUMENTS or number not in {*versions, *library.lines_named(now)} & set(OWNERS):
        raise Refused(f"Document {number}: the portal does not use it")
    if set(one) != {"from_version", "to_version", "file", "sha256"} or not all(isinstance(value, str) for value in one.values()):
        raise Refused(f"Document {number}: the entry is not whole")
    if versions.get(number, one["from_version"]) != one["from_version"]:
        raise Refused(f"Document {number}: the portal has version {versions[number]}")
    if not re.fullmatch(r"\d+(\.\d+)*", one["to_version"]) or one["to_version"] == one["from_version"]:
        raise Refused(f"Document {number}: no new version")
    if not re.fullmatch(rf"{number} [\w ,()-]+\.\w+", one["file"]) or not one["file"].endswith(library.ENDINGS):
        raise Refused(f"Document {number}: the file does not have its usual name")


def _look_at_the_file(number, one, documents, named):
    """"named" is [(rule or fact, the line that it names)]. The door never guesses another line."""
    file = documents / one["file"]
    if not file.is_file() or _sha256(file) != one["sha256"]:
        raise Refused(f"Document {number}: the file is not there, or it is another one")
    gone = library.missing(file, [line for _, line in named])
    for name, line in named:
        if line in gone:
            raise Refused(f"{name}: this line is not in the new version of document {number}: {line[:200]}")


def _sha256(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def _entries(name, one, key, there, today):
    """New entries, each with a first day after today. An entry that has a value already is never changed."""
    entries = one.get(key)
    if not isinstance(entries, list) or not entries:
        raise Refused(f"{name}: no new value")
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"from", "value" if key == "values" else "text"}:
            raise Refused(f"{name}: a new value needs a first day and the value")
        try:
            begins = date.fromisoformat(entry["from"])
        except (TypeError, ValueError):
            raise Refused(f"{name}: a new value needs a first day") from None
        if begins <= today:
            raise Refused(f"{name}: the first day must be after today")
        if any(old["from"] == entry["from"] and old.get("value", old.get("text")) is not None for old in there):
            raise Refused(f"{name}: there is a value from this day already")
    if len({entry["from"] for entry in entries}) != len(entries):
        raise Refused(f"{name}: two values from the same day")
    return entries


def _cites(name, one, there):
    """The whole new list. It takes the place of the old one."""
    cites = one.get("cites", there)
    if not isinstance(cites, list) or not all(isinstance(cite, dict) and {"document", "line"} <= set(cite) <= {"document", "section", "line"} and all(isinstance(value, str) and value.strip() for value in cite.values()) for cite in cites):
        raise Refused(f"{name}: a line of a document is not whole")
    if there and not cites:
        raise Refused(f"{name}: no line of a document is left")


def _look_at_rule(name, one, now, today):
    known = now["rules"]["rules"].get(name)
    if known is None:
        raise Refused(f"{name}: the portal has no such rule")
    if known["may_change"] != "yes":
        raise Refused(f"{name}: the door never takes this rule from outside")
    if set(one) - {"values", "cites"}:
        raise Refused(f"{name}: only new values and lines of documents can come")
    _cites(name, one, known["cites"])
    if "values" not in one:
        return
    like = next(entry["value"] for entry in reversed(known["values"]) if entry["value"] is not None)
    for entry in _entries(name, one, "values", known["values"], today):
        if not (_holidays(entry) if known["unit"] == "dates" else _alike(entry["value"], like)):
            raise Refused(f"{name}: the new value has another form than the old one")


def _holidays(entry):
    """The days of one year, in order. A list may be longer or shorter than the one before."""
    days = entry["value"]
    try:
        return isinstance(days, list) and bool(days) and days == sorted({f"{date.fromisoformat(day)}" for day in days}) and all(day[:4] == entry["from"][:4] for day in days)
    except (TypeError, ValueError):
        return False


def _alike(new, old):
    if isinstance(old, list):
        return isinstance(new, list) and len(new) == len(old) and all(map(_alike, new, old))
    if isinstance(old, str):
        return isinstance(new, str) and 0 < len(new) <= 100 and bool(re.fullmatch(r"\d\d:\d\d", new)) == bool(re.fullmatch(r"\d\d:\d\d", old)) and not looks_hidden(new)
    return isinstance(new, (int, float)) and not isinstance(new, bool) and new >= 0 and (isinstance(old, float) or isinstance(new, int))


def _words(name, new, old, now):
    """New words for clients: the same gaps as before or a rule, no hidden word and no advice."""
    if not isinstance(new, str) or not new.strip() or re.search(r"[<>]", new):
        raise Refused(f"{name}: no words, or signs of a web page in them")
    gaps, own = {gap.partition(".")[0] for gap in re.findall(GAP, new)}, {gap.partition(".")[0] for gap in re.findall(GAP, old)}
    rules = set(now["rules"]["rules"])
    if gaps - own - rules or (own - rules) - gaps:
        raise Refused(f"{name}: the gaps in the new words do not fit")
    if looks_hidden(new):
        raise Refused(f"{name}: a client must not read one of these words")
    if checks.advice_words(new):
        raise Refused(f"{name}: these words sound like advice")


def _look_at_text(name, one, now, today):
    if name in NEVER_TEXTS:
        raise Refused(f"{name}: the door never takes this text from outside")
    known = now["texts"].get(name)
    if known is None:
        raise Refused(f"{name}: the portal has no such text")
    if set(one) != {"words"}:
        raise Refused(f"{name}: only new words can come")
    for entry in _entries(name, one, "words", known["words"], today):
        _words(name, entry["text"], known["words"][-1]["text"], now)


def _look_at_fact(name, one, now, today):
    known = next((fact for fact in now["facts"] if fact["id"] == name), None)
    if known is None:
        raise Refused(f"{name}: the portal has no such client fact")
    if set(one) - {"text", "cites"}:
        raise Refused(f"{name}: only the sentence and its lines of documents can come")
    _cites(name, one, known["cites"])
    if "text" in one:
        _words(name, one["text"], known["text"], now)


def _owners(cites):
    return {OWNERS[cite["document"]] for cite in cites if cite["document"] in OWNERS}


def needed_yes(change, now, way_back=False):
    """[a group of names, of which one must say yes]. Nobody can stand in for the owner of a document. headservice and headcompliance are always two people."""
    rules, changed = now["rules"]["rules"], change.get("rules", {})
    behind = [cite for name, one in changed.items() for cite in rules[name]["cites"] + one.get("cites", [])]
    if way_back:  # these values were approved before
        return [{HEAD_CHANGE}, {HEAD_SERVICE} | _owners(behind)]
    if set(change) == {"documents"}:  # every line that the portal names is still there, so nothing changes for anybody
        return []
    owners = _owners(behind) | {OWNERS[number] for number in change.get("documents", {})}
    for fact in now["facts"]:
        if fact["id"] in change.get("facts", {}):
            owners |= {fact["document_owner"]} | _owners(fact["cites"] + change["facts"][fact["id"]].get("cites", []))
    return [{who} for who in sorted({HEAD_SERVICE, COMPLIANCE} | owners)]


def look_at_way_back(package, lived, before):
    """A way back brings what counted before a change that went live here, and nothing else. "before" is what the portal had then."""
    number, change = package["way_back_of"], package["change"]
    if not lived:
        raise Refused(f"{number} did not go live here, so there is no way back from it")
    if any(set(change.get(part, {})) - set(lived["change"].get(part, {})) for part in (*FILES, "documents")):
        raise Refused(f"The way back holds something that {number} did not change")
    for part, key, word, old in (("rules", "values", "value", before["rules"]["rules"]), ("texts", "words", "text", before["texts"])):
        for name, one in change.get(part, {}).items():
            first = min((entry["from"] for entry in lived["change"][part][name].get(key, [])), default="")
            counted = max((entry for entry in old[name][key] if (entry["from"] or "") < first), key=lambda entry: entry["from"] or "", default={}).get(word)
            if any(entry[word] != counted for entry in one.get(key, [])):
                raise Refused(f"{name}: this is not the {'value' if part == 'rules' else 'text'} from before {number}")
            if part == "rules" and one.get("cites", old[name]["cites"]) != old[name]["cites"]:
                raise Refused(f"{name}: these are not the lines from before {number}")
    for fact in before["facts"]:
        one = change.get("facts", {}).get(fact["id"], {})
        if any(fact[key] != value for key, value in one.items()):
            raise Refused(f"{fact['id']}: this is not the sentence from before {number}")


def with_change(now, change, version, approved, before=None):
    """The three files as they are after the change. Old entries stay as they are. A new sentence gets the yeses of now as its approvals, and on a way back its earlier ones,
    from "before". New lines of a document alone leave the approvals as they are."""
    new = json.loads(json.dumps(now))
    new["rules"]["rules_version"] = version
    for name, one in change.get("rules", {}).items():
        _add(new["rules"]["rules"][name], "values", one.get("values", []))
        new["rules"]["rules"][name] |= {"cites": one["cites"]} if "cites" in one else {}
    for name, one in change.get("texts", {}).items():
        _add(new["texts"][name], "words", one["words"])
    earlier = {fact["id"]: fact["approved"] for fact in before["facts"]} if before else {}
    for fact in new["facts"]:
        if one := change.get("facts", {}).get(fact["id"]):
            if one.get("text", fact["text"]) != fact["text"]:
                fact["approved"] = earlier[fact["id"]] if before else [yes for yes in approved if yes["who"] in (fact["document_owner"], COMPLIANCE)]
            fact.update(one)
    new["rules"]["documents"] |= {number: one["to_version"] for number, one in change.get("documents", {}).items()}
    return new


def _add(one, key, entries):
    days = {entry["from"] for entry in entries}
    one[key] = sorted([entry for entry in one[key] if entry["from"] not in days] + entries, key=lambda entry: entry["from"] or "")  # only an entry without a value can have the same day


def write_data(data, new):
    """The rules come last. A reader never sees half a file."""
    for part in ("texts", "facts", "rules"):
        files.write(data / FILES[part], new[part])


def for_a_copy(package, now, today, before=None):
    """What a copy gets for the tests. The approvals of the sentences are only there, and the copy is thrown away."""
    approved = [{"who": who, "day": f"{today}"} for who in {COMPLIANCE, *(fact["document_owner"] for fact in now["facts"])}]
    return with_change(now, package["change"], now["rules"]["rules_version"] + 1, approved, before)


def keep(data, before):
    before.mkdir(parents=True, exist_ok=True)
    for name in FILES.values():
        shutil.copyfile(data / name, before / name)


def put_back(data, before, version, documents=None):
    """The old files again, with a new version number, because a number never goes down."""
    old = read_data(before)
    old["rules"]["rules_version"] = version
    old["rules"]["documents"] |= documents or {}
    write_data(data, old)


def look_at_examples(package, now):
    examples = package["examples"]
    if not isinstance(examples, list) or not all(isinstance(one, dict) for one in examples):
        raise Refused("The examples are not whole")
    if any(one.get("values") for one in package["change"].get("rules", {}).values()) and len(examples) < NEEDS_EXAMPLES:
        raise Refused("A changed value needs at least 2 examples")
    if len({str(one.get("id")) for one in examples}) != len(examples):
        raise Refused("Two examples have the same number")
    for one in examples:
        kind = EXAMPLES.get(str(one.get("kind")))
        if not kind:
            raise Refused(f"{one.get('id')}: the portal has no such kind of example")
        if set(one) != {"id", "kind", "day", "given", "right"} or not re.fullmatch(r"\d{4}-\d\d-\d\d", str(one["day"])) or any(not isinstance(one[part], dict) or set(one[part]) != set(kind[part]) for part in ("given", "right")):
            raise Refused(f"{one.get('id')}: the example is not whole")
        if one["kind"] == "value" and one["given"]["rule"] not in now["rules"]["rules"]:
            raise Refused(f"{one['id']}: the portal has no such rule")


# The four steps

class Door:
    def __init__(self, folder, clock, switches, record, answers, data=DATA, only=None):
        """"only" names the test files for a practice run. In the real door all tests run."""
        self.data, self.clock, self.switches, self.record, self.answers, self.only = data, clock, switches, record, answers, only
        self.inbox, self.outbox, self.own, self.ai_runs = folder / PLACES["change_agent"]["in"], folder / PLACES["change_agent"]["out"], folder / "door", folder / "ai-runs"
        self.documents = self.inbox.parent.parent / "documents"
        self.shown = Shown(answers.database, clock)
        self.testing, self.lock = None, threading.RLock()  # a test runs beside everything else, and both write the state
        self._write_about()

    def _write_about(self):
        """What the change agent can send. The door still looks at everything itself."""
        now = read_data(self.data)
        never = {"rules": [name for name, one in now["rules"]["rules"].items() if one["may_change"] != "yes"], "texts": list(NEVER_TEXTS)}
        files.write(self.outbox / "about.json", {"form": FORM, "tool": TOOL, "rules_version": _version(now), "at": _second(self.clock()), "takes": [*FILES, "documents"], "never": never, "examples": {kind: one | ({"samples": SAMPLES[kind]} if kind in SAMPLES else {}) for kind, one in EXAMPLES.items()}})

    def state(self):
        return {"tested": {}, "ready": None, "live": None, "lived": {}, "history": [], "with_the_model": [], "test_again": None, "told": []} | (files.read(self.own / "state.json") or {})

    def _save(self, **changed):
        with self.lock:
            files.write(self.own / "state.json", self.state() | changed)

    def _package_folder(self, package):
        return self.documents / f"{package['id']}-{package['version']}"

    def take(self, wait=False, before_the_start=False):
        """Looks into the folder. Each package gets one answer. A test takes minutes, so it runs beside everything else, and before the start of the portal nothing is
        tested."""
        for file in sorted(self.inbox.glob("*.json")):
            if (self.outbox / file.name).exists():
                continue
            package = files.read(file)
            if isinstance(package, dict) and package.get("step") == "try":
                if before_the_start:
                    continue
                self._beside(wait, self._answer, file.name, package)
            else:
                self._answer(file.name, package)
        if self.state()["test_again"] and not before_the_start:  # after the answer to "Back", and once more when the laptop went off in the middle
            self._beside(wait, self._test_again)

    def _beside(self, wait, work, *what):
        """One test at a time. What finds no place now gets one when the door looks again."""
        if self.testing and self.testing.is_alive():
            return
        self.testing = threading.Thread(target=work, args=what, daemon=True)
        self.testing.start()
        if wait:
            self.testing.join()

    def _answer(self, name, package):
        package = package if isinstance(package, dict) else {}
        step, more, between = package.get("step") if package.get("step") in STEPS else None, {}, []
        try:
            self._look_at_the_form(package, step)
            if step != "back" and self.clock() > datetime.fromisoformat(package["answer_by"]):
                good, result, why = False, "Too late", "The time for an answer was over"
            else:
                now, today = read_data(self.data), self.clock().date()
                if step in ("try", "ready"):
                    look(package["change"], now, today, self._package_folder(package))
                    look_at_examples(package, now)
                    self._look_at_way_back(package)
                good, why, more = getattr(self, f"_{step}")(package, now, today)
                result, between = more.pop("result", RESULT[step][0 if good else 1]), more.pop("between", [])
        except Refused as problem:
            good, result, why = False, "Refused", str(problem)
        except Exception as problem:  # the change agent gets an answer in any case, and the old rules stay
            good, result, why = False, "Could not finish", type(problem).__name__
        moment, number = self.clock(), str(package.get("id") or "")[:20]
        history = {"at": moment.isoformat(), "id": number, "step": step or "", "result": result, "why": why, "between": between}
        with self.lock:
            self._save(history=[*self.state()["history"], history][-200:])
        files.write(self.outbox / name, {"form": FORM, "tool": TOOL, "id": number, "version": package.get("version"), "step": step, "yes": good, "result": result, "why": why, "at": _second(moment)} | more)

    @staticmethod
    def _look_at_the_form(package, step):
        if package.get("form") != FORM:
            raise Refused("The portal does not know this form of a package")
        if package.get("tool") != TOOL:
            raise Refused("The package is for another tool")
        if not step or not all(name in package for name in PARTS) or not re.fullmatch(r"[A-Z]{1,5}-?\d{1,6}", str(package["id"])) or type(package["version"]) is not int or not isinstance(package["way_back_of"], str | None):
            raise Refused("The package is not whole")
        if package.get("fingerprint") != fingerprint(package):
            raise Refused("The fingerprint does not fit the package")
        if step != "back" and not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", str(package.get("answer_by"))):
            raise Refused("The package does not say until when it needs an answer")

    def _code(self):
        """The code and everything beside it that decides what the portal does. The three files of the rules are not in it."""
        return code_of(self.data)

    def _rules(self):
        return _of_files(self.data / name for name in FILES.values())

    def _before(self, package):
        """What the portal had before the change that this one takes back, or None."""
        lived = self.state()["lived"].get(package["way_back_of"]) if package["way_back_of"] else None
        return read_data(self.own / f"before-{lived['version']}") if lived else None

    def _look_at_way_back(self, package):
        if package["way_back_of"]:
            look_at_way_back(package, self.state()["lived"].get(package["way_back_of"]), self._before(package))

    def _try(self, package, now, today):
        code, rules, new = self._code(), self._rules(), for_a_copy(package, now, today, self._before(package))
        found = self._run_tests(new, package["examples"], [self._package_folder(package) / one["file"] for one in package["change"].get("documents", {}).values()])
        back = self._there_and_back(new)
        if not found:
            return False, "The command for the tests left no result", {"result": "Could not finish"}
        all_examples = all(found["examples"].get(str(one["id"]), {}).get("passed") for one in package["examples"])
        good = found["run"] == found["passed"] > 0 and not found["failed"] and all_examples and back
        tests = {name: found[name] for name in ("run", "passed", "failed", "failed_cases", "skipped", "skipped_cases")} | {"back": back, "run_on": f"{today}", "seconds": found["seconds"]}
        with self.lock:
            self._save(tested=self.state()["tested"] | {package["id"]: {"fingerprint": package["fingerprint"], "code": code, "rules": rules, "good": good, "found": tests}})
        return good, "" if good else "Tests failed" if back else "The way back did not work on the copy", {"tests": tests, "examples": found["examples"]}

    def _run_tests(self, new, examples, documents):
        """All tests without the AI model, on a copy that gets these three files and these documents. Gives the result, or None when there is none."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
            place = Path(place)
            command = [sys.executable, str(self.data.parent / "code-tests" / "run_on_copy.py"), "--result", str(place / "result.json")]
            for part, value in (new | {"examples": examples}).items():
                files.write(place / f"{part}.json", value)
                command += [f"--{part}", str(place / f"{part}.json")]
            command += ["--documents", *map(str, documents)] if documents else []
            subprocess.run(command + (["--only", *self.only] if self.only else []), capture_output=True, timeout=LONGEST_TEST)
            return files.read(place / "result.json")

    def _there_and_back(self, new):
        """The way of Switch and Back on a copy of the three files. Afterwards they must be as before, apart from the version number."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
            place = Path(place)
            keep(self.data, place)
            before = read_data(place)
            keep(place, place / "before")
            write_data(place, new)
            there = read_data(place) == new
            put_back(place, place / "before", before["rules"]["rules_version"] + 2)
            after = read_data(place)
        after["rules"]["rules_version"] = before["rules"]["rules_version"]
        return there and after == before

    def _ready(self, package, now, today):
        tested = self.state()["tested"].get(package["id"])
        if not tested or not tested["good"] or tested["fingerprint"] != package["fingerprint"]:
            return False, "This package was not tested, or its test failed", {}
        if (tested["code"], tested["rules"]) != (self._code(), self._rules()):
            return False, "The portal has changed since the test. Test it again", {}
        if self._new_sentence(package, now) and None in self._ai_sets(package).values():
            return False, "The practice sets have not passed with the AI model and these client facts yet", {}
        self._look_at_yes(package, now, today)
        until = self.switches.hold(rule("door_hold_minutes", today))
        self._save(ready={"id": package["id"], "fingerprint": package["fingerprint"]})
        return True, "", {"until": until[:19]}

    @staticmethod
    def _new_sentence(package, now):
        """The model reads the sentences. A new number, a new line of a document or a sentence that comes back needs no run with it."""
        old = {fact["id"]: fact["text"] for fact in now["facts"]}
        return not package["way_back_of"] and any(one.get("text", old[name]) != old[name] for name, one in package["change"].get("facts", {}).items())

    def _ai_same_as(self, now):
        """The newest version that passed both sets with the real model, and in which the model got the same words as now, apart from the numbers. "" when there is none."""
        same, found = {"gets": what_the_ai_gets(self.data, now), "model": settings()["model"]}, list(self.state()["with_the_model"])
        runs = [run for file in sorted(self.ai_runs.glob("*.json")) if (run := files.read(file)) and run.get("passed") and not run.get("package")]
        for version in {run["rules"] for run in runs}:
            passed = {run["set"]: run for run in runs if run["rules"] == version and same.items() <= run.items()}
            if passed.keys() == AI_SETS.keys():
                found.append(same | {"version": version, "at": min(run["at"] for run in passed.values())})
        return max((one for one in found if same.items() <= one.items()), key=lambda one: one["at"], default={"version": ""})["version"]

    def _ai_sets(self, package):
        """{set: the newest passed run with the model of the portal and exactly this package, or None}. A person starts these runs: code-tests/run_ai_sets.py."""
        runs = [run for file in sorted(self.ai_runs.glob("*.json")) if (run := files.read(file)) and run.get("package") == package["fingerprint"] and run.get("code") == self._code() and run["model"] == settings()["model"] and run.get("passed")]
        return {name: next((run for run in reversed(runs) if run["set"] == name), None) for name, (job, _) in AI_SETS.items() if self.switches.passed(job)}

    @staticmethod
    def _look_at_yes(package, now, today):
        given = package.get("yes")
        if not isinstance(given, list) or not all(isinstance(one, dict) and isinstance(one.get("who"), str) and re.fullmatch(r"\d{4}-\d\d-\d\d", str(one.get("day"))) and one["day"] <= f"{today}" and one.get("version") == package["version"] for one in given):
            raise Refused("A yes is not whole, or is for another version")
        who = {one["who"] for one in given}
        missing = [" or ".join(sorted(group)) for group in needed_yes(package["change"], now, bool(package["way_back_of"])) if not group & who]
        if missing:
            raise Refused(f"A yes is missing: {', '.join(missing)}")

    def _switch(self, package, now, today):
        state = self.state()
        live, ready = state["live"], state["ready"] == {"id": package["id"], "fingerprint": package["fingerprint"]} and self.switches.is_held()
        if live and (live["id"], live["fingerprint"], live["version"]) == (package["id"], package["fingerprint"], now["rules"]["rules_version"]):
            return True, "", {"rules_version": _version(now)}  # asked a second time
        if not ready or state["tested"][package["id"]]["rules"] != self._rules():
            return False, "The portal is not ready for this package, or it waited too long. It went on with the old rules", {}
        self._look_at_yes(package, now, today)
        version, tests, moment = now["rules"]["rules_version"] + 1, state["tested"][package["id"]]["found"], self.clock()
        begins = min((entry["from"] for part, key in (("rules", "values"), ("texts", "words")) for one in package["change"].get(part, {}).values() for entry in one.get(key, [])), default=None)
        new = with_change(now, package["change"], version, [{"who": one["who"], "day": one["day"]} for one in package["yes"]], self._before(package))
        sets = self._ai_sets(package) if self._new_sentence(package, now) else {}
        keep(self.data, self.own / f"before-{version}")  # before anything else, so that Back works also when the laptop goes off in the middle
        self._save(ready=None, live={"id": package["id"], "fingerprint": package["fingerprint"], "version": version, "at": moment.isoformat(), "begins": begins},
                   lived=state["lived"] | {package["id"]: {"version": version, "change": package["change"]}})
        write_data(self.data, new)
        self._record_code_tests(moment, tests, new)
        for name, run in sets.items():
            job, what = AI_SETS[name]
            self.record.add(moment, "test", job, set=what, right=run["right"], of=run["of"], target=run["target"], set_size=run["of"], passed=True, model=run["model"], rules=_version(new), run_on=run["at"][:10], finished=True)
        if sets:
            self._save(with_the_model=[*self.state()["with_the_model"], {"version": _version(new), "gets": what_the_ai_gets(self.data, new), "model": settings()["model"], "at": max(run["at"] for run in sets.values())}])
        self.switches.go_on()
        self.switches.end_stop()
        self._write_about()
        return True, "", {"rules_version": _version(new)}

    def _record_code_tests(self, moment, tests, now):
        self.record.add(moment, "test", "all", set=SET_NAME, right=tests["passed"], of=tests["run"], target=tests["run"], set_size=tests["run"], passed=tests["run"] == tests["passed"] > 0, model="none", ai_same_as=self._ai_same_as(now), rules=_version(now),
                        run_on=tests["run_on"], finished=True)

    def _test_again(self):
        """After a way back the version is new, and nobody has tested it. So all tests really run once more. Until their line is there, the control centre asks for extra checks."""
        wanted, now = self.state()["test_again"], read_data(self.data)
        if wanted["rules_version"] == _version(now):
            try:
                found = self._run_tests(now, [], [file for file in map(Path, wanted["documents"]) if file.is_file()])
            except (OSError, subprocess.SubprocessError):
                found = None
            moment = self.clock()
            if found and read_data(self.data) == now:
                self._record_code_tests(moment, found | {"run_on": f"{moment:%Y-%m-%d}"}, now)
            if not found or found["failed"] or not found["run"]:
                what = f"{found['failed']} of {found['run']} tests failed: {', '.join(found['failed_cases'])[:300]}" if found else "The tests left no result"
                self._tell(f"After a change was taken back, the portal was tested again. {what}. Until a test passes, every answer gets an extra check.")
        with self.lock:
            if self.state()["test_again"] == wanted:
                self._save(test_again=None)

    def _used_since(self, first):
        """Why a new value cannot be taken back any more, or "". An announcement before its first day does not count."""
        last = self.shown.last_day()
        if not last:
            return "Nobody can tell if a client has seen the new value"
        return "The new value was used: the portal showed a page or sent a notice since its first day" if last >= first else ""

    def _tell(self, words):
        """headservice reads it on the page Home. The same words on the same day stand there once."""
        with self.lock:
            told, line = self.state()["told"], {"day": f"{self.clock():%Y-%m-%d}", "words": words}
            if line not in told:
                self._save(told=[*told, line])

    def _back(self, package, now, today):
        """It is always done, also when nothing went live. A go-live that broke off depends on this."""
        state = self.state()
        live, version = state["live"], now["rules"]["rules_version"]
        if package["id"] not in state["lived"]:
            self._save(ready=None)
            self.switches.go_on()
            return True, "", {"result": NOTHING_TO_UNDO, "rules_version": _version(now), "decided_in_between": 0}
        if not live or (live["id"], live["fingerprint"]) != (package["id"], package["fingerprint"]):
            return False, "This is not the change that went live last", {}
        if live["begins"] and live["begins"] <= f"{today}" and (why := self._used_since(live["begins"])):
            self.switches.stop()
            self._tell(f"{package['id']} could not be taken back. {why}. The new value stays, and no job of the AI works alone until the next change is live.")
            return False, f"{why}. The way back is a new package with the old value from another day", {}
        documents = _new_documents(package)
        put_back(self.data, self.own / f"before-{live['version']}", max(live["version"], version) + 1, {number: one["to_version"] for number, one in documents.items()})
        again = {"rules_version": _version(read_data(self.data)), "documents": [str(self._package_folder(package) / one["file"]) for one in documents.values()]}
        self._save(ready=None, test_again=again, live=None, lived={number: one for number, one in state["lived"].items() if number != package["id"]})
        between = [one["number"] for one in self.answers.between(POR_1, live["at"], self.clock().isoformat())]
        self.switches.go_on()
        self.switches.end_stop()
        self._write_about()
        return True, "", {"rules_version": _version(read_data(self.data)), "decided_in_between": len(between), "between": between}


def _new_documents(package):
    """The documents that get their old words again, with the next version number."""
    wanted = package.get("new_documents")
    return {number: one for number, one in wanted.items() if number in package["change"].get("documents", {}) and isinstance(one, dict) and isinstance(one.get("to_version"), str) and re.fullmatch(r"[\w ,()-]+\.\w+", str(one.get("file")))} if isinstance(wanted, dict) else {}


def _version(now):
    """As in the record for the control centre."""
    return f"{TOOL}-{now['rules']['rules_version']}"


def _second(moment):
    return f"{moment:%Y-%m-%dT%H:%M:%S}"


def code_of(data):
    project = data.parent
    others = [file for file in data.glob("*.json") if file.name not in FILES.values()]
    return _of_files([*(project / "app").glob("*.py"), *(project / "app" / "static").iterdir(), project / "settings.json", *others])


def what_the_ai_gets(data, now):
    """A fingerprint of the instructions and of the sentences that the AI model reads, with their gaps. A number that a rule puts into a gap is data, like the value of an
    account, so it is not in here."""
    code = _of_files(data.parent / "app" / name for name in AI_CODE)
    sentences = [[fact["id"], fact["text"]] for fact in now["facts"]] + [[name, now["texts"][name]["words"]] for name in AI_TEXTS]
    return hashlib.sha256(json.dumps([code, sentences, settings()["search_model"]]).encode()).hexdigest()
