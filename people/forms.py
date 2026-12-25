from zoneinfo import available_timezones

from django import forms
from django.contrib.auth.password_validation import validate_password

from companion.forms import MoneyField, day_input
from engine import money, packs
from engine.categories import DONT_MIND, LOVES
from engine.dates import RHYTHMS

from .models import User


class SignupForm(forms.Form):
    email = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(label="Choose a password", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}), help_text="At least 8 characters.")
    agree = forms.BooleanField(error_messages={"required": "Please tick the box first, so we know you agree."})

    def __init__(self, *args, by_code=False, **kw):
        super().__init__(*args, **kw)
        if by_code:                     # with Supabase the password is chosen after the code, once we know whose address it is
            del self.fields["password"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("There's already an account with this email. Try signing in.")
        return email

    def clean_password(self):
        if len(self.cleaned_data["password"]) > 200:
            raise forms.ValidationError("That password is too long.")
        validate_password(self.cleaned_data["password"], User(email=self.data.get("email", "")))
        return self.cleaned_data["password"]


class HelloForm(forms.Form):
    """The onboarding chat. Works as a plain form too, if JavaScript is off."""
    name = forms.CharField(max_length=60)
    country = forms.ChoiceField(choices=[(p.code, p.name) for p in packs.PACKS.values()])
    currency = forms.ChoiceField(choices=[(c, c) for c in money.CURRENCIES], required=False)
    timezone = forms.CharField(required=False, max_length=50)
    pay_rhythm = forms.ChoiceField(choices=RHYTHMS)
    payday_day = forms.IntegerField(min_value=1, max_value=31, required=False)
    payday_anchor = forms.DateField(required=False, widget=day_input())
    pay_amount = MoneyField()
    balance = MoneyField(allow_zero=True, allow_negative=True)
    savings = MoneyField(allow_zero=True, required=False)
    rent = MoneyField(allow_zero=True, required=False)
    rent_day = forms.IntegerField(min_value=1, max_value=31, required=False)
    weekly_spend = MoneyField(allow_zero=True, required=False)
    loves = forms.MultipleChoiceField(choices=[(k, v[0]) for k, v in LOVES.items()], required=False)
    dont_mind = forms.MultipleChoiceField(choices=[(k, v[0]) for k, v in DONT_MIND.items()], required=False)
    goal_name = forms.CharField(max_length=60, required=False)
    goal_amount = MoneyField(required=False, allow_zero=True)

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        country = self.data.get("country", "IN")
        currency = self.data.get("currency") if country == "XX" else packs.get(country).currency
        if currency not in money.CURRENCIES:
            currency = "USD"
        for f in self.fields.values():
            if isinstance(f, MoneyField):
                f.currency = currency

    def clean_timezone(self):
        tz = self.cleaned_data["timezone"]
        return tz if tz in available_timezones() else ""

    def clean(self):
        d = super().clean()
        if d.get("pay_rhythm") in ("weekly", "fortnightly") and not d.get("payday_anchor"):
            self.add_error("payday_anchor", "Pick your next payday.")
        if d.get("pay_rhythm") == "monthly" and not d.get("payday_day"):
            self.add_error("payday_day", "Which day of the month do you get paid?")
        return d
