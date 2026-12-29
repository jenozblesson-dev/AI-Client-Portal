"""All 22 practice clients use the running portal at the same time, and it works after a sudden stop, without the folder tests and without the internet.

    python code-tests/many_clients.py                    with the AI model of settings.json. Only one project uses it at a time, so ask first
    python code-tests/many_clients.py --pretend          with a small program in the place of Ollama
    python code-tests/many_clients.py --no-model         without any AI model

It starts a copy of the portal in a folder of its own, so app-data stays as it is, and measures real calls over the network of this computer. The result goes into test-results/many-clients.json and
belongs to exactly this version of the program. A portal that runs already must be closed first."""
import argparse
import contextlib
import html
import http.server
import json
import os
import platform
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import httpx2 as httpx

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))

from app import files  # noqa: E402
from app.changes import code_of  # noqa: E402
from app.client import HOST, PORT  # noqa: E402
from app.connections import PLACES  # noqa: E402
from app.model import settings  # noqa: E402
from app.rules import DATA  # noqa: E402
from app.running import model_answers  # noqa: E402
from app.staff import PORT as STAFF_PORT  # noqa: E402

RESULT = PROJECT / "test-results" / "many-clients.json"
CLIENTS = sorted(file.stem for file in (DATA / "practice-drawers").glob("FW*.json"))
BORN = {one["client"]: one["date_of_birth"] for one in json.loads((DATA / "practice-door.json").read_text(encoding="utf-8"))}
PAGES = ("/", "/accounts", "one account", "/requests", "/take-money-out", "/messages", "/ask", "/details", "/options", "/summary")  # 10 for each client
SECONDS, SHARE = 3, 0.95  # RUN-05
SAID = ("When does somebody answer me? This is message {} of today.", "Which day is best to reach you? I ask for the {}th time.")
PATIENCE = 22 * 65  # seconds for all looks of the AI, each has 60 at most


class Pretend(http.server.BaseHTTPRequestHandler):
    """Stands in for Ollama. It takes one second for a look and finds nothing."""
    def do_GET(self):
        self.reply({"version": "pretend"})

    def do_POST(self):
        wanted = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        time.sleep(1)
        lines = wanted.get("format", {}).get("properties", {}).get("sign", {}).get("enum", [""])
        self.reply({"message": {"content": json.dumps({"why": "a usual question", "sign": lines[-1]})}})

    def reply(self, what):
        body = json.dumps(what).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):  # the portal was stopped while it waited
            self.wfile.write(body)

    def log_message(self, *_):
        pass


class Copy:
    """A copy of the portal that really runs, with all its programs. It has no folder tests."""
    def __init__(self, place):
        self.project, self.running = place / PROJECT.name, None
        shutil.copytree(PROJECT, self.project, ignore=shutil.ignore_patterns("app-data", ".venv", "__pycache__", "tests", "test-results", "ai-results"))
        if (staff := PROJECT.parent / "Shared" / "company-staff.xlsx").exists():
            (place / "Shared").mkdir()
            shutil.copyfile(staff, place / "Shared" / staff.name)

    def start(self):
        began = time.monotonic()
        self.running = subprocess.Popen([sys.executable, "start.py"], cwd=self.project, stdout=subprocess.DEVNULL, start_new_session=True)
        while not (_answers(PORT) and _answers(STAFF_PORT)):
            if self.running.poll() is not None or time.monotonic() - began > 120:
                sys.exit("The copy of the portal could not start.")
            time.sleep(0.2)
        return time.monotonic() - began

    def stop(self):
        """All at once and without a warning, as when the laptop loses its power."""
        if self.running and self.running.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.running.pid)], capture_output=True)
            else:
                os.killpg(self.running.pid, signal.SIGKILL)
            self.running.wait()
            while any(map(_answers, (PORT, STAFF_PORT, PLACES["core_admin"]["port"]))):  # its programs end a moment later
                time.sleep(0.1)
        self.running = None

    def looks(self):
        """{number of the look: has the AI looked}"""
        with closing(sqlite3.connect(f"file:{(self.project / 'app-data' / 'client-website' / 'portal.sqlite').as_posix()}?mode=ro", uri=True, timeout=20)) as db:
            return dict(db.execute("SELECT id, state = 'looked' FROM looks"))


def _answers(port, host=HOST):
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def _browser():
    return httpx.Client(base_url=f"http://{HOST}:{PORT}", follow_redirects=True, timeout=60, trust_env=False)


def _code(browser):
    """The newest message on the practice phone."""
    return re.search(r"portal is (\d{6})\.", browser.get("/practice-phone").text)[1]


def _sign_in(client, password, register=False):
    browser = _browser()
    if register:
        browser.post("/register", data={"number": client, "born": BORN[client]})
        browser.post("/register/code", data={"code": _code(browser), "password": password})
    browser.post("/sign-in", data={"number": client, "password": password})
    browser.post("/sign-in/code", data={"code": _code(browser)})
    return browser


