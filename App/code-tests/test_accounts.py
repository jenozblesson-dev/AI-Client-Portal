"""The own accounts, and the file maker that brings them."""
import json
import unittest

from helpers import PortalTest, main_part
from app import files
from app.filemaker import FOR_MLRO, FOR_SERVICE
from app.practice import START, shows, words
from app.rules import text


class AllClientsPages(PortalTest):
    def test_the_22_files_add_up(self):
        self.check("PC2")

    def test_old_files_show_no_value_to_anybody(self):
        self.check("PC12")


class OwnAccountPages(PortalTest):
    def page(self, client, address):
        return self.portal.signed_in(client).get(address)

    def test_value_units_and_price(self):
        page = words(self.page("FW1001", "/accounts/AC1001-1"))
        for fact in ("53,333.3333", "1.2024 pounds, price of 4 January 2027", "64,128.00 pounds"):
            self.assertIn(fact, page)

    def test_the_price_of_the_next_day(self):
        self.portal.core.new_price("Steady", "1.2023", "2027-01-05")
        self.portal.wait(days=1)
        page = words(self.page("FW1001", "/accounts"))
        self.assertIn("5 January 2027 64,122.67 pounds", page)
        self.assertNotIn("64,128.00", page)

    def test_payments_charges_and_older_records(self):
        page = self.page("FW2001", "/accounts/AC2001-1")
        for fact in ("-800.00 pounds", "-6,000.00 pounds", "Same-day payment -25.00 pounds"):
            self.assertIn(fact, words(page))
        self.assertTrue(shows(page, "older_records"))

    def test_cash_has_its_own_line(self):
        page = words(self.page("FW1018", "/accounts/AC1018-1"))
        for fact in ("Invested 119,520.00 pounds", "Cash 3,100.00 pounds", "Total 122,620.00 pounds"):
            self.assertIn(fact, page)
        self.assertNotIn("Cash", words(self.page("FW2001", "/accounts/AC2001-1")))

    def test_a_late_request_has_the_same_words_with_and_without_a_hidden_matter(self):
        pages = []
        for client, number, name, own in (("FW1010", "W014", "Lucien Vautrin", ("1 December 2026", "8 December 2026", "15,000.00")), ("FW2003", "W020", "Morag Kinloch", ("14 December 2026", "21 December 2026", "30,000.00"))):
            page = main_part(self.page(client, f"/requests/{number}"))
            self.assertIn(text("request_late", START, aim=own[1]), page)
            for fact in (number, *sorted(own, key=len, reverse=True), client.replace("FW", "AC")):
                page = page.replace(fact, "#")
            pages.append(page)
        self.assertEqual(*pages)

    def test_names_with_marks_are_shown_as_plain_letters(self):
        self.portal.crm.clients["FW1002"]["for"] = "<script>alert(1)</script>"
        self.portal.arrive()
        page = self.page("FW1002", "/")
        self.assertNotIn("<script>alert", page.text)
        self.assertIn("<script>alert(1)</script>", words(page))


