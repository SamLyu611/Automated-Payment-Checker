-- =====================================================================
-- schema.sql  -  The "filing cabinet" where all payment data is kept.
--
-- In plain English: this file sets up the tables (think: spreadsheets
-- with strict rules). The rules stop obviously bad data from ever being
-- saved, even if someone forgets to check it elsewhere.
-- =====================================================================


-- ---------------------------------------------------------------------
-- Table 1: what WE asked to be paid (our own payment instructions).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS internal_payments (
    payment_id        TEXT PRIMARY KEY,          -- Each payment has a unique ID. No two can share one.
    payment_date      TEXT NOT NULL,             -- The date it was meant to be paid. Must be filled in.
    beneficiary_name  TEXT NOT NULL,             -- Who we meant to pay.
    sort_code         TEXT NOT NULL,             -- Their bank's sort code, e.g. 20-45-77.
    account_number    TEXT NOT NULL,             -- Their 8-digit account number.
    amount_pence      INTEGER NOT NULL
                      CHECK (amount_pence > 0),  -- Money stored in pence (whole numbers) so it never
                                                 -- gets rounded wrongly. Must be more than zero.
    currency          TEXT NOT NULL
                      CHECK (currency = 'GBP'),  -- We only accept pounds in this example.
    status            TEXT NOT NULL DEFAULT 'PENDING'   -- Where the payment is in the process.
);


-- ---------------------------------------------------------------------
-- Table 2: what the BANK says actually went out.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bank_statement (
    bank_reference    TEXT PRIMARY KEY,          -- The reference the bank recorded (should match our payment ID).
    value_date        TEXT NOT NULL,
    payee_name        TEXT NOT NULL,             -- The name the bank paid.
    sort_code         TEXT NOT NULL,
    account_number    TEXT NOT NULL,
    amount_pence      INTEGER NOT NULL CHECK (amount_pence > 0),
    currency          TEXT NOT NULL
);


-- ---------------------------------------------------------------------
-- Table 3: every problem the checks found, so nothing is forgotten.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS exceptions (
    exception_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id            TEXT NOT NULL,             -- Which run of the checks found it.
    payment_ref       TEXT NOT NULL,             -- Which payment it is about.
    issue             TEXT NOT NULL,             -- A short label, e.g. AMOUNT_MISMATCH.
    detail            TEXT,                      -- A sentence a person can read.
    severity          TEXT NOT NULL,             -- HIGH / MEDIUM / LOW.
    found_at          TEXT NOT NULL
);


-- ---------------------------------------------------------------------
-- Table 4: the human decisions (the audit trail).
-- Rows are only ever ADDED here, never changed, so there is a
-- permanent record of who decided what, when, and why.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS decisions (
    decision_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id            TEXT NOT NULL,
    payment_ref       TEXT NOT NULL,
    decision          TEXT NOT NULL CHECK (decision IN ('APPROVE', 'HOLD', 'ESCALATE')),
    decided_by        TEXT NOT NULL CHECK (length(trim(decided_by)) > 0),
    reason            TEXT NOT NULL CHECK (length(trim(reason)) > 0),  -- A reason is compulsory.
    decided_at        TEXT NOT NULL
);

-- Stop anyone editing or deleting a decision after it has been made.
CREATE TRIGGER IF NOT EXISTS decisions_no_update
BEFORE UPDATE ON decisions
BEGIN
    SELECT RAISE(ABORT, 'Decisions cannot be changed. Add a new decision instead.');
END;

CREATE TRIGGER IF NOT EXISTS decisions_no_delete
BEFORE DELETE ON decisions
BEGIN
    SELECT RAISE(ABORT, 'Decisions cannot be deleted.');
END;

CREATE TABLE IF NOT EXISTS current_run (run_id TEXT PRIMARY KEY);
