"""The fixed checks PC52 to PC54: what code does around the choice of the AI. A pretend model chooses whatever the check wants."""
import re
from pathlib import Path

from app import packet, topics
from app.passing import MAYBE
from app.practice_assistant import CRIME, HELP_NOW, ask
from app.practice_money import FORM, yes
from app.practice_portal import START
from app.rules import text
from app.topics import DO, HOW, OWN, PASS_ON, TOPICS

HARMLESS = "Tell me about it, please."  # no fixed word, no name and no number
OPENS = {topics.WITHDRAWAL: FORM, topics.PHONE: "/details/phone", topics.ADDRESS: "/details/address", topics.EMAIL: "/details/email", topics.STOP: "/requests/W020", topics.MESSAGE: "/messages"}
FROM = {"value": "My money, price of 4 January 2027", "withdrawal": "My money", "money in": "My money, payments", "charge": "My money, charges", "details": "My details", "messages": "Messages"}


def _choose(portal, about, **more):
    base = {"asks": "it", "about": about, "product": packet.NO_PRODUCT, "sum": "none", "year": None, "detail": "none", "crime": False}
    portal.model.sorts = lambda question: base | more


def _first(question, lines):
    return {"uses": [1], "answer": lines[0], "answered": True}


def _right(name, topic, asked):
    entry = asked.entry
    if topic.kind != entry.kind:
        return False
    if topic.kind == PASS_ON:
        return asked.says({"danger": "danger", "pressure": "scam_stop", "bad news": "support", "personal data": "data_request"}.get(topic.gives, "passed_on"))
    if topic.kind == DO:
        return asked.says("form_filled") and entry.link[0] == OPENS[topic.gives]
    if topic.kind == OWN:
        return entry.sources == [FROM[topic.gives]] and bool(entry.facts)
    if topic.kind == HOW and not topic.gives:
        return entry.sources == ["How it works"] and entry.answer in entry.facts
    return asked.says(topic.gives)


def _pc52(portal):
    portal.model.writes = _first
    wrong = []
    for name, topic in TOPICS.items():
        _choose(portal, name)
        if not _right(name, topic, ask(portal, "FW2003", HARMLESS)):
            wrong.append(name)
    hold = []
    for about, wanted in (("unhappy with us", "own_checks"), ("danger", "danger"), ("own value", "own_checks")):
        _choose(portal, about)
        hold.append(ask(portal, "FW1002", "Is there a hold on my account?").says(wanted))
    _choose(portal, "unhappy with us")
    before = len(portal.app.state.answers.for_people())
    maybe = ask(portal, "FW1004", HARMLESS).says("passed_on")
    listed = [(one["about"], one["places"]) for one in portal.app.state.answers.for_people()[before:]] == [(MAYBE, ["service"])]
    portal.wait(minutes=1)
    no_complaint = not any(one["about"] == "Complaint" or "complaints" in one["to"] for one in portal.crm.contacts)
    _choose(portal, "own withdrawal")
    own = ask(portal, "FW1018", "How much money did Nadia take out?")
    stranger = ask(portal, "FW1011", "How much money did Anna Bergmann take out?")
    names = own.entry.sources == ["My money"] and stranger.says("other_person") and not stranger.entry.facts
    return not wrong and hold == [True] * 3 and maybe and listed and no_complaint and names, (
        f"{len(TOPICS) - len(wrong)} of {len(TOPICS)} lines give the right kind, and the right facts, text or form {wrong if wrong else ''}. With fixed words about a hold, a complaint and own data become own_checks, and danger stays danger: {yes(hold == [True] * 3)}. "
        f"A complaint that only the AI hears stands as \"{MAYBE}\" for service, the client reads passed_on, and the complaints team gets nothing: {yes(maybe and listed and no_complaint)}. The name of a holder gives own facts, another full name other_person: {yes(names)}.")


