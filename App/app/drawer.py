"""The one way to a client's data. The function open_drawer has one input, the session of the person who signed in. No other part of the
website knows where the drawers are."""
from datetime import datetime, timedelta

from app import files
from app.rules import rule


class NotNow(Exception):
    """There is no file, it is too old, or it is not the file of this client."""


def opener(folder, clock):
    """Made once, when the website starts."""
    def open_drawer(session):
        now = clock()
        name = (files.read(folder / "names.json") or {}).get(session.client)
        drawer = files.read(folder / "drawers" / name) if name else None
        if not drawer or drawer["client"] != session.client:
            raise NotNow
        age = now - datetime.fromisoformat(drawer["made_at"])
        if not timedelta(minutes=-1) <= age <= timedelta(minutes=rule("drawer_old_minutes", now)):
            raise NotNow
        return drawer
    return open_drawer
