"""Provision accounts interactively; passwords never appear in process arguments."""
import argparse
from getpass import getpass
from sqlalchemy import select
from .config import Settings
from .db import database
from .models import AuditEvent, User
from .security import hash_password


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("username")
    parser.add_argument("--name", required=True)
    parser.add_argument("--role", required=True, choices=("screener", "reviewer", "admin"))
    args = parser.parse_args()
    if not 1 <= len(args.username) <= 100 or not 1 <= len(args.name) <= 100:
        parser.error("Username and name must contain 1–100 characters")
    password = getpass("New password (12–256 characters): ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords did not match")
    hashed = hash_password(password)
    engine, sessions = database(Settings.from_env().database_url)
    try:
        with sessions.begin() as db:
            if db.scalar(select(User).where(User.username == args.username)):
                parser.error("Username already exists")
            user = User(username=args.username, name=args.name, role=args.role, password_hash=hashed)
            db.add(user)
            db.flush()
            db.add(AuditEvent(actor_id=user.id, action="account_created"))
        print("Account created")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
