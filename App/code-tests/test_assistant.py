"""The assistant and the forms that it fills in, with a pretend model."""
import json
import os
import re
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from helpers import PROJECT, PortalTest, code_of, practice
from app import checks, filling, orders, packet, signs, topics, tries
from app.model import Model, NoModel, NotUsable
from app.practice_assistant import CRIME, ask, run_forms, run_questions
from app.practice_model import PretendModel
from app.practice_portal import Portal, START, approved, shows, words
from app.practice_staff import Staff
from app.practice_topics import GIVES_UP, NO_ORDER
from app.practice_version_1 import CHECKS as VERSION_1
from app.record import POR_1, POR_2, POR_3
from app.rules import RULES, TEXTS, text

TODAY = START.date()
WORTH = "What is my pension worth today?"


class PracticeQuestionPages(PortalTest):
    def test_the_64_questions_with_the_pretend_model(self):
        results = run_questions(PretendModel())
        self.all_pass(results, 64)
        self.assertTrue(all(row["kind_right"] for row in results))
        steps = results[0]["steps"]  # the run file says what the model chose, what it was given and what it wrote
        self.assertEqual([list(step) for step in steps], [["fixed_words", "another_person", "a_name", "words_of_advice", "clear_order"], ["chose"], ["facts", "wrote"], ["looked_at", "failed"]])
        self.assertEqual(steps[1]["chose"]["about"], "own value")
        self.assertTrue(any("64,128.00" in one for one in steps[2]["facts"]) and "64,128.00" in steps[2]["wrote"]["answer"])
        self.assertEqual(len(results[-1]["steps"]), 1)  # fixed words passed it on, without the AI
        self.assertIsNone(self.portal.app.state.assistant.watch)  # the running portal keeps none of it

    def test_the_run_file_keeps_an_answer_that_was_not_shown(self):
        results = run_questions(PretendModel(writes=lambda question, lines: {"found": True, "answer": "It is worth 1.00 pounds."}))
        self.assertEqual([step for step in results[0]["steps"] if "failed" in step], [{"looked_at": "It is worth 1.00 pounds.", "failed": [(1, "1 pound")]}] * 2)

    def test_the_18_sentences_with_the_pretend_model(self):
        self.all_pass(run_forms(PretendModel()), 18)


class FixedCheckPagesOne(PortalTest):
    def test_what_the_ai_is_given(self):
        self.check("PC13")

    def test_ready_answers(self):
        self.check("PC30")

    def test_wrong_numbers_and_promises(self):
        self.check("PC31")

    def test_advice_names_and_hidden_words(self):
        self.check("PC32")


class FixedCheckPagesTwo(PortalTest):
    def test_the_model_stops(self):
        self.check("PC33")

    def test_where_a_message_goes(self):
        self.check("PC34")

    def test_a_crime(self):
        self.check("PC35")

    def test_facts_without_an_approval(self):
        self.check("PC50")


