"""Create .env with fresh random secrets. Safe to run again: it never overwrites an existing file."""
import secrets
from pathlib import Path

here = Path(__file__).resolve().parent
target = here / ".env"
if target.exists():
    print(".env already exists, leaving it alone.")
else:
    text = (here / ".env.example").read_text(encoding="utf-8")
    text = text.replace("SECRET_KEY=", f"SECRET_KEY={secrets.token_urlsafe(48)}", 1)
    text = text.replace("POSTGRES_PASSWORD=", f"POSTGRES_PASSWORD={secrets.token_hex(16)}", 1)
    target.write_text(text, encoding="utf-8")
    print("Created .env with new secrets. Keep that file private.")
