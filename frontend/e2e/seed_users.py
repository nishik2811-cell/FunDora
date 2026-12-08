"""Create local test accounts for development and browser tests (local dev database only).

Writes the generated passwords to frontend/e2e/test-users.env (gitignored), never to stdout.
Usage: cd backend && PYTHONPATH=. .venv/bin/python ../frontend/e2e/seed_users.py
"""
import secrets
from pathlib import Path

from sqlalchemy import select

from app.config import Settings
from app.db import database
from app.models import User
from app.security import hash_password

import os

OUT = Path(os.environ.get("E2E_ENV_FILE") or Path(__file__).with_name("test-users.env"))
ACCOUNTS = [("screener", "Asha Verma", "screener"), ("reviewer", "Dr Rohan Iyer", "reviewer")]

settings = Settings.from_env()
assert settings.database_url.startswith("sqlite"), "seed_users.py is for the local SQLite dev database only"
engine, sessions = database(settings.database_url)
lines = []
with sessions.begin() as db:
    for username, name, role in ACCOUNTS:
        pw = secrets.token_urlsafe(12)
        u = db.scalar(select(User).where(User.username == username))
        if u:
            u.password_hash = hash_password(pw)
        else:
            db.add(User(username=username, name=name, role=role, password_hash=hash_password(pw)))
        lines.append(f"E2E_{role.upper()}_USER={username}\nE2E_{role.upper()}_PASSWORD={pw}")
OUT.write_text("\n".join(lines) + "\n")
OUT.chmod(0o600)
print(f"Seeded {len(ACCOUNTS)} accounts; credentials in {OUT.name}")
