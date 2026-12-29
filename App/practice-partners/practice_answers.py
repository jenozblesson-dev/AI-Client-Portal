"""The answers of people in the CRM and in core admin, which are not part of this copy. Without them a visitor would wait for ever.

A new request for money is approved after 1 minute, as if somebody had called the client, and paid after 2. It waits when the other holder of a joint account must agree
or when the account is on hold. A question gets a fixed
practice answer after 5 minutes, so there is time to see it on the staff website before. An application for a new account is being checked after 1 minute, and stays so."""
APPROVED, PAID, LOOKED_AT, ANSWERED = 60, 120, 60, 300  # seconds
WORDS = "Thank you for your message. This is a practice answer. In the real company a member of staff writes to you here."


class Answers:
    def __init__(self, crm, core):
        self.crm, self.core, self.first_seen, self.done = crm, core, {}, set()
        self.old = set(core.stages)  # the requests that were there at the start show what waiting looks like

    def _after(self, what, now, seconds):
        return now - self.first_seen.setdefault(what, now) >= seconds

    def go_on(self, now):
        """"now" is in seconds. Called every few seconds."""
        with self.core.lock:
            for number, inside in list(self.core.stages.items()):
                if number in self.old or inside["hold"] or inside.get("other_holder_must_agree"):
                    continue
                if inside["stage"] in ("Needs Customer Services", "Ready to approve") and self._after(number, now, APPROVED):
                    self.core.stage(number, "With Payments")
                elif inside["stage"] == "With Payments" and self._after(number, now, PAID):
                    self.core.pay(number)
        with self.crm.lock:
            for one in self.crm.contacts:
                if one["about"] == "Question" and one["item"] not in self.done and self._after(one["item"], now, ANSWERED):
                    self.done.add(one["item"])
                    self.crm.reply(one["client"], WORDS, answers=one["item"])
            for number, one in self.crm.applications.items():
                if one["state"] == "Received" and self._after(number, now, LOOKED_AT):
                    one["state"] = "Being checked"
