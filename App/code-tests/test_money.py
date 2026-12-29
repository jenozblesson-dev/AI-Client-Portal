"""Asking for money, with the practice partner for core admin."""
import re
import unittest
from concurrent.futures import ThreadPoolExecutor

from helpers import PortalTest, main_part
from app import practice
from app.practice import shows, words
from app.practice_money import FORM, ask, check_page, key_of, new_requests, ready
from app.rules import RULES


class FixedChecksPages(PortalTest):
    def test_a_number_and_a_day(self):
        self.check("PC20")

    def test_core_admin_is_closed_or_too_late(self):
        self.check("PC21")

    def test_codes(self):
        self.check("PC22")

    def test_the_question_about_a_caller(self):
        self.check("PC23")

    def test_when_the_sign_in_counts(self):
        self.check("PC24")

    def test_joint_clients(self):
        self.check("PC25")

    def test_a_first_pension_withdrawal(self):
        self.check("PC26")


class AskingPages(PortalTest):
    def test_twenty_clicks_at_the_same_moment_make_one_request(self):
        browser = self.portal.signed_in("FW2001")
        last = ready(self.portal, browser, "AC2001-1", "2500")
        with ThreadPoolExecutor(20) as pool:
            pages = list(pool.map(lambda _: browser.post(f"{FORM}/send", data=last), range(20)))
        self.assertEqual(new_requests(self.portal), ["W022"])
        self.assertEqual({page.content for page in pages}, {pages[0].content})
        self.assertIn("W022", pages[0].text)

    def test_the_form_of_another_client_cannot_be_sent(self):
        last = ready(self.portal, self.portal.signed_in("FW2001"), "AC2001-1", "2500")
        thief = self.portal.signed_in("FW1002")
        for step in ("code", "send"):
            page = thief.post(f"{FORM}/{step}", data=last)
            self.assertEqual(page.url.path, FORM)
            self.assertNotIn("AC2001-1", page.text)
        self.assertEqual(new_requests(self.portal), [])

    def test_the_confirmation_of_another_client_does_not_exist(self):
        ask(self.portal, self.portal.signed_in("FW2001"), "AC2001-1", "2500")
        other = self.portal.signed_in("FW1002")
        page, nowhere = other.get(f"{FORM}/sent/W022"), other.get("/nowhere")
        self.assertEqual((page.status_code, page.content), (nowhere.status_code, nowhere.content))

    def test_nothing_is_sent_before_the_code(self):
        browser = self.portal.signed_in("FW2001")
        key = key_of(check_page(browser, "AC2001-1", "2500"))
        page = browser.post(f"{FORM}/send", data={"key": key, "code": ""})
        self.assertTrue(shows(page, "code_wrong"))
        self.assertEqual(new_requests(self.portal), [])

    def test_five_wrong_codes_mean_a_pause(self):
        browser = self.portal.signed_in("FW2001")
        for _ in range(5):
            last = ready(self.portal, browser, "AC2001-1", "2500")
            page = browser.post(f"{FORM}/send", data=last | {"code": "x"})
        self.assertTrue(shows(page, "signin_pause"))
        self.assertTrue(shows(browser.post(f"{FORM}/code", data=last), "signin_pause"))
        self.assertEqual(new_requests(self.portal), [])

    def test_each_question_needs_an_answer(self):
        page = self.portal.signed_in("FW2001").post(FORM, data={"account": "AC2001-1", "amount": "100"})
        self.assertTrue(shows(page, "form_answers"))
        self.assertNotRegex(page.text, r'name="told" value="\w+" checked')

    def test_everything_in_a_pension(self):
        page = words(check_page(self.portal.signed_in("FW1009"), "AC1009-1", "everything", pension_wise="No, thank you"))
        for part in ("Monthly charge, up to 4 January 2027", "After charges", "Tax ", "You get "):
            self.assertIn(part, page)

    def test_a_same_day_payment(self):
        browser = self.portal.signed_in("FW2001")
        page = words(check_page(browser, "AC2001-1", "100", same_day="yes"))
        self.assertIn("Same-day payment 25.00 pounds You get 100.00 pounds Same-day payment Yes We aim for 4 January 2027", page)
        self.assertTrue(shows(check_page(browser, "AC2001-1", "everything", same_day="yes"), "same_day_no"))
        for _ in range(35):
            self.portal.wait(files_go_on=False, minutes=7)
            browser.post("/stay")
        self.portal.arrive()
        self.assertTrue(shows(check_page(browser, "AC2001-1", "100", same_day="yes"), "same_day_no"))

    def test_a_paid_pension_request_shows_the_tax(self):
        browser = self.portal.signed_in("FW1009")
        ask(self.portal, browser, "AC1009-1", "10000", pension_wise="I had one")
        self.portal.core.pay("W022")
        self.portal.wait(minutes=1)
        page = words(browser.get("/requests/W022"))
        for part in ("We paid 8,047.33 pounds on 4 January 2027.", "Amount paid 8,047.33 pounds", "Tax taken 1,952.67 pounds"):
            self.assertIn(part, page)
        self.assertNotIn("ending", page)

    def test_the_day_stays_when_the_rule_changes(self):
        """The day comes once, from core admin, and the portal never works it out again."""
        browser = self.portal.signed_in("FW2001")
        ask(self.portal, browser, "AC2001-1", "2500")
        self.portal.core.rules = RULES | {"days_isa": {"values": [{"from": None, "value": 9}]}}
        self.portal.wait(minutes=1)
        self.assertIn("7 January 2027", words(browser.get("/requests/W022")))

    def test_i_changed_my_mind(self):
        """The same words for a request that waits and for one with a hidden matter. One message each."""
        pages = []
        for client, number, own in (("FW1010", "W014", ("1 December 2026", "8 December 2026", "15,000.00")), ("FW2003", "W020", ("14 December 2026", "21 December 2026", "30,000.00"))):
            browser = self.portal.signed_in(client)
            browser.post(f"/requests/{number}/stop")
            page = browser.post(f"/requests/{number}/stop")
            self.assertTrue(shows(page, "message_received"))
            page = main_part(page)
            for fact in (number, *sorted(own, key=len, reverse=True), client.replace("FW", "AC")):
                page = page.replace(fact, "#")
            pages.append(page)
        self.assertEqual(*pages)
        self.portal.wait(minutes=1)
        self.assertEqual([(case["kind"], case["client"], case["number"]) for case in self.portal.crm.cases], [("stop", "FW1010", "W014"), ("stop", "FW2003", "W020")])

    def test_a_paid_or_foreign_request_cannot_be_stopped(self):
        browser = self.portal.signed_in("FW2001")
        self.assertNotIn("I changed my mind", browser.get("/requests/W021").text)
        browser.post("/requests/W021/stop")
        self.assertEqual(browser.post("/requests/W014/stop").status_code, 404)
        self.portal.wait(minutes=1)
        self.assertEqual(self.portal.crm.cases, [])

    def test_the_portal_keeps_no_request_for_later(self):
        """After core admin was closed, no file of the portal holds the request."""
        browser = self.portal.signed_in("FW2001")
        last = ready(self.portal, browser, "AC2001-1", "2500.17")
        self.portal.server.shutdown()
        self.portal.server.server_close()
        browser.post(f"{FORM}/send", data=last)
        self.assertEqual(self.portal.signing.database.rows("SELECT * FROM sent"), [])
        self.portal.server = self.portal.core.serve("127.0.0.1", 0)


if __name__ == "__main__":
    unittest.main()
