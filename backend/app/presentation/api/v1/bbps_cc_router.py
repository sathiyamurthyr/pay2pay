"""
Near4You Credit Card Bill Payment (BBPS) Router.
Strictly isolated to Near4You (company_ref_id == 1). All other companies receive HTTP 403.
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

from app.application.bbps_cc_service import bbps_cc_service
from app.application.dependencies import (
    get_current_token_payload,
    get_optional_current_user,
)
from app.application.menu_favorite_service import MenuFavoriteService
from app.core.database import get_db
from app.infrastructure.db.bbps_cc_models import (
    BbpsCcTransactionModel,
    NEAR4YOU_COMPANY_REF_ID,
)

router = APIRouter(prefix="/bbps/cc", tags=["Near4You Credit Card BBPS"])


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
            detail="Access Denied: Near4You Credit Card BBPS is exclusively enabled for Near4You.",
        )
    sub_uuid = uuid.UUID(str(payload.get("sub") or identity.user_public_id))
    return {
        "user_id": sub_uuid,
        "user_ref_id": identity.user_ref_id,
        "retailer_ref_id": identity.retailer_ref_id,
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
    card_number: str = Field(..., min_length=12, max_length=25)
    mobile_no: str = Field(..., min_length=10, max_length=15)


class PayBillIn(BaseModel):
    order_id: str = Field(..., min_length=6, max_length=80)
    confirmed_amount: Optional[float] = Field(None, gt=0)
    customer_pan: Optional[str] = Field(None, max_length=20)
    card_number: Optional[str] = Field(None, max_length=25)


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
# Retailer Endpoints (Near4You Only)
# ------------------------------------------------------------------


@router.get("/billers")
async def get_cc_billers(
    refresh: bool = Query(False),
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    try:
        res = await bbps_cc_service.get_billers(db=db, force_refresh=refresh)
        return {"code": 200, "success": True, **res}
    except PermissionError as pe:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(pe))
    except RuntimeError as re:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(re))


@router.post("/fetch-bill")
async def fetch_cc_bill(
    req: FetchBillIn,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    try:
        data = await bbps_cc_service.fetch_bill(
            db=db,
            retailer_id=caller["user_id"],
            retailer_ref_id=caller.get("retailer_ref_id"),
            retailer_code=caller.get("retailer_code"),
            retailer_name=caller.get("actor_email") or caller.get("retailer_code"),
            biller_id=req.biller_id,
            biller_name=req.biller_name,
            card_number=req.card_number,
            mobile_no=req.mobile_no,
        )
        return {"code": 200, "success": True, "bill": data}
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
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await bbps_cc_service.confirm_and_pay(
            db=db,
            retailer_id=caller["user_id"],
            retailer_ref_id=caller.get("retailer_ref_id"),
            retailer_code=caller.get("retailer_code"),
            actor_email=caller.get("actor_email") or caller.get("retailer_code") or "retailer",
            order_id=req.order_id,
            confirmed_amount=req.confirmed_amount,
            customer_pan=req.customer_pan,
            card_number=req.card_number,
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
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await bbps_cc_service.check_status(
            db=db,
            order_id=order_id,
            retailer_id=caller["user_id"],
            is_admin=bool(caller.get("is_admin")),
            actor_email=caller.get("actor_email") or "system",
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
    await bbps_cc_service.ensure_tables(db)
    stmt = select(BbpsCcTransactionModel).where(
        BbpsCcTransactionModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
        BbpsCcTransactionModel.retailer_id == caller["user_id"],
    )
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(BbpsCcTransactionModel.bbps_status == status_filter.upper())
    rows = (await db.execute(stmt.order_by(desc(BbpsCcTransactionModel.created_at)).limit(limit))).scalars().all()
    return {"code": 200, "success": True, "items": [bbps_cc_service.serialize_transaction(r) for r in rows]}


@router.get("/transactions/{order_id}")
async def get_cc_transaction_detail(
    order_id: str,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    await bbps_cc_service.ensure_tables(db)
    stmt = select(BbpsCcTransactionModel).where(
        BbpsCcTransactionModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
        BbpsCcTransactionModel.order_id == order_id.strip(),
    )
    if not caller.get("is_admin"):
        stmt = stmt.where(BbpsCcTransactionModel.retailer_id == caller["user_id"])
    row = (await db.execute(stmt)).scalars().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")
    return {"code": 200, "success": True, "transaction": bbps_cc_service.serialize_transaction(row)}


# ------------------------------------------------------------------
# Admin Endpoints (Near4You Admin Only)
# ------------------------------------------------------------------


@router.get("/admin/vendors")
async def admin_list_vendors(caller: dict = Depends(verify_near4you_member), db: AsyncSession = Depends(get_db)):
    _require_admin(caller)
    return {"code": 200, "success": True, "vendors": await bbps_cc_service.list_vendors(db)}


@router.post("/admin/vendors")
async def admin_upsert_vendor(
    req: VendorUpsertIn,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    try:
        v = await bbps_cc_service.upsert_vendor(
            db=db,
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
        v = await bbps_cc_service.toggle_vendor(db, vendor_code, req.is_active, caller.get("actor_email") or "admin")
        return {"code": 200, "success": True, "vendor": v}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.get("/admin/config")
async def admin_get_cc_config(caller: dict = Depends(verify_near4you_member), db: AsyncSession = Depends(get_db)):
    _require_admin(caller)
    cfg = await bbps_cc_service.get_service_config(db)
    return {"code": 200, "success": True, "config": bbps_cc_service.serialize_service_config(cfg)}


@router.post("/admin/config")
async def admin_save_cc_config(
    req: ServiceConfigIn,
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    cfg = await bbps_cc_service.save_service_config(
        db=db,
        is_enabled=req.is_enabled,
        active_vendor_code=req.active_vendor_code,
        mdr_percent=req.mdr_percent,
        fixed_charge=req.fixed_charge,
        gst_percent=req.gst_percent,
        calc_method=req.calc_method,
        actor_email=caller.get("actor_email") or "admin",
    )
    return {"code": 200, "success": True, "config": cfg, "msg": "Credit Card BBPS configuration saved."}


@router.get("/admin/balance")
async def admin_get_vendor_balance(caller: dict = Depends(verify_near4you_member), db: AsyncSession = Depends(get_db)):
    _require_admin(caller)
    try:
        return {"code": 200, "success": True, **(await bbps_cc_service.get_vendor_balance(db))}
    except (PermissionError, RuntimeError) as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


@router.get("/admin/reports")
async def admin_bbps_reports(
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    biller: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    await bbps_cc_service.ensure_tables(db)
    stmt = select(BbpsCcTransactionModel).where(BbpsCcTransactionModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID)
    if status_filter and status_filter.upper() != "ALL":
        if status_filter.upper() == "REVERSED":
            stmt = stmt.where(BbpsCcTransactionModel.reversal_status == "REVERSED")
        else:
            stmt = stmt.where(BbpsCcTransactionModel.bbps_status == status_filter.upper())
    if biller and biller.strip():
        q = f"%{biller.strip()}%"
        stmt = stmt.where(or_(BbpsCcTransactionModel.biller_name.ilike(q), BbpsCcTransactionModel.biller_id.ilike(q)))
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                BbpsCcTransactionModel.order_id.ilike(q),
                BbpsCcTransactionModel.bbps_operator_id.ilike(q),
                BbpsCcTransactionModel.bbps_txn_id.ilike(q),
                BbpsCcTransactionModel.fetch_ref_id.ilike(q),
                BbpsCcTransactionModel.retailer_code.ilike(q),
                BbpsCcTransactionModel.retailer_name.ilike(q),
            )
        )
    if date_from:
        stmt = stmt.where(BbpsCcTransactionModel.created_at >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
    if date_to:
        stmt = stmt.where(BbpsCcTransactionModel.created_at <= datetime.fromisoformat(f"{date_to}T23:59:59+00:00"))

    rows = (await db.execute(stmt.order_by(desc(BbpsCcTransactionModel.created_at)).limit(limit))).scalars().all()
    return {"code": 200, "success": True, "count": len(rows), "items": [bbps_cc_service.serialize_transaction(r) for r in rows]}


@router.get("/admin/reports/export")
async def admin_bbps_reports_export(
    status_filter: Optional[str] = Query(None, alias="status"),
    caller: dict = Depends(verify_near4you_member),
    db: AsyncSession = Depends(get_db),
):
    _require_admin(caller)
    await bbps_cc_service.ensure_tables(db)
    stmt = select(BbpsCcTransactionModel).where(BbpsCcTransactionModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID)
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(BbpsCcTransactionModel.bbps_status == status_filter.upper())
    rows = (await db.execute(stmt.order_by(desc(BbpsCcTransactionModel.created_at)).limit(1000))).scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Order ID", "Retailer", "Service", "Biller", "Masked Card", "Bill Number",
        "Bill Amount", "Service Charge", "GST", "Total Debit", "BBPS Ref",
        "Payment Status", "Wallet Debit Status", "Reversal Status", "Created At",
    ])
    for r in rows:
        writer.writerow([
            r.order_id, r.retailer_name or r.retailer_code, r.service_name, r.biller_name,
            r.masked_card_number, r.bill_number, float(r.bill_amount), float(r.service_charge),
            float(r.gst_amount), float(r.total_debit), r.bbps_operator_id or r.bbps_txn_id or "",
            r.bbps_status, r.wallet_debit_status, r.reversal_status,
            r.created_at.isoformat() if r.created_at else "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=near4you_bbps_cc_report.csv"},
    )
