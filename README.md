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

## What's in the Folder

```
sql/schema.sql            the two tables and their rules
sql/views.sql             reconciliation and account statement
src/db.py                 database connection and reset
src/transfer.py           a transfer, and one that fails (atomicity)
src/concurrency_test.py   two transfers at once (isolation)
src/durability_test.py    a server crash (durability)
tests/test_ledger.py      27 automated tests
docs/how-it-works.md      the whole project explained for beginners
docs/*_results.txt        saved output from the two demos
```

## Setup

These steps are for Windows. Use Command Prompt, not PowerShell.

**1. Install the tools.** You need
[Python](https://www.python.org/downloads/) (tick "Add python.exe to PATH"
in the installer) and
[PostgreSQL](https://www.postgresql.org/download/windows/). The PostgreSQL
installer asks you to choose a password for the `postgres` user. You need it
in step 5.

**2. Get the project.** On the GitHub page click Code, then Download ZIP, and
unzip it. Or, if you have Git:

```bat
git clone https://github.com/CryptedBlade/postgres-acid-transaction-ledger.git
```

**3. Install the Python packages.** Open Command Prompt in the project folder
(type `cmd` in File Explorer's address bar and press Enter), then run:

```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

**4. Create the database.** Open "SQL Shell (psql)" from the Start menu. Press
Enter at each question until it asks for the password, then run:

```sql
CREATE DATABASE acid_ledger;
```

**5. Add your password.** Back in Command Prompt:

```bat
copy .env.example .env
notepad .env
```

Replace `YOUR_PASSWORD` and save. If the password contains a symbol such as
`@`, `/`, `#` or `%`, it has to be written as a code: `@` is `%40`, `/` is
`%2F`, `#` is `%23` and `%` is `%25`. Git ignores `.env`, so the password
stays on your computer.

On Mac or Linux, step 3 uses `source venv/bin/activate`, step 4 can be
`createdb -U postgres acid_ledger`, and step 5 uses `cp`.

## Running It

```bat
python src/transfer.py
python src/concurrency_test.py
python -m pytest
```

`src/durability_test.py` needs you to crash the server, so read
[Durability](#durability) first.

Every script deletes and rebuilds the tables in `acid_ledger`, starting with
Alice on 1000 and Bob on 500. You don't need to create the tables yourself.

If something goes wrong:

| Message | Fix |
|---|---|
| `DATABASE_URL is not set` | Step 5 was missed, or the file isn't named exactly `.env` |
| `password authentication failed` | The password in `.env` is wrong |
| `database "acid_ledger" does not exist` | Do step 4 |
| `connection refused` | PostgreSQL isn't running. Start it in the Windows Services app |
| `No module named ...` | Run `venv\Scripts\activate` again, then the `pip install` line |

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

```bat
"C:\Program Files\PostgreSQL\16\bin\pg_ctl" stop -D "C:\Program Files\PostgreSQL\16\data" -m immediate
net start postgresql-x64-16
```

Open that second Command Prompt with "Run as administrator", and change `16`
to your version. On Mac or Linux, use `pg_ctl stop -D <data directory> -m
immediate` and then `pg_ctl start -D <data directory>`.

`-m immediate` stops PostgreSQL without a clean shutdown, so it has to recover
from its write-ahead log on the next start. This affects every database on
that server, so only do it on your own machine.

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

Run `python src/transfer.py`, open SQL Shell, type `\c acid_ledger` to switch to
the database, and try these:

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
