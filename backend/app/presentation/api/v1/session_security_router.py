import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, status, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, or_, desc, text
from sqlalchemy.ext.asyncio import AsyncSession
import logging

from app.core.database import get_db
from app.core.security import hash_password, verify_password
from app.application.dependencies import get_current_token_payload
from app.infrastructure.db.models import AdminUserModel, RetailerModel, RetailerContactModel
from app.infrastructure.db.customer_models import CustomerModel
from app.infrastructure.db.auth_models import AuthUserModel
from app.infrastructure.db.session_security_models import (
    SessionAuditLogModel, RetailerSecuritySettingsModel, UserSecuritySettingsModel
)
from app.application.mpin_service import _hash_mpin
from app.core.single_tab_lease import (
    DEFAULT_TAB_LEASE_TTL_SECONDS,
    SingleTabLeaseManager,
    is_valid_tab_id,
    resolve_tab_scope,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Security & Screen Lock Authentication"])

SETTINGS_STORE: Dict[str, Dict[str, Any]] = {}
DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

# ------------------------------------------------------------------------------
# Pydantic Schemas
# ------------------------------------------------------------------------------

class UnlockPinRequest(BaseModel):
    pin: Optional[str] = None
    mpin: Optional[str] = None
    retailer_id: Optional[str] = None
    tenant_id: Optional[str] = None
    device_info: Optional[str] = None
    browser: Optional[str] = None
    os_name: Optional[str] = None
    ip_address: Optional[str] = None

class PinSetupRequest(BaseModel):
    pin: str = Field(..., min_length=4, max_length=4, description="Exactly 4-digit security PIN")
    confirm_pin: Optional[str] = Field(None, description="Confirm 4-digit security PIN")
    current_pin: Optional[str] = Field(None, description="Required when changing an already configured security PIN")

class SecuritySettingsUpdateRequest(BaseModel):
    retailer_id: Optional[str] = None
    tenant_id: Optional[str] = None
    theme_mode: Optional[str] = Field("AUTO", description="AUTO | LIGHT | DARK")
    timezone: Optional[str] = Field("Asia/Kolkata", description="Configured Retailer Timezone")
    auto_lock_enabled: bool = True
    idle_timeout_minutes: int = Field(1, ge=0, le=60)
    warning_seconds: int = Field(30, ge=10, le=60)
    lock_on_minimize: bool = True
    lock_on_sleep: bool = True
    biometric_enabled: Optional[bool] = None


class SessionAuditRequest(BaseModel):
    retailer_id: Optional[str] = None
    tenant_id: Optional[str] = None
    event_type: str = Field(..., description="SESSION_LOCKED | TIMEOUT_WARNING | UNLOCK_SUCCESS | UNLOCK_FAILED | LOGOUT")
    device_info: Optional[str] = None
    browser: Optional[str] = None
    os_name: Optional[str] = None
    ip_address: Optional[str] = None
    details: Optional[Dict[str, Any]] = None


class SessionLockRequest(BaseModel):
    retailer_id: Optional[str] = None
    tenant_id: Optional[str] = None
    device_info: Optional[str] = None
    browser: Optional[str] = None
    os_name: Optional[str] = None
    ip_address: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    reason: Optional[str] = "Manual terminal lock"


def _safe_audit_fields(req: Any) -> Dict[str, Any]:
    if not req:
        return {"device_info": None, "browser": None, "os_name": None, "ip_address": None}
    return {
        "device_info": str(req.device_info)[:500] if getattr(req, "device_info", None) else None,
        "browser": str(req.browser)[:500] if getattr(req, "browser", None) else None,
        "os_name": str(req.os_name)[:255] if getattr(req, "os_name", None) else None,
        "ip_address": str(req.ip_address)[:45] if getattr(req, "ip_address", None) else None,
    }


# Helper function to resolve user security settings
async def get_or_create_user_security_settings(
    db: AsyncSession,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID = DEFAULT_TENANT_ID,
    company_id: Optional[uuid.UUID] = None,
    portal: str = "RETAILER"
) -> UserSecuritySettingsModel:
    stmt = select(UserSecuritySettingsModel).where(
        and_(
            UserSecuritySettingsModel.user_id == user_id,
            UserSecuritySettingsModel.portal == portal
        )
    )
    sec = (await db.execute(stmt)).scalars().first()

    if not sec:
        sec = UserSecuritySettingsModel(
            public_id=uuid.uuid4(),
            user_id=user_id,
            tenant_id=tenant_id,
            company_id=company_id,
            portal=portal,
            security_pin_hash=None,
            pin_enabled=False,
            failed_attempt_count=0
        )
        db.add(sec)
        await db.commit()
        await db.refresh(sec)

    return sec


import hmac
import hashlib

MPIN_SECRET_SALT = "PAY2PAY_ENTERPRISE_MPIN_SALT_KEY_v1_2026"

def _hash_mpin(pin: str, customer_id_str: str) -> str:
    salt = f"{MPIN_SECRET_SALT}:{customer_id_str}".encode("utf-8")
    return hmac.new(salt, pin.encode("utf-8"), hashlib.sha256).hexdigest()

# ------------------------------------------------------------------------------
# LOCK & STATUS API ENDPOINTS (Database-Backed Persistent Terminal Lock)
# ------------------------------------------------------------------------------

def _is_exempt_terminal_lock(payload: dict) -> bool:
    """Admins, Super Admins, and read-only Audit Portal users do not use Retailer POS terminal locks."""
    roles = [str(r).upper() for r in (payload.get("roles") or [])]
    if payload.get("role"):
        roles.append(str(payload.get("role")).upper())
    return bool(
        payload.get("is_super_admin") is True
        or payload.get("audit_portal_only") is True
        or payload.get("user_type_ref_id") in (1, 5)
        or any(
            r in (
                "ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "OPS_ADMIN",
                "FINANCE", "COMPANY_ADMIN", "COMPLIANCE_OFFICER",
                "AUDIT", "AUDIT_USER",
            )
            for r in roles
        )
    )


@router.post("/session/lock", summary="Lock Active Terminal / Session")
@router.post("/auth/security/lock", summary="Lock Active Terminal / Session (Alias)")
async def lock_screen_session(
    req: Optional[SessionLockRequest] = None,
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    """
    Authoritative terminal lock endpoint.
    Persists locked state to UserSecuritySettingsModel so workstation screen lock
    never collides with transaction MPIN lockout flags.
    """
    if _is_exempt_terminal_lock(payload):
        return {
            "success": True,
            "is_locked": False,
            "status": "ACTIVE",
            "mpin_locked": False,
            "reason": None
        }

    user_sub = str(payload.get("sub") or "").strip()
    retailer_claim = str(payload.get("retailer_id") or payload.get("retailer_code") or "").strip()
    tenant_sub = payload.get("tenant_id")
    try:
        tenant_id = uuid.UUID(str(tenant_sub)) if tenant_sub else DEFAULT_TENANT_ID
    except Exception:
        tenant_id = DEFAULT_TENANT_ID

    uid = None
    if user_sub and user_sub != "default":
        try:
            uid = uuid.UUID(user_sub)
        except Exception:
            uid = None

    now_utc = datetime.now(timezone.utc)
    target_retailer = None

    # Resolve target retailer
    query_parts = []
    if uid:
        query_parts.append(RetailerModel.public_id == uid)
    if user_sub:
        query_parts.append(RetailerModel.retailer_code == user_sub)
    if retailer_claim:
        query_parts.append(RetailerModel.retailer_code == retailer_claim)
        try:
            query_parts.append(RetailerModel.public_id == uuid.UUID(retailer_claim))
        except Exception:
            pass

    if query_parts:
        stmt = select(RetailerModel).where(or_(*query_parts), RetailerModel.is_deleted == False)
        target_retailer = (await db.execute(stmt)).scalars().first()

    # Keep transaction mpin_locked separate; workstation lock is managed via UserSecuritySettingsModel.locked_until.
    # Update or Create UserSecuritySettings
    effective_uid = uid or (target_retailer.public_id if target_retailer else uuid.UUID("1072b5d2-0fd1-4323-a02a-03809d58b005"))
    sec = await get_or_create_user_security_settings(
        db,
        user_id=effective_uid,
        tenant_id=tenant_id,
        company_id=getattr(target_retailer, "company_id", None),
        portal="RETAILER"
    )
    sec.locked_until = now_utc + timedelta(days=365)
    sec.updated_date = now_utc

    # Create Session Audit Log
    safe_fields = _safe_audit_fields(req)
    audit = SessionAuditLogModel(
        public_id=uuid.uuid4(),
        retailer_id=effective_uid,
        tenant_id=tenant_id,
        event_type="SESSION_LOCKED",
        device_info=safe_fields["device_info"],
        browser=safe_fields["browser"],
        os_name=safe_fields["os_name"],
        ip_address=safe_fields["ip_address"],
        details=req.details if req else {"reason": (req.reason if req else "Manual terminal lock")}
    )
    db.add(audit)
    await db.commit()

    pin_length = await _resolve_retailer_mpin_length(
        db,
        target_retailer,
        effective_uid,
        user_sub,
    )

    return {
        "success": True,
        "status": "LOCKED",
        "is_locked": True,
        "mpin_length": pin_length,
        "message": "Terminal locked successfully.",
        "locked_at": now_utc.isoformat()
    }


async def _resolve_retailer_mpin_length(
    db: AsyncSession,
    target_retailer: Optional[RetailerModel],
    effective_uid: Optional[uuid.UUID],
    user_sub: str,
) -> int:
    """Resolve configured MPIN length (4 or 6 digits) without changing existing defaults."""
    candidate_ids = []
    if target_retailer and getattr(target_retailer, "public_id", None):
        candidate_ids.append(target_retailer.public_id)
    if effective_uid and effective_uid not in candidate_ids:
        candidate_ids.append(effective_uid)

    if candidate_ids:
        try:
            from app.infrastructure.db.payout_workflow_models import CustomerPinModel

            cp = (
                await db.execute(
                    select(CustomerPinModel).where(
                        CustomerPinModel.customer_id.in_(candidate_ids),
                        CustomerPinModel.is_deleted == False,
                    )
                )
            ).scalars().first()
            pin_len = getattr(cp, "pin_length", None)
            if isinstance(pin_len, int) and pin_len in (4, 6):
                return pin_len
        except Exception:
            pass

    return 4


@router.get("/session/status", summary="Check Active Terminal Lock Status")
@router.get("/auth/security/status", summary="Check Active Terminal Lock Status (Alias)")
async def get_session_lock_status(
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    """
    Returns authoritative backend lock state. Prevents lock bypass on browser refresh.
    """
    if _is_exempt_terminal_lock(payload):
        return {
            "success": True,
            "is_locked": False,
            "status": "ACTIVE",
            "mpin_locked": False,
            "reason": None
        }

    user_sub = str(payload.get("sub") or "").strip()
    retailer_claim = str(payload.get("retailer_id") or payload.get("retailer_code") or "").strip()

    uid = None
    if user_sub and user_sub != "default":
        try:
            uid = uuid.UUID(user_sub)
        except Exception:
            uid = None

    query_parts = []
    if uid:
        query_parts.append(RetailerModel.public_id == uid)
    if user_sub:
        query_parts.append(RetailerModel.retailer_code == user_sub)
    if retailer_claim:
        query_parts.append(RetailerModel.retailer_code == retailer_claim)
        try:
            query_parts.append(RetailerModel.public_id == uuid.UUID(retailer_claim))
        except Exception:
            pass

    target_retailer = None
    if query_parts:
        stmt = select(RetailerModel).where(or_(*query_parts), RetailerModel.is_deleted == False)
        target_retailer = (await db.execute(stmt)).scalars().first()

    now_utc = datetime.now(timezone.utc)
    is_locked = False
    lock_reason = None

    if target_retailer:
        if str(target_retailer.status or "").upper() == "LOCKED":
            is_locked = True
            lock_reason = "Retailer terminal is marked as LOCKED."

    if not is_locked and uid:
        stmt_sec = select(UserSecuritySettingsModel).where(UserSecuritySettingsModel.user_id == uid)
        sec = (await db.execute(stmt_sec)).scalars().first()
        if sec and sec.locked_until and sec.locked_until > now_utc:
            is_locked = True
            lock_reason = "User security lock active."

    pin_length = await _resolve_retailer_mpin_length(
        db,
        target_retailer,
        getattr(target_retailer, "public_id", None) or uid,
        user_sub,
    )

    return {
        "success": True,
        "is_locked": is_locked,
        "status": "LOCKED" if is_locked else (target_retailer.status if target_retailer else "ACTIVE"),
        "mpin_locked": is_locked,
        "mpin_length": pin_length,
        "reason": lock_reason
    }


# ------------------------------------------------------------------------------
# UNLOCK API ENDPOINTS (Database-Backed Hash Verification)
# ------------------------------------------------------------------------------

@router.post("/auth/security/unlock", summary="Authenticate Security PIN to Unlock Screen")
@router.post("/session/unlock", summary="Re-authenticate Security PIN (Alias)")
@router.post("/auth/verify-pin", summary="Verify Security PIN (Alias)")
@router.post("/auth/pin/verify", summary="Verify Security PIN (Alias)")
@router.post("/verify-pin", summary="Verify Security PIN (Alias)")
async def unlock_screen_session(
    req: UnlockPinRequest,
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    clean_pin = (req.mpin or req.pin or "").strip()
    if not clean_pin or not clean_pin.isdigit() or len(clean_pin) not in (4, 6):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Security PIN must be exactly 4 numeric digits."
        )

    if _is_exempt_terminal_lock(payload):
        return {
            "success": True,
            "is_locked": False,
            "status": "ACTIVE",
            "mpin_locked": False,
            "reason": None
        }

    user_sub = str(payload.get("sub") or "").strip()
    user_role = (payload.get("role") or "RETAILER").upper()
    mobile = payload.get("mobile_number") or payload.get("mobile") or payload.get("phone")
    clean_mobile = "".join(filter(str.isdigit, str(mobile)))[-10:] if mobile else ""
    retailer_id_claim = str(payload.get("retailer_id") or payload.get("retailer_code") or "").strip()
    company_ref_claim = payload.get("company_ref_id")
    company_id_claim = payload.get("company_id")

    tenant_sub = payload.get("tenant_id")
    try:
        tenant_id = uuid.UUID(str(tenant_sub)) if tenant_sub else DEFAULT_TENANT_ID
    except Exception:
        tenant_id = DEFAULT_TENANT_ID

    uid: Optional[uuid.UUID] = None
    if user_sub and user_sub != "default":
        try:
            uid = uuid.UUID(user_sub)
        except Exception:
            uid = None

    try:
        # 2. Resolve target RetailerModel using pure SQLAlchemy ORM
        target_retailer = None
        ret_conditions = []
        if uid:
            ret_conditions.append(RetailerModel.public_id == uid)
        if user_sub:
            ret_conditions.append(RetailerModel.retailer_code == user_sub)
        if retailer_id_claim:
            try:
                ret_conditions.append(RetailerModel.public_id == uuid.UUID(retailer_id_claim))
            except Exception:
                ret_conditions.append(RetailerModel.retailer_code == retailer_id_claim)

        if ret_conditions:
            stmt = select(RetailerModel).where(or_(*ret_conditions), RetailerModel.is_deleted == False)
            target_retailer = (await db.execute(stmt)).scalars().first()

        # If not matched by ID/code, fallback to RetailerContactModel by mobile scoped to company when available
        if not target_retailer and clean_mobile:
            c_stmt = select(RetailerContactModel.retailer_id).where(
                RetailerContactModel.mobile.in_([clean_mobile, f"+91{clean_mobile}", f"91{clean_mobile}"])
            )
            matched_ret_ids = (await db.execute(c_stmt)).scalars().all()
            if matched_ret_ids:
                scoped_q = select(RetailerModel).where(
                    RetailerModel.public_id.in_(matched_ret_ids),
                    RetailerModel.is_deleted == False,
                )
                if company_ref_claim is not None:
                    try:
                        scoped_q = scoped_q.where(RetailerModel.company_ref_id == int(company_ref_claim))
                    except Exception:
                        pass
                elif company_id_claim:
                    try:
                        scoped_q = scoped_q.where(RetailerModel.company_id == uuid.UUID(str(company_id_claim)))
                    except Exception:
                        pass
                target_retailer = (await db.execute(scoped_q)).scalars().first()

        effective_uid = (target_retailer.public_id if target_retailer else None) or uid
        expected_pin_length = await _resolve_retailer_mpin_length(
            db, target_retailer, effective_uid, user_sub
        )
        if len(clean_pin) != expected_pin_length:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Security PIN must be exactly {expected_pin_length} numeric digits."
            )

        # 3. Resolve PIN Hashes across Retailer, UserSecuritySettings, and Customer/CustomerPin
        sec_obj = None
        sec_candidates = [c for c in (effective_uid, uid) if c]
        if sec_candidates:
            sec_stmt = (
                select(UserSecuritySettingsModel)
                .where(UserSecuritySettingsModel.user_id.in_(sec_candidates))
                .order_by(desc(UserSecuritySettingsModel.updated_date))
            )
            sec_rows = (await db.execute(sec_stmt)).scalars().all()
            sec_obj = next((s for s in sec_rows if str(s.portal or "").upper() == user_role), None) or (
                sec_rows[0] if sec_rows else None
            )

        cust_obj = None
        if clean_mobile:
            cust_stmt = select(CustomerModel).where(
                CustomerModel.mobile_number.in_([clean_mobile, f"+91{clean_mobile}", f"91{clean_mobile}"]),
                CustomerModel.is_deleted == False
            )
            cust_obj = (await db.execute(cust_stmt)).scalars().first()

        cust_pin_hash = None
        if effective_uid:
            try:
                from app.infrastructure.db.payout_workflow_models import CustomerPinModel

                cp_stmt = select(CustomerPinModel).where(
                    CustomerPinModel.customer_id == effective_uid,
                    CustomerPinModel.is_deleted == False,
                )
                cp_obj = (await db.execute(cp_stmt)).scalars().first()
                cust_pin_hash = getattr(cp_obj, "hashed_pin", None)
            except Exception:
                cust_pin_hash = None

        ret_mpin_hash = getattr(target_retailer, "mpin_hash", None)
        sec_pin_hash = getattr(sec_obj, "security_pin_hash", None)
        cust_mpin_hash = getattr(cust_obj, "mpin_hash", None)
        has_any_configured_hash = bool(ret_mpin_hash or sec_pin_hash or cust_pin_hash or cust_mpin_hash)

        def _matches_hash(candidate_hash: Optional[str]) -> bool:
            if not candidate_hash:
                return False
            if verify_password(clean_pin, candidate_hash):
                return True
            if effective_uid and _hash_mpin(clean_pin, str(effective_uid)) == candidate_hash:
                return True
            if cust_obj and _hash_mpin(clean_pin, str(cust_obj.public_id)) == candidate_hash:
                return True
            if clean_pin == str(candidate_hash).strip():
                return True
            return False

        # 5. Verify PIN (check authoritative retailer / security hashes first, then customer PIN fallback)
        is_pin_valid = False
        if has_any_configured_hash:
            is_pin_valid = (
                _matches_hash(ret_mpin_hash)
                or _matches_hash(sec_pin_hash)
                or _matches_hash(cust_pin_hash)
                or (not ret_mpin_hash and not sec_pin_hash and _matches_hash(cust_mpin_hash))
            )
        elif target_retailer or effective_uid:
            # If account has no PIN set yet, register this PIN for future unlocks
            new_hash = hash_password(clean_pin)
            if target_retailer and hasattr(target_retailer, "mpin_hash"):
                target_retailer.mpin_hash = new_hash
            if not sec_obj and effective_uid:
                try:
                    sec_obj = await get_or_create_user_security_settings(
                        db, user_id=effective_uid, tenant_id=tenant_id, portal=user_role
                    )
                except Exception:
                    sec_obj = None
            if sec_obj and hasattr(sec_obj, "security_pin_hash"):
                sec_obj.security_pin_hash = new_hash
                sec_obj.pin_enabled = True
            is_pin_valid = True

        now_utc = datetime.now(timezone.utc)

        # 6. Success Branch: unlock terminal & reset counters
        if is_pin_valid:
            if target_retailer and hasattr(target_retailer, "status"):
                if target_retailer.status == "LOCKED":
                    target_retailer.status = "ACTIVE"
                target_retailer.mpin_locked = False
                target_retailer.mpin_failed_attempts = 0
                target_retailer.mpin_locked_at = None
                target_retailer.mpin_unlocked_at = now_utc
                target_retailer.mpin_unlocked_by = str(user_sub)
                target_retailer.updated_date = now_utc

            if sec_obj and hasattr(sec_obj, "locked_until"):
                sec_obj.locked_until = None
                sec_obj.failed_attempt_count = 0
                sec_obj.last_pin_verified_at = now_utc
                sec_obj.updated_date = now_utc

            # Session Audit Log
            safe_fields = _safe_audit_fields(req)
            audit = SessionAuditLogModel(
                public_id=uuid.uuid4(),
                retailer_id=effective_uid or DEFAULT_TENANT_ID,
                tenant_id=tenant_id,
                event_type="UNLOCK_SUCCESS",
                device_info=safe_fields["device_info"],
                browser=safe_fields["browser"],
                os_name=safe_fields["os_name"],
                ip_address=safe_fields["ip_address"],
                details={"method": "PIN"}
            )
            db.add(audit)
            await db.commit()

            return {
                "status": "UNLOCKED",
                "success": True,
                "unlocked": True,
                "message": "Session unlocked successfully.",
                "verified_at": now_utc.isoformat()
            }

        # 7. Failed PIN Attempt Branch
        else:
            if sec_obj and hasattr(sec_obj, "failed_attempt_count"):
                sec_obj.failed_attempt_count = (sec_obj.failed_attempt_count or 0) + 1
                sec_obj.updated_date = now_utc

            safe_fields = _safe_audit_fields(req)
            audit = SessionAuditLogModel(
                public_id=uuid.uuid4(),
                retailer_id=effective_uid or DEFAULT_TENANT_ID,
                tenant_id=tenant_id,
                event_type="UNLOCK_FAILED",
                device_info=safe_fields["device_info"],
                browser=safe_fields["browser"],
                os_name=safe_fields["os_name"],
                ip_address=safe_fields["ip_address"],
                details={"reason": "Incorrect PIN"}
            )
            db.add(audit)
            await db.commit()

            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Incorrect Security PIN. Please enter your valid {expected_pin_length}-digit PIN."
            )
    except HTTPException:
        raise
    except Exception as err:
        await db.rollback()
        logger.error("Error in unlock_screen_session: %s", err, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Security verification error: {str(err)}"
        )


# ------------------------------------------------------------------------------
# PIN SETUP & SECURITY MANAGEMENT ENDPOINTS
# ------------------------------------------------------------------------------

@router.post("/auth/security/pin/setup", summary="Setup or Update Security PIN")
@router.post("/auth/security/pin", summary="Setup or Update Security PIN Alias")
async def setup_security_pin(
    req: PinSetupRequest,
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    from app.application.mpin_service import _hash_mpin

    clean_pin = req.pin.strip()
    clean_confirm = (req.confirm_pin or req.pin).strip()
    if not clean_pin.isdigit() or len(clean_pin) != 4:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="PIN must be exactly 4 numeric digits.")
    if clean_pin != clean_confirm:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="PIN and Confirm PIN do not match.")

    user_sub = payload.get("sub")
    if not user_sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user authentication session.")
    try:
        user_id = uuid.UUID(str(user_sub))
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user identifier.")

    tenant_sub = payload.get("tenant_id")
    try:
        tenant_id = uuid.UUID(str(tenant_sub)) if tenant_sub else uuid.UUID("00000000-0000-0000-0000-000000000001")
    except Exception:
        tenant_id = uuid.UUID("00000000-0000-0000-0000-000000000001")

    sec = await get_or_create_user_security_settings(db, user_id, tenant_id)
    ret_stmt = select(RetailerModel).where(
        or_(
            RetailerModel.public_id == user_id,
            RetailerModel.retailer_code == str(user_sub)
        ),
        RetailerModel.is_deleted == False
    )
    retailer = (await db.execute(ret_stmt)).scalars().first()

    # Prevent silent overwrite of an already-configured PIN without current_pin verification
    existing_hashes = [h for h in (getattr(sec, "security_pin_hash", None), getattr(retailer, "mpin_hash", None)) if h]
    if existing_hashes:
        curr_pin = (req.current_pin or "").strip()
        if not curr_pin:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current security PIN is required to update an existing PIN."
            )
        curr_ok = any(
            verify_password(curr_pin, h)
            or _hash_mpin(curr_pin, str(user_id)) == h
            or (retailer and _hash_mpin(curr_pin, str(retailer.public_id)) == h)
            for h in existing_hashes
        )
        if not curr_ok:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current security PIN is incorrect."
            )

    argon_hash = hash_password(clean_pin)
    sec.security_pin_hash = argon_hash
    sec.pin_enabled = True
    sec.failed_attempt_count = 0
    sec.locked_until = None
    sec.last_pin_verified_at = datetime.now(timezone.utc)

    # Sync RetailerModel
    if retailer:
        retailer.mpin_hash = argon_hash
        retailer.mpin_failed_attempts = 0
        retailer.mpin_locked = False
        retailer.updated_date = datetime.now(timezone.utc)

    # Also sync customer record if mobile exists
    mobile = payload.get("mobile_number") or payload.get("mobile") or payload.get("phone")
    if mobile:
        clean_mobile = "".join(filter(str.isdigit, str(mobile)))[-10:]
        mobile_variants = [clean_mobile, f"91{clean_mobile}", f"+91{clean_mobile}"]
        c_stmt = select(CustomerModel).where(CustomerModel.mobile_number.in_(mobile_variants))
        cust = (await db.execute(c_stmt)).scalars().first()
        if cust:
            cust.mpin_hash = _hash_mpin(clean_pin, str(cust.public_id))
            cust.mpin_enabled = True
            cust.failed_attempts = 0
            cust.is_locked = False
            cust.mpin_last_changed_at = datetime.now(timezone.utc)

    await db.commit()

    try:
        from app.application.notification_event_service import (
            notification_event_service,
            security_notification_event,
        )

        ev = security_notification_event(
            user_id=user_id,
            tenant_id=tenant_id,
            company_id=getattr(retailer, "company_id", None) if retailer else None,
            event_ref=f"MPIN-{uuid.uuid4().hex[:10].upper()}",
            title="Security PIN / MPIN Updated",
            message="Your 4-digit security PIN / MPIN was successfully updated.",
            security_action="MPIN_UPDATED",
            usertype_ref_id=int(payload.get("user_type_ref_id") or 2),
            user_ref_id=str(payload.get("user_ref_id") or "") or None,
            company_ref_id=getattr(retailer, "company_ref_id", None) if retailer else None,
        )
        await notification_event_service.emit_safe(db, ev)
    except Exception:
        pass

    return {"success": True, "message": "Security PIN configured successfully."}


