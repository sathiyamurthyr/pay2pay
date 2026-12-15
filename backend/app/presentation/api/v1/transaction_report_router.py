"""
Pay2Pay General Financial Transaction Report REST API
Authoritative, Role-Based, Append-Only Ledger Reporting Engine

Endpoints:
- GET /api/v1/transactions/report (Main Transaction Report API)
- GET /transactions/report
- GET /api/transactions/report

Features:
- Live database queries directly against normalized `transactions` ledger table
- 16-Column strict report contract (Txn ID, Ref ID, Service, Wallet, Entry, Amount, Opening Bal, Closing Bal, Description, Date & Time, Status, Company, Retailer, Distributor, SD, RM)
- Role-based scoping: ADMIN (All), RETAILER (Own), RM (Mapped Retailers), CRM (Scoped Companies), DISTRIBUTOR, SD
- Component ledger rows preservation (Atomic lines: Payout Amount, Payout Charge, GST)
- Server-side date filtering (Default: TODAY in IST), status, service, wallet, entry_type, search, sorting & pagination
- Complete error validation (400 for INVALID_USER_TYPE, INVALID_DATE, INVALID_STATUS, etc., 401 for UNAUTHORIZED)
"""

import re
import json
import math
import uuid
import logging
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, date, timezone, timedelta
from typing import Optional, List, Dict, Any, Union, Tuple
from fastapi import APIRouter, Depends, Query, HTTPException, status, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_access_token
from app.core.company_resolver import resolve_request_company_ref, get_company_preset
from app.application.user_type_service import UserTypeService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/transactions", tags=["Transaction Report"])

IST = timezone(timedelta(hours=5, minutes=30))


def round_curr(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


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
    Never trusts user_type_ref_id supplied by frontend for authorization.
    """
    token = None
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = (
            request.cookies.get("p2p_access_token") or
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
        try:
            import jwt
            from app.core.config import settings
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        except Exception:
            payload = None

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
        try:
            rm_q = await db.execute(text("""
                SELECT id, public_id 
                FROM public.regional_manager 
                WHERE public_id::text = :sub OR mobile = :sub OR email = :sub
                LIMIT 1;
            """), {"sub": sub_str})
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

    try:
        ret_q = await db.execute(text("""
            SELECT r.retailer_ref_id, r.public_id, r.tenant_ref_id, r.company_ref_id, r.regional_manager_ref_id 
            FROM public.retailer r
            LEFT JOIN public.retailer_contact rc ON rc.retailer_id = r.public_id
            LEFT JOIN public.auth_users au ON (au.user_id = r.public_id OR au.mobile_number = rc.mobile)
            LEFT JOIN public.registration_drafts rd ON (rd.mobile_number = rc.mobile OR rd.mobile_number = au.mobile_number)
            WHERE r.public_id::text = CAST(:sub AS VARCHAR) 
               OR r.retailer_code = CAST(:sub AS VARCHAR)
               OR au.public_id::text = CAST(:sub AS VARCHAR)
               OR au.user_id::text = CAST(:sub AS VARCHAR)
               OR rd.registration_id = CAST(:sub AS VARCHAR)
               OR (CAST(:ret_code AS VARCHAR) IS NOT NULL AND r.retailer_code = CAST(:ret_code AS VARCHAR))
               OR (CAST(:ret_id AS VARCHAR) IS NOT NULL AND (r.public_id::text = CAST(:ret_id AS VARCHAR) OR rd.registration_id = CAST(:ret_id AS VARCHAR)))
               OR (CAST(:mobile AS VARCHAR) IS NOT NULL AND (rc.mobile = CAST(:mobile AS VARCHAR) OR rc.mobile = '91' || CAST(:mobile AS VARCHAR) OR rc.mobile = '+91' || CAST(:mobile AS VARCHAR)))
            ORDER BY (CASE WHEN r.status = 'ACTIVE' THEN 1 ELSE 2 END), r.is_active DESC
            LIMIT 1;
        """), {
            "sub": str(sub_str) if sub_str else "",
            "ret_code": str(ret_code_claim) if ret_code_claim else None,
            "ret_id": str(ret_id_claim) if ret_id_claim else None,
            "mobile": str(mobile_claim) if mobile_claim else None
        })
        ret_row = ret_q.fetchone()

        if not ret_row:
            # Fallback for single active retailer on domain company
            dom_comp_ref = resolve_request_company_ref(request) or ctx.company_ref_id
            if dom_comp_ref:
                comp_q = await db.execute(text("""
                    SELECT retailer_ref_id, public_id, tenant_ref_id, company_ref_id, regional_manager_ref_id
                    FROM public.retailer
                    WHERE company_ref_id = :comp_id AND is_active = TRUE AND status = 'ACTIVE'
                    ORDER BY retailer_ref_id ASC
                """), {"comp_id": int(dom_comp_ref)})
                comp_rows = comp_q.fetchall()
                if len(comp_rows) == 1:
                    ret_row = comp_rows[0]

        if ret_row:
            ctx.user_type = "RETAILER"
            ctx.user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, "RETAILER")
            if not ctx.retailer_ref_id:
                ctx.retailer_ref_id = ret_row[0]
            ctx.retailer_id = ret_row[1]
            if not ctx.tenant_ref_id:
                ctx.tenant_ref_id = ret_row[2]
            if not ctx.company_ref_id:
                ctx.company_ref_id = ret_row[3]
            ctx.regional_manager_ref_id = ret_row[4]
            dom_comp = resolve_request_company_ref(request)
            if dom_comp and ctx.company_ref_id and int(dom_comp) != int(ctx.company_ref_id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={"success": False, "error_code": "FORBIDDEN", "message": "Access denied: Authenticated company does not match active domain."}
                )
            return ctx
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Error resolving retailer context: {e}")

    dom_comp = resolve_request_company_ref(request)
    if dom_comp and ctx.company_ref_id and int(dom_comp) != int(ctx.company_ref_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"success": False, "error_code": "FORBIDDEN", "message": "Access denied: Authenticated company does not match active domain."}
        )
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


class TransactionReportItem(BaseModel):
    txn_id: str
    ref_id: str
    service: str
    wallet: str
    entry: str
    amount: float
    opening_bal: float
    closing_bal: float
    description: str
    date_time: str
    status: str
    company: str
    retailer: str
    distributor: str
    sd: str
    rm: str
    user_ref_id: Optional[int] = None
    user_type_ref_id: Optional[int] = None


class TransactionReportResponse(BaseModel):
    success: bool
    message: str
    data: List[TransactionReportItem]
    pagination: PaginationMeta


# ==============================================================================
# PARAMETER VALIDATION
# ==============================================================================

def validate_transaction_report_params(
    page: int,
    limit: int,
    from_date: Optional[str],
    to_date: Optional[str],
    service_filter: Optional[str],
    entry_filter: Optional[str],
    status_filter: Optional[str],
    wallet_filter: Optional[str],
    sort_by: Optional[str],
    sort_order: Optional[str]
) -> Tuple[Optional[datetime], Optional[datetime], str, str]:
    """
    Validates query parameters for Transaction Report API.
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

    # Date validation: If empty, None, or 'ALL', leave start_dt / end_dt as None (returns all records)
    if from_date and from_date.strip() and from_date.strip().upper() not in ("ALL", "NONE", "NULL", "UNDEFINED"):
        try:
            start_dt = datetime.strptime(from_date.strip(), "%Y-%m-%d").replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"success": False, "error_code": "INVALID_DATE", "message": "Invalid from_date. Expected format: YYYY-MM-DD"}
            )

    if to_date and to_date.strip() and to_date.strip().upper() not in ("ALL", "NONE", "NULL", "UNDEFINED"):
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

    # Entry Type Validation
    if entry_filter and entry_filter.strip().upper() not in ("ALL", "CREDIT", "DEBIT", "CR", "DR"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "error_code": "INVALID_ENTRY_TYPE", "message": f"Invalid entry_type: '{entry_filter}'. Allowed values: CREDIT, DEBIT, ALL"}
        )

    # Status Validation
    if status_filter and status_filter.strip().upper() not in ("ALL", "SUCCESS", "PENDING", "FAILED", "REVERSED", "SETTLED", "COMPLETED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "error_code": "INVALID_STATUS", "message": f"Invalid status: '{status_filter}'. Allowed values: SUCCESS, PENDING, FAILED, REVERSED, ALL"}
        )

    # Sort validation whitelist
    sort_map = {
        "date_time": "t.created_at",
        "date": "t.created_at",
        "time": "t.created_at",
        "datetime": "t.created_at",
        "created_at": "t.created_at",
        "amount": "t.amount",
        "opening_bal": "t.balance_before",
        "closing_bal": "t.balance_after",
        "status": "t.status",
        "txn_id": "t.txn_id",
        "ref_id": "t.ref_id",
        "service": "t.service_name",
        "entry": "t.entry_type",
        "retailer": "COALESCE(t.retailer_name, ret.legal_name, ret.owner_name)",
        "company": "COALESCE(comp.company_name, comp.legal_name)"
    }
    validated_sort = sort_map.get((sort_by or "").lower().strip(), "t.created_at")
    validated_order = "ASC" if (sort_order or "").lower().strip() == "asc" else "DESC"

    return start_dt, end_dt, validated_sort, validated_order


# ==============================================================================
# TRANSACTION REPORT ENDPOINTS
# ==============================================================================

