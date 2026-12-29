""""Everything at a glance": four pages, with the functions merged on them."""
import re
import unittest

from helpers import PortalTest, main_part
from app.allowed import DRAWER, Cleaner
from app.client_pages import yearly_cost
from app.practice import START, shows, words
from app.practice_money import ask
from app.practice_staff import Staff
from app.rules import rule, text


def menu(page):
    return re.findall(r"<a href=\"([^\"]+)\"[^>]*>([^<]+)", re.search(r"<nav.*?</nav>", page.text, re.S)[0])


class FourPages(PortalTest):
    def test_the_menu_has_four_names(self):
        browser = self.portal.signed_in("FW1002")
        for address in ("/", "/accounts", "/messages", "/details", "/take-money-out", "/ask", "/options", "/requests"):
            self.assertEqual(menu(browser.get(address)), [("/", "Home"), ("/accounts", "My money"), ("/messages", "Messages"), ("/details", "My details")], address)

    def test_every_page_belongs_to_one_of_the_four(self):
        browser = self.portal.signed_in("FW1001")
        for address, name in {"/": "Home", "/take-money-out": "My money", "/ask": "Messages", "/documents": "Messages", "/messages/papers": "Messages", "/wishes": "My details", "/options": "My money", "/complaint": "Messages"}.items():
            self.assertIn(f"aria-current=page>{name}<", browser.get(address).text, address)

    def test_a_new_message_is_counted_until_it_is_opened(self):
        self.portal.changed["FW1002"] = {"messages": [{"day": "2027-01-04", "from": "us", "words": "Thank you for your letter."}]}
        self.portal.arrive()
        browser = self.portal.signed_in("FW1002")
        home = browser.get("/")
        self.assertIn("Messages<b", home.text)
        self.assertIn("1 new", words(home))
        self.assertIn("Message of 4 January 2027", words(home))
        browser.get("/messages")
        home = browser.get("/")
        self.assertNotIn("Messages<b", home.text)
        self.assertNotIn("Message of 4 January 2027", words(home))

    def test_customer_services_does_not_open_the_message_for_the_client(self):
        self.portal.changed["FW1002"] = {"messages": [{"day": "2027-01-04", "from": "us", "words": "Thank you for your letter."}]}
        self.portal.arrive()
        Staff(self.portal).signed_in("service").get("/clients/FW1002/sees/messages")
        self.assertIn("Messages<b", self.portal.signed_in("FW1002").get("/").text)


class NoBankAccount(PortalTest):
    """A client without a known bank account asked for money."""
    PLACES = ("/", "/requests/W022", "/take-money-out/sent/W022")

    def setUp(self):
        super().setUp()
        self.portal.core.clients["FW2001"]["bank"] = None
        self.portal.arrive()
        self.browser = self.portal.signed_in("FW2001")

    def asked(self, stage="Waiting for the client"):
        self.assertIn("W022", ask(self.portal, self.browser, "AC2001-1", "100").text)
        self.portal.core.stage("W022", stage)
        self.portal.arrive()

    def everywhere(self, there):
        for address in self.PLACES:
            self.assertEqual(shows(self.browser.get(address), "bank_needed"), there, address)
        self.assertEqual("Give us your bank details" in self.browser.get("/").text, there)

    def test_the_client_sees_what_is_needed_and_what_to_do(self):
        self.asked()
        self.everywhere(True)
        self.assertIn(rule("client_phone", START), text("bank_needed", START))
        self.assertFalse(shows(self.browser.get("/"), "todo_nothing"))

    def test_the_client_sees_it_at_once_after_sending(self):
        ask(self.portal, self.browser, "AC2001-1", "100")
        self.everywhere(True)

    def test_it_goes_as_soon_as_the_client_told_us(self):
        """During the call back and the days of waiting there is still no confirmed bank account."""
        self.asked()
        self.portal.core.told_us.add("FW2001")
        self.portal.arrive()
        self.everywhere(False)

    def test_a_request_that_ended_needs_nothing(self):
        self.asked("Ended")
        self.everywhere(False)

    def test_a_stop_changes_nothing(self):
        self.asked()
        before = self.browser.get("/requests/W022").text
        self.portal.core.stop("FW2001")
        self.portal.arrive()
        self.everywhere(True)
        self.assertEqual(self.browser.get("/requests/W022").text, before)

    def test_nothing_to_do_without_a_request(self):
        self.assertNotIn("Give us your bank details", self.browser.get("/").text)

    def test_customer_services_sees_the_same(self):
        self.asked()
        self.assertTrue(shows(Staff(self.portal).signed_in("service").get("/clients/FW2001/sees/requests/W022"), "bank_needed"))


