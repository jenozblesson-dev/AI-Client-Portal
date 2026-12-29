"""The staff pages, switches, second checks and the record, with made-up answers."""
import json
import os
import subprocess
import sys
import unittest
import unittest.mock
from datetime import timedelta

from helpers import PROJECT, PortalTest
from app import running, updates
from app.connections import DOCUMENTS_KEY, KEY, READER_KEY, CoreAdmin
from app.facts import FACTS, approved_until, usable
from app.practice import RIGHT_PASSWORD, START, shows, words
from app.practice_money import check_page, new_requests
from app.practice_portal import HOST
from app.practice_staff import Staff
from app.record import POR_1, fingerprint


class StaffChecks(PortalTest):
    def test_who_sees_what(self):
        self.check("PC36")

    def test_what_the_client_sees(self):
        self.check("PC37")

    def test_switches(self):
        self.check("PC38")

    def test_second_checks(self):
        self.check("PC39")

    def test_the_record(self):
        self.check("PC40")


class HelpingPages(PortalTest):
    def setUp(self):
        super().setUp()
        self.staff = Staff(self.portal)
        self.service = self.staff.signed_in("service")

    def step(self, name, client="FW1001", **more):
        return self.service.post(f"/clients/{client}/step", data={"step": name} | more)

    def test_unlock(self):
        self.portal.register("FW1001")
        for _ in range(5):
            self.portal.wrong_try("FW1001")
        self.assertIn("Locked Yes, until 09:15", words(self.service.get("/clients/FW1001")))
        self.assertIn("Nothing has changed.", words(self.step("unlock")))
        self.assertIn("Locked Yes", words(self.service.get("/clients/FW1001")))
        page = words(self.step("unlock", called="yes"))
        self.assertIn("Locked No", page)
        self.assertIn("service Unlock, after a call back", page)
        self.assertEqual(self.portal.signed_in("FW1001").get("/").url.path, "/")

    def test_start_again(self):
        browser = self.portal.signed_in("FW1001")
        self.assertIn("Registered No", words(self.step("start-again", called="yes")))
        self.assertEqual(browser.get("/").url.path, "/sign-in")
        self.portal.wrong_try("FW1001", password=RIGHT_PASSWORD, code=self.portal.last_code())
        self.assertEqual(self.portal.signed_in("FW1001", browser=self.portal.browser()).get("/").url.path, "/sign-in")  # the old password is gone
        self.portal.register("FW1001")
        self.assertEqual(self.portal.signed_in("FW1001").get("/").url.path, "/")

    def test_close_and_open(self):
        """A closed access looks like a wrong password, and a new registration gets no code."""
        browser, other = self.portal.signed_in("FW1001"), self.portal.signed_in("FW1002")
        self.assertIn("Closed on 4 January 2027, 09:00 by service", words(self.step("close", why="The client asked for it")))
        self.assertEqual(browser.get("/").url.path, "/sign-in")
        self.assertEqual(other.get("/").url.path, "/")
        self.portal.messages.clear()
        page = self.portal.browser().post("/sign-in", data={"number": "FW1001", "password": RIGHT_PASSWORD})
        self.assertTrue(shows(page, "register_sent"))
        page = self.portal.browser().post("/register", data={"number": "FW1001", "born": self.portal.in_door("FW1001")["date_of_birth"]})
        self.assertTrue(shows(page, "register_sent"))
        self.assertEqual(list(self.portal.messages), [])
        self.assertEqual(self.step("start-again", called="yes").status_code, 404)
        self.assertIn("Nothing has changed.", words(self.step("open")))
        self.assertIn("Registered No", words(self.step("open", called="yes")))
        self.assertTrue(shows(self.portal.browser().post("/sign-in", data={"number": "FW1001", "password": RIGHT_PASSWORD}), "register_sent"))
        self.assertEqual(list(self.portal.messages), [])  # the old password is gone, so no code goes out
        self.portal.register("FW1001")
        self.assertEqual(self.portal.signed_in("FW1001").get("/").url.path, "/")

    def test_closing_needs_a_reason(self):
        for why in ({}, {"why": "Something else"}, {"called": "yes"}):
            self.assertIn("Choose one of the three reasons.", words(self.step("close", **why)))
        self.assertIn("Access Open", words(self.service.get("/clients/FW1001")))
        page = words(self.step("close", why="The client has died"))
        self.assertIn("The client has died", page)
        self.assertIn("This access is not opened again.", page)
        self.assertEqual(self.step("open", called="yes").status_code, 404)
        self.assertIn("Access Closed", words(self.service.get("/clients/FW1001")))

    def test_only_service_can_help(self):
        for name in ("clientcare", "teamleader", "headservice", "dpo", "complaints", "newjoiner"):
            page = self.staff.signed_in(name).post("/clients/FW1001/step", data={"step": "close", "why": "The client asked for it"})
            self.assertEqual(page.status_code, 404, name)
        self.assertEqual(self.step("sign in as this client", called="yes").status_code, 404)
        for client in ("FW9999", "fw1001", "x"):
            self.assertEqual(self.service.get(f"/clients/{client}").status_code, 404)

    def test_call_first(self):
        self.portal.in_door("FW1003").update(phone="07700 900199", phone_changed_on="2026-12-28")
        self.portal.arrive()
        self.portal.browser().post("/register", data={"number": "FW1003", "born": self.portal.in_door("FW1003")["date_of_birth"]})
        self.assertIn("Call first Yes", words(self.service.get("/clients/FW1003")))

    def test_a_reply_closes_its_question(self):
        """PQ25. The reply names the message. A reply that the last gate holds back closes nothing, and the number is in no drawer."""
        answers = self.portal.app.state.answers
        for client, said in (("FW1001", "This is a disgrace."), ("FW1002", "This is unacceptable."), ("FW1001", "I am in hospital.")):
            self.portal.signed_in(client).post("/messages", data={"words": said})
            self.portal.wait(minutes=1)
        items = {one["words"]: one["item"] for one in self.portal.crm.contacts}
        self.portal.crm.reply("FW1001", "Your file is on hold.", "complaints", items["This is a disgrace."])
        self.portal.crm.reply("FW1002", "A question of another client.", "complaints", items["I am in hospital."])
        self.portal.wait(minutes=1)
        self.staff.app.state.each_minute()
        self.assertEqual(len(answers.for_people()), 3)
        self.portal.crm.reply("FW1001", "I am sorry. I look into it.", "complaints", items["This is a disgrace."])
        self.portal.wait(minutes=1)
        self.assertNotIn("This is a disgrace.", words(self.service.get("/questions")))
        self.assertEqual([one["words"] for one in answers.for_people()], ["I am in hospital.", "This is unacceptable."])
        self.assertIn("Complaint Answered, 4 January 2027, 09:05", words(self.service.get("/clients/FW1001")))
        self.assertFalse([item for item in items.values() if any(item.encode() in data for data in self.portal.drawer_files().values())])

    def test_questions_for_us(self):
        answers = self.staff.app.state.answers
        answers.give_to_a_person("FW1006", "I am not happy <b>with you</b>", "Complaint", ["complaints"], "one")
        answers.give_to_a_person("FW1007", "What does this line mean?", "Question", ["service"], "two")
        page = self.service.get("/questions")
        self.assertIn("I am not happy <b>with you</b>", words(page))
        self.assertEqual(page.text.count("Finished</button>"), 1)
        manager = self.staff.signed_in("complaints")
        self.assertNotIn("What does this line mean?", manager.get("/questions").text)
        self.assertEqual(manager.post("/questions/2/done").status_code, 404)
        manager.post("/questions/1/done")
        self.assertNotIn("I am not happy", self.service.get("/questions").text)
        self.assertIn("complaints, 4 January 2027", words(self.service.get("/clients/FW1006")))

    def test_texts_and_facts(self):
        page = words(self.staff.signed_in("headcompliance").get("/texts"))
        self.assertEqual((page.count("Not used"), page.count("Compared with the documents for the test copy. Nobody at Fernhaven Wealth has approved it.")), (0, sum(bool(one["checked"]) for one in FACTS)))
        fact = {"id": "CF99", "text": "You can write to us.", "document_owner": "headservice", "approved": [{"who": "headservice", "day": "2026-06-01"}, {"who": "headcompliance", "day": "2026-01-05"}]}
        today = START.date()
        self.assertEqual(f"{approved_until(fact, today)}", "2027-01-05")
        self.assertEqual([len(usable(today + timedelta(days), [fact])) for days in (0, 1, 2)], [1, 1, 0])
        self.assertIsNone(approved_until({"document_owner": "headservice", "approved": fact["approved"][:1]}, today))


