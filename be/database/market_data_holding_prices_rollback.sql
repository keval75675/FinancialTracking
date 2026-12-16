-- =====================================================================
-- Rollback of database/market_data_holding_prices.sql
--
--     psql -v ON_ERROR_STOP=1 -d <database> -f database/market_data_holding_prices_rollback.sql
--
-- MF / STOCK holdings get their price back on the holding: the latest
-- price of their master (0 when it has none), with the value and profit
-- worked out from it - as the previous application version stores them.
-- Run BEFORE database/market_data_rollback.sql (the master prices are
-- needed).
--
-- Not reverted: the master prices / MIGRATION prices (removed by
-- market_data_rollback.sql), the invested amount of sold out holdings
-- (0), the columns staying nullable.
--
-- Safe to run again. Runs in its own transaction.
-- =====================================================================

BEGIN;

DO $$
BEGIN
    IF to_regclass('investment_holdings') IS NULL OR to_regclass('investment_master') IS NULL THEN
        RAISE EXCEPTION 'market_data_holding_prices_rollback.sql: missing table(s) investment_holdings / investment_master';
    END IF;

    IF NOT EXISTS (
        SELECT 1
          FROM information_schema.columns
         WHERE table_schema = current_schema()
           AND table_name = 'investment_master'
           AND column_name = 'last_price'
    ) THEN
        RAISE EXCEPTION 'market_data_holding_prices_rollback.sql: investment_master.last_price missing - run it before database/market_data_rollback.sql';
    END IF;
END
$$;

UPDATE investment_holdings h
   SET current_price = COALESCE(m.last_price, 0),
       current_value = ROUND(h.units * COALESCE(m.last_price, 0), 2),
       profit_loss = ROUND(h.units * COALESCE(m.last_price, 0) - COALESCE(h.invested_amount, 0), 2),
       profit_percentage = CASE
           WHEN COALESCE(h.invested_amount, 0) > 0 THEN ROUND(
               (h.units * COALESCE(m.last_price, 0) - h.invested_amount) * 100 / h.invested_amount,
               2
           )
           ELSE 0
       END,
       last_updated = COALESCE(m.last_price_date::timestamp, h.last_updated)
  FROM investment_master m
 WHERE m.id = h.investment_id
   AND m.investment_type IN ('MF', 'STOCK');

COMMENT ON COLUMN investment_holdings.current_price IS NULL;
COMMENT ON COLUMN investment_holdings.current_value IS NULL;

COMMIT;
