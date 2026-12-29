"""Working days: Monday to Friday without the bank holidays, which are the rule bank_holidays_england with one list for each year. For a year without a list nobody
guesses: the answer is None."""
from datetime import date, timedelta

from app.rules import rule

FIRST_LIST = "2026-01-01"  # before it there is no list


def working_day(day):
    """True or False, or None for a weekday of a year whose bank holidays are not known yet."""
    if day.weekday() > 4:
        return False
    holidays = rule("bank_holidays_england", day) if f"{day}"[:10] >= FIRST_LIST else None
    return None if holidays is None else f"{day}"[:10] not in holidays


def working_days(first, last):
    """How many working days after the first day, up to and with the last one, or None when one of them is not known. Both as 2027-01-04."""
    day, last, count = date.fromisoformat(first), date.fromisoformat(last), 0
    while day < last:
        day += timedelta(1)
        works = working_day(day)
        if works is None:
            return None
        count += works
    return count