class SwitchPages(PortalTest):
    def test_an_order_with_a_wrong_code_or_half_a_line_does_nothing(self):
        staff = Staff(self.portal)
        staff.centre.order_off(POR_1)
        orders = staff.centre.orders
        right = orders.read_text(encoding="utf-8")
        for wrong in (right.replace("A mistake", "Not tested"), right.rstrip("\n"), "nonsense\n", "[]\n", json.dumps({"number": "O-0001"}) + "\n"):
            orders.write_text(wrong, encoding="utf-8")
            self.assertTrue(staff.app.state.switches.may(POR_1), wrong[:40])
        orders.write_text(right, encoding="utf-8")
        self.assertFalse(staff.app.state.switches.may(POR_1))

    def test_an_old_order_counts_once(self):
        staff = Staff(self.portal)
        staff.centre.order_off(POR_1)
        self.assertFalse(staff.app.state.switches.may(POR_1))
        staff.signed_in("headservice").post("/ai/switch", data={"job": POR_1, "on": "yes", "reason": "Tested again"})
        self.assertTrue(staff.app.state.switches.may(POR_1))

    def test_the_record_is_written_again_after_a_stop(self):
        """A line that was saved, but not written because the laptop went off."""
        staff = Staff(self.portal)
        staff.answer(2)
        file = staff.centre.record
        file.write_bytes(file.read_bytes().split(b"\n")[0] + b"\n")
        staff.answer()
        self.assertEqual((len(staff.centre.lines()), staff.centre.refused()), (3, []))

    GONE = "DELETE FROM lines WHERE line > (SELECT MAX(line) FROM lines) - {}"
    WARNING = "Somebody changed the record for the control centre outside the tool."

    def record_after(self, *work, lines_in_the_file=None, restart=False):
        """Four lines, and then somebody works on the record outside the tool. The warning must be there at once, after a new line, and after one more."""
        if not hasattr(self, "staff"):
            self.staff = Staff(self.portal)
            self.head = self.staff.signed_in("headservice")
        staff = self.staff
        staff.app.state.record.empty()
        staff.answer(4)
        record, file = staff.app.state.record, staff.centre.record
        self.assertIsNone(record.first_changed())
        with record.database.change() as db:
            for one in work:
                db.execute(one)
        if lines_in_the_file is not None:
            file.write_text("".join(f"{line}\n" for line in file.read_text(encoding="utf-8").splitlines()[:lines_in_the_file]), encoding="utf-8", newline="\n")
        seen = []
        for _ in range(3):
            if restart:
                record.__init__(self.portal.folder)  # it opens the same files again
            seen.append(record.first_changed())
            self.assertEqual(self.WARNING in self.head.get("/ai").text, seen[-1] is not None)
            staff.answer()
        return seen, staff

    def test_lines_at_the_end_are_gone_and_the_tool_goes_on(self):
        for case, count, work in (("one", 1, ()), ("three", 3, ()), ("one, and where the record ended", 1, ("DELETE FROM ended",)), ("one, and the whole table that remembers the end", 1, ("DROP TABLE ended",)), ("everything", 4, ("DELETE FROM ended",))):
            for file in (None, 4 - count):  # only in the database, or in the file too
                for restart in (False, True):
                    if not restart and "DROP" in "".join(work):
                        continue  # the running tool stops with an error, and nothing is written
                    with self.subTest(case, file=file, restart=restart):
                        seen, _ = self.record_after(self.GONE.format(count), *work, lines_in_the_file=file, restart=restart)
                        self.assertEqual(seen[0], 5 - count)
                        self.assertNotIn(None, seen)  # without the note of the end the number moves on, and the warning stays
                        if not work:
                            self.assertEqual(seen, seen[:1] * 3)

    def test_the_control_centre_sees_the_gap_too(self):
        _, staff = self.record_after(self.GONE.format(2), lines_in_the_file=2)
        self.assertEqual([line["line"] for line in staff.centre.lines()], [1, 2, 5, 6, 7])
        self.assertIn((3, "a gap, or a code that does not fit"), staff.centre.refused())

    def test_lines_that_are_gone_only_in_the_file_come_back(self):
        for restart in (False, True):
            seen, staff = self.record_after(lines_in_the_file=1, restart=restart)
            self.assertEqual((seen, len(staff.centre.lines()), staff.centre.refused()), ([None] * 3, 7, []))

    def test_a_line_that_was_changed_is_found(self):
        for work in ("UPDATE lines SET words = replace(words, 'Answered', 'Answerd') WHERE line = 2", "UPDATE lines SET words = 'nothing' WHERE line = 2", "DELETE FROM lines WHERE line = 2"):
            self.assertEqual(self.record_after(work)[0], [2] * 3, work)

    def test_the_partner_finds_what_should_not_be_there(self):
        """The reader of the record is no use if it lets everything through."""
        staff = Staff(self.portal)
        staff.answer(3)
        good = staff.centre.lines()
        for change in ({"did": "Answered FW1001"}, {"did": "When do I get my money?"}, {"did": "Answered: Hidden matter"}, {"item": "x"}, {"extra": "1"}, {"line": 7}, {"format": 1}):
            line = good[1] | change
            line["code"] = fingerprint(line)
            staff.centre.record.write_text("".join(json.dumps(one) + "\n" for one in (good[0], line, good[2])), encoding="utf-8")
            self.assertIn(2, [place for place, _ in staff.centre.refused()], change)
        staff.centre.record.write_text("".join(json.dumps(one) + "\n" for one in (good[0], good[2])), encoding="utf-8")
        self.assertTrue(staff.centre.refused())


