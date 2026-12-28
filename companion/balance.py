"""How much do I have? Everything the balance card, the pill at the top and the little widget show.

Money in jars (the cushion and goals) stays in the bank, but it has a job. So every account has three figures:
    .balance   what the bank app shows
    .aside     the part of it that jars have claimed
    .free      what's left to use. This is the one people see first, on every page
"""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Sum

from engine import dates

from .models import JarEntry

OLD = 14        # days after which a balance deserves another look


def accounts(user):
    """Every account, with the three figures worked out. Two queries."""
    kept = defaultdict(int)
    for account_id, kind, n in JarEntry.objects.filter(jar__user=user).order_by().values_list("account_id", "jar__kind").annotate(Sum("amount")):
        kept[account_id, kind] += n
    rows = list(user.accounts.annotate(moved=Sum("transactions__amount")))
    for a in rows:
        a._balance = a.opening + (a.moved or 0)
        a.in_cushion, a.in_goals = kept[a.id, "cushion"], kept[a.id, "goal"]
        a.aside = a.in_cushion + a.in_goals
        a.free = a._balance - a.aside
    return rows


def totals(rows):
    return {"accounts": rows, "free": sum(a.free for a in rows if a.spendable), "savings": sum(a.free for a in rows if not a.spendable),
            "usable": sum(a.free for a in rows), "has_savings": any(not a.spendable for a in rows), "bank": sum(a.balance for a in rows),
            "cushion": sum(a.in_cushion for a in rows), "goals": sum(a.in_goals for a in rows), "aside": sum(a.aside for a in rows)}


def purse(user):
    """The quick version, for the top of every page."""
    return totals(accounts(user))


def _checked_on(user, account):
    at = account.checked_at or user.onboarded_at or user.joined_at
    return user.local_day(at)


def _free_days(s, days):
    """The same days, without the money that was set aside at the time."""
    spend, by_day = {a.id for a in s.accounts if a.spendable}, defaultdict(int)
    for jar in s.jars:
        for e in jar.entries.all():
            if e.account_id in spend:
                by_day[e.day] += e.amount
    out, aside = [], s.set_aside
    for day, left in reversed(days):
        out.append((day, left - aside))
        aside -= by_day.get(day, 0)
    return out[::-1]


def picture(s):
    """The whole story, from a Snapshot."""
    days = _free_days(s, s.balance_days(30))
    spendable = [a for a in s.accounts if a.spendable]
    for a in s.accounts:
        a.age = max(0, (s.today - _checked_on(s.user, a)).days)
        a.checked = "today" if a.age == 0 else "yesterday" if a.age == 1 else f"{a.age} days ago"
        a.old = a.age >= OLD
    oldest = max(spendable, key=lambda a: a.age, default=None)
    week_ago = days[-8][1] if len(days) >= 8 else None
    bills = [d for d in s.dues_until(s.today + timedelta(days=21)) if d.amount < 0]
    return {**totals(s.accounts), "days": days, "change": s.free - week_ago if week_ago is not None else None, "oldest": oldest, "main": s.main_account,
            "next": bills[0] if bills else None, "next_when": dates.day_name(bills[0].day, s.today) if bills else ""}
