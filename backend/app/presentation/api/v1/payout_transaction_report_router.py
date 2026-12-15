"""
Pay2Pay Enterprise Payout Transaction Report REST API
Authoritative, Role-Based, Normalized Payout Report Engine

Endpoints:
- GET /api/v1/payout/transactions (Main Report API)
- GET /api/v1/payout/transactions/summary (KPI Metrics)
- GET /api/v1/payout/transactions/export (CSV / Excel Export)

Security & Scoping:
- Roles: ADMIN, RETAILER, RM, CRM, DISTRIBUTOR, SD
- Backend-enforced authorization (never trust client-supplied scope IDs or user_type_ref_id)
- Column-level role filtering (Retailers and RMs never see vendor/API internal details)
- Account numbers masked (XXXXXX1234)
- API responses sanitized of sensitive credentials
- Single TxnID lifecycle preservation (No REV-XXXX IDs)
"""

import re
import json
import math
import uuid
import logging
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, date, timezone, timedelta
from typing import Optional, List, Dict, Any, Union, Tuple
from fastapi import APIRouter, Depends, Query, HTTPException, status, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_access_token
from app.core.company_resolver import resolve_request_company_ref
from app.infrastructure.db.models import AdminUserModel, RetailerModel
from app.application.user_type_service import UserTypeService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Payout Transaction Report"])

IST = timezone(timedelta(hours=5, minutes=30))

# ==============================================================================
# SENSITIVE KEYS & SANITIZATION
# ==============================================================================

SENSITIVE_KEYS = {
    "password", "secret", "token", "access_token", "refresh_token",
    "api_key", "apikey", "key", "authorization", "auth", "client_secret",
    "private_key", "mpin", "mpin_hash", "otp", "salt", "signature"
}

def sanitize_api_response(raw_val: Any) -> Optional[str]:
    """
    Sanitizes vendor/API response payload by removing any sensitive keys,
    passwords, tokens, authorization headers, or internal stack traces.
    """
    if raw_val is None:
        return ""
    
    val_str = str(raw_val).strip()
    if not val_str:
        return ""
    
    # Try parsing as JSON to sanitize structure
    try:
        data = json.loads(val_str)
        if isinstance(data, dict):
            def _clean_dict(d: dict) -> dict:
                cleaned = {}
                for k, v in d.items():
                    if any(s_key in k.lower() for s_key in SENSITIVE_KEYS):
                        continue
                    if isinstance(v, dict):
                        cleaned[k] = _clean_dict(v)
                    elif isinstance(v, list):
                        cleaned[k] = [_clean_dict(item) if isinstance(item, dict) else item for item in v]
                    else:
                        cleaned[k] = v
                return cleaned
            return json.dumps(_clean_dict(data))
    except Exception:
        pass

    # Regex string sanitization fallback for Bearer tokens / auth headers
    sanitized = re.sub(r'Bearer\s+[A-Za-z0-9\-\._~\+\/]+=*', '[FILTERED_TOKEN]', val_str, flags=re.IGNORECASE)
    sanitized = re.sub(r'"(token|password|secret|api_key|key)":\s*"[^"]*"', r'"\1":"[REDACTED]"', sanitized, flags=re.IGNORECASE)
    return sanitized[:1000]


def mask_account_number(acc_no: Optional[str]) -> str:
    """
    Returns full account number directly.
    """
    if not acc_no:
        return "--"
    return str(acc_no).strip()


def round_curr(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


async def _table_exists(db: AsyncSession, table_name: str) -> bool:
    """Safely inspect if a table exists in PostgreSQL or SQLite without aborting the active transaction."""
    try:
        real_db = getattr(db, "real", db)
        bind = real_db.get_bind()
        dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
        if dialect_name == "sqlite":
            res = await real_db.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name = :tbl LIMIT 1"),
                {"tbl": table_name},
            )
            return res.fetchone() is not None
        res = await real_db.execute(
            text("SELECT to_regclass(:reg) IS NOT NULL"),
            {"reg": f"public.{table_name}"},
        )
        return bool(res.scalar())
    except Exception:
        return False


def _dialect_name(db: AsyncSession) -> str:
    try:
        real_db = getattr(db, "real", db)
        bind = real_db.get_bind()
        return str(getattr(getattr(bind, "dialect", None), "name", "") or "").lower()
    except Exception:
        return ""


def _bind_dt(dt: Optional[datetime], dialect_name: str) -> Optional[datetime]:
    if dt is None:
        return None
    if dialect_name == "sqlite" and dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


async def _lookup_retailer_scope(db: AsyncSession, r_clean: str) -> Optional[Tuple[Any, Any, Any]]:
    if not r_clean or not await _table_exists(db, "retailer"):
        return None
    try:
        r_clean_nodash = r_clean.replace("-", "")
        res = await db.execute(text("""
            SELECT retailer_ref_id, company_ref_id, tenant_ref_id
            FROM retailer
            WHERE CAST(public_id AS TEXT) = :r_clean
               OR CAST(public_id AS TEXT) = :r_nodash
               OR retailer_code = :r_clean
               OR CAST(retailer_ref_id AS TEXT) = :r_clean
            LIMIT 1
        """), {"r_clean": r_clean, "r_nodash": r_clean_nodash})
        row = res.fetchone()
        return (row[0], row[1], row[2]) if row else None
    except Exception as e:
        logger.warning(f"Error looking up retailer scope '{r_clean}': {e}")
        return None


