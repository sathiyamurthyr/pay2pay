"""
Pay2Pay Centralized Admin Transaction Report REST API Router.
Authoritative, Single Source of Truth Reporting Engine for Enterprise Administrators.

Provides comprehensive visibility across all platform transactions, wallet movements,
companies, user types, services, vendors, topups, settlements, and reversals.

Endpoints:
- GET /api/v1/admin/reports/transactions (Main paginated grid)
- GET /api/v1/admin/reports/transactions/summary (Dynamic aggregated KPI cards)
- GET /api/v1/admin/reports/transactions/filters (Dynamic filter options from DB)
- GET /api/v1/admin/reports/transactions/users (Dynamic user search typeahead)
- GET /api/v1/admin/reports/transactions/{txn_id} (Comprehensive Drawer view & Audit Trail)
- GET /api/v1/admin/reports/transactions/export (Filtered CSV/Excel export)
"""

import io
import csv
import uuid
import logging
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any, Tuple
from fastapi import APIRouter, Depends, Query, HTTPException, status as http_status, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.domain_resolver import get_domain_context, DomainCompanyContext
from app.application.dependencies import CompanyContext, get_company_context
from app.application.ledger_standardization import resolve_original_txn_id
from app.presentation.api.v1.transaction_report_router import _table_exists

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/reports/transactions", tags=["Admin Transaction Report"])

IST = timezone(timedelta(hours=5, minutes=30))


def to_dec_2(val: Any) -> Decimal:
    if val is None:
        return Decimal("0.00")
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal("0.00")


