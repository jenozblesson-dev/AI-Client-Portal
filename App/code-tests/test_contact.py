"""New details, messages and papers."""
import unittest
import unittest.mock
from pathlib import Path

from helpers import PortalTest
from app import papers, saving
from app.practice import START, shows, words
from app.practice_contact import PHOTO, pdf, send_paper, write


def _refused():
    """The error as Windows gives it when another program has the file open."""
    problem = PermissionError(13, "The process cannot access the file")
    problem.winerror = 32
    return problem


class DetailPages(PortalTest):
    def test_a_new_phone_number(self):
        self.check("PC27")

    def test_each_change_has_two_notices(self):
        browser, contact = self.portal.signed_in("FW1003"), self.portal.arrived["FW1003"]["contact"]
        for field, new in (("email", "margaret@example.org"), ("address", "12 New Street, Leeds, LS1 4AB")):
            self.assertTrue(shows(browser.post(f"/details/{field}", data={"new": new}), "detail_change"))
        self.assertEqual([(one["address"], one["how"], one["what"]) for one in self.portal.signing.last_notices(4)],
                         [(None, "email", "address"), (contact["address"], "letter", "address"), (None, "text message", "email address"), (contact["email"], "email", "email address")])
        self.assertIn("Someone asked us in the client portal to change your email address. Nothing has changed yet.", words(self.portal.browser().get("/practice-phone")))

    def test_a_second_change_goes_to_the_team_leader_and_the_page_is_the_same(self):
        browser = self.portal.signed_in("FW1003")
        first = browser.post("/details/phone", data={"new": "07700 900177"})
        second = browser.post("/details/phone", data={"new": "07700 900178"})
        self.assertEqual(first.content, second.content)
        browser.post("/details/phone", data={"new": "07700 900178"})  # a second click
        self.portal.wait(minutes=1)
        self.assertEqual([(one["to"], one["new"]) for one in self.portal.crm.changes], [("service", "07700 900177"), ("teamleader", "07700 900178")])

    def test_the_same_change_counts_again_on_another_day_and_ends_after_two_working_days(self):
        self.portal.signed_in("FW1003").post("/details/phone", data={"new": "07700 900177"})
        self.portal.wait(days=1)
        self.portal.signed_in("FW1003").post("/details/phone", data={"new": "07700 900177"})
        self.portal.wait(days=1)
        self.assertEqual([one["to"] for one in self.portal.crm.changes], ["service", "teamleader"])
        self.portal.wait(days=1)
        self.assertTrue(shows(self.portal.signed_in("FW1003").get("/details"), "detail_change"))
        self.portal.wait(days=1)
        self.assertFalse(shows(self.portal.signed_in("FW1003").get("/details"), "detail_change"))

    def test_what_is_not_a_detail_is_refused(self):
        browser = self.portal.signed_in("FW1003")
        for field, new in (("phone", "call me"), ("phone", "0113"), ("email", "margaret"), ("email", "a@b"), ("address", "Leeds"), ("address", ""), ("phone", "1" * 300)):
            self.assertRegex(words(browser.post(f"/details/{field}", data={"new": new})), "Please check what you typed. It does not look like an? ", (field, new))
        self.assertTrue(shows(browser.post("/details/phone", data={"new": self.portal.arrived["FW1003"]["contact"]["phone"]}), "detail_same"))
        for field in ("bank", "password", "for"):
            self.assertEqual((browser.get(f"/details/{field}").status_code, browser.post(f"/details/{field}", data={"new": "12345678"}).status_code), (404, 404))
        self.portal.arrive()
        self.assertEqual(self.portal.crm.changes, [])

    def test_the_new_phone_number_gets_no_code_before_it_is_confirmed(self):
        old = self.portal.arrived["FW1003"]["contact"]["phone"]
        self.portal.signed_in("FW1003").post("/details/phone", data={"new": "07700 900177"})
        self.portal.arrive()
        self.portal.signed_in("FW1003")
        self.assertEqual({phone for phone, _, _ in self.portal.messages}, {old})


