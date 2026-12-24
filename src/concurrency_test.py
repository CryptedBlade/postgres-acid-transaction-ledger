"""
concurrency_test.py
Demonstrates ISOLATION: two threads each try to send 700 out of Alice's
1000 at the same time. Only one should be allowed to succeed.

The transfer is written in two ways:

  risky  read the balance, subtract in Python, write the answer back
  safe   let the database subtract: SET balance = balance - 700

and each one runs under READ COMMITTED (PostgreSQL's default) and
SERIALIZABLE.
"""

import threading
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db import engine, get_balances, print_reconciliation, reset_db

ALICE, BOB = 1, 2
AMOUNT = Decimal("700")

ERRORS = {
    "23514": "CHECK constraint: balance can't go below zero",
    "40001": "serialization failure: the row changed after this transaction read it",
}


def say(message):
    # One write per line, so the two threads can't print over each other
    print(message + "\n", end="", flush=True)


def run_transfer(name, isolation_level, risky, barrier=None):
    """Returns 'SUCCESS', 'REFUSED', or the PostgreSQL error code."""
    try:
        with engine.connect().execution_options(isolation_level=isolation_level) as conn:
            with conn.begin():
                balance = conn.execute(
                    text("SELECT balance FROM accounts WHERE account_id = :id"), {"id": ALICE}
                ).scalar_one()
                say(f"  [{name}] read balance: {balance}")

                # Wait until the other thread has read the balance as well.
                # Without this the threads often just run one after the other.
                if barrier:
                    barrier.wait(timeout=10)

                if balance < AMOUNT:
                    say(f"  [{name}] REFUSED: not enough money")
                    return "REFUSED"

                if risky:
                    conn.execute(
                        text("UPDATE accounts SET balance = :new WHERE account_id = :id"),
                        {"new": balance - AMOUNT, "id": ALICE},
                    )
                else:
                    conn.execute(
                        text("UPDATE accounts SET balance = balance - :amt WHERE account_id = :id"),
                        {"amt": AMOUNT, "id": ALICE},
                    )
                conn.execute(
                    text("UPDATE accounts SET balance = balance + :amt WHERE account_id = :id"),
                    {"amt": AMOUNT, "id": BOB},
                )
                conn.execute(
                    text(
                        "INSERT INTO transaction_log (from_account, to_account, amount, status) "
                        "VALUES (:f, :t, :a, 'SUCCESS')"
                    ),
                    {"f": ALICE, "t": BOB, "a": AMOUNT},
                )
    except DBAPIError as e:
        code = e.orig.pgcode
        say(f"  [{name}] FAILED: {ERRORS.get(code, e.orig)}")
        return code

    say(f"  [{name}] SUCCESS: transferred {AMOUNT}")
    return "SUCCESS"


def run_case(isolation_level, risky):
    """Run both threads and return what happened to each one."""
    reset_db()
    barrier = threading.Barrier(2)
    results = {}

    def work(name):
        result = run_transfer(name, isolation_level, risky, barrier)
        if result == "40001":
            # PostgreSQL's advice for this error is to run the whole
            # transaction again. This time it sees the new balance.
            say(f"  [{name}] trying again")
            result = run_transfer(name, isolation_level, risky)
            results[name] = ["40001", result]
        else:
            results[name] = [result]

    threads = [threading.Thread(target=work, args=(n,)) for n in ("Thread-A", "Thread-B")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


if __name__ == "__main__":
    for risky in (True, False):
        for level in ("READ COMMITTED", "SERIALIZABLE"):
            print(f"=== {'risky' if risky else 'safe'} transfer, {level} ===")
            run_case(level, risky)
            balances = get_balances()
            print(f"  Alice {balances['Alice']}, Bob {balances['Bob']}, "
                  f"total {sum(balances.values())} (should be 1500.00)")
            print_reconciliation()
            print()
