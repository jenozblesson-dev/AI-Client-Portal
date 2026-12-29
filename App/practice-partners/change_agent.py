"""A practice partner: it stands in for the change agent. It writes packages into the folder of the door and reads the answers, in form 1 of
change-package.md. It shares no code with the portal, and its fingerprint is worked out here a second time."""
import hashlib
import json

from common import put, read

PARTS = ("id", "version", "tool", "change", "examples", "way_back_of")


def fingerprint(package):
    return hashlib.sha256(json.dumps({name: package[name] for name in PARTS}, sort_keys=True).encode()).hexdigest()


class ChangeAgent:
    def __init__(self, folder):
        self.into, self.out, self.documents, self.count = folder / "in", folder / "out", folder.parent / "documents", 0

    def send(self, step, number, change, examples=(), yes=(), version=1, day="2027-01-19", way_back_of=None, **changed):
        """Gives the name of the file. "yes" are sign-in names, each for this version. A test can send something wrong with "changed"."""
        package = {"form": 1, "step": step, "at": f"{day}T18:00:00", "answer_by": None if step == "back" else "2027-12-31T18:00:00", "id": number, "version": version, "tool": "client-portal", "way_back_of": way_back_of,
                   "change": change, "examples": list(examples)}
        package |= {"fingerprint": fingerprint(package), "yes": [{"who": who, "version": version, "day": day} for who in yes] if step in ("ready", "switch") else []} | ({"new_documents": {}} if step == "back" else {})
        return self.give(package | changed)

    def give(self, package):
        self.count += 1
        name = f"{self.count:04}-{package['id']}-{package['step']}.json"
        put(self.into / name, package)
        return name

    def new_document(self, number, old_version, new_version, file, data, change="CH-0001", version=1):
        """Puts a new version of a company document into the folder of this version of the change. Gives the entry for the package."""
        place = self.documents / f"{change}-{version}"
        place.mkdir(parents=True, exist_ok=True)
        (place / file).write_bytes(data)
        return {number: {"from_version": old_version, "to_version": new_version, "file": file, "sha256": hashlib.sha256(data).hexdigest()}}

    def answer(self, name):
        file = self.out / name
        return read(file) if file.exists() else None

    def about(self):
        return read(self.out / "about.json")
