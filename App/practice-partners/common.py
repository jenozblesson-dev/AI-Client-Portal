"""What both practice partners need. They use no code of the portal, so that a mistake in one is not hidden by the same mistake in the other.

One thing is shared: app/saving.py, which tries again when Windows refuses a file and notes it. It knows nothing of the portal."""
import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.append(str(PROJECT))

from app.saving import again  # noqa: E402

DATA, FOLDER = PROJECT / "data", PROJECT / "app-data"

def read(file):
    return json.loads(again(file, lambda: file.read_text(encoding="utf-8")))


def delete(file):
    again(file, file.unlink)


def put(file, value):
    """A reader never sees half a file."""
    file.parent.mkdir(parents=True, exist_ok=True)
    new = file.with_suffix(".part")
    again(new, lambda: new.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8"))
    again(file, lambda: os.replace(new, file))


def practice_files():
    return {file.stem: read(file) for file in sorted((DATA / "practice-drawers").glob("*.json"))}


def portal_time():
    clock = read(FOLDER / "clock.json")
    if "same_day" in clock:
        return datetime.combine(datetime.fromisoformat(clock["same_day"]).date(), datetime.fromtimestamp(time.time()).time())
    return datetime.fromisoformat(clock["shows"]) + timedelta(seconds=max(0, time.time() - clock["set_at"]))
