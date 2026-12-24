"""Turn bank gibberish into a merchant name and a category."""
import re
from functools import lru_cache

from . import packs

_NOISE = {
    "UPI", "POS", "NEFT", "IMPS", "RTGS", "ACH", "NACH", "ECS", "DR", "CR", "TO", "BY", "FROM", "THE", "TRF", "TRANSFER",
    "PAYMENT", "PAYMENTS", "PAID", "PAY", "PURCHASE", "DEBIT", "CREDIT", "CARD", "ONLINE", "VISA", "MASTERCARD", "RUPAY",
    "REF", "TXN", "NO", "ID", "IN", "INDIA", "PVT", "PRIVATE", "LTD", "LIMITED", "INC", "LLC", "CO", "COM", "WWW", "BANK",
    "YESB", "HDFC", "ICIC", "ICICI", "SBIN", "SBI", "UTIB", "AXIS", "KKBK", "KOTAK", "PUNB", "BARB", "OKAXIS", "OKSBI",
    "OKICICI", "OKHDFCBANK", "YBL", "IBL", "AXL", "PAYTM", "PHONEPE", "GPAY", "BHARATPE", "AUTOPAY", "MANDATE", "SI", "BIL",
    "BILLPAY", "ONL", "MOB", "INB", "NA", "XX", "XXX", "P2M", "P2A", "P2P", "MERCHANT", "RAZORPAY", "WDL", "TFR", "DEP",
    "PYMT", "RECURRING", "CHECKCARD", "SQ", "TST", "FT", "VIA", "BIZ", "SENT", "RECEIVED", "UPIINTENT", "COLLECT",
}


def _rx(key):
    key = key.strip()
    tail = r"\b" if len(key) <= 4 else ""
    return re.compile(r"(?<![A-Z0-9])" + re.escape(key) + tail)


@lru_cache(maxsize=None)
def _tables(code):
    pack = packs.get(code)
    merchants = {**packs.GLOBAL_MERCHANTS, **pack.merchants}
    # longest keyword first, so SWIGGY INSTAMART beats SWIGGY
    ordered = sorted(merchants.items(), key=lambda kv: -len(kv[0]))
    words = list(pack.words) + packs.GLOBAL_WORDS
    return [(_rx(k), v) for k, v in ordered], [(slug, _word_rx(alt)) for slug, alt in words]


def _word_rx(alternatives):
    parts = [re.escape(w[:-1]) if w.endswith("*") else re.escape(w) + r"S?(?![A-Z])" for w in alternatives.split("|")]
    return re.compile(r"(?<![A-Z])(?:" + "|".join(parts) + ")")


def clean_name(description):
    """'UPI/DR/4471920/RAJU TEA STALL/YESB/q12@ybl' -> 'Raju Tea Stall'."""
    text = re.sub(r"[^\s/|-]+@[^\s/|]+", " ", description.upper())
    kept = []
    for chunk in re.split(r"[/|*\-_:;,#\\]+", text):
        words = [w for w in re.findall(r"[A-Z&'.]{2,}(?![0-9])|\d+[A-Z]+", chunk) if w.strip(".'") not in _NOISE]
        words = [w for w in words if len(w.strip(".'")) > 1 and not re.match(r"\d", w)]
        if words:
            kept.append(" ".join(words))
    if not kept:
        return re.sub(r"\s+", " ", description).strip()[:60].title() or "Unknown"
    best = kept[0] if len(kept[0]) > 3 or len(kept) == 1 else max(kept[:2], key=len)
    name = best.strip(". '")[:60].title().replace("'S", "'s")
    return re.sub(r"\bAtm\b", "ATM", name)


def recognise(description, amount, country, rules=None):
    """-> (merchant, category). `rules` is what this person has taught us: {merchant_lower: category}."""
    text = re.sub(r"\s+", " ", description.upper())
    text = re.sub(r"\bAUTO[ -]?(PAY|DEBIT|DR)\b", " ", text)
    merchants, words = _tables(country)
    merchant, category = None, None
    for rx, (name, cat) in merchants:
        if rx.search(text):
            merchant, category = name, cat
            break
    merchant = merchant or clean_name(description)

    if rules and merchant.lower() in rules:
        return merchant, rules[merchant.lower()]

    if amount > 0:
        for slug, rx in words:
            if slug in ("refund", "income") and rx.search(text):
                return merchant, slug
        return merchant, "refund" if category in ("shopping", "eating_out", "trips", "groceries") else "income"
    # a fee is a fee, whoever charges it
    for slug, rx in words:
        if slug == "fees" and rx.search(text):
            return merchant, slug
    if category:
        return merchant, category
    for slug, rx in words:
        if slug not in ("income", "refund") and rx.search(text):
            return merchant, slug
    return merchant, "other"