def format_currency_val(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


# ==============================================================================
# UNIFIED SQL BUILDER FOR ADMIN REPORT
# ==============================================================================

def build_admin_transactions_query(
    company_id: Optional[str] = None,
    company_ref_id: Optional[int] = None,
    user_type: Optional[str] = None,
    user_type_ref_id: Optional[int] = None,
    user_id: Optional[str] = None,
    vendor_name: Optional[str] = None,
    service_name: Optional[str] = None,
    transaction_source: Optional[str] = None,
    transaction_type: Optional[str] = None,
    wallet_type: Optional[str] = None,
    status_filter: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    min_amount: Optional[float] = None,
    max_amount: Optional[float] = None,
    search: Optional[str] = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    limit: Optional[int] = None,
    offset: Optional[int] = None,
    include_mock_ledger: bool = True,
    include_retailer_verifications: bool = True,
    include_user_type_table: bool = True,
) -> Tuple[str, str, Dict[str, Any]]:
    params: Dict[str, Any] = {}

    start_dt = None
    end_dt_exclusive = None
    if from_date and str(from_date).strip():
        try:
            dt_local = datetime.strptime(from_date.strip(), "%Y-%m-%d").replace(hour=0, minute=0, second=0, tzinfo=IST)
            start_dt = dt_local.astimezone(timezone.utc)
        except ValueError:
            pass
    if to_date and str(to_date).strip():
        try:
            dt_local = datetime.strptime(to_date.strip(), "%Y-%m-%d").replace(hour=0, minute=0, second=0, tzinfo=IST) + timedelta(days=1)
            end_dt_exclusive = dt_local.astimezone(timezone.utc)
        except ValueError:
            pass

    conditions = ["1=1"]

    if company_ref_id is not None and not (company_id and str(company_id).upper() != "ALL"):
        conditions.append("u.company_ref_id = :company_ref_id")
        params["company_ref_id"] = int(company_ref_id)
    elif company_id and str(company_id).upper() != "ALL":
        if company_ref_id is not None:
            conditions.append("(CAST(u.company_id AS TEXT) = :company_id OR UPPER(u.company_code) = UPPER(:company_id) OR u.company_ref_id = :company_ref_id)")
            params["company_ref_id"] = int(company_ref_id)
        else:
            conditions.append("(CAST(u.company_id AS TEXT) = :company_id OR UPPER(u.company_code) = UPPER(:company_id))")
        params["company_id"] = str(company_id)

    if user_type_ref_id is not None:
        conditions.append("u.user_type_ref_id = :user_type_ref_id")
        params["user_type_ref_id"] = int(user_type_ref_id)
    elif user_type and str(user_type).upper() != "ALL":
        clean_ut = str(user_type).strip()
        if clean_ut.isdigit():
            conditions.append("u.user_type_ref_id = :user_type_ref_id")
            params["user_type_ref_id"] = int(clean_ut)
        else:
            conditions.append("(UPPER(u.user_type) = :user_type OR UPPER(u.user_type_name) = :user_type)")
            params["user_type"] = clean_ut.upper()

    if user_id and str(user_id).upper() != "ALL":
        conditions.append("""(
            CAST(u.retailer_id AS TEXT) = :user_id OR 
            CAST(u.user_id AS TEXT) = :user_id OR 
            u.user_code = :user_id OR 
            u.user_mobile = :user_id OR
            CAST(u.dist_id AS TEXT) = :user_id OR
            CAST(u.sd_id AS TEXT) = :user_id
        )""")
        params["user_id"] = str(user_id)

    if vendor_name and str(vendor_name).upper() != "ALL":
        conditions.append("UPPER(u.vendor_name) = :vendor_name")
        params["vendor_name"] = str(vendor_name).upper()

    if service_name and str(service_name).upper() != "ALL":
        conditions.append("UPPER(u.service_name) = :service_name")
        params["service_name"] = str(service_name).upper()

    if transaction_source and str(transaction_source).upper() != "ALL":
        conditions.append("UPPER(u.transaction_source) = :transaction_source")
        params["transaction_source"] = str(transaction_source).upper()

    if transaction_type and str(transaction_type).upper() != "ALL":
        clean_tt = str(transaction_type).upper()
        if clean_tt in ("CR", "CREDIT"):
            conditions.append("UPPER(u.entry_type) = 'CREDIT'")
        elif clean_tt in ("DR", "DEBIT"):
            conditions.append("UPPER(u.entry_type) = 'DEBIT'")

    if status_filter and str(status_filter).upper() != "ALL":
        conditions.append("UPPER(u.status) = :status_filter")
        params["status_filter"] = str(status_filter).upper()

    if wallet_type and str(wallet_type).strip().upper() != "ALL":
        wt_up = str(wallet_type).strip().upper()
        if wt_up == "MAIN":
            conditions.append("UPPER(COALESCE(u.wallet_type, 'MAIN')) NOT IN ('TEST_WALLET', 'MOCK_SANDBOX', 'TEST_ISOLATED')")
        elif wt_up in ("TEST_WALLET", "TEST", "MOCK", "MOCK_SANDBOX"):
            conditions.append("UPPER(COALESCE(u.wallet_type, 'MAIN')) IN ('TEST_WALLET', 'MOCK_SANDBOX', 'TEST_ISOLATED')")
        else:
            conditions.append("UPPER(COALESCE(u.wallet_type, 'MAIN')) = :wallet_type_filter")
            params["wallet_type_filter"] = wt_up

    if start_dt:
        conditions.append("u.created_at >= :start_dt")
        params["start_dt"] = start_dt

    if end_dt_exclusive:
        conditions.append("u.created_at < :end_dt_exclusive")
        params["end_dt_exclusive"] = end_dt_exclusive

    if min_amount is not None:
        conditions.append("u.amount >= :min_amount")
        params["min_amount"] = min_amount

    if max_amount is not None:
        conditions.append("u.amount <= :max_amount")
        params["max_amount"] = max_amount

    if search and str(search).strip():
        clean_search = f"%{str(search).strip()}%"
        conditions.append("""(
            LOWER(u.txn_id) LIKE LOWER(:search) OR
            LOWER(u.ref_id) LIKE LOWER(:search) OR
            LOWER(u.vendor_ref) LIKE LOWER(:search) OR
            LOWER(u.service_ref) LIKE LOWER(:search) OR
            LOWER(u.narration) LIKE LOWER(:search) OR
            LOWER(u.user_name) LIKE LOWER(:search) OR
            LOWER(u.user_code) LIKE LOWER(:search) OR
            LOWER(u.company_name) LIKE LOWER(:search)
        )""")
        params["search"] = clean_search

    where_clause = " AND ".join(conditions)

    sort_col_map = {
        "date_time": "u.created_at",
        "created_at": "u.created_at",
        "txn_id": "u.txn_id",
        "amount": "u.amount",
        "status": "u.status",
        "service_name": "u.service_name",
        "user_name": "u.user_name",
        "company_name": "u.company_name",
        "entry_type": "u.entry_type",
    }
    sort_col = sort_col_map.get(sort_by.lower(), "u.created_at")
    sort_dir = "ASC" if str(sort_order).lower() == "asc" else "DESC"

    ut_select_code = (
        "COALESCE(NULLIF(TRIM(ut.user_type_code), ''), NULLIF(TRIM(ut.code), ''), NULLIF(TRIM(t.user_type), ''), 'RETAILER')"
        if include_user_type_table
        else "COALESCE(NULLIF(TRIM(t.user_type), ''), 'RETAILER')"
    )
    ut_select_name = (
        "COALESCE(NULLIF(TRIM(ut.user_type_name), ''), NULLIF(TRIM(ut.name), ''), NULLIF(TRIM(t.user_type), ''), 'Retailer')"
        if include_user_type_table
        else "COALESCE(NULLIF(TRIM(t.user_type), ''), 'Retailer')"
    )
    ut_ref_select = "COALESCE(t.user_type_ref_id, ut.user_type_ref_id)" if include_user_type_table else "t.user_type_ref_id"
    ut_join_sql = """
        LEFT JOIN user_type ut ON (
            (t.user_type_ref_id IS NOT NULL AND t.user_type_ref_id = ut.user_type_ref_id)
            OR (t.user_type_ref_id IS NULL AND (UPPER(t.user_type) = UPPER(ut.user_type_code) OR UPPER(t.user_type) = UPPER(ut.code)))
        )
    """ if include_user_type_table else ""

    rv_mobile_sql = """
            COALESCE(
                (
                    SELECT rv.mobile_number
                    FROM retailer_verifications rv
                    WHERE rv.retailer_id = r.retailer_code OR rv.retailer_id = CAST(r.public_id AS TEXT)
                    ORDER BY rv.id DESC
                    LIMIT 1
                ),
                '—'
            )
    """ if include_retailer_verifications else "'—'"

    mock_union_sql = ""
    if include_mock_ledger:
        mock_ut_code = "COALESCE(NULLIF(TRIM(ut.user_type_code), ''), NULLIF(TRIM(ut.code), ''), 'RETAILER')" if include_user_type_table else "'RETAILER'"
        mock_ut_name = "COALESCE(NULLIF(TRIM(ut.user_type_name), ''), NULLIF(TRIM(ut.name), ''), 'Retailer')" if include_user_type_table else "'Retailer'"
        mock_ut_join = "LEFT JOIN user_type ut ON ut.user_type_ref_id = ml.user_type_ref_id" if include_user_type_table else ""
        mock_union_sql = f"""
        UNION ALL
        -- 2. Isolated Test Mode Ledger Entries (mobile_recharge_mock_wallet_ledger)
        SELECT
            (1000000000 + ml.mobile_recharge_mock_wallet_ledger_ref_id) AS sort_seq,
            COALESCE(CAST(ml.public_id AS TEXT), 'MOCK-' || CAST(ml.mobile_recharge_mock_wallet_ledger_ref_id AS TEXT)) AS public_id,
            COALESCE(NULLIF(TRIM(ml.order_id), ''), ml.txn_id) AS txn_id,
            ml.txn_id AS ref_id,
            CASE
                WHEN UPPER(COALESCE(ml.service_name, '')) LIKE 'PAYOUT_TEST%' OR UPPER(COALESCE(ml.service_name, '')) LIKE 'MOCK_PAYOUT%' THEN 'PAYOUT'
                WHEN UPPER(COALESCE(ml.service_name, '')) LIKE 'CC_BILL_PAY%' THEN 'CREDIT_CARD'
                WHEN UPPER(COALESCE(ml.service_name, '')) LIKE 'PAYIN_%' THEN 'PAYIN'
                WHEN UPPER(COALESCE(ml.service_name, '')) LIKE 'QR_%' THEN 'QR_CODE'
                ELSE UPPER(COALESCE(ml.service_name, 'TEST_TXN'))
            END AS service_name,
            'TEST_WALLET' AS wallet_type,
            TRUE AS is_mock,
            ml.user_type_ref_id AS user_type_ref_id,
            {mock_ut_code} AS user_type,
            {mock_ut_name} AS user_type_name,
            UPPER(COALESCE(ml.entry_type, 'DEBIT')) AS entry_type,
            COALESCE(CAST(ml.amount AS FLOAT), 0.0) AS amount,
            COALESCE(CAST(ml.balance_before AS FLOAT), 0.0) AS balance_before,
            COALESCE(CAST(ml.balance_after AS FLOAT), 0.0) AS balance_after,
            CASE WHEN UPPER(COALESCE(ml.entry_type, 'DEBIT')) = 'CREDIT' THEN COALESCE(CAST(ml.amount AS FLOAT), 0.0) ELSE 0.0 END AS cr,
            CASE WHEN UPPER(COALESCE(ml.entry_type, 'DEBIT')) = 'DEBIT' THEN COALESCE(CAST(ml.amount AS FLOAT), 0.0) ELSE 0.0 END AS dr,
            CASE
                WHEN UPPER(COALESCE(ml.mock_scenario, 'SUCCESS')) IN ('FAILED', 'FAIL', 'ERROR', 'TIMEOUT', 'INSUFFICIENT_BALANCE') THEN 'FAILED'
                WHEN UPPER(COALESCE(ml.mock_scenario, 'SUCCESS')) IN ('PENDING', 'PROCESSING') THEN 'PENDING'
                WHEN UPPER(COALESCE(ml.mock_scenario, 'SUCCESS')) IN ('REVERSED', 'REVERSAL') THEN 'REVERSED'
                ELSE 'SUCCESS'
            END AS status,
            COALESCE(ml.narration, '[TEST MODE] ' || COALESCE(ml.service_name, '')) AS narration,
            r.tenant_id AS tenant_id,
            c.public_id AS company_id,
            ml.cmp_ref_id AS company_ref_id,
            COALESCE(c.company_name, '') AS company_name,
            COALESCE(c.company_code, '') AS company_code,
            COALESCE(ml.retailer_uuid, r.public_id) AS retailer_id,
            NULL AS dist_id,
            NULL AS sd_id,
            NULL AS rm_id,
            NULL AS vendor_id,
            'MOCK_SANDBOX' AS vendor_name,
            ml.txn_id AS service_ref,
            ml.txn_id AS vendor_ref,
            CASE
                WHEN UPPER(COALESCE(ml.entry_type, '')) = 'CREDIT' AND UPPER(COALESCE(ml.service_name, '')) LIKE '%COMMISSION%' THEN 'COMMISSION'
                WHEN UPPER(COALESCE(ml.entry_type, '')) = 'CREDIT' AND UPPER(COALESCE(ml.service_name, '')) LIKE '%REVERS%' THEN 'REVERSAL'
                ELSE 'SERVICE'
            END AS transaction_source,
            COALESCE(r.store_name, r.owner_name, 'Retailer') AS user_name,
            COALESCE(r.retailer_code, CAST(r.public_id AS TEXT), CAST(ml.retailer_uuid AS TEXT), '—') AS user_code,
            '—' AS user_mobile,
            COALESCE(CAST(r.public_id AS TEXT), CAST(ml.retailer_uuid AS TEXT), CAST(ml.user_ref_id AS TEXT)) AS user_id,
            'TEST_MODE_ENGINE' AS created_by,
            'TEST_MODE_ENGINE' AS updated_by,
            ml.created_at AS created_at,
            ml.created_at AS updated_at
        FROM mobile_recharge_mock_wallet_ledger ml
        LEFT JOIN company c ON ml.cmp_ref_id = c.company_ref_id
        LEFT JOIN retailer r ON (r.retailer_ref_id = ml.user_ref_id OR r.public_id = ml.retailer_uuid)
        {mock_ut_join}
        """

    cte_sql = f"""
    WITH unified_txns AS (
        -- 1. Core transactions table (Single Source of Truth)
        SELECT
            t.transactions_ref_id AS sort_seq,
            CAST(t.public_id AS TEXT) AS public_id,
            t.txn_id,
            t.ref_id,
            t.service_name,
            t.wallet_type,
            CASE WHEN UPPER(COALESCE(t.wallet_type, '')) = 'TEST_WALLET' THEN TRUE ELSE FALSE END AS is_mock,
            {ut_ref_select} AS user_type_ref_id,
            {ut_select_code} AS user_type,
            {ut_select_name} AS user_type_name,
            t.entry_type,
            COALESCE(CAST(t.amount AS FLOAT), 0.0) AS amount,
            COALESCE(CAST(t.balance_before AS FLOAT), 0.0) AS balance_before,
            COALESCE(CAST(t.balance_after AS FLOAT), 0.0) AS balance_after,
            CASE WHEN UPPER(t.entry_type) = 'CREDIT' THEN COALESCE(CAST(t.amount AS FLOAT), 0.0) ELSE 0.0 END AS cr,
            CASE WHEN UPPER(t.entry_type) = 'DEBIT' THEN COALESCE(CAST(t.amount AS FLOAT), 0.0) ELSE 0.0 END AS dr,
            t.status,
            COALESCE(t.narration, '') AS narration,
            t.tenant_id,
            t.company_id,
            COALESCE(t.company_ref_id, c.company_ref_id) AS company_ref_id,
            COALESCE(c.company_name, '') AS company_name,
            COALESCE(c.company_code, '') AS company_code,
            t.retailer_id,
            t.dist_id,
            t.sd_id,
            t.rm_id,
            t.vendor_id,
            COALESCE(t.vendor_name, 'Commercial Bank') AS vendor_name,
            COALESCE(t.ref_id, t.txn_id) AS service_ref,
            COALESCE(t.ref_id, '—') AS vendor_ref,
            CASE
                WHEN t.service_name IN ('ADMIN_TOPUP', 'WALLET_TOPUP', 'General Wallet Allocation') OR LOWER(t.narration) LIKE '%admin%' THEN 'ADMIN_TOPUP'
                WHEN t.service_name IN ('MANUAL_ADJUSTMENT', 'MANUAL_TOPUP') OR LOWER(t.narration) LIKE '%manual%' THEN 'MANUAL_TOPUP'
                WHEN t.service_name IN ('BANK_TOPUP', 'TOPUP') OR LOWER(t.narration) LIKE '%bank%' THEN 'BANK_TOPUP'
                WHEN t.service_name = 'REFUND' OR LOWER(t.narration) LIKE '%refund%' THEN 'REFUND'
                WHEN t.status = 'REVERSED' OR t.service_name = 'REVERSAL' OR LOWER(t.narration) LIKE '%revers%' THEN 'REVERSAL'
                WHEN t.service_name IN ('SETTLEMENT', 'SWIPE_SETTLEMENT', 'CARD_TO_CASH') THEN 'SETTLEMENT'
                WHEN t.service_name = 'COMMISSION' OR LOWER(t.narration) LIKE '%commission%' THEN 'COMMISSION'
                WHEN t.service_name = 'ADJUSTMENT' THEN 'ADJUSTMENT'
                ELSE 'SERVICE'
            END AS transaction_source,
            COALESCE(t.retailer_name, r.store_name, r.owner_name, 'Retailer') AS user_name,
            COALESCE(r.retailer_code, CAST(r.public_id AS TEXT), '—') AS user_code,
            {rv_mobile_sql} AS user_mobile,
            COALESCE(CAST(r.public_id AS TEXT), CAST(t.retailer_id AS TEXT)) AS user_id,
            COALESCE(CAST(t.created_by AS TEXT), 'SYSTEM') AS created_by,
            COALESCE(CAST(t.updated_by AS TEXT), 'SYSTEM') AS updated_by,
            t.created_at,
            t.updated_at
        FROM transactions t
        LEFT JOIN company c ON (t.company_id = c.public_id OR (t.company_id IS NULL AND t.company_ref_id = c.company_ref_id))
        LEFT JOIN retailer r ON (t.retailer_id = r.public_id OR (t.retailer_id IS NULL AND t.retailer_ref_id = r.retailer_ref_id))
        {ut_join_sql}
        WHERE COALESCE(t.is_deleted, FALSE) = FALSE
        {mock_union_sql}
    )
    """

    order_tail = ", u.created_at DESC, u.sort_seq DESC" if sort_col != "u.created_at" else ", u.sort_seq DESC"
    final_sql = f"""
    {cte_sql}
    SELECT * FROM unified_txns u
    WHERE {where_clause}
    ORDER BY {sort_col} {sort_dir}{order_tail}
    """

    if limit is not None:
        final_sql += f" LIMIT {limit}"
    if offset is not None:
        final_sql += f" OFFSET {offset}"

    count_sql = f"""
    {cte_sql}
    SELECT
        COUNT(*) AS total_count,
        COALESCE(SUM(CASE WHEN UPPER(status) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN amount ELSE 0 END), 0) AS total_amount,
        COALESCE(SUM(CASE WHEN UPPER(status) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN cr ELSE 0 END), 0) AS total_cr,
        COALESCE(SUM(CASE WHEN UPPER(status) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN dr ELSE 0 END), 0) AS total_dr,
        COALESCE(SUM(CASE WHEN UPPER(status) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN 1 ELSE 0 END), 0) AS successful_count,
        COALESCE(SUM(CASE WHEN UPPER(status) IN ('PENDING', 'PROCESSING', 'INITIATED') THEN 1 ELSE 0 END), 0) AS pending_count,
        COALESCE(SUM(CASE WHEN UPPER(status) IN ('FAILED', 'REJECTED', 'TIMEOUT') THEN 1 ELSE 0 END), 0) AS failed_count,
        COALESCE(SUM(CASE WHEN UPPER(status) IN ('REVERSED', 'REFUNDED') THEN 1 ELSE 0 END), 0) AS reversed_count
    FROM unified_txns u
    WHERE {where_clause}
    """

    return final_sql, count_sql, params


# ==============================================================================
# API ENDPOINTS
# ==============================================================================

@router.get("")
@router.get("/")
async def get_admin_transaction_report(
    response: Response,
    company_id: Optional[str] = Query(None),
    user_type: Optional[str] = Query(None),
    user_type_ref_id: Optional[int] = Query(None),
    user_id: Optional[str] = Query(None),
    vendor_name: Optional[str] = Query(None),
    service_name: Optional[str] = Query(None),
    transaction_source: Optional[str] = Query(None),
    transaction_type: Optional[str] = Query(None),
    wallet_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    min_amount: Optional[float] = Query(None),
    max_amount: Optional[float] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    ctx: CompanyContext = Depends(get_company_context),
    domain_ctx: DomainCompanyContext = Depends(get_domain_context),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns server-side paginated, sorted, and filtered transaction records strictly scoped to authenticated company.
    """
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"

    effective_company_id = company_id
    effective_company_ref_id = None if ctx.is_super_admin else getattr(domain_ctx, "cmp_ref_id", ctx.company_ref_id)
    if not ctx.is_super_admin:
        effective_company_id = domain_ctx.company_code or (str(domain_ctx.company_id) if domain_ctx.company_id else None)
    offset = (page - 1) * limit
    has_mock = await _table_exists(db, "mobile_recharge_mock_wallet_ledger")
    has_rv = await _table_exists(db, "retailer_verifications")
    has_ut = await _table_exists(db, "user_type")
    final_sql, count_sql, params = build_admin_transactions_query(
        company_id=effective_company_id,
        company_ref_id=effective_company_ref_id,
        user_type=user_type,
        user_type_ref_id=user_type_ref_id,
        user_id=user_id,
        vendor_name=vendor_name,
        service_name=service_name,
        transaction_source=transaction_source,
        transaction_type=transaction_type,
        wallet_type=wallet_type,
        status_filter=status,
        from_date=from_date,
        to_date=to_date,
        min_amount=min_amount,
        max_amount=max_amount,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
        include_mock_ledger=has_mock,
        include_retailer_verifications=has_rv,
        include_user_type_table=has_ut,
    )

    try:
        data_res = await db.execute(text(final_sql), params)
        data_rows = data_res.fetchall()

        count_res = await db.execute(text(count_sql), params)
        count_row = count_res.fetchone()

        total_records = count_row.total_count if count_row else 0
        total_pages = (total_records + limit - 1) // limit if limit > 0 else 1

        items = []
        for r in data_rows:
            d = dict(r._mapping)
            dt_val = d.get("created_at")
            if isinstance(dt_val, datetime):
                dt_ist = dt_val.astimezone(IST)
                date_str = dt_ist.strftime("%d-%b-%Y")
                time_str = dt_ist.strftime("%I:%M:%S %p")
                formatted_dt = dt_ist.strftime("%d-%b-%Y %I:%M %p")
                iso_dt = dt_ist.isoformat()
            else:
                date_str = str(dt_val or "")[:10]
                time_str = str(dt_val or "")[11:19]
                formatted_dt = str(dt_val or "")
                iso_dt = str(dt_val or "")

            cr_val = d.get("cr") or 0.0
            dr_val = d.get("dr") or 0.0
            raw_tid = str(d.get("txn_id") or "")
            raw_ref = str(d.get("ref_id") or "")
            orig_txn_id, is_rev_row, rev_ref_val = resolve_original_txn_id(
                raw_tid,
                ref_id=raw_ref,
                narration=d.get("narration"),
                entry_type=d.get("entry_type"),
                raw_service=d.get("service_name"),
                status=d.get("status"),
            )
            display_tid = orig_txn_id or raw_tid
            raw_svc_ref = str(d.get("service_ref") or d.get("ref_id") or "")
            safe_svc_ref = (
                display_tid
                if (not raw_svc_ref or raw_svc_ref.upper().startswith(("REV-", "TREV-", "REFUND-")))
                else raw_svc_ref
            )

            items.append({
                "id": str(d.get("public_id") or display_tid),
                "txn_id": display_tid,
                "original_txn_id": display_tid,
                "ledger_txn_id": raw_tid,
                "is_reversal": is_rev_row,
                "reversal_reference": rev_ref_val,
                "ref_id": safe_svc_ref or "—",
                "date": date_str,
                "time": time_str,
                "date_time": formatted_dt,
                "created_at": iso_dt,
                "company_id": str(d.get("company_id") or ""),
                "company_name": d.get("company_name") or "",
                "company_code": d.get("company_code") or "",
                "user_id": d.get("user_id") or "—",
                "user_name": d.get("user_name") or "—",
                "user_code": d.get("user_code") or "—",
                "user_mobile": d.get("user_mobile") or "—",
                "user_type_ref_id": int(d["user_type_ref_id"]) if d.get("user_type_ref_id") is not None else None,
                "user_type": (d.get("user_type") or "RETAILER").upper(),
                "user_type_name": d.get("user_type_name") or d.get("user_type") or "Retailer",
                "vendor_name": d.get("vendor_name") or "—",
                "service_name": (d.get("service_name") or "SERVICE").upper(),
                "transaction_source": (d.get("transaction_source") or "SERVICE").upper(),
                "transaction_type": (d.get("entry_type") or "DEBIT").upper(),
                "entry_type": (d.get("entry_type") or "DEBIT").upper(),
                "cr": format_currency_val(cr_val),
                "dr": format_currency_val(dr_val),
                "amount": format_currency_val(d.get("amount")),
                "opening_balance": format_currency_val(d.get("balance_before")),
                "closing_balance": format_currency_val(d.get("balance_after")),
                "status": (d.get("status") or "SUCCESS").upper(),
                "service_reference": safe_svc_ref or "—",
                "vendor_reference": (
                    display_tid
                    if str(d.get("vendor_ref") or "").upper().startswith(("REV-", "TREV-", "REFUND-"))
                    else (d.get("vendor_ref") or "—")
                ),
                "narration": d.get("narration") or "—",
                "wallet_type": (d.get("wallet_type") or "MAIN").upper(),
                "is_mock": bool(d.get("is_mock")) or str(d.get("wallet_type") or "").upper() == "TEST_WALLET",
                "created_by": d.get("created_by") or "SYSTEM",
            })

        return {
            "success": True,
            "data": {
                "items": items,
                "pagination": {
                    "page": page,
                    "limit": limit,
                    "total": total_records,
                    "total_pages": total_pages,
                }
            }
        }
    except Exception as e:
        logger.error(f"Error fetching admin transaction report: {e}", exc_info=True)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": f"Failed to retrieve transaction report: {str(e)}"}
        )


@router.get("/summary")
async def get_admin_transaction_summary(
    response: Response,
    company_id: Optional[str] = Query(None),
    user_type: Optional[str] = Query(None),
    user_type_ref_id: Optional[int] = Query(None),
    user_id: Optional[str] = Query(None),
    vendor_name: Optional[str] = Query(None),
    service_name: Optional[str] = Query(None),
    transaction_source: Optional[str] = Query(None),
    transaction_type: Optional[str] = Query(None),
    wallet_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    min_amount: Optional[float] = Query(None),
    max_amount: Optional[float] = Query(None),
    search: Optional[str] = Query(None),
    ctx: CompanyContext = Depends(get_company_context),
    domain_ctx: DomainCompanyContext = Depends(get_domain_context),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns dynamically calculated financial summary metrics based on active filters and company isolation.
    """
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"

    effective_company_id = company_id
    effective_company_ref_id = None if ctx.is_super_admin else getattr(domain_ctx, "cmp_ref_id", ctx.company_ref_id)
    if not ctx.is_super_admin:
        effective_company_id = domain_ctx.company_code or (str(domain_ctx.company_id) if domain_ctx.company_id else None)
    has_mock = await _table_exists(db, "mobile_recharge_mock_wallet_ledger")
    has_rv = await _table_exists(db, "retailer_verifications")
    has_ut = await _table_exists(db, "user_type")
    _, count_sql, params = build_admin_transactions_query(
        company_id=effective_company_id,
        company_ref_id=effective_company_ref_id,
        user_type=user_type,
        user_type_ref_id=user_type_ref_id,
        user_id=user_id,
        vendor_name=vendor_name,
        service_name=service_name,
        transaction_source=transaction_source,
        transaction_type=transaction_type,
        wallet_type=wallet_type,
        status_filter=status,
        from_date=from_date,
        to_date=to_date,
        min_amount=min_amount,
        max_amount=max_amount,
        search=search,
        include_mock_ledger=has_mock,
        include_retailer_verifications=has_rv,
        include_user_type_table=has_ut,
    )

    try:
        count_res = await db.execute(text(count_sql), params)
        row = count_res.fetchone()

        total_cr = format_currency_val(row.total_cr if row else 0.0)
        total_dr = format_currency_val(row.total_dr if row else 0.0)
        net_movement = round(total_cr - total_dr, 2)

        reconciliation_payload = None
        if user_id and str(user_id).strip().upper() != "ALL":
            try:
                from app.application.wallet_reconciliation_service import WalletReconciliationService
                uid_clean = str(user_id).strip()
                ret_row = (await db.execute(text("""
                    SELECT retailer_ref_id, public_id, company_ref_id, tenant_ref_id
                    FROM retailer
                    WHERE CAST(public_id AS TEXT) = :uid
                       OR LOWER(REPLACE(CAST(public_id AS TEXT), '-', '')) = LOWER(REPLACE(:uid, '-', ''))
                       OR retailer_code = :uid
                       OR CAST(retailer_ref_id AS TEXT) = :uid
                    LIMIT 1
                """), {"uid": uid_clean})).fetchone()
                if ret_row:
                    s_dt = params.get("start_dt")
                    e_dt = params.get("end_dt_exclusive")
                    reconciliation_payload = await WalletReconciliationService.get_wallet_ledger_reconciliation(
                        db,
                        retailer_uuid=ret_row[1],
                        retailer_ref_id=ret_row[0],
                        company_ref_id=ret_row[2],
                        tenant_ref_id=ret_row[3],
                        start_dt=s_dt,
                        end_dt=e_dt,
                    )
            except Exception as e_rec:
                logger.warning(f"Admin summary reconciliation notice: {e_rec}")

        return {
            "success": True,
            "data": {
                "total_credit": total_cr,
                "total_debit": total_dr,
                "net_movement": net_movement,
                "total_count": row.total_count if row else 0,
                "total_amount": format_currency_val(row.total_amount if row else 0.0),
                "successful_count": row.successful_count if row else 0,
                "pending_count": row.pending_count if row else 0,
                "failed_count": row.failed_count if row else 0,
                "reversed_count": row.reversed_count if row else 0,
                "reconciliation": reconciliation_payload,
            }
        }
    except Exception as e:
        logger.error(f"Error calculating admin transaction summary: {e}", exc_info=True)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": f"Failed to calculate summary: {str(e)}"}
        )


@router.get("/filters")
async def get_admin_transaction_filter_options(
    response: Response,
    ctx: CompanyContext = Depends(get_company_context),
    domain_ctx: DomainCompanyContext = Depends(get_domain_context),
    db: AsyncSession = Depends(get_db)
):
    """
    Dynamically loads available companies, user types (actual user_type_ref_id & name),
    services, vendors, sources, and DB-derived statuses scoped by authorized admin/company.
    """
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"

    try:
        comp_ref = ctx.company_ref_id if not ctx.is_super_admin else None
        # Companies
        if comp_ref is not None:
            comp_res = await db.execute(
                text("SELECT public_id, company_name, company_code FROM company WHERE company_ref_id = :cid ORDER BY company_name"),
                {"cid": comp_ref}
            )
        else:
            comp_res = await db.execute(text("SELECT public_id, company_name, company_code FROM company ORDER BY company_name"))
        companies = [{"id": str(r[0]), "name": r[1], "code": r[2]} for r in comp_res.fetchall()]

        # User Types directly from authoritative user_type master (NO hardcoded IDs or names)
        # Restricted for this report to Retailer, Distributor, and Super Distributor
        ut_sql = """
            SELECT
                user_type_ref_id,
                COALESCE(NULLIF(TRIM(user_type_code), ''), NULLIF(TRIM(code), '')) AS user_type_code,
                COALESCE(NULLIF(TRIM(user_type_name), ''), NULLIF(TRIM(name), '')) AS user_type_name
            FROM user_type
            WHERE COALESCE(is_deleted, FALSE) = FALSE
              AND COALESCE(is_active, TRUE) = TRUE
              AND UPPER(COALESCE(NULLIF(TRIM(user_type_code), ''), NULLIF(TRIM(code), ''), '')) IN ('RETAILER', 'DISTRIBUTOR', 'SD', 'SUPER_DISTRIBUTOR')
            ORDER BY user_type_ref_id ASC
        """
        ut_res = await db.execute(text(ut_sql))
        user_types = [
            {
                "user_type_ref_id": int(r[0]),
                "code": str(r[1] or ""),
                "name": str(r[2] or r[1] or ""),
            }
            for r in ut_res.fetchall()
            if r[0] is not None
        ]

        # Services from transactions + isolated mock ledger (scoped by company for non-super-admin)
        if comp_ref is not None:
            svc_res = await db.execute(
                text("SELECT DISTINCT service_name FROM transactions WHERE company_ref_id = :cid AND service_name IS NOT NULL AND COALESCE(is_deleted, FALSE) = FALSE ORDER BY service_name"),
                {"cid": comp_ref},
            )
        else:
            svc_res = await db.execute(text("SELECT DISTINCT service_name FROM transactions WHERE service_name IS NOT NULL AND COALESCE(is_deleted, FALSE) = FALSE ORDER BY service_name"))
        services_set = {str(r[0]).strip().upper() for r in svc_res.fetchall() if r[0]}
        has_mock_tbl = await _table_exists(db, "mobile_recharge_mock_wallet_ledger")
        if has_mock_tbl:
            try:
                m_svc_sql = """
                    SELECT DISTINCT CASE
                        WHEN UPPER(COALESCE(service_name, '')) LIKE 'PAYOUT_TEST%' OR UPPER(COALESCE(service_name, '')) LIKE 'MOCK_PAYOUT%' THEN 'PAYOUT'
                        WHEN UPPER(COALESCE(service_name, '')) LIKE 'CC_BILL_PAY%' THEN 'CREDIT_CARD'
                        WHEN UPPER(COALESCE(service_name, '')) LIKE 'PAYIN_%' THEN 'PAYIN'
                        WHEN UPPER(COALESCE(service_name, '')) LIKE 'QR_%' THEN 'QR_CODE'
                        ELSE UPPER(COALESCE(service_name, 'TEST_TXN'))
                    END
                    FROM mobile_recharge_mock_wallet_ledger
                    WHERE service_name IS NOT NULL
                """
                if comp_ref is not None:
                    m_svc_res = await db.execute(text(m_svc_sql + " AND cmp_ref_id = :cid"), {"cid": comp_ref})
                else:
                    m_svc_res = await db.execute(text(m_svc_sql))
                for r in m_svc_res.fetchall():
                    if r[0]:
                        services_set.add(str(r[0]).strip().upper())
            except Exception:
                pass
        services = sorted(services_set)

        # Vendors from transactions
        if comp_ref is not None:
            ven_res = await db.execute(
                text("SELECT DISTINCT vendor_name FROM transactions WHERE company_ref_id = :cid AND vendor_name IS NOT NULL AND vendor_name != '' AND COALESCE(is_deleted, FALSE) = FALSE ORDER BY vendor_name"),
                {"cid": comp_ref},
            )
        else:
            ven_res = await db.execute(text("SELECT DISTINCT vendor_name FROM transactions WHERE vendor_name IS NOT NULL AND vendor_name != '' AND COALESCE(is_deleted, FALSE) = FALSE ORDER BY vendor_name"))
        vendors_set = {str(r[0]).strip() for r in ven_res.fetchall() if r[0]}
        if has_mock_tbl:
            vendors_set.add("MOCK_SANDBOX")
        vendors = sorted(vendors_set)

        # Transaction Sources
        sources = [
            {"code": "SERVICE", "name": "Service"},
            {"code": "ADMIN_TOPUP", "name": "Admin Top-up"},
            {"code": "MANUAL_TOPUP", "name": "Manual Top-up"},
            {"code": "BANK_TOPUP", "name": "Bank Top-up"},
            {"code": "REFUND", "name": "Refund"},
            {"code": "REVERSAL", "name": "Reversal"},
            {"code": "SETTLEMENT", "name": "Settlement"},
            {"code": "COMMISSION", "name": "Commission"},
            {"code": "ADJUSTMENT", "name": "Adjustment"},
            {"code": "OTHER", "name": "Other"}
        ]

        # Dynamic Statuses from database transactions & unified transaction master tables (NO hardcoded static status list)
        status_set: List[str] = []
        seen_st = set()
        status_queries: List[Tuple[str, Dict[str, Any]]] = [
            (
                "SELECT DISTINCT UPPER(TRIM(CAST(status AS TEXT))) FROM transactions WHERE status IS NOT NULL AND COALESCE(is_deleted, FALSE) = FALSE"
                + (" AND company_ref_id = :cid" if comp_ref is not None else ""),
                {"cid": comp_ref} if comp_ref is not None else {},
            ),
            (
                "SELECT DISTINCT UPPER(TRIM(CAST(status AS TEXT))) FROM mobile_recharge_transactions WHERE status IS NOT NULL AND is_mock = FALSE"
                + (" AND cmp_ref_id = :cid" if comp_ref is not None else ""),
                {"cid": comp_ref} if comp_ref is not None else {},
            ),
            (
                "SELECT DISTINCT UPPER(TRIM(CAST(txn_status AS TEXT))) FROM payin_transactions WHERE txn_status IS NOT NULL"
                + (" AND company_ref_id = :cid" if comp_ref is not None else ""),
                {"cid": comp_ref} if comp_ref is not None else {},
            ),
            (
                "SELECT DISTINCT UPPER(TRIM(CAST(status AS TEXT))) FROM enterprise_payout_transactions WHERE status IS NOT NULL"
                + (" AND company_ref_id = :cid" if comp_ref is not None else ""),
                {"cid": comp_ref} if comp_ref is not None else {},
            ),
            (
                "SELECT DISTINCT UPPER(TRIM(CAST(bbps_status AS TEXT))) FROM bbps_transactions WHERE bbps_status IS NOT NULL"
                + (" AND company_ref_id = :cid" if comp_ref is not None else ""),
                {"cid": comp_ref} if comp_ref is not None else {},
            ),
        ]
        for s_sql, s_params in status_queries:
            try:
                async with db.begin_nested():
                    s_res = await db.execute(text(s_sql), s_params)
                    for row in s_res.fetchall():
                        val = str(row[0] or "").strip().upper()
                        if val and val not in seen_st:
                            seen_st.add(val)
                            status_set.append(val)
            except Exception:
                continue

        all_statuses = sorted(status_set)

        return {
            "success": True,
            "data": {
                "companies": companies,
                "user_types": user_types,
                "services": services,
                "vendors": vendors,
                "sources": sources,
                "statuses": all_statuses
            }
        }
    except Exception as e:
        logger.error(f"Error fetching filter options: {e}", exc_info=True)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": f"Failed to load filter options: {str(e)}"}
        )