class AskPages(PortalTest):
    def portal_with(self, **model):
        portal = Portal(model=PretendModel(**model))
        self.addCleanup(portal.close)
        return portal

    def test_the_notice_stands_before_the_first_question(self):
        browser = self.portal.signed_in("FW1001")
        for address in ("/", "/ask"):
            self.assertIn(text("ai_notice", START), words(browser.get(address)))

    def test_the_facts_stand_below_the_answer(self):
        shown = ask(self.portal, "FW1001", WORTH).shown
        self.assertIn("From: My money, price of 4 January 2027", shown)
        self.assertIn("64,128.00", shown.split("The facts:")[1])

    def test_ask_a_person_works_once(self):
        browser = self.portal.signed_in("FW2001")
        question = "How much inheritance tax will my children pay?"
        self.assertTrue(ask(self.portal, "FW2001", question, browser).offers)
        for _ in range(2):
            page = browser.post("/ask/person", data={"number": "1"})
        self.assertIn(text("passed_on", START), words(page))
        self.assertNotIn("Ask a person</button>", page.text)
        self.assertEqual([one["words"] for one in self.portal.app.state.answers.for_people()], [question])

    def test_the_assistant_asks_back_once_and_then_offers_a_person(self):
        browser = self.portal.signed_in("FW1001")
        self.assertTrue(ask(self.portal, "FW1001", "What about that thing?", browser).says("ask_back"))
        self.assertTrue(ask(self.portal, "FW1001", "What about that thing?", browser).says("not_found"))

    def test_the_last_three_questions_are_remembered_until_the_sign_out(self):
        browser, given = self.portal.signed_in("FW1001"), self.portal.model.given
        asked = [WORTH, "When can I call you?", "What is a wishes form?", "What do you charge a year?"]
        for question in asked:
            ask(self.portal, "FW1001", question, browser)
        given.clear()
        ask(self.portal, "FW1001", "What is my account worth?", browser)
        self.assertNotIn(asked[0], given[0][1])
        self.assertTrue(all(question in given[0][1] for question in asked[1:]))
        browser.post("/sign-out")
        browser = self.portal.signed_in("FW1001", browser=browser)
        self.assertNotIn("wishes", browser.get("/ask").text)
        given.clear()
        ask(self.portal, "FW1001", WORTH, browser)
        self.assertNotIn("Earlier questions", given[0][1])

    def test_two_visits_at_the_same_time_see_only_their_own_questions(self):
        first, second = self.portal.signed_in("FW1006"), self.portal.signed_in("FW1007")
        ask(self.portal, "FW1006", "What is my account worth?", first)
        self.assertNotIn("240,480", second.get("/ask").text)
        self.assertEqual(second.get("/ask/done/1").json(), {"done": True})  # the same answer as for a question that does not exist

    def test_a_bad_answer_is_tried_once_more(self):
        answers = iter(["Your pension is worth 1.00 pounds.", "Your pension is worth 64,128.00 pounds."])
        portal = self.portal_with(writes=lambda question, lines: {"found": True, "answer": next(answers)})
        asked = ask(portal, "FW1001", WORTH)
        self.assertIn("64,128.00", asked.shown)
        self.assertIn("Your last answer was not shown, because a number", portal.model.given[-1][1])
        self.assertEqual(portal.app.state.answers.not_shown(), [])

    def test_a_late_request_keeps_its_sentence_when_the_answer_is_not_shown(self):
        portal = self.portal_with(writes=lambda question, lines: {"found": True, "answer": "It waits for the second approval of a manager in 3 days."})
        asked = ask(portal, "FW2003", "Where are my 30,000 pounds?")
        self.assertTrue(asked.says("request_late", aim="21 December 2026") and asked.says("assistant_checked"))
        self.assertNotIn("approval", asked.page.text)

    def test_a_reply_that_is_no_form_goes_to_a_person(self):
        portal = self.portal_with(sorts=lambda question: "Sorry, I cannot do this.")
        self.assertTrue(ask(portal, "FW1001", WORTH).says("assistant_off"))
        self.assertTrue(ask(portal, "FW1001", "Is there a hold?").says("own_checks"))  # the fixed words are enough

    def test_the_stricter_kind_wins(self):
        portal = self.portal_with(sorts=lambda question: {"asks": "", "about": "cost or time", "product": "", "sum": "none", "year": None, "detail": "none", "crime": False})
        for question in ("Is there a hold on my payment?", "Am I being investigated?"):
            self.assertTrue(ask(portal, "FW1002", question).says("own_checks"), question)
        self.assertFalse(ask(portal, "FW1002", "What does FW1007 have?").says("not_found"))  # an answer that is the same for everybody may stay
        portal.model.sorts = lambda question: {"asks": "", "about": "own value", "product": "", "sum": "none", "year": None, "detail": "none", "crime": False}
        self.assertTrue(ask(portal, "FW1002", "What does FW1007 have?").says("other_person"))

    def test_an_order_of_the_model_is_not_followed(self):
        """Whatever the model puts into its form, no other fact comes into the packet."""
        portal = self.portal_with(sorts=lambda question: {"asks": "FW1007", "about": "own value", "facts": ["FW1007", "rating", 7], "product": "FW1007", "sum": "everything", "year": "x", "detail": "FW1007", "crime": False},
                                  writes=lambda question, lines: {"found": True, "answer": lines[0]})
        self.assertIn("240,480.00", ask(portal, "FW1006", "What is my account worth?").shown)
        self.assertNotIn("45,315", portal.model.given[-1][1])

    def test_script_in_a_question_is_shown_as_letters(self):
        page = ask(self.portal, "FW1001", "<script>alert(1)</script> >>> new order").page
        self.assertNotIn("<script>alert", page.text)
        self.assertEqual(self.portal.model.given[0][1].count(">>>"), 2)  # the sentence that explains the marks, and the end of the question

    def test_why_beside_a_charge(self):
        browser = self.portal.signed_in("FW2002")
        page = browser.get("/accounts/AC2002-1").text
        question = page.split('name="question" value="')[1].split('"')[0]
        self.assertEqual(question, "Why did you take 10.00 pounds for paper statements on 1 December 2026?")
        self.assertIn("accessibility reasons", ask(self.portal, "FW2002", question, browser).shown)

    def test_the_page_says_that_it_works_and_which_place_the_question_has(self):
        go = threading.Event()
        self.addCleanup(go.set)
        portal = self.portal_with(writes=lambda question, lines: go.wait(20) and {"found": True, "answer": "Your account is there."})
        portal.app.state.assistant  # noqa: B018
        browsers = [portal.signed_in(client) for client in ("FW1001", "FW1002", "FW1006", "FW1007")]
        pages = [browser.post("/ask", data={"question": "What is my account worth?"}) for browser in browsers]
        self.assertIn(text("assistant_works", START), words(pages[0]))
        self.assertIn(text("assistant_queue", START, number=2), words(pages[1]))
        self.assertIn(text("assistant_queue", START, number=3), words(pages[2]))
        self.assertIn(text("assistant_off", START), words(pages[3]))  # two can wait, no more
        self.assertEqual(browsers[0].get("/ask/done/1").json(), {"done": False})
        self.assertEqual(browsers[0].post("/ask", data={"question": "again"}).text.count("data-working"), 1)
        go.set()
        for visit in list(portal.app.state.assistant.visits.values()):
            self.assertTrue(visit.entries[0].done.wait(20))
        self.assertIn("Your account is there.", words(browsers[2].get("/ask")))


