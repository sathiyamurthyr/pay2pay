"""
Admin Enterprise MDR & Commercial Charges Management Router.

Strictly Admin-only (HTTP 403 for retailers).
Manages:
- Vendor Commercial Charges (internal cost + audit + profitability ONLY)
- Near4You Commercial Charges (retailer-facing commercial charges + GST)
- GST Configuration & Live Calculation Simulator
- Commercial Configuration History
- Commercial Audit Report (+ CSV Export)
- Profitability Report
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.commercial_charges_service import CommercialChargesService
from app.application.dependencies import (
    get_current_token_payload,
    get_optional_current_user,
)
from app.application.menu_favorite_service import MenuFavoriteService
from app.core.database import get_db

router = APIRouter(prefix="/admin/commercial", tags=["Admin Commercial & MDR Management"])


async def require_commercial_admin(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    if not identity.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin authorization required for Commercial & MDR Management.",
        )
    role_upper = str(payload.get("role") or payload.get("user_type") or "").upper()
    is_super_admin = role_upper in ("SUPER_ADMIN", "SUPERADMIN")
    return {
        "company_ref_id": int(identity.company_ref_id),
        "is_super_admin": is_super_admin,
        "actor_email": identity.actor_email or identity.retailer_code or "admin",
    }


def _resolve_company_scope(admin: Dict[str, Any], requested_cmp: Optional[int]) -> Optional[int]:
    if admin["is_super_admin"]:
        return requested_cmp
    if requested_cmp is not None and int(requested_cmp) != admin["company_ref_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company access denied.")
    return admin["company_ref_id"]


class VendorChargeIn(BaseModel):
    cmp_ref_id: int = Field(..., ge=1)
    vendor_ref_id: int = Field(..., ge=1)
    service_ref_id: int = Field(..., ge=1)
    charge_type: str = Field("FIXED", pattern=r"^(FIXED|PERCENTAGE|PERCENT_PLUS_FIXED|PERCENT_ONLY|FIXED_ONLY)$")
    charge_value: float = Field(0.0, ge=0)
    fixed_charge: float = Field(0.0, ge=0)
    min_charge: Optional[float] = Field(None, ge=0)
    max_charge: Optional[float] = Field(None, ge=0)
    gst_applicable: bool = False
    gst_rate: float = Field(0.0, ge=0, le=100)
    effective_from: Optional[datetime] = None
    effective_to: Optional[datetime] = None
    is_enabled: bool = True
    notes: Optional[str] = Field(None, max_length=500)


class CompanyChargeIn(BaseModel):
    cmp_ref_id: int = Field(..., ge=1)
    service_ref_id: int = Field(..., ge=1)
    charge_type: str = Field("FIXED", pattern=r"^(FIXED|PERCENTAGE|PERCENT_PLUS_FIXED|PERCENT_ONLY|FIXED_ONLY)$")
    charge_value: float = Field(0.0, ge=0)
    fixed_charge: float = Field(0.0, ge=0)
    min_charge: Optional[float] = Field(None, ge=0)
    max_charge: Optional[float] = Field(None, ge=0)
    gst_applicable: bool = False
    gst_rate: float = Field(0.0, ge=0, le=100)
    effective_from: Optional[datetime] = None
    effective_to: Optional[datetime] = None
    is_enabled: bool = True
    notes: Optional[str] = Field(None, max_length=500)


class N4yChargeIn(BaseModel):
    cmp_ref_id: int = Field(..., ge=1)
    vendor_ref_id: int = Field(..., ge=1)
    service_ref_id: int = Field(..., ge=1)
    charge_type: str = Field("FIXED", pattern=r"^(FIXED|PERCENTAGE|PERCENT_PLUS_FIXED|PERCENT_ONLY|FIXED_ONLY)$")
    charge_value: float = Field(0.0, ge=0)
    fixed_charge: float = Field(0.0, ge=0)
    min_charge: Optional[float] = Field(None, ge=0)
    max_charge: Optional[float] = Field(None, ge=0)
    gst_applicable: bool = True
    gst_rate: float = Field(18.0, ge=0, le=100)
    tax_calc_basis: str = Field("ON_N4Y_CHARGE", max_length=40)
    effective_from: Optional[datetime] = None
    effective_to: Optional[datetime] = None
    is_enabled: bool = True
    notes: Optional[str] = Field(None, max_length=500)


class ToggleIn(BaseModel):
    is_enabled: bool


class SimulateIn(BaseModel):
    cmp_ref_id: int = Field(..., ge=1)
    vendor_ref_id: int = Field(..., ge=1)
    service_ref_id: int = Field(..., ge=1)
    txn_amount: float = Field(..., gt=0)


class MdrMatrixInlineIn(BaseModel):
    cmp_ref_id: int = Field(..., ge=1)
    vendor_ref_id: int = Field(..., ge=1)
    service_ref_id: int = Field(..., ge=1)
    charge_type: str = Field(..., pattern=r"^(FIXED|PERCENTAGE)$")
    rate: float = Field(..., ge=0)
    vgst_rate: float = Field(0.0, ge=0, le=100)
    cmp_mdr: float = Field(..., ge=0)
    cgst_rate: float = Field(0.0, ge=0, le=100)
    is_enabled: bool = True
    sample_amount: float = Field(10000.0, gt=0)


@router.get("/metadata")
async def get_commercial_metadata(
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scope_cmp = None if admin["is_super_admin"] else admin["company_ref_id"]
    data = await CommercialChargesService.get_metadata(db, scoped_cmp_ref_id=scope_cmp)
    return {"code": 200, "success": True, **data}


@router.get("/vendor-charges")
async def list_vendor_charges(
    cmp_ref_id: Optional[int] = Query(None),
    vendor_ref_id: Optional[int] = Query(None),
    service_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scoped_cmp = _resolve_company_scope(admin, cmp_ref_id)
    items = await CommercialChargesService.list_vendor_charges(db, scoped_cmp, vendor_ref_id, service_ref_id)
    return {"code": 200, "success": True, "items": items}


@router.post("/vendor-charges")
async def create_vendor_charge(
    req: VendorChargeIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    _resolve_company_scope(admin, req.cmp_ref_id)
    item = await CommercialChargesService.upsert_vendor_charge(
        db, actor_email=admin["actor_email"], payload=req.model_dump()
    )
    return {"code": 200, "success": True, "item": item}


@router.put("/vendor-charges/{config_ref_id}")
async def update_vendor_charge(
    config_ref_id: int,
    req: VendorChargeIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    _resolve_company_scope(admin, req.cmp_ref_id)
    try:
        item = await CommercialChargesService.upsert_vendor_charge(
            db, actor_email=admin["actor_email"], payload=req.model_dump(), config_ref_id=config_ref_id
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.patch("/vendor-charges/{config_ref_id}/toggle")
async def toggle_vendor_charge(
    config_ref_id: int,
    req: ToggleIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await CommercialChargesService.upsert_vendor_charge(
            db, actor_email=admin["actor_email"], payload={"is_enabled": req.is_enabled}, config_ref_id=config_ref_id
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.get("/n4y-charges")
async def list_n4y_charges(
    cmp_ref_id: Optional[int] = Query(None),
    vendor_ref_id: Optional[int] = Query(None),
    service_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scoped_cmp = _resolve_company_scope(admin, cmp_ref_id)
    items = await CommercialChargesService.list_n4y_charges(db, scoped_cmp, vendor_ref_id, service_ref_id)
    return {"code": 200, "success": True, "items": items}


@router.post("/n4y-charges")
async def create_n4y_charge(
    req: N4yChargeIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    _resolve_company_scope(admin, req.cmp_ref_id)
    item = await CommercialChargesService.upsert_n4y_charge(
        db, actor_email=admin["actor_email"], payload=req.model_dump()
    )
    return {"code": 200, "success": True, "item": item}


@router.put("/n4y-charges/{config_ref_id}")
async def update_n4y_charge(
    config_ref_id: int,
    req: N4yChargeIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    _resolve_company_scope(admin, req.cmp_ref_id)
    try:
        item = await CommercialChargesService.upsert_n4y_charge(
            db, actor_email=admin["actor_email"], payload=req.model_dump(), config_ref_id=config_ref_id
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.patch("/n4y-charges/{config_ref_id}/toggle")
async def toggle_n4y_charge(
    config_ref_id: int,
    req: ToggleIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await CommercialChargesService.upsert_n4y_charge(
            db, actor_email=admin["actor_email"], payload={"is_enabled": req.is_enabled}, config_ref_id=config_ref_id
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.get("/company-charges")
async def list_company_charges(
    cmp_ref_id: Optional[int] = Query(None),
    service_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scoped_cmp = _resolve_company_scope(admin, cmp_ref_id)
    items = await CommercialChargesService.list_company_charges(db, scoped_cmp, service_ref_id)
    return {"code": 200, "success": True, "items": items}


@router.post("/company-charges")
async def create_company_charge(
    req: CompanyChargeIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    _resolve_company_scope(admin, req.cmp_ref_id)
    try:
        item = await CommercialChargesService.upsert_company_charge(
            db, actor_email=admin["actor_email"], payload=req.model_dump()
        )
        return {"code": 200, "success": True, "item": item}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(ve))


@router.put("/company-charges/{config_ref_id}")
async def update_company_charge(
    config_ref_id: int,
    req: CompanyChargeIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    _resolve_company_scope(admin, req.cmp_ref_id)
    try:
        item = await CommercialChargesService.upsert_company_charge(
            db, actor_email=admin["actor_email"], payload=req.model_dump(), config_ref_id=config_ref_id
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(ve))


@router.patch("/company-charges/{config_ref_id}/toggle")
async def toggle_company_charge(
    config_ref_id: int,
    req: ToggleIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await CommercialChargesService.upsert_company_charge(
            db, actor_email=admin["actor_email"], payload={"is_enabled": req.is_enabled}, config_ref_id=config_ref_id
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(ve))


@router.get("/history")
async def get_commercial_history(
    cmp_ref_id: Optional[int] = Query(None),
    charge_scope: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scoped_cmp = _resolve_company_scope(admin, cmp_ref_id)
    items = await CommercialChargesService.list_history(db, cmp_ref_id=scoped_cmp, charge_scope=charge_scope, limit=limit)
    return {"code": 200, "success": True, "items": items}


@router.post("/simulate")
async def simulate_commercial_calculation(
    req: SimulateIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    _resolve_company_scope(admin, req.cmp_ref_id)
    res = await CommercialChargesService.calculate(
        db,
        cmp_ref_id=req.cmp_ref_id,
        vendor_ref_id=req.vendor_ref_id,
        service_ref_id=req.service_ref_id,
        txn_amount=req.txn_amount,
    )
    return {"code": 200, "success": True, "calculation": res}


@router.get("/audit")
async def get_commercial_audit(
    cmp_ref_id: Optional[int] = Query(None),
    vendor_ref_id: Optional[int] = Query(None),
    service_ref_id: Optional[int] = Query(None),
    txn_reference: Optional[str] = Query(None),
    txn_status: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scoped_cmp = _resolve_company_scope(admin, cmp_ref_id)
    items = await CommercialChargesService.get_audit_report(
        db,
        cmp_ref_id=scoped_cmp,
        vendor_ref_id=vendor_ref_id,
        service_ref_id=service_ref_id,
        txn_reference=txn_reference,
        txn_status=txn_status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return {"code": 200, "success": True, "count": len(items), "items": items}


@router.get("/audit/export")
async def export_commercial_audit_csv(
    cmp_ref_id: Optional[int] = Query(None),
    vendor_ref_id: Optional[int] = Query(None),
    service_ref_id: Optional[int] = Query(None),
    txn_status: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scoped_cmp = _resolve_company_scope(admin, cmp_ref_id)
    items = await CommercialChargesService.get_audit_report(
        db,
        cmp_ref_id=scoped_cmp,
        vendor_ref_id=vendor_ref_id,
        service_ref_id=service_ref_id,
        txn_status=txn_status,
        date_from=date_from,
        date_to=date_to,
        limit=2000,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Transaction Reference", "Company Ref", "Vendor Ref", "Service Ref",
        "Transaction Amount", "Vendor Commercial Charge (Internal)", "Company MDR (Internal)", "Near4You Commercial Charge",
        "Near4You GST", "Retailer Wallet Debit", "Gross Commercial Margin",
        "Transaction Status", "Transaction Date",
    ])
    for r in items:
        writer.writerow([
            r["txn_reference"], r["cmp_ref_id"], r["vendor_ref_id"], r["service_ref_id"],
            r["txn_amount"], r["vendor_commercial_charge"], r.get("company_commercial_charge", 0.0), r["n4y_commercial_charge"],
            r["n4y_gst_amount"], r["retailer_debit_amount"], r["gross_commercial_margin"],
            r["txn_status"], r["created_at"] or "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=commercial_audit_report.csv"},
    )


@router.get("/profitability")
async def get_commercial_profitability(
    cmp_ref_id: Optional[int] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scoped_cmp = _resolve_company_scope(admin, cmp_ref_id)
    report = await CommercialChargesService.get_profitability_report(
        db, cmp_ref_id=scoped_cmp, date_from=date_from, date_to=date_to
    )
    return {"code": 200, "success": True, **report}


@router.get("/mdr-matrix")
async def get_mdr_matrix(
    cmp_ref_id: Optional[int] = Query(None),
    vendor_ref_id: Optional[int] = Query(None),
    service_ref_id: Optional[int] = Query(None),
    service_scope: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    sample_amount: float = Query(10000.0, gt=0),
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    scoped_cmp = _resolve_company_scope(admin, cmp_ref_id) or admin["company_ref_id"]
    service_codes = None
    if service_scope:
        sc = service_scope.strip().upper()
        if sc == "RECHARGE":
            service_codes = ["MOBILE_PREPAID_RECHARGE", "MOBILE_POSTPAID_BILL"]
        elif sc == "ALL":
            service_codes = []
    items = await CommercialChargesService.get_mdr_matrix(
        db,
        cmp_ref_id=scoped_cmp,
        vendor_ref_id=vendor_ref_id,
        service_ref_id=service_ref_id,
        service_codes=service_codes,
        search=search,
        sample_amount=sample_amount,
    )
    return {"code": 200, "success": True, "items": items}


@router.put("/mdr-matrix/inline")
async def update_mdr_matrix_inline(
    req: MdrMatrixInlineIn,
    admin: Dict[str, Any] = Depends(require_commercial_admin),
    db: AsyncSession = Depends(get_db),
):
    _resolve_company_scope(admin, req.cmp_ref_id)
    try:
        item = await CommercialChargesService.upsert_mdr_matrix_inline(
            db,
            actor_email=admin["actor_email"],
            cmp_ref_id=req.cmp_ref_id,
            vendor_ref_id=req.vendor_ref_id,
            service_ref_id=req.service_ref_id,
            charge_type=req.charge_type,
            rate=req.rate,
            vgst_rate=req.vgst_rate,
            cmp_mdr=req.cmp_mdr,
            cgst_rate=req.cgst_rate,
            is_enabled=req.is_enabled,
            sample_amount=req.sample_amount,
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))
