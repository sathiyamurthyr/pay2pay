"""bank_deposit_slip_module

Revision ID: ttt031uu22mm
Revises: sss030tt11ll
Create Date: 2026-11-29 12:58:00.000000
"""
from alembic import op

revision = "ttt031uu22mm"
down_revision = "sss030tt11ll"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE IF NOT EXISTS public.company_deposit_bank (
        company_deposit_bank_ref_id BIGSERIAL PRIMARY KEY,
        ref_id BIGINT,
        public_id UUID NOT NULL UNIQUE,
        tenant_id UUID NOT NULL,
        company_ref_id BIGINT NOT NULL REFERENCES public.company(company_ref_id) ON DELETE CASCADE,
        bank_name VARCHAR(150) NOT NULL,
        account_holder_name VARCHAR(255) NOT NULL,
        account_number VARCHAR(50) NOT NULL,
        ifsc_code VARCHAR(20) NOT NULL,
        branch_name VARCHAR(150),
        account_type VARCHAR(30) NOT NULL DEFAULT 'CURRENT',
        is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
        created_by VARCHAR(255),
        updated_by VARCHAR(255),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS ix_company_deposit_bank_comp_enabled
        ON public.company_deposit_bank(company_ref_id, is_enabled, is_deleted);

    CREATE TABLE IF NOT EXISTS public.company_deposit_bank_history (
        company_deposit_bank_history_ref_id BIGSERIAL PRIMARY KEY,
        ref_id BIGINT,
        company_deposit_bank_ref_id BIGINT NOT NULL REFERENCES public.company_deposit_bank(company_deposit_bank_ref_id) ON DELETE CASCADE,
        company_ref_id BIGINT NOT NULL,
        action_type VARCHAR(40) NOT NULL,
        changes_json TEXT,
        actor_email VARCHAR(255),
        remarks TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS public.deposit_charge_config (
        deposit_charge_config_ref_id BIGSERIAL PRIMARY KEY,
        ref_id BIGINT,
        public_id UUID NOT NULL UNIQUE,
        tenant_id UUID NOT NULL,
        company_ref_id BIGINT NOT NULL REFERENCES public.company(company_ref_id) ON DELETE CASCADE,
        fixed_charge NUMERIC(14, 2) NOT NULL DEFAULT 0,
        percent_charge NUMERIC(8, 4) NOT NULL DEFAULT 0,
        min_charge NUMERIC(14, 2) NOT NULL DEFAULT 0,
        max_charge NUMERIC(14, 2) NOT NULL DEFAULT 0,
        gst_percent NUMERIC(8, 4) NOT NULL DEFAULT 0,
        effective_date DATE NOT NULL,
        is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
        created_by VARCHAR(255),
        updated_by VARCHAR(255),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS ix_deposit_charge_cfg_comp_enabled
        ON public.deposit_charge_config(company_ref_id, is_enabled, is_deleted);

    CREATE TABLE IF NOT EXISTS public.deposit_charge_config_history (
        deposit_charge_config_history_ref_id BIGSERIAL PRIMARY KEY,
        ref_id BIGINT,
        deposit_charge_config_ref_id BIGINT NOT NULL REFERENCES public.deposit_charge_config(deposit_charge_config_ref_id) ON DELETE CASCADE,
        company_ref_id BIGINT NOT NULL,
        action_type VARCHAR(40) NOT NULL,
        snapshot_json TEXT,
        actor_email VARCHAR(255),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS public.bank_deposit_slip (
        bank_deposit_slip_ref_id BIGSERIAL PRIMARY KEY,
        ref_id BIGINT,
        public_id UUID NOT NULL UNIQUE,
        tenant_id UUID NOT NULL,
        company_ref_id BIGINT NOT NULL REFERENCES public.company(company_ref_id) ON DELETE CASCADE,
        retailer_ref_id BIGINT NOT NULL,
        retailer_id UUID NOT NULL,
        retailer_code VARCHAR(60) NOT NULL,
        retailer_business_name VARCHAR(255) NOT NULL,
        company_name VARCHAR(255) NOT NULL,
        deposit_ref_no VARCHAR(60) NOT NULL UNIQUE,
        company_deposit_bank_ref_id BIGINT NOT NULL REFERENCES public.company_deposit_bank(company_deposit_bank_ref_id) ON DELETE RESTRICT,
        dest_bank_name VARCHAR(150) NOT NULL,
        dest_account_holder VARCHAR(255) NOT NULL,
        dest_account_number VARCHAR(50) NOT NULL,
        dest_ifsc_code VARCHAR(20) NOT NULL,
        dest_branch_name VARCHAR(150),
        dest_account_type VARCHAR(30) NOT NULL DEFAULT 'CURRENT',
        source_bank_name VARCHAR(150) NOT NULL,
        depositor_name VARCHAR(255) NOT NULL,
        depositor_mobile VARCHAR(20),
        deposit_mode VARCHAR(30) NOT NULL,
        cheque_or_utr_no VARCHAR(100),
        utr_number VARCHAR(100),
        cash_denominations_json TEXT,
        txn_amount NUMERIC(14, 2) NOT NULL,
        amount_in_words VARCHAR(500) NOT NULL,
        processing_charge NUMERIC(14, 2) NOT NULL DEFAULT 0,
        gst_amount NUMERIC(14, 2) NOT NULL DEFAULT 0,
        total_debit_charges NUMERIC(14, 2) NOT NULL DEFAULT 0,
        net_credit_amount NUMERIC(14, 2) NOT NULL DEFAULT 0,
        deposit_date DATE NOT NULL,
        retailer_remarks TEXT,
        admin_remarks TEXT,
        rejection_reason TEXT,
        ack_file_url VARCHAR(500),
        ack_file_name VARCHAR(255),
        ack_file_type VARCHAR(50),
        ack_file_size BIGINT,
        ack_uploaded_at TIMESTAMPTZ,
        txn_status VARCHAR(40) NOT NULL DEFAULT 'SLIP_GENERATED',
        wallet_credit_ref VARCHAR(100) UNIQUE,
        wallet_txn_id VARCHAR(100),
        credited_at TIMESTAMPTZ,
        approved_by VARCHAR(255),
        approved_at TIMESTAMPTZ,
        rejected_by VARCHAR(255),
        rejected_at TIMESTAMPTZ,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
        created_by VARCHAR(255),
        updated_by VARCHAR(255),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS ix_bank_deposit_comp_ret_status
        ON public.bank_deposit_slip(company_ref_id, retailer_ref_id, txn_status, is_deleted);
    CREATE INDEX IF NOT EXISTS ix_bank_deposit_comp_utr
        ON public.bank_deposit_slip(company_ref_id, utr_number);

    CREATE TABLE IF NOT EXISTS public.bank_deposit_audit_log (
        bank_deposit_audit_log_ref_id BIGSERIAL PRIMARY KEY,
        ref_id BIGINT,
        bank_deposit_slip_ref_id BIGINT NOT NULL REFERENCES public.bank_deposit_slip(bank_deposit_slip_ref_id) ON DELETE CASCADE,
        company_ref_id BIGINT NOT NULL,
        actor_role VARCHAR(30) NOT NULL,
        actor_email VARCHAR(255),
        action VARCHAR(60) NOT NULL,
        from_status VARCHAR(40),
        to_status VARCHAR(40),
        changes_json TEXT,
        remarks TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """)


def downgrade():
    op.execute("""
    DROP TABLE IF EXISTS public.bank_deposit_audit_log;
    DROP TABLE IF EXISTS public.bank_deposit_slip;
    DROP TABLE IF EXISTS public.deposit_charge_config_history;
    DROP TABLE IF EXISTS public.deposit_charge_config;
    DROP TABLE IF EXISTS public.company_deposit_bank_history;
    DROP TABLE IF EXISTS public.company_deposit_bank;
    """)