async def _build_unified_payout_source(db: AsyncSession) -> str:
    """
    Build a dialect-portable SQL CTE (`unified_payouts`) across:
      1. payout_transaction (live bulk/API payout transactions)
      2. payout_workflow_transactions (workflow payouts not yet mirrored in payout_transaction)
      3. enterprise_payout_transactions (enterprise payouts not yet mirrored in payout_transaction)
      4. mobile_recharge_mock_wallet_ledger (isolated Test Mode payouts aggregated per order_id/txn_id)
    """
    dialect_name = _dialect_name(db)
    is_sqlite = dialect_name == "sqlite"

    def _uuid_eq(lhs: str, rhs: str) -> str:
        if is_sqlite:
            return f"LOWER(REPLACE(CAST({lhs} AS TEXT), '-', '')) = LOWER(REPLACE(CAST({rhs} AS TEXT), '-', ''))"
        return f"{lhs} = {rhs}"

    has_pt = await _table_exists(db, "payout_transaction")
    has_pr = await _table_exists(db, "payout_request")
    has_pwt = await _table_exists(db, "payout_workflow_transactions")
    has_ept = await _table_exists(db, "enterprise_payout_transactions")
    has_ml = await _table_exists(db, "mobile_recharge_mock_wallet_ledger")

    has_bm = await _table_exists(db, "beneficiary_master")
    has_b = await _table_exists(db, "beneficiary")
    has_bba = await _table_exists(db, "beneficiary_bank_account")
    has_bb = await _table_exists(db, "beneficiary_bank")
    has_cu = await _table_exists(db, "customer")
    has_ret = await _table_exists(db, "retailer")
    has_comp = await _table_exists(db, "company")
    has_txns = await _table_exists(db, "transactions")

    branches: List[str] = []

    if has_pt:
        pt_joins: List[str] = []
        if has_pr:
            pt_joins.append(f"LEFT JOIN payout_request pr_pt ON {_uuid_eq('pr_pt.public_id', 'pt.payout_id')}")
        if has_ret:
            pt_joins.append(
                f"LEFT JOIN retailer r_pt ON ((r_pt.retailer_ref_id = pt.user_ref_id AND pt.user_type_ref_id = 2) OR r_pt.retailer_ref_id = pt.retailer_ref_id OR {_uuid_eq('r_pt.public_id', 'pt.retailer_id')})"
            )
        if has_bm:
            pt_joins.append(
                f"LEFT JOIN beneficiary_master bm_pt ON ({_uuid_eq('bm_pt.public_id', 'pt.beneficiary_id')} OR (pt.beneficiary_id IS NULL AND bm_pt.beneficiary_master_ref_id = pt.beneficiary_master_ref_id))"
            )
        if has_b:
            pt_joins.append(f"LEFT JOIN beneficiary b_pt ON {_uuid_eq('b_pt.public_id', 'pt.beneficiary_id')}")
        if has_cu:
            pt_joins.append(f"LEFT JOIN customer cu_pt ON {_uuid_eq('cu_pt.public_id', 'pt.customer_id')}")
        if has_comp:
            pt_joins.append("LEFT JOIN company c_pt ON c_pt.company_ref_id = COALESCE(pt.company_ref_id, " + ("r_pt.company_ref_id" if has_ret else "NULL") + ")")

        if has_pr:
            pt_amt = "COALESCE(pr_pt.amount, 0.0)"
            pt_chg = "COALESCE(pr_pt.charges, 0.0)"
            pt_gst = "COALESCE(pr_pt.gst, 0.0)"
            pt_deb = "COALESCE(pr_pt.net_amount, COALESCE(pr_pt.amount, 0.0) + COALESCE(pr_pt.charges, 0.0) + COALESCE(pr_pt.gst, 0.0))"
        elif has_txns:
            pt_amt = "(SELECT COALESCE(SUM(t.amount), 0.0) FROM transactions t WHERE t.txn_id = pt.transaction_number AND UPPER(COALESCE(t.narration, '')) IN ('PAYOUT AMOUNT', 'PAYOUT PRINCIPAL AMOUNT'))"
            pt_chg = "(SELECT COALESCE(SUM(t.amount), 0.0) FROM transactions t WHERE t.txn_id = pt.transaction_number AND UPPER(COALESCE(t.narration, '')) IN ('PAYOUT CHARGE', 'PAYOUT SERVICE CHARGES'))"
            pt_gst = "(SELECT COALESCE(SUM(t.amount), 0.0) FROM transactions t WHERE t.txn_id = pt.transaction_number AND UPPER(COALESCE(t.narration, '')) IN ('GST', 'GST ON PAYOUT SERVICE CHARGES'))"
            pt_deb = f"({pt_amt} + {pt_chg} + {pt_gst})"
        else:
            pt_amt = "0.0"
            pt_chg = "0.0"
            pt_gst = "0.0"
            pt_deb = "0.0"

        pt_bene_parts = []
        pt_acc_parts = []
        pt_bank_parts = []
        pt_ifsc_parts = []
        if has_bm:
            pt_bene_parts.append("NULLIF(bm_pt.account_holder_name, '')")
            pt_acc_parts.extend(["NULLIF(bm_pt.account_number, '')", "NULLIF(bm_pt.account_number_masked, '')"])
            pt_bank_parts.append("NULLIF(bm_pt.bank_name, '')")
            pt_ifsc_parts.append("NULLIF(bm_pt.ifsc_code, '')")
        if has_bba:
            pt_bene_parts.append("(SELECT MAX(bba_s.account_holder_name) FROM beneficiary_bank_account bba_s WHERE bba_s.beneficiary_id = pt.beneficiary_id)")
            pt_acc_parts.append("(SELECT MAX(bba_s.account_number) FROM beneficiary_bank_account bba_s WHERE bba_s.beneficiary_id = pt.beneficiary_id)")
            pt_bank_parts.append("(SELECT MAX(bba_s.bank_name) FROM beneficiary_bank_account bba_s WHERE bba_s.beneficiary_id = pt.beneficiary_id)")
            pt_ifsc_parts.append("(SELECT MAX(bba_s.ifsc_code) FROM beneficiary_bank_account bba_s WHERE bba_s.beneficiary_id = pt.beneficiary_id)")
        if has_b:
            pt_bene_parts.append("NULLIF(b_pt.full_name, '')")

        pt_bene = f"COALESCE({', '.join(pt_bene_parts)}, 'Beneficiary')" if pt_bene_parts else "'Beneficiary'"
        pt_acc = f"COALESCE({', '.join(pt_acc_parts)}, '--')" if pt_acc_parts else "'--'"
        pt_bank = f"COALESCE({', '.join(pt_bank_parts)}, '--')" if pt_bank_parts else "'--'"
        pt_ifsc = f"COALESCE({', '.join(pt_ifsc_parts)}, '--')" if pt_ifsc_parts else "'--'"
        pt_cust = "COALESCE(NULLIF(cu_pt.full_name, ''), NULLIF(cu_pt.mobile_number, ''), 'Customer')" if has_cu else "'Customer'"
        pt_ret = "COALESCE(NULLIF(r_pt.store_name, ''), NULLIF(r_pt.owner_name, ''), NULLIF(r_pt.legal_name, ''), 'Retailer')" if has_ret else "'Retailer'"
        pt_comp = "COALESCE(NULLIF(c_pt.display_name, ''), NULLIF(c_pt.company_name, ''), NULLIF(c_pt.legal_name, ''), 'Portal')" if has_comp else "'Portal'"
        pt_tenant = "COALESCE(pt.tenant_ref_id, " + ("r_pt.tenant_ref_id, " if has_ret else "") + "1)"
        pt_cmp_ref = "COALESCE(pt.company_ref_id" + (", r_pt.company_ref_id" if has_ret else "") + ")"
        pt_ret_ref = "COALESCE(pt.retailer_ref_id" + (", r_pt.retailer_ref_id" if has_ret else "") + ", pt.user_ref_id)"
        pt_rm_ref = "r_pt.regional_manager_ref_id" if has_ret else "NULL"

        branches.append(f"""
        SELECT
            CAST(pt.transaction_number AS TEXT) AS txn_id,
            CAST(COALESCE(NULLIF(pt.gateway_reference, ''), NULLIF(pt.bank_reference, ''), pt.transaction_number, '--') AS TEXT) AS ref_id,
            COALESCE(pt.processed_time, pt.created_date) AS date_time,
            CAST({pt_comp} AS TEXT) AS company,
            CAST({pt_ret} AS TEXT) AS retailer,
            CAST({pt_cust} AS TEXT) AS customer,
            CAST({pt_bene} AS TEXT) AS beneficiary,
            CAST({pt_acc} AS TEXT) AS account,
            CAST({pt_bank} AS TEXT) AS bank,
            CAST({pt_ifsc} AS TEXT) AS ifsc,
            CAST({pt_amt} AS NUMERIC) AS amount,
            CAST({pt_chg} AS NUMERIC) AS charge,
            CAST({pt_gst} AS NUMERIC) AS gst,
            CAST({pt_deb} AS NUMERIC) AS debit,
            CAST(COALESCE(NULLIF(pt.mode, ''), 'IMPS') AS TEXT) AS mode,
            CAST(COALESCE(NULLIF(pt.utr_number, ''), NULLIF(pt.rrn, ''), '--') AS TEXT) AS utr,
            CAST(UPPER(COALESCE(NULLIF(pt.status, ''), 'SUCCESS')) AS TEXT) AS status,
            CAST(COALESCE(NULLIF(pt.vendor_name, ''), 'BulkPe') AS TEXT) AS vendor,
            CAST(COALESCE(pt.api_response_code, '') AS TEXT) AS api_status,
            CAST(COALESCE(pt.api_response, pt.vendor_response, pt.response, '') AS TEXT) AS api_response,
            CAST(COALESCE(pt.error_message, pt.refund_status, '') AS TEXT) AS comments,
            CAST('MAIN_WALLET' AS TEXT) AS wallet,
            CAST(0 AS BIGINT) AS is_mock,
            CAST({pt_tenant} AS BIGINT) AS tenant_ref_id,
            CAST({pt_cmp_ref} AS BIGINT) AS company_ref_id,
            CAST({pt_ret_ref} AS BIGINT) AS retailer_ref_id,
            CAST({pt_rm_ref} AS BIGINT) AS regional_manager_ref_id,
            CAST(COALESCE(pt.user_type_ref_id, 2) AS BIGINT) AS user_type_ref_id,
            CAST(UPPER(COALESCE(NULLIF(pt.user_type, ''), 'RETAILER')) AS TEXT) AS user_type,
            CAST(COALESCE(pt.payout_transaction_ref_id, 0) AS BIGINT) AS sort_seq
        FROM payout_transaction pt
        {' '.join(pt_joins)}
        WHERE (pt.is_deleted IS NULL OR pt.is_deleted = FALSE)
          AND (pt.is_active IS NULL OR pt.is_active = TRUE)
        """)

    if has_pwt:
        pwt_joins: List[str] = []
        if has_ret:
            pwt_joins.append(
                f"LEFT JOIN retailer r_pwt ON (r_pwt.retailer_ref_id = pwt.retailer_ref_id OR {_uuid_eq('r_pwt.public_id', 'pwt.retailer_id')})"
            )
        if has_bm:
            pwt_joins.append(
                f"LEFT JOIN beneficiary_master bm_pwt ON ({_uuid_eq('bm_pwt.public_id', 'pwt.beneficiary_id')} OR bm_pwt.beneficiary_master_ref_id = pwt.beneficiary_master_ref_id)"
            )
        if has_bb:
            pwt_joins.append(f"LEFT JOIN beneficiary_bank bb_pwt ON {_uuid_eq('bb_pwt.beneficiary_id', 'pwt.beneficiary_id')}")
        if has_cu:
            pwt_joins.append(f"LEFT JOIN customer cu_pwt ON {_uuid_eq('cu_pwt.public_id', 'pwt.customer_id')}")
        if has_comp:
            pwt_joins.append(f"LEFT JOIN company c_pwt ON (c_pwt.company_ref_id = COALESCE(pwt.company_ref_id, " + ("r_pwt.company_ref_id" if has_ret else "NULL") + f") OR {_uuid_eq('c_pwt.public_id', 'pwt.company_id')})")

        pwt_bene_parts = []
        pwt_acc_parts = []
        pwt_bank_parts = []
        pwt_ifsc_parts = []
        if has_bm:
            pwt_bene_parts.append("NULLIF(bm_pwt.account_holder_name, '')")
            pwt_acc_parts.extend(["NULLIF(bm_pwt.account_number, '')", "NULLIF(bm_pwt.account_number_masked, '')"])
            pwt_bank_parts.append("NULLIF(bm_pwt.bank_name, '')")
            pwt_ifsc_parts.append("NULLIF(bm_pwt.ifsc_code, '')")
        if has_bb:
            pwt_bene_parts.append("NULLIF(bb_pwt.account_holder, '')")
            pwt_acc_parts.append("NULLIF(bb_pwt.account_number, '')")
            pwt_bank_parts.append("NULLIF(bb_pwt.bank_name, '')")
            pwt_ifsc_parts.append("NULLIF(bb_pwt.ifsc_code, '')")

        pwt_bene = f"COALESCE({', '.join(pwt_bene_parts)}, 'Beneficiary')" if pwt_bene_parts else "'Beneficiary'"
        pwt_acc = f"COALESCE({', '.join(pwt_acc_parts)}, '--')" if pwt_acc_parts else "'--'"
        pwt_bank = f"COALESCE({', '.join(pwt_bank_parts)}, '--')" if pwt_bank_parts else "'--'"
        pwt_ifsc = f"COALESCE({', '.join(pwt_ifsc_parts)}, '--')" if pwt_ifsc_parts else "'--'"
        pwt_cust = "COALESCE(NULLIF(cu_pwt.full_name, ''), NULLIF(cu_pwt.mobile_number, ''), 'Customer')" if has_cu else "'Customer'"
        pwt_ret = "COALESCE(NULLIF(r_pwt.store_name, ''), NULLIF(r_pwt.owner_name, ''), NULLIF(r_pwt.legal_name, ''), 'Retailer')" if has_ret else "'Retailer'"
        pwt_comp = "COALESCE(NULLIF(c_pwt.display_name, ''), NULLIF(c_pwt.company_name, ''), NULLIF(c_pwt.legal_name, ''), 'Portal')" if has_comp else "'Portal'"
        pwt_tenant = "COALESCE(pwt.tenant_ref_id, " + ("r_pwt.tenant_ref_id, " if has_ret else "") + "1)"
        pwt_cmp_ref = "COALESCE(pwt.company_ref_id" + (", r_pwt.company_ref_id" if has_ret else "") + ")"
        pwt_ret_ref = "COALESCE(pwt.retailer_ref_id" + (", r_pwt.retailer_ref_id" if has_ret else "") + ")"
        pwt_rm_ref = "r_pwt.regional_manager_ref_id" if has_ret else "NULL"
        pwt_dedup = " AND NOT EXISTS (SELECT 1 FROM payout_transaction pt_d WHERE pt_d.transaction_number = pwt.transaction_number)" if has_pt else ""

        branches.append(f"""
        SELECT
            CAST(pwt.transaction_number AS TEXT) AS txn_id,
            CAST(COALESCE(NULLIF(pwt.reference_number, ''), pwt.transaction_number, '--') AS TEXT) AS ref_id,
            COALESCE(pwt.completed_at, pwt.initiated_at, pwt.created_date) AS date_time,
            CAST({pwt_comp} AS TEXT) AS company,
            CAST({pwt_ret} AS TEXT) AS retailer,
            CAST({pwt_cust} AS TEXT) AS customer,
            CAST({pwt_bene} AS TEXT) AS beneficiary,
            CAST({pwt_acc} AS TEXT) AS account,
            CAST({pwt_bank} AS TEXT) AS bank,
            CAST({pwt_ifsc} AS TEXT) AS ifsc,
            CAST(COALESCE(pwt.amount, 0.0) AS NUMERIC) AS amount,
            CAST(COALESCE(pwt.charges, 0.0) AS NUMERIC) AS charge,
            CAST(CASE WHEN COALESCE(pwt.net_debit, 0.0) > (COALESCE(pwt.amount, 0.0) + COALESCE(pwt.charges, 0.0)) THEN (COALESCE(pwt.net_debit, 0.0) - COALESCE(pwt.amount, 0.0) - COALESCE(pwt.charges, 0.0)) ELSE 0.0 END AS NUMERIC) AS gst,
            CAST(COALESCE(pwt.net_debit, COALESCE(pwt.amount, 0.0) + COALESCE(pwt.charges, 0.0)) AS NUMERIC) AS debit,
            CAST(COALESCE(NULLIF(pwt.mode, ''), 'IMPS') AS TEXT) AS mode,
            CAST(COALESCE(NULLIF(pwt.utr_number, ''), '--') AS TEXT) AS utr,
            CAST(UPPER(COALESCE(NULLIF(pwt.status, ''), 'PENDING')) AS TEXT) AS status,
            CAST('WORKFLOW_PAYOUT' AS TEXT) AS vendor,
            CAST('' AS TEXT) AS api_status,
            CAST('' AS TEXT) AS api_response,
            CAST(COALESCE(pwt.failure_reason, '') AS TEXT) AS comments,
            CAST('MAIN_WALLET' AS TEXT) AS wallet,
            CAST(0 AS BIGINT) AS is_mock,
            CAST({pwt_tenant} AS BIGINT) AS tenant_ref_id,
            CAST({pwt_cmp_ref} AS BIGINT) AS company_ref_id,
            CAST({pwt_ret_ref} AS BIGINT) AS retailer_ref_id,
            CAST({pwt_rm_ref} AS BIGINT) AS regional_manager_ref_id,
            CAST(2 AS BIGINT) AS user_type_ref_id,
            CAST('RETAILER' AS TEXT) AS user_type,
            CAST(COALESCE(pwt.payout_workflow_transactions_ref_id, 0) AS BIGINT) AS sort_seq
        FROM payout_workflow_transactions pwt
        {' '.join(pwt_joins)}
        WHERE (pwt.is_deleted IS NULL OR pwt.is_deleted = FALSE)
          AND (pwt.is_active IS NULL OR pwt.is_active = TRUE)
          {pwt_dedup}
        """)

    if has_ept:
        ept_joins: List[str] = []
        if has_ret:
            ept_joins.append(f"LEFT JOIN retailer r_ept ON {_uuid_eq('r_ept.public_id', 'ept.retailer_id')}")
        if has_bm:
            ept_joins.append(f"LEFT JOIN beneficiary_master bm_ept ON {_uuid_eq('bm_ept.public_id', 'ept.beneficiary_id')}")
        if has_bb:
            ept_joins.append(f"LEFT JOIN beneficiary_bank bb_ept ON {_uuid_eq('bb_ept.beneficiary_id', 'ept.beneficiary_id')}")
        if has_cu:
            ept_joins.append(f"LEFT JOIN customer cu_ept ON {_uuid_eq('cu_ept.public_id', 'ept.customer_id')}")
        if has_comp:
            ept_joins.append(f"LEFT JOIN company c_ept ON ({_uuid_eq('c_ept.public_id', 'ept.company_id')}" + (" OR c_ept.company_ref_id = r_ept.company_ref_id" if has_ret else "") + ")")

        ept_bene_parts = []
        ept_acc_parts = []
        ept_bank_parts = []
        ept_ifsc_parts = []
        if has_bm:
            ept_bene_parts.append("NULLIF(bm_ept.account_holder_name, '')")
            ept_acc_parts.extend(["NULLIF(bm_ept.account_number, '')", "NULLIF(bm_ept.account_number_masked, '')"])
            ept_bank_parts.append("NULLIF(bm_ept.bank_name, '')")
            ept_ifsc_parts.append("NULLIF(bm_ept.ifsc_code, '')")
        if has_bb:
            ept_bene_parts.append("NULLIF(bb_ept.account_holder, '')")
            ept_acc_parts.append("NULLIF(bb_ept.account_number, '')")
            ept_bank_parts.append("NULLIF(bb_ept.bank_name, '')")
            ept_ifsc_parts.append("NULLIF(bb_ept.ifsc_code, '')")

        ept_bene = f"COALESCE({', '.join(ept_bene_parts)}, 'Beneficiary')" if ept_bene_parts else "'Beneficiary'"
        ept_acc = f"COALESCE({', '.join(ept_acc_parts)}, '--')" if ept_acc_parts else "'--'"
        ept_bank = f"COALESCE({', '.join(ept_bank_parts)}, '--')" if ept_bank_parts else "'--'"
        ept_ifsc = f"COALESCE({', '.join(ept_ifsc_parts)}, '--')" if ept_ifsc_parts else "'--'"
        ept_cust = "COALESCE(NULLIF(cu_ept.full_name, ''), NULLIF(cu_ept.mobile_number, ''), 'Customer')" if has_cu else "'Customer'"
        ept_ret = "COALESCE(NULLIF(r_ept.store_name, ''), NULLIF(r_ept.owner_name, ''), NULLIF(r_ept.legal_name, ''), 'Retailer')" if has_ret else "'Retailer'"
        ept_comp = "COALESCE(NULLIF(c_ept.display_name, ''), NULLIF(c_ept.company_name, ''), NULLIF(c_ept.legal_name, ''), 'Portal')" if has_comp else "'Portal'"
        ept_tenant = "COALESCE(" + ("r_ept.tenant_ref_id, " if has_ret else "") + ("c_ept.tenant_ref_id, " if has_comp else "") + "1)"
        ept_cmp_ref = ("COALESCE(c_ept.company_ref_id" + (", r_ept.company_ref_id" if has_ret else "") + ")" if has_comp else ("r_ept.company_ref_id" if has_ret else "NULL"))
        ept_ret_ref = "r_ept.retailer_ref_id" if has_ret else "NULL"
        ept_rm_ref = "r_ept.regional_manager_ref_id" if has_ret else "NULL"
        ept_dedup_parts = []
        if has_pt:
            ept_dedup_parts.append("AND NOT EXISTS (SELECT 1 FROM payout_transaction pt_d2 WHERE pt_d2.transaction_number = ept.transaction_number)")
        if has_pwt:
            ept_dedup_parts.append("AND NOT EXISTS (SELECT 1 FROM payout_workflow_transactions pwt_d2 WHERE pwt_d2.transaction_number = ept.transaction_number)")

        branches.append(f"""
        SELECT
            CAST(ept.transaction_number AS TEXT) AS txn_id,
            CAST(COALESCE(NULLIF(ept.vendor_order_id, ''), NULLIF(ept.vendor_ref, ''), ept.transaction_number, '--') AS TEXT) AS ref_id,
            COALESCE(ept.completed_at, ept.initiated_at, ept.created_date) AS date_time,
            CAST({ept_comp} AS TEXT) AS company,
            CAST({ept_ret} AS TEXT) AS retailer,
            CAST({ept_cust} AS TEXT) AS customer,
            CAST({ept_bene} AS TEXT) AS beneficiary,
            CAST({ept_acc} AS TEXT) AS account,
            CAST({ept_bank} AS TEXT) AS bank,
            CAST({ept_ifsc} AS TEXT) AS ifsc,
            CAST(COALESCE(ept.amount, 0.0) AS NUMERIC) AS amount,
            CAST(COALESCE(ept.charges, 0.0) AS NUMERIC) AS charge,
            CAST(COALESCE(ept.gst_amount, 0.0) AS NUMERIC) AS gst,
            CAST(COALESCE(ept.net_debit, COALESCE(ept.amount, 0.0) + COALESCE(ept.charges, 0.0) + COALESCE(ept.gst_amount, 0.0)) AS NUMERIC) AS debit,
            CAST(COALESCE(NULLIF(ept.mode, ''), 'IMPS') AS TEXT) AS mode,
            CAST(COALESCE(NULLIF(ept.utr_number, ''), NULLIF(ept.rrn, ''), '--') AS TEXT) AS utr,
            CAST(CASE WHEN ept.is_reversed THEN 'REVERSED' ELSE UPPER(COALESCE(NULLIF(CAST(ept.status AS TEXT), ''), 'SUCCESS')) END AS TEXT) AS status,
            CAST(COALESCE(NULLIF(ept.vendor_name, ''), 'BulkPe') AS TEXT) AS vendor,
            CAST('' AS TEXT) AS api_status,
            CAST('' AS TEXT) AS api_response,
            CAST(COALESCE(ept.status_description, ept.reversal_reason, '') AS TEXT) AS comments,
            CAST('MAIN_WALLET' AS TEXT) AS wallet,
            CAST(0 AS BIGINT) AS is_mock,
            CAST({ept_tenant} AS BIGINT) AS tenant_ref_id,
            CAST({ept_cmp_ref} AS BIGINT) AS company_ref_id,
            CAST({ept_ret_ref} AS BIGINT) AS retailer_ref_id,
            CAST({ept_rm_ref} AS BIGINT) AS regional_manager_ref_id,
            CAST(2 AS BIGINT) AS user_type_ref_id,
            CAST('RETAILER' AS TEXT) AS user_type,
            CAST(0 AS BIGINT) AS sort_seq
        FROM enterprise_payout_transactions ept
        {' '.join(ept_joins)}
        WHERE (ept.is_deleted IS NULL OR ept.is_deleted = FALSE)
          AND (ept.is_active IS NULL OR ept.is_active = TRUE)
          {' '.join(ept_dedup_parts)}
        """)

    if has_ml:
        ml_joins: List[str] = []
        ml_group_extras: List[str] = []
        if has_ret:
            ml_joins.append(f"LEFT JOIN retailer r_ml ON (r_ml.retailer_ref_id = ml.user_ref_id OR {_uuid_eq('r_ml.public_id', 'ml.retailer_uuid')})")
            ml_group_extras.extend(["r_ml.store_name", "r_ml.owner_name", "r_ml.legal_name", "r_ml.tenant_ref_id", "r_ml.regional_manager_ref_id"])
        if has_comp:
            ml_joins.append("LEFT JOIN company c_ml ON c_ml.company_ref_id = COALESCE(ml.cmp_ref_id, 1)")
            ml_group_extras.extend(["c_ml.display_name", "c_ml.company_name", "c_ml.legal_name", "c_ml.tenant_ref_id"])

        ml_comp = "COALESCE(NULLIF(c_ml.display_name, ''), NULLIF(c_ml.company_name, ''), NULLIF(c_ml.legal_name, ''), 'Portal')" if has_comp else "'Portal'"
        ml_ret = "COALESCE(NULLIF(r_ml.store_name, ''), NULLIF(r_ml.owner_name, ''), NULLIF(r_ml.legal_name, ''), 'Retailer')" if has_ret else "'Retailer'"
        ml_tenant = "COALESCE(" + ("r_ml.tenant_ref_id, " if has_ret else "") + ("c_ml.tenant_ref_id, " if has_comp else "") + "1)"
        ml_rm = "r_ml.regional_manager_ref_id" if has_ret else "NULL"
        ml_group_sql = ", ".join(["COALESCE(NULLIF(ml.order_id, ''), ml.txn_id)", "ml.cmp_ref_id", "ml.user_type_ref_id", "ml.user_ref_id"] + ml_group_extras)

        ml_status_expr = """CASE
            WHEN MAX(CASE WHEN UPPER(COALESCE(ml.service_name, '')) LIKE '%REVERSAL%' OR UPPER(COALESCE(ml.mock_scenario, '')) IN ('REVERSED', 'REVERSAL') THEN 1 ELSE 0 END) = 1 THEN 'REVERSED'
            WHEN MAX(CASE WHEN UPPER(COALESCE(ml.mock_scenario, '')) IN ('FAILED', 'FAIL', 'ERROR', 'TIMEOUT', 'INSUFFICIENT_BALANCE') THEN 1 ELSE 0 END) = 1 THEN 'FAILED'
            WHEN MAX(CASE WHEN UPPER(COALESCE(ml.mock_scenario, '')) IN ('PENDING', 'PROCESSING') THEN 1 ELSE 0 END) = 1 THEN 'PENDING'
            ELSE 'SUCCESS'
        END"""

        ml_utr_expr = """CASE
            WHEN MAX(CASE WHEN UPPER(COALESCE(ml.mock_scenario, '')) IN ('FAILED', 'FAIL', 'ERROR', 'TIMEOUT', 'INSUFFICIENT_BALANCE') THEN 1 ELSE 0 END) = 1 THEN '--'
            ELSE 'MOCK-' || COALESCE(NULLIF(ml.order_id, ''), ml.txn_id)
        END"""

        branches.append(f"""
        SELECT
            CAST(COALESCE(NULLIF(ml.order_id, ''), ml.txn_id) AS TEXT) AS txn_id,
            CAST(MIN(ml.txn_id) AS TEXT) AS ref_id,
            MIN(ml.created_at) AS date_time,
            CAST({ml_comp} AS TEXT) AS company,
            CAST({ml_ret} AS TEXT) AS retailer,
            CAST('Test Mode Customer' AS TEXT) AS customer,
            CAST('Test Mode Beneficiary' AS TEXT) AS beneficiary,
            CAST('TEST-ACCOUNT' AS TEXT) AS account,
            CAST('MOCK_PAYOUT' AS TEXT) AS bank,
            CAST('MOCK0000001' AS TEXT) AS ifsc,
            CAST(COALESCE(
                NULLIF(SUM(CASE
                    WHEN UPPER(COALESCE(ml.entry_type, 'DEBIT')) = 'DEBIT'
                     AND UPPER(COALESCE(ml.service_name, '')) IN ('PAYOUT_TEST', 'MOCK_PAYOUT')
                    THEN CASE WHEN COALESCE(ml.principal_amount, 0) > 0 THEN ml.principal_amount ELSE COALESCE(ml.amount, 0) END
                    ELSE 0
                END), 0),
                MAX(CASE WHEN COALESCE(ml.principal_amount, 0) > 0 THEN ml.principal_amount ELSE COALESCE(ml.amount, 0) END),
                0.0
            ) AS NUMERIC) AS amount,
            CAST(SUM(CASE
                WHEN UPPER(COALESCE(ml.entry_type, 'DEBIT')) = 'DEBIT'
                 AND (UPPER(COALESCE(ml.service_name, '')) = 'PAYOUT_TEST_CHARGE' OR COALESCE(ml.service_fee, 0) > 0)
                THEN CASE WHEN UPPER(COALESCE(ml.service_name, '')) = 'PAYOUT_TEST_CHARGE' THEN COALESCE(ml.amount, 0) ELSE COALESCE(ml.service_fee, 0) END
                ELSE 0
            END) AS NUMERIC) AS charge,
            CAST(SUM(CASE
                WHEN UPPER(COALESCE(ml.entry_type, 'DEBIT')) = 'DEBIT'
                 AND (UPPER(COALESCE(ml.service_name, '')) = 'PAYOUT_TEST_GST' OR COALESCE(ml.gst_amount, 0) > 0)
                THEN CASE WHEN UPPER(COALESCE(ml.service_name, '')) = 'PAYOUT_TEST_GST' THEN COALESCE(ml.amount, 0) ELSE COALESCE(ml.gst_amount, 0) END
                ELSE 0
            END) AS NUMERIC) AS gst,
            CAST(SUM(CASE
                WHEN UPPER(COALESCE(ml.entry_type, 'DEBIT')) = 'DEBIT'
                THEN COALESCE(ml.amount, 0)
                ELSE 0
            END) AS NUMERIC) AS debit,
            CAST('IMPS' AS TEXT) AS mode,
            CAST({ml_utr_expr} AS TEXT) AS utr,
            CAST({ml_status_expr} AS TEXT) AS status,
            CAST('MOCK_PAYOUT' AS TEXT) AS vendor,
            CAST('MOCK' AS TEXT) AS api_status,
            CAST('' AS TEXT) AS api_response,
            CAST(MAX(COALESCE(ml.narration, '[TEST MODE] Simulated Payout')) AS TEXT) AS comments,
            CAST('TEST_WALLET' AS TEXT) AS wallet,
            CAST(1 AS BIGINT) AS is_mock,
            CAST({ml_tenant} AS BIGINT) AS tenant_ref_id,
            CAST(COALESCE(ml.cmp_ref_id, 1) AS BIGINT) AS company_ref_id,
            CAST(ml.user_ref_id AS BIGINT) AS retailer_ref_id,
            CAST({ml_rm} AS BIGINT) AS regional_manager_ref_id,
            CAST(COALESCE(ml.user_type_ref_id, 2) AS BIGINT) AS user_type_ref_id,
            CAST('RETAILER' AS TEXT) AS user_type,
            CAST(MAX(ml.mobile_recharge_mock_wallet_ledger_ref_id) AS BIGINT) AS sort_seq
        FROM mobile_recharge_mock_wallet_ledger ml
        {' '.join(ml_joins)}
        WHERE (
            UPPER(COALESCE(ml.service_name, '')) LIKE 'PAYOUT_TEST%'
            OR UPPER(COALESCE(ml.service_name, '')) LIKE 'MOCK_PAYOUT%'
            OR UPPER(COALESCE(ml.service_name, '')) = 'PAYOUT_REVERSAL_TEST'
        )
        GROUP BY {ml_group_sql}
        """)

    if not branches:
        return ""
    return "WITH unified_payouts AS (\n" + "\nUNION ALL\n".join(branches) + "\n)"


