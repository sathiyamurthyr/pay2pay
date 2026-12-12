"""
Enterprise MDR & Commercial Charges Management Service & Dynamic Calculation Engine.

CRITICAL BUSINESS RULE:
- Vendor Commercial Charge: Internal vendor cost, audit, and profitability ONLY.
- Near4You Commercial Charge: Retailer-facing commercial charge + applicable GST.
- Final Retailer Debit = txn_amount + n4y_commercial_charge + n4y_gst_amount.
- Vendor Commercial Charge is NEVER debited from the retailer wallet.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.db.bbps_models import (
    BbpsCategoryModel,
    BbpsServiceModel,
    BbpsVendorModel,
    NEAR4YOU_COMPANY_REF_ID,
)
from app.infrastructure.db.commercial_charges_models import (
    CommercialChargeHistoryModel,
    CommercialTransactionSnapshotModel,
    CompanyCommercialChargeModel,
    N4yCommercialChargeModel,
    VendorCommercialChargeModel,
)
from app.infrastructure.db.models import CompanyModel

logger = logging.getLogger("commercial_charges_service")


def _d2(val: Any) -> Decimal:
    return Decimal(str(val or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _compute_single_charge(
    amount: Decimal,
    charge_type: str,
    charge_value: Any,
    min_charge: Any = None,
    max_charge: Any = None,
    fixed_charge: Any = 0.0,
) -> Decimal:
    ctype = (charge_type or "FIXED").strip().upper()
    cval = Decimal(str(charge_value or "0"))
    fval = _d2(fixed_charge)
    if ctype in ("PERCENTAGE", "PERCENT_ONLY"):
        raw = (amount * cval / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    elif ctype == "PERCENT_PLUS_FIXED":
        pct = (amount * cval / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        raw = (pct + fval).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    else:
        raw = _d2(cval) if cval > Decimal("0.00") else fval

    if min_charge is not None:
        min_d = _d2(min_charge)
        if raw < min_d:
            raw = min_d
    if max_charge is not None:
        max_d = _d2(max_charge)
        if max_d > Decimal("0.00") and raw > max_d:
            raw = max_d
    if raw < Decimal("0.00"):
        raw = Decimal("0.00")
    return raw


def _is_effective(cfg: Any, as_of: datetime) -> bool:
    if not getattr(cfg, "is_enabled", False):
        return False
    eff_from = getattr(cfg, "effective_from", None)
    eff_to = getattr(cfg, "effective_to", None)
    if eff_from is not None:
        ef = eff_from if eff_from.tzinfo else eff_from.replace(tzinfo=timezone.utc)
        if as_of < ef:
            return False
    if eff_to is not None:
        et = eff_to if eff_to.tzinfo else eff_to.replace(tzinfo=timezone.utc)
        if as_of > et:
            return False
    return True


INITIAL_EXTRA_CATEGORIES = [
    ("MOBILE_PREPAID", "Mobile Prepaid", "C01", True),
    ("MOBILE_POSTPAID", "Mobile Postpaid", "C02", True),
    ("FASTAG", "FASTag", "C10", False),
    ("INSURANCE", "Insurance", "C11", False),
    ("GOOGLE_PLAY", "Google Play Cards", "C20", False),
]

INITIAL_EXTRA_SERVICES = [
    ("MOBILE_PREPAID", "MOBILE_PREPAID_RECHARGE", "Mobile Prepaid Recharge", True),
    ("MOBILE_POSTPAID", "MOBILE_POSTPAID_BILL", "Mobile Postpaid Bill Payment", True),
    ("FASTAG", "FASTAG_RECHARGE", "FASTag", False),
    ("INSURANCE", "INSURANCE_PREMIUM", "Insurance", False),
    ("GAS", "GAS_PIPELINE", "Gas Pipeline", False),
    ("GOOGLE_PLAY", "GOOGLE_PLAY_CARDS", "Google Play Cards", False),
]

# Section 6: Initial Vendor Commercial Rate Card (internal vendor cost ONLY)
INITIAL_VENDOR_RATE_CARD = {
    "ELECTRICITY_BILL": ("FIXED", 1.50, True, 18.0, "₹1.50 / Tx + GST"),
    "WATER_BILL": ("FIXED", 1.25, True, 18.0, "₹1.25 / Tx + GST"),
    "FASTAG_RECHARGE": ("FIXED", 0.00, False, 0.0, "Nil"),
    "INSURANCE_PREMIUM": ("FIXED", 2.00, False, 0.0, "₹2 / Tx (GST not specified)"),
    "GAS_PIPELINE": ("FIXED", 0.75, True, 18.0, "₹0.75 / Tx + GST"),
    "MOBILE_PREPAID_RECHARGE": ("PERCENTAGE", 0.00, True, 18.0, "Prepaid Recharge Commercial (Editable)"),
    "MOBILE_POSTPAID_BILL": ("PERCENTAGE", 0.30, True, 18.0, "0.30% + GST"),
    "GOOGLE_PLAY_CARDS": ("PERCENTAGE", 1.75, True, 18.0, "1.75% + GST"),
    "CC_BILL_PAY": ("FIXED", 5.00, True, 18.0, "₹5 surcharge + GST"),
}


class CommercialChargesService:
    _tables_ready: bool = False

    @classmethod
    async def ensure_tables_and_seed(cls, db: AsyncSession) -> None:
        if not cls._tables_ready:
            try:
                conn = await db.connection()
                await conn.run_sync(
                    lambda sc: (
                        VendorCommercialChargeModel.__table__.create(sc, checkfirst=True),
                        CompanyCommercialChargeModel.__table__.create(sc, checkfirst=True),
                        N4yCommercialChargeModel.__table__.create(sc, checkfirst=True),
                        CommercialChargeHistoryModel.__table__.create(sc, checkfirst=True),
                        CommercialTransactionSnapshotModel.__table__.create(sc, checkfirst=True),
                    )
                )
                if conn.dialect.name == "postgresql":
                    for ddl in (
                        "ALTER TABLE vendor_commercial_charges ADD COLUMN IF NOT EXISTS fixed_charge NUMERIC(14,4) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE n4y_commercial_charges ADD COLUMN IF NOT EXISTS fixed_charge NUMERIC(14,4) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE commercial_charge_history ALTER COLUMN vendor_ref_id DROP NOT NULL",
                        "ALTER TABLE commercial_transaction_snapshots ADD COLUMN IF NOT EXISTS company_commercial_charge NUMERIC(14,2) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE commercial_transaction_snapshots ADD COLUMN IF NOT EXISTS company_gst_internal NUMERIC(14,2) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE commercial_transaction_snapshots ADD COLUMN IF NOT EXISTS company_charge_config_ref_id BIGINT",
                    ):
                        await conn.execute(text(ddl))
                await db.commit()
                cls._tables_ready = True
            except Exception as exc:
                logger.warning("commercial_charges table creation skipped: %s", exc)
                await db.rollback()

        # Ensure all 8 services exist in bbps_services
        try:
            for code, name, key, active in INITIAL_EXTRA_CATEGORIES:
                existing_cat = (
                    await db.execute(select(BbpsCategoryModel).where(BbpsCategoryModel.category_code == code))
                ).scalars().first()
                if not existing_cat:
                    db.add(BbpsCategoryModel(category_code=code, category_name=name, api_category_key=key, is_active=active))
            await db.flush()

            cat_rows = (await db.execute(select(BbpsCategoryModel))).scalars().all()
            cat_map = {c.category_code: c.bbps_categories_ref_id for c in cat_rows}
            for cat_code, svc_code, svc_name, active in INITIAL_EXTRA_SERVICES:
                cid = cat_map.get(cat_code)
                if not cid:
                    continue
                existing_svc = (
                    await db.execute(select(BbpsServiceModel).where(BbpsServiceModel.service_code == svc_code))
                ).scalars().first()
                if not existing_svc:
                    db.add(BbpsServiceModel(category_ref_id=cid, service_code=svc_code, service_name=svc_name, is_active=active))
            await db.flush()

            # Idempotently seed missing initial Vendor Commercial Rate Card rows per service
            vendor = (
                await db.execute(
                    select(BbpsVendorModel)
                    .where(BbpsVendorModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID)
                    .order_by(BbpsVendorModel.priority.asc())
                )
            ).scalars().first()
            if vendor:
                existing_svc_ids = {
                    int(r[0])
                    for r in (
                        await db.execute(
                            select(VendorCommercialChargeModel.service_ref_id).where(
                                VendorCommercialChargeModel.cmp_ref_id == NEAR4YOU_COMPANY_REF_ID,
                                VendorCommercialChargeModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                            )
                        )
                    ).fetchall()
                }
                svcs = (await db.execute(select(BbpsServiceModel))).scalars().all()
                for svc in svcs:
                    if svc.bbps_services_ref_id in existing_svc_ids:
                        continue
                    spec = INITIAL_VENDOR_RATE_CARD.get(svc.service_code)
                    if not spec:
                        continue
                    ctype, cval, gst_app, gst_r, notes = spec
                    row = VendorCommercialChargeModel(
                        cmp_ref_id=NEAR4YOU_COMPANY_REF_ID,
                        vendor_ref_id=vendor.bbps_vendors_ref_id,
                        service_ref_id=svc.bbps_services_ref_id,
                        charge_type=ctype,
                        charge_value=cval,
                        gst_applicable=gst_app,
                        gst_rate=gst_r,
                        is_enabled=True,
                        notes=notes,
                        created_by="system_seed",
                    )
                    db.add(row)
                    await db.flush()
                    db.add(
                        CommercialChargeHistoryModel(
                            charge_scope="VENDOR",
                            config_ref_id=row.vendor_commercial_charges_ref_id,
                            cmp_ref_id=row.cmp_ref_id,
                            vendor_ref_id=row.vendor_ref_id,
                            service_ref_id=row.service_ref_id,
                            action="SEED",
                            actor_email="system_seed",
                            new_snapshot=cls._serialize_vendor_charge(row),
                        )
                    )
            await db.commit()
        except Exception as exc:
            logger.warning("commercial_charges seed warning: %s", exc)
            await db.rollback()

    @staticmethod
    def _serialize_vendor_charge(r: VendorCommercialChargeModel) -> Dict[str, Any]:
        return {
            "ref_id": r.vendor_commercial_charges_ref_id,
            "vendor_commercial_charges_ref_id": r.vendor_commercial_charges_ref_id,
            "public_id": str(r.public_id),
            "cmp_ref_id": r.cmp_ref_id,
            "vendor_ref_id": r.vendor_ref_id,
            "service_ref_id": r.service_ref_id,
            "charge_type": r.charge_type,
            "charge_value": float(r.charge_value or 0),
            "fixed_charge": float(getattr(r, "fixed_charge", 0) or 0),
            "min_charge": float(r.min_charge) if r.min_charge is not None else None,
            "max_charge": float(r.max_charge) if r.max_charge is not None else None,
            "gst_applicable": bool(r.gst_applicable),
            "gst_rate": float(r.gst_rate or 0),
            "effective_from": r.effective_from.isoformat() if r.effective_from else None,
            "effective_to": r.effective_to.isoformat() if r.effective_to else None,
            "is_enabled": bool(r.is_enabled),
            "notes": r.notes,
            "created_by": r.created_by,
            "updated_by": r.updated_by,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }

    @staticmethod
    def _serialize_n4y_charge(r: N4yCommercialChargeModel) -> Dict[str, Any]:
        return {
            "ref_id": r.n4y_commercial_charges_ref_id,
            "n4y_commercial_charges_ref_id": r.n4y_commercial_charges_ref_id,
            "public_id": str(r.public_id),
            "cmp_ref_id": r.cmp_ref_id,
            "vendor_ref_id": r.vendor_ref_id,
            "service_ref_id": r.service_ref_id,
            "charge_type": r.charge_type,
            "charge_value": float(r.charge_value or 0),
            "fixed_charge": float(getattr(r, "fixed_charge", 0) or 0),
            "min_charge": float(r.min_charge) if r.min_charge is not None else None,
            "max_charge": float(r.max_charge) if r.max_charge is not None else None,
            "gst_applicable": bool(r.gst_applicable),
            "gst_rate": float(r.gst_rate or 0),
            "tax_calc_basis": r.tax_calc_basis,
            "effective_from": r.effective_from.isoformat() if r.effective_from else None,
            "effective_to": r.effective_to.isoformat() if r.effective_to else None,
            "is_enabled": bool(r.is_enabled),
            "notes": r.notes,
            "created_by": r.created_by,
            "updated_by": r.updated_by,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }

    @staticmethod
    def _serialize_company_charge(r: CompanyCommercialChargeModel) -> Dict[str, Any]:
        return {
            "ref_id": r.company_commercial_charges_ref_id,
            "company_commercial_charges_ref_id": r.company_commercial_charges_ref_id,
            "public_id": str(r.public_id),
            "cmp_ref_id": r.cmp_ref_id,
            "service_ref_id": r.service_ref_id,
            "charge_type": r.charge_type,
            "charge_value": float(r.charge_value or 0),
            "fixed_charge": float(getattr(r, "fixed_charge", 0) or 0),
            "min_charge": float(r.min_charge) if r.min_charge is not None else None,
            "max_charge": float(r.max_charge) if r.max_charge is not None else None,
            "gst_applicable": bool(r.gst_applicable),
            "gst_rate": float(r.gst_rate or 0),
            "effective_from": r.effective_from.isoformat() if r.effective_from else None,
            "effective_to": r.effective_to.isoformat() if r.effective_to else None,
            "is_enabled": bool(r.is_enabled),
            "notes": r.notes,
            "created_by": r.created_by,
            "updated_by": r.updated_by,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }

    # ------------------------------------------------------------------
    # Dynamic Commercial Calculation Engine (Section 8, 9, 10)
    # ------------------------------------------------------------------

    @classmethod
    async def calculate(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        vendor_ref_id: int,
        service_ref_id: int,
        txn_amount: Any,
        as_of: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Strict (cmp_ref_id, vendor_ref_id, service_ref_id) lookup — NO cross-company or cross-vendor fallback.
        Retailer Debit = txn_amount + n4y_commercial_charge + n4y_gst_amount (Vendor charge NEVER included).
        """
        await cls.ensure_tables_and_seed(db)
        now = as_of or datetime.now(timezone.utc)
        amount_d = _d2(txn_amount)
        if amount_d <= Decimal("0.00"):
            raise ValueError("Transaction amount must be greater than zero.")

        # Validate references exist when > 0
        v_candidates = (
            await db.execute(
                select(VendorCommercialChargeModel)
                .where(
                    VendorCommercialChargeModel.cmp_ref_id == int(cmp_ref_id),
                    VendorCommercialChargeModel.vendor_ref_id == int(vendor_ref_id),
                    VendorCommercialChargeModel.service_ref_id == int(service_ref_id),
                    VendorCommercialChargeModel.is_enabled == True,
                )
                .order_by(desc(VendorCommercialChargeModel.vendor_commercial_charges_ref_id))
            )
        ).scalars().all()
        v_cfg = next((c for c in v_candidates if _is_effective(c, now)), None)

        n_candidates = (
            await db.execute(
                select(N4yCommercialChargeModel)
                .where(
                    N4yCommercialChargeModel.cmp_ref_id == int(cmp_ref_id),
                    N4yCommercialChargeModel.vendor_ref_id == int(vendor_ref_id),
                    N4yCommercialChargeModel.service_ref_id == int(service_ref_id),
                    N4yCommercialChargeModel.is_enabled == True,
                )
                .order_by(desc(N4yCommercialChargeModel.n4y_commercial_charges_ref_id))
            )
        ).scalars().all()
        n_cfg = next((c for c in n_candidates if _is_effective(c, now)), None)

        c_candidates = (
            await db.execute(
                select(CompanyCommercialChargeModel)
                .where(
                    CompanyCommercialChargeModel.cmp_ref_id == int(cmp_ref_id),
                    CompanyCommercialChargeModel.service_ref_id == int(service_ref_id),
                    CompanyCommercialChargeModel.is_enabled == True,
                )
                .order_by(desc(CompanyCommercialChargeModel.company_commercial_charges_ref_id))
            )
        ).scalars().all()
        c_cfg = next((c for c in c_candidates if _is_effective(c, now)), None)

        # 1. Independent Vendor Commercial Cost
        vendor_charge = Decimal("0.00")
        vendor_gst_internal = Decimal("0.00")
        if v_cfg:
            vendor_charge = _compute_single_charge(
                amount_d, v_cfg.charge_type, v_cfg.charge_value, v_cfg.min_charge, v_cfg.max_charge, getattr(v_cfg, "fixed_charge", 0.0)
            )
            if v_cfg.gst_applicable and Decimal(str(v_cfg.gst_rate or 0)) > 0:
                vendor_gst_internal = (vendor_charge * Decimal(str(v_cfg.gst_rate)) / Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )

        # 2. Independent Company Commercial MDR (Company-level reporting/audit ONLY — NEVER added to retailer debit)
        company_charge = Decimal("0.00")
        company_gst_internal = Decimal("0.00")
        if c_cfg:
            company_charge = _compute_single_charge(
                amount_d, c_cfg.charge_type, c_cfg.charge_value, c_cfg.min_charge, c_cfg.max_charge, getattr(c_cfg, "fixed_charge", 0.0)
            )
            if c_cfg.gst_applicable and Decimal(str(c_cfg.gst_rate or 0)) > 0:
                company_gst_internal = (company_charge * Decimal(str(c_cfg.gst_rate)) / Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )

        # 3. Independent Near4You Commercial Charge (ONLY charge collected from retailer)
        n4y_charge = Decimal("0.00")
        n4y_gst = Decimal("0.00")
        if n_cfg:
            n4y_charge = _compute_single_charge(
                amount_d, n_cfg.charge_type, n_cfg.charge_value, n_cfg.min_charge, n_cfg.max_charge, getattr(n_cfg, "fixed_charge", 0.0)
            )
            if n_cfg.gst_applicable and Decimal(str(n_cfg.gst_rate or 0)) > 0:
                n4y_gst = (n4y_charge * Decimal(str(n_cfg.gst_rate)) / Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )

        # 4. Final Retailer Wallet Debit (Vendor & Company Commercial Charges NEVER included!)
        retailer_debit = (amount_d + n4y_charge + n4y_gst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        # 5. Internal Commercial Margin (GST excluded from profit)
        gross_margin = (n4y_charge - vendor_charge).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        return {
            "txn_amount": float(amount_d),
            "vendor_commercial_charge": float(vendor_charge),
            "vendor_mdr_amount": float(vendor_charge),
            "vendor_gst_internal": float(vendor_gst_internal),
            "company_commercial_charge": float(company_charge),
            "company_mdr_amount": float(company_charge),
            "company_gst_internal": float(company_gst_internal),
            "n4y_commercial_charge": float(n4y_charge),
            "n4y_mdr_amount": float(n4y_charge),
            "n4y_gst_amount": float(n4y_gst),
            "retailer_debit_amount": float(retailer_debit),
            "gross_commercial_margin": float(gross_margin),
            "vendor_charge_config_ref_id": v_cfg.vendor_commercial_charges_ref_id if v_cfg else None,
            "vendor_mdr_config_ref_id": v_cfg.vendor_commercial_charges_ref_id if v_cfg else None,
            "company_charge_config_ref_id": c_cfg.company_commercial_charges_ref_id if c_cfg else None,
            "company_mdr_config_ref_id": c_cfg.company_commercial_charges_ref_id if c_cfg else None,
            "n4y_charge_config_ref_id": n_cfg.n4y_commercial_charges_ref_id if n_cfg else None,
            "n4y_mdr_config_ref_id": n_cfg.n4y_commercial_charges_ref_id if n_cfg else None,
            "has_active_n4y_config": n_cfg is not None,
            "has_active_vendor_config": v_cfg is not None,
            "has_active_company_config": c_cfg is not None,
            "calculation_details": {
                "vendor": {
                    "charge_type": v_cfg.charge_type if v_cfg else None,
                    "charge_value": float(v_cfg.charge_value) if v_cfg else 0.0,
                    "fixed_charge": float(getattr(v_cfg, "fixed_charge", 0.0) or 0.0) if v_cfg else 0.0,
                    "gst_applicable": bool(v_cfg.gst_applicable) if v_cfg else False,
                    "gst_rate": float(v_cfg.gst_rate) if v_cfg else 0.0,
                },
                "company": {
                    "charge_type": c_cfg.charge_type if c_cfg else None,
                    "charge_value": float(c_cfg.charge_value) if c_cfg else 0.0,
                    "fixed_charge": float(getattr(c_cfg, "fixed_charge", 0.0) or 0.0) if c_cfg else 0.0,
                    "gst_applicable": bool(c_cfg.gst_applicable) if c_cfg else False,
                    "gst_rate": float(c_cfg.gst_rate) if c_cfg else 0.0,
                },
                "n4y": {
                    "charge_type": n_cfg.charge_type if n_cfg else None,
                    "charge_value": float(n_cfg.charge_value) if n_cfg else 0.0,
                    "fixed_charge": float(getattr(n_cfg, "fixed_charge", 0.0) or 0.0) if n_cfg else 0.0,
                    "gst_applicable": bool(n_cfg.gst_applicable) if n_cfg else False,
                    "gst_rate": float(n_cfg.gst_rate) if n_cfg else 0.0,
                    "tax_calc_basis": n_cfg.tax_calc_basis if n_cfg else "ON_N4Y_CHARGE",
                },
            },
        }

    # ------------------------------------------------------------------
    # Transaction Snapshot & Audit Recording (Section 13)
    # ------------------------------------------------------------------

    @classmethod
    async def upsert_transaction_snapshot(
        cls,
        db: AsyncSession,
        *,
        txn_reference: str,
        cmp_ref_id: int,
        vendor_ref_id: int,
        service_ref_id: int,
        calc: Dict[str, Any],
        txn_status: str = "FETCHED",
    ) -> CommercialTransactionSnapshotModel:
        await cls.ensure_tables_and_seed(db)
        existing = (
            await db.execute(
                select(CommercialTransactionSnapshotModel).where(
                    CommercialTransactionSnapshotModel.txn_reference == txn_reference.strip()
                )
            )
        ).scalars().first()

        if existing:
            existing.txn_amount = calc["txn_amount"]
            existing.vendor_commercial_charge = calc["vendor_commercial_charge"]
            existing.vendor_gst_internal = calc.get("vendor_gst_internal", 0.0)
            existing.company_commercial_charge = calc.get("company_commercial_charge", 0.0)
            existing.company_gst_internal = calc.get("company_gst_internal", 0.0)
            existing.n4y_commercial_charge = calc["n4y_commercial_charge"]
            existing.n4y_gst_amount = calc["n4y_gst_amount"]
            existing.retailer_debit_amount = calc["retailer_debit_amount"]
            existing.gross_commercial_margin = calc["gross_commercial_margin"]
            existing.vendor_charge_config_ref_id = calc.get("vendor_charge_config_ref_id")
            existing.company_charge_config_ref_id = calc.get("company_charge_config_ref_id")
            existing.n4y_charge_config_ref_id = calc.get("n4y_charge_config_ref_id")
            existing.txn_status = txn_status
            existing.calculation_details = calc.get("calculation_details")
            return existing

        snap = CommercialTransactionSnapshotModel(
            txn_reference=txn_reference.strip(),
            cmp_ref_id=int(cmp_ref_id),
            vendor_ref_id=int(vendor_ref_id),
            service_ref_id=int(service_ref_id),
            txn_amount=calc["txn_amount"],
            vendor_commercial_charge=calc["vendor_commercial_charge"],
            vendor_gst_internal=calc.get("vendor_gst_internal", 0.0),
            company_commercial_charge=calc.get("company_commercial_charge", 0.0),
            company_gst_internal=calc.get("company_gst_internal", 0.0),
            n4y_commercial_charge=calc["n4y_commercial_charge"],
            n4y_gst_amount=calc["n4y_gst_amount"],
            retailer_debit_amount=calc["retailer_debit_amount"],
            gross_commercial_margin=calc["gross_commercial_margin"],
            vendor_charge_config_ref_id=calc.get("vendor_charge_config_ref_id"),
            company_charge_config_ref_id=calc.get("company_charge_config_ref_id"),
            n4y_charge_config_ref_id=calc.get("n4y_charge_config_ref_id"),
            txn_status=txn_status,
            calculation_details=calc.get("calculation_details"),
        )
        db.add(snap)
        return snap

    @classmethod
    async def update_snapshot_status(cls, db: AsyncSession, txn_reference: str, txn_status: str) -> None:
        await cls.ensure_tables_and_seed(db)
        snap = (
            await db.execute(
                select(CommercialTransactionSnapshotModel).where(
                    CommercialTransactionSnapshotModel.txn_reference == txn_reference.strip()
                )
            )
        ).scalars().first()
        if snap:
            snap.txn_status = txn_status

    # ------------------------------------------------------------------
    # Admin CRUD & History
    # ------------------------------------------------------------------

    @classmethod
    async def get_metadata(cls, db: AsyncSession, scoped_cmp_ref_id: Optional[int] = None) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        c_stmt = select(CompanyModel)
        if scoped_cmp_ref_id is not None:
            c_stmt = c_stmt.where(CompanyModel.company_ref_id == int(scoped_cmp_ref_id))
        companies = (await db.execute(c_stmt.order_by(CompanyModel.company_ref_id.asc()))).scalars().all()

        v_stmt = select(BbpsVendorModel)
        if scoped_cmp_ref_id is not None:
            v_stmt = v_stmt.where(BbpsVendorModel.company_ref_id == int(scoped_cmp_ref_id))
        vendors = (await db.execute(v_stmt.order_by(BbpsVendorModel.bbps_vendors_ref_id.asc()))).scalars().all()

        services = (await db.execute(select(BbpsServiceModel).order_by(BbpsServiceModel.bbps_services_ref_id.asc()))).scalars().all()
        return {
            "companies": [{"cmp_ref_id": c.company_ref_id, "company_name": c.company_name} for c in companies],
            "vendors": [
                {
                    "vendor_ref_id": v.bbps_vendors_ref_id,
                    "cmp_ref_id": v.company_ref_id,
                    "vendor_code": v.vendor_code,
                    "vendor_name": v.vendor_name,
                    "is_active": v.is_active,
                }
                for v in vendors
            ],
            "services": [
                {
                    "service_ref_id": s.bbps_services_ref_id,
                    "service_code": s.service_code,
                    "service_name": s.service_name,
                    "is_active": s.is_active,
                }
                for s in services
            ],
        }

    @classmethod
    async def list_vendor_charges(
        cls,
        db: AsyncSession,
        cmp_ref_id: Optional[int] = None,
        vendor_ref_id: Optional[int] = None,
        service_ref_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(VendorCommercialChargeModel)
        if cmp_ref_id is not None:
            stmt = stmt.where(VendorCommercialChargeModel.cmp_ref_id == int(cmp_ref_id))
        if vendor_ref_id is not None:
            stmt = stmt.where(VendorCommercialChargeModel.vendor_ref_id == int(vendor_ref_id))
        if service_ref_id is not None:
            stmt = stmt.where(VendorCommercialChargeModel.service_ref_id == int(service_ref_id))
        rows = (await db.execute(stmt.order_by(VendorCommercialChargeModel.vendor_commercial_charges_ref_id.desc()))).scalars().all()
        return [cls._serialize_vendor_charge(r) for r in rows]

    @classmethod
    async def upsert_vendor_charge(
        cls,
        db: AsyncSession,
        *,
        actor_email: str,
        payload: Dict[str, Any],
        config_ref_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        if config_ref_id is not None:
            row = (
                await db.execute(
                    select(VendorCommercialChargeModel).where(
                        VendorCommercialChargeModel.vendor_commercial_charges_ref_id == int(config_ref_id)
                    )
                )
            ).scalars().first()
            if not row:
                raise LookupError("Vendor commercial charge configuration not found.")
            prev = cls._serialize_vendor_charge(row)
            for k in ("charge_type", "charge_value", "fixed_charge", "min_charge", "max_charge", "gst_applicable", "gst_rate", "effective_from", "effective_to", "is_enabled", "notes"):
                if k in payload:
                    setattr(row, k, payload[k])
            row.updated_by = actor_email
            await db.flush()
            await db.refresh(row)
            db.add(
                CommercialChargeHistoryModel(
                    charge_scope="VENDOR",
                    config_ref_id=row.vendor_commercial_charges_ref_id,
                    cmp_ref_id=row.cmp_ref_id,
                    vendor_ref_id=row.vendor_ref_id,
                    service_ref_id=row.service_ref_id,
                    action="UPDATE",
                    actor_email=actor_email,
                    previous_snapshot=prev,
                    new_snapshot=cls._serialize_vendor_charge(row),
                )
            )
            await db.commit()
            await db.refresh(row)
            return cls._serialize_vendor_charge(row)

        row = VendorCommercialChargeModel(
            cmp_ref_id=int(payload["cmp_ref_id"]),
            vendor_ref_id=int(payload["vendor_ref_id"]),
            service_ref_id=int(payload["service_ref_id"]),
            charge_type=str(payload.get("charge_type") or "FIXED").upper(),
            charge_value=float(payload.get("charge_value") or 0),
            fixed_charge=float(payload.get("fixed_charge") or 0),
            min_charge=payload.get("min_charge"),
            max_charge=payload.get("max_charge"),
            gst_applicable=bool(payload.get("gst_applicable", False)),
            gst_rate=float(payload.get("gst_rate") or 0),
            effective_from=payload.get("effective_from"),
            effective_to=payload.get("effective_to"),
            is_enabled=bool(payload.get("is_enabled", True)),
            notes=payload.get("notes"),
            created_by=actor_email,
            updated_by=actor_email,
        )
        db.add(row)
        await db.flush()
        await db.refresh(row)
        db.add(
            CommercialChargeHistoryModel(
                charge_scope="VENDOR",
                config_ref_id=row.vendor_commercial_charges_ref_id,
                cmp_ref_id=row.cmp_ref_id,
                vendor_ref_id=row.vendor_ref_id,
                service_ref_id=row.service_ref_id,
                action="CREATE",
                actor_email=actor_email,
                new_snapshot=cls._serialize_vendor_charge(row),
            )
        )
        await db.commit()
        await db.refresh(row)
        return cls._serialize_vendor_charge(row)

    @classmethod
    async def list_n4y_charges(
        cls,
        db: AsyncSession,
        cmp_ref_id: Optional[int] = None,
        vendor_ref_id: Optional[int] = None,
        service_ref_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(N4yCommercialChargeModel)
        if cmp_ref_id is not None:
            stmt = stmt.where(N4yCommercialChargeModel.cmp_ref_id == int(cmp_ref_id))
        if vendor_ref_id is not None:
            stmt = stmt.where(N4yCommercialChargeModel.vendor_ref_id == int(vendor_ref_id))
        if service_ref_id is not None:
            stmt = stmt.where(N4yCommercialChargeModel.service_ref_id == int(service_ref_id))
        rows = (await db.execute(stmt.order_by(N4yCommercialChargeModel.n4y_commercial_charges_ref_id.desc()))).scalars().all()
        return [cls._serialize_n4y_charge(r) for r in rows]

    @classmethod
    async def upsert_n4y_charge(
        cls,
        db: AsyncSession,
        *,
        actor_email: str,
        payload: Dict[str, Any],
        config_ref_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        if config_ref_id is not None:
            row = (
                await db.execute(
                    select(N4yCommercialChargeModel).where(
                        N4yCommercialChargeModel.n4y_commercial_charges_ref_id == int(config_ref_id)
                    )
                )
            ).scalars().first()
            if not row:
                raise LookupError("Near4You commercial charge configuration not found.")
            prev = cls._serialize_n4y_charge(row)
            for k in ("charge_type", "charge_value", "fixed_charge", "min_charge", "max_charge", "gst_applicable", "gst_rate", "tax_calc_basis", "effective_from", "effective_to", "is_enabled", "notes"):
                if k in payload:
                    setattr(row, k, payload[k])
            row.updated_by = actor_email
            await db.flush()
            await db.refresh(row)
            db.add(
                CommercialChargeHistoryModel(
                    charge_scope="N4Y",
                    config_ref_id=row.n4y_commercial_charges_ref_id,
                    cmp_ref_id=row.cmp_ref_id,
                    vendor_ref_id=row.vendor_ref_id,
                    service_ref_id=row.service_ref_id,
                    action="UPDATE",
                    actor_email=actor_email,
                    previous_snapshot=prev,
                    new_snapshot=cls._serialize_n4y_charge(row),
                )
            )
            await db.commit()
            await db.refresh(row)
            return cls._serialize_n4y_charge(row)

        row = N4yCommercialChargeModel(
            cmp_ref_id=int(payload["cmp_ref_id"]),
            vendor_ref_id=int(payload["vendor_ref_id"]),
            service_ref_id=int(payload["service_ref_id"]),
            charge_type=str(payload.get("charge_type") or "FIXED").upper(),
            charge_value=float(payload.get("charge_value") or 0),
            fixed_charge=float(payload.get("fixed_charge") or 0),
            min_charge=payload.get("min_charge"),
            max_charge=payload.get("max_charge"),
            gst_applicable=bool(payload.get("gst_applicable", True)),
            gst_rate=float(payload.get("gst_rate") if payload.get("gst_rate") is not None else 18.0),
            tax_calc_basis=str(payload.get("tax_calc_basis") or "ON_N4Y_CHARGE"),
            effective_from=payload.get("effective_from"),
            effective_to=payload.get("effective_to"),
            is_enabled=bool(payload.get("is_enabled", True)),
            notes=payload.get("notes"),
            created_by=actor_email,
            updated_by=actor_email,
        )
        db.add(row)
        await db.flush()
        await db.refresh(row)
        db.add(
            CommercialChargeHistoryModel(
                charge_scope="N4Y",
                config_ref_id=row.n4y_commercial_charges_ref_id,
                cmp_ref_id=row.cmp_ref_id,
                vendor_ref_id=row.vendor_ref_id,
                service_ref_id=row.service_ref_id,
                action="CREATE",
                actor_email=actor_email,
                new_snapshot=cls._serialize_n4y_charge(row),
            )
        )
        await db.commit()
        await db.refresh(row)
        return cls._serialize_n4y_charge(row)

    @classmethod
    async def list_company_charges(
        cls,
        db: AsyncSession,
        cmp_ref_id: Optional[int] = None,
        service_ref_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(CompanyCommercialChargeModel)
        if cmp_ref_id is not None:
            stmt = stmt.where(CompanyCommercialChargeModel.cmp_ref_id == int(cmp_ref_id))
        if service_ref_id is not None:
            stmt = stmt.where(CompanyCommercialChargeModel.service_ref_id == int(service_ref_id))
        rows = (await db.execute(stmt.order_by(CompanyCommercialChargeModel.company_commercial_charges_ref_id.desc()))).scalars().all()
        return [cls._serialize_company_charge(r) for r in rows]

    @classmethod
    async def upsert_company_charge(
        cls,
        db: AsyncSession,
        *,
        actor_email: str,
        payload: Dict[str, Any],
        config_ref_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        if config_ref_id is not None:
            row = (
                await db.execute(
                    select(CompanyCommercialChargeModel).where(
                        CompanyCommercialChargeModel.company_commercial_charges_ref_id == int(config_ref_id)
                    )
                )
            ).scalars().first()
            if not row:
                raise LookupError("Company commercial charge configuration not found.")
            prev = cls._serialize_company_charge(row)
            target_enabled = bool(payload.get("is_enabled", row.is_enabled))
            if target_enabled:
                dup = (
                    await db.execute(
                        select(CompanyCommercialChargeModel).where(
                            CompanyCommercialChargeModel.cmp_ref_id == row.cmp_ref_id,
                            CompanyCommercialChargeModel.service_ref_id == row.service_ref_id,
                            CompanyCommercialChargeModel.is_enabled == True,
                            CompanyCommercialChargeModel.company_commercial_charges_ref_id != row.company_commercial_charges_ref_id,
                        )
                    )
                ).scalars().first()
                if dup:
                    raise ValueError("An active Company MDR configuration already exists for this company and service.")
            for k in ("charge_type", "charge_value", "fixed_charge", "min_charge", "max_charge", "gst_applicable", "gst_rate", "effective_from", "effective_to", "is_enabled", "notes"):
                if k in payload:
                    setattr(row, k, payload[k])
            row.updated_by = actor_email
            await db.flush()
            await db.refresh(row)
            db.add(
                CommercialChargeHistoryModel(
                    charge_scope="COMPANY",
                    config_ref_id=row.company_commercial_charges_ref_id,
                    cmp_ref_id=row.cmp_ref_id,
                    vendor_ref_id=None,
                    service_ref_id=row.service_ref_id,
                    action="UPDATE",
                    actor_email=actor_email,
                    previous_snapshot=prev,
                    new_snapshot=cls._serialize_company_charge(row),
                )
            )
            await db.commit()
            await db.refresh(row)
            return cls._serialize_company_charge(row)

        cmp_ref = int(payload["cmp_ref_id"])
        svc_ref = int(payload["service_ref_id"])
        is_enabled = bool(payload.get("is_enabled", True))
        if is_enabled:
            dup = (
                await db.execute(
                    select(CompanyCommercialChargeModel).where(
                        CompanyCommercialChargeModel.cmp_ref_id == cmp_ref,
                        CompanyCommercialChargeModel.service_ref_id == svc_ref,
                        CompanyCommercialChargeModel.is_enabled == True,
                    )
                )
            ).scalars().first()
            if dup:
                raise ValueError("An active Company MDR configuration already exists for this company and service.")

        row = CompanyCommercialChargeModel(
            cmp_ref_id=cmp_ref,
            service_ref_id=svc_ref,
            charge_type=str(payload.get("charge_type") or "FIXED").upper(),
            charge_value=float(payload.get("charge_value") or 0),
            fixed_charge=float(payload.get("fixed_charge") or 0),
            min_charge=payload.get("min_charge"),
            max_charge=payload.get("max_charge"),
            gst_applicable=bool(payload.get("gst_applicable", False)),
            gst_rate=float(payload.get("gst_rate") or 0),
            effective_from=payload.get("effective_from"),
            effective_to=payload.get("effective_to"),
            is_enabled=is_enabled,
            notes=payload.get("notes"),
            created_by=actor_email,
            updated_by=actor_email,
        )
        db.add(row)
        await db.flush()
        await db.refresh(row)
        db.add(
            CommercialChargeHistoryModel(
                charge_scope="COMPANY",
                config_ref_id=row.company_commercial_charges_ref_id,
                cmp_ref_id=row.cmp_ref_id,
                vendor_ref_id=None,
                service_ref_id=row.service_ref_id,
                action="CREATE",
                actor_email=actor_email,
                new_snapshot=cls._serialize_company_charge(row),
            )
        )
        await db.commit()
        await db.refresh(row)
        return cls._serialize_company_charge(row)

    @classmethod
    async def list_history(
        cls,
        db: AsyncSession,
        cmp_ref_id: Optional[int] = None,
        charge_scope: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(CommercialChargeHistoryModel)
        if cmp_ref_id is not None:
            stmt = stmt.where(CommercialChargeHistoryModel.cmp_ref_id == int(cmp_ref_id))
        if charge_scope:
            stmt = stmt.where(CommercialChargeHistoryModel.charge_scope == charge_scope.upper())
        rows = (await db.execute(stmt.order_by(desc(CommercialChargeHistoryModel.created_at)).limit(limit))).scalars().all()
        return [
            {
                "ref_id": r.commercial_charge_history_ref_id,
                "charge_scope": r.charge_scope,
                "config_ref_id": r.config_ref_id,
                "cmp_ref_id": r.cmp_ref_id,
                "vendor_ref_id": r.vendor_ref_id,
                "service_ref_id": r.service_ref_id,
                "action": r.action,
                "actor_email": r.actor_email,
                "previous_snapshot": r.previous_snapshot,
                "new_snapshot": r.new_snapshot,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Admin Commercial Audit & Profitability Reports (Section 14, 15)
    # ------------------------------------------------------------------

    @classmethod
    async def get_audit_report(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: Optional[int] = None,
        vendor_ref_id: Optional[int] = None,
        service_ref_id: Optional[int] = None,
        txn_reference: Optional[str] = None,
        txn_status: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(CommercialTransactionSnapshotModel)
        if cmp_ref_id is not None:
            stmt = stmt.where(CommercialTransactionSnapshotModel.cmp_ref_id == int(cmp_ref_id))
        if vendor_ref_id is not None:
            stmt = stmt.where(CommercialTransactionSnapshotModel.vendor_ref_id == int(vendor_ref_id))
        if service_ref_id is not None:
            stmt = stmt.where(CommercialTransactionSnapshotModel.service_ref_id == int(service_ref_id))
        if txn_reference:
            stmt = stmt.where(CommercialTransactionSnapshotModel.txn_reference.ilike(f"%{txn_reference.strip()}%"))
        if txn_status and txn_status.upper() != "ALL":
            stmt = stmt.where(CommercialTransactionSnapshotModel.txn_status == txn_status.upper())
        if date_from:
            stmt = stmt.where(CommercialTransactionSnapshotModel.created_at >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
        if date_to:
            stmt = stmt.where(CommercialTransactionSnapshotModel.created_at <= datetime.fromisoformat(f"{date_to}T23:59:59+00:00"))

        rows = (await db.execute(stmt.order_by(desc(CommercialTransactionSnapshotModel.created_at)).limit(limit))).scalars().all()
        return [
            {
                "ref_id": r.commercial_transaction_snapshots_ref_id,
                "txn_reference": r.txn_reference,
                "cmp_ref_id": r.cmp_ref_id,
                "vendor_ref_id": r.vendor_ref_id,
                "service_ref_id": r.service_ref_id,
                "txn_amount": float(r.txn_amount),
                "vendor_commercial_charge": float(r.vendor_commercial_charge),
                "vendor_gst_internal": float(r.vendor_gst_internal),
                "company_commercial_charge": float(getattr(r, "company_commercial_charge", 0.0) or 0.0),
                "company_gst_internal": float(getattr(r, "company_gst_internal", 0.0) or 0.0),
                "n4y_commercial_charge": float(r.n4y_commercial_charge),
                "n4y_gst_amount": float(r.n4y_gst_amount),
                "retailer_debit_amount": float(r.retailer_debit_amount),
                "gross_commercial_margin": float(r.gross_commercial_margin),
                "vendor_charge_config_ref_id": r.vendor_charge_config_ref_id,
                "company_charge_config_ref_id": getattr(r, "company_charge_config_ref_id", None),
                "n4y_charge_config_ref_id": r.n4y_charge_config_ref_id,
                "txn_status": r.txn_status,
                "calculation_details": r.calculation_details,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    @classmethod
    async def get_profitability_report(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: Optional[int] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> Dict[str, Any]:
        items = await cls.get_audit_report(
            db,
            cmp_ref_id=cmp_ref_id,
            txn_status="SUCCESS",
            date_from=date_from,
            date_to=date_to,
            limit=2000,
        )
        totals = {
            "total_volume": len(items),
            "total_txn_amount": 0.0,
            "total_n4y_revenue": 0.0,
            "total_vendor_cost": 0.0,
            "total_company_mdr": 0.0,
            "total_gst": 0.0,
            "total_retailer_debit": 0.0,
            "total_gross_margin": 0.0,
        }
        by_service: Dict[int, Dict[str, Any]] = defaultdict(lambda: {"volume": 0, "txn_amount": 0.0, "n4y_revenue": 0.0, "vendor_cost": 0.0, "gst": 0.0, "gross_margin": 0.0})
        by_vendor: Dict[int, Dict[str, Any]] = defaultdict(lambda: {"volume": 0, "txn_amount": 0.0, "n4y_revenue": 0.0, "vendor_cost": 0.0, "gst": 0.0, "gross_margin": 0.0})
        by_company: Dict[int, Dict[str, Any]] = defaultdict(lambda: {"volume": 0, "txn_amount": 0.0, "n4y_revenue": 0.0, "vendor_cost": 0.0, "gst": 0.0, "gross_margin": 0.0})
        by_day: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"volume": 0, "txn_amount": 0.0, "n4y_revenue": 0.0, "vendor_cost": 0.0, "gst": 0.0, "gross_margin": 0.0})
        by_month: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"volume": 0, "txn_amount": 0.0, "n4y_revenue": 0.0, "vendor_cost": 0.0, "gst": 0.0, "gross_margin": 0.0})

        for it in items:
            totals["total_txn_amount"] += it["txn_amount"]
            totals["total_n4y_revenue"] += it["n4y_commercial_charge"]
            totals["total_vendor_cost"] += it["vendor_commercial_charge"]
            totals["total_company_mdr"] += it.get("company_commercial_charge", 0.0)
            totals["total_gst"] += it["n4y_gst_amount"]
            totals["total_retailer_debit"] += it["retailer_debit_amount"]
            totals["total_gross_margin"] += it["gross_commercial_margin"]

            day_key = (it["created_at"] or "")[:10] or "unknown"
            month_key = day_key[:7] if len(day_key) >= 7 else "unknown"
            for bucket, key in (
                (by_service, it["service_ref_id"]),
                (by_vendor, it["vendor_ref_id"]),
                (by_company, it["cmp_ref_id"]),
                (by_day, day_key),
                (by_month, month_key),
            ):
                b = bucket[key]
                b["volume"] += 1
                b["txn_amount"] = round(b["txn_amount"] + it["txn_amount"], 2)
                b["n4y_revenue"] = round(b["n4y_revenue"] + it["n4y_commercial_charge"], 2)
                b["vendor_cost"] = round(b["vendor_cost"] + it["vendor_commercial_charge"], 2)
                b["gst"] = round(b["gst"] + it["n4y_gst_amount"], 2)
                b["gross_margin"] = round(b["gross_margin"] + it["gross_commercial_margin"], 2)

        return {
            "summary": {k: (v if isinstance(v, int) else round(v, 2)) for k, v in totals.items()},
            "by_service": [{"service_ref_id": k, **v} for k, v in by_service.items()],
            "by_vendor": [{"vendor_ref_id": k, **v} for k, v in by_vendor.items()],
            "by_company": [{"cmp_ref_id": k, **v} for k, v in by_company.items()],
            "daily": [{"date": k, **v} for k, v in sorted(by_day.items())],
            "monthly": [{"month": k, **v} for k, v in sorted(by_month.items())],
        }

    @classmethod
    async def get_mdr_matrix(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        vendor_ref_id: Optional[int] = None,
        service_ref_id: Optional[int] = None,
        service_codes: Optional[List[str]] = None,
        search: Optional[str] = None,
        sample_amount: float = 10000.0,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        v_stmt = select(BbpsVendorModel).where(BbpsVendorModel.company_ref_id == int(cmp_ref_id))
        if vendor_ref_id is not None:
            v_stmt = v_stmt.where(BbpsVendorModel.bbps_vendors_ref_id == int(vendor_ref_id))
        vendors = (await db.execute(v_stmt.order_by(BbpsVendorModel.priority.asc(), BbpsVendorModel.bbps_vendors_ref_id.asc()))).scalars().all()

        s_stmt = select(BbpsServiceModel)
        if service_ref_id is not None:
            s_stmt = s_stmt.where(BbpsServiceModel.bbps_services_ref_id == int(service_ref_id))
        elif service_codes is not None:
            if len(service_codes) > 0:
                s_stmt = s_stmt.where(BbpsServiceModel.service_code.in_(service_codes))
        else:
            s_stmt = s_stmt.where(BbpsServiceModel.service_code == "CC_BILL_PAY")
        services = (await db.execute(s_stmt.order_by(BbpsServiceModel.bbps_services_ref_id.asc()))).scalars().all()

        v_charges = (
            await db.execute(
                select(VendorCommercialChargeModel)
                .where(VendorCommercialChargeModel.cmp_ref_id == int(cmp_ref_id))
                .order_by(desc(VendorCommercialChargeModel.vendor_commercial_charges_ref_id))
            )
        ).scalars().all()
        c_charges = (
            await db.execute(
                select(CompanyCommercialChargeModel)
                .where(CompanyCommercialChargeModel.cmp_ref_id == int(cmp_ref_id))
                .order_by(desc(CompanyCommercialChargeModel.company_commercial_charges_ref_id))
            )
        ).scalars().all()

        v_map: Dict[tuple, VendorCommercialChargeModel] = {}
        for vc in v_charges:
            k = (int(vc.vendor_ref_id), int(vc.service_ref_id))
            if k not in v_map:
                v_map[k] = vc

        c_map: Dict[int, CompanyCommercialChargeModel] = {}
        for cc in c_charges:
            k = int(cc.service_ref_id)
            if k not in c_map:
                c_map[k] = cc

        amt_d = _d2(sample_amount or 10000.0)
        rows: List[Dict[str, Any]] = []
        q = (search or "").strip().lower()
        for v in vendors:
            for s in services:
                svc_display = "CC-Bill-Pay" if s.service_code == "CC_BILL_PAY" else s.service_name
                if q and q not in f"{v.vendor_name} {v.vendor_code} {svc_display} {s.service_code}".lower():
                    continue
                vc = v_map.get((int(v.bbps_vendors_ref_id), int(s.bbps_services_ref_id)))
                cc = c_map.get(int(s.bbps_services_ref_id))

                ctype = (vc.charge_type if vc else (cc.charge_type if cc else "FIXED")).upper()
                if ctype not in ("FIXED", "PERCENTAGE"):
                    ctype = "FIXED"

                v_rate = float(vc.charge_value or 0) if vc else 0.0
                v_gst_rate = float(vc.gst_rate or 0) if (vc and vc.gst_applicable) else 0.0
                v_mdr_amt = _compute_single_charge(amt_d, ctype, v_rate)
                vgst = (v_mdr_amt * Decimal(str(v_gst_rate)) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                vtotal = (v_mdr_amt + vgst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                c_rate = float(cc.charge_value or 0) if cc else 0.0
                c_gst_rate = float(cc.gst_rate or 0) if (cc and cc.gst_applicable) else 0.0
                c_type = (cc.charge_type if cc else ctype).upper()
                c_mdr_amt = _compute_single_charge(amt_d, c_type, c_rate)
                cgst = (c_mdr_amt * Decimal(str(c_gst_rate)) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                ctotal = (c_mdr_amt + cgst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                is_enabled = bool(vc.is_enabled) if vc else (bool(cc.is_enabled) if cc else True)
                rows.append({
                    "row_key": f"{cmp_ref_id}-{v.bbps_vendors_ref_id}-{s.bbps_services_ref_id}",
                    "cmp_ref_id": int(cmp_ref_id),
                    "vendor_ref_id": int(v.bbps_vendors_ref_id),
                    "vendor_code": v.vendor_code,
                    "vendor_name": v.vendor_name,
                    "vendor_active": bool(v.is_active),
                    "service_ref_id": int(s.bbps_services_ref_id),
                    "service_code": s.service_code,
                    "service_name": svc_display,
                    "vendor_config_ref_id": vc.vendor_commercial_charges_ref_id if vc else None,
                    "company_config_ref_id": cc.company_commercial_charges_ref_id if cc else None,
                    "charge_type": ctype,
                    "rate": v_rate,
                    "vgst_rate": v_gst_rate,
                    "vendor_mdr_amount": float(v_mdr_amt),
                    "vgst": float(vgst),
                    "vtotal": float(vtotal),
                    "cmp_mdr": c_rate,
                    "cgst_rate": c_gst_rate,
                    "company_mdr_amount": float(c_mdr_amt),
                    "cgst": float(cgst),
                    "ctotal": float(ctotal),
                    "is_enabled": is_enabled,
                    "sample_amount": float(amt_d),
                })
        return rows

    @classmethod
    async def upsert_mdr_matrix_inline(
        cls,
        db: AsyncSession,
        *,
        actor_email: str,
        cmp_ref_id: int,
        vendor_ref_id: int,
        service_ref_id: int,
        charge_type: str,
        rate: float,
        vgst_rate: float,
        cmp_mdr: float,
        cgst_rate: float,
        is_enabled: bool,
        sample_amount: float = 10000.0,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        v_obj = (
            await db.execute(
                select(BbpsVendorModel).where(
                    BbpsVendorModel.bbps_vendors_ref_id == int(vendor_ref_id),
                    BbpsVendorModel.company_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not v_obj:
            raise LookupError("BBPS vendor not found for this company.")

        s_obj = (
            await db.execute(select(BbpsServiceModel).where(BbpsServiceModel.bbps_services_ref_id == int(service_ref_id)))
        ).scalars().first()
        if not s_obj:
            raise LookupError("BBPS service not found.")

        ctype = charge_type.strip().upper()
        if ctype not in ("FIXED", "PERCENTAGE"):
            raise ValueError("Type must be FIXED or PERCENTAGE.")
        if rate < 0 or vgst_rate < 0 or cmp_mdr < 0 or cgst_rate < 0:
            raise ValueError("Rates and GST percentages must be non-negative.")

        existing_vc = (
            await db.execute(
                select(VendorCommercialChargeModel)
                .where(
                    VendorCommercialChargeModel.cmp_ref_id == int(cmp_ref_id),
                    VendorCommercialChargeModel.vendor_ref_id == int(vendor_ref_id),
                    VendorCommercialChargeModel.service_ref_id == int(service_ref_id),
                )
                .order_by(desc(VendorCommercialChargeModel.vendor_commercial_charges_ref_id))
            )
        ).scalars().first()

        await cls.upsert_vendor_charge(
            db,
            actor_email=actor_email,
            config_ref_id=existing_vc.vendor_commercial_charges_ref_id if existing_vc else None,
            payload={
                "cmp_ref_id": int(cmp_ref_id),
                "vendor_ref_id": int(vendor_ref_id),
                "service_ref_id": int(service_ref_id),
                "charge_type": ctype,
                "charge_value": float(rate),
                "fixed_charge": 0.0,
                "gst_applicable": float(vgst_rate) > 0,
                "gst_rate": float(vgst_rate),
                "is_enabled": bool(is_enabled),
            },
        )

        existing_cc = (
            await db.execute(
                select(CompanyCommercialChargeModel)
                .where(
                    CompanyCommercialChargeModel.cmp_ref_id == int(cmp_ref_id),
                    CompanyCommercialChargeModel.service_ref_id == int(service_ref_id),
                )
                .order_by(desc(CompanyCommercialChargeModel.company_commercial_charges_ref_id))
            )
        ).scalars().first()

        await cls.upsert_company_charge(
            db,
            actor_email=actor_email,
            config_ref_id=existing_cc.company_commercial_charges_ref_id if existing_cc else None,
            payload={
                "cmp_ref_id": int(cmp_ref_id),
                "service_ref_id": int(service_ref_id),
                "charge_type": ctype,
                "charge_value": float(cmp_mdr),
                "fixed_charge": 0.0,
                "gst_applicable": float(cgst_rate) > 0,
                "gst_rate": float(cgst_rate),
                "is_enabled": bool(is_enabled),
            },
        )

        rows = await cls.get_mdr_matrix(
            db,
            cmp_ref_id=int(cmp_ref_id),
            vendor_ref_id=int(vendor_ref_id),
            service_ref_id=int(service_ref_id),
            sample_amount=sample_amount,
        )
        return rows[0]


commercial_charges_service = CommercialChargesService()
commercial_calculation_engine = CommercialChargesService
