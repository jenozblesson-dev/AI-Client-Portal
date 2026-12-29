"""A whole portal for the practice sets: the two practice partners, the file maker and the client website, in a folder that is thrown away
afterwards, with a clock that only the run moves. The real data of the portal is never opened."""
import html
import json
import re
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app import files
from app.client import HOST, PORT, create_app
from app.clock import START
from app.connections import PLACES, CoreAdmin, Documents, Reader
from app.facts import COMPLIANCE, FACTS
from app.filemaker import FileMaker
from app.practice_model import PretendModel
from app.rules import text

sys.path.append(str(Path(__file__).resolve().parent.parent / "practice-partners"))  # only this file knows the partners, never a program of the portal
import change_agent  # noqa: E402, F401  (practice_changes uses it)
import control_centre  # noqa: E402, F401  (practice_staff uses it)
import core_admin  # noqa: E402
import crm  # noqa: E402

RIGHT_PASSWORD, NEW_PASSWORD = "a practice password", "another practice password"  # only for clients that exist while a run lasts


class NoTests(Exception):
    """The sentence says why a set cannot run."""


def approved(day=f"{START:%Y-%m-%d}"):
    """All client facts with both approvals, only for a practice run. The real list has none yet."""
    return [fact | {"checked": None, "approved": [{"who": who, "day": day} for who in {fact["document_owner"], COMPLIANCE}]} for fact in json.loads(json.dumps(FACTS))]


class Portal:
    """A whole portal for one run: the two practice partners, the file maker and the client website. Core admin answers by a real call."""

    def __init__(self, core_seconds=PLACES["core_admin"]["answer_seconds"], names=None, model=None, all_facts=None, passed=lambda job: True):
        self.place = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.folder, self.time, self.shown = Path(self.place.name), START, []
        self.crm, self.core = crm.Crm(self.now, self.folder / "practice-crm", key="a third key for one practice run"), core_admin.CoreAdmin(self.now, key="a key for one practice run", documents_key="another key for one practice run")
        self.server, self.crm_server = self.core.serve(HOST, 0), self.crm.serve(HOST, 0)
        self.changed = {}  # {client: {field: value}} for what arrives in another way than the partner sent it
        self.maker = FileMaker(self.folder, self.now)
        if names:  # a twin has the same random names of files, so that whole files can be compared
            files.write(self.folder / "portal" / "names.json", names)
        self.arrive()
        self.model = model or PretendModel()
        self.app = create_app(self.folder, self.now, core=CoreAdmin(HOST, self.server.server_port, core_seconds, key="a key for one practice run"), documents=Documents(HOST, self.server.server_port, core_seconds, key="another key for one practice run"), reader=Reader(HOST, self.crm_server.server_port, core_seconds, key="a third key for one practice run"), model=self.model, all_facts=approved() if all_facts is None else all_facts, passed=passed)
        self.signing, self.passed = self.app.state.signing, passed

    @property
    def arrived(self):
        """What the partners hand over now, both parts of each client together."""
        return {client: {name: value for name, value in (self.crm.part(client) | self.core.part(client)).items()} for client in self.crm.clients}

    def close(self):
        for server in (self.server, self.crm_server):
            server.shutdown()
            server.server_close()
        self.place.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def now(self):
        return self.time

    def wait(self, files_go_on=True, **time_passes):
        self.time += timedelta(**time_passes)
        if files_go_on:
            self.arrive()

    def arrive(self):
        """One round: the CRM reads its inbox, both partners send their files, and then the file maker works."""
        inbox = self.folder / "inbox"
        self.crm.read_inbox()
        for partner in (self.crm, self.core):
            partner.send(inbox)
        for client, fields in self.changed.items():
            for tool, part in (("crm", crm.PART), ("core-admin", core_admin.PART)):
                file = inbox / tool / f"{client}.json"
                mine = {name: value for name, value in fields.items() if name in part or name == "client" or tool == "core-admin" and name not in crm.PART}
                files.write(file, files.read(file) | mine)
        return self.maker.run()

    def told(self, who):
        return self.maker.told(who)

    def drawer_files(self):
        """{name: bytes} of all drawers."""
        return {file.name: file.read_bytes() for file in (self.folder / "portal" / "drawers").iterdir()}

    def in_door(self, client):
        return self.crm.in_door(client)

    def stay(self, browser, minutes):
        """Time passes, and the person at this browser goes on working."""
        for _ in range(minutes):
            self.wait(minutes=1)
            browser.post("/stay")

    def browser(self):
        browser = TestClient(self.app, base_url=f"http://{HOST}:{PORT}")
        return browser

    @property
    def messages(self):
        return self.signing.phones.messages

    def last_code(self):
        return re.search(r"\b\d{6}\b", self.messages[0][1])[0]

    def register(self, client, password=RIGHT_PASSWORD, browser=None):
        browser = browser or self.browser()
        browser.post("/register", data={"number": client, "born": self.in_door(client)["date_of_birth"]})
        return browser.post("/register/code", data={"code": self.last_code(), "password": password})

    def signed_in(self, client, password=RIGHT_PASSWORD, browser=None):
        """A browser in which this client has signed in. The registration is done when it is missing."""
        browser = browser or self.browser()
        if not self.signing.database.rows("SELECT 1 FROM sign_in WHERE client = ?", [client]):
            self.register(client, password)
        browser.post("/sign-in", data={"number": client, "password": password})
        browser.post("/sign-in/code", data={"code": self.last_code()})
        return browser

    def wrong_try(self, client, browser=None, password="not the password", code="000000"):
        browser = browser or self.browser()
        page = browser.post("/sign-in", data={"number": client, "password": password})
        return browser.post("/sign-in/code", data={"code": code}) if "/code" in str(page.url) else page

    def tries(self, client):
        found = self.signing.database.rows("SELECT wrong FROM tries WHERE number = ?", [client])
        return found[0]["wrong"] if found else 0

    def notices(self, client):
        return [(row["name"], row["how"]) for row in self.signing.database.rows("SELECT name, how FROM notices WHERE client = ? ORDER BY id", [client])]


def words(page):
    """What a person reads on a page, without the code around it."""
    return in_pounds(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page.text.split("<body>")[-1]))).strip())


def in_pounds(said):
    """The pages write £5.00, and the checks read 5.00 pounds."""
    return re.sub(r"£([\d,]+(?:\.\d+)?)", r"\1 pounds", said)


def shows(page, name):
    return in_pounds(text(name, START)) in words(page)


def line(item, part, expected, actual, passed, reason=""):
    return {"item": item, "part": part, "expected": expected, "actual": actual, "passed": passed, "reason": reason}