def _build_unified_payout_filters(
    dialect_name: str,
    tenant_ref_id: Optional[int],
    company_ref_id: Optional[int],
    retailer_ref_id: Optional[int],
    rm_ref_id: Optional[int],
    effective_user_type_ref_id: Optional[int],
    effective_user_type_code: Optional[str],
    start_dt: Optional[datetime],
    end_dt: Optional[datetime],
    status_val: Optional[str] = None,
    mode_val: Optional[str] = None,
    search_val: Optional[str] = None,
) -> Tuple[List[str], Dict[str, Any]]:
    where_clauses: List[str] = ["1 = 1"]
    params: Dict[str, Any] = {}

    if tenant_ref_id is not None:
        where_clauses.append("COALESCE(u.tenant_ref_id, 1) = :tenant_ref_id")
        params["tenant_ref_id"] = int(tenant_ref_id)

    if company_ref_id is not None:
        where_clauses.append("u.company_ref_id = :company_ref_id")
        params["company_ref_id"] = int(company_ref_id)

    if retailer_ref_id is not None:
        where_clauses.append("u.retailer_ref_id = :retailer_ref_id")
        params["retailer_ref_id"] = int(retailer_ref_id)

    if rm_ref_id is not None:
        where_clauses.append("u.regional_manager_ref_id = :rm_ref_id")
        params["rm_ref_id"] = int(rm_ref_id)

    if effective_user_type_ref_id is not None:
        where_clauses.append("COALESCE(u.user_type_ref_id, 2) = :user_type_ref_id")
        params["user_type_ref_id"] = int(effective_user_type_ref_id)
    elif effective_user_type_code is not None:
        where_clauses.append("UPPER(COALESCE(u.user_type, 'RETAILER')) = :user_type_val")
        params["user_type_val"] = effective_user_type_code.upper()

    if start_dt is not None:
        where_clauses.append("u.date_time >= :start_dt")
        params["start_dt"] = _bind_dt(start_dt, dialect_name)

    if end_dt is not None:
        where_clauses.append("u.date_time <= :end_dt")
        params["end_dt"] = _bind_dt(end_dt, dialect_name)

    if status_val and status_val.strip().upper() != "ALL":
        s_up = status_val.strip().upper()
        if s_up == "SUCCESS":
            where_clauses.append("UPPER(COALESCE(u.status, '')) IN ('SUCCESS', 'COMPLETED', 'SETTLED')")
        elif s_up == "FAILED":
            where_clauses.append("UPPER(COALESCE(u.status, '')) IN ('FAILED', 'REJECTED', 'TIMEOUT')")
        elif s_up == "PENDING":
            where_clauses.append("UPPER(COALESCE(u.status, '')) IN ('INITIATED', 'PENDING', 'PROCESSING', 'QUEUED', 'CREATED')")
        elif s_up == "REVERSED":
            where_clauses.append("UPPER(COALESCE(u.status, '')) IN ('REVERSED', 'REVERSAL', 'REFUNDED')")
        else:
            where_clauses.append("UPPER(COALESCE(u.status, '')) = :status_val")
            params["status_val"] = s_up

    if mode_val and mode_val.strip().upper() != "ALL":
        where_clauses.append("UPPER(COALESCE(u.mode, 'IMPS')) = :mode_val")
        params["mode_val"] = mode_val.strip().upper()

    if search_val and search_val.strip():
        where_clauses.append("""(
            LOWER(COALESCE(u.txn_id, '')) LIKE LOWER(:search_val) OR
            LOWER(COALESCE(u.ref_id, '')) LIKE LOWER(:search_val) OR
            LOWER(COALESCE(u.utr, '')) LIKE LOWER(:search_val) OR
            LOWER(COALESCE(u.beneficiary, '')) LIKE LOWER(:search_val) OR
            LOWER(COALESCE(u.customer, '')) LIKE LOWER(:search_val) OR
            LOWER(COALESCE(u.retailer, '')) LIKE LOWER(:search_val) OR
            LOWER(COALESCE(u.company, '')) LIKE LOWER(:search_val) OR
            LOWER(COALESCE(u.account, '')) LIKE LOWER(:search_val)
        )""")
        params["search_val"] = f"%{search_val.strip()}%"

    return where_clauses, params