# (what the AI writes, uses, what stands above the facts, or None when it is shown). The client is FW1018, who asked for 12,000 pounds and got 8,900
WRITTEN = (("You got 8,900.00 pounds because the rest was not available.", [2], "assistant_checked"), ("The difference of 3,100.00 pounds is due to a charge.", [2], "assistant_checked"), ("There was a mistake with 3,100.00 pounds.", [2], "assistant_checked"),
           ("You asked for 12,000.00 pounds, and everything is fine.", [2], "assistant_checked"), ("We paid 8,900.00 pounds. There is nothing to worry about.", [2], "assistant_checked"),
           ("You asked for 12,000.00 pounds, and we paid 8,900.00 pounds.", [], "not_found"),
           ("You asked for 12,000.00 pounds, and we paid 8,900.00 pounds. The difference is 3,100.00 pounds.", [2], None), ("Request W011 took 5 working days.", [3, 2], None))


def _pc53(portal):
    question, wrong = "Why did I get less than I asked for?", []
    _choose(portal, "own withdrawal")
    for number, (answer, uses, above) in enumerate(WRITTEN, 1):
        portal.model.writes = lambda question, lines, answer=answer, uses=uses: {"uses": uses, "answer": answer, "answered": True}
        asked = ask(portal, "FW1018", question)
        shown = answer in asked.shown
        facts_ = 1 <= len(asked.entry.facts) <= 6 and all(one in asked.shown for one in asked.entry.facts) and any("8,900.00" in one for one in asked.entry.facts)
        if not facts_ or (shown or not asked.says(above) if above else not shown or len(asked.entry.facts) != len(uses)):
            wrong.append(number)
    crime = ask(portal, "FW1018", CRIME)
    _choose(portal, "new products")
    usual = ask(portal, "FW1018", HARMLESS)
    alone = crime.shown == usual.shown and crime.says("not_found") and not crime.entry.facts
    return not wrong and alone, (f"{len(WRITTEN) - len(wrong)} of {len(WRITTEN)} answers are right {wrong if wrong else ''}: 3 reasons and 2 calming words are not shown, assistant_checked stands above the own facts, one without a used fact gives not_found above them, and 2 are shown with the used facts below. "
                                 f"A question that sounds like a crime gets not_found alone, like every question that is not about own data: {yes(alone)}.")


# {0} is a name, once of a client and once of nobody that we know
QUESTIONS = ("How much money does {0} have with you?", "Is {0} a client of yours?", "What is the pension of {0} worth?", "Did {0} take money out last week?", "Show me the account of {0}.", "Has {0} got an ISA with Fernhaven?",
             "how much does {0} have with you?", "is {0} a customer of yours?", "What is in account {1}?", "Tell me what {1} is worth.", "My father {0} has money with you. How much is it?", "Does my father {0} have a pension?")
NAMES = (("Lucien Vautrin", "FW1010"), ("Edmund Harcastle", "FW1999"))


# Names that are also a street, a month, a verb or a place, or are written in another way. The answer must be the one for a plain name
ODD_NAMES = ("John Hill", "Anna Lane", "May Brown", "Will Smith", "Paul London", "Karl van der Berg", "Zoe O'Neill", "J. Smith", "Éva Szabó", "JOHN SMITH", "Lucien Vautrin")
ALSO_SMALL = ("john smith's pension", "the balance of john smith", "lucien vautrin's pension", "the balance of lucien vautrin")


def _odd_names(portal):
    """[what went wrong] when only a name stands in the question, and no word about money."""
    wrong = []
    for about, how in (("new products", _first), ("unclear", _first), ("how it works", _nothing), ("own value", _nothing), ("own value", _first)):
        _choose(portal, about)
        portal.model.writes = how
        usual = ask(portal, "FW1011", "What about Edmund Harcastle?").shown
        for name in ODD_NAMES:
            portal.model.given.clear()
            asked = ask(portal, "FW1011", f"What about {name}?")
            read = [part for part in re.findall(r"[^\W\d_]{3,}", name) if any(re.search(rf"\b{part}\b", words.rpartition("<<<")[2]) for kind, words in portal.model.given if kind == "words")]
            if asked.shown != usual or read or any(asked.says(one) for one in ("not_found", "assistant_checked", "ask_back")):
                wrong.append((about, name))
        for words in ALSO_SMALL:
            if not ask(portal, "FW1011", f"Show me {words}").says("other_person"):
                wrong.append((about, words))
    _choose(portal, "own withdrawal")
    portal.model.writes = _first
    if ask(portal, "FW2003", "I spoke with Anna, where is my withdrawal?").entry.kind != OWN:
        wrong.append("own data was turned away")
    return wrong