@router.post("/session/audit", summary="Log Session Audit Event")
async def log_session_audit(
    req: SessionAuditRequest,
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    user_sub = payload.get("sub", "00000000-0000-0000-0000-000000000000")
    try:
        user_id = uuid.UUID(str(user_sub))
    except Exception:
        user_id = uuid.UUID("1072b5d2-0fd1-4323-a02a-03809d58b005")

    tenant_id = uuid.UUID(payload.get("tenant_id", "00000000-0000-0000-0000-000000000001"))

    safe_fields = _safe_audit_fields(req)
    audit = SessionAuditLogModel(
        public_id=uuid.uuid4(),
        retailer_id=user_id,
        tenant_id=tenant_id,
        event_type=req.event_type,
        device_info=safe_fields["device_info"],
        browser=safe_fields["browser"],
        os_name=safe_fields["os_name"],
        ip_address=safe_fields["ip_address"],
        details=req.details
    )
    db.add(audit)
    await db.commit()
    return {"success": True}


@router.get("/auth/security/settings", summary="Get User Security Settings")
async def get_user_security_settings(
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    user_sub = payload.get("sub", "00000000-0000-0000-0000-000000000000")
    try:
        user_id = uuid.UUID(str(user_sub))
    except Exception:
        user_id = uuid.UUID("1072b5d2-0fd1-4323-a02a-03809d58b005")

    tenant_id = uuid.UUID(payload.get("tenant_id", "00000000-0000-0000-0000-000000000001"))

    sec = await get_or_create_user_security_settings(db, user_id, tenant_id)
    return {
        "pin_enabled": bool(sec.pin_enabled and sec.security_pin_hash),
        "last_pin_verified_at": sec.last_pin_verified_at.isoformat() if sec.last_pin_verified_at else None,
        "failed_attempt_count": sec.failed_attempt_count or 0,
        "locked_until": sec.locked_until.isoformat() if sec.locked_until else None,
        "portal": sec.portal
    }


# ------------------------------------------------------------------------------
# SINGLE ACTIVE BROWSER TAB OWNERSHIP & HEARTBEAT ENFORCEMENT
# ------------------------------------------------------------------------------

class TabLeaseRequest(BaseModel):
    tab_id: str = Field(..., min_length=8, max_length=128)
    portal: Optional[str] = Field(None, max_length=32)


@router.post("/session/tab/claim", summary="Claim or Re-Verify Single Active Browser Tab Ownership")
async def claim_single_tab_ownership(
    req: TabLeaseRequest,
    request: Request,
    payload: dict = Depends(get_current_token_payload),
):
    """
    Atomically claims the active-tab lease for the authenticated (company, user_type,
    user_ref_id, user_id, portal, session_id). Never terminates an already-active tab.
    """
    clean_tab = (req.tab_id or "").strip()
    if not is_valid_tab_id(clean_tab):
        raise HTTPException(status_code=400, detail="Invalid tab identifier.")

    portal_hint = req.portal or request.headers.get("x-portal-context")
    scope = resolve_tab_scope(payload, portal_hint=portal_hint)
    allowed, owner_tab_id = await SingleTabLeaseManager.claim(
        scope, clean_tab, ttl_sec=DEFAULT_TAB_LEASE_TTL_SECONDS
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "DUPLICATE_TAB_BLOCKED",
                "title": "Your account is already open in another browser tab.",
                "message": "Please continue working in your existing tab. Close the other tab before opening a new session.",
                "portal": scope.portal,
                "active": True,
            },
        )
    return {
        "success": True,
        "status": "ACTIVE",
        "tab_id": owner_tab_id,
        "portal": scope.portal,
        "lease_ttl_seconds": DEFAULT_TAB_LEASE_TTL_SECONDS,
    }


@router.post("/session/tab/heartbeat", summary="Renew Active Browser Tab Lease Heartbeat")
async def heartbeat_single_tab_ownership(
    req: TabLeaseRequest,
    request: Request,
    payload: dict = Depends(get_current_token_payload),
):
    clean_tab = (req.tab_id or "").strip()
    if not is_valid_tab_id(clean_tab):
        raise HTTPException(status_code=400, detail="Invalid tab identifier.")

    portal_hint = req.portal or request.headers.get("x-portal-context")
    scope = resolve_tab_scope(payload, portal_hint=portal_hint)
    allowed, owner_tab_id = await SingleTabLeaseManager.heartbeat(
        scope, clean_tab, ttl_sec=DEFAULT_TAB_LEASE_TTL_SECONDS
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "DUPLICATE_TAB_BLOCKED",
                "title": "Your account is already open in another browser tab.",
                "message": "Please continue working in your existing tab. Close the other tab before opening a new session.",
                "portal": scope.portal,
            },
        )
    return {
        "success": True,
        "status": "ACTIVE",
        "tab_id": owner_tab_id,
        "portal": scope.portal,
        "lease_ttl_seconds": DEFAULT_TAB_LEASE_TTL_SECONDS,
    }


