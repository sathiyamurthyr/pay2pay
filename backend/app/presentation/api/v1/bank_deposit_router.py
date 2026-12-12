"""
Bank Deposit Slip & Credit Management API Router.

Admin Endpoints (strictly requires admin role & company/domain scope):
- GET    /admin/bank-deposits/banks
- POST   /admin/bank-deposits/banks
- PUT    /admin/bank-deposits/banks/{bank_ref_id}
- PATCH  /admin/bank-deposits/banks/{bank_ref_id}/toggle
- GET    /admin/bank-deposits/banks/{bank_ref_id}/history
- GET    /admin/bank-deposits/charges
- POST   /admin/bank-deposits/charges
- PATCH  /admin/bank-deposits/charges/{config_ref_id}/toggle
- GET    /admin/bank-deposits/submissions
- GET    /admin/bank-deposits/submissions/{slip_ref_id}
- PUT    /admin/bank-deposits/submissions/{slip_ref_id}
- POST   /admin/bank-deposits/submissions/{slip_ref_id}/approve
- POST   /admin/bank-deposits/submissions/{slip_ref_id}/reject
- POST   /admin/bank-deposits/submissions/{slip_ref_id}/request-correction

Retailer Endpoints (strictly scoped to authenticated retailer & company_ref_id):
- GET    /retailer/bank-deposits/banks
- GET    /retailer/bank-deposits/charge-preview
- GET    /retailer/bank-deposits
- POST   /retailer/bank-deposits
- GET    /retailer/bank-deposits/{slip_ref_id}
- PUT    /retailer/bank-deposits/{slip_ref_id}
- POST   /retailer/bank-deposits/{slip_ref_id}/upload-ack
"""

from __future__ import annotations

import os
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.bank_deposit_service import BankDepositService
from app.application.dependencies import get_current_token_payload, get_optional_current_user
from app.application.menu_favorite_service import MenuFavoriteService
from app.core.database import get_db
from app.infrastructure.db.models import RetailerModel

router = APIRouter(tags=["Bank Deposit Slip & Credit Management"])

UPLOAD_DIR = Path("uploads/bank-deposits")
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
ALLOWED_CONTENT_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/jpg"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


# ─── Schemas ──────────────────────────────────────────────────────────────────

class CompanyBankRequest(BaseModel):
    bank_name: str = Field(..., min_length=2, max_length=150)
    account_holder_name: str = Field(..., min_length=2, max_length=255)
    account_number: str = Field(..., min_length=4, max_length=50)
    ifsc_code: str = Field(..., min_length=4, max_length=20)
    branch_name: Optional[str] = Field(None, max_length=150)
    account_type: str = Field("CURRENT", max_length=30)
    is_enabled: bool = True
    remarks: Optional[str] = None


class ToggleBankRequest(BaseModel):
    is_enabled: Optional[bool] = None


class ChargeConfigRequest(BaseModel):
    config_ref_id: Optional[int] = None
    fixed_charge: float = Field(0.0, ge=0)
    percent_charge: float = Field(0.0, ge=0, le=100)
    min_charge: float = Field(0.0, ge=0)
    max_charge: float = Field(0.0, ge=0)
    gst_percent: float = Field(0.0, ge=0, le=100)
    effective_date: Optional[str] = None
    is_enabled: bool = True


class ToggleChargeRequest(BaseModel):
    is_enabled: Optional[bool] = None


class CreateDepositSlipRequest(BaseModel):
    company_deposit_bank_ref_id: int
    txn_amount: float = Field(..., gt=0)
    source_bank_name: str = Field(..., min_length=2, max_length=150)
    depositor_name: Optional[str] = Field(None, max_length=255)
    depositor_mobile: Optional[str] = Field(None, max_length=20)
    deposit_mode: str = Field("CASH", max_length=30)
    cheque_or_utr_no: Optional[str] = Field(None, max_length=100)
    cash_denominations: Optional[dict] = None
    deposit_date: Optional[str] = None
    retailer_remarks: Optional[str] = None
    is_draft: bool = False


class UpdateDepositSlipRequest(BaseModel):
    company_deposit_bank_ref_id: Optional[int] = None
    txn_amount: Optional[float] = Field(None, gt=0)
    source_bank_name: Optional[str] = Field(None, min_length=2, max_length=150)
    depositor_name: Optional[str] = Field(None, min_length=2, max_length=255)
    depositor_mobile: Optional[str] = Field(None, max_length=20)
    deposit_mode: Optional[str] = Field(None, max_length=30)
    cheque_or_utr_no: Optional[str] = Field(None, max_length=100)
    deposit_date: Optional[str] = None
    retailer_remarks: Optional[str] = None
    generate_slip: bool = False