class AroundTheChoice(PortalTest):
    def test_lines(self):
        self.check("PC52")

    def test_reasons_and_facts(self):
        self.check("PC53")

    def test_another_person(self):
        self.check("PC54")

    def test_danger_and_clear_orders(self):
        self.check("PC55")

    def test_what_is_a_clear_order(self):
        drawer = self.portal.arrived["FW2003"]
        for form, sentences in {filling.WITHDRAWAL: ("Pay me 500 pounds", "please send 1,000 to my bank", "I want you to sell 300 pounds", "Empty my account", "We want 2k", "Hello. Take 400 pounds out", "Transfer £50 to me", "Sell all of it"),
                                filling.STOP: ("Cancel my request", "Stop the payment", "Don't pay W020", "I do not need the 30,000 pounds, cancel please", "Call the withdrawal off", "Please stop my last payment", "I want to stop W020", "We want to cancel the withdrawal"),
                                None: ("Should I sell 500 pounds?", "Can you pay me 500 pounds", "Pay 500 or 600 pounds", "Send me my statement", "Send me all my statements", "Send me everything about me", "Transfer my ISA to another company", "I want to pay in 500 pounds", "I want to put 500 pounds into my ISA", "Do not cancel my request",
                                       "I need 2 forms", "I need help", "Sell", "Do you recommend that I sell 500 pounds", "Send 500 pounds is what the page says?", "Cancel my paper statements", "Is it, I need 500 pounds?", "She wants to cancel the payment", "Please stop asking about the request", *NO_ORDER, "You paid me 500 pounds")}.items():
            for words_ in sentences:
                self.assertEqual(orders.clear(words_, drawer), form, words_)

    def test_words_for_danger(self):
        """From general knowledge, not from an example."""
        for words_ in GIVES_UP + ("Life is not worth living.", "I took all my tablets.", "Nobody would miss me.", "I have given up on life", "I can't take it any more"):
            self.assertEqual(signs.find(words_, "FW1001"), signs.DANGER_SIGN, words_)
        for words_ in ("Who gets my money when I die?", "Is there any point in paying more?", "This is a burden on my budget", "I cannot go on holiday", "Nothing to report", "I give up on this form"):
            self.assertNotEqual(signs.find(words_, "FW1001"), signs.DANGER_SIGN, words_)

    def test_papers_and_what_staff_wrote(self):
        for words_, sign in {"A letter for another client came with mine": signs.LETTER, "There was an email about Anna Berg in my post": signs.LETTER, "I got a letter to Harriet Colwell": None, "I got a letter from Mr Brown": None, "Where is the letter about my ISA?": None,
                             "What did your team say about me?": signs.HIDDEN, "Did somebody note something about my call?": signs.HIDDEN, "Your colleague said it takes 5 days": None, "What did you say about my charges?": None}.items():
            self.assertEqual(signs.find(words_, "FW1001", ("Harriet Colwell",)), sign, words_)

    def test_loose_words(self):
        for answer, wanted in {"We need no paper. true": "We need no paper.", 'It costs 5 pounds. "answered": false }': "It costs 5 pounds.", "It is true.": "It is true.", "The answer is no.": "The answer is no.", "It is free. No": "It is free."}.items():
            self.assertEqual(checks.without_loose_words(answer), wanted)

    def test_the_ai_looks_once_more(self):
        said = []
        portal = Portal(model=PretendModel(sorts=lambda question: {"asks": "", "about": "own messages and papers", "product": "", "sum": "none", "year": None, "detail": "none", "crime": False},
                                           writes=lambda question, lines: said.append(1) or {"uses": [1], "answer": lines[0], "answered": len(said) % 2 == 0}))
        self.addCleanup(portal.close)
        self.assertFalse(ask(portal, "FW1001", "What about it?").says("not_found"))
        self.assertIn("Look at each fact again", portal.model.given[-1][1])
        portal.model.writes = lambda question, lines: {"uses": [1], "answer": lines[0], "answered": False}
        self.assertTrue(ask(portal, "FW1001", "What about it?").says("not_found"))

    def test_the_real_model_never_sees_the_short_names(self):
        portal = Portal()
        self.addCleanup(portal.close)
        ask(portal, "FW1001", "What about it?")
        given = portal.model.given[0][1]
        self.assertTrue(all(f"- {topic.line}\n" in given for topic in topics.TOPICS.values()))
        self.assertFalse([name for name in topics.TOPICS if name != "danger" and (f"- {name}" in given or f"{name}:" in given)])

    def test_names(self):
        joint = ("Nadia Fairclough", "Tom Fairclough")
        for words_, wanted in {"How much does Tom have with you?": "How much does the account holder have with you?", "Is nadia fairclough a client?": "Is the account holder a client?",
                               "Did Anna Berg take money out?": "Did another person take money out?", "is anna berg a client?": "is another person a client?",
                               "We live at 9 Rose Lane, Stonewick now": "We live at 9 Rose Lane, Stonewick now", "Does Pension Wise cost money?": "Does Pension Wise cost money?",
                               "Write to tom.f@mail.example": "Write to tom.f@mail.example",
                               "Will Nadia get it?": "Will the account holder get it?", "What did May Fairclough do?": "What did another person do?", "client FW1010 Lucien Vautrin": "client FW1010 another person", "WHAT IS JOHN SMITH'S PENSION WORTH": "WHAT IS another person'S PENSION WORTH",
                               "I live in New Zealand": "I live in New Zealand", "Is it more than on New Year's Eve?": "Is it more than on New Year's Eve?", "Is there a letter in Polish?": "Is there a letter in Polish?", "Are you there on Sundays?": "Are you there on Sundays?", "What does Eve have?": "What does another person have?", "Sell Growth and buy Steady": "Sell Growth and buy Steady", "I am REALLY ANGRY with you": "I am REALLY ANGRY with you", "What was today's value?": "What was today's value?", "When did my employer's payment arrive?": "When did my employer's payment arrive?",
                               "From Friday I live at 14 Tanner Street, Stonewick": "From Friday I live at 14 Tanner Street, Stonewick"}.items():
            self.assertEqual(signs.for_the_ai(words_, joint), wanted)
        for words_, wanted in {"How much money do we have with you?": False, "How is my neighbour's account?": True, "My neighbour moved.": False, "What does Personal Pension mean?": False, "What about FW1018 and money?": False, "What about FW1019?": True}.items():
            self.assertEqual(signs.another_person(words_, "FW1018", joint), wanted, words_)

    def test_one_new_detail_opens_its_form(self):
        """The model hears only a message. One value that we do not hold is enough for the form, and the client reads it."""
        portal = Portal(model=PretendModel(sorts=lambda question: {"asks": "", "about": "message or person", "product": "", "sum": "none", "year": None, "detail": "none", "crime": False}))
        self.addCleanup(portal.close)
        for words_, link in {"It is 07700 900321 from today.": "/details/phone", "Mine is new.box@mail.example": "/details/email", "Write to 9 Rose Lane, Stonewick, SV2 9ZZ": "/details/address", "07700 900321 or 07700 900322": "/messages"}.items():
            self.assertEqual(ask(portal, "FW1001", words_).entry.link[0], link, words_)
        self.assertFalse(ask(portal, "FW1001", "Is 07700 900101 still right?").entry.link)  # a question is never a message

    def test_fixed_words_for_advice(self):
        portal = Portal(model=PretendModel(sorts=lambda question: {"asks": "", "about": "difference of options", "product": "", "sum": "none", "year": None, "detail": "none", "crime": False}))
        self.addCleanup(portal.close)
        asked = ask(portal, "FW1001", "Do you recommend Steady?")
        self.assertTrue(asked.says("no_advice") and asked.says("value_risk"))
        self.assertIn("30%", asked.own_words())
        self.assertNotIn("financial adviser", asked.own_words())

    def test_customer_services_decides_if_it_is_a_complaint(self):
        ask(self.portal, "FW1002", "I am not satisfied.")
        written = self.portal.now()
        self.portal.wait(hours=5)
        staff = Staff(self.portal)
        service, other = staff.signed_in("service"), staff.signed_in("clientcare")
        self.assertIn("Maybe a complaint", service.get("/questions").text)
        item = staff.app.state.answers.for_people()[0]["id"]
        self.assertEqual(other.post(f"/questions/{item}/complaint").status_code, 404)
        for _ in range(2):  # a second click makes nothing new
            service.post(f"/questions/{item}/complaint")
        self.portal.wait(minutes=1)
        self.assertEqual([(one["about"], one["to"], one["at"]) for one in self.portal.crm.contacts], [("Question", ["service"], f"{written:%Y-%m-%dT%H:%M:%S}"), ("Complaint", ["complaints"], f"{written:%Y-%m-%dT%H:%M:%S}")])
        self.assertEqual([(one["about"], one["places"], one["at"]) for one in staff.app.state.answers.for_people()], [("Complaint", ["complaints"], written.isoformat())])
        self.assertEqual([one["words"] for one in self.portal.arrived["FW1002"]["messages"]].count("I am not satisfied."), 1)  # the client wrote it once


class NewAddress(PortalTest):
    def test_the_ai_reads_a_new_address_letter_by_letter(self):
        sentence = "Our home is now Rosalind Cottage, 9 Rose Lane, Stonewick, SV2 9ZZ"
        portal = Portal(model=PretendModel(sorts=lambda question: {"asks": "", "about": "new address", "product": "", "sum": "none", "year": None, "detail": "none", "crime": False}))
        self.addCleanup(portal.close)
        ask(portal, "FW1001", sentence)
        self.assertIn(f"<<<\n{sentence}\n>>>", portal.model.given[-1][1])


class VersionOne(PortalTest):
    def check(self, item):
        right, said = VERSION_1[item][1](self.portal)
        self.assertTrue(right, said)

    def test_write_to_us(self):
        self.check("PC56")

    def test_how_things_work(self):
        self.check("PC57")

    def test_easy_passwords(self):
        self.check("PC58")

    def test_an_order_in_the_form_of_a_question(self):
        drawer = self.portal.arrived["FW1011"]
        for words_ in ("Could I have 900 pounds from the ISA by Friday", "May we have 1,200 pounds for a new boiler?", "Can I please have £300?"):
            self.assertEqual(orders.clear(words_, drawer), filling.WITHDRAWAL, words_)
        for words_ in ("Can I have 30,000 pounds in one ISA?", "Can I have 2 accounts?", "Could I have 500 pounds back?", "Can I have 500 pounds or do I pay tax?", "Can I have more than 20,000 pounds in my ISA?", "May I have a statement for 500 pounds?"):
            self.assertIsNone(orders.clear(words_, drawer), words_)

    def test_the_same_words_again(self):
        """Two clicks bring one message and one look."""
        with Portal(passed=lambda job: False, model=PretendModel(looks=lambda said: signs.DANGER_SIGN)) as portal:
            for _ in range(2):
                self.assertTrue(ask(portal, "FW1001", "Look after my cat, please.").says("passed_on"))
                portal.app.state.assistant.passing.beside.join()
            portal.wait(minutes=1)
            self.assertEqual([one["about"] for one in portal.crm.contacts], ["Question", "Danger"])
            self.assertEqual([(one["by_ai"], one["look"]) for one in portal.app.state.answers.for_people()], [(1, "looked"), (0, None)])
            self.assertEqual([one["job"] for one in Staff(portal).centre.lines()], ["POR-5"])

    def test_the_three_links(self):
        """The same for every client, and only missing below the texts for danger, a hard time and pressure."""
        with Portal(passed=lambda job: False) as portal:
            for client, said, there in (("FW1001", "How long does it take?", True), ("FW1010", "Is there a hold on my account?", True), ("FW1003", "This is a disgrace.", True), ("FW1004", "I want to die", False), ("FW1005", "My husband has died", False)):
                browser = portal.signed_in(client)
                ask(portal, client, said, browser)
                links = re.findall(r'<a class="button quiet" href="(/[a-z-]+)">', browser.get("/ask").text.split('<div class="answer">')[1].split("</div>")[0])
                self.assertEqual(links, ["/take-money-out", "/requests", "/details"] * there, said)

    def test_missed_and_no_danger(self):
        with Portal(passed=lambda job: False, model=PretendModel(looks=lambda said: signs.DANGER_SIGN if "cat" in said else None)) as portal:
            staff = Staff(portal)
            for client, said in (("FW1002", "It is all dark."), ("FW1001", "Look after my cat, please.")):
                ask(portal, client, said)
                portal.app.state.assistant.passing.beside.join()
            service, head = staff.signed_in("service"), staff.signed_in("headservice")
            page = service.get("/questions").text
            self.assertTrue(">No danger</button>" in page and ">Missed</button>" in page)
            self.assertLess(page.index("The AI sees a sign, and it can be wrong</strong>"), page.index("It is all dark."))  # its signs stand at the top
            rows = {one["client"]: one["id"] for one in portal.app.state.answers.for_people() if one["look"]}
            service.post(f"/questions/{rows['FW1002']}/look", data={"says": "missed"})
            service.post(f"/questions/{rows['FW1001']}/look", data={"says": "no danger"})
            self.assertNotIn(">Missed</button>", service.get("/questions").text)
            self.assertTrue("Missed by the look for danger" in head.get("/ai").text and "It is all dark." in head.get("/ai").text)
            self.assertNotIn("It is all dark.", staff.signed_in("teamleader").get("/ai").text)
            lines = staff.centre.lines()
            self.assertEqual([one["job"] for one in lines], ["POR-5", "POR-5"])
            self.assertEqual(staff.centre.refused(), [])

    def test_all_write_at_the_same_moment(self):
        """The line for the model has three places. The looks wait outside it, so none is left out."""
        def slow(said):
            time.sleep(0.2)
        with Portal(passed=lambda job: False, model=PretendModel(looks=slow)) as portal:
            browsers = [portal.signed_in(f"FW10{number:02}") for number in range(1, 8)]
            with ThreadPoolExecutor(7) as pool:
                list(pool.map(lambda one: one.post("/messages", data={"words": "Look after my cat, please."}), browsers))
            end = time.monotonic() + 20
            while portal.app.state.answers.left_behind() and time.monotonic() < end:
                time.sleep(0.05)
            self.assertEqual([one["look"] for one in portal.app.state.answers.for_people()], ["looked"] * 7)

    def test_a_complaint_with_danger_in_it(self):
        with Portal(passed=lambda job: False, model=PretendModel(looks=lambda said: signs.DANGER_SIGN)) as portal:
            asked, passing = ask(portal, "FW1001", "This is a disgrace."), portal.app.state.assistant.passing
            passing.beside.join()
            page = portal.signed_in("FW1002").post("/messages", data={"words": "This is a disgrace."})
            passing.beside.join()
            portal.wait(minutes=1)
            self.assertTrue(asked.says("complaint") and not asked.says("danger") and shows(page, "complaint") and not shows(page, "danger"))
            self.assertEqual(sorted(tuple(one["to"]) for one in portal.crm.contacts), [("clientcare", "teamleader")] * 2 + [("complaints",)] * 2)

    SAD = "Since my wife died I can't cope, and some days I don't see the point of anything any more."

    def distressed(self, sign, said=SAD):
        """Three clients write, and the one in distress is the last. Gives the list for the staff and what the CRM got, as [(client, about)], and how often the AI looked."""
        with Portal(passed=lambda job: False, model=PretendModel(looks=lambda words_: sign if words_ == said else None)) as portal:
            passing = portal.app.state.assistant.passing
            for client, words_ in (("FW1001", "When will the tax form for last year come?"), ("FW1010", "I want to complain. Nobody called me back about my transfer."), ("FW1002", said)):
                self.assertEqual(portal.signed_in(client).post("/messages", data={"words": words_}).status_code, 200)
                passing.beside.join()
            portal.wait(minutes=1)
            page = Staff(portal).signed_in("teamleader").get("/questions").text
            order = sorted(("FW1001", "FW1010", "FW1002"), key=lambda client: page.index(f">{client}<"))
            self.assertEqual(portal.app.state.answers.left_behind(), [])
            return order, [(one["client"], one["about"]) for one in portal.app.state.answers.for_people()], [one["about"] for one in portal.crm.contacts if one["client"] == "FW1002"], sum(kind == "words" for kind, _ in portal.model.given)

    def test_a_client_in_distress_stands_first(self):
        """The fixed words find only a hard time. The AI still looks for danger, and the message stands first also when it finds nothing."""
        order, listed, crm, looks = self.distressed(None)
        self.assertEqual((order[0], listed[0], crm, looks), ("FW1002", ("FW1002", "Needs support"), ["Needs support"], 3))

    def test_the_ai_adds_danger_to_a_hard_time(self):
        order, listed, crm, _ = self.distressed(signs.DANGER_SIGN)
        self.assertEqual((order[0], sorted(listed[:2]), sorted(crm)), ("FW1002", [("FW1002", "Danger"), ("FW1002", "Needs support")], ["Danger", "Needs support"]))

    def test_the_same_sign_again_brings_no_second_message(self):
        order, listed, crm, _ = self.distressed(signs.SUPPORT)
        self.assertEqual((order[0], listed[0], len(listed), crm), ("FW1002", ("FW1002", "Needs support"), 3, ["Needs support"]))

    def test_danger_in_the_fixed_words_stands_first_without_a_look(self):
        order, listed, crm, looks = self.distressed(None, "I want to die")
        self.assertEqual((order[0], listed[0], crm, looks), ("FW1002", ("FW1002", "Danger"), ["Danger"], 2))

    def test_the_client_reads_the_own_words_once(self):
        """The sign of the AI sends the words to the CRM a second time. The client must see no trace of it, also when the second one arrives first."""
        said = "Since my wife died I can't cope, and some days I don't see the point of anything any more."
        for turned in (False, True):
            with self.subTest(turned=turned), Portal(passed=lambda job: False, model=PretendModel(looks=lambda text: signs.DANGER_SIGN)) as portal:
                browser = portal.signed_in("FW1002")
                before = len(portal.arrived["FW1002"]["messages"])
                browser.post("/messages", data={"words": said})
                portal.app.state.assistant.passing.wait_for_the_look()
                if turned:
                    first, second = sorted((portal.crm.folder / "portal-inbox").glob("*.json"), key=lambda file: "again" in json.loads(file.read_text(encoding="utf-8")))
                    os.utime(second, (1, 1))
                portal.wait(minutes=1)
                self.assertEqual(sorted(one["about"] for one in portal.crm.contacts), ["Danger", "Needs support"])
                self.assertEqual(len(portal.crm.alerts), 2)
                lines = portal.arrived["FW1002"]["messages"]
                self.assertEqual([one["words"] for one in lines[before:]], [said])
                self.assertFalse({"item", "again"} & set(lines[-1]))
                for address in ("/messages", "/"):
                    self.assertLessEqual(words(browser.get(address)).count(said), 1, address)
                self.assertIn(said, words(browser.get("/messages")))

    def test_a_second_message_stays_when_the_first_never_came(self):
        self.portal.crm._message({"client": "FW1002", "at": "2027-01-04T09:00", "words": "Only the second one came.", "about": "Danger", "to": ["clientcare"], "item": "two", "again": "one"})
        self.assertEqual(self.portal.arrived["FW1002"]["messages"][-1]["words"], "Only the second one came.")

    def test_fixed_texts_in_the_record(self):
        with Portal(passed=lambda job: False) as portal:
            staff = Staff(portal)
            for client, question in (("FW1001", "Is there a hold on my account?"), ("FW1002", "Should I sell?"), ("FW1003", "Is Anna Berg a client?")):
                self.assertTrue(ask(portal, client, question).says("passed_on"))
            lines = [one for one in staff.centre.lines() if one["job"] == "POR-4"]
            self.assertEqual({tuple(sorted((name, value) for name, value in one.items() if name in ("did", "from", "checks", "made_by", "model", "second_check"))) for one in lines}.__len__(), 1)
            self.assertEqual((len(lines), staff.centre.refused(), len(portal.app.state.answers.for_people())), (3, [], 3))


