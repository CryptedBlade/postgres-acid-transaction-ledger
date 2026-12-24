-- Schema for the ACID Transaction Ledger project
-- The CHECK constraints are what enforce CONSISTENCY: the database
-- itself refuses a negative balance, a zero or negative transfer, or a
-- transfer from an account to itself, whatever the Python code does.
--
-- Running this file deletes the old tables and starts again.

DROP VIEW IF EXISTS account_statement;
DROP VIEW IF EXISTS reconciliation;
DROP TABLE IF EXISTS transaction_log;
DROP TABLE IF EXISTS accounts;

CREATE TABLE accounts (
    account_id       SERIAL PRIMARY KEY,
    owner_name       TEXT NOT NULL,
    opening_balance  NUMERIC(12,2) NOT NULL CHECK (opening_balance >= 0),
    balance          NUMERIC(12,2) NOT NULL CHECK (balance >= 0)
);

CREATE TABLE transaction_log (
    txn_id        SERIAL PRIMARY KEY,
    from_account  INT NOT NULL REFERENCES accounts(account_id),
    to_account    INT NOT NULL REFERENCES accounts(account_id),
    amount        NUMERIC(12,2) NOT NULL CHECK (amount > 0),
    status        TEXT NOT NULL CHECK (status IN ('SUCCESS', 'FAILED')),
    reason        TEXT,     -- why a FAILED transfer was refused
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (from_account <> to_account)
);

-- Two test accounts
INSERT INTO accounts (owner_name, opening_balance, balance) VALUES
    ('Alice', 1000.00, 1000.00),
    ('Bob', 500.00, 500.00);
