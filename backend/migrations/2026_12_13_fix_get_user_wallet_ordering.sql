-- Migration: Align public.get_user_wallet active-wallet selection with public.wallet_balance_update
-- Ensures header wallet lookups always read the exact same active retailer_wallet row (ORDER BY rw.id ASC, is_active = TRUE)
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
        LEFT JOIN public.retailer_wallet rw
          ON (rw.retailer_id = r.public_id OR rw.user_ref_id = r.retailer_ref_id)
         AND (rw.is_active IS NULL OR rw.is_active = TRUE)
         AND (rw.is_deleted IS NULL OR rw.is_deleted = FALSE)
        WHERE r.retailer_ref_id = p_user_ref_id
        ORDER BY rw.id ASC NULLS LAST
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