class AdminUpdateDepositRequest(BaseModel):
    txn_amount: Optional[float] = Field(None, gt=0)
    source_bank_name: Optional[str] = None
    depositor_name: Optional[str] = None
    deposit_mode: Optional[str] = None
    utr_number: Optional[str] = None
    deposit_date: Optional[str] = None
    admin_remarks: Optional[str] = None


class ApproveDepositRequest(BaseModel):
    admin_remarks: Optional[str] = None


class RejectDepositRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=3)


class CorrectionRequest(BaseModel):
    remarks: str = Field(..., min_length=3)


# ─── Auth Helpers ─────────────────────────────────────────────────────────────

async def _resolve_admin(
    request: Request,
    db: AsyncSession,
    token_payload: dict,
    current_user: Optional[Any],
    company_ref_id_override: Optional[int] = None,
):
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=token_payload, current_user=current_user, portal_hint="ADMIN"
    )
    if not identity.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required.")
    target_company = identity.company_ref_id
    if company_ref_id_override is not None and identity.is_super_admin:
        target_company = int(company_ref_id_override)
    return identity, target_company


async def _resolve_retailer(
    request: Request,
    db: AsyncSession,
    token_payload: dict,
    current_user: Optional[Any],
):
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=token_payload, current_user=current_user
    )
    if identity.is_admin or not identity.retailer_ref_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Retailer account required.")
    retailer = (
        await db.execute(
            select(RetailerModel).where(
                RetailerModel.company_ref_id == identity.company_ref_id,
                RetailerModel.retailer_ref_id == identity.retailer_ref_id,
                RetailerModel.is_deleted == False,
            )
        )
    ).scalars().first()
    if not retailer:
        raise HTTPException(status_code=404, detail="Authenticated retailer record not found.")
    return identity, retailer


# ─── 1. Admin Company Bank Account Management ────────────────────────────────

