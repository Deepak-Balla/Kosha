"""Last month as a short story in plain words."""
from datetime import timedelta

from engine import dates
from engine.categories import CATEGORIES, SPEND


def months_available(s):
    if not s.txns:
        return []
    first, out, d = min(t.date for t in s.txns), [], s.today.replace(day=1)
    while d >= first.replace(day=1):
        out.append(d)
        d = dates.add_months(d, -1)
    return out


def tell(s, first_day):
    """-> dict for the template, or None if the month is empty."""
    m, this = s.money, s.month(first_day)
    if not this["rows"]:
        return None
    end = dates.add_months(first_day, 1) - timedelta(days=1)
    last_day = min(end, s.today)
    ongoing = last_day < end
    before = [s.month(dates.add_months(first_day, -i)) for i in (1, 2, 3)]
    earliest = min(t.date for t in s.txns)
    before = [b for i, b in enumerate(before, 1) if b["rows"] and dates.add_months(first_day, -i) >= earliest.replace(day=1)]
    kept = this["in"] - this["out"]

    ranked = sorted(this["spend"].items(), key=lambda kv: -kv[1])
    joy = sum(v for k, v in ranked if s.tastes.get(k) == "joy")
    dont_care = sum(v for k, v in ranked if s.tastes.get(k) == "indifferent")

    changes = []
    if before and not ongoing:
        for slug in set(this["spend"]) | {k for b in before for k in b["spend"]}:
            usual = sum(b["spend"].get(slug, 0) for b in before) // len(before)
            diff = this["spend"].get(slug, 0) - usual
            if abs(diff) >= max(this["out"] // 50, 1):
                changes.append((diff, CATEGORIES[slug]))
        changes.sort(key=lambda c: -abs(c[0]))
    spends = [t for t in this["rows"] if t.amount < 0 and t.category in SPEND]
    loose = [t for t in spends if t.category not in ("rent", "emi", "bills", "insurance", "subscriptions", "family")]
    biggest = min(loose, key=lambda t: t.amount, default=None)
    days = (last_day - first_day).days + 1
    quiet = days - len({t.date for t in spends})
    counts = {}
    for t in spends:
        counts[t.merchant] = counts.get(t.merchant, 0) + 1
    regular = max(counts.items(), key=lambda kv: kv[1], default=None)
    top = ranked[0][1] if ranked else 1
    moves = [v for v in s.user.moves.filter(answer="accepted", day__gte=first_day, day__lte=last_day)]
    return {
        "month": first_day, "ongoing": ongoing, "in": this["in"], "out": this["out"], "kept": kept,
        "opening": _opening(m, this, kept, ongoing),
        "bars": [{"cat": CATEGORIES[k], "amount": v, "width": max(2, round(v * 100 / top)), "feeling": s.tastes.get(k)} for k, v in ranked[:7]],
        "joy": joy, "dont_care": dont_care,
        "changes": [{"up": d > 0, "amount": abs(d), "cat": c} for d, c in changes[:3]],
        "biggest": biggest, "biggest_amount": -biggest.amount if biggest else 0, "quiet": quiet, "regular": regular if regular and regular[1] >= 4 else None,
        "moves": moves, "freed": sum(v.monthly for v in moves),
    }


def _opening(m, this, kept, ongoing):
    if ongoing:
        return f"So far, {m(this['in'])} came in and {m(this['out'])} went out."
    if not this["in"]:
        return f"{m(this['out'])} went out, and no income showed up this month."
    if kept < 0:
        return f"{m(this['in'])} came in, but {m(this['out'])} went out. That's {m(-kept)} more than you earned."
    if kept < this["in"] // 20:
        return f"{m(this['in'])} came in and nearly all of it went out again. You kept {m(kept)}."
    return f"{m(this['in'])} came in and {m(this['out'])} went out. You kept {m(kept)}. Well done."