@router.get(
    "/report",
    summary="Get Pay2Pay Transaction Report",
    description="Authoritative, 16-column General Financial Transaction Report API supporting ADMIN, RETAILER, RM, CRM, DISTRIBUTOR, SD."
)
@router.get("/transactions/report", include_in_schema=False)
async def get_transaction_report(
    request: Request,
    page: int = Query(1, description="Page number (default: 1)"),
    limit: int = Query(25, description="Page size limit (default: 25, max: 100)"),
    from_date: Optional[str] = Query(None, description="Start date (YYYY-MM-DD), default: TODAY"),
    to_date: Optional[str] = Query(None, description="End date (YYYY-MM-DD), default: TODAY"),
    service: Optional[str] = Query(None, description="Service filter (PAYOUT, DMT, AEPS, RECHARGE, ALL)"),
    entry_type: Optional[str] = Query(None, description="Entry type filter (CREDIT, DEBIT, ALL)"),
    entry: Optional[str] = Query(None, description="Alias for entry_type filter (CREDIT, DEBIT, ALL)"),
    status: Optional[str] = Query(None, description="Status filter (SUCCESS, PENDING, FAILED, REVERSED, ALL)"),
    wallet: Optional[str] = Query(None, description="Wallet filter (MAIN, COMMISSION, SETTLEMENT, ALL)"),
    user_type: Optional[str] = Query(None, description="User type filter (ADMIN, RETAILER, DISTRIBUTOR, SD, CRM, RM, ALL)"),
    user_type_ref_id: Optional[int] = Query(None, description="User type ref ID (1=ADMIN, 2=RETAILER, 3=DISTRIBUTOR, 4=SD, 5=CRM, 6=RM)"),
    user_ref_id: Optional[int] = Query(None, description="Optional user_ref_id filter (for Admin / CRM / RM)"),
    retailer_ref_id: Optional[int] = Query(None, description="Optional retailer_ref_id alias for user_ref_id (for Admin / CRM / RM)"),
    search: Optional[str] = Query(None, description="Search term for Txn ID, Ref ID, Service, Retailer, Description"),
    sort_by: Optional[str] = Query("date_time", description="Sort by field (default: date_time)"),
    sort_order: Optional[str] = Query("DESC", description="Sort direction (ASC, DESC)"),
    db: AsyncSession = Depends(get_db)
):
    # 1. Resolve Auth & Scopes (Never trust client-supplied IDs for authorization)
    auth_ctx = await resolve_auth_context(request, db)

    # 2. Validate Inputs
    eff_entry = entry_type if (entry_type is not None and entry_type.strip() != "") else entry
    start_dt, end_dt, sort_col, sort_dir = validate_transaction_report_params(
        page=page,
        limit=limit,
        from_date=from_date,
        to_date=to_date,
        service_filter=service,
        entry_filter=eff_entry,
        status_filter=status,
        wallet_filter=wallet,
        sort_by=sort_by,
        sort_order=sort_order
    )

    # 3. Validate user_type and user_type_ref_id query parameter if provided
    query_user_type_ref_id: Optional[int] = user_type_ref_id
    query_user_type_code: Optional[str] = None
    if user_type is not None and str(user_type).strip() != "":
        validated_ut = UserTypeService.validate_user_type(user_type, allow_all=True)
        if validated_ut != "ALL":
            query_user_type_code = validated_ut
            if query_user_type_ref_id is None:
                query_user_type_ref_id = await UserTypeService.get_user_type_ref_id(db, validated_ut)
    elif user_type_ref_id is not None:
        query_user_type_ref_id = int(user_type_ref_id)
        query_user_type_code = await UserTypeService.get_user_type_code(db, query_user_type_ref_id)

    # For non-admin users, restrict to their authorized user_type_ref_id
    effective_user_type_ref_id = query_user_type_ref_id
    effective_user_type_code = query_user_type_code

    if auth_ctx.user_type == "RETAILER":
        effective_user_type_ref_id = 2  # RETAILER
        effective_user_type_code = "RETAILER"
    elif auth_ctx.user_type == "DISTRIBUTOR":
        effective_user_type_ref_id = 3  # DISTRIBUTOR
        effective_user_type_code = "DISTRIBUTOR"
    elif auth_ctx.user_type == "SD":
        effective_user_type_ref_id = 4  # SD
        effective_user_type_code = "SD"
    elif auth_ctx.user_type == "RM":
        pass

    # 4. Execute Authoritative PostgreSQL Stored Function
    tenant_ref_id = auth_ctx.tenant_ref_id or 1
    company_ref_id = auth_ctx.company_ref_id
    
    # Resolve effective user/retailer scoping
    effective_user_ref_id = auth_ctx.retailer_ref_id
    if auth_ctx.user_type in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "CRM", "RM"):
        if user_ref_id is not None:
            effective_user_ref_id = user_ref_id
        elif retailer_ref_id is not None:
            effective_user_ref_id = retailer_ref_id
    elif auth_ctx.user_type == "RETAILER":
        # Strict Retailer isolation: Lock to authenticated retailer only, prevent any unmapped fallback
        if effective_user_ref_id is None:
            effective_user_ref_id = -1
    elif auth_ctx.user_type == "DISTRIBUTOR":
        effective_user_ref_id = auth_ctx.distributor_ref_id or -1
    elif auth_ctx.user_type == "SD":
        effective_user_ref_id = auth_ctx.super_distributor_ref_id or -1

    # Company scoping:
    # Only enforce company_ref_id if explicitly requested in query parameters OR for company-admin roles.
    # For a RETAILER, their transactions belong to them across all company IDs (e.g. payout vs recharge vs topup) - do NOT filter out retailer's own transactions by company.
    effective_company_ref_id = None
    if request.query_params.get("company_ref_id"):
        try:
            effective_company_ref_id = int(request.query_params["company_ref_id"])
        except (ValueError, TypeError):
            pass
    elif auth_ctx.user_type not in ("RETAILER", "DISTRIBUTOR", "SD"):
        effective_company_ref_id = company_ref_id

    rm_ref_id = auth_ctx.regional_manager_ref_id

    # Dynamic Count & Summary Query
    where_clauses = [
        "COALESCE(t.tenant_ref_id, ret.tenant_ref_id, 1) = :tenant_ref_id",
        "(t.is_deleted IS NULL OR t.is_deleted = FALSE)",
        "(t.is_active IS NULL OR t.is_active = TRUE)"
    ]
    count_params: Dict[str, Any] = {
        "tenant_ref_id": tenant_ref_id,
    }

    if start_dt is not None:
        where_clauses.append("t.created_at >= :start_dt")
        count_params["start_dt"] = start_dt

    if end_dt is not None:
        where_clauses.append("t.created_at <= :end_dt")
        count_params["end_dt"] = end_dt

    if effective_company_ref_id is not None:
        where_clauses.append("COALESCE(t.company_ref_id, ret.company_ref_id, 1) = :company_ref_id")
        count_params["company_ref_id"] = effective_company_ref_id

    if effective_user_ref_id is not None:
        if auth_ctx.user_type == "RETAILER":
            where_clauses.append("(t.user_ref_id = :user_ref_id AND t.user_type_ref_id = 2)")
            count_params["user_ref_id"] = effective_user_ref_id
        else:
            where_clauses.append("t.user_ref_id = :user_ref_id")
            count_params["user_ref_id"] = effective_user_ref_id

    if rm_ref_id is not None:
        where_clauses.append("COALESCE(t.regional_manager_ref_id, ret.regional_manager_ref_id) = :rm_ref_id")
        count_params["rm_ref_id"] = rm_ref_id

    if auth_ctx.user_type != "RETAILER":
        if effective_user_type_ref_id is not None:
            where_clauses.append("t.user_type_ref_id = :user_type_ref_id")
            count_params["user_type_ref_id"] = effective_user_type_ref_id
        elif effective_user_type_code is not None:
            where_clauses.append("UPPER(COALESCE(t.user_type, 'RETAILER')) = :user_type_val")
            count_params["user_type_val"] = effective_user_type_code.upper()

    if service and service.strip().upper() != "ALL":
        svc_up = service.strip().upper()
        if svc_up == "RECHARGE":
            where_clauses.append(
                "(UPPER(t.service_name) IN ('RECHARGE', 'MOBILE_PREPAID_RECHARGE', 'MOBILE_POSTPAID_BILL', 'MOBILE_PREPAID', 'MOBILE_POSTPAID') "
                "OR (UPPER(t.service_name) = 'REFUND' AND (t.txn_id ILIKE '%MR%' OR t.ref_id ILIKE 'MR%' OR t.narration ILIKE '%Mobile%')))"
            )
        elif svc_up == "BBPS":
            where_clauses.append(
                "(UPPER(t.service_name) IN ('BBPS', 'BBPS_CC_BILL_PAY') OR t.txn_id ILIKE 'N4YUTL%' OR t.txn_id ILIKE 'N4YCC%')"
            )
        elif svc_up == "PAYOUT_REVERSAL":
            where_clauses.append(
                "((UPPER(t.service_name) = 'PAYOUT' AND UPPER(t.entry_type) IN ('CREDIT', 'CR')) OR UPPER(t.service_name) = 'PAYOUT_REVERSAL')"
            )
        else:
            where_clauses.append("UPPER(t.service_name) = :service_val")
            count_params["service_val"] = svc_up

    if wallet and wallet.strip().upper() != "ALL":
        where_clauses.append("UPPER(COALESCE(t.wallet_type, 'MAIN')) = :wallet_val")
        count_params["wallet_val"] = wallet.strip().upper()

    if eff_entry and eff_entry.strip().upper() != "ALL":
        entry_val = eff_entry.strip().upper()
        if entry_val in ("CR", "CREDIT"):
            where_clauses.append("UPPER(t.entry_type) IN ('CREDIT', 'CR')")
        elif entry_val in ("DR", "DEBIT"):
            where_clauses.append("UPPER(t.entry_type) IN ('DEBIT', 'DR')")
        else:
            where_clauses.append("UPPER(t.entry_type) = :entry_val")
            count_params["entry_val"] = entry_val

    if status and status.strip().upper() != "ALL":
        where_clauses.append("UPPER(t.status) = :status_val")
        count_params["status_val"] = status.strip().upper()

    if search and search.strip():
        where_clauses.append("""(
            t.txn_id ILIKE :search_val OR
            t.ref_id ILIKE :search_val OR
            t.service_name ILIKE :search_val OR
            t.narration ILIKE :search_val OR
            t.retailer_name ILIKE :search_val OR
            ret.store_name ILIKE :search_val OR
            ret.legal_name ILIKE :search_val OR
            c.company_name ILIKE :search_val
        )""")
        count_params["search_val"] = f"%{search.strip()}%"

    summary_sql = f"""
    SELECT 
        COUNT(*) AS total_transactions,
        COALESCE(SUM(CASE WHEN UPPER(t.status) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN t.amount ELSE 0.0 END), 0.0) AS total_volume,
        COALESCE(SUM(CASE WHEN UPPER(t.status) IN ('SUCCESS', 'COMPLETED', 'SETTLED') AND UPPER(t.entry_type) IN ('CREDIT', 'CR') THEN t.amount ELSE 0.0 END), 0.0) AS total_credit,
        COALESCE(SUM(CASE WHEN UPPER(t.status) IN ('SUCCESS', 'COMPLETED', 'SETTLED') AND UPPER(t.entry_type) IN ('DEBIT', 'DR') THEN t.amount ELSE 0.0 END), 0.0) AS total_debit,
        COALESCE(SUM(CASE WHEN UPPER(t.status) IN ('SUCCESS', 'COMPLETED', 'SETTLED') THEN 1 ELSE 0 END), 0) AS successful_transactions,
        COALESCE(SUM(CASE WHEN UPPER(t.status) IN ('PENDING', 'PROCESSING', 'INITIATED') THEN 1 ELSE 0 END), 0) AS pending_transactions,
        COALESCE(SUM(CASE WHEN UPPER(t.status) IN ('FAILED', 'REJECTED', 'TIMEOUT') THEN 1 ELSE 0 END), 0) AS failed_transactions,
        COALESCE(SUM(CASE WHEN UPPER(t.status) IN ('REVERSED', 'REFUNDED') THEN 1 ELSE 0 END), 0) AS reversed_transactions
    FROM public.transactions t
    LEFT JOIN public.retailer ret ON (ret.retailer_ref_id = t.user_ref_id AND t.user_type_ref_id = 2)
    LEFT JOIN public.company c ON c.company_ref_id = COALESCE(t.company_ref_id, ret.company_ref_id)
    WHERE {" AND ".join(where_clauses)};
    """

    summary_res = await db.execute(text(summary_sql), count_params)
    summary_row = summary_res.fetchone()
    total_records = int(summary_row[0] if summary_row else 0)
    total_pages = math.ceil(total_records / limit) if total_records > 0 else 0
    succ_txns = int(summary_row[4] if summary_row else 0)
    succ_rate = round((succ_txns / total_records * 100), 1) if total_records > 0 else 0.0

    summary_data = {
        "total_transactions": total_records,
        "total_volume": round_curr(summary_row[1] if summary_row else 0),
        "total_credit": round_curr(summary_row[2] if summary_row else 0),
        "total_debit": round_curr(summary_row[3] if summary_row else 0),
        "successful_transactions": succ_txns,
        "pending_transactions": int(summary_row[5] if summary_row else 0),
        "failed_transactions": int(summary_row[6] if summary_row else 0),
        "reversed_transactions": int(summary_row[7] if summary_row else 0),
        "success_rate": succ_rate,
    }

    if total_records == 0:
        return {
            "success": True,
            "message": "No transactions found",
            "data": [],
            "summary": summary_data,
            "pagination": {
                "page": page,
                "limit": limit,
                "total_records": 0,
                "total_pages": 0
            }
        }

    now_ist = datetime.now(IST)
    sp_from_date = start_dt.astimezone(IST).date() if start_dt is not None else date(2000, 1, 1)
    sp_to_date = end_dt.astimezone(IST).date() if end_dt is not None else (now_ist.date() + timedelta(days=1))

    sp_params = {
        "tenant_ref_id": tenant_ref_id,
        "company_ref_id": effective_company_ref_id,
        "user_ref_id": effective_user_ref_id,
        "rm_ref_id": rm_ref_id,
        "user_type_ref_id": 2 if auth_ctx.user_type == "RETAILER" else effective_user_type_ref_id,
        "user_type": effective_user_type_code,
        "from_date": sp_from_date,
        "to_date": sp_to_date,
        "service": service.strip().upper() if service and service.strip().upper() != "ALL" else None,
        "wallet": wallet.strip().upper() if wallet and wallet.strip().upper() != "ALL" else None,
        "entry": eff_entry.strip().upper() if eff_entry and eff_entry.strip().upper() != "ALL" else None,
        "status": status.strip().upper() if status and status.strip().upper() != "ALL" else None,
        "search": search.strip() if search and search.strip() else None,
        "page": page,
        "limit": limit
    }

    select_sp_sql = """
    SELECT * FROM public.get_transactions_report(
        p_tenant_ref_id := CAST(:tenant_ref_id AS BIGINT),
        p_company_ref_id := CAST(:company_ref_id AS BIGINT),
        p_user_ref_id := CAST(:user_ref_id AS BIGINT),
        p_rm_ref_id := CAST(:rm_ref_id AS BIGINT),
        p_user_type_ref_id := CAST(:user_type_ref_id AS BIGINT),
        p_user_type := CAST(:user_type AS VARCHAR),
        p_from_date := CAST(:from_date AS DATE),
        p_to_date := CAST(:to_date AS DATE),
        p_service := CAST(:service AS VARCHAR),
        p_wallet := CAST(:wallet AS VARCHAR),
        p_entry := CAST(:entry AS VARCHAR),
        p_status := CAST(:status AS VARCHAR),
        p_search := CAST(:search AS VARCHAR),
        p_page := CAST(:page AS INTEGER),
        p_limit := CAST(:limit AS INTEGER)
    );
    """

    rows_res = await db.execute(text(select_sp_sql), sp_params)
    rows = rows_res.fetchall()

    # 5. Format Output (16 Columns in strict order + dynamic user identifiers)
    output_items: List[Dict[str, Any]] = []
    for r in rows:
        m = dict(r._mapping)
        dt = m.get("date_time")
        if isinstance(dt, datetime):
            dt_ist = dt.astimezone(IST)
            formatted_dt = dt_ist.isoformat()
        else:
            formatted_dt = str(dt) if dt else ""

        entry_val = (m.get("entry") or "DEBIT").upper()
        is_credit = entry_val in ("CREDIT", "CR")
        amt_val = round_curr(m.get("amount"))
        op_bal_val = round_curr(m.get("opening_bal"))
        cl_bal_val = round_curr(m.get("closing_bal"))

        raw_svc = m.get("service") or "PAYOUT"
        raw_txn_id = m.get("txn_id") or ""
        raw_ref_id = m.get("ref_id") or ""
        raw_desc = m.get("description") or ""
        row_status = (m.get("status") or "SUCCESS").upper()
        orig_txn_id, is_rev_row, rev_ref_val = resolve_original_txn_id(
            raw_txn_id,
            ref_id=raw_ref_id,
            narration=raw_desc,
            entry_type=entry_val,
            raw_service=raw_svc,
            status=row_status,
        )
        svc_display = standardize_service_name(
            raw_svc,
            entry_type=entry_val,
            narration=raw_desc,
            status=row_status,
            txn_id=raw_txn_id,
            ref_id=raw_ref_id,
        )
        enriched_desc = enrich_ledger_description(
            raw_desc,
            raw_service=raw_svc,
            service_display=svc_display,
            entry_type=entry_val,
            orig_txn_id=orig_txn_id,
            ref_id=raw_ref_id,
            is_reversal=is_rev_row,
        )
        comp_label = classify_ledger_component(
            raw_desc,
            entry_type=entry_val,
            raw_service=raw_svc,
            is_reversal=is_rev_row,
        )
        is_report_admin_or_crm = (
            auth_ctx.user_type in ["ADMIN", "SUPER_ADMIN", "CRM"]
            or any(r in ["ADMIN", "SUPER_ADMIN", "CRM"] for r in (auth_ctx.roles or []))
        )
        if not is_report_admin_or_crm:
            enriched_desc = sanitize_vendor_text_for_retailer(enriched_desc)

        item = {
            "txn_id": orig_txn_id,
            "original_txn_id": orig_txn_id,
            "ledger_txn_id": raw_txn_id,
            "ref_id": rev_ref_val or raw_ref_id or orig_txn_id,
            "service": svc_display,
            "raw_service": raw_svc,
            "service_display": svc_display,
            "is_reversal": is_rev_row,
            "component": comp_label,
            "wallet": m.get("wallet") or "MAIN",
            "entry": entry_val,
            "entry_type": entry_val,
            "cr_dr": "CR" if is_credit else "DR",
            "type": entry_val,
            "cr": amt_val if is_credit else 0.0,
            "dr": 0.0 if is_credit else amt_val,
            "cr_amt": amt_val if is_credit else 0.0,
            "dr_amt": 0.0 if is_credit else amt_val,
            "amount": amt_val,
            "opening_bal": op_bal_val,
            "closing_bal": cl_bal_val,
            "description": enriched_desc,
            "date_time": formatted_dt,
            "status": (m.get("status") or "SUCCESS").upper(),
            "company": m.get("company") or "",
            "retailer": m.get("retailer") or "Retailer",
            "distributor": m.get("distributor") or "",
            "sd": m.get("sd") or "",
            "rm": m.get("rm") or "",
            "user_ref_id": m.get("user_ref_id"),
            "user_type_ref_id": m.get("user_type_ref_id")
        }
        output_items.append(item)

    return {
        "success": True,
        "message": "Transaction report retrieved successfully",
        "data": output_items,
        "summary": summary_data,
        "pagination": {
            "page": page,
            "limit": limit,
            "total_records": total_records,
            "total_pages": total_pages
        }
    }


