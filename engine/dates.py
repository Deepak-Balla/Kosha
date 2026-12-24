"""Paydays, months and how people talk about time."""
import calendar
from datetime import date, timedelta

RHYTHMS = [
    ("monthly", "Once a month"),
    ("semimonthly", "Twice a month"),
    ("fortnightly", "Every two weeks"),
    ("weekly", "Every week"),
    ("irregular", "It changes / I'm self-employed"),
]
PAYS_PER_YEAR = {"monthly": 12, "semimonthly": 24, "fortnightly": 26, "weekly": 52, "irregular": 12}
LAST_DAY = 31  # "last day of the month" is stored as 31 and clamped


def clamp_day(year, month, day):
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def add_months(d, n, day=None):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return clamp_day(y, m + 1, day or d.day)


def month_start(d):
    return d.replace(day=1)


def next_payday(rhythm, today, day=1, anchor=None):
    """The first payday strictly after today. None when income is irregular."""
    if rhythm == "monthly":
        this = clamp_day(today.year, today.month, day)
        return this if this > today else add_months(this, 1, day)
    if rhythm == "semimonthly":
        for d in (clamp_day(today.year, today.month, 15), clamp_day(today.year, today.month, 31)):
            if d > today:
                return d
        return add_months(today.replace(day=1), 1, 15)
    if rhythm in ("weekly", "fortnightly"):
        step = 7 if rhythm == "weekly" else 14
        anchor = anchor or today
        return today + timedelta(days=step - (today - anchor).days % step)
    return None


def last_payday(rhythm, today, day=1, anchor=None):
    """The most recent payday on or before today."""
    if rhythm == "monthly":
        this = clamp_day(today.year, today.month, day)
        return this if this <= today else add_months(this, -1, day)
    if rhythm == "semimonthly":
        for d in (clamp_day(today.year, today.month, 31), clamp_day(today.year, today.month, 15)):
            if d <= today:
                return d
        return today.replace(day=1) - timedelta(days=1)
    if rhythm in ("weekly", "fortnightly"):
        step = 7 if rhythm == "weekly" else 14
        return today - timedelta(days=(today - (anchor or today)).days % step)
    return None


def ordinal(n):
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def day_name(d, today=None):
    """'today', 'tomorrow', 'Friday 1 Jan'."""
    if today:
        gap = (d - today).days
        if gap == 0:
            return "today"
        if gap == 1:
            return "tomorrow"
    return f"{d:%A} {d.day} {d:%b}"


def short_date(d):
    return f"{d.day} {d:%b}"


def span(months):
    """14 -> '1 year 2 months'."""
    years, rest = divmod(int(months), 12)
    parts = []
    if years:
        parts.append(f"{years} year{'s' if years != 1 else ''}")
    if rest or not parts:
        parts.append(f"{rest} month{'s' if rest != 1 else ''}")
    return " ".join(parts)


def cover(days):
    """How long money lasts, in words: 23 -> '3 weeks'."""
    days = int(days)
    if days < 14:
        return f"{days} day{'s' if days != 1 else ''}"
    if days < 60:
        return f"{days // 7} weeks"
    return f"{days // 30} months"
