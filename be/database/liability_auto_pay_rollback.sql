-- ============================================================
-- Rollback of database/liability_auto_pay.sql
--
-- The EMI auto-pay recurring transactions become plain recurring
-- transactions again (posting a fixed amount) - pause or delete them
-- first. Loans, payments and posted transactions are kept.
-- ============================================================

BEGIN;

DROP INDEX IF EXISTS ux_recurring_transactions_liability;

ALTER TABLE recurring_transactions
    DROP CONSTRAINT IF EXISTS fk_recurring_transactions_liability;

ALTER TABLE recurring_transactions
    DROP COLUMN IF EXISTS liability_id;

COMMIT;
