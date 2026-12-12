"""
Company-Wise Customer Identity Verification Service (PAN / Aadhaar Routing)
===========================================================================
Centralizes:
- Company-scoped Admin configuration (Verification Method: PAN | AADHAAR, Charge: default ₹4.00, Status: Enabled)
  persisted in `public.company_configuration` with `AuditLogModel` audit trail.
- Server-side verification routing (never trusts frontend-supplied method).
- Cashfree PAN verification with pre-debit via `WalletBalanceAdjustmentService`,
  idempotency protection, automatic refund on definitive failure, and safe timeout reconciliation.
"""

import hashlib
import logging
import random
import re
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy import and_, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.cashfree_service import CashfreeVerificationService
from app.application.wallet_balance_service import WalletAdjustmentDTO, WalletBalanceAdjustmentService
from app.core.transaction_id_generator import generate_transaction_number
from app.infrastructure.db.customer_models import (
    CustomerIdentityModel,
    CustomerKycModel,
    CustomerModel,
)
from app.infrastructure.db.ekyc_models import CustomerIdentityVerificationTxnModel
from app.infrastructure.db.models import AuditLogModel, CompanyConfigurationModel, CompanyModel, RetailerModel
from app.infrastructure.db.payout_workflow_models import CustomerMonthlyLimitModel, CustomerOtpModel

logger = logging.getLogger("customer_identity_verification")

CONFIG_KEY = "customer_identity_verification"
CONFIG_CATEGORY = "VERIFICATION"
DEFAULT_VERIFICATION_METHOD = "PAN"
DEFAULT_VERIFICATION_CHARGE = 4.00
DEFAULT_IS_ENABLED = True
VALID_METHODS = ("PAN", "AADHAAR")
PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def map_verified_name(verified_name: str) -> tuple[str, str, str, str]:
    """Map Cashfree-verified full name to (full_name, first_name, middle_name, last_name) without inventing components."""
    full_name = " ".join((verified_name or "").strip().split())
    if not full_name:
        return ("Verified Customer", "Verified", "", "Customer")
    parts = full_name.split(" ")
    if len(parts) == 1:
        return (full_name, parts[0], "", "")
    if len(parts) == 2:
        return (full_name, parts[0], "", parts[1])
    return (full_name, parts[0], " ".join(parts[1:-1]), parts[-1])


def mask_mobile(mobile: str) -> str:
    clean = "".join(filter(str.isdigit, mobile or ""))[-10:]
    if len(clean) != 10:
        return "XXXXXX0000"
    return f"XXXXXX{clean[-4:]}"


def mask_pan(pan: str) -> str:
    clean = (pan or "").strip().upper()
    if len(clean) != 10:
        return "INVALID-PAN"
    return f"{clean[:2]}XXXX{clean[-4:]}"


def hash_identifier(method: str, value: str) -> str:
    norm = f"{method.upper()}:{(value or '').strip().upper()}"
    return hashlib.sha256(f"PAY2PAY_ID_VERIF_{norm}".encode("utf-8")).hexdigest()


