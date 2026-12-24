from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from engine import dates, money, packs


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("An email address is needed.")
        user = self.model(email=email.strip().lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **extra)

    def get_by_natural_key(self, email):
        return self.get(email=(email or "").strip().lower())


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=60, blank=True)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_demo = models.BooleanField(default=False)
    joined_at = models.DateTimeField(default=timezone.now)

    # where they live
    country = models.CharField(max_length=2, default="IN", choices=[(p.code, p.name) for p in packs.PACKS.values()])
    currency = models.CharField(max_length=3, default="INR", choices=[(c, c) for c in money.CURRENCIES])
    timezone = models.CharField(max_length=50, default="Asia/Kolkata")

    # their rhythm
    pay_rhythm = models.CharField(max_length=12, default="monthly", choices=dates.RHYTHMS)
    payday_day = models.PositiveSmallIntegerField(default=1)       # 31 = last day of the month
    payday_anchor = models.DateField(null=True, blank=True)        # any real payday, for weekly / two-weekly pay
    pay_amount = models.BigIntegerField(default=0)                 # each payday; for irregular income, a usual month
    weekly_spend = models.BigIntegerField(default=0)               # their own guess, used until we have real data

    # what matters to them
    loves = models.JSONField(default=list, blank=True)
    onboarded_at = models.DateTimeField(null=True, blank=True)

    # choices
    email_alerts = models.BooleanField(default=True)
    ai_allowed = models.BooleanField(default=False)
    last_checked = models.DateField(null=True, blank=True)         # last morning check

    objects = UserManager()
    USERNAME_FIELD = "email"

    def __str__(self):
        return self.email

    @property
    def pack(self):
        return packs.get(self.country)

    def today(self):
        try:
            return datetime.now(ZoneInfo(self.timezone)).date()
        except (KeyError, ValueError):
            return timezone.now().date()

    def money(self, minor, exact=False):
        return money.fmt(minor, self.currency, exact)

    @property
    def first_name(self):
        return self.name.split()[0] if self.name.strip() else "there"

    @property
    def irregular(self):
        return self.pay_rhythm == "irregular"

    @property
    def monthly_income(self):
        """What they told us they earn in a month."""
        return self.pay_amount * dates.PAYS_PER_YEAR[self.pay_rhythm] // 12

    @property
    def love_tags(self):
        from engine.categories import LOVES
        tags = set()
        for slug in self.loves:
            if slug in LOVES:
                tags.update(LOVES[slug][3])
        return tags
