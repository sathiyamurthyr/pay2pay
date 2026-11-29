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

import re
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, status, Request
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
    SATHUS_COMPANY_ID, SATHUS_COMPANY_REF_ID, DEFAULT_TENANT_ID
)
from app.infrastructure.db.models import (
    RetailerModel, DistributorModel, SuperDistributorModel,
    RetailerWalletModel, AdminUserModel, CompanyModel
)
from app.infrastructure.db.topup_request_model import TopupRequestModel
from app.application.unisus_pay_service import unisus_pay_service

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
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns available collection QR codes for Sathus Company members.
    Strictly isolated to Sathus Company Super Distributors, Distributors, and Retailers.
    """
    qrs = await unisus_pay_service.get_active_qrs_for_sathus(db=db)
    return {
        "code": 200,
        "success": True,
        "company": "SATHUS PRIVATE LIMITED",
        "user_role": caller["user_type"],
        "count": len(qrs),
        "data": {
            "qrs": qrs
        },
        "msg": "Active QR codes retrieved successfully."
    }


# ==============================================================================
# 3. SUBMIT PAYMENT REQUEST (SD, DIST, RET ONLY)
# ==============================================================================

@router.post("/submit-payment-request", summary="Submit Unisus Pay Payment Request")
async def submit_payment_request(
    req: UnisusPaymentRequestSubmit,
    caller: dict = Depends(verify_sathus_network_member),
    db: AsyncSession = Depends(get_db)
):
    """
    Submits payment request to Unisus Pay (/api/apiclient/payment-request)
    and automatically registers a corresponding TopupRequestModel in the system.
    """
    clean_ref = req.reference_no.strip()
    clean_img = req.receipt_image.strip()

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
    """Queries live partner wallet balance from Unisus Pay."""
    if not caller.get("is_admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin authorization required.")

    balance = await unisus_pay_service.get_balance(db=db)
    return {
        "code": 200,
        "success": True,
        "balance": balance,
        "currency": "INR",
        "service": "UNISUSPAY",
        "msg": "Balance retrieved successfully"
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
    return {
        "code": 200,
        "success": True,
        "count": len(qrs),
        "data": qrs,
        "sync_status": sync_status,
        "msg": "QR codes synchronized and updated successfully."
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
