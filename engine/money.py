"""Exact money: integers in, friendly text out."""
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

# code: (symbol, decimal places, uses Indian grouping)
CURRENCIES = {
    "INR": ("₹", 2, True),
    "USD": ("$", 2, False),
    "GBP": ("£", 2, False),
    "EUR": ("€", 2, False),
    "AUD": ("A$", 2, False),
    "CAD": ("C$", 2, False),
    "SGD": ("S$", 2, False),
    "AED": ("AED ", 2, False),
    "JPY": ("¥", 0, False),
    "NGN": ("₦", 2, False),
    "KES": ("KSh ", 2, False),
    "ZAR": ("R ", 2, False),
    "BRL": ("R$ ", 2, False),
    "PHP": ("₱", 2, False),
    "IDR": ("Rp ", 0, False),
    "BDT": ("৳", 2, True),
    "PKR": ("Rs ", 2, True),
    "LKR": ("Rs ", 2, False),
    "NPR": ("Rs ", 2, True),
}


def unit(currency):
    """How many of the smallest unit make one whole (100 paise = 1 rupee)."""
    return 10 ** CURRENCIES[currency][1]


def symbol(currency):
    return CURRENCIES[currency][0]


def _group(digits, indian):
    if not indian or len(digits) <= 3:
        return f"{int(digits):,}"
    head, tail = digits[:-3], digits[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(parts + [tail])


def fmt(minor, currency, exact=False):
    """45000_00 -> '₹45,000'. Whole units by default; exact=True keeps the paise."""
    sym, places, indian = CURRENCIES[currency]
    sign = "−" if minor < 0 else ""
    minor = abs(int(minor))
    base = 10 ** places
    if exact and places and minor % base:
        whole, frac = divmod(minor, base)
        return f"{sign}{sym}{_group(str(whole), indian)}.{frac:0{places}d}"
    whole = (minor + base // 2) // base
    if whole == 0:
        sign = ""
    return f"{sign}{sym}{_group(str(whole), indian)}"


def to_minor(value, currency):
    """Decimal / str / int whole units -> smallest units."""
    amount = Decimal(str(value)) * unit(currency)
    return int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))


MAX = 10 ** 15                              # nobody using Kosha has more than this
_DOT_GROUPS = {"EUR", "BRL", "IDR"}         # places where 1.234 means one thousand two hundred...
_TIMES = {"k": 10 ** 3, "thousand": 10 ** 3, "lakh": 10 ** 5, "lac": 10 ** 5, "crore": 10 ** 7, "cr": 10 ** 7,
          "m": 10 ** 6, "mn": 10 ** 6, "million": 10 ** 6, "bn": 10 ** 9, "billion": 10 ** 9}
_SYMBOLS = r"(?:rs\.?|rupees?|inr|dollars?|pounds?|euros?|bucks|yen|[a-z]{0,2}[$]|ksh\.?|rp\.?|r(?=\s*\d)|" + "|".join(c.lower() for c in CURRENCIES) + r"|[₹£€¥₦₱৳₨])"
_NUMBER = r"\d(?:[\d.,]*\d)?"
_WORDS = r"(?:k|thousand|lakhs?|lacs?|crores?|cr|million|mn|billion|bn)"


def _decimal(s, currency):
    """'1,23,456.78' '1.234,56' '1234,56' -> Decimal. Works out which mark is the decimal point."""
    dots, commas = s.count("."), s.count(",")
    if dots and commas:
        point = max(".", ",", key=s.rfind)
        if s.count(point) > 1:
            return None
    elif commas == 1:
        point = "," if re.search(r",\d{1,2}$", s) else None
    elif dots == 1:
        grouped = currency in _DOT_GROUPS and re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", s)
        point = None if grouped else "."
    else:
        point = None                                   # 1.234.567 or 1,23,456
    for mark in ".,":
        if mark != point:
            s = s.replace(mark, "")
    return Decimal(s.replace(",", "."))


