"""Fills in a form from one sentence of a client. The AI only points at words of the client. Code checks that they are there and works out the amount.

What the client did not say, or said in two ways, stays empty. Nothing here sends a form, and no form has a box for a bank account."""
import re
from decimal import Decimal

from app.allowed import PRODUCTS
from app.contact import looks_right
from app.packet import NO_PRODUCT
from app.withdrawal import STOPPABLE, waits

WITHDRAWAL, STOP, MESSAGE = "Withdrawal", "Stop a request", "Message"
DETAILS = {"Change of phone": "phone", "Change of address": "address", "Change of email": "email"}
EMAIL = re.compile(r"[^\s@,;<>()]+@[^\s@,;<>()]+\.[a-z]{2,}", re.I)
PHONE = re.compile(r"(?<![\d,.])(?:\+44|0)(?:[\s-]?\d){9,10}(?!\d)")
POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}\b", re.I)
ONES = {name: value for value, name in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {name: value * 10 for value, name in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
SCALE = {"hundred": 100, "thousand": 1000, "k": 1000, "grand": 1000, "million": 1_000_000, "m": 1_000_000}
WORD = "|".join((*ONES, *TENS))
AMOUNT = re.compile(rf"(?<![\w.,-])£?\s?(\d{{1,3}}(?:,\d{{3}})+(?:\.\d\d?)?|\d+(?:\.\d\d?)?)\s?(hundred|thousand|grand|million|k|m)?\b(?!-?\d)|\b((?:{WORD})(?:[ -](?:{WORD}|hundred|thousand|and))*[ -](?:hundred|thousand|grand|million)(?:[ -](?:and |{WORD}|hundred)+)*)\b", re.I)
NOT_MONEY = re.compile(r"\s*(%|percent|years?|months?|weeks?|days?|times|units?|o.clock|am\b|pm\b|st\b|nd\b|rd\b|th\b)", re.I)
ALL = re.compile(r"\b(all|everything|whole|entire|close|full amount|completely|empty|the lot|every penny)\b", re.I)
SAME_DAY = re.compile(r"\b(today|tonight|same.day|this (morning|afternoon|evening)|right now|at once|immediately)\b", re.I)
ELSEWHERE = re.compile(r"\bto\s+(my\s+\w+(?:['’]s)|his|her|their|another|a\s+different|somebody|someone|a\s+friend)\b.{0,20}\b(account|bank)|\bto\s+(another|a\s+different|a\s+new)\s+(bank\s+)?account", re.I)


def _in_words(words):
    total = part = 0
    for word in re.findall(r"[a-z]+", words.lower()):
        if word in ONES or word in TENS:
            part += ONES.get(word, 0) + TENS.get(word, 0)
        elif word == "hundred":
            part = (part or 1) * 100
        elif word in SCALE:
            total, part = total + (part or 1) * SCALE[word], 0
    return Decimal(total + part)


def amounts(words, not_these=()):
    """All amounts of money in these words, each once. Numbers of requests, days and phones are none."""
    found = []
    for match in AMOUNT.finditer(words):
        if NOT_MONEY.match(words, match.end()):
            continue
        value = Decimal(match[1].replace(",", "")) * SCALE.get((match[2] or "").lower(), 1) if match[1] else _in_words(match[3])
        if value and value not in found and value not in not_these:
            found.append(value)
    return found


def _said(part, words):
    """The part as the client wrote it, or nothing when it is not there."""
    part, words = " ".join(str(part or "").split()).strip(" .,;"), " ".join(words.split())
    return part if part and part.lower() in words.lower() else ""


def withdrawal(answer, words, drawer, same_day_charge):
    """The fields of the form. The account is known when the client named its kind, or has only one."""
    open_ones = [one for one in drawer["accounts"] if not waits(one)]
    named = answer.get("product")
    if named not in PRODUCTS:
        named = NO_PRODUCT
    fitting = open_ones if named == NO_PRODUCT else [one for one in open_ones if one["product"] == named]
    same_day = answer.get("same_day") is True and bool(SAME_DAY.search(words))
    said = amounts(words, not_these=(Decimal(same_day_charge),) if same_day else ())
    everything = answer.get("everything") is True and bool(ALL.search(words)) and not said
    return {"account": fitting[0]["account"] if len(fitting) == 1 else "", "amount": f"{said[0]:,.2f}" if len(said) == 1 else "", "everything": "yes" if everything else "", "same_day": "yes" if same_day else "", "pension_wise": ""}


def detail(answer, words, field):
    new = _said(answer.get("value"), words)
    return new if new and looks_right(field, new) else ""


def new_detail(words, drawer, our_phone):
    """The form for the one new phone number, email address or postcode in these words. None when there is none, more than one, or one that we hold already."""
    held = drawer["contact"]
    found = [("Change of phone", re.sub(r"\D", "", one)[-10:], re.sub(r"\D", "", f"{held['phone']} {our_phone}")) for one in PHONE.findall(words)]
    found += [("Change of email", one.lower().rstrip("."), held["email"].lower()) for one in EMAIL.findall(words)]
    found += [("Change of address", one.replace(" ", "").upper(), held["address"].replace(" ", "").upper()) for one in POSTCODE.findall(words)]
    return found[0][0] if len(found) == 1 and found[0][1] not in found[0][2] else None


def request(words, drawer):
    """The request that the client means: the one with this number, or the only one that is open."""
    there = [one["number"] for one in drawer["requests"] if one["step"] in STOPPABLE]
    named = [number for number in there if re.search(rf"\b{number}\b", words, re.I)] or [one["number"] for one in drawer["requests"] if one["number"] in there and Decimal(one["asked"]) in amounts(words)]
    return (named or there)[0] if len(named or there) == 1 else ""


def goes_elsewhere(words):
    return bool(ELSEWHERE.search(words))
