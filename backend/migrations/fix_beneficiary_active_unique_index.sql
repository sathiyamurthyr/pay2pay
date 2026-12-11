-- Migration: Status-aware partial unique index for active beneficiary_master records
-- Allows re-registration after soft-deletion while preserving all historical rows and enforcing active uniqueness.

ALTER TABLE public.beneficiary_master DROP CONSTRAINT IF EXISTS uq_bene_master_acc_ifsc;
DROP INDEX IF EXISTS public.uq_bene_master_acc_ifsc;

CREATE UNIQUE INDEX IF NOT EXISTS uq_bene_master_acc_ifsc
    ON public.beneficiary_master (account_number, ifsc_code)
    WHERE (
        is_active = true
        AND is_deleted = false
        AND COALESCE(status, 'ACTIVE') NOT IN ('INACTIVE', 'SOFT_DELETED', 'DELETED', 'MERGED')
    );

-- Ensure any already soft-deleted beneficiary_master records also have their mappings marked inactive/deleted
UPDATE public.beneficiary_customer_mapping m
SET
    is_active = false,
    is_deleted = true,
    deleted_at = COALESCE(m.deleted_at, bm.deleted_at, NOW())
FROM public.beneficiary_master bm
WHERE m.beneficiary_id = bm.public_id
  AND (
      bm.is_deleted = true
      OR bm.is_active = false
      OR UPPER(COALESCE(bm.status, '')) IN ('INACTIVE', 'SOFT_DELETED', 'DELETED', 'MERGED')
  )
  AND (m.is_active = true OR m.is_deleted = false);