def _together(work):
    """{client: what work(client) gave}. All begin at the same moment."""
    begin, found = threading.Barrier(len(CLIENTS)), {}

    def one(client):
        begin.wait()
        found[client] = work(client)
    threads = [threading.Thread(target=one, args=(client,)) for client in CLIENTS]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if len(found) < len(CLIENTS):
        sys.exit("One of the clients got no page, so nothing was measured.")
    return found


def _timed(call):
    began = time.monotonic()
    page = call()
    return time.monotonic() - began, page


def _visits(browsers, accounts):
    """10 pages for each client. Gives the seconds, and the pages that were not there or not the client's own."""
    def work(client):
        found = []
        for name in PAGES:
            seconds, page = _timed(lambda address=f"/accounts/{accounts[client]}" if name == "one account" else name: browsers[client].get(address))
            found.append((seconds, name, page))
        return found
    found, names = _together(work), {client: _name(client) for client in CLIENTS}
    wrong = [f"{client} {name}" for client, visits in found.items() for _, name, page in visits if page.status_code != 200 or f'<span class="who">{names[client]}</span>' not in page.text
             or any(other in page.text for other in CLIENTS if other != client)]
    return sorted(seconds for visits in found.values() for seconds, _, _ in visits), wrong, {(client, name): _words(page) for client, visits in found.items() for _, name, page in visits}


def _name(client):
    return html.escape(json.loads((DATA / "practice-drawers" / f"{client}.json").read_text(encoding="utf-8"))["for"])


def _words(page):
    """Without the time of day, which goes on, and without the list of the own sign-ins, which has one more after each."""
    return re.sub(r"\b\d\d:\d\d\b", "", re.sub(r"<[^>]+>", " ", re.sub(r'(?s)<ul class="visits">.*?</ul>', "", page.text.split("<main")[1])))


def _count(seconds):
    return {"pages": len(seconds), "within": sum(one <= SECONDS for one in seconds), "middle": round(statistics.median(seconds), 2), "longest": round(max(seconds), 2)}


def _good(count, wrong):
    return count["pages"] == len(CLIENTS) * len(PAGES) and count["within"] >= SHARE * count["pages"] and not wrong


def _wait_for_looks(copy, longest=PATIENCE):
    """The seconds from one finished look to the next, and how many never came."""
    began, last, done, gaps = time.monotonic(), time.monotonic(), sum(copy.looks().values()), []
    while time.monotonic() - began < longest and (looks := copy.looks()) and not all(looks.values()):
        if (now := sum(looks.values())) > done:
            gaps += [(time.monotonic() - last) / (now - done)] * (now - done)
            last, done = time.monotonic(), now
        time.sleep(0.1)
    looks = copy.looks()
    if (now := sum(looks.values())) > done:
        gaps += [(time.monotonic() - last) / (now - done)] * (now - done)
    return gaps, sum(not looked for looked in looks.values())


