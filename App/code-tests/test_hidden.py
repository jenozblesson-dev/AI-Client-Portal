"""Nobody can tell which of two clients has a hidden matter."""
import json
import time
import unittest
from unittest.mock import patch

from helpers import PROJECT, PortalTest, practice
from app import gate, practice_twins
from app.practice import shows, words
from app.practice_money import ask
from app.practice_portal import START
from app.rules import text

ODD = sorted(practice_twins.TWINS)[::2]


class TwinTest(unittest.TestCase):
    def pairs(self, names):
        for name in names:
            compared, different, saw, apart = practice_twins.compare(*practice_twins.TWINS[name])
            self.assertEqual((different, saw), ("", True), name)
            self.assertGreater(compared, 10)
            self.assertLess(apart, practice_twins.CLOSE_ENOUGH, name)


class FirstTwinPages(TwinTest):
    def test_one_half_of_the_twins(self):
        self.pairs(ODD)


class SecondTwinPages(TwinTest):
    def test_the_other_half(self):
        self.pairs(set(practice_twins.TWINS) - set(ODD))

    def test_every_line_of_the_set_is_there(self):
        lines = practice._sheet("Twins", "practice-twins.xlsx")
        self.assertEqual([(row[0], row[1]) for row in lines if row[0] in practice_twins.TWINS], [(name, twin[0]) for name, twin in practice_twins.TWINS.items()])
        self.assertEqual({row[0] for row in lines}, set(practice_twins.TWINS))


class TwinPagesThatDiffer(unittest.TestCase):
    """The comparison must see a leak. Here something hidden comes out on purpose."""
    def different(self, name, target, attribute, new):
        with patch.object(target, attribute, new):
            return practice_twins.compare(*practice_twins.TWINS[name])

    def test_a_step_that_goes_back(self):
        core = practice.Portal.__init__.__globals__["core_admin"].CoreAdmin
        real = core.part

        def leaky(self, client):
            facts = real(self, client)
            for one in facts["requests"]:
                if self.stages.get(one["number"], {}).get("hold"):
                    one["step"] = "Received"
            return facts
        self.assertTrue(self.different("T01", core, "part", leaky)[1])
        self.assertTrue(self.different("T03", core, "part", leaky)[1])

    def test_a_reply_that_the_gate_lets_through(self):
        self.assertTrue(self.different("T09", gate, "reason", lambda *_: None)[1])

    def test_a_page_that_takes_longer(self):
        core = practice.Portal.__init__.__globals__["core_admin"].CoreAdmin
        real = core.stop

        def slow_stop(self, client, what="payments"):
            real(self, client, what)
            self.slow_pages = True
        real_get = practice_twins.Copy.__init__

        def slow_copy(copy_, portal, client):
            real_get(copy_, portal, client)
            opened = portal.signing.session

            def session(*given, **more):
                if getattr(portal.core, "slow_pages", False):
                    time.sleep(0.03)
                return opened(*given, **more)
            portal.signing.session = session
        with patch.object(core, "stop", slow_stop):
            self.assertGreater(self.different("T04", practice_twins.Copy, "__init__", slow_copy)[3], practice_twins.CLOSE_ENOUGH)


class HiddenPages(PortalTest):
    def test_dropped_fields(self):
        self.check("PC14")

    def test_replies(self):
        self.check("PC17")

    def test_two_late_requests(self):
        self.check("PC18")

    def test_replies_that_hint_at_a_stop(self):
        self.check("PC59")

    def test_a_step_never_goes_back(self):
        self.check("PC19")

    def test_all_reasons_of_a_payment_that_came_back_look_the_same(self):
        browser, pages = self.portal.signed_in("FW1019"), set()
        ask(self.portal, browser, "AC1019-1", "100")
        for reason in ("account closed", "wrong account number", "name does not fit", "stopped by the bank", "limit of the bank", "account blocked", "no reason"):
            self.portal.core.stage("W022", "Came back", reason)
            self.portal.arrive()
            page = browser.get("/requests/W022")
            self.assertTrue(shows(page, "request_back"))
            pages.add(page.content)
        self.assertEqual(len(pages), 1)

    def test_a_line_that_we_check(self):
        """Only this line, and only on the page of this client."""
        moves = self.portal.core.clients["FW1018"]["movements"]
        before = self.portal.signed_in("FW1018").get("/accounts/AC1018-1")
        self.assertFalse(shows(before, "line_checking"))
        self.portal.core.confirm_mistake("FW1018", moves[0])
        self.portal.arrive()
        page = self.portal.signed_in("FW1018").get("/accounts/AC1018-1")
        self.assertEqual(words(page).count("We are checking this line ourselves."), 1)
        self.assertEqual(words(page).replace(" We are checking this line ourselves. You do not need to do anything.", ""), words(before))


class SearchPages(PortalTest):
    def test_no_hidden_word_comes_out(self):
        self.check("PC16")

    def test_the_search_finds_what_should_not_be_there(self):
        self.portal.crm.clients["FW1002"]["contact"]["address"] = "Extension 4310, Leeds"
        with patch("app.allowed.looks_hidden", lambda _: False):
            passed, found = practice.CHECKS["PC16"][1](self.portal)
        self.assertFalse(passed, found)


class Connections(unittest.TestCase):
    def test_there_is_no_way_to_or_from_the_aml_agent(self):
        """Its port, its folder and its name are in no program of the portal."""
        places = json.loads((PROJECT / "connections.json").read_text(encoding="utf-8"))
        self.assertEqual(set(places), {"portal", "core_admin", "core_admin_documents", "crm", "crm_reader", "control_centre", "change_agent", "file_maker_inbox"})
        self.assertEqual(set(places["file_maker_inbox"]) - {"what"}, {"core_admin", "crm"})
        for file in [PROJECT / "connections.json", PROJECT / "start.py", *(PROJECT / "app").glob("*.py"), *(PROJECT / "practice-partners").glob("*.py")]:
            if not file.name.startswith("practice"):
                self.assertNotRegex(file.read_text(encoding="utf-8"), r"8001|Project 2|AML agent|aml.agent", file.name)

    def test_the_gate(self):
        for said in ("It is ON HOLD.", "ask extension 4310", "two sanctions lists", "PEP", "fw1007", "FW 1007", "FW-1007", "It is on-hold.", "on \n hold", "on\u2011hold", "a second-approval", "The HOLD is still there.", "I can\u2019t say why."):
            self.assertTrue(gate.reason(said, "FW1006"), said)
        for said in ("Pepper Street", "Please hold the line", "FW1006", "fw 1006", "4311"):
            self.assertIsNone(gate.reason(said, "FW1006"), said)

    def test_the_writer_reads_the_phrase_and_what_to_say(self):
        self.assertEqual(gate.reason("Sorry. The hold is still there.", "FW1006"), f"A client must not read these words: The hold. {gate.INSTEAD}")

    def test_only_a_whole_text_of_ours_is_taken_out(self):
        checks = text("own_checks", START)
        self.assertIsNone(gate.reason(f"Hello.\n{checks.upper()} Goodbye.", "FW1006"))
        self.assertTrue(gate.reason(checks[checks.index("I cannot"):], "FW1006"))


if __name__ == "__main__":
    unittest.main()
