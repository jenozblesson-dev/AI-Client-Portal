"""Do the programs run? For the Home page of the owner of the portal."""
import json
import urllib.request
from datetime import datetime, timedelta

from app import files
from app.connections import PLACES
from app.model import settings
from app.rules import rule

PORTAL = f"http://127.0.0.1:{PLACES['portal']['clients']}/static/base.css"


def answers(address):
    """One short call on this laptop."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(address, timeout=1) as answer:
            return answer.status == 200
    except OSError:
        return False


def model_answers():
    return answers(settings()["address"] + "/api/version")


def state(folder, now, portal=lambda: answers(PORTAL), model=model_answers):
    """[(what, in words)]. The file maker runs when its last round is not older than a drawer may be."""
    def when(at):
        return f"{datetime.fromisoformat(at):%H:%M} on {datetime.fromisoformat(at).day} {datetime.fromisoformat(at):%B %Y}" if at else "never"
    last = (files.read(folder / "file-maker" / "round.json") or {}).get("at")
    arrived = [made for tool in PLACES["file_maker_inbox"] if tool != "what" for made in [_newest(folder, tool)] if made]
    fresh = bool(last) and timedelta(minutes=-1) <= now - datetime.fromisoformat(last) <= timedelta(minutes=rule("drawer_old_minutes", now))
    return [("Client website", "It runs" if portal() else "It does not answer"), ("File maker", f"{'It runs' if fresh else 'It does not run'}. Last round: {when(last)}"),
            ("AI model", "It runs" if model() else "It does not answer. Questions of clients go to a person"), ("Last files of the other tools", when(min(arrived) if len(arrived) == len(PLACES["file_maker_inbox"]) - 1 else None))]


def _newest(folder, tool):
    """The time in the newest file of this tool."""
    found = [file for file in (folder / "inbox" / PLACES["file_maker_inbox"][tool]).glob("FW*.json")]
    try:
        return json.loads(max(found, key=lambda file: file.stat().st_mtime).read_text(encoding="utf-8")).get("made_at") if found else None
    except (OSError, ValueError, AttributeError):
        return None
