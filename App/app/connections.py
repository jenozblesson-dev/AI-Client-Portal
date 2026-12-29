"""The other tools that the portal knows, from connections.json: a call to core admin, and two inboxes of the CRM. There is no other way out."""
import http.client
import json
import os
import secrets
from contextlib import closing
from pathlib import Path

from app import files
from app.allowed import CHARGES, PAPERS, account_number, client_number, day, like, one_of, or_none, pounds, request_number

PLACES = json.loads((Path(__file__).resolve().parent.parent / "connections.json").read_text(encoding="utf-8"))
KEY = "FERNHAVEN_PORTAL_KEY"  # start.py makes a new key at each start. It is only in the memory of two programs, never in a file
DOCUMENTS_KEY = "FERNHAVEN_CORE_ADMIN_KEY_PORTAL"  # another one, only for the files that core admin made for clients
READER_KEY = "FERNHAVEN_CRM_KEY_CLIENT_PORTAL"  # only for what the CRM's reader read in a paper from the portal
DOCUMENT_KINDS = ("Payment confirmation",)  # a closed list. A yearly statement and a welcome letter come later
MOST_BYTES = 2 * 1024 * 1024  # of one such file
REASONS = ("account", "amount", "too young", "same day")


class Closed(Exception):
    """Core admin cannot be reached, so nothing arrived there."""


class NotAllowed(Closed):
    """Core admin did not take our key. Nothing arrived there either."""


class NoAnswer(Exception):
    """Core admin was reached and gave no answer in time, or one that we do not understand. Nobody knows what it did."""


class NotPossible(Exception):
    """Core admin says why a request cannot be made. One of the four reasons."""


def take_key(name=KEY):
    """Reads the key once and removes it from the environment, so that no other program can get it from this one."""
    return os.environ.pop(name, "")


