"""The read-only list of updates for the CRM."""
import unittest

from helpers import PortalTest, code_of
from app import updates
from app.practice_money import ask, new_requests
from app.practice_staff import Staff

KEY = "a key for one practice run of the CRM"


class UpdatesForTheCrm(PortalTest):
    def setUp(self):
        super().setUp()
        self.staff = Staff(self.portal, crm_key=KEY)

    def read(self, after=0, key=KEY):
        return self.staff.browser().get(f"/link/updates?after={after}", headers={"Authorization": f"Bearer {key}"} if key else {})

    def told(self, after=0):
        return [(one["client"], one["update"], one["reference"]) for one in self.read(after).json()["updates"]]

    def test_registering_makes_one_update(self):
        self.portal.register("FW1006")
        self.assertEqual(self.told(), [("FW1006", updates.REGISTERED, "")])
        self.assertEqual(set(self.read().json()["updates"][0]), {"number", "client", "day", "update", "reference"})
        self.assertEqual(self.read().json()["updates"][0]["day"], "2027-01-04")

    def test_a_new_password_is_no_update(self):
        self.portal.register("FW1006")
        self.portal.register("FW1006", password="another practice password")
        self.assertEqual(len(self.told()), 1)

    def test_asking_for_money_names_the_request(self):
        browser = self.portal.signed_in("FW2001")
        ask(self.portal, browser, "AC2001-1", "500")
        number = new_requests(self.portal)[-1]
        self.assertEqual(self.told()[-1], ("FW2001", updates.ASKED_FOR_MONEY, number))

    def test_closing_and_opening_say_no_reason(self):
        self.staff.app.state.helping.step("close", "FW1010", "service", "The client asked for it")
        self.staff.app.state.helping.step("open", "FW1010", "service")
        self.assertEqual(self.told(), [("FW1010", updates.CLOSED, ""), ("FW1010", updates.OPENED, "")])
        self.assertNotIn("asked for it", self.read().text)

    def test_a_message_and_a_paper_make_no_update(self):
        """They already reach the CRM through its inbox. One thing makes one entry."""
        browser = self.portal.signed_in("FW1006")
        browser.post("/messages", data={"words": "Please call me about my statement."})
        browser.post("/messages/paper", files={"paper": ("bill.pdf", b"%PDF-1.4 a practice paper", "application/pdf")})
        self.assertEqual([update for _, update, _ in self.told()], [updates.REGISTERED])

    def test_no_key_and_a_wrong_key(self):
        self.portal.register("FW1006")
        for key in ("", "a wrong key"):
            answer = self.read(key=key)
            self.assertEqual((answer.status_code, answer.json()), (401, {"error": "no key"}))

    def test_without_a_key_of_its_own_the_link_is_closed(self):
        from app.practice_portal import Portal
        with Portal() as other:
            closed = Staff(other).browser().get("/link/updates", headers={"Authorization": "Bearer "})
        self.assertEqual(closed.status_code, 401)

    def test_nothing_is_lost_or_sent_twice(self):
        for client in ("FW1001", "FW1002", "FW1003"):
            self.portal.register(client)
        first = self.read().json()["updates"]
        last = first[0]["number"]
        self.assertEqual([one["client"] for one in self.read(last).json()["updates"]], ["FW1002", "FW1003"])
        self.assertEqual(self.read(first[-1]["number"]).json()["updates"], [])
        self.assertEqual(len({one["number"] for one in first}), 3)

    def test_only_the_fixed_texts(self):
        self.assertEqual(updates.TEXTS, ("Registered for the portal", "Asked for money on the portal", "Portal access closed", "Portal access opened again", "Applied on the portal"))
        with self.portal.signing.database.change() as db:
            with self.assertRaises(ValueError):
                updates.add(db, "FW1006", self.portal.now(), "The client seems worried")

    def test_the_link_cannot_change_anything(self):
        for send in (self.staff.browser().post, self.staff.browser().put, self.staff.browser().delete):
            self.assertEqual(send("/link/updates", headers={"Authorization": f"Bearer {KEY}"}).status_code in (404, 405), True)

    def test_the_crm_gets_each_update_once_also_after_a_pause(self):
        """The practice partner asks for everything after the last number that it has."""
        def fetch(after):
            return self.read(after).json()["updates"]
        self.portal.register("FW1001")
        self.portal.crm.read_updates(fetch)
        self.portal.register("FW1002")
        self.portal.register("FW1003")
        for _ in range(2):
            self.portal.crm.read_updates(fetch)
        self.assertEqual([one["client"] for one in self.portal.crm.history], ["FW1001", "FW1002", "FW1003"])
        self.assertEqual(self.portal.crm.tasks, [])

    def test_twins_have_the_same_updates(self):
        """The comparison of the twins looks at the updates too, so a difference in them fails PC16."""
        from app.practice_twins import Copy
        copy = Copy(self.portal, "FW1006")
        copy.sign_in()
        copy.read_all()
        self.assertEqual([one["update"] for one in dict((name, more) for name, *more in copy.seen)["updates"][0]], [updates.REGISTERED])

    def test_the_key_is_in_no_file(self):
        self.assertIn('os.environ.pop(KEY, "")', code_of("updates.py"))


if __name__ == "__main__":
    unittest.main()
