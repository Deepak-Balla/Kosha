# Kosha

**Know you'll be okay.** Kosha is a money companion for people who don't speak finance. It answers three questions in
plain words: *will my money last, what can I safely spend today, and what's the one thing to do next?*

It climbs five floors with you: make it to payday → build a cushion → escape debt → stop leaks → grow.

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and Python 3.

1. Open Docker Desktop and wait until it says **Engine running**.
2. Double-click `start.bat`. The first time takes a few minutes. Kosha then opens at <http://localhost:8000>.
3. Tap **Look around as Ravi** to look around, or **Start, it's free** to use your own.

To stop, double-click `stop.bat`. Your data stays.

On Mac or Linux, or if you prefer typing:

```
python setup_env.py                 # once: makes .env with random secrets
docker compose up -d --build --wait
docker compose stop
```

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
| Back up the data | `docker compose exec -T db pg_dump -U kosha kosha > backup.sql` |
| Run the tests (no Docker) | `.venv\Scripts\python manage.py test` |
| Use another port | set `PORT` in `.env`, then start again |

`docker compose down -v` **deletes all the data**. Use `stop` for everyday stopping.

Forgot a password? With no email server set in `.env`, the reset link appears in `docker compose logs web`.

`samples/` has made-up bank statements (Excel, CSV and PDF) to try the upload with.

## Optional: AI answers

*Ask Kosha* works without any AI. To let it understand freer questions, put an `ANTHROPIC_API_KEY` in `.env`, start
again, then switch it on under **You**. It's off for each person until they agree. The AI reads finished numbers through
ten read-only tools. It can't change anything, and it isn't sent the person's email address.

## Where things are

| Folder | What's in it |
|---|---|
| `engine/` | All the money maths in plain Python. No database |
| `people/` | Accounts, the first chat, settings, export, the demo |
| `ledger/` | Bank accounts, payments, statements, regular payments |
| `companion/` | The home screen, moves, plans, what-ifs, Ask Kosha, reminders |
| `templates/`, `static/` | The pages, styles and a little JavaScript. No build step |
| `docs/` | [How the numbers work](docs/HOW-THE-NUMBERS-WORK.md) |

Built with Django, Postgres, Redis, Celery and Docker.

## What it doesn't do

- It doesn't connect to banks. You upload statements, paste SMS messages or type.
- It never moves money or cancels subscriptions. It tells you what to do, and you tap when it's done.
- It isn't a bank or a licensed financial adviser.

## Before putting it on the internet

Use a real domain with HTTPS, set `HTTPS=1`, `ALLOWED_HOSTS`, `SITE_URL` and `CSRF_TRUSTED_ORIGINS` in `.env`, set up
email, and take regular backups. Get legal advice on privacy and financial rules in each country first.

Font: Anek Latin (OFL). Icons: Lucide (ISC).
