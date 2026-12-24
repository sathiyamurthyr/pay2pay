-- ============================================================================
-- SATHUS PayIn – Immutable Double-Entry Financial Ledger Migration
-- Preserves all existing public.wallet_ledger and public.payin_transactions
-- history untouched. PayIn ledger is completely isolated from PayOut ledger.
-- ============================================================================

-- 1. payin_ledger_accounts
CREATE TABLE IF NOT EXISTS public.payin_ledger_accounts (
    payin_ledger_accounts_ref_id BIGINT GENERATED ALWAYS AS IDENTITY,
    vendor_ref_id                BIGINT NULL,
    account_code                 VARCHAR(50) NOT NULL,
    account_name                 VARCHAR(150) NOT NULL,
    account_type                 VARCHAR(30) NOT NULL,
    account_subtype              VARCHAR(50) NOT NULL,
    currency_code                CHAR(3) NOT NULL DEFAULT 'INR',
    account_status               VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_payin_ledger_accounts
        PRIMARY KEY (payin_ledger_accounts_ref_id),
    CONSTRAINT uq_payin_ledger_accounts_code
        UNIQUE (account_code),
    CONSTRAINT fk_payin_ledger_accounts_vendor
        FOREIGN KEY (vendor_ref_id)
        REFERENCES public.payin_vendors (payin_vendor_ref_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_payin_ledger_accounts_type
        CHECK (account_type IN ('ASSET', 'LIABILITY', 'REVENUE', 'EXPENSE')),
    CONSTRAINT ck_payin_ledger_accounts_status
        CHECK (account_status IN ('ACTIVE', 'INACTIVE')),
    CONSTRAINT ck_payin_ledger_accounts_currency
        CHECK (currency_code = 'INR')
);

CREATE INDEX IF NOT EXISTS ix_payin_ledger_accounts_vendor
    ON public.payin_ledger_accounts (vendor_ref_id);

-- 2. payin_ledger_journals
CREATE TABLE IF NOT EXISTS public.payin_ledger_journals (
    payin_ledger_journals_ref_id BIGINT GENERATED ALWAYS AS IDENTITY,
    vendor_ref_id                BIGINT NOT NULL,
    journal_ref                  VARCHAR(100) NOT NULL,
    source_type                  VARCHAR(40) NOT NULL,
    source_ref                   VARCHAR(100) NOT NULL,
    currency_code                CHAR(3) NOT NULL DEFAULT 'INR',
    journal_status               VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
    total_debit                  NUMERIC(20,2) NOT NULL DEFAULT 0.00,
    total_credit                 NUMERIC(20,2) NOT NULL DEFAULT 0.00,
    description                  VARCHAR(500) NULL,
    idempotency_key              VARCHAR(150) NOT NULL,
    reversal_of_ref_id           BIGINT NULL,
    posted_at                    TIMESTAMPTZ NULL,
    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by                   BIGINT NULL,
    version_no                   INTEGER NOT NULL DEFAULT 1,

    CONSTRAINT pk_payin_ledger_journals
        PRIMARY KEY (payin_ledger_journals_ref_id),
    CONSTRAINT uq_payin_ledger_journals_ref
        UNIQUE (journal_ref),
    CONSTRAINT uq_payin_ledger_journals_idempotency
        UNIQUE (idempotency_key),
    CONSTRAINT uq_payin_ledger_journals_id_vendor
        UNIQUE (payin_ledger_journals_ref_id, vendor_ref_id),
    CONSTRAINT fk_payin_ledger_journals_vendor
        FOREIGN KEY (vendor_ref_id)
        REFERENCES public.payin_vendors (payin_vendor_ref_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_payin_ledger_journals_reversal
        FOREIGN KEY (reversal_of_ref_id)
        REFERENCES public.payin_ledger_journals (payin_ledger_journals_ref_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_payin_ledger_journals_source_type
        CHECK (source_type IN ('PAYIN_SUCCESS', 'REVERSAL', 'ADJUSTMENT')),
    CONSTRAINT ck_payin_ledger_journals_status
        CHECK (journal_status IN ('DRAFT', 'POSTED', 'REVERSED')),
    CONSTRAINT ck_payin_ledger_journals_currency
        CHECK (currency_code = 'INR'),
    CONSTRAINT ck_payin_ledger_journals_amounts_non_neg
        CHECK (total_debit >= 0 AND total_credit >= 0),
    CONSTRAINT ck_payin_ledger_journals_balanced_when_posted
        CHECK (
            journal_status = 'DRAFT'
            OR (total_debit = total_credit AND total_debit > 0 AND posted_at IS NOT NULL)
        ),
    CONSTRAINT ck_payin_ledger_journals_reversal_ref
        CHECK (
            (source_type = 'REVERSAL' AND reversal_of_ref_id IS NOT NULL)
            OR source_type <> 'REVERSAL'
        )
);

-- At most one original PAYIN_SUCCESS journal per source_ref
CREATE UNIQUE INDEX IF NOT EXISTS uq_payin_ledger_journals_original_success
    ON public.payin_ledger_journals (source_type, source_ref)
    WHERE source_type = 'PAYIN_SUCCESS' AND journal_status IN ('POSTED', 'REVERSED');

CREATE INDEX IF NOT EXISTS ix_payin_ledger_journals_vendor
    ON public.payin_ledger_journals (vendor_ref_id);
CREATE INDEX IF NOT EXISTS ix_payin_ledger_journals_source
    ON public.payin_ledger_journals (source_type, source_ref);
CREATE INDEX IF NOT EXISTS ix_payin_ledger_journals_posted_at
    ON public.payin_ledger_journals (posted_at DESC)
    WHERE journal_status = 'POSTED';

-- 3. payin_ledger_entries
CREATE TABLE IF NOT EXISTS public.payin_ledger_entries (
    payin_ledger_entries_ref_id  BIGINT GENERATED ALWAYS AS IDENTITY,
    vendor_ref_id                BIGINT NOT NULL,
    payin_ledger_journals_ref_id BIGINT NOT NULL,
    payin_ledger_accounts_ref_id BIGINT NOT NULL,
    entry_ref                    VARCHAR(100) NOT NULL,
    entry_type                   VARCHAR(10) NOT NULL,
    entry_amount                 NUMERIC(20,2) NOT NULL,
    currency_code                CHAR(3) NOT NULL DEFAULT 'INR',
    txn_ref                      VARCHAR(100) NOT NULL,
    entry_description            VARCHAR(500) NULL,
    entry_sequence               SMALLINT NOT NULL,
    entry_at                     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at                   TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_payin_ledger_entries
        PRIMARY KEY (payin_ledger_entries_ref_id),
    CONSTRAINT uq_payin_ledger_entries_ref
        UNIQUE (entry_ref),
    CONSTRAINT uq_payin_ledger_entries_journal_seq
        UNIQUE (payin_ledger_journals_ref_id, entry_sequence),
    CONSTRAINT fk_payin_ledger_entries_vendor
        FOREIGN KEY (vendor_ref_id)
        REFERENCES public.payin_vendors (payin_vendor_ref_id)
        ON DELETE RESTRICT,
    -- Composite FK guarantees entry.vendor_ref_id == journal.vendor_ref_id
    CONSTRAINT fk_payin_ledger_entries_journal_vendor
        FOREIGN KEY (payin_ledger_journals_ref_id, vendor_ref_id)
        REFERENCES public.payin_ledger_journals (payin_ledger_journals_ref_id, vendor_ref_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_payin_ledger_entries_account
        FOREIGN KEY (payin_ledger_accounts_ref_id)
        REFERENCES public.payin_ledger_accounts (payin_ledger_accounts_ref_id)
        ON DELETE RESTRICT,
    CONSTRAINT ck_payin_ledger_entries_type
        CHECK (entry_type IN ('DR', 'CR')),
    CONSTRAINT ck_payin_ledger_entries_amount_pos
        CHECK (entry_amount > 0),
    CONSTRAINT ck_payin_ledger_entries_currency
        CHECK (currency_code = 'INR'),
    CONSTRAINT ck_payin_ledger_entries_seq_pos
        CHECK (entry_sequence > 0)
);

CREATE INDEX IF NOT EXISTS ix_payin_ledger_entries_vendor
    ON public.payin_ledger_entries (vendor_ref_id);
CREATE INDEX IF NOT EXISTS ix_payin_ledger_entries_journal
    ON public.payin_ledger_entries (payin_ledger_journals_ref_id);
CREATE INDEX IF NOT EXISTS ix_payin_ledger_entries_account
    ON public.payin_ledger_entries (payin_ledger_accounts_ref_id);
CREATE INDEX IF NOT EXISTS ix_payin_ledger_entries_txn_ref
    ON public.payin_ledger_entries (txn_ref);

-- ============================================================================
-- 4. Immutability & Integrity Triggers
-- ============================================================================

-- 4a. Block UPDATE/DELETE on POSTED/REVERSED journals (allow only POSTED -> REVERSED status mark)
CREATE OR REPLACE FUNCTION public.fn_guard_payin_ledger_journals_immutable()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.journal_status IN ('POSTED', 'REVERSED') THEN
            RAISE EXCEPTION 'IMMUTABLE_JOURNAL: Cannot DELETE % journal %', OLD.journal_status, OLD.journal_ref;
        END IF;
        RETURN OLD;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF OLD.journal_status = 'REVERSED' THEN
            RAISE EXCEPTION 'IMMUTABLE_JOURNAL: Cannot UPDATE REVERSED journal %', OLD.journal_ref;
        END IF;
        IF OLD.journal_status = 'POSTED' THEN
            IF NEW.journal_status = 'REVERSED'
               AND NEW.vendor_ref_id = OLD.vendor_ref_id
               AND NEW.journal_ref = OLD.journal_ref
               AND NEW.source_type = OLD.source_type
               AND NEW.source_ref = OLD.source_ref
               AND NEW.currency_code = OLD.currency_code
               AND NEW.total_debit = OLD.total_debit
               AND NEW.total_credit = OLD.total_credit
               AND NEW.idempotency_key = OLD.idempotency_key
               AND NEW.posted_at = OLD.posted_at
            THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'IMMUTABLE_JOURNAL: Cannot modify POSTED journal %. Use a reversal journal.', OLD.journal_ref;
        END IF;
        RETURN NEW;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_guard_payin_ledger_journals_immutable ON public.payin_ledger_journals;
CREATE TRIGGER trg_guard_payin_ledger_journals_immutable
    BEFORE UPDATE OR DELETE ON public.payin_ledger_journals
    FOR EACH ROW EXECUTE FUNCTION public.fn_guard_payin_ledger_journals_immutable();

-- 4b. Block INSERT/UPDATE/DELETE on entries belonging to POSTED/REVERSED journals
--     and enforce vendor ownership against account.vendor_ref_id (NULL allowed for platform accounts)
CREATE OR REPLACE FUNCTION public.fn_guard_payin_ledger_entries_immutable()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_j_status VARCHAR(20);
    v_acct_vendor BIGINT;
BEGIN
    IF TG_OP = 'DELETE' THEN
        SELECT journal_status INTO v_j_status
        FROM public.payin_ledger_journals
        WHERE payin_ledger_journals_ref_id = OLD.payin_ledger_journals_ref_id;
        IF v_j_status IN ('POSTED', 'REVERSED') THEN
            RAISE EXCEPTION 'IMMUTABLE_LEDGER_ENTRY: Cannot DELETE entry % in % journal', OLD.entry_ref, v_j_status;
        END IF;
        RETURN OLD;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        SELECT journal_status INTO v_j_status
        FROM public.payin_ledger_journals
        WHERE payin_ledger_journals_ref_id = OLD.payin_ledger_journals_ref_id;
        IF v_j_status IN ('POSTED', 'REVERSED') THEN
            RAISE EXCEPTION 'IMMUTABLE_LEDGER_ENTRY: Cannot UPDATE entry % in % journal', OLD.entry_ref, v_j_status;
        END IF;
    END IF;

    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        SELECT journal_status INTO v_j_status
        FROM public.payin_ledger_journals
        WHERE payin_ledger_journals_ref_id = NEW.payin_ledger_journals_ref_id;
        IF v_j_status IN ('POSTED', 'REVERSED') THEN
            RAISE EXCEPTION 'IMMUTABLE_LEDGER_ENTRY: Cannot % entry % into % journal', TG_OP, NEW.entry_ref, v_j_status;
        END IF;

        SELECT vendor_ref_id INTO v_acct_vendor
        FROM public.payin_ledger_accounts
        WHERE payin_ledger_accounts_ref_id = NEW.payin_ledger_accounts_ref_id;
        IF v_acct_vendor IS NOT NULL AND v_acct_vendor <> NEW.vendor_ref_id THEN
            RAISE EXCEPTION 'VENDOR_MISMATCH: Entry vendor_ref_id % does not match account vendor_ref_id %', NEW.vendor_ref_id, v_acct_vendor;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_guard_payin_ledger_entries_immutable ON public.payin_ledger_entries;
CREATE TRIGGER trg_guard_payin_ledger_entries_immutable
    BEFORE INSERT OR UPDATE OR DELETE ON public.payin_ledger_entries
    FOR EACH ROW EXECUTE FUNCTION public.fn_guard_payin_ledger_entries_immutable();

-- 4c. Enforce balanced double-entry totals whenever a journal is POSTED
CREATE OR REPLACE FUNCTION public.fn_verify_payin_journal_balanced()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_dr NUMERIC(20,2);
    v_cr NUMERIC(20,2);
    v_cnt BIGINT;
BEGIN
    IF NEW.journal_status IN ('POSTED', 'REVERSED') THEN
        SELECT
            COALESCE(SUM(CASE WHEN entry_type = 'DR' THEN entry_amount ELSE 0 END), 0.00),
            COALESCE(SUM(CASE WHEN entry_type = 'CR' THEN entry_amount ELSE 0 END), 0.00),
            COUNT(*)
        INTO v_dr, v_cr, v_cnt
        FROM public.payin_ledger_entries
        WHERE payin_ledger_journals_ref_id = NEW.payin_ledger_journals_ref_id;

        IF v_cnt < 2 THEN
            RAISE EXCEPTION 'UNBALANCED_JOURNAL: Journal % must contain at least 2 entries (found %)', NEW.journal_ref, v_cnt;
        END IF;
        IF v_dr <> v_cr OR v_dr <> NEW.total_debit OR v_cr <> NEW.total_credit THEN
            RAISE EXCEPTION 'UNBALANCED_JOURNAL: Journal % header (DR=%, CR=%) does not match entries (DR=%, CR=%)',
                NEW.journal_ref, NEW.total_debit, NEW.total_credit, v_dr, v_cr;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_verify_payin_journal_balanced ON public.payin_ledger_journals;
CREATE CONSTRAINT TRIGGER trg_verify_payin_journal_balanced
    AFTER INSERT OR UPDATE OF journal_status, total_debit, total_credit ON public.payin_ledger_journals
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION public.fn_verify_payin_journal_balanced();

-- ============================================================================
-- 5. Seed Platform PayIn Ledger Accounts (idempotent)
-- ============================================================================
INSERT INTO public.payin_ledger_accounts (
    vendor_ref_id, account_code, account_name, account_type, account_subtype, currency_code, account_status
)
VALUES
    (NULL, 'PAYIN_GATEWAY_RECEIVABLE', 'Gateway Receivable',     'ASSET',     'GATEWAY_RECEIVABLE',  'INR', 'ACTIVE'),
    (NULL, 'PAYIN_MDR_REVENUE',        'Platform MDR Revenue',   'REVENUE',   'MDR_REVENUE',         'INR', 'ACTIVE'),
    (NULL, 'PAYIN_GST_PAYABLE',        'GST Payable',            'LIABILITY', 'GST_PAYABLE',         'INR', 'ACTIVE'),
    (NULL, 'PAYIN_SETTLEMENT_PAYABLE', 'Settlement Payable',     'LIABILITY', 'SETTLEMENT_PAYABLE',  'INR', 'ACTIVE'),
    (NULL, 'PAYIN_GATEWAY_FEE_EXP',    'Gateway Fee Expense',    'EXPENSE',   'GATEWAY_FEE_EXPENSE', 'INR', 'ACTIVE')
ON CONFLICT (account_code) DO NOTHING;
