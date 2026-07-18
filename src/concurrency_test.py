"""
concurrency_test.py
Demonstrates ISOLATION: two threads simultaneously try to transfer
more money out of the same account than it can cover combined.

Under READ COMMITTED (Postgres's default), both threads can read the
same starting balance before either commits, potentially allowing an
overdraw. Under SERIALIZABLE, Postgres detects the conflict and forces
one transaction to fail with a serialization error, protecting the
account from going negative.

Run this twice: once with ISOLATION_LEVEL = "READ COMMITTED" and once
with "SERIALIZABLE", and compare the printed results. Save both outputs
to docs/ as evidence for the README.
"""

import threading
from sqlalchemy import create_engine, text

DB_URL = "postgresql+psycopg2://postgres:YOUR_PASSWORD@localhost:5432/acid_ledger"
ISOLATION_LEVEL = "READ COMMITTED"  # change to "SERIALIZABLE" for the second run

engine = create_engine(DB_URL)


def risky_transfer(thread_name: str, from_id: int, to_id: int, amount: float):
    try:
        with engine.connect() as conn:
            conn = conn.execution_options(isolation_level=ISOLATION_LEVEL)
            with conn.begin():
                balance = conn.execute(
                    text("SELECT balance FROM accounts WHERE account_id = :id"),
                    {"id": from_id},
                ).scalar()
                print(f"[{thread_name}] read balance: {balance}")

                if balance < amount:
                    raise ValueError("Insufficient balance at read time")

                conn.execute(
                    text("UPDATE accounts SET balance = balance - :amt WHERE account_id = :id"),
                    {"amt": amount, "id": from_id},
                )
                conn.execute(
                    text("UPDATE accounts SET balance = balance + :amt WHERE account_id = :id"),
                    {"amt": amount, "id": to_id},
                )
        print(f"[{thread_name}] SUCCESS: transferred {amount}")
    except Exception as e:
        print(f"[{thread_name}] FAILED: {e}")


if __name__ == "__main__":
    # Reset Alice's balance to 1000 before each run for a clean test
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("UPDATE accounts SET balance = 1000 WHERE account_id = 1"))

    # Two threads each try to send 700 out of Alice's 1000 balance
    # at (approximately) the same time. Combined, that's 1400 — more
    # than Alice has. Only one should be allowed to succeed.
    t1 = threading.Thread(target=risky_transfer, args=("Thread-A", 1, 2, 700))
    t2 = threading.Thread(target=risky_transfer, args=("Thread-B", 1, 2, 700))

    t1.start()
    t2.start()
    t1.join()
    t2.join()

    with engine.connect() as conn:
        final = conn.execute(
            text("SELECT balance FROM accounts WHERE account_id = 1")
        ).scalar()
        print(f"\nFinal balance for Alice: {final} (should never be negative)")
