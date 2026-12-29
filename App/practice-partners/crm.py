"""A practice partner: it stands in for the CRM. It has the staff notes, the marks and the full list of needed papers inside,
and hands over only what the list of allowed fields names. It reads the portal's inbox: messages, changes, papers and cases."""
import copy
import hashlib
import hmac
import json
import threading
from contextlib import suppress
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image

from common import DATA, delete, practice_files, put, read

PRACTICE = "fernhaven practice reading"  # a practice paper has the two readings inside. This partner cannot read a real paper
ABOUT = ("Danger", "Pressure by a caller", "Complaint", "Needs support", "Personal data", "Letter of somebody else", "Question", "Not sorted")
NAMES = ("clientcare", "teamleader", "complaints", "dpo", "service")
TYPES = ("Wishes form",)  # a paper of any other type is read and sorted by the CRM
PART = ("for", "holders", "contact", "messages", "papers_needed", "complaints")
FOR_CLIENTS = ("Acknowledgement sent", "Question sent, waiting for the client", "Client replied", "Waiting for a decision", "Final letter sent")  # updates of the complaints agent


class Crm:
    def __init__(self, clock, folder, key=""):
        self.key = hashlib.sha256(key.encode()).digest() if key else None  # only a fingerprint
        self.readings, self.reader_works, self.one_reading, self.answers = {}, True, None, True  # {number of the paper: what the two tools read}
        self.clock, self.folder, self.lock = clock, folder, threading.RLock()
        self.clients = {client: {part: whole.get(part, []) for part in PART} for client, whole in practice_files().items()}
        self.door = read(DATA / "practice-door.json")
        self.inside = {client: {"notes": [], "rating": "Standard", "marks": []} for client in self.clients}
        self.needed = {client: [] for client in self.clients}  # every paper, with the mark "ask on the portal"
        self.contacts, self.alerts, self.changes, self.cases, self.papers, self.back, self.tasks, self.read_by_ai = [], [], [], [], [], [], [], []
        self.history = []  # one line for each update of the portal. No task comes from it
        self.next = 1
        self.applications, self.waiting_papers = {}, {}  # {number of the portal: the item} and {file: what stands beside it}, for the section "New clients"

    def in_door(self, client):
        return next(line for line in self.door if line["client"] == client)

    # The portal's inbox

    def read_inbox(self):
        with self.lock:
            for file in sorted((self.folder / "portal-inbox").glob("*.json"), key=lambda file: file.stat().st_mtime_ns):
                item = read(file)
                delete(file)  # first, so that nothing is taken in twice when it is refused
                {"message": self._message, "change": self.changes.append, "case": self.cases.append, "stop": self.cases.append, "reply back": self.back.append, "application": self._application}[item["kind"]](item)
            for beside in sorted((self.folder / "incoming").glob("*.json")):
                item = read(beside)
                delete(beside)
                if item.get("for") == "application":
                    self.waiting_papers[item["file"]] = item
                    self._read(item["file"])
                    continue
                known = item.get("type") in TYPES
                (self.tasks if known else self.read_by_ai).append("A new wishes form came from the portal." if known else item["file"])
                if not known:
                    self._read(item["file"])
                self.papers.append(item | {"there": (self.folder / "incoming" / item["file"]).exists()})

            for file, item in list(self.waiting_papers.items()):  # nobody sent an application with it
                if f"{self.clock() - timedelta(days=1):%Y-%m-%dT%H:%M:%S}" > item["at"]:
                    self.waiting_papers.pop(file)
                    delete(self.folder / "incoming" / file)

    def _application(self, item):
        """It waits in "New clients" for a person, as a form that came by post."""
        folder = self.folder / "incoming"
        there = all((folder / one["file"]).exists() for one in item["papers"])
        self.applications[item["application"]] = item | {"state": "Received", "there": there, "form_bytes": (folder / item["form"]).read_bytes()}
        delete(folder / item["form"])
        for one in item["papers"]:
            self.waiting_papers.pop(one["file"], None)
            for file in (folder / one["file"], folder / f"{one['file']}.json"):
                if file.exists():
                    delete(file)

    def application_status(self, number):
        """One of five words. What is behind "Being checked" is never told."""
        if number not in self.applications:
            return 404, {"error": "not there"}
        state = self.applications[number]["state"]
        if state.startswith("Needs: "):
            paper = state.removeprefix("Needs: ")
            return 200, {"status": "We need something from you", "papers": [paper] if paper in ("Photo ID", "Proof of address") else []}
        return 200, {"status": {"Received": "Received", "Open": "Open. You can register now", "Closed": "Closed"}.get(state, state.removeprefix("Raw: ") if state.startswith("Raw: ") else "Being checked"), "papers": []}

    def _read(self, file):
        """In place of the two reading tools. With real text in a PDF there is only one reading."""
        if self.one_reading:
            self.readings[file] = {"address": {"first": self.one_reading, "second": None}}
        elif file.endswith(".png"):
            with suppress(OSError, ValueError, KeyError), Image.open(self.folder / "incoming" / file) as picture:
                self.readings[file] = json.loads(picture.text[PRACTICE])

    def reading(self, file):
        """(status, answer) for one paper, in the form that the CRM's thread agreed."""
        if file not in self.readings and file not in self.waiting_papers and file not in [one["file"] for one in self.papers]:
            return 404, {"error": "not there"}
        if not self.reader_works or file not in self.readings:
            return 200, {"ready": False}
        return 200, {"ready": True, "values": [{"key": key} | both for key, both in self.readings[file].items() if isinstance(both, dict)]}

    def serve(self, host, port):
        """Only one address, with a key of its own: what was read in one paper that came from the portal."""
        crm = self

        class Calls(BaseHTTPRequestHandler):
            def do_GET(self):
                given = hashlib.sha256(self.headers.get("Authorization", "").removeprefix("Bearer ").encode()).digest()
                right = bool(crm.key) and hmac.compare_digest(given, crm.key)
                status, found = (401, {"error": "no key"}) if not right else (503, {}) if not crm.answers else crm.application_status(self.path.rpartition("/")[2]) if self.path.startswith("/link/application-status/") else crm.reading(self.path.removeprefix("/link/paper-readings/"))
                words = json.dumps(found).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(words)))
                self.end_headers()
                with suppress(OSError):
                    self.wfile.write(words)

            def log_message(self, *_):
                pass
        server = ThreadingHTTPServer((host, port), Calls)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return server

    def _message(self, item):
        """One contact, and one alert for the people in "to". What is unknown counts as not sorted, and an unknown name is dropped."""
        if any(one["item"] == item["item"] for one in self.contacts):
            return
        self.contacts.append(item | {"reason": "Portal question", "how": "Secure message"})
        self.alerts.append({"client": item["client"], "at": item["at"], "about": item["about"] if item["about"] in ABOUT else "Not sorted", "to": [name for name in item["to"] if name in NAMES] or ["teamleader"]})
        self._add(item["client"], "client", item["words"], item=item["item"], again=item.get("again"))

    def _add(self, client, who, words, writer=None, answers=None, **own):
        self.clients[client]["messages"].append({"number": self.next, "day": f"{self.clock():%Y-%m-%d}", "from": who, "words": words} | ({"writer": writer, "answers": answers} if writer else {}) | own)
        self.next += 1

    def read_updates(self, fetch):
        """fetch(number) gives everything after this number."""
        for one in fetch(self.history[-1]["number"] if self.history else 0):
            self.history.append(one)

    # What people do in the CRM

    def reply(self, client, words, writer="service", answers=None):
        """A reply that a person wrote for the client, and the message that it answers. The portal's last gate decides if it goes out."""
        self._add(client, "us", words, writer, answers)

    def ask_for(self, client, kind, on_portal):
        self.needed[client].append({"kind": kind, "since": f"{self.clock():%Y-%m-%d}", "on_portal": on_portal})

    def complaint(self, client, number, update):
        """An update of the complaints agent. The portal gets the newest one that a client may read."""
        if update in FOR_CLIENTS:
            others = [one for one in self.clients[client]["complaints"] if one["number"] != number]
            self.clients[client]["complaints"] = [*others, {"number": number, "day": f"{self.clock():%Y-%m-%d}", "update": update}]

    def confirm(self, change):
        """A person called the number that we held and confirmed the change."""
        client, day = change["client"], f"{self.clock():%Y-%m-%d}"
        self.clients[client]["contact"][change["field"]] = change["new"]
        if change["field"] == "phone":
            self.in_door(client).update(phone=change["new"], phone_changed_on=day)
        if change["field"] == "address":
            self.clients[client]["contact"]["address_changed_on"] = day

    # What a client may see

    def part(self, client):
        facts = copy.deepcopy(self.clients[client])
        there = {one["item"] for one in facts["messages"] if one.get("item")}  # the same words for another team are no second message of the client, whichever came first
        facts["messages"] = [{name: value for name, value in one.items() if name not in ("item", "again")} for one in facts["messages"] if one.get("again") not in there]
        facts["papers_needed"] = [{"kind": one["kind"], "since": one["since"]} for one in self.needed[client] if one["on_portal"]]
        return {"format": 1, "client": client, "made_at": f"{self.clock():%Y-%m-%dT%H:%M}"} | facts

    def send(self, inbox):
        with self.lock:
            for client in self.clients:
                put(inbox / "crm" / f"{client}.json", self.part(client))
            put(inbox / "door.json", self.door)
