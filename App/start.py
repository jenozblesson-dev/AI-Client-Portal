"""Starts the portal's three programs and the two practice partners together, and ends them together:

    python start.py          then open http://127.0.0.1:8008 (clients) and http://127.0.0.1:8009 (staff)
    python start.py --open   opens the page for clients in the browser as well"""
import os
import secrets
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

from app import updates
from app.client import HOST, PORT
from app.clock import Clock
from app.connections import DOCUMENTS_KEY, KEY, READER_KEY
from app.staff import PORT as STAFF_PORT

PROJECT = Path(__file__).resolve().parent
PROGRAMS = [["practice-partners/run.py"], ["-m", "app.filemaker"], ["-m", "app.client"], ["-m", "app.staff"]]
WITH_THE_KEY = {KEY: (PROGRAMS[0], PROGRAMS[2]),  # the two that talk to each other about money
                DOCUMENTS_KEY: (PROGRAMS[0], PROGRAMS[2]),  # the files that core admin made for clients
                READER_KEY: (PROGRAMS[0], PROGRAMS[2]),  # what the CRM read in a paper
                updates.KEY: (PROGRAMS[0], PROGRAMS[3])}  # the practice partner reads the updates of the staff website


def answers(port):
    try:
        return urllib.request.urlopen(f"http://{HOST}:{port}/static/base.css", timeout=2).status == 200
    except OSError:
        return False


def keys_for(joined, given):
    """New keys, only in the memory of these programs, and gone when they end. In a joined copy the other tools hold them already, so they come from outside."""
    keys = {name: secrets.token_urlsafe(32) for name in WITH_THE_KEY}
    if joined:
        missing = [name for name in WITH_THE_KEY if not given.get(name)]
        if missing:
            sys.exit(f"The start program of the joined copy must hand over: {', '.join(missing)}")
        keys = {name: given[name] for name in WITH_THE_KEY}
    return keys


def programs(joined):
    """No practice partner stands in for a real tool."""
    return PROGRAMS[1:] if joined else PROGRAMS


def environment(program, keys):
    """Each program gets only the keys that it needs."""
    return {name: value for name, value in os.environ.items() if name not in WITH_THE_KEY} | {name: key for name, key in keys.items() if program in WITH_THE_KEY[name]}


def main():
    joined = "--joined" in sys.argv
    keys = keys_for(joined, os.environ)
    if answers(PORT) or answers(STAFF_PORT):
        sys.exit("The portal is running already.")
    Clock(PROJECT / "app-data" / "clock.json").start(same_day=joined)
    subprocess.run([sys.executable, "-m", "app.staff", "--once"], cwd=PROJECT, env=environment([], keys), check=True)  # the door for changes comes first, before anybody uses a rule
    if not joined:
        subprocess.run([sys.executable, "practice-partners/run.py", "--once"], cwd=PROJECT, env=environment([], keys), check=True)  # so that the file maker finds files at once
    running = []
    try:
        for program in programs(joined):
            running.append(subprocess.Popen([sys.executable, *program], cwd=PROJECT, env=environment(program, keys)))
        while not (answers(PORT) and answers(STAFF_PORT)):
            if any(program.poll() is not None for program in running):
                sys.exit("One of the programs could not start.")
            time.sleep(0.3)
        print(f"The client portal is running, on this laptop only.\n  For clients: http://{HOST}:{PORT}\n  For staff:   http://{HOST}:{STAFF_PORT}\nClose this window to stop it.", flush=True)
        if "--open" in sys.argv:
            webbrowser.open(f"http://{HOST}:{PORT}")
        while all(program.poll() is None for program in running):
            time.sleep(1)
        sys.exit("One of the programs has ended, so the portal was stopped.")
    except KeyboardInterrupt:
        pass
    finally:
        for program in running:
            program.terminate()


if __name__ == "__main__":
    main()