# ==============================================================================
# DYNAMIC TRANSACTION DETAILS / VIEW REPORT API
# GET /api/v1/transactions/{txn_id}
# ==============================================================================

# SENSITIVE KEYS & SANITIZATION
SENSITIVE_KEYS = {
    "password", "secret", "token", "access_token", "refresh_token",
    "api_key", "apikey", "key", "authorization", "auth", "client_secret",
    "private_key", "mpin", "mpin_hash", "otp", "salt", "signature"
}

from app.application.ledger_standardization import (
    classify_ledger_component,
    enrich_ledger_description,
    resolve_original_txn_id,
    sanitize_customer_recharge_message,
    sanitize_vendor_text_for_retailer,
    standardize_service_name,
    strip_ledger_prefix,
)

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


def format_masked_acc(acc_val: Any) -> str:
    if not acc_val:
        return "Not Available"
    s = str(acc_val).strip()
    if len(s) <= 4:
        return "XXXXXX" + s
    return "XXXXXX" + s[-4:]


def mask_account(acc: Any) -> Optional[str]:
    if not acc:
        return None
    return str(acc).strip()


def mask_aadhaar(aadhaar: Any) -> Optional[str]:
    if not aadhaar:
        return None
    aad_str = str(aadhaar).strip().replace(" ", "").replace("-", "")
    if len(aad_str) <= 4:
        return aad_str
    return "XXXXXXXX" + aad_str[-4:]


