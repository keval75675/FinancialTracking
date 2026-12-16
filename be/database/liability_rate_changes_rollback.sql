-- ============================================================
-- Rollback of database/liability_rate_changes.sql
--
-- Drops the rate changes - every loan goes back to the rate it was
-- taken at. ALL RATE CHANGE DATA IS LOST. Loans and payments are kept.
-- ============================================================

BEGIN;

DROP TABLE IF EXISTS liability_rate_changes;

COMMIT;
