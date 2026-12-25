from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.crypto import get_random_string, salted_hmac

from engine import dates, money, packs


class UserManager(BaseUserManager):
    def create_user(self, email=None, password=None, **extra):
        """Someone is known by an email address, a mobile number, or both."""
        if not email and not extra.get("phone"):
            raise ValueError("An email address or a mobile number is needed.")
        user = self.model(email=email.strip().lower() if email else None, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        if not email or not password:
            raise ValueError("Admins need an email address and a password.")
        extra.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **extra)

    def get_by_natural_key(self, email):
        return self.get(email=(email or "").strip().lower())


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True, null=True, blank=True)
    name = models.CharField(max_length=60, blank=True)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_demo = models.BooleanField(default=False)
    joined_at = models.DateTimeField(default=timezone.now)

    # ways in (people/doors.py)
    phone = models.CharField(max_length=20, unique=True, null=True, blank=True)          # +919876543210
    google_id = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)
    supabase_id = models.UUIDField(unique=True, null=True, blank=True, editable=False)
    email_verified = models.BooleanField(default=False)            # they typed or clicked something we sent there, or Google says so
    consent_at = models.DateTimeField(null=True, blank=True)
    session_salt = models.CharField(max_length=16, blank=True, editable=False)           # changing it signs every device out
    lock_pin = models.CharField(max_length=128, blank=True, editable=False)              # a fingerprint of the app lock PIN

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
        return self.email or self.phone or f"Person {self.pk}"

    def _get_session_auth_hash(self, secret=None):
        """Django compares this on every request, so a new password or a new salt signs other devices out."""
        return salted_hmac("django.contrib.auth.models.AbstractBaseUser.get_session_auth_hash", self.password + self.session_salt,
                           secret=secret, algorithm="sha256").hexdigest()

    def sign_out_everywhere(self, keep_device=None):
        """Every session ends, and so do alerts, except on the device in someone's hand."""
        self.session_salt = get_random_string(12)
        self.save(update_fields=["session_salt"])
        self.devices.exclude(pk=keep_device or 0).delete()

    def prove_email(self):
        """This person has just shown that the email address is theirs. If nobody ever had, the account could have been made by
        someone else using their address, so whatever could let that someone back in stops working. True if that changed anything."""
        if self.email_verified or not self.email:
            return False
        had = self.has_usable_password() or bool(self.phone or self.google_id or self.supabase_id)
        self.email_verified, self.phone, self.google_id, self.supabase_id, self.lock_pin = True, None, None, None, ""
        self.devices.all().delete()
        self.set_unusable_password()
        self.session_salt = get_random_string(12)
        self.save()
        return had

    @property
    def pack(self):
        return packs.get(self.country)

    def today(self):
        try:
            return datetime.now(ZoneInfo(self.timezone)).date()
        except (KeyError, ValueError):
            return timezone.now().date()

    def local_day(self, moment):
        """Which day a moment was, where they live."""
        try:
            return moment.astimezone(ZoneInfo(self.timezone)).date()
        except (KeyError, ValueError):
            return moment.date()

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


class Code(models.Model):
    """A one-time sign-in code. Only its fingerprint is kept."""
    target = models.CharField(max_length=260, primary_key=True)     # a fingerprint of the number or address, and of the browser that asked
    fingerprint = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    tries = models.PositiveSmallIntegerField(default=0)
