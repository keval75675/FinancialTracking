-- ============================================================
-- Liability tracking
--
--   liabilities          loan terms of money the user owes
--   liability_payments   repayments (EMI / prepayment / charges)
--
-- Only the terms and the payments are stored. The outstanding principal,
-- principal / interest split of every payment, next due date and the
-- repayment schedule are derived by the API on read.
--
-- Models:   app/models/liability.py
-- Rollback: database/liability_tracking_rollback.sql
--
-- Requires PostgreSQL 13+ (gen_random_uuid). Safe to run more than once.
-- ============================================================

BEGIN;

-- ------------------------------------------------------------
-- liabilities
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS liabilities (
    id                UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    name              VARCHAR(150)    NOT NULL,
    liability_type    VARCHAR(30)     NOT NULL,
    lender_name       VARCHAR(150),
    account_number    VARCHAR(100),
    principal_amount  NUMERIC(18, 2)  NOT NULL,
    interest_rate     NUMERIC(6, 3)   NOT NULL DEFAULT 0,
    interest_type     VARCHAR(20)     NOT NULL DEFAULT 'REDUCING',
    start_date        DATE            NOT NULL,
    -- EMI schedule: all empty = no fixed schedule
    tenure_months     INTEGER,
    first_emi_date    DATE,
    emi_amount        NUMERIC(18, 2),
    status            VARCHAR(20)     NOT NULL DEFAULT 'ACTIVE',
    closed_date       DATE,
    remarks           TEXT,
    user_id           INTEGER         NOT NULL,
    created_at        TIMESTAMPTZ     DEFAULT now(),
    updated_at        TIMESTAMPTZ     DEFAULT now(),

    CONSTRAINT fk_liabilities_user
        FOREIGN KEY (user_id) REFERENCES users (id),

    CONSTRAINT ck_liabilities_type CHECK (
        liability_type IN (
            'HOME_LOAN', 'VEHICLE_LOAN', 'PERSONAL_LOAN', 'EDUCATION_LOAN',
            'GOLD_LOAN', 'LOAN_AGAINST_PROPERTY', 'CREDIT_CARD', 'BORROWED',
            'OTHER'
        )
    ),
    CONSTRAINT ck_liabilities_interest_type CHECK (
        interest_type IN ('REDUCING', 'FLAT')
    ),
    CONSTRAINT ck_liabilities_status CHECK (
        status IN ('ACTIVE', 'CLOSED')
    ),
    CONSTRAINT ck_liabilities_principal CHECK (
        principal_amount > 0
    ),
    CONSTRAINT ck_liabilities_interest_rate CHECK (
        interest_rate BETWEEN 0 AND 100
    ),
    CONSTRAINT ck_liabilities_tenure CHECK (
        tenure_months IS NULL OR tenure_months BETWEEN 1 AND 600
    ),
    CONSTRAINT ck_liabilities_emi CHECK (
        emi_amount IS NULL OR emi_amount > 0
    ),
    CONSTRAINT ck_liabilities_dates CHECK (
        (first_emi_date IS NULL OR first_emi_date >= start_date)
        AND (closed_date IS NULL OR closed_date >= start_date)
    ),
    -- a closed date exactly when the liability is closed
    CONSTRAINT ck_liabilities_closed CHECK (
        (status = 'CLOSED') = (closed_date IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS ix_liabilities_user_id
    ON liabilities (user_id);

-- Liability names are unique per user (case-insensitive)
CREATE UNIQUE INDEX IF NOT EXISTS ux_liabilities_user_name
    ON liabilities (user_id, lower(name));

-- ------------------------------------------------------------
-- liability_payments
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS liability_payments (
    id                   UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    liability_id         UUID            NOT NULL,
    payment_date         DATE            NOT NULL,
    payment_type         VARCHAR(20)     NOT NULL DEFAULT 'EMI',
    amount               NUMERIC(18, 2)  NOT NULL,
    -- optional manual split: both empty (derived) or both filled
    principal_component  NUMERIC(18, 2),
    interest_component   NUMERIC(18, 2),
    transaction_id       INTEGER,
    remarks              TEXT,
    user_id              INTEGER         NOT NULL,
    created_at           TIMESTAMPTZ     DEFAULT now(),
    updated_at           TIMESTAMPTZ     DEFAULT now(),

    -- deleting a liability removes its payments
    CONSTRAINT fk_liability_payments_liability
        FOREIGN KEY (liability_id) REFERENCES liabilities (id) ON DELETE CASCADE,
    -- deleting the transaction keeps the payment, only the link is cleared
    CONSTRAINT fk_liability_payments_transaction
        FOREIGN KEY (transaction_id) REFERENCES transactions (id) ON DELETE SET NULL,
    CONSTRAINT fk_liability_payments_user
        FOREIGN KEY (user_id) REFERENCES users (id),

    CONSTRAINT ck_liability_payments_type CHECK (
        payment_type IN ('EMI', 'PREPAYMENT', 'CHARGES')
    ),
    CONSTRAINT ck_liability_payments_amount CHECK (
        amount > 0
    ),
    CONSTRAINT ck_liability_payments_split CHECK (
        (principal_component IS NULL AND interest_component IS NULL)
        OR (
            -- explicit: a NULL would make the CHECK pass
            principal_component IS NOT NULL
            AND interest_component IS NOT NULL
            AND payment_type <> 'CHARGES'
            AND principal_component >= 0
            AND interest_component >= 0
            AND principal_component + interest_component = amount
        )
    )
);

CREATE INDEX IF NOT EXISTS ix_liability_payments_liability_id
    ON liability_payments (liability_id);

-- A transaction pays at most one liability payment
CREATE UNIQUE INDEX IF NOT EXISTS ux_liability_payments_transaction
    ON liability_payments (transaction_id);

COMMIT;
