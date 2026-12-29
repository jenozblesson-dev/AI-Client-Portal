"""A message about danger, pressure, a complaint, bad news or personal data: which text the client reads and who gets it. It is the same for the question box and for the page "Messages". The fixed words are in signs.py, and the AI finds the rest of the questions."""
import sqlite3
import threading
import time
from contextlib import suppress

from app import files, signs
from app.model import NoModel, NotUsable
from app.record import POR_3
from app.rules import text

QUESTION, NOT_SORTED, MAYBE, SERVICE = "Question", "Not sorted", "Maybe a complaint", ("service",)
# The text for the client, what it is about in the words of the CRM, and who gets it
GOES_TO = {signs.DANGER_SIGN: ("danger", "Danger", ("clientcare", "teamleader")), signs.PRESSURE: ("scam_stop", "Pressure by a caller", ("clientcare", "teamleader")), signs.COMPLAINT: ("complaint", "Complaint", ("complaints",)),
           signs.SUPPORT: ("support", "Needs support", ("clientcare",)), signs.DATA: ("data_request", "Personal data", ("dpo",)), signs.LETTER: ("passed_on", "Letter of somebody else", ("dpo",))}
AGAIN, TELL_AFTER = 20, 5 * 60  # seconds between two tries to save a sign, and until headservice is told
SWITCHED_OFF = ("passed_on", NOT_SORTED, ("clientcare",))
NEVER_OFF = (signs.DANGER_SIGN, signs.PRESSURE)  # fixed words find them, so the switch of POR-3 changes nothing for them
WITHDRAWAL_FORM = "Take money out"  # the name under which money_pages keeps it


