"""One-time, local setup. Run from the project root with python -m backend.setup."""

import os
import secrets
from getpass import getpass
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet
from dotenv import load_dotenv, set_key
from psycopg.conninfo import make_conninfo

root = Path(__file__).resolve().parents[1]
env = root / ".env"


def setup():
    load_dotenv(env)
    dsn = os.getenv("DATABASE_URL")
    if os.getenv("PRODUCTION") == "true":
        need_pw = os.getenv("REQUIRE_STAFF_LOGIN", "false").lower() == "true"
        if not dsn or not os.getenv("APP_SECRET") or (need_pw and len(os.getenv("OPS_PASSWORD", "")) < 12):
            raise SystemExit(
                "Set DATABASE_URL, APP_SECRET and (if REQUIRE_STAFF_LOGIN=true) OPS_PASSWORD (12 characters minimum)."
            )
        Fernet(os.environ["APP_SECRET"])
    if not dsn:
        print("Local PostgreSQL setup. The default database is ndr_flow.")
        user = input("PostgreSQL username [postgres] ").strip() or "postgres"
        password = getpass("Local PostgreSQL password (hidden) ")
        options = dict(user=user, password=password, host="127.0.0.1", port=5432)
        with psycopg.connect(dbname="postgres", autocommit=True, **options) as admin:
            if not admin.execute(
                "SELECT 1 FROM pg_database WHERE datname='ndr_flow'"
            ).fetchone():
                admin.execute("CREATE DATABASE ndr_flow")
        dsn = make_conninfo(dbname="ndr_flow", **options)
        env.touch(mode=0o600, exist_ok=True)
        set_key(str(env), "DATABASE_URL", dsn)
    with psycopg.connect(dsn, autocommit=True) as db:
        if not db.execute("SELECT to_regclass('tenants')").fetchone()[0]:
            db.execute((root / "db/schema.sql").read_text(encoding="utf-8"))
        elif not db.execute("SELECT to_regclass('one_delivery_decision')").fetchone()[0]:
            raise SystemExit(
                "Earlier schema detected. Review db/migrations/002_decisions.sql before proceeding."
            )
        db.execute((root / "db/migrations/003_draft.sql").read_text(encoding="utf-8"))
        db.execute((root / "db/migrations/004_reply_language.sql").read_text(encoding="utf-8"))
        db.execute((root / "db/migrations/005_customer_invitations.sql").read_text(encoding="utf-8"))
        db.execute((root / "db/migrations/006_telugu_language.sql").read_text(encoding="utf-8"))
        if not os.getenv("OPS_PASSWORD"):
            env.touch(mode=0o600, exist_ok=True)
            set_key(str(env), "OPS_PASSWORD", secrets.token_urlsafe(18))
            print("Your new staff password is in .env under OPS_PASSWORD. Keep it private.")
        if not os.getenv("APP_SECRET"):
            if db.execute("SELECT EXISTS(SELECT 1 FROM tenants)").fetchone()[0]:
                raise SystemExit("Existing tenants found. Restore the original APP_SECRET.")
            set_key(str(env), "APP_SECRET", Fernet.generate_key().decode())
    print("Ready. Run python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000")


if __name__ == "__main__":
    setup()