@router.get("/users")
async def search_admin_report_users(
    q: str = Query("", min_length=1),
    ctx: CompanyContext = Depends(get_company_context),
    domain_ctx: DomainCompanyContext = Depends(get_domain_context),
    db: AsyncSession = Depends(get_db)
):
    """
    Dynamic user search scoped strictly to the authenticated company.
    """
    clean_q = f"%{q.strip()}%"
    comp_ref = ctx.company_ref_id if not ctx.is_super_admin else None
    results = []

    try:
        # Search retailers scoped to company
        if comp_ref is not None:
            ret_res = await db.execute(text("""
                SELECT public_id, retailer_code, store_name, owner_name 
                FROM retailer 
                WHERE company_ref_id = :cid AND (LOWER(store_name) LIKE LOWER(:q) OR LOWER(owner_name) LIKE LOWER(:q) OR LOWER(retailer_code) LIKE LOWER(:q))
                LIMIT 10
            """), {"q": clean_q, "cid": comp_ref})
        else:
            ret_res = await db.execute(text("""
                SELECT public_id, retailer_code, store_name, owner_name 
                FROM retailer 
                WHERE LOWER(store_name) LIKE LOWER(:q) OR LOWER(owner_name) LIKE LOWER(:q) OR LOWER(retailer_code) LIKE LOWER(:q)
                LIMIT 10
            """), {"q": clean_q})
        for r in ret_res.fetchall():
            results.append({
                "id": str(r[0]),
                "code": r[1],
                "name": r[2] or r[3],
                "mobile": "—",
                "user_type": "RETAILER",
                "display_label": f"{r[2] or r[3]} ({r[1]}) - Retailer"
            })

        # Search companies scoped to company
        if comp_ref is not None:
            comp_res = await db.execute(text("""
                SELECT public_id, company_code, company_name 
                FROM company 
                WHERE company_ref_id = :cid AND (LOWER(company_name) LIKE LOWER(:q) OR LOWER(company_code) LIKE LOWER(:q))
                LIMIT 5
            """), {"q": clean_q, "cid": comp_ref})
        else:
            comp_res = await db.execute(text("""
                SELECT public_id, company_code, company_name 
                FROM company 
                WHERE LOWER(company_name) LIKE LOWER(:q) OR LOWER(company_code) LIKE LOWER(:q)
                LIMIT 5
            """), {"q": clean_q})
        for r in comp_res.fetchall():
            results.append({
                "id": str(r[0]),
                "code": r[1],
                "name": r[2],
                "mobile": "—",
                "user_type": "COMPANY",
                "display_label": f"{r[2]} ({r[1]}) - Company"
            })

        return {
            "success": True,
            "data": results
        }
    except Exception as e:
        logger.error(f"Error searching users: {e}")
        return {"success": True, "data": []}


@router.get("/export")
async def export_admin_transactions_csv(
    company_id: Optional[str] = Query(None),
    user_type: Optional[str] = Query(None),
    user_type_ref_id: Optional[int] = Query(None),
    user_id: Optional[str] = Query(None),
    vendor_name: Optional[str] = Query(None),
    service_name: Optional[str] = Query(None),
    transaction_source: Optional[str] = Query(None),
    transaction_type: Optional[str] = Query(None),
    wallet_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    min_amount: Optional[float] = Query(None),
    max_amount: Optional[float] = Query(None),
    search: Optional[str] = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    ctx: CompanyContext = Depends(get_company_context),
    domain_ctx: DomainCompanyContext = Depends(get_domain_context),
    db: AsyncSession = Depends(get_db)
):
    """
    Streams CSV containing only matching transactions scoped to authenticated company.
    """
    effective_company_id = company_id
    effective_company_ref_id = None if ctx.is_super_admin else getattr(domain_ctx, "cmp_ref_id", ctx.company_ref_id)
    if not ctx.is_super_admin:
        effective_company_id = domain_ctx.company_code or (str(domain_ctx.company_id) if domain_ctx.company_id else None)
    has_mock = await _table_exists(db, "mobile_recharge_mock_wallet_ledger")
    has_rv = await _table_exists(db, "retailer_verifications")
    has_ut = await _table_exists(db, "user_type")
    final_sql, _, params = build_admin_transactions_query(
        company_id=effective_company_id,
        company_ref_id=effective_company_ref_id,
        user_type=user_type,
        user_type_ref_id=user_type_ref_id,
        user_id=user_id,
        vendor_name=vendor_name,
        service_name=service_name,
        transaction_source=transaction_source,
        transaction_type=transaction_type,
        wallet_type=wallet_type,
        status_filter=status,
        from_date=from_date,
        to_date=to_date,
        min_amount=min_amount,
        max_amount=max_amount,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=50000,
        offset=0,
        include_mock_ledger=has_mock,
        include_retailer_verifications=has_rv,
        include_user_type_table=has_ut,
    )

    try:
        data_res = await db.execute(text(final_sql), params)
        rows = data_res.fetchall()

        output = io.StringIO()
        writer = csv.writer(output)

        writer.writerow([
            "Date / Time",
            "Transaction ID",
            "Company",
            "User Name",
            "User Code",
            "User Mobile",
            "User Type",
            "Vendor",
            "Transaction Source",
            "Service",
            "Transaction Type",
            "Credit (INR)",
            "Debit (INR)",
            "Opening Balance (INR)",
            "Closing Balance (INR)",
            "Status",
            "Service Reference",
            "Vendor Reference",
            "Description / Narration",
            "Created By"
        ])

        for r in rows:
            d = dict(r._mapping)
            dt_val = d.get("created_at")
            if isinstance(dt_val, datetime):
                formatted_dt = dt_val.astimezone(IST).strftime("%d-%b-%Y %I:%M:%S %p")
            else:
                formatted_dt = str(dt_val or "")

            cr_val = d.get("cr") or 0.0
            dr_val = d.get("dr") or 0.0
            raw_tid = str(d.get("txn_id") or "")
            raw_ref = str(d.get("ref_id") or "")
            orig_txn_id, _, _ = resolve_original_txn_id(
                raw_tid,
                ref_id=raw_ref,
                narration=d.get("narration"),
                entry_type=d.get("entry_type"),
                raw_service=d.get("service_name"),
                status=d.get("status"),
            )
            csv_tid = orig_txn_id or raw_tid
            raw_svc_ref = str(d.get("service_ref") or d.get("ref_id") or "")
            csv_svc_ref = csv_tid if raw_svc_ref.upper().startswith(("REV-", "TREV-", "REFUND-")) else raw_svc_ref

            writer.writerow([
                formatted_dt,
                csv_tid,
                d.get("company_name") or "",
                d.get("user_name") or "",
                d.get("user_code") or "",
                d.get("user_mobile") or "",
                d.get("user_type") or "",
                d.get("vendor_name") or "—",
                d.get("transaction_source") or "",
                d.get("service_name") or "",
                d.get("entry_type") or "",
                f"{cr_val:.2f}" if cr_val > 0 else "0.00",
                f"{dr_val:.2f}" if dr_val > 0 else "0.00",
                f"{d.get('balance_before', 0.0):.2f}",
                f"{d.get('balance_after', 0.0):.2f}",
                d.get("status") or "",
                csv_svc_ref,
                csv_tid if str(d.get("vendor_ref") or "").upper().startswith(("REV-", "TREV-", "REFUND-")) else (d.get("vendor_ref") or "—"),
                d.get("narration") or "",
                d.get("created_by") or "SYSTEM"
            ])

        output.seek(0)
        filename = f"Admin_Transaction_Report_{datetime.now(IST).strftime('%Y%m%d_%H%M%S')}.csv"

        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        logger.error(f"Error exporting admin transactions: {e}", exc_info=True)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": f"Failed to export CSV: {str(e)}"}
        )