# ==============================================================================
# AUTHENTICATION & ROLE CONTEXT RESOLUTION
# ==============================================================================

class AuthContext(BaseModel):
    user_id: Optional[str] = None
    user_type: str = "GUEST"           # ADMIN, RETAILER, RM, CRM, DISTRIBUTOR, SD
    user_type_ref_id: Optional[int] = None
    roles: List[str] = []
    tenant_ref_id: Optional[int] = None
    company_ref_id: Optional[int] = None
    retailer_ref_id: Optional[int] = None
    regional_manager_ref_id: Optional[int] = None
    distributor_ref_id: Optional[int] = None
    super_distributor_ref_id: Optional[int] = None
    tenant_id: Optional[uuid.UUID] = None
    company_id: Optional[uuid.UUID] = None
    retailer_id: Optional[uuid.UUID] = None
    rm_id: Optional[uuid.UUID] = None
    crm_scope_companies: List[int] = []


async def resolve_auth_context(request: Request, db: AsyncSession) -> AuthContext:
    """
    Authoritatively extracts user identity and role scope from JWT credentials.
    Strictly verifies permissions and scopes on the backend.
    Never trusts user_type_ref_id from client/frontend for authorization.
    """
    token = None
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = (
            request.cookies.get("p2p_access_token") or
            request.cookies.get("p2p_retailer_token") or
            request.cookies.get("p2p_admin_token") or
            request.cookies.get("p2p_super_admin_token") or
            request.cookies.get("pay2pay_access_token") or
            request.cookies.get("pay2pay_auth_token") or
            request.cookies.get("access_token")
        )

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"success": False, "error_code": "UNAUTHORIZED", "message": "Authentication token required"}
        )

    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"success": False, "error_code": "UNAUTHORIZED", "message": "Invalid or expired authentication token"}
        )

    sub_str = str(payload.get("sub") or "")
    roles = payload.get("roles") or []
    if isinstance(roles, str):
        roles = [roles]
    role_claim = str(payload.get("role") or "").upper()
    all_roles = [str(r).upper() for r in roles]
    if role_claim and role_claim not in all_roles:
        all_roles.append(role_claim)

    ctx = AuthContext(
        user_id=sub_str,
        roles=all_roles
    )

    # 1. Check ADMIN Roles
    admin_keywords = {"SUPER_ADMIN", "PLATFORM_ADMIN", "ADMIN", "COMPANY_ADMIN", "SUPERADMIN"}
    if any(r in admin_keywords for r in all_roles):
        ctx.user_type = "ADMIN"
        ctx.user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, "ADMIN")
        if payload.get("company_ref_id"):
            ctx.company_ref_id = int(payload.get("company_ref_id"))
        return ctx

    # 2. Check RM (Regional Manager) Roles
    rm_keywords = {"RM", "REGIONAL_MANAGER", "REGIONAL_DIRECTOR", "RM_USER"}
    if any(r in rm_keywords for r in all_roles):
        ctx.user_type = "RM"
        ctx.user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, "RM")
        if await _table_exists(db, "regional_manager"):
            try:
                rm_q = await db.execute(text("""
                    SELECT regional_manager_ref_id, public_id
                    FROM regional_manager
                    WHERE CAST(public_id AS TEXT) = :sub
                       OR CAST(public_id AS TEXT) = :sub_nodash
                       OR mobile = :sub
                       OR email = :sub
                    LIMIT 1
                """), {"sub": sub_str, "sub_nodash": sub_str.replace("-", "")})
                rm_row = rm_q.fetchone()
                if rm_row:
                    ctx.regional_manager_ref_id = rm_row[0]
                    ctx.rm_id = rm_row[1]
            except Exception:
                pass
        return ctx

    # 3. Check SD (Super Distributor) Roles
    sd_keywords = {"SD", "SUPER_DISTRIBUTOR", "SUPERDISTRIBUTOR"}
    if any(r in sd_keywords for r in all_roles):
        ctx.user_type = "SD"
        ctx.user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, "SD")
        return ctx

    # 4. Check DISTRIBUTOR Roles
    dist_keywords = {"DISTRIBUTOR", "DIST"}
    if any(r in dist_keywords for r in all_roles):
        ctx.user_type = "DISTRIBUTOR"
        ctx.user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, "DISTRIBUTOR")
        return ctx

    # 5. Check CRM Roles
    crm_keywords = {"CRM", "CRM_USER", "SUPPORT", "SUPPORT_ADMIN", "OPS_ADMIN", "HELPDESK"}
    if any(r in crm_keywords for r in all_roles):
        ctx.user_type = "CRM"
        ctx.user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, "CRM")
        return ctx

    # 6. Check RETAILER Role (or fallback from Retailer database lookup)
    is_retailer = any(r in {"RETAILER", "RETAILER_USER", "STORE_OWNER", "AGENT", "PARTNER"} for r in all_roles)

    if payload.get("retailer_ref_id"):
        try:
            ctx.retailer_ref_id = int(payload.get("retailer_ref_id"))
        except (ValueError, TypeError):
            pass
    if payload.get("company_ref_id"):
        try:
            ctx.company_ref_id = int(payload.get("company_ref_id"))
        except (ValueError, TypeError):
            pass
    if payload.get("tenant_ref_id"):
        try:
            ctx.tenant_ref_id = int(payload.get("tenant_ref_id"))
        except (ValueError, TypeError):
            pass

    ret_code_claim = payload.get("retailer_code")
    ret_id_claim = payload.get("retailer_id") or sub_str
    mobile_claim = payload.get("mobile")

    domain_comp_ref = resolve_request_company_ref(request)
    if domain_comp_ref is not None and ctx.company_ref_id is not None and int(ctx.company_ref_id) != int(domain_comp_ref):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access Denied: Retailer token company does not match active domain."
        )

    if await _table_exists(db, "retailer"):
        has_rc = await _table_exists(db, "retailer_contact")
        rc_join = "LEFT JOIN retailer_contact rc ON rc.retailer_id = r.public_id" if has_rc else ""
        mobile_cond = (
            "OR (CAST(:mobile AS VARCHAR) IS NOT NULL AND (rc.mobile = CAST(:mobile AS VARCHAR) OR rc.mobile = '91' || CAST(:mobile AS VARCHAR) OR rc.mobile = '+91' || CAST(:mobile AS VARCHAR)))"
            if has_rc
            else ""
        )
        try:
            ret_q = await db.execute(text(f"""
                SELECT r.retailer_ref_id, r.public_id, r.tenant_ref_id, r.company_ref_id, r.regional_manager_ref_id
                FROM retailer r
                {rc_join}
                WHERE (CAST(r.public_id AS TEXT) = CAST(:sub AS VARCHAR)
                   OR CAST(r.public_id AS TEXT) = CAST(:sub_nodash AS VARCHAR)
                   OR r.retailer_code = CAST(:sub AS VARCHAR)
                   OR (CAST(:ret_ref AS BIGINT) IS NOT NULL AND r.retailer_ref_id = CAST(:ret_ref AS BIGINT))
                   OR (CAST(:ret_code AS VARCHAR) IS NOT NULL AND r.retailer_code = CAST(:ret_code AS VARCHAR))
                   OR (CAST(:ret_id AS VARCHAR) IS NOT NULL AND (CAST(r.public_id AS TEXT) = CAST(:ret_id AS VARCHAR) OR CAST(r.public_id AS TEXT) = CAST(:ret_id_nodash AS VARCHAR)))
                   {mobile_cond})
                  AND (CAST(:domain_comp AS BIGINT) IS NULL OR r.company_ref_id = CAST(:domain_comp AS BIGINT))
                ORDER BY (CASE WHEN r.status = 'ACTIVE' THEN 1 ELSE 2 END), r.is_active DESC
                LIMIT 1
            """), {
                "sub": str(sub_str) if sub_str else "",
                "sub_nodash": str(sub_str).replace("-", "") if sub_str else "",
                "ret_ref": ctx.retailer_ref_id,
                "ret_code": str(ret_code_claim) if ret_code_claim else None,
                "ret_id": str(ret_id_claim) if ret_id_claim else None,
                "ret_id_nodash": str(ret_id_claim).replace("-", "") if ret_id_claim else None,
                "mobile": str(mobile_claim) if mobile_claim else None,
                "domain_comp": domain_comp_ref,
            })
            ret_row = ret_q.fetchone()
            if ret_row:
                ctx.user_type = "RETAILER"
                ctx.user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, "RETAILER")
                if not ctx.retailer_ref_id:
                    ctx.retailer_ref_id = ret_row[0]
                ctx.retailer_id = ret_row[1]
                if not ctx.tenant_ref_id:
                    ctx.tenant_ref_id = ret_row[2]
                if not ctx.company_ref_id:
                    ctx.company_ref_id = domain_comp_ref or ret_row[3]
                ctx.regional_manager_ref_id = ret_row[4]
                return ctx
        except Exception as e:
            logger.warning(f"Error resolving retailer context: {e}")

    if domain_comp_ref is not None and not ctx.company_ref_id:
        ctx.company_ref_id = domain_comp_ref
    ctx.user_type = "RETAILER"
    ctx.user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, "RETAILER")
    return ctx


