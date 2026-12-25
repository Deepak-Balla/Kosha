"""Warnings before something goes wrong, not after."""
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail

from engine.dates import day_name

from . import balance
from .models import Alert


def _add(user, key, tone, title, body="", link=""):
    alert, new = Alert.objects.get_or_create(user=user, key=key[:80], defaults=dict(tone=tone, title=title[:160], body=body, link=link))
    return alert if new else None


def check(s):
    """Look at today's picture and raise anything worth knowing. Safe to run as often as you like."""
    if not s.has_data:
        return []
    u, f, m, new = s.user, s.forecast, s.money, []
    if f.status == "short" and f.short_on != s.today:
        new.append(_add(u, f"short:{s.until}", "warn", f"At this pace your money runs out {s.runs_out}",
                        f"You'd be {m(f.short_by)} short, but there's still time to fix it. Your home screen has the easiest first step.", "/"))
    for due in f.dues:
        gap = (due.day - s.today).days
        if due.amount < 0 and gap in (1, 2) and -due.amount > s.free:
            new.append(_add(u, f"cover:{due.name[:40]}:{due.day}", "warn", f"{due.name} needs {m(-due.amount)} {day_name(due.day, s.today)}",
                            f"Your everyday money is at {m(s.free)}. Topping up now avoids a bounced payment and its fee.", "/money/regular/"))
    for r in s.subs:
        if r.still_charging:
            new.append(_add(u, f"zombie:{r.id}:{r.last_date}", "warn", f"{r.name} charged you again after you cancelled it",
                            "Check the cancellation went through, and ask for this one back.", "/plan/leaks/"))
        elif r.first_monthly and r.monthly > r.first_monthly * 1.05:
            new.append(_add(u, f"price:{r.id}:{r.amount}", "info", f"{r.name} now costs {m(r.monthly)} a month",
                            f"It was {m(r.first_monthly)} when it first showed up.", "/plan/leaks/"))
    for p in s.plans:
        days = (p.day - s.today).days
        if days <= 21:
            new.append(_add(u, f"plan:{p.id}", "info", f"{p.name} is {day_name(p.day, s.today)}", f"You planned {m(p.amount)} for it.", "/plan/calendar/"))
    old = max((a for a in balance.picture(s)["accounts"] if a.spendable and a.old), key=lambda a: a.age, default=None)
    if old:
        new.append(_add(u, f"balance:{old.id}:{s.today - timedelta(days=old.age)}", "info", f"Is {old.name} still right?",
                        f"You last checked its balance {old.checked}. A quick look keeps your forecast honest.", "/#balance"))
    if s.cushion_saved and s.cushion_saved >= s.monthly_needs:
        new.append(_add(u, "cushion:month", "good", "Your cushion now covers a full month", "If something goes wrong, you have time to think. That's a big deal.", "/plan/cushion/"))
    if s.today.day <= 5 and s.data_days > 35:
        new.append(_add(u, f"story:{s.today:%Y-%m}", "info", "Last month's story is ready", "A one-minute look at where your money went.", "/story/"))
    return [a for a in new if a]


def email(user):
    """Send unsent warnings in one message."""
    waiting = list(user.alerts.filter(emailed=False, tone="warn", read=False))
    if not waiting or not user.email_alerts or not user.email or user.is_demo:
        return 0
    lines = [f"Hi {user.first_name},", ""]
    for a in waiting:
        lines += [a.title, a.body, ""]
    lines += [f"Open Kosha: {settings.SITE_URL}", "", "You can switch these emails off under You > Reminders."]
    send_mail(waiting[0].title, "\n".join(lines), None, [user.email])
    user.alerts.filter(id__in=[a.id for a in waiting]).update(emailed=True)
    return len(waiting)
