# How the numbers work

This is the spec for the maths in Kosha. The code is in `engine/`, which knows nothing about the database or the
web, so every rule here can be tested on its own. `companion/snapshot.py` is the only place that feeds it real data.

Three rules hold everywhere:

1. **Code does the maths.** The optional AI only puts finished numbers into words.
2. **Money is whole numbers** of the smallest unit (paise, cents). There are no decimals to drift.
3. **Nothing changes without a yes.** Kosha suggests; the person taps.

## Floor 1: Make it to payday

### Safe to spend

```
usable now         everyday accounts − money set aside in jars
still to come out  bills, loan payments and planned big days before payday
buffer             5% of usual income, but never more than 10% of what's usable
safe per day       (usable now + spent today + expected in − still to come out − buffer) ÷ days left
safe today         safe per day − spent today
```

- **Money that hasn't arrived can't be spent.** If something is due in before payday, the daily amount is lowered until
  it holds up on every day along the way, not only on the last one.
- **Payday itself is not counted.** A bill due on payday is paid from the new pay.
- **Today's spending is added back before dividing.** Buying a ₹40 tea lowers today by exactly ₹40, and
  tomorrow's number stays put.
- **There is a comfort cap.** Safe per day never goes above 1.5 × your usual daily spending. A lot of money in the
  bank is a chance to climb a floor, not a reason to spend.
- **Late pay.** If payday has passed and no pay has shown up, Kosha assumes it's on its way and asks about it.

### Money set aside

Money in the cushion or a goal jar stays in the bank, but Kosha takes it off the everyday account it came from:

```
bank shows   the opening figure plus every payment. This is what the bank's own app says
set aside    the part of it that the cushion and goal jars have claimed
free to use  bank shows − set aside
```

With ₹30,000 in ICICI and ₹20,000 of it set aside, ICICI shows ₹10,000 and the cushion is listed next to it with ₹20,000.

- **Free to use is the balance people see** for everyday accounts, on every page, in the widget and in Ask Kosha.
- **The cushion is listed like an account of its own**, for as long as there is money in it.
- **Savings are left alone.** A savings account always shows its full balance, and the cushion never comes out of one. A
  goal jar can be kept in savings, but that doesn't lower the balance shown. If an older cushion sits in savings, the
  Cushion page offers to take it from everyday money instead.
- **Checking a balance always uses what the bank shows**, because the bank doesn't know about the cushion.
- Money is only set aside from an account that has it free. If a move needs more than one account, the main one goes first.
- What if you lost your job still counts everything, cushion included. That's what a cushion is for.

### Big days that went by

A planned big day whose date has passed stays on the Big days page until the person says it's paid or didn't happen.
Until then its jar keeps its money, and the forecast leaves the cost out, because it may already have been paid.

### Usual pace

Everyday spending (no bills, loans, transfers or savings) over the last 60 days, divided by the days. Each day is
capped at the 95th percentile, so one wedding outfit doesn't spoil next week's forecast. With less than 14 days of
history, it blends in the guess given in the first chat.

### The forecast and its warnings

Kosha walks day by day to payday, taking off bills on their days and the usual pace every day.

| Status | Rule |
|---|---|
| Short | the balance drops below zero on some day. The headline names the day and the amount |
| Tight | it never drops below zero, but ends with less than the buffer or two days' spending |
| Okay | anything else |

Reminders, each sent only once:

- the money runs out before payday
- a bill due in 1 or 2 days is bigger than the usable money
- a cancelled subscription charged again
- a subscription's price rose by more than 5%
- a planned big day is within 21 days

The first three kinds and nothing else are also emailed, if emails are switched on.

### Pay that isn't regular

With no fixed payday, Kosha looks 30 days ahead. Expected income is the average of the last 12 weeks **after setting
the best quarter of them aside**, so one great week doesn't promise a great month.

## Which floor are you on?

The lowest floor that isn't healthy yet.

| Floor | Healthy when |
|---|---|
| 1. Make it to payday | the forecast isn't short, and money ran very low (under 3% of pay) before fewer than 2 of the last 3 paydays |
| 2. Build a cushion | the cushion covers one month of must-pays |
| 3. Escape debt | no debt is above the local "expensive" rate (India 15%, UK and US 10% a year) |
| 4. Stop leaks | no double, zombie or fee leaks |
| 5. Grow | never finished: this is where you live |

**Must-pays** are regular payments other than subscriptions and savings, plus loan payments, plus everyday needs
such as groceries and transport.

## Debt

Interest is worked out monthly: balance × yearly rate ÷ 12, rounded to the smallest unit. When one debt is gone, its
payment moves on to the next.

- **The priciest first** (highest rate) costs the least. **The smallest first** gives a win sooner. Kosha shows both.
- If a payment doesn't even cover the interest, Kosha says it would never end.
- The minimum-payment warning uses each country's usual card rules. It's a guide; the card's own terms decide.

## Leaks

| Leak | Rule |
|---|---|
| Zombie | marked as cancelled, but charged again |
| Double | two or more subscriptions of the same kind. The dearest one that isn't loved is suggested |
| Fees | bank and late fees in the last 3 months |
| Price rise, forgotten | shown under "Worth a quick look". Only a question, never counted as a leak |

Anything the person says they love is left alone.

## Regular payments

Kosha calls a payment regular when it repeats at a steady gap (weekly to yearly) at about the same amount, and is
still happening. Things people do often but aren't billed for, such as weekly cricket, are left out.
A bill on the 31st goes to the last day of shorter months and back again. If someone says "not a regular payment",
Kosha remembers and doesn't suggest it again.

## Statements and balances

- An account's balance is an opening figure plus every payment. Adding old statements never changes today's balance,
  unless the person types a new one.
- The balance printed on a statement is only offered as today's if the statement ended in the last 10 days.
- Undoing a statement takes back exactly the change it made. If the balance was corrected later, that correction stays.

## One next move

Every possible move gets a score, and the best one for the current floor is shown. Answers teach it:

- "Not now" rests it for 3 days, "Not for me" for 45, and "I love this" for good.
- Each kind of move is scored up to 30% higher after yeses, and up to 50% lower after nos.
- Things the person loves are never suggested for cutting.

## Rules by country

`engine/packs.py` holds everything local: currency, shop names, card rules, big days. To add a country, add a pack.
Festival dates that follow the moon are filled in up to 2028 and can shift by a day; add later years there.
