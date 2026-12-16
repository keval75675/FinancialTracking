-- =====================================================================
-- Market data - fund / stock prices move from the holdings to the
-- investment master
--
-- Run once, after database/market_data.sql, with the application version
-- that values MF / STOCK holdings from the master (safe to run again):
--
--     psql -v ON_ERROR_STOP=1 -d <database> -f database/market_data_holding_prices.sql
--
-- Rollback: database/market_data_holding_prices_rollback.sql
--
-- ---------------------------------------------------------------------
-- Design
-- ---------------------------------------------------------------------
-- A fund / stock has one price for every user: investment_master
-- .last_price (latest NAV / close of the market data) and
-- investment_price_history. Its holdings keep units, average_price and
-- invested_amount only - current_price, current_value, profit_loss and
-- profit_percentage are worked out when read (units x master price).
-- Every other type (GOLD, NPS, SSY, NSC ...) keeps its price / value on
-- the holding, unchanged.
--
-- Changes
--   1. investment_holdings price columns may be empty.
--   2. Masters without a price get the latest price entered on one of
--      their holdings (the most recently updated holding) - in
--      investment_master.last_price and investment_price_history
--      (source MIGRATION, least trusted: the market data replaces it).
--      No value is lost before the first market data sync.
--   3. MF / STOCK holdings: price columns emptied; sold out ones (0 units)
--      have nothing invested any more (as the CAS import closes them).
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 0. The tables / columns this script builds on must exist
-- ---------------------------------------------------------------------
DO $$
DECLARE
    missing text;
BEGIN
    SELECT string_agg(required.name, ', ')
      INTO missing
      FROM unnest(ARRAY[
               'investment_master',
               'investment_holdings',
               'investment_price_history'
           ]) AS required(name)
     WHERE to_regclass(required.name) IS NULL;

    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'market_data_holding_prices.sql: missing table(s): % - run database/market_data.sql first', missing;
    END IF;

    IF NOT EXISTS (
        SELECT 1
          FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'investment_master'
           AND column_name = 'last_price'
    ) THEN
        RAISE EXCEPTION 'market_data_holding_prices.sql: investment_master.last_price missing - run database/market_data.sql first';
    END IF;
END
$$;

-- ---------------------------------------------------------------------
-- 1. Holding prices may be empty
-- ---------------------------------------------------------------------
ALTER TABLE investment_holdings ALTER COLUMN current_price DROP NOT NULL;
ALTER TABLE investment_holdings ALTER COLUMN current_value DROP NOT NULL;
ALTER TABLE investment_holdings ALTER COLUMN profit_loss DROP NOT NULL;
ALTER TABLE investment_holdings ALTER COLUMN profit_percentage DROP NOT NULL;

-- ---------------------------------------------------------------------
-- 2. Latest holding price -> master (masters without a price only)
-- ---------------------------------------------------------------------
-- Market of the master (as PriceHistoryService.market_of): NAV for a
-- fund, its exchange for a stock (NSE when unknown)
CREATE TEMP TABLE market_data_holding_price ON COMMIT DROP AS
SELECT DISTINCT ON (h.investment_id)
       h.investment_id,
       CASE
           WHEN m.investment_type = 'MF' THEN 'NAV'
           WHEN m.exchange IN ('NSE', 'BSE') THEN m.exchange
           WHEN m.nse_symbol IS NOT NULL THEN 'NSE'
           WHEN m.bse_code IS NOT NULL THEN 'BSE'
           ELSE 'NSE'
       END AS market,
       COALESCE(h.last_updated, h.updated_at, h.created_at, now())::date AS price_date,
       h.current_price AS price
  FROM investment_holdings h
  JOIN investment_master m ON m.id = h.investment_id
 WHERE m.investment_type IN ('MF', 'STOCK')
   AND m.last_price IS NULL
   AND h.current_price > 0
 ORDER BY h.investment_id,
          h.last_updated DESC NULLS LAST,
          h.updated_at DESC NULLS LAST;

INSERT INTO investment_price_history (investment_id, market, price_date, close, source)
SELECT investment_id, market, price_date, price, 'MIGRATION'
  FROM market_data_holding_price
    ON CONFLICT (investment_id, market, price_date) DO NOTHING;

UPDATE investment_master m
   SET last_price = p.price,
       last_price_date = p.price_date,
       previous_close = NULL,
       price_source = 'MIGRATION'
  FROM market_data_holding_price p
 WHERE m.id = p.investment_id
   AND m.last_price IS NULL;

-- ---------------------------------------------------------------------
-- 3. MF / STOCK holdings keep no price
-- ---------------------------------------------------------------------
UPDATE investment_holdings h
   SET current_price = NULL,
       current_value = NULL,
       profit_loss = NULL,
       profit_percentage = NULL
  FROM investment_master m
 WHERE m.id = h.investment_id
   AND m.investment_type IN ('MF', 'STOCK')
   AND (
       h.current_price IS NOT NULL
       OR h.current_value IS NOT NULL
       OR h.profit_loss IS NOT NULL
       OR h.profit_percentage IS NOT NULL
   );

-- Sold out: nothing invested any more
UPDATE investment_holdings h
   SET invested_amount = 0
  FROM investment_master m
 WHERE m.id = h.investment_id
   AND m.investment_type IN ('MF', 'STOCK')
   AND h.units = 0
   AND h.invested_amount <> 0;

-- ---------------------------------------------------------------------
-- Documentation
-- ---------------------------------------------------------------------
COMMENT ON COLUMN investment_holdings.current_price IS
    'GOLD / NPS: rate per unit, VALUE types: current value. Empty for MF / STOCK - priced by investment_master.last_price';
COMMENT ON COLUMN investment_holdings.current_value IS
    'Empty for MF / STOCK - units x investment_master.last_price, worked out when read';

COMMIT;
