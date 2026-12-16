-- =====================================================================
-- Market data - prices of the mutual funds and stocks (Indian market)
--
-- Run once on the existing database (safe to run again - every step
-- checks what is already there):
--
--     psql -v ON_ERROR_STOP=1 -d <database> -f database/market_data.sql
--
-- Run after database/gold_saving_schemes.sql.
-- Requires PostgreSQL 13+ (gen_random_uuid()).
-- Rollback: database/market_data_rollback.sql
--
-- ---------------------------------------------------------------------
-- Design
-- ---------------------------------------------------------------------
-- The investment master becomes the list of the Indian mutual funds and
-- stocks, kept up to date by jobs (app/jobs/market_data_job.py):
--
--   AMFI NAVAll.txt        mutual funds (Direct + Growth) + latest NAV
--   NSE / BSE equity list  stocks (every series / group, SME included)
--   NSE / BSE bhavcopy     day end prices
--   MFapi.in / bhavcopy    5 years of history - one-time load
--
-- The price of an MF / STOCK belongs to the master (one price for every
-- user): investment_master.last_price + investment_price_history. Every
-- other type (GOLD, NPS, SSY, NSC ...) keeps its price / value on the
-- holding, as before.
--
-- A stock listed on both exchanges is ONE master (one ISIN) with its
-- nse_symbol and bse_code, and a price on each market in the history.
-- investment_master.exchange (NSE / BSE) tells which one is used.
-- Mutual funds (and ETFs not traded on an exchange) use the market 'NAV'.
--
-- This script only ADDS to the schema - no existing data is removed and
-- the holdings keep their prices. Moving the MF / STOCK prices off the
-- holdings is a later script, shipped with the code that reads them
-- from the master.
--
-- Changes
--   1. investment_master - identifiers (AMFI code, NSE symbol, BSE code
--      ...), data_source, latest price; one shared master per AMFI code
--      / NSE symbol / BSE code; existing rows: data_source and AMFI code
--      filled (first run only).
--   2. investment_price_history - day end price per investment, market
--      and day.
--   3. market_data_sync_runs - log of the job runs (one RUNNING run per
--      job type).
--   4. market_data_backfill_items - progress of the one-time history
--      loads (resume after a stop).
--
-- Values of the CHECK constraints: app/constants/market_data.py
-- Models: app/models/investment_master.py, app/models/market_data.py
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 0. The tables this script builds on must exist
-- ---------------------------------------------------------------------
DO $$
DECLARE
    missing text;
BEGIN
    SELECT string_agg(required.name, ', ')
      INTO missing
      FROM unnest(ARRAY[
               'users',
               'investment_accounts',
               'investment_master',
               'investment_holdings',
               'investment_transactions'
           ]) AS required(name)
     WHERE to_regclass(required.name) IS NULL;

    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'market_data.sql: missing table(s): %', missing;
    END IF;
END
$$;

-- ---------------------------------------------------------------------
-- 1. investment_master
-- ---------------------------------------------------------------------

-- Identifiers of the mutual funds
-- amfi_code: on the first run, filled from code for the funds whose code
-- is an AMFI scheme code (5 - 6 digits, as the CAS import stores it).
-- A shared code used by two shared funds is left empty (the first sync
-- merges them).
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'investment_master'
           AND column_name = 'amfi_code'
    ) THEN
        ALTER TABLE investment_master ADD COLUMN amfi_code VARCHAR(20);

        UPDATE investment_master m
           SET amfi_code = btrim(m.code)
         WHERE m.investment_type = 'MF'
           AND btrim(m.code) ~ '^[0-9]{5,6}$'
           AND (
               m.user_id IS NOT NULL
               OR NOT EXISTS (
                   SELECT 1
                     FROM investment_master other
                    WHERE other.user_id IS NULL
                      AND other.id <> m.id
                      AND other.investment_type = 'MF'
                      AND btrim(other.code) = btrim(m.code)
               )
           );
    END IF;
