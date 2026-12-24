"""The forecast engine: will the money last until payday, and what is safe to spend today?

How safe-to-spend works (the full spec is in docs/HOW-THE-NUMBERS-WORK.md):

    money you can use   = everyday accounts − money set aside in jars
    still to come out   = bills, loan payments and plans due before payday
    safety buffer       = a small amount kept back so you never land on zero
    safe per day        = (money you can use − still to come out − buffer) ÷ days left

What was already spent today is added back before dividing, then taken off today's number.
So buying a coffee lowers *today* by exactly one coffee, and tomorrow doesn't jump around.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import quantiles


@dataclass
class Due:
    """Money expected to move on a known day. Negative = going out."""
    day: date
    amount: int
    name: str
    kind: str = "bill"       # bill · subscription · loan · plan · income
    ref: int | None = None


@dataclass
class Day:
    day: date
    balance: int
    dues: list = field(default_factory=list)


@dataclass
class Forecast:
    today: date
    until: date                # payday (its income is not counted)
    days_left: int
    free: int                  # usable now
    committed: int             # still to come out, positive
    incoming: int              # expected in before payday
    buffer: int
    pace: int                  # usual everyday spending per day
    spent_today: int
    safe_per_day: int
    safe_today: int            # what is left of today's amount (may be negative)
    raw_per_day: int           # before the comfort cap
    even_per_day: int          # if every rupee due before payday were already here
    pinch: date | None         # money is tight until something arrives on this day
    end_balance: int           # at the usual pace, just before payday
    low_balance: int
    low_day: date
    short_on: date | None
    short_by: int
    status: str                # ok · tight · short
    days: list
    dues: list

    @property
    def capped(self):
        return self.raw_per_day > self.safe_per_day

    @property
    def spare(self):
        """Likely left over on payday, beyond the buffer."""
        return max(0, self.end_balance - self.buffer)


def daily_pace(txns, today, needs_days=14, window=60, fallback=0):
    """Usual everyday spending per day, with one-off splurges tamed.

    txns: everyday spending only (positive amounts), as (date, amount).
    """
    start = today - timedelta(days=window)
    recent = [(d, a) for d, a in txns if start <= d < today]
    if not recent:
        return fallback
    first = min(d for d, _ in recent)
    span = (today - first).days
    by_day = defaultdict(int)
    for d, a in recent:
        by_day[d] += a
    totals = [by_day.get(first + timedelta(days=i), 0) for i in range(span)]
    if span < needs_days:
        if not fallback:
            return sum(totals) // max(span, 7)
        weight = span / needs_days
        return round(fallback * (1 - weight) + sum(totals) / max(span, 1) * weight)
    # a wedding outfit shouldn't raise next week's forecast: cap days at the 95th percentile
    cap = quantiles(totals, n=20)[-1]
    return round(sum(min(t, cap) for t in totals) / span)


def run(today, until, free, dues, pace, spent_today=0, daily_income=0, usual_income=0, cap=True):
    """Walk day by day to payday."""
    days_left = max(1, (until - today).days)
    window = sorted((d for d in dues if today <= d.day < until), key=lambda d: (d.day, -d.amount))
    committed = -sum(d.amount for d in window if d.amount < 0)
    incoming = sum(d.amount for d in window if d.amount > 0) + daily_income * (days_left - 1)
    buffer = max(0, min(usual_income // 20, free // 10))

    # --- safe to spend
    pot = free + spent_today + incoming - committed - buffer
    even = max(0, pot // days_left)
    # You can't spend money that hasn't arrived: the daily amount has to hold up on every day on the way.
    raw, pinch, so_far = even, None, free + spent_today - buffer
    for i in range(days_left):
        d = today + timedelta(days=i)
        so_far += sum(x.amount for x in window if x.day == d) + (daily_income if i else 0)
        if max(0, so_far // (i + 1)) < raw:
            raw, pinch = max(0, so_far // (i + 1)), d + timedelta(days=1)
    safe = raw
    if cap and pace:
        # Plenty in the bank is not a reason to spend it. Stay near normal; the rest can climb a floor.
        safe = min(raw, pace * 3 // 2)
    # --- walk forward at the usual pace
    balance, low, low_day, short_on = free, free, today, None
    days = []
    for i in range(days_left):
        d = today + timedelta(days=i)
        todays = [x for x in window if x.day == d]
        balance += (daily_income if i else 0) + sum(x.amount for x in todays)
        balance -= max(0, pace - spent_today) if i == 0 else pace
        days.append(Day(d, balance, todays))
        if balance < low:
            low, low_day = balance, d
        if balance < 0 and short_on is None:
            short_on = d
    end = balance
    short_by = -min(low, 0)
    if short_on:
        status = "short"
    elif end < max(buffer, pace * 2):
        status = "tight"
    else:
        status = "ok"
    return Forecast(
        today=today, until=until, days_left=days_left, free=free, committed=committed, incoming=incoming,
        buffer=buffer, pace=pace, spent_today=spent_today, safe_per_day=safe, safe_today=safe - spent_today,
        raw_per_day=raw, even_per_day=even, pinch=pinch, end_balance=end, low_balance=low, low_day=low_day, short_on=short_on,
        short_by=short_by, status=status, days=days, dues=window,
    )


def steady_income(incomes, today, weeks=12):
    """For people whose income jumps around: a careful weekly figure.

    Averages the recent weeks after setting the best quarter of them aside, so one great week
    doesn't promise a great month. incomes: (date, positive amount).
    """
    if not incomes:
        return 0
    first = min(d for d, _ in incomes)
    n = min(weeks, max(1, ((today - first).days + 6) // 7))
    buckets = [0] * n
    for d, a in incomes:
        i = (today - d).days // 7
        if 0 <= i < n:
            buckets[i] += a
    keep = sorted(buckets)[: max(1, n - n // 4)]
    return sum(keep) // len(keep)
