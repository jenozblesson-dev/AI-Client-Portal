"""Clear orders of a client, found by code: "Pay me 500 pounds" and "Cancel my request". Then the form or the request opens, whatever harmless line the AI chose.

The form is only filled in. The client reads it and sends it. A question, a choice with "or", and words that ask for advice are never an order."""
import re

from app import filling, signs

QUESTION_WORD = re.compile(r"^\W*(what|when|where|which|who|whom|whose|why|how|can|could|may|might|must|shall|should|will|would|is|are|am|was|were|do(?!\ not\b|n.t\b)|does|did|has|have|had)\b", re.I | re.X)
START = r"(?:^|[.!;,:]\s+|\b(?:please|then|and)\s+|\bwant\s+you\s+to\s+)"
OWN = r"\bmy\ (?:\w+\ )?(?:account|pension|isa|investments?|savings|money|funds?)\b|\bour\ (?:\w+\ )?(?:account|investments?|savings|money|funds?)\b"
PAY = re.compile(rf"{START}(?:please\s+)?(pay|send|transfer|sell|withdraw|empty|take\b(?=.{{0,60}}\bout\b))\b", re.I)
NEED = re.compile(r"\b(?:I|we)(?:\s+(?:really|also|now|just))?(?:\s+(?:need|want|would\s+like)|['’]d\s+like)\s+(?:to\s+(?:have|take\s+out|withdraw)\s+)?$", re.I)  # the amount stands directly behind it
KEEPS = re.compile(r"\b(back|less|more|to\s+stay)\b", re.I)  # "I want 500 pounds back" is no order
MAY_I = re.compile(r"^\W*(?:(?:hello|hi|please)\W+)?(?:can|could|may)\s+(?:I|we)\s+(?:please\s+)?have\s+$", re.I)  # "Can I have 500 pounds" is an order in the form of a question
STAYS_IN = re.compile(r"\b(?:in(?:side)?|on)\s+(?:my|our|an?|the|one|your)\b", re.I)  # "Can I have 30,000 pounds in one ISA?" is a question about a limit
MONEY = re.compile(r"£|\b(pounds?|quid|grand|thousand|hundred|\d+\s?k)\b", re.I)
TO_ME = re.compile(rf"\bto\ (?:me|us|my\ (?:bank|current|own|bank\ account))\b|\b(?:pay|send)\ (?:me|us)\b(?=.{{0,40}}(?:money|funds|cash))|{OWN}", re.I)
NO_PAYOUT = re.compile(r"""\b(statements?|letters?|papers?|cop(?:y|ies)|forms?|data|information|details|documents?|messages?|emails?|summary|certificates?|charges?|fees?)\b
    |\b(?:put|pay|paying|invest|add|deposit|transfer|send|move)\b.{0,40}\b(?:in|into|to\ you|to\ fernhaven|to\ another\ (?:company|provider|firm))\b(?!\ (?:my|our)\ (?:bank|current)) |\bfrom\ (?:another|my\ old|my\ former)\b |\btop\ up\b""", re.I | re.X)
CANCEL = re.compile(r"(?<!not\ )(?<!n't\ )(?<!n’t\ )(?<!never\ )\b(cancel|call\ off|call\ (?:it|this|that|the\ \w+|my\ \w+)\ off)\b|\b(?:do\ not|don.t)\ pay\b", re.I)
STOP = re.compile(rf"(?:{START}|\b(?:I|we)\ (?:want|would\ like)\ to\ )stop\ (?:(?:the|my|our|this|that)\ )?(?:\w+\ )?(?:payments?|withdrawals?|requests?|W\d{{2,6}}|(?:£\s?)?\d[\d,.]*)\b", re.I)  # the payment itself is what stops
SOMEBODY_WANTS = re.compile(r"(?<!\bI\ )(?<!\bwe\ )\b(?:wants?|wanted|tries|tried)\ to\ (?:cancel|call\ off|stop)\b", re.I)
REQUESTED = re.compile(r"\b(payments?|withdrawals?|requests?|W\d{2,6})\b", re.I)


def is_question(words):
    """A question mark at the end, or a question word at the start."""
    return words.rstrip(" \"')").endswith("?") or QUESTION_WORD.search(words) is not None


def clear(words, drawer):
    """The form that a clear order opens: "Withdrawal", "Stop a request", or None."""
    if re.search(r"\bor\b", words, re.I) or signs.ASKS_ADVICE.search(words):
        return None
    said = filling.amounts(words)
    if _may_i(words):
        return filling.WITHDRAWAL
    if "?" in words or QUESTION_WORD.search(words):
        return None
    if (CANCEL.search(words) or STOP.search(words)) and not SOMEBODY_WANTS.search(words) and (REQUESTED.search(words) or any(f"{amount:.2f}" == f"{float(one['asked']):.2f}" for amount in said for one in drawer["requests"])):
        return filling.STOP
    if NO_PAYOUT.search(words):
        return None
    money = bool(said) and (MONEY.search(words) is not None or max(said) >= 100)
    if (match := PAY.search(words)) and (money or filling.ALL.search(words) and match[1].lower() not in ("transfer", "send") or TO_ME.search(words) and (match[1].lower() != "transfer" or re.search(r"\bto\ (me|us|my)\b", words, re.I))):
        return filling.WITHDRAWAL
    return filling.WITHDRAWAL if money and _needs(words) else None


def _needs(words):
    """"I need 700 pounds" and "We would like to take out 700 pounds", but not "I want to know if 700 pounds is taxable"."""
    for match in filling.AMOUNT.finditer(words):
        if NEED.search(words[:match.start()] + " ") and not KEEPS.search(re.split(r"[.!;]", words[match.end():])[0]):
            return True
    return False


def _may_i(words):
    """The amount stands directly behind "Can I have", and nothing says that the money stays here."""
    if NO_PAYOUT.search(words):
        return False
    for match in filling.AMOUNT.finditer(words):
        after = words[match.end():]
        if MAY_I.search(words[:match.start()] + " ") and max(filling.amounts(match[0]), default=0) >= (1 if MONEY.search(words) else 100) and not KEEPS.search(after) and not STAYS_IN.search(after):
            return True
    return False


def without_a_value(words, kind):
    """A new detail is chosen, but no phone number, email address or address stands in the words."""
    return kind in filling.DETAILS and re.search({"phone": filling.PHONE.pattern, "email": filling.EMAIL.pattern, "address": r"\d"}[filling.DETAILS[kind]], words, re.I) is None
