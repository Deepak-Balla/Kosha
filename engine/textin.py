"""Understand '250 chai' and pasted bank messages."""
import re
from dataclasses import dataclass
from datetime import date, timedelta

from . import money

_AMOUNT = r"(?:rs\.?|inr|usd|gbp|eur|₹|\$|£|€)\s*([\d,]+(?:\.\d{1,2})?)"
_OUT = re.compile(r"\b(debited|spent|sent|withdrawn|paid|purchase|deducted|charged|txn of)\b", re.I)
_IN = re.compile(r"\b(credited|received|deposited|refunded)\b", re.I)
_NOT_YET = re.compile(r"\b(will be|due on|due date|requested|request from|is due|overdue|otp|one.time password|offer|pre-?approved|eligible)\b", re.I)
_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


@dataclass
class Parsed:
    amount: int = 0          # signed, smallest unit
    description: str = ""
    day: date = None
    source: str = "manual"
    problem: str = ""


def _find_date(text, today, day_first=True):
    m = re.search(r"\b(\d{1,2})[-/. ]?([A-Za-z]{3})[a-z]*[-/. ,]*(\d{4}|\d{2})?\b", text)
    if m and m.group(2).lower() in _MONTHS:
        y = int(m.group(3)) if m.group(3) else today.year
        d, mo = int(m.group(1)), _MONTHS[m.group(2).lower()]
    else:
        m = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})\b", text)
        if not m:
            return None
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not day_first:
            d, mo = mo, d
    y = y + 2000 if y < 100 else y
    try:
        found = date(y, mo, d)
    except ValueError:
        return None
    if found > today:
        found = found.replace(year=y - 1) if not m.group(3) and not (found.month == 2 and found.day == 29) else None
    return found if found and (today - found).days < 800 else None


def bank_message(text, currency, today, day_first=True):
    """Read an SMS or push alert from a bank. None if it doesn't look like one."""
    amounts = re.search(_AMOUNT, text, re.I)
    out, into = _OUT.search(text), _IN.search(text)
    if not amounts or not (out or into) or len(text) < 30:
        return None
    if _NOT_YET.search(text):
        return Parsed(problem="That looks like a reminder or an offer, not money that has moved. Nothing was added.")
    # "debited ... and credited to merchant": whichever comes first is about you
    is_out = bool(out) and (not into or out.start() < into.start())
    value = money.parse(amounts.group(1), currency)
    if not value:
        return None
    who = None
    patterns = [
        r"(?:trf to|paid to|sent to|transfer to|spent (?:on|at)|at|towards|to vpa|to)\s+([A-Za-z0-9&@.'_\- ]{3,40}?)(?=\s+(?:on|ref|upi|via|dt|avl|bal|using|from|has|for)\b|[.,;(]|$)",
        r";\s*([A-Za-z0-9&.'\- ]{3,40}?)\s+credited",
    ] if is_out else [
        r"(?:from|by|trf from|for)\s+(?!a/?c\b)([A-Za-z0-9&@.'_\- ]{3,40}?)(?=\s+(?:on|ref|upi|via|dt|avl|bal|to|has)\b|[.,;(]|$)",
        r"\b(salary|refund|cashback|interest)\b",
    ]
    for p in patterns:
        for m in re.finditer(p, text, re.I):
            name = m.group(1).strip()
            if not re.match(r"(?i)(?:(?:your|a/?c|acct|account|card|bank|block|not you)\b|x+\d+|\d+$)", name):
                who = name
                break
        if who:
            break
    return Parsed(
        amount=-value if is_out else value,
        description=who or ("Bank payment" if is_out else "Money received"),
        day=_find_date(text, today, day_first) or today,
        source="message",
    )


def quick(text, currency, today, day_first=True):
    """'250 chai', 'got 5000 from papa', 'yesterday 1,200 groceries', or a whole bank SMS."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return Parsed(problem="Type what you spent, like “250 lunch”.")
    sms = bank_message(text, currency, today, day_first)
    if sms:
        return sms
    day = today
    if re.search(r"\byesterday\b", text, re.I):
        before = re.search(r"\b(the )?day before yesterday\b", text, re.I)
        day = today - timedelta(days=2 if before else 1)
        text = re.sub(r"\b((the )?day before )?yesterday\b", "", text, flags=re.I)
    text = re.sub(r"\btoday\b", "", text, flags=re.I)
    found = money.find(text, currency)
    if not found:
        return Parsed(problem="I couldn't find an amount. Try something like “250 lunch”.")
    value, start, end = found
    if value is None or value > money.MAX // 10:
        return Parsed(problem="I couldn't read that amount. Check for an extra zero?")
    if not value:
        return Parsed(problem="The amount needs to be more than zero.")
    head = text[:start].rstrip()
    plus = head.endswith("+")
    rest = re.sub(r"\s+", " ", head.rstrip("+-") + " " + text[end:]).strip()
    got = plus or bool(re.search(r"\b(got|received|earned|salary|income|refund)\b", rest, re.I))
    rest = re.sub(r"(?i)^(i\s+)?(just\s+)?(spent|paid|bought|got|received|earned|for|on|to|at|from)\b", "", rest).strip()
    rest = re.sub(r"(?i)^(for|on|to|at|from)\b", "", rest).strip(" .,-")
    return Parsed(amount=value if got else -value, description=rest[:120] or ("Money in" if got else "Spending"), day=day)
