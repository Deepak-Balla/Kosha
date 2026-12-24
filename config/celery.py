import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("kosha")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.conf.beat_schedule = {
    # Hourly, because "morning" happens at a different hour in every country.
    "morning-check": {"task": "companion.tasks.morning_check", "schedule": crontab(minute=5)},
    "clear-old-demos": {"task": "companion.tasks.clear_old_demos", "schedule": crontab(hour=3, minute=30)},
}
