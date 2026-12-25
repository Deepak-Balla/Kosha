"""Background jobs, run by the Celery worker."""
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from celery import shared_task
from django.utils import timezone

from ledger.services import refresh_recurring
from people.models import User

from . import alerts, devices
from .snapshot import Snapshot

log = logging.getLogger("kosha")
MORNING = 8     # local time


@shared_task
def morning_check():
    """Runs hourly; looks after each person once a day, when it's morning where they are."""
    people = User.objects.filter(is_active=True, is_demo=False, onboarded_at__isnull=False)
    for user in people.iterator():
        now = datetime.now(ZoneInfo(user.timezone))
        if now.hour >= MORNING and user.last_checked != now.date():
            look_after.delay(user.id)


@shared_task
def look_after(user_id):
    user = User.objects.filter(id=user_id).first()
    if not user or user.last_checked == user.today():
        return
    try:
        refresh_recurring(user)
        alerts.check(Snapshot(user))
        alerts.email(user)
        devices.tell(user)
    except Exception:
        log.exception("Morning check failed for user %s", user_id)   # one person's problem must not stop the rest
        return
    User.objects.filter(id=user_id).update(last_checked=user.today())


@shared_task
def clear_old_demos():
    User.objects.filter(is_demo=True, joined_at__lt=timezone.now() - timedelta(days=1)).delete()