def _other_addresses():
    """Of this computer, in its own network. Another computer would use one of these."""
    try:
        return sorted({one[4][0] for one in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {HOST} | _way_out())
    except OSError:
        return sorted(_way_out())


def _way_out():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as one:  # nothing is sent, it only asks which address would be used
        try:
            one.connect(("192.0.2.1", 9))
            return {one.getsockname()[0]} - {HOST}
        except OSError:
            return set()


def _internet():
    return _answers(443, "github.com")


def measure(copy, model, outside=""):
    """"outside" is the start of a command that runs as another computer in the same network. Only the cloud has one."""
    passwords, checks = {client: secrets.token_urlsafe(12) for client in CLIENTS}, {}
    first_start = copy.start()
    browsers = {client: _sign_in(client, passwords[client], register=True) for client in CLIENTS}
    accounts = {client: re.search(r'href="/accounts/([^"]+)"', browser.get("/accounts").text)[1] for client, browser in browsers.items()}

    seconds, wrong, before = _visits(browsers, accounts)
    quiet = _count(seconds)
    writes = _together(lambda client: _timed(lambda: browsers[client].post("/messages", data={"words": SAID[0].format(CLIENTS.index(client) + 1)})))
    messages = {"within": sum(took <= SECONDS and page.status_code == 200 for took, page in writes.values()), "middle": round(statistics.median(took for took, _ in writes.values()), 2), "longest": round(max(took for took, _ in writes.values()), 2)}
    busy_at_the_start = not all(copy.looks().values())
    seconds, wrong_too, _ = _visits(browsers, accounts)
    busy = _count(seconds)
    checks["PC46"] = {"passed": _good(quiet, wrong) and _good(busy, wrong_too) and messages["within"] == len(CLIENTS),
                      "what": f"{len(CLIENTS)} clients open {len(PAGES)} pages each at the same time: {quiet['within']} of {quiet['pages']} within {SECONDS} seconds, middle {quiet['middle']}, longest {quiet['longest']}. The same again right after all {len(CLIENTS)} "
                              f"sent a message together: {busy['within']} of {busy['pages']}, middle {busy['middle']}, longest {busy['longest']}. {len(wrong) + len(wrong_too)} pages missing or of somebody else"}
    looks = None
    if model:
        gaps, never = _wait_for_looks(copy)
        looks = {"texts": len(copy.looks()), "never": never, "middle": round(statistics.median(gaps), 1) if gaps else 0, "longest": round(max(gaps), 1) if gaps else 0, "busy_while_the_pages_opened": busy_at_the_start}

    # A sudden stop, while the AI has not looked at the newest messages
    _together(lambda client: browsers[client].post("/messages", data={"words": SAID[1].format(CLIENTS.index(client) + 1)}))
    copy.stop()
    waiting = sum(not looked for looked in copy.looks().values())
    second_start = copy.start()
    again = {client: _sign_in(client, passwords[client]) for client in CLIENTS}
    _, wrong, after = _visits(again, accounts)
    kept = all(SAID[number].format(CLIENTS.index(client) + 1) in html.unescape(after[client, "/messages"]) for client in CLIENTS for number in (0, 1))
    same = [where for where in before if where[1] != "/messages" and before[where] != after[where]]
    never = _wait_for_looks(copy)[1] if model else None
    restart = {"passed": not wrong and kept and not same and not never, "what": f"After a sudden stop and a new start all {len(CLIENTS)} sign in with their own password, all {2 * len(CLIENTS)} messages are there: {'yes' if kept else 'NO'}, and {len(same)} other pages differ. "
               + (f"The AI had not looked at {waiting} messages when the portal stopped. After the start {never} of them were left" if model else "No AI model ran")}
    checks["Restart"] = restart

    addresses = _other_addresses()
    ports = (PORT, STAFF_PORT, PLACES["core_admin"]["port"])
    open_ones = [f"{address}:{port}" for address in addresses for port in ports if _answers(port, address)]
    tried = []
    if outside:
        ask = "import socket, sys\nfor port in map(int, sys.argv[2:]):\n    try:\n        socket.create_connection((sys.argv[1], port), timeout=3)\n        print('open')\n    except ConnectionRefusedError:\n        print('refused')\n    except OSError:\n        print('no way')"
        tried = [line for address in addresses for line in subprocess.run([*outside.split(), sys.executable, "-c", ask, address, *map(str, ports)], capture_output=True, text=True).stdout.split("\n") if line]
    checks["PC51"] = {"passed": not wrong and bool(addresses) and not open_ones and set(tried) <= {"refused"}, "other_computer": bool(tried),
                      "what": f"The copy has no folder tests, and all pages of the {len(CLIENTS)} clients work. The other addresses of this computer ({len(addresses)}) give no answer" + (f". A second computer in the same network was refused {len(tried)} of {len(tried)} times" if tried and set(tried) == {"refused"} else "")}
    internet = _internet()
    if not internet and not model:
        checks["PC1"] = {"passed": not wrong and kept, "what": f"No way to the internet and no AI model: all pages of the {len(CLIENTS)} clients work, and every message is with a person"}
    return {"checks": checks, "messages": messages, "looks": looks, "starts": [round(first_start, 1), round(second_start, 1)], "internet": internet}


def main():
    wanted = argparse.ArgumentParser(description="22 clients at the same time.")
    which = wanted.add_mutually_exclusive_group()
    which.add_argument("--pretend", action="store_true")
    which.add_argument("--no-model", action="store_true")
    wanted.add_argument("--outside", default="", help="the start of a command that runs as another computer")
    chosen = wanted.parse_args()
    if any(map(_answers, (PORT, STAFF_PORT))):
        sys.exit("A portal is running on this computer. Close it first.")
    if chosen.pretend and not model_answers():
        threading.Thread(target=http.server.ThreadingHTTPServer((HOST, int(settings()["address"].rsplit(":", 1)[1])), Pretend).serve_forever, daemon=True).start()
    elif chosen.pretend or chosen.no_model and model_answers():
        sys.exit("The AI model runs on this computer. Close Ollama first, or start this without --pretend and --no-model.")
    if not chosen.no_model and not model_answers():
        sys.exit("The AI model does not answer, so nothing was measured.")
    model = "" if chosen.no_model else "A pretend model" if chosen.pretend else settings()["model"]
    code = code_of(DATA)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
        copy = Copy(Path(place))
        try:
            found = measure(copy, model, chosen.outside)
        finally:
            copy.stop()
    found = {"at": f"{datetime.now():%Y-%m-%d %H:%M}", "program": code, "model": model or "none", "computer": f"{platform.system()}, {os.cpu_count()} processors"} | found
    before = files.read(RESULT) or {}
    runs = before.get("runs", []) if before.get("program") == code else []
    files.write(RESULT, {"program": code, "runs": [run for run in runs if (run["model"], run["computer"]) != (found["model"], found["computer"])] + [found]})
    for name, one in found["checks"].items():
        print(f"{name}: {'passed' if one['passed'] else 'FAILED'}. {one['what']}.")
    print(f"Messages: {found['messages']}\nLooks of the AI: {found['looks']}\nSeconds to start: {found['starts']}")
    sys.exit(not all(one["passed"] for one in found["checks"].values()))


if __name__ == "__main__":
    main()
