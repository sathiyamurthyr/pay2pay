"""
Bank Deposit Slip & Credit Management Service.

Implements:
- Admin Company Bank Account CRUD + Enable/Disable + History
- Admin Deposit Debit Charges Configuration + History (zero hardcoded charges)
- Indian Rupees amount-to-words conversion
- Retailer Deposit Slip Creation (Draft / Slip Generated), Edit, and Acknowledgement Upload
- Duplicate UTR prevention within company scope
- Admin Deposit Verification, Edit, Correction Request, Rejection, and Atomic Approval
- Atomic Net-Amount Wallet Credit via WalletBalanceAdjustmentService + Audit Logs + Notifications
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, desc, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.notification_event_service import NotificationEventService
from app.application.wallet_balance_service import (
    WalletAdjustmentDTO,
    WalletBalanceAdjustmentService,
)
from app.infrastructure.db.bank_deposit_models import (
    BankDepositAuditLogModel,
    BankDepositSlipModel,
    CompanyDepositBankHistoryModel,
    CompanyDepositBankModel,
    DepositChargeConfigHistoryModel,
    DepositChargeConfigModel,
)
from app.infrastructure.db.models import CompanyModel, RetailerContactModel, RetailerModel

logger = logging.getLogger("bank_deposit_service")

VALID_MODES = {"CASH", "CHEQUE", "DD", "NEFT", "RTGS", "IMPS"}
VALID_ACCOUNT_TYPES = {"CURRENT", "SAVINGS", "OD", "CC"}
FINALIZED_STATUSES = {"APPROVED", "CREDITED"}
EDITABLE_BY_RETAILER = {"DRAFT", "SLIP_GENERATED", "PENDING_SUBMISSION", "CORRECTION_REQUIRED"}


def _round2(val: Any) -> float:
    return float(Decimal(str(val or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two_digits(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return f"{_TENS[n // 10]} {_ONES[n % 10]}".strip()


def _three_digits(n: int) -> str:
    if n < 100:
        return _two_digits(n)
    rem = n % 100
    prefix = f"{_ONES[n // 100]} Hundred"
    return f"{prefix} {_two_digits(rem)}".strip() if rem else prefix


def amount_to_indian_words(amount: float) -> str:
    """Convert numeric INR amount into Indian numbering words."""
    val = Decimal(str(amount or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if val <= 0:
        return "Rupees Zero Only"
    rupees = int(val)
    paise = int((val - Decimal(rupees)) * 100)

    parts: List[str] = []
    if rupees >= 10_000_000:
        crores = rupees // 10_000_000
        parts.append(f"{amount_to_indian_words_int(crores)} Crore")
        rupees %= 10_000_000
    if rupees >= 100_000:
        lakhs = rupees // 100_000
        parts.append(f"{_two_digits(lakhs)} Lakh")
        rupees %= 100_000
    if rupees >= 1000:
        thousands = rupees // 1000
        parts.append(f"{_two_digits(thousands)} Thousand")
        rupees %= 1000
    if rupees > 0:
        parts.append(_three_digits(rupees))

    rupee_words = " ".join(p for p in parts if p).strip() or "Zero"
    if paise > 0:
        return f"Rupees {rupee_words} and {_two_digits(paise)} Paise Only"
    return f"Rupees {rupee_words} Only"


def amount_to_indian_words_int(n: int) -> str:
    if n < 100:
        return _two_digits(n)
    if n < 1000:
        return _three_digits(n)
    parts: List[str] = []
    if n >= 100_000:
        parts.append(f"{_two_digits(n // 100_000)} Lakh")
        n %= 100_000
    if n >= 1000:
        parts.append(f"{_two_digits(n // 1000)} Thousand")
        n %= 1000
    if n > 0:
        parts.append(_three_digits(n))
    return " ".join(p for p in parts if p).strip()


class BankDepositService:
    """Core business logic for Bank Deposit Slip & Credit Management."""

    _tables_ready: bool = False
    _tables_lock: asyncio.Lock = asyncio.Lock()

    @classmethod
    async def ensure_tables(cls, db: AsyncSession) -> None:
        if cls._tables_ready:
            return
        async with cls._tables_lock:
            if cls._tables_ready:
                return
            try:
                await db.execute(select(CompanyDepositBankModel.company_deposit_bank_ref_id).limit(1))
                await db.execute(select(DepositChargeConfigModel.deposit_charge_config_ref_id).limit(1))
                await db.execute(select(BankDepositSlipModel.bank_deposit_slip_ref_id).limit(1))
                await db.execute(select(BankDepositAuditLogModel.bank_deposit_audit_log_ref_id).limit(1))
                try:
                    dialect_name = db.bind.dialect.name if db.bind is not None else ""
                    if dialect_name == "postgresql":
                        await db.execute(text("ALTER TABLE public.bank_deposit_slip ADD COLUMN IF NOT EXISTS cash_denominations_json TEXT"))
                        await db.commit()
                except Exception:
                    await db.rollback()
                cls._tables_ready = True
            except Exception:
                await db.rollback()
                try:
                    conn = await db.connection()
                    for model in (
                        CompanyDepositBankModel,
                        CompanyDepositBankHistoryModel,
                        DepositChargeConfigModel,
                        DepositChargeConfigHistoryModel,
                        BankDepositSlipModel,
                        BankDepositAuditLogModel,
                    ):
                        await conn.run_sync(lambda sync_conn, m=model: m.__table__.create(sync_conn, checkfirst=True))
                    await db.commit()
                    cls._tables_ready = True
                except Exception:
                    await db.rollback()
                    # Another gunicorn worker created the tables concurrently
                    await db.execute(select(CompanyDepositBankModel.company_deposit_bank_ref_id).limit(1))
                    cls._tables_ready = True

    @staticmethod
    async def _get_company_info(db: AsyncSession, company_ref_id: int) -> Tuple[str, uuid.UUID]:
        comp = (
            await db.execute(
                select(CompanyModel).where(CompanyModel.company_ref_id == company_ref_id, CompanyModel.is_deleted == False)
            )
        ).scalars().first()
        if comp:
            return comp.company_name, comp.tenant_id
        return f"Company #{company_ref_id}", uuid.UUID("547aa7bb-a790-4fe2-bd5b-27214ed176c8")

    # ─── 1. Admin Company Bank Account Management ────────────────────────────────

    @classmethod
    async def list_company_banks(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        only_enabled: bool = False,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables(db)
        stmt = select(CompanyDepositBankModel).where(
            CompanyDepositBankModel.company_ref_id == company_ref_id,
            CompanyDepositBankModel.is_deleted == False,
        )
        if only_enabled:
            stmt = stmt.where(
                CompanyDepositBankModel.is_enabled == True,
                CompanyDepositBankModel.is_active == True,
            )
        stmt = stmt.order_by(CompanyDepositBankModel.is_enabled.desc(), CompanyDepositBankModel.company_deposit_bank_ref_id.desc())
        rows = (await db.execute(stmt)).scalars().all()
        return [cls._serialize_bank(b) for b in rows]

    @classmethod
    async def create_company_bank(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        payload: Dict[str, Any],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        _, tenant_id = await cls._get_company_info(db, company_ref_id)
        acc_type = str(payload.get("account_type") or "CURRENT").strip().upper()
        if acc_type not in VALID_ACCOUNT_TYPES:
            acc_type = "CURRENT"

        bank = CompanyDepositBankModel(
            public_id=uuid.uuid4(),
            tenant_id=tenant_id,
            company_ref_id=company_ref_id,
            bank_name=str(payload["bank_name"]).strip(),
            account_holder_name=str(payload["account_holder_name"]).strip(),
            account_number=str(payload["account_number"]).strip(),
            ifsc_code=str(payload["ifsc_code"]).strip().upper(),
            branch_name=str(payload.get("branch_name") or "").strip() or None,
            account_type=acc_type,
            is_enabled=bool(payload.get("is_enabled", True)),
            is_active=True,
            is_deleted=False,
            created_by=actor_email,
            updated_by=actor_email,
        )
        db.add(bank)
        await db.flush()
        bank.ref_id = bank.company_deposit_bank_ref_id

        hist = CompanyDepositBankHistoryModel(
            company_deposit_bank_ref_id=bank.company_deposit_bank_ref_id,
            company_ref_id=company_ref_id,
            action_type="CREATED",
            changes_json=json.dumps(cls._serialize_bank(bank), default=str),
            actor_email=actor_email,
            remarks="Bank account configured by admin",
        )
        db.add(hist)
        await db.flush()
        hist.ref_id = hist.company_deposit_bank_history_ref_id
        await db.commit()
        await db.refresh(bank)
        return cls._serialize_bank(bank)

    @classmethod
    async def update_company_bank(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        bank_ref_id: int,
        payload: Dict[str, Any],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        bank = (
            await db.execute(
                select(CompanyDepositBankModel).where(
                    CompanyDepositBankModel.company_deposit_bank_ref_id == bank_ref_id,
                    CompanyDepositBankModel.company_ref_id == company_ref_id,
                    CompanyDepositBankModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not bank:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bank account not found")

        changes: Dict[str, Any] = {}
        for field in ("bank_name", "account_holder_name", "account_number", "ifsc_code", "branch_name", "account_type", "is_enabled"):
            if field in payload and payload[field] is not None:
                old_val = getattr(bank, field)
                new_val = payload[field]
                if field == "ifsc_code":
                    new_val = str(new_val).strip().upper()
                elif field == "account_type":
                    new_val = str(new_val).strip().upper()
                    if new_val not in VALID_ACCOUNT_TYPES:
                        new_val = old_val
                elif isinstance(new_val, str):
                    new_val = new_val.strip()
                if old_val != new_val:
                    changes[field] = {"from": old_val, "to": new_val}
                    setattr(bank, field, new_val)

        bank.updated_by = actor_email
        hist = CompanyDepositBankHistoryModel(
            company_deposit_bank_ref_id=bank.company_deposit_bank_ref_id,
            company_ref_id=company_ref_id,
            action_type="UPDATED",
            changes_json=json.dumps(changes, default=str),
            actor_email=actor_email,
            remarks=payload.get("remarks") or "Bank account details updated",
        )
        db.add(hist)
        await db.flush()
        hist.ref_id = hist.company_deposit_bank_history_ref_id
        await db.commit()
        await db.refresh(bank)
        return cls._serialize_bank(bank)

    @classmethod
    async def toggle_company_bank(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        bank_ref_id: int,
        is_enabled: Optional[bool],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        bank = (
            await db.execute(
                select(CompanyDepositBankModel).where(
                    CompanyDepositBankModel.company_deposit_bank_ref_id == bank_ref_id,
                    CompanyDepositBankModel.company_ref_id == company_ref_id,
                    CompanyDepositBankModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not bank:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bank account not found")

        new_state = (not bank.is_enabled) if is_enabled is None else bool(is_enabled)
        bank.is_enabled = new_state
        bank.updated_by = actor_email

        hist = CompanyDepositBankHistoryModel(
            company_deposit_bank_ref_id=bank.company_deposit_bank_ref_id,
            company_ref_id=company_ref_id,
            action_type="ENABLED" if new_state else "DISABLED",
            changes_json=json.dumps({"is_enabled": new_state}),
            actor_email=actor_email,
            remarks=f"Bank account {'enabled' if new_state else 'disabled'} by admin",
        )
        db.add(hist)
        await db.flush()
        hist.ref_id = hist.company_deposit_bank_history_ref_id
        await db.commit()
        await db.refresh(bank)
        return cls._serialize_bank(bank)

    @classmethod
    async def list_bank_history(cls, db: AsyncSession, company_ref_id: int, bank_ref_id: int) -> List[Dict[str, Any]]:
        await cls.ensure_tables(db)
        rows = (
            await db.execute(
                select(CompanyDepositBankHistoryModel)
                .where(
                    CompanyDepositBankHistoryModel.company_ref_id == company_ref_id,
                    CompanyDepositBankHistoryModel.company_deposit_bank_ref_id == bank_ref_id,
                )
                .order_by(CompanyDepositBankHistoryModel.company_deposit_bank_history_ref_id.desc())
            )
        ).scalars().all()
        return [
            {
                "history_ref_id": r.company_deposit_bank_history_ref_id,
                "action_type": r.action_type,
                "changes": json.loads(r.changes_json) if r.changes_json else {},
                "actor_email": r.actor_email,
                "remarks": r.remarks,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    # ─── 2. Admin Deposit Debit Charges Configuration ───────────────────────────

    @classmethod
    async def get_charge_configs(cls, db: AsyncSession, company_ref_id: int) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        configs = (
            await db.execute(
                select(DepositChargeConfigModel)
                .where(
                    DepositChargeConfigModel.company_ref_id == company_ref_id,
                    DepositChargeConfigModel.is_deleted == False,
                )
                .order_by(DepositChargeConfigModel.deposit_charge_config_ref_id.desc())
            )
        ).scalars().all()
        active_cfg = await cls._get_active_charge_config(db, company_ref_id)
        history = (
            await db.execute(
                select(DepositChargeConfigHistoryModel)
                .where(DepositChargeConfigHistoryModel.company_ref_id == company_ref_id)
                .order_by(DepositChargeConfigHistoryModel.deposit_charge_config_history_ref_id.desc())
                .limit(50)
            )
        ).scalars().all()
        return {
            "active_config": cls._serialize_charge_config(active_cfg) if active_cfg else None,
            "configs": [cls._serialize_charge_config(c) for c in configs],
            "history": [
                {
                    "history_ref_id": h.deposit_charge_config_history_ref_id,
                    "config_ref_id": h.deposit_charge_config_ref_id,
                    "action_type": h.action_type,
                    "snapshot": json.loads(h.snapshot_json) if h.snapshot_json else {},
                    "actor_email": h.actor_email,
                    "created_at": h.created_at.isoformat() if h.created_at else None,
                }
                for h in history
            ],
        }

    @classmethod
    async def save_charge_config(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        payload: Dict[str, Any],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        _, tenant_id = await cls._get_company_info(db, company_ref_id)
        eff_date_raw = payload.get("effective_date")
        eff_date = date.fromisoformat(str(eff_date_raw)) if eff_date_raw else date.today()

        config_ref_id = payload.get("config_ref_id")
        if config_ref_id:
            cfg = (
                await db.execute(
                    select(DepositChargeConfigModel).where(
                        DepositChargeConfigModel.deposit_charge_config_ref_id == int(config_ref_id),
                        DepositChargeConfigModel.company_ref_id == company_ref_id,
                        DepositChargeConfigModel.is_deleted == False,
                    )
                )
            ).scalars().first()
            if not cfg:
                raise HTTPException(status_code=404, detail="Charge configuration not found")
            cfg.fixed_charge = _round2(payload.get("fixed_charge", cfg.fixed_charge))
            cfg.percent_charge = float(payload.get("percent_charge", cfg.percent_charge) or 0)
            cfg.min_charge = _round2(payload.get("min_charge", cfg.min_charge))
            cfg.max_charge = _round2(payload.get("max_charge", cfg.max_charge))
            cfg.gst_percent = float(payload.get("gst_percent", cfg.gst_percent) or 0)
            cfg.effective_date = eff_date
            cfg.is_enabled = bool(payload.get("is_enabled", cfg.is_enabled))
            cfg.updated_by = actor_email
            action = "UPDATED"
        else:
            # Disable previous active configs when creating a new enabled config
            if bool(payload.get("is_enabled", True)):
                prev_cfgs = (
                    await db.execute(
                        select(DepositChargeConfigModel).where(
                            DepositChargeConfigModel.company_ref_id == company_ref_id,
                            DepositChargeConfigModel.is_enabled == True,
                            DepositChargeConfigModel.is_deleted == False,
                        )
                    )
                ).scalars().all()
                for pc in prev_cfgs:
                    pc.is_enabled = False
                    pc.updated_by = actor_email

            cfg = DepositChargeConfigModel(
                public_id=uuid.uuid4(),
                tenant_id=tenant_id,
                company_ref_id=company_ref_id,
                fixed_charge=_round2(payload.get("fixed_charge", 0)),
                percent_charge=float(payload.get("percent_charge", 0) or 0),
                min_charge=_round2(payload.get("min_charge", 0)),
                max_charge=_round2(payload.get("max_charge", 0)),
                gst_percent=float(payload.get("gst_percent", 0) or 0),
                effective_date=eff_date,
                is_enabled=bool(payload.get("is_enabled", True)),
                is_active=True,
                is_deleted=False,
                created_by=actor_email,
                updated_by=actor_email,
            )
            db.add(cfg)
            await db.flush()
            cfg.ref_id = cfg.deposit_charge_config_ref_id
            action = "CREATED"

        hist = DepositChargeConfigHistoryModel(
            deposit_charge_config_ref_id=cfg.deposit_charge_config_ref_id,
            company_ref_id=company_ref_id,
            action_type=action,
            snapshot_json=json.dumps(cls._serialize_charge_config(cfg), default=str),
            actor_email=actor_email,
        )
        db.add(hist)
        await db.flush()
        hist.ref_id = hist.deposit_charge_config_history_ref_id
        await db.commit()
        await db.refresh(cfg)
        return cls._serialize_charge_config(cfg)

    @classmethod
    async def toggle_charge_config(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        config_ref_id: int,
        is_enabled: Optional[bool],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        cfg = (
            await db.execute(
                select(DepositChargeConfigModel).where(
                    DepositChargeConfigModel.deposit_charge_config_ref_id == config_ref_id,
                    DepositChargeConfigModel.company_ref_id == company_ref_id,
                    DepositChargeConfigModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not cfg:
            raise HTTPException(status_code=404, detail="Charge configuration not found")

        new_state = (not cfg.is_enabled) if is_enabled is None else bool(is_enabled)
        if new_state:
            others = (
                await db.execute(
                    select(DepositChargeConfigModel).where(
                        DepositChargeConfigModel.company_ref_id == company_ref_id,
                        DepositChargeConfigModel.deposit_charge_config_ref_id != config_ref_id,
                        DepositChargeConfigModel.is_enabled == True,
                        DepositChargeConfigModel.is_deleted == False,
                    )
                )
            ).scalars().all()
            for o in others:
                o.is_enabled = False
                o.updated_by = actor_email

        cfg.is_enabled = new_state
        cfg.updated_by = actor_email
        hist = DepositChargeConfigHistoryModel(
            deposit_charge_config_ref_id=cfg.deposit_charge_config_ref_id,
            company_ref_id=company_ref_id,
            action_type="ENABLED" if new_state else "DISABLED",
            snapshot_json=json.dumps(cls._serialize_charge_config(cfg), default=str),
            actor_email=actor_email,
        )
        db.add(hist)
        await db.flush()
        hist.ref_id = hist.deposit_charge_config_history_ref_id
        await db.commit()
        await db.refresh(cfg)
        return cls._serialize_charge_config(cfg)

    @classmethod
    async def _get_active_charge_config(
        cls, db: AsyncSession, company_ref_id: int
    ) -> Optional[DepositChargeConfigModel]:
        today = date.today()
        return (
            await db.execute(
                select(DepositChargeConfigModel)
                .where(
                    DepositChargeConfigModel.company_ref_id == company_ref_id,
                    DepositChargeConfigModel.is_enabled == True,
                    DepositChargeConfigModel.is_active == True,
                    DepositChargeConfigModel.is_deleted == False,
                    DepositChargeConfigModel.effective_date <= today,
                )
                .order_by(DepositChargeConfigModel.effective_date.desc(), DepositChargeConfigModel.deposit_charge_config_ref_id.desc())
            )
        ).scalars().first()

    @classmethod
    async def calculate_deposit_charges(
        cls, db: AsyncSession, company_ref_id: int, txn_amount: float
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        gross = _round2(txn_amount)
        if gross <= 0:
            return {
                "deposit_amount": 0.0,
                "processing_charge": 0.0,
                "gst_percent": 0.0,
                "gst_amount": 0.0,
                "total_debit_charges": 0.0,
                "net_credit_amount": 0.0,
                "charges_enabled": False,
                "config_ref_id": None,
            }

        cfg = await cls._get_active_charge_config(db, company_ref_id)
        if not cfg:
            return {
                "deposit_amount": gross,
                "processing_charge": 0.0,
                "gst_percent": 0.0,
                "gst_amount": 0.0,
                "total_debit_charges": 0.0,
                "net_credit_amount": gross,
                "charges_enabled": False,
                "config_ref_id": None,
            }

        fixed = float(cfg.fixed_charge or 0)
        pct = float(cfg.percent_charge or 0)
        min_c = float(cfg.min_charge or 0)
        max_c = float(cfg.max_charge or 0)
        gst_pct = float(cfg.gst_percent or 0)

        base_charge = fixed + (gross * pct / 100.0)
        if min_c > 0 and base_charge < min_c:
            base_charge = min_c
        if max_c > 0 and base_charge > max_c:
            base_charge = max_c

        processing_charge = _round2(base_charge)
        gst_amount = _round2(processing_charge * gst_pct / 100.0)
        total_debit = _round2(processing_charge + gst_amount)
        if total_debit > gross:
            total_debit = gross
        net_credit = _round2(max(0.0, gross - total_debit))

        return {
            "deposit_amount": gross,
            "processing_charge": processing_charge,
            "gst_percent": gst_pct,
            "gst_amount": gst_amount,
            "total_debit_charges": total_debit,
            "net_credit_amount": net_credit,
            "charges_enabled": True,
            "config_ref_id": cfg.deposit_charge_config_ref_id,
        }

    # ─── 3. Retailer Deposit Slip Lifecycle ─────────────────────────────────────

    @classmethod
    async def get_retailer_profile_context(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        retailer: RetailerModel,
    ) -> Dict[str, Any]:
        comp = (
            await db.execute(
                select(CompanyModel).where(
                    CompanyModel.company_ref_id == company_ref_id,
                    CompanyModel.is_deleted == False,
                )
            )
        ).scalars().first()
        contact = (
            await db.execute(
                select(RetailerContactModel).where(
                    RetailerContactModel.retailer_id == retailer.public_id,
                    RetailerContactModel.is_deleted == False,
                )
            )
        ).scalars().first()

        ret_ref_id = int(getattr(retailer, "retailer_ref_id", None) or getattr(retailer, "id", 0) or 0)
        retailer_name = (
            getattr(retailer, "store_name", None)
            or getattr(retailer, "legal_name", None)
            or getattr(retailer, "owner_name", None)
            or retailer.retailer_code
        )
        mobile = getattr(contact, "mobile", None) or getattr(retailer, "mobile", None) or ""
        comp_name = comp.company_name if comp else f"Company #{company_ref_id}"
        comp_details_parts = []
        if comp:
            if getattr(comp, "legal_name", None) and comp.legal_name != comp_name:
                comp_details_parts.append(comp.legal_name)
            if getattr(comp, "gst_number", None):
                comp_details_parts.append(f"GST: {comp.gst_number}")
            if getattr(comp, "website", None):
                comp_details_parts.append(comp.website)

        return {
            "company_ref_id": company_ref_id,
            "company_name": comp_name,
            "company_details": " | ".join(comp_details_parts) or comp_name,
            "retailer_ref_id": ret_ref_id,
            "retailer_code": retailer.retailer_code or f"RET-{ret_ref_id}",
            "retailer_name": retailer_name,
            "owner_name": getattr(retailer, "owner_name", None) or retailer_name,
            "registered_mobile": mobile,
        }

    @staticmethod
    def _validate_and_normalize_cash_denominations(
        mode: str, txn_amount: float, raw_denoms: Optional[Dict[str, Any]]
    ) -> Optional[str]:
        if mode != "CASH" or not raw_denoms:
            return None
        note_values = [("500", 500), ("200", 200), ("100", 100), ("50", 50), ("20", 20), ("10", 10)]
        normalized: Dict[str, Any] = {}
        total = 0.0
        for key, face in note_values:
            qty = int(raw_denoms.get(key) or 0)
            if qty < 0:
                raise HTTPException(status_code=400, detail=f"Denomination ₹{key} quantity cannot be negative.")
            normalized[key] = qty
            total += qty * face
        coins = _round2(raw_denoms.get("coins") or 0)
        if coins < 0:
            raise HTTPException(status_code=400, detail="Coins amount cannot be negative.")
        normalized["coins"] = coins
        total = _round2(total + coins)
        if abs(total - _round2(txn_amount)) > 0.01:
            raise HTTPException(
                status_code=400,
                detail=f"Cash denomination total (₹{total:,.2f}) must equal Deposit Amount (₹{txn_amount:,.2f}).",
            )
        normalized["grand_total"] = total
        return json.dumps(normalized)

    @classmethod
    async def create_deposit_slip(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        retailer: RetailerModel,
        payload: Dict[str, Any],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        bank_ref_id = int(payload["company_deposit_bank_ref_id"])
        bank = (
            await db.execute(
                select(CompanyDepositBankModel).where(
                    CompanyDepositBankModel.company_deposit_bank_ref_id == bank_ref_id,
                    CompanyDepositBankModel.company_ref_id == company_ref_id,
                    CompanyDepositBankModel.is_enabled == True,
                    CompanyDepositBankModel.is_active == True,
                    CompanyDepositBankModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not bank:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected company bank account is disabled or unavailable.",
            )

        txn_amount = _round2(payload.get("txn_amount"))
        if txn_amount <= 0:
            raise HTTPException(status_code=400, detail="Deposit amount must be greater than zero.")

        mode = str(payload.get("deposit_mode") or "NEFT").strip().upper()
        if mode not in VALID_MODES:
            raise HTTPException(status_code=400, detail=f"Invalid deposit mode. Allowed: {', '.join(sorted(VALID_MODES))}")

        cheque_utr = str(payload.get("cheque_or_utr_no") or "").strip() or None
        if cheque_utr:
            await cls._ensure_unique_utr(db, company_ref_id, cheque_utr)

        denoms_json = cls._validate_and_normalize_cash_denominations(mode, txn_amount, payload.get("cash_denominations"))
        profile_ctx = await cls.get_retailer_profile_context(db, company_ref_id, retailer)
        _, tenant_id = await cls._get_company_info(db, company_ref_id)
        comp_name = profile_ctx["company_name"]
        dep_date_raw = payload.get("deposit_date")
        dep_date = date.fromisoformat(str(dep_date_raw)) if dep_date_raw else date.today()
        req_status = "DRAFT" if bool(payload.get("is_draft")) else "SLIP_GENERATED"

        calc = await cls.calculate_deposit_charges(db, company_ref_id, txn_amount)
        ret_ref_id = profile_ctx["retailer_ref_id"]
        ret_biz = profile_ctx["retailer_name"]
        dep_ref_no = f"DEP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

        slip = BankDepositSlipModel(
            public_id=uuid.uuid4(),
            tenant_id=tenant_id,
            company_ref_id=company_ref_id,
            retailer_ref_id=ret_ref_id,
            retailer_id=retailer.public_id,
            retailer_code=profile_ctx["retailer_code"],
            retailer_business_name=ret_biz,
            company_name=comp_name,
            deposit_ref_no=dep_ref_no,
            company_deposit_bank_ref_id=bank.company_deposit_bank_ref_id,
            dest_bank_name=bank.bank_name,
            dest_account_holder=bank.account_holder_name,
            dest_account_number=bank.account_number,
            dest_ifsc_code=bank.ifsc_code,
            dest_branch_name=bank.branch_name,
            dest_account_type=bank.account_type,
            source_bank_name=str(payload["source_bank_name"]).strip(),
            depositor_name=str(payload.get("depositor_name") or profile_ctx["owner_name"]).strip(),
            depositor_mobile=profile_ctx["registered_mobile"] or str(payload.get("depositor_mobile") or "").strip() or None,
            deposit_mode=mode,
            cheque_or_utr_no=cheque_utr,
            utr_number=cheque_utr if mode in {"NEFT", "RTGS", "IMPS", "CHEQUE", "DD"} else None,
            cash_denominations_json=denoms_json,
            txn_amount=txn_amount,
            amount_in_words=amount_to_indian_words(txn_amount),
            processing_charge=calc["processing_charge"],
            gst_amount=calc["gst_amount"],
            total_debit_charges=calc["total_debit_charges"],
            net_credit_amount=calc["net_credit_amount"],
            deposit_date=dep_date,
            retailer_remarks=str(payload.get("retailer_remarks") or "").strip() or None,
            txn_status=req_status,
            is_active=True,
            is_deleted=False,
            created_by=actor_email,
            updated_by=actor_email,
        )
        db.add(slip)
        await db.flush()
        slip.ref_id = slip.bank_deposit_slip_ref_id

        await cls._add_audit_log(
            db,
            slip=slip,
            actor_role="RETAILER",
            actor_email=actor_email,
            action="SLIP_CREATED",
            from_status=None,
            to_status=req_status,
            changes={"deposit_ref_no": dep_ref_no, "txn_amount": txn_amount, "dest_bank": bank.bank_name},
            remarks=slip.retailer_remarks,
        )
        await db.commit()
        await db.refresh(slip)
        return cls._serialize_slip(slip)

    @classmethod
    async def update_deposit_slip_by_retailer(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        retailer_ref_id: int,
        slip_ref_id: int,
        payload: Dict[str, Any],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        slip = await cls._get_retailer_slip(db, company_ref_id, retailer_ref_id, slip_ref_id)
        if slip.txn_status not in EDITABLE_BY_RETAILER:
            raise HTTPException(
                status_code=400,
                detail=f"Deposit slip cannot be edited in status '{slip.txn_status}'.",
            )

        changes: Dict[str, Any] = {}
        if payload.get("company_deposit_bank_ref_id") is not None:
            new_bank_id = int(payload["company_deposit_bank_ref_id"])
            if new_bank_id != slip.company_deposit_bank_ref_id:
                bank = (
                    await db.execute(
                        select(CompanyDepositBankModel).where(
                            CompanyDepositBankModel.company_deposit_bank_ref_id == new_bank_id,
                            CompanyDepositBankModel.company_ref_id == company_ref_id,
                            CompanyDepositBankModel.is_enabled == True,
                            CompanyDepositBankModel.is_deleted == False,
                        )
                    )
                ).scalars().first()
                if not bank:
                    raise HTTPException(status_code=400, detail="Selected bank account is disabled or unavailable.")
                changes["dest_bank"] = {"from": slip.dest_bank_name, "to": bank.bank_name}
                slip.company_deposit_bank_ref_id = bank.company_deposit_bank_ref_id
                slip.dest_bank_name = bank.bank_name
                slip.dest_account_holder = bank.account_holder_name
                slip.dest_account_number = bank.account_number
                slip.dest_ifsc_code = bank.ifsc_code
                slip.dest_branch_name = bank.branch_name
                slip.dest_account_type = bank.account_type

        if payload.get("txn_amount") is not None:
            new_amt = _round2(payload["txn_amount"])
            if new_amt <= 0:
                raise HTTPException(status_code=400, detail="Deposit amount must be greater than zero.")
            if float(slip.txn_amount) != new_amt:
                changes["txn_amount"] = {"from": float(slip.txn_amount), "to": new_amt}
                slip.txn_amount = new_amt
                slip.amount_in_words = amount_to_indian_words(new_amt)
                calc = await cls.calculate_deposit_charges(db, company_ref_id, new_amt)
                slip.processing_charge = calc["processing_charge"]
                slip.gst_amount = calc["gst_amount"]
                slip.total_debit_charges = calc["total_debit_charges"]
                slip.net_credit_amount = calc["net_credit_amount"]

        for field in ("source_bank_name", "depositor_name", "depositor_mobile", "retailer_remarks"):
            if field in payload and payload[field] is not None:
                val = str(payload[field]).strip()
                if getattr(slip, field) != val:
                    changes[field] = {"from": getattr(slip, field), "to": val}
                    setattr(slip, field, val)

        if payload.get("deposit_mode"):
            mode = str(payload["deposit_mode"]).strip().upper()
            if mode not in VALID_MODES:
                raise HTTPException(status_code=400, detail="Invalid deposit mode.")
            slip.deposit_mode = mode

        if payload.get("deposit_date"):
            slip.deposit_date = date.fromisoformat(str(payload["deposit_date"]))

        if "cheque_or_utr_no" in payload and payload["cheque_or_utr_no"] is not None:
            utr = str(payload["cheque_or_utr_no"]).strip() or None
            if utr:
                await cls._ensure_unique_utr(db, company_ref_id, utr, exclude_slip_id=slip.bank_deposit_slip_ref_id)
            slip.cheque_or_utr_no = utr
            if slip.deposit_mode in {"NEFT", "RTGS", "IMPS"}:
                slip.utr_number = utr

        from_status = slip.txn_status
        if payload.get("generate_slip") and slip.txn_status == "DRAFT":
            slip.txn_status = "SLIP_GENERATED"
        slip.updated_by = actor_email

        await cls._add_audit_log(
            db,
            slip=slip,
            actor_role="RETAILER",
            actor_email=actor_email,
            action="SLIP_UPDATED",
            from_status=from_status,
            to_status=slip.txn_status,
            changes=changes,
            remarks=payload.get("retailer_remarks"),
        )
        await db.commit()
        await db.refresh(slip)
        return cls._serialize_slip(slip)

    @classmethod
    async def upload_acknowledgement(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        retailer_ref_id: int,
        slip_ref_id: int,
        ack_file_url: str,
        ack_file_name: str,
        ack_file_type: str,
        ack_file_size: int,
        utr_number: Optional[str],
        deposit_date_val: Optional[date],
        deposit_mode: Optional[str],
        deposited_amount: Optional[float],
        remarks: Optional[str],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        slip = await cls._get_retailer_slip(db, company_ref_id, retailer_ref_id, slip_ref_id)
        if slip.txn_status in FINALIZED_STATUSES:
            raise HTTPException(
                status_code=400,
                detail="Deposit is already approved/credited and cannot be modified.",
            )

        clean_utr = (utr_number or "").strip() or None
        if clean_utr:
            await cls._ensure_unique_utr(db, company_ref_id, clean_utr, exclude_slip_id=slip.bank_deposit_slip_ref_id)
            slip.utr_number = clean_utr
            slip.cheque_or_utr_no = clean_utr

        if deposit_mode:
            m = deposit_mode.strip().upper()
            if m not in VALID_MODES:
                raise HTTPException(status_code=400, detail="Invalid payment mode.")
            slip.deposit_mode = m

        if deposit_date_val:
            slip.deposit_date = deposit_date_val

        if deposited_amount is not None and deposited_amount > 0:
            amt = _round2(deposited_amount)
            slip.txn_amount = amt
            slip.amount_in_words = amount_to_indian_words(amt)
            calc = await cls.calculate_deposit_charges(db, company_ref_id, amt)
            slip.processing_charge = calc["processing_charge"]
            slip.gst_amount = calc["gst_amount"]
            slip.total_debit_charges = calc["total_debit_charges"]
            slip.net_credit_amount = calc["net_credit_amount"]

        if remarks is not None:
            slip.retailer_remarks = remarks.strip() or slip.retailer_remarks

        from_status = slip.txn_status
        slip.ack_file_url = ack_file_url
        slip.ack_file_name = ack_file_name
        slip.ack_file_type = ack_file_type
        slip.ack_file_size = ack_file_size
        slip.ack_uploaded_at = datetime.now(timezone.utc)
        slip.txn_status = "SUBMITTED"
        slip.updated_by = actor_email

        await cls._add_audit_log(
            db,
            slip=slip,
            actor_role="RETAILER",
            actor_email=actor_email,
            action="ACK_UPLOADED",
            from_status=from_status,
            to_status="SUBMITTED",
            changes={"ack_file_name": ack_file_name, "utr_number": slip.utr_number},
            remarks=slip.retailer_remarks,
        )
        await db.commit()
        await db.refresh(slip)
        return cls._serialize_slip(slip)

    @classmethod
    async def list_retailer_deposits(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        retailer_ref_id: int,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        conds = [
            BankDepositSlipModel.company_ref_id == company_ref_id,
            BankDepositSlipModel.retailer_ref_id == retailer_ref_id,
            BankDepositSlipModel.is_deleted == False,
        ]
        if status_filter and status_filter.upper() != "ALL":
            conds.append(BankDepositSlipModel.txn_status == status_filter.upper())
        if date_from:
            conds.append(BankDepositSlipModel.deposit_date >= date.fromisoformat(date_from))
        if date_to:
            conds.append(BankDepositSlipModel.deposit_date <= date.fromisoformat(date_to))
        if search:
            q = f"%{search.strip()}%"
            conds.append(
                or_(
                    BankDepositSlipModel.deposit_ref_no.ilike(q),
                    BankDepositSlipModel.utr_number.ilike(q),
                    BankDepositSlipModel.dest_bank_name.ilike(q),
                    BankDepositSlipModel.source_bank_name.ilike(q),
                )
            )

        total = (await db.execute(select(func.count(BankDepositSlipModel.bank_deposit_slip_ref_id)).where(*conds))).scalar() or 0
        rows = (
            await db.execute(
                select(BankDepositSlipModel)
                .where(*conds)
                .order_by(BankDepositSlipModel.bank_deposit_slip_ref_id.desc())
                .offset((page - 1) * limit)
                .limit(limit)
            )
        ).scalars().all()
        return {
            "items": [cls._serialize_slip(r) for r in rows],
            "total": total,
            "page": page,
            "limit": limit,
        }

    @classmethod
    async def get_deposit_detail(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        slip_ref_id: int,
        retailer_ref_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        if retailer_ref_id is not None:
            slip = await cls._get_retailer_slip(db, company_ref_id, retailer_ref_id, slip_ref_id)
        else:
            slip = await cls._get_admin_slip(db, company_ref_id, slip_ref_id)

        logs = (
            await db.execute(
                select(BankDepositAuditLogModel)
                .where(BankDepositAuditLogModel.bank_deposit_slip_ref_id == slip.bank_deposit_slip_ref_id)
                .order_by(BankDepositAuditLogModel.bank_deposit_audit_log_ref_id.desc())
            )
        ).scalars().all()

        # Live charge preview if not yet credited
        charge_preview = (
            {
                "deposit_amount": float(slip.txn_amount),
                "processing_charge": float(slip.processing_charge),
                "gst_amount": float(slip.gst_amount),
                "total_debit_charges": float(slip.total_debit_charges),
                "net_credit_amount": float(slip.net_credit_amount),
            }
            if slip.txn_status in FINALIZED_STATUSES
            else await cls.calculate_deposit_charges(db, company_ref_id, float(slip.txn_amount))
        )

        data = cls._serialize_slip(slip)
        data["charge_preview"] = charge_preview
        data["audit_logs"] = [
            {
                "audit_ref_id": l.bank_deposit_audit_log_ref_id,
                "actor_role": l.actor_role,
                "actor_email": l.actor_email,
                "action": l.action,
                "from_status": l.from_status,
                "to_status": l.to_status,
                "changes": json.loads(l.changes_json) if l.changes_json else {},
                "remarks": l.remarks,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ]
        return data

    # ─── 4. Admin Deposit Verification, Edit, Approval & Wallet Credit ──────────

    @classmethod
    async def list_admin_deposits(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        conds = [
            BankDepositSlipModel.company_ref_id == company_ref_id,
            BankDepositSlipModel.is_deleted == False,
        ]
        if status_filter and status_filter.upper() != "ALL":
            conds.append(BankDepositSlipModel.txn_status == status_filter.upper())
        if date_from:
            conds.append(BankDepositSlipModel.deposit_date >= date.fromisoformat(date_from))
        if date_to:
            conds.append(BankDepositSlipModel.deposit_date <= date.fromisoformat(date_to))
        if search:
            q = f"%{search.strip()}%"
            conds.append(
                or_(
                    BankDepositSlipModel.deposit_ref_no.ilike(q),
                    BankDepositSlipModel.utr_number.ilike(q),
                    BankDepositSlipModel.retailer_code.ilike(q),
                    BankDepositSlipModel.retailer_business_name.ilike(q),
                    BankDepositSlipModel.dest_bank_name.ilike(q),
                )
            )

        total = (await db.execute(select(func.count(BankDepositSlipModel.bank_deposit_slip_ref_id)).where(*conds))).scalar() or 0
        rows = (
            await db.execute(
                select(BankDepositSlipModel)
                .where(*conds)
                .order_by(BankDepositSlipModel.bank_deposit_slip_ref_id.desc())
                .offset((page - 1) * limit)
                .limit(limit)
            )
        ).scalars().all()

        items = []
        for r in rows:
            item = cls._serialize_slip(r)
            if r.txn_status not in FINALIZED_STATUSES:
                item["charge_preview"] = await cls.calculate_deposit_charges(db, company_ref_id, float(r.txn_amount))
            else:
                item["charge_preview"] = {
                    "deposit_amount": float(r.txn_amount),
                    "processing_charge": float(r.processing_charge),
                    "gst_amount": float(r.gst_amount),
                    "total_debit_charges": float(r.total_debit_charges),
                    "net_credit_amount": float(r.net_credit_amount),
                }
            items.append(item)

        return {"items": items, "total": total, "page": page, "limit": limit}

    @classmethod
    async def admin_update_deposit(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        slip_ref_id: int,
        payload: Dict[str, Any],
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        slip = await cls._get_admin_slip(db, company_ref_id, slip_ref_id)
        if slip.txn_status in FINALIZED_STATUSES:
            raise HTTPException(
                status_code=400,
                detail="Approved/credited deposit records are immutable. Use an auditable adjustment/reversal transaction instead.",
            )

        changes: Dict[str, Any] = {}
        if payload.get("txn_amount") is not None:
            new_amt = _round2(payload["txn_amount"])
            if new_amt <= 0:
                raise HTTPException(status_code=400, detail="Amount must be greater than zero.")
            if float(slip.txn_amount) != new_amt:
                changes["txn_amount"] = {"from": float(slip.txn_amount), "to": new_amt}
                slip.txn_amount = new_amt
                slip.amount_in_words = amount_to_indian_words(new_amt)
                calc = await cls.calculate_deposit_charges(db, company_ref_id, new_amt)
                slip.processing_charge = calc["processing_charge"]
                slip.gst_amount = calc["gst_amount"]
                slip.total_debit_charges = calc["total_debit_charges"]
                slip.net_credit_amount = calc["net_credit_amount"]

        if payload.get("utr_number") is not None:
            utr = str(payload["utr_number"]).strip() or None
            if utr:
                await cls._ensure_unique_utr(db, company_ref_id, utr, exclude_slip_id=slip.bank_deposit_slip_ref_id)
            if slip.utr_number != utr:
                changes["utr_number"] = {"from": slip.utr_number, "to": utr}
                slip.utr_number = utr
                slip.cheque_or_utr_no = utr

        for field in ("source_bank_name", "depositor_name", "admin_remarks"):
            if field in payload and payload[field] is not None:
                val = str(payload[field]).strip()
                if getattr(slip, field) != val:
                    changes[field] = {"from": getattr(slip, field), "to": val}
                    setattr(slip, field, val)

        if payload.get("deposit_mode"):
            m = str(payload["deposit_mode"]).strip().upper()
            if m in VALID_MODES and slip.deposit_mode != m:
                changes["deposit_mode"] = {"from": slip.deposit_mode, "to": m}
                slip.deposit_mode = m

        if payload.get("deposit_date"):
            d = date.fromisoformat(str(payload["deposit_date"]))
            if slip.deposit_date != d:
                changes["deposit_date"] = {"from": str(slip.deposit_date), "to": str(d)}
                slip.deposit_date = d

        slip.updated_by = actor_email
        await cls._add_audit_log(
            db,
            slip=slip,
            actor_role="ADMIN",
            actor_email=actor_email,
            action="ADMIN_EDITED",
            from_status=slip.txn_status,
            to_status=slip.txn_status,
            changes=changes,
            remarks=payload.get("admin_remarks"),
        )
        await db.commit()
        await db.refresh(slip)
        return cls._serialize_slip(slip)

    @classmethod
    async def approve_and_credit_deposit(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        slip_ref_id: int,
        admin_remarks: Optional[str],
        actor_email: str,
        actor_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Atomically verifies deposit, calculates charges from active Admin config,
        credits ONLY the net amount to retailer wallet via WalletBalanceAdjustmentService,
        prevents duplicate approvals/credits, and logs audit + notification.
        """
        await cls.ensure_tables(db)
        slip = (
            await db.execute(
                select(BankDepositSlipModel)
                .where(
                    BankDepositSlipModel.bank_deposit_slip_ref_id == slip_ref_id,
                    BankDepositSlipModel.company_ref_id == company_ref_id,
                    BankDepositSlipModel.is_deleted == False,
                )
                .with_for_update()
            )
        ).scalars().first()
        if not slip:
            raise HTTPException(status_code=404, detail="Deposit slip record not found.")

        if slip.txn_status in FINALIZED_STATUSES or slip.wallet_credit_ref:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This deposit has already been approved and credited. Duplicate credit blocked.",
            )

        if not slip.ack_file_url:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot approve deposit without an uploaded bank acknowledgement receipt.",
            )

        calc = await cls.calculate_deposit_charges(db, company_ref_id, float(slip.txn_amount))
        net_credit = calc["net_credit_amount"]
        if net_credit <= 0:
            raise HTTPException(
                status_code=400,
                detail="Calculated net credit amount is zero or negative after debit charges.",
            )

        now_utc = datetime.now(timezone.utc)
        credit_ref = f"DEPCR-{now_utc.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

        adj_dto = WalletAdjustmentDTO(
            user_ref_id=slip.retailer_ref_id,
            user_type_ref_id=2,
            retailer_code=slip.retailer_code,
            user_id=str(slip.retailer_id),
            entry_type="CREDIT",
            amount=net_credit,
            payout_amount=net_credit,
            charge_amount=0.0,
            gst_amount=0.0,
            service_name="BANK_DEPOSIT",
            wallet_type="MAIN",
            user_type="RETAILER",
            txn_id=credit_ref,
            ref_id=slip.utr_number or slip.deposit_ref_no,
            table_ref_id=str(slip.public_id),
            company_ref_id=company_ref_id,
            narration=(
                f"Bank Deposit Approved ({slip.deposit_ref_no}) | Gross: ₹{float(slip.txn_amount):,.2f} | "
                f"Charges: ₹{calc['processing_charge']:,.2f} | GST: ₹{calc['gst_amount']:,.2f} | "
                f"Net Credited: ₹{net_credit:,.2f} [UTR: {slip.utr_number or 'N/A'}]"
            ),
            admin_notes=admin_remarks,
            actor_id=actor_id,
            actor_name=actor_email,
        )

        sp_result = await WalletBalanceAdjustmentService.execute_wallet_balance_update(
            db=db,
            dto=adj_dto,
            actor_user=None,
        )
        if not sp_result.success:
            raise HTTPException(
                status_code=400,
                detail=f"Wallet credit failed [{sp_result.error_code}]: {sp_result.error_message}",
            )

        # Re-fetch after SP commit and finalize slip status atomically
        slip = await cls._get_admin_slip(db, company_ref_id, slip_ref_id)
        from_status = slip.txn_status
        slip.processing_charge = calc["processing_charge"]
        slip.gst_amount = calc["gst_amount"]
        slip.total_debit_charges = calc["total_debit_charges"]
        slip.net_credit_amount = net_credit
        slip.txn_status = "CREDITED"
        slip.wallet_credit_ref = credit_ref
        slip.wallet_txn_id = sp_result.txn_id
        slip.credited_at = now_utc
        slip.approved_by = actor_email
        slip.approved_at = now_utc
        slip.admin_remarks = (admin_remarks or "").strip() or slip.admin_remarks
        slip.updated_by = actor_email

        await cls._add_audit_log(
            db,
            slip=slip,
            actor_role="ADMIN",
            actor_email=actor_email,
            action="APPROVED_AND_CREDITED",
            from_status=from_status,
            to_status="CREDITED",
            changes={
                "gross_amount": float(slip.txn_amount),
                "processing_charge": calc["processing_charge"],
                "gst_amount": calc["gst_amount"],
                "total_debit_charges": calc["total_debit_charges"],
                "net_credit_amount": net_credit,
                "wallet_credit_ref": credit_ref,
                "wallet_txn_id": sp_result.txn_id,
            },
            remarks=slip.admin_remarks,
        )
        await db.commit()
        await db.refresh(slip)

        try:
            await NotificationEventService.notify_topup_status(
                db=db,
                company_ref_id=company_ref_id,
                retailer_id=slip.retailer_id,
                topup_request_id=slip.deposit_ref_no,
                status_str="APPROVED",
                amount=net_credit,
                remarks=f"Net ₹{net_credit:,.2f} credited (Charges ₹{calc['total_debit_charges']:,.2f})",
            )
        except Exception as notif_err:
            logger.warning(f"Bank deposit credit notification notice: {notif_err}")

        return cls._serialize_slip(slip)

    @classmethod
    async def reject_deposit(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        slip_ref_id: int,
        rejection_reason: str,
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        reason = (rejection_reason or "").strip()
        if not reason:
            raise HTTPException(status_code=400, detail="Rejection reason is mandatory.")

        slip = await cls._get_admin_slip(db, company_ref_id, slip_ref_id)
        if slip.txn_status in FINALIZED_STATUSES:
            raise HTTPException(status_code=400, detail="Cannot reject an already approved/credited deposit.")

        from_status = slip.txn_status
        slip.txn_status = "REJECTED"
        slip.rejection_reason = reason
        slip.admin_remarks = reason
        slip.rejected_by = actor_email
        slip.rejected_at = datetime.now(timezone.utc)
        slip.updated_by = actor_email

        await cls._add_audit_log(
            db,
            slip=slip,
            actor_role="ADMIN",
            actor_email=actor_email,
            action="REJECTED",
            from_status=from_status,
            to_status="REJECTED",
            changes={"rejection_reason": reason},
            remarks=reason,
        )
        await db.commit()
        await db.refresh(slip)

        try:
            await NotificationEventService.notify_topup_status(
                db=db,
                company_ref_id=company_ref_id,
                retailer_id=slip.retailer_id,
                topup_request_id=slip.deposit_ref_no,
                status_str="REJECTED",
                amount=float(slip.txn_amount),
                remarks=reason,
            )
        except Exception as notif_err:
            logger.warning(f"Bank deposit rejection notification notice: {notif_err}")

        return cls._serialize_slip(slip)

    @classmethod
    async def request_correction(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        slip_ref_id: int,
        remarks: str,
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        clean_remarks = (remarks or "").strip()
        if not clean_remarks:
            raise HTTPException(status_code=400, detail="Correction instructions/remarks are required.")

        slip = await cls._get_admin_slip(db, company_ref_id, slip_ref_id)
        if slip.txn_status in FINALIZED_STATUSES:
            raise HTTPException(status_code=400, detail="Cannot request correction on an approved/credited deposit.")

        from_status = slip.txn_status
        slip.txn_status = "CORRECTION_REQUIRED"
        slip.admin_remarks = clean_remarks
        slip.updated_by = actor_email

        await cls._add_audit_log(
            db,
            slip=slip,
            actor_role="ADMIN",
            actor_email=actor_email,
            action="CORRECTION_REQUESTED",
            from_status=from_status,
            to_status="CORRECTION_REQUIRED",
            changes={"admin_remarks": clean_remarks},
            remarks=clean_remarks,
        )
        await db.commit()
        await db.refresh(slip)
        return cls._serialize_slip(slip)

    # ─── Helpers ────────────────────────────────────────────────────────────────

    @classmethod
    async def _ensure_unique_utr(
        cls, db: AsyncSession, company_ref_id: int, utr: str, exclude_slip_id: Optional[int] = None
    ) -> None:
        conds = [
            BankDepositSlipModel.company_ref_id == company_ref_id,
            func.upper(BankDepositSlipModel.utr_number) == utr.strip().upper(),
            BankDepositSlipModel.txn_status != "REJECTED",
            BankDepositSlipModel.is_deleted == False,
        ]
        if exclude_slip_id is not None:
            conds.append(BankDepositSlipModel.bank_deposit_slip_ref_id != exclude_slip_id)
        dup = (await db.execute(select(BankDepositSlipModel).where(*conds))).scalars().first()
        if dup:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Duplicate UTR/Reference number '{utr}' already exists on deposit {dup.deposit_ref_no}.",
            )

    @classmethod
    async def _get_retailer_slip(
        cls, db: AsyncSession, company_ref_id: int, retailer_ref_id: int, slip_ref_id: int
    ) -> BankDepositSlipModel:
        slip = (
            await db.execute(
                select(BankDepositSlipModel).where(
                    BankDepositSlipModel.bank_deposit_slip_ref_id == slip_ref_id,
                    BankDepositSlipModel.company_ref_id == company_ref_id,
                    BankDepositSlipModel.retailer_ref_id == retailer_ref_id,
                    BankDepositSlipModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not slip:
            raise HTTPException(status_code=404, detail="Deposit slip not found.")
        return slip

    @classmethod
    async def _get_admin_slip(
        cls, db: AsyncSession, company_ref_id: int, slip_ref_id: int
    ) -> BankDepositSlipModel:
        slip = (
            await db.execute(
                select(BankDepositSlipModel).where(
                    BankDepositSlipModel.bank_deposit_slip_ref_id == slip_ref_id,
                    BankDepositSlipModel.company_ref_id == company_ref_id,
                    BankDepositSlipModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not slip:
            raise HTTPException(status_code=404, detail="Deposit slip not found.")
        return slip

    @classmethod
    async def _add_audit_log(
        cls,
        db: AsyncSession,
        slip: BankDepositSlipModel,
        actor_role: str,
        actor_email: str,
        action: str,
        from_status: Optional[str],
        to_status: Optional[str],
        changes: Optional[Dict[str, Any]] = None,
        remarks: Optional[str] = None,
    ) -> None:
        log = BankDepositAuditLogModel(
            bank_deposit_slip_ref_id=slip.bank_deposit_slip_ref_id,
            company_ref_id=slip.company_ref_id,
            actor_role=actor_role,
            actor_email=actor_email,
            action=action,
            from_status=from_status,
            to_status=to_status,
            changes_json=json.dumps(changes or {}, default=str),
            remarks=remarks,
        )
        db.add(log)
        await db.flush()
        log.ref_id = log.bank_deposit_audit_log_ref_id

    @staticmethod
    def _serialize_bank(b: CompanyDepositBankModel) -> Dict[str, Any]:
        return {
            "bank_ref_id": b.company_deposit_bank_ref_id,
            "ref_id": b.ref_id or b.company_deposit_bank_ref_id,
            "public_id": str(b.public_id),
            "company_ref_id": b.company_ref_id,
            "bank_name": b.bank_name,
            "account_holder_name": b.account_holder_name,
            "account_number": b.account_number,
            "ifsc_code": b.ifsc_code,
            "branch_name": b.branch_name,
            "account_type": b.account_type,
            "is_enabled": b.is_enabled,
            "created_by": b.created_by,
            "updated_by": b.updated_by,
            "created_at": b.created_at.isoformat() if b.created_at else None,
            "updated_at": b.updated_at.isoformat() if b.updated_at else None,
        }

    @staticmethod
    def _serialize_charge_config(c: DepositChargeConfigModel) -> Dict[str, Any]:
        return {
            "config_ref_id": c.deposit_charge_config_ref_id,
            "ref_id": c.ref_id or c.deposit_charge_config_ref_id,
            "public_id": str(c.public_id),
            "company_ref_id": c.company_ref_id,
            "fixed_charge": float(c.fixed_charge or 0),
            "percent_charge": float(c.percent_charge or 0),
            "min_charge": float(c.min_charge or 0),
            "max_charge": float(c.max_charge or 0),
            "gst_percent": float(c.gst_percent or 0),
            "effective_date": c.effective_date.isoformat() if c.effective_date else None,
            "is_enabled": c.is_enabled,
            "created_by": c.created_by,
            "updated_by": c.updated_by,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "updated_at": c.updated_at.isoformat() if c.updated_at else None,
        }

    @staticmethod
    def _serialize_slip(s: BankDepositSlipModel) -> Dict[str, Any]:
        return {
            "slip_ref_id": s.bank_deposit_slip_ref_id,
            "ref_id": s.ref_id or s.bank_deposit_slip_ref_id,
            "public_id": str(s.public_id),
            "company_ref_id": s.company_ref_id,
            "retailer_ref_id": s.retailer_ref_id,
            "retailer_code": s.retailer_code,
            "retailer_business_name": s.retailer_business_name,
            "company_name": s.company_name,
            "deposit_ref_no": s.deposit_ref_no,
            "company_deposit_bank_ref_id": s.company_deposit_bank_ref_id,
            "dest_bank_name": s.dest_bank_name,
            "dest_account_holder": s.dest_account_holder,
            "dest_account_number": s.dest_account_number,
            "dest_ifsc_code": s.dest_ifsc_code,
            "dest_branch_name": s.dest_branch_name,
            "dest_account_type": s.dest_account_type,
            "source_bank_name": s.source_bank_name,
            "depositor_name": s.depositor_name,
            "depositor_mobile": s.depositor_mobile,
            "deposit_mode": s.deposit_mode,
            "cheque_or_utr_no": s.cheque_or_utr_no,
            "utr_number": s.utr_number,
            "cash_denominations": json.loads(s.cash_denominations_json) if getattr(s, "cash_denominations_json", None) else None,
            "txn_amount": float(s.txn_amount or 0),
            "amount_in_words": s.amount_in_words,
            "processing_charge": float(s.processing_charge or 0),
            "gst_amount": float(s.gst_amount or 0),
            "total_debit_charges": float(s.total_debit_charges or 0),
            "net_credit_amount": float(s.net_credit_amount or 0),
            "deposit_date": s.deposit_date.isoformat() if s.deposit_date else None,
            "retailer_remarks": s.retailer_remarks,
            "admin_remarks": s.admin_remarks,
            "rejection_reason": s.rejection_reason,
            "ack_file_url": s.ack_file_url,
            "ack_file_name": s.ack_file_name,
            "ack_file_type": s.ack_file_type,
            "ack_file_size": s.ack_file_size,
            "ack_uploaded_at": s.ack_uploaded_at.isoformat() if s.ack_uploaded_at else None,
            "txn_status": s.txn_status,
            "wallet_credit_ref": s.wallet_credit_ref,
            "wallet_txn_id": s.wallet_txn_id,
            "credited_at": s.credited_at.isoformat() if s.credited_at else None,
            "approved_by": s.approved_by,
            "approved_at": s.approved_at.isoformat() if s.approved_at else None,
            "rejected_by": s.rejected_by,
            "rejected_at": s.rejected_at.isoformat() if s.rejected_at else None,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        }
