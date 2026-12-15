import uuid
from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Header, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.core.database import get_db
from app.application.dependencies import get_current_token_payload, get_optional_current_user
from app.core.exceptions import DomainException
from app.application.enterprise_payout_execution_service import EnterprisePayoutExecutionService
from app.application.service_test_mode import is_authorized_test_controller
from app.application.menu_favorite_service import MenuFavoriteService
from app.application.transaction_security_service import (
    TransactionSecurityException,
    TransactionSecurityService,
)
from app.infrastructure.db.enterprise_payout_models import EnterprisePayoutTransactionModel
from app.infrastructure.db.models import RetailerModel

router = APIRouter(prefix="/payout/execution", tags=["Enterprise Payout Execution"])

class PayoutExecutionRequest(BaseModel):
    customer_id: uuid.UUID = Field(..., description="Customer Public UUID")
    beneficiary_id: uuid.UUID = Field(..., description="Beneficiary Public UUID")
    retailer_id: uuid.UUID = Field(..., description="Retailer Public UUID")
    tenant_id: Optional[uuid.UUID] = Field(
        default=None, description="Tenant ID"
    )
    amount: float = Field(..., gt=0.0, description="Payout Transfer Amount")
    mpin: str = Field(..., min_length=4, max_length=6, description="Retailer / Customer 4-6 digit MPIN")
    idempotency_key: Optional[str] = Field(None, description="Unique client idempotency key")
    tx_auth_ref: Optional[str] = Field(None, description="Pre-approved Maker-Checker authorization reference")
    device_id: Optional[str] = Field(None, description="Verified client device identifier")
    mode: str = Field("IMPS", description="Transfer Mode: IMPS, NEFT, RTGS, UPI")
    mock_scenario: Optional[str] = Field(None, description="Test Mode scenario (SUCCESS, FAILED, PENDING, TIMEOUT, REVERSED, BENE_VALIDATION_FAILED)")

class ManualReversalRequest(BaseModel):
    reason: str = Field(..., description="Reason for triggering reversal")