class RunningPrograms(PortalTest):
    def test_the_file_maker_has_stopped(self):
        def state(**more):
            return dict(running.state(self.portal.folder, self.portal.now(), portal=lambda: True, model=lambda: False, **more))
        self.assertTrue(state()["File maker"].startswith("It runs. Last round: 09:00 on 4 January 2027"))
        self.assertTrue(state()["Last files of the other tools"].startswith("09:00"))
        self.assertIn("does not answer", state()["AI model"])
        self.portal.wait(files_go_on=False, minutes=10)
        self.assertTrue(state()["File maker"].startswith("It runs"))
        self.portal.wait(files_go_on=False, minutes=1)
        self.assertTrue(state()["File maker"].startswith("It does not run"))


class TheKeyPages(PortalTest):
    """The key of the portal: never in a file, and nothing arrives without the right one."""
    def test_missing_and_different_keys(self):
        core, port = self.portal.core, self.portal.server.server_port
        own = core.key
        for given, held in (("", own), ("another key", own), ("a key for one practice run", None), ("", None)):
            core.key = held
            self.portal.app.state.asked.core = CoreAdmin(HOST, port, key=given)
            page = check_page(self.portal.signed_in("FW2001"), "AC2001-1", "2500")
            self.assertTrue(shows(page, "request_not_taken"), (given, held))
            self.assertNotIn("core admin", page.text.lower())
        self.assertEqual(new_requests(self.portal), [])
        staff = Staff(self.portal)
        for name in ("headservice", "admin"):
            self.assertIn("The portal and core admin were not started together.", words(staff.signed_in(name).get("/")))
        self.assertNotIn("core admin", words(staff.signed_in("service").get("/")))

    def test_a_program_forgets_the_variable_after_reading_it(self):
        for file, reads in (("app/client.py", "take_key()"), ("practice-partners/run.py", "os.environ.pop(")):
            self.assertIn(reads, (PROJECT / file).read_text(encoding="utf-8"), file)
        done = subprocess.run([sys.executable, "-c", "import os; from app.connections import take_key; print(take_key() == 'k', take_key() == '', len([n for n in os.environ if 'FERNHAVEN' in n]))"],
                              cwd=PROJECT, env=os.environ | {KEY: "k"}, capture_output=True, text=True)
        self.assertEqual(done.stdout.split(), ["True", "True", "0"], done.stderr)

    def test_only_two_programs_get_it(self):
        import start
        keys = {name: f"key {place}" for place, name in enumerate((KEY, DOCUMENTS_KEY, READER_KEY, updates.KEY))}
        got = [sorted(set(start.environment(program, keys)) & set(keys)) for program in start.PROGRAMS]
        self.assertEqual(got, [sorted(keys), [], sorted((KEY, DOCUMENTS_KEY, READER_KEY)), [updates.KEY]])  # the partners, the file maker, the clients, the staff
        with unittest.mock.patch.dict(os.environ, {KEY: "an old one", updates.KEY: "an old one"}):
            self.assertFalse(set(start.environment(start.PROGRAMS[1], keys)) & set(keys))
        self.assertEqual([file.name for file in sorted((PROJECT / "app").glob("*.py")) if "FERNHAVEN_PORTAL_KEY" in file.read_text(encoding="utf-8")], ["connections.py", "updates.py"])

    def test_it_is_in_no_file_after_a_full_run(self):
        check_page(self.portal.signed_in("FW2001"), "AC2001-1", "2500")
        Staff(self.portal).answer(2)
        for file in self.portal.folder.rglob("*"):
            if file.is_file():
                self.assertNotIn(b"a key for one practice run", file.read_bytes(), file.name)


if __name__ == "__main__":
    unittest.main()
