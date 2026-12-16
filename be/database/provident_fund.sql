-- =====================================================================
-- Provident Fund tracking (EPF + PPF)
--
-- One module for both schemes:
--   EPF - Employees' Provident Fund (salary deductions, EPFO passbook)
--   PPF - Public Provident Fund (deposits from the bank, 15 year scheme)
--
-- Tables
--   provident_fund_accounts        one row per EPF member id / PPF account,
--                                  always linked to an investment account
--   provident_fund_entries         the passbook: opening balance,
--                                  contributions, interest, withdrawals,
--                                  transfers (entered by hand)
--   provident_fund_interest_rates  official rates (user_id empty, seeded
--                                  below) and the user's own rates
--
-- Only what is in the passbook is stored. The balance, interest of the
-- financial years without an INTEREST entry, interest accrued in the
-- current year, PPF maturity date, PPF yearly deposit room (1.5 lakh -
-- a warning only, never a constraint) are derived on read.
--
-- Interest: calculated automatically from the rates. An INTEREST entry
-- (one per account and financial year - interest_fy) is the interest as
-- credited / edited by the user and replaces the calculated one for that
-- year. Deleting it goes back to the calculated interest.
--
-- EPS (pension) share: pension_share is kept for information only. It is
-- NOT part of amount, so it never counts in the balance / net worth.
--
-- Safe to run more than once. Runs in its own transaction.
-- Requires PostgreSQL 13+ (gen_random_uuid()).
-- Rollback: database/provident_fund_rollback.sql
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- Accounts
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS provident_fund_accounts (
    id UUID NOT NULL DEFAULT gen_random_uuid(),

    -- Investment account the fund belongs to (account type EPF / PPF).
    -- No cascade: an investment account with funds cannot be deleted.
    investment_account_id UUID NOT NULL,

    -- EPF / PPF
    scheme_type VARCHAR(10) NOT NULL,

    -- Friendly label, e.g. "EPF - Infosys", "SBI PPF"
    name VARCHAR(150) NOT NULL,

    -- EPF: member id (one per employer); PPF: account number
    account_number VARCHAR(100),

    -- EPF only: Universal Account Number (12 digits) - shared by all the
    -- member ids of the person
    uan VARCHAR(12),

    -- EPF: employer / establishment; PPF: bank / post office
    institution_name VARCHAR(150),

    -- EPF: EPFO regional office; PPF: branch
    branch VARCHAR(150),

    -- EPF: date of joining the employer; PPF: account opening date
    -- (the PPF maturity is derived from it - 15 full financial years
    -- after the end of the year of opening)
    opening_date DATE NOT NULL,

    -- PPF only: 5 year extensions after maturity (0 = not extended)
    extension_blocks INTEGER NOT NULL DEFAULT 0,

    -- PPF only: the current extension allows deposits
    -- (ignored while extension_blocks = 0)
    extension_with_contribution BOOLEAN NOT NULL DEFAULT TRUE,

    nominee VARCHAR(150),

    -- ACTIVE   : contributions expected
    -- INACTIVE : no new contributions (EPF: left the employer, not yet
    --            transferred / settled; PPF: extended without deposits) -
    --            still earns interest, still part of the net worth
    -- CLOSED   : settled / transferred / matured and paid out - history only
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',

    -- Filled when the account is closed
    closed_date DATE,

    -- Amount received on closure (settlement / maturity)
    closed_amount NUMERIC(18, 2),

    remarks TEXT,

    user_id INTEGER NOT NULL,

    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),

    CONSTRAINT pk_provident_fund_accounts PRIMARY KEY (id),

    CONSTRAINT fk_provident_fund_accounts_investment_account
        FOREIGN KEY (investment_account_id) REFERENCES investment_accounts (id),

    CONSTRAINT fk_provident_fund_accounts_user
        FOREIGN KEY (user_id) REFERENCES users (id),

    CONSTRAINT ck_provident_fund_accounts_scheme
        CHECK (scheme_type IN ('EPF', 'PPF')),

    CONSTRAINT ck_provident_fund_accounts_status
        CHECK (status IN ('ACTIVE', 'INACTIVE', 'CLOSED')),

    -- closed <=> closed date
    CONSTRAINT ck_provident_fund_accounts_closed
        CHECK ((status = 'CLOSED') = (closed_date IS NOT NULL)),

    CONSTRAINT ck_provident_fund_accounts_closed_amount
        CHECK (closed_amount IS NULL OR (status = 'CLOSED' AND closed_amount >= 0)),

    CONSTRAINT ck_provident_fund_accounts_dates
        CHECK (closed_date IS NULL OR closed_date >= opening_date),

    CONSTRAINT ck_provident_fund_accounts_uan
        CHECK (uan IS NULL OR (scheme_type = 'EPF' AND uan ~ '^[0-9]{12}$')),

    CONSTRAINT ck_provident_fund_accounts_extension
        CHECK (extension_blocks >= 0 AND (scheme_type = 'PPF' OR extension_blocks = 0))
);

