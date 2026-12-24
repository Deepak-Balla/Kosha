"""The debt map: true cost, payoff order, and the minimum-payment trap."""
from dataclasses import dataclass

MAX_MONTHS = 600


@dataclass
class Owed:
    id: int
    name: str
    balance: int
    rate: int       # yearly, in basis points (4200 = 42%)
    payment: int    # paid each month now


@dataclass
class Payoff:
    months: int | None      # None = never at this rate
    interest: int


def monthly_interest(balance, rate):
    return round(balance * rate / 120_000)


def payoff(balance, rate, payment):
    """Pay the same amount every month."""
    months = interest = 0
    while balance > 0:
        cost = monthly_interest(balance, rate)
        if payment <= cost or months >= MAX_MONTHS:
            return Payoff(None, interest)
        interest += cost
        balance = balance + cost - payment
        months += 1
    return Payoff(months, interest)


def card_minimum(balance, rate, rule, base):
    """The smallest payment a card asks for. rule = (percent bp, plus interest?, floor in whole units)."""
    percent, plus_interest, floor = rule
    due = round(balance * percent / 10_000) + (monthly_interest(balance, rate) if plus_interest else 0)
    return min(balance + monthly_interest(balance, rate), max(due, floor * base))


def minimum_trap(balance, rate, rule, base):
    """What happens if you only ever pay the shrinking minimum."""
    months = interest = 0
    while balance > 0:
        if months >= MAX_MONTHS:
            return Payoff(None, interest)
        cost = monthly_interest(balance, rate)
        pay = card_minimum(balance, rate, rule, base)
        if pay <= cost:
            return Payoff(None, interest)
        interest += cost
        balance = balance + cost - pay
        months += 1
    return Payoff(months, interest)


def order(debts, how="save_most"):
    """save_most = highest rate first (cheapest). quick_win = smallest balance first (motivating)."""
    if how == "quick_win":
        return sorted(debts, key=lambda d: (d.balance, -d.rate))
    return sorted(debts, key=lambda d: (-d.rate, d.balance))


def plan(debts, extra=0, how="save_most"):
    """Pay every monthly amount, put `extra` and every freed-up payment on the first debt in line.

    -> dict(months, interest, finished={id: month}, order=[ids]) ; months None if it never ends.
    """
    line = order([d for d in debts if d.balance > 0], how)
    left = {d.id: d.balance for d in line}
    pot = sum(d.payment for d in line) + extra
    finished, interest, month = {}, 0, 0
    while any(left.values()):
        month += 1
        if month > MAX_MONTHS:
            return {"months": None, "interest": interest, "finished": finished, "order": [d.id for d in line]}
        before = sum(left.values())
        for d in line:
            if left[d.id]:
                cost = monthly_interest(left[d.id], d.rate)
                left[d.id] += cost
                interest += cost
        budget = pot
        for d in line:                       # everyone gets their usual payment
            pay = min(d.payment, left[d.id], budget)
            left[d.id] -= pay
            budget -= pay
        for d in line:                       # the rest attacks the first in line
            pay = min(budget, left[d.id])
            left[d.id] -= pay
            budget -= pay
        for d in line:
            if left[d.id] == 0 and d.id not in finished:
                finished[d.id] = month
        if sum(left.values()) >= before:
            return {"months": None, "interest": interest, "finished": finished, "order": [d.id for d in line]}
    return {"months": month, "interest": interest, "finished": finished, "order": [d.id for d in line]}


def in_words(rate):
    """4200 -> '₹42 a year for every ₹100' needs no currency: '42 for every 100 owed'."""
    whole = rate / 100
    return f"{whole:g}"
