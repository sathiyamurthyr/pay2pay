"""
Enterprise Unisus Pay Router.
Exposes:
1. Public Webhook Endpoint for Unisus Pay callbacks:
   - Event 'QR_CALLBACK': Synchronizes and replaces stored QR codes.
   - Event 'PAYMENT_REQUEST_STATUS': Auto-settles and credits approved wallet requests.
2. Authenticated Sathus Network Endpoints (SD, Dist, Retailer):
   - GET /api/v1/unisus/qrs: Fetches active Unisus Pay collection QRs.
   - POST /api/v1/unisus/submit-payment-request: Submits payment request & generates linked topup request.
3. Admin Endpoints:
   - GET /api/v1/admin/unisus/balance: Queries live partner balance.
   - POST /api/v1/admin/unisus/sync-qrs: Forces manual QR sync from partner API.
   - GET /api/v1/admin/unisus/payment-requests: Audit log of submitted payment requests.

STRICT GOVERNANCE RULE:
Unisus Pay QR is EXCLUSIVELY available to Sathus Company (Company Ref #2)
and authorized Super Distributors, Distributors, and Retailers.
All other companies and roles are strictly rejected with HTTP 403.
"""

import json
import os
import re
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.application.dependencies import (
    get_current_token_payload, get_optional_token_payload, get_current_tenant_id, get_optional_current_user
)
from app.application.menu_favorite_service import MenuFavoriteService
from app.infrastructure.db.unisus_pay_models import (
    UnisusPayQrCodeModel, UnisusPayPaymentRequestModel, UnisusPayConfigModel,
    UnisusQrReceiptSubmissionModel,
    SATHUS_COMPANY_ID, SATHUS_COMPANY_REF_ID, DEFAULT_TENANT_ID
)
from app.infrastructure.db.models import (
    RetailerModel, DistributorModel, SuperDistributorModel,
    RetailerWalletModel, AdminUserModel, CompanyModel
)
from app.infrastructure.db.topup_request_model import TopupRequestModel
from app.application.unisus_pay_service import unisus_pay_service
from app.application.service_test_mode import (
    ServiceTestModeGuard,
    ServiceTestWalletEngine,
    is_authorized_test_controller,
)
from app.application.qr_receipt_ocr_service import qr_receipt_ocr_service, NOT_DETECTED

logger = logging.getLogger("unisus_pay_router")

router = APIRouter(prefix="/unisus", tags=["Unisus Pay Partner Integration"])


# ==============================================================================
# SCHEMAS
# ==============================================================================

class UnisusPaymentRequestSubmit(BaseModel):
    amount: float = Field(..., gt=0, description="Payment amount in INR (minimum ₹1.00)")
    reference_no: str = Field(..., min_length=4, max_length=100, description="Unique Bank UTR / Reference No")
    qr_id: str = Field(..., min_length=4, max_length=100, description="QR ID collected against")
    receipt_image: str = Field(..., description="Base64-encoded receipt/screenshot image")
    note: Optional[str] = Field(None, max_length=500, description="Optional payment remark / note")
    mock_scenario: Optional[str] = Field(None, description="Test Mode scenario (SUCCESS, FAILED, PENDING, EXPIRED)")


class UnisusMdrConfigRequest(BaseModel):
    mdr_percent: float = Field(0.0, ge=0, le=100)
    fixed_charge: float = Field(0.0, ge=0)
    gst_percent: float = Field(18.0, ge=0, le=100)
    is_enabled: bool = True


# ==============================================================================
# NEAR4YOU COMPANY & ROLE SECURITY GUARD (STRICTLY company_ref_id == 1)
# ==============================================================================

async def verify_sathus_network_member(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
) -> Dict[str, Any]:
    """
    Authoritative Governance Guard:
    Ensures the authenticated caller (Retailer, Distributor, SD, or Admin)
    strictly belongs to Near4You Company (company_ref_id == 1).
    All other companies (including other company admins) are rejected with HTTP 403.
    """
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    if int(identity.company_ref_id) != SATHUS_COMPANY_REF_ID:
        logger.warning(f"[UnisusPayGuard] Blocked non-Near4You company_ref_id={identity.company_ref_id}")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access Denied: UnisusPay QR Payin is exclusively enabled for Near4You."
        )

    sub_uuid = None
    try:
        sub_uuid = uuid.UUID(str(payload.get("sub") or ""))
    except Exception:
        pass

    caller_role = "ADMIN" if identity.is_admin else (
        "DISTRIBUTOR" if identity.user_type_ref_id == 3 else (
            "SUPER_DISTRIBUTOR" if identity.user_type_ref_id == 4 else "RETAILER"
        )
    )
    return {
        "user_id": sub_uuid,
        "user_ref_id": identity.user_ref_id,
        "retailer_ref_id": identity.retailer_ref_id,
        "user_type": caller_role,
        "user_code": identity.retailer_code or identity.actor_email,
        "actor_email": identity.actor_email,
        "company_id": SATHUS_COMPANY_ID,
        "company_ref_id": SATHUS_COMPANY_REF_ID,
        "is_admin": identity.is_admin,
    }


# ==============================================================================
# 1. PUBLIC WEBHOOK ENDPOINT (NO AUTH - CALLED BY UNISUS PAY)
# ==============================================================================

