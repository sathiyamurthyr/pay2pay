"""EPIC-024 — Domestic Money Transfer (DMT) Transaction Engine — API Router"""
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import get_db, get_current_user, get_current_token_payload
from app.infrastructure.db.models import AdminUserModel
from app.application.dtos import APIResponse
from app.application.dmt_service import DmtService
from app.application.dmt_dtos import (
    DmtChargeCalculateRequest, DmtTransferCreateRequest,
    DmtReversalRequest, DmtSearchRequest
)

router = APIRouter(prefix="/dmt", tags=["Domestic Money Transfer (DMT) Engine"])


# ── Telemetry & Dashboard ─────────────────────────────────────────────────────

@router.get("/dashboard", response_model=APIResponse)
async def get_dmt_dashboard(
    db: AsyncSession = Depends(get_db),
    current_user: AdminUserModel = Depends(get_current_user)
):
    """Get real-time telemetry metrics for DMT transfers."""
    metrics = await DmtService.get_dashboard_metrics(db)
    return APIResponse(data=metrics.model_dump())


# ── Fee & Commission Calculator ──────────────────────────────────────────────

@router.post("/transfers/calculate-charges", response_model=APIResponse)
async def calculate_charges(
    req: DmtChargeCalculateRequest,
    current_user: AdminUserModel = Depends(get_current_user)
):
    """Calculate transfer charges, GST (18%), and retailer/distributor commission breakdown."""
    calc = DmtService.calculate_charges(req)
    return APIResponse(data=calc.model_dump())


# ── Transfer Processing Engine ────────────────────────────────────────────────

@router.post("/transfers", response_model=APIResponse, status_code=201)
async def create_transfer(
    req: DmtTransferCreateRequest,
    request: Request,
    x_tx_pin: Optional[str] = Header(None, alias="X-Tx-Pin"),
    x_tx_auth_ref: Optional[str] = Header(None, alias="X-Tx-Auth-Ref"),
    x_idempotency_key: Optional[str] = Header(None, alias="X-Idempotency-Key"),
    x_device_id: Optional[str] = Header(None, alias="X-Device-Id"),
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db),
    current_user: AdminUserModel = Depends(get_current_user)
):
    """Initiate and process a Domestic Money Transfer (IMPS/NEFT/RTGS) through the Transaction Security Gateway."""
    from app.application.menu_favorite_service import MenuFavoriteService
    from app.application.transaction_security_service import (
        TransactionSecurityException,
        TransactionSecurityService,
    )

    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    uid = identity.user_ref_id if identity.is_admin else (identity.retailer_ref_id or identity.user_ref_id)
    try:
        auth_rec = await TransactionSecurityService.authorize_transaction(
            db,
            cmp_ref_id=int(identity.company_ref_id),
            user_ref_id=int(uid),
            actor_email=identity.actor_email,
            actor_role="ADMIN" if identity.is_admin else "RETAILER",
            is_admin=bool(identity.is_admin),
            channel="DMT",
            amount=float(getattr(req, "amount", 0.0)),
            currency="INR",
            beneficiary_ref=str(getattr(req, "beneficiary_id", "")),
            destination_account=str(getattr(req, "beneficiary_id", "")),
            tx_pin=x_tx_pin or getattr(req, "mpin", None) or getattr(req, "tx_pin", None),
            tx_auth_ref=x_tx_auth_ref,
            idempotency_key=x_idempotency_key or getattr(req, "idempotency_key", None),
            device_id=x_device_id,
            session_id=payload.get("sid") or payload.get("jti"),
            ip_address=request.client.host if request.client else None,
            actor_sub=str(payload.get("sub") or ""),
        )
    except TransactionSecurityException as tse:
        raise HTTPException(
            status_code=tse.status_code,
            detail={"code": tse.code, "message": tse.message, **tse.details},
        )
    txn = await DmtService.create_transfer(db, req)
    auth_rec.status = "EXECUTED"
    await db.commit()
    return APIResponse(message="Transfer processed successfully", data=txn.model_dump(mode="json"))


@router.get("/transfers", response_model=APIResponse)
async def list_transfers(
    query: Optional[str] = Query(default=None),
    customer_id: Optional[uuid.UUID] = Query(default=None),
    beneficiary_id: Optional[uuid.UUID] = Query(default=None),
    retailer_id: Optional[uuid.UUID] = Query(default=None),
    transaction_status: Optional[str] = Query(default=None),
    transaction_mode: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: AdminUserModel = Depends(get_current_user)
):
    """Search & filter DMT transfer history."""
    search_req = DmtSearchRequest(
        query=query, customer_id=customer_id, beneficiary_id=beneficiary_id,
        retailer_id=retailer_id, transaction_status=transaction_status,
        transaction_mode=transaction_mode, page=page, page_size=page_size
    )
    transfers = await DmtService.list_transfers(db, search_req)
    return APIResponse(data=[t.model_dump(mode="json") for t in transfers])


@router.get("/transfers/{txn_id}", response_model=APIResponse)
async def get_transfer(
    txn_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: AdminUserModel = Depends(get_current_user)
):
    """Get single DMT transaction record."""
    txn = await DmtService.get_transfer(db, txn_id)
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return APIResponse(data=txn.model_dump(mode="json"))


# ── Reversal Engine ───────────────────────────────────────────────────────────

@router.post("/transfers/{txn_id}/reverse", response_model=APIResponse)
async def reverse_transfer(
    txn_id: uuid.UUID,
    req: DmtReversalRequest,
    db: AsyncSession = Depends(get_db),
    current_user: AdminUserModel = Depends(get_current_user)
):
    """Reverse a DMT transaction and post reversal ledgers."""
    rev = await DmtService.reverse_transfer(db, txn_id, req)
    return APIResponse(message="Transaction reversed successfully", data=rev.model_dump(mode="json"))
