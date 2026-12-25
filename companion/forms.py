"""Form pieces shared by every page."""
from django import forms

from engine import money
from engine.categories import CHOICES
from engine.dates import RHYTHMS
from ledger.models import Account, Recurring

from .models import Debt

BIGGEST = 10 ** 14
ICONS = [("target", "Something else"), ("bike", "Bike"), ("car", "Car"), ("plane", "Trip"), ("house", "Home"), ("graduation-cap", "Course"),
         ("smartphone", "Phone"), ("laptop", "Laptop"), ("heart", "Wedding"), ("baby", "Baby"), ("gift", "Gift"), ("trophy", "Hobby")]


class MoneyField(forms.CharField):
    """Accepts '1,500', '₹1500', '15.50' or '1.5 lakh' and gives back the smallest unit."""

    def __init__(self, *args, allow_zero=False, allow_negative=False, **kw):
        self.allow_zero, self.allow_negative, self.currency = allow_zero, allow_negative, "INR"
        kw.setdefault("max_length", 24)
        super().__init__(*args, **kw)
        self.widget.attrs.update({"inputmode": "decimal", "autocomplete": "off", "data-money": ""})

    def clean(self, value):
        text = super().clean(value)
        if not text:
            return None
        n = money.parse(text, self.currency, typed=True)
        if n is None:
            raise forms.ValidationError("Please type an amount, like 1500.")
        if n < 0 and not self.allow_negative:
            raise forms.ValidationError("This can't be less than zero.")
        if n == 0 and not self.allow_zero:
            raise forms.ValidationError("This needs to be more than zero.")
        if abs(n) > BIGGEST:
            raise forms.ValidationError("That's a very big number. Check for an extra zero?")
        return n

    def prepare_value(self, value):
        if isinstance(value, int):
            base = money.unit(self.currency)
            return f"{value / base:.2f}" if value % base else str(value // base)
        return value


class KForm(forms.Form):
    def __init__(self, *args, user, **kw):
        self.user = user
        super().__init__(*args, label_suffix="", **kw)
        for f in self.fields.values():
            if isinstance(f, MoneyField):
                f.currency = user.currency

    @property
    def first_error(self):
        for name, errors in self.errors.items():
            label = self.fields[name].label if name in self.fields else ""
            return f"{label}: {errors[0]}" if label else errors[0]
        return ""


def day_input(**attrs):
    return forms.DateInput(attrs={"type": "date", **attrs}, format="%Y-%m-%d")


class PaymentForm(KForm):
    amount = MoneyField(label="Amount")
    way = forms.ChoiceField(label="Direction", choices=[("out", "Money out"), ("in", "Money in")])
    description = forms.CharField(label="What was it?", max_length=120)
    day = forms.DateField(label="When", widget=day_input())
    category = forms.ChoiceField(label="Kind", required=False, choices=[("", "Let Kosha decide")] + CHOICES)
    account = forms.ModelChoiceField(label="Account", queryset=Account.objects.none(), empty_label=None)

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.fields["account"].queryset = self.user.accounts.all()

    def clean_day(self):
        if self.cleaned_data["day"] > self.user.today():
            raise forms.ValidationError("That day hasn't happened yet. For future costs, use Plan > Big days.")
        return self.cleaned_data["day"]


class AccountForm(KForm):
    name = forms.CharField(label="Name", max_length=60)
    kind = forms.ChoiceField(label="Type", choices=Account.KINDS)
    balance = MoneyField(label="Balance right now", allow_zero=True, allow_negative=True)


class BalanceForm(KForm):
    balance = MoneyField(label="What your bank app says", allow_zero=True, allow_negative=True)


class RegularForm(KForm):
    name = forms.CharField(label="Name", max_length=80)
    way = forms.ChoiceField(label="Direction", choices=[("out", "Money out"), ("in", "Money in")])
    amount = MoneyField(label="Amount")
    category = forms.ChoiceField(label="Kind", choices=CHOICES, initial="bills")
    cadence = forms.ChoiceField(label="How often", choices=Recurring.CADENCES, initial="monthly")
    next_date = forms.DateField(label="Next date", widget=day_input())

    def clean_next_date(self):
        if self.cleaned_data["next_date"] < self.user.today():
            raise forms.ValidationError("Pick the next time it will happen, today or later.")
        return self.cleaned_data["next_date"]


class DebtForm(KForm):
    name = forms.CharField(label="Name", max_length=60)
    kind = forms.ChoiceField(label="Type", choices=Debt.KINDS)
    balance = MoneyField(label="Still owed")
    rate = forms.DecimalField(label="Interest per year (%)", min_value=0, max_value=1000, max_digits=6, decimal_places=2, required=False,
                              widget=forms.NumberInput(attrs={"step": "any", "inputmode": "decimal"}))
    payment = MoneyField(label="You pay each month", allow_zero=True)
    due_day = forms.IntegerField(label="Due day of the month", min_value=1, max_value=31, initial=5)
    recurring = forms.ModelChoiceField(label="Already in your regular payments as", queryset=Recurring.objects.none(), required=False, empty_label="No, count it separately")

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.fields["recurring"].queryset = self.user.recurring.filter(amount__lt=0, cancelled_on=None, ignored=False)


class GoalForm(KForm):
    name = forms.CharField(label="What are you saving for?", max_length=60)
    icon = forms.ChoiceField(label="Picture", choices=ICONS)
    target = MoneyField(label="How much will it cost?")
    by_date = forms.DateField(label="By when?", required=False, widget=day_input())

    def clean_by_date(self):
        d = self.cleaned_data["by_date"]
        if d and d <= self.user.today():
            raise forms.ValidationError("Pick a date in the future.")
        return d


class PlanForm(KForm):
    name = forms.CharField(label="What's coming?", max_length=60)
    day = forms.DateField(label="When", widget=day_input())
    amount = MoneyField(label="What will it cost?")
    icon = forms.CharField(required=False, max_length=30, widget=forms.HiddenInput)

    def clean_day(self):
        if self.cleaned_data["day"] < self.user.today():
            raise forms.ValidationError("Pick a day in the future.")
        return self.cleaned_data["day"]

    def clean_icon(self):
        import re
        icon = self.cleaned_data["icon"]
        return icon if re.fullmatch(r"[a-z0-9-]{2,30}", icon or "") else "calendar-heart"


class RhythmForm(KForm):
    pay_rhythm = forms.ChoiceField(label="When do you get paid?", choices=RHYTHMS)
    pay_amount = MoneyField(label="How much arrives each payday? (For changing income, a usual month)")
    payday_day = forms.IntegerField(label="Payday (day of the month; 31 means the last day)", min_value=1, max_value=31, required=False)
    payday_anchor = forms.DateField(label="Your next payday (for weekly or two-weekly pay)", required=False, widget=day_input())

    def clean(self):
        data = super().clean()
        if data.get("pay_rhythm") in ("weekly", "fortnightly") and not data.get("payday_anchor"):
            self.add_error("payday_anchor", "Pick your next payday so we can count from it.")
        return data

    def save(self, user):
        d = self.cleaned_data
        user.pay_rhythm, user.pay_amount = d["pay_rhythm"], d["pay_amount"]
        user.payday_day = d["payday_day"] or user.payday_day
        user.payday_anchor = d["payday_anchor"] or user.payday_anchor
        user.save()