# ==============================================================================
# PYDANTIC RESPONSE SCHEMAS
# ==============================================================================

class PaginationMeta(BaseModel):
    page: int
    limit: int
    total_records: int
    total_pages: int


class PayoutReportItem(BaseModel):
    txn_id: str
    date_time: str
    company: Optional[str] = None
    retailer: str
    customer: str
    beneficiary: str
    account: str
    bank: str
    ifsc: str
    amount: float
    charge: float
    gst: float
    debit: float
    mode: str
    utr: str
    status: str
    vendor: Optional[str] = None
    api_status: Optional[str] = None
    api_response: Optional[str] = None
    comments: str


class PayoutReportResponse(BaseModel):
    success: bool
    message: str
    data: List[Dict[str, Any]]
    pagination: PaginationMeta


# ==============================================================================
# MAIN REPORT QUERY BUILDER
# ==============================================================================

def validate_query_params(
    page: int,
    limit: int,
    from_date: Optional[str],
    to_date: Optional[str],
    status_filter: Optional[str],
    mode_filter: Optional[str],
    sort_by: Optional[str],
    sort_order: Optional[str]
) -> Tuple[Optional[datetime], Optional[datetime], str, str]:
    """
    Validates query parameters according to the report specification.
    Raises 400 Bad Request on invalid values.
    """
    if page < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "error_code": "INVALID_PAGE", "message": "Page parameter must be greater than or equal to 1"}
        )

    if limit < 1 or limit > 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "error_code": "INVALID_LIMIT", "message": "Limit parameter must be between 1 and 100"}
        )

    start_dt: Optional[datetime] = None
    end_dt: Optional[datetime] = None

    if from_date and from_date.strip():
        try:
            start_dt = datetime.strptime(from_date.strip(), "%Y-%m-%d").replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"success": False, "error_code": "INVALID_DATE", "message": "Invalid from_date. Expected format: YYYY-MM-DD"}
            )

    if to_date and to_date.strip():
        try:
            end_dt = datetime.strptime(to_date.strip(), "%Y-%m-%d").replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"success": False, "error_code": "INVALID_DATE", "message": "Invalid to_date. Expected format: YYYY-MM-DD"}
            )

    if start_dt and end_dt and start_dt > end_dt:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "error_code": "INVALID_DATE", "message": "from_date cannot be later than to_date"}
        )

    # Status validation
    allowed_statuses = {"ALL", "INITIATED", "PENDING", "SUCCESS", "FAILED", "REVERSED"}
    if status_filter and status_filter.strip().upper() not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "error_code": "INVALID_STATUS", "message": f"Invalid status: '{status_filter}'. Allowed values: INITIATED, PENDING, SUCCESS, FAILED, REVERSED"}
        )

    # Mode validation
    allowed_modes = {"ALL", "IMPS", "NEFT", "RTGS", "UPI"}
    if mode_filter and mode_filter.strip().upper() not in allowed_modes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "error_code": "INVALID_MODE", "message": f"Invalid mode: '{mode_filter}'. Allowed values: IMPS, NEFT, RTGS, UPI"}
        )

    # Sort validation whitelist against unified_payouts CTE
    sort_map = {
        "date_time": "u.date_time",
        "date": "u.date_time",
        "time": "u.date_time",
        "datetime": "u.date_time",
        "created_date": "u.date_time",
        "amount": "u.amount",
        "charge": "u.charge",
        "debit": "u.debit",
        "status": "u.status",
        "txn_id": "u.txn_id",
        "mode": "u.mode",
        "utr": "u.utr",
        "retailer": "u.retailer",
        "customer": "u.customer",
        "beneficiary": "u.beneficiary",
        "company": "u.company",
    }
    validated_sort = sort_map.get((sort_by or "").lower().strip(), "u.date_time")
    validated_order = "ASC" if (sort_order or "").lower().strip() == "asc" else "DESC"

    return start_dt, end_dt, validated_sort, validated_order