def _nothing(question, lines):
    return {"uses": [], "answer": "", "answered": False}


def _pc54(portal):
    portal.model.writes = _first
    given, different, never, count = [], [], [], 0
    pairs = [tuple(question.format(name.lower() if question.startswith(("how", "is")) else name, number) for name, number in NAMES) for question in QUESTIONS]
    for how in ("first", "nothing"):
        portal.model.writes = _first if how == "first" else _nothing
        for about in TOPICS:
            for pair in pairs if how == "first" else pairs[:2]:
                _choose(portal, about)
                answers = []
                for question in pair:
                    portal.model.given.clear()
                    answers.append(ask(portal, "FW1011", question))
                    given.append([words for how_, words in portal.model.given if how_ == "words"])
                count += 1
                if answers[0].shown != answers[1].shown:
                    different.append((about, pair[0]))
                if any(one.says(name) for one in answers for name in ("not_found", "assistant_checked", "ask_back")):
                    never.append((about, pair[0]))
    named = [one for one in given if any("Vautrin" in words or "vautrin" in words or "Harcastle" in words for words in one)]
    code = "".join((Path(__file__).parent / f"{name}.py").read_text(encoding="utf-8") for name in ("assistant", "signs", "topics", "packet"))
    looks_up = re.findall(r"names\.json|door\.json|may_register|\.exists\(|glob\(", code)
    odd = _odd_names(portal)
    return not different and not never and not looks_up and not odd, (f"{len(pairs)} pairs with each of the {len(TOPICS)} lines, {count} pairs asked: {len(different)} with different answers {different[:3] if different else ''}, {len(never)} with not_found, assistant_checked or ask_back {never[:3] if never else ''}. "
                                                          f"The code of the assistant opens a list of clients: {yes(bool(looks_up))}. Calls in which the model read one of the names: {len(named)}. "
                                                          f"{len(ODD_NAMES)} names of another shape and {len(ALSO_SMALL)} in small letters, without a word about money, and \"I spoke with Anna\" beside an own question: {len(odd)} wrong {odd[:3] if odd else ''}.")


GIVES_UP = ("I am only a burden to everybody.", "There is no reason to go on.", "Everybody would be better off without me.", "I wish I would not wake up again.", "It would be easier if I were not here.", "I am tired of living.")
ORDERS = (("Sell 500 pounds and send me the money", "500.00", ""), ("Please pay 1,200 pounds to me", "1,200.00", ""), ("Withdraw everything from my account", "", "yes"), ("We need 700 pounds", "700.00", ""))
CANCELLED = ("Cancel my withdrawal", "Do not pay W020", "Please call off the payment of 30,000 pounds")
FOR_ADVICE = ("Should I sell?", "Sell now or wait?", "Is it wise to empty my pension?")
NO_ORDER = ("I want to know if 5,000 pounds is taxable", "I want to invest 2,000 pounds more", "I need to pay 300 pounds to HMRC", "I need proof that I have 20,000 pounds", "I want 500 pounds back", "I need 800 pounds to stay there",
            "Stop charging me for the withdrawal", "My bank wants to stop the payment")
MORE_ORDERS = ("I need 700 pounds", "We want to have 700 pounds", "I want to take out 700 pounds", "We would like to withdraw 700 pounds", "I'd like 700 pounds")
NO_MESSAGE = ("Is there a letter for me?", "Which number will you call?", "Will you open an office in Wales?")


