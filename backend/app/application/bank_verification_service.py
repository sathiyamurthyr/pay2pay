"""
Enterprise Cashfree Secure ID Penny-less Bank Account Verification Service
==========================================================================
- Validates account number & IFSC format strictly before provider calls.
- Encrypts account numbers at rest using AES-256-GCM; masks in logs & responses.
- Enforces idempotency per (tenant_id, idempotency_key) to prevent duplicate billable calls.
- Implements state machine: INITIATED, PROCESSING, VERIFIED, FAILED, NAME_MISMATCH, PENDING_REVIEW, UNKNOWN.
- Processes signed Cashfree webhooks idempotently via BankVerificationWebhookInboxModel.
"""

import base64
import hashlib
import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.cashfree_service import CashfreeVerificationService
from app.core.config import settings
from app.core.redis_cache import CentralizedCacheManager
from app.infrastructure.db.epic014_models import (
    BankVerificationModel,
    BankVerificationWebhookInboxModel,
)

logger = logging.getLogger("bank_verification_pennyless")

IFSC_REGEX = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
ACCOUNT_REGEX = re.compile(r"^[0-9]{9,18}$")

VALID_STATUSES = {
    "INITIATED",
    "PROCESSING",
    "VERIFIED",
    "FAILED",
    "NAME_MISMATCH",
    "PENDING_REVIEW",
    "UNKNOWN",
}


def _derive_encryption_key() -> bytes:
    secret = (getattr(settings, "SECRET_KEY", None) or os.getenv("SECRET_KEY") or "pay2pay-dev-secret").encode("utf-8")
    return hashlib.sha256(secret).digest()


def encrypt_account_number(plain_account: str) -> str:
    key = _derive_encryption_key()
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, plain_account.encode("utf-8"), None)
    return base64.b64encode(nonce + ct).decode("utf-8")


def decrypt_account_number(encrypted_b64: str) -> str:
    key = _derive_encryption_key()
    raw = base64.b64decode(encrypted_b64.encode("utf-8"))
    nonce, ct = raw[:12], raw[12:]
    return AESGCM(key).decrypt(nonce, ct, None).decode("utf-8")


def hash_account_number(clean_account: str, clean_ifsc: str) -> str:
    return hashlib.sha256(f"{clean_account}:{clean_ifsc}".encode("utf-8")).hexdigest()


def mask_account_number(clean_account: str) -> str:
    if len(clean_account) <= 4:
        return "XXXX"
    return f"XXXX-XXXX-{clean_account[-4:]}"


def _evaluate_name_match(
    expected_name: Optional[str],
    bank_name: Optional[str],
    provider_match_result: Optional[str],
    provider_match_score: Optional[float],
) -> str:
    """
    Determine internal status for a VALID bank account:
    Returns VERIFIED | PENDING_REVIEW | NAME_MISMATCH.
    """
    if not expected_name or not expected_name.strip():
        return "VERIFIED"

    if provider_match_result:
        res_u = str(provider_match_result).upper()
        if res_u in ("DIRECT_MATCH", "GOOD_PARTIAL_MATCH", "MATCH", "EXACT_MATCH"):
            return "VERIFIED"
        if res_u in ("MODERATE_PARTIAL_MATCH", "PARTIAL_MATCH"):
            return "PENDING_REVIEW"
        if res_u in ("NO_MATCH", "POOR_PARTIAL_MATCH", "MISMATCH"):
            return "NAME_MISMATCH"

    if provider_match_score is not None:
        if provider_match_score >= 70.0:
            return "VERIFIED"
        if provider_match_score >= 45.0:
            return "PENDING_REVIEW"
        return "NAME_MISMATCH"

    # Token-overlap fallback when expected_name was given but provider did not score
    if not bank_name or not bank_name.strip():
        return "PENDING_REVIEW"

    exp_tokens = {t for t in re.sub(r"[^A-Z0-9 ]", " ", expected_name.upper()).split() if len(t) > 1}
    bank_tokens = {t for t in re.sub(r"[^A-Z0-9 ]", " ", bank_name.upper()).split() if len(t) > 1}
    if not exp_tokens:
        return "VERIFIED"
    overlap = len(exp_tokens & bank_tokens) / len(exp_tokens)
    if overlap >= 0.6:
        return "VERIFIED"
    if overlap > 0:
        return "PENDING_REVIEW"
    return "NAME_MISMATCH"


