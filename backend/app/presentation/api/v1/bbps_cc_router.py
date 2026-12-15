"""
Unified Near4You BBPS Router (Phase 1: Credit Card Bill Payment).
Backed by the unified `bbps_transactions` engine and supporting master/history tables.
Strictly isolated to Near4You (`company_ref_id == 1`). All other companies receive HTTP 403.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.bbps_service import bbps_unified_service
from app.application.service_test_mode import ServiceTestModeGuard, is_authorized_test_controller
from app.application.dependencies import (
    get_current_token_payload,
    get_optional_current_user,
)
from app.application.menu_favorite_service import MenuFavoriteService
from app.core.database import get_db
from app.infrastructure.db.bbps_models import (
    BbpsBillFetchHistoryModel,
    BbpsCategoryModel,
    BbpsPaymentRequestHistoryModel,
    BbpsReversalHistoryModel,
    BbpsServiceModel,
    BbpsStatusCheckHistoryModel,
    BbpsTransactionAuditLogModel,
    BbpsTransactionModel,
    BbpsVendorServiceMappingModel,
    NEAR4YOU_COMPANY_REF_ID,
)

router = APIRouter(prefix="/bbps/cc", tags=["Near4You Unified BBPS (Phase 1 CC)"])


async def verify_near4you_member(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    if int(identity.company_ref_id) != NEAR4YOU_COMPANY_REF_ID:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access Denied: Near4You BBPS is exclusively enabled for Near4You.",
        )
    sub_uuid = uuid.UUID(str(payload.get("sub") or identity.user_public_id))
    user_ref_id = int(identity.retailer_ref_id or identity.user_ref_id or 0)
    return {
        "user_uuid": sub_uuid,
        "user_ref_id": user_ref_id,
        "user_type_ref_id": int(identity.user_type_ref_id or (1 if identity.is_admin else 2)),
        "retailer_code": identity.retailer_code,
        "actor_email": identity.actor_email,
        "is_admin": identity.is_admin,
        "company_ref_id": NEAR4YOU_COMPANY_REF_ID,
    }


def _require_admin(caller: Dict[str, Any]) -> None:
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Near4You Admin authorization required.")


class FetchBillIn(BaseModel):
    biller_id: str = Field(..., min_length=2, max_length=100)
    biller_name: Optional[str] = Field(None, max_length=200)
    card_number: str = Field(..., min_length=15, max_length=25)
    mobile_no: str = Field(..., min_length=10, max_length=10, pattern=r"^\d{10}$")
    save_card: bool = False


class PayBillIn(BaseModel):
    order_id: str = Field(..., min_length=6, max_length=80)
    payment_mode: str = Field("FULL", pattern=r"^(FULL|MINIMUM)$")
    confirmed_amount: Optional[float] = Field(None, gt=0)
    customer_pan: Optional[str] = Field(None, max_length=20)
    card_number: Optional[str] = Field(None, max_length=25)
    mock_scenario: Optional[str] = Field(None, description="Test Mode scenario (SUCCESS, FAILED, PENDING, TIMEOUT, REVERSED)")


class VendorUpsertIn(BaseModel):
    vendor_code: str = Field(..., min_length=2, max_length=50)
    vendor_name: str = Field(..., min_length=2, max_length=120)
    base_url: str = Field(..., min_length=8, max_length=255)
    authorised_key: Optional[str] = None
    token_key: Optional[str] = None
    priority: int = Field(1, ge=1, le=100)
    is_active: bool = True


class VendorToggleIn(BaseModel):
    is_active: bool


class ServiceConfigIn(BaseModel):
    is_enabled: bool = True
    active_vendor_code: Optional[str] = None
    mdr_percent: float = Field(0.0, ge=0, le=100)
    fixed_charge: float = Field(0.0, ge=0)
    gst_percent: float = Field(18.0, ge=0, le=100)
    calc_method: str = Field("PERCENT_PLUS_FIXED", pattern="^(PERCENT_ONLY|FIXED_ONLY|PERCENT_PLUS_FIXED)$")


# ------------------------------------------------------------------
# Retailer Endpoints (Near4You Only -> Unified `bbps_transactions`)
# ------------------------------------------------------------------


@router.get("/billers")
async def get_cc_billers(
    refresh: bool = Query(False),
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    try:
        cc_mode = await ServiceTestModeGuard.resolve(db, caller["company_ref_id"], "CREDIT_CARD")
        if cc_mode.is_test_mode:
            from app.infrastructure.db.bbps_models import BbpsBillerMasterModel
            cached = (
                await db.execute(
                    select(BbpsBillerMasterModel).where(BbpsBillerMasterModel.company_ref_id == caller["company_ref_id"])
                )
            ).scalars().all()
            if cached:
                return {
                    "code": 200,
                    "success": True,
                    "vendor_code": "MOCK_BBPS",
                    "vendor_name": "Mock BBPS (Test Mode)",
                    "source": "mock",
                    "execution_mode": "TEST",
                    "billers": [
                        {
                            "biller_ref_id": c.bbps_biller_master_ref_id,
                            "billerId": c.biller_id,
                            "billerName": c.biller_name,
                            "categoryKey": "C15",
                            "categoryName": "Credit Card",
                            "icon": c.icon_url,
                        }
                        for c in cached
                    ],
                }
            return {
                "code": 200,
                "success": True,
                "vendor_code": "MOCK_BBPS",
                "vendor_name": "Mock BBPS (Test Mode)",
                "source": "mock",
                "execution_mode": "TEST",
                "billers": [
                    {"biller_ref_id": 1, "billerId": "HDFC00000NAT01", "billerName": "HDFC Bank Credit Card", "categoryKey": "C15", "categoryName": "Credit Card", "icon": None},
                    {"biller_ref_id": 2, "billerId": "ICIC00000NAT01", "billerName": "ICICI Bank Credit Card", "categoryKey": "C15", "categoryName": "Credit Card", "icon": None},
                    {"biller_ref_id": 3, "billerId": "SBIN00000NAT01", "billerName": "SBI Credit Card", "categoryKey": "C15", "categoryName": "Credit Card", "icon": None},
                    {"biller_ref_id": 4, "billerId": "UTIB00000NAT01", "billerName": "Axis Bank Credit Card", "categoryKey": "C15", "categoryName": "Credit Card", "icon": None},
                ],
            }
        res = await bbps_unified_service.get_billers(db=db, company_ref_id=caller["company_ref_id"], force_refresh=refresh)
        return {"code": 200, "success": True, **res}
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(pe))
    except RuntimeError as re:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(re))


@router.post("/fetch-bill")
async def fetch_cc_bill(
    req: FetchBillIn,
    request: Request,
    caller: dict = Depends(verify_near4you_member),
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        data = await bbps_unified_service.fetch_bill(
            db=db,
            company_ref_id=caller["company_ref_id"],
            user_ref_id=caller["user_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_uuid=caller["user_uuid"],
            user_code=caller.get("retailer_code"),
            user_name=caller.get("actor_email") or caller.get("retailer_code"),
            biller_id=req.biller_id,
            biller_name=req.biller_name,
            card_number=req.card_number,
            mobile_no=req.mobile_no,
        )
        saved_card_info: Optional[Dict[str, Any]] = None
        if req.save_card:
            from app.application.retailer_card_service import RetailerCardService

            identity = await MenuFavoriteService.resolve_authenticated_identity(
                db=db, request=request, token_payload=payload, current_user=current_user
            )
            raw_card = "".join(ch for ch in (req.card_number or "") if ch.isdigit())
            saved_res = await RetailerCardService.upsert_card_from_bbps_fetch(
                db=db,
                identity=identity,
                biller_id=req.biller_id,
                biller_name=req.biller_name,
                raw_card=raw_card,
                mobile_no=req.mobile_no,
                fetched_bill=data,
            )
            saved_card_info = {
                "action": saved_res.get("action"),
                "ref_id": saved_res.get("card", {}).get("ref_id"),
                "masked_card_no": saved_res.get("card", {}).get("masked_card_no"),
            }
        return {"code": 200, "success": True, "bill": data, "saved_card": saved_card_info}
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))
    except RuntimeError as re:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(re))


@router.post("/pay")
async def confirm_and_pay_cc_bill(
    req: PayBillIn,
    caller: dict = Depends(verify_near4you_member),
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await bbps_unified_service.confirm_and_pay(
            db=db,
            company_ref_id=caller["company_ref_id"],
            user_ref_id=caller["user_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_uuid=caller["user_uuid"],
            user_code=caller.get("retailer_code"),
            actor_email=caller.get("actor_email") or caller.get("retailer_code") or "retailer",
            order_id=req.order_id,
            payment_mode=req.payment_mode,
            confirmed_amount=req.confirmed_amount,
            customer_pan=req.customer_pan,
            card_number=req.card_number,
            mock_scenario=req.mock_scenario,
            allow_mock_scenario_control=is_authorized_test_controller(payload, current_user),
        )
        return {"code": 200, "success": True, "transaction": txn}
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(pe))
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.get("/status/{order_id}")
async def check_cc_bill_status(
    order_id: str,
    mock_scenario: Optional[str] = Query(None),
    caller: dict = Depends(verify_near4you_member),
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await bbps_unified_service.check_status(
            db=db,
            company_ref_id=caller["company_ref_id"],
            order_id=order_id,
            user_ref_id=caller["user_ref_id"],
            is_admin=bool(caller.get("is_admin")),
            actor_email=caller.get("actor_email") or "system",
            mock_scenario=mock_scenario,
            allow_mock_scenario_control=is_authorized_test_controller(payload, current_user),
        )
        return {"code": 200, "success": True, "transaction": txn}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except RuntimeError as re:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(re))


@router.get("/transactions")
async def list_retailer_cc_transactions(
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    await bbps_unified_service.ensure_tables_and_seed(db)
    stmt = select(BbpsTransactionModel).where(
        BbpsTransactionModel.company_ref_id == caller["company_ref_id"],
        BbpsTransactionModel.user_ref_id == caller["user_ref_id"],
    )
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(BbpsTransactionModel.bbps_status == status_filter.upper())
    rows = (await db.execute(stmt.order_by(desc(BbpsTransactionModel.created_at)).limit(limit))).scalars().all()
    return {"code": 200, "success": True, "items": [bbps_unified_service.serialize_transaction(r) for r in rows]}


@router.get("/transactions/{order_id}")
async def get_cc_transaction_detail(
    order_id: str,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    await bbps_unified_service.ensure_tables_and_seed(db)
    stmt = select(BbpsTransactionModel).where(
        BbpsTransactionModel.company_ref_id == caller["company_ref_id"],
        BbpsTransactionModel.order_id == order_id.strip(),
    )
    if not caller.get("is_admin"):
        stmt = stmt.where(BbpsTransactionModel.user_ref_id == caller["user_ref_id"])
    row = (await db.execute(stmt)).scalars().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
    return {"code": 200, "success": True, "transaction": bbps_unified_service.serialize_transaction(row)}


# ------------------------------------------------------------------
# Admin Endpoints (Near4You Admin Only)
# ------------------------------------------------------------------


@router.get("/admin/categories")
async def admin_list_categories(caller: dict = Depends(verify_near4you_member), db: AsyncSession = Depends(get_db)):
    _require_admin(caller)
    await bbps_unified_service.ensure_tables_and_seed(db)
    cats = (await db.execute(select(BbpsCategoryModel).order_by(BbpsCategoryModel.bbps_categories_ref_id.asc()))).scalars().all()
    svcs = (await db.execute(select(BbpsServiceModel).order_by(BbpsServiceModel.bbps_services_ref_id.asc()))).scalars().all()
    return {
        "code": 200,
        "success": True,
        "categories": [{"category_ref_id": c.bbps_categories_ref_id, "category_code": c.category_code, "category_name": c.category_name, "api_category_key": c.api_category_key, "is_active": c.is_active} for c in cats],
        "services": [{"service_ref_id": s.bbps_services_ref_id, "category_ref_id": s.category_ref_id, "service_code": s.service_code, "service_name": s.service_name, "is_active": s.is_active} for s in svcs],
    }


@router.get("/admin/vendors")
async def admin_list_vendors(caller: dict = Depends(verify_near4you_member), db: AsyncSession = Depends(get_db)):
    _require_admin(caller)
    return {"code": 200, "success": True, "vendors": await bbps_unified_service.list_vendors(db, caller["company_ref_id"])}


@router.get("/admin/vendor-mappings")
async def admin_list_vendor_mappings(caller: dict = Depends(verify_near4you_member), db: AsyncSession = Depends(get_db)):
    _require_admin(caller)
    await bbps_unified_service.ensure_tables_and_seed(db)
    rows = (
        await db.execute(
            select(BbpsVendorServiceMappingModel).where(
                BbpsVendorServiceMappingModel.company_ref_id == caller["company_ref_id"]
            )
        )
    ).scalars().all()
    return {
        "code": 200,
        "success": True,
        "mappings": [
            {
                "mapping_ref_id": m.bbps_vendor_service_mapping_ref_id,
                "company_ref_id": m.company_ref_id,
                "vendor_ref_id": m.vendor_ref_id,
                "category_ref_id": m.category_ref_id,
                "service_ref_id": m.service_ref_id,
                "biller_ref_id": m.biller_ref_id,
                "priority": m.priority,
                "is_enabled": m.is_enabled,
            }
            for m in rows
        ],
    }


@router.post("/admin/vendors")
async def admin_upsert_vendor(
    req: VendorUpsertIn,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    try:
        v = await bbps_unified_service.upsert_vendor(
            db=db,
            company_ref_id=caller["company_ref_id"],
            vendor_code=req.vendor_code,
            vendor_name=req.vendor_name,
            base_url=req.base_url,
            authorised_key=req.authorised_key,
            token_key=req.token_key,
            priority=req.priority,
            is_active=req.is_active,
            actor_email=caller.get("actor_email") or "admin",
        )
        return {"code": 200, "success": True, "vendor": v, "msg": f"Vendor {v['vendor_code']} saved."}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.post("/admin/vendors/{vendor_code}/toggle")
async def admin_toggle_vendor(
    vendor_code: str,
    req: VendorToggleIn,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    try:
        v = await bbps_unified_service.toggle_vendor(
            db, caller["company_ref_id"], vendor_code, req.is_active, caller.get("actor_email") or "admin"
        )
        return {"code": 200, "success": True, "vendor": v}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.get("/admin/config")
async def admin_get_cc_config(caller: dict = Depends(verify_near4you_member), db: AsyncSession = Depends(get_db)):
    _require_admin(caller)
    cfg = await bbps_unified_service.get_service_config(db, caller["company_ref_id"])
    return {"code": 200, "success": True, "config": cfg}


@router.post("/admin/config")
async def admin_save_cc_config(
    req: ServiceConfigIn,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    cfg = await bbps_unified_service.save_service_config(
        db=db,
        company_ref_id=caller["company_ref_id"],
        is_enabled=req.is_enabled,
        active_vendor_code=req.active_vendor_code,
        mdr_percent=req.mdr_percent,
        fixed_charge=req.fixed_charge,
        gst_percent=req.gst_percent,
        calc_method=req.calc_method,
        actor_email=caller.get("actor_email") or "admin",
    )
    return {"code": 200, "success": True, "config": cfg, "msg": "BBPS configuration saved."}


@router.get("/admin/balance")
async def admin_get_vendor_balance(caller: dict = Depends(verify_near4you_member), db: AsyncSession = Depends(get_db)):
    _require_admin(caller)
    try:
        cc_mode = await ServiceTestModeGuard.resolve(db, caller["company_ref_id"], "CREDIT_CARD")
        if cc_mode.is_test_mode:
            return {
                "code": 200,
                "success": True,
                "vendor_code": "MOCK_BBPS",
                "vendor_name": "Mock BBPS (Test Mode)",
                "balance": 500000.0,
                "is_mock": True,
                "execution_mode": "TEST",
            }
        return {"code": 200, "success": True, **(await bbps_unified_service.get_vendor_balance(db, caller["company_ref_id"]))}
    except (PermissionError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.get("/admin/reports")
async def admin_bbps_reports(
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    biller: Optional[str] = Query(None),
    vendor_ref_id: Optional[int] = Query(None),
    category_ref_id: Optional[int] = Query(None),
    service_ref_id: Optional[int] = Query(None),
    user_type_ref_id: Optional[int] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    await bbps_unified_service.ensure_tables_and_seed(db)
    stmt = select(BbpsTransactionModel).where(BbpsTransactionModel.company_ref_id == caller["company_ref_id"])
    if vendor_ref_id is not None:
        stmt = stmt.where(BbpsTransactionModel.vendor_ref_id == vendor_ref_id)
    if category_ref_id is not None:
        stmt = stmt.where(BbpsTransactionModel.category_ref_id == category_ref_id)
    if service_ref_id is not None:
        stmt = stmt.where(BbpsTransactionModel.service_ref_id == service_ref_id)
    if user_type_ref_id is not None:
        stmt = stmt.where(BbpsTransactionModel.user_type_ref_id == user_type_ref_id)
    if status_filter and status_filter.upper() != "ALL":
        if status_filter.upper() == "REVERSED":
            stmt = stmt.where(BbpsTransactionModel.reversal_status == "REVERSED")
        else:
            stmt = stmt.where(BbpsTransactionModel.bbps_status == status_filter.upper())
    if biller and biller.strip():
        q = f"%{biller.strip()}%"
        stmt = stmt.where(or_(BbpsTransactionModel.biller_name.ilike(q), BbpsTransactionModel.biller_id.ilike(q)))
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                BbpsTransactionModel.order_id.ilike(q),
                BbpsTransactionModel.bbps_operator_id.ilike(q),
                BbpsTransactionModel.bbps_txn_id.ilike(q),
                BbpsTransactionModel.fetch_ref_id.ilike(q),
                BbpsTransactionModel.user_code.ilike(q),
                BbpsTransactionModel.user_name.ilike(q),
            )
        )
    if date_from:
        stmt = stmt.where(BbpsTransactionModel.created_at >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
    if date_to:
        stmt = stmt.where(BbpsTransactionModel.created_at <= datetime.fromisoformat(f"{date_to}T23:59:59+00:00"))

    rows = (await db.execute(stmt.order_by(desc(BbpsTransactionModel.created_at)).limit(limit))).scalars().all()
    return {"code": 200, "success": True, "count": len(rows), "items": [bbps_unified_service.serialize_transaction(r) for r in rows]}


@router.get("/admin/transactions/{order_id}/history")
async def admin_bbps_txn_history(
    order_id: str,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    await bbps_unified_service.ensure_tables_and_seed(db)
    txn = (
        await db.execute(
            select(BbpsTransactionModel).where(
                BbpsTransactionModel.order_id == order_id.strip(),
                BbpsTransactionModel.company_ref_id == caller["company_ref_id"],
            )
        )
    ).scalars().first()
    if not txn:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")

    tid = txn.bbps_transactions_ref_id
    fetches = (await db.execute(select(BbpsBillFetchHistoryModel).where(BbpsBillFetchHistoryModel.bbps_transactions_ref_id == tid))).scalars().all()
    pays = (await db.execute(select(BbpsPaymentRequestHistoryModel).where(BbpsPaymentRequestHistoryModel.bbps_transactions_ref_id == tid))).scalars().all()
    checks = (await db.execute(select(BbpsStatusCheckHistoryModel).where(BbpsStatusCheckHistoryModel.bbps_transactions_ref_id == tid))).scalars().all()
    revs = (await db.execute(select(BbpsReversalHistoryModel).where(BbpsReversalHistoryModel.bbps_transactions_ref_id == tid))).scalars().all()
    audits = (await db.execute(select(BbpsTransactionAuditLogModel).where(BbpsTransactionAuditLogModel.bbps_transactions_ref_id == tid))).scalars().all()
    return {
        "code": 200,
        "success": True,
        "transaction": bbps_unified_service.serialize_transaction(txn),
        "bill_fetches": [{"fetch_ref_id": f.fetch_ref_id, "created_at": f.created_at.isoformat()} for f in fetches],
        "payment_requests": [{"vendor_txn_id": p.vendor_txn_id, "status_code": p.status_code, "created_at": p.created_at.isoformat()} for p in pays],
        "status_checks": [{"checked_status": c.checked_status, "created_at": c.created_at.isoformat()} for c in checks],
        "reversals": [{"reversal_txn_id": r.reversal_txn_id, "reversal_amount": float(r.reversal_amount), "reversal_status": r.reversal_status} for r in revs],
        "audit_logs": [{"event_type": a.event_type, "actor_email": a.actor_email, "details": a.details, "created_at": a.created_at.isoformat()} for a in audits],
    }


@router.get("/admin/reports/export")
async def admin_bbps_reports_export(
    status_filter: Optional[str] = Query(None, alias="status"),
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    await bbps_unified_service.ensure_tables_and_seed(db)
    stmt = select(BbpsTransactionModel).where(BbpsTransactionModel.company_ref_id == caller["company_ref_id"])
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(BbpsTransactionModel.bbps_status == status_filter.upper())
    rows = (await db.execute(stmt.order_by(desc(BbpsTransactionModel.created_at)).limit(1000))).scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Order ID", "Vendor", "Category", "Service", "Retailer", "Biller", "Masked Identifier",
        "Bill Number", "Bill Amount", "Service Charge", "GST", "Total Debit", "BBPS Ref",
        "Payment Status", "Wallet Debit Status", "Reversal Status", "Created At",
    ])
    for r in rows:
        writer.writerow([
            r.order_id, r.vendor_code, r.category_name, r.service_name,
            r.user_name or r.user_code, r.biller_name, r.masked_identifier, r.bill_number,
            float(r.bill_amount), float(r.service_charge), float(r.gst_amount), float(r.total_debit),
            r.bbps_operator_id or r.bbps_txn_id or "", r.bbps_status, r.wallet_debit_status,
            r.reversal_status, r.created_at.isoformat() if r.created_at else "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=near4you_bbps_unified_report.csv"},
    )
