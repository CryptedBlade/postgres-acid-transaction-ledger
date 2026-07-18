# PostgreSQL ACID Transaction Ledger

A small, focused project demonstrating all four ACID properties using a
bank-style fund transfer system in PostgreSQL and Python.

> **Status: In Progress.** Schema and atomic transfer logic are built;
> concurrency and durability tests are being run and documented below.

## Tech Stack

| Layer | Tools |
|---|---|
| Database | PostgreSQL 14+ |
| App layer | Python 3.10+, SQLAlchemy, psycopg2 |

## Skills Demonstrated

| Skill | Where |
|---|---|
| Atomicity | `src/transfer.py` — `transfer_funds()`, wrapped in `conn.begin()` |
| Consistency | `sql/schema.sql` — `CHECK (balance >= 0)` constraint |
| Isolation | `src/concurrency_test.py` — multithreaded test under different isolation levels |
| Durability | Manual test, documented below |

## Setup

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

createdb acid_ledger
psql -U postgres -d acid_ledger -f sql/schema.sql
```

Update the `DB_URL` connection string at the top of `src/transfer.py` and
`src/concurrency_test.py` with your own PostgreSQL credentials.

## ACID Properties — How This Project Demonstrates Each One

### Atomicity
`transfer_funds()` in `src/transfer.py` debits one account, credits another,
and logs the transaction inside a single `conn.begin()` block. If any step
fails, SQLAlchemy automatically rolls back all of them — proven by running
a transfer that fails partway through and confirming the source account's
balance is unchanged.

### Consistency
The `accounts` table has a `CHECK (balance >= 0)` constraint. Any transaction
that would leave an account negative is rejected by the database itself,
regardless of what the application code does.

### Isolation
`src/concurrency_test.py` fires two simultaneous transfers out of the same
account, each larger than half the balance. Run once under `READ COMMITTED`
and once under `SERIALIZABLE` to compare outcomes:

```
[PASTE READ COMMITTED test output here]
```

```
[PASTE SERIALIZABLE test output here]
```

### Durability
[Describe the durability test here: e.g., committed a transfer, killed the
connection/process, reconnected, and confirmed the committed balance
persisted while nothing partially applied.]

## Running the tests

```bash
python src/transfer.py
python src/concurrency_test.py
```
