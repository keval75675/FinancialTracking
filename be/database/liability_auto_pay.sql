-- ============================================================
-- Liability tracking - EMI auto-pay
--
--   recurring_transactions.liability_id   the recurring transaction is the
--                                         EMI auto-pay of this loan: the
--                                         recurring transaction job posts
--                                         the EMI in force on every due
--                                         date and records the loan payment
--
-- Run after database/liability_tracking.sql (and liability_rate_changes.sql).
--
-- Model:    app/models/recurring_transaction.py (liability_id)
-- Rollback: database/liability_auto_pay_rollback.sql
--
-- Safe to run more than once.
-- ============================================================

BEGIN;

ALTER TABLE recurring_transactions
    ADD COLUMN IF NOT EXISTS liability_id UUID;

-- deleting a loan deletes its auto-pay (posted transactions are kept:
-- transactions.recurring_transaction_id is SET NULL)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'fk_recurring_transactions_liability'
    ) THEN
        ALTER TABLE recurring_transactions
            ADD CONSTRAINT fk_recurring_transactions_liability
            FOREIGN KEY (liability_id) REFERENCES liabilities (id) ON DELETE CASCADE;
    END IF;
END
$$;

-- A loan has at most one EMI auto-pay
CREATE UNIQUE INDEX IF NOT EXISTS ux_recurring_transactions_liability
    ON recurring_transactions (liability_id);

COMMIT;