class NeededField(unittest.TestCase):
    """The field "needed" of a request."""
    def cleaned(self, last=None, **more):
        cleaner = Cleaner()
        one = {"number": "W022", "account": "AC2001-1", "asked": "100.00", "asked_on": "2027-01-04", "same_day": False, "step": "Received", "aim": "2027-01-07", "paid_on": None, "paid": None,
               "tax": None, "late": False} | more
        return cleaner.clean(one, DRAWER["requests"].shape, last)["needed"], cleaner

    def test_an_older_core_admin_sends_none(self):
        needed, cleaner = self.cleaned()
        self.assertEqual((needed, cleaner.for_service, cleaner.for_mlro), ([], [], []))

    def test_the_two_agreed_words(self):
        self.assertEqual(self.cleaned(needed=["bank account", "amount"])[0], ["bank account", "amount"])

    def test_every_other_word_is_dropped(self):
        for wrong in (["source of wealth"], "bank account", None, [1]):
            self.assertEqual(self.cleaned(needed=wrong)[0], [], wrong)


class HomePage(PortalTest):
    def test_the_value_and_the_value_before(self):
        page = self.portal.signed_in("FW1009").get("/")
        for fact in ("Personal Pension", "310,620.00 pounds", "On 31 December 2026 it was 310,000.00 pounds."):
            self.assertIn(fact, words(page))
        self.assertTrue(shows(page, "value_risk"))

    def test_the_open_request_with_its_steps(self):
        browser = self.portal.signed_in("FW1009")
        ask(self.portal, browser, "AC1009-1", "10000", pension_wise="I had one")
        page = main_part(browser.get("/"))
        self.assertIn('href="/requests/W022"', page)
        self.assertIn("We aim to pay it by 18 January 2027.", page)
        steps = re.search(r'<ol class="way">.*?</ol>', page, re.S)[0]
        self.assertEqual(steps.count("<li"), 4)
        self.assertRegex(steps, r'aria-current="step">\s*Received')
        self.assertIn("ending 3352", steps)

    def test_a_late_request_keeps_its_own_sentence(self):
        self.assertIn(text("request_late", START, aim="8 December 2026"), words(self.portal.signed_in("FW1010").get("/")))

    def test_the_share_in_companies_and_the_cost(self):
        page = words(self.portal.signed_in("FW1009").get("/"))
        self.assertIn("Company shares, about 30%", page)
        self.assertIn("About 99 pounds a month", page)
        self.assertIn("1,187 pounds a year", page)

    def test_the_yearly_cost_counts_each_part(self):
        one = {"product": "Personal Pension", "invested": "310620.00", "cash": "0.00", "total": "310620.00"}
        self.assertEqual(f"{yearly_cost(one, START):.2f}", "1187.17")
        self.assertEqual(f"{yearly_cost(one | {'total': '600000.00'}, START):.2f}", "2050.00")
        self.assertEqual(f"{yearly_cost(one | {'product': 'Investment Account', 'total': '50000.00'}, START):.2f}", "200.00")

    def test_things_to_do(self):
        browser = self.portal.signed_in("FW1001")
        self.assertIn('href="/wishes"', main_part(browser.get("/")))
        browser.post("/wishes", data={"name1": "Rowan Ashdown", "related1": "Daughter", "share1": "100"})
        self.assertNotIn('href="/wishes"', main_part(browser.get("/")))
        self.portal.changed["FW1002"] = {"papers_needed": [{"kind": "Proof of address", "since": "2027-01-04"}]}
        self.portal.arrive()
        self.assertIn("Send us: Proof of address", words(self.portal.signed_in("FW1002").get("/")))

    def test_an_empty_home_page_says_so_once(self):
        browser = self.portal.signed_in("FW1002")
        self.portal.core.clients["FW1002"]["accounts"] = []
        self.portal.arrive()
        page = browser.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("a month", words(page))


class MyMoney(PortalTest):
    def test_accounts_requests_and_taking_money_out_on_one_page(self):
        page = self.portal.signed_in("FW2001").get("/accounts")
        self.assertIn('action="/take-money-out"', page.text)
        for fact in ("AC2001-1", "What happened, and what comes", "Same-day payment -25.00 pounds"):
            self.assertIn(fact, words(page))
        self.assertTrue(shows(page, "older_records"))

    def test_the_requests_address_leads_to_the_same_page(self):
        browser = self.portal.signed_in("FW1010")
        self.assertIn('href="/requests/W014"', browser.get("/accounts").text)
        self.assertIn('href="/requests/W014"', browser.get("/requests").text)

    def test_too_young_for_the_pension(self):
        self.portal.changed["FW1001"] = {"pension": self.portal.arrived["FW1001"]["pension"] | {"old_enough": False}}
        self.portal.arrive()
        page = self.portal.signed_in("FW1001").get("/accounts")
        self.assertTrue(shows(page, "pension_too_young"))
        self.assertNotIn('action="/take-money-out"', page.text)


class MessagesAndDetails(PortalTest):
    def test_messages_hold_papers_and_documents(self):
        page = self.portal.signed_in("FW1001").get("/messages")
        for link in ("/documents", "/summary", "/ask?ready=person"):
            self.assertIn(f'href="{link}"', page.text)
        self.assertIn("Papers I sent", words(page))

    def test_details_hold_the_wishes_form(self):
        self.assertIn('href="/wishes"', main_part(self.portal.signed_in("FW1001").get("/details")))
        self.assertNotIn('href="/wishes"', main_part(self.portal.signed_in("FW1002").get("/details")))


if __name__ == "__main__":
    unittest.main()
