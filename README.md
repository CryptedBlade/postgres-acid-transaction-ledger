# PostgreSQL ACID Transaction Ledger

A small, focused project demonstrating all four ACID properties using a
bank-style fund transfer system in PostgreSQL and Python.

The main thing it shows: when two transfers hit the same account at once, a
badly written transfer creates 700 out of nothing under PostgreSQL's default
settings, and a reconciliation query catches it.

## Tech Stack

| Layer | Tools |
|---|---|
| Database | PostgreSQL 14+ (tested on 16) |
| App layer | Python 3.10+, SQLAlchemy, psycopg2 |
| Tests | pytest |

## Where to Find Things

| Topic | Where |
|---|---|
| Atomicity | `src/transfer.py`: `transfer_funds()`, wrapped in `conn.begin()` |
| Consistency | `sql/schema.sql`: `CHECK` constraints and foreign keys |
| Isolation | `src/concurrency_test.py`: two threads, two isolation levels |
| Durability | `src/durability_test.py`: crash the server and look at what's left |
| Reconciliation and account statement | `sql/views.sql` |
| Automated tests | `tests/test_ledger.py` |

New to databases? [docs/how-it-works.md](docs/how-it-works.md) goes through it step by step.

## Setup

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

createdb -U postgres acid_ledger
```

Copy `.env.example` to `.env` and put your PostgreSQL password in it. Git
ignores `.env`, so the password stays on your computer.

## Running It

```bash
python src/transfer.py
python src/concurrency_test.py
python src/durability_test.py
python -m pytest
```

Each of these deletes and rebuilds the tables in `acid_ledger`, starting with
Alice on 1000 and Bob on 500.

## ACID Properties: How This Project Demonstrates Each One

### Atomicity
`transfer_funds()` updates both accounts and logs the transfer inside a
single `conn.begin()` block. If any step fails, all of them are rolled back.

The second transfer in `src/transfer.py` asks Bob for money he doesn't have.
Alice is credited first, then Bob's debit fails, and the rollback takes
Alice's credit back too. The refused transfer is then logged as `FAILED`, in a
transaction of its own.

### Consistency
The database refuses a negative balance, a zero or negative amount, a transfer
to the same account and an account that doesn't exist, whatever the Python
code does.

### Isolation
Two threads each try to send 700 out of Alice's 1000. Both read the balance
before either one writes. "Risky" subtracts in Python and writes the answer
back. "Safe" lets the database do it with `SET balance = balance - 700`.

| Transfer | Isolation level | What happens | Total money |
|---|---|---|---|
| Risky | READ COMMITTED | Both succeed, one debit is lost | **2200, should be 1500** |
| Risky | SERIALIZABLE | One succeeds, one gets a serialization error | 1500 |
| Safe | READ COMMITTED | One succeeds, the `CHECK` constraint stops the other | 1500 |
| Safe | SERIALIZABLE | One succeeds, one gets a serialization error | 1500 |

The first case:

```
=== risky transfer, READ COMMITTED ===
  [Thread-A] read balance: 1000.00
  [Thread-B] read balance: 1000.00
  [Thread-B] SUCCESS: transferred 700
  [Thread-A] SUCCESS: transferred 700
  Alice 300.00, Bob 1900.00, total 2200.00 (should be 1500.00)
  Alice: log says -400.00, account says 300.00 -> BREAK of 700.00
  Bob: log says 1900.00, account says 1900.00 -> OK
```

Alice's balance never went negative, so the `CHECK` constraint had nothing to
object to. Only comparing the balance with the log shows the problem.

The same code under SERIALIZABLE:

```
=== risky transfer, SERIALIZABLE ===
  [Thread-B] read balance: 1000.00
  [Thread-A] read balance: 1000.00
  [Thread-B] SUCCESS: transferred 700
  [Thread-A] FAILED: serialization failure: the row changed after this transaction read it
  [Thread-A] trying again
  [Thread-A] read balance: 300.00
  [Thread-A] REFUSED: not enough money
  Alice 300.00, Bob 1200.00, total 1500.00 (should be 1500.00)
  Alice: log says 300.00, account says 300.00 -> OK
  Bob: log says 1200.00, account says 1200.00 -> OK
```

All four runs are in
[docs/concurrency_results.txt](docs/concurrency_results.txt).

### Durability
`src/durability_test.py` commits one transfer, leaves a second one unfinished,
and waits while you crash the server from another terminal:

```bash
pg_ctl stop -D <data directory> -m immediate
pg_ctl start -D <data directory>
```

`-m immediate` stops PostgreSQL without a clean shutdown, so it has to recover
from its write-ahead log on the next start. `SHOW data_directory;` in `psql`
gives you the path. On Windows, use a terminal opened as administrator, and
start it again with `net start` and the service name, such as
`net start postgresql-x64-16`. Crashing it affects every database on that
server, so only do this on your own machine.

```
1. Commit a transfer of 200 from Alice to Bob
Transfer succeeded: 200 from account 1 to account 2
2. Take 300 from Alice in another transaction, but don't commit it
3. Crash the server and start it again, then press Enter here... 
4. After the crash: Alice 800.00, Bob 700.00
  Alice: log says 800.00, account says 800.00 -> OK
  Bob: log says 700.00, account says 700.00 -> OK
PASS: the 200 is still there and the unfinished 300 is gone
```

## Checking the Books

Run `python src/transfer.py`, then try these in `psql -U postgres -d acid_ledger`:

```sql
SELECT * FROM reconciliation;     -- does each balance agree with the log?
SELECT * FROM account_statement;  -- every movement with a running balance
```

`difference` in the first one should always be 0.

## Limits

- It's a demo with two accounts and no real money, logins or currencies.
- `transfer_funds()` runs under READ COMMITTED and is safe there, because the
  database does the arithmetic. Under SERIALIZABLE it would need a retry, like
  the one in `concurrency_test.py`.
- The crash test stops the database server. It doesn't test a power cut or a
  failed disk.