def _normalize_charge(charge: Any) -> float:
    try:
        dec = Decimal(str(charge)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Verification charge must be a valid monetary amount.")
    if dec < Decimal("0.00"):
        raise HTTPException(status_code=400, detail="Verification charge cannot be negative.")
    return float(dec)


async def _resolve_company_row(db: AsyncSession, company_ref_id: int) -> Optional[CompanyModel]:
    stmt = select(CompanyModel).where(
        CompanyModel.company_ref_id == company_ref_id,
        CompanyModel.is_deleted == False,
    )
    return (await db.execute(stmt)).scalars().first()


async def _resolve_retailer_uuid(db: AsyncSession, retailer_identifier: Optional[str]) -> Optional[uuid.UUID]:
    from app.application.aadhaar_ekyc_workflow import _resolve_retailer_uuid as _base_resolve
    return await _base_resolve(db, retailer_identifier)


class CustomerIdentityVerificationService:
    """Authoritative company-wise PAN / Aadhaar verification configuration and routing service."""

    @classmethod
    def default_config(cls, company_ref_id: Optional[int] = None) -> Dict[str, Any]:
        return {
            "company_ref_id": company_ref_id,
            "verification_method": DEFAULT_VERIFICATION_METHOD,
            "verification_charge": DEFAULT_VERIFICATION_CHARGE,
            "is_enabled": DEFAULT_IS_ENABLED,
            "currency": "INR",
            "is_default": True,
        }

    @classmethod
    async def get_company_verification_config(
        cls,
        db: AsyncSession,
        company_ref_id: int,
    ) -> Dict[str, Any]:
        company = await _resolve_company_row(db, company_ref_id)
        if not company:
            return cls.default_config(company_ref_id)

        stmt = select(CompanyConfigurationModel).where(
            CompanyConfigurationModel.company_id == company.public_id,
            CompanyConfigurationModel.config_key == CONFIG_KEY,
            CompanyConfigurationModel.is_deleted == False,
            CompanyConfigurationModel.is_active == True,
        ).order_by(CompanyConfigurationModel.id.desc())
        row = (await db.execute(stmt)).scalars().first()
        if not row or not isinstance(row.config_value, dict):
            return cls.default_config(company_ref_id)

        val = row.config_value
        method = str(val.get("verification_method") or DEFAULT_VERIFICATION_METHOD).strip().upper()
        if method not in VALID_METHODS:
            method = DEFAULT_VERIFICATION_METHOD
        charge = val.get("verification_charge")
        try:
            charge_val = float(Decimal(str(charge if charge is not None else DEFAULT_VERIFICATION_CHARGE)).quantize(Decimal("0.01")))
        except Exception:
            charge_val = DEFAULT_VERIFICATION_CHARGE

        return {
            "company_ref_id": company_ref_id,
            "company_name": getattr(company, "company_name", None),
            "verification_method": method,
            "verification_charge": charge_val,
            "is_enabled": bool(val.get("is_enabled", DEFAULT_IS_ENABLED)),
            "currency": "INR",
            "is_default": False,
            "updated_by": val.get("updated_by"),
            "updated_at": val.get("updated_at"),
        }

    @classmethod
    async def update_company_verification_config(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        verification_method: str,
        verification_charge: Any,
        is_enabled: bool,
        actor_id: Optional[uuid.UUID] = None,
        actor_email: Optional[str] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        norm_method = (verification_method or "").strip().upper()
        if norm_method not in VALID_METHODS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid verification_method '{verification_method}'. Allowed: PAN, AADHAAR.",
            )
        norm_charge = _normalize_charge(verification_charge)

        company = await _resolve_company_row(db, company_ref_id)
        if not company:
            raise HTTPException(status_code=404, detail=f"Company not found for company_ref_id={company_ref_id}")

        stmt = (
            select(CompanyConfigurationModel)
            .where(
                CompanyConfigurationModel.company_id == company.public_id,
                CompanyConfigurationModel.config_key == CONFIG_KEY,
                CompanyConfigurationModel.is_deleted == False,
            )
            .with_for_update()
            .order_by(CompanyConfigurationModel.id.desc())
        )
        existing = (await db.execute(stmt)).scalars().first()
        previous_value = dict(existing.config_value) if (existing and isinstance(existing.config_value, dict)) else cls.default_config(company_ref_id)

        now_iso = datetime.now(timezone.utc).isoformat()
        new_value = {
            "verification_method": norm_method,
            "verification_charge": norm_charge,
            "is_enabled": bool(is_enabled),
            "updated_by": actor_email or (str(actor_id) if actor_id else "ADMIN"),
            "updated_at": now_iso,
        }

        if existing:
            existing.config_value = new_value
            existing.category = CONFIG_CATEGORY
            existing.is_active = True
            existing.updated_by = actor_email or "ADMIN"
            existing.updated_date = datetime.now(timezone.utc)
        else:
            existing = CompanyConfigurationModel(
                public_id=uuid.uuid4(),
                tenant_id=company.tenant_id,
                company_id=company.public_id,
                config_key=CONFIG_KEY,
                config_value=new_value,
                category=CONFIG_CATEGORY,
                is_active=True,
                is_deleted=False,
                created_by=actor_email or "ADMIN",
                updated_by=actor_email or "ADMIN",
            )
            db.add(existing)

        audit = AuditLogModel(
            public_id=uuid.uuid4(),
            tenant_id=company.tenant_id,
            company_id=company.public_id,
            actor_id=actor_id,
            actor_email=actor_email,
            action="UPDATE_IDENTITY_VERIFICATION_CONFIG",
            resource_type="COMPANY_CONFIGURATION",
            resource_id=str(company_ref_id),
            details={
                "company_ref_id": company_ref_id,
                "previous_value": previous_value,
                "new_value": new_value,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(audit)
        await db.commit()

        return await cls.get_company_verification_config(db, company_ref_id)

    @classmethod
    async def _ensure_mobile_otp_verified(cls, db: AsyncSession, clean_mobile: str) -> None:
        stmt = (
            select(CustomerOtpModel)
            .where(
                CustomerOtpModel.mobile_number == clean_mobile,
                CustomerOtpModel.is_verified == True,
                CustomerOtpModel.is_deleted == False,
            )
            .order_by(CustomerOtpModel.verified_at.desc())
        )
        otp_row = (await db.execute(stmt)).scalars().first()
        if not otp_row:
            raise HTTPException(
                status_code=400,
                detail="WhatsApp mobile OTP verification is required before PAN verification.",
            )

    @classmethod
    async def verify_customer_pan(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        tenant_id: uuid.UUID,
        retailer_identifier: Optional[str],
        pan_number: str,
        mobile_number: str,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        email: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        create_customer: bool = True,
        require_mobile_otp: bool = False,
    ) -> Dict[str, Any]:
        # 1. Authoritative server-side company configuration check
        cfg = await cls.get_company_verification_config(db, company_ref_id)
        if not cfg["is_enabled"]:
            raise HTTPException(status_code=400, detail="Customer identity verification is disabled for this company.")
        if cfg["verification_method"] != "PAN":
            raise HTTPException(
                status_code=400,
                detail="PAN verification is not active for this company. Aadhaar verification is configured.",
            )

        # 2. Validate inputs BEFORE any wallet debit
        clean_pan = (pan_number or "").strip().upper()
        if not PAN_REGEX.match(clean_pan):
            raise HTTPException(status_code=400, detail="Please enter a valid 10-character PAN number (e.g. ABCDE1234F).")

        clean_mobile = "".join(filter(str.isdigit, mobile_number or ""))[-10:]
        if len(clean_mobile) != 10:
            raise HTTPException(status_code=400, detail="Valid 10-digit mobile number is required.")

        if require_mobile_otp:
            await cls._ensure_mobile_otp_verified(db, clean_mobile)

        masked_pan = mask_pan(clean_pan)
        pan_hash = hash_identifier("PAN", clean_pan)
        idem_key = (idempotency_key or f"PAN-{company_ref_id}-{clean_mobile}-{pan_hash[:16]}").strip()

        # 3. Idempotency check (never debit twice for same idempotency_key)
        existing_txn_stmt = select(CustomerIdentityVerificationTxnModel).where(
            CustomerIdentityVerificationTxnModel.idempotency_key == idem_key
        )
        existing_txn = (await db.execute(existing_txn_stmt)).scalars().first()
        if existing_txn:
            if existing_txn.company_ref_id != company_ref_id:
                raise HTTPException(status_code=403, detail="Cross-company idempotency key mismatch.")
            if existing_txn.verification_status == "VERIFIED":
                full_n, f_n, m_n, l_n = map_verified_name(existing_txn.verified_name or "")
                return {
                    "status": "VERIFIED",
                    "verification_method": "PAN",
                    "idempotency_key": idem_key,
                    "masked_pan": existing_txn.masked_identifier,
                    "registered_name": full_n,
                    "name_parts": {"first_name": f_n, "middle_name": m_n, "last_name": l_n},
                    "charge_amount": float(existing_txn.charge_amount),
                    "debit_txn_id": existing_txn.debit_txn_id,
                    "customer_id": str(existing_txn.customer_id) if existing_txn.customer_id else None,
                    "message": "PAN already verified (idempotent replay).",
                }
            if existing_txn.verification_status == "TIMEOUT_PENDING":
                return await cls.reconcile_pan_verification(db, company_ref_id, idem_key, first_name=first_name, last_name=last_name, email=email)
            if existing_txn.verification_status in ("REFUNDED", "FAILED"):
                raise HTTPException(
                    status_code=400,
                    detail=existing_txn.failure_reason or "Previous PAN verification attempt failed and was refunded.",
                )

        # 4. Duplicate PAN check before debit (global one-customer-one-PAN rule)
        dup_stmt = select(CustomerIdentityModel).where(
            CustomerIdentityModel.identity_type == "PAN",
            CustomerIdentityModel.identity_number == pan_hash,
            CustomerIdentityModel.is_deleted == False,
        )
        dup_pan = (await db.execute(dup_stmt)).scalars().first()
        if dup_pan:
            raise HTTPException(
                status_code=409,
                detail="This PAN card is already linked to an existing customer.",
            )

        # 5. Resolve active retailer & debit verification charge via existing CR/DR ledger
        charge_amount = float(cfg["verification_charge"])
        retailer_uuid = await _resolve_retailer_uuid(db, retailer_identifier)
        if charge_amount > 0 and not retailer_uuid:
            raise HTTPException(status_code=400, detail="Unable to resolve active retailer wallet for verification fee debit.")

        debit_txn_id: Optional[str] = None
        provider_verif_id = f"CFPAN-{int(time.time() * 1000)}-{random.randint(100, 999)}"

        if charge_amount > 0:
            live_balance = await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, str(retailer_uuid))
            if live_balance < charge_amount:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "status": "FAILED",
                        "error_code": "INSUFFICIENT_BALANCE",
                        "message": f"Insufficient wallet balance for PAN verification. Available: ₹{live_balance:.2f}, Required: ₹{charge_amount:.2f}",
                        "wallet_balance": live_balance,
                        "required_amount": charge_amount,
                    },
                )
            debit_txn_id = await generate_transaction_number(db, service_prefix="PAN")
            debit_dto = WalletAdjustmentDTO(
                retailer_id=str(retailer_uuid),
                company_ref_id=company_ref_id,
                entry_type="DEBIT",
                amount=charge_amount,
                payout_amount=0.0,
                charge_amount=charge_amount,
                gst_amount=0.0,
                service_name="PAN Verification",
                wallet_type="MAIN",
                user_type="RETAILER",
                txn_id=debit_txn_id,
                ref_id=provider_verif_id,
                narration=f"DR - Customer PAN Verification Charge: ₹{charge_amount:.2f} [{masked_pan}]",
            )
            debit_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, debit_dto)
            if not debit_res.success:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "status": "FAILED",
                        "error_code": debit_res.error_code or "INSUFFICIENT_BALANCE",
                        "message": debit_res.error_message or f"Wallet debit failed. Available: ₹{debit_res.balance_before:.2f}, Required: ₹{charge_amount:.2f}",
                    },
                )

        txn_row = CustomerIdentityVerificationTxnModel(
            public_id=uuid.uuid4(),
            company_ref_id=company_ref_id,
            tenant_id=tenant_id,
            retailer_id=retailer_uuid,
            mobile_number=clean_mobile,
            verification_method="PAN",
            masked_identifier=masked_pan,
            identifier_hash=pan_hash,
            idempotency_key=idem_key,
            charge_amount=charge_amount,
            verification_status="DEBITED" if charge_amount > 0 else "PENDING",
            provider_name="CASHFREE",
            provider_ref_id=provider_verif_id,
            debit_txn_id=debit_txn_id,
        )
        db.add(txn_row)
        await db.commit()

        # 6. Call Cashfree PAN Verification API
        full_name_input = " ".join(p for p in [first_name or "", last_name or ""] if p).strip()
        cf_res = CashfreeVerificationService.verify_pan(
            clean_pan,
            name=full_name_input or None,
            verification_id=provider_verif_id,
        )
        outcome = cf_res.get("outcome")

        if outcome == "VERIFIED":
            if not create_customer:
                resolved_full_name = (
                    cf_res.get("registered_name")
                    or cf_res.get("name_pan_card")
                    or "Verified Customer"
                )
                full_n, f_n, m_n, l_n = map_verified_name(resolved_full_name)
                txn_row.verification_status = "VERIFIED"
                txn_row.verified_name = full_n
                txn_row.provider_ref_id = str(cf_res.get("reference_id") or txn_row.provider_ref_id or "")
                await db.commit()
                return {
                    "status": "VERIFIED",
                    "verification_method": "PAN",
                    "idempotency_key": txn_row.idempotency_key,
                    "masked_pan": txn_row.masked_identifier,
                    "registered_name": full_n,
                    "name_parts": {"first_name": f_n, "middle_name": m_n, "last_name": l_n},
                    "pan_type": cf_res.get("type") or "Individual",
                    "charge_amount": float(txn_row.charge_amount),
                    "debit_txn_id": txn_row.debit_txn_id,
                    "provider_ref_id": txn_row.provider_ref_id,
                    "message": "PAN verified successfully via Cashfree API.",
                }
            return await cls._finalize_pan_success(
                db=db,
                txn_row=txn_row,
                cf_res=cf_res,
                clean_mobile=clean_mobile,
                first_name=first_name,
                last_name=last_name,
                email=email,
            )

        if outcome == "DEFINITIVE_FAILURE":
            reason = cf_res.get("message") or "PAN verification failed"
            refund_txn_id = await cls._refund_failed_verification(db, txn_row, reason)
            detail_msg = f"PAN verification failed: {reason}."
            if refund_txn_id:
                detail_msg += f" Verification charge ₹{charge_amount:.2f} refunded (Ref: {refund_txn_id})."
            raise HTTPException(status_code=400, detail=detail_msg)

        # TIMEOUT_OR_UNKNOWN — never auto-refund without reconciliation
        txn_row.verification_status = "TIMEOUT_PENDING"
        txn_row.failure_reason = cf_res.get("message") or "Provider timeout; awaiting reconciliation."
        await db.commit()
        raise HTTPException(
            status_code=504,
            detail={
                "status": "PENDING_RECONCILIATION",
                "idempotency_key": idem_key,
                "debit_txn_id": debit_txn_id,
                "message": "PAN verification provider timed out. Charge is held pending reconciliation.",
            },
        )

    @classmethod
    async def _finalize_pan_success(
        cls,
        db: AsyncSession,
        txn_row: CustomerIdentityVerificationTxnModel,
        cf_res: Dict[str, Any],
        clean_mobile: str,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        email: Optional[str] = None,
    ) -> Dict[str, Any]:
        now_utc = datetime.now(timezone.utc)
        raw_verified_name = (
            cf_res.get("registered_name")
            or cf_res.get("name_pan_card")
            or txn_row.verified_name
            or " ".join(p for p in [first_name or "", last_name or ""] if p).strip()
            or "Verified Customer"
        )
        resolved_full_name, f_name, m_name, l_name = map_verified_name(raw_verified_name)
        txn_row.verified_name = resolved_full_name

        stmt_cust = select(CustomerModel).where(
            CustomerModel.mobile_number == clean_mobile,
            CustomerModel.is_deleted == False,
        )
        target_cust = (await db.execute(stmt_cust)).scalars().first()
        if not target_cust:
            target_cust = CustomerModel(
                public_id=uuid.uuid4(),
                tenant_id=txn_row.tenant_id,
                customer_number=f"CUST{random.randint(100000, 999999)}",
                customer_category="REGULAR",
                customer_type="INDIVIDUAL",
                first_name=f_name,
                middle_name=m_name,
                last_name=l_name,
                full_name=resolved_full_name,
                mobile_number=clean_mobile,
                email=email or f"{clean_mobile}@near4you.store",
                gender="OTHER",
                nationality="INDIAN",
                occupation="RETAILER_CUSTOMER",
                kyc_level="FULL_KYC",
                kyc_status="APPROVED",
                risk_category="LOW",
                customer_status="ACTIVE",
                registration_date=now_utc,
                activation_date=now_utc,
                last_active_date=now_utc,
                mpin_enabled=False,
                created_date=now_utc,
                updated_date=now_utc,
                created_by="RETAILER",
                updated_by="RETAILER",
                is_active=True,
                is_deleted=False,
            )
            db.add(target_cust)
            await db.flush()

            cur_month = now_utc.strftime("%Y-%m")
            db.add(
                CustomerMonthlyLimitModel(
                    public_id=uuid.uuid4(),
                    tenant_id=txn_row.tenant_id,
                    created_by="SYSTEM",
                    customer_id=target_cust.public_id,
                    monthly_limit=200000.0,
                    used_amount=0.0,
                    remaining_amount=200000.0,
                    month_year=cur_month,
                )
            )
        else:
            target_cust.kyc_status = "APPROVED"
            target_cust.kyc_level = "FULL_KYC"
            target_cust.customer_status = "ACTIVE"
            target_cust.full_name = resolved_full_name

        c_id = target_cust.public_id
        k_obj = (
            await db.execute(select(CustomerKycModel).where(CustomerKycModel.customer_id == c_id))
        ).scalars().first()
        if not k_obj:
            db.add(
                CustomerKycModel(
                    public_id=uuid.uuid4(),
                    tenant_id=target_cust.tenant_id,
                    customer_id=c_id,
                    kyc_level="FULL_KYC",
                    kyc_type="CASHFREE_PAN",
                    kyc_status="APPROVED",
                    pan_verified=True,
                    completed_at=now_utc,
                )
            )
        else:
            k_obj.pan_verified = True
            k_obj.kyc_status = "APPROVED"
            k_obj.kyc_level = "FULL_KYC"
            k_obj.completed_at = now_utc

        # Global One-Customer-One-PAN guard before persisting link
        global_dup = (
            await db.execute(
                select(CustomerIdentityModel).where(
                    and_(
                        CustomerIdentityModel.identity_type == "PAN",
                        CustomerIdentityModel.identity_number == txn_row.identifier_hash,
                        CustomerIdentityModel.is_deleted == False,
                        CustomerIdentityModel.customer_id != c_id,
                    )
                )
            )
        ).scalars().first()
        if global_dup:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="This PAN card is already linked to an existing customer.",
            )

        id_obj = (
            await db.execute(
                select(CustomerIdentityModel).where(
                    and_(CustomerIdentityModel.customer_id == c_id, CustomerIdentityModel.identity_type == "PAN")
                )
            )
        ).scalars().first()
        if not id_obj:
            db.add(
                CustomerIdentityModel(
                    public_id=uuid.uuid4(),
                    tenant_id=target_cust.tenant_id,
                    customer_id=c_id,
                    identity_type="PAN",
                    identity_number=txn_row.identifier_hash,
                    identity_number_masked=txn_row.masked_identifier,
                    name_on_document=resolved_full_name,
                    verification_status="VERIFIED",
                    verified_at=now_utc,
                    is_primary=True,
                )
            )
        else:
            id_obj.identity_number = txn_row.identifier_hash
            id_obj.identity_number_masked = txn_row.masked_identifier
            id_obj.name_on_document = resolved_full_name
            id_obj.verification_status = "VERIFIED"
            id_obj.verified_at = now_utc

        txn_row.verification_status = "VERIFIED"
        txn_row.customer_id = c_id
        txn_row.provider_ref_id = str(cf_res.get("reference_id") or txn_row.provider_ref_id or "")
        if not txn_row.qr_token:
            from app.application.customer_identity_card_service import CustomerIdentityCardService
            txn_row.qr_token = CustomerIdentityCardService.generate_opaque_token()
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(
                status_code=409,
                detail="This PAN card is already linked to an existing customer.",
            )

        return {
            "status": "VERIFIED",
            "verification_method": "PAN",
            "idempotency_key": txn_row.idempotency_key,
            "masked_pan": txn_row.masked_identifier,
            "registered_name": resolved_full_name,
            "pan_type": cf_res.get("type") or "Individual",
            "charge_amount": float(txn_row.charge_amount),
            "debit_txn_id": txn_row.debit_txn_id,
            "provider_ref_id": txn_row.provider_ref_id,
            "qr_token": txn_row.qr_token,
            "customer": {
                "public_id": str(target_cust.public_id),
                "id": str(target_cust.public_id),
                "customer_number": target_cust.customer_number,
                "full_name": target_cust.full_name,
                "mobile_number": target_cust.mobile_number,
                "masked_mobile": mask_mobile(target_cust.mobile_number),
                "kyc_status": target_cust.kyc_status,
                "pan_verified": True,
                "qr_token": txn_row.qr_token,
                "registration_date": (target_cust.registration_date or now_utc).strftime("%d %b %Y"),
            },
            "message": "PAN verified successfully via Cashfree API.",
        }

    @classmethod
    async def _refund_failed_verification(
        cls,
        db: AsyncSession,
        txn_row: CustomerIdentityVerificationTxnModel,
        reason: str,
    ) -> Optional[str]:
        """Refund exact debited amount once on definitive failure; prevents duplicate refunds."""
        if txn_row.refund_txn_id or txn_row.verification_status == "REFUNDED":
            return txn_row.refund_txn_id

        charge = float(txn_row.charge_amount or 0)
        if charge <= 0 or not txn_row.retailer_id or not txn_row.debit_txn_id:
            txn_row.verification_status = "FAILED"
            txn_row.failure_reason = reason
            await db.commit()
            return None

        rev_txn_id = f"REV-{txn_row.debit_txn_id}"
        rev_dto = WalletAdjustmentDTO(
            retailer_id=str(txn_row.retailer_id),
            company_ref_id=txn_row.company_ref_id,
            entry_type="CREDIT",
            amount=charge,
            payout_amount=0.0,
            charge_amount=charge,
            gst_amount=0.0,
            service_name="PAN Verification",
            wallet_type="MAIN",
            user_type="RETAILER",
            txn_id=rev_txn_id,
            ref_id=f"REFUND-{txn_row.provider_ref_id or txn_row.debit_txn_id}",
            narration=f"CR - Customer PAN Verification Refund: ₹{charge:.2f} [Ref: {txn_row.debit_txn_id}]",
        )
        await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, rev_dto)
        txn_row.verification_status = "REFUNDED"
        txn_row.refund_txn_id = rev_txn_id
        txn_row.failure_reason = reason
        await db.commit()
        return rev_txn_id

    @classmethod
    async def reconcile_pan_verification(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        idempotency_key: str,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Reconcile a TIMEOUT_PENDING PAN verification with Cashfree before retaining or refunding."""
        stmt = (
            select(CustomerIdentityVerificationTxnModel)
            .where(CustomerIdentityVerificationTxnModel.idempotency_key == idempotency_key)
            .with_for_update()
        )
        txn_row = (await db.execute(stmt)).scalars().first()
        if not txn_row:
            raise HTTPException(status_code=404, detail="Verification transaction not found for reconciliation.")
        if txn_row.company_ref_id != company_ref_id:
            raise HTTPException(status_code=403, detail="Cross-company reconciliation access denied.")

        if txn_row.verification_status == "VERIFIED":
            return {
                "status": "VERIFIED",
                "idempotency_key": idempotency_key,
                "debit_txn_id": txn_row.debit_txn_id,
                "customer_id": str(txn_row.customer_id) if txn_row.customer_id else None,
            }
        if txn_row.verification_status == "REFUNDED":
            return {
                "status": "REFUNDED",
                "idempotency_key": idempotency_key,
                "refund_txn_id": txn_row.refund_txn_id,
                "failure_reason": txn_row.failure_reason,
            }

        status_res = CashfreeVerificationService.get_pan_verification_status(txn_row.provider_ref_id or idempotency_key)
        outcome = status_res.get("outcome")
        if outcome == "VERIFIED":
            return await cls._finalize_pan_success(
                db=db,
                txn_row=txn_row,
                cf_res=status_res,
                clean_mobile=txn_row.mobile_number,
                first_name=first_name,
                last_name=last_name,
                email=email,
            )
        if outcome == "DEFINITIVE_FAILURE":
            reason = status_res.get("message") or "Reconciliation confirmed PAN failure"
            rev_txn_id = await cls._refund_failed_verification(db, txn_row, reason)
            return {
                "status": "REFUNDED" if rev_txn_id else "FAILED",
                "idempotency_key": idempotency_key,
                "refund_txn_id": rev_txn_id,
                "failure_reason": reason,
            }

        return {
            "status": "TIMEOUT_PENDING",
            "idempotency_key": idempotency_key,
            "message": "Provider status still pending; charge remains held safely.",
        }

    @classmethod
    async def complete_pan_registration(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        mobile_number: str,
        idempotency_key: str,
        email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Step 3 Final Registration: Verifies WhatsApp OTP + Cashfree PAN session, creates customer with verified name, sends non-blocking email."""
        clean_mobile = "".join(filter(str.isdigit, mobile_number or ""))[-10:]
        if len(clean_mobile) != 10:
            raise HTTPException(status_code=400, detail="Valid 10-digit mobile number is required.")

        clean_email = (email or "").strip()
        if clean_email and not EMAIL_REGEX.match(clean_email):
            raise HTTPException(status_code=400, detail="Please enter a valid email address.")

        await cls._ensure_mobile_otp_verified(db, clean_mobile)

        stmt = (
            select(CustomerIdentityVerificationTxnModel)
            .where(CustomerIdentityVerificationTxnModel.idempotency_key == idempotency_key.strip())
            .with_for_update()
        )
        txn_row = (await db.execute(stmt)).scalars().first()
        if not txn_row:
            raise HTTPException(status_code=404, detail="PAN verification session not found.")
        if txn_row.company_ref_id != company_ref_id:
            raise HTTPException(status_code=403, detail="Cross-company verification session reuse is prohibited.")
        if txn_row.mobile_number != clean_mobile:
            raise HTTPException(status_code=400, detail="Verified mobile number does not match the PAN verification session.")
        if txn_row.verification_status != "VERIFIED":
            raise HTTPException(status_code=400, detail="PAN verification must be completed before registration.")

        # Idempotent replay if customer already created for this session
        if txn_row.customer_id:
            existing_cust = (
                await db.execute(select(CustomerModel).where(CustomerModel.public_id == txn_row.customer_id))
            ).scalars().first()
            if existing_cust:
                if not txn_row.qr_token:
                    from app.application.customer_identity_card_service import CustomerIdentityCardService
                    txn_row.qr_token = CustomerIdentityCardService.generate_opaque_token()
                    await db.commit()
                return {
                    "status": "SUCCESS",
                    "qr_token": txn_row.qr_token,
                    "customer": {
                        "public_id": str(existing_cust.public_id),
                        "id": str(existing_cust.public_id),
                        "customer_number": existing_cust.customer_number,
                        "full_name": existing_cust.full_name,
                        "mobile_number": existing_cust.mobile_number,
                        "masked_mobile": mask_mobile(existing_cust.mobile_number),
                        "email": existing_cust.email,
                        "kyc_status": existing_cust.kyc_status,
                        "pan_verified": True,
                        "qr_token": txn_row.qr_token,
                        "registration_date": (existing_cust.registration_date or datetime.now(timezone.utc)).strftime("%d %b %Y"),
                    },
                    "email_status": txn_row.email_status or "SKIPPED",
                    "message": "Customer registration already completed.",
                }

        res = await cls._finalize_pan_success(
            db=db,
            txn_row=txn_row,
            cf_res={"registered_name": txn_row.verified_name, "reference_id": txn_row.provider_ref_id},
            clean_mobile=clean_mobile,
            email=clean_email or None,
        )

        email_status = "SKIPPED"
        if clean_email and txn_row.email_status != "SENT":
            try:
                from app.infrastructure.adapters.email_service import email_service
                from app.core.company_resolver import COMPANY_MAPPINGS, COMPANY_REF_TO_CODE

                comp_code = COMPANY_REF_TO_CODE.get(company_ref_id, "NEAR4YOU")
                comp_meta = COMPANY_MAPPINGS.get(comp_code, COMPANY_MAPPINGS["NEAR4YOU"])
                mail_res = await email_service.send_customer_registration_email(
                    recipient_email=clean_email,
                    customer_name=res["customer"]["full_name"],
                    masked_mobile=mask_mobile(clean_mobile),
                    customer_number=res["customer"]["customer_number"],
                    company_name=comp_meta.get("display_name", "Near4You"),
                    support_email=comp_meta.get("support_email", "support@near4you.store"),
                )
                email_status = mail_res.get("status", "FAILED")
                txn_row.email_status = email_status
                if email_status == "FAILED":
                    txn_row.email_error = mail_res.get("detail")
                await db.commit()
            except Exception as mail_err:
                email_status = "FAILED"
                txn_row.email_status = "FAILED"
                txn_row.email_error = str(mail_err)
                await db.commit()

        res["email_status"] = email_status
        return res
