from django.conf import settings
from django.db import models
from django.utils import timezone

from engine.categories import CATEGORIES, CHOICES

OWNER = dict(on_delete=models.CASCADE)


class Account(models.Model):
    KINDS = [
        ("everyday", "Everyday account"),
        ("cash", "Cash"),
        ("wallet", "Wallet or UPI Lite"),
        ("savings", "Savings (I don't touch it)"),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="accounts", **OWNER)
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=10, choices=KINDS, default="everyday")
    # balance = opening + every transaction. Correcting a balance only ever moves `opening`.
    opening = models.BigIntegerField(default=0)
    checked_at = models.DateTimeField(null=True, blank=True, default=timezone.now)     # when someone last said the balance is right

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name

    @property
    def spendable(self):
        return self.kind != "savings"

    @property
    def balance(self):
        if not hasattr(self, "_balance"):
            self._balance = self.opening + (self.transactions.aggregate(s=models.Sum("amount"))["s"] or 0)
        return self._balance

    def keep_balance(self, value):
        """Hold the balance steady while payments are added or removed underneath it."""
        self.opening = value - (self.transactions.aggregate(s=models.Sum("amount"))["s"] or 0)
        self.save(update_fields=["opening"])
        self._balance = value

    def set_balance(self, value):
        """The person (or their statement) says what is really there. That replaces anything older statements said."""
        self.uploads.update(shift=0)
        self.keep_balance(value)
        self.still_right()

    def still_right(self):
        self.checked_at = timezone.now()
        self.save(update_fields=["checked_at"])


class Upload(models.Model):
    """A statement someone added. Kept so it can be undone; the file itself is never stored."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="uploads", **OWNER)
    account = models.ForeignKey(Account, related_name="uploads", **OWNER)
    filename = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    rows = models.JSONField(default=list)              # waiting to be confirmed; emptied afterwards
    closing = models.BigIntegerField(null=True)        # last balance printed on the statement
    confirmed = models.BooleanField(default=False)
    shift = models.BigIntegerField(default=0)          # how far this statement moved the balance; undo takes it back


class Recurring(models.Model):
    KINDS = [("income", "Money in"), ("bill", "Bill"), ("subscription", "Subscription"), ("loan", "Loan payment")]
    CADENCES = [("weekly", "Every week"), ("fortnightly", "Every two weeks"), ("monthly", "Every month"),
                ("quarterly", "Every 3 months"), ("yearly", "Every year")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="recurring", **OWNER)
    name = models.CharField(max_length=80)
    category = models.CharField(max_length=20, choices=CHOICES, default="bills")
    kind = models.CharField(max_length=12, choices=KINDS, default="bill")
    cadence = models.CharField(max_length=12, choices=CADENCES, default="monthly")
    amount = models.BigIntegerField()                   # signed
    first_amount = models.BigIntegerField(default=0)
    times = models.PositiveIntegerField(default=0)
    next_date = models.DateField()
    day = models.PositiveSmallIntegerField(null=True, blank=True)   # day of the month it aims for (31 stays 31 after February)
    last_date = models.DateField(null=True, blank=True)
    by_hand = models.BooleanField(default=False)        # typed in or corrected: detection won't overwrite it
    protected = models.BooleanField(default=False)      # "I love this, leave it alone"
    cancelled_on = models.DateField(null=True, blank=True)
    ignored = models.BooleanField(default=False)        # "not a regular payment": remembered, so it isn't found again

    class Meta:
        ordering = ["next_date", "id"]
        constraints = [models.UniqueConstraint(fields=["user", "name", "kind"], name="one_recurring_per_name")]

    def __str__(self):
        return self.name

    @property
    def monthly(self):
        from engine.recurring import per_month
        return per_month(abs(self.amount), self.cadence)

    @property
    def first_monthly(self):
        from engine.recurring import per_month
        return per_month(abs(self.first_amount), self.cadence)

    @property
    def still_charging(self):
        return bool(self.cancelled_on and self.last_date and self.last_date > self.cancelled_on)

    @property
    def icon(self):
        return CATEGORIES[self.category].icon


class Transaction(models.Model):
    SOURCES = [("manual", "Typed in"), ("message", "Bank message"), ("statement", "Statement"), ("demo", "Sample")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="transactions", **OWNER)
    account = models.ForeignKey(Account, related_name="transactions", **OWNER)
    upload = models.ForeignKey(Upload, null=True, blank=True, related_name="transactions", on_delete=models.CASCADE)
    date = models.DateField()
    amount = models.BigIntegerField()                   # smallest unit; negative = money out
    description = models.CharField(max_length=250)
    merchant = models.CharField(max_length=80)
    category = models.CharField(max_length=20, choices=CHOICES, default="other")
    source = models.CharField(max_length=10, choices=SOURCES, default="manual")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["user", "-date"]), models.Index(fields=["user", "merchant"])]

    def __str__(self):
        return f"{self.date} {self.merchant} {self.amount}"

    @property
    def cat(self):
        return CATEGORIES[self.category]


class MerchantRule(models.Model):
    """'Raju Tea Stall is Eating out'. Learned whenever someone corrects a category."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="rules", **OWNER)
    merchant = models.CharField(max_length=80)           # lower case
    category = models.CharField(max_length=20, choices=CHOICES)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "merchant"], name="one_rule_per_merchant")]
