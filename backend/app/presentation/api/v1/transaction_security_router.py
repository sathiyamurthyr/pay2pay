"""
Enterprise Security & Transaction Fraud Prevention API Router.
Provides:
- Company-scoped security policy & transaction limits
- Transaction Authorization Gateway & Maker-Checker approvals
- Emergency Company/Channel Freeze, Session Revocation, and Entity Blocking
- Real-Time Security Incident Alerts & Tamper-Evident Audit Logs
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.menu_favorite_service import MenuFavoriteService
from app.application.transaction_security_service import (
    TransactionSecurityException,
    TransactionSecurityService,
)
from app.core.database import get_db
from app.application.dependencies import get_current_token_payload, get_optional_current_user
from app.infrastructure.db.transaction_security_models import (
    SecurityAuditEventModel,
    SecurityEntityControlModel,
    SecurityIncidentAlertModel,
    TransactionAuthorizationModel,
)

router = APIRouter(prefix="/security/enterprise", tags=["Enterprise Transaction Security"])


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for") or ""
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def _resolve_actor(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    roles = {str(r).upper() for r in (identity.role_codes or [])}
    return {
        "company_ref_id": int(identity.company_ref_id),
        "user_ref_id": int(identity.user_ref_id or 0),
        "retailer_ref_id": int(identity.retailer_ref_id or identity.user_ref_id or 0),
        "is_admin": bool(identity.is_admin),
        "is_super_admin": bool(identity.is_super_admin or roles.intersection({"SUPER_ADMIN", "PLATFORM_ADMIN"})),
        "actor_email": identity.actor_email or "user",
        "actor_role": "ADMIN" if identity.is_admin else "RETAILER",
        "sub": str(payload.get("sub") or ""),
        "session_id": payload.get("sid") or payload.get("jti"),
        "ip": _client_ip(request),
    }


async def _require_security_admin(actor: Dict[str, Any] = Depends(_resolve_actor)) -> Dict[str, Any]:
    if not actor["is_admin"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Security administrator privileges required.")
    return actor


def _scope_cmp(actor: Dict[str, Any], requested_cmp: Optional[int]) -> int:
    if requested_cmp is not None and not actor["is_super_admin"] and int(requested_cmp) != actor["company_ref_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company security access denied.")
    return int(requested_cmp) if (requested_cmp is not None and actor["is_super_admin"]) else actor["company_ref_id"]


class PolicyUpdateIn(BaseModel):
    cmp_ref_id: Optional[int] = None
    require_tx_pin_for_transfers: Optional[bool] = None
    enhanced_verification_enabled: Optional[bool] = None
    maker_checker_threshold: Optional[float] = Field(None, ge=0)
    required_approvals: Optional[int] = Field(None, ge=1, le=5)
    per_tx_limit: Optional[float] = Field(None, gt=0)
    daily_limit: Optional[float] = Field(None, gt=0)
    new_beneficiary_cooling_mins: Optional[int] = Field(None, ge=0, le=1440)
    new_beneficiary_limit: Optional[float] = Field(None, ge=0)
    block_new_beneficiaries: Optional[bool] = None


class EmergencyFreezeIn(BaseModel):
    cmp_ref_id: Optional[int] = None
    freeze_all_transfers: bool
    frozen_channels: Optional[List[str]] = None
    enhanced_verification_enabled: Optional[bool] = None
    reason: str = Field(..., min_length=3, max_length=500)


class RevokeSessionsIn(BaseModel):
    cmp_ref_id: Optional[int] = None
    target_user_ref_id: Optional[int] = None


class EntityControlIn(BaseModel):
    cmp_ref_id: Optional[int] = None
    entity_type: str = Field(..., pattern="^(USER|BENEFICIARY|API_KEY)$")
    entity_ref: str = Field(..., min_length=1, max_length=128)
    is_blocked: bool = True
    reason: str = Field(..., min_length=3, max_length=500)


class EvaluateAuthIn(BaseModel):
    channel: str = Field(..., min_length=2, max_length=32)
    amount: float = Field(..., gt=0)
    currency: str = Field("INR", min_length=3, max_length=8)
    beneficiary_ref: Optional[str] = None
    destination_account: Optional[str] = None
    tx_pin: Optional[str] = None
    idempotency_key: Optional[str] = None
    device_id: Optional[str] = None


class ApproveAuthIn(BaseModel):
    tx_pin: str = Field(..., min_length=4, max_length=64)


class RejectAuthIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


@router.get("/policy")
async def get_company_policy(
    cmp_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    pol = await TransactionSecurityService.get_or_create_policy(db, cid)
    await db.commit()
    return {
        "success": True,
        "item": {
            "cmp_ref_id": pol.cmp_ref_id,
            "freeze_all_transfers": pol.freeze_all_transfers,
            "frozen_channels": pol.frozen_channels or [],
            "enhanced_verification_enabled": pol.enhanced_verification_enabled,
            "require_tx_pin_for_transfers": pol.require_tx_pin_for_transfers,
            "maker_checker_threshold": pol.maker_checker_threshold,
            "required_approvals": pol.required_approvals,
            "per_tx_limit": pol.per_tx_limit,
            "daily_limit": pol.daily_limit,
            "new_beneficiary_cooling_mins": pol.new_beneficiary_cooling_mins,
            "new_beneficiary_limit": pol.new_beneficiary_limit,
            "block_new_beneficiaries": pol.block_new_beneficiaries,
            "freeze_reason": pol.freeze_reason,
            "updated_by": pol.updated_by,
        },
    }


@router.put("/policy")
async def update_company_policy(
    req: PolicyUpdateIn,
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, req.cmp_ref_id)
    pol = await TransactionSecurityService.get_or_create_policy(db, cid)
    for field in (
        "require_tx_pin_for_transfers",
        "enhanced_verification_enabled",
        "maker_checker_threshold",
        "required_approvals",
        "per_tx_limit",
        "daily_limit",
        "new_beneficiary_cooling_mins",
        "new_beneficiary_limit",
        "block_new_beneficiaries",
    ):
        val = getattr(req, field)
        if val is not None:
            setattr(pol, field, val)
    pol.updated_by = admin["actor_email"]
    await TransactionSecurityService.log_audit_event(
        db,
        cmp_ref_id=cid,
        user_ref_id=admin["user_ref_id"],
        actor_email=admin["actor_email"],
        actor_role="SECURITY_ADMIN",
        action="COMPANY_POLICY_UPDATED",
        resource_type="COMPANY_POLICY",
        resource_ref=str(cid),
        ip_address=admin["ip"],
        details=req.model_dump(exclude_none=True),
    )
    await db.commit()
    return {"success": True, "message": "Company security policy updated."}


@router.post("/emergency/freeze")
async def emergency_freeze_transfers(
    req: EmergencyFreezeIn,
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, req.cmp_ref_id)
    pol = await TransactionSecurityService.toggle_company_freeze(
        db,
        cmp_ref_id=cid,
        freeze_all_transfers=req.freeze_all_transfers,
        frozen_channels=req.frozen_channels,
        enhanced_verification_enabled=req.enhanced_verification_enabled,
        reason=req.reason,
        actor_user_ref_id=admin["user_ref_id"],
        actor_email=admin["actor_email"],
        ip_address=admin["ip"],
    )
    return {
        "success": True,
        "freeze_all_transfers": pol.freeze_all_transfers,
        "frozen_channels": pol.frozen_channels or [],
        "enhanced_verification_enabled": pol.enhanced_verification_enabled,
    }


@router.post("/emergency/revoke-sessions")
async def emergency_revoke_sessions(
    req: RevokeSessionsIn,
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, req.cmp_ref_id)
    cnt = await TransactionSecurityService.revoke_sessions(
        db,
        cmp_ref_id=cid,
        target_user_ref_id=req.target_user_ref_id,
        actor_user_ref_id=admin["user_ref_id"],
        actor_email=admin["actor_email"],
        ip_address=admin["ip"],
    )
    return {"success": True, "revoked_count": cnt}


@router.post("/emergency/entity-control")
async def emergency_entity_control(
    req: EntityControlIn,
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, req.cmp_ref_id)
    await TransactionSecurityService.ensure_tables(db)
    existing = (
        await db.execute(
            select(SecurityEntityControlModel).where(
                SecurityEntityControlModel.cmp_ref_id == cid,
                SecurityEntityControlModel.entity_type == req.entity_type,
                SecurityEntityControlModel.entity_ref == req.entity_ref,
            )
        )
    ).scalars().first()
    if existing:
        existing.is_blocked = req.is_blocked
        existing.reason = req.reason
        existing.blocked_by = admin["actor_email"]
    else:
        db.add(
            SecurityEntityControlModel(
                cmp_ref_id=cid,
                entity_type=req.entity_type,
                entity_ref=req.entity_ref,
                is_blocked=req.is_blocked,
                reason=req.reason,
                blocked_by=admin["actor_email"],
            )
        )
    await TransactionSecurityService.log_audit_event(
        db,
        cmp_ref_id=cid,
        user_ref_id=admin["user_ref_id"],
        actor_email=admin["actor_email"],
        actor_role="SECURITY_ADMIN",
        action="ENTITY_CONTROL_UPDATED",
        resource_type=req.entity_type,
        resource_ref=req.entity_ref,
        ip_address=admin["ip"],
        details={"is_blocked": req.is_blocked, "reason": req.reason},
    )
    await db.commit()
    return {"success": True, "entity_type": req.entity_type, "entity_ref": req.entity_ref, "is_blocked": req.is_blocked}


@router.post("/authorizations/evaluate")
async def evaluate_and_authorize_transaction(
    req: EvaluateAuthIn,
    actor: Dict[str, Any] = Depends(_resolve_actor),
    db: AsyncSession = Depends(get_db),
):
    try:
        uid = actor["user_ref_id"] if actor["is_admin"] else actor["retailer_ref_id"]
        auth = await TransactionSecurityService.authorize_transaction(
            db,
            cmp_ref_id=actor["company_ref_id"],
            user_ref_id=uid,
            actor_email=actor["actor_email"],
            actor_role=actor["actor_role"],
            is_admin=actor["is_admin"],
            channel=req.channel,
            amount=req.amount,
            currency=req.currency,
            beneficiary_ref=req.beneficiary_ref,
            destination_account=req.destination_account,
            tx_pin=req.tx_pin,
            idempotency_key=req.idempotency_key,
            device_id=req.device_id,
            session_id=actor["session_id"],
            ip_address=actor["ip"],
            actor_sub=actor["sub"],
        )
        return {
            "success": True,
            "auth_reference": auth.auth_reference,
            "status": auth.status,
            "risk_level": auth.risk_level,
            "risk_score": auth.risk_score,
        }
    except TransactionSecurityException as tse:
        raise HTTPException(
            status_code=tse.status_code,
            detail={"code": tse.code, "message": tse.message, **tse.details},
        )


@router.get("/authorizations")
async def list_authorizations(
    cmp_ref_id: Optional[int] = Query(None),
    status_filter: Optional[str] = Query(None),
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    await TransactionSecurityService.ensure_tables(db)
    stmt = (
        select(TransactionAuthorizationModel)
        .where(TransactionAuthorizationModel.cmp_ref_id == cid)
        .order_by(desc(TransactionAuthorizationModel.transaction_authorizations_ref_id))
        .limit(100)
    )
    if status_filter:
        stmt = stmt.where(TransactionAuthorizationModel.status == status_filter.upper())
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "success": True,
        "items": [
            {
                "auth_reference": r.auth_reference,
                "actor_email": r.actor_email,
                "channel": r.channel,
                "tx_amount": r.tx_amount,
                "currency": r.currency,
                "beneficiary_ref": r.beneficiary_ref,
                "risk_score": r.risk_score,
                "risk_level": r.risk_level,
                "risk_factors": r.risk_factors or [],
                "status": r.status,
                "approval_count": r.approval_count,
                "required_approvals": r.required_approvals,
                "approver_ids": r.approver_ids or [],
                "decision_reason": r.decision_reason,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/authorizations/{auth_reference}/approve")
async def approve_pending_authorization(
    auth_reference: str,
    req: ApproveAuthIn,
    cmp_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    try:
        rec = await TransactionSecurityService.approve_pending_authorization(
            db,
            cmp_ref_id=cid,
            auth_reference=auth_reference,
            approver_user_ref_id=admin["user_ref_id"],
            approver_email=admin["actor_email"],
            approver_role=admin["actor_role"],
            tx_pin=req.tx_pin,
            ip_address=admin["ip"],
            actor_sub=admin["sub"],
        )
        return {
            "success": True,
            "auth_reference": rec.auth_reference,
            "status": rec.status,
            "approval_count": rec.approval_count,
            "approver_ids": rec.approver_ids,
        }
    except LookupError as le:
        raise HTTPException(status_code=404, detail=str(le))
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@router.post("/authorizations/{auth_reference}/reject")
async def reject_pending_authorization(
    auth_reference: str,
    req: RejectAuthIn,
    cmp_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    await TransactionSecurityService.ensure_tables(db)
    rec = (
        await db.execute(
            select(TransactionAuthorizationModel).where(
                TransactionAuthorizationModel.auth_reference == auth_reference,
                TransactionAuthorizationModel.cmp_ref_id == cid,
            )
        )
    ).scalars().first()
    if not rec:
        raise HTTPException(status_code=404, detail="Authorization not found.")
    rec.status = "REJECTED"
    rec.decision_reason = req.reason
    await TransactionSecurityService.log_audit_event(
        db,
        cmp_ref_id=cid,
        user_ref_id=admin["user_ref_id"],
        actor_email=admin["actor_email"],
        actor_role=admin["actor_role"],
        action="MAKER_CHECKER_REJECTED",
        resource_type="TRANSACTION_AUTH",
        resource_ref=auth_reference,
        ip_address=admin["ip"],
        details={"reason": req.reason},
    )
    await db.commit()
    return {"success": True, "auth_reference": rec.auth_reference, "status": rec.status}


@router.get("/incidents")
async def list_security_incidents(
    cmp_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    await TransactionSecurityService.ensure_tables(db)
    rows = (
        await db.execute(
            select(SecurityIncidentAlertModel)
            .where(SecurityIncidentAlertModel.cmp_ref_id == cid)
            .order_by(desc(SecurityIncidentAlertModel.security_incident_alerts_ref_id))
            .limit(100)
        )
    ).scalars().all()
    return {
        "success": True,
        "items": [
            {
                "ref_id": r.ref_id,
                "severity": r.severity,
                "category": r.category,
                "title": r.title,
                "details": r.details or {},
                "status": r.status,
                "resolved_by": r.resolved_by,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/incidents/{incident_ref_id}/resolve")
async def resolve_security_incident(
    incident_ref_id: int,
    cmp_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    await TransactionSecurityService.ensure_tables(db)
    inc = (
        await db.execute(
            select(SecurityIncidentAlertModel).where(
                SecurityIncidentAlertModel.security_incident_alerts_ref_id == int(incident_ref_id),
                SecurityIncidentAlertModel.cmp_ref_id == cid,
            )
        )
    ).scalars().first()
    if not inc:
        raise HTTPException(status_code=404, detail="Security incident not found.")
    inc.status = "RESOLVED"
    inc.resolved_by = admin["actor_email"]
    inc.resolved_at = datetime.now(timezone.utc)
    await db.commit()
    return {"success": True, "ref_id": inc.ref_id, "status": inc.status}


@router.get("/audit-logs")
async def list_security_audit_logs(
    cmp_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(_require_security_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    await TransactionSecurityService.ensure_tables(db)
    rows = (
        await db.execute(
            select(SecurityAuditEventModel)
            .where(SecurityAuditEventModel.cmp_ref_id == cid)
            .order_by(desc(SecurityAuditEventModel.security_audit_events_ref_id))
            .limit(100)
        )
    ).scalars().all()
    return {
        "success": True,
        "items": [
            {
                "ref_id": r.ref_id,
                "action": r.action,
                "actor_email": r.actor_email,
                "actor_role": r.actor_role,
                "resource_type": r.resource_type,
                "resource_ref": r.resource_ref,
                "ip_address": r.ip_address,
                "details": r.details or {},
                "event_hash": r.event_hash,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }
