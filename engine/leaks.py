"""Money that slips away: doubles, price rises, fees, and things you may have forgotten."""
from collections import defaultdict
from dataclasses import dataclass

from . import packs


@dataclass
class Leak:
    key: str
    kind: str              # double · price · fees · forgotten · zombie
    title: str
    body: str
    monthly: int           # what fixing it frees up each month
    recurring_id: int | None = None
    sure: bool = True      # False = we need to ask first


def find(subs, fees_monthly, fee_count, money, loves=()):
    """subs: active subscriptions with id, name, monthly, first_monthly, times, protected, still_charging."""
    leaks, flagged = [], set()
    for s in subs:
        if s.still_charging:
            leaks.append(Leak(f"zombie:{s.id}", "zombie", f"{s.name} is still charging you",
                              f"You marked this as cancelled, but {money(s.monthly)} a month is still going out. Check it was cancelled inside {s.name} itself.",
                              s.monthly, s.id))
            flagged.add(s.id)
    groups = defaultdict(list)
    for s in subs:
        info = packs.SUBS.get(s.name)
        if info and s.id not in flagged:
            groups[info.group].append(s)
    for group, items in groups.items():
        if len(items) < 2:
            continue
        def loved(s):
            return s.protected or bool(set(packs.SUBS[s.name].tags) & set(loves))
        candidates = [s for s in items if not loved(s)]
        if not candidates:
            continue
        drop = max(candidates, key=lambda s: s.monthly)
        others = " and ".join(s.name for s in items if s is not drop)
        word = packs.SUB_GROUPS[group]
        leaks.append(Leak(f"double:{drop.id}", "double", f"You pay for {len(items)} {word} plans",
                          f"You have {others} as well as {drop.name}. Dropping {drop.name} frees {money(drop.monthly)} a month, which is {money(drop.monthly * 12)} a year.",
                          drop.monthly, drop.id))
        flagged.add(drop.id)
    for s in subs:
        if s.id in flagged or s.protected:
            continue
        rise = s.monthly - s.first_monthly
        if s.first_monthly and rise > s.first_monthly * 0.05:
            leaks.append(Leak(f"price:{s.id}", "price", f"{s.name} got more expensive",
                              f"It went from {money(s.first_monthly)} to {money(s.monthly)} a month. Is it still worth it to you?",
                              s.monthly, s.id, sure=False))
        elif s.times >= 3:
            leaks.append(Leak(f"forgotten:{s.id}", "forgotten", f"Do you still use {s.name}?",
                              f"It takes {money(s.monthly)} every month, so about {money(s.monthly * 12)} a year. If you love it, keep it and we won't ask again.",
                              s.monthly, s.id, sure=False))
    if fees_monthly:
        times = "once" if fee_count == 1 else f"{fee_count} times"
        leaks.append(Leak("fees", "fees", "Fees are nibbling at your money",
                          f"You were charged fees {times} in the last 3 months, about {money(fees_monthly)} a month. A reminder before due dates and using your own bank's ATM usually stops these.",
                          fees_monthly))
    return sorted(leaks, key=lambda l: (not l.sure, -l.monthly))
