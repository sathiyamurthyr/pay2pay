-- Migration: Preserve original TID across reversals/adjustments and split multi-component CR/DR ledger rows
DROP FUNCTION IF EXISTS public.wallet_balance_update;
CREATE OR REPLACE FUNCTION public.wallet_balance_update(
    p_tenant_id              UUID,
    p_company_id             UUID,
    p_retailer_id            UUID,

    p_txn_id                 VARCHAR(100),
    p_ref_id                 VARCHAR(100),
    p_table_ref_id           UUID,

    p_entry_type             VARCHAR(10),
    p_total_amount           NUMERIC(18,2),

    p_payout_amount          NUMERIC(18,2) DEFAULT NULL,
    p_charge_amount          NUMERIC(18,2) DEFAULT NULL,
    p_gst_amount             NUMERIC(18,2) DEFAULT NULL,

    p_service_name           VARCHAR(100) DEFAULT 'PAYIN_TOPUP',
    p_wallet_type            VARCHAR(50) DEFAULT 'MAIN',
    p_user_type              VARCHAR(50) DEFAULT 'RETAILER',

    p_retailer_name          VARCHAR(255) DEFAULT NULL,
    p_dist_id                UUID DEFAULT NULL,
    p_dist_name              VARCHAR(255) DEFAULT NULL,
    p_sd_id                  UUID DEFAULT NULL,
    p_sd_name                VARCHAR(255) DEFAULT NULL,
    p_rm_id                  UUID DEFAULT NULL,
    p_rm_name                VARCHAR(255) DEFAULT NULL,
    p_vendor_id              UUID DEFAULT NULL,
    p_vendor_name            VARCHAR(100) DEFAULT NULL,

    p_created_by             UUID DEFAULT NULL,
    p_user_ref_id            BIGINT DEFAULT NULL,
    p_user_type_ref_id       BIGINT DEFAULT NULL,
    p_tenant_ref_id          BIGINT DEFAULT NULL,
    p_company_ref_id         BIGINT DEFAULT NULL,
    p_narration              VARCHAR(500) DEFAULT NULL
)
RETURNS TABLE (
    success                  BOOLEAN,
    txn_id                   VARCHAR(100),
    balance_before           NUMERIC(18,2),
    balance_after            NUMERIC(18,2),
    total_amount             NUMERIC(18,2),
    status                   VARCHAR(30),
    error_code               VARCHAR(100),
    error_message            VARCHAR(500)
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
DECLARE
    v_wallet_id              UUID;
    v_balance_before         NUMERIC(18,2);
    v_balance_after          NUMERIC(18,2);

    v_tenant_ref_id          BIGINT := p_tenant_ref_id;
    v_company_ref_id         BIGINT := p_company_ref_id;
    v_retailer_ref_id        BIGINT := p_user_ref_id;
    v_distributor_ref_id     BIGINT;
    v_super_dist_ref_id      BIGINT;
    v_rm_ref_id              BIGINT;

    v_day_key                INTEGER;
    v_week_key               INTEGER;
    v_month_key              INTEGER;
    v_quarter_key            INTEGER;
    v_year_key               INTEGER;
    v_financial_year_key     INTEGER;
    v_financial_quarter_key  INTEGER;
    v_financial_month_key    INTEGER;
    v_date_key               INTEGER;
    v_time_key               INTEGER;

    v_partition_year         SMALLINT;
    v_partition_month        SMALLINT;
    v_partition_day          SMALLINT;

    v_actor_id               UUID;
    v_narration_str          VARCHAR(500);
    v_payout_amt             NUMERIC(18,2);
    v_charge_amt             NUMERIC(18,2);
    v_gst_amt                NUMERIC(18,2);
    v_comp_count             INTEGER;
    v_split_ok               BOOLEAN;
    v_running_bal            NUMERIC(18,2);
    v_line_before            NUMERIC(18,2);
    v_line_after             NUMERIC(18,2);
    v_line_narr              VARCHAR(500);

BEGIN
    IF p_entry_type IS NULL OR UPPER(TRIM(p_entry_type)) NOT IN ('DEBIT','CREDIT') THEN
        RETURN QUERY SELECT FALSE, p_txn_id, 0.00::NUMERIC(18,2), 0.00::NUMERIC(18,2), p_total_amount, 'FAILED'::VARCHAR(30), 'INVALID_ENTRY_TYPE'::VARCHAR(100), 'Entry type must be DEBIT or CREDIT'::VARCHAR(500);
        RETURN;
    END IF;

    IF p_total_amount IS NULL OR p_total_amount <= 0 THEN
        RETURN QUERY SELECT FALSE, p_txn_id, 0.00::NUMERIC(18,2), 0.00::NUMERIC(18,2), 0.00::NUMERIC(18,2), 'FAILED'::VARCHAR(30), 'INVALID_AMOUNT'::VARCHAR(100), 'Wallet amount must be greater than zero'::VARCHAR(500);
        RETURN;
    END IF;

    p_entry_type   := UPPER(TRIM(p_entry_type));
    p_service_name := UPPER(TRIM(COALESCE(p_service_name, 'PAYIN_TOPUP')));
    p_wallet_type  := UPPER(TRIM(COALESCE(p_wallet_type, 'MAIN')));
    v_actor_id     := COALESCE(p_created_by, p_retailer_id);

    -- Resolve BIGINT ref_ids if null
    IF v_retailer_ref_id IS NULL AND p_retailer_id IS NOT NULL THEN
        SELECT r.retailer_ref_id, r.company_ref_id, r.tenant_ref_id
        INTO v_retailer_ref_id, v_company_ref_id, v_tenant_ref_id
        FROM public.retailer r
        WHERE r.public_id = p_retailer_id
        LIMIT 1;
    END IF;

    IF v_company_ref_id IS NULL AND p_company_id IS NOT NULL THEN
        SELECT c.company_ref_id INTO v_company_ref_id FROM public.company c WHERE c.public_id = p_company_id LIMIT 1;
    END IF;

    IF v_tenant_ref_id IS NULL AND p_tenant_id IS NOT NULL THEN
        SELECT t.tenant_ref_id INTO v_tenant_ref_id FROM public.tenant t WHERE t.public_id = p_tenant_id LIMIT 1;
    END IF;
    v_tenant_ref_id := COALESCE(v_tenant_ref_id, 1);

    -- Idempotency check: prevent duplicate entry for the same (txn_id, entry_type, ref_id)
    IF EXISTS (
        SELECT 1
        FROM public.transactions t
        WHERE (t.retailer_id = p_retailer_id OR t.retailer_ref_id = v_retailer_ref_id OR t.user_ref_id = v_retailer_ref_id)
          AND t.txn_id = p_txn_id
          AND t.entry_type = p_entry_type
          AND (
              COALESCE(t.ref_id, t.txn_id) = COALESCE(p_ref_id, p_txn_id)
              OR t.ref_id IN (COALESCE(p_ref_id, p_txn_id) || '-PRIN', COALESCE(p_ref_id, p_txn_id) || '-CHG', COALESCE(p_ref_id, p_txn_id) || '-GST')
          )
    ) THEN
        RETURN QUERY SELECT FALSE, p_txn_id, 0.00::NUMERIC(18,2), 0.00::NUMERIC(18,2), p_total_amount, 'FAILED'::VARCHAR(30), 'DUPLICATE_TRANSACTION'::VARCHAR(100), FORMAT('Duplicate transaction exists for TxnID: %s, Entry: %s', p_txn_id, p_entry_type)::VARCHAR(500);
        RETURN;
    END IF;

    -- Lock Retailer Wallet FOR UPDATE
    SELECT
        rw.public_id,
        COALESCE(rw.wallet_balance, 0.00)::NUMERIC(18,2)
    INTO
        v_wallet_id,
        v_balance_before
    FROM public.retailer_wallet rw
    WHERE (rw.retailer_id = p_retailer_id OR rw.public_id = p_retailer_id OR (v_retailer_ref_id IS NOT NULL AND rw.user_ref_id = v_retailer_ref_id))
      AND rw.is_active = TRUE
      AND (rw.is_deleted IS NULL OR rw.is_deleted = FALSE)
    ORDER BY rw.id ASC
    LIMIT 1
    FOR UPDATE;

    IF v_wallet_id IS NULL THEN
        RETURN QUERY SELECT FALSE, p_txn_id, 0.00::NUMERIC(18,2), 0.00::NUMERIC(18,2), p_total_amount, 'FAILED'::VARCHAR(30), 'WALLET_NOT_FOUND'::VARCHAR(100), FORMAT('Active wallet not found for retailer %s', COALESCE(p_retailer_id::TEXT, v_retailer_ref_id::TEXT))::VARCHAR(500);
        RETURN;
    END IF;

    -- Calculate balance after
    IF p_entry_type = 'DEBIT' THEN
        IF v_balance_before < p_total_amount THEN
            RETURN QUERY SELECT FALSE, p_txn_id, v_balance_before, v_balance_before, p_total_amount, 'FAILED'::VARCHAR(30), 'INSUFFICIENT_BALANCE'::VARCHAR(100), FORMAT('Insufficient wallet balance. Available: %s, Required: %s', v_balance_before, p_total_amount)::VARCHAR(500);
            RETURN;
        END IF;
        v_balance_after := v_balance_before - p_total_amount;
    ELSE
        v_balance_after := v_balance_before + p_total_amount;
    END IF;

    -- Update Retailer Wallet
    UPDATE public.retailer_wallet
    SET
        wallet_balance = v_balance_after,
        updated_date = NOW()
    WHERE public.retailer_wallet.public_id = v_wallet_id;

    -- Date and Time Keys
    v_partition_year  := EXTRACT(YEAR FROM NOW())::SMALLINT;
    v_partition_month := EXTRACT(MONTH FROM NOW())::SMALLINT;
    v_partition_day   := EXTRACT(DAY FROM NOW())::SMALLINT;

    v_day_key         := EXTRACT(DAY FROM NOW())::INTEGER;
    v_week_key        := EXTRACT(WEEK FROM NOW())::INTEGER;
    v_month_key       := EXTRACT(MONTH FROM NOW())::INTEGER;
    v_quarter_key     := EXTRACT(QUARTER FROM NOW())::INTEGER;
    v_year_key        := EXTRACT(YEAR FROM NOW())::INTEGER;
    v_date_key        := TO_CHAR(NOW(), 'YYYYMMDD')::INTEGER;
    v_time_key        := TO_CHAR(NOW(), 'HH24MISS')::INTEGER;

    IF v_month_key >= 4 THEN
        v_financial_year_key    := v_year_key;
        v_financial_quarter_key := ((v_month_key - 4) / 3) + 1;
        v_financial_month_key   := v_month_key - 3;
    ELSE
        v_financial_year_key    := v_year_key - 1;
        v_financial_quarter_key := 4;
        v_financial_month_key   := v_month_key + 9;
    END IF;

    v_narration_str := COALESCE(
        NULLIF(TRIM(p_narration), ''),
        CASE
            WHEN p_entry_type = 'CREDIT' THEN p_service_name || ' Credit (TID: ' || p_txn_id || ')'
            ELSE p_service_name || ' Debit (TID: ' || p_txn_id || ')'
        END
    );

    v_payout_amt := ROUND(COALESCE(p_payout_amount, 0.00), 2);
    v_charge_amt := ROUND(COALESCE(p_charge_amount, 0.00), 2);
    v_gst_amt    := ROUND(COALESCE(p_gst_amount, 0.00), 2);
    v_split_ok   := (v_payout_amt >= 0 AND v_charge_amt >= 0 AND v_gst_amt >= 0 AND ROUND(v_payout_amt + v_charge_amt + v_gst_amt, 2) = ROUND(p_total_amount, 2));
    v_comp_count := (CASE WHEN v_payout_amt > 0 THEN 1 ELSE 0 END)
                  + (CASE WHEN v_charge_amt > 0 THEN 1 ELSE 0 END)
                  + (CASE WHEN v_gst_amt > 0 THEN 1 ELSE 0 END);

    IF v_split_ok AND v_comp_count > 1 THEN
        v_running_bal := v_balance_before;

        IF v_payout_amt > 0 THEN
            v_line_before := v_running_bal;
            v_line_after  := CASE WHEN p_entry_type = 'DEBIT' THEN v_line_before - v_payout_amt ELSE v_line_before + v_payout_amt END;
            v_line_narr   := LEFT(
                CASE
                    WHEN p_service_name LIKE 'PAYOUT%' THEN
                        CASE WHEN p_entry_type = 'DEBIT'
                             THEN 'Payout Principal Amount (TID: ' || p_txn_id || ')'
                             ELSE 'Reversal – Payout Principal Amount (Original TID: ' || p_txn_id || ')'
                        END
                    ELSE
                        COALESCE(NULLIF(TRIM(p_narration), ''), p_service_name)
                        || CASE WHEN p_entry_type = 'DEBIT' THEN ' – Principal Debit' ELSE ' – Principal Reversal Credit' END
                        || ' (TID: ' || p_txn_id || ')'
                END,
                500
            );
            INSERT INTO public.transactions (
                public_id, tenant_id, company_id, retailer_id, retailer_name,
                tenant_ref_id, company_ref_id, retailer_ref_id,
                user_ref_id, user_type_ref_id,
                dist_id, dist_name, sd_id, sd_name, rm_id, rm_name,
                distributor_ref_id, super_distributor_ref_id, regional_manager_ref_id,
                vendor_id, vendor_name, txn_id, ref_id, table_ref_id,
                service_name, wallet_type, user_type, entry_type, amount,
                balance_before, balance_after, status, narration,
                day_key, week_key, month_key, quarter_key, year_key,
                financial_year_key, financial_quarter_key, financial_month_key,
                date_key, time_key,
                partition_year, partition_month, partition_day,
                is_active, is_deleted, created_at, updated_at, created_by, updated_by
            ) VALUES (
                gen_random_uuid(), p_tenant_id, p_company_id, p_retailer_id, p_retailer_name,
                v_tenant_ref_id, v_company_ref_id, v_retailer_ref_id,
                v_retailer_ref_id, COALESCE(p_user_type_ref_id, 2),
                p_dist_id, p_dist_name, p_sd_id, p_sd_name, p_rm_id, p_rm_name,
                v_distributor_ref_id, v_super_dist_ref_id, v_rm_ref_id,
                p_vendor_id, COALESCE(p_vendor_name, 'Commercial Bank'), p_txn_id, COALESCE(NULLIF(TRIM(p_ref_id), ''), p_txn_id) || '-PRIN', p_table_ref_id,
                p_service_name, p_wallet_type, p_user_type, p_entry_type, v_payout_amt,
                v_line_before, v_line_after, 'SUCCESS', v_line_narr,
                v_day_key, v_week_key, v_month_key, v_quarter_key, v_year_key,
                v_financial_year_key, v_financial_quarter_key, v_financial_month_key,
                v_date_key, v_time_key,
                v_partition_year, v_partition_month, v_partition_day,
                TRUE, FALSE, NOW(), NOW(), v_actor_id, v_actor_id
            );
            INSERT INTO public.wallet_ledger (
                public_id, tenant_id, company_id, retailer_id,
                user_ref_id, user_type_ref_id, transaction_type,
                credit_amount, debit_amount, balance_before, balance_after,
                reference_id, version_no, record_status, created_date, updated_date, is_active, is_deleted
            ) VALUES (
                gen_random_uuid(), p_tenant_id, p_company_id, p_retailer_id,
                v_retailer_ref_id, COALESCE(p_user_type_ref_id, 2), p_service_name,
                CASE WHEN p_entry_type = 'CREDIT' THEN v_payout_amt ELSE 0.00 END,
                CASE WHEN p_entry_type = 'DEBIT' THEN v_payout_amt ELSE 0.00 END,
                v_line_before, v_line_after, COALESCE(NULLIF(TRIM(p_ref_id), ''), p_txn_id) || '-PRIN', 1, 'ACTIVE', NOW(), NOW(), TRUE, FALSE
            );
            v_running_bal := v_line_after;
        END IF;

        IF v_charge_amt > 0 THEN
            v_line_before := v_running_bal;
            v_line_after  := CASE WHEN p_entry_type = 'DEBIT' THEN v_line_before - v_charge_amt ELSE v_line_before + v_charge_amt END;
            v_line_narr   := LEFT(
                CASE
                    WHEN p_service_name LIKE 'PAYOUT%' THEN
                        CASE WHEN p_entry_type = 'DEBIT'
                             THEN 'Payout Service Charges (TID: ' || p_txn_id || ')'
                             ELSE 'Reversal – Payout Service Charges (Original TID: ' || p_txn_id || ')'
                        END
                    ELSE
                        p_service_name || CASE WHEN p_entry_type = 'DEBIT' THEN ' – Service Charge Debit (TID: ' ELSE ' – Service Charge Credit Reversal (Original TID: ' END || p_txn_id || ')'
                END,
                500
            );
            INSERT INTO public.transactions (
                public_id, tenant_id, company_id, retailer_id, retailer_name,
                tenant_ref_id, company_ref_id, retailer_ref_id,
                user_ref_id, user_type_ref_id,
                dist_id, dist_name, sd_id, sd_name, rm_id, rm_name,
                distributor_ref_id, super_distributor_ref_id, regional_manager_ref_id,
                vendor_id, vendor_name, txn_id, ref_id, table_ref_id,
                service_name, wallet_type, user_type, entry_type, amount,
                balance_before, balance_after, status, narration,
                day_key, week_key, month_key, quarter_key, year_key,
                financial_year_key, financial_quarter_key, financial_month_key,
                date_key, time_key,
                partition_year, partition_month, partition_day,
                is_active, is_deleted, created_at, updated_at, created_by, updated_by
            ) VALUES (
                gen_random_uuid(), p_tenant_id, p_company_id, p_retailer_id, p_retailer_name,
                v_tenant_ref_id, v_company_ref_id, v_retailer_ref_id,
                v_retailer_ref_id, COALESCE(p_user_type_ref_id, 2),
                p_dist_id, p_dist_name, p_sd_id, p_sd_name, p_rm_id, p_rm_name,
                v_distributor_ref_id, v_super_dist_ref_id, v_rm_ref_id,
                p_vendor_id, COALESCE(p_vendor_name, 'Commercial Bank'), p_txn_id, COALESCE(NULLIF(TRIM(p_ref_id), ''), p_txn_id) || '-CHG', p_table_ref_id,
                p_service_name, p_wallet_type, p_user_type, p_entry_type, v_charge_amt,
                v_line_before, v_line_after, 'SUCCESS', v_line_narr,
                v_day_key, v_week_key, v_month_key, v_quarter_key, v_year_key,
                v_financial_year_key, v_financial_quarter_key, v_financial_month_key,
                v_date_key, v_time_key,
                v_partition_year, v_partition_month, v_partition_day,
                TRUE, FALSE, NOW(), NOW(), v_actor_id, v_actor_id
            );
            INSERT INTO public.wallet_ledger (
                public_id, tenant_id, company_id, retailer_id,
                user_ref_id, user_type_ref_id, transaction_type,
                credit_amount, debit_amount, balance_before, balance_after,
                reference_id, version_no, record_status, created_date, updated_date, is_active, is_deleted
            ) VALUES (
                gen_random_uuid(), p_tenant_id, p_company_id, p_retailer_id,
                v_retailer_ref_id, COALESCE(p_user_type_ref_id, 2), p_service_name,
                CASE WHEN p_entry_type = 'CREDIT' THEN v_charge_amt ELSE 0.00 END,
                CASE WHEN p_entry_type = 'DEBIT' THEN v_charge_amt ELSE 0.00 END,
                v_line_before, v_line_after, COALESCE(NULLIF(TRIM(p_ref_id), ''), p_txn_id) || '-CHG', 1, 'ACTIVE', NOW(), NOW(), TRUE, FALSE
            );
            v_running_bal := v_line_after;
        END IF;

        IF v_gst_amt > 0 THEN
            v_line_before := v_running_bal;
            v_line_after  := CASE WHEN p_entry_type = 'DEBIT' THEN v_line_before - v_gst_amt ELSE v_line_before + v_gst_amt END;
            v_line_narr   := LEFT(
                CASE
                    WHEN p_service_name LIKE 'PAYOUT%' THEN
                        CASE WHEN p_entry_type = 'DEBIT'
                             THEN 'GST on Payout Service Charges (TID: ' || p_txn_id || ')'
                             ELSE 'Reversal – GST on Payout Service Charges (Original TID: ' || p_txn_id || ')'
                        END
                    ELSE
                        p_service_name || CASE WHEN p_entry_type = 'DEBIT' THEN ' – GST Debit (TID: ' ELSE ' – GST Credit Reversal (Original TID: ' END || p_txn_id || ')'
                END,
                500
            );
            INSERT INTO public.transactions (
                public_id, tenant_id, company_id, retailer_id, retailer_name,
                tenant_ref_id, company_ref_id, retailer_ref_id,
                user_ref_id, user_type_ref_id,
                dist_id, dist_name, sd_id, sd_name, rm_id, rm_name,
                distributor_ref_id, super_distributor_ref_id, regional_manager_ref_id,
                vendor_id, vendor_name, txn_id, ref_id, table_ref_id,
                service_name, wallet_type, user_type, entry_type, amount,
                balance_before, balance_after, status, narration,
                day_key, week_key, month_key, quarter_key, year_key,
                financial_year_key, financial_quarter_key, financial_month_key,
                date_key, time_key,
                partition_year, partition_month, partition_day,
                is_active, is_deleted, created_at, updated_at, created_by, updated_by
            ) VALUES (
                gen_random_uuid(), p_tenant_id, p_company_id, p_retailer_id, p_retailer_name,
                v_tenant_ref_id, v_company_ref_id, v_retailer_ref_id,
                v_retailer_ref_id, COALESCE(p_user_type_ref_id, 2),
                p_dist_id, p_dist_name, p_sd_id, p_sd_name, p_rm_id, p_rm_name,
                v_distributor_ref_id, v_super_dist_ref_id, v_rm_ref_id,
                p_vendor_id, COALESCE(p_vendor_name, 'Commercial Bank'), p_txn_id, COALESCE(NULLIF(TRIM(p_ref_id), ''), p_txn_id) || '-GST', p_table_ref_id,
                p_service_name, p_wallet_type, p_user_type, p_entry_type, v_gst_amt,
                v_line_before, v_line_after, 'SUCCESS', v_line_narr,
                v_day_key, v_week_key, v_month_key, v_quarter_key, v_year_key,
                v_financial_year_key, v_financial_quarter_key, v_financial_month_key,
                v_date_key, v_time_key,
                v_partition_year, v_partition_month, v_partition_day,
                TRUE, FALSE, NOW(), NOW(), v_actor_id, v_actor_id
            );
            INSERT INTO public.wallet_ledger (
                public_id, tenant_id, company_id, retailer_id,
                user_ref_id, user_type_ref_id, transaction_type,
                credit_amount, debit_amount, balance_before, balance_after,
                reference_id, version_no, record_status, created_date, updated_date, is_active, is_deleted
            ) VALUES (
                gen_random_uuid(), p_tenant_id, p_company_id, p_retailer_id,
                v_retailer_ref_id, COALESCE(p_user_type_ref_id, 2), p_service_name,
                CASE WHEN p_entry_type = 'CREDIT' THEN v_gst_amt ELSE 0.00 END,
                CASE WHEN p_entry_type = 'DEBIT' THEN v_gst_amt ELSE 0.00 END,
                v_line_before, v_line_after, COALESCE(NULLIF(TRIM(p_ref_id), ''), p_txn_id) || '-GST', 1, 'ACTIVE', NOW(), NOW(), TRUE, FALSE
            );
            v_running_bal := v_line_after;
        END IF;

        IF ROUND(v_running_bal, 2) <> ROUND(v_balance_after, 2) THEN
            RAISE EXCEPTION 'Ledger running balance mismatch. Ledger: %, Wallet: %', v_running_bal, v_balance_after;
        END IF;
    ELSE
        -- Single line entry
        INSERT INTO public.transactions (
            public_id, tenant_id, company_id, retailer_id, retailer_name,
            tenant_ref_id, company_ref_id, retailer_ref_id,
            user_ref_id, user_type_ref_id,
            dist_id, dist_name, sd_id, sd_name, rm_id, rm_name,
            distributor_ref_id, super_distributor_ref_id, regional_manager_ref_id,
            vendor_id, vendor_name, txn_id, ref_id, table_ref_id,
            service_name, wallet_type, user_type, entry_type, amount,
            balance_before, balance_after, status, narration,
            day_key, week_key, month_key, quarter_key, year_key,
            financial_year_key, financial_quarter_key, financial_month_key,
            date_key, time_key,
            partition_year, partition_month, partition_day,
            is_active, is_deleted, created_at, updated_at, created_by, updated_by
        ) VALUES (
            gen_random_uuid(), p_tenant_id, p_company_id, p_retailer_id, p_retailer_name,
            v_tenant_ref_id, v_company_ref_id, v_retailer_ref_id,
            v_retailer_ref_id, COALESCE(p_user_type_ref_id, 2),
            p_dist_id, p_dist_name, p_sd_id, p_sd_name, p_rm_id, p_rm_name,
            v_distributor_ref_id, v_super_dist_ref_id, v_rm_ref_id,
            p_vendor_id, COALESCE(p_vendor_name, 'Commercial Bank'), p_txn_id, p_ref_id, p_table_ref_id,
            p_service_name, p_wallet_type, p_user_type, p_entry_type, p_total_amount,
            v_balance_before, v_balance_after, 'SUCCESS', v_narration_str,
            v_day_key, v_week_key, v_month_key, v_quarter_key, v_year_key,
            v_financial_year_key, v_financial_quarter_key, v_financial_month_key,
            v_date_key, v_time_key,
            v_partition_year, v_partition_month, v_partition_day,
            TRUE, FALSE, NOW(), NOW(), v_actor_id, v_actor_id
        );

        -- Also insert into wallet_ledger table for audit
        INSERT INTO public.wallet_ledger (
            public_id, tenant_id, company_id, retailer_id,
            user_ref_id, user_type_ref_id,
            transaction_type,
            credit_amount, debit_amount,
            balance_before, balance_after,
            reference_id,
            version_no, record_status,
            created_date, updated_date,
            is_active, is_deleted
        ) VALUES (
            gen_random_uuid(), p_tenant_id, p_company_id, p_retailer_id,
            v_retailer_ref_id, COALESCE(p_user_type_ref_id, 2),
            p_service_name,
            CASE WHEN p_entry_type = 'CREDIT' THEN p_total_amount ELSE 0.00 END,
            CASE WHEN p_entry_type = 'DEBIT' THEN p_total_amount ELSE 0.00 END,
            v_balance_before, v_balance_after,
            p_txn_id,
            1, 'ACTIVE',
            NOW(), NOW(),
            TRUE, FALSE
        );
    END IF;

    RETURN QUERY
    SELECT TRUE, p_txn_id, v_balance_before, v_balance_after, p_total_amount, 'SUCCESS'::VARCHAR(30), NULL::VARCHAR(100), NULL::VARCHAR(500);

END;
$$;


-- 3. Create or Replace public.get_transactions_report
CREATE OR REPLACE FUNCTION public.get_transactions_report(
    p_tenant_ref_id       BIGINT,
    p_company_ref_id      BIGINT DEFAULT NULL,
    p_user_ref_id         BIGINT DEFAULT NULL,
    p_rm_ref_id           BIGINT DEFAULT NULL,
    p_user_type           VARCHAR(50) DEFAULT NULL,

    p_from_date           DATE DEFAULT CURRENT_DATE,
    p_to_date             DATE DEFAULT CURRENT_DATE,

    p_service             VARCHAR(100) DEFAULT NULL,
    p_wallet              VARCHAR(450) DEFAULT NULL,
    p_entry               VARCHAR(10) DEFAULT NULL,
    p_status              VARCHAR(100) DEFAULT NULL,

    p_search              VARCHAR(200) DEFAULT NULL,

    p_page                INTEGER DEFAULT 1,
    p_limit               INTEGER DEFAULT 25,
    p_user_type_ref_id    BIGINT DEFAULT NULL
)
RETURNS TABLE (
    txn_id                VARCHAR(100),
    ref_id                VARCHAR(500),
    service               VARCHAR(100),
    wallet                VARCHAR(450),
    entry                 VARCHAR(10),
    amount                NUMERIC(18,2),
    opening_bal           NUMERIC(18,2),
    closing_bal           NUMERIC(18,2),
    description           VARCHAR(5000),
    date_time             TIMESTAMPTZ,
    status                VARCHAR(100),
    company               VARCHAR(500),
    retailer              VARCHAR(500),
    distributor           VARCHAR(500),
    sd                    VARCHAR(500),
    rm                    VARCHAR(500)
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
DECLARE
    v_offset     INTEGER;
    v_from_dt    TIMESTAMPTZ;
    v_to_dt      TIMESTAMPTZ;
BEGIN
    p_page   := GREATEST(COALESCE(p_page, 1), 1);
    p_limit  := LEAST(GREATEST(COALESCE(p_limit, 25), 1), 100);
    v_offset := (p_page - 1) * p_limit;

    -- Timezone handling: Asia/Kolkata (IST: UTC+05:30) bounds
    v_from_dt := (COALESCE(p_from_date, CURRENT_DATE)::TEXT || ' 00:00:00+05:30')::TIMESTAMPTZ;
    v_to_dt   := (COALESCE(p_to_date, CURRENT_DATE)::TEXT || ' 23:59:59.999999+05:30')::TIMESTAMPTZ;

    RETURN QUERY
    SELECT
        t.txn_id::VARCHAR(100) AS txn_id,
        COALESCE(t.ref_id, t.txn_id, '')::VARCHAR(500) AS ref_id,
        COALESCE(t.service_name, 'PAYIN_TOPUP')::VARCHAR(100) AS service,
        COALESCE(t.wallet_type, 'MAIN')::VARCHAR(450) AS wallet,
        COALESCE(t.entry_type, 'CREDIT')::VARCHAR(10) AS entry,
        COALESCE(t.amount, 0.00)::NUMERIC(18,2) AS amount,
        COALESCE(t.balance_before, 0.00)::NUMERIC(18,2) AS opening_bal,
        COALESCE(t.balance_after, 0.00)::NUMERIC(18,2) AS closing_bal,
        COALESCE(t.narration, '')::VARCHAR(5000) AS description,
        t.created_at AS date_time,
        COALESCE(t.status, 'SUCCESS')::VARCHAR(100) AS status,
        COALESCE(c.company_name, c.display_name, c.legal_name, 'SMSPAY')::VARCHAR(500) AS company,
        COALESCE(r.store_name, r.legal_name, t.retailer_name, r.owner_name, 'Retailer')::VARCHAR(500) AS retailer,
        COALESCE(t.dist_name, d.business_name, d.owner_name, '')::VARCHAR(500) AS distributor,
        COALESCE(t.sd_name, sd.business_name, sd.owner_name, '')::VARCHAR(500) AS sd,
        COALESCE(t.rm_name, rm.full_name, '')::VARCHAR(500) AS rm
    FROM public.transactions t
    LEFT JOIN public.retailer r ON (r.retailer_ref_id = t.user_ref_id AND (t.user_type_ref_id IS NULL OR t.user_type_ref_id = 2))
    LEFT JOIN public.distributor d ON (d.distributor_ref_id = t.user_ref_id AND t.user_type_ref_id = 3) OR (d.distributor_ref_id = r.distributor_ref_id)
    LEFT JOIN public.super_distributor sd ON (sd.super_distributor_ref_id = t.user_ref_id AND t.user_type_ref_id = 4) OR (sd.super_distributor_ref_id = d.super_distributor_ref_id)
    LEFT JOIN public.regional_manager rm ON (rm.id = t.user_ref_id AND t.user_type_ref_id = 6) OR (rm.id = r.regional_manager_ref_id)
    LEFT JOIN public.company c ON c.company_ref_id = COALESCE(t.company_ref_id, r.company_ref_id, d.company_ref_id, sd.company_ref_id, 1)
    WHERE
        -- Multi-tenancy
        (p_tenant_ref_id IS NULL OR COALESCE(t.tenant_ref_id, r.tenant_ref_id, 1) = p_tenant_ref_id OR t.tenant_ref_id IS NULL)
        AND (t.is_deleted IS NULL OR t.is_deleted = FALSE)
        AND (t.is_active IS NULL OR t.is_active = TRUE)

        -- IST Date Filtering
        AND t.created_at >= v_from_dt
        AND t.created_at <= v_to_dt

        -- Company Scoping
        AND (p_company_ref_id IS NULL OR COALESCE(t.company_ref_id, r.company_ref_id, 1) = p_company_ref_id OR t.company_ref_id IS NULL)
        
        -- Dynamic User Scoping
        AND (
            p_user_ref_id IS NULL 
            OR (t.user_ref_id = p_user_ref_id AND (p_user_type_ref_id IS NULL OR t.user_type_ref_id = p_user_type_ref_id))
            OR (t.retailer_ref_id = p_user_ref_id)
        )
        
        -- Role and Service Filters
        AND (p_user_type_ref_id IS NULL OR t.user_type_ref_id = p_user_type_ref_id)
        AND (p_user_type IS NULL OR p_user_type = 'ALL' OR UPPER(COALESCE(t.user_type, 'RETAILER')) = UPPER(p_user_type))
        AND (
            p_service IS NULL
            OR p_service = 'ALL'
            OR UPPER(t.service_name) = UPPER(p_service)
            OR (UPPER(p_service) = 'RECHARGE' AND UPPER(t.service_name) IN ('RECHARGE', 'MOBILE_PREPAID_RECHARGE', 'MOBILE_POSTPAID_BILL', 'MOBILE_PREPAID', 'MOBILE_POSTPAID'))
            OR (UPPER(p_service) = 'PAYOUT_REVERSAL' AND UPPER(t.service_name) IN ('PAYOUT', 'PAYOUT_REVERSAL') AND UPPER(t.entry_type) IN ('CREDIT', 'CR'))
        )
        AND (p_wallet IS NULL OR p_wallet = 'ALL' OR UPPER(COALESCE(t.wallet_type, 'MAIN')) = UPPER(p_wallet))
        AND (
            p_entry IS NULL 
            OR p_entry = 'ALL' 
            OR UPPER(t.entry_type) = UPPER(p_entry) 
            OR (UPPER(p_entry) = 'CR' AND UPPER(t.entry_type) = 'CREDIT') 
            OR (UPPER(p_entry) = 'DR' AND UPPER(t.entry_type) = 'DEBIT')
        )
        AND (p_status IS NULL OR p_status = 'ALL' OR UPPER(t.status) = UPPER(p_status))
        
        -- Search
        AND (
            p_search IS NULL
            OR t.txn_id ILIKE '%' || p_search || '%'
            OR t.ref_id ILIKE '%' || p_search || '%'
            OR t.service_name ILIKE '%' || p_search || '%'
            OR t.narration ILIKE '%' || p_search || '%'
            OR t.retailer_name ILIKE '%' || p_search || '%'
            OR r.store_name ILIKE '%' || p_search || '%'
            OR r.legal_name ILIKE '%' || p_search || '%'
            OR c.company_name ILIKE '%' || p_search || '%'
        )
    ORDER BY t.created_at DESC, t.transactions_ref_id DESC
    LIMIT p_limit
    OFFSET v_offset;
END;
$$;


-- 4. Create or Replace public.get_user_wallet
CREATE OR REPLACE FUNCTION public.get_user_wallet(
    p_user_ref_id       BIGINT,
    p_user_type_ref_id  BIGINT DEFAULT 2
)
RETURNS TABLE (
    wallet_ref_id            BIGINT,
    user_ref_id              BIGINT,
    user_type_ref_id         BIGINT,
    user_type                VARCHAR(50),
    wallet_balance           NUMERIC(18,2),
    daily_transaction_limit  NUMERIC(18,2),
    single_transaction_limit NUMERIC(18,2),
    is_frozen                BOOLEAN,
    freeze_reason            TEXT,
    wallet_status            VARCHAR(50),
    is_active                BOOLEAN,
    created_date             TIMESTAMPTZ,
    updated_date             TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
#variable_conflict use_column
DECLARE
    v_user_type_code VARCHAR(50);
BEGIN
    IF UPPER(COALESCE(v_user_type_code, 'RETAILER')) = 'RETAILER' OR p_user_type_ref_id = 2 OR p_user_type_ref_id IS NULL THEN
        RETURN QUERY
        SELECT
            COALESCE(rw.id, 0)::BIGINT AS wallet_ref_id,
            COALESCE(rw.user_ref_id, r.retailer_ref_id, p_user_ref_id)::BIGINT AS user_ref_id,
            COALESCE(p_user_type_ref_id, 2)::BIGINT AS user_type_ref_id,
            'RETAILER'::VARCHAR(50) AS user_type,
            COALESCE(rw.wallet_balance, 0.00)::NUMERIC(18,2) AS wallet_balance,
            COALESCE(rw.daily_transaction_limit, 5000000.00)::NUMERIC(18,2) AS daily_transaction_limit,
            COALESCE(rw.single_transaction_limit, 500000.00)::NUMERIC(18,2) AS single_transaction_limit,
            COALESCE(rw.is_frozen, FALSE) AS is_frozen,
            rw.freeze_reason::TEXT AS freeze_reason,
            CASE
                WHEN COALESCE(rw.is_deleted, r.is_deleted, FALSE) = TRUE THEN 'DELETED'
                WHEN COALESCE(rw.is_active, r.is_active, TRUE) = FALSE THEN 'INACTIVE'
                WHEN COALESCE(rw.is_frozen, FALSE) = TRUE THEN 'FROZEN'
                WHEN UPPER(COALESCE(rw.record_status, r.record_status, 'ACTIVE')) = 'ACTIVE' THEN 'ACTIVE'
                ELSE UPPER(COALESCE(rw.record_status, r.record_status, 'ACTIVE'))
            END::VARCHAR(50) AS wallet_status,
            (COALESCE(rw.is_active, r.is_active, TRUE) AND NOT COALESCE(rw.is_deleted, r.is_deleted, FALSE)) AS is_active,
            COALESCE(rw.created_date, r.created_date, NOW()) AS created_date,
            COALESCE(rw.updated_date, r.updated_date, NOW()) AS updated_date
        FROM public.retailer r
        LEFT JOIN public.retailer_wallet rw ON (rw.retailer_id = r.public_id OR rw.user_ref_id = r.retailer_ref_id) AND (rw.is_deleted IS NULL OR rw.is_deleted = FALSE)
        WHERE r.retailer_ref_id = p_user_ref_id
        ORDER BY rw.id DESC NULLS LAST
        LIMIT 1;
    ELSE
        RETURN QUERY
        SELECT
            0::BIGINT AS wallet_ref_id,
            p_user_ref_id AS user_ref_id,
            p_user_type_ref_id AS user_type_ref_id,
            'UNKNOWN'::VARCHAR(50) AS user_type,
            0.00::NUMERIC(18,2) AS wallet_balance,
            5000000.00::NUMERIC(18,2) AS daily_transaction_limit,
            500000.00::NUMERIC(18,2) AS single_transaction_limit,
            FALSE AS is_frozen,
            NULL::TEXT AS freeze_reason,
            'ACTIVE'::VARCHAR(50) AS wallet_status,
            TRUE AS is_active,
            NOW() AS created_date,
            NOW() AS updated_date;
    END IF;
END;
$$;