@router.get("/admin/bank-deposits/banks")
async def admin_list_banks(
    request: Request,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    _, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    banks = await BankDepositService.list_company_banks(db, comp_ref, only_enabled=False)
    return {"status": "SUCCESS", "company_ref_id": comp_ref, "banks": banks}


@router.post("/admin/bank-deposits/banks")
async def admin_create_bank(
    request: Request,
    payload: CompanyBankRequest,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    bank = await BankDepositService.create_company_bank(db, comp_ref, payload.model_dump(), identity.actor_email)
    return {"status": "SUCCESS", "message": "Company bank account added.", "bank": bank}


@router.put("/admin/bank-deposits/banks/{bank_ref_id}")
async def admin_update_bank(
    bank_ref_id: int,
    request: Request,
    payload: CompanyBankRequest,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    bank = await BankDepositService.update_company_bank(db, comp_ref, bank_ref_id, payload.model_dump(), identity.actor_email)
    return {"status": "SUCCESS", "message": "Company bank account updated.", "bank": bank}


@router.patch("/admin/bank-deposits/banks/{bank_ref_id}/toggle")
async def admin_toggle_bank(
    bank_ref_id: int,
    request: Request,
    payload: ToggleBankRequest = ToggleBankRequest(),
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    bank = await BankDepositService.toggle_company_bank(db, comp_ref, bank_ref_id, payload.is_enabled, identity.actor_email)
    return {"status": "SUCCESS", "message": "Bank status updated.", "bank": bank}


@router.get("/admin/bank-deposits/banks/{bank_ref_id}/history")
async def admin_bank_history(
    bank_ref_id: int,
    request: Request,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    _, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    history = await BankDepositService.list_bank_history(db, comp_ref, bank_ref_id)
    return {"status": "SUCCESS", "history": history}


# ─── 2. Admin Deposit Debit Charges Configuration ───────────────────────────

@router.get("/admin/bank-deposits/charges")
async def admin_get_charges(
    request: Request,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    _, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    data = await BankDepositService.get_charge_configs(db, comp_ref)
    return {"status": "SUCCESS", "company_ref_id": comp_ref, **data}


@router.post("/admin/bank-deposits/charges")
async def admin_save_charges(
    request: Request,
    payload: ChargeConfigRequest,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    cfg = await BankDepositService.save_charge_config(db, comp_ref, payload.model_dump(), identity.actor_email)
    return {"status": "SUCCESS", "message": "Deposit charges configuration saved.", "config": cfg}


@router.patch("/admin/bank-deposits/charges/{config_ref_id}/toggle")
async def admin_toggle_charges(
    config_ref_id: int,
    request: Request,
    payload: ToggleChargeRequest = ToggleChargeRequest(),
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    cfg = await BankDepositService.toggle_charge_config(db, comp_ref, config_ref_id, payload.is_enabled, identity.actor_email)
    return {"status": "SUCCESS", "message": "Charge configuration status updated.", "config": cfg}


# ─── 3. Admin Deposit Verification & Approval ────────────────────────────────

@router.get("/admin/bank-deposits/submissions")
async def admin_list_submissions(
    request: Request,
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    _, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    res = await BankDepositService.list_admin_deposits(
        db, comp_ref, status_filter=status_filter, search=search, date_from=date_from, date_to=date_to, page=page, limit=limit
    )
    return {"status": "SUCCESS", "company_ref_id": comp_ref, **res}


@router.get("/admin/bank-deposits/submissions/{slip_ref_id}")
async def admin_get_submission(
    slip_ref_id: int,
    request: Request,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    _, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    data = await BankDepositService.get_deposit_detail(db, comp_ref, slip_ref_id)
    return {"status": "SUCCESS", "deposit": data}


@router.put("/admin/bank-deposits/submissions/{slip_ref_id}")
async def admin_edit_submission(
    slip_ref_id: int,
    request: Request,
    payload: AdminUpdateDepositRequest,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    data = await BankDepositService.admin_update_deposit(db, comp_ref, slip_ref_id, payload.model_dump(exclude_none=True), identity.actor_email)
    return {"status": "SUCCESS", "message": "Deposit details updated.", "deposit": data}


@router.post("/admin/bank-deposits/submissions/{slip_ref_id}/approve")
async def admin_approve_submission(
    slip_ref_id: int,
    request: Request,
    payload: ApproveDepositRequest = ApproveDepositRequest(),
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    data = await BankDepositService.approve_and_credit_deposit(
        db, comp_ref, slip_ref_id, payload.admin_remarks, identity.actor_email, actor_id=str(token_payload.get("sub") or "")
    )
    return {
        "status": "SUCCESS",
        "message": f"Deposit {data['deposit_ref_no']} approved and net ₹{data['net_credit_amount']:,.2f} credited to wallet.",
        "deposit": data,
    }


@router.post("/admin/bank-deposits/submissions/{slip_ref_id}/reject")
async def admin_reject_submission(
    slip_ref_id: int,
    request: Request,
    payload: RejectDepositRequest,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    data = await BankDepositService.reject_deposit(db, comp_ref, slip_ref_id, payload.rejection_reason, identity.actor_email)
    return {"status": "SUCCESS", "message": "Deposit rejected.", "deposit": data}


@router.post("/admin/bank-deposits/submissions/{slip_ref_id}/request-correction")
async def admin_request_correction(
    slip_ref_id: int,
    request: Request,
    payload: CorrectionRequest,
    company_ref_id: Optional[int] = Query(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, comp_ref = await _resolve_admin(request, db, token_payload, current_user, company_ref_id)
    data = await BankDepositService.request_correction(db, comp_ref, slip_ref_id, payload.remarks, identity.actor_email)
    return {"status": "SUCCESS", "message": "Correction requested from retailer.", "deposit": data}


# ─── 4. Retailer Bank Deposit Endpoints ─────────────────────────────────────

@router.get("/retailer/bank-deposits/profile-context")
async def retailer_profile_context(
    request: Request,
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, retailer = await _resolve_retailer(request, db, token_payload, current_user)
    ctx = await BankDepositService.get_retailer_profile_context(db, identity.company_ref_id, retailer)
    return {"status": "SUCCESS", **ctx}


@router.get("/retailer/bank-deposits/banks")
async def retailer_list_enabled_banks(
    request: Request,
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, _ = await _resolve_retailer(request, db, token_payload, current_user)
    banks = await BankDepositService.list_company_banks(db, identity.company_ref_id, only_enabled=True)
    return {"status": "SUCCESS", "banks": banks}


@router.get("/retailer/bank-deposits/charge-preview")
async def retailer_charge_preview(
    request: Request,
    amount: float = Query(..., gt=0),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, _ = await _resolve_retailer(request, db, token_payload, current_user)
    calc = await BankDepositService.calculate_deposit_charges(db, identity.company_ref_id, amount)
    return {"status": "SUCCESS", **calc}


@router.get("/retailer/bank-deposits")
async def retailer_list_deposits(
    request: Request,
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, retailer = await _resolve_retailer(request, db, token_payload, current_user)
    ret_ref = int(getattr(retailer, "retailer_ref_id", None) or retailer.id)
    res = await BankDepositService.list_retailer_deposits(
        db, identity.company_ref_id, ret_ref, status_filter=status_filter, search=search, date_from=date_from, date_to=date_to, page=page, limit=limit
    )
    return {"status": "SUCCESS", **res}


@router.post("/retailer/bank-deposits")
async def retailer_create_deposit_slip(
    request: Request,
    payload: CreateDepositSlipRequest,
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, retailer = await _resolve_retailer(request, db, token_payload, current_user)
    slip = await BankDepositService.create_deposit_slip(
        db, identity.company_ref_id, retailer, payload.model_dump(), identity.actor_email
    )
    return {"status": "SUCCESS", "message": "Bank deposit slip generated.", "deposit": slip}


@router.get("/retailer/bank-deposits/{slip_ref_id}")
async def retailer_get_deposit_detail(
    slip_ref_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, retailer = await _resolve_retailer(request, db, token_payload, current_user)
    ret_ref = int(getattr(retailer, "retailer_ref_id", None) or retailer.id)
    data = await BankDepositService.get_deposit_detail(db, identity.company_ref_id, slip_ref_id, retailer_ref_id=ret_ref)
    return {"status": "SUCCESS", "deposit": data}


@router.put("/retailer/bank-deposits/{slip_ref_id}")
async def retailer_update_deposit_slip(
    slip_ref_id: int,
    request: Request,
    payload: UpdateDepositSlipRequest,
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, retailer = await _resolve_retailer(request, db, token_payload, current_user)
    ret_ref = int(getattr(retailer, "retailer_ref_id", None) or retailer.id)
    data = await BankDepositService.update_deposit_slip_by_retailer(
        db, identity.company_ref_id, ret_ref, slip_ref_id, payload.model_dump(exclude_none=True), identity.actor_email
    )
    return {"status": "SUCCESS", "message": "Deposit slip updated.", "deposit": data}


@router.post("/retailer/bank-deposits/{slip_ref_id}/upload-ack")
async def retailer_upload_acknowledgement(
    slip_ref_id: int,
    request: Request,
    file: UploadFile = File(...),
    utr_number: Optional[str] = Form(None),
    deposit_date: Optional[str] = Form(None),
    deposit_mode: Optional[str] = Form(None),
    deposited_amount: Optional[float] = Form(None),
    remarks: Optional[str] = Form(None),
    db: AsyncSession = Depends(get_db),
    token_payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
):
    identity, retailer = await _resolve_retailer(request, db, token_payload, current_user)
    ret_ref = int(getattr(retailer, "retailer_ref_id", None) or retailer.id)

    orig_name = Path(file.filename or "acknowledgement.pdf").name
    ext = os.path.splitext(orig_name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only PDF, JPG, and PNG files are allowed.")
    if file.content_type and file.content_type.lower() not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail="Unsupported file content type.")

    raw_bytes = await file.read()
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File size exceeds 10 MB limit.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    saved_name = f"ack_{identity.company_ref_id}_{ret_ref}_{slip_ref_id}_{uuid.uuid4().hex[:8]}{ext}"
    dest_path = UPLOAD_DIR / saved_name
    dest_path.write_bytes(raw_bytes)
    file_url = f"/uploads/bank-deposits/{saved_name}"

    dep_date_val = date.fromisoformat(deposit_date) if deposit_date else None
    slip = await BankDepositService.upload_acknowledgement(
        db=db,
        company_ref_id=identity.company_ref_id,
        retailer_ref_id=ret_ref,
        slip_ref_id=slip_ref_id,
        ack_file_url=file_url,
        ack_file_name=orig_name,
        ack_file_type=file.content_type or ext.lstrip("."),
        ack_file_size=len(raw_bytes),
        utr_number=utr_number,
        deposit_date_val=dep_date_val,
        deposit_mode=deposit_mode,
        deposited_amount=deposited_amount,
        remarks=remarks,
        actor_email=identity.actor_email,
    )
    return {"status": "SUCCESS", "message": "Bank acknowledgement slip uploaded and submitted for verification.", "deposit": slip}