@router.post("/webhook", summary="Unisus Pay Webhook Receiver")
@router.post("/callback", summary="Unisus Pay Webhook Receiver (Alias)")
async def unisus_pay_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Receives events from Unisus Pay:
    - QR_CALLBACK: Replaces stored QR list.
    - PAYMENT_REQUEST_STATUS: Auto-settles and credits approved wallet requests.
    """
    try:
        body = await request.json()
    except Exception as e:
        logger.error(f"[UnisusWebhook] Failed to parse JSON body: {e}")
        return {"code": 400, "msg": "Invalid JSON body", "data": None}

    logger.info(f"[UnisusWebhook] Received webhook payload: {body}")

    try:
        result = await unisus_pay_service.process_webhook(payload=body, db=db)
        return {"code": 200, "data": result, "msg": "Webhook processed successfully"}
    except Exception as e:
        logger.exception(f"[UnisusWebhook] Webhook processing exception: {e}")
        return {"code": 500, "data": None, "msg": f"Internal processing error: {str(e)}"}


# ==============================================================================
# 2. SATHUS NETWORK QR CODE RETRIEVAL (SD, DIST, RET ONLY)
# ==============================================================================

@router.get("/qrs", summary="Get Active Unisus Pay Collection QRs for Sathus Company")
async def get_unisus_qrs(
    qr_type: Optional[str] = Query(None, description="Optional filter: STATIC or DYNAMIC"),
    amount: Optional[float] = Query(None, gt=0, description="Optional dynamic QR amount in Test Mode"),
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns available collection QR codes for Sathus Company members.
    Strictly isolated to Sathus Company Super Distributors, Distributors, and Retailers.
    Non-admin callers receive only usable (non-DOWN) terminals.
    Admins receive all terminals with explicit status & diagnostics.
    """
    qr_mode = await ServiceTestModeGuard.resolve(db, SATHUS_COMPANY_REF_ID, "QR_CODE")
    all_qrs = await unisus_pay_service.get_active_qrs_for_sathus(db=db, amount=amount, qr_type=qr_type)
    usable_qrs = [q for q in all_qrs if q.get("is_available", True)]
    down_qrs = [q for q in all_qrs if not q.get("is_available", True)]
    partner_qr_down = (not qr_mode.is_test_mode) and len(usable_qrs) == 0 and len(down_qrs) > 0
    qrs = all_qrs if (caller.get("is_admin") or qr_mode.is_test_mode) else usable_qrs

    msg = "Active QR codes retrieved successfully."
    if qr_mode.is_test_mode:
        msg = "[TEST MODE] Simulated QR collection codes retrieved."
    elif partner_qr_down:
        msg = "Partner gateway currently reported all QR terminals as DOWN / unavailable."
    elif len(down_qrs) > 0 and caller.get("is_admin"):
        msg = f"{len(usable_qrs)} active QR terminal(s); {len(down_qrs)} terminal(s) reported DOWN."
    return {
        "code": 200,
        "success": True,
        "company": "SATHUS PRIVATE LIMITED",
        "user_role": caller["user_type"],
        "execution_mode": qr_mode.current_mode,
        "is_mock": qr_mode.is_test_mode,
        "count": len(qrs),
        "active_count": len(usable_qrs),
        "down_count": len(down_qrs),
        "partner_qr_down": partner_qr_down,
        "data": {
            "qrs": qrs,
            "active_count": len(usable_qrs),
            "down_count": len(down_qrs),
            "partner_qr_down": partner_qr_down,
        },
        "msg": msg,
    }


# ==============================================================================
# 3. SUBMIT PAYMENT REQUEST (SD, DIST, RET ONLY)
# ==============================================================================