def parse(text, currency, typed=False):
    """Read an amount the way people and banks write it. None if it isn't clearly one.

    '₹1,23,456.78' '1.234,56' '(500.00)' '250.00 Dr' '-40' '300 CR'
    typed=True is for what a person types: '1.5 lakh', '2k', and '2 cr' means crore, not credit.
    """
    s = re.sub(r"[\u00a0\u202f\u2009]", " ", str(text if text is not None else "")).strip().lower().replace("−", "-")
    s = re.sub(r"/-$", "", s).strip("* ")
    negative, times = False, 1
    if typed:
        m = re.search(rf"(?<=[\d.\s])({_WORDS}|m)\.?$", s)
        if m:
            times, s = _TIMES[m[1] if m[1] in _TIMES else m[1].rstrip("s")], s[: m.start()].strip()
    else:
        m = re.search(r"(?<![a-z])(dr|cr|debit|credit)\.?$", s) or re.match(r"(dr|cr|debit|credit)\b\.?", s)
        if m:
            negative, s = m[1].startswith("d"), (s[: m.start()] + s[m.end():]).strip()
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1].strip()
    s = re.sub(rf"^([+-]?)\s*{_SYMBOLS}\s*|\s*{_SYMBOLS}$", r"\1", s).strip()
    if s.startswith("-") or s.endswith("-"):
        negative = True
    s = s.strip("+- ")
    if re.fullmatch(r"\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?", s):
        s = s.replace(" ", "")                         # 1 234,56
    s = s[:-1] if s[-1:] in ".," else s
    s = "0" + s if re.fullmatch(r"\.\d+", s) else s
    if len(s) > 40 or not re.fullmatch(_NUMBER, s, re.A):
        return None
    try:
        value = _decimal(s, currency)
        value = None if value is None else to_minor(value * times, currency)
    except InvalidOperation:
        return None
    if value is None or value > MAX:
        return None
    return -value if negative else value


def find(text, currency):
    """The amount inside a sentence -> (amount or None if unreadable, start, end), or None if there's no number.

    '2 samosas 40' is 40 and 'iPhone 15 for 80000' is 80000: a price says so, or it's the biggest number.
    """
    exact = re.compile(rf"(?<![\w.,])(?P<sym>{_SYMBOLS}\s*)?(?P<n>{_NUMBER})(?P<times>\s?{_WORDS}(?!\w))?(?P<tail>\s?/-|\s?{_SYMBOLS}(?!\w))?(?!\w)", re.I | re.A)
    options = list(exact.finditer(text)) or list(re.finditer(rf"(?P<sym>)(?P<n>{_NUMBER})(?P<times>)(?P<tail>)", text, re.A))
    if not options:
        return None

    def read(m):
        return parse(m["n"] + (m["times"] or ""), currency, typed=True)

    sure = [m for m in options if m["sym"] or m["times"] or m["tail"]]
    if not sure and len(options) > 1:
        last = options[-1]
        priced = re.search(r"\b(for|costs?|costing|price[d]?|worth)\s*$", text[: last.start()], re.I) and not text[last.end():].strip(" ?.!")
        if priced and (read(last) or 0) >= 20 * unit(currency):
            sure = [last]                              # but not 'dinner 900 for 4'
    best = max(sure or options, key=lambda m: read(m) or 0)
    return read(best), best.start(), best.end()


def nice(minor, currency, down=False):
    """Round to a number a person would actually pick: 1,837 -> 1,850 (or 1,800 down)."""
    base = unit(currency)
    whole = abs(minor) / base
    if whole < 10:
        step = 1
    elif whole < 100:
        step = 5
    elif whole < 500:
        step = 10
    elif whole < 2000:
        step = 50
    elif whole < 10000:
        step = 100
    else:
        step = 500
    n = int(whole // step) if down else int(-(-whole // step))
    return n * step * base * (1 if minor >= 0 else -1)