@router.get("/{txn_id}")
async def get_admin_transaction_detail(
    txn_id: str,
    ctx: CompanyContext = Depends(get_company_context),
    domain_ctx: DomainCompanyContext = Depends(get_domain_context),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns complete transaction details and lifecycle audit trail for the drawer view.
    """
    try:
        # Fetch from transactions table
        txn_res = await db.execute(text("""
            SELECT 
                t.*,
                c.company_name,
                c.company_code,
                r.store_name,
                r.owner_name,
                r.retailer_code
            FROM transactions t
            LEFT JOIN company c ON (t.company_id = c.public_id OR (t.company_id IS NULL AND t.company_ref_id = c.company_ref_id))
            LEFT JOIN retailer r ON (t.retailer_id = r.public_id OR (t.retailer_id IS NULL AND t.retailer_ref_id = r.retailer_ref_id))
            WHERE t.txn_id = :txn_id
               OR t.ref_id = :txn_id
               OR t.txn_id = 'REV-' || :txn_id
               OR t.ref_id = 'REV-' || :txn_id
               OR CAST(t.public_id AS TEXT) = :txn_id
            ORDER BY t.created_at DESC, t.transactions_ref_id DESC
            LIMIT 1
        """), {"txn_id": txn_id})

        row = txn_res.fetchone()
        if not row and await _table_exists(db, "mobile_recharge_mock_wallet_ledger"):
            mock_res = await db.execute(text("""
                SELECT
                    ml.mobile_recharge_mock_wallet_ledger_ref_id,
                    ml.public_id,
                    ml.cmp_ref_id,
                    ml.user_type_ref_id,
                    ml.user_ref_id,
                    ml.retailer_uuid,
                    COALESCE(NULLIF(TRIM(ml.order_id), ''), ml.txn_id) AS txn_id,
                    ml.txn_id AS ref_id,
                    CASE
                        WHEN UPPER(COALESCE(ml.service_name, '')) LIKE 'PAYOUT_TEST%' OR UPPER(COALESCE(ml.service_name, '')) LIKE 'MOCK_PAYOUT%' THEN 'PAYOUT'
                        WHEN UPPER(COALESCE(ml.service_name, '')) LIKE 'CC_BILL_PAY%' THEN 'CREDIT_CARD'
                        WHEN UPPER(COALESCE(ml.service_name, '')) LIKE 'PAYIN_%' THEN 'PAYIN'
                        WHEN UPPER(COALESCE(ml.service_name, '')) LIKE 'QR_%' THEN 'QR_CODE'
                        ELSE UPPER(COALESCE(ml.service_name, 'TEST_TXN'))
                    END AS service_name,
                    'TEST_WALLET' AS wallet_type,
                    'RETAILER' AS user_type,
                    ml.entry_type,
                    ml.amount,
                    ml.balance_before,
                    ml.balance_after,
                    CASE
                        WHEN UPPER(COALESCE(ml.mock_scenario, 'SUCCESS')) IN ('FAILED', 'FAIL', 'ERROR', 'TIMEOUT', 'INSUFFICIENT_BALANCE') THEN 'FAILED'
                        WHEN UPPER(COALESCE(ml.mock_scenario, 'SUCCESS')) IN ('PENDING', 'PROCESSING') THEN 'PENDING'
                        WHEN UPPER(COALESCE(ml.mock_scenario, 'SUCCESS')) IN ('REVERSED', 'REVERSAL') THEN 'REVERSED'
                        ELSE 'SUCCESS'
                    END AS status,
                    ml.narration,
                    ml.created_at,
                    'TEST_MODE_ENGINE' AS created_by,
                    'MOCK_SANDBOX' AS vendor_name,
                    c.public_id AS company_id,
                    c.company_name,
                    c.company_code,
                    r.store_name,
                    r.owner_name,
                    r.retailer_code
                FROM mobile_recharge_mock_wallet_ledger ml
                LEFT JOIN company c ON ml.cmp_ref_id = c.company_ref_id
                LEFT JOIN retailer r ON (r.retailer_ref_id = ml.user_ref_id OR r.public_id = ml.retailer_uuid)
                WHERE ml.txn_id = :txn_id
                   OR ml.order_id = :txn_id
                   OR CAST(ml.public_id AS TEXT) = :txn_id
                   OR ('MOCK-' || CAST(ml.mobile_recharge_mock_wallet_ledger_ref_id AS TEXT)) = :txn_id
                ORDER BY ml.created_at DESC, ml.mobile_recharge_mock_wallet_ledger_ref_id DESC
                LIMIT 1
            """), {"txn_id": txn_id})
            row = mock_res.fetchone()
        if not row:
            raise HTTPException(
                status_code=http_status.HTTP_404_NOT_FOUND,
                detail={"success": False, "message": f"Transaction '{txn_id}' not found in records."}
            )

        d = dict(row._mapping)
        if not ctx.is_super_admin:
            dom_cmp_ref = getattr(domain_ctx, "cmp_ref_id", None) or ctx.company_ref_id
            row_cmp_ref = d.get("company_ref_id") or d.get("cmp_ref_id")
            if dom_cmp_ref is not None and row_cmp_ref is not None:
                if int(row_cmp_ref) != int(dom_cmp_ref):
                    raise HTTPException(status_code=http_status.HTTP_403_FORBIDDEN, detail="Forbidden: Transaction belongs to another company.")
            elif domain_ctx.company_id and d.get("company_id"):
                try:
                    same_comp = uuid.UUID(str(d.get("company_id"))) == uuid.UUID(str(domain_ctx.company_id))
                except Exception:
                    same_comp = str(d.get("company_id")) == str(domain_ctx.company_id)
                if not same_comp:
                    raise HTTPException(status_code=http_status.HTTP_403_FORBIDDEN, detail="Forbidden: Transaction belongs to another company.")
        dt_val = d.get("created_at")
        formatted_dt = dt_val.astimezone(IST).strftime("%d-%b-%Y %I:%M:%S %p") if isinstance(dt_val, datetime) else str(dt_val or "")

        # Fetch audit logs from transaction_audit_logs if present
        audit_rows = []
        if await _table_exists(db, "transaction_audit_logs"):
            audit_res = await db.execute(text("""
                SELECT action, previous_status, new_status, actor_type, actor_id, details, created_at
                FROM transaction_audit_logs
                WHERE transaction_reference = :txn_id OR transaction_reference = :ref_id
                ORDER BY created_at ASC
            """), {"txn_id": d.get("txn_id"), "ref_id": d.get("ref_id") or d.get("txn_id")})
            audit_rows = audit_res.fetchall()

        audit_trail = []
        if audit_rows:
            for idx, a in enumerate(audit_rows, start=1):
                ad = dict(a._mapping)
                a_dt = ad.get("created_at")
                a_dt_str = a_dt.astimezone(IST).strftime("%d-%b-%Y %I:%M:%S %p") if isinstance(a_dt, datetime) else str(a_dt or "")
                audit_trail.append({
                    "step": idx,
                    "action": ad.get("action") or "STATUS_CHANGE",
                    "status": ad.get("new_status") or "SUCCESS",
                    "description": f"Transitioned from {ad.get('previous_status') or 'START'} to {ad.get('new_status')}",
                    "timestamp": a_dt_str,
                    "actor": f"{ad.get('actor_type', 'SYSTEM')} ({ad.get('actor_id') or 'AUTO'})"
                })
        else:
            # Construct standard lifecycle from authoritative fields
            final_st = (d.get("status") or "SUCCESS").upper()
            amt_formatted = format_currency_val(d.get("amount"))
            entry_type = (d.get("entry_type") or "DEBIT").upper()
            
            audit_trail.append({
                "step": 1,
                "action": "TRANSACTION_CREATED",
                "status": "INITIATED",
                "description": f"Transaction {d.get('txn_id')} created for {d.get('service_name', 'SERVICE')}",
                "timestamp": formatted_dt,
                "actor": str(d.get("created_by") or "SYSTEM")
            })
            if entry_type == "DEBIT":
                audit_trail.append({
                    "step": 2,
                    "action": "WALLET_DEBITED",
                    "status": "PROCESSING",
                    "description": f"Wallet debited ₹{amt_formatted}. Balance: ₹{format_currency_val(d.get('balance_after'))}",
                    "timestamp": formatted_dt,
                    "actor": "TRANSACTION_ENGINE"
                })
            else:
                audit_trail.append({
                    "step": 2,
                    "action": "WALLET_CREDITED",
                    "status": "PROCESSING",
                    "description": f"Wallet credited ₹{amt_formatted}. Balance: ₹{format_currency_val(d.get('balance_after'))}",
                    "timestamp": formatted_dt,
                    "actor": "TRANSACTION_ENGINE"
                })
            
            if final_st == "SUCCESS":
                audit_trail.append({
                    "step": 3,
                    "action": "SERVICE_COMPLETED",
                    "status": "SUCCESS",
                    "description": f"Service executed successfully via {d.get('vendor_name', 'Provider')}",
                    "timestamp": formatted_dt,
                    "actor": "VENDOR_GATEWAY"
                })
            elif final_st == "REVERSED":
                audit_trail.append({
                    "step": 3,
                    "action": "SERVICE_FAILED",
                    "status": "FAILED",
                    "description": "Provider response failed",
                    "timestamp": formatted_dt,
                    "actor": "VENDOR_GATEWAY"
                })
                audit_trail.append({
                    "step": 4,
                    "action": "WALLET_REVERSED",
                    "status": "REVERSED",
                    "description": f"Automatic reversal completed for ₹{amt_formatted}",
                    "timestamp": formatted_dt,
                    "actor": "AUTO_REFUND_ENGINE"
                })

        raw_det_tid = str(d.get("txn_id") or "")
        orig_det_tid, _, det_rev_ref = resolve_original_txn_id(
            raw_det_tid,
            ref_id=str(d.get("ref_id") or ""),
            narration=d.get("narration"),
            entry_type=d.get("entry_type"),
            raw_service=d.get("service_name"),
            status=d.get("status"),
        )
        resolved_det_tid = orig_det_tid or raw_det_tid

        return {
            "success": True,
            "data": {
                "txn_id": resolved_det_tid,
                "original_txn_id": resolved_det_tid,
                "reversal_reference": det_rev_ref,
                "ref_id": d.get("ref_id") or "—",
                "service_name": (d.get("service_name") or "SERVICE").upper(),
                "transaction_source": d.get("service_name") or "SERVICE",
                "entry_type": (d.get("entry_type") or "DEBIT").upper(),
                "amount": format_currency_val(d.get("amount")),
                "balance_before": format_currency_val(d.get("balance_before")),
                "balance_after": format_currency_val(d.get("balance_after")),
                "status": (d.get("status") or "SUCCESS").upper(),
                "narration": d.get("narration") or "—",
                "date_time": formatted_dt,
                "created_at": formatted_dt,
                "created_by": str(d.get("created_by") or "SYSTEM"),
                "company_name": d.get("company_name") or domain_ctx.company_name or "",
                "company_code": d.get("company_code") or domain_ctx.company_code or "",
                "user_name": d.get("retailer_name") or d.get("store_name") or d.get("owner_name") or "Retailer",
                "user_code": d.get("retailer_code") or "—",
                "user_mobile": "—",
                "user_type": (d.get("user_type") or "RETAILER").upper(),
                "vendor_name": d.get("vendor_name") or "Commercial Bank",
                "vendor_reference": d.get("ref_id") or "—",
                "service_reference": d.get("ref_id") or d.get("txn_id") or "—",
                "wallet_type": (d.get("wallet_type") or "MAIN").upper(),
                "is_mock": str(d.get("wallet_type") or "").upper() == "TEST_WALLET",
                "audit_trail": audit_trail
            }
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error loading transaction details for {txn_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"success": False, "message": f"Failed to load transaction details: {str(e)}"}
        )
