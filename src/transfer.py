"""
transfer.py
Demonstrates ATOMICITY: the debit, credit, and log insert either all
succeed together or all fail together. SQLAlchemy's `conn.begin()`
context manager issues COMMIT on success and ROLLBACK automatically
if any exception is raised inside the block.
"""

from sqlalchemy import create_engine, text

# --- Update this connection string with your own credentials ---
DB_URL = "postgresql+psycopg2://postgres:YOUR_PASSWORD@localhost:5432/acid_ledger"

engine = create_engine(DB_URL)


def transfer_funds(from_id: int, to_id: int, amount: float) -> bool:
    """
    Attempts to transfer `amount` from account `from_id` to account
    `to_id` as a single atomic transaction. Returns True on success,
    False if the transaction failed and was rolled back.
    """
    try:
        with engine.connect() as conn:
            with conn.begin():  # BEGIN
                conn.execute(
                    text("UPDATE accounts SET balance = balance - :amt WHERE account_id = :id"),
                    {"amt": amount, "id": from_id},
                )
                conn.execute(
                    text("UPDATE accounts SET balance = balance + :amt WHERE account_id = :id"),
                    {"amt": amount, "id": to_id},
                )
                conn.execute(
                    text(
                        "INSERT INTO transaction_log (from_account, to_account, amount, status) "
                        "VALUES (:f, :t, :a, 'SUCCESS')"
                    ),
                    {"f": from_id, "t": to_id, "a": amount},
                )
            # COMMIT happens automatically here if no exception was raised
        print(f"Transfer succeeded: {amount} from account {from_id} to account {to_id}")
        return True

    except Exception as e:
        # ROLLBACK happens automatically — the debit above is undone too,
        # even though it looked like it happened first. This is the
        # atomicity guarantee in action.
        print(f"Transaction failed and rolled back: {e}")
        return False


if __name__ == "__main__":
    # Example: a normal, successful transfer
    transfer_funds(from_id=1, to_id=2, amount=200)

    # Example: this will fail the CHECK constraint (insufficient balance)
    # and prove the whole transaction rolls back, not just the failing part.
    transfer_funds(from_id=2, to_id=1, amount=999999)
