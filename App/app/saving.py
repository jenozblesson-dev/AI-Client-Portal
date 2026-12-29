"""The one piece of code through which every save, every delete and every reading of a small file goes, in the portal, in the practice partners and in the test programs.

Windows refuses a file for a moment while another program has it open, also one that looks for viruses. So this tries again for some seconds. When all tries are used, it notes the
time, the program and the kind of file. Only this code can say that a file was refused: any other error is a real fault and is raised at once."""
import sys
import time
from collections import deque
from datetime import datetime
from pathlib import Path

REFUSED = (5, 32, 33)  # the errors of Windows: no access, open in another program, locked
LONGEST, WAIT = 10, 0.02  # seconds for one file, and between two tries
notes, listeners = deque(maxlen=200), []  # a listener is told which file was refused, at the moment when the last try failed


def was_refused(problem):
    return getattr(problem, "winerror", None) in REFUSED


def again(file, action):
    end = time.monotonic() + LONGEST
    while True:
        try:
            return action()
        except OSError as problem:
            if not was_refused(problem):
                raise
            if time.monotonic() >= end:
                notes.append({"at": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "program": Path(sys.argv[0]).name, "kind": Path(file).suffix})
                for told in list(listeners):
                    told(Path(file))
                raise
        time.sleep(WAIT)
