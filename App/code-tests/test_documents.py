""""My complaint" and "My documents", with the practice partners for the CRM and for core admin."""
import unittest
import unittest.mock

from helpers import PortalTest, main_part
from app import files
from app.connections import NoAnswer
from app.practice_money import ask
from app.practice_portal import START, shows, words
from app.rules import looks_hidden, text

SENTENCES = {"Acknowledgement sent": "We have confirmed your complaint by email.", "Question sent, waiting for the client": "We sent you a question by email. Please reply to it.", "Client replied": "We have your message.",
             "Waiting for a decision": "We are looking into your complaint.", "Final letter sent": "We have sent you our final response by email."}


class MyComplaint(PortalTest):
    def page(self, client="FW1018"):
        self.portal.wait(minutes=1)
        return self.portal.signed_in(client).get("/complaint")

    def test_each_step_has_its_sentence_and_its_day(self):
        self.assertTrue(shows(self.page(), "nothing_there"))
        for step, sentence in SENTENCES.items():
            self.portal.crm.complaint("FW1018", "CMP-0007", step)
            said = words(self.page())
            self.assertIn(sentence, said)
            self.assertIn("4 January 2027", said)
            self.assertEqual([one for one in SENTENCES.values() if one in said], [sentence])  # only the newest

    def test_what_is_never_shown(self):
        """Nobody has checked who wrote a complaint that was only received, and "closed" also means that it was none."""
        self.portal.crm.complaint("FW1018", "CMP-0007", "Complaint received")
        self.assertTrue(shows(self.page(), "nothing_there"))
        self.assertNotIn("/complaint", self.portal.signed_in("FW1018").get("/messages").text)
        self.portal.crm.complaint("FW1018", "CMP-0007", "Final letter sent")
        self.portal.crm.complaint("FW1018", "CMP-0007", "Complaint closed")
        self.assertIn(SENTENCES["Final letter sent"], words(self.page()))
        self.assertIn('href="/complaint"', main_part(self.portal.signed_in("FW1018").get("/messages")))

    def test_the_file_maker_drops_any_other_word(self):
        """The CRM filters first. This is the second wall."""
        self.portal.changed["FW1018"] = {"complaints": [{"number": "CMP-0007", "day": "2027-01-04", "update": "Paid 500 pounds"}]}
        self.assertTrue(shows(self.page(), "nothing_there"))

    def test_only_the_own_complaint(self):
        self.portal.crm.complaint("FW1018", "CMP-0007", "Acknowledgement sent")
        self.assertTrue(shows(self.page("FW1001"), "nothing_there"))

    def test_a_drawer_from_before_and_a_crm_without_the_field(self):
        """Version 1 has no such field, and the real CRM sends it later."""
        browser = self.portal.signed_in("FW1018")
        for file in (self.portal.folder / "portal" / "drawers").iterdir():
            files.write(file, {name: value for name, value in files.read(file).items() if name != "complaints"})
        self.assertTrue(shows(browser.get("/complaint"), "nothing_there"))
        with unittest.mock.patch.object(type(self.portal.crm), "part", lambda crm, client, real=type(self.portal.crm).part: {name: value for name, value in real(crm, client).items() if name != "complaints"}):
            self.assertEqual(self.portal.arrive(), 22)
        self.assertEqual(self.portal.told(("headservice", "admin")), [])

    def test_the_sentences_are_no_hint(self):
        self.assertFalse(any(map(looks_hidden, SENTENCES.values())))


class MyDocuments(PortalTest):
    def paid(self, client="FW2001", account="AC2001-1", number="W022"):
        browser = self.portal.signed_in(client)
        ask(self.portal, browser, account, "500")
        self.portal.core.pay(number)
        return browser

    def test_a_confirmation_can_be_read(self):
        browser = self.paid()
        page = browser.get("/documents")
        self.assertIn("Payment confirmation", words(page))
        self.assertIn("4 January 2027", words(page))
        self.assertTrue(shows(page, "documents_notice"))
        file = browser.get("/documents/D-0001")
        self.assertEqual((file.status_code, file.headers["content-type"], file.content[:5]), (200, "application/pdf", b"%PDF-"))
        self.assertIn("attachment", file.headers["content-disposition"])

    def test_nobody_else_sees_or_opens_it(self):
        self.paid()
        other = self.portal.signed_in("FW1006")
        self.assertNotIn("D-0001", other.get("/documents").text)
        self.assertTrue(shows(other.get("/documents"), "documents_notice"))
        nowhere = other.get("/a-page-that-does-not-exist")
        for address in ("/documents/D-0001", "/documents/D-9999", "/documents/..%2f..%2frules"):
            self.assertEqual((other.get(address).status_code, other.get(address).content), (404, nowhere.content))

    def test_a_missing_file_says_nothing(self):
        """A person writes to the client in place of the message. The page is the same as for a client without any payment."""
        self.portal.core.by_person.add("FW2001")
        page, other = self.paid().get("/documents"), self.portal.signed_in("FW2002").get("/documents")
        self.assertEqual(main_part(page), main_part(other))

    def test_core_admin_does_not_answer(self):
        browser = self.paid()
        self.portal.core.answers = False
        for client in (browser, self.portal.signed_in("FW1006")):
            self.assertTrue(shows(client.get("/documents"), "documents_not_now"))
            self.assertTrue(shows(client.get("/documents/D-0001"), "documents_not_now"))

    def test_a_line_that_is_not_right_is_left_out(self):
        browser, good = self.paid(), self.portal.core.documents[0]
        for wrong in ({"kind": "Letter about a hold"}, {"account": "AC1006-1"}, {"document_id": "../D-1"}, {"made_on": "soon"}, {"client_id": "FW1006"}, {"kind": None}):
            self.portal.core.documents[:] = [good | wrong]
            self.assertNotIn("<table", browser.get("/documents").text, wrong)

    def test_a_file_that_is_no_pdf_does_not_go_out(self):
        browser = self.paid()
        for wrong in (b"<html>", b"%PDF-" + b"0" * (2 * 1024 * 1024)):
            self.portal.core.papers["D-0001"] = wrong
            self.assertTrue(shows(browser.get("/documents/D-0001"), "documents_not_now"))

    def test_the_key_is_another_one(self):
        documents = self.portal.app.state.documents
        self.assertNotEqual(documents.link.key, self.portal.app.state.asked.core.key)
        documents.link.key = self.portal.app.state.asked.core.key
        with self.assertRaises(NoAnswer):
            documents.of("FW2001")


class Sentences(unittest.TestCase):
    def test_the_words_that_the_owner_approved(self):
        from app.allowed import COMPLAINT_STEPS
        self.assertEqual({step: text(name, START) for step, name in COMPLAINT_STEPS.items()}, SENTENCES)


if __name__ == "__main__":
    unittest.main()
