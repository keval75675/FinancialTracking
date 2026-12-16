-- ============================================================
-- Rollback of database/liability_tracking.sql
--
-- Drops the liability tables (and their indexes / constraints).
-- Transactions are not touched. ALL LIABILITY DATA IS LOST.
-- ============================================================

BEGIN;

DROP TABLE IF EXISTS liability_payments;
DROP TABLE IF EXISTS liabilities;

COMMIT;
