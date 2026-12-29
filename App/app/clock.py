"""The one clock of the portal's programs. The first time it starts on Monday 4 January 2027 at 09:00. After that it goes on
from the time of the newest drawer, so that nothing that was saved lies in the future. Only the test copy can move it, and only forward, or
start again.

In a copy that is joined with the other tools it follows their rule: always 4 January 2027, with the real time of day."""
import time
from datetime import datetime, timedelta

from app import files

START = datetime(2027, 1, 4, 9)


class CannotMove(Exception):
    pass


class Clock:
    def __init__(self, file, seconds=time.time):
        self.file, self.seconds = file, seconds

    def start(self, same_day=False):
        """When the portal starts. same_day: the rule of the other tools."""
        if same_day:
            files.write(self.file, {"same_day": f"{START:%Y-%m-%d}"})
            return
        drawers = map(files.read, (self.file.parent / "portal" / "drawers").glob("*.json"))
        self._set(max((datetime.fromisoformat(drawer["made_at"]) for drawer in drawers if drawer), default=START))

    def start_again(self):
        if not self._same_day():
            self._set(START)

    def _same_day(self):
        return (files.read(self.file) or {}).get("same_day")

    def _set(self, at):
        files.write(self.file, {"shows": at.isoformat(), "set_at": self.seconds()})

    def now(self):
        found = files.read(self.file)
        if not found:
            return START
        if "same_day" in found:
            return datetime.combine(datetime.fromisoformat(found["same_day"]).date(), datetime.fromtimestamp(self.seconds()).time())
        return datetime.fromisoformat(found["shows"]) + timedelta(seconds=max(0, self.seconds() - found["set_at"]))

    def move_to(self, at):
        if self._same_day():
            raise CannotMove("All tools of this copy share one clock, so it cannot be moved here.")
        if at <= self.now():
            raise CannotMove("The clock can only be moved forward.")
        self._set(at)
