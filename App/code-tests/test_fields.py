"""The fields between the tools, as core admin and the CRM confirmed them."""
import unittest

from helpers import PortalTest
from app import files
from app.practice import START, shows, words
from app.practice_money import ask, check_page, key_of


class FieldPages(PortalTest):
    def test_no_tax_and_no_amount_for_the_client(self):
        browser = self.portal.signed_in("FW1009")
        ask(self.portal, browser, "AC1009-1", "10000", pension_wise="I had one")
        self.portal.core.pay("W022")
        self.portal.wait(minutes=1)
        page = check_page(browser, "AC1009-1", "500", pension_wise="I had one")
        self.assertTrue(shows(page, "tax_later"))
        self.assertFalse(shows(page, "tax_estimate"))
        self.assertNotRegex(words(page), "You get|None|null")
        self.assertTrue(key_of(page))

    def test_no_bank_account(self):
        self.portal.core.clients["FW2001"]["bank"] = None
        self.portal.arrive()
        browser = self.portal.signed_in("FW2001")
        for page in (browser.get("/take-money-out"), browser.get("/details"), check_page(browser, "AC2001-1", "100")):
            self.assertTrue(shows(page, "bank_none"))
        self.assertIn("W022", ask(self.portal, browser, "AC2001-1", "100").text)

    def test_an_account_that_waits(self):
        accounts = self.portal.core.clients["FW2001"]["accounts"]
        accounts.append(accounts[0] | {"account": "AC2001-2", "opened": None, "option": None, "units": "0.0000", "invested": "0.00", "cash": "0.00", "total": "0.00", "values": []})
        self.portal.arrive()
        browser = self.portal.signed_in("FW2001")
        self.assertTrue(shows(browser.get("/accounts"), "account_waiting"))
        self.assertTrue(shows(browser.get("/accounts/AC2001-2"), "account_waiting"))
        self.assertNotIn("AC2001-2", browser.get("/take-money-out").text)
        self.assertTrue(shows(check_page(browser, "AC2001-2", "1"), "form_account"))

    def test_a_closed_account_goes_and_its_movements_stay(self):
        core = self.portal.core.clients["FW2001"]
        browser = self.portal.signed_in("FW2001")
        self.assertNotIn("Closed accounts", browser.get("/accounts").text)
        amounts = {move["amount"] for move in core["movements"]}
        core["accounts"] = [core["accounts"][0] | {"account": "AC2001-2"}]
        self.portal.arrive()
        page = words(browser.get("/accounts"))
        self.assertIn("Closed accounts", page)
        self.assertEqual(self.portal.told(("headservice", "admin")), [])
        self.assertEqual(page.count("AC2001-1"), len(core["movements"]), amounts)
        self.assertEqual(browser.get("/accounts/AC2001-1").status_code, 404)

    def test_a_movement_of_another_client_is_refused(self):
        for part, changed in (("movements", {"day": "2026-12-01", "kind": "Payment in", "amount": "1.00", "request": None}), ("accounts", None)):
            with self.subTest(part):
                items = self.portal.core.clients["FW1006"][part]
                items.append((changed or items[0]) | {"account": "AC1007-1"})
                self.portal.arrive()
                self.assertNotIn("AC1007-1", self.portal.signed_in("FW1006").get("/accounts").text)
                self.assertIn("did not belong to this client", self.portal.told(("headservice", "admin"))[-1]["words"])
                items.pop()

    def test_open_requests_and_charges_count(self):
        browser = self.portal.signed_in("FW2001")
        ask(self.portal, browser, "AC2001-1", "20000")
        page = check_page(browser, "AC2001-1", "12000")
        self.assertTrue(shows(page, "amount_too_high"))
        self.assertTrue(key_of(check_page(browser, "AC2001-1", "10000")))

    def test_one_line_for_the_monthly_charge(self):
        """HID: the same number of lines after a stop of the charges."""
        lines = [words(check_page(self.portal.signed_in(client), account, "everything", pension_wise="I had one")).count("Monthly charge, up to 4 January 2027") for client, account in (("FW1009", "AC1009-1"), ("FW2001", "AC2001-1"))]
        self.assertEqual(lines, [1, 1])

    def test_a_changed_form_has_a_new_number(self):
        browser = self.portal.signed_in("FW2001")
        self.assertNotEqual(*(key_of(check_page(browser, "AC2001-1", amount)) for amount in ("100", "200")))

    def test_who_gets_a_drawer(self):
        """Only who may register. Nothing is said about the files of all others, and a drawer that is there stays."""
        portal, names = self.portal, self.portal.folder / "portal" / "names.json"
        inbox = portal.folder / "inbox"
        for tool in ("crm", "core-admin"):
            files.write(inbox / tool / "FW3001.json", files.read(inbox / tool / "FW2001.json") | {"client": "FW3001"})
        door = files.read(inbox / "door.json")
        files.write(inbox / "door.json", door + [door[0] | {"client": "FW3001", "may_register": False}, door[0] | {"client": "FW3002", "may_register": True}])
        portal.maker.run()
        self.assertNotIn("FW3001", files.read(names))
        self.assertEqual(portal.told(("headservice", "admin")), [])
        self.assertEqual([line["may_register"] for line in files.read(portal.folder / "portal" / "door.json")[-2:]], [False, False])
        portal.in_door("FW2001")["may_register"] = False
        portal.arrive()
        self.assertIn("FW2001", files.read(names))
        self.assertEqual(self.portal.signing.find_in_door("FW2001")["may_register"], False)


if __name__ == "__main__":
    unittest.main()