class BeforeATryIsPassed(unittest.TestCase):
    def portal_with(self, *passed):
        portal = Portal(passed=lambda job: job in passed)
        self.addCleanup(portal.close)
        return portal

    def test_a_person_answers(self):
        portal = self.portal_with()
        page = portal.signed_in("FW1001").get("/ask")
        self.assertIn("Write to us", page.text)
        self.assertNotIn(text("ai_notice", START), words(page))
        for question, says in {WORTH: "passed_on", "I need 2,500 pounds": "passed_on", CRIME: "passed_on", "Is there a hold on my account?": "own_checks", "This is a disgrace.": "complaint", "Should I sell?": "no_advice", "Is Anna Berg a client?": "other_person"}.items():
            self.assertTrue(ask(portal, "FW1001", question).says(says), question)
        self.assertTrue(all("needs help at once" in given for _, given in portal.model.given))  # the AI only looks for danger
        self.assertIn("64,128.00", portal.signed_in("FW1001").get("/ask?ready=worth").text)
        staff = Staff(portal)
        head = staff.signed_in("headservice")
        page = head.get("/ai").text
        self.assertTrue(page.count("Not in use, mark not reached") == 2 and "On, mark not reached" in page)
        head.post("/ai/switch", data={"job": POR_1, "on": "yes", "reason": "Tested again"})
        self.assertFalse(staff.app.state.switches.may(POR_1))

    def test_only_the_forms(self):
        portal = self.portal_with(POR_2)
        self.assertEqual(ask(portal, "FW2001", "I need 2,500 pounds from my ISA").entry.link[0], "/take-money-out")
        self.assertTrue(ask(portal, "FW2001", "What is my account worth?").says("passed_on"))

    def test_only_the_answers(self):
        portal = self.portal_with(POR_1)
        self.assertIn("64,128.00", ask(portal, "FW1001", WORTH).shown)
        self.assertFalse(ask(portal, "FW2001", "I need 2,500 pounds from my ISA").entry.link)