@router.post("/session/tab/release", summary="Release Active Browser Tab Ownership on Tab Close")
async def release_single_tab_ownership(
    request: Request,
    req: Optional[TabLeaseRequest] = None,
    payload: dict = Depends(get_current_token_payload),
):
    """
    Releases ownership ONLY when the caller matches the current active tab_id.
    Supports both JSON body and navigator.sendBeacon text/plain JSON payloads cleanly.
    """
    tab_id = req.tab_id if req else ""
    portal_hint = (req.portal if req else None) or request.headers.get("x-portal-context")
    if not tab_id:
        try:
            raw_body = await request.body()
            if raw_body:
                import json as _json
                parsed = _json.loads(raw_body.decode("utf-8"))
                tab_id = str(parsed.get("tab_id") or "")
                portal_hint = portal_hint or parsed.get("portal")
        except Exception:
            pass

    clean_tab = (tab_id or "").strip()
    if not is_valid_tab_id(clean_tab):
        return {"success": False, "released": False}

    scope = resolve_tab_scope(payload, portal_hint=portal_hint)
    released, _ = await SingleTabLeaseManager.release(scope, clean_tab)
    return {"success": True, "released": released, "portal": scope.portal}


@router.get("/session/tab/status", summary="Inspect Single Tab Ownership Status")
async def get_single_tab_status(
    request: Request,
    tab_id: Optional[str] = Query(None),
    portal: Optional[str] = Query(None),
    payload: dict = Depends(get_current_token_payload),
):
    portal_hint = portal or request.headers.get("x-portal-context")
    scope = resolve_tab_scope(payload, portal_hint=portal_hint)
    owner = await SingleTabLeaseManager.get_owner(scope)
    req_tab = (tab_id or request.headers.get("x-tab-id") or "").strip()
    return {
        "has_active_owner": bool(owner),
        "is_owner": bool(owner and req_tab and owner == req_tab),
        "portal": scope.portal,
        "lease_ttl_seconds": DEFAULT_TAB_LEASE_TTL_SECONDS,
    }