END
$$;

ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS isin_reinvest VARCHAR(30);
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS scheme_type VARCHAR(100);
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS plan_type VARCHAR(10);
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS option_type VARCHAR(10);

-- Identifiers of the stocks
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS nse_symbol VARCHAR(30);
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS nse_series VARCHAR(10);
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS bse_code VARCHAR(20);
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS bse_group VARCHAR(10);

-- Where the details come from. On the first run the shared funds /
-- stocks are marked as created by the CAS import (the only way shared
-- MF / STOCK masters were created so far); everything else is MANUAL.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'investment_master'
           AND column_name = 'data_source'
    ) THEN
        ALTER TABLE investment_master
            ADD COLUMN data_source VARCHAR(10) NOT NULL DEFAULT 'MANUAL';

        UPDATE investment_master
           SET data_source = 'CAS'
         WHERE user_id IS NULL
           AND investment_type IN ('MF', 'STOCK');
    END IF;
END
$$;

-- Latest price
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS last_price NUMERIC(18, 6);
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS last_price_date DATE;
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS previous_close NUMERIC(18, 6);
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS price_source VARCHAR(10);

-- Sync bookkeeping
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS last_synced_at TIMESTAMPTZ;
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS missing_since DATE;
ALTER TABLE investment_master ADD COLUMN IF NOT EXISTS history_from DATE;

-- Rules (dropped and added again, so a re-run brings them up to date)
ALTER TABLE investment_master
    DROP CONSTRAINT IF EXISTS ck_investment_master_data_source;
ALTER TABLE investment_master
    ADD CONSTRAINT ck_investment_master_data_source
    CHECK (data_source IN ('MANUAL', 'CAS', 'AMFI', 'NSE', 'BSE'));

ALTER TABLE investment_master
    DROP CONSTRAINT IF EXISTS ck_investment_master_plan_type;
ALTER TABLE investment_master
    ADD CONSTRAINT ck_investment_master_plan_type
    CHECK (plan_type IS NULL OR plan_type IN ('DIRECT', 'REGULAR'));

ALTER TABLE investment_master
    DROP CONSTRAINT IF EXISTS ck_investment_master_option_type;
ALTER TABLE investment_master
    ADD CONSTRAINT ck_investment_master_option_type
    CHECK (option_type IS NULL OR option_type IN ('GROWTH', 'IDCW'));

-- The latest price comes with its date and source - or none of them.
-- IS NOT NULL is spelled out: a NULL compared (> 0, IN) is unknown, and a
-- CHECK that is unknown passes.
ALTER TABLE investment_master
    DROP CONSTRAINT IF EXISTS ck_investment_master_price;
ALTER TABLE investment_master
    ADD CONSTRAINT ck_investment_master_price
    CHECK (
        (
            last_price IS NULL
            AND last_price_date IS NULL
            AND price_source IS NULL
            AND previous_close IS NULL
        )
        OR (
            last_price IS NOT NULL
            AND last_price > 0
            AND last_price_date IS NOT NULL
            AND price_source IS NOT NULL
            AND price_source IN (
                'AMFI', 'MFAPI', 'NSE', 'BSE', 'YFINANCE', 'CAS', 'MANUAL', 'MIGRATION'
            )
            AND (previous_close IS NULL OR previous_close > 0)
        )
    );

-- Matching by ISIN (market data, CAS import) - case-insensitive. Not
-- unique: existing shared duplicates are merged by the first sync.
CREATE INDEX IF NOT EXISTS ix_investment_master_isin
    ON investment_master (upper(isin));

-- Listing / search of the master page
CREATE INDEX IF NOT EXISTS ix_investment_master_type_name
    ON investment_master (investment_type, name);

