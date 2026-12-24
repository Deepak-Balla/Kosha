"""Spot things that repeat: pay, bills, subscriptions, loan payments."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from . import packs
from .dates import add_months

CADENCES = {  # name: (shortest gap, longest gap, days, times a month)
    "weekly": (6, 8, 7, 52 / 12),
    "fortnightly": (13, 16, 14, 26 / 12),
    "monthly": (26, 35, 30, 1),
    "quarterly": (84, 98, 91, 1 / 3),
    "yearly": (350, 380, 365, 1 / 12),
}
CADENCE_WORDS = {
    "weekly": "every week", "fortnightly": "every two weeks", "monthly": "every month",
    "quarterly": "every 3 months", "yearly": "every year",
}
# Things you do often aren't bills, even when they line up neatly.
_EVERYDAY = {"eating_out", "groceries", "transport", "shopping", "cash", "other", "fun", "hobbies", "trips", "care", "gifts", "refund", "transfer", "fees", "health"}
_BILLISH = {"rent", "bills", "subscriptions", "emi", "insurance", "education", "family", "savings"}


@dataclass
class Repeat:
    merchant: str
    category: str
    kind: str            # income · bill · subscription · loan
    cadence: str
    amount: int          # signed, what to expect next time
    last_date: date
    next_date: date
    first_amount: int
    times: int
    day: int | None = None    # the day of the month it aims for, so the 31st survives February


def step(d, cadence, day=None, back=False):
    way = -1 if back else 1
    if cadence == "weekly":
        return d + timedelta(days=7 * way)
    if cadence == "fortnightly":
        return d + timedelta(days=14 * way)
    return add_months(d, {"monthly": 1, "quarterly": 3, "yearly": 12}[cadence] * way, day)


def per_month(amount, cadence):
    return round(amount * CADENCES[cadence][3])


def occurrences(next_date, cadence, start, end, day=None):
    """Every date it lands on in [start, end)."""
    d, out = next_date, []
    while d < start:
        d = step(d, cadence, day)
    while d < end:
        out.append(d)
        d = step(d, cadence, day)
    return out


def kind_of(category, merchant, amount):
    if amount > 0:
        return "income"
    if merchant in packs.SUBS or category == "subscriptions":
        return "subscription"
    return "loan" if category == "emi" else "bill"


def detect(txns, today):
    """txns: objects with date, amount, merchant, category. -> [Repeat]"""
    groups = defaultdict(list)
    for t in txns:
        if t.category == "fees":
            continue          # a late fee isn't part of the bill's rhythm
        groups[(t.merchant, t.amount > 0)].append(t)
    found = []
    for (merchant, incoming), items in groups.items():
        category = max(items, key=lambda t: t.date).category
        if category in _EVERYDAY and merchant not in packs.SUBS:
            continue
        by_day = {}
        for t in items:
            by_day[t.date] = by_day.get(t.date, 0) + t.amount
        days = sorted(by_day)
        known = category in _BILLISH or merchant in packs.SUBS
        if len(days) < (2 if known else 3):
            continue
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        mid = median(gaps)
        cadence = next((c for c, (lo, hi, *_) in CADENCES.items() if lo <= mid <= hi), None)
        if not cadence:
            continue
        lo, hi = CADENCES[cadence][:2]
        if sum(lo - 1 <= g <= hi + 2 for g in gaps) / len(gaps) < 0.7:
            continue
        amounts = [abs(by_day[d]) for d in days]
        typical = median(amounts[-4:])
        steady = sum(abs(a - typical) <= typical * (0.5 if known else 0.25) for a in amounts) / len(amounts)
        if steady < 0.7:
            continue
        last = days[-1]
        recent = [d.day for d in days[-4:]]
        # 31 Jan, 28 Feb, 31 Mar is a month-end bill, not one that wanders
        anchor = None if cadence in ("weekly", "fortnightly") else max(recent) if min(recent) >= 28 else int(median(recent))
        due = step(last, cadence, anchor)
        grace = {"weekly": 4, "fortnightly": 6}.get(cadence, 12)
        if (today - due).days > grace:
            continue  # it stopped
        # utilities wobble, so expect the recent middle; fixed charges repeat exactly
        latest = amounts[-1]
        same = abs(latest - typical) <= typical * 0.02
        expect = latest if same or category in ("subscriptions", "rent", "emi") else int(typical)
        sign = 1 if incoming else -1
        found.append(Repeat(
            merchant=merchant, category=category, kind=kind_of(category, merchant, sign),
            cadence=cadence, amount=sign * int(expect), last_date=last,
            next_date=due if due >= today else today + timedelta(days=1),
            first_amount=sign * amounts[0], times=len(days), day=anchor,
        ))
    return sorted(found, key=lambda r: r.next_date)
