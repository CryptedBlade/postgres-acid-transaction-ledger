"""
durability_test.py
Demonstrates DURABILITY: once a transfer is committed it survives a
crash, and a transfer that was only half done leaves nothing behind.

The script pauses in the middle so you can crash the PostgreSQL server
from another terminal. The README has the commands.
"""

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db import engine, get_balances, print_reconciliation, reset_db
from transfer import transfer_funds


def server_start_time():
    with engine.connect() as conn:
        return conn.execute(text("SELECT pg_postmaster_start_time()")).scalar_one()


if __name__ == "__main__":
    reset_db()
    started = server_start_time()

    print("1. Commit a transfer of 200 from Alice to Bob")
    transfer_funds(1, 2, 200)

    print("2. Take 300 from Alice in another transaction, but don't commit it")
    unfinished = engine.connect()
    unfinished.execute(text("UPDATE accounts SET balance = balance - 300 WHERE account_id = 1"))

    input("3. Crash the server and start it again, then press Enter here... ")
    print()

    # The old connections died with the server.
    unfinished.invalidate()
    engine.dispose()
    try:
        restarted = server_start_time() != started
    except DBAPIError:
        raise SystemExit("Can't reach the server. Start it and run this script again.")
    if not restarted:
        raise SystemExit("The server never went down, so this proves nothing. Run it again.")

    balances = get_balances()
    print(f"4. After the crash: Alice {balances['Alice']}, Bob {balances['Bob']}")
    print_reconciliation()
    passed = balances["Alice"] == 800 and balances["Bob"] == 700
    print("PASS: the 200 is still there and the unfinished 300 is gone" if passed else "FAIL")
