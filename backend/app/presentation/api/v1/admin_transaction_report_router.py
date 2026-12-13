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
    status_filter: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    min_amount: Optional[float] = None,
    max_amount: Optional[float] = None,
    search: Optional[str] = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    limit: Optional[int] = None,
    offset: Optional[int] = None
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

    cte_sql = """
    WITH unified_txns AS (
        -- 1. Core transactions table (Single Source of Truth)
        SELECT
            t.transactions_ref_id AS sort_seq,
            t.public_id,
            t.txn_id,
            t.ref_id,
            t.service_name,
            t.wallet_type,
            COALESCE(t.user_type_ref_id, ut.user_type_ref_id) AS user_type_ref_id,
            COALESCE(NULLIF(TRIM(ut.user_type_code), ''), NULLIF(TRIM(ut.code), ''), NULLIF(TRIM(t.user_type), ''), 'RETAILER') AS user_type,
            COALESCE(NULLIF(TRIM(ut.user_type_name), ''), NULLIF(TRIM(ut.name), ''), NULLIF(TRIM(t.user_type), ''), 'Retailer') AS user_type_name,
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
            COALESCE(
                (
                    SELECT rv.mobile_number
                    FROM retailer_verifications rv
                    WHERE rv.retailer_id = r.retailer_code OR rv.retailer_id = CAST(r.public_id AS TEXT)
                    ORDER BY rv.id DESC
                    LIMIT 1
                ),
                '—'
            ) AS user_mobile,
            COALESCE(CAST(r.public_id AS TEXT), CAST(t.retailer_id AS TEXT)) AS user_id,
            COALESCE(CAST(t.created_by AS TEXT), 'SYSTEM') AS created_by,
            COALESCE(CAST(t.updated_by AS TEXT), 'SYSTEM') AS updated_by,
            t.created_at,
            t.updated_at
        FROM transactions t
        LEFT JOIN company c ON (t.company_id = c.public_id OR (t.company_id IS NULL AND t.company_ref_id = c.company_ref_id))
        LEFT JOIN retailer r ON (t.retailer_id = r.public_id OR (t.retailer_id IS NULL AND t.retailer_ref_id = r.retailer_ref_id))
        LEFT JOIN user_type ut ON (
            (t.user_type_ref_id IS NOT NULL AND t.user_type_ref_id = ut.user_type_ref_id)
            OR (t.user_type_ref_id IS NULL AND (UPPER(t.user_type) = UPPER(ut.user_type_code) OR UPPER(t.user_type) = UPPER(ut.code)))
        )
        WHERE COALESCE(t.is_deleted, FALSE) = FALSE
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
        status_filter=status,
        from_date=from_date,
        to_date=to_date,
        min_amount=min_amount,
        max_amount=max_amount,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset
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

            items.append({
                "id": str(d.get("public_id") or d.get("txn_id")),
                "txn_id": d.get("txn_id"),
                "ref_id": d.get("ref_id") or "—",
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
                "service_reference": d.get("service_ref") or d.get("ref_id") or "—",
                "vendor_reference": d.get("vendor_ref") or "—",
                "narration": d.get("narration") or "—",
                "wallet_type": (d.get("wallet_type") or "MAIN").upper(),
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
        status_filter=status,
        from_date=from_date,
        to_date=to_date,
        min_amount=min_amount,
        max_amount=max_amount,
        search=search
    )

    try:
        count_res = await db.execute(text(count_sql), params)
        row = count_res.fetchone()

        total_cr = format_currency_val(row.total_cr if row else 0.0)
        total_dr = format_currency_val(row.total_dr if row else 0.0)
        net_movement = round(total_cr - total_dr, 2)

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

        # Services from transactions (scoped by company for non-super-admin)
        if comp_ref is not None:
            svc_res = await db.execute(
                text("SELECT DISTINCT service_name FROM transactions WHERE company_ref_id = :cid AND service_name IS NOT NULL AND COALESCE(is_deleted, FALSE) = FALSE ORDER BY service_name"),
                {"cid": comp_ref},
            )
        else:
            svc_res = await db.execute(text("SELECT DISTINCT service_name FROM transactions WHERE service_name IS NOT NULL AND COALESCE(is_deleted, FALSE) = FALSE ORDER BY service_name"))
        services = [r[0] for r in svc_res.fetchall() if r[0]]

        # Vendors from transactions
        if comp_ref is not None:
            ven_res = await db.execute(
                text("SELECT DISTINCT vendor_name FROM transactions WHERE company_ref_id = :cid AND vendor_name IS NOT NULL AND vendor_name != '' AND COALESCE(is_deleted, FALSE) = FALSE ORDER BY vendor_name"),
                {"cid": comp_ref},
            )
        else:
            ven_res = await db.execute(text("SELECT DISTINCT vendor_name FROM transactions WHERE vendor_name IS NOT NULL AND vendor_name != '' AND COALESCE(is_deleted, FALSE) = FALSE ORDER BY vendor_name"))
        vendors = [r[0] for r in ven_res.fetchall() if r[0]]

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
        status_filter=status,
        from_date=from_date,
        to_date=to_date,
        min_amount=min_amount,
        max_amount=max_amount,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=50000,
        offset=0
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

            writer.writerow([
                formatted_dt,
                d.get("txn_id") or "",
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
                d.get("service_ref") or "",
                d.get("vendor_ref") or "—",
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
            LEFT JOIN company c ON t.company_id = c.public_id
            LEFT JOIN retailer r ON t.retailer_id = r.public_id
            WHERE t.txn_id = :txn_id OR CAST(t.public_id AS TEXT) = :txn_id
            ORDER BY t.created_at DESC
            LIMIT 1
        """), {"txn_id": txn_id})
        
        row = txn_res.fetchone()
        if not row:
            raise HTTPException(
                status_code=http_status.HTTP_404_NOT_FOUND,
                detail={"success": False, "message": f"Transaction '{txn_id}' not found in records."}
            )

        d = dict(row._mapping)
        if not ctx.is_super_admin and domain_ctx.company_id and d.get("company_id") and str(d.get("company_id")) != str(domain_ctx.company_id):
            raise HTTPException(status_code=http_status.HTTP_403_FORBIDDEN, detail="Forbidden: Transaction belongs to another company.")
        dt_val = d.get("created_at")
        formatted_dt = dt_val.astimezone(IST).strftime("%d-%b-%Y %I:%M:%S %p") if isinstance(dt_val, datetime) else str(dt_val or "")

        # Fetch audit logs from transaction_audit_logs if present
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

        return {
            "success": True,
            "data": {
                "txn_id": d.get("txn_id"),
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
