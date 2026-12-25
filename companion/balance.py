"""How much do I have? Everything the balance card, the pill at the top and the little widget show."""
from datetime import timedelta

from django.db.models import Sum

from engine import dates

OLD = 14        # days after which a balance deserves another look


def purse(user):
    """The quick version, for the top of every page: one query."""
    accounts = list(user.accounts.annotate(moved=Sum("transactions__amount")))
    for a in accounts:
        a._balance = a.opening + (a.moved or 0)
    return {"accounts": accounts, "everyday": sum(a.balance for a in accounts if a.spendable), "savings": sum(a.balance for a in accounts if not a.spendable),
            "has_savings": any(not a.spendable for a in accounts)}


def _checked_on(user, account):
    at = account.checked_at or user.onboarded_at or user.joined_at
    return user.local_day(at)


def picture(s):
    """The whole story, from a Snapshot."""
    days = s.balance_days(30)
    spendable = [a for a in s.accounts if a.spendable]
    for a in s.accounts:
        a.age = max(0, (s.today - _checked_on(s.user, a)).days)
        a.checked = "today" if a.age == 0 else "yesterday" if a.age == 1 else f"{a.age} days ago"
        a.old = a.age >= OLD
    oldest = max(spendable, key=lambda a: a.age, default=None)
    week_ago = days[-8][1] if len(days) >= 8 else None
    bills = [d for d in s.dues_until(s.today + timedelta(days=21)) if d.amount < 0]
    return {"everyday": s.everyday, "savings": s.savings, "has_savings": any(not a.spendable for a in s.accounts), "set_aside": s.set_aside, "accounts": s.accounts,
            "days": days, "change": s.everyday - week_ago if week_ago is not None else None, "oldest": oldest, "main": s.main_account,
            "next": bills[0] if bills else None, "next_when": dates.day_name(bills[0].day, s.today) if bills else ""}