@router.post("/submit-payment-request", summary="Submit Unisus Pay Payment Request")
async def submit_payment_request(
    req: UnisusPaymentRequestSubmit,
    caller: dict = Depends(verify_sathus_network_member),
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Submits payment request to Unisus Pay (/api/apiclient/payment-request)
    and automatically registers a corresponding TopupRequestModel in the system.
    In QR_CODE Test Mode, operates cleanly inside ServiceTestWalletEngine without touching live vendor APIs or TopupRequestModel.
    """
    clean_ref = req.reference_no.strip()
    clean_img = req.receipt_image.strip()
    qr_mode = await ServiceTestModeGuard.resolve(db, SATHUS_COMPANY_REF_ID, "QR_CODE")

    if qr_mode.is_test_mode:
        mock_ref = clean_ref if clean_ref.upper().startswith(("TEST-", "MOCKQR-")) else f"MOCKQR-{clean_ref}"
        dup_pr = (
            await db.execute(
                select(UnisusPayPaymentRequestModel).where(
                    UnisusPayPaymentRequestModel.reference_no == mock_ref,
                    UnisusPayPaymentRequestModel.status.in_(("PENDING", "UNDER_REVIEW", "APPROVED", "SUCCESS")),
                )
            )
        ).scalars().first()
        if dup_pr:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Test payment reference '{mock_ref}' has already been submitted.",
            )

        seq_suffix = uuid.uuid4().hex[:8].upper()
        test_topup_id = f"TEST-TOPUP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{seq_suffix}"
        mock_pr_id = f"MOCKPR-{seq_suffix}"
        mdr_calc = await unisus_pay_service.calculate_mdr(db, req.amount)
        user_type_code = caller["user_type"]
        user_id = caller["user_id"] or uuid.uuid4()
        utype_ref = 2 if user_type_code == "RETAILER" else (3 if user_type_code == "DISTRIBUTOR" else 4)
        scenario = (req.mock_scenario or "PENDING").strip().upper() if is_authorized_test_controller(payload, current_user) else "PENDING"

        pr_row = UnisusPayPaymentRequestModel(
            public_id=uuid.uuid4(),
            tenant_id=DEFAULT_TENANT_ID,
            company_id=SATHUS_COMPANY_ID,
            company_ref_id=SATHUS_COMPANY_REF_ID,
            retailer_ref_id=caller.get("retailer_ref_id"),
            topup_request_id=test_topup_id,
            user_id=user_id,
            user_type=user_type_code,
            user_code=caller["user_code"],
            unisus_payment_request_id=mock_pr_id,
            reference_no=mock_ref,
            qr_id=req.qr_id,
            amount=req.amount,
            mdr_percent=mdr_calc.get("mdr_percent", 0.0),
            mdr_fixed=mdr_calc.get("fixed_charge", 0.0),
            mdr_amount=mdr_calc.get("mdr_amount", 0.0),
            gst_percent=mdr_calc.get("gst_percent", 18.0),
            gst_amount=mdr_calc.get("gst_amount", 0.0),
            total_charges=mdr_calc.get("total_charges", 0.0),
            net_amount=mdr_calc.get("net_amount", req.amount),
            status="PENDING",
            note=req.note,
            raw_response={
                "is_mock": True,
                "execution_mode": "TEST",
                "scenario": scenario,
                "user_id": str(user_id),
                "user_ref_id": int(caller.get("retailer_ref_id") or caller.get("user_ref_id") or 0),
                "user_type_ref_id": utype_ref,
            },
        )
        db.add(pr_row)
        await db.commit()

        final_status = "PENDING"
        settlement_res: Optional[Dict[str, Any]] = None
        if scenario in ("SUCCESS", "FAILED", "EXPIRED"):
            settlement_res = await unisus_pay_service.process_webhook(
                payload={
                    "event": "PAYMENT_REQUEST_STATUS",
                    "payment_request_id": mock_pr_id,
                    "reference_no": mock_ref,
                    "status": scenario,
                    "amount": req.amount,
                    "admin_remark": f"[TEST MODE] Simulated {scenario}",
                },
                db=db,
            )
            final_status = scenario

        return {
            "code": 200,
            "success": True,
            "is_mock": True,
            "execution_mode": "TEST",
            "topup_request_id": test_topup_id,
            "payment_request_id": mock_pr_id,
            "reference_no": mock_ref,
            "amount": req.amount,
            "net_amount": float(mdr_calc.get("net_amount", req.amount)),
            "qr_id": req.qr_id,
            "status": final_status,
            "settlement": settlement_res,
            "msg": f"[TEST MODE] QR Payment Request processed ({final_status}) using isolated Test Wallet.",
        }

    clean_qr_id = req.qr_id.strip()

    # Reject payments targeting a QR terminal explicitly marked DOWN in DB
    stored_qr = (
        await db.execute(
            select(UnisusPayQrCodeModel).where(
                UnisusPayQrCodeModel.company_id == SATHUS_COMPANY_ID,
                UnisusPayQrCodeModel.qr_id == clean_qr_id,
            )
        )
    ).scalars().first()
    if stored_qr is not None:
        qr_info = unisus_pay_service._serialize_qr_values(
            qr_id=stored_qr.qr_id,
            title=stored_qr.title,
            raw_image=stored_qr.qr_image_base64,
            is_default_qr=stored_qr.is_default_qr,
            is_active=stored_qr.is_active,
        )
        if not qr_info.get("is_available"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=qr_info.get("status_reason")
                or f"Selected QR terminal '{clean_qr_id}' is currently DOWN / unavailable. Please refresh terminals.",
            )

    # 1. Prevent duplicate reference_no in pending/success requests
    dup_stmt = select(TopupRequestModel).where(
        TopupRequestModel.payment_reference == clean_ref,
        TopupRequestModel.status.in_(("PENDING", "UNDER_REVIEW", "APPROVED"))
    )
    dup_res = await db.execute(dup_stmt)
    if dup_res.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Payment reference / UTR '{clean_ref}' has already been submitted."
        )

    # 2. Generate unique internal Topup Request ID
    seq_suffix = uuid.uuid4().hex[:8].upper()
    topup_req_id = f"TOPUP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{seq_suffix}"

    # 3. Create initial TopupRequestModel in topup_requests table
    user_type_code = caller["user_type"]
    user_id = caller["user_id"]

    topup_entry = TopupRequestModel(
        topup_request_id=topup_req_id,
        tenant_id=DEFAULT_TENANT_ID,
        company_id=SATHUS_COMPANY_ID,
        company_ref_id=SATHUS_COMPANY_REF_ID,
        requested_amount=req.amount,
        payment_reference=clean_ref,
        payment_method="UNISUS_PAY_QR",
        payment_date=datetime.now(timezone.utc),
        status="UNDER_REVIEW",
        retailer_remarks=f"Unisus Pay QR Collection [QR: {req.qr_id}]. {req.note or ''}".strip(),
        retailer_id=user_id if user_type_code == "RETAILER" else None,
        distributor_id=user_id if user_type_code == "DISTRIBUTOR" else None,
        user_ref_id=None,
        user_type_ref_id=2 if user_type_code == "RETAILER" else (3 if user_type_code == "DISTRIBUTOR" else 4),
        created_by=caller.get("user_code") or "UNISUS_PAY",
        updated_by=caller.get("user_code") or "UNISUS_PAY"
    )
    db.add(topup_entry)
    await db.commit()

    # 4. Dispatch to Unisus Pay Partner API
    try:
        partner_res = await unisus_pay_service.submit_payment_request(
            amount=req.amount,
            reference_no=clean_ref,
            qr_id=req.qr_id,
            receipt_image_base64=clean_img,
            note=req.note,
            user_id=user_id,
            user_type=user_type_code,
            user_code=caller["user_code"],
            topup_request_id=topup_req_id,
            db=db,
            retailer_ref_id=caller.get("retailer_ref_id"),
        )
    except Exception as e:
        logger.error(f"[UnisusPay] Payment submission to partner API failed: {e}")
        # Mark local topup as CANCELLED/ERROR
        topup_entry.status = "REJECTED"
        topup_entry.rejection_reason = f"Partner submission failed: {str(e)}"
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unisus Pay submission failed: {str(e)}"
        )

    return {
        "code": 200,
        "success": True,
        "topup_request_id": topup_req_id,
        "payment_request_id": partner_res.get("unisus_payment_request_id"),
        "reference_no": clean_ref,
        "amount": req.amount,
        "qr_id": req.qr_id,
        "status": partner_res.get("status", "PENDING"),
        "msg": "Payment Request Submitted Successfully to Unisus Pay. Auto-credit will execute upon bank verification."
    }


# ==============================================================================
# 4. ADMIN & MANAGEMENT ENDPOINTS
# ==============================================================================

@router.get("/balance", summary="Check Unisus Pay Partner Wallet Balance (Admin Only)")
async def get_unisus_balance(
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db)
):
    """Queries live partner wallet balance from Unisus Pay (with cached DB fallback)."""
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin authorization required.")

    qr_mode = await ServiceTestModeGuard.resolve(db, SATHUS_COMPANY_REF_ID, "QR_CODE")
    if qr_mode.is_test_mode:
        return {
            "code": 200,
            "success": True,
            "balance": 250000.0,
            "currency": "INR",
            "service": "UNISUSPAY_MOCK",
            "is_mock": True,
            "execution_mode": "TEST",
            "msg": "[TEST MODE] Simulated partner balance retrieved.",
        }

    bal_info = await unisus_pay_service.get_balance_with_fallback(db=db)
    return {
        "code": 200,
        "success": True,
        "balance": bal_info["balance"],
        "currency": "INR",
        "service": "UNISUSPAY",
        "is_cached": bal_info["is_cached"],
        "partner_available": bal_info["partner_available"],
        "partner_error": bal_info["partner_error"],
        "last_balance_check_at": bal_info["last_balance_check_at"],
        "msg": (
            "Balance retrieved successfully"
            if bal_info["partner_available"]
            else f"Live partner balance unavailable ({bal_info['partner_error']}); showing cached balance."
        ),
    }


@router.get("/admin/qr-sync-status", summary="Get Daily QR Generation Quota Status (Admin Only)")
async def get_unisus_qr_sync_status(
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Near4You Admin authorization required.")
    return {
        "code": 200,
        "success": True,
        "sync_status": await unisus_pay_service.get_qr_sync_status(db),
    }


@router.post("/sync-qrs", summary="Force Manual QR Code Sync (Admin Only, Max 3/day)")
async def sync_unisus_qrs(
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db)
):
    """
    Manually triggers /api/apiclient/qr-code to sync all collection QRs (max 3 calls/day).
    Stored QRs are then served from local DB to Near4You retailers.
    """
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin authorization required.")

    try:
        qrs = await unisus_pay_service.fetch_and_sync_qr_codes(db=db)
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(ve))
    except RuntimeError as re:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(re))

    sync_status = await unisus_pay_service.get_qr_sync_status(db)
    active_count = sum(1 for q in qrs if q.get("is_available"))
    down_count = sum(1 for q in qrs if not q.get("is_available"))
    partner_qr_down = len(qrs) == 0 or (active_count == 0 and down_count > 0)

    if len(qrs) == 0:
        msg = "UnisusPay returned no active QR terminals (daily sync quota was not consumed)."
    elif partner_qr_down:
        msg = "UnisusPay returned QR terminal(s) marked DOWN / unavailable (daily sync quota was not consumed)."
    elif down_count > 0:
        msg = f"Synced {active_count} active QR terminal(s); {down_count} terminal(s) reported DOWN."
    else:
        msg = "QR codes synchronized and updated successfully."

    return {
        "code": 200,
        "success": True,
        "count": len(qrs),
        "active_count": active_count,
        "down_count": down_count,
        "partner_qr_down": partner_qr_down,
        "data": qrs,
        "sync_status": sync_status,
        "msg": msg,
    }


@router.get("/payment-requests/{reference_no}/status", summary="Verify QR Payment Request Status")
async def verify_unisus_payment_status(
    reference_no: str,
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(UnisusPayPaymentRequestModel).where(
                UnisusPayPaymentRequestModel.reference_no == reference_no.strip(),
                UnisusPayPaymentRequestModel.company_ref_id == caller["company_ref_id"],
            )
        )
    ).scalars().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="QR payment request not found.")
    if not caller.get("is_admin") and caller.get("retailer_ref_id") and row.retailer_ref_id not in (None, caller.get("retailer_ref_id")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized access to payment request.")
    is_mock = bool((row.raw_response or {}).get("is_mock")) if isinstance(row.raw_response, dict) else False
    return {
        "code": 200,
        "success": True,
        "reference_no": row.reference_no,
        "payment_request_id": row.unisus_payment_request_id,
        "topup_request_id": row.topup_request_id,
        "qr_id": row.qr_id,
        "amount": float(row.amount),
        "net_amount": float(row.net_amount),
        "status": row.status,
        "is_mock": is_mock or str(row.reference_no or "").upper().startswith(("TEST-", "MOCKQR-")),
        "execution_mode": "TEST" if (is_mock or str(row.reference_no or "").upper().startswith(("TEST-", "MOCKQR-"))) else "LIVE",
    }


@router.get("/mdr-preview", summary="Preview Near4You QR Payin MDR & Net Settlement")
async def preview_unisus_mdr(
    amount: float = Query(..., gt=0),
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    calc = await unisus_pay_service.calculate_mdr(db, amount)
    return {"code": 200, "success": True, **calc}


@router.get("/admin/mdr-config", summary="Get Near4You QR Payin MDR Configuration (Admin Only)")
async def get_unisus_mdr_config(
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Near4You Admin authorization required.")
    cfg = await unisus_pay_service.get_mdr_config(db)
    return {
        "code": 200,
        "success": True,
        "config": {
            "id": cfg.id,
            "company_ref_id": cfg.company_ref_id,
            "mdr_percent": float(cfg.mdr_percent),
            "fixed_charge": float(cfg.fixed_charge),
            "gst_percent": float(cfg.gst_percent),
            "is_enabled": cfg.is_enabled,
            "updated_by": cfg.updated_by,
            "updated_date": cfg.updated_date.isoformat() if cfg.updated_date else None,
        }
        if cfg
        else {
            "company_ref_id": SATHUS_COMPANY_REF_ID,
            "mdr_percent": 0.0,
            "fixed_charge": 0.0,
            "gst_percent": 18.0,
            "is_enabled": False,
        },
    }


@router.post("/admin/mdr-config", summary="Save Near4You QR Payin MDR Configuration (Admin Only)")
async def save_unisus_mdr_config(
    req: UnisusMdrConfigRequest,
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Near4You Admin authorization required.")
    cfg = await unisus_pay_service.save_mdr_config(
        db=db,
        mdr_percent=req.mdr_percent,
        fixed_charge=req.fixed_charge,
        gst_percent=req.gst_percent,
        is_enabled=req.is_enabled,
        actor_email=caller.get("actor_email") or "NEAR4YOU_ADMIN",
    )
    return {"code": 200, "success": True, "config": cfg, "msg": "Near4You QR Payin MDR configuration saved."}


@router.get("/admin/transactions", summary="Near4You Admin QR Payin Transactions & API Logs")
async def list_near4you_admin_transactions(
    status_filter: Optional[str] = Query(None, alias="status"),
    retailer: Optional[str] = Query(None),
    reference_no: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Near4You Admin authorization required.")
    await unisus_pay_service.ensure_tables(db)
    stmt = select(UnisusPayPaymentRequestModel).where(
        UnisusPayPaymentRequestModel.company_ref_id == SATHUS_COMPANY_REF_ID
    )
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(UnisusPayPaymentRequestModel.status == status_filter.upper())
    if retailer:
        q = f"%{retailer.strip()}%"
        stmt = stmt.where(UnisusPayPaymentRequestModel.user_code.ilike(q))
    if reference_no:
        q = f"%{reference_no.strip()}%"
        stmt = stmt.where(
            or_(
                UnisusPayPaymentRequestModel.reference_no.ilike(q),
                UnisusPayPaymentRequestModel.topup_request_id.ilike(q),
                UnisusPayPaymentRequestModel.unisus_payment_request_id.ilike(q),
            )
        )
    if date_from:
        stmt = stmt.where(UnisusPayPaymentRequestModel.created_date >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
    if date_to:
        stmt = stmt.where(UnisusPayPaymentRequestModel.created_date <= datetime.fromisoformat(f"{date_to}T23:59:59+00:00"))

    rows = (await db.execute(stmt.order_by(desc(UnisusPayPaymentRequestModel.created_date)).limit(limit))).scalars().all()
    ret_map: Dict[str, str] = {}
    ret_rows = (
        await db.execute(select(RetailerModel).where(RetailerModel.company_ref_id == SATHUS_COMPANY_REF_ID))
    ).scalars().all()
    for r in ret_rows:
        ret_map[str(r.public_id)] = r.store_name or r.owner_name or r.retailer_code or ""

    return {
        "code": 200,
        "success": True,
        "company": "Near4You (SATHUS TECHNOLOGY PRIVATE LIMITED)",
        "count": len(rows),
        "items": [
            {
                "id": str(i.public_id),
                "topup_request_id": i.topup_request_id,
                "unisus_payment_request_id": i.unisus_payment_request_id,
                "reference_no": i.reference_no,
                "qr_id": i.qr_id,
                "retailer_name": ret_map.get(str(i.user_id), i.user_code or "Retailer"),
                "retailer_code": i.user_code,
                "retailer_ref_id": i.retailer_ref_id,
                "amount": float(i.amount),
                "mdr_percent": float(getattr(i, "mdr_percent", 0) or 0),
                "mdr_fixed": float(getattr(i, "mdr_fixed", 0) or 0),
                "mdr_amount": float(getattr(i, "mdr_amount", 0) or 0),
                "gst_percent": float(getattr(i, "gst_percent", 0) or 0),
                "gst_amount": float(getattr(i, "gst_amount", 0) or 0),
                "total_charges": float(getattr(i, "total_charges", 0) or 0),
                "net_amount": float(getattr(i, "net_amount", 0) or i.amount),
                "status": i.status,
                "admin_remark": i.admin_remark,
                "raw_response": i.raw_response,
                "raw_callback": i.raw_callback,
                "created_date": i.created_date.isoformat() if i.created_date else None,
                "callback_received_at": i.callback_received_at.isoformat() if i.callback_received_at else None,
            }
            for i in rows
        ],
    }


@router.get("/admin/transactions/{tx_id}/statement", summary="Near4You Admin MDR Statement / Slip")
async def get_near4you_mdr_statement(
    tx_id: str,
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Near4You Admin authorization required.")
    await unisus_pay_service.ensure_tables(db)
    try:
        tx_uuid = uuid.UUID(tx_id)
        cond = UnisusPayPaymentRequestModel.public_id == tx_uuid
    except Exception:
        cond = or_(
            UnisusPayPaymentRequestModel.topup_request_id == tx_id,
            UnisusPayPaymentRequestModel.reference_no == tx_id,
        )
    row = (
        await db.execute(
            select(UnisusPayPaymentRequestModel).where(
                cond,
                UnisusPayPaymentRequestModel.company_ref_id == SATHUS_COMPANY_REF_ID,
            )
        )
    ).scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="Transaction not found for Near4You.")

    comp = (
        await db.execute(select(CompanyModel).where(CompanyModel.company_ref_id == SATHUS_COMPANY_REF_ID))
    ).scalars().first()
    ret = (
        await db.execute(select(RetailerModel).where(RetailerModel.public_id == row.user_id))
    ).scalars().first() if row.user_id else None

    return {
        "code": 200,
        "success": True,
        "statement": {
            "company_name": comp.company_name if comp else "SATHUS TECHNOLOGY PRIVATE LIMITED",
            "display_name": comp.display_name if comp else "Near4You",
            "company_gst": getattr(comp, "gst_number", None),
            "retailer_name": (ret.store_name or ret.owner_name) if ret else (row.user_code or "Retailer"),
            "retailer_code": row.user_code,
            "retailer_ref_id": row.retailer_ref_id,
            "transaction_reference": row.topup_request_id,
            "utr_reference": row.reference_no,
            "partner_request_id": row.unisus_payment_request_id,
            "gross_amount": float(row.amount),
            "mdr_percent": float(getattr(row, "mdr_percent", 0) or 0),
            "mdr_fixed": float(getattr(row, "mdr_fixed", 0) or 0),
            "mdr_amount": float(getattr(row, "mdr_amount", 0) or 0),
            "gst_percent": float(getattr(row, "gst_percent", 0) or 0),
            "gst_amount": float(getattr(row, "gst_amount", 0) or 0),
            "total_charges": float(getattr(row, "total_charges", 0) or 0),
            "net_settlement_amount": float(getattr(row, "net_amount", 0) or row.amount),
            "status": row.status,
            "transaction_date": row.created_date.isoformat() if row.created_date else None,
        },
    }


@router.get("/payment-requests", summary="Audit Log of Unisus Pay Payment Requests")
async def list_unisus_payment_requests(
    status_filter: Optional[str] = Query(None, description="PENDING, SUCCESS, FAIL"),
    limit: int = Query(50, ge=1, le=200),
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db)
):
    """Lists submitted Unisus Pay payment requests."""
    await unisus_pay_service.ensure_tables(db)
    stmt = select(UnisusPayPaymentRequestModel).where(
        UnisusPayPaymentRequestModel.company_ref_id == SATHUS_COMPANY_REF_ID
    )

    if not caller.get("is_admin"):
        stmt = stmt.where(UnisusPayPaymentRequestModel.user_id == caller["user_id"])

    if status_filter:
        stmt = stmt.where(UnisusPayPaymentRequestModel.status == status_filter.upper())

    stmt = stmt.order_by(desc(UnisusPayPaymentRequestModel.created_date)).limit(limit)
    res = await db.execute(stmt)
    items = res.scalars().all()

    return {
        "code": 200,
        "success": True,
        "count": len(items),
        "items": [
            {
                "id": str(i.public_id),
                "topup_request_id": i.topup_request_id,
                "unisus_payment_request_id": i.unisus_payment_request_id,
                "reference_no": i.reference_no,
                "qr_id": i.qr_id,
                "amount": float(i.amount),
                "mdr_percent": float(getattr(i, "mdr_percent", 0) or 0),
                "mdr_amount": float(getattr(i, "mdr_amount", 0) or 0),
                "gst_amount": float(getattr(i, "gst_amount", 0) or 0),
                "net_amount": float(getattr(i, "net_amount", 0) or i.amount),
                "status": i.status,
                "user_type": i.user_type,
                "user_code": i.user_code,
                "admin_remark": i.admin_remark,
                "created_date": i.created_date.isoformat() if i.created_date else None,
                "callback_received_at": i.callback_received_at.isoformat() if i.callback_received_at else None
            }
            for i in items
        ]
    }


# ==============================================================================
# 8. NEAR4YOU QR PAYMENT RECEIPT UPLOAD + OCR EXTRACTION & VERIFICATION
# ==============================================================================

class ReceiptVerifyRequest(BaseModel):
    action: str = Field(..., pattern="^(VERIFIED|REJECTED)$")
    admin_remarks: Optional[str] = Field(None, max_length=1000)
    link_unisus_reference_no: Optional[str] = Field(None, max_length=100)


def _serialize_receipt_submission(row: UnisusQrReceiptSubmissionModel, retailer_name: Optional[str] = None) -> Dict[str, Any]:
    return {
        "id": row.id,
        "public_id": str(row.public_id),
        "submission_ref": row.submission_ref,
        "company_ref_id": row.company_ref_id,
        "retailer_id": str(row.retailer_id),
        "retailer_ref_id": row.retailer_ref_id,
        "retailer_code": row.retailer_code,
        "retailer_name": retailer_name or row.retailer_code or "Retailer",
        "receipt_filename": row.receipt_filename,
        "receipt_mime_type": row.receipt_mime_type,
        "receipt_size_bytes": row.receipt_size_bytes,
        "ocr_extracted_data": row.ocr_extracted_data,
        "ocr_confidence_scores": row.ocr_confidence_scores,
        "retailer_confirmed_data": row.retailer_confirmed_data,
        "api_verified_data": row.api_verified_data,
        "confirmed_transaction_id": row.confirmed_transaction_id,
        "confirmed_utr_number": row.confirmed_utr_number,
        "confirmed_amount": float(row.confirmed_amount) if row.confirmed_amount is not None else None,
        "confirmed_upi_id": row.confirmed_upi_id,
        "confirmed_payment_date": row.confirmed_payment_date,
        "confirmed_payment_time": row.confirmed_payment_time,
        "verification_status": row.verification_status,
        "admin_remarks": row.admin_remarks,
        "verified_by": row.verified_by,
        "verified_at": row.verified_at.isoformat() if row.verified_at else None,
        "created_date": row.created_date.isoformat() if row.created_date else None,
        "updated_date": row.updated_date.isoformat() if row.updated_date else None,
    }


@router.post("/receipts/ocr-extract", summary="Upload Receipt and Run OCR Extraction (Near4You Only)")
async def ocr_extract_receipt(
    file: UploadFile = File(...),
    caller: dict = Depends(verify_sathus_network_member),
):
    raw_bytes = await file.read()
    try:
        ext, mime = qr_receipt_ocr_service.validate_upload(
            filename=file.filename or "receipt",
            content_type=file.content_type,
            raw_bytes=raw_bytes,
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))

    extracted = qr_receipt_ocr_service.extract_receipt_data(raw_bytes=raw_bytes, ext=ext)
    return {
        "code": 200,
        "success": True,
        "filename": file.filename or f"receipt{ext}",
        "mime_type": mime,
        "size_bytes": len(raw_bytes),
        **extracted,
    }


@router.post("/receipts/submit", summary="Submit Confirmed Receipt with Separate OCR & Confirmed Records (Near4You Only)")
async def submit_receipt_with_ocr(
    file: UploadFile = File(...),
    ocr_data_json: str = Form(...),
    confidence_scores_json: str = Form(...),
    confirmed_data_json: str = Form(...),
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    await unisus_pay_service.ensure_tables(db)
    raw_bytes = await file.read()
    try:
        ext, mime = qr_receipt_ocr_service.validate_upload(
            filename=file.filename or "receipt",
            content_type=file.content_type,
            raw_bytes=raw_bytes,
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))

    try:
        ocr_data = json.loads(ocr_data_json) if ocr_data_json else {}
        confidence_scores = json.loads(confidence_scores_json) if confidence_scores_json else {}
        confirmed_data = json.loads(confirmed_data_json) if confirmed_data_json else {}
    except Exception:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid JSON payload in receipt submission.")

    def _clean_field(val: Any) -> Optional[str]:
        s = str(val or "").strip()
        if not s or s.lower() == NOT_DETECTED.lower():
            return None
        return s

    utr = _clean_field(confirmed_data.get("utr_number"))
    tx_id = _clean_field(confirmed_data.get("transaction_id"))
    amt_str = _clean_field(confirmed_data.get("amount"))
    if not utr and not tx_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Either UTR Number or Transaction ID must be provided and confirmed.",
        )

    confirmed_amount: Optional[float] = None
    if amt_str:
        try:
            confirmed_amount = float(amt_str.replace(",", "").replace("₹", "").strip())
            if confirmed_amount <= 0:
                raise ValueError()
        except ValueError:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Confirmed amount must be a positive number.")
    else:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Confirmed payment amount is required.")

    # Duplicate check across non-rejected receipt submissions (UTR or Transaction ID)
    dup_filters = []
    if utr:
        dup_filters.append(UnisusQrReceiptSubmissionModel.confirmed_utr_number == utr)
    if tx_id:
        dup_filters.append(UnisusQrReceiptSubmissionModel.confirmed_transaction_id == tx_id)

    if dup_filters:
        existing_dup = (
            await db.execute(
                select(UnisusQrReceiptSubmissionModel).where(
                    UnisusQrReceiptSubmissionModel.company_ref_id == SATHUS_COMPANY_REF_ID,
                    UnisusQrReceiptSubmissionModel.verification_status.in_(("PENDING_VERIFICATION", "VERIFIED")),
                    or_(*dup_filters),
                )
            )
        ).scalars().first()
        if existing_dup:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Duplicate transaction detected (matches existing submission {existing_dup.submission_ref}).",
            )

    storage_path = qr_receipt_ocr_service.save_receipt_file(raw_bytes=raw_bytes, ext=ext)
    submission_ref = f"N4Y-RCP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"

    row = UnisusQrReceiptSubmissionModel(
        submission_ref=submission_ref,
        tenant_id=DEFAULT_TENANT_ID,
        company_id=SATHUS_COMPANY_ID,
        company_ref_id=SATHUS_COMPANY_REF_ID,
        retailer_id=caller["user_id"],
        retailer_ref_id=caller.get("retailer_ref_id"),
        retailer_code=caller.get("user_code"),
        receipt_filename=file.filename or f"receipt{ext}",
        receipt_mime_type=mime,
        receipt_size_bytes=len(raw_bytes),
        receipt_storage_path=storage_path,
        ocr_extracted_data=ocr_data,
        ocr_confidence_scores=confidence_scores,
        retailer_confirmed_data=confirmed_data,
        api_verified_data=None,
        confirmed_transaction_id=tx_id,
        confirmed_utr_number=utr,
        confirmed_amount=confirmed_amount,
        confirmed_upi_id=_clean_field(confirmed_data.get("upi_id")),
        confirmed_payment_date=_clean_field(confirmed_data.get("payment_date")),
        confirmed_payment_time=_clean_field(confirmed_data.get("payment_time")),
        verification_status="PENDING_VERIFICATION",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)

    return {
        "code": 200,
        "success": True,
        "submission": _serialize_receipt_submission(row),
        "msg": "Receipt submitted for verification. Status: Pending Verification.",
    }


@router.get("/receipts", summary="List Own QR Receipt Submissions (Near4You Retailer)")
async def list_retailer_receipts(
    status_filter: Optional[str] = Query(None, alias="status"),
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    await unisus_pay_service.ensure_tables(db)
    stmt = select(UnisusQrReceiptSubmissionModel).where(
        UnisusQrReceiptSubmissionModel.company_ref_id == SATHUS_COMPANY_REF_ID,
        UnisusQrReceiptSubmissionModel.retailer_id == caller["user_id"],
    )
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(UnisusQrReceiptSubmissionModel.verification_status == status_filter.upper())

    rows = (await db.execute(stmt.order_by(desc(UnisusQrReceiptSubmissionModel.created_date)).limit(100))).scalars().all()
    return {
        "code": 200,
        "success": True,
        "count": len(rows),
        "items": [_serialize_receipt_submission(r) for r in rows],
    }


@router.get("/receipts/{submission_ref}/file", summary="Securely Stream Uploaded Receipt File (Near4You Authorized Only)")
async def get_receipt_file(
    submission_ref: str,
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    await unisus_pay_service.ensure_tables(db)
    row = (
        await db.execute(
            select(UnisusQrReceiptSubmissionModel).where(
                UnisusQrReceiptSubmissionModel.submission_ref == submission_ref,
                UnisusQrReceiptSubmissionModel.company_ref_id == SATHUS_COMPANY_REF_ID,
            )
        )
    ).scalars().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt submission not found.")

    if not caller.get("is_admin") and str(row.retailer_id) != str(caller["user_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this receipt file.")

    if not os.path.isfile(row.receipt_storage_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored receipt file not found on server.")

    return FileResponse(
        path=row.receipt_storage_path,
        media_type=row.receipt_mime_type,
        filename=row.receipt_filename,
        content_disposition_type="inline",
    )


@router.get("/receipts/{submission_ref}/preview", summary="Get Base64 Data URL Preview for Receipt (Near4You Authorized Only)")
async def get_receipt_preview(
    submission_ref: str,
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    import base64

    await unisus_pay_service.ensure_tables(db)
    row = (
        await db.execute(
            select(UnisusQrReceiptSubmissionModel).where(
                UnisusQrReceiptSubmissionModel.submission_ref == submission_ref,
                UnisusQrReceiptSubmissionModel.company_ref_id == SATHUS_COMPANY_REF_ID,
            )
        )
    ).scalars().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt submission not found.")

    if not caller.get("is_admin") and str(row.retailer_id) != str(caller["user_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this receipt file.")

    if not os.path.isfile(row.receipt_storage_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored receipt file not found on server.")

    with open(row.receipt_storage_path, "rb") as fh:
        b64 = base64.b64encode(fh.read()).decode("ascii")

    return {
        "code": 200,
        "success": True,
        "filename": row.receipt_filename,
        "mime_type": row.receipt_mime_type,
        "data_url": f"data:{row.receipt_mime_type};base64,{b64}",
    }


@router.get("/admin/receipts", summary="List & Filter Near4You Retailer Receipt Submissions (Near4You Admin Only)")
async def admin_list_receipts(
    search: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    min_amount: Optional[float] = Query(None),
    max_amount: Optional[float] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Near4You Admin authorization required.")
    await unisus_pay_service.ensure_tables(db)

    stmt = select(UnisusQrReceiptSubmissionModel).where(
        UnisusQrReceiptSubmissionModel.company_ref_id == SATHUS_COMPANY_REF_ID
    )
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(UnisusQrReceiptSubmissionModel.verification_status == status_filter.upper())
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                UnisusQrReceiptSubmissionModel.confirmed_utr_number.ilike(q),
                UnisusQrReceiptSubmissionModel.confirmed_transaction_id.ilike(q),
                UnisusQrReceiptSubmissionModel.submission_ref.ilike(q),
                UnisusQrReceiptSubmissionModel.retailer_code.ilike(q),
            )
        )
    if date_from:
        stmt = stmt.where(UnisusQrReceiptSubmissionModel.created_date >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
    if date_to:
        stmt = stmt.where(UnisusQrReceiptSubmissionModel.created_date <= datetime.fromisoformat(f"{date_to}T23:59:59+00:00"))
    if min_amount is not None:
        stmt = stmt.where(UnisusQrReceiptSubmissionModel.confirmed_amount >= min_amount)
    if max_amount is not None:
        stmt = stmt.where(UnisusQrReceiptSubmissionModel.confirmed_amount <= max_amount)

    rows = (await db.execute(stmt.order_by(desc(UnisusQrReceiptSubmissionModel.created_date)).limit(limit))).scalars().all()
    ret_map: Dict[str, str] = {}
    ret_rows = (
        await db.execute(select(RetailerModel).where(RetailerModel.company_ref_id == SATHUS_COMPANY_REF_ID))
    ).scalars().all()
    for r in ret_rows:
        ret_map[str(r.public_id)] = r.store_name or r.owner_name or r.retailer_code or ""

    return {
        "code": 200,
        "success": True,
        "count": len(rows),
        "items": [_serialize_receipt_submission(row, ret_map.get(str(row.retailer_id))) for row in rows],
    }


@router.post("/admin/receipts/{submission_ref}/verify", summary="Verify or Reject Retailer Receipt Submission (Near4You Admin Only)")
async def admin_verify_receipt(
    submission_ref: str,
    req: ReceiptVerifyRequest,
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db),
):
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Near4You Admin authorization required.")
    await unisus_pay_service.ensure_tables(db)

    row = (
        await db.execute(
            select(UnisusQrReceiptSubmissionModel).where(
                UnisusQrReceiptSubmissionModel.submission_ref == submission_ref,
                UnisusQrReceiptSubmissionModel.company_ref_id == SATHUS_COMPANY_REF_ID,
            )
        )
    ).scalars().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt submission not found.")

    if req.action == "REJECTED" and not (req.admin_remarks and req.admin_remarks.strip()):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Rejection remarks are required.")

    api_verified_payload: Optional[Dict[str, Any]] = row.api_verified_data
    ref_lookup = (req.link_unisus_reference_no or row.confirmed_utr_number or row.confirmed_transaction_id or "").strip()
    if ref_lookup:
        matched_pr = (
            await db.execute(
                select(UnisusPayPaymentRequestModel).where(
                    UnisusPayPaymentRequestModel.company_ref_id == SATHUS_COMPANY_REF_ID,
                    UnisusPayPaymentRequestModel.reference_no == ref_lookup,
                )
            )
        ).scalars().first()
        if matched_pr:
            api_verified_payload = {
                "source": "UNISUSPAY_PAYMENT_REQUEST",
                "reference_no": matched_pr.reference_no,
                "unisus_payment_request_id": matched_pr.unisus_payment_request_id,
                "partner_status": matched_pr.status,
                "amount": float(matched_pr.amount),
                "net_amount": float(matched_pr.net_amount),
                "callback_received_at": matched_pr.callback_received_at.isoformat() if matched_pr.callback_received_at else None,
            }

    row.verification_status = req.action
    row.admin_remarks = req.admin_remarks.strip() if req.admin_remarks else None
    row.verified_by = caller.get("actor_email") or "Near4You Admin"
    row.verified_at = datetime.now(timezone.utc)
    if api_verified_payload is not None:
        row.api_verified_data = api_verified_payload

    await db.commit()
    await db.refresh(row)
    return {
        "code": 200,
        "success": True,
        "submission": _serialize_receipt_submission(row),
        "msg": f"Receipt submission marked as {req.action}.",
    }
