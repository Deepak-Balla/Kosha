"""Local packs: everything about Kosha that changes from country to country.

The engines never mention a country. To add a market, add a Pack here.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

# ---------------------------------------------------------------- merchants
# keyword (matched in upper-cased statement text) -> (nice name, category)
GLOBAL_MERCHANTS = {
    "NETFLIX": ("Netflix", "subscriptions"),
    "SPOTIFY": ("Spotify", "subscriptions"),
    "YOUTUBE": ("YouTube Premium", "subscriptions"),
    "PRIME VIDEO": ("Prime Video", "subscriptions"),
    "PRIMEVIDEO": ("Prime Video", "subscriptions"),
    "AMAZON PRIME": ("Prime Video", "subscriptions"),
    "DISNEY": ("Disney+", "subscriptions"),
    "APPLE MUSIC": ("Apple Music", "subscriptions"),
    "ICLOUD": ("iCloud", "subscriptions"),
    "GOOGLE ONE": ("Google One", "subscriptions"),
    "DROPBOX": ("Dropbox", "subscriptions"),
    "MICROSOFT 365": ("Microsoft 365", "subscriptions"),
    "AUDIBLE": ("Audible", "subscriptions"),
    "UBER EATS": ("Uber Eats", "eating_out"),
    "UBER": ("Uber", "transport"),
    "AMAZON": ("Amazon", "shopping"),
    "AMZN": ("Amazon", "shopping"),
    "STARBUCKS": ("Starbucks", "eating_out"),
    "MCDONALD": ("McDonald's", "eating_out"),
    "DOMINO": ("Domino's", "eating_out"),
    "KFC": ("KFC", "eating_out"),
    "IKEA": ("IKEA", "shopping"),
    "H&M": ("H&M", "shopping"),
    "ZARA": ("Zara", "shopping"),
    "AIRBNB": ("Airbnb", "trips"),
    "BOOKING.COM": ("Booking.com", "trips"),
    "STEAM": ("Steam", "hobbies"),
    "PLAYSTATION": ("PlayStation", "hobbies"),
    "DECATHLON": ("Decathlon", "hobbies"),
    "CREDIT CARD": ("Credit card", "emi"),
}
# generic words -> category, tried after merchants
GLOBAL_WORDS = [
    # a trailing * matches any ending: ELECTRIC* covers ELECTRICITY
    ("fees", "LATE FEE|OVERDRAFT|PENALTY|SERVICE CHARGE|BANK CHARGE|ANNUAL FEE|MIN BAL*|NON MAINT*|FOREIGN TRANSACTION|ATM FEE|DECLINE CHARGE|CHQ BOUNCE|RETURN CHARGE|MAINTENANCE FEE"),
    ("refund", "REFUND*|REVERSAL|CASHBACK"),
    ("rent", "RENT|LANDLORD|MORTGAGE|HOUSING SOCIETY|HOSTEL|LETTING*"),
    ("emi", "EMI|LOAN|CC PAYMENT|CARD PAYMENT"),
    ("insurance", "INSURANCE|PREMIUM"),
    ("education", "SCHOOL|COLLEGE|UNIVERSITY|TUITION*|COURSE|UDEMY|COURSERA|BOOKSTORE"),
    ("health", "PHARMAC*|HOSPITAL|CLINIC|DOCTOR|DENTAL|DENTIST|MEDICAL*|CHEMIST|DIAGNOSTIC*|MEDICINE"),
    ("groceries", "GROCER*|SUPERMARKET|KIRANA|VEGETABLE|VEG|MILK|DAIRY|FRUIT|PROVISION*"),
    ("transport", "METRO|PETROL|FUEL|PARKING|TAXI|CAB|AUTO|AUTORICKSHAW|BUS|TOLL|FASTAG|RICKSHAW|GAS STATION|TRANSIT"),
    ("bills", "ELECTRIC*|WATER BILL|BROADBAND|INTERNET|RECHARGE|MOBILE BILL|PHONE BILL|WIFI|POWER|UTILIT*|COUNCIL TAX"),
    ("eating_out", "RESTAURANT|CAFE|COFFEE|CHAI|TEA|PIZZA|BURGER|BIRYANI|STREET FOOD|DHABA|BAKERY|LUNCH|DINNER|BREAKFAST|SNACK|VADA|PANI PURI|BAR|PUB|FOOD|SAMOSA|DOSA|ICE CREAM"),
    ("trips", "HOTEL|FLIGHT|AIRLINE*|AIRWAYS|TRAVEL*|TRAIN|RAILWAY"),
    ("fun", "CINEMA|MOVIE|CONCERT|THEATRE|EVENT|TICKET"),
    ("hobbies", "CRICKET|FOOTBALL|TURF|SPORT|GAMING|BADMINTON|MUSIC"),
    ("care", "SALON|SPA|HAIRCUT|BARBER|GYM|FITNESS|BEAUTY"),
    ("gifts", "GIFT|FLOWER|DONATION|TEMPLE|CHARITY"),
    ("cash", "ATM|CASH WDL|CASH WITHDRAWAL|NFS"),
    ("family", "FAMILY|PAPA|MUMMY|MOM|DAD|MAA|AMMA|APPA|AAI|BABA|SISTER|BROTHER"),
    ("savings", "MUTUAL FUND|INVEST*|DEPOSIT|SAVINGS"),
    ("shopping", "SHOPPING|MALL|STORE|FASHION*|CLOTH*|SHOE|MART"),
]


@dataclass(frozen=True)
class Sub:
    """What we know about a subscription: its kind, and who tends to love it."""
    group: str
    tags: tuple = ()


SUBS = {
    "Netflix": Sub("shows", ("movies",)),
    "Prime Video": Sub("shows"),
    "Disney+": Sub("shows", ("movies",)),
    "JioHotstar": Sub("shows", ("cricket",)),
    "SonyLIV": Sub("shows"),
    "ZEE5": Sub("shows"),
    "Hulu": Sub("shows"),
    "Max": Sub("shows"),
    "NOW TV": Sub("shows"),
    "Sky": Sub("shows"),
    "Spotify": Sub("music", ("music",)),
    "Apple Music": Sub("music", ("music",)),
    "YouTube Premium": Sub("music"),
    "Gaana": Sub("music"),
    "JioSaavn": Sub("music"),
    "Audible": Sub("books", ("books",)),
    "iCloud": Sub("storage"),
    "Google One": Sub("storage"),
    "Dropbox": Sub("storage"),
    "Microsoft 365": Sub("storage"),
    "Cult.fit": Sub("gym", ("fitness",)),
    "Planet Fitness": Sub("gym", ("fitness",)),
    "PureGym": Sub("gym", ("fitness",)),
    "Swiggy One": Sub("delivery"),
    "Zomato Gold": Sub("delivery"),
    "DashPass": Sub("delivery"),
}
SUB_GROUPS = {
    "shows": "streaming", "music": "music", "storage": "cloud storage",
    "gym": "gym", "delivery": "food delivery", "books": "audiobook",
}


@dataclass(frozen=True)
class Option:
    """A place money can grow, explained without jargon."""
    name: str
    what: str
    risk: int            # 1 (very steady) .. 5 (jumps a lot)
    risk_words: str
    reach: str           # how fast you can get it back
    good_for: str


@dataclass(frozen=True)
class Pack:
    code: str
    name: str
    currency: str
    timezone: str
    pricey_debt: int               # yearly rate in basis points above which debt is "expensive"
    card_rate: int                 # typical credit-card yearly rate, basis points
    card_min: tuple                # (percent of balance in bp, plus interest?, smallest payment in whole units)
    day_first: bool = True
    merchants: dict = field(default_factory=dict)
    words: tuple = ()
    options: tuple = ()
    statement_help: str = ""
    examples: tuple = ()           # quick-add examples


# ---------------------------------------------------------------- calendars
def _easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (a + 11 * h) // 319
    r = (2 * e + 2 * i - k - h + m + 32) % 7
    month = (h - m + r + 90) // 25
    return date(y, month, (h - m + r + month + 19) % 32)


def _nth_weekday(y, month, weekday, n):
    first = date(y, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


# Moon-based festivals move every year. These are the commonly published dates; sightings can shift them a day.
_MOON = {
    "Holi": [date(2026, 3, 4), date(2027, 3, 22), date(2028, 3, 11)],
    "Eid al-Fitr": [date(2026, 3, 21), date(2027, 3, 10), date(2028, 2, 27)],
    "Eid al-Adha": [date(2026, 5, 27), date(2027, 5, 17), date(2028, 5, 5)],
    "Raksha Bandhan": [date(2026, 8, 28), date(2027, 8, 17), date(2028, 8, 5)],
    "Ganesh Chaturthi": [date(2026, 9, 14), date(2027, 9, 4), date(2028, 8, 23)],
    "Dussehra": [date(2026, 10, 20), date(2027, 10, 9), date(2028, 9, 27)],
    "Diwali": [date(2026, 11, 8), date(2027, 10, 29), date(2028, 10, 17)],
}


def big_days(code, start, end):
    """[(date, name, icon)] of days that tend to cost money, soonest first."""
    out = []
    for y in range(start.year, end.year + 1):
        if code == "IN":
            out += [(date(y, 4, 5), "New school year", "graduation-cap"), (date(y, 12, 25), "Christmas", "tree-pine")]
        elif code == "US":
            out += [
                (date(y, 8, 20), "Back to school", "graduation-cap"),
                (_nth_weekday(y, 11, 3, 4), "Thanksgiving", "utensils"),
                (date(y, 12, 25), "Christmas & holidays", "tree-pine"),
            ]
        elif code == "GB":
            out += [
                (_easter(y), "Easter", "gift"),
                (date(y, 9, 1), "Back to school", "graduation-cap"),
                (date(y, 12, 25), "Christmas", "tree-pine"),
            ]
        else:
            out += [(date(y, 12, 31), "Year-end holidays", "gift")]
    names = {"IN": list(_MOON), "GB": ["Eid al-Fitr", "Diwali"], "US": ["Eid al-Fitr", "Diwali"]}.get(code, ["Eid al-Fitr"])
    for name in names:
        icon = "sparkles" if name in ("Diwali", "Holi") else "gift"
        out += [(d, name, icon) for d in _MOON[name]]
    return sorted(e for e in out if start <= e[0] <= end)


# ---------------------------------------------------------------- packs
INDIA = Pack(
    code="IN", name="India", currency="INR", timezone="Asia/Kolkata",
    pricey_debt=1500, card_rate=4200, card_min=(500, False, 200),
    merchants={
        "SWIGGY ONE": ("Swiggy One", "subscriptions"),
        "SWIGGY INSTAMART": ("Instamart", "groceries"),
        "INSTAMART": ("Instamart", "groceries"),
        "SWIGGY": ("Swiggy", "eating_out"),
        "ZOMATO GOLD": ("Zomato Gold", "subscriptions"),
        "ZOMATO": ("Zomato", "eating_out"),
        "BLINKIT": ("Blinkit", "groceries"),
        "ZEPTO": ("Zepto", "groceries"),
        "BIGBASKET": ("BigBasket", "groceries"),
        "DMART": ("DMart", "groceries"),
        "RELIANCE FRESH": ("Reliance Fresh", "groceries"),
        "RELIANCE SMART": ("Reliance Smart", "groceries"),
        "HOTSTAR": ("JioHotstar", "subscriptions"),
        "JIOHOTSTAR": ("JioHotstar", "subscriptions"),
        "SONYLIV": ("SonyLIV", "subscriptions"),
        "ZEE5": ("ZEE5", "subscriptions"),
        "JIOSAAVN": ("JioSaavn", "subscriptions"),
        "GAANA": ("Gaana", "subscriptions"),
        "CULT": ("Cult.fit", "subscriptions"),
        "FLIPKART": ("Flipkart", "shopping"),
        "MYNTRA": ("Myntra", "shopping"),
        "AJIO": ("Ajio", "shopping"),
        "MEESHO": ("Meesho", "shopping"),
        "NYKAA": ("Nykaa", "care"),
        "OLA ": ("Ola", "transport"),
        "RAPIDO": ("Rapido", "transport"),
        "IRCTC": ("IRCTC trains", "trips"),
        "REDBUS": ("redBus", "trips"),
        "MAKEMYTRIP": ("MakeMyTrip", "trips"),
        "INDIGO": ("IndiGo", "trips"),
        "BOOKMYSHOW": ("BookMyShow", "fun"),
        "PVR": ("PVR Cinemas", "fun"),
        "AIRTEL": ("Airtel", "bills"),
        "JIOMART": ("JioMart", "groceries"),
        "JIO": ("Jio", "bills"),
        "VODAFONE": ("Vi", "bills"),
        "BSNL": ("BSNL", "bills"),
        "MSEDCL": ("MSEDCL electricity", "bills"),
        "MAHADISCOM": ("MSEDCL electricity", "bills"),
        "BESCOM": ("BESCOM electricity", "bills"),
        "TATA POWER": ("Tata Power", "bills"),
        "INDANE": ("Indane gas", "bills"),
        "HPCL": ("HP petrol", "transport"),
        "BPCL": ("Bharat Petroleum", "transport"),
        "INDIAN OIL": ("Indian Oil", "transport"),
        "APOLLO": ("Apollo Pharmacy", "health"),
        "PHARMEASY": ("PharmEasy", "health"),
        "1MG": ("Tata 1mg", "health"),
        "LIC": ("LIC", "insurance"),
        "ZERODHA": ("Zerodha", "savings"),
        "GROWW": ("Groww", "savings"),
        "BAJAJ FIN": ("Bajaj Finance", "emi"),
        "SIMPL": ("Simpl", "emi"),
        "LAZYPAY": ("LazyPay", "emi"),
    },
    words=(("income", "SALARY|SAL CR|PAYROLL|STIPEND|INTEREST PAID|INT.PD"),),
    options=(
        Option("Savings account", "Your everyday bank account, earning a little interest.", 1,
               "Your money does not go down. Prices may rise faster than it grows.", "Any time", "Your cushion"),
        Option("Fixed deposit (FD)", "You lend money to a bank for a fixed time and it promises a fixed amount back.", 1,
               "Very steady. Bank deposits are insured up to ₹5 lakh per bank.", "Any time, for a small penalty", "Goals 1 to 3 years away"),
        Option("Recurring deposit (RD)", "An FD you fill a bit every month instead of all at once.", 1,
               "Very steady. The amount you get back is fixed on day one.", "Early exit costs a little", "Building a habit"),
        Option("PPF", "A government-backed savings plan locked in for 15 years.", 1,
               "Backed by the government. The rate is reset every quarter.", "Mostly locked for years", "Very long-term goals"),
        Option("Index fund SIP", "A small fixed amount each month that buys a slice of India's biggest companies.", 4,
               "Can fall a lot in a bad year, sometimes by a third or more. Has tended to recover over many years, but nobody can promise that.",
               "A few working days", "Goals 5+ years away"),
    ),
    statement_help="In your bank's app or net banking, look for “Statement” and download the last 6 months as Excel, CSV or PDF.",
    examples=("250 chai and snacks", "got 5000 from Papa", "yesterday 1200 groceries"),
)

USA = Pack(
    code="US", name="United States", currency="USD", timezone="America/New_York",
    pricey_debt=1000, card_rate=2200, card_min=(100, True, 35), day_first=False,
    merchants={
        "WALMART": ("Walmart", "groceries"), "TRADER JOE": ("Trader Joe's", "groceries"),
        "WHOLE FOODS": ("Whole Foods", "groceries"), "KROGER": ("Kroger", "groceries"),
        "COSTCO": ("Costco", "groceries"), "ALDI": ("Aldi", "groceries"),
        "TARGET": ("Target", "shopping"), "BEST BUY": ("Best Buy", "shopping"),
        "DOORDASH": ("DoorDash", "eating_out"), "DASHPASS": ("DashPass", "subscriptions"),
        "GRUBHUB": ("Grubhub", "eating_out"), "CHIPOTLE": ("Chipotle", "eating_out"),
        "LYFT": ("Lyft", "transport"), "SHELL": ("Shell", "transport"), "CHEVRON": ("Chevron", "transport"),
        "HULU": ("Hulu", "subscriptions"), "HBO": ("Max", "subscriptions"),
        "PLANET FIT": ("Planet Fitness", "subscriptions"),
        "VERIZON": ("Verizon", "bills"), "T-MOBILE": ("T-Mobile", "bills"), "AT&T": ("AT&T", "bills"),
        "COMCAST": ("Xfinity", "bills"), "XFINITY": ("Xfinity", "bills"),
        "CVS": ("CVS", "health"), "WALGREENS": ("Walgreens", "health"),
        "DELTA AIR": ("Delta", "trips"), "GEICO": ("GEICO", "insurance"),
        "STUDENT LN": ("Student loan", "emi"), "AFFIRM": ("Affirm", "emi"), "KLARNA": ("Klarna", "emi"), "AFTERPAY": ("Afterpay", "emi"),
    },
    words=(("income", "PAYROLL|DIRECT DEP|DIR DEP|SALARY"),),
    options=(
        Option("High-yield savings account", "A savings account, usually online, that pays noticeably more interest.", 1,
               "Your money does not go down. FDIC-insured up to $250,000 per bank.", "A day or two", "Your cushion"),
        Option("Certificate of deposit (CD)", "You leave money with a bank for a set time and it promises a set rate.", 1,
               "Very steady. Insured like a savings account.", "Early exit costs some interest", "Goals 1 to 3 years away"),
        Option("401(k) match", "Your employer adds free money when you save for retirement at work.", 3,
               "The match is a sure win. The investments inside can go up and down.", "Mostly locked until your 60s", "Retirement"),
        Option("Index fund", "One purchase that owns a tiny slice of hundreds of companies.", 4,
               "Can fall a lot in a bad year, sometimes by a third or more. Has tended to recover over many years, but nobody can promise that.",
               "A few working days", "Goals 5+ years away"),
    ),
    statement_help="On your bank's website, open the account and look for “Download” or “Export”. Choose CSV, last 6 months.",
    examples=("12 lunch", "got 80 from Sam", "yesterday 64 groceries"),
)

UK = Pack(
    code="GB", name="United Kingdom", currency="GBP", timezone="Europe/London",
    pricey_debt=1000, card_rate=2400, card_min=(100, True, 25),
    merchants={
        "TESCO": ("Tesco", "groceries"), "SAINSBURY": ("Sainsbury's", "groceries"), "ASDA": ("Asda", "groceries"),
        "ALDI": ("Aldi", "groceries"), "LIDL": ("Lidl", "groceries"), "WAITROSE": ("Waitrose", "groceries"),
        "DELIVEROO": ("Deliveroo", "eating_out"), "JUST EAT": ("Just Eat", "eating_out"),
        "GREGGS": ("Greggs", "eating_out"), "PRET": ("Pret", "eating_out"), "WETHERSPOON": ("Wetherspoon", "eating_out"),
        "TFL": ("TfL", "transport"), "TRAINLINE": ("Trainline", "trips"),
        "ARGOS": ("Argos", "shopping"), "PRIMARK": ("Primark", "shopping"), "ASOS": ("ASOS", "shopping"),
        "BOOTS": ("Boots", "health"), "SKY": ("Sky", "subscriptions"), "NOW TV": ("NOW TV", "subscriptions"),
        "PUREGYM": ("PureGym", "subscriptions"), "BRITISH GAS": ("British Gas", "bills"), "OCTOPUS": ("Octopus Energy", "bills"),
        "VODAFONE": ("Vodafone", "bills"), "EE LIMITED": ("EE", "bills"), "THAMES WATER": ("Thames Water", "bills"),
        "KLARNA": ("Klarna", "emi"), "CLEARPAY": ("Clearpay", "emi"),
    },
    words=(("income", "SALARY|WAGES|PAYROLL"),),
    options=(
        Option("Easy-access savings", "A savings account you can dip into whenever you need.", 1,
               "Your money does not go down. Protected by FSCS up to its limit per bank.", "Same or next day", "Your cushion"),
        Option("Cash ISA", "A savings account where you never pay tax on the interest.", 1,
               "Your money does not go down.", "Depends on the account", "Goals 1 to 3 years away"),
        Option("Workplace pension", "You save for later life and your employer must add to it.", 3,
               "Your employer's share is a sure win. The investments inside can go up and down.", "Locked until your late 50s", "Retirement"),
        Option("Stocks & shares ISA", "An index fund inside a tax-free wrapper.", 4,
               "Can fall a lot in a bad year, sometimes by a third or more. Has tended to recover over many years, but nobody can promise that.",
               "A few working days", "Goals 5+ years away"),
    ),
    statement_help="In your bank's app or website, open the account and choose “Export” or “Download transactions” as CSV.",
    examples=("8.50 lunch", "got 40 from Priya", "yesterday 32 groceries"),
)

ANYWHERE = Pack(
    code="XX", name="Somewhere else", currency="USD", timezone="UTC",
    pricey_debt=1500, card_rate=2400, card_min=(200, True, 10),
    words=(("income", "SALARY|PAYROLL|WAGES|STIPEND"),),
    options=(
        Option("Savings account", "A bank account that pays you a little for keeping money there.", 1,
               "Your money does not go down. Check that your bank's deposits are insured.", "Any time", "Your cushion"),
        Option("Fixed or term deposit", "You leave money with a bank for a set time and it promises a set rate.", 1,
               "Very steady.", "Early exit costs a little", "Goals 1 to 3 years away"),
        Option("Index fund", "One purchase that owns a tiny slice of many companies.", 4,
               "Can fall a lot in a bad year. Has tended to recover over many years, but nobody can promise that.",
               "A few working days", "Goals 5+ years away"),
    ),
    statement_help="Look for “Statement”, “Export” or “Download” in your bank's app and choose Excel, CSV or PDF.",
    examples=("12 lunch", "got 50 from a friend", "yesterday 30 groceries"),
)

PACKS = {p.code: p for p in (INDIA, USA, UK, ANYWHERE)}


def get(code):
    return PACKS.get(code, ANYWHERE)
