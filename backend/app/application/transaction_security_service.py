"""
Centralized Enterprise Transaction Authorization Gateway, Real-Time Fraud Engine,
Maker-Checker Dual Control, Emergency Company Freeze, and Tamper-Evident Audit Service.

Critical security invariant:
- Successful user authentication (JWT) alone NEVER authorizes a financial transfer.
- Every transfer must pass freeze checks, session/entity checks, risk scoring,
  exact-payload hash binding, idempotency checks, fresh TX PIN/MFA verification,
  and maker-checker dual authorization where applicable.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import verify_password
from app.infrastructure.db.models import (
    AdminUserModel,
    RetailerModel,
    UserSessionModel,
)
from app.infrastructure.db.transaction_security_models import (
    CompanySecurityPolicyModel,
    SecurityAuditEventModel,
    SecurityEntityControlModel,
    SecurityIncidentAlertModel,
    TransactionAuthorizationModel,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TransactionSecurityException(Exception):
    def __init__(self, message: str, status_code: int = 403, code: str = "TX_SECURITY_BLOCKED", details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details or {}


class TransactionSecurityService:
    _tables_ready: bool = False

    @classmethod
    async def ensure_tables(cls, db: AsyncSession) -> None:
        if cls._tables_ready:
            return
        try:
            conn = await db.connection()
            tables = [
                CompanySecurityPolicyModel.__table__,
                TransactionAuthorizationModel.__table__,
                SecurityEntityControlModel.__table__,
                SecurityIncidentAlertModel.__table__,
                SecurityAuditEventModel.__table__,
            ]
            await conn.run_sync(lambda sc: [t.create(sc, checkfirst=True) for t in tables])
            await db.commit()
            cls._tables_ready = True
        except Exception:
            await db.rollback()
            cls._tables_ready = True

    @staticmethod
    def compute_payload_hash(
        *,
        cmp_ref_id: int,
        user_ref_id: int,
        channel: str,
        amount: float,
        currency: str = "INR",
        beneficiary_ref: Optional[str] = None,
        destination_account: Optional[str] = None,
    ) -> str:
        canonical = "|".join([
            str(int(cmp_ref_id)),
            str(int(user_ref_id)),
            str(channel or "").strip().upper(),
            f"{float(amount):.2f}",
            str(currency or "INR").strip().upper(),
            str(beneficiary_ref or "").strip(),
            str(destination_account or "").strip(),
        ])
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @classmethod
    async def log_audit_event(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_ref_id: Optional[int],
        actor_email: str,
        actor_role: str,
        action: str,
        resource_type: Optional[str] = None,
        resource_ref: Optional[str] = None,
        ip_address: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> SecurityAuditEventModel:
        await cls.ensure_tables(db)
        prev_row = (
            await db.execute(
                select(SecurityAuditEventModel.event_hash)
                .where(SecurityAuditEventModel.cmp_ref_id == int(cmp_ref_id))
                .order_by(desc(SecurityAuditEventModel.security_audit_events_ref_id))
                .limit(1)
            )
        ).scalars().first()
        prev_hash = prev_row or ("0" * 64)

        # Sanitize details so secrets/tokens/OTPs/full PAN are never logged
        safe_details = {}
        forbidden_keys = {"password", "token", "secret", "mpin", "pin", "tx_pin", "otp", "cvv", "pan_number", "pan"}
        for k, v in (details or {}).items():
            if str(k).lower() in forbidden_keys:
                safe_details[k] = "[REDACTED]"
            else:
                safe_details[k] = v

        now_utc = _utcnow()
        payload_str = json.dumps(
            {
                "prev_hash": prev_hash,
                "cmp_ref_id": int(cmp_ref_id),
                "actor": actor_email,
                "action": action,
                "resource": f"{resource_type}:{resource_ref}",
                "details": safe_details,
                "ts": now_utc.isoformat(),
            },
            sort_keys=True,
            default=str,
        )
        ev_hash = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()
        row = SecurityAuditEventModel(
            cmp_ref_id=int(cmp_ref_id),
            user_ref_id=int(user_ref_id) if user_ref_id is not None else None,
            actor_email=actor_email,
            actor_role=actor_role,
            action=action,
            resource_type=resource_type,
            resource_ref=resource_ref,
            ip_address=ip_address,
            details=safe_details,
            prev_hash=prev_hash,
            event_hash=ev_hash,
            created_at=now_utc,
        )
        db.add(row)
        return row

    @classmethod
    async def create_incident_alert(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_ref_id: Optional[int],
        severity: str,
        category: str,
        title: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> SecurityIncidentAlertModel:
        await cls.ensure_tables(db)
        alert = SecurityIncidentAlertModel(
            cmp_ref_id=int(cmp_ref_id),
            user_ref_id=int(user_ref_id) if user_ref_id is not None else None,
            severity=severity.upper(),
            category=category.upper(),
            title=title[:250],
            details=details or {},
            status="OPEN",
            created_at=_utcnow(),
        )
        db.add(alert)
        return alert

    @classmethod
    async def get_or_create_policy(cls, db: AsyncSession, cmp_ref_id: int) -> CompanySecurityPolicyModel:
        await cls.ensure_tables(db)
        pol = (
            await db.execute(
                select(CompanySecurityPolicyModel).where(
                    CompanySecurityPolicyModel.cmp_ref_id == int(cmp_ref_id)
                )
            )
        ).scalars().first()
        if not pol:
            pol = CompanySecurityPolicyModel(
                cmp_ref_id=int(cmp_ref_id),
                freeze_all_transfers=False,
                frozen_channels=[],
                enhanced_verification_enabled=False,
                require_tx_pin_for_transfers=True,
                maker_checker_threshold=25000.0,
                required_approvals=1,
                per_tx_limit=200000.0,
                daily_limit=1000000.0,
                new_beneficiary_cooling_mins=30,
                new_beneficiary_limit=10000.0,
                block_new_beneficiaries=False,
            )
            db.add(pol)
            await db.flush()
        return pol

    @classmethod
    async def verify_fresh_tx_credential(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_ref_id: int,
        is_admin: bool,
        tx_pin: Optional[str],
        actor_sub: Optional[str] = None,
    ) -> bool:
        """
        Verifies a fresh transaction credential (Retailer MPIN or Admin password/PIN).
        Never accepts login-only JWT without fresh secret verification.
        """
        if not tx_pin or not str(tx_pin).strip():
            return False
        secret_val = str(tx_pin).strip()

        if is_admin:
            adm = (
                await db.execute(
                    select(AdminUserModel).where(
                        AdminUserModel.admin_user_ref_id == int(user_ref_id),
                        AdminUserModel.company_ref_id == int(cmp_ref_id),
                    )
                )
            ).scalars().first()
            if not adm and actor_sub:
                try:
                    adm = (
                        await db.execute(
                            select(AdminUserModel).where(
                                AdminUserModel.public_id == uuid.UUID(str(actor_sub)),
                                AdminUserModel.company_ref_id == int(cmp_ref_id),
                            )
                        )
                    ).scalars().first()
                except Exception:
                    adm = None
            if not adm or not adm.hashed_password:
                return False
            return verify_password(secret_val, adm.hashed_password)

        ret = (
            await db.execute(
                select(RetailerModel).where(
                    RetailerModel.retailer_ref_id == int(user_ref_id),
                    RetailerModel.company_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not ret and actor_sub:
            try:
                ret = (
                    await db.execute(
                        select(RetailerModel).where(
                            RetailerModel.public_id == uuid.UUID(str(actor_sub)),
                            RetailerModel.company_ref_id == int(cmp_ref_id),
                        )
                    )
                ).scalars().first()
            except Exception:
                ret = None
        if not ret:
            return False
        if ret.mpin_locked:
            raise TransactionSecurityException(
                "Retailer MPIN is locked due to repeated failed attempts.",
                status_code=423,
                code="MPIN_LOCKED",
            )
        if not ret.mpin_hash:
            return False
        ok = verify_password(secret_val, ret.mpin_hash)
        if not ok:
            ret.mpin_failed_attempts = int(ret.mpin_failed_attempts or 0) + 1
            if ret.mpin_failed_attempts >= int(ret.mpin_max_attempts or 5):
                ret.mpin_locked = True
                ret.mpin_locked_at = _utcnow()
            await db.flush()
        elif int(ret.mpin_failed_attempts or 0) > 0:
            ret.mpin_failed_attempts = 0
            await db.flush()
        return ok

    @classmethod
    async def evaluate_transaction_risk(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_ref_id: int,
        channel: str,
        amount: float,
        beneficiary_ref: Optional[str] = None,
        destination_account: Optional[str] = None,
        device_id: Optional[str] = None,
        session_id: Optional[str] = None,
        is_new_beneficiary: bool = False,
        beneficiary_created_at: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        pol = await cls.get_or_create_policy(db, cmp_ref_id)
        score = 0
        factors: List[str] = []
        ch_upper = str(channel or "PAYOUT").upper()

        # 1. Company Emergency Freeze
        if pol.freeze_all_transfers:
            return {
                "risk_score": 100,
                "risk_level": "CRITICAL",
                "risk_factors": ["COMPANY_EMERGENCY_FREEZE_ACTIVE"],
                "blocked_reason": pol.freeze_reason or "All financial transfers are currently frozen for this company.",
            }
        frozen = [str(c).upper() for c in (pol.frozen_channels or [])]
        if ch_upper in frozen:
            return {
                "risk_score": 100,
                "risk_level": "CRITICAL",
                "risk_factors": [f"CHANNEL_FROZEN:{ch_upper}"],
                "blocked_reason": f"Channel {ch_upper} is frozen by company security policy.",
            }

        # 2. Entity Controls (Suspended User / Blocked Beneficiary)
        ctrl_rows = (
            await db.execute(
                select(SecurityEntityControlModel).where(
                    SecurityEntityControlModel.cmp_ref_id == int(cmp_ref_id),
                    SecurityEntityControlModel.is_blocked == True,
                )
            )
        ).scalars().all()
        for c in ctrl_rows:
            if c.entity_type == "USER" and c.entity_ref == str(user_ref_id):
                return {
                    "risk_score": 100,
                    "risk_level": "CRITICAL",
                    "risk_factors": ["USER_SECURITY_SUSPENDED"],
                    "blocked_reason": c.reason or "User account is suspended by security controls.",
                }
            if c.entity_type == "BENEFICIARY" and beneficiary_ref and c.entity_ref == str(beneficiary_ref):
                return {
                    "risk_score": 100,
                    "risk_level": "CRITICAL",
                    "risk_factors": ["BENEFICIARY_BLOCKED"],
                    "blocked_reason": c.reason or "Beneficiary is blocked by security controls.",
                }

        # 3. Session Revocation Check
        if session_id:
            sess = (
                await db.execute(
                    select(UserSessionModel).where(
                        UserSessionModel.token_jti == str(session_id)
                    )
                )
            ).scalars().first()
            if sess and sess.is_revoked:
                return {
                    "risk_score": 100,
                    "risk_level": "CRITICAL",
                    "risk_factors": ["SESSION_REVOKED"],
                    "blocked_reason": "Active session has been revoked.",
                }

        # 4. Per-Transaction & Daily Limits
        if float(amount) > float(pol.per_tx_limit):
            score += 85
            factors.append(f"EXCEEDS_PER_TX_LIMIT:{pol.per_tx_limit}")

        day_ago = _utcnow() - timedelta(hours=24)
        daily_sum = (
            await db.execute(
                select(func.coalesce(func.sum(TransactionAuthorizationModel.tx_amount), 0.0)).where(
                    TransactionAuthorizationModel.cmp_ref_id == int(cmp_ref_id),
                    TransactionAuthorizationModel.user_ref_id == int(user_ref_id),
                    TransactionAuthorizationModel.status.in_(["AUTHORIZED", "EXECUTED"]),
                    TransactionAuthorizationModel.created_at >= day_ago,
                )
            )
        ).scalar() or 0.0
        if float(daily_sum) + float(amount) > float(pol.daily_limit):
            score += 65
            factors.append(f"EXCEEDS_DAILY_LIMIT:{pol.daily_limit}")

        # 5. Rapid Transfer Velocity & Duplicate Detection (5 minutes)
        five_mins_ago = _utcnow() - timedelta(minutes=5)
        recent_count = (
            await db.execute(
                select(func.count(TransactionAuthorizationModel.transaction_authorizations_ref_id)).where(
                    TransactionAuthorizationModel.cmp_ref_id == int(cmp_ref_id),
                    TransactionAuthorizationModel.user_ref_id == int(user_ref_id),
                    TransactionAuthorizationModel.created_at >= five_mins_ago,
                )
            )
        ).scalar() or 0
        if int(recent_count) >= 3:
            score += 35
            factors.append("RAPID_TRANSFER_VELOCITY")

        if beneficiary_ref:
            dup_count = (
                await db.execute(
                    select(func.count(TransactionAuthorizationModel.transaction_authorizations_ref_id)).where(
                        TransactionAuthorizationModel.cmp_ref_id == int(cmp_ref_id),
                        TransactionAuthorizationModel.user_ref_id == int(user_ref_id),
                        TransactionAuthorizationModel.beneficiary_ref == str(beneficiary_ref),
                        TransactionAuthorizationModel.tx_amount == float(amount),
                        TransactionAuthorizationModel.created_at >= five_mins_ago,
                        TransactionAuthorizationModel.status.in_(["AUTHORIZED", "EXECUTED", "PENDING_MAKER_CHECKER"]),
                    )
                )
            ).scalar() or 0
            if int(dup_count) >= 1:
                score += 40
                factors.append("DUPLICATE_TRANSFER_PATTERN")

        # 6. New Beneficiary Cooling Period & Limits
        if is_new_beneficiary or (
            beneficiary_created_at and (_utcnow() - beneficiary_created_at) < timedelta(minutes=int(pol.new_beneficiary_cooling_mins))
        ):
            if pol.block_new_beneficiaries:
                return {
                    "risk_score": 100,
                    "risk_level": "CRITICAL",
                    "risk_factors": ["NEW_BENEFICIARY_BLOCKED_BY_POLICY"],
                    "blocked_reason": "Transfers to newly added beneficiaries are temporarily disabled by company policy.",
                }
            if float(amount) > float(pol.new_beneficiary_limit):
                score += 45
                factors.append(f"NEW_BENEFICIARY_LIMIT_EXCEEDED:{pol.new_beneficiary_limit}")
            else:
                score += 20
                factors.append("NEW_BENEFICIARY_COOLING_WINDOW")

        # 7. High Value / Unrecognized Device / Enhanced Verification
        if float(amount) >= float(pol.maker_checker_threshold):
            score += 25
            factors.append("HIGH_VALUE_THRESHOLD")
        if not device_id:
            score += 15
            factors.append("UNVERIFIED_DEVICE_CONTEXT")
        if pol.enhanced_verification_enabled:
            score += 20
            factors.append("COMPANY_ENHANCED_VERIFICATION")

        score = min(100, score)
        if score >= 80:
            level = "CRITICAL"
        elif score >= 60:
            level = "HIGH"
        elif score >= 30:
            level = "MEDIUM"
        else:
            level = "LOW"

        return {
            "risk_score": score,
            "risk_level": level,
            "risk_factors": factors,
            "blocked_reason": factors[0] if level == "CRITICAL" else None,
        }

    @classmethod
    async def authorize_transaction(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_ref_id: int,
        actor_email: str,
        actor_role: str,
        is_admin: bool,
        channel: str,
        amount: float,
        currency: str = "INR",
        beneficiary_ref: Optional[str] = None,
        destination_account: Optional[str] = None,
        tx_pin: Optional[str] = None,
        tx_auth_ref: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        device_id: Optional[str] = None,
        session_id: Optional[str] = None,
        ip_address: Optional[str] = None,
        actor_sub: Optional[str] = None,
        is_new_beneficiary: bool = False,
        beneficiary_created_at: Optional[datetime] = None,
    ) -> TransactionAuthorizationModel:
        """
        Central Transaction Authorization Gateway.
        Returns an AUTHORIZED TransactionAuthorizationModel or raises TransactionSecurityException.
        """
        await cls.ensure_tables(db)
        pol = await cls.get_or_create_policy(db, cmp_ref_id)
        payload_hash = cls.compute_payload_hash(
            cmp_ref_id=cmp_ref_id,
            user_ref_id=user_ref_id,
            channel=channel,
            amount=amount,
            currency=currency,
            beneficiary_ref=beneficiary_ref,
            destination_account=destination_account,
        )

        # 1. Idempotency protection
        if idempotency_key:
            existing_idem = (
                await db.execute(
                    select(TransactionAuthorizationModel).where(
                        TransactionAuthorizationModel.cmp_ref_id == int(cmp_ref_id),
                        TransactionAuthorizationModel.idempotency_key == str(idempotency_key),
                    )
                )
            ).scalars().first()
            if existing_idem:
                if existing_idem.payload_hash != payload_hash:
                    raise TransactionSecurityException(
                        "Idempotency key conflict: transaction payload modified.",
                        status_code=409,
                        code="IDEMPOTENCY_PAYLOAD_MISMATCH",
                    )
                if existing_idem.status == "AUTHORIZED":
                    return existing_idem
                if existing_idem.status == "EXECUTED":
                    raise TransactionSecurityException(
                        "Duplicate transaction blocked: idempotency key already executed.",
                        status_code=409,
                        code="DUPLICATE_EXECUTION",
                    )

        # 2. If pre-approved tx_auth_ref is supplied (e.g. after maker-checker approval), verify exact payload binding
        if tx_auth_ref:
            auth_rec = (
                await db.execute(
                    select(TransactionAuthorizationModel).where(
                        TransactionAuthorizationModel.auth_reference == str(tx_auth_ref),
                        TransactionAuthorizationModel.cmp_ref_id == int(cmp_ref_id),
                    )
                )
            ).scalars().first()
            if not auth_rec:
                raise TransactionSecurityException("Transaction authorization reference not found.", status_code=404, code="AUTH_NOT_FOUND")
            if auth_rec.payload_hash != payload_hash:
                auth_rec.status = "REJECTED"
                auth_rec.decision_reason = "Transaction details modified after approval; authorization invalidated."
                await cls.create_incident_alert(
                    db,
                    cmp_ref_id=cmp_ref_id,
                    user_ref_id=user_ref_id,
                    severity="CRITICAL",
                    category="PAYLOAD_TAMPERING",
                    title="Transaction details altered after authorization",
                    details={"auth_reference": tx_auth_ref, "channel": channel},
                )
                await db.commit()
                raise TransactionSecurityException(
                    "Transaction details changed after approval. Approval invalidated; reauthorization required.",
                    status_code=403,
                    code="PAYLOAD_TAMPERED",
                )
            if auth_rec.status != "AUTHORIZED":
                raise TransactionSecurityException(
                    f"Transaction authorization is {auth_rec.status}, not AUTHORIZED.",
                    status_code=403,
                    code="AUTH_NOT_READY",
                )
            if auth_rec.expires_at and auth_rec.expires_at < _utcnow():
                auth_rec.status = "EXPIRED"
                await db.commit()
                raise TransactionSecurityException("Transaction authorization expired.", status_code=403, code="AUTH_EXPIRED")
            return auth_rec

        # 3. Evaluate Real-Time Risk
        risk = await cls.evaluate_transaction_risk(
            db,
            cmp_ref_id=cmp_ref_id,
            user_ref_id=user_ref_id,
            channel=channel,
            amount=amount,
            beneficiary_ref=beneficiary_ref,
            destination_account=destination_account,
            device_id=device_id,
            session_id=session_id,
            is_new_beneficiary=is_new_beneficiary,
            beneficiary_created_at=beneficiary_created_at,
        )

        auth_ref = f"TXAUTH-{uuid.uuid4().hex[:12].upper()}"
        needs_maker_checker = (
            float(amount) >= float(pol.maker_checker_threshold)
            or risk["risk_level"] == "HIGH"
        )
        req_approvals = int(pol.required_approvals or 1) if needs_maker_checker else 0

        auth_row = TransactionAuthorizationModel(
            auth_reference=auth_ref,
            cmp_ref_id=int(cmp_ref_id),
            user_ref_id=int(user_ref_id),
            actor_email=actor_email,
            actor_role=actor_role,
            channel=str(channel).upper(),
            tx_amount=float(amount),
            currency=currency,
            beneficiary_ref=beneficiary_ref,
            destination_account=destination_account,
            payload_hash=payload_hash,
            idempotency_key=idempotency_key,
            risk_score=int(risk["risk_score"]),
            risk_level=str(risk["risk_level"]),
            risk_factors=risk["risk_factors"],
            required_approvals=req_approvals,
            approval_count=0,
            approver_ids=[],
            device_id=device_id,
            session_id=session_id,
            ip_address=ip_address,
            expires_at=_utcnow() + timedelta(minutes=30),
        )
        db.add(auth_row)

        if risk["risk_level"] == "CRITICAL":
            auth_row.status = "BLOCKED"
            auth_row.decision_reason = risk.get("blocked_reason") or "Blocked by CRITICAL risk score."
            await cls.create_incident_alert(
                db,
                cmp_ref_id=cmp_ref_id,
                user_ref_id=user_ref_id,
                severity="CRITICAL",
                category="TX_BLOCKED",
                title=f"Critical risk transaction blocked ({channel}, INR {amount:.2f})",
                details={"auth_reference": auth_ref, "factors": risk["risk_factors"]},
            )
            await cls.log_audit_event(
                db,
                cmp_ref_id=cmp_ref_id,
                user_ref_id=user_ref_id,
                actor_email=actor_email,
                actor_role=actor_role,
                action="TX_AUTH_BLOCKED",
                resource_type="TRANSACTION_AUTH",
                resource_ref=auth_ref,
                ip_address=ip_address,
                details={"risk_score": risk["risk_score"], "factors": risk["risk_factors"]},
            )
            await db.commit()
            raise TransactionSecurityException(
                auth_row.decision_reason,
                status_code=403,
                code="TX_CRITICAL_BLOCKED",
                details={"auth_reference": auth_ref, "risk_level": "CRITICAL", "factors": risk["risk_factors"]},
            )

        # 4. Fresh Transaction PIN / MFA verification (Login-only JWT can NEVER execute a transfer)
        require_pin = bool(pol.require_tx_pin_for_transfers or pol.enhanced_verification_enabled or risk["risk_level"] in ("MEDIUM", "HIGH"))
        if require_pin:
            pin_ok = await cls.verify_fresh_tx_credential(
                db,
                cmp_ref_id=cmp_ref_id,
                user_ref_id=user_ref_id,
                is_admin=is_admin,
                tx_pin=tx_pin,
                actor_sub=actor_sub,
            )
            if not pin_ok:
                auth_row.status = "PENDING_VERIFICATION"
                auth_row.decision_reason = "Fresh transaction PIN / MFA verification is required."
                await cls.log_audit_event(
                    db,
                    cmp_ref_id=cmp_ref_id,
                    user_ref_id=user_ref_id,
                    actor_email=actor_email,
                    actor_role=actor_role,
                    action="TX_AUTH_CHALLENGE_FAILED",
                    resource_type="TRANSACTION_AUTH",
                    resource_ref=auth_ref,
                    ip_address=ip_address,
                    details={"risk_level": risk["risk_level"]},
                )
                await db.commit()
                raise TransactionSecurityException(
                    "Transaction authorization required: valid transaction PIN/MPIN must be provided.",
                    status_code=403,
                    code="TX_PIN_REQUIRED",
                    details={"auth_reference": auth_ref, "risk_level": risk["risk_level"]},
                )
            auth_row.tx_pin_verified = True

        # 5. Maker-Checker Dual Authorization for High-Value or HIGH Risk transfers
        if needs_maker_checker:
            auth_row.status = "PENDING_MAKER_CHECKER"
            auth_row.decision_reason = "Held for independent maker-checker approval."
            await cls.create_incident_alert(
                db,
                cmp_ref_id=cmp_ref_id,
                user_ref_id=user_ref_id,
                severity="HIGH" if risk["risk_level"] == "HIGH" else "MEDIUM",
                category="MAKER_CHECKER_REQUIRED",
                title=f"Transfer held for approval ({channel}, INR {amount:.2f})",
                details={"auth_reference": auth_ref, "factors": risk["risk_factors"]},
            )
            await cls.log_audit_event(
                db,
                cmp_ref_id=cmp_ref_id,
                user_ref_id=user_ref_id,
                actor_email=actor_email,
                actor_role=actor_role,
                action="TX_HELD_MAKER_CHECKER",
                resource_type="TRANSACTION_AUTH",
                resource_ref=auth_ref,
                ip_address=ip_address,
                details={"amount": amount, "risk_score": risk["risk_score"]},
            )
            await db.commit()
            raise TransactionSecurityException(
                "Transaction held for independent Maker-Checker approval.",
                status_code=403,
                code="MAKER_CHECKER_REQUIRED",
                details={"auth_reference": auth_ref, "risk_level": risk["risk_level"], "required_approvals": req_approvals},
            )

        auth_row.status = "AUTHORIZED"
        auth_row.decision_reason = "Authorized via Transaction Security Gateway."
        await cls.log_audit_event(
            db,
            cmp_ref_id=cmp_ref_id,
            user_ref_id=user_ref_id,
            actor_email=actor_email,
            actor_role=actor_role,
            action="TX_AUTHORIZED",
            resource_type="TRANSACTION_AUTH",
            resource_ref=auth_ref,
            ip_address=ip_address,
            details={"channel": channel, "amount": amount, "risk_level": risk["risk_level"]},
        )
        await db.commit()
        return auth_row

    @classmethod
    async def approve_pending_authorization(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        auth_reference: str,
        approver_user_ref_id: int,
        approver_email: str,
        approver_role: str,
        tx_pin: Optional[str],
        ip_address: Optional[str] = None,
        actor_sub: Optional[str] = None,
    ) -> TransactionAuthorizationModel:
        await cls.ensure_tables(db)
        auth_rec = (
            await db.execute(
                select(TransactionAuthorizationModel).where(
                    TransactionAuthorizationModel.auth_reference == auth_reference,
                    TransactionAuthorizationModel.cmp_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not auth_rec:
            raise LookupError("Pending transaction authorization not found.")
        if auth_rec.status not in ("PENDING_MAKER_CHECKER", "HELD"):
            raise ValueError(f"Authorization is in status {auth_rec.status} and cannot be approved.")
        if int(auth_rec.user_ref_id) == int(approver_user_ref_id):
            await cls.create_incident_alert(
                db,
                cmp_ref_id=cmp_ref_id,
                user_ref_id=approver_user_ref_id,
                severity="HIGH",
                category="MAKER_CHECKER_BYPASS_ATTEMPT",
                title="Self-approval attempt blocked",
                details={"auth_reference": auth_reference},
            )
            await db.commit()
            raise PermissionError("Maker-checker violation: transaction creator cannot approve their own transaction.")

        pin_ok = await cls.verify_fresh_tx_credential(
            db,
            cmp_ref_id=cmp_ref_id,
            user_ref_id=approver_user_ref_id,
            is_admin=True,
            tx_pin=tx_pin,
            actor_sub=actor_sub,
        )
        if not pin_ok:
            raise PermissionError("Fresh admin credential verification failed for approval.")

        approvers = list(auth_rec.approver_ids or [])
        if approver_email not in approvers:
            approvers.append(approver_email)
        auth_rec.approver_ids = approvers
        auth_rec.approval_count = len(approvers)
        if auth_rec.approval_count >= int(auth_rec.required_approvals or 1):
            auth_rec.status = "AUTHORIZED"
            auth_rec.decision_reason = f"Approved by {', '.join(approvers)}"

        await cls.log_audit_event(
            db,
            cmp_ref_id=cmp_ref_id,
            user_ref_id=approver_user_ref_id,
            actor_email=approver_email,
            actor_role=approver_role,
            action="MAKER_CHECKER_APPROVED",
            resource_type="TRANSACTION_AUTH",
            resource_ref=auth_reference,
            ip_address=ip_address,
            details={"approval_count": auth_rec.approval_count, "status": auth_rec.status},
        )
        await db.commit()
        return auth_rec

    @classmethod
    async def toggle_company_freeze(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        freeze_all_transfers: bool,
        frozen_channels: Optional[List[str]],
        enhanced_verification_enabled: Optional[bool],
        reason: str,
        actor_user_ref_id: int,
        actor_email: str,
        ip_address: Optional[str] = None,
    ) -> CompanySecurityPolicyModel:
        pol = await cls.get_or_create_policy(db, cmp_ref_id)
        pol.freeze_all_transfers = bool(freeze_all_transfers)
        if frozen_channels is not None:
            pol.frozen_channels = [str(c).upper() for c in frozen_channels]
        if enhanced_verification_enabled is not None:
            pol.enhanced_verification_enabled = bool(enhanced_verification_enabled)
        pol.freeze_reason = reason
        pol.updated_by = actor_email
        pol.updated_at = _utcnow()

        if freeze_all_transfers:
            await cls.create_incident_alert(
                db,
                cmp_ref_id=cmp_ref_id,
                user_ref_id=actor_user_ref_id,
                severity="CRITICAL",
                category="EMERGENCY_FREEZE",
                title="Company-wide emergency transfer freeze activated",
                details={"reason": reason, "actor": actor_email},
            )
        await cls.log_audit_event(
            db,
            cmp_ref_id=cmp_ref_id,
            user_ref_id=actor_user_ref_id,
            actor_email=actor_email,
            actor_role="SECURITY_ADMIN",
            action="EMERGENCY_FREEZE_UPDATED",
            resource_type="COMPANY_POLICY",
            resource_ref=str(cmp_ref_id),
            ip_address=ip_address,
            details={
                "freeze_all_transfers": pol.freeze_all_transfers,
                "frozen_channels": pol.frozen_channels,
                "enhanced_verification_enabled": pol.enhanced_verification_enabled,
                "reason": reason,
            },
        )
        await db.commit()
        return pol

    @classmethod
    async def revoke_sessions(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        target_user_ref_id: Optional[int],
        actor_user_ref_id: int,
        actor_email: str,
        ip_address: Optional[str] = None,
    ) -> int:
        await cls.ensure_tables(db)
        user_subq = select(AdminUserModel.id).where(AdminUserModel.company_ref_id == int(cmp_ref_id))
        if target_user_ref_id is not None:
            user_subq = user_subq.where(AdminUserModel.admin_user_ref_id == int(target_user_ref_id))
        stmt = (
            update(UserSessionModel)
            .where(
                UserSessionModel.user_id.in_(user_subq),
                UserSessionModel.is_revoked == False,
            )
            .values(is_revoked=True)
        )
        res = await db.execute(stmt)
        revoked_count = int(res.rowcount or 0)
        await cls.log_audit_event(
            db,
            cmp_ref_id=cmp_ref_id,
            user_ref_id=actor_user_ref_id,
            actor_email=actor_email,
            actor_role="SECURITY_ADMIN",
            action="SESSIONS_REVOKED",
            resource_type="SESSION",
            resource_ref=str(target_user_ref_id or f"COMPANY_{cmp_ref_id}"),
            ip_address=ip_address,
            details={"revoked_count": revoked_count},
        )
        await db.commit()
        return revoked_count
