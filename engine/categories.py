"""What money gets spent on, in everyday words."""
from collections import namedtuple

Category = namedtuple("Category", "slug label icon group")

# group: need (hard to skip) · life (you choose) · debt · fee · save · income · move
_ALL = [
    ("rent", "Home & rent", "house", "need"),
    ("groceries", "Groceries", "shopping-basket", "need"),
    ("bills", "Bills & phone", "receipt", "need"),
    ("transport", "Getting around", "bus", "need"),
    ("health", "Health", "heart-pulse", "need"),
    ("education", "Learning & school", "graduation-cap", "need"),
    ("family", "Family", "users", "need"),
    ("insurance", "Insurance", "umbrella", "need"),
    ("eating_out", "Eating out", "utensils", "life"),
    ("shopping", "Shopping", "shopping-bag", "life"),
    ("fun", "Fun & movies", "clapperboard", "life"),
    ("subscriptions", "Subscriptions", "repeat", "life"),
    ("hobbies", "Hobbies & sport", "trophy", "life"),
    ("trips", "Trips", "plane", "life"),
    ("care", "Self care", "sparkles", "life"),
    ("gifts", "Gifts & festivals", "gift", "life"),
    ("cash", "Cash taken out", "banknote", "life"),
    ("other", "Everything else", "circle-dashed", "life"),
    ("emi", "Loan & card payments", "credit-card", "debt"),
    ("fees", "Fees & charges", "badge-alert", "fee"),
    ("savings", "Saved or invested", "piggy-bank", "save"),
    ("transfer", "Between my accounts", "arrow-left-right", "move"),
    ("income", "Money in", "wallet", "income"),
    ("refund", "Refunds", "undo-2", "income"),
]
CATEGORIES = {row[0]: Category(*row) for row in _ALL}
CHOICES = [(c.slug, c.label) for c in CATEGORIES.values()]
SPEND = [s for s, c in CATEGORIES.items() if c.group in ("need", "life", "debt", "fee")]
LIFE = [s for s, c in CATEGORIES.items() if c.group == "life" and s not in ("cash", "other")]
NEEDS = [s for s, c in CATEGORIES.items() if c.group == "need"]

# What people pick in the onboarding chat: slug -> (label, icon, categories, tags)
LOVES = {
    "food": ("Eating out", "utensils", ["eating_out"], ["food"]),
    "sport": ("Sport", "trophy", ["hobbies"], ["cricket", "sport"]),
    "travel": ("Travel", "plane", ["trips"], ["travel"]),
    "movies": ("Movies & shows", "clapperboard", ["fun"], ["movies"]),
    "music": ("Music", "music", ["fun"], ["music"]),
    "fashion": ("Clothes & style", "shirt", ["shopping"], ["fashion"]),
    "games": ("Games & gadgets", "gamepad-2", ["hobbies"], ["games"]),
    "books": ("Books & learning", "book-open", ["education"], ["books"]),
    "fitness": ("Fitness", "dumbbell", ["care"], ["fitness"]),
    "family": ("Treating family", "users", ["family", "gifts"], ["family"]),
}
DONT_MIND = {
    "shopping": ("Shopping", "shopping-bag"),
    "eating_out": ("Eating out", "utensils"),
    "subscriptions": ("Subscriptions", "repeat"),
    "fun": ("Movies & shows", "clapperboard"),
    "trips": ("Trips", "plane"),
    "care": ("Self care", "sparkles"),
    "gifts": ("Gifts", "gift"),
}
