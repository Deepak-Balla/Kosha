"""Try things out before they happen."""
from dataclasses import dataclass

from . import forecast as fc


@dataclass
class Verdict:
    answer: str              # yes · careful · not_yet
    before: object
    after: object
    drop_per_day: int
    months_to_save: int | None
    work_days: float | None


def afford(args, amount, day, leftover_monthly, monthly_income):
    """args: the keyword arguments of forecast.run for right now."""
    before = fc.run(**args)
    until = args["until"]
    if day >= until:
        # paid for after the next payday: it has to come out of what a normal month leaves
        after = before
        months_away = max(1, round((day - args["today"]).days / 30))
        room = max(0, before.end_balance - before.buffer) + leftover_monthly * months_away
        answer = "yes" if amount <= room * 0.6 else "careful" if amount <= room else "not_yet"
    else:
        after = fc.run(**{**args, "dues": args["dues"] + [fc.Due(day, -amount, "This purchase", "plan")]})
        if after.status == "short":
            answer = "not_yet"
        elif after.raw_per_day < args["pace"] * 0.8 or after.status == "tight":
            answer = "careful"
        else:
            answer = "yes"
    months = None
    if answer == "not_yet" and leftover_monthly > 0:
        months = -(-amount // leftover_monthly)
    work = round(amount / (monthly_income / 22), 1) if monthly_income else None
    return Verdict(answer, before, after, max(0, before.safe_per_day - after.safe_per_day), months, work)


@dataclass
class Runway:
    days_lean: int           # paying only must-pays
    days_usual: int          # living as you do now
    pot: int
    lean_monthly: int
    usual_monthly: int


def no_income(pot, lean_monthly, usual_monthly, still_coming=0):
    """If income stopped (or dropped to `still_coming`), how long would money last?"""
    def last(cost):
        gap = cost - still_coming
        if gap <= 0:
            return 9999
        return max(0, int(pot * 30 / gap))
    return Runway(last(lean_monthly), last(usual_monthly), pot, lean_monthly, usual_monthly)


@dataclass
class Shock:
    amount: int
    from_cushion: int
    from_savings: int
    from_everyday: int
    gap: int


def surprise_bill(amount, cushion, savings, spare):
    """Pay a sudden bill in the least painful order: cushion, idle savings, spare everyday money."""
    left = amount
    a = min(left, max(0, cushion)); left -= a
    b = min(left, max(0, savings)); left -= b
    c = min(left, max(0, spare)); left -= c
    return Shock(amount, a, b, c, left)


def goal_months(target, saved, monthly):
    left = max(0, target - saved)
    if not left:
        return 0
    return None if monthly <= 0 else -(-left // monthly)
