# Kosha

**Know you'll be okay.** Kosha is a money companion for people who don't speak finance. It answers three questions in
plain words: *will my money last, what can I safely spend today, and what's the one thing to do next?*

It climbs five floors with you: make it to payday → build a cushion → escape debt → stop leaks → grow.

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/), open and running. In this folder:

```
docker compose up --build
```

Then open **<http://localhost:8001>**. The first time takes a few minutes. There's nothing to set up: Kosha makes its own
secret keys and prepares its database.

Tap **Look around as Ravi** to look around with made-up money, or **Start, it's free** to use your own.

To stop, press `Ctrl+C`. After the first time you can also use the ▶ and ■ buttons next to **kosha** in Docker Desktop. To
run it in the background, use `docker compose up -d --build`, and `docker compose down` to stop. Your data stays either way.

### Without Docker

This uses a simple file database and runs background jobs straight away, which is handy for development.

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:DEBUG = "1"
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py make_ravi       # a sample person: ravi@example.com / cricket-and-chai
.venv\Scripts\python manage.py runserver 8010
```

Then open <http://localhost:8010>.

## Handy commands

| To do this | Run |
|---|---|
| See what's happening | `docker compose logs -f web worker` |
| Make an admin (then open `/admin/`) | `docker compose exec web python manage.py createsuperuser` |
| Back up the data | `docker compose exec db pg_dump -U kosha -Fc -f /tmp/kosha.dump kosha`, then `docker compose cp db:/tmp/kosha.dump kosha.dump` |
| Bring a backup back (replaces what's there) | `docker compose cp kosha.dump db:/tmp/kosha.dump`, then `docker compose exec db pg_restore -U kosha -d kosha --clean --if-exists /tmp/kosha.dump` |
| Run the tests (no Docker) | `.venv\Scripts\python manage.py test` |
| Use another port | put `PORT=8002` in a file named `.env`, then start again |

`docker compose down -v` **deletes all the data**. Leave out the `-v` for everyday stopping.

Forgot a password? With no email server set in `.env`, the reset link appears in `docker compose logs web`.

`samples/` has made-up bank statements (Excel, CSV and PDF) to try the upload with.

## Signing in

Email and password work straight away. So does a mobile number: on your own computer the code simply appears on screen.
Google, email codes, WhatsApp and SMS switch on when you add their keys: see [Ways to sign in](docs/SIGN-IN-SETUP.md).

Under **You**, people can add a mobile number or email, set an app lock PIN, and sign out their other devices.

## Your balance, always in sight

- The **wallet button** at the top of every page shows what's free to use in your everyday accounts.
- Money in your **cushion** stays in your bank, but Kosha takes it off that account and lists the cushion next to it, as
  if it were an account of its own. Savings accounts are left alone.
- The **Your balance** card on the home screen shows the last month and each account. Tap an account to check it against
  your bank app and fix it if it's off.
- **Open the widget** shows your balance, what's safe to spend today and a box to add spending, on top of the page you're on.
- Installed as an app, press and hold (or right-click) the Kosha icon for **My balance**. In Chrome and Edge, its pin
  button keeps it on top of other windows.

## Optional: AI answers

*Ask Kosha* works without any AI. To let it understand freer questions, put an `ANTHROPIC_API_KEY` in `.env`, start
again, then switch it on under **You**. It's off for each person until they agree. The AI reads finished numbers through
ten read-only tools. It can't change anything, and it isn't sent the person's email address.

## Where things are

| Folder | What's in it |
|---|---|
| `engine/` | All the money maths in plain Python. No database |
| `people/` | Signing in, app lock, the first chat, settings, export, the demo |
| `ledger/` | Bank accounts, payments, statements, regular payments |
| `companion/` | The home screen, the balance widget, moves, plans, what-ifs, Ask Kosha, reminders |
| `templates/`, `static/` | The pages, styles and a little JavaScript. No build step |
| `docs/` | [How the numbers work](docs/HOW-THE-NUMBERS-WORK.md), [Ways to sign in](docs/SIGN-IN-SETUP.md) |

Built with Django, Postgres, Redis, Celery and Docker.

## What it doesn't do

- It doesn't connect to banks. You upload statements, paste SMS messages or type.
- It never moves money or cancels subscriptions. It tells you what to do, and you tap when it's done.
- It isn't a bank or a licensed financial adviser.

## Before putting it on the internet

Use a real domain with HTTPS, set `HTTPS=1`, `ALLOWED_HOSTS`, `SITE_URL` and `CSRF_TRUSTED_ORIGINS` in `.env`, set up
email, and take regular backups. Get legal advice on privacy and financial rules in each country first.

Font: Anek Latin (OFL). Icons: Lucide (ISC).
