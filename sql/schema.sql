-- Schema for the ACID Transaction Ledger project
-- The CHECK constraint on `balance` is what enforces CONSISTENCY:
-- the database itself will refuse any transaction that would leave
-- an account with a negative balance.

DROP TABLE IF EXISTS transaction_log;
DROP TABLE IF EXISTS accounts;

CREATE TABLE accounts (
    account_id   SERIAL PRIMARY KEY,
    owner_name   TEXT NOT NULL,
    balance      NUMERIC(12,2) NOT NULL CHECK (balance >= 0)
);

CREATE TABLE transaction_log (
    txn_id        SERIAL PRIMARY KEY,
    from_account  INT REFERENCES accounts(account_id),
    to_account    INT REFERENCES accounts(account_id),
    amount        NUMERIC(12,2) NOT NULL,
    status        TEXT CHECK (status IN ('SUCCESS', 'FAILED')),
    created_at    TIMESTAMP DEFAULT now()
);

-- Seed two test accounts
INSERT INTO accounts (owner_name, balance) VALUES
    ('Alice', 1000.00),
    ('Bob', 500.00);
