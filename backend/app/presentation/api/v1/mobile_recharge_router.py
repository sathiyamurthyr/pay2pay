"""
Enterprise Mobile Prepaid & Postpaid Recharge Router (EarthlyPath).

Strictly isolated multi-tenant endpoints deriving:
- cmp_ref_id
- user_type_ref_id
- user_ref_id
solely from authenticated server identity and domain context.
Never exposes internal database schema or table names.
"""

from __future__ import annotations

import csv
import io
import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import (
    get_current_token_payload,
    get_optional_current_user,
)
from app.application.menu_favorite_service import MenuFavoriteService
from app.application.mobile_recharge_receipt_service import MobileRechargeReceiptService
from app.application.mobile_recharge_service import MobileRechargeService
from app.core.database import get_db

router = APIRouter(prefix="/mobile-recharge", tags=["Mobile Recharge (EarthlyPath)"])


async def resolve_recharge_identity(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    cmp_ref_id = int(identity.company_ref_id or 0)
    if cmp_ref_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unable to verify company context.",
        )

    sub_uuid = uuid.UUID(str(payload.get("sub") or identity.user_public_id))
    user_ref_id = int(identity.retailer_ref_id or identity.user_ref_id or 0)
    user_type_ref_id = int(identity.user_type_ref_id or (1 if identity.is_admin else 2))

    role_upper = str(payload.get("role") or payload.get("user_type") or "").upper()
    roles_upper = [str(r).upper() for r in (payload.get("roles") or [])]
    is_super_admin = identity.is_admin and (
        role_upper in ("SUPER_ADMIN", "SUPERADMIN", "PLATFORM_ADMIN", "ROOT_ADMIN")
        or any(r in ("SUPER_ADMIN", "SUPERADMIN", "PLATFORM_ADMIN", "ROOT_ADMIN") for r in roles_upper)
    )
    authorized_test_roles = {
        "ADMIN",
        "SUPER_ADMIN",
        "SUPERADMIN",
        "PLATFORM_ADMIN",
        "ROOT_ADMIN",
        "OPERATIONS_ADMIN",
        "DEVELOPER",
        "TESTER",
        "QA",
        "SANDBOX_TESTER",
    }
    allow_mock_scenario_control = bool(
        identity.is_admin
        or role_upper in authorized_test_roles
        or any(r in authorized_test_roles for r in roles_upper)
    )

    raw_ret_name = str(getattr(identity, "retailer_name", None) or "").strip()
    ret_code_str = str(identity.retailer_code or "").strip()
    if not raw_ret_name or (ret_code_str and raw_ret_name.upper() == ret_code_str.upper()):
        raw_ret_name = ""

    return {
        "cmp_ref_id": cmp_ref_id,
        "user_type_ref_id": user_type_ref_id,
        "user_ref_id": user_ref_id,
        "retailer_uuid": sub_uuid,
        "retailer_code": identity.retailer_code,
        "retailer_name": raw_ret_name or None,
        "actor_email": identity.actor_email or identity.retailer_code or "user",
        "is_admin": bool(identity.is_admin),
        "is_super_admin": is_super_admin,
        "allow_mock_scenario_control": allow_mock_scenario_control,
    }


