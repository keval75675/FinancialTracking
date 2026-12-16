-- =====================================================================
-- Rollback of database/market_data.sql
--
--     psql -v ON_ERROR_STOP=1 -d <database> -f database/market_data_rollback.sql
--
-- WARNING: the price history, the job runs and the history load
-- progress are DELETED, and so are the identifiers / latest prices of the
-- investment master. Back up first if the data is needed.
--
-- Kept:
--   - every investment master row (also the ones created by the market
--     data jobs - they stay as plain shared masters), holdings and
--     transactions.
--   - merges done by the market data sync (cannot be undone).
--
-- Safe to run again. Runs in its own transaction.
-- =====================================================================

BEGIN;

DROP TABLE IF EXISTS market_data_backfill_items;

DROP TABLE IF EXISTS market_data_sync_runs;

DROP TABLE IF EXISTS investment_price_history;

DROP INDEX IF EXISTS ux_investment_master_amfi_code;
DROP INDEX IF EXISTS ux_investment_master_nse_symbol;
DROP INDEX IF EXISTS ux_investment_master_bse_code;
DROP INDEX IF EXISTS ix_investment_master_isin;
DROP INDEX IF EXISTS ix_investment_master_type_name;

ALTER TABLE investment_master DROP CONSTRAINT IF EXISTS ck_investment_master_data_source;
ALTER TABLE investment_master DROP CONSTRAINT IF EXISTS ck_investment_master_plan_type;
ALTER TABLE investment_master DROP CONSTRAINT IF EXISTS ck_investment_master_option_type;
ALTER TABLE investment_master DROP CONSTRAINT IF EXISTS ck_investment_master_price;

ALTER TABLE investment_master DROP COLUMN IF EXISTS amfi_code;
ALTER TABLE investment_master DROP COLUMN IF EXISTS isin_reinvest;
ALTER TABLE investment_master DROP COLUMN IF EXISTS scheme_type;
ALTER TABLE investment_master DROP COLUMN IF EXISTS plan_type;
ALTER TABLE investment_master DROP COLUMN IF EXISTS option_type;
ALTER TABLE investment_master DROP COLUMN IF EXISTS nse_symbol;
ALTER TABLE investment_master DROP COLUMN IF EXISTS nse_series;
ALTER TABLE investment_master DROP COLUMN IF EXISTS bse_code;
ALTER TABLE investment_master DROP COLUMN IF EXISTS bse_group;
ALTER TABLE investment_master DROP COLUMN IF EXISTS data_source;
ALTER TABLE investment_master DROP COLUMN IF EXISTS last_price;
ALTER TABLE investment_master DROP COLUMN IF EXISTS last_price_date;
ALTER TABLE investment_master DROP COLUMN IF EXISTS previous_close;
ALTER TABLE investment_master DROP COLUMN IF EXISTS price_source;
ALTER TABLE investment_master DROP COLUMN IF EXISTS last_synced_at;
ALTER TABLE investment_master DROP COLUMN IF EXISTS missing_since;
ALTER TABLE investment_master DROP COLUMN IF EXISTS history_from;

COMMENT ON COLUMN investment_master.exchange IS NULL;

COMMIT;
