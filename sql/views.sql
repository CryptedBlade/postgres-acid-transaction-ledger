-- Two views for checking the ledger.

-- A bank statement: every successful transfer, seen from each account's
-- side, with the balance after it. SUM() OVER is a window function that
-- adds up the rows so far for that account.
CREATE OR REPLACE VIEW account_statement AS
WITH movements AS (
    SELECT txn_id, created_at, from_account AS account_id,
           to_account AS other_account, -amount AS change
    FROM transaction_log
    WHERE status = 'SUCCESS'
    UNION ALL
    SELECT txn_id, created_at, to_account, from_account, amount
    FROM transaction_log
    WHERE status = 'SUCCESS'
)
SELECT a.account_id,
       a.owner_name,
       m.txn_id,
       m.created_at,
       m.other_account,
       m.change,
       a.opening_balance
           + SUM(m.change) OVER (PARTITION BY a.account_id ORDER BY m.txn_id)
           AS balance_after
FROM movements m
JOIN accounts a ON a.account_id = m.account_id;

-- Does the stored balance agree with the log?
-- expected = opening balance + money in - money out
CREATE OR REPLACE VIEW reconciliation AS
WITH totals AS (
    SELECT a.account_id,
           COALESCE(SUM(t.amount) FILTER (WHERE t.to_account = a.account_id), 0)   AS money_in,
           COALESCE(SUM(t.amount) FILTER (WHERE t.from_account = a.account_id), 0) AS money_out
    FROM accounts a
    LEFT JOIN transaction_log t
           ON t.status = 'SUCCESS'
          AND a.account_id IN (t.from_account, t.to_account)
    GROUP BY a.account_id
)
SELECT a.account_id,
       a.owner_name,
       a.opening_balance,
       t.money_in,
       t.money_out,
       a.opening_balance + t.money_in - t.money_out             AS expected_balance,
       a.balance                                                AS actual_balance,
       a.balance - (a.opening_balance + t.money_in - t.money_out) AS difference
FROM accounts a
JOIN totals t ON t.account_id = a.account_id;