@router.post("/initiate", summary="Execute Banking-Grade Step 1-8 Payout Flow")
async def initiate_payout(
    req: PayoutExecutionRequest,
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    uid = identity.user_ref_id if identity.is_admin else (identity.retailer_ref_id or identity.user_ref_id)
    # Enforce strict company & retailer ownership on payout execution
    target_ret = (await db.execute(select(RetailerModel).where(RetailerModel.public_id == req.retailer_id))).scalars().first()
    if not target_ret or int(target_ret.company_ref_id) != int(identity.company_ref_id):
        raise HTTPException(status_code=403, detail="Cross-company or invalid retailer payout denied.")
    if not identity.is_admin and int(target_ret.retailer_ref_id) != int(uid):
        raise HTTPException(status_code=403, detail="Retailer cannot initiate payout for another retailer.")

    try:
        idem_key = req.idempotency_key or f"IDEM-{uuid.uuid4().hex[:16].upper()}"
        auth_rec = await TransactionSecurityService.authorize_transaction(
            db,
            cmp_ref_id=int(identity.company_ref_id),
            user_ref_id=int(uid),
            actor_email=identity.actor_email,
            actor_role="ADMIN" if identity.is_admin else "RETAILER",
            is_admin=bool(identity.is_admin),
            channel="PAYOUT",
            amount=float(req.amount),
            currency="INR",
            beneficiary_ref=str(req.beneficiary_id),
            destination_account=str(req.beneficiary_id),
            tx_pin=req.mpin,
            tx_auth_ref=req.tx_auth_ref,
            idempotency_key=idem_key,
            device_id=req.device_id,
            session_id=payload.get("sid") or payload.get("jti"),
            ip_address=request.client.host if request.client else None,
            actor_sub=str(payload.get("sub") or ""),
        )
        res = await EnterprisePayoutExecutionService.initiate_payout_execution(
            db=db,
            customer_id=req.customer_id,
            beneficiary_id=req.beneficiary_id,
            retailer_id=req.retailer_id,
            tenant_id=req.tenant_id,
            amount=req.amount,
            mpin=req.mpin,
            idempotency_key=idem_key,
            mode=req.mode,
            user_role="ADMIN" if identity.is_admin else "RETAILER",
            mock_scenario=req.mock_scenario,
            allow_mock_scenario_control=is_authorized_test_controller(payload, current_user),
        )
        if not res.get("success") and not res.get("is_duplicate"):
            raise HTTPException(status_code=400, detail=res)
        auth_rec.status = "EXECUTED"
        await db.commit()
        return res
    except TransactionSecurityException as tse:
        raise HTTPException(status_code=tse.status_code, detail={"code": tse.code, "message": tse.message, **tse.details})
    except DomainException as de:
        raise HTTPException(status_code=400, detail=str(de))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal Payout Execution Error: {str(e)}")

from sqlalchemy.orm import selectinload

@router.get("/{transaction_id}/status", summary="Get Payout Transaction Details & Audit Trail")
async def get_payout_status(
    transaction_id: uuid.UUID,
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    stmt = select(EnterprisePayoutTransactionModel).options(
        selectinload(EnterprisePayoutTransactionModel.ledger_entries),
        selectinload(EnterprisePayoutTransactionModel.audit_logs)
    ).where(
        EnterprisePayoutTransactionModel.public_id == transaction_id
    )
    res = await db.execute(stmt)
    tx = res.scalars().first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    tx_ret = (await db.execute(select(RetailerModel).where(RetailerModel.public_id == tx.retailer_id))).scalars().first()
    if tx_ret and int(tx_ret.company_ref_id) != int(identity.company_ref_id):
        raise HTTPException(status_code=403, detail="Cross-company payout status access denied.")
    uid = identity.user_ref_id if identity.is_admin else (identity.retailer_ref_id or identity.user_ref_id)
    if not identity.is_admin and tx_ret and int(tx_ret.retailer_ref_id) != int(uid):
        raise HTTPException(status_code=403, detail="Unauthorized payout status access.")

    ledger_list = []
    for l in tx.ledger_entries:
        ledger_list.append({
            "entry_number": l.entry_number,
            "entry_type": l.entry_type,
            "account_type": l.account_type,
            "amount": l.amount,
            "balance_after": l.balance_after,
            "description": l.description,
            "is_reversal": l.is_reversal_entry
        })

    audit_list = []
    for a in tx.audit_logs:
        audit_list.append({
            "action": a.action,
            "previous_status": a.previous_status,
            "new_status": a.new_status,
            "actor_type": a.actor_type,
            "actor_id": a.actor_id,
            "timestamp": a.timestamp.isoformat() if a.timestamp else None,
            "details": a.details
        })

    return {
        "transaction_id": str(tx.public_id),
        "transaction_number": tx.transaction_number,
        "idempotency_key": tx.idempotency_key,
        "status": tx.status.value if hasattr(tx.status, "value") else str(tx.status),
        "status_description": tx.status_description,
        "amount": tx.amount,
        "charges": tx.charges,
        "commission": tx.commission,
        "net_debit": tx.net_debit,
        "wallet_before": tx.wallet_before,
        "wallet_after": tx.wallet_after,
        "vendor_name": tx.vendor_name,
        "vendor_ref": tx.vendor_ref,
        "rrn": tx.rrn,
        "utr_number": tx.utr_number,
        "is_reversed": tx.is_reversed,
        "reversal_transaction_id": str(tx.reversal_transaction_id) if tx.reversal_transaction_id else None,
        "reversal_reason": tx.reversal_reason,
        "reversal_at": tx.reversal_at.isoformat() if tx.reversal_at else None,
        "retry_count": tx.retry_count,
        "initiated_at": tx.initiated_at.isoformat() if tx.initiated_at else None,
        "completed_at": tx.completed_at.isoformat() if tx.completed_at else None,
        "ledger_entries": ledger_list,
        "audit_logs": audit_list
    }

@router.post("/{transaction_id}/reverse", summary="Trigger Auto Reversal with Double-Reversal Guard")
async def reverse_payout(
    transaction_id: uuid.UUID,
    req: ManualReversalRequest,
    db: AsyncSession = Depends(get_db)
):
    try:
        res = await EnterprisePayoutExecutionService.execute_auto_reversal(
            db=db,
            transaction_id=transaction_id,
            reversal_reason=req.reason,
            actor_id="ADMIN"
        )
        await db.commit()
        return res
    except DomainException as de:
        raise HTTPException(status_code=400, detail=str(de))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Reversal failed: {str(e)}")

@router.post("/reconcile-pending", summary="Run Background Pending Poller Job")
async def reconcile_pending(db: AsyncSession = Depends(get_db)):
    res = await EnterprisePayoutExecutionService.reconcile_pending_transactions(db)
    return res
