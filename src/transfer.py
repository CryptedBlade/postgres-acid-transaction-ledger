"""
transfer.py
Demonstrates ATOMICITY: the debit, credit, and log insert either all
succeed together or all fail together. SQLAlchemy's `conn.begin()`
context manager issues COMMIT on success and ROLLBACK automatically
if any exception is raised inside the block.
"""

from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError

from db import engine, get_balances, print_reconciliation, reset_db

CHECK_VIOLATION = "23514"  # PostgreSQL's code for a failed CHECK constraint


def clean_amount(amount) -> Decimal:
    """Turn the amount into an exact Decimal, or raise ValueError."""
    try:
        # Going through str() keeps 0.1 as 0.1. Floats are not exact.
        value = Decimal(str(amount))
    except InvalidOperation:
        raise ValueError(f"not a number: {amount}")
    if not value.is_finite() or value <= 0:
        raise ValueError("amount must be more than zero")
    if value >= 10**10:
        raise ValueError("amount is too large")
    if value != value.quantize(Decimal("0.01")):
        raise ValueError("amount can't have more than 2 decimal places")
    return value


def log_failure(from_id, to_id, amount, reason):
    # A new transaction. The failed one was rolled back, so anything
    # logged inside it would have disappeared too.
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO transaction_log (from_account, to_account, amount, status, reason) "
                "VALUES (:f, :t, :a, 'FAILED', :r)"
            ),
            {"f": from_id, "t": to_id, "a": amount, "r": reason},
        )


def transfer_funds(from_id: int, to_id: int, amount) -> bool:
    """
    Attempts to transfer `amount` from account `from_id` to account
    `to_id` as a single atomic transaction. Returns True on success,
    False if the transaction failed and was rolled back.

    A request that makes no sense (bad amount, same account twice, account
    that doesn't exist) raises ValueError and isn't logged.
    """
    amount = clean_amount(amount)
    if from_id == to_id:
        raise ValueError("can't transfer to the same account")

    # Always update the lower account id first. If Alice pays Bob while Bob
    # pays Alice, both transfers lock the rows in the same order, so they
    # queue up instead of deadlocking.
    changes = sorted([(from_id, -amount), (to_id, amount)])

    try:
        with engine.connect() as conn:
            with conn.begin():  # BEGIN
                for account_id, change in changes:
                    result = conn.execute(
                        text("UPDATE accounts SET balance = balance + :change WHERE account_id = :id"),
                        {"change": change, "id": account_id},
                    )
                    if result.rowcount != 1:
                        raise ValueError(f"account {account_id} does not exist")
                conn.execute(
                    text(
                        "INSERT INTO transaction_log (from_account, to_account, amount, status) "
                        "VALUES (:f, :t, :a, 'SUCCESS')"
                    ),
                    {"f": from_id, "t": to_id, "a": amount},
                )
            # COMMIT happens automatically here if no exception was raised
    except (IntegrityError, DataError) as e:
        # ROLLBACK has already happened, so if the other account was
        # updated first, that update is undone too.
        if e.orig.pgcode == CHECK_VIOLATION:
            reason = "insufficient balance"
        else:
            reason = str(e.orig).splitlines()[0]
        log_failure(from_id, to_id, amount, reason)
        print(f"Transfer failed and rolled back: {amount} from account {from_id} to {to_id} ({reason})")
        return False

    print(f"Transfer succeeded: {amount} from account {from_id} to account {to_id}")
    return True


def show_balances(label):
    balances = ", ".join(f"{name} {balance}" for name, balance in get_balances().items())
    print(f"{label}: {balances}")


if __name__ == "__main__":
    reset_db()
    show_balances("Start")

    # A normal, successful transfer
    transfer_funds(from_id=1, to_id=2, amount=200)
    show_balances("After")

    # Bob doesn't have this much. Alice (the lower id) is credited first,
    # then Bob's debit breaks the CHECK constraint, and the rollback takes
    # Alice's credit back as well.
    transfer_funds(from_id=2, to_id=1, amount=999999)
    show_balances("After")

    print("\nReconciliation:")
    print_reconciliation()
