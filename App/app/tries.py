"""The tries with the real AI model. The questions stopped after round 2 and the forms after round 3, and neither
reached its mark, so both are off in version 1. A try starts only after a round that was reached, with nothing changed between the two. The look for danger ran once and missed its mark.
It stays on for the staff only.

ai-tries.json holds what was run. "passed" is filled in by hand, after a person has compared every answer of the try with the approved ones."""
import json
from pathlib import Path

from app import files
from app.record import POR_2

FILE = Path(__file__).resolve().parent.parent / "ai-tries.json"
MOST, MOST_TRIES, MOST_LOOKS, NOT_FINISHED = 3, 2, 1, "Not finished"  # rounds of own examples, tries, and rounds of the check for danger
ROUNDS = {"own": "rounds", "danger": "looks"}


def read(file=FILE):
    return json.loads(file.read_text(encoding="utf-8"))


def passed(job):
    """Was a try passed for this job? POR-1 answers questions, POR-2 fills in forms."""
    return bool(read()["passed"].get(job))


def about_the_look():
    """What staff read about the check of the look for danger. The job stays on, and only the staff see its signs."""
    ran = [one for one in read()["looks"] if one["result"] != NOT_FINISHED]
    return "its check with the real AI model has not run yet" if not ran else "" if ran[-1]["reached"] else "mark not reached"


def _broke_off(one, code, result):
    """It never ended, and nothing was changed since. So it does not count, and starts again from the first question. After a change it counts as used."""
    return result == NOT_FINISHED and one.get("code") == code


def why_not(name, gets, found, code=""):
    """Why this set cannot start now, or None. "gets" is the fingerprint of everything that the model gets, and "code" of the whole program with its examples."""
    if name == "questions":
        return "The AI answers no question in version 1, so this set has no try. It does not run with the AI any more."
    if name == "danger":
        last = found["looks"][-1] if found["looks"] else None
        return "The check for danger ran already. Another round is not allowed." if len(found["looks"]) >= MOST_LOOKS and not _broke_off(last, code, last["result"]) else None
    if found["passed"].get(POR_2):
        return None  # after a passed try the sentences can run again at any time
    if name == "own":
        return f"There were {MOST} rounds of own examples already. Another one is not allowed." if len(found["rounds"]) >= MOST and not _broke_off(found["rounds"][-1], code, found["rounds"][-1]["result"]) else None
    last = found["rounds"][-1] if found["rounds"] else None
    if not last or not last["reached"]:
        return "A try starts only after a round of examples that reached its mark. " + ("The last round was not reached." if last else "There was no round yet.")
    if last["gets"] != gets:
        return "Something that the AI model gets has changed since the last round of own examples. A new round comes first."
    this = _open(found["tries"], gets, name, code)
    return None if this or len(found["tries"]) < MOST_TRIES else f"There were {MOST_TRIES} tries already. Another one is not allowed."


def _open(tries, gets, name, code):
    """The try to which this set still belongs."""
    return tries[-1] if tries and tries[-1]["gets"] == gets and (name not in tries[-1]["sets"] or _broke_off(tries[-1], code, tries[-1]["sets"][name])) else None


def start(name, gets, day, file=FILE, code=""):
    """Writes the start of a round or a try down, before the model is asked. Gives a sentence when it cannot start."""
    found = read(file)
    if (problem := why_not(name, gets, found, code)) or name not in ROUNDS and found["passed"].get(POR_2):
        return problem
    if name in ROUNDS:
        rounds = found[ROUNDS[name]]
        if rounds and _broke_off(rounds[-1], code, rounds[-1]["result"]):
            rounds.pop()
        rounds.append({"round": len(rounds) + 1, "day": day, "gets": gets, "code": code, "reached": False, "result": NOT_FINISHED})
    elif this := _open(found["tries"], gets, name, code):
        this["sets"][name], this["code"] = NOT_FINISHED, code
    else:
        found["tries"].append({"try": len(found["tries"]) + 1, "day": day, "gets": gets, "code": code, "sets": {name: NOT_FINISHED}})
    files.write(file, found)
    return None


def end(name, result, reached=False, file=FILE):
    found = read(file)
    if name not in ROUNDS and found["passed"].get(POR_2):
        return
    if name in ROUNDS:
        found[ROUNDS[name]][-1] |= {"reached": reached, "result": result}
    else:
        found["tries"][-1]["sets"][name] = result
    files.write(file, found)