def _serialize_verification(row: BankVerificationModel) -> Dict[str, Any]:
    return {
        "verification_id": row.verification_id,
        "beneficiary_id": str(row.beneficiary_id) if row.beneficiary_id else None,
        "provider": row.provider,
        "provider_ref_id": row.provider_ref_id,
        "verification_status": row.verification_status,
        "account_existence_status": row.account_existence_status,
        "account_number_masked": row.account_number_masked,
        "ifsc_code": row.ifsc_code,
        "bank_returned_name": row.bank_returned_name,
        "name_match_result": row.name_match_result,
        "name_match_score": row.name_match_score,
        "provider_error_code": row.provider_error_code,
        "message": row.provider_message,
        "idempotency_key": row.idempotency_key,
        "verified_at": row.verified_at.isoformat() if row.verified_at else None,
        "created_at": row.created_date.isoformat() if row.created_date else None,
    }


class BankVerificationService:
    """Orchestrates Penny-less Cashfree BAV V2 verification, reconciliation, and webhook processing."""

    _cb_failures: int = 0
    _cb_open_until: float = 0.0

    @classmethod
    def _check_circuit_breaker(cls) -> None:
        if time.monotonic() < cls._cb_open_until:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Bank verification provider temporarily unavailable (circuit breaker open). Please retry shortly.",
            )

    @classmethod
    def _record_provider_outcome(cls, outcome: str) -> None:
        if outcome == "TIMEOUT_OR_UNKNOWN":
            cls._cb_failures += 1
            if cls._cb_failures >= 5:
                cls._cb_open_until = time.monotonic() + 30.0
        else:
            cls._cb_failures = 0
            cls._cb_open_until = 0.0

    @classmethod
    async def initiate_and_verify(
        cls,
        db: AsyncSession,
        *,
        tenant_id: uuid.UUID,
        company_id: Optional[uuid.UUID],
        company_ref_id: Optional[int],
        actor_id: str,
        account_number: str,
        ifsc_code: str,
        expected_name: Optional[str] = None,
        beneficiary_id: Optional[uuid.UUID] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        # 1. Strict request validation (before any DB write or provider call)
        clean_account = re.sub(r"\s+", "", account_number or "")
        clean_ifsc = (ifsc_code or "").strip().upper()

        if not ACCOUNT_REGEX.match(clean_account):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Account number must be 9 to 18 numeric digits.",
            )
        if not IFSC_REGEX.match(clean_ifsc):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid IFSC code format (expected 11 characters, e.g. HDFC0000123).",
            )

        acct_hash = hash_account_number(clean_account, clean_ifsc)
        masked_acct = mask_account_number(clean_account)
        idem_key = (idempotency_key or f"BV-{tenant_id}-{acct_hash[:16]}").strip()

        # 2. Idempotency check (prevent duplicate billable requests)
        existing = (
            await db.execute(
                select(BankVerificationModel).where(
                    and_(
                        BankVerificationModel.tenant_id == tenant_id,
                        BankVerificationModel.idempotency_key == idem_key,
                        BankVerificationModel.is_deleted == False,
                    )
                )
            )
        ).scalars().first()
        if existing:
            logger.info(
                "Idempotent replay for bank verification id=%s status=%s acct=%s",
                existing.verification_id,
                existing.verification_status,
                existing.account_number_masked,
            )
            return _serialize_verification(existing)

        # 3. Per-tenant rate limiting
        allowed, _ = await CentralizedCacheManager.check_rate_limit(
            f"cmp:{int(company_ref_id or 1)}:bav_pennyless:{tenant_id}", limit=60, window_sec=60
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many bank verification requests. Please wait a minute and try again.",
            )

        cls._check_circuit_breaker()

        verif_id = f"BVRF-{uuid.uuid4().hex[:14].upper()}"
        row = BankVerificationModel(
            public_id=uuid.uuid4(),
            tenant_id=tenant_id,
            company_id=company_id,
            company_ref_id=company_ref_id,
            verification_id=verif_id,
            idempotency_key=idem_key,
            beneficiary_id=beneficiary_id,
            provider="CASHFREE_BAV_V2_PENNYLESS",
            account_number_encrypted=encrypt_account_number(clean_account),
            account_number_hash=acct_hash,
            account_number_masked=masked_acct,
            ifsc_code=clean_ifsc,
            expected_name=expected_name.strip() if expected_name else None,
            verification_status="PROCESSING",
            created_by=actor_id,
            updated_by=actor_id,
        )
        db.add(row)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            existing_race = (
                await db.execute(
                    select(BankVerificationModel).where(
                        and_(
                            BankVerificationModel.tenant_id == tenant_id,
                            BankVerificationModel.idempotency_key == idem_key,
                        )
                    )
                )
            ).scalars().first()
            if existing_race:
                return _serialize_verification(existing_race)
            raise

        # 4. Call Cashfree Penny-less V2 API (never logs raw account number or secret)
        logger.info(
            "Calling Cashfree BAV V2 Penny-less verif_id=%s acct=%s ifsc=%s",
            verif_id,
            masked_acct,
            clean_ifsc,
        )
        cf_res = CashfreeVerificationService.verify_bank_account_pennyless_v2(
            bank_account=clean_account,
            ifsc=clean_ifsc,
            expected_name=expected_name,
            verification_id=verif_id,
        )
        outcome = cf_res.get("outcome", "TIMEOUT_OR_UNKNOWN")
        cls._record_provider_outcome(outcome)

        row.provider_ref_id = cf_res.get("ref_id")
        row.account_existence_status = cf_res.get("account_existence_status")
        row.bank_returned_name = cf_res.get("name_at_bank") or None
        row.name_match_result = cf_res.get("name_match_result")
        row.name_match_score = cf_res.get("name_match_score")
        row.provider_error_code = cf_res.get("provider_error_code")
        row.provider_message = cf_res.get("message")
        row.response_summary_json = cf_res.get("raw_summary")

        if outcome == "VERIFIED" and cf_res.get("is_valid"):
            final_status = _evaluate_name_match(
                expected_name=expected_name,
                bank_name=row.bank_returned_name,
                provider_match_result=row.name_match_result,
                provider_match_score=row.name_match_score,
            )
            row.verification_status = final_status
            if final_status == "VERIFIED":
                row.verified_at = datetime.now(timezone.utc)
        elif outcome == "DEFINITIVE_FAILURE":
            row.verification_status = "FAILED"
        else:
            row.verification_status = "UNKNOWN"

        await db.commit()
        await db.refresh(row)
        return _serialize_verification(row)

    @classmethod
    async def get_verification(
        cls,
        db: AsyncSession,
        *,
        tenant_id: uuid.UUID,
        verification_id: str,
        reconcile: bool = False,
    ) -> Dict[str, Any]:
        row = (
            await db.execute(
                select(BankVerificationModel).where(
                    and_(
                        BankVerificationModel.tenant_id == tenant_id,
                        BankVerificationModel.verification_id == verification_id.strip(),
                        BankVerificationModel.is_deleted == False,
                    )
                )
            )
        ).scalars().first()
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bank verification record not found.")

        if reconcile and row.verification_status in ("UNKNOWN", "PROCESSING") and row.provider_ref_id:
            rec = CashfreeVerificationService.get_bank_verification_status_v2(row.provider_ref_id)
            rec_outcome = rec.get("outcome")
            if rec_outcome == "VERIFIED" and rec.get("is_valid"):
                row.account_existence_status = "VALID"
                row.bank_returned_name = rec.get("name_at_bank") or row.bank_returned_name
                row.name_match_result = rec.get("name_match_result") or row.name_match_result
                row.name_match_score = rec.get("name_match_score") if rec.get("name_match_score") is not None else row.name_match_score
                row.provider_error_code = None
                row.provider_message = rec.get("message")
                row.verification_status = _evaluate_name_match(
                    row.expected_name, row.bank_returned_name, row.name_match_result, row.name_match_score
                )
                if row.verification_status == "VERIFIED":
                    row.verified_at = datetime.now(timezone.utc)
                await db.commit()
                await db.refresh(row)
            elif rec_outcome == "DEFINITIVE_FAILURE":
                row.account_existence_status = rec.get("account_existence_status", "INVALID")
                row.provider_error_code = rec.get("provider_error_code")
                row.provider_message = rec.get("message")
                row.verification_status = "FAILED"
                await db.commit()
                await db.refresh(row)

        return _serialize_verification(row)

    @classmethod
    async def get_beneficiary_history(
        cls,
        db: AsyncSession,
        *,
        tenant_id: uuid.UUID,
        beneficiary_id: uuid.UUID,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        rows = (
            await db.execute(
                select(BankVerificationModel)
                .where(
                    and_(
                        BankVerificationModel.tenant_id == tenant_id,
                        BankVerificationModel.beneficiary_id == beneficiary_id,
                        BankVerificationModel.is_deleted == False,
                    )
                )
                .order_by(BankVerificationModel.created_date.desc())
                .limit(limit)
            )
        ).scalars().all()
        return [_serialize_verification(r) for r in rows]

    @classmethod
    async def process_webhook(
        cls,
        db: AsyncSession,
        *,
        raw_body: bytes,
        timestamp_header: Optional[str],
        signature_header: Optional[str],
    ) -> Dict[str, Any]:
        # 1. Verify HMAC-SHA256 webhook signature (never trust unsigned callback data)
        if not CashfreeVerificationService.verify_webhook_signature(raw_body, timestamp_header, signature_header):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Cashfree webhook signature.")

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except Exception:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed webhook JSON payload.")

        event_type = str(payload.get("type") or payload.get("event") or "BANK_ACCOUNT_VERIFICATION").upper()
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        provider_ref_id = str(data.get("reference_id") or data.get("ref_id") or "").strip() or None
        verif_id = str(data.get("verification_id") or "").strip() or None

        event_key = hashlib.sha256(
            f"{event_type}:{provider_ref_id or ''}:{verif_id or ''}".encode("utf-8") + raw_body
        ).hexdigest()

        # Mask account number if present before storing in inbox
        masked_payload = {
            "event_type": event_type,
            "reference_id": provider_ref_id,
            "verification_id": verif_id,
            "account_status": data.get("account_status") or data.get("status"),
            "name_at_bank": data.get("name_at_bank") or data.get("registered_name"),
        }

        inbox = BankVerificationWebhookInboxModel(
            public_id=uuid.uuid4(),
            tenant_id=uuid.UUID("00000000-0000-0000-0000-000000000000"),
            event_key=event_key,
            event_type=event_type,
            provider_ref_id=provider_ref_id,
            verification_id=verif_id,
            signature_verified=True,
            processing_status="RECEIVED",
            payload_masked=masked_payload,
        )
        db.add(inbox)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            return {"status": "DUPLICATE_IGNORED", "event_key": event_key}

        # Reconcile matching verification record if still non-terminal (UNKNOWN / PROCESSING)
        target: Optional[BankVerificationModel] = None
        if verif_id:
            target = (
                await db.execute(
                    select(BankVerificationModel).where(BankVerificationModel.verification_id == verif_id)
                )
            ).scalars().first()
        if not target and provider_ref_id:
            target = (
                await db.execute(
                    select(BankVerificationModel).where(BankVerificationModel.provider_ref_id == provider_ref_id)
                )
            ).scalars().first()

        if target:
            inbox.tenant_id = target.tenant_id
            if target.verification_status in ("INITIATED", "PROCESSING", "UNKNOWN"):
                acct_status = str(data.get("account_status") or data.get("status") or "").upper()
                if acct_status in ("VALID", "SUCCESS", "ACCOUNT_IS_VALID"):
                    target.account_existence_status = "VALID"
                    target.bank_returned_name = (data.get("name_at_bank") or data.get("registered_name") or "").strip() or target.bank_returned_name
                    target.verification_status = _evaluate_name_match(
                        target.expected_name,
                        target.bank_returned_name,
                        data.get("name_match_result"),
                        data.get("name_match_score"),
                    )
                    if target.verification_status == "VERIFIED":
                        target.verified_at = datetime.now(timezone.utc)
                elif acct_status in ("INVALID", "FAILED", "ACCOUNT_BLOCKED", "INVALID_ACCOUNT_FAIL"):
                    target.account_existence_status = "INVALID"
                    target.provider_error_code = str(data.get("account_status_code") or acct_status)
                    target.provider_message = data.get("message") or "Verification failed via webhook."
                    target.verification_status = "FAILED"
                inbox.processing_status = "PROCESSED"
            else:
                inbox.processing_status = "IGNORED"
            inbox.processed_at = datetime.now(timezone.utc)
        else:
            inbox.processing_status = "IGNORED"

        await db.commit()
        return {
            "status": inbox.processing_status,
            "event_key": event_key,
            "verification_id": target.verification_id if target else None,
        }


BANK_CONFIG_KEY = "bank_account_verification"
BANK_CONFIG_CATEGORY = "VERIFICATION"
DEFAULT_BANK_VERIF_METHOD = "PENNY_LESS"
DEFAULT_BANK_VERIF_CHARGE = 3.54
VALID_BANK_VERIF_METHODS = ("PENNY_LESS", "PENNY_DROP")


class BankVerificationConfigService:
    """Company-wise Admin configuration for Bank Account Verification (PENNY_LESS vs PENNY_DROP)."""

    @classmethod
    def default_config(cls, company_ref_id: Optional[int] = None) -> Dict[str, Any]:
        return {
            "company_ref_id": company_ref_id,
            "verification_method": DEFAULT_BANK_VERIF_METHOD,
            "verification_charge": DEFAULT_BANK_VERIF_CHARGE,
            "is_enabled": True,
            "currency": "INR",
            "is_default": True,
        }

    @classmethod
    async def get_company_config(cls, db: AsyncSession, company_ref_id: int) -> Dict[str, Any]:
        from app.infrastructure.db.models import CompanyConfigurationModel, CompanyModel

        comp_stmt = select(CompanyModel).where(
            CompanyModel.company_ref_id == int(company_ref_id),
            CompanyModel.is_deleted == False,
        )
        company = (await db.execute(comp_stmt)).scalars().first()
        if not company:
            return cls.default_config(company_ref_id)

        stmt = (
            select(CompanyConfigurationModel)
            .where(
                CompanyConfigurationModel.company_id == company.public_id,
                CompanyConfigurationModel.config_key == BANK_CONFIG_KEY,
                CompanyConfigurationModel.is_deleted == False,
                CompanyConfigurationModel.is_active == True,
            )
            .order_by(CompanyConfigurationModel.id.desc())
        )
        row = (await db.execute(stmt)).scalars().first()
        if not row or not isinstance(row.config_value, dict):
            return cls.default_config(company_ref_id)

        val = row.config_value
        method = str(val.get("verification_method") or DEFAULT_BANK_VERIF_METHOD).upper()
        if method not in VALID_BANK_VERIF_METHODS:
            method = DEFAULT_BANK_VERIF_METHOD
        charge = val.get("verification_charge", DEFAULT_BANK_VERIF_CHARGE)
        try:
            charge_val = round(max(0.0, float(charge)), 2)
        except (TypeError, ValueError):
            charge_val = DEFAULT_BANK_VERIF_CHARGE

        return {
            "company_ref_id": company_ref_id,
            "verification_method": method,
            "verification_charge": charge_val,
            "is_enabled": bool(val.get("is_enabled", True)),
            "currency": "INR",
            "is_default": False,
            "updated_at": row.updated_date.isoformat() if getattr(row, "updated_date", None) else None,
        }

    @classmethod
    async def update_company_config(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        verification_method: str,
        verification_charge: float,
        is_enabled: bool,
        actor_id: Optional[uuid.UUID] = None,
        actor_email: Optional[str] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        from app.infrastructure.db.models import AuditLogModel, CompanyConfigurationModel, CompanyModel

        method_up = (verification_method or "").strip().upper()
        if method_up not in VALID_BANK_VERIF_METHODS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid bank verification method. Allowed: PENNY_LESS, PENNY_DROP.",
            )
        try:
            charge_val = round(float(verification_charge), 2)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Verification charge must be a valid number.")
        if charge_val < 0:
            raise HTTPException(status_code=400, detail="Verification charge cannot be negative.")

        comp_stmt = select(CompanyModel).where(
            CompanyModel.company_ref_id == int(company_ref_id),
            CompanyModel.is_deleted == False,
        )
        company = (await db.execute(comp_stmt)).scalars().first()
        if not company:
            raise HTTPException(status_code=404, detail=f"Company #{company_ref_id} not found.")

        previous_cfg = await cls.get_company_config(db, company_ref_id)

        stmt = select(CompanyConfigurationModel).where(
            CompanyConfigurationModel.company_id == company.public_id,
            CompanyConfigurationModel.config_key == BANK_CONFIG_KEY,
            CompanyConfigurationModel.is_deleted == False,
        )
        existing = (await db.execute(stmt)).scalars().first()

        new_payload = {
            "verification_method": method_up,
            "verification_charge": charge_val,
            "is_enabled": bool(is_enabled),
            "currency": "INR",
        }
        if existing:
            existing.config_value = new_payload
            existing.config_category = BANK_CONFIG_CATEGORY
            existing.is_active = True
            existing.updated_by = actor_email or "ADMIN"
        else:
            existing = CompanyConfigurationModel(
                public_id=uuid.uuid4(),
                tenant_id=company.tenant_id,
                organization_id=company.organization_id,
                company_id=company.public_id,
                config_key=BANK_CONFIG_KEY,
                config_category=BANK_CONFIG_CATEGORY,
                config_value=new_payload,
                is_active=True,
                is_deleted=False,
                created_by=actor_email or "ADMIN",
                updated_by=actor_email or "ADMIN",
            )
            db.add(existing)

        db.add(
            AuditLogModel(
                public_id=uuid.uuid4(),
                tenant_id=company.tenant_id,
                company_id=company.public_id,
                actor_id=actor_id,
                actor_email=actor_email or "ADMIN",
                action="UPDATE_BANK_VERIFICATION_CONFIG",
                resource_type="COMPANY_CONFIGURATION",
                resource_id=str(existing.public_id),
                old_values=previous_cfg,
                new_values=new_payload,
                ip_address=ip_address,
                user_agent=user_agent,
                status="SUCCESS",
            )
        )
        await db.commit()
        return await cls.get_company_config(db, company_ref_id)