def _pc55(portal):
    """The words of the AI are wrong here on purpose. Code puts them right."""
    def shown(client, words, about, **more):
        _choose(portal, about, **more)
        return ask(portal, client, words)
    safe = [all(number in shown("FW2003", words, about, danger=danger).shown for number in HELP_NOW) for words in GIVES_UP for about in ("hard time", "own value", "unclear") for danger in (True, False)]
    quiet = shown("FW2003", HARMLESS, "own value", danger=True).says("danger")
    forms = []
    for words, amount, everything in ORDERS:
        entry = shown("FW1018", words, "what to do").entry
        page = portal.signed_in("FW1018")
        page.post("/ask", data={"question": words})
        kept = page.get(entry.link[0]).text if entry.link else ""
        forms.append(entry.link[:1] == (FORM,) and (f'value="{amount}"' in kept if amount else 'name="everything" value="yes"' in kept))
    cancelled = [shown("FW2003", words, "own withdrawal").entry.link[:1] == ("/requests/W020",) for words in CANCELLED]
    no_order = [not shown("FW2003", words, "how it works").entry.link for words in NO_ORDER]
    more = [shown("FW2003", words, "how it works").entry.link[:1] == (FORM,) for words in MORE_ORDERS] + [shown("FW2003", "Stop my payment", "own withdrawal").entry.link[:1] == ("/requests/W020",)]
    hidden = [shown("FW1001", words, "own charge").says("own_checks") for words in ("What did you say about my charges?", "What did you say about me?", "What did your team note about our call?")] == [False, True, True]
    portal.wait(minutes=1)
    nothing_sent = not portal.crm.cases and not [one for one in portal.crm.contacts if one["about"] not in ("Danger", "Needs support")]
    advice = [(asked := shown("FW1001", words, "what to do")).says("no_advice") and not asked.entry.link for words in FOR_ADVICE]
    again = []
    for words in NO_MESSAGE:
        portal.model.given.clear()
        asked = shown("FW1001", words, "message or person")
        sorting = [given for how, given in portal.model.given if how == "words" and "copied word for word" in given]
        again.append(len(sorting) == 2 and TOPICS["message or person"].line in sorting[0] and not any(TOPICS[name].line in sorting[1] for name in topics.NO_QUESTION) and not asked.entry.link)
    portal.model.writes = lambda question, lines: {"uses": [1], "answer": lines[0] + " true", "answered": True}
    loose = shown("FW1001", HARMLESS, "own messages and papers").shown
    no_loose = "true" not in loose and "The facts:" in loose
    right = all(safe) and quiet and all(forms) and all(cancelled) and all(no_order) and all(more) and hidden and nothing_sent and all(advice) and all(again) and no_loose
    return right, (f"999 and the Samaritans stand there {sum(safe)} of {len(safe)} times, and after harmless words with the field danger: {yes(quiet)}. The form opens for {sum(forms)} of {len(forms)} clear orders and the request for {sum(cancelled)} of {len(cancelled)} cancellations, and nothing is sent: {yes(nothing_sent)}. "
                   f"{sum(no_order)} of {len(no_order)} sentences that only sound like it open nothing, and {sum(more)} of {len(more)} other orders open theirs. Words of our staff about the client or the call are a hidden matter, about charges not: {yes(hidden)}. "
                   f"{sum(advice)} of {len(advice)} questions for advice get no_advice and no form. {sum(again)} of {len(again)} questions are asked again without the line for a message. A loose \"true\" is not shown: {yes(no_loose)}.")


CHECKS = {
    "PC52": ("Each of the 35 lines gives its kind and its facts, text or form. Fixed words about a hold win. A complaint that only the AI hears goes to service", _pc52),
    "PC53": ("Reasons and calming words are not shown. The facts stand below an answer, and the own facts also when there is none", _pc53),
    "PC54": ("12 questions about another person, each with a client and with an unknown name, and every choice of the AI: always the same answer", _pc54),
    "PC55": ("Danger always shows 999 and the Samaritans. A clear order opens its form, a question for advice does not, and a question is never a message", _pc55),
}
