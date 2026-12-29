"""The practice answers that stand in for people in the CRM and in core admin."""
import unittest

from helpers import PortalTest
from app.practice_money import new_requests  # noqa: F401  (it finds the practice partners)
from app.practice_portal import words
import practice_answers


class PracticeAnswers(PortalTest):
    def setUp(self):
        super().setUp()
        self.answers = practice_answers.Answers(self.portal.crm, self.portal.core)
        self.browser = self.portal.signed_in("FW1009")

    def go_on(self, seconds):
        self.answers.go_on(seconds)
        self.portal.arrive()

    def ask(self, form, **more):
        return self.portal.core.take({"form": form, "client": "FW1009", "account": "AC1009-1", "amount": "1000", "same_day": False, "proof": "The sign-in counts", "other_holder_must_agree": False, "pension_wise": "I had one"} | more)["number"]

    def step(self, number):
        return next(one["step"] for one in self.portal.core.part("FW1009")["requests"] if one["number"] == number)

    def test_a_request_is_approved_and_then_paid(self):
        """Also the one of a client who has just registered, for whom core admin wants a call."""
        numbers = self.ask("f1"), self.ask("f2", proof="Call first")
        steps = []
        for seconds in (0, 60, 120):
            self.go_on(seconds)
            steps.append([self.step(number) for number in numbers])
        self.assertEqual(steps, [["Being checked"] * 2, ["Approved"] * 2, ["Paid"] * 2])
        self.assertIn("Payment confirmation", words(self.browser.get("/documents")))

    def test_what_waits_for_a_person(self):
        joint, held = self.ask("f1", other_holder_must_agree=True), self.ask("f2")
        self.portal.core.stages[held]["hold"] = True
        before = {number: one["stage"] for number, one in self.portal.core.stages.items()}
        for seconds in (0, 60, 120, 9999):
            self.go_on(seconds)
        self.assertEqual({number: one["stage"] for number, one in self.portal.core.stages.items()}, before)
        self.assertLessEqual({"W014", "W020", joint, held}, set(before))

    def test_only_a_question_gets_the_fixed_answer_and_only_once(self):
        item = {"client": "FW1009", "at": "2027-01-04T09:00:00", "to": ["service"], "words": "Hello"}
        self.portal.crm.contacts += [item | {"item": "Q1", "about": "Question"}, item | {"item": "Q2", "about": "Danger"}]
        for seconds in (0, 299):
            self.go_on(seconds)
        self.assertNotIn("practice answer", words(self.browser.get("/messages")))
        for seconds in (300, 600):
            self.go_on(seconds)
        self.assertEqual(words(self.browser.get("/messages")).count("This is a practice answer."), 1)


if __name__ == "__main__":
    unittest.main()