CREATE INDEX IF NOT EXISTS ix_provident_fund_accounts_user_id
    ON provident_fund_accounts (user_id);

-- FK lookups / "investment account is in use" check before deleting it
CREATE INDEX IF NOT EXISTS ix_provident_fund_accounts_investment_account_id
    ON provident_fund_accounts (investment_account_id);

-- Names are unique per user (case-insensitive)
CREATE UNIQUE INDEX IF NOT EXISTS ux_provident_fund_accounts_user_name
    ON provident_fund_accounts (user_id, lower(name));

-- A member id / PPF account number is recorded once per user and scheme
-- (empty numbers never clash)
CREATE UNIQUE INDEX IF NOT EXISTS ux_provident_fund_accounts_number
    ON provident_fund_accounts (user_id, scheme_type, lower(account_number));


-- ---------------------------------------------------------------------
-- Passbook entries
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS provident_fund_entries (
    id UUID NOT NULL DEFAULT gen_random_uuid(),

    -- Deleting an account removes its entries
    provident_fund_id UUID NOT NULL,

    -- Date the entry is credited / debited in the passbook
    -- (interest is earned from this date on)
    entry_date DATE NOT NULL,

    -- OPENING_BALANCE : balance when tracking starts (at most one)
    -- CONTRIBUTION    : EPF monthly contribution / PPF deposit
    -- INTEREST        : interest of the financial year interest_fy, as
    --                   credited / edited - replaces the calculated one
    -- WITHDRAWAL      : EPF advance / PPF partial withdrawal / payout
    -- TRANSFER_IN     : EPF balance moved in from an old member id
    -- TRANSFER_OUT    : EPF balance moved out to a new member id
    entry_type VARCHAR(20) NOT NULL DEFAULT 'CONTRIBUTION',

    -- What moves the balance - always positive, the type gives the
    -- direction. EPF: employee + employer + VPF (never the pension share)
    amount NUMERIC(18, 2) NOT NULL,

    -- EPF split as per the passbook (optional - all empty, or adding up
    -- to amount)
    employee_share NUMERIC(18, 2),
    employer_share NUMERIC(18, 2),
    -- Voluntary PF, on top of the 12 % employee share
    vpf_share NUMERIC(18, 2),

    -- EPF: employer share that went to the pension scheme (EPS).
    -- Information only - not part of amount / the balance / net worth.
    pension_share NUMERIC(18, 2),

    -- EPF contributions: salary month the contribution is for (1st of the
    -- month) - the passbook credit usually comes the month after
    wage_month DATE,

    -- INTEREST only: financial year the interest is for, by its starting
    -- year (2024 = FY 2024-25). EPF interest is often credited months
    -- after the year ends, so entry_date alone does not tell.
    interest_fy INTEGER,

    -- Optional link to the bank transaction (PPF deposit debit / payout
    -- credit). Deleting the transaction keeps the entry, clears the link.
    transaction_id INTEGER,

    remarks TEXT,

    user_id INTEGER NOT NULL,

    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),

    CONSTRAINT pk_provident_fund_entries PRIMARY KEY (id),

    CONSTRAINT fk_provident_fund_entries_fund
        FOREIGN KEY (provident_fund_id) REFERENCES provident_fund_accounts (id)
        ON DELETE CASCADE,

    CONSTRAINT fk_provident_fund_entries_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions (id)
        ON DELETE SET NULL,

    CONSTRAINT fk_provident_fund_entries_user
        FOREIGN KEY (user_id) REFERENCES users (id),

    CONSTRAINT ck_provident_fund_entries_type
        CHECK (entry_type IN (
            'OPENING_BALANCE',
            'CONTRIBUTION',
            'INTEREST',
            'WITHDRAWAL',
            'TRANSFER_IN',
            'TRANSFER_OUT'
        )),

    CONSTRAINT ck_provident_fund_entries_amount
        CHECK (amount > 0),

    -- all shares empty, or none negative and adding up to amount
    CONSTRAINT ck_provident_fund_entries_split
        CHECK (
            (employee_share IS NULL AND employer_share IS NULL AND vpf_share IS NULL)
            OR (
                COALESCE(employee_share, 0) >= 0
                AND COALESCE(employer_share, 0) >= 0
                AND COALESCE(vpf_share, 0) >= 0
                AND COALESCE(employee_share, 0)
                    + COALESCE(employer_share, 0)
                    + COALESCE(vpf_share, 0) = amount
            )
        ),

    CONSTRAINT ck_provident_fund_entries_pension
        CHECK (pension_share IS NULL OR pension_share >= 0),

    -- contributions only, always the 1st of the month
    CONSTRAINT ck_provident_fund_entries_wage_month
        CHECK (
            wage_month IS NULL
            OR (entry_type = 'CONTRIBUTION' AND EXTRACT(DAY FROM wage_month) = 1)
        ),

    -- interest entries (and only those) say which financial year
    CONSTRAINT ck_provident_fund_entries_interest_fy
        CHECK (
            (entry_type = 'INTEREST') = (interest_fy IS NOT NULL)
            AND (interest_fy IS NULL OR interest_fy BETWEEN 1950 AND 2200)
        )
);

