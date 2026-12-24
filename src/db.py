"""
db.py
The database connection, and a reset function used by the demos and tests.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DB_URL = os.getenv("DATABASE_URL")
if not DB_URL:
    raise SystemExit("DATABASE_URL is not set. Copy .env.example to .env and add your password.")

engine = create_engine(DB_URL)


def reset_db():
    """Rebuild the tables: Alice has 1000, Bob has 500, the log is empty."""
    # This drops tables, so make sure it can't run on some other database.
    if not (engine.url.database or "").startswith("acid_ledger"):
        raise SystemExit("reset_db() only runs on a database whose name starts with acid_ledger")
    with engine.begin() as conn:
        for name in ("schema.sql", "views.sql"):
            conn.exec_driver_sql((ROOT / "sql" / name).read_text(encoding="utf-8"))


def get_balances():
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT owner_name, balance FROM accounts ORDER BY account_id"))
        return {name: balance for name, balance in rows}


def print_reconciliation():
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT * FROM reconciliation ORDER BY account_id")).all()
    for r in rows:
        result = "OK" if r.difference == 0 else f"BREAK of {r.difference}"
        print(f"  {r.owner_name}: log says {r.expected_balance}, account says {r.actual_balance} -> {result}")
