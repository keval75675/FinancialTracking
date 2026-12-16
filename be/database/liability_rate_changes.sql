-- ============================================================
-- Liability tracking - floating rate changes
--
--   liability_rate_changes   rate changes of a loan (e.g. repo linked
--                            home loans) - each applies from its
--                            effective date on, never to the past
--
-- Run after database/liability_tracking.sql.
--
-- Model:    app/models/liability.py (LiabilityRateChange)
-- Rollback: database/liability_rate_changes_rollback.sql
--
-- Requires PostgreSQL 13+ (gen_random_uuid). Safe to run more than once.
-- ============================================================

BEGIN;

CREATE TABLE IF NOT EXISTS liability_rate_changes (
    id              UUID            PRIMARY KEY DEFAULT gen_random_uuid(),
    liability_id    UUID            NOT NULL,
    effective_date  DATE            NOT NULL,
    interest_rate   NUMERIC(6, 3)   NOT NULL,
    -- TENURE: the EMI stays, EMI: the EMI becomes emi_amount
    adjustment      VARCHAR(20)     NOT NULL DEFAULT 'TENURE',
    emi_amount      NUMERIC(18, 2),
    remarks         TEXT,
    user_id         INTEGER         NOT NULL,
    created_at      TIMESTAMPTZ     DEFAULT now(),
    updated_at      TIMESTAMPTZ     DEFAULT now(),

    -- deleting a liability removes its rate changes
    CONSTRAINT fk_liability_rate_changes_liability
        FOREIGN KEY (liability_id) REFERENCES liabilities (id) ON DELETE CASCADE,
    CONSTRAINT fk_liability_rate_changes_user
        FOREIGN KEY (user_id) REFERENCES users (id),

    CONSTRAINT ck_liability_rate_changes_rate CHECK (
        interest_rate BETWEEN 0 AND 100
    ),
    CONSTRAINT ck_liability_rate_changes_adjustment CHECK (
        adjustment IN ('TENURE', 'EMI')
    ),
    -- a new EMI exactly when the EMI is revised
    CONSTRAINT ck_liability_rate_changes_emi CHECK (
        (adjustment = 'TENURE' AND emi_amount IS NULL)
        OR (adjustment = 'EMI' AND emi_amount IS NOT NULL AND emi_amount > 0)
    )
);

-- One rate change per date (also serves lookups by liability)
CREATE UNIQUE INDEX IF NOT EXISTS ux_liability_rate_changes_date
    ON liability_rate_changes (liability_id, effective_date);

COMMIT;