-- Passbook of an account in date order
CREATE INDEX IF NOT EXISTS ix_provident_fund_entries_fund_date
    ON provident_fund_entries (provident_fund_id, entry_date);

-- Year-wise totals of a user over all accounts (80C / overview)
CREATE INDEX IF NOT EXISTS ix_provident_fund_entries_user_date
    ON provident_fund_entries (user_id, entry_date);

-- One opening balance per account
CREATE UNIQUE INDEX IF NOT EXISTS ux_provident_fund_entries_opening
    ON provident_fund_entries (provident_fund_id)
    WHERE entry_type = 'OPENING_BALANCE';

-- One interest entry (credited / edited interest) per account and year
CREATE UNIQUE INDEX IF NOT EXISTS ux_provident_fund_entries_interest_fy
    ON provident_fund_entries (provident_fund_id, interest_fy);

-- A transaction is linked to one entry at most
CREATE UNIQUE INDEX IF NOT EXISTS ux_provident_fund_entries_transaction
    ON provident_fund_entries (transaction_id);


-- ---------------------------------------------------------------------
-- Interest rates
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS provident_fund_interest_rates (
    id UUID NOT NULL DEFAULT gen_random_uuid(),

    -- EPF / PPF
    scheme_type VARCHAR(10) NOT NULL,

    -- Rate applies from this date until the next row of the scheme.
    -- EPF: declared per financial year -> 1 April.
    -- PPF: notified per quarter -> 1 Jan / Apr / Jul / Oct.
    effective_from DATE NOT NULL,

    -- % per annum
    interest_rate NUMERIC(6, 3) NOT NULL,

    -- Empty = official rate (seeded / maintained by the application).
    -- Set = the user's own rate; it replaces the official rate of the same
    -- scheme and date for that user.
    user_id INTEGER,

    -- e.g. source of the rate
    remarks TEXT,

    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),

    CONSTRAINT pk_provident_fund_interest_rates PRIMARY KEY (id),

    CONSTRAINT fk_provident_fund_interest_rates_user
        FOREIGN KEY (user_id) REFERENCES users (id),

    CONSTRAINT ck_provident_fund_interest_rates_scheme
        CHECK (scheme_type IN ('EPF', 'PPF')),

    CONSTRAINT ck_provident_fund_interest_rates_rate
        CHECK (interest_rate >= 0 AND interest_rate <= 100),

    -- starts on the 1st of a financial year (EPF) / quarter (PPF)
    CONSTRAINT ck_provident_fund_interest_rates_period
        CHECK (
            EXTRACT(DAY FROM effective_from) = 1
            AND (scheme_type <> 'EPF' OR EXTRACT(MONTH FROM effective_from) = 4)
            AND (scheme_type <> 'PPF' OR EXTRACT(MONTH FROM effective_from) IN (1, 4, 7, 10))
        )
);

