import threading
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from concurrency_test import run_case
from db import engine, get_balances
from transfer import transfer_funds


def query(sql):
    with engine.connect() as conn:
        return conn.execute(text(sql)).all()


def differences():
    return [r.difference for r in query("SELECT difference FROM reconciliation ORDER BY account_id")]


# --- transfers ---

def test_transfer_moves_money_and_logs_it():
    assert transfer_funds(1, 2, 200)
    assert get_balances() == {"Alice": 800, "Bob": 700}
    assert query("SELECT from_account, to_account, amount, status FROM transaction_log") == [
        (1, 2, 200, "SUCCESS")
    ]


@pytest.mark.parametrize("from_id, to_id", [(1, 2), (2, 1)])
def test_failed_transfer_changes_nothing(from_id, to_id):
    assert not transfer_funds(from_id, to_id, 5000)
    assert get_balances() == {"Alice": 1000, "Bob": 500}
    assert query("SELECT status, reason FROM transaction_log") == [("FAILED", "insufficient balance")]
    assert differences() == [0, 0]


def test_can_empty_an_account():
    assert transfer_funds(1, 2, 1000)
    assert get_balances() == {"Alice": 0, "Bob": 1500}


def test_paise_stay_exact():
    for _ in range(10):
        transfer_funds(1, 2, 0.1)
    assert get_balances() == {"Alice": 999, "Bob": 501}


@pytest.mark.parametrize("amount", [0, -50, "abc", "NaN", "Infinity", 1.005, 10**10])
def test_bad_amounts_are_rejected(amount):
    with pytest.raises(ValueError):
        transfer_funds(1, 2, amount)
    assert get_balances() == {"Alice": 1000, "Bob": 500}


@pytest.mark.parametrize("from_id, to_id", [(1, 1), (1, 99), (99, 1), (1, 0)])
def test_bad_accounts_are_rejected(from_id, to_id):
    with pytest.raises(ValueError):
        transfer_funds(from_id, to_id, 100)
    assert get_balances() == {"Alice": 1000, "Bob": 500}
    assert query("SELECT * FROM transaction_log") == []


# --- rules in the database itself ---

@pytest.mark.parametrize("sql", [
    "UPDATE accounts SET balance = -1 WHERE account_id = 1",
    "INSERT INTO transaction_log (from_account, to_account, amount, status) VALUES (1, 2, -5, 'SUCCESS')",
    "INSERT INTO transaction_log (from_account, to_account, amount, status) VALUES (1, 1, 5, 'SUCCESS')",
    "INSERT INTO transaction_log (from_account, to_account, amount, status) VALUES (1, 99, 5, 'SUCCESS')",
    "INSERT INTO transaction_log (from_account, to_account, amount, status) VALUES (1, 2, 5, 'MAYBE')",
])
def test_database_refuses_invalid_rows(sql):
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text(sql))


# --- two transfers at once ---

def test_risky_transfer_creates_money_under_read_committed():
    results = run_case("READ COMMITTED", risky=True)
    assert list(results.values()) == [["SUCCESS"], ["SUCCESS"]]
    assert get_balances() == {"Alice": 300, "Bob": 1900}
    assert differences() == [700, 0]  # the reconciliation spots it


def test_serializable_stops_the_risky_transfer():
    results = run_case("SERIALIZABLE", risky=True)
    assert sorted(results.values()) == [["40001", "REFUSED"], ["SUCCESS"]]
    assert get_balances() == {"Alice": 300, "Bob": 1200}
    assert differences() == [0, 0]


@pytest.mark.parametrize("level, loser", [
    ("READ COMMITTED", ["23514"]),
    ("SERIALIZABLE", ["40001", "REFUSED"]),
])
def test_safe_transfer_works_under_both_levels(level, loser):
    results = run_case(level, risky=False)
    assert sorted(results.values()) == [loser, ["SUCCESS"]]
    assert get_balances() == {"Alice": 300, "Bob": 1200}
    assert differences() == [0, 0]


def test_many_transfers_in_both_directions():
    outcomes = []

    def work(from_id, to_id):
        for _ in range(25):
            outcomes.append(transfer_funds(from_id, to_id, 7))

    threads = [threading.Thread(target=work, args=pair) for pair in [(1, 2), (2, 1)] * 4]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(outcomes) == 200  # nobody deadlocked or crashed
    assert sum(get_balances().values()) == 1500
    assert differences() == [0, 0]


# --- statement ---

def test_statement_running_balance():
    transfer_funds(1, 2, 200)
    transfer_funds(2, 1, 5000)  # fails, so it shouldn't be on the statement
    transfer_funds(2, 1, Decimal("50.25"))
    rows = query("SELECT owner_name, change, balance_after FROM account_statement ORDER BY account_id, txn_id")
    assert rows == [
        ("Alice", Decimal("-200.00"), Decimal("800.00")),
        ("Alice", Decimal("50.25"), Decimal("850.25")),
        ("Bob", Decimal("200.00"), Decimal("700.00")),
        ("Bob", Decimal("-50.25"), Decimal("649.75")),
    ]