@router.get("/{txn_id}")
@router.get("/{txn_id}/details", include_in_schema=False)
async def get_transaction_dynamic_details(
    txn_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Authoritative Dynamic Transaction Details / View Report API for ALL services.
    Reads central `transactions` financial ledger and resolves dynamic service tables.
    """
    # 1. Authenticate user & evaluate RBAC scope
    auth_ctx = await resolve_auth_context(request, db)

    # 2. Query all ledger lines for this transaction (supports original TID or legacy REV-/COMM-/GST-/TDS- prefix)
    clean_input_id = txn_id.strip()
    base_lookup_id = strip_ledger_prefix(clean_input_id) or clean_input_id
    res = await db.execute(text("""
        SELECT 
            t.transactions_ref_id,
            t.txn_id,
            t.ref_id,
            t.service_name,
            t.wallet_type,
            t.entry_type,
            t.amount,
            t.balance_before,
            t.balance_after,
            t.status,
            t.narration,
            t.created_at,
            t.updated_at,
            t.company_ref_id,
            t.retailer_ref_id,
            t.distributor_ref_id,
            t.super_distributor_ref_id,
            t.regional_manager_ref_id,
            r.retailer_code,
            COALESCE(t.retailer_name, r.store_name, r.owner_name) AS resolved_retailer_name,
            COALESCE(c.display_name, c.company_name, c.legal_name, '') AS resolved_company_name,
            COALESCE(c.legal_name, c.company_name, '') AS resolved_legal_name,
            COALESCE(c.company_code, '') AS resolved_company_code,
            COALESCE(cb.logo_url, '/branding/logo.png') AS resolved_logo_url,
            COALESCE(t.dist_name, d.business_name, d.owner_name) AS resolved_dist_name,
            COALESCE(t.sd_name, sd.business_name, sd.owner_name) AS resolved_sd_name,
            COALESCE(t.rm_name, rm.full_name) AS resolved_rm_name
        FROM public.transactions t
        LEFT JOIN public.retailer r ON r.retailer_ref_id = t.retailer_ref_id
        LEFT JOIN public.company c ON (c.company_ref_id = t.company_ref_id OR c.company_ref_id = r.company_ref_id)
        LEFT JOIN public.company_branding cb ON cb.company_id = c.public_id
        LEFT JOIN public.distributor d ON d.distributor_ref_id = t.distributor_ref_id
        LEFT JOIN public.super_distributor sd ON sd.super_distributor_ref_id = t.super_distributor_ref_id
        LEFT JOIN public.regional_manager rm ON (rm.id = t.regional_manager_ref_id OR rm.public_id = t.rm_id)
        WHERE t.txn_id IN (:txn_id, :base_txn_id, :rev_txn_id, :comm_txn_id, :gst_txn_id, :tds_txn_id)
           OR t.ref_id IN (:txn_id, :base_txn_id, :rev_txn_id, :comm_txn_id, :gst_txn_id, :tds_txn_id)
        ORDER BY t.created_at ASC, t.transactions_ref_id ASC;
    """), {
        "txn_id": clean_input_id,
        "base_txn_id": base_lookup_id,
        "rev_txn_id": f"REV-{base_lookup_id}",
        "comm_txn_id": f"COMM-{base_lookup_id}",
        "gst_txn_id": f"GST-{base_lookup_id}",
        "tds_txn_id": f"TDS-{base_lookup_id}",
    })

    rows = [dict(r._mapping) for r in res.fetchall()]

    # Fallback Tier 0: Check payin_transactions
    if not rows:
        try:
            pt_fallback_res = await db.execute(text("""
                SELECT 
                    pt.tid as transaction_number,
                    pt.provider_ref_id as ref_id,
                    pt.txn_status as status,
                    pt.failure_reason,
                    pt.txn_amount,
                    pt.mdr_amount,
                    pt.tax_amount,
                    pt.total_charges,
                    pt.retailer_credit,
                    pt.card_network,
                    pt.cust_name,
                    pt.cust_mobile,
                    pt.receipt_short_code,
                    pt.retailer_ref_id,
                    pt.company_ref_id,
                    pt.created_at,
                    pt.completed_at,
                    pv.vendor_name,
                    pv.vendor_code,
                    ppm.pay_mode_name,
                    pct.card_type_name,
                    r.retailer_code,
                    COALESCE(r.store_name, r.owner_name) AS resolved_retailer_name,
                    COALESCE(comp.display_name, comp.company_name, comp.legal_name, '') AS resolved_company_name,
                    COALESCE(comp.legal_name, comp.company_name, '') AS resolved_legal_name,
                    COALESCE(comp.company_code, '') AS resolved_company_code,
                    COALESCE(cb.logo_url, '/branding/logo.png') AS resolved_logo_url
                FROM public.payin_transactions pt
                LEFT JOIN public.payin_vendors pv ON pv.payin_vendor_ref_id = pt.payin_vendor_ref_id
                LEFT JOIN public.payin_payment_modes ppm ON ppm.payin_payment_mode_ref_id = pt.pay_mode_ref_id
                LEFT JOIN public.payin_card_types pct ON pct.payin_card_type_ref_id = pt.card_type_ref_id
                LEFT JOIN public.retailer r ON r.retailer_ref_id = pt.retailer_ref_id
                LEFT JOIN public.company comp ON comp.company_ref_id = pt.company_ref_id
                LEFT JOIN public.company_branding cb ON cb.company_id = comp.public_id
                WHERE pt.tid = :txn_id OR pt.ledger_txn_id = :txn_id OR pt.provider_ref_id = :txn_id OR pt.merchant_ref_id = :txn_id
                ORDER BY pt.payin_transactions_ref_id DESC LIMIT 1;
            """), {"txn_id": txn_id.strip()})
            pt_fb_row = pt_fallback_res.fetchone()
            if pt_fb_row:
                p = dict(pt_fb_row._mapping)
                credit_amt = Decimal(str(p.get("retailer_credit") or p.get("txn_amount") or 0))
                wl_res = await db.execute(text("""
                    SELECT balance_before, balance_after 
                    FROM public.wallet_ledger 
                    WHERE reference_id = :tid 
                    ORDER BY id DESC LIMIT 1;
                """), {"tid": p.get("transaction_number")})
                wl_row = wl_res.fetchone()
                w_before = Decimal(str(wl_row.balance_before)) if wl_row and wl_row.balance_before is not None else Decimal("0.00")
                w_after = Decimal(str(wl_row.balance_after)) if wl_row and wl_row.balance_after is not None else w_before + credit_amt
                base_dt = p.get("completed_at") or p.get("created_at") or datetime.now(timezone.utc)
                rows = [{
                    "txn_id": p.get("transaction_number"),
                    "ref_id": p.get("ref_id") or p.get("transaction_number"),
                    "service_name": "PAYIN_TOPUP",
                    "wallet_type": "MAIN",
                    "entry_type": "CREDIT",
                    "amount": credit_amt,
                    "balance_before": w_before,
                    "balance_after": w_after,
                    "status": p.get("status") or "SUCCESS",
                    "narration": f"PayIn Wallet Top-Up ({p.get('card_network') or p.get('pay_mode_name') or 'CARD'}, TID: {p.get('transaction_number')})",
                    "created_at": base_dt,
                    "updated_at": p.get("completed_at") or base_dt,
                    "retailer_ref_id": p.get("retailer_ref_id"),
                    "company_ref_id": p.get("company_ref_id"),
                    "resolved_retailer_name": p.get("resolved_retailer_name"),
                    "retailer_code": p.get("retailer_code"),
                    "resolved_company_name": p.get("resolved_company_name"),
                    "resolved_legal_name": p.get("resolved_legal_name"),
                    "resolved_company_code": p.get("resolved_company_code"),
                    "resolved_logo_url": p.get("resolved_logo_url"),
                }]
        except Exception as e:
            logger.warning(f"Error checking payin fallback for {txn_id}: {e}")

    # Fallback Tier 1: Check enterprise_payout_transactions
    if not rows:
        ept_res = await db.execute(text("""
            SELECT 
                ept.transaction_number, ept.vendor_ref, ept.utr_number, ept.rrn,
                ept.mode, ept.status, ept.status_description as error_message, ept.vendor_name,
                ept.amount, ept.charges, ept.commission, ept.gst_amount, ept.tds_amount, ept.net_debit,
                ept.wallet_before, ept.wallet_after,
                r.retailer_ref_id, comp.company_ref_id, r.tenant_ref_id, ept.initiated_at, ept.completed_at, ept.created_date, ept.updated_date,
                r.retailer_code,
                COALESCE(r.store_name, r.owner_name) AS resolved_retailer_name,
                COALESCE(comp.display_name, comp.company_name, comp.legal_name, '') AS resolved_company_name,
                COALESCE(comp.legal_name, comp.company_name, '') AS resolved_legal_name,
                COALESCE(comp.company_code, '') AS resolved_company_code,
                COALESCE(cb.logo_url, '/branding/logo.png') AS resolved_logo_url,
                COALESCE(b.full_name, bm.account_holder_name, bba.account_holder_name) as beneficiary_name,
                COALESCE(bba.account_number, bm.account_number) as account_number,
                COALESCE(bba.bank_name, bm.bank_name) as bank_name,
                COALESCE(bba.ifsc_code, bm.ifsc_code) as ifsc_code,
                COALESCE(c.full_name, c.first_name) as customer_name,
                c.mobile_number as customer_mobile
            FROM public.enterprise_payout_transactions ept
            LEFT JOIN public.retailer r ON r.public_id = ept.retailer_id
            LEFT JOIN public.company comp ON comp.public_id = ept.company_id
            LEFT JOIN public.company_branding cb ON cb.company_id = comp.public_id
            LEFT JOIN public.customer c ON c.public_id = ept.customer_id
            LEFT JOIN public.beneficiary b ON b.public_id = ept.beneficiary_id
            LEFT JOIN public.beneficiary_master bm ON bm.public_id = ept.beneficiary_id
            LEFT JOIN public.beneficiary_bank_account bba ON bba.beneficiary_id = ept.beneficiary_id
            WHERE ept.transaction_number = :txn_id OR ept.vendor_ref = :txn_id OR ept.utr_number = :txn_id
            ORDER BY ept.id DESC LIMIT 1;
        """), {"txn_id": txn_id.strip()})
        ept_row = ept_res.fetchone()
        if ept_row:
            p = dict(ept_row._mapping)
            p_amt = Decimal(str(p.get("amount") or 0))
            p_comm = Decimal(str(p.get("commission") or 0))
            p_charges = Decimal(str(p.get("charges") or 0))
            p_fee = p_comm if p_comm > 0 else (p_charges - Decimal(str(p.get("gst_amount") or 0)))
            if p_fee < 0:
                p_fee = Decimal("0.00")
            p_gst = Decimal(str(p.get("gst_amount") or 0))
            w_before = Decimal(str(p.get("wallet_before") or 0))
            w_after = Decimal(str(p.get("wallet_after") or (w_before - p_amt - p_fee - p_gst)))
            base_dt = p.get("initiated_at") or p.get("created_date") or datetime.now(timezone.utc)

            synth_rows = [
                {
                    "txn_id": p.get("transaction_number"),
                    "ref_id": p.get("vendor_ref") or p.get("transaction_number"),
                    "service_name": "PAYOUT",
                    "wallet_type": "MAIN",
                    "entry_type": "DEBIT",
                    "amount": p_amt,
                    "balance_before": w_before,
                    "balance_after": w_before - p_amt,
                    "status": p.get("status") or "SUCCESS",
                    "narration": "Payout Amount",
                    "created_at": base_dt,
                    "updated_at": p.get("completed_at") or p.get("updated_date"),
                    "retailer_ref_id": p.get("retailer_ref_id"),
                    "company_ref_id": p.get("company_ref_id"),
                    "resolved_retailer_name": p.get("resolved_retailer_name"),
                    "retailer_code": p.get("retailer_code"),
                    "resolved_company_name": p.get("resolved_company_name"),
                    "resolved_legal_name": p.get("resolved_legal_name"),
                    "resolved_company_code": p.get("resolved_company_code"),
                    "resolved_logo_url": p.get("resolved_logo_url"),
                }
            ]
            if p_fee > 0:
                synth_rows.append({
                    "txn_id": p.get("transaction_number"),
                    "ref_id": p.get("vendor_ref") or p.get("transaction_number"),
                    "service_name": "PAYOUT",
                    "wallet_type": "MAIN",
                    "entry_type": "DEBIT",
                    "amount": p_fee,
                    "balance_before": w_before - p_amt,
                    "balance_after": w_before - p_amt - p_fee,
                    "status": p.get("status") or "SUCCESS",
                    "narration": "Payout Charge",
                    "created_at": base_dt,
                    "updated_at": p.get("completed_at") or p.get("updated_date"),
                    "retailer_ref_id": p.get("retailer_ref_id"),
                    "company_ref_id": p.get("company_ref_id"),
                    "resolved_retailer_name": p.get("resolved_retailer_name"),
                    "retailer_code": p.get("retailer_code"),
                    "resolved_company_name": p.get("resolved_company_name"),
                    "resolved_legal_name": p.get("resolved_legal_name"),
                    "resolved_company_code": p.get("resolved_company_code"),
                    "resolved_logo_url": p.get("resolved_logo_url"),
                })
            if p_gst > 0:
                synth_rows.append({
                    "txn_id": p.get("transaction_number"),
                    "ref_id": p.get("vendor_ref") or p.get("transaction_number"),
                    "service_name": "PAYOUT",
                    "wallet_type": "MAIN",
                    "entry_type": "DEBIT",
                    "amount": p_gst,
                    "balance_before": w_before - p_amt - p_fee,
                    "balance_after": w_after,
                    "status": p.get("status") or "SUCCESS",
                    "narration": "GST",
                    "created_at": base_dt,
                    "updated_at": p.get("completed_at") or p.get("updated_date"),
                    "retailer_ref_id": p.get("retailer_ref_id"),
                    "company_ref_id": p.get("company_ref_id"),
                    "resolved_retailer_name": p.get("resolved_retailer_name"),
                    "retailer_code": p.get("retailer_code"),
                    "resolved_company_name": p.get("resolved_company_name"),
                    "resolved_legal_name": p.get("resolved_legal_name"),
                    "resolved_company_code": p.get("resolved_company_code"),
                    "resolved_logo_url": p.get("resolved_logo_url"),
                })
            rows = synth_rows

    # Fallback Tier 2: Check payout_transaction
    if not rows:
        pt_direct = await db.execute(text("""
            SELECT 
                pt.transaction_number, pt.gateway_reference, pt.bank_reference, pt.utr_number, pt.rrn,
                pt.mode, pt.status, pt.error_code, pt.error_message, pt.api_response_code, pt.vendor_name, pt.vendor_response,
                pt.retailer_ref_id, pt.company_ref_id, pt.tenant_ref_id, pt.created_date, pt.updated_date,
                r.retailer_code,
                COALESCE(r.store_name, r.owner_name) AS resolved_retailer_name,
                COALESCE(comp.display_name, comp.company_name, comp.legal_name, '') AS resolved_company_name,
                COALESCE(comp.legal_name, comp.company_name, '') AS resolved_legal_name,
                COALESCE(comp.company_code, '') AS resolved_company_code,
                COALESCE(cb.logo_url, '/branding/logo.png') AS resolved_logo_url
            FROM public.payout_transaction pt
            LEFT JOIN public.retailer r ON (r.retailer_ref_id = pt.retailer_ref_id OR r.public_id = pt.retailer_id)
            LEFT JOIN public.company comp ON (comp.company_ref_id = pt.company_ref_id OR comp.public_id = pt.company_id)
            LEFT JOIN public.company_branding cb ON cb.company_id = comp.public_id
            WHERE (pt.transaction_number = :txn_id OR pt.gateway_reference = :txn_id OR pt.bank_reference = :txn_id OR pt.utr_number = :txn_id)
            ORDER BY pt.id DESC LIMIT 1;
        """), {"txn_id": txn_id.strip()})
        pt_direct_row = pt_direct.fetchone()
        if pt_direct_row:
            p_map = dict(pt_direct_row._mapping)
            rows = [{
                "txn_id": p_map.get("transaction_number"),
                "ref_id": p_map.get("gateway_reference") or p_map.get("transaction_number"),
                "service_name": "PAYOUT",
                "wallet_type": "MAIN",
                "entry_type": "DEBIT",
                "amount": Decimal("0.00"),
                "balance_before": Decimal("0.00"),
                "balance_after": Decimal("0.00"),
                "status": p_map.get("status") or "SUCCESS",
                "narration": "Payout Transfer",
                "created_at": p_map.get("created_date"),
                "updated_at": p_map.get("updated_date"),
                "retailer_ref_id": p_map.get("retailer_ref_id"),
                "company_ref_id": p_map.get("company_ref_id"),
                "resolved_retailer_name": p_map.get("resolved_retailer_name"),
                "resolved_company_name": p_map.get("resolved_company_name"),
                "resolved_legal_name": p_map.get("resolved_legal_name"),
                "resolved_company_code": p_map.get("resolved_company_code"),
                "resolved_logo_url": p_map.get("resolved_logo_url"),
            }]

    # Fallback Tier 3: Check dmt_transaction
    if not rows:
        try:
            dmt_direct = await db.execute(text("""
                SELECT dt.transaction_number, dt.reference_number, dt.rrn,
                       dt.status, dt.created_date, dt.updated_date, dt.retailer_ref_id, dt.company_ref_id
                FROM public.dmt_transaction dt
                WHERE dt.transaction_number = :txn_id OR dt.reference_number = :txn_id OR dt.rrn = :txn_id
                LIMIT 1;
            """), {"txn_id": txn_id.strip()})
            dmt_direct_row = dmt_direct.fetchone()
            if dmt_direct_row:
                d_map = dict(dmt_direct_row._mapping)
                d_preset = get_company_preset(d_map.get("company_ref_id")) or {}
                rows = [{
                    "txn_id": d_map.get("transaction_number"),
                    "ref_id": d_map.get("reference_number") or d_map.get("transaction_number"),
                    "service_name": "DMT",
                    "wallet_type": "MAIN",
                    "entry_type": "DEBIT",
                    "amount": Decimal("0.00"),
                    "balance_before": Decimal("0.00"),
                    "balance_after": Decimal("0.00"),
                    "status": d_map.get("status") or "SUCCESS",
                    "narration": "DMT Transfer",
                    "created_at": d_map.get("created_date"),
                    "updated_at": d_map.get("updated_date"),
                    "retailer_ref_id": d_map.get("retailer_ref_id"),
                    "company_ref_id": d_map.get("company_ref_id"),
                    "resolved_retailer_name": "Retailer",
                    "resolved_company_name": d_preset.get("display_name") or d_preset.get("company_name") or "",
                    "resolved_legal_name": d_preset.get("legal_name") or d_preset.get("company_name") or "",
                    "resolved_company_code": d_preset.get("company_code") or "",
                    "resolved_logo_url": d_preset.get("logo_url") or "/branding/logo.png",
                }]
        except Exception:
            pass

    # Fallback Tier 4: Check mobile_recharge_transactions
    if not rows:
        try:
            mr_fb = await db.execute(text("""
                SELECT mrt.order_id, mrt.service_mode, mrt.operator_code, mrt.operator_name,
                       mrt.masked_mobile, mrt.recharge_amount, mrt.service_fee, mrt.gst_amount,
                       mrt.total_debit_amount, mrt.opening_balance, mrt.closing_balance,
                       mrt.status, mrt.status_message, mrt.reversal_txn_id, mrt.reversal_status,
                       mrt.created_at, mrt.updated_at, mrt.user_ref_id, mrt.cmp_ref_id,
                       r.retailer_code,
                       COALESCE(r.store_name, r.owner_name, 'Retailer') AS resolved_retailer_name,
                       COALESCE(comp.display_name, comp.company_name, comp.legal_name, '') AS resolved_company_name,
                       COALESCE(comp.legal_name, comp.company_name, '') AS resolved_legal_name,
                       COALESCE(comp.company_code, '') AS resolved_company_code,
                       COALESCE(cb.logo_url, '/branding/logo.png') AS resolved_logo_url
                FROM public.mobile_recharge_transactions mrt
                LEFT JOIN public.retailer r ON r.retailer_ref_id = mrt.user_ref_id
                LEFT JOIN public.company comp ON comp.company_ref_id = mrt.cmp_ref_id
                LEFT JOIN public.company_branding cb ON cb.company_id = comp.public_id
                WHERE mrt.order_id = :base_txn_id
                   OR mrt.operator_ref = :txn_id
                   OR mrt.vendor_txn_id = :txn_id
                   OR mrt.reversal_txn_id = :txn_id
                ORDER BY mrt.mobile_recharge_transactions_ref_id DESC
                LIMIT 1;
            """), {"base_txn_id": base_lookup_id, "txn_id": clean_input_id})
            mr_fb_row = mr_fb.fetchone()
            if mr_fb_row:
                mr_m = dict(mr_fb_row._mapping)
                svc_fallback = (
                    "MOBILE_POSTPAID_BILL"
                    if (mr_m.get("service_mode") or "").upper() == "POSTPAID"
                    else "MOBILE_PREPAID_RECHARGE"
                )
                rows = [{
                    "txn_id": mr_m.get("order_id"),
                    "ref_id": mr_m.get("reversal_txn_id") or mr_m.get("operator_code") or mr_m.get("order_id"),
                    "service_name": svc_fallback,
                    "wallet_type": "MAIN",
                    "entry_type": "CREDIT" if (mr_m.get("reversal_status") == "REVERSED" and clean_input_id.upper().startswith("REV-")) else "DEBIT",
                    "amount": Decimal(str(mr_m.get("total_debit_amount") or mr_m.get("recharge_amount") or 0)),
                    "balance_before": Decimal(str(mr_m.get("opening_balance") or 0)),
                    "balance_after": Decimal(str(mr_m.get("closing_balance") or 0)),
                    "status": mr_m.get("status") or "SUCCESS",
                    "narration": f"Mobile {str(mr_m.get('service_mode') or 'PREPAID').title()} – {mr_m.get('operator_name')} ({mr_m.get('masked_mobile')}) – TID: {mr_m.get('order_id')}",
                    "created_at": mr_m.get("created_at"),
                    "updated_at": mr_m.get("updated_at"),
                    "retailer_ref_id": mr_m.get("user_ref_id"),
                    "company_ref_id": mr_m.get("cmp_ref_id"),
                    "retailer_code": mr_m.get("retailer_code"),
                    "resolved_retailer_name": mr_m.get("resolved_retailer_name"),
                    "resolved_company_name": mr_m.get("resolved_company_name"),
                    "resolved_legal_name": mr_m.get("resolved_legal_name"),
                    "resolved_company_code": mr_m.get("resolved_company_code"),
                    "resolved_logo_url": mr_m.get("resolved_logo_url"),
                }]
        except Exception:
            pass

    # Fallback Tier 5: Check bbps_transactions (Unified Utility & CC BBPS)
    if not rows:
        try:
            bp_fb = await db.execute(text("""
                SELECT bt.order_id, bt.category_name, bt.service_name, bt.biller_id, bt.biller_name,
                       bt.masked_identifier, bt.customer_name, bt.bill_number, bt.bill_amount,
                       bt.service_charge, bt.gst_amount, bt.total_debit, bt.wallet_balance_before,
                       bt.wallet_balance_after, bt.bbps_status, bt.status_message, bt.reversal_txn_id,
                       bt.reversal_status, bt.created_at, bt.updated_at, bt.user_ref_id, bt.company_ref_id,
                       r.retailer_code,
                       COALESCE(r.store_name, r.owner_name, bt.user_name, 'Retailer') AS resolved_retailer_name,
                       COALESCE(comp.display_name, comp.company_name, comp.legal_name, '') AS resolved_company_name,
                       COALESCE(comp.legal_name, comp.company_name, '') AS resolved_legal_name,
                       COALESCE(comp.company_code, '') AS resolved_company_code,
                       COALESCE(cb.logo_url, '/branding/logo.png') AS resolved_logo_url
                FROM public.bbps_transactions bt
                LEFT JOIN public.retailer r ON r.retailer_ref_id = bt.user_ref_id
                LEFT JOIN public.company comp ON comp.company_ref_id = bt.company_ref_id
                LEFT JOIN public.company_branding cb ON cb.company_id = comp.public_id AND cb.is_active = TRUE
                WHERE bt.order_id = :base_txn_id
                   OR bt.bbps_operator_id = :txn_id
                   OR bt.bbps_txn_id = :txn_id
                   OR bt.reversal_txn_id = :txn_id
                ORDER BY bt.bbps_transactions_ref_id DESC
                LIMIT 1;
            """), {"base_txn_id": base_lookup_id, "txn_id": clean_input_id})
            bp_row = bp_fb.fetchone()
            if bp_row:
                bm = dict(bp_row._mapping)
                rows = [{
                    "txn_id": bm.get("order_id"),
                    "ref_id": bm.get("reversal_txn_id") or bm.get("biller_id") or bm.get("order_id"),
                    "service_name": "BBPS",
                    "wallet_type": "MAIN",
                    "entry_type": "CREDIT" if (bm.get("reversal_status") == "REVERSED" and clean_input_id.upper().startswith("REV-")) else "DEBIT",
                    "amount": Decimal(str(bm.get("total_debit") or bm.get("bill_amount") or 0)),
                    "balance_before": Decimal(str(bm.get("wallet_balance_before") or 0)),
                    "balance_after": Decimal(str(bm.get("wallet_balance_after") or 0)),
                    "status": bm.get("bbps_status") or "SUCCESS",
                    "narration": f"BBPS {bm.get('category_name')} - {bm.get('biller_name')} ({bm.get('masked_identifier')})",
                    "created_at": bm.get("created_at"),
                    "updated_at": bm.get("updated_at"),
                    "retailer_ref_id": bm.get("user_ref_id"),
                    "company_ref_id": bm.get("company_ref_id"),
                    "retailer_code": bm.get("retailer_code"),
                    "resolved_retailer_name": bm.get("resolved_retailer_name"),
                    "resolved_company_name": bm.get("resolved_company_name"),
                    "resolved_legal_name": bm.get("resolved_legal_name"),
                    "resolved_company_code": bm.get("resolved_company_code"),
                    "resolved_logo_url": bm.get("resolved_logo_url"),
                }]
        except Exception:
            pass

    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"success": False, "error_code": "TRANSACTION_NOT_FOUND", "message": f"Transaction '{txn_id}' not found"}
        )

    # 3. RBAC Scoping Validation & Filtering
    if auth_ctx.user_type == "RETAILER" and auth_ctx.retailer_ref_id:
        scoped_rows = [r for r in rows if r.get("retailer_ref_id") == auth_ctx.retailer_ref_id]
        if not scoped_rows:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"success": False, "error_code": "FORBIDDEN", "message": "You are not authorized to view this transaction."}
            )
        rows = scoped_rows
    elif auth_ctx.user_type == "RM" and auth_ctx.regional_manager_ref_id:
        scoped_rows = [r for r in rows if r.get("regional_manager_ref_id") == auth_ctx.regional_manager_ref_id]
        if not scoped_rows:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"success": False, "error_code": "FORBIDDEN", "message": "You are not authorized to view this transaction."}
            )
        rows = scoped_rows
    elif auth_ctx.user_type == "DISTRIBUTOR" and auth_ctx.distributor_ref_id:
        scoped_rows = [r for r in rows if r.get("distributor_ref_id") == auth_ctx.distributor_ref_id]
        if not scoped_rows:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"success": False, "error_code": "FORBIDDEN", "message": "You are not authorized to view this transaction."}
            )
        rows = scoped_rows
    elif auth_ctx.user_type == "SD" and auth_ctx.super_distributor_ref_id:
        scoped_rows = [r for r in rows if r.get("super_distributor_ref_id") == auth_ctx.super_distributor_ref_id]
        if not scoped_rows:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"success": False, "error_code": "FORBIDDEN", "message": "You are not authorized to view this transaction."}
            )
        rows = scoped_rows

    primary = rows[0]
    service_raw = (primary.get("service_name") or "GENERAL").strip().upper()
    service_code = service_raw.replace(" ", "_")

    # 4. Financial Ledger Movement Analysis
    ledger_entries = []
    tot_debit = Decimal("0.00")
    tot_credit = Decimal("0.00")
    base_amt = Decimal("0.00")
    charge_amt = Decimal("0.00")
    gst_amt = Decimal("0.00")
    comm_amt = Decimal("0.00")
    tds_amt = Decimal("0.00")
    gst_credit_amt = Decimal("0.00")
    tds_credit_amt = Decimal("0.00")
    has_reversal_entry = False
    reversal_ref_found: Optional[str] = None

    opening_balance = rows[0].get("balance_before")
    closing_balance = rows[-1].get("balance_after")

    for r in rows:
        amt = Decimal(str(r.get("amount") or 0))
        entry_type = (r.get("entry_type") or "DEBIT").upper()
        is_cr = entry_type in ("CREDIT", "CR")
        narr = (r.get("narration") or "").strip()
        row_svc = (r.get("service_name") or service_raw).strip()
        row_txn = (r.get("txn_id") or "").strip()
        row_ref = (r.get("ref_id") or "").strip()
        row_status = (r.get("status") or "SUCCESS").strip().upper()

        row_orig_txn, row_is_rev, row_rev_ref = resolve_original_txn_id(
            row_txn,
            ref_id=row_ref,
            narration=narr,
            entry_type=entry_type,
            raw_service=row_svc,
            status=row_status,
        )
        if row_is_rev:
            has_reversal_entry = True
            reversal_ref_found = reversal_ref_found or row_rev_ref

        row_svc_display = standardize_service_name(
            row_svc,
            entry_type=entry_type,
            narration=narr,
            status=row_status,
            txn_id=row_txn,
            ref_id=row_ref,
        )
        row_enriched_narr = enrich_ledger_description(
            narr,
            raw_service=row_svc,
            service_display=row_svc_display,
            entry_type=entry_type,
            orig_txn_id=row_orig_txn,
            ref_id=row_ref,
            is_reversal=row_is_rev,
        )
        comp_name = classify_ledger_component(
            narr,
            entry_type=entry_type,
            raw_service=row_svc,
            is_reversal=row_is_rev,
        )

        if not is_cr:
            tot_debit += amt
            narr_lower = narr.lower()
            if comp_name == "GST" or "gst" in narr_lower or "tax" in narr_lower:
                gst_amt += amt
            elif comp_name == "Service Charge" or "charge" in narr_lower or "fee" in narr_lower:
                charge_amt += amt
            elif comp_name == "Commission" or "commission" in narr_lower:
                comm_amt += amt
            elif comp_name == "TDS" or "tds" in narr_lower:
                tds_amt += amt
            else:
                base_amt += amt
        else:
            tot_credit += amt
            if comp_name == "GST":
                gst_credit_amt += amt
            elif comp_name == "TDS":
                tds_credit_amt += amt
            elif comp_name == "Commission":
                comm_amt += amt

        dt_item = r.get("created_at")
        dt_ist_str = dt_item.astimezone(IST).strftime("%d-%b-%Y %I:%M:%S %p") if isinstance(dt_item, datetime) else str(dt_item or "")

        ledger_entries.append({
            "txn_id": row_orig_txn,
            "original_txn_id": row_orig_txn,
            "ledger_txn_id": row_txn,
            "ref_id": row_rev_ref or row_ref or row_orig_txn,
            "service": row_svc_display,
            "raw_service": row_svc,
            "component": comp_name,
            "entry_type": "CREDIT" if is_cr else "DEBIT",
            "cr_dr": "CR" if is_cr else "DR",
            "amount": round_curr(amt),
            "balance_before": round_curr(r.get("balance_before")),
            "balance_after": round_curr(r.get("balance_after")),
            "narration": row_enriched_narr,
            "status": row_status,
            "is_reversal": row_is_rev,
            "date_time": dt_ist_str,
            "created_at": dt_item.isoformat() if isinstance(dt_item, datetime) else str(dt_item or ""),
        })

    if base_amt == Decimal("0.00") and (tot_debit > 0 or tot_credit > 0):
        base_amt = tot_debit if tot_debit > 0 else tot_credit

    # 5. Dynamic Service Details Loading
    service_details = {}
    processing_info = {
        "status": (primary.get("status") or "SUCCESS").upper(),
        "api_status": "SUCCESS" if (primary.get("status") or "").upper() == "SUCCESS" else primary.get("status"),
        "api_response_code": "00" if (primary.get("status") or "").upper() == "SUCCESS" else "99",
        "channel": "SYSTEM",
        "gateway": "SYSTEM",
        "utr": None,
        "rrn": None,
    }
    customer_info = {}
    payout_db_status = None
    vendor_name_val = None
    vendor_api_status_val = None
    vendor_api_response_val = None

    # Service Table: PAYIN
    if "PAYIN" in service_code:
        try:
            pt_res = await db.execute(text("""
                SELECT pt.*,
                       pv.vendor_code, pv.vendor_name,
                       ppm.pay_mode_code, ppm.pay_mode_name,
                       pct.card_type_code, pct.card_type_name,
                       pst.svc_code, pst.svc_name
                FROM public.payin_transactions pt
                LEFT JOIN public.payin_vendors pv ON pv.payin_vendor_ref_id = pt.payin_vendor_ref_id
                LEFT JOIN public.payin_payment_modes ppm ON ppm.payin_payment_mode_ref_id = pt.pay_mode_ref_id
                LEFT JOIN public.payin_card_types pct ON pct.payin_card_type_ref_id = pt.card_type_ref_id
                LEFT JOIN public.payin_service_types pst ON pst.payin_service_type_ref_id = pt.svc_type_ref_id
                WHERE (pt.tid = :txn_id OR pt.ledger_txn_id = :txn_id OR pt.provider_ref_id = :txn_id OR pt.merchant_ref_id = :txn_id)
                  AND (CAST(:retailer_ref_id AS BIGINT) IS NULL OR pt.retailer_ref_id = CAST(:retailer_ref_id AS BIGINT))
                  AND (CAST(:company_ref_id AS BIGINT) IS NULL OR pt.company_ref_id = CAST(:company_ref_id AS BIGINT))
                ORDER BY pt.payin_transactions_ref_id DESC
                LIMIT 1;
            """), {
                "txn_id": txn_id.strip(),
                "retailer_ref_id": auth_ctx.retailer_ref_id if auth_ctx.user_type == "RETAILER" else None,
                "company_ref_id": auth_ctx.company_ref_id if auth_ctx.company_ref_id else None,
            })
            pt_row = pt_res.fetchone()
            if pt_row:
                pt = dict(pt_row._mapping)
                p_gross = Decimal(str(pt.get("txn_amount") or 0))
                p_mdr = Decimal(str(pt.get("mdr_amount") or 0))
                p_tax = Decimal(str(pt.get("tax_amount") or 0))
                p_tot_chg = Decimal(str(pt.get("total_charges") or (p_mdr + p_tax)))
                p_credit = Decimal(str(pt.get("retailer_credit") or (p_gross - p_tot_chg)))

                base_amt = p_gross
                charge_amt = p_mdr
                gst_amt = p_tax
                tot_credit = p_credit

                short_code = pt.get("receipt_short_code")
                receipt_url = f"https://receipt.smspay.store/r/{short_code}" if short_code else None

                service_details = {
                    "base_amount": round_curr(p_gross),
                    "charges": round_curr(p_mdr),
                    "gst": round_curr(p_tax),
                    "total_charges": round_curr(p_tot_chg),
                    "wallet_credit": round_curr(p_credit),
                    "customer_payable": round_curr(pt.get("customer_payable") or p_gross),
                    "payment_mode": pt.get("pay_mode_name") or pt.get("pay_mode_code") or (pt.get("request_ref") or {}).get("payment_mode") or "CARD",
                    "card_type": pt.get("card_type_name") or pt.get("card_type_code"),
                    "card_network": pt.get("card_network") or (pt.get("request_ref") or {}).get("card_network"),
                    "gateway": pt.get("vendor_name") or pt.get("vendor_code") or "BankMe",
                    "vendor_code": pt.get("vendor_code"),
                    "provider_ref": pt.get("provider_ref_id"),
                    "merchant_ref": pt.get("merchant_ref_id"),
                    "receipt_short_code": short_code,
                    "receipt_url": receipt_url,
                    "customer_name": pt.get("cust_name"),
                    "customer_mobile": pt.get("cust_mobile"),
                    "failure_reason": pt.get("failure_reason"),
                }
                if pt.get("cust_name"):
                    customer_info["customer"] = pt.get("cust_name")
                if pt.get("cust_mobile"):
                    customer_info["customer_mobile"] = pt.get("cust_mobile")
                if pt.get("provider_ref_id"):
                    processing_info["utr"] = pt.get("provider_ref_id")
                if pt.get("merchant_ref_id"):
                    processing_info["rrn"] = pt.get("merchant_ref_id")
                processing_info["gateway"] = pt.get("vendor_name") or pt.get("vendor_code") or "BankMe"
                processing_info["channel"] = pt.get("pay_mode_name") or "CARD"
                if pt.get("card_network"):
                    processing_info["card_network"] = pt.get("card_network")
                if pt.get("failure_reason"):
                    service_details["failure_reason"] = pt.get("failure_reason")
        except Exception as e:
            logger.warning(f"Error loading PayIn details for {txn_id}: {e}")

    # Service Table: PAYOUT
    elif "PAYOUT" in service_code:
        try:
            # Tier 1: Check public.payout_transaction with ordering and scoping
            pt_res = await db.execute(text("""
                SELECT pt.transaction_number, pt.gateway_reference, pt.bank_reference, pt.utr_number, pt.rrn,
                       pt.mode, pt.status, pt.error_code, pt.error_message, pt.api_response_code, pt.vendor_name, pt.vendor_response,
                       COALESCE(bm.account_holder_name, bba.account_holder_name) as beneficiary_name,
                       COALESCE(bm.account_number, bba.account_number) as account_number,
                       COALESCE(bm.bank_name, bba.bank_name) as bank_name,
                       COALESCE(bm.ifsc_code, bba.ifsc_code) as ifsc_code,
                       COALESCE(bm.branch_name, bba.branch_name) as branch_name,
                       COALESCE(c.full_name, c.first_name) as customer_name,
                       c.mobile_number as customer_mobile,
                       comp.display_name as company_name,
                       cb.logo_url as company_logo
                FROM public.payout_transaction pt
                LEFT JOIN public.beneficiary_master bm ON bm.beneficiary_master_ref_id = pt.beneficiary_master_ref_id
                LEFT JOIN public.beneficiary_bank_account bba ON bba.beneficiary_master_ref_id = pt.beneficiary_master_ref_id
                LEFT JOIN public.customer c ON c.customer_ref_id = pt.customer_ref_id
                LEFT JOIN public.company comp ON comp.company_ref_id = pt.company_ref_id
                LEFT JOIN public.company_branding cb ON cb.company_id = comp.public_id
                WHERE (pt.transaction_number = :txn_id OR pt.gateway_reference = :txn_id OR pt.bank_reference = :txn_id OR pt.utr_number = :txn_id)
                  AND (CAST(:retailer_ref_id AS BIGINT) IS NULL OR pt.retailer_ref_id = CAST(:retailer_ref_id AS BIGINT))
                  AND (CAST(:company_ref_id AS BIGINT) IS NULL OR pt.company_ref_id = CAST(:company_ref_id AS BIGINT))
                ORDER BY (pt.beneficiary_master_ref_id IS NOT NULL) DESC, (c.customer_ref_id IS NOT NULL) DESC, pt.id DESC
                LIMIT 1;
            """), {
                "txn_id": txn_id.strip(),
                "retailer_ref_id": auth_ctx.retailer_ref_id if auth_ctx.user_type == "RETAILER" else None,
                "company_ref_id": auth_ctx.company_ref_id if auth_ctx.company_ref_id else None,
            })
            pt_row = pt_res.fetchone()

            # Tier 2: Check public.payout_workflow_transactions if Tier 1 returned nothing
            if not pt_row:
                pt_res = await db.execute(text("""
                    SELECT pwt.transaction_number, pwt.reference_number, pwt.utr_number, pwt.mode, pwt.status, pwt.failure_reason as error_message, NULL as vendor_name, NULL as vendor_response,
                           COALESCE(bm.account_holder_name, bba.account_holder_name) as beneficiary_name,
                           COALESCE(bm.account_number, bba.account_number) as account_number,
                           COALESCE(bm.bank_name, bba.bank_name) as bank_name,
                           COALESCE(bm.ifsc_code, bba.ifsc_code) as ifsc_code,
                           COALESCE(bm.branch_name, bba.branch_name) as branch_name,
                           COALESCE(c.full_name, c.first_name) as customer_name,
                           c.mobile_number as customer_mobile,
                           NULL as company_name, NULL as company_logo
                    FROM public.payout_workflow_transactions pwt
                    LEFT JOIN public.beneficiary_master bm ON bm.beneficiary_master_ref_id = pwt.beneficiary_master_ref_id
                    LEFT JOIN public.beneficiary_bank_account bba ON bba.beneficiary_master_ref_id = pwt.beneficiary_master_ref_id
                    LEFT JOIN public.customer c ON c.customer_ref_id = pwt.customer_ref_id
                    WHERE pwt.transaction_number = :txn_id OR pwt.reference_number = :txn_id OR pwt.utr_number = :txn_id
                    ORDER BY (bm.beneficiary_master_ref_id IS NOT NULL) DESC, pwt.id DESC
                    LIMIT 1;
                """), {"txn_id": txn_id.strip()})
                pt_row = pt_res.fetchone()

            # Tier 3: Check public.enterprise_payout_transactions
            if not pt_row:
                pt_res = await db.execute(text("""
                    SELECT ept.transaction_number, ept.vendor_ref, ept.utr_number, ept.rrn, ept.mode, ept.status, ept.status_description as error_message, ept.vendor_name, NULL as vendor_response,
                           COALESCE(b.full_name, bm.account_holder_name, bba.account_holder_name) as beneficiary_name,
                           COALESCE(bba.account_number, bm.account_number) as account_number,
                           COALESCE(bba.bank_name, bm.bank_name) as bank_name,
                           COALESCE(bba.ifsc_code, bm.ifsc_code) as ifsc_code,
                           COALESCE(bm.branch_name, bba.branch_name) as branch_name,
                           COALESCE(c.full_name, c.first_name) as customer_name,
                           c.mobile_number as customer_mobile,
                           comp.display_name as company_name, cb.logo_url as company_logo
                    FROM public.enterprise_payout_transactions ept
                    LEFT JOIN public.retailer r ON r.public_id = ept.retailer_id
                    LEFT JOIN public.company comp ON comp.public_id = ept.company_id
                    LEFT JOIN public.company_branding cb ON cb.company_id = comp.public_id
                    LEFT JOIN public.customer c ON c.public_id = ept.customer_id
                    LEFT JOIN public.beneficiary b ON b.public_id = ept.beneficiary_id
                    LEFT JOIN public.beneficiary_master bm ON bm.public_id = ept.beneficiary_id
                    LEFT JOIN public.beneficiary_bank_account bba ON bba.beneficiary_id = ept.beneficiary_id
                    WHERE ept.transaction_number = :txn_id OR ept.vendor_ref = :txn_id OR ept.utr_number = :txn_id
                    ORDER BY ept.id DESC
                    LIMIT 1;
                """), {"txn_id": txn_id.strip()})
                pt_row = pt_res.fetchone()

            # Tier 4: Check public.payout_instruction
            if not pt_row:
                pt_res = await db.execute(text("""
                    SELECT pi.payout_reference as transaction_number, pi.bank_account_number as account_number, pi.ifsc as ifsc_code, pi.payout_method as mode, pi.utr_number, pi.status, NULL as vendor_name, NULL as vendor_response, NULL as error_message,
                           NULL as beneficiary_name, NULL as bank_name, NULL as branch_name, NULL as customer_name, NULL as customer_mobile, NULL as company_name, NULL as company_logo
                    FROM public.payout_instruction pi
                    WHERE pi.payout_reference = :txn_id
                    LIMIT 1;
                """), {"txn_id": txn_id.strip()})
                pt_row = pt_res.fetchone()

            if pt_row:
                pt = dict(pt_row._mapping)
                acc = pt.get("account_number")
                payout_db_status = pt.get("status")
                vendor_name_val = pt.get("vendor_name")
                vendor_api_status_val = pt.get("status")
                vendor_api_response_val = pt.get("vendor_response") or pt.get("error_message")

                service_details = {
                    "beneficiary": pt.get("beneficiary_name") or primary.get("resolved_retailer_name"),
                    "bank": pt.get("bank_name"),
                    "account": str(acc).strip() if acc else None,
                    "ifsc": pt.get("ifsc_code"),
                    "branch": pt.get("branch_name"),
                    "utr": pt.get("utr_number") or pt.get("bank_reference") or pt.get("rrn") or None,
                    "mode": pt.get("mode") or "IMPS",
                    "rrn": pt.get("rrn") or None,
                    "company_name": pt.get("company_name"),
                    "company_logo": pt.get("company_logo"),
                }
                if pt.get("customer_name"):
                    customer_info["customer"] = pt.get("customer_name")
                if pt.get("customer_mobile"):
                    customer_info["customer_mobile"] = pt.get("customer_mobile")
                if pt.get("utr_number"):
                    processing_info["utr"] = pt.get("utr_number")
                if pt.get("rrn"):
                    processing_info["rrn"] = pt.get("rrn")
                if pt.get("mode"):
                    processing_info["channel"] = pt.get("mode")
                if pt.get("error_message"):
                    service_details["failure_reason"] = pt.get("error_message")
            else:
                service_details = {
                    "beneficiary": primary.get("resolved_retailer_name"),
                    "utr": primary.get("ref_id") or primary.get("txn_id"),
                    "mode": "IMPS"
                }
        except Exception as e:
            logger.warning(f"Error loading payout details for {txn_id}: {e}")

    # Service Table: DMT
    elif "DMT" in service_code:
        try:
            dmt_res = await db.execute(text("""
                SELECT dt.transaction_number, dt.reference_number, dt.rrn, dt.utr, dt.service_type, dt.transaction_mode,
                       dt.bank_account_number, dt.bank_ifsc, dt.bank_name, dt.beneficiary_name, dt.purpose,
                       c.full_name as sender_name, c.mobile_number as sender_mobile
                FROM public.dmt_transaction dt
                LEFT JOIN public.customer c ON c.customer_ref_id = dt.customer_ref_id
                WHERE dt.transaction_number = :txn_id OR dt.reference_number = :txn_id OR dt.rrn = :txn_id
                LIMIT 1;
            """), {"txn_id": txn_id.strip()})
            dmt_row = dmt_res.fetchone()
            if dmt_row:
                dt_dict = dict(dmt_row._mapping)
                acc = dt_dict.get("bank_account_number")
                service_details = {
                    "beneficiary": dt_dict.get("beneficiary_name"),
                    "bank": dt_dict.get("bank_name"),
                    "account": str(acc).strip() if acc else None,
                    "ifsc": dt_dict.get("bank_ifsc"),
                    "utr": dt_dict.get("utr") or dt_dict.get("rrn"),
                    "mode": dt_dict.get("transaction_mode") or "IMPS",
                    "purpose": dt_dict.get("purpose")
                }
                if dt_dict.get("sender_name"):
                    customer_info["customer"] = dt_dict.get("sender_name")
                if dt_dict.get("sender_mobile"):
                    customer_info["customer_mobile"] = dt_dict.get("sender_mobile")
                if dt_dict.get("utr"):
                    processing_info["utr"] = dt_dict.get("utr")
                if dt_dict.get("transaction_mode"):
                    processing_info["channel"] = dt_dict.get("transaction_mode")
        except Exception as e:
            logger.warning(f"Error loading DMT details for {txn_id}: {e}")

    # Service Table: AEPS
    elif "AEPS" in service_code:
        try:
            aeps_res = await db.execute(text("""
                SELECT at.transaction_number, at.rrn, at.stan, at.masked_aadhaar, at.bank_name, at.terminal_id, at.response_code, at.response_message,
                       c.full_name as customer_name, c.mobile_number as customer_mobile
                FROM public.aeps_transaction at
                LEFT JOIN public.customer c ON c.customer_ref_id = at.customer_ref_id
                WHERE at.transaction_number = :txn_id OR at.rrn = :txn_id
                LIMIT 1;
            """), {"txn_id": txn_id.strip()})
            aeps_row = aeps_res.fetchone()
            if aeps_row:
                at_dict = dict(aeps_row._mapping)
                service_details = {
                    "aadhaar_number": at_dict.get("masked_aadhaar"),
                    "bank": at_dict.get("bank_name"),
                    "stan": at_dict.get("stan"),
                    "terminal_id": at_dict.get("terminal_id"),
                    "rrn": at_dict.get("rrn"),
                    "response_message": at_dict.get("response_message")
                }
                if at_dict.get("customer_name"):
                    customer_info["customer"] = at_dict.get("customer_name")
                if at_dict.get("customer_mobile"):
                    customer_info["customer_mobile"] = at_dict.get("customer_mobile")
                if at_dict.get("rrn"):
                    processing_info["rrn"] = at_dict.get("rrn")
        except Exception as e:
            logger.warning(f"Error loading AEPS details for {txn_id}: {e}")

    # Service Table: TOPUP
    elif "TOPUP" in service_code:
        try:
            topup_res = await db.execute(text("""
                SELECT tr.topup_request_id, tr.requested_amount, tr.approved_amount, tr.payment_reference, tr.payment_method, tr.payment_date, tr.status, tr.retailer_remarks, tr.admin_notes
                FROM public.topup_requests tr
                WHERE tr.topup_request_id::text = :txn_id OR tr.payment_reference = :txn_id OR tr.transaction_reference = :txn_id
                LIMIT 1;
            """), {"txn_id": txn_id.strip()})
            topup_row = topup_res.fetchone()
            if topup_row:
                tr_dict = dict(topup_row._mapping)
                service_details = {
                    "topup_request_id": str(tr_dict.get("topup_request_id")),
                    "requested_amount": round_curr(tr_dict.get("requested_amount")),
                    "approved_amount": round_curr(tr_dict.get("approved_amount")),
                    "payment_reference": tr_dict.get("payment_reference"),
                    "payment_method": tr_dict.get("payment_method"),
                    "payment_date": str(tr_dict.get("payment_date")),
                    "remarks": tr_dict.get("retailer_remarks") or tr_dict.get("admin_notes")
                }
        except Exception as e:
            logger.warning(f"Error loading Topup details for {txn_id}: {e}")

    # Service Table: SETTLEMENT
    elif "SETTLEMENT" in service_code:
        try:
            st_res = await db.execute(text("""
                SELECT st.settlement_number, st.batch_number, st.reference_number, st.settlement_date, st.gross_amount, st.net_amount, st.status
                FROM public.settlement_transaction st
                WHERE st.settlement_number = :txn_id OR st.reference_number = :txn_id
                LIMIT 1;
            """), {"txn_id": txn_id.strip()})
            st_row = st_res.fetchone()
            if st_row:
                st_dict = dict(st_row._mapping)
                service_details = {
                    "settlement_batch": st_dict.get("batch_number"),
                    "settlement_date": str(st_dict.get("settlement_date")),
                    "gross_amount": round_curr(st_dict.get("gross_amount")),
                    "net_settlement": round_curr(st_dict.get("net_amount")),
                    "status": st_dict.get("status")
                }
        except Exception as e:
            logger.warning(f"Error loading Settlement details for {txn_id}: {e}")

    # Service Table: MOBILE RECHARGE (PREPAID / POSTPAID)
    elif (
        "RECHARGE" in service_code
        or "PREPAID" in service_code
        or "POSTPAID" in service_code
        or base_lookup_id.upper().startswith("MR")
    ):
        try:
            mr_res = await db.execute(text("""
                SELECT mrt.order_id, mrt.service_mode, mrt.mobile_number, mrt.masked_mobile,
                       mrt.consumer_name, mrt.bill_validation_id, mrt.operator_code, mrt.operator_name, mrt.circle_name,
                       mrt.plan_category, mrt.plan_validity, mrt.plan_description,
                       mrt.recharge_amount, mrt.service_fee, mrt.gst_amount, mrt.commission_amount,
                       mrt.total_debit_amount, mrt.operator_ref, mrt.vendor_txn_id,
                       mrt.status, mrt.status_message, mrt.reversal_txn_id, mrt.reversal_status,
                       mrt.reversal_amount, mrt.opening_balance, mrt.closing_balance,
                       mro.logo_url
                FROM public.mobile_recharge_transactions mrt
                LEFT JOIN public.mobile_recharge_operators mro
                  ON mro.cmp_ref_id = mrt.cmp_ref_id
                 AND mro.operator_code = mrt.operator_code
                 AND mro.service_mode = mrt.service_mode
                WHERE mrt.order_id = :base_txn_id
                   OR mrt.operator_ref = :txn_id
                   OR mrt.vendor_txn_id = :txn_id
                   OR mrt.reversal_txn_id = :txn_id
                ORDER BY mrt.mobile_recharge_transactions_ref_id DESC
                LIMIT 1;
            """), {"base_txn_id": base_lookup_id, "txn_id": clean_input_id})
            mr_row = mr_res.fetchone()
            if mr_row:
                mr = dict(mr_row._mapping)
                mode_str = (mr.get("service_mode") or "PREPAID").upper()
                payout_db_status = (mr.get("status") or primary.get("status") or "SUCCESS").upper()
                vendor_name_val = "EarthlyPath"
                vendor_api_status_val = payout_db_status
                vendor_api_response_val = mr.get("status_message")
                mr_rev_confirmed = bool(
                    payout_db_status == "REVERSED"
                    and str(mr.get("reversal_status") or "").upper() == "REVERSED"
                    and mr.get("reversal_txn_id")
                )
                service_details = {
                    "service_mode": mode_str,
                    "operator_name": mr.get("operator_name"),
                    "operator_code": mr.get("operator_code"),
                    "operator_logo": mr.get("logo_url"),
                    "circle_name": mr.get("circle_name"),
                    "masked_mobile": mr.get("masked_mobile"),
                    "consumer_name": mr.get("consumer_name"),
                    "bill_validation_id": mr.get("bill_validation_id"),
                    "operator_ref": mr.get("operator_ref"),
                    "vendor_txn_id": mr.get("vendor_txn_id"),
                    "plan_category": mr.get("plan_category"),
                    "plan_validity": mr.get("plan_validity"),
                    "plan_description": mr.get("plan_description"),
                    "mode": mode_str,
                    "provider_ref": mr.get("operator_ref") or mr.get("vendor_txn_id"),
                    "reversal_txn_id": mr.get("reversal_txn_id"),
                    "reversal_status": mr.get("reversal_status"),
                    "reversal_confirmed": mr_rev_confirmed,
                    "failure_reason": (
                        mr.get("status_message")
                        if payout_db_status in ("FAILED", "REVERSED")
                        else None
                    ),
                }
                if mr.get("consumer_name"):
                    customer_info["customer"] = mr.get("consumer_name")
                if mr.get("masked_mobile"):
                    customer_info["customer_mobile"] = mr.get("masked_mobile")
                if mr.get("operator_ref"):
                    processing_info["utr"] = mr.get("operator_ref")
                if mr.get("vendor_txn_id"):
                    processing_info["rrn"] = mr.get("vendor_txn_id")
                processing_info["channel"] = mode_str
                processing_info["gateway"] = "EarthlyPath"
                if mr.get("reversal_txn_id"):
                    has_reversal_entry = True
                    reversal_ref_found = reversal_ref_found or mr.get("reversal_txn_id")
        except Exception as e:
            logger.warning(f"Error loading mobile recharge details for {txn_id}: {e}")

    # Service Table: BBPS UTILITY & CC
    elif "BBPS" in service_code or base_lookup_id.upper().startswith(("N4YUTL", "N4YCC")):
        try:
            bp_res = await db.execute(text("""
                SELECT bt.order_id, bt.category_name, bt.service_name, bt.biller_id, bt.biller_name,
                       bt.masked_identifier, bt.masked_mobile, bt.customer_name, bt.fetch_ref_id,
                       bt.bill_number, bt.bill_date, bt.due_date, bt.bill_amount, bt.service_charge,
                       bt.gst_amount, bt.total_debit, bt.bbps_operator_id, bt.bbps_txn_id,
                       bt.bbps_status, bt.status_message, bt.reversal_txn_id, bt.reversal_status
                FROM public.bbps_transactions bt
                WHERE bt.order_id = :base_txn_id
                   OR bt.bbps_operator_id = :txn_id
                   OR bt.bbps_txn_id = :txn_id
                   OR bt.reversal_txn_id = :txn_id
                ORDER BY bt.bbps_transactions_ref_id DESC
                LIMIT 1;
            """), {"base_txn_id": base_lookup_id, "txn_id": clean_input_id})
            bp_det = bp_res.fetchone()
            if bp_det:
                bm = dict(bp_det._mapping)
                vendor_name_val = "EarthlyPath BBPS"
                vendor_api_status_val = (bm.get("bbps_status") or primary.get("status") or "SUCCESS").upper()
                vendor_api_response_val = bm.get("status_message")
                service_details = {
                    "service_category": bm.get("category_name"),
                    "service_name": bm.get("service_name"),
                    "biller_name": bm.get("biller_name"),
                    "biller_id": bm.get("biller_id"),
                    "consumer_reference": bm.get("masked_identifier"),
                    "bill_number": bm.get("bill_number"),
                    "bill_date": bm.get("bill_date"),
                    "due_date": bm.get("due_date"),
                    "bill_validation_id": bm.get("fetch_ref_id"),
                    "bill_amount": round_curr(bm.get("bill_amount")),
                    "convenience_fee": round_curr(bm.get("service_charge")),
                    "gst_amount": round_curr(bm.get("gst_amount")),
                    "operator_ref": bm.get("bbps_operator_id"),
                    "vendor_txn_id": bm.get("bbps_txn_id"),
                    "reversal_txn_id": bm.get("reversal_txn_id"),
                    "reversal_status": bm.get("reversal_status"),
                }
                if bm.get("customer_name"):
                    customer_info["customer"] = bm.get("customer_name")
                if bm.get("masked_mobile") and bm.get("masked_mobile") != "N/A":
                    customer_info["customer_mobile"] = bm.get("masked_mobile")
                if bm.get("bbps_operator_id"):
                    processing_info["utr"] = bm.get("bbps_operator_id")
                if bm.get("bbps_txn_id"):
                    processing_info["rrn"] = bm.get("bbps_txn_id")
                processing_info["gateway"] = "EarthlyPath BBPS"
                if bm.get("reversal_txn_id"):
                    has_reversal_entry = True
                    reversal_ref_found = reversal_ref_found or bm.get("reversal_txn_id")
        except Exception as e:
            logger.warning(f"Error loading BBPS details for {txn_id}: {e}")

    # Clean empty values from service_details
    service_details = {k: v for k, v in service_details.items() if v is not None and str(v).strip() != ""}

    # 6. Party details (Names only, no internal IDs)
    party = {}
    if primary.get("resolved_company_name"):
        party["company"] = primary.get("resolved_company_name")
    if primary.get("resolved_retailer_name"):
        ret_display = primary.get("resolved_retailer_name")
        if primary.get("retailer_code"):
            ret_display += f" ({primary.get('retailer_code')})"
        party["retailer"] = ret_display
    if primary.get("resolved_dist_name"):
        party["distributor"] = primary.get("resolved_dist_name")
    if primary.get("resolved_sd_name"):
        party["sd"] = primary.get("resolved_sd_name")
    if primary.get("resolved_rm_name"):
        party["rm"] = primary.get("resolved_rm_name")
    if customer_info.get("customer"):
        party["customer"] = customer_info.get("customer")
    if customer_info.get("customer_mobile"):
        party["customer_mobile"] = customer_info.get("customer_mobile")

    # 7. Formatted Dates
    created_dt = primary.get("created_at")
    if isinstance(created_dt, datetime):
        dt_ist = created_dt.astimezone(IST)
        formatted_dt = dt_ist.strftime("%d-%b-%Y %I:%M:%S %p")
        created_at_iso = dt_ist.isoformat()
    else:
        formatted_dt = str(created_dt or "Not Available")
        created_at_iso = str(created_dt or "")

    updated_dt = primary.get("updated_at") or primary.get("created_at")
    if isinstance(updated_dt, datetime):
        completed_dt_ist = updated_dt.astimezone(IST)
        formatted_completed_dt = completed_dt_ist.strftime("%d-%b-%Y %I:%M:%S %p")
    else:
        formatted_completed_dt = formatted_dt

    # 8. Status & Comments Resolution
    final_status = (payout_db_status or primary.get("status") or "SUCCESS").upper()
    primary_orig_txn_id, primary_is_rev, primary_rev_ref = resolve_original_txn_id(
        primary.get("txn_id"),
        ref_id=primary.get("ref_id"),
        narration=primary.get("narration"),
        entry_type=primary.get("entry_type"),
        raw_service=service_raw,
        status=final_status,
    )
    primary_is_rev = primary_is_rev or has_reversal_entry
    primary_rev_ref = primary_rev_ref or reversal_ref_found
    svc_display = standardize_service_name(
        service_raw,
        entry_type=primary.get("entry_type"),
        narration=primary.get("narration"),
        status=final_status,
        txn_id=primary.get("txn_id"),
        ref_id=primary.get("ref_id"),
    )
    if final_status in ["FAILED", "REJECTED"] or primary_is_rev:
        if "PAYOUT" in service_code and not service_details.get("failure_reason"):
            comments = "Payout failed - wallet reversed"
        else:
            comments = service_details.get("failure_reason") or enrich_ledger_description(
                primary.get("narration"),
                raw_service=service_raw,
                service_display=svc_display,
                entry_type=primary.get("entry_type"),
                orig_txn_id=primary_orig_txn_id,
                ref_id=primary.get("ref_id"),
                is_reversal=primary_is_rev,
            )
    elif final_status in ["PENDING", "PROCESSING", "INITIATED"]:
        comments = f"{svc_display} processing in progress"
    else:
        comments = enrich_ledger_description(
            primary.get("narration"),
            raw_service=service_raw,
            service_display=svc_display,
            entry_type=primary.get("entry_type"),
            orig_txn_id=primary_orig_txn_id,
            ref_id=primary.get("ref_id"),
            is_reversal=False,
        )

    # 9. Beneficiary & Customer & Vendor Object Construction (Strict Section 18 Schema)
    raw_acc = service_details.get("account") or None
    if not raw_acc and "beneficiary" in party:
        raw_acc = None

    def format_masked_acc(acc_val: Any) -> str:
        if not acc_val:
            return "Not Available"
        s = str(acc_val).strip()
        if len(s) <= 4:
            return "XXXXXX" + s
        return "XXXXXX" + s[-4:]

    has_beneficiary = bool(
        (service_details.get("beneficiary") or raw_acc or "PAYOUT" in service_code or "DMT" in service_code)
        and "RECHARGE" not in service_code
        and "PREPAID" not in service_code
        and "POSTPAID" not in service_code
    )
    beneficiary_obj = {
        "name": service_details.get("beneficiary") or primary.get("resolved_retailer_name") or "Not Available",
        "account": format_masked_acc(raw_acc),
        "bank": service_details.get("bank") or "Not Available",
        "ifsc": service_details.get("ifsc") or "Not Available",
    } if has_beneficiary else None

    cust_name_val = customer_info.get("customer") or party.get("customer")
    cust_mob_val = customer_info.get("customer_mobile") or party.get("customer_mobile")
    customer_obj = {
        "name": cust_name_val or "Not Available",
        "mobile": cust_mob_val or "Not Available",
    } if (cust_name_val or cust_mob_val) else None

    company_name_val = primary.get("resolved_company_name") or ""
    company_logo_val = primary.get("resolved_logo_url") or "/branding/logo.png"

    company_obj = {
        "name": company_name_val,
        "logo": company_logo_val,
        "company_name": company_name_val,
        "logo_url": company_logo_val,
        "legal_name": primary.get("resolved_legal_name") or "",
        "company_code": primary.get("resolved_company_code") or "",
    }

    # 10. Role-Based Vendor / API Section (ADMIN & CRM only)
    is_admin_or_crm = (
        auth_ctx.user_type in ["ADMIN", "SUPER_ADMIN", "CRM"] or
        any(r in ["ADMIN", "SUPER_ADMIN", "CRM"] for r in (auth_ctx.roles or []))
    )

    if not is_admin_or_crm:
        if "RECHARGE" in service_code or "PREPAID" in service_code or "POSTPAID" in service_code:
            san_info = sanitize_customer_recharge_message(
                vendor_api_response_val or service_details.get("failure_reason") or comments,
                status=final_status,
                reversal_status=service_details.get("reversal_status") or ("REVERSED" if primary_is_rev else None),
                reversal_confirmed=bool(service_details.get("reversal_confirmed")),
            )
            if service_details.get("failure_reason"):
                service_details["failure_reason"] = san_info["message"]
            if final_status in ["FAILED", "REJECTED", "REVERSED"] or primary_is_rev:
                comments = san_info["message"]
            else:
                comments = sanitize_vendor_text_for_retailer(comments)
        else:
            if service_details.get("failure_reason"):
                service_details["failure_reason"] = sanitize_vendor_text_for_retailer(service_details.get("failure_reason"))
            comments = sanitize_vendor_text_for_retailer(comments)

    vendor_obj = None
    if is_admin_or_crm:
        vendor_obj = {
            "name": vendor_name_val or processing_info.get("gateway") or "Commercial Bank",
            "api_status": vendor_api_status_val or ("SUCCESS" if final_status == "SUCCESS" else final_status),
            "api_response": sanitize_api_response(vendor_api_response_val or service_details.get("failure_reason")) or ("Transaction Processed Successfully" if final_status == "SUCCESS" else "Processing via Banking Switch")
        }

    primary_is_credit = (primary.get("entry_type") or "").upper() in ("CREDIT", "CR")
    total_debit_val = round_curr(
        Decimal("0.00") if (primary_is_credit and tot_debit == Decimal("0.00"))
        else (tot_debit if tot_debit > 0 else (base_amt + charge_amt + gst_amt))
    )
    total_credit_val = round_curr(tot_credit)
    provider_ref_val = (
        service_details.get("provider_ref")
        or service_details.get("operator_ref")
        or service_details.get("utr")
        or processing_info.get("utr")
        or processing_info.get("rrn")
        or primary.get("ref_id")
    )

    return {
        "success": True,
        "data": {
            "transaction": {
                "txn_id": primary_orig_txn_id,
                "original_txn_id": primary_orig_txn_id,
                "ledger_txn_id": primary.get("txn_id"),
                "reference_id": primary.get("ref_id") or primary_orig_txn_id,
                "provider_ref": provider_ref_val,
                "is_reversal": primary_is_rev,
                "reversal_reference": primary_rev_ref,
                "amount": round_curr(base_amt),
                "mode": service_details.get("mode") or processing_info.get("channel") or "IMPS",
                "status": final_status,
                "initiated_at": formatted_dt,
                "completed_at": formatted_completed_dt,
                "service": svc_display,
                "raw_service": service_raw,
                "service_display": svc_display,
                "wallet": (primary.get("wallet_type") or "MAIN").upper(),
                "entry": (primary.get("entry_type") or "DEBIT").upper(),
                "entry_type": (primary.get("entry_type") or "DEBIT").upper(),
                "cr_dr": "CR" if primary_is_credit else "DR",
                "date_time": formatted_dt,
                "created_at": created_at_iso,
            },
            "company": company_obj,
            "customer": customer_obj,
            "beneficiary": beneficiary_obj,
            "financial": {
                "amount": round_curr(base_amt),
                "principal": round_curr(base_amt),
                "charge": round_curr(charge_amt),
                "gst": round_curr(gst_amt),
                "gst_credit": round_curr(gst_credit_amt),
                "commission": round_curr(comm_amt),
                "tds": round_curr(tds_amt),
                "tds_credit": round_curr(tds_credit_amt),
                "total_debit": total_debit_val,
                "total_credit": total_credit_val,
                "net_amount": round_curr(tot_credit if primary_is_credit else (tot_debit if tot_debit > 0 else base_amt)),
            },
            "wallet": {
                "wallet": (primary.get("wallet_type") or "MAIN").upper(),
                "opening_balance": round_curr(opening_balance) if opening_balance is not None else 0.0,
                "credit": total_credit_val,
                "debit": round_curr(tot_debit),
                "closing_balance": round_curr(closing_balance) if closing_balance is not None else 0.0,
            },
            "vendor": vendor_obj,
            "comments": comments,
            "party": party,
            "ledger_entries": ledger_entries,
            "service": {
                "code": service_code,
                "name": svc_display,
            },
            "service_details": service_details,
            "processing": processing_info,
            "audit": {
                "created_date": formatted_dt,
                "updated_date": formatted_completed_dt,
            }
        }
    }