class CoreAdmin:
    def __init__(self, host=PLACES["core_admin"]["host"], port=PLACES["core_admin"]["port"], seconds=PLACES["core_admin"]["answer_seconds"], key=""):
        self.key = key
        self.place = {"host": host, "port": port, "timeout": seconds}

    def _call(self, path, asked):
        call = http.client.HTTPConnection(**self.place)  # straight to this laptop, never by way of another computer
        with closing(call):
            try:
                call.connect()
            except OSError as problem:
                raise Closed from problem
            try:
                call.request("POST", path, json.dumps(asked), {"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
                answer = call.getresponse()
                if answer.status == 401:
                    raise NotAllowed
                found = json.loads(answer.read()) if answer.status == 200 else None
            except (OSError, ValueError, http.client.HTTPException) as problem:
                raise NoAnswer from problem
        if not isinstance(found, dict):
            raise NoAnswer
        if found.get("not_possible") in REASONS:
            raise NotPossible(found["not_possible"])
        return found

    def estimate(self, asked):
        """The sum for the client. Core admin saves nothing."""
        found = self._call("/estimate", asked)
        charges = found.get("charges")
        if not (pounds(found.get("before_tax")) and all(name in found and or_none(pounds)(found[name]) for name in ("tax", "for_client")) and day(found.get("aim")) and isinstance(charges, list)
                and all(isinstance(one, dict) and pounds(one.get("amount")) and one.get("kind") in CHARGES and (one.get("until") is None or day(one["until"])) for one in charges)):
            raise NoAnswer
        return {name: found[name] for name in ("before_tax", "tax", "for_client", "aim")} | {"charges": [{name: one.get(name) for name in ("kind", "until", "amount")} for one in charges]}

    def send(self, asked):
        """Gives the number of the new request and the day we aim for."""
        found = self._call("/requests", asked)
        if not (request_number(found.get("number")) and day(found.get("aim"))):
            raise NoAnswer
        return found["number"], found["aim"]


class Link:
    """A read-only link of another tool on this laptop."""
    def __init__(self, tool, host=None, port=None, seconds=None, key=""):
        place = PLACES[tool]
        self.key, self.place = key, {"host": host or place["host"], "port": port or place["port"], "timeout": seconds or place["answer_seconds"]}

    def get(self, path, most, unknown=False):
        """The answer as bytes. With unknown=True, "404, not there" gives None."""
        with closing(http.client.HTTPConnection(**self.place)) as call:
            try:
                call.request("GET", path, headers={"Authorization": f"Bearer {self.key}"})
                answer = call.getresponse()
                found = answer.read(most + 1)
            except (OSError, http.client.HTTPException) as problem:
                raise NoAnswer from problem
        if unknown and answer.status == 404:
            return None
        if answer.status != 200 or len(found) > most:
            raise NoAnswer
        return found


class Documents:
    """The files that core admin made for clients. It always gives the whole list, so no question of ours names a client. Nothing of it is kept here."""
    LINE = {"document_id": like(r"D-\d{4,8}"), "client_id": client_number, "account": account_number, "kind": one_of(*DOCUMENT_KINDS), "made_on": day}

    def __init__(self, *place, key=""):
        self.link = Link("core_admin_documents", *place, key=key)

    def of(self, client):
        """The documents of one client, the newest first. A line that is not right in every field is left out."""
        try:
            lines = json.loads(self.link.get("/link/documents", 8 * MOST_BYTES))["documents"]
        except (ValueError, KeyError, TypeError) as problem:
            raise NoAnswer from problem
        own = [one for one in lines if isinstance(one, dict) and all(check(one.get(name)) for name, check in self.LINE.items())
               and one["client_id"] == client and one["account"].startswith(f"AC{client.removeprefix('FW')}-")] if isinstance(lines, list) else []
        return sorted(own, key=lambda one: (one["made_on"], one["document_id"]), reverse=True)

    def file(self, client, number):
        """The PDF, or None when this client has no document with this number. The list is asked again each time."""
        if number not in [one["document_id"] for one in self.of(client)]:
            return None
        found = self.link.get(f"/link/documents/{number}", MOST_BYTES)
        if not found.startswith(b"%PDF-"):
            raise NoAnswer
        return found


class Reader:
    """What the CRM's two reading tools read in a paper that came from the portal. It is asked with the name of the file, never with a client."""
    KEYS = ("full_name", "date_of_birth", "address")

    def __init__(self, *place, key=""):
        self.link = Link("crm_reader", *place, key=key)

    def values(self, paper):
        """{name: (first reading, second reading)}, or None while the paper waits or the CRM does not know it yet. Any other name in the answer is not looked at."""
        try:
            words = self.link.get(f"/link/paper-readings/{paper}", 10_000, unknown=True)
            found = json.loads(words) if words else {"ready": False}
            if found["ready"] is not True:
                return None
            return {one["key"]: (one["first"], one["second"]) for one in found["values"] if one["key"] in self.KEYS}
        except (ValueError, KeyError, TypeError) as problem:
            raise NoAnswer from problem


    STATUS = ("Received", "We need something from you", "Being checked", "Open. You can register now", "Closed")

    def status(self, number):
        """How far an application is: one of the five words, and the papers that we need. A number that the CRM does not know yet was received."""
        try:
            words = self.link.get(f"/link/application-status/{number}", 10_000, unknown=True)
            found = json.loads(words) if words else {"status": self.STATUS[0]}
            word, papers = found["status"], found.get("papers") or []
            if word not in self.STATUS or not isinstance(papers, list) or not all(one in PAPERS for one in papers):
                raise NoAnswer
            return word, papers
        except (ValueError, KeyError, TypeError, AttributeError) as problem:
            raise NoAnswer from problem


class Crm:
    """The two inboxes. The names of the files are random and say nothing about a client."""
    def __init__(self, folder):
        self.inbox, self.incoming = folder / PLACES["crm"]["portal_inbox"], folder / PLACES["crm"]["incoming"]

    def send(self, kind, client, at, **more):
        files.write(self.inbox / f"{secrets.token_hex(16)}.json", {"kind": kind, "client": client, "at": f"{at:%Y-%m-%dT%H:%M:%S}"} | more)

    def application_paper(self, at, name, data, ending, type):
        """A paper of a person who has no client number. The CRM drops it when no application names it."""
        return self.paper(None, at, name, data, ending, type, **{"for": "application"})

    def application(self, at, number, form, papers):
        """The filled form, and after it the item that names all files."""
        file = f"{secrets.token_hex(16)}.pdf"
        files.write_bytes(self.incoming / file, form)
        self.send("application", None, at, application=number, form=file, papers=papers)

    def paper(self, client, at, name, data, ending, type, **more):
        """The paper first and the client number beside it after that, so the CRM never sees the number without the paper."""
        file = f"{secrets.token_hex(16)}{ending}"
        files.write_bytes(self.incoming / file, data)
        files.write(self.incoming / f"{file}.json", {"client": client, "at": f"{at:%Y-%m-%dT%H:%M:%S}", "name": name, "file": file, "type": type} | more)
        return file