class FileMakerRounds(PortalTest):
    def drawers(self):
        return {drawer["client"]: drawer for drawer in map(files.read, (self.portal.folder / "portal" / "drawers").iterdir())}

    def test_each_round_writes_all_files_with_one_time(self):
        before = self.drawers()
        self.portal.wait(minutes=1)
        after = self.drawers()
        self.assertEqual({drawer["made_at"] for drawer in before.values()}, {"2027-01-04T09:00"})
        self.assertEqual({drawer["made_at"] for drawer in after.values()}, {"2027-01-04T09:01"})
        self.assertEqual({client: drawer | {"made_at": ""} for client, drawer in before.items()}, {client: drawer | {"made_at": ""} for client, drawer in after.items()})

    def test_the_practice_files_pass_without_a_change(self):
        self.assertEqual(self.drawers(), self.portal.arrived)
        self.assertEqual((self.portal.told(FOR_SERVICE), self.portal.told(FOR_MLRO)), ([], []))

    def test_an_unknown_field_is_dropped_and_only_its_name_is_told(self):
        self.portal.changed["FW1002"] = {"mood": "cheerful"}
        self.portal.arrive()
        self.assertNotIn("mood", self.drawers()["FW1002"])
        told = self.portal.told(FOR_SERVICE)
        self.assertEqual(len(told), 1)
        self.assertIn("mood", told[0]["words"])
        self.assertNotRegex(json.dumps(told), "cheerful|FW1002|Oduya")
        self.assertEqual(self.portal.told(FOR_MLRO), [])

    def test_hints_go_to_the_mlro_only(self):
        good = self.drawers()["FW1010"]
        mine = self.portal.arrived["FW1010"]
        self.portal.changed["FW1010"] = {
            "requests": [mine["requests"][0] | {"step": "On hold", "stage": "On hold", "hold_reason": "AML"}],
            "papers_needed": [{"kind": "Source of wealth", "since": "2027-01-04"}],
            "contact": mine["contact"] | {"risk_rating": "High"}}
        self.portal.arrive()
        self.assertEqual(self.drawers()["FW1010"], good)
        self.assertEqual(self.portal.told(FOR_SERVICE), [])
        self.assertEqual(len(self.portal.told(FOR_MLRO)), 5)

    def test_a_new_request_with_a_forbidden_step_shows_received(self):
        self.portal.changed["FW1002"] = {"requests": [{**self.portal.arrived["FW1010"]["requests"][0], "number": "W022", "account": "AC1002-1", "step": "On hold"}]}
        self.portal.arrive()
        self.assertEqual(self.drawers()["FW1002"]["requests"][0]["step"], "Received")

    def test_a_missing_step_is_told_to_the_mlro_and_a_new_kind_to_customer_services(self):
        """PQ9: a new kind of movement is most likely a change in core admin, so somebody must repair it."""
        good, asked = self.drawers()["FW1010"], dict(self.portal.arrived["FW1010"]["requests"][0])
        del asked["step"]
        self.portal.changed["FW1010"] = {"requests": [asked]}
        self.portal.arrive()
        self.assertEqual(self.drawers()["FW1010"], good)
        self.assertEqual((len(self.portal.told(FOR_SERVICE)), len(self.portal.told(FOR_MLRO))), (0, 1))
        moves = self.portal.arrived["FW2001"]["movements"]
        for kind, service, mlro in (("Charge: something new", 1, 1), ("Charge: AML check", 1, 2)):
            self.portal.changed = {"FW2001": {"movements": [*moves, moves[0] | {"day": "2027-01-04", "kind": kind}]}}
            self.portal.arrive()
            self.assertEqual(self.drawers()["FW2001"]["movements"], moves)
            self.assertEqual((len(self.portal.told(FOR_SERVICE)), len(self.portal.told(FOR_MLRO))), (service, mlro), kind)
        self.assertNotIn("something new", json.dumps(self.portal.told(FOR_SERVICE)))

    def test_a_charge_given_back_stands_under_charges(self):
        move = {"day": "2027-01-04", "kind": "Charge given back: same-day payment", "account": "AC2001-1", "amount": "25.00", "request": None}
        self.portal.core.clients["FW2001"]["movements"].insert(0, move)
        self.portal.arrive()
        page = words(self.portal.signed_in("FW2001").get("/accounts/AC2001-1"))
        self.assertIn("Charge given back: same-day payment 25.00 pounds", page.split(" Charges ")[1])

    def test_a_missing_or_broken_file_keeps_the_last_good_one(self):
        good = self.drawers()["FW1002"]
        for broken in ("", "[]", "null", '{"client": "FW1002"}', '{"client": "FW1002", "accounts": 5, "movements": [3], "requests": "x"}'):
            self.portal.time = self.portal.time.replace(minute=self.portal.time.minute + 1)
            for tool in ("crm", "core-admin"):
                self.portal.arrive()
                (self.portal.folder / "inbox" / tool / "FW1002.json").write_text(broken, encoding="utf-8")
                self.assertEqual(self.portal.maker.run(), 22, broken)
            self.assertEqual(self.drawers()["FW1002"] | {"made_at": ""}, good | {"made_at": ""}, broken)

    def test_a_request_that_was_there_does_not_disappear(self):
        for wrong in ("On hold", {"number": "W014", "asked": "much"}, {"number": 14}):
            self.portal.changed["FW1010"] = {"requests": [wrong]}
            self.portal.arrive()
            self.assertEqual([one["number"] for one in self.drawers()["FW1010"]["requests"]], ["W014"])
        self.portal.changed["FW1010"] = {"requests": []}
        self.portal.arrive()
        self.assertEqual(self.drawers()["FW1010"]["requests"], [])

    def test_a_movement_of_another_account_is_refused(self):
        self.portal.core.clients["FW1006"]["movements"].append(self.portal.core.clients["FW2001"]["movements"][0])
        self.portal.arrive()
        self.assertNotIn("AC2001-1", json.dumps(self.drawers()["FW1006"]))
        self.assertEqual(len(self.portal.told(FOR_SERVICE)), 1)


if __name__ == "__main__":
    unittest.main()