-- One official rate per scheme and date, one own rate per user, scheme
-- and date
CREATE UNIQUE INDEX IF NOT EXISTS ux_provident_fund_interest_rates_period
    ON provident_fund_interest_rates (scheme_type, effective_from, COALESCE(user_id, 0));


-- ---------------------------------------------------------------------
-- Official rates
--
-- EPF: rate declared by EPFO for the financial year.
-- PPF: rate notified by the Ministry of Finance, from the quarter it
--      changed (it stays until the next row).
-- Later rates are added the same way (or by the user from the app).
-- Existing rows are never changed - running the script again is safe.
-- ---------------------------------------------------------------------
INSERT INTO provident_fund_interest_rates (scheme_type, effective_from, interest_rate, remarks)
VALUES
    ('EPF', DATE '2012-04-01', 8.500, 'FY 2012-13'),
    ('EPF', DATE '2013-04-01', 8.750, 'FY 2013-14'),
    ('EPF', DATE '2014-04-01', 8.750, 'FY 2014-15'),
    ('EPF', DATE '2015-04-01', 8.800, 'FY 2015-16'),
    ('EPF', DATE '2016-04-01', 8.650, 'FY 2016-17'),
    ('EPF', DATE '2017-04-01', 8.550, 'FY 2017-18'),
    ('EPF', DATE '2018-04-01', 8.650, 'FY 2018-19'),
    ('EPF', DATE '2019-04-01', 8.500, 'FY 2019-20'),
    ('EPF', DATE '2020-04-01', 8.500, 'FY 2020-21'),
    ('EPF', DATE '2021-04-01', 8.100, 'FY 2021-22'),
    ('EPF', DATE '2022-04-01', 8.150, 'FY 2022-23'),
    ('EPF', DATE '2023-04-01', 8.250, 'FY 2023-24'),
    ('EPF', DATE '2024-04-01', 8.250, 'FY 2024-25'),

    ('PPF', DATE '2012-04-01', 8.800, 'FY 2012-13'),
    ('PPF', DATE '2013-04-01', 8.700, 'FY 2013-14 to FY 2015-16'),
    ('PPF', DATE '2016-04-01', 8.100, 'Apr - Sep 2016'),
    ('PPF', DATE '2016-10-01', 8.000, 'Oct 2016 - Mar 2017'),
    ('PPF', DATE '2017-04-01', 7.900, 'Apr - Jun 2017'),
    ('PPF', DATE '2017-07-01', 7.800, 'Jul - Dec 2017'),
    ('PPF', DATE '2018-01-01', 7.600, 'Jan - Sep 2018'),
    ('PPF', DATE '2018-10-01', 8.000, 'Oct 2018 - Jun 2019'),
    ('PPF', DATE '2019-07-01', 7.900, 'Jul 2019 - Mar 2020'),
    ('PPF', DATE '2020-04-01', 7.100, 'From Apr 2020')
ON CONFLICT DO NOTHING;

COMMIT;