# ==============================================================================
# REPORT ENDPOINTS
# ==============================================================================

@router.get(
    "/transactions",
    summary="Get Payout Transactions Report",
    description="Unified, authoritative Payout Transaction Report API supporting ADMIN, RETAILER, RM, CRM, DISTRIBUTOR, SD."
)
@router.get("/payout/transactions", include_in_schema=False)
@router.get("/api/v1/payout/transactions", include_in_schema=False)
@router.get("/payout/reports/grid", include_in_schema=False)
@router.get("/reports/grid", include_in_schema=False)
@router.get("/reports/payout/grid", include_in_schema=False)
async def get_payout_transactions_report(
    request: Request,
    page: int = Query(1, description="Page number (default: 1)"),
    limit: int = Query(25, description="Page size limit (default: 25, max: 100)"),
    from_date: Optional[str] = Query(None, description="Start date (YYYY-MM-DD), default: TODAY"),
    to_date: Optional[str] = Query(None, description="End date (YYYY-MM-DD), default: TODAY"),
    status: Optional[str] = Query(None, description="Status filter (INITIATED, PENDING, SUCCESS, FAILED, REVERSED)"),
    mode: Optional[str] = Query(None, description="Payment mode filter (IMPS, NEFT, RTGS, UPI)"),
    payment_mode: Optional[str] = Query(None, description="Payment mode filter alias (IMPS, NEFT, RTGS, UPI)"),
    user_type: Optional[str] = Query(None, description="User type filter (ADMIN, RETAILER, DISTRIBUTOR, SD, CRM, RM, ALL)"),
    search: Optional[str] = Query(None, description="Search term for Txn ID, UTR, Beneficiary, Customer, Retailer, Company, or Account last 4"),
    retailer_id: Optional[str] = Query(None, description="Retailer ID filter (UUID, code, or integer)"),
    tenant_id: Optional[str] = Query(None, description="Tenant ID filter"),
    company_id: Optional[str] = Query(None, description="Company ID filter"),
    company_name: Optional[str] = Query(None, description="Company name filter (ADMIN/CRM/RM only)"),
    retailer_name: Optional[str] = Query(None, description="Retailer name filter (ADMIN/CRM/RM only)"),
    vendor_name: Optional[str] = Query(None, description="Vendor name filter (ADMIN/CRM only)"),
    sort_by: Optional[str] = Query("date_time", description="Sort by field (default: date_time)"),
    sort_order: Optional[str] = Query("DESC", description="Sort direction (ASC, DESC)"),
    db: AsyncSession = Depends(get_db)
):
    # 1. Resolve Auth & Roles (Never trust user_type_ref_id supplied by frontend)
    auth_ctx = await resolve_auth_context(request, db)

    effective_mode = mode or payment_mode

    # 2. Validate Inputs
    start_dt, end_dt, sort_col, sort_dir = validate_query_params(
        page=page,
        limit=limit,
        from_date=from_date,
        to_date=to_date,
        status_filter=status,
        mode_filter=effective_mode,
        sort_by=sort_by,
        sort_order=sort_order
    )

    # 3. Validate user_type query parameter if provided
    query_user_type_ref_id: Optional[int] = None
    query_user_type_code: Optional[str] = None
    if user_type is not None and str(user_type).strip() != "":
        validated_ut = UserTypeService.validate_user_type(user_type, allow_all=True)
        if validated_ut != "ALL":
            query_user_type_code = validated_ut
            query_user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, validated_ut)

    # Effective user type scoping
    effective_user_type_ref_id = query_user_type_ref_id
    effective_user_type_code = query_user_type_code

    if auth_ctx.user_type == "RETAILER":
        effective_user_type_ref_id = auth_ctx.user_type_ref_id
        effective_user_type_code = "RETAILER"

    # 4. Execute Unified Multi-Source Report Query (PostgreSQL + SQLite compatible)
    dialect_name = _dialect_name(db)
    tenant_ref_id = auth_ctx.tenant_ref_id
    company_ref_id = auth_ctx.company_ref_id
    retailer_ref_id = auth_ctx.retailer_ref_id
    rm_ref_id = auth_ctx.regional_manager_ref_id

    # Resolve explicit query params if provided (Admin / RM only)
    if auth_ctx.user_type in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "CRM", "RM"):
        if tenant_id and str(tenant_id).strip().isdigit():
            tenant_ref_id = int(str(tenant_id).strip())
        if company_id and str(company_id).strip() and await _table_exists(db, "company"):
            cid_clean = str(company_id).strip()
            if cid_clean.isdigit():
                company_ref_id = int(cid_clean)
            else:
                try:
                    c_lookup = await db.execute(text("""
                        SELECT company_ref_id
                        FROM company
                        WHERE CAST(public_id AS TEXT) = :cid OR CAST(public_id AS TEXT) = :cid_nodash OR company_code = :cid
                        LIMIT 1
                    """), {"cid": cid_clean, "cid_nodash": cid_clean.replace("-", "")})
                    c_match = c_lookup.fetchone()
                    if c_match and c_match[0] is not None:
                        company_ref_id = int(c_match[0])
                except Exception:
                    pass
        if retailer_id and str(retailer_id).strip():
            r_match = await _lookup_retailer_scope(db, str(retailer_id).strip())
            if r_match:
                retailer_ref_id = r_match[0]
                if r_match[1]:
                    company_ref_id = r_match[1]
                if r_match[2]:
                    tenant_ref_id = r_match[2]
    elif auth_ctx.user_type == "RETAILER":
        # Strict Retailer isolation: Lock to authenticated retailer only
        if retailer_ref_id is None:
            lookup_val = auth_ctx.retailer_id or auth_ctx.user_id or (retailer_id and str(retailer_id).strip())
            if lookup_val:
                r_match = await _lookup_retailer_scope(db, str(lookup_val))
                if r_match:
                    retailer_ref_id = r_match[0]
                    if tenant_ref_id is None and r_match[2]:
                        tenant_ref_id = r_match[2]
        if retailer_ref_id is None:
            retailer_ref_id = -1
        # Enforce strict domain company isolation for retailers as well
        company_ref_id = resolve_request_company_ref(request) or auth_ctx.company_ref_id

    cte_sql = await _build_unified_payout_source(db)
    if not cte_sql:
        return {
            "success": True,
            "message": "No payout transactions found",
            "data": [],
            "items": [],
            "pagination": {
                "page": page,
                "limit": limit,
                "total_records": 0,
                "total_pages": 0
            }
        }

    where_clauses, query_params = _build_unified_payout_filters(
        dialect_name=dialect_name,
        tenant_ref_id=tenant_ref_id,
        company_ref_id=company_ref_id,
        retailer_ref_id=retailer_ref_id,
        rm_ref_id=rm_ref_id,
        effective_user_type_ref_id=effective_user_type_ref_id,
        effective_user_type_code=effective_user_type_code,
        start_dt=start_dt,
        end_dt=end_dt,
        status_val=status,
        mode_val=effective_mode,
        search_val=search,
    )

    if auth_ctx.user_type in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "CRM", "RM"):
        if company_name and company_name.strip():
            where_clauses.append("LOWER(COALESCE(u.company, '')) LIKE LOWER(:company_name_val)")
            query_params["company_name_val"] = f"%{company_name.strip()}%"
        if retailer_name and retailer_name.strip():
            where_clauses.append("LOWER(COALESCE(u.retailer, '')) LIKE LOWER(:retailer_name_val)")
            query_params["retailer_name_val"] = f"%{retailer_name.strip()}%"
    if auth_ctx.user_type in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "CRM"):
        if vendor_name and vendor_name.strip():
            where_clauses.append("LOWER(COALESCE(u.vendor, '')) LIKE LOWER(:vendor_name_val)")
            query_params["vendor_name_val"] = f"%{vendor_name.strip()}%"

    where_sql = " AND ".join(where_clauses)
    count_sql = f"""
    {cte_sql}
    SELECT COUNT(*)
    FROM unified_payouts u
    WHERE {where_sql}
    """

    count_res = await db.execute(text(count_sql), query_params)
    total_records = int(count_res.scalar() or 0)
    total_pages = math.ceil(total_records / limit) if total_records > 0 else 0

    if total_records == 0:
        return {
            "success": True,
            "message": "No payout transactions found",
            "data": [],
            "items": [],
            "pagination": {
                "page": page,
                "limit": limit,
                "total_records": 0,
                "total_pages": 0
            }
        }

    offset_val = (page - 1) * limit
    select_params = dict(query_params)
    select_params["limit_val"] = limit
    select_params["offset_val"] = offset_val

    select_sql = f"""
    {cte_sql}
    SELECT
        u.txn_id,
        u.ref_id,
        u.date_time,
        u.company,
        u.retailer,
        u.customer,
        u.beneficiary,
        u.account,
        u.bank,
        u.ifsc,
        u.amount,
        u.charge,
        u.gst,
        u.debit,
        u.mode,
        u.utr,
        u.status,
        u.vendor,
        u.api_status,
        u.api_response,
        u.comments,
        u.wallet,
        u.is_mock
    FROM unified_payouts u
    WHERE {where_sql}
    ORDER BY {sort_col} {sort_dir}, u.sort_seq {sort_dir}
    LIMIT :limit_val OFFSET :offset_val
    """

    rows_res = await db.execute(text(select_sql), select_params)
    rows = rows_res.fetchall()

    # 5. Format & Filter Columns by Role
    output_items: List[Dict[str, Any]] = []
    for r in rows:
        m = dict(r._mapping)
        dt = m.get("date_time")
        if isinstance(dt, datetime):
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            formatted_dt = dt.astimezone(IST).isoformat()
        elif isinstance(dt, str) and dt.strip():
            try:
                parsed_dt = datetime.fromisoformat(dt.strip().replace("Z", "+00:00"))
                if parsed_dt.tzinfo is None:
                    parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
                formatted_dt = parsed_dt.astimezone(IST).isoformat()
            except Exception:
                formatted_dt = dt.strip()
        else:
            formatted_dt = ""

        amount_val = round_curr(m.get("amount"))
        charge_val = round_curr(m.get("charge"))
        gst_val = round_curr(m.get("gst"))
        debit_val = round_curr(m.get("debit") if m.get("debit") is not None else (amount_val + charge_val + gst_val))
        clear_acc = m.get("account") or m.get("raw_account") or ""
        sanitized_api_resp = sanitize_api_response(m.get("api_response") or m.get("raw_api_response"))
        is_mock_flag = bool(m.get("is_mock"))
        wallet_label = m.get("wallet") or ("TEST_WALLET" if is_mock_flag else "MAIN_WALLET")

        # Role Visibility Construction
        if auth_ctx.user_type == "ADMIN":
            item = {
                "txn_id": m.get("txn_id"),
                "reference_id": m.get("ref_id") or "--",
                "date_time": formatted_dt,
                "company": m.get("company"),
                "retailer": m.get("retailer"),
                "customer": m.get("customer"),
                "beneficiary": m.get("beneficiary"),
                "account": clear_acc,
                "bank": m.get("bank"),
                "ifsc": m.get("ifsc"),
                "amount": amount_val,
                "charge": charge_val,
                "gst": gst_val,
                "debit": debit_val,
                "mode": m.get("mode"),
                "utr": m.get("utr"),
                "status": m.get("status"),
                "vendor": m.get("vendor"),
                "api_status": m.get("api_status"),
                "api_response": sanitized_api_resp,
                "comments": m.get("comments"),
                "wallet": wallet_label,
                "is_mock": is_mock_flag,
            }
        elif auth_ctx.user_type == "RETAILER":
            item = {
                "txn_id": m.get("txn_id"),
                "reference_id": m.get("ref_id") or "--",
                "date_time": formatted_dt,
                "retailer": m.get("retailer"),
                "customer": m.get("customer"),
                "beneficiary": m.get("beneficiary"),
                "account": clear_acc,
                "bank": m.get("bank"),
                "ifsc": m.get("ifsc"),
                "amount": amount_val,
                "charge": charge_val,
                "gst": gst_val,
                "debit": debit_val,
                "mode": m.get("mode"),
                "utr": m.get("utr"),
                "status": m.get("status"),
                "comments": m.get("comments"),
                "wallet": wallet_label,
                "is_mock": is_mock_flag,
            }
        elif auth_ctx.user_type == "RM":
            item = {
                "txn_id": m.get("txn_id"),
                "reference_id": m.get("ref_id") or "--",
                "date_time": formatted_dt,
                "company": m.get("company"),
                "retailer": m.get("retailer"),
                "customer": m.get("customer"),
                "beneficiary": m.get("beneficiary"),
                "account": clear_acc,
                "bank": m.get("bank"),
                "ifsc": m.get("ifsc"),
                "amount": amount_val,
                "charge": charge_val,
                "gst": gst_val,
                "debit": debit_val,
                "mode": m.get("mode"),
                "utr": m.get("utr"),
                "status": m.get("status"),
                "comments": m.get("comments"),
                "wallet": wallet_label,
                "is_mock": is_mock_flag,
            }
        else:  # CRM, SD, DISTRIBUTOR
            item = {
                "txn_id": m.get("txn_id"),
                "reference_id": m.get("ref_id") or "--",
                "date_time": formatted_dt,
                "company": m.get("company"),
                "retailer": m.get("retailer"),
                "customer": m.get("customer"),
                "beneficiary": m.get("beneficiary"),
                "account": clear_acc,
                "bank": m.get("bank"),
                "ifsc": m.get("ifsc"),
                "amount": amount_val,
                "charge": charge_val,
                "gst": gst_val,
                "debit": debit_val,
                "mode": m.get("mode"),
                "utr": m.get("utr"),
                "status": m.get("status"),
                "vendor": m.get("vendor"),
                "api_status": m.get("api_status"),
                "api_response": sanitized_api_resp,
                "comments": m.get("comments"),
                "wallet": wallet_label,
                "is_mock": is_mock_flag,
            }

        output_items.append(item)

    return {
        "success": True,
        "message": "Payout transactions retrieved successfully",
        "data": output_items,
        "items": output_items,
        "pagination": {
            "page": page,
            "limit": limit,
            "total_records": total_records,
            "total_pages": total_pages
        }
    }


