# How it works, step by step

## The problem

Alice sends Bob 200. For a computer that is two changes: take 200 from Alice,
add 200 to Bob. If the program stops between them, 200 disappears.

A **transaction** is a group of changes that the database treats as one. It
ends with **COMMIT** (keep everything) or **ROLLBACK** (undo everything).
ACID is four promises about transactions:

| Letter | Promise | In this project |
|---|---|---|
| Atomicity | All of it happens or none of it | Both sides of a transfer |
| Consistency | The data never breaks the rules | No negative balances |
| Isolation | Transactions running together don't spoil each other | Two transfers from one account |
| Durability | What's committed survives a crash | Crashing the server |

## Step 1: the tables (`sql/schema.sql`)

- `accounts` has one row per person: the opening balance and the balance now.
- `transaction_log` has one row per transfer: who, to whom, how much, and
  whether it worked.

`CHECK (balance >= 0)` is a rule the database enforces itself. Even if the
Python code has a bug, PostgreSQL refuses to store a negative balance.

Money is stored as `NUMERIC(12,2)`, which is exact. Ordinary decimal numbers
in Python (floats) aren't: `0.1 + 0.2` gives `0.30000000000000004`.

## Step 2: a transfer (`src/transfer.py`)

`transfer_funds(1, 2, 200)` does this:

1. Checks the request makes sense: a positive amount, two different accounts.
2. Begins a transaction.
3. Updates both balances.
4. Writes a row in the log.
5. Commits.

If something fails in 3 or 4, everything since step 2 is undone.

Not having enough money is saved as a `FAILED` row. That happens in a second
transaction, because the first one was undone, and a log row inside it would
have been undone with it.

The code always updates the account with the lower number first. If Alice pays
Bob at the moment Bob pays Alice, each transfer could otherwise lock one
account and wait forever for the other. That is a **deadlock**. Using the same
order every time means one simply waits for the other to finish.

## Step 3: two transfers at once (`src/concurrency_test.py`)

Alice has 1000. Two transfers of 700 start together. Only one can be allowed.

The risky version goes wrong like this:

| Transfer A | Transfer B | Alice's balance |
|---|---|---|
| reads 1000 | | 1000 |
| | reads 1000 | 1000 |
| writes 1000 - 700 | | 300 |
| | writes 1000 - 700 | 300 |

Bob received 700 twice, but Alice only paid once. This is a **lost update**.

There are two ways to stop it:

- **Let the database subtract.** With `balance = balance - 700`, the second
  transfer waits for the first, then works from the new balance of 300. That
  would give -400, so the `CHECK` rule refuses it.
- **Use a stricter isolation level.** `READ COMMITTED` is the default and only
  promises that you read committed data. `SERIALIZABLE` promises the result is
  the same as running the transactions one after another. When PostgreSQL
  can't keep that promise it stops one with an error, and the program has to
  try again.

The `Barrier` in the code makes each thread wait until both have read the
balance. Without it, one thread often finishes before the other begins and the
problem doesn't show up.

## Step 4: checking the books (`sql/views.sql`)

A view is a saved query that you use like a table.

`reconciliation` works out what each balance should be: opening balance, plus
money in, minus money out. Then it compares that with the stored balance. In
the risky case it reports a break of 700 on Alice's account, even though no
error was raised anywhere.

`account_statement` lists each movement with the balance after it. The running
total comes from a **window function**, `SUM(...) OVER (...)`, which adds up
the rows so far without squashing them into one.

## Step 5: a crash (`src/durability_test.py`)

The script commits a transfer of 200, takes 300 in a second transaction
without committing, and waits for you to crash the server. Afterwards the 200
is still there and the 300 never happened.

This works because PostgreSQL writes changes to a file called the
**write-ahead log** and makes sure it's on disk before it says "committed".
When it starts after a crash, it reads that file to restore what was committed.

## Step 6: the tests (`tests/test_ledger.py`)

`python -m pytest` runs 27 checks on all of this except the crash, which needs
you to stop the server by hand. Each check starts with fresh tables.