-- One shared master per identifier (private copies never clash)
CREATE UNIQUE INDEX IF NOT EXISTS ux_investment_master_amfi_code
    ON investment_master (amfi_code)
    WHERE user_id IS NULL AND amfi_code IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_investment_master_nse_symbol
    ON investment_master (nse_symbol)
    WHERE user_id IS NULL AND nse_symbol IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_investment_master_bse_code
    ON investment_master (bse_code)
    WHERE user_id IS NULL AND bse_code IS NOT NULL;

-- Shared funds / stocks sharing an ISIN - reported, merged by the sync
DO $$
DECLARE
    duplicates integer;
BEGIN
    SELECT COUNT(*)
      INTO duplicates
      FROM (
          SELECT upper(isin)
            FROM investment_master
           WHERE user_id IS NULL
             AND isin IS NOT NULL
             AND investment_type IN ('MF', 'STOCK')
           GROUP BY investment_type, upper(isin)
          HAVING COUNT(*) > 1
      ) AS shared_duplicates;

    IF duplicates > 0 THEN
        RAISE NOTICE 'market_data.sql: % ISIN(s) used by more than one shared fund / stock - merged by the first market data sync', duplicates;
    END IF;
END
$$;

-- ---------------------------------------------------------------------
-- 2. Price history
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS investment_price_history (
    -- Deleting a master deletes its prices
    investment_id UUID NOT NULL,

    -- NSE / BSE (stocks, ETFs) or NAV (mutual funds)
    market VARCHAR(10) NOT NULL,

    -- Trading day / NAV date
    price_date DATE NOT NULL,

    -- Close / NAV
    close NUMERIC(18, 6) NOT NULL,

    -- Exchange prices only (0 when not traded that day)
    open NUMERIC(18, 6),
    high NUMERIC(18, 6),
    low NUMERIC(18, 6),
    previous_close NUMERIC(18, 6),
    volume BIGINT,

    -- AMFI / MFAPI / NSE / BSE / YFINANCE / CAS / MANUAL / MIGRATION
    source VARCHAR(10) NOT NULL,

    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),

    -- Also the index of the date range queries - no surrogate id, the
    -- table holds millions of rows
    CONSTRAINT investment_price_history_pkey
        PRIMARY KEY (investment_id, market, price_date),

    CONSTRAINT fk_investment_price_history_investment
        FOREIGN KEY (investment_id) REFERENCES investment_master (id)
        ON DELETE CASCADE,

    CONSTRAINT ck_investment_price_history_market
        CHECK (market IN ('NSE', 'BSE', 'NAV')),

    CONSTRAINT ck_investment_price_history_source
        CHECK (source IN ('AMFI', 'MFAPI', 'NSE', 'BSE', 'YFINANCE', 'CAS', 'MANUAL', 'MIGRATION')),

    CONSTRAINT ck_investment_price_history_values
        CHECK (
            close > 0
            AND (open IS NULL OR open >= 0)
            AND (high IS NULL OR high >= 0)
            AND (low IS NULL OR low >= 0)
            AND (previous_close IS NULL OR previous_close >= 0)
            AND (volume IS NULL OR volume >= 0)
        )
);

-- Latest day loaded per market (daily job catch-up)
CREATE INDEX IF NOT EXISTS ix_investment_price_history_market_date
    ON investment_price_history (market, price_date);