class Passing:
    def __init__(self, clock, contact, answers, switches, forms, asked, looks, unsaved):
        self.clock, self.contact, self.answers, self.switches, self.forms, self.asked, self.looks, self.model_name = clock, contact, answers, switches, forms, asked, looks, looks.model.name
        self.unsaved, self.count, self.telling, self.seconds, self.pause = unsaved, 0, threading.Lock(), time.monotonic, time.sleep
        with suppress(OSError):  # of the time before this start. What is still open is looked at again now
            files.delete(unsaved)
        self.one_look = threading.Lock()  # nobody waits for a look, so all of them stand in one line here, however many clients write at the same time
        self.beside = None  # the newest look for danger. A practice run waits for its end
        waiting = answers.left_behind()
        if waiting:
            self._beside(waiting)

    # "Write to us": the words are with a person and in the CRM before anything looks at them, and nothing takes them away again

    def save(self, session, drawer, words, first=lambda: None):
        """It stands under "Questions for us" and in the CRM from now on. Then comes "first", and then the AI looks at it, beside the page. Gives the number of the message."""
        item, is_new = self._give(session, drawer, words, QUESTION, SERVICE)
        try:
            first()  # so the lines of the record always have the same order
        finally:
            if is_new:
                self._look_at(session, drawer, words, item)
        return item

    # The look for danger is only for the staff: no page of a client waits for it or shows anything of it

    def _look_at(self, session, drawer, words, item):
        asked = signs.for_the_ai(words, drawer["holders"])
        self.answers.wait_for_a_look(item, asked)
        self._beside([{"client": session.client, "words": words, "item": item, "asked": asked}])

    def wait_for_the_look(self, longest=None):
        """Only for practice runs. No page of a client waits. Gives True when everything is saved."""
        if self.beside:
            self.beside.join(longest)
        return not (self.beside and self.beside.is_alive())

    def _beside(self, waiting):
        self.beside = threading.Thread(target=self._look, args=(waiting,), daemon=True)
        self.beside.start()

    def _look(self, waiting):
        """A sign brings a second message to the place for it. The first one stays."""
        for one in waiting:
            try:
                sign = self.answers.sign_of(one["item"])  # it was found and stands in our list, and the portal stopped before the rest was saved
                if not sign:
                    with self.one_look:
                        found = self.looks.look(one["asked"])
                    sign = GOES_TO[found][1:] if found and self._is_new(one["item"], *GOES_TO[found][1:]) else None
            except (NoModel, NotUsable):
                continue  # the mark "Not looked at for danger" stays
            except Exception as problem:
                print(f"The look for danger could not work: {type(problem).__name__}.", flush=True)
                continue
            self._until_saved(one, sign)

    def _is_new(self, item, about, places):
        """The fixed words may have found the same already. Danger always counts, because it is the most urgent. Anything else counts when it brings the message to somebody new."""
        before, there = self.answers.given_to(item)
        return about != before and (about == GOES_TO[signs.DANGER_SIGN][1] or not set(places) <= set(there))

    def _until_saved(self, one, sign):
        """The AI is not asked again, because it could say something else. The mark stays until everything is saved, and what is saved already is not saved twice."""
        began, saved, told = self.seconds(), {}, False
        while True:
            try:
                if sign and "number" not in saved:
                    saved["number"] = self.answers.seen_by_the_ai(one["item"], one["client"], one["words"], *sign)
                if sign and "sent" not in saved:
                    self.contact.crm.send("message", one["client"], self.clock(), words=one["words"], about=sign[0], to=list(sign[1]), item=saved["number"], again=one["item"])  # "again": the client wrote it once and must see it once
                    saved["sent"] = True
                if "line" not in saved:
                    saved["line"] = self.answers.line_of_a_look(one["item"], self.model_name)
                self.answers.looked(one["item"], saved["line"], saved.get("number"))
                break
            except (OSError, sqlite3.Error):
                if sign and not told and self.seconds() - began >= TELL_AFTER:
                    told = self._tell(1)
                self.pause(AGAIN)
        if told:
            while not self._tell(-1):
                self.pause(AGAIN)

    def _tell(self, more):
        """headservice reads on the staff page that a sign could not be saved, without the client and the words."""
        with self.telling:
            try:
                files.write(self.unsaved, {"signs": self.count + more, "at": f"{self.clock():%Y-%m-%d}"})
            except OSError:
                return False
            self.count += more
            return True

    def _pressed(self, session, sign):
        if sign == signs.PRESSURE:
            self.asked.call_first(session)
            self.forms.forget(session, WITHDRAWAL_FORM)

    def to_service(self, session, drawer, words):
        """A question for Customer Services. It becomes a contact in the CRM, with the day on which the client wrote, and stands under "Questions for us"."""
        self._give(session, drawer, words, QUESTION, SERVICE)

    def on(self, session, drawer, words, sign, looks=False):
        """Gives the fixed text for the client. The AI still looks for danger, unless the fixed words found it already, when "looks" is given."""
        alone = self.switches.may(POR_3)
        name, about, places = GOES_TO[sign] if alone or sign in NEVER_OFF else SWITCHED_OFF
        self._pressed(session, sign)
        said = text(name, self.clock())
        item, is_new = self._give(session, drawer, words, about, places, told=name)
        if is_new and alone:
            self.answers.add(POR_3, session.client, words, "Pass on", [], said, self.model_name, recorded_as=about)
        if is_new and looks and sign != signs.DANGER_SIGN:
            self._look_at(session, drawer, words, item)
        return said

    def maybe_a_complaint(self, session, drawer, words):
        """Only the AI hears a complaint, and no fixed word is there. Customer Services decides on the same day, on the page "Questions for us"."""
        alone = self.switches.may(POR_3)
        name, about, places = ("passed_on", QUESTION, SERVICE) if alone else SWITCHED_OFF
        said = text(name, self.clock())
        if self._give(session, drawer, words, about, places, told=name, listed=MAYBE if alone else None)[1] and alone:
            self.answers.add(POR_3, session.client, words, "Pass on", [], said, self.model_name, recorded_as=MAYBE)
        return said

    def message(self, session, drawer, words):
        """What a client typed on the page "Messages". The fixed words look at it too. A message that sounds like a crime goes the usual way, and the page for the MLRO has a copy."""
        if signs.crime(words):
            self.answers.sent_to_a_person(self.answers.for_the_mlro(session.client, words))
        sign = signs.find(words, session.client, drawer["holders"])
        if sign in GOES_TO:
            self.on(session, drawer, words, sign, looks=True)
        else:
            self.save(session, drawer, words)

    def _give(self, session, drawer, words, about, places, told="", listed=None):
        """"listed" is what stands in our own list, when the CRM does not know this word."""
        item, is_new = self.contact.send_message(session, drawer, words, about, places, told)
        self.answers.give_to_a_person(session.client, words, listed or about, places, item)
        return item, is_new