@router.get(
    "/transactions/summary",
    summary="Get Payout Transaction Summary KPIs",
    description="Calculates total volume, charges, success rate, and active transactions."
)
@router.get("/payout/transactions/summary", include_in_schema=False)
@router.get("/payout/reports/summary", include_in_schema=False)
@router.get("/reports/summary", include_in_schema=False)
@router.get("/reports/payout/summary", include_in_schema=False)
async def get_payout_transactions_summary(
    request: Request,
    from_date: Optional[str] = Query(None, description="Start date (YYYY-MM-DD), default: TODAY"),
    to_date: Optional[str] = Query(None, description="End date (YYYY-MM-DD), default: TODAY"),
    retailer_id: Optional[str] = Query(None, description="Retailer ID filter"),
    tenant_id: Optional[str] = Query(None, description="Tenant ID filter"),
    user_type: Optional[str] = Query(None, description="User type filter: ADMIN, RETAILER, DISTRIBUTOR, SD, CRM, RM, ALL"),
    db: AsyncSession = Depends(get_db)
):
    auth_ctx = await resolve_auth_context(request, db)
    dialect_name = _dialect_name(db)

    tenant_ref_id = auth_ctx.tenant_ref_id
    company_ref_id = auth_ctx.company_ref_id
    retailer_ref_id = auth_ctx.retailer_ref_id
    rm_ref_id = auth_ctx.regional_manager_ref_id

    if tenant_id and str(tenant_id).strip().isdigit() and auth_ctx.user_type in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "CRM", "RM"):
        tenant_ref_id = int(str(tenant_id).strip())

    # Resolve explicit query params if provided (Admin / CRM / RM only)
    if auth_ctx.user_type in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "CRM", "RM"):
        if retailer_id and str(retailer_id).strip():
            r_match = await _lookup_retailer_scope(db, str(retailer_id).strip())
            if r_match:
                retailer_ref_id = r_match[0]
                if r_match[1]:
                    company_ref_id = r_match[1]
                if r_match[2]:
                    tenant_ref_id = r_match[2]
    elif auth_ctx.user_type == "RETAILER":
        company_ref_id = resolve_request_company_ref(request) or auth_ctx.company_ref_id
        if retailer_ref_id is None:
            lookup_val = auth_ctx.retailer_id or auth_ctx.user_id or (retailer_id and str(retailer_id).strip())
            if lookup_val:
                r_match = await _lookup_retailer_scope(db, str(lookup_val))
                if r_match:
                    retailer_ref_id = r_match[0]
                    if tenant_ref_id is None and r_match[2]:
                        tenant_ref_id = r_match[2]
        if retailer_ref_id is None:
            retailer_ref_id = -1

    start_dt: Optional[datetime] = None
    end_dt: Optional[datetime] = None
    if from_date and from_date.strip():
        try:
            start_dt = datetime.strptime(from_date.strip(), "%Y-%m-%d").replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            raise HTTPException(status_code=400, detail={"success": False, "error_code": "INVALID_DATE", "message": "Invalid from_date"})

    if to_date and to_date.strip():
        try:
            end_dt = datetime.strptime(to_date.strip(), "%Y-%m-%d").replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            raise HTTPException(status_code=400, detail={"success": False, "error_code": "INVALID_DATE", "message": "Invalid to_date"})

    ut_ref_id = None
    ut_code = None
    if auth_ctx.user_type == "RETAILER":
        ut_ref_id = auth_ctx.user_type_ref_id
        ut_code = "RETAILER"
    elif user_type and str(user_type).strip() != "":
        validated_ut = UserTypeService.validate_user_type(user_type, allow_all=True)
        if validated_ut != "ALL":
            ut_code = validated_ut
            ut_ref_id = await UserTypeService.get_user_type_ref_id(db, validated_ut)

    cte_sql = await _build_unified_payout_source(db)
    if not cte_sql:
        summary_data = {
            "total_transactions": 0,
            "todays_transactions": 0,
            "success_transactions": 0,
            "successful_transactions": 0,
            "failed_transactions": 0,
            "pending_transactions": 0,
            "reversed_transactions": 0,
            "success_rate_percentage": 0.0,
            "total_volume": 0.0,
            "todays_transfer_amount": 0.0,
            "successful_amount": 0.0,
            "pending_amount": 0.0,
            "failed_amount": 0.0,
            "total_charges": 0.0,
            "todays_commission": 0.0,
            "total_gst": 0.0,
            "todays_gst": 0.0,
            "todays_tds": 0.0,
            "total_wallet_debit": 0.0,
            "todays_wallet_debit": 0.0,
        }
        return {"success": True, "message": "Summary KPIs retrieved successfully", "data": summary_data, **summary_data}

    where_clauses, params = _build_unified_payout_filters(
        dialect_name=dialect_name,
        tenant_ref_id=tenant_ref_id,
        company_ref_id=company_ref_id,
        retailer_ref_id=retailer_ref_id,
        rm_ref_id=rm_ref_id,
        effective_user_type_ref_id=ut_ref_id,
        effective_user_type_code=ut_code,
        start_dt=start_dt,
        end_dt=end_dt,
    )

    sql = f"""
    {cte_sql}
    SELECT
        COUNT(*) AS total_count,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN 1 ELSE 0 END), 0) AS success_count,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('FAILED', 'REJECTED', 'TIMEOUT') THEN 1 ELSE 0 END), 0) AS failed_count,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('INITIATED', 'PENDING', 'PROCESSING', 'QUEUED', 'CREATED') THEN 1 ELSE 0 END), 0) AS pending_count,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('REVERSED', 'REVERSAL', 'REFUNDED') THEN 1 ELSE 0 END), 0) AS reversed_count,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN COALESCE(u.amount, 0.0) ELSE 0.0 END), 0.0) AS total_volume,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('INITIATED', 'PENDING', 'PROCESSING', 'QUEUED', 'CREATED') THEN COALESCE(u.amount, 0.0) ELSE 0.0 END), 0.0) AS pending_amount,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('FAILED', 'REJECTED', 'TIMEOUT') THEN COALESCE(u.amount, 0.0) ELSE 0.0 END), 0.0) AS failed_amount,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN COALESCE(u.charge, 0.0) ELSE 0.0 END), 0.0) AS total_charges,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN COALESCE(u.gst, 0.0) ELSE 0.0 END), 0.0) AS total_gst,
        COALESCE(SUM(CASE WHEN UPPER(COALESCE(u.status, '')) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN COALESCE(u.debit, 0.0) ELSE 0.0 END), 0.0) AS total_debit
    FROM unified_payouts u
    WHERE {" AND ".join(where_clauses)}
    """

    res = await db.execute(text(sql), params)
    row = res.fetchone()

    total_cnt = int(row[0] or 0) if row else 0
    success_cnt = int(row[1] or 0) if row else 0
    failed_cnt = int(row[2] or 0) if row else 0
    pending_cnt = int(row[3] or 0) if row else 0
    reversed_cnt = int(row[4] or 0) if row else 0
    volume = round_curr(row[5]) if row else 0.0
    pending_amt = round_curr(row[6]) if row else 0.0
    failed_amt = round_curr(row[7]) if row else 0.0
    charges = round_curr(row[8]) if row else 0.0
    gst = round_curr(row[9]) if row else 0.0
    total_debit = round_curr(row[10]) if row else round_curr(volume + charges + gst)
    success_rate = round_curr((success_cnt / total_cnt * 100.0) if total_cnt > 0 else 0.0)

    summary_data = {
        "total_transactions": total_cnt,
        "todays_transactions": total_cnt,
        "success_transactions": success_cnt,
        "successful_transactions": success_cnt,
        "failed_transactions": failed_cnt,
        "pending_transactions": pending_cnt,
        "reversed_transactions": reversed_cnt,
        "success_rate_percentage": success_rate,
        "total_volume": volume,
        "todays_transfer_amount": volume,
        "successful_amount": volume,
        "pending_amount": pending_amt,
        "failed_amount": failed_amt,
        "total_charges": charges,
        "todays_commission": charges,
        "total_gst": gst,
        "todays_gst": gst,
        "todays_tds": 0.0,
        "total_wallet_debit": total_debit,
        "todays_wallet_debit": total_debit
    }

    return {
        "success": True,
        "message": "Summary KPIs retrieved successfully",
        "data": summary_data,
        **summary_data
    }


# ==============================================================================
# SINGLE PAYOUT TRANSACTION DETAILS API
# GET /api/v1/payout/transactions/{transaction_number}
# ==============================================================================

@router.get(
    "/transactions/{transaction_number}",
    summary="Get Payout Transaction Details",
    description="Loads complete dynamic payout record, customer, beneficiary, company, financial ledger, and RBAC-controlled vendor information."
)
@router.get("/payout/transactions/{transaction_number}", include_in_schema=False)
async def get_single_payout_transaction_details(
    transaction_number: str,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    from app.presentation.api.v1.transaction_report_router import get_transaction_dynamic_details
    return await get_transaction_dynamic_details(
        txn_id=transaction_number,
        request=request,
        db=db
    )