-- ---------------------------------------------------------------------
-- 3. Job runs
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS market_data_sync_runs (
    id UUID NOT NULL DEFAULT gen_random_uuid(),

    -- MF_DAILY / MF_BACKFILL / STOCK_MASTER / STOCK_DAILY / STOCK_BACKFILL
    job_type VARCHAR(20) NOT NULL,

    -- SCHEDULER / MANUAL (refresh button) / CLI
    trigger_type VARCHAR(10) NOT NULL,

    -- User who pressed refresh - kept empty if the user is deleted
    triggered_by INTEGER,

    -- RUNNING / SUCCESS / PARTIAL / FAILED
    status VARCHAR(10) NOT NULL DEFAULT 'RUNNING',

    -- Day of the prices (daily jobs) / range of a history load
    data_date DATE,
    from_date DATE,
    to_date DATE,

    rows_read INTEGER NOT NULL DEFAULT 0,
    masters_created INTEGER NOT NULL DEFAULT 0,
    masters_updated INTEGER NOT NULL DEFAULT 0,
    masters_merged INTEGER NOT NULL DEFAULT 0,
    masters_deactivated INTEGER NOT NULL DEFAULT 0,
    prices_upserted INTEGER NOT NULL DEFAULT 0,
    conflicts INTEGER NOT NULL DEFAULT 0,

    warnings JSONB,
    error_message TEXT,

    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    duration_ms INTEGER,

    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),

    CONSTRAINT market_data_sync_runs_pkey PRIMARY KEY (id),

    CONSTRAINT fk_market_data_sync_runs_user
        FOREIGN KEY (triggered_by) REFERENCES users (id)
        ON DELETE SET NULL,

    CONSTRAINT ck_market_data_sync_runs_job_type
        CHECK (job_type IN ('MF_DAILY', 'MF_BACKFILL', 'STOCK_MASTER', 'STOCK_DAILY', 'STOCK_BACKFILL')),

    CONSTRAINT ck_market_data_sync_runs_trigger_type
        CHECK (trigger_type IN ('SCHEDULER', 'MANUAL', 'CLI')),

    CONSTRAINT ck_market_data_sync_runs_status
        CHECK (status IN ('RUNNING', 'SUCCESS', 'PARTIAL', 'FAILED')),

    -- finished <=> completed_at
    CONSTRAINT ck_market_data_sync_runs_completed
        CHECK ((status = 'RUNNING') = (completed_at IS NULL)),

    CONSTRAINT ck_market_data_sync_runs_counts
        CHECK (
            rows_read >= 0
            AND masters_created >= 0
            AND masters_updated >= 0
            AND masters_merged >= 0
            AND masters_deactivated >= 0
            AND prices_upserted >= 0
            AND conflicts >= 0
            AND (duration_ms IS NULL OR duration_ms >= 0)
        ),

    CONSTRAINT ck_market_data_sync_runs_dates
        CHECK (from_date IS NULL OR to_date IS NULL OR from_date <= to_date)
);

-- Latest runs of a job (status panel / history)
CREATE INDEX IF NOT EXISTS ix_market_data_sync_runs_job_started
    ON market_data_sync_runs (job_type, started_at);

-- One running run per job type - a second refresh is refused
CREATE UNIQUE INDEX IF NOT EXISTS ux_market_data_sync_runs_running
    ON market_data_sync_runs (job_type)
    WHERE status = 'RUNNING';

-- ---------------------------------------------------------------------
-- 4. Progress of the one-time history loads
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS market_data_backfill_items (
    -- MF_BACKFILL / STOCK_BACKFILL
    job_type VARCHAR(20) NOT NULL,

    -- MF_BACKFILL: AMFI scheme code
    -- STOCK_BACKFILL: '<market>:<trading day>', e.g. 'NSE:2024-07-08'
    item_key VARCHAR(60) NOT NULL,

    -- PENDING / DONE / FAILED / SKIPPED (nothing to load, e.g. holiday)
    status VARCHAR(10) NOT NULL DEFAULT 'PENDING',

    attempts INTEGER NOT NULL DEFAULT 0,
    rows_loaded INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,

    -- Run that last worked on the item
    run_id UUID,

    done_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),

    CONSTRAINT market_data_backfill_items_pkey PRIMARY KEY (job_type, item_key),

    CONSTRAINT fk_market_data_backfill_items_run
        FOREIGN KEY (run_id) REFERENCES market_data_sync_runs (id)
        ON DELETE SET NULL,

    CONSTRAINT ck_market_data_backfill_items_job_type
        CHECK (job_type IN ('MF_BACKFILL', 'STOCK_BACKFILL')),

    CONSTRAINT ck_market_data_backfill_items_status
        CHECK (status IN ('PENDING', 'DONE', 'FAILED', 'SKIPPED')),

    -- DONE / SKIPPED <=> done_at
    CONSTRAINT ck_market_data_backfill_items_done
        CHECK ((status IN ('DONE', 'SKIPPED')) = (done_at IS NOT NULL)),

    CONSTRAINT ck_market_data_backfill_items_counts
        CHECK (attempts >= 0 AND rows_loaded >= 0)
);

