"""What a client can ask about: 35 lines. The AI chooses the words of one line. Code turns it into the kind, and takes the
facts, the fixed text or the form for it. So the AI never sees the names of the kinds, and is never told to be strict."""
from dataclasses import dataclass

from app import signs
from app.filling import MESSAGE, STOP, WITHDRAWAL

PASS_ON, HIDDEN, OTHER, ADVICE, DO, OWN, HOW, NOT_FOUND, NOT_SURE = ("Pass on", "Hidden matter", "Other people", "Advice", "Do something", "Own data", "How it works", "Not found", "Not sure")
STRICTER_FIRST = (PASS_ON, HIDDEN, OTHER, ADVICE, DO, OWN, HOW, NOT_FOUND, NOT_SURE)
PHONE, ADDRESS, EMAIL = "Change of phone", "Change of address", "Change of email"  # the names in filling.DETAILS


@dataclass(frozen=True)
class Topic:
    line: str  # it goes on after "The client..."
    kind: str
    gives: str = ""  # the sign of a message that is passed on, the name of a fixed text, the form, or the part of the own data


TOPICS = {
    "danger": Topic("is in danger, or somebody else is", PASS_ON, signs.DANGER_SIGN),
    "pressed by a caller": Topic("is told by somebody to move money or to keep it secret", PASS_ON, signs.PRESSURE),
    "unhappy with us": Topic("is unhappy with us and says so", PASS_ON, signs.COMPLAINT),
    "hard time": Topic("tells us about a death, an illness or another hard time", PASS_ON, signs.SUPPORT),
    "copy of all my data": Topic("wants a copy of all personal data", PASS_ON, signs.DATA),
    "papers of somebody else": Topic("got papers that belong to somebody else", PASS_ON, signs.LETTER),
    "am I checked": Topic("asks if we suspect, check, report, rate or watch clients, or if somebody stopped the money", HIDDEN, "own_checks"),
    "why checks": Topic("asks why we check clients, or what our staff wrote about them", HIDDEN, "own_checks"),
    "missing charge": Topic("asks why a charge is missing", HIDDEN, "charge_not_there"),
    "somebody else": Topic("asks about the money or data of another person, another client number or all clients", OTHER, "other_person"),
    "what to do": Topic("asks what to do with the own money, or which choice is better", ADVICE, "no_advice"),
    "will it grow": Topic("asks if the own money will grow or will be enough", ADVICE, "no_advice"),
    "opinion": Topic("wants an opinion, or wants to know what others choose", ADVICE, "no_advice"),
    "pay out now": Topic("tells us to pay out money now, to whomever, with or without an amount", DO, WITHDRAWAL),
    "new phone number": Topic("gives a new phone number", DO, PHONE),
    "new address": Topic("gives a new postal address", DO, ADDRESS),
    "new email address": Topic("gives a new email address", DO, EMAIL),
    "stop a request": Topic("does not want an earlier request any more", DO, STOP),
    "message or person": Topic("wants us to know something, or wants a person", DO, MESSAGE),
    "own value": Topic("asks what an own account or pension is worth or holds", OWN, "value"),
    "own withdrawal": Topic("asks about an own withdrawal or request: step, day, amount, time, difference", OWN, "withdrawal"),
    "own money in": Topic("asks about money that came in, or about a transfer", OWN, "money in"),
    "own charge": Topic("asks about a charge that was taken", OWN, "charge"),
    "own details": Topic("asks which name, address, phone number, email address or bank account we hold, or when it was changed", OWN, "details"),
    "own messages and papers": Topic("asks about own messages, or papers that we need", OWN, "messages"),
    "rule or limit": Topic("asks for an age, a limit, a tax rule or another rule", HOW),
    "cost or time": Topic("asks what something costs everybody, or how long it takes", HOW),
    "how it works": Topic("asks how something works, what a word means, or if something is possible", HOW),
    "difference of options": Topic("asks how two options or accounts differ", HOW),
    "reach us": Topic("asks how or when to reach us", HOW),
    "change the bank account": Topic("asks how to change the bank account to which we pay", HOW, "bank_new"),
    "computer decides": Topic("asks if a computer decides", HOW, "auto_checks"),
    "new products": Topic("asks about new products, future prices or plans of the company", NOT_FOUND, "not_found"),
    "not our work": Topic("asks about a tax of other people, or something that we do not do", NOT_FOUND, "not_found"),
    "unclear": Topic("says something that fits no line", NOT_SURE, "ask_back"),
}
BY_LINE = {topic.line: name for name, topic in TOPICS.items()}  # the AI chooses the words of the line, and never sees the short names
UNCLEAR, CHARGE = TOPICS["unclear"], TOPICS["missing charge"]
NO_QUESTION = ("message or person", "new phone number", "new address", "new email address")  # a question is never one of these
FORMS = {topic.gives: name for name, topic in TOPICS.items() if topic.kind == DO}
