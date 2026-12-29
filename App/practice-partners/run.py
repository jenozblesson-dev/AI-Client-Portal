"""Runs both practice partners as one program: core admin answers calls, and both write their files each minute.

Nobody works in these partners, so practice_answers.py moves requests on. After a new start everything is as at first."""
import json
import os
import sys
import time
import urllib.request

from common import FOLDER, PROJECT, portal_time, read
from core_admin import CoreAdmin
from crm import Crm
from practice_answers import Answers

UPDATES = "/link/updates?after="


def fetch(after, key):
    """The portal's list of updates for the CRM."""
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{read(PROJECT / 'connections.json')['portal']['staff']}{UPDATES}{after}", headers={"Authorization": f"Bearer {key}"}), timeout=5) as answer:
        return json.loads(answer.read())["updates"]


if __name__ == "__main__":
    places = read(PROJECT / "connections.json")
    crm, core = Crm(portal_time, FOLDER / "practice-crm", key=os.environ.pop("FERNHAVEN_CRM_KEY_CLIENT_PORTAL", "")), CoreAdmin(portal_time, key=os.environ.pop("FERNHAVEN_PORTAL_KEY", ""), documents_key=os.environ.pop("FERNHAVEN_CORE_ADMIN_KEY_PORTAL", ""))
    crm_key = os.environ.pop("FERNHAVEN_PORTAL_KEY_CRM", "")
    if "--once" not in sys.argv:
        core.serve(places["core_admin"]["host"], places["core_admin"]["port"])
        crm.serve(places["crm_reader"]["host"], places["crm_reader"]["port"])
    answers = Answers(crm, core)
    while True:
        try:
            crm.read_inbox()
            answers.go_on(time.monotonic())
            for partner in (crm, core):
                partner.send(FOLDER / "inbox")
        except (OSError, ValueError) as problem:
            print(f"The practice partner could not send: {problem}. It tries again.", flush=True)
        if "--once" in sys.argv:
            break
        try:
            crm.read_updates(lambda after: fetch(after, crm_key))
        except (OSError, ValueError):
            pass  # the staff website is still starting. The next round asks for the same number again
        time.sleep(20)
