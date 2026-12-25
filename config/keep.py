"""Secrets that make themselves. Each is created once, in the data folder, and reused from then on."""
import os
import secrets


def kept_secret(folder, name, make=lambda: secrets.token_urlsafe(50)):
    path = folder / name
    folder.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        # Written to one side first, so another process can never read a half-written secret.
        draft = folder / f".{name}.{secrets.token_hex(4)}"
        draft.write_text(make(), encoding="ascii")
        try:
            os.chmod(draft, 0o600)
            os.link(draft, path)            # fails if someone else was first: then theirs is the one we use
        except FileExistsError:
            pass
        except OSError:                     # a disk without hard links
            if not path.exists():
                os.replace(draft, path)
        finally:
            draft.unlink(missing_ok=True)
    return path.read_text(encoding="ascii").strip()