def _require_admin(caller: Dict[str, Any], requested_cmp_ref_id: Optional[int] = None) -> int:
    if not caller.get("is_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator authorization required.",
        )
    if requested_cmp_ref_id is not None:
        if not caller.get("is_super_admin") and int(requested_cmp_ref_id) != int(caller["cmp_ref_id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-company configuration access denied.",
            )
        return int(requested_cmp_ref_id)
    return int(caller["cmp_ref_id"])


def _handle_service_error(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


# ------------------------------------------------------------------
# Request Schemas
# ------------------------------------------------------------------


class RechargeQuoteIn(BaseModel):
    service_mode: str = Field(..., pattern=r"^(PREPAID|POSTPAID)$")
    operator_code: str = Field(..., min_length=2, max_length=50)
    amount: float = Field(..., gt=0)


class PrepaidPlanFetchIn(BaseModel):
    operator_code: str = Field(..., min_length=2, max_length=50)
    circle_id: str = Field(..., min_length=1, max_length=20)
    force_refresh: bool = False


class PrepaidRechargeIn(BaseModel):
    mobile_number: str = Field(..., min_length=10, max_length=15)
    operator_code: str = Field(..., min_length=2, max_length=50)
    circle_id: str = Field(..., min_length=1, max_length=20)
    plan_ref_id: Optional[int] = Field(None, ge=1)
    amount: Optional[float] = Field(None, gt=0)
    idempotency_key: Optional[str] = Field(None, max_length=120)
    mpin: Optional[str] = Field(None, min_length=4, max_length=6)
    mock_scenario: Optional[str] = Field(None, max_length=50)


class PostpaidFetchIn(BaseModel):
    mobile_number: str = Field(..., min_length=10, max_length=15)
    operator_code: str = Field(..., min_length=2, max_length=50)


class PostpaidPayIn(BaseModel):
    fetch_reference: str = Field(..., min_length=6, max_length=80)
    confirmed_amount: Optional[float] = Field(None, gt=0)
    idempotency_key: Optional[str] = Field(None, max_length=120)
    mpin: Optional[str] = Field(None, min_length=4, max_length=6)
    mock_scenario: Optional[str] = Field(None, max_length=50)


class AdminVendorConfigIn(BaseModel):
    cmp_ref_id: Optional[int] = Field(None, ge=1)
    base_url: str = Field("https://api.Earthlypath.com/api", min_length=8, max_length=255)
    authorised_key: Optional[str] = None
    token_key: Optional[str] = None
    callback_secret: Optional[str] = None
    timeout_seconds: int = Field(30, ge=5, le=90)
    is_active: bool = True


class AdminOperatorUpsertIn(BaseModel):
    cmp_ref_id: Optional[int] = Field(None, ge=1)
    service_mode: str = Field(..., pattern=r"^(PREPAID|POSTPAID)$")
    operator_code: str = Field(..., min_length=2, max_length=50)
    operator_name: str = Field(..., min_length=2, max_length=120)
    earthlypath_op_code: Optional[str] = Field(None, max_length=50)
    is_verified_code: bool = False
    is_active: bool = True
    min_amount: float = Field(10.0, gt=0)
    max_amount: float = Field(50000.0, gt=0)
    logo_url: Optional[str] = None


class AdminRuleUpsertIn(BaseModel):
    cmp_ref_id: Optional[int] = Field(None, ge=1)
    user_type_ref_id: int = Field(2, ge=1)
    service_mode: str = Field(..., pattern=r"^(PREPAID|POSTPAID)$")
    operator_code: Optional[str] = Field(None, max_length=50)
    is_service_enabled: bool = True
    allow_custom_prepaid_amount: bool = False
    commission_type: str = Field("PERCENTAGE", pattern=r"^(NONE|PERCENTAGE|FIXED)$")
    commission_value: float = Field(0.0, ge=0)
    vendor_commission_type: str = Field("PERCENTAGE", pattern=r"^(NONE|PERCENTAGE|FIXED)$")
    vendor_commission_value: float = Field(0.0, ge=0)
    vendor_gst_applicable: bool = True
    vendor_gst_rate: float = Field(18.0, ge=0, le=100)
    company_commission_type: str = Field("PERCENTAGE", pattern=r"^(NONE|PERCENTAGE|FIXED)$")
    company_commission_value: float = Field(0.0, ge=0)
    company_gst_applicable: bool = True
    company_gst_rate: float = Field(18.0, ge=0, le=100)
    fee_type: str = Field("NONE", pattern=r"^(NONE|PERCENTAGE|FIXED|PERCENT_PLUS_FIXED)$")
    fee_value: float = Field(0.0, ge=0)
    fixed_fee: float = Field(0.0, ge=0)
    gst_percent: float = Field(18.0, ge=0, le=100)
    min_amount: float = Field(10.0, gt=0)
    max_amount: float = Field(50000.0, gt=0)


# ------------------------------------------------------------------
# Retailer Endpoints
# ------------------------------------------------------------------


@router.get("/catalog")
async def get_mobile_recharge_catalog(
    service_mode: Optional[str] = Query(None, pattern=r"^(PREPAID|POSTPAID)$"),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    data = await MobileRechargeService.get_catalog(
        db,
        cmp_ref_id=caller["cmp_ref_id"],
        user_type_ref_id=caller["user_type_ref_id"],
        user_ref_id=caller["user_ref_id"],
        retailer_uuid=caller["retailer_uuid"],
        service_mode=service_mode,
        include_inactive=False,
        allow_mock_scenario_control=caller["allow_mock_scenario_control"],
    )
    return {"code": 200, "success": True, **data}


@router.post("/prepaid/plans")
async def fetch_prepaid_plans(
    body: PrepaidPlanFetchIn,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        data = await MobileRechargeService.fetch_prepaid_plans(
            db,
            cmp_ref_id=caller["cmp_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            actor_email=caller["actor_email"],
            operator_code=body.operator_code,
            circle_id=body.circle_id,
            force_refresh=body.force_refresh,
        )
        return {"code": 200, "success": True, **data}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.post("/quote")
async def preview_recharge_quote(
    body: RechargeQuoteIn,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        quote = await MobileRechargeService.preview_recharge_quote(
            db,
            cmp_ref_id=caller["cmp_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            service_mode=body.service_mode,
            operator_code=body.operator_code,
            amount=body.amount,
        )
        return {"code": 200, "success": True, "quote": quote}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.post("/prepaid/recharge")
async def submit_prepaid_recharge(
    body: PrepaidRechargeIn,
    request: Request,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await MobileRechargeService.execute_prepaid_recharge(
            db,
            cmp_ref_id=caller["cmp_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            retailer_uuid=caller["retailer_uuid"],
            retailer_code=caller["retailer_code"],
            retailer_name=caller["retailer_name"],
            actor_email=caller["actor_email"],
            mobile_number=body.mobile_number,
            operator_code=body.operator_code,
            circle_id=body.circle_id,
            plan_ref_id=body.plan_ref_id,
            amount=body.amount,
            idempotency_key=body.idempotency_key,
            mpin=body.mpin,
            mock_scenario=body.mock_scenario,
            allow_mock_scenario_control=caller["allow_mock_scenario_control"],
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
        return {"code": 200, "success": txn["status"] != "REVERSED" and txn["status"] != "FAILED", "transaction": txn}
    except HTTPException:
        raise
    except Exception as exc:
        raise _handle_service_error(exc)


@router.post("/postpaid/fetch-bill")
async def fetch_postpaid_bill(
    body: PostpaidFetchIn,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        bill = await MobileRechargeService.fetch_postpaid_bill(
            db,
            cmp_ref_id=caller["cmp_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            retailer_uuid=caller["retailer_uuid"],
            actor_email=caller["actor_email"],
            mobile_number=body.mobile_number,
            operator_code=body.operator_code,
        )
        return {"code": 200, "success": True, "bill": bill}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.post("/postpaid/pay-bill")
async def pay_postpaid_bill(
    body: PostpaidPayIn,
    request: Request,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await MobileRechargeService.pay_postpaid_bill(
            db,
            cmp_ref_id=caller["cmp_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            retailer_uuid=caller["retailer_uuid"],
            retailer_code=caller["retailer_code"],
            retailer_name=caller["retailer_name"],
            actor_email=caller["actor_email"],
            fetch_reference=body.fetch_reference,
            confirmed_amount=body.confirmed_amount,
            idempotency_key=body.idempotency_key,
            mpin=body.mpin,
            mock_scenario=body.mock_scenario,
            allow_mock_scenario_control=caller["allow_mock_scenario_control"],
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
        return {"code": 200, "success": txn["status"] not in ("REVERSED", "FAILED"), "transaction": txn}
    except HTTPException:
        raise
    except Exception as exc:
        raise _handle_service_error(exc)


@router.post("/status/{order_id}")
async def sync_recharge_status(
    order_id: str,
    mock_scenario: Optional[str] = Query(None),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await MobileRechargeService.sync_transaction_status(
            db,
            order_id=order_id,
            cmp_ref_id=caller["cmp_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            is_admin=caller["is_admin"],
            actor_email=caller["actor_email"],
            mock_scenario=mock_scenario,
            allow_mock_scenario_control=caller["allow_mock_scenario_control"],
        )
        return {"code": 200, "success": True, "transaction": txn}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.get("/transactions")
async def list_retailer_recharge_transactions(
    service_mode: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    execution_mode: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    cursor: Optional[str] = Query(None),
    limit: int = Query(5, ge=1, le=50),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        page = await MobileRechargeService.list_retailer_transactions_page(
            db,
            cmp_ref_id=caller["cmp_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            service_mode=service_mode,
            status_filter=status_filter,
            execution_mode_filter=execution_mode,
            search=search,
            date_from=date_from,
            date_to=date_to,
            cursor=cursor,
            limit=limit,
        )
        return {"code": 200, "success": True, **page}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.get("/transactions/{order_id}")
async def get_retailer_recharge_receipt(
    order_id: str,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = None if caller.get("is_super_admin") else int(caller["cmp_ref_id"])
    try:
        txn = await MobileRechargeService.get_transaction(
            db,
            order_id=order_id,
            cmp_ref_id=target_cmp,
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            is_admin=caller["is_admin"],
        )
        return {"code": 200, "success": True, "transaction": txn}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.get("/transactions/{order_id}/receipt-data")
async def get_recharge_receipt_data(
    order_id: str,
    request: Request,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = None if caller.get("is_super_admin") else int(caller["cmp_ref_id"])
    try:
        payload = await MobileRechargeReceiptService.build_receipt_payload(
            db,
            order_id=order_id,
            cmp_ref_id=target_cmp,
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            is_admin=caller["is_admin"],
            request=request,
        )
        return {"code": 200, "success": True, **payload}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.get("/transactions/{order_id}/receipt-pdf")
async def download_recharge_receipt_pdf(
    order_id: str,
    request: Request,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = None if caller.get("is_super_admin") else int(caller["cmp_ref_id"])
    try:
        pdf_bytes, filename = await MobileRechargeReceiptService.build_receipt_pdf_bytes(
            db,
            order_id=order_id,
            cmp_ref_id=target_cmp,
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            is_admin=caller["is_admin"],
            request=request,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"attachment; filename={filename}",
                "Cache-Control": "no-cache, no-store, must-revalidate",
            },
        )
    except Exception as exc:
        raise _handle_service_error(exc)


def _resolve_report_scope(
    caller: Dict[str, Any],
    *,
    portal: Optional[str],
    cmp_ref_id: Optional[int],
    company_ref_id: Optional[int],
    retailer_ref_id: Optional[int],
    all_companies: bool,
) -> tuple[bool, Optional[int], Optional[int]]:
    is_admin_portal = (portal or "").strip().lower() == "admin" and bool(caller.get("is_admin"))
    if not is_admin_portal:
        return False, int(caller["cmp_ref_id"]), None
    requested_cmp = cmp_ref_id if cmp_ref_id is not None else company_ref_id
    if all_companies:
        if not caller.get("is_super_admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-company report access denied.",
            )
        target_cmp = None
    else:
        target_cmp = _require_admin(caller, requested_cmp)
    return True, target_cmp, retailer_ref_id


@router.get("/reports/grid")
async def get_recharge_report_grid(
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    service_mode: Optional[str] = Query(None),
    operator_code: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    execution_mode: Optional[str] = Query(None),
    order_id: Optional[str] = Query(None),
    tid: Optional[str] = Query(None),
    mobile: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    portal: Optional[str] = Query(None),
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    company_ref_id: Optional[int] = Query(None, ge=1),
    retailer_ref_id: Optional[int] = Query(None, ge=1),
    all_companies: bool = Query(False),
    sort_by: str = Query("created_at"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    limit: int = Query(10, ge=1, le=100),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    """
    Dedicated Mobile Recharge Transaction Report Grid.
    Strictly Recharge-only dataset with server-side tenant/retailer isolation,
    KPI summary metrics, dynamic filters, sorting, and offset pagination.
    """
    is_admin_portal, target_cmp, target_retailer = _resolve_report_scope(
        caller,
        portal=portal,
        cmp_ref_id=cmp_ref_id,
        company_ref_id=company_ref_id,
        retailer_ref_id=retailer_ref_id,
        all_companies=all_companies,
    )
    effective_order_id = order_id if (order_id and order_id.strip()) else tid

    try:
        grid = await MobileRechargeService.get_transactions_report_grid(
            db,
            cmp_ref_id=target_cmp,
            user_type_ref_id=None if is_admin_portal else caller["user_type_ref_id"],
            user_ref_id=None if is_admin_portal else caller["user_ref_id"],
            is_admin=is_admin_portal,
            is_super_admin=bool(caller.get("is_super_admin")),
            caller_cmp_ref_id=int(caller["cmp_ref_id"]),
            retailer_ref_id=target_retailer,
            service_mode=service_mode,
            operator_code=operator_code,
            status_filter=status_filter,
            execution_mode_filter=execution_mode,
            order_id=effective_order_id,
            mobile=mobile,
            search=search,
            date_from=from_date,
            date_to=to_date,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            limit=limit,
        )
        return {"code": 200, "success": True, **grid}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.get("/reports/export")
async def export_recharge_report_csv(
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    service_mode: Optional[str] = Query(None),
    operator_code: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    execution_mode: Optional[str] = Query(None),
    order_id: Optional[str] = Query(None),
    tid: Optional[str] = Query(None),
    mobile: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    portal: Optional[str] = Query(None),
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    company_ref_id: Optional[int] = Query(None, ge=1),
    retailer_ref_id: Optional[int] = Query(None, ge=1),
    all_companies: bool = Query(False),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    is_admin_portal, target_cmp, target_retailer = _resolve_report_scope(
        caller,
        portal=portal,
        cmp_ref_id=cmp_ref_id,
        company_ref_id=company_ref_id,
        retailer_ref_id=retailer_ref_id,
        all_companies=all_companies,
    )
    effective_order_id = order_id if (order_id and order_id.strip()) else tid

    rows = await MobileRechargeService.list_report_export_rows(
        db,
        cmp_ref_id=target_cmp,
        user_type_ref_id=None if is_admin_portal else caller["user_type_ref_id"],
        user_ref_id=None if is_admin_portal else caller["user_ref_id"],
        is_admin=is_admin_portal,
        retailer_ref_id=target_retailer,
        service_mode=service_mode,
        operator_code=operator_code,
        status_filter=status_filter,
        execution_mode_filter=execution_mode,
        order_id=effective_order_id,
        mobile=mobile,
        search=search,
        date_from=from_date,
        date_to=to_date,
        limit=5000,
    )

    buf = io.StringIO()
    writer = csv.writer(buf)
    headers = (
        ["Order ID"]
        + (["Company", "Retailer", "Retailer ID", "Vendor Txn ID"] if is_admin_portal else [])
        + [
            "Service",
            "Operator",
            "Circle",
            "Mobile No",
            "Recharge Amount (INR)",
            "Service Fee (INR)",
            "GST (INR)",
            "Commission (INR)",
            "Wallet Debit (INR)",
            "Operator Ref",
            "Reversal Ref",
            "Status",
            "Mode",
            "Created At",
        ]
        + (["Environment", "Description"] if is_admin_portal else [])
    )
    writer.writerow(headers)
    for r in rows:
        row_vals: list[Any] = [r["order_id"]]
        if is_admin_portal:
            row_vals.extend([
                r.get("company_name") or r.get("company_code") or f"CMP-{r.get('cmp_ref_id')}",
                r.get("retailer_name") or "Retailer Name Unavailable",
                r.get("retailer_code") or "--",
                r.get("vendor_txn_id") or "--",
            ])
        row_vals.extend([
            r.get("service_mode") or "--",
            r.get("operator_name") or "--",
            r.get("circle_name") or "--",
            r.get("mobile_number") or r.get("masked_mobile") or "--",
            f"{float(r.get('recharge_amount') or 0):.2f}",
            f"{float(r.get('service_fee') or 0):.2f}",
            f"{float(r.get('gst_amount') or 0):.2f}",
            f"{float(r.get('commission_amount') or 0):.2f}",
            f"{float(r.get('total_debit_amount') or 0):.2f}",
            r.get("operator_ref") or "--",
            r.get("reversal_txn_id") or "--",
            r.get("status") or "--",
            r.get("execution_mode") or "LIVE",
            r.get("created_at") or "--",
        ])
        if is_admin_portal:
            row_vals.extend([
                r.get("execution_environment") or "PROD",
                r.get("vendor_status_message") or r.get("status_message") or "--",
            ])
        writer.writerow(row_vals)

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": "attachment; filename=mobile_recharge_transaction_report.csv",
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )


# ------------------------------------------------------------------
# EarthlyPath Callback Endpoints (Server-Side Verified via /BbpsCheckStatus)
# ------------------------------------------------------------------


@router.get("/callback/earthlypath")
async def earthlypath_get_callback(
    request: Request,
    status_param: Optional[str] = Query(None, alias="status"),
    agentId: Optional[str] = Query(None),
    TransactionId: Optional[str] = Query(None),
    OperatorId: Optional[str] = Query(None),
    Amount: Optional[str] = Query(None),
    Msg: Optional[str] = Query(None),
    secret: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    supplied_secret = secret or request.headers.get("x-callback-secret")
    try:
        txn = await MobileRechargeService.process_provider_callback(
            db,
            agent_id=agentId,
            transaction_id=TransactionId,
            operator_id=OperatorId,
            raw_status=status_param,
            amount=Amount,
            msg=Msg,
            supplied_secret=supplied_secret,
        )
        return {"success": True, "order_id": txn["order_id"], "status": txn["status"]}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.post("/callback/earthlypath")
async def earthlypath_post_callback(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    raw: Dict[str, Any] = {}
    try:
        raw = await request.json()
    except Exception:
        pass
    supplied_secret = request.headers.get("x-callback-secret") or request.query_params.get("secret")
    try:
        txn = await MobileRechargeService.process_provider_callback(
            db,
            agent_id=raw.get("agentId") or raw.get("OrderId") or raw.get("orderId"),
            transaction_id=raw.get("TransactionId") or raw.get("transactionId"),
            operator_id=raw.get("OperatorId") or raw.get("operatorId"),
            raw_status=raw.get("status") or raw.get("Status"),
            amount=str(raw.get("Amount") or "") if raw.get("Amount") is not None else None,
            msg=raw.get("Msg") or raw.get("statusMsg"),
            supplied_secret=supplied_secret,
        )
        return {"success": True, "order_id": txn["order_id"], "status": txn["status"]}
    except Exception as exc:
        raise _handle_service_error(exc)


# ------------------------------------------------------------------
# Admin Configuration & Monitoring Endpoints
# ------------------------------------------------------------------


@router.get("/admin/overview")
async def admin_recharge_overview(
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = _require_admin(caller, cmp_ref_id)
    data = await MobileRechargeService.get_admin_overview(
        db,
        cmp_ref_id=target_cmp,
        user_type_ref_id=caller["user_type_ref_id"],
        user_ref_id=caller["user_ref_id"],
    )
    return {"code": 200, "success": True, **data}


@router.put("/admin/vendor-config")
async def admin_upsert_vendor_config(
    body: AdminVendorConfigIn,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = _require_admin(caller, body.cmp_ref_id)
    data = await MobileRechargeService.upsert_vendor_config(
        db,
        cmp_ref_id=target_cmp,
        user_type_ref_id=caller["user_type_ref_id"],
        user_ref_id=caller["user_ref_id"],
        actor_email=caller["actor_email"],
        base_url=body.base_url,
        authorised_key=body.authorised_key,
        token_key=body.token_key,
        callback_secret=body.callback_secret,
        timeout_seconds=body.timeout_seconds,
        is_active=body.is_active,
    )
    return {"code": 200, "success": True, **data}


@router.put("/admin/operators")
async def admin_upsert_operator(
    body: AdminOperatorUpsertIn,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = _require_admin(caller, body.cmp_ref_id)
    try:
        data = await MobileRechargeService.upsert_operator(
            db,
            cmp_ref_id=target_cmp,
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            actor_email=caller["actor_email"],
            service_mode=body.service_mode,
            operator_code=body.operator_code,
            operator_name=body.operator_name,
            earthlypath_op_code=body.earthlypath_op_code,
            is_verified_code=body.is_verified_code,
            is_active=body.is_active,
            min_amount=body.min_amount,
            max_amount=body.max_amount,
            logo_url=body.logo_url,
        )
        return {"code": 200, "success": True, **data}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.put("/admin/rules")
async def admin_upsert_rule(
    body: AdminRuleUpsertIn,
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = _require_admin(caller, body.cmp_ref_id)
    data = await MobileRechargeService.upsert_rule_config(
        db,
        cmp_ref_id=target_cmp,
        target_user_type_ref_id=body.user_type_ref_id,
        user_ref_id=caller["user_ref_id"],
        actor_email=caller["actor_email"],
        service_mode=body.service_mode,
        operator_code=body.operator_code,
        is_service_enabled=body.is_service_enabled,
        allow_custom_prepaid_amount=body.allow_custom_prepaid_amount,
        commission_type=body.commission_type,
        commission_value=body.commission_value,
        vendor_commission_type=body.vendor_commission_type,
        vendor_commission_value=body.vendor_commission_value,
        vendor_gst_applicable=body.vendor_gst_applicable,
        vendor_gst_rate=body.vendor_gst_rate,
        company_commission_type=body.company_commission_type,
        company_commission_value=body.company_commission_value,
        company_gst_applicable=body.company_gst_applicable,
        company_gst_rate=body.company_gst_rate,
        fee_type=body.fee_type,
        fee_value=body.fee_value,
        fixed_fee=body.fixed_fee,
        gst_percent=body.gst_percent,
        min_amount=body.min_amount,
        max_amount=body.max_amount,
    )
    return {"code": 200, "success": True, **data}


@router.get("/admin/provider-balance")
async def admin_provider_balance(
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = _require_admin(caller, cmp_ref_id)
    try:
        bal = await MobileRechargeService.get_provider_balance(db, cmp_ref_id=target_cmp)
        return {"code": 200, "success": True, **bal}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.get("/admin/transactions")
async def admin_recharge_transactions(
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    service_mode: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    execution_mode: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = _require_admin(caller, cmp_ref_id)
    items = await MobileRechargeService.list_transactions(
        db,
        cmp_ref_id=target_cmp,
        user_type_ref_id=None,
        user_ref_id=None,
        is_admin=True,
        service_mode=service_mode,
        status_filter=status_filter,
        execution_mode_filter=execution_mode,
        search=search,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return {"code": 200, "success": True, "count": len(items), "items": items}


@router.post("/admin/transactions/{order_id}/sync-status")
async def admin_sync_recharge_status(
    order_id: str,
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    mock_scenario: Optional[str] = Query(None),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = _require_admin(caller, cmp_ref_id)
    try:
        txn = await MobileRechargeService.sync_transaction_status(
            db,
            order_id=order_id,
            cmp_ref_id=target_cmp,
            user_type_ref_id=caller["user_type_ref_id"],
            user_ref_id=caller["user_ref_id"],
            is_admin=True,
            actor_email=caller["actor_email"],
            mock_scenario=mock_scenario,
            allow_mock_scenario_control=caller["allow_mock_scenario_control"],
        )
        return {"code": 200, "success": True, "transaction": txn}
    except Exception as exc:
        raise _handle_service_error(exc)


@router.get("/admin/reports/export")
async def admin_export_recharge_csv(
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    service_mode: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    execution_mode: Optional[str] = Query(None),
    caller: Dict[str, Any] = Depends(resolve_recharge_identity),
    db: AsyncSession = Depends(get_db),
):
    target_cmp = _require_admin(caller, cmp_ref_id)
    rows = await MobileRechargeService.list_transactions(
        db,
        cmp_ref_id=target_cmp,
        user_type_ref_id=None,
        user_ref_id=None,
        is_admin=True,
        service_mode=service_mode,
        status_filter=status_filter,
        execution_mode_filter=execution_mode,
        limit=1000,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Order ID",
        "Environment",
        "Execution Mode",
        "Is Mock",
        "Mock Scenario",
        "Company Ref",
        "User Type Ref",
        "User Ref",
        "Retailer",
        "Service Mode",
        "Operator",
        "Circle",
        "Mobile Number",
        "Recharge/Bill Amount",
        "Service Fee",
        "GST",
        "Commission",
        "Total Debit",
        "Status",
        "Vendor Status Message",
        "Operator Ref",
        "Vendor Txn ID",
        "Reversal Txn ID",
        "Created At",
    ])
    for r in rows:
        writer.writerow([
            r["order_id"],
            r.get("execution_environment") or "",
            r.get("execution_mode") or "",
            "YES" if r.get("is_mock") else "NO",
            r.get("mock_scenario") or "",
            r["cmp_ref_id"],
            r["user_type_ref_id"],
            r["user_ref_id"],
            r.get("retailer_name") or "Retailer Name Unavailable",
            r["service_mode"],
            r["operator_name"],
            r.get("circle_name") or "",
            r.get("mobile_number") or r.get("masked_mobile") or "",
            r["recharge_amount"],
            r["service_fee"],
            r["gst_amount"],
            r["commission_amount"],
            r["total_debit_amount"],
            r["status"],
            r.get("vendor_status_message") or r.get("status_message") or "",
            r.get("operator_ref") or "",
            r.get("vendor_txn_id") or "",
            r.get("reversal_txn_id") or "",
            r.get("created_at") or "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=mobile_recharge_report.csv"},
    )