-- Items left to load
CREATE INDEX IF NOT EXISTS ix_market_data_backfill_items_status
    ON market_data_backfill_items (job_type, status);

-- ---------------------------------------------------------------------
-- Documentation
-- ---------------------------------------------------------------------
COMMENT ON COLUMN investment_master.exchange IS
    'STOCK: exchange the price is taken from (NSE / BSE)';
COMMENT ON COLUMN investment_master.amfi_code IS
    'Mutual fund: AMFI scheme code';
COMMENT ON COLUMN investment_master.isin_reinvest IS
    'Mutual fund: ISIN of the IDCW reinvestment option';
COMMENT ON COLUMN investment_master.scheme_type IS
    'Mutual fund: Open Ended / Close Ended / Interval Fund Schemes (AMFI)';
COMMENT ON COLUMN investment_master.plan_type IS
    'Mutual fund: DIRECT / REGULAR';
COMMENT ON COLUMN investment_master.option_type IS
    'Mutual fund: GROWTH / IDCW';
COMMENT ON COLUMN investment_master.nse_symbol IS
    'Stock: NSE trading symbol';
COMMENT ON COLUMN investment_master.nse_series IS
    'Stock: NSE series (EQ, BE, SM ...)';
COMMENT ON COLUMN investment_master.bse_code IS
    'Stock: BSE scrip code';
COMMENT ON COLUMN investment_master.bse_group IS
    'Stock: BSE group (A, B, T, X ...)';
COMMENT ON COLUMN investment_master.data_source IS
    'Where the details come from: MANUAL / CAS / AMFI / NSE / BSE - see app/constants/market_data.py';
COMMENT ON COLUMN investment_master.last_price IS
    'MF / STOCK: latest NAV / close - the price of every holding of the master';
COMMENT ON COLUMN investment_master.last_price_date IS
    'Day of last_price';
COMMENT ON COLUMN investment_master.previous_close IS
    'NAV / close of the trading day before last_price_date (day change)';
COMMENT ON COLUMN investment_master.price_source IS
    'Source of last_price: AMFI / MFAPI / NSE / BSE / YFINANCE / CAS / MANUAL / MIGRATION';
COMMENT ON COLUMN investment_master.last_synced_at IS
    'Last time a market data job found it in its list';
COMMENT ON COLUMN investment_master.missing_since IS
    'First day it was missing from its list - set inactive after some days';
COMMENT ON COLUMN investment_master.history_from IS
    'Oldest price loaded in investment_price_history';

COMMENT ON TABLE investment_price_history IS
    'Day end price (NSE / BSE close, fund NAV) per investment, market and day';
COMMENT ON COLUMN investment_price_history.market IS
    'NSE / BSE (stocks, ETFs) or NAV (mutual funds)';
COMMENT ON COLUMN investment_price_history.source IS
    'AMFI / MFAPI / NSE / BSE / YFINANCE / CAS / MANUAL / MIGRATION - a more trusted source replaces the price';

COMMENT ON TABLE market_data_sync_runs IS
    'Runs of the market data jobs - one RUNNING run per job type';
COMMENT ON TABLE market_data_backfill_items IS
    'Items of the one-time history loads - a stopped load resumes with the items not done';

COMMIT;
