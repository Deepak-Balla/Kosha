from django.conf import settings
from django.db import models
from django.utils import timezone

from engine.categories import CHOICES
from ledger.models import Account

OWNER = dict(on_delete=models.CASCADE)


class Jar(models.Model):
    """Money with a job. It stays in your account; Kosha just stops counting it as spendable."""
    KINDS = [("cushion", "Cushion"), ("goal", "Goal")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="jars", **OWNER)
    kind = models.CharField(max_length=8, choices=KINDS, default="goal")
    name = models.CharField(max_length=60)
    icon = models.CharField(max_length=30, default="target")
    target = models.BigIntegerField(default=0)
    by_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["kind", "id"]

    def __str__(self):
        return self.name


class JarEntry(models.Model):
    jar = models.ForeignKey(Jar, related_name="entries", **OWNER)
    account = models.ForeignKey(Account, related_name="jar_entries", **OWNER)   # where this money really sits
    amount = models.BigIntegerField()
    day = models.DateField()

    class Meta:
        ordering = ["-day", "-id"]


class Debt(models.Model):
    KINDS = [("card", "Credit card"), ("bnpl", "Buy now, pay later"), ("personal", "Personal loan"), ("app", "Loan app"),
             ("vehicle", "Vehicle loan"), ("education", "Student loan"), ("home", "Home loan"), ("family", "Friend or family"), ("other", "Something else")]
    ICONS = {"card": "credit-card", "bnpl": "shopping-bag", "vehicle": "bike", "education": "graduation-cap", "home": "house", "family": "users"}
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="debts", **OWNER)
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=10, choices=KINDS, default="card")
    balance = models.BigIntegerField()
    start_balance = models.BigIntegerField()
    rate = models.PositiveIntegerField(default=0)          # yearly, basis points
    payment = models.BigIntegerField(default=0)            # monthly
    due_day = models.PositiveSmallIntegerField(default=5)
    # when the statement already shows this payment as a repeating one, we don't count it twice
    recurring = models.ForeignKey("ledger.Recurring", null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-rate", "id"]

    def __str__(self):
        return self.name

    @property
    def icon(self):
        return self.ICONS.get(self.kind, "landmark")


class Plan(models.Model):
    """A one-off cost we can see coming: Diwali, a wedding, school fees."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="plans", **OWNER)
    name = models.CharField(max_length=60)
    icon = models.CharField(max_length=30, default="calendar-heart")
    day = models.DateField()
    amount = models.BigIntegerField()                      # positive
    paid = models.BooleanField(default=False)
    jar = models.ForeignKey(Jar, null=True, blank=True, on_delete=models.SET_NULL)   # money being set aside for it

    class Meta:
        ordering = ["day", "id"]


class Taste(models.Model):
    FEELINGS = [("joy", "Love it"), ("neutral", "It's fine"), ("indifferent", "Don't care")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="tastes", **OWNER)
    category = models.CharField(max_length=20, choices=CHOICES)
    feeling = models.CharField(max_length=12, choices=FEELINGS, default="neutral")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "category"], name="one_taste_per_category")]


class Move(models.Model):
    """A suggestion someone answered. This is how Kosha learns."""
    ANSWERS = [("accepted", "Did it"), ("later", "Not now"), ("dismissed", "Not for me"), ("protected", "I love this")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="moves", **OWNER)
    key = models.CharField(max_length=80)
    kind = models.CharField(max_length=30)
    floor = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=200)
    answer = models.CharField(max_length=10, choices=ANSWERS)
    monthly = models.BigIntegerField(default=0)            # money freed each month, if any
    day = models.DateField()

    class Meta:
        ordering = ["-id"]


class Alert(models.Model):
    TONES = [("warn", "Heads up"), ("info", "Good to know"), ("good", "Good news")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="alerts", **OWNER)
    key = models.CharField(max_length=80)                  # one alert per thing per period
    tone = models.CharField(max_length=5, choices=TONES, default="info")
    title = models.CharField(max_length=160)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read = models.BooleanField(default=False)
    emailed = models.BooleanField(default=False)
    pushed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["user", "key"], name="one_alert_per_key")]


class ChatMessage(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="chat", **OWNER)
    mine = models.BooleanField()                           # True = the person, False = Kosha
    text = models.TextField()
    by_ai = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class PushSubscription(models.Model):
    """A phone or browser that asked for alerts. The three texts are what the browser gave us."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="devices", **OWNER)
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
