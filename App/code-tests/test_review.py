"""The pages "Papers I sent" and "My wishes"."""
import re
import unittest

from helpers import PortalTest, main_part
from app.practice_contact import pdf, send_paper
from app.practice_more import PEOPLE
from app.practice_portal import shows, words

WISHES = PEOPLE | {"share1": "60", "share2": "40"}


class PapersThatWereSent(PortalTest):
    def test_both_papers_stand_there(self):
        browser = self.portal.signed_in("FW1006")
        self.assertTrue(shows(browser.get("/messages/papers"), "nothing_there"))
        for name in ("council tax.pdf", "passport.pdf"):
            send_paper(browser, name, pdf())
            self.portal.wait(minutes=1)
        page = browser.get("/messages/papers")
        self.assertEqual(re.findall(r"4 January 2027 (.+?\.pdf) Received", words(page)), ["passport.pdf", "council tax.pdf"])  # the newest first
        self.assertIn('href="/messages/papers"', main_part(browser.get("/messages")))

    def test_only_the_own_papers(self):
        send_paper(self.portal.signed_in("FW1006"), "passport.pdf", pdf())
        self.assertNotIn("passport", self.portal.signed_in("FW1001").get("/messages/papers").text)


class WishesThatWereSent(PortalTest):
    def test_the_last_form_stands_there(self):
        browser = self.portal.signed_in("FW1001")
        self.assertTrue(shows(browser.get("/wishes/mine"), "nothing_there"))
        browser.post("/wishes", data=WISHES)
        said = words(browser.get("/wishes/mine"))
        for part in ("4 January 2027", "Rowan Ashdown", "Daughter", "60%", "Ellis Ashdown", "Son", "40%", "Send a new one"):
            self.assertIn(part, said)
        browser.post("/wishes", data={"name1": "Ellis Ashdown", "related1": "Son", "share1": "100"})
        self.assertNotIn("Rowan", browser.get("/wishes/mine").text)

    def test_back_to_the_first_form_on_the_same_day_is_sent_again(self):
        """What the page shows as sent last must also be what the CRM got last. Two clicks still send one."""
        browser = self.portal.signed_in("FW1001")
        for form in (WISHES, WISHES, {"name1": "Ellis Ashdown", "related1": "Son", "share1": "100"}, WISHES):
            browser.post("/wishes", data=form)
        self.portal.wait(minutes=1)
        self.assertEqual(len(self.portal.crm.papers), 3)
        self.assertIn("Rowan Ashdown", browser.get("/wishes/mine").text)

    def test_nobody_else_reads_it(self):
        self.portal.signed_in("FW1001").post("/wishes", data=WISHES)
        self.assertNotIn("Rowan", self.portal.signed_in("FW1003").get("/wishes/mine").text)
        self.assertEqual(self.portal.signed_in("FW1002").get("/wishes/mine").status_code, 404)  # no pension

    def test_what_a_client_writes_is_no_code(self):
        browser = self.portal.signed_in("FW1001")
        browser.post("/wishes", data={"name1": "<b>Robin</b>", "related1": "Friend", "share1": "100"})
        self.assertIn("&lt;b&gt;Robin", browser.get("/wishes/mine").text)


if __name__ == "__main__":
    unittest.main()
