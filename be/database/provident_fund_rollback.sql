-- =====================================================================
-- Rollback of database/provident_fund.sql
--
-- Drops the provident fund tables (their indexes and constraints go with
-- them). Existing tables - investment_accounts, transactions, users - are
-- not touched; bank transactions linked to PPF entries are kept.
--
-- WARNING: removes every EPF / PPF account, passbook entry and interest
-- rate. Back up first if the data is needed.
--
-- Safe to run more than once. Runs in its own transaction.
-- =====================================================================

BEGIN;

DROP TABLE IF EXISTS provident_fund_entries;

DROP TABLE IF EXISTS provident_fund_interest_rates;

DROP TABLE IF EXISTS provident_fund_accounts;

COMMIT;
