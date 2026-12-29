"""Program 1: the file maker. Every minute it takes the parts that the CRM and core admin put into the inbox, checks them and
writes one drawer for each client.

All drawers are written again each time, with the same time in them, also when nothing changed. So no file shows that something happened to
one client. Their names are random. The client website never reads the inbox."""
import re
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

from app import files, gate
from app.allowed import COMES_LATER, CORE_PART, CRM_PART, DOOR, DRAWER, Cleaner, Refused
from app.clock import Clock
from app.connections import PLACES, Crm
from app.rules import rule

PROJECT = Path(__file__).resolve().parent.parent
FOR_SERVICE, FOR_MLRO = ("headservice", "admin"), ("mlro",)
MOST_KEPT = 500  # lines in each list of problems


class FileMaker:
    def __init__(self, folder, clock):
        self.inbox, self.out, self.own, self.clock, self.crm = folder / "inbox", folder / "portal", folder / "file-maker", clock, Crm(folder)

    def run(self):
        """One round. Gives the number of drawers that were written."""
        now = self.clock()
        files.write(self.own / "round.json", {"at": f"{now:%Y-%m-%dT%H:%M:%S}"})  # so that the staff page can say that it runs
        arrived = [(self._arrived(PLACES["file_maker_inbox"][tool]), fields) for tool, fields in (("crm", CRM_PART), ("core_admin", CORE_PART))]
        may_register = self._door(now, arrived[1][0])
        if not all(self._fresh(part.values(), now) for part, _ in arrived):
            self.tell(now, FOR_SERVICE, "No new files of the other tools arrived.")
            return 0  # the drawers of all clients grow old together
        names = files.read(self.out / "names.json") or {}
        new = sorted({client for part, _ in arrived for client in part} & may_register - names.keys())  # nothing is said about the files of all others
        files.write(self.out / "names.json", names | {client: f"{secrets.token_hex(16)}.json" for client in new})
        names = files.read(self.out / "names.json")
        written, self.answered = 0, []
        for client, name in names.items():
            place = self.out / "drawers" / name
            last = files.read(place)
            parts = [self._part(client, part.get(client), fields, last, now) for part, fields in arrived]
            if all(parts):
                files.write(place, {"format": 1, "client": client, "made_at": f"{now:%Y-%m-%dT%H:%M}"} | parts[0] | parts[1])
                written += 1
        files.write(self.own / "answered.json", self.answered)  # only for the staff website
        return written

    def _arrived(self, tool):
        return {file.stem: files.read(file) for file in sorted((self.inbox / tool).glob("*.json")) if re.fullmatch(r"FW\d{4}", file.stem)}

    def _part(self, client, new, fields, last, now):
        """What one tool says about this client: the new part after the check, or the last good one. None when there is neither."""
        last = {name: (COMES_LATER | last)[name] for name in fields} if last else None
        if new is None:
            self.tell(now, FOR_SERVICE, "The file of a client is missing or not whole. The last good one stays.")
            return last
        if not isinstance(new, dict) or new.get("client") != client or not self._own_accounts(new):
            self.tell(now, FOR_SERVICE, "The file of a client was refused, because it did not belong to this client. The last good one stays.")
            return last
        new = {name: value for name, value in COMES_LATER.items() if name in fields} | {name: value for name, value in new.items() if name not in ("format", "client", "made_at")}
        if isinstance(new.get("messages"), list):
            new["messages"] = self._through_the_gate(client, new["messages"], now)
        cleaner = Cleaner()
        try:
            part = cleaner.clean(new, {name: DRAWER[name] for name in fields}, last)
        except Refused:
            self.tell(now, FOR_SERVICE, "The file of a client was refused, because something in it is missing. The last good one stays.")
            part = last
        for words in cleaner.for_service:
            self.tell(now, FOR_SERVICE, words)
        for words in cleaner.for_mlro:
            self.tell(now, FOR_MLRO, words, client)
        return part

    def _through_the_gate(self, client, messages, now):
        """A reply of a person that must not go out goes back to its writer, once. The client sees no change. The number of a message, the
        name of its writer and the message that it answers never reach the drawer."""
        kept, place = [], self.own / "sent-back.json"
        sent_back = files.read(place) or []
        for one in messages:
            if not isinstance(one, dict):
                kept.append(one)
                continue
            number, writer = one.get("number"), one.get("writer")
            why = gate.reason(str(one.get("words")), client) if one.get("from") != "client" else None
            if not why:
                kept.append({name: value for name, value in one.items() if name not in ("number", "writer", "answers")})
                if one.get("from") == "us" and isinstance(one.get("answers"), str):
                    self.answered.append([client, one["answers"]])
            elif [client, number] not in sent_back:
                self.crm.send("reply back", client, now, number=number, writer=writer, reason=why)
                sent_back.append([client, number])
                files.write(place, sent_back)
        return kept

    @staticmethod
    def _own_accounts(new):
        """The number of the client stands inside each account number. A closed account does not come any more, but its movements do."""
        start = f"AC{new['client'].removeprefix('FW')}-"
        parts = [new.get(name) for name in ("accounts", "movements", "requests", "checking")]
        return all(str(item.get("account")).startswith(start) for items in parts if isinstance(items, list) for item in items if isinstance(item, dict))

    @staticmethod
    def _fresh(arrived, now):
        """The newest file says when this tool wrote last."""
        times = []
        for new in arrived:
            try:
                times.append(datetime.fromisoformat(new["made_at"]))
            except (TypeError, KeyError, ValueError):
                continue
        return bool(times) and now - max(times) <= timedelta(minutes=rule("drawer_old_minutes", now))

    def _door(self, now, accounts):
        """The door file: who may register, the date of birth and the phone. A line that is not right keeps its last good version. The CRM's yes counts only when core
        admin has sent an account too. Gives the clients who may register."""
        new, place = files.read(self.inbox / "door.json"), self.out / "door.json"
        if not isinstance(new, list):
            self.tell(now, FOR_SERVICE, "The door file is missing or not whole. The last good one stays.")
            return {line["client"] for line in files.read(place) or [] if line["may_register"]}
        last = {line["client"]: line for line in files.read(place) or []}
        names = files.read(self.out / "names.json") or {}
        cleaner, lines = Cleaner(), []
        for line in new:
            try:
                lines.append(cleaner.clean(line, DOOR, last.get(line.get("client")) if isinstance(line, dict) else None))
            except Refused:
                continue
        for line in lines:
            part = accounts.get(line["client"])
            line["may_register"] &= bool(part["accounts"] if isinstance(part, dict) and "accounts" in part else line["client"] in names)
        for words in cleaner.for_service:
            self.tell(now, FOR_SERVICE, words)
        for words in cleaner.for_mlro:
            self.tell(now, FOR_MLRO, words)
        files.write(place, lines)
        return {line["client"] for line in lines if line["may_register"]}

    def tell(self, now, who, words, client=None):
        """Once a day for each problem, never with a value. The MLRO has a file of their own, and no other list counts its lines."""
        place = self.own / ("for-mlro.json" if who == FOR_MLRO else "for-service.json")
        told = files.read(place) or []
        line = {"day": f"{now:%Y-%m-%d}", "to": list(who), "words": words} | ({"client": client} if client else {})
        if line not in told:
            files.write(place, [*told, line][-MOST_KEPT:])

    def told(self, who):
        return files.read(self.own / ("for-mlro.json" if who == FOR_MLRO else "for-service.json")) or []


if __name__ == "__main__":
    folder = PROJECT / "app-data"
    maker = FileMaker(folder, Clock(folder / "clock.json").now)
    while True:
        try:
            maker.run()
        except OSError as problem:
            print(f"The file maker could not write: {problem}. It tries again in a minute.", flush=True)
        time.sleep(60)
