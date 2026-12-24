"""The floor engine: five money floors, worked on from the bottom up."""
from dataclasses import dataclass


@dataclass
class Floor:
    n: int
    slug: str
    name: str
    question: str
    healthy: bool
    progress: float        # 0..1, how lit up this floor is
    line: str              # where you stand, in one sentence
    state: str = "later"   # done · now · later


NAMES = {
    1: ("payday", "Make it to payday", "Will I run out this month?"),
    2: ("cushion", "Build a cushion", "What if something goes wrong?"),
    3: ("debts", "Escape debt", "How do I get out of this?"),
    4: ("leaks", "Stop leaks", "Where is money slipping away?"),
    5: ("goals", "Grow", "Where should my savings go?"),
}


def assess(*, forecast, low_months, cycles, cushion, monthly_needs, pricey_owed, pricey_start,
           any_debt, leak_monthly, plugged_monthly, goals_saved, goals_target, has_data, money, cover):
    """Return the five floors. The current one is the lowest that isn't healthy yet."""
    floors = []

    def add(n, healthy, progress, line):
        slug, name, question = NAMES[n]
        floors.append(Floor(n, slug, name, question, healthy, 1.0 if healthy else max(0.0, min(0.95, progress)), line))

    # 1. Payday
    if not has_data:
        add(1, False, 0.1, "Tell Kosha a little more and this floor lights up.")
    elif forecast.status == "short":
        add(1, False, 0.25, f"At your usual pace you'd be {money(forecast.short_by)} short before payday.")
    elif low_months >= 2:
        add(1, False, 0.6, f"You're fine this time, but money ran very low before {low_months} of your last {cycles} paydays.")
    elif forecast.status == "tight":
        add(1, True, 1, "You'll make it to payday, with just a little to spare.")
    else:
        add(1, True, 1, f"You'll reach payday with about {money(forecast.end_balance)} left.")

    # 2. Cushion
    months = cushion / monthly_needs if monthly_needs else 0
    if cushion <= 0:
        line = "No cushion yet. Even a small one changes how a bad week feels."
    else:
        line = f"Your cushion covers {cover(months * 30)} of must-pay costs."
    add(2, months >= 1, months, line)

    # 3. Debt
    if pricey_owed:
        done = 1 - pricey_owed / pricey_start if pricey_start else 0
        add(3, False, max(0.08, done), f"You owe {money(pricey_owed)} at rates that hurt.")
    else:
        add(3, True, 1, "No expensive debt. The loans you have are at gentle rates." if any_debt else "No debt here. Nothing to escape from.")

    # 4. Leaks
    if leak_monthly:
        add(4, False, plugged_monthly / (plugged_monthly + leak_monthly) if plugged_monthly else 0.15,
            f"About {money(leak_monthly)} a month is slipping away.")
    elif not has_data:
        add(4, False, 0.1, "Add a statement and Kosha will look for leaks.")
    else:
        add(4, True, 1, f"All tight. You've freed up {money(plugged_monthly)} a month." if plugged_monthly else "No leaks found.")

    # 5. Grow: a floor you live on, never "finished"
    if goals_target:
        add(5, False, max(0.1, goals_saved / goals_target), f"{money(goals_saved)} saved towards {money(goals_target)} of goals.")
    else:
        add(5, False, 0, "Give your money something to look forward to.")

    current = next((f for f in floors if not f.healthy), floors[-1])
    for f in floors:
        f.state = "now" if f is current else "done" if f.healthy else "later"
    return floors, current