class MessagePages(PortalTest):
    def test_a_message_and_its_answer(self):
        self.check("PC28")

    def test_a_message_belongs_to_one_client(self):
        write(self.portal.signed_in("FW1006"), "A sentence of FW1006 only")
        self.portal.arrive()
        for client in ("FW1007", "FW1014", "FW1015"):
            self.assertNotIn("A sentence of", self.portal.signed_in(client).get("/messages").text)

    def test_empty_long_and_double_messages(self):
        browser = self.portal.signed_in("FW1006")
        self.assertTrue(shows(write(browser, "  \n "), "message_empty"))
        self.assertIn("at most 4,000 characters", words(write(browser, "x" * 4001)))
        write(browser, "x" * 4000)
        write(browser, "x" * 4000)
        self.portal.arrive()
        self.assertEqual(len(self.portal.crm.contacts), 1)

    def test_what_was_typed_is_kept_after_the_sign_out(self):
        browser = self.portal.signed_in("FW1006")
        browser.post("/messages/keep", data={"words": "Half a sentence & more"})
        browser.post("/details/phone/keep", data={"new": "0770"})
        self.portal.wait(minutes=11)
        self.assertEqual(browser.get("/messages").url.path, "/sign-in")
        browser = self.portal.signed_in("FW1006")
        self.assertIn(">Half a sentence &amp; more</textarea>", browser.get("/messages").text)
        self.assertIn('value="0770"', browser.get("/details/phone").text)
        self.assertEqual((self.portal.crm.contacts, self.portal.crm.changes), ([], []))

    def test_home_names_a_new_answer(self):
        browser = self.portal.signed_in("FW1006")
        self.assertNotIn("New message", browser.get("/").text)
        self.portal.crm.reply("FW1006", "It comes in April.")
        self.portal.arrive()
        self.assertIn("Message of 4 January 2027", browser.get("/").text)


class PaperPages(PortalTest):
    def test_six_papers(self):
        self.check("PC29")

    def test_what_is_in_the_file_counts_and_not_its_name(self):
        day = START.date()
        self.assertEqual([papers.ending(data, day) for data in (pdf(), pdf(pages=5), PHOTO, papers.PNG + b"x" * 90 + papers.PNG_END)], [".pdf", ".pdf", ".jpg", ".png"])
        with unittest.mock.patch.object(papers, "LOOK", Path(__file__).with_name("a_look_without_end.py")), unittest.mock.patch.object(papers, "rule", lambda name, day: {"paper_look_seconds": 0.3}.get(name, 20)):
            self.assertIsNone(papers.ending(pdf(), day))
        for bad in (b"", b"%PDF-", b"%PDF-1.7 nothing", pdf()[:200], PHOTO[:-2], papers.PNG, b"GIF89a", b"<script>"):
            self.assertIsNone(papers.ending(bad, day), bad[:20])

    def test_no_file_and_a_strange_name(self):
        browser = self.portal.signed_in("FW1006")
        self.assertTrue(shows(browser.post("/messages/paper"), "paper_unreadable"))
        send_paper(browser, "../../FW1007/<b>.pdf", pdf())
        folder = self.portal.folder / "practice-crm" / "incoming"
        self.assertRegex(" ".join(sorted(file.name for file in folder.iterdir())), r"^[0-9a-f]{32}\.pdf [0-9a-f]{32}\.pdf\.json$")
        self.portal.arrive()
        self.assertEqual([(paper["client"], paper["name"]) for paper in self.portal.crm.papers], [("FW1006", "_b_.pdf")])

    def test_a_client_cannot_make_a_wishes_form_by_its_name(self):
        """Only our own code sets the type."""
        send_paper(self.portal.signed_in("FW1006"), "Wishes form.pdf", pdf())
        self.portal.arrive()
        paper, = self.portal.crm.papers
        self.assertEqual((paper["name"], paper["type"]), ("Wishes form.pdf", "Not sorted"))
        self.assertEqual((self.portal.crm.read_by_ai, self.portal.crm.tasks), ([paper["file"]], []))

    def test_windows_refuses_to_delete_for_a_moment_and_for_long(self):
        """The CRM takes everything in once, also when the file cannot be deleted at first."""
        self.portal.signed_in("FW1003").post("/details/phone", data={"new": "07700 900177"})
        real, tries = Path.unlink, []

        def refuses(file, *more, **others):
            tries.append(file)
            if len(tries) < stops:
                raise _refused()
            return real(file, *more, **others)
        stops = 1_000_000
        with unittest.mock.patch.object(saving, "LONGEST", 0.1), unittest.mock.patch.object(Path, "unlink", refuses), self.assertRaises(PermissionError):
            self.portal.crm.read_inbox()
        self.assertEqual(self.portal.crm.changes, [])
        stops = len(tries) + 4
        with unittest.mock.patch.object(Path, "unlink", refuses):
            self.portal.crm.read_inbox()
            self.portal.crm.read_inbox()
        self.assertEqual(len(self.portal.crm.changes), 1)


if __name__ == "__main__":
    unittest.main()