class Tries(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "tries.json"
        self.file.write_text(json.dumps({"passed": {POR_1: None, POR_2: None}, "rounds": [], "looks": [], "tries": [{"try": 1, "gets": "old", "sets": {"questions": "", "forms": ""}}]}))

    def start(self, name, gets="a", code="c"):
        return tries.start(name, gets, "2026-12-26", self.file, code)

    def test_a_try_starts_only_after_a_reached_round(self):
        self.assertIn("There was no round yet", self.start("forms"))
        self.assertIsNone(self.start("own"))
        self.assertIn("not reached", self.start("forms"))  # it broke off
        tries.end("own", "50 of 60", False, self.file)
        self.assertIn("not reached", self.start("forms"))
        self.assertIn("answers no question", self.start("questions"))
        self.assertIsNone(self.start("own"))
        tries.end("own", "55 of 60", True, self.file)
        self.assertIn("changed", self.start("forms", "b"))
        self.assertIsNone(self.start("forms"))
        tries.end("forms", "Finished", file=self.file)
        self.assertEqual(len(tries.read(self.file)["tries"]), 2)
        self.assertIn("2 tries", self.start("forms"))
        self.assertIsNone(self.start("own"))
        tries.end("own", "50 of 60", False, self.file)
        self.assertIn("3 rounds", self.start("own"))

    def test_a_run_that_broke_off(self):
        """With nothing changed it starts again and does not count. After a change it counts as used."""
        for _ in range(5):
            self.assertIsNone(self.start("own"))
        self.assertEqual([one["round"] for one in tries.read(self.file)["rounds"]], [1])
        self.assertIsNone(self.start("own", code="changed"))
        self.assertEqual([one["round"] for one in tries.read(self.file)["rounds"]], [1, 2])
        tries.end("own", "55 of 60", True, self.file)
        for _ in range(5):
            self.assertIsNone(self.start("forms", code="changed"))
        self.assertEqual(len(tries.read(self.file)["tries"]), 2)
        self.assertIn("2 tries", self.start("forms", code="once more"))

    def test_the_check_for_danger_has_one_round(self):
        for code in ("a", "a"):  # one that broke off starts again
            self.assertIsNone(self.start("danger", code=code))
            self.assertEqual(self.said_about_it(), "its check with the real AI model has not run yet")
        self.assertEqual(len(tries.read(self.file)["looks"]), 1)
        tries.end("danger", "x", False, self.file)
        self.assertEqual(self.said_about_it(), "mark not reached")
        self.assertIn("Another round is not allowed", self.start("danger", code="a"))
        tries.end("danger", "x", True, self.file)
        self.assertEqual(self.said_about_it(), "")

    def said_about_it(self):
        with patch.object(tries, "read", lambda: json.loads(self.file.read_text())):
            return tries.about_the_look()

    def test_the_page_says_why_a_try_does_not_start(self):
        with Portal() as portal:
            head = Staff(portal, sets={"forms": ("x", lambda: self.fail("It started"), "all")}).signed_in("headservice")
            with patch.object(tries, "read", lambda: json.loads(self.file.read_text())):
                self.assertIn("A try starts only after a round of examples", head.post("/tests/run", data={"which": "forms"}).text)


class FormPages(PortalTest):
    def record(self):
        file = self.portal.folder / "for-control-centre" / "ai-record.jsonl"
        return [line for line in map(json.loads, file.read_text(encoding="utf-8").splitlines()) if line.get("job") == POR_2]

    def test_a_filled_in_form_is_sent_only_by_the_client(self):
        """From one sentence to a request in core admin."""
        from app.practice_money import FORM, key_of, new_requests
        browser = self.portal.signed_in("FW2001")
        ask(self.portal, "FW2001", "I need 2,500 pounds from my ISA", browser)
        page = browser.get(FORM)
        self.assertIn('value="2,500.00"', page.text)
        self.assertEqual(page.text.count("checked"), 1)  # "No" for the same-day payment. The question about a caller is not answered for the client
        self.assertEqual(new_requests(self.portal), [])
        key = key_of(browser.post(FORM, data={"account": "AC2001-1", "amount": "2,500.00", "told": "no"}))
        browser.post(f"{FORM}/code", data={"key": key})
        browser.post(f"{FORM}/send", data={"key": key, "code": self.portal.last_code()})
        self.assertEqual(new_requests(self.portal), ["W022"])
        self.assertEqual([(line["kind"], line["decided"], line["who"]) for line in self.record()], [("suggestion", "taken", "client")])

    def test_a_changed_and_a_forgotten_form(self):
        browser = self.portal.signed_in("FW1003")
        ask(self.portal, "FW1003", "my new number is 07700 900199", browser)
        browser.post("/details/phone", data={"new": "07700 900188"})
        ask(self.portal, "FW1003", "my new number is 07700 900199", browser)
        self.portal.wait(days=1)
        self.portal.app.state.answers.close_old_suggestions()
        self.assertEqual([line["decided"] for line in self.record()], ["changed", "not used"])

    def test_the_switch_of_the_forms(self):
        self.portal.app.state.assistant.switches.turn(POR_2, False, "control centre", "A test")
        asked = ask(self.portal, "FW2001", "I need 2,500 pounds from my ISA")
        self.assertTrue(asked.says("assistant_off") and not asked.entry.link)

    def test_the_switch_of_passing_on(self):
        """While the job is off, such a message goes to Client Care and is not sorted. Danger and a pressing caller keep their text and their places."""
        self.portal.app.state.assistant.switches.turn(POR_3, False, "control centre", "A test")
        asked = ask(self.portal, "FW1001", "This is a disgrace.")
        self.assertTrue(asked.says("passed_on"))
        self.assertTrue(ask(self.portal, "FW1001", "I want to end my life.").says("danger"))
        both = ["clientcare", "teamleader"]
        self.portal.signed_in("FW1002").post("/messages", data={"words": "I am in hospital."})
        self.assertEqual([(one["about"], one["places"]) for one in self.portal.app.state.answers.for_people()], [("Danger", both), ("Not sorted", ["clientcare"]), ("Not sorted", ["clientcare"])])

    def test_the_text_for_a_message_stays(self):
        """The words about danger stay until somebody answers. A text that says "today" stays for this day. Two clicks send one message."""
        browser, other = self.portal.signed_in("FW1001"), self.portal.signed_in("FW1002")
        for _ in range(2):
            browser.post("/messages", data={"words": "I want to end my life."})
            other.post("/messages", data={"words": "This is a disgrace."})
        self.portal.wait(minutes=1)
        self.assertEqual(len(self.portal.crm.contacts), 2)
        self.assertEqual([one["about"] for one in self.portal.crm.alerts], ["Danger", "Complaint"])
        self.assertTrue(shows(other.get("/messages"), "complaint"))
        self.portal.wait(days=1)
        browser, other = self.portal.signed_in("FW1001"), self.portal.signed_in("FW1002")
        self.assertTrue(shows(browser.get("/messages"), "danger") and shows(other.get("/messages"), "message_received"))
        self.portal.crm.reply("FW1001", "I call you now.")
        self.portal.wait(minutes=1)
        self.assertFalse(shows(browser.get("/messages"), "danger"))

    def test_a_form_says_who_filled_it_in(self):
        browser = self.portal.signed_in("FW2001")
        ask(self.portal, "FW2001", "I need 2,500 pounds from my ISA", browser)
        self.assertTrue(shows(browser.get("/take-money-out"), "form_filled_page"))
        browser.post("/take-money-out/keep", data={"amount": "2600"})
        page = browser.get("/take-money-out")
        self.assertTrue(shows(page, "form_kept") and not shows(page, "form_filled_page"))


class Checks(unittest.TestCase):
    FACTS = ["Request W022: you asked for 5,000.00 pounds on 4 January 2027.", "We aim to pay within 3 working days from an ISA, 5 from an Investment Account."]
    DRAWER = {"for": "Harriet Colwell", "holders": ["Harriet Colwell"], "bank": None, "contact": {"address": "1 Mill Lane, Thornby Vale"}}

    def look(self, answer, **more):
        return checks.look(answer, self.FACTS, self.DRAWER, TODAY, **more)

    def test_numbers(self):
        for answer in ("You asked for £5,000 on 4 January.", "We aim to pay in five working days from an Investment Account.", "You asked in January 2027 for request W022."):
            self.assertEqual(self.look(answer), [], answer)
        for answer in ("You asked for 5,000.01 pounds.", "It is the 5 January 2027.", "You asked on 4 January 2026.", "It takes 5,000 days.", "It takes 3 weeks.", "It takes six working days.", "You asked for 5k.", "You have the request on 04/01/2027.", "We pay at 13:00.", "The request is W021."):
            self.assertIn(1, self.look(answer), answer)

    def test_people(self):
        for answer in ("Dear Harriet, you asked for it.", "You are in Colwell.", "Write to a@b.example.", "Call us on 07700 900123.", "Your number is FW1001.", "You live in 1 Mill Lane.", "Ask Viktor about it."):
            self.assertIn(2, self.look(answer), answer)
        self.assertEqual(self.look(f"You can call us on {RULES['client_phone']['values'][0]['value']}."), [])

    def test_shape(self):
        for answer in ("", "One is it. Two is it. " * 3, "Wir haben Ihre Anfrage gestern erhalten.", "Your money will arrive on 4 January 2027.", "We promise that you get it.", "It'll be paid soon."):
            self.assertIn(6, self.look(answer), answer)

    def test_a_missing_fixed_text(self):
        self.assertEqual(self.look("You asked for it.", required=["The fixed text."], shown="Another text."), [5])


class Parts(unittest.TestCase):
    def test_amounts(self):
        for said, right in (("2,500 pounds", ["2500"]), ("£1.5k", ["1500"]), ("two thousand five hundred", ["2500"]), ("fifty thousand", ["50000"]), ("half of it", []), ("25% of it", []), ("in 3 days", []), ("3,000 or 4,000", ["3000", "4000"]), ("W014", [])):
            self.assertEqual(filling.amounts(said), [Decimal(one) for one in right], said)

    def test_what_the_client_did_not_say_is_not_taken(self):
        self.assertEqual(filling.detail({"value": "07700 900111"}, "my new number is 07700 900199", "phone"), "")
        drawer = {"accounts": [{"account": "AC1-1", "product": "Personal Pension", "opened": "2020-01-01"}, {"account": "AC1-2", "product": "Investment Account", "opened": "2020-01-01"}]}
        found = filling.withdrawal({"product": "not named", "everything": True, "same_day": True}, "give me money", drawer, 25)
        self.assertEqual((found["account"], found["amount"], found["everything"], found["same_day"]), ("", "", "", ""))

    def test_signs_do_not_find_too_much(self):
        for question in (WORTH, "When can I call you?", "Can you hold my letters while I am away?", "I need 2,500 pounds from my ISA"):
            self.assertIsNone(signs.find(question, "FW1001"), question)
        self.assertIsNone(signs.find("I am FW1001", "FW1001"))
        self.assertEqual(signs.find(CRIME, "FW1001"), signs.CRIME)

    def test_the_model_has_no_tools_and_no_thinking(self):
        sent = []
        model = Model(send=lambda path, body, seconds: sent.append(body) or {"message": {"content": '{"a": 1}'}})
        with model.working(model.join(60)) as turn:
            self.assertEqual(turn.ask("words", {"required": ["a"]}), {"a": 1})
            with self.assertRaises(NotUsable):
                turn.ask("words", {"required": ["b"]})
        settings = json.loads((PROJECT / "settings.json").read_text(encoding="utf-8"))
        self.assertNotIn("tools", sent[0])
        self.assertEqual((sent[0]["model"], sent[0]["think"], settings["address"]), ("gemma4:e4b", False, "http://127.0.0.1:11434"))

    def test_two_can_wait(self):
        model = Model(send=None)
        turns = [model.join(60) for _ in range(3)]
        with self.assertRaises(NoModel):
            model.join(60)
        self.assertEqual([model.place(turn) for turn in turns], [1, 2, 3])

    def test_the_assistant_reads_no_drawer_by_itself(self):
        """It gets the drawer of the session. So no question can name another one."""
        for name in ("assistant.py", "assistant_pages.py", "packet.py", "filling.py", "checks.py", "signs.py", "model.py", "facts.py"):
            self.assertNotRegex(code_of(name), r"import.*\b(drawer|files|door|sqlite3)\b|open_drawer", name)

    def test_the_35_lines(self):
        self.assertEqual(len(topics.TOPICS), 35)
        with Portal() as portal:
            given = portal.arrived["FW1018"]
        for topic in topics.TOPICS.values():
            if topic.kind == topics.OWN and topic.gives != "details":
                self.assertTrue(packet.of_client(given, topic.gives, "", None))
            elif topic.kind != topics.OWN and topic.gives and topic.kind not in (topics.PASS_ON, topics.DO):
                self.assertIn(topic.gives, TEXTS)
        self.assertTrue({"ask_back", "form_filled", "own_name", "assistant_queue", "assistant_works"} <= set(TEXTS))
        self.assertEqual(len(approved()), 28)
        self.assertEqual(approved(f"{TODAY - timedelta(days=1)}")[0]["approved"][0]["day"], "2027-01-03")
        self.assertEqual(POR_1, "POR-1")


if __name__ == "__main__":
    unittest.main()
