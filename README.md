# 🏦 PostgreSQL ACID Transaction Ledger

### A bank transfer system that shows what each ACID guarantee protects, and what goes wrong without it

![PostgreSQL](https://img.shields.io/badge/PostgreSQL-14%2B-4169E1?logo=postgresql&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00?logo=sqlalchemy&logoColor=white)
![pytest](https://img.shields.io/badge/Tests-27-0A9EDC?logo=pytest&logoColor=white)
![Data](https://img.shields.io/badge/Data-Made%20up-4ECDC4)

Two customers, Alice and Bob, move money between their accounts. Python sends the transfers and PostgreSQL keeps them safe. The project runs two transfers at the same moment, crashes the database server half way through one, and then checks every balance against the transfer log.

---

## 📊 At a Glance

| | |
|---|---|
| Starting money | Alice 1,000 + Bob 500 = **1,500** |
| Risky transfer under READ COMMITTED | Total becomes **2,200**, so 700 came from nowhere |
| Same transfer under SERIALIZABLE | Total stays **1,500** |
| Break found by the reconciliation query | **700**, on Alice's account |
| Server crash | Committed transfer kept, unfinished one gone |
| Transfers in both directions at once | **200** across 8 threads, no deadlocks, no money lost |
| Automated tests | **27** |

---

## 📑 Table of Contents

1. [The Problem](#-the-problem)
2. [Key Findings](#-key-findings)
3. [How a Transfer Works](#-how-a-transfer-works)
4. [Database Design](#-database-design)
5. [The Four ACID Tests](#-the-four-acid-tests)
6. [Reconciliation and Statements](#-reconciliation-and-statements)
7. [Issues Found and Fixed](#-issues-found-and-fixed)
8. [How to Run It](#-how-to-run-it)
9. [Repository Structure](#-repository-structure)
10. [Limitations](#-limitations)
11. [Next Steps](#-next-steps)
12. [Author](#-author)

---

## 🎯 The Problem

Moving 200 from Alice to Bob is two changes: take 200 from one account, add 200 to the other. Four things can go wrong, and each has its own ACID property.

| What can go wrong | Property | What handles it here |
|---|---|---|
| The program stops between the two changes | **Atomicity** | One transaction around the whole transfer |
| A balance goes negative or the amount makes no sense | **Consistency** | `CHECK` constraints and foreign keys |
| Two transfers use the same balance at the same time | **Isolation** | Row locks, or SERIALIZABLE with a retry |
| The server crashes just after saying "done" | **Durability** | PostgreSQL's write-ahead log |

---

## 🔍 Key Findings

1. **PostgreSQL's default isolation level can lose an update.** When the code reads a balance, subtracts in Python and writes the answer back, two transfers of 700 both succeed from an account holding 1,000.
2. **The `CHECK` constraint doesn't notice.** Alice ends on 300, which is a valid balance. No error is raised anywhere.
3. **Reconciliation does notice.** Rebuilding the balance from the log gives -400 against a stored 300, a break of 700.
4. **SERIALIZABLE stops it, but the program has to retry.** PostgreSQL cancels one transaction with error `40001`. On the second try it reads the new balance and refuses the transfer.
5. **Letting the database subtract is enough here.** With `SET balance = balance - 700`, the total stays right at both isolation levels.

---

## 🧭 How a Transfer Works

```mermaid
flowchart TD
    A["transfer_funds(from, to, amount)"] --> B{"Valid amount and<br/>two different accounts?"}
    B -- No --> X["ValueError, nothing saved"]
    B -- Yes --> C["BEGIN"]
    C --> D["Update both balances,<br/>lower account id first"]
    D --> E["Write SUCCESS to the log"]
    E --> F["COMMIT"]
    D -- "Not enough money" --> G["ROLLBACK both updates"]
    D -- "Account doesn't exist" --> Y["ROLLBACK, ValueError"]
    G --> H["Write FAILED to the log<br/>in a new transaction"]
```

Two details that matter:

- **The lower account id is always updated first.** If Alice pays Bob while Bob pays Alice, both transfers lock the rows in the same order, so one waits for the other instead of deadlocking.
- **Failures are logged separately.** A log row written inside the failed transaction would be rolled back with it.

---

## 🧱 Database Design

```mermaid
erDiagram
    accounts ||--o{ transaction_log : "from_account"
    accounts ||--o{ transaction_log : "to_account"
    accounts {
        serial account_id PK
        text owner_name
        numeric opening_balance
        numeric balance
    }
    transaction_log {
        serial txn_id PK
        int from_account FK
        int to_account FK
        numeric amount
        text status
        text reason
        timestamptz created_at
    }
```

| Rule in the database | What it stops |
|---|---|
| `CHECK (balance >= 0)` | Overdrawn accounts |
| `CHECK (amount > 0)` | Zero and negative transfers |
| `CHECK (from_account <> to_account)` | Paying yourself |
| Foreign keys to `accounts` | Log entries for accounts that don't exist |
| `NUMERIC(12,2)` | Rounding errors that ordinary decimals (floats) would bring |

---

## 🧪 The Four ACID Tests

### Atomicity: all or nothing

Bob tries to send 999,999 that he doesn't have. Alice is credited first, then Bob's debit fails, and the rollback takes Alice's credit back as well.

```
After: Alice 800.00, Bob 700.00
Transfer failed and rolled back: 999999 from account 2 to 1 (insufficient balance)
After: Alice 800.00, Bob 700.00
```

### Consistency: the rules always hold

The tests skip the Python code and send bad rows straight to PostgreSQL: a negative balance, a negative amount, a transfer to the same account, an unknown account and an invalid status. All five are refused.

### Isolation: two transfers at once

Two threads each try to send 700 out of Alice's 1,000. A barrier makes both read the balance before either one writes.

```mermaid
sequenceDiagram
    participant A as Thread A
    participant DB as Alice's balance
    participant B as Thread B
    A->>DB: read 1000
    B->>DB: read 1000
    A->>DB: write 1000 - 700 = 300
    B->>DB: write 1000 - 700 = 300
    Note over DB: 1400 was sent, but only 700 was taken
```

| Transfer | Isolation level | What happens | Total money |
|---|---|---|---|
| Risky (subtract in Python) | READ COMMITTED | Both succeed, one debit is lost | **2,200** ❌ |
| Risky (subtract in Python) | SERIALIZABLE | One succeeds, one gets error `40001` | 1,500 ✅ |
| Safe (subtract in SQL) | READ COMMITTED | One succeeds, the `CHECK` constraint stops the other | 1,500 ✅ |
| Safe (subtract in SQL) | SERIALIZABLE | One succeeds, one gets error `40001` | 1,500 ✅ |

<details>
<summary><b>Output of the risky transfer at both levels</b></summary>

```
=== risky transfer, READ COMMITTED ===
  [Thread-A] read balance: 1000.00
  [Thread-B] read balance: 1000.00
  [Thread-B] SUCCESS: transferred 700
  [Thread-A] SUCCESS: transferred 700
  Alice 300.00, Bob 1900.00, total 2200.00 (should be 1500.00)
  Alice: log says -400.00, account says 300.00 -> BREAK of 700.00
  Bob: log says 1900.00, account says 1900.00 -> OK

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

</details>

All four runs are in [docs/concurrency_results.txt](docs/concurrency_results.txt).

### Durability: surviving a crash

The script commits a transfer of 200, takes 300 in a second transaction without committing it, then waits while the server is stopped with no clean shutdown.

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

---

## 🧾 Reconciliation and Statements

Two SQL views in `sql/views.sql` check the books:

| View | What it answers | SQL used |
|---|---|---|
| `reconciliation` | Does each balance equal opening + money in - money out? | CTE, `SUM ... FILTER`, `LEFT JOIN` |
| `account_statement` | What moved, and what was the balance after it? | `UNION ALL`, `SUM() OVER (PARTITION BY ...)` |

After the risky transfer, `reconciliation` shows:

| Account | Opening | Money in | Money out | Expected | Actual | Difference |
|---|---:|---:|---:|---:|---:|---:|
| Alice | 1,000 | 0 | 1,400 | -400 | 300 | **700** |
| Bob | 500 | 1,400 | 0 | 1,900 | 1,900 | 0 |

---

## 🔧 Issues Found and Fixed

Problems in the first version of this repository:

| # | Issue | Cause | Fix |
|---|---|---|---|
| 1 | The isolation test ended the same way at both levels | The SQL did the subtraction, so the second transfer was refused either way | Added the risky read-then-write version, which shows the difference |
| 2 | The two threads could simply run one after the other | Nothing made them overlap | A `threading.Barrier` holds each one until both have read the balance |
| 3 | A negative amount moved money backwards | Neither Python nor the database checked it | Checked in both places |
| 4 | Failed transfers left no trace | The log allowed `FAILED`, but nothing wrote it | Logged with a reason, in a separate transaction |
| 5 | The rollback demo had nothing to undo | The first update was the one that failed | The failing update now comes second |
| 6 | Amounts were floats | `0.1 + 0.2` isn't exactly `0.3` in a float | `Decimal` in Python, `NUMERIC` in the database |
| 7 | The database password belonged in the code | The connection string was typed into two files | Moved to a `.env` file that Git ignores |

---

## 💻 How to Run It

These steps are for Windows. Use Command Prompt, not PowerShell.

1. **Install** [Python](https://www.python.org/downloads/) (tick "Add python.exe to PATH") and [PostgreSQL](https://www.postgresql.org/download/windows/). Remember the password you choose for the `postgres` user.
2. **Get the project**
   ```bat
   git clone https://github.com/CryptedBlade/postgres-acid-transaction-ledger.git
   cd postgres-acid-transaction-ledger
   ```
   No Git? Click Code, then Download ZIP, and open Command Prompt in the unzipped folder.
3. **Install the libraries**
   ```bat
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. **Create the database.** Open "SQL Shell (psql)" from the Start menu, press Enter until it asks for the password, then run:
   ```sql
   CREATE DATABASE acid_ledger;
   ```
5. **Add your password.** Replace `YOUR_PASSWORD` in the file this opens, then save it:
   ```bat
   copy .env.example .env
   notepad .env
   ```
   Symbols need a code: `@` is `%40`, `/` is `%2F`, `#` is `%23`, `%` is `%25`.
6. **Run it**
   ```bat
   python src/transfer.py
   python src/concurrency_test.py
   python -m pytest
   ```

Every script deletes and rebuilds the tables in `acid_ledger`, so each run starts from Alice 1,000 and Bob 500.

On Mac or Linux, use `source venv/bin/activate` and `cp` in place of `venv\Scripts\activate` and `copy`.

<details>
<summary><b>Running the crash test</b></summary>

This stops every database on your PostgreSQL server, so only do it on your own computer.

1. Run `python src/durability_test.py` and wait for step 3.
2. Open a second Command Prompt with "Run as administrator" and run these, changing `16` to your version:
   ```bat
   "C:\Program Files\PostgreSQL\16\bin\pg_ctl" stop -D "C:\Program Files\PostgreSQL\16\data" -m immediate
   net start postgresql-x64-16
   ```
3. Go back to the first window and press Enter.

On Mac or Linux, use `pg_ctl stop -D <data directory> -m immediate`, then `pg_ctl start -D <data directory>`.

</details>

<details>
<summary><b>If something goes wrong</b></summary>

| Message | Fix |
|---|---|
| `DATABASE_URL is not set` | Do step 5, and check the file is named exactly `.env` |
| `password authentication failed` | The password in `.env` is wrong |
| `database "acid_ledger" does not exist` | Do step 4 |
| `connection refused` | Start PostgreSQL in the Windows Services app |
| `No module named ...` | Run `venv\Scripts\activate`, then the `pip install` line again |

</details>

---

## 📁 Repository Structure

```
postgres-acid-transaction-ledger/
├── sql/
│   ├── schema.sql               # Tables, constraints and the two accounts
│   └── views.sql                # Reconciliation and account statement
├── src/
│   ├── db.py                    # Connection and reset
│   ├── transfer.py              # The transfer, and the atomicity demo
│   ├── concurrency_test.py      # Isolation demo
│   └── durability_test.py       # Crash demo
├── tests/
│   ├── conftest.py              # Fresh tables before every test
│   └── test_ledger.py           # 27 tests
├── docs/
│   ├── how-it-works.md          # Everything explained for a beginner
│   ├── concurrency_results.txt  # Saved output
│   └── durability_results.txt   # Saved output
├── .env.example
├── requirements.txt
└── README.md
```

New to databases? Start with [docs/how-it-works.md](docs/how-it-works.md).

---

## 🚧 Limitations

- **Two made-up accounts.** There are no logins, currencies, fees or interest.
- **`transfer_funds()` has no retry.** It runs under READ COMMITTED, where it's safe because the database does the subtraction. Under SERIALIZABLE it would need the retry used in `concurrency_test.py`.
- **The log can still be edited.** Anyone with database access can change a row in it.
- **The crash test stops the server only.** It doesn't test a power cut or a failed disk.
- **Tested on PostgreSQL 16 on Linux.** The Windows steps haven't been tested yet.

---

## 🚀 Next Steps

- Block updates and deletes on `transaction_log`, so history can't be changed.
- Store each transfer as separate debit and credit entries (double-entry bookkeeping).
- Give each request its own ID, so sending it twice can't move the money twice.
- Run the tests automatically on every push with GitHub Actions.

---

## 👤 Author

**Harshvardhan Singh**
B.Tech, Electronics & Computer Engineering

[GitHub](https://github.com/CryptedBlade) · [LinkedIn](https://linkedin.com/in/harshhhhhh) · [Portfolio](https://harshhhhhdata.lovable.app)
