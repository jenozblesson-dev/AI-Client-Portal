"""Asks the AI model on this laptop, through Ollama. It has no tools and cannot fetch anything. The names of the models are in settings.json, and nowhere else.

One question is worked on at a time, and two can wait. Each has its own time, which also runs while it waits."""
import http.client
import json
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

SETTINGS = Path(__file__).resolve().parent.parent / "settings.json"
CAN_WAIT = 2
LONGEST = 500  # words, roughly, in one answer of the model


class NoModel(Exception):
    """The model does not run, did not answer in time, or too many people are waiting."""


class NotUsable(Exception):
    """The model answered, and the answer is not in the form that was asked for."""


def settings():
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def ollama(path, body, seconds):
    """One call to this laptop. It never goes to the internet."""
    request = urllib.request.Request(settings()["address"] + path, headers={"Content-Type": "application/json"}, data=json.dumps(body).encode())
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=max(0.1, seconds)) as answer:
            return json.load(answer)
    except (OSError, ValueError, http.client.HTTPException) as problem:
        raise NoModel from problem


def choice(options):
    return {"type": "string", "enum": list(options)}


def form(**fields):
    return {"type": "object", "properties": fields, "required": list(fields)}


class Turn:
    """The time of one question, from the moment when it was asked."""
    def __init__(self, model, seconds):
        self.model, self.end, self.busy = model, model.seconds() + seconds, False

    def left(self):
        left = self.end - self.model.seconds()
        if left <= 0:
            raise NoModel
        return left

    def ask(self, words, fields):
        """The filled in form, as a dict."""
        body = {"model": settings()["model"], "messages": [{"role": "user", "content": words}], "stream": False, "think": False, "keep_alive": "30m", "format": fields,
                "options": {"temperature": 0, "seed": 1, "num_ctx": 4096, "num_predict": LONGEST}}
        reply = self.model.send("/api/chat", body, self.left())
        self.left()
        try:
            found = json.loads(reply["message"]["content"])
            if all(name in found for name in fields["required"]):
                return found
        except (ValueError, KeyError, TypeError):
            pass
        raise NotUsable

    def meaning(self, lines):
        """A list of numbers for each line. Lines with a similar meaning have similar numbers."""
        try:
            return self.model.send("/api/embed", {"model": settings()["search_model"], "input": lines, "keep_alive": "30m"}, self.left())["embeddings"]
        except (KeyError, TypeError) as problem:
            raise NotUsable from problem


class Model:
    def __init__(self, send=ollama, seconds=time.monotonic, name=None):
        self.send, self.seconds, self.name = send, seconds, name or settings()["model"]
        self.line, self.moved = [], threading.Condition()  # the questions, the one that is worked on first

    def join(self, seconds):
        """A place in the line, or NoModel when two are waiting already."""
        turn = Turn(self, seconds)
        with self.moved:
            if len(self.line) > CAN_WAIT:
                raise NoModel
            self.line.append(turn)
        return turn

    def place(self, turn):
        """1 is the question that is worked on."""
        with self.moved:
            return self.line.index(turn) + 1 if turn in self.line else 0

    @contextmanager
    def working(self, turn):
        """Waits until it is the first one, and leaves the line at the end."""
        try:
            with self.moved:
                if not self.moved.wait_for(lambda: self.line[0] is turn, timeout=turn.left()):
                    raise NoModel
            yield turn
        finally:
            with self.moved:
                self.line.remove(turn)
                self.moved.notify_all()
