"""
Unified Enterprise BBPS Transaction Engine.
Single source of truth (`bbps_transactions`) for all BBPS categories & services.
Phase 1 enables Credit Card Bill Payment exclusively for Near4You (`company_ref_id = 1`).
Reuses `WalletBalanceAdjustmentService` (`public.wallet_balance_update` SP) for CR/DR & reversals.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import delete, desc, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.wallet_balance_service import (
    WalletAdjustmentDTO,
    WalletBalanceAdjustmentService,
)
from app.application.service_test_mode import (
    ServiceTestModeGuard,
    ServiceTestWalletEngine,
    is_authorized_test_controller,
)
from app.infrastructure.db.bbps_models import (
    BbpsBillFetchHistoryModel,
    BbpsBillerMasterModel,
    BbpsCategoryModel,
    BbpsChargeConfigModel,
    BbpsPaymentRequestHistoryModel,
    BbpsReversalHistoryModel,
    BbpsServiceModel,
    BbpsStatusCheckHistoryModel,
    BbpsTransactionAuditLogModel,
    BbpsTransactionModel,
    BbpsVendorModel,
    BbpsVendorServiceMappingModel,
    DEFAULT_TENANT_ID,
    NEAR4YOU_COMPANY_REF_ID,
)

logger = logging.getLogger("bbps_service")

DEFAULT_CATEGORIES = [
    ("CREDIT_CARD", "Credit Card", "C15", True),
    ("MOBILE_PREPAID", "Mobile Prepaid", "C01", False),
    ("MOBILE_POSTPAID", "Mobile Postpaid", "C02", False),
    ("ELECTRICITY", "Electricity", "C04", False),
    ("GAS", "Gas", "C05", False),
    ("WATER", "Water", "C06", False),
]

DEFAULT_SERVICES = [
    ("CREDIT_CARD", "CC_BILL_PAY", "Credit Card Bill Payment", True),
    ("MOBILE_PREPAID", "MOBILE_PREPAID_RECHARGE", "Mobile Prepaid Recharge", False),
    ("MOBILE_POSTPAID", "MOBILE_POSTPAID_BILL", "Mobile Postpaid Bill Payment", False),
    ("ELECTRICITY", "ELECTRICITY_BILL", "Electricity Bill Payment", False),
    ("GAS", "GAS_BILL", "Gas Bill Payment", False),
    ("WATER", "WATER_BILL", "Water Bill Payment", False),
]


def _d2(val: Any) -> Decimal:
    return Decimal(str(val or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def mask_identifier(val: str) -> str:
    raw = (val or "").strip().upper().replace(" ", "")
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(raw) >= 12 and raw[0].isdigit() and "X" in raw and len(digits) >= 5:
        return f"{raw[0]}{'X' * (len(raw) - 5)}{digits[-4:]}"
    if len(digits) >= 6:
        return f"{digits[0]}{'X' * (len(digits) - 5)}{digits[-4:]}"
    if len(digits) == 4:
        return f"XXXX XXXX XXXX {digits}"
    if len(digits) < 4:
        return "XXXX"
    return f"XXXX XXXX XXXX {digits[-4:]}"


def mask_mobile(mobile: str) -> str:
    digits = "".join(ch for ch in (mobile or "") if ch.isdigit())
    if len(digits) <= 4:
        return "XXXXXX"
    return f"{'X' * (len(digits) - 4)}{digits[-4:]}"


def mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}...{s[-4:]}"


class BbpsUnifiedService:
    _tables_ready: bool = False

    @classmethod
    async def ensure_tables_and_seed(cls, db: AsyncSession) -> None:
        if cls._tables_ready:
            return
        try:
            conn = await db.connection()
            await conn.run_sync(
                lambda sc: (
                    BbpsVendorModel.__table__.create(sc, checkfirst=True),
                    BbpsCategoryModel.__table__.create(sc, checkfirst=True),
                    BbpsServiceModel.__table__.create(sc, checkfirst=True),
                    BbpsBillerMasterModel.__table__.create(sc, checkfirst=True),
                    BbpsVendorServiceMappingModel.__table__.create(sc, checkfirst=True),
                    BbpsChargeConfigModel.__table__.create(sc, checkfirst=True),
                    BbpsTransactionModel.__table__.create(sc, checkfirst=True),
                    BbpsBillFetchHistoryModel.__table__.create(sc, checkfirst=True),
                    BbpsPaymentRequestHistoryModel.__table__.create(sc, checkfirst=True),
                    BbpsStatusCheckHistoryModel.__table__.create(sc, checkfirst=True),
                    BbpsReversalHistoryModel.__table__.create(sc, checkfirst=True),
                    BbpsTransactionAuditLogModel.__table__.create(sc, checkfirst=True),
                )
            )
            await db.commit()
        except Exception as exc:
            await db.rollback()
            logger.warning(f"[BbpsUnifiedService] table create note: {exc}")

        await cls._seed_masters(db)
        await cls.migrate_legacy_cc_tables(db)
        cls._tables_ready = True

    @classmethod
    async def _seed_masters(cls, db: AsyncSession) -> None:
        cat_map: Dict[str, int] = {}
        for code, name, api_key, active in DEFAULT_CATEGORIES:
            existing = (
                await db.execute(select(BbpsCategoryModel).where(BbpsCategoryModel.category_code == code))
            ).scalars().first()
            if not existing:
                existing = BbpsCategoryModel(
                    category_code=code, category_name=name, api_category_key=api_key, is_active=active
                )
                db.add(existing)
                await db.flush()
            cat_map[code] = existing.bbps_categories_ref_id

        for cat_code, svc_code, svc_name, active in DEFAULT_SERVICES:
            existing_s = (
                await db.execute(select(BbpsServiceModel).where(BbpsServiceModel.service_code == svc_code))
            ).scalars().first()
            if not existing_s:
                db.add(
                    BbpsServiceModel(
                        category_ref_id=cat_map[cat_code],
                        service_code=svc_code,
                        service_name=svc_name,
                        is_active=active,
                    )
                )
        await db.commit()

    @classmethod
    async def migrate_legacy_cc_tables(cls, db: AsyncSession) -> None:
        """
        Idempotently migrates any historical records from `bbps_vendor_config`,
        `bbps_cc_service_config`, `bbps_cc_biller_cache`, and `bbps_cc_transactions`
        into the unified BBPS tables while preserving all historical data.
        """
        try:
            cat = (
                await db.execute(select(BbpsCategoryModel).where(BbpsCategoryModel.category_code == "CREDIT_CARD"))
            ).scalars().first()
            svc = (
                await db.execute(select(BbpsServiceModel).where(BbpsServiceModel.service_code == "CC_BILL_PAY"))
            ).scalars().first()
            if not cat or not svc:
                return

            # 1. Migrate legacy vendors
            try:
                old_vendors = (await db.execute(text(
                    "SELECT company_ref_id, vendor_code, vendor_name, base_url, authorised_key, token_key, priority, is_active, created_by, updated_by FROM bbps_vendor_config"
                ))).fetchall()
                for ov in old_vendors:
                    exists_v = (await db.execute(select(BbpsVendorModel).where(
                        BbpsVendorModel.company_ref_id == ov[0], BbpsVendorModel.vendor_code == ov[1]
                    ))).scalars().first()
                    if not exists_v:
                        nv = BbpsVendorModel(
                            company_ref_id=ov[0], vendor_code=ov[1], vendor_name=ov[2],
                            base_url=ov[3], authorised_key=ov[4], token_key=ov[5],
                            priority=ov[6], is_active=bool(ov[7]), created_by=ov[8], updated_by=ov[9],
                        )
                        db.add(nv)
                        await db.flush()
                        db.add(BbpsVendorServiceMappingModel(
                            company_ref_id=ov[0], vendor_ref_id=nv.bbps_vendors_ref_id,
                            category_ref_id=cat.bbps_categories_ref_id, service_ref_id=svc.bbps_services_ref_id,
                            priority=ov[6], is_enabled=bool(ov[7]), updated_by=ov[9],
                        ))
                await db.commit()
            except Exception:
                await db.rollback()

            # 2. Migrate legacy charge config
            try:
                old_cfgs = (await db.execute(text(
                    "SELECT company_ref_id, is_enabled, active_vendor_code, mdr_percent, fixed_charge, gst_percent, calc_method, updated_by FROM bbps_cc_service_config"
                ))).fetchall()
                for oc in old_cfgs:
                    exists_c = (await db.execute(select(BbpsChargeConfigModel).where(
                        BbpsChargeConfigModel.company_ref_id == oc[0],
                        BbpsChargeConfigModel.category_ref_id == cat.bbps_categories_ref_id,
                        BbpsChargeConfigModel.service_ref_id == svc.bbps_services_ref_id,
                    ))).scalars().first()
                    if not exists_c:
                        v_ref = None
                        if oc[2]:
                            vr = (await db.execute(select(BbpsVendorModel).where(
                                BbpsVendorModel.company_ref_id == oc[0], BbpsVendorModel.vendor_code == oc[2]
                            ))).scalars().first()
                            v_ref = vr.bbps_vendors_ref_id if vr else None
                        db.add(BbpsChargeConfigModel(
                            company_ref_id=oc[0], category_ref_id=cat.bbps_categories_ref_id,
                            service_ref_id=svc.bbps_services_ref_id, vendor_ref_id=v_ref,
                            is_enabled=bool(oc[1]), mdr_percent=float(oc[3]), fixed_charge=float(oc[4]),
                            gst_percent=float(oc[5]), calc_method=oc[6], updated_by=oc[7],
                        ))
                await db.commit()
            except Exception:
                await db.rollback()

            # 3. Migrate legacy biller cache
            try:
                old_billers = (await db.execute(text(
                    "SELECT company_ref_id, vendor_code, biller_id, biller_name, icon_url, raw_biller_json FROM bbps_cc_biller_cache"
                ))).fetchall()
                for ob in old_billers:
                    vr = (await db.execute(select(BbpsVendorModel).where(
                        BbpsVendorModel.company_ref_id == ob[0], BbpsVendorModel.vendor_code == ob[1]
                    ))).scalars().first()
                    if not vr:
                        continue
                    exists_b = (await db.execute(select(BbpsBillerMasterModel).where(
                        BbpsBillerMasterModel.company_ref_id == ob[0],
                        BbpsBillerMasterModel.vendor_ref_id == vr.bbps_vendors_ref_id,
                        BbpsBillerMasterModel.service_ref_id == svc.bbps_services_ref_id,
                        BbpsBillerMasterModel.biller_id == ob[2],
                    ))).scalars().first()
                    if not exists_b:
                        db.add(BbpsBillerMasterModel(
                            company_ref_id=ob[0], vendor_ref_id=vr.bbps_vendors_ref_id,
                            category_ref_id=cat.bbps_categories_ref_id, service_ref_id=svc.bbps_services_ref_id,
                            biller_id=ob[2], biller_name=ob[3], icon_url=ob[4], raw_biller_json=ob[5],
                        ))
                await db.commit()
            except Exception:
                await db.rollback()

            # 4. Migrate legacy bbps_cc_transactions -> bbps_transactions
            try:
                old_txns = (await db.execute(text(
                    "SELECT order_id, company_ref_id, tenant_id, retailer_id, retailer_ref_id, retailer_code, retailer_name, "
                    "vendor_code, biller_id, biller_name, masked_card_number, masked_mobile, customer_name, fetch_ref_id, "
                    "bill_number, bill_date, due_date, bill_period, outstanding_amount, min_amount_due, "
                    "min_permissible_amount, max_permissible_amount, bill_amount, service_charge, gst_amount, total_debit, "
                    "mdr_config_snapshot, wallet_debit_txn_id, wallet_debit_status, wallet_balance_before, wallet_balance_after, "
                    "reversal_txn_id, reversal_status, reversal_amount, bbps_operator_id, bbps_txn_id, bbps_status, status_message "
                    "FROM bbps_cc_transactions"
                ))).fetchall()
                for ot in old_txns:
                    exists_t = (await db.execute(select(BbpsTransactionModel).where(BbpsTransactionModel.order_id == ot[0]))).scalars().first()
                    if exists_t:
                        continue
                    vr = (await db.execute(select(BbpsVendorModel).where(
                        BbpsVendorModel.company_ref_id == ot[1], BbpsVendorModel.vendor_code == ot[7]
                    ))).scalars().first()
                    br = (await db.execute(select(BbpsBillerMasterModel).where(
                        BbpsBillerMasterModel.company_ref_id == ot[1], BbpsBillerMasterModel.biller_id == ot[8]
                    ))).scalars().first()
                    db.add(BbpsTransactionModel(
                        order_id=ot[0], company_ref_id=ot[1], tenant_id=ot[2],
                        user_ref_id=int(ot[4] or 0), user_type_ref_id=2,
                        vendor_ref_id=vr.bbps_vendors_ref_id if vr else 1,
                        category_ref_id=cat.bbps_categories_ref_id,
                        service_ref_id=svc.bbps_services_ref_id,
                        biller_ref_id=br.bbps_biller_master_ref_id if br else 1,
                        user_uuid=ot[3], user_code=ot[5], user_name=ot[6],
                        vendor_code=ot[7], category_name=cat.category_name, service_name=svc.service_name,
                        biller_id=ot[8], biller_name=ot[9], masked_identifier=ot[10], masked_mobile=ot[11],
                        customer_name=ot[12], fetch_ref_id=ot[13], bill_number=ot[14], bill_date=ot[15],
                        due_date=ot[16], bill_period=ot[17], outstanding_amount=ot[18], min_amount_due=ot[19],
                        min_permissible_amount=ot[20], max_permissible_amount=ot[21], bill_amount=ot[22],
                        service_charge=ot[23], gst_amount=ot[24], total_debit=ot[25], mdr_config_snapshot=ot[26],
                        wallet_debit_txn_id=ot[27], wallet_debit_status=ot[28], wallet_balance_before=ot[29],
                        wallet_balance_after=ot[30], reversal_txn_id=ot[31], reversal_status=ot[32],
                        reversal_amount=ot[33], bbps_operator_id=ot[34], bbps_txn_id=ot[35],
                        bbps_status=ot[36], status_message=ot[37],
                    ))
                await db.commit()
            except Exception:
                await db.rollback()
        except Exception as exc:
            await db.rollback()
            logger.warning(f"[BbpsUnifiedService] migrate_legacy_cc_tables note: {exc}")

    # ------------------------------------------------------------------
    # Resolution Helpers (Category, Service, Vendor, Charge Config)
    # ------------------------------------------------------------------

    @classmethod
    async def resolve_category_and_service(
        cls, db: AsyncSession, category_code: str = "CREDIT_CARD", service_code: str = "CC_BILL_PAY"
    ) -> Tuple[BbpsCategoryModel, BbpsServiceModel]:
        await cls.ensure_tables_and_seed(db)
        cat = (
            await db.execute(select(BbpsCategoryModel).where(BbpsCategoryModel.category_code == category_code))
        ).scalars().first()
        svc = (
            await db.execute(select(BbpsServiceModel).where(BbpsServiceModel.service_code == service_code))
        ).scalars().first()
        if not cat or not svc:
            raise LookupError(f"BBPS category/service {category_code}/{service_code} not configured.")
        if not cat.is_active or not svc.is_active:
            raise PermissionError(f"BBPS service '{svc.service_name}' is not activated.")
        return cat, svc

    @classmethod
    async def resolve_active_vendor(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        category_ref_id: int,
        service_ref_id: int,
        biller_ref_id: Optional[int] = None,
    ) -> BbpsVendorModel:
        await cls.ensure_tables_and_seed(db)
        cfg = (
            await db.execute(
                select(BbpsChargeConfigModel).where(
                    BbpsChargeConfigModel.company_ref_id == company_ref_id,
                    BbpsChargeConfigModel.category_ref_id == category_ref_id,
                    BbpsChargeConfigModel.service_ref_id == service_ref_id,
                    BbpsChargeConfigModel.biller_ref_id.is_(None),
                )
            )
        ).scalars().first()
        if cfg and not cfg.is_enabled:
            raise PermissionError("This BBPS service is currently disabled by Company Admin.")

        if cfg and cfg.vendor_ref_id:
            preferred = (
                await db.execute(
                    select(BbpsVendorModel).where(
                        BbpsVendorModel.bbps_vendors_ref_id == cfg.vendor_ref_id,
                        BbpsVendorModel.company_ref_id == company_ref_id,
                        BbpsVendorModel.is_active == True,
                    )
                )
            ).scalars().first()
            if preferred:
                return preferred

        # Vendor-service mapping lookup
        mappings = (
            await db.execute(
                select(BbpsVendorServiceMappingModel)
                .where(
                    BbpsVendorServiceMappingModel.company_ref_id == company_ref_id,
                    BbpsVendorServiceMappingModel.category_ref_id == category_ref_id,
                    BbpsVendorServiceMappingModel.service_ref_id == service_ref_id,
                    BbpsVendorServiceMappingModel.is_enabled == True,
                )
                .order_by(BbpsVendorServiceMappingModel.priority.asc())
            )
        ).scalars().all()
        for mp in mappings:
            if biller_ref_id and mp.biller_ref_id and mp.biller_ref_id != biller_ref_id:
                continue
            v = (
                await db.execute(
                    select(BbpsVendorModel).where(
                        BbpsVendorModel.bbps_vendors_ref_id == mp.vendor_ref_id,
                        BbpsVendorModel.company_ref_id == company_ref_id,
                        BbpsVendorModel.is_active == True,
                    )
                )
            ).scalars().first()
            if v:
                return v

        fallback = (
            await db.execute(
                select(BbpsVendorModel)
                .where(BbpsVendorModel.company_ref_id == company_ref_id, BbpsVendorModel.is_active == True)
                .order_by(BbpsVendorModel.priority.asc(), BbpsVendorModel.bbps_vendors_ref_id.asc())
            )
        ).scalars().first()
        if not fallback:
            raise RuntimeError("No active BBPS vendor is configured for this company/service.")
        return fallback

    @classmethod
    async def calculate_charges(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        category_ref_id: int,
        service_ref_id: int,
        bill_amount: Decimal,
        biller_ref_id: Optional[int] = None,
        vendor_ref_id: Optional[int] = None,
    ) -> Tuple[Dict[str, Decimal], Dict[str, Any]]:
        bill_d = _d2(bill_amount)

        # Enterprise Commercial Calculation Engine (Vendor cost vs Near4You retailer charge)
        commercial_calc: Optional[Dict[str, Any]] = None
        if vendor_ref_id is not None:
            try:
                from app.application.commercial_charges_service import CommercialChargesService

                commercial_calc = await CommercialChargesService.calculate(
                    db,
                    cmp_ref_id=company_ref_id,
                    vendor_ref_id=vendor_ref_id,
                    service_ref_id=service_ref_id,
                    txn_amount=bill_d,
                )
                if commercial_calc.get("has_active_n4y_config"):
                    n4y_c = _d2(commercial_calc["n4y_commercial_charge"])
                    n4y_g = _d2(commercial_calc["n4y_gst_amount"])
                    ret_debit = _d2(commercial_calc["retailer_debit_amount"])
                    n4y_det = (commercial_calc.get("calculation_details") or {}).get("n4y") or {}
                    return (
                        {
                            "bill_amount": bill_d,
                            "service_charge": n4y_c,
                            "gst_amount": n4y_g,
                            "total_debit": ret_debit,
                        },
                        {
                            "mdr_percent": float(n4y_det.get("charge_value") or 0.0) if n4y_det.get("charge_type") == "PERCENTAGE" else 0.0,
                            "fixed_charge": float(n4y_det.get("charge_value") or 0.0) if n4y_det.get("charge_type") == "FIXED" else 0.0,
                            "gst_percent": float(n4y_det.get("gst_rate") or 0.0) if n4y_det.get("gst_applicable") else 0.0,
                            "calc_method": str(n4y_det.get("charge_type") or "FIXED"),
                            "_commercial_calc": commercial_calc,
                        },
                    )
            except Exception as exc:
                logger.warning("CommercialChargesService fallback to legacy BbpsChargeConfigModel: %s", exc)

        cfg = None
        if biller_ref_id:
            cfg = (
                await db.execute(
                    select(BbpsChargeConfigModel).where(
                        BbpsChargeConfigModel.company_ref_id == company_ref_id,
                        BbpsChargeConfigModel.category_ref_id == category_ref_id,
                        BbpsChargeConfigModel.service_ref_id == service_ref_id,
                        BbpsChargeConfigModel.biller_ref_id == biller_ref_id,
                    )
                )
            ).scalars().first()
        if not cfg:
            cfg = (
                await db.execute(
                    select(BbpsChargeConfigModel).where(
                        BbpsChargeConfigModel.company_ref_id == company_ref_id,
                        BbpsChargeConfigModel.category_ref_id == category_ref_id,
                        BbpsChargeConfigModel.service_ref_id == service_ref_id,
                        BbpsChargeConfigModel.biller_ref_id.is_(None),
                    )
                )
            ).scalars().first()

        if not cfg:
            snap_fallback: Dict[str, Any] = {"mdr_percent": 0.0, "fixed_charge": 0.0, "gst_percent": 18.0, "calc_method": "PERCENT_PLUS_FIXED"}
            if commercial_calc is not None:
                snap_fallback["_commercial_calc"] = {
                    **commercial_calc,
                    "n4y_commercial_charge": 0.0,
                    "n4y_gst_amount": 0.0,
                    "retailer_debit_amount": float(bill_d),
                    "gross_commercial_margin": round(0.0 - float(commercial_calc.get("vendor_commercial_charge") or 0.0), 2),
                }
            return (
                {"bill_amount": bill_d, "service_charge": Decimal("0.00"), "gst_amount": Decimal("0.00"), "total_debit": bill_d},
                snap_fallback,
            )

        pct = Decimal(str(cfg.mdr_percent or 0))
        fixed = _d2(cfg.fixed_charge or 0)
        gst_pct = Decimal(str(cfg.gst_percent or 0))
        method = (cfg.calc_method or "PERCENT_PLUS_FIXED").upper()

        if method == "PERCENT_ONLY":
            charge = (bill_d * pct / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        elif method == "FIXED_ONLY":
            charge = fixed
        else:
            charge = ((bill_d * pct / Decimal("100")) + fixed).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        gst = (charge * gst_pct / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total = (bill_d + charge + gst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        snap_out: Dict[str, Any] = {"mdr_percent": float(pct), "fixed_charge": float(fixed), "gst_percent": float(gst_pct), "calc_method": method}
        if commercial_calc is not None:
            v_chg = float(commercial_calc.get("vendor_commercial_charge") or 0.0)
            snap_out["_commercial_calc"] = {
                **commercial_calc,
                "n4y_commercial_charge": float(charge),
                "n4y_gst_amount": float(gst),
                "retailer_debit_amount": float(total),
                "gross_commercial_margin": round(float(charge) - v_chg, 2),
            }
        return (
            {"bill_amount": bill_d, "service_charge": charge, "gst_amount": gst, "total_debit": total},
            snap_out,
        )

    # ------------------------------------------------------------------
    # Admin Vendor, Mapping & Config Management
    # ------------------------------------------------------------------

    @classmethod
    async def list_vendors(cls, db: AsyncSession, company_ref_id: int) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        rows = (
            await db.execute(
                select(BbpsVendorModel)
                .where(BbpsVendorModel.company_ref_id == company_ref_id)
                .order_by(BbpsVendorModel.priority.asc(), BbpsVendorModel.bbps_vendors_ref_id.asc())
            )
        ).scalars().all()
        return [
            {
                "bbps_vendors_ref_id": v.bbps_vendors_ref_id,
                "vendor_ref_id": v.bbps_vendors_ref_id,
                "vendor_code": v.vendor_code,
                "vendor_name": v.vendor_name,
                "base_url": v.base_url,
                "authorised_key_masked": mask_secret(v.authorised_key),
                "token_key_masked": mask_secret(v.token_key),
                "priority": v.priority,
                "is_active": v.is_active,
                "updated_by": v.updated_by,
                "updated_at": v.updated_at.isoformat() if v.updated_at else None,
            }
            for v in rows
        ]

    @classmethod
    async def upsert_vendor(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        vendor_code: str,
        vendor_name: str,
        base_url: str,
        authorised_key: Optional[str],
        token_key: Optional[str],
        priority: int,
        is_active: bool,
        actor_email: str,
    ) -> Dict[str, Any]:
        cat, svc = await cls.resolve_category_and_service(db, "CREDIT_CARD", "CC_BILL_PAY")
        code = vendor_code.strip().upper()
        row = (
            await db.execute(
                select(BbpsVendorModel).where(
                    BbpsVendorModel.company_ref_id == company_ref_id,
                    BbpsVendorModel.vendor_code == code,
                )
            )
        ).scalars().first()
        if row:
            row.vendor_name = vendor_name.strip()
            row.base_url = base_url.strip().rstrip("/")
            if authorised_key and authorised_key.strip():
                row.authorised_key = authorised_key.strip()
            if token_key and token_key.strip():
                row.token_key = token_key.strip()
            row.priority = int(priority or 1)
            row.is_active = bool(is_active)
            row.updated_by = actor_email
        else:
            if not authorised_key or not token_key:
                raise ValueError("AuthorisedKey and tokenKey are required when adding a new BBPS vendor.")
            row = BbpsVendorModel(
                company_ref_id=company_ref_id,
                vendor_code=code,
                vendor_name=vendor_name.strip(),
                base_url=base_url.strip().rstrip("/"),
                authorised_key=authorised_key.strip(),
                token_key=token_key.strip(),
                priority=int(priority or 1),
                is_active=bool(is_active),
                created_by=actor_email,
                updated_by=actor_email,
            )
            db.add(row)
            await db.flush()

        mp = (
            await db.execute(
                select(BbpsVendorServiceMappingModel).where(
                    BbpsVendorServiceMappingModel.company_ref_id == company_ref_id,
                    BbpsVendorServiceMappingModel.vendor_ref_id == row.bbps_vendors_ref_id,
                    BbpsVendorServiceMappingModel.category_ref_id == cat.bbps_categories_ref_id,
                    BbpsVendorServiceMappingModel.service_ref_id == svc.bbps_services_ref_id,
                )
            )
        ).scalars().first()
        if not mp:
            db.add(
                BbpsVendorServiceMappingModel(
                    company_ref_id=company_ref_id,
                    vendor_ref_id=row.bbps_vendors_ref_id,
                    category_ref_id=cat.bbps_categories_ref_id,
                    service_ref_id=svc.bbps_services_ref_id,
                    priority=int(priority or 1),
                    is_enabled=bool(is_active),
                    updated_by=actor_email,
                )
            )
        else:
            mp.is_enabled = bool(is_active)
            mp.priority = int(priority or 1)
            mp.updated_by = actor_email

        await db.commit()
        await db.refresh(row)
        return {
            "bbps_vendors_ref_id": row.bbps_vendors_ref_id,
            "vendor_ref_id": row.bbps_vendors_ref_id,
            "vendor_code": row.vendor_code,
            "vendor_name": row.vendor_name,
            "base_url": row.base_url,
            "authorised_key_masked": mask_secret(row.authorised_key),
            "token_key_masked": mask_secret(row.token_key),
            "priority": row.priority,
            "is_active": row.is_active,
        }

    @classmethod
    async def toggle_vendor(cls, db: AsyncSession, company_ref_id: int, vendor_code: str, is_active: bool, actor_email: str) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        code = vendor_code.strip().upper()
        row = (
            await db.execute(
                select(BbpsVendorModel).where(
                    BbpsVendorModel.company_ref_id == company_ref_id,
                    BbpsVendorModel.vendor_code == code,
                )
            )
        ).scalars().first()
        if not row:
            raise LookupError(f"BBPS vendor '{code}' not found.")
        row.is_active = bool(is_active)
        row.updated_by = actor_email
        await db.commit()
        return {"vendor_ref_id": row.bbps_vendors_ref_id, "vendor_code": row.vendor_code, "is_active": row.is_active}

    @classmethod
    async def get_service_config(cls, db: AsyncSession, company_ref_id: int, category_code: str = "CREDIT_CARD", service_code: str = "CC_BILL_PAY") -> Dict[str, Any]:
        cat, svc = await cls.resolve_category_and_service(db, category_code, service_code)
        cfg = (
            await db.execute(
                select(BbpsChargeConfigModel).where(
                    BbpsChargeConfigModel.company_ref_id == company_ref_id,
                    BbpsChargeConfigModel.category_ref_id == cat.bbps_categories_ref_id,
                    BbpsChargeConfigModel.service_ref_id == svc.bbps_services_ref_id,
                    BbpsChargeConfigModel.biller_ref_id.is_(None),
                )
            )
        ).scalars().first()
        active_vendor_code = None
        if cfg and cfg.vendor_ref_id:
            v = (await db.execute(select(BbpsVendorModel).where(BbpsVendorModel.bbps_vendors_ref_id == cfg.vendor_ref_id))).scalars().first()
            active_vendor_code = v.vendor_code if v else None
        return {
            "bbps_charge_config_ref_id": cfg.bbps_charge_config_ref_id if cfg else None,
            "company_ref_id": company_ref_id,
            "category_ref_id": cat.bbps_categories_ref_id,
            "service_ref_id": svc.bbps_services_ref_id,
            "vendor_ref_id": cfg.vendor_ref_id if cfg else None,
            "active_vendor_code": active_vendor_code,
            "is_enabled": cfg.is_enabled if cfg else True,
            "mdr_percent": float(cfg.mdr_percent) if cfg else 0.0,
            "fixed_charge": float(cfg.fixed_charge) if cfg else 0.0,
            "gst_percent": float(cfg.gst_percent) if cfg else 18.0,
            "calc_method": cfg.calc_method if cfg else "PERCENT_PLUS_FIXED",
            "updated_by": cfg.updated_by if cfg else None,
            "updated_at": cfg.updated_at.isoformat() if (cfg and cfg.updated_at) else None,
        }

    @classmethod
    async def save_service_config(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        is_enabled: bool,
        active_vendor_code: Optional[str],
        mdr_percent: float,
        fixed_charge: float,
        gst_percent: float,
        calc_method: str,
        actor_email: str,
        category_code: str = "CREDIT_CARD",
        service_code: str = "CC_BILL_PAY",
    ) -> Dict[str, Any]:
        cat, svc = await cls.resolve_category_and_service(db, category_code, service_code)
        v_ref = None
        if active_vendor_code and active_vendor_code.strip():
            v = (
                await db.execute(
                    select(BbpsVendorModel).where(
                        BbpsVendorModel.company_ref_id == company_ref_id,
                        BbpsVendorModel.vendor_code == active_vendor_code.strip().upper(),
                    )
                )
            ).scalars().first()
            v_ref = v.bbps_vendors_ref_id if v else None

        cfg = (
            await db.execute(
                select(BbpsChargeConfigModel).where(
                    BbpsChargeConfigModel.company_ref_id == company_ref_id,
                    BbpsChargeConfigModel.category_ref_id == cat.bbps_categories_ref_id,
                    BbpsChargeConfigModel.service_ref_id == svc.bbps_services_ref_id,
                    BbpsChargeConfigModel.biller_ref_id.is_(None),
                )
            )
        ).scalars().first()
        if cfg:
            cfg.is_enabled = bool(is_enabled)
            cfg.vendor_ref_id = v_ref
            cfg.mdr_percent = float(_d2(mdr_percent))
            cfg.fixed_charge = float(_d2(fixed_charge))
            cfg.gst_percent = float(_d2(gst_percent))
            cfg.calc_method = calc_method or "PERCENT_PLUS_FIXED"
            cfg.updated_by = actor_email
        else:
            cfg = BbpsChargeConfigModel(
                company_ref_id=company_ref_id,
                category_ref_id=cat.bbps_categories_ref_id,
                service_ref_id=svc.bbps_services_ref_id,
                vendor_ref_id=v_ref,
                is_enabled=bool(is_enabled),
                mdr_percent=float(_d2(mdr_percent)),
                fixed_charge=float(_d2(fixed_charge)),
                gst_percent=float(_d2(gst_percent)),
                calc_method=calc_method or "PERCENT_PLUS_FIXED",
                updated_by=actor_email,
            )
            db.add(cfg)
        await db.commit()
        return await cls.get_service_config(db, company_ref_id, category_code, service_code)

    # ------------------------------------------------------------------
    # Vendor HTTP Client + Audit Logger
    # ------------------------------------------------------------------

    @classmethod
    async def _post_vendor(cls, vendor: BbpsVendorModel, endpoint: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{vendor.base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        headers = {"AuthorisedKey": vendor.authorised_key, "Content-Type": "application/json"}
        body = {"tokenKey": vendor.token_key, **payload}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=body, headers=headers)
        try:
            return resp.json()
        except Exception:
            raise RuntimeError(f"BBPS vendor returned non-JSON response ({resp.status_code}): {resp.text[:300]}")

    @classmethod
    async def _audit(cls, db: AsyncSession, txn: BbpsTransactionModel, event_type: str, actor_email: str, details: Dict[str, Any]) -> None:
        db.add(
            BbpsTransactionAuditLogModel(
                bbps_transactions_ref_id=txn.bbps_transactions_ref_id,
                company_ref_id=txn.company_ref_id,
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                vendor_ref_id=txn.vendor_ref_id,
                category_ref_id=txn.category_ref_id,
                service_ref_id=txn.service_ref_id,
                biller_ref_id=txn.biller_ref_id,
                order_id=txn.order_id,
                event_type=event_type,
                actor_email=actor_email,
                details=details,
            )
        )

    @classmethod
    async def get_vendor_balance(cls, db: AsyncSession, company_ref_id: int) -> Dict[str, Any]:
        cat, svc = await cls.resolve_category_and_service(db)
        vendor = await cls.resolve_active_vendor(db, company_ref_id, cat.bbps_categories_ref_id, svc.bbps_services_ref_id)
        cc_mode = await ServiceTestModeGuard.resolve(db, company_ref_id, "CREDIT_CARD")
        is_cc_test_mode = bool(cc_mode.is_test_mode)
        res = await cls._post_vendor(vendor, "/BalanceCheck", {})
        return {
            "vendor_ref_id": vendor.bbps_vendors_ref_id,
            "vendor_code": vendor.vendor_code,
            "vendor_name": vendor.vendor_name,
            "balance": float((res.get("dataContent") or {}).get("Balance") or 0),
            "raw": res,
        }

    # ------------------------------------------------------------------
    # Step 1a: Get Billers
    # ------------------------------------------------------------------

    @classmethod
    async def get_billers(cls, db: AsyncSession, company_ref_id: int, force_refresh: bool = False) -> Dict[str, Any]:
        cat, svc = await cls.resolve_category_and_service(db, "CREDIT_CARD", "CC_BILL_PAY")
        vendor = await cls.resolve_active_vendor(db, company_ref_id, cat.bbps_categories_ref_id, svc.bbps_services_ref_id)
        cc_mode = await ServiceTestModeGuard.resolve(db, company_ref_id, "CREDIT_CARD")
        is_cc_test_mode = bool(cc_mode.is_test_mode)

        cached = (
            await db.execute(
                select(BbpsBillerMasterModel)
                .where(
                    BbpsBillerMasterModel.company_ref_id == company_ref_id,
                    BbpsBillerMasterModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                    BbpsBillerMasterModel.service_ref_id == svc.bbps_services_ref_id,
                    BbpsBillerMasterModel.is_active == True,
                )
                .order_by(BbpsBillerMasterModel.biller_name.asc())
            )
        ).scalars().all()

        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        is_fresh = bool(cached) and all(
            (c.synced_at.replace(tzinfo=timezone.utc) if c.synced_at.tzinfo is None else c.synced_at) >= cutoff
            for c in cached
        )
        if is_fresh and not force_refresh:
            return {
                "vendor_ref_id": vendor.bbps_vendors_ref_id,
                "vendor_code": vendor.vendor_code,
                "vendor_name": vendor.vendor_name,
                "source": "cache",
                "billers": [
                    {
                        "biller_ref_id": c.bbps_biller_master_ref_id,
                        "billerId": c.biller_id,
                        "billerName": c.biller_name,
                        "categoryKey": cat.api_category_key,
                        "categoryName": cat.category_name,
                        "icon": c.icon_url,
                    }
                    for c in cached
                ],
            }

        res = await cls._post_vendor(vendor, "/CCBiller", {"requestType": "GETBILLERS", "categoryKey": cat.api_category_key or "C15"})
        if res.get("statusCode") not in ("TXN", "1", "SUCCESS") and str(res.get("status", "")).lower() != "success":
            if cached:
                return {
                    "vendor_ref_id": vendor.bbps_vendors_ref_id,
                    "vendor_code": vendor.vendor_code,
                    "vendor_name": vendor.vendor_name,
                    "source": "stale_cache",
                    "billers": [
                        {
                            "biller_ref_id": c.bbps_biller_master_ref_id,
                            "billerId": c.biller_id,
                            "billerName": c.biller_name,
                            "categoryKey": cat.api_category_key,
                            "categoryName": cat.category_name,
                            "icon": c.icon_url,
                        }
                        for c in cached
                    ],
                }
            raise RuntimeError(res.get("statusMsg") or "Failed to fetch Credit Card billers.")

        items = res.get("dataContent") or []
        out: List[Dict[str, Any]] = []
        for b in items:
            bid = str(b.get("billerId") or "").strip()
            bname = str(b.get("billerName") or "").strip()
            if not bid or not bname:
                continue
            row = (
                await db.execute(
                    select(BbpsBillerMasterModel).where(
                        BbpsBillerMasterModel.company_ref_id == company_ref_id,
                        BbpsBillerMasterModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                        BbpsBillerMasterModel.service_ref_id == svc.bbps_services_ref_id,
                        BbpsBillerMasterModel.biller_id == bid,
                    )
                )
            ).scalars().first()
            if row:
                row.biller_name = bname
                row.icon_url = b.get("icon")
                row.raw_biller_json = b
                row.synced_at = datetime.now(timezone.utc)
            else:
                row = BbpsBillerMasterModel(
                    company_ref_id=company_ref_id,
                    vendor_ref_id=vendor.bbps_vendors_ref_id,
                    category_ref_id=cat.bbps_categories_ref_id,
                    service_ref_id=svc.bbps_services_ref_id,
                    biller_id=bid,
                    biller_name=bname,
                    icon_url=b.get("icon"),
                    raw_biller_json=b,
                )
                db.add(row)
                await db.flush()
            out.append({
                "biller_ref_id": row.bbps_biller_master_ref_id,
                "billerId": bid,
                "billerName": bname,
                "categoryKey": cat.api_category_key,
                "categoryName": cat.category_name,
                "icon": b.get("icon"),
            })
        await db.commit()
        return {
            "vendor_ref_id": vendor.bbps_vendors_ref_id,
            "vendor_code": vendor.vendor_code,
            "vendor_name": vendor.vendor_name,
            "source": "live",
            "billers": out,
        }

    # ------------------------------------------------------------------
    # Step 1b: Fetch Bill -> Save in `bbps_transactions` + `bbps_bill_fetch_history`
    # ------------------------------------------------------------------

    @classmethod
    def _mock_cc_vendor_response(
        cls,
        endpoint_path: str,
        payload: Dict[str, Any],
        mock_scenario: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Deterministic in-process mock adapter for Credit Card BBPS (0 live HTTP calls)."""
        scenario = (mock_scenario or "SUCCESS").strip().upper()
        if endpoint_path == "/CCBiller" and payload.get("requestType") == "FETCHBILL":
            card_digits = "".join(ch for ch in str(payload.get("cardNumber") or "") if ch.isdigit())
            last4 = card_digits[-4:] if len(card_digits) >= 4 else "4242"
            seed_val = int(last4) if last4.isdigit() else 4242
            bill_amt = Decimal(str(2500 + (seed_val % 150) * 10)).quantize(Decimal("0.01"))
            min_due = (bill_amt * Decimal("0.10")).quantize(Decimal("0.01"))
            due_dt = (datetime.now(timezone.utc) + timedelta(days=12)).strftime("%Y-%m-%d")
            bill_dt = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            return {
                "statusCode": "TXN",
                "status": "SUCCESS",
                "statusMsg": "[TEST MODE] Mock Credit Card bill fetched successfully",
                "is_mock": True,
                "dataContent": {
                    "fetchRefId": f"MOCKFETCH-{uuid.uuid4().hex[:10].upper()}",
                    "billNumber": f"MOCKBILL-{last4}-{datetime.now(timezone.utc).strftime('%m%d')}",
                    "billDate": bill_dt,
                    "dueDate": due_dt,
                    "billPeriod": datetime.now(timezone.utc).strftime("%b %Y"),
                    "customerName": "Test Cardholder",
                    "maskedCardNumber": f"XXXX-XXXX-XXXX-{last4}",
                    "billAmount": float(bill_amt),
                    "outstandingAmount": float(bill_amt),
                    "minAmountDue": float(min_due),
                    "minPermissibleAmount": float(min_due),
                    "maxPermissibleAmount": float(bill_amt),
                    "validTill": (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
                    "unbilledAmount": 0.0,
                    "is_mock": True,
                },
            }
        if endpoint_path == "/CCBillPay":
            if scenario == "TIMEOUT":
                raise TimeoutError("[TEST MODE] Simulated Credit Card BBPS provider timeout")
            if scenario == "PENDING":
                return {
                    "statusCode": "TUP",
                    "status": "PENDING",
                    "statusMsg": "[TEST MODE] Credit Card payment pending confirmation",
                    "is_mock": True,
                    "dataContent": {
                        "OperatorId": f"MOCKOP-{uuid.uuid4().hex[:8].upper()}",
                        "Status": "PENDING",
                        "is_mock": True,
                    },
                }
            if scenario in ("FAILED", "FAILURE", "FAIL", "REVERSED"):
                return {
                    "statusCode": "ERR",
                    "status": "FAILED",
                    "statusMsg": f"[TEST MODE] Simulated Credit Card payment {scenario.lower()}",
                    "is_mock": True,
                    "dataContent": {
                        "OperatorId": f"MOCKOP-{uuid.uuid4().hex[:8].upper()}",
                        "Status": "FAILED",
                        "is_mock": True,
                    },
                }
            return {
                "statusCode": "TXN",
                "status": "SUCCESS",
                "statusMsg": "[TEST MODE] Credit Card Bill Payment Successful",
                "is_mock": True,
                "dataContent": {
                    "OperatorId": f"MOCKOP-{uuid.uuid4().hex[:8].upper()}",
                    "TransactionId": f"MOCKTX-{uuid.uuid4().hex[:8].upper()}",
                    "Status": "SUCCESS",
                    "is_mock": True,
                },
            }
        if endpoint_path == "/BbpsCheckStatus":
            if scenario == "PENDING":
                return {
                    "statusCode": "TUP",
                    "status": "PENDING",
                    "statusMsg": "[TEST MODE] Transaction Pending",
                    "is_mock": True,
                    "dataContent": {
                        "status": "PENDING",
                        "OperatorId": f"MOCKOP-{uuid.uuid4().hex[:8].upper()}",
                    },
                }
            if scenario in ("FAILED", "FAILURE", "FAIL", "REVERSED"):
                return {
                    "statusCode": "ERR",
                    "status": "FAILED",
                    "statusMsg": "[TEST MODE] Simulated Transaction Failed",
                    "is_mock": True,
                    "dataContent": {
                        "status": "FAILED",
                        "OperatorId": f"MOCKOP-{uuid.uuid4().hex[:8].upper()}",
                    },
                }
            return {
                "statusCode": "TXN",
                "status": "SUCCESS",
                "statusMsg": "[TEST MODE] Transaction Successful",
                "is_mock": True,
                "dataContent": {
                    "status": "SUCCESS",
                    "OperatorId": f"MOCKOP-{uuid.uuid4().hex[:8].upper()}",
                    "TransactionId": f"MOCKTX-{uuid.uuid4().hex[:8].upper()}",
                },
            }
        return {"statusCode": "TXN", "status": "SUCCESS", "is_mock": True, "dataContent": {}}

    @classmethod
    async def fetch_bill(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        user_ref_id: int,
        user_type_ref_id: int,
        user_uuid: uuid.UUID,
        user_code: Optional[str],
        user_name: Optional[str],
        biller_id: str,
        biller_name: Optional[str],
        card_number: str,
        mobile_no: str,
    ) -> Dict[str, Any]:
        cat, svc = await cls.resolve_category_and_service(db, "CREDIT_CARD", "CC_BILL_PAY")
        raw_card = (card_number or "").replace(" ", "").replace("-", "").strip()
        raw_mobile = (mobile_no or "").strip()
        if not raw_card.isdigit() or not (15 <= len(raw_card) <= 16):
            raise ValueError("Enter a valid 15 or 16-digit credit card number.")
        if not raw_mobile.isdigit() or len(raw_mobile) != 10:
            raise ValueError("Enter a valid 10-digit registered mobile number.")
        clean_card = raw_card
        clean_mobile = raw_mobile

        vendor = await cls.resolve_active_vendor(db, company_ref_id, cat.bbps_categories_ref_id, svc.bbps_services_ref_id)
        cc_mode = await ServiceTestModeGuard.resolve(db, company_ref_id, "CREDIT_CARD")
        is_cc_test_mode = bool(cc_mode.is_test_mode)

        biller_row = (
            await db.execute(
                select(BbpsBillerMasterModel).where(
                    BbpsBillerMasterModel.company_ref_id == company_ref_id,
                    BbpsBillerMasterModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                    BbpsBillerMasterModel.service_ref_id == svc.bbps_services_ref_id,
                    BbpsBillerMasterModel.biller_id == biller_id.strip(),
                )
            )
        ).scalars().first()
        if not biller_row:
            biller_row = BbpsBillerMasterModel(
                company_ref_id=company_ref_id,
                vendor_ref_id=vendor.bbps_vendors_ref_id,
                category_ref_id=cat.bbps_categories_ref_id,
                service_ref_id=svc.bbps_services_ref_id,
                biller_id=biller_id.strip(),
                biller_name=(biller_name or biller_id).strip(),
            )
            db.add(biller_row)
            await db.flush()

        fetch_req_payload = {
            "requestType": "FETCHBILL",
            "categoryKey": cat.api_category_key or "C15",
            "billerId": biller_row.biller_id,
            "cardNumber": mask_identifier(clean_card) if is_cc_test_mode else clean_card,
            "mobileNo": mask_mobile(clean_mobile) if is_cc_test_mode else clean_mobile,
        }
        if is_cc_test_mode:
            res = cls._mock_cc_vendor_response("/CCBiller", fetch_req_payload)
        else:
            res = await cls._post_vendor(vendor, "/CCBiller", fetch_req_payload)
        dc = res.get("dataContent") or {}
        if res.get("statusCode") not in ("TXN", "1", "SUCCESS") or not dc or not dc.get("fetchRefId"):
            raise RuntimeError(res.get("statusMsg") or "Unable to fetch credit card bill.")

        bill_amt = _d2(dc.get("billAmount") or dc.get("outstandingAmount") or 0)
        if bill_amt <= 0:
            raise RuntimeError("No payable bill amount returned by BBPS.")

        outstanding_amt = _d2(dc.get("outstandingAmount") or bill_amt)
        min_due_amt = _d2(dc.get("minAmountDue") or 0)

        charges, snapshot = await cls.calculate_charges(
            db, company_ref_id, cat.bbps_categories_ref_id, svc.bbps_services_ref_id, bill_amt, biller_row.bbps_biller_master_ref_id, vendor.bbps_vendors_ref_id
        )
        order_id = (
            f"MOCKCC{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
            if is_cc_test_mode
            else f"N4YCC{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        )
        min_perm = float(_d2(dc.get("minPermissibleAmount") or bill_amt))
        max_perm = float(_d2(dc.get("maxPermissibleAmount") or bill_amt))
        supports_min_due = (
            min_due_amt > Decimal("0.00")
            and min_due_amt < bill_amt
            and max_perm > min_perm
            and min_perm <= float(min_due_amt) <= max_perm
        )
        snapshot = {
            **snapshot,
            "payment_mode": "FULL",
            "supports_min_due": supports_min_due,
            "is_mock": is_cc_test_mode,
            "execution_mode": cc_mode.current_mode,
        }
        min_due_charges = None
        if supports_min_due:
            min_due_charges, _ = await cls.calculate_charges(
                db, company_ref_id, cat.bbps_categories_ref_id, svc.bbps_services_ref_id, min_due_amt, biller_row.bbps_biller_master_ref_id, vendor.bbps_vendors_ref_id
            )

        bbps_masked = str(
            dc.get("maskedCardNumber")
            or dc.get("cardNumber")
            or dc.get("maskedIdentifier")
            or ""
        ).strip()
        resolved_masked = mask_identifier(bbps_masked) if len(bbps_masked.replace(" ", "")) >= 6 else mask_identifier(clean_card)

        txn = BbpsTransactionModel(
            order_id=order_id,
            tenant_id=DEFAULT_TENANT_ID,
            company_ref_id=company_ref_id,
            user_ref_id=user_ref_id,
            user_type_ref_id=user_type_ref_id,
            vendor_ref_id=vendor.bbps_vendors_ref_id,
            category_ref_id=cat.bbps_categories_ref_id,
            service_ref_id=svc.bbps_services_ref_id,
            biller_ref_id=biller_row.bbps_biller_master_ref_id,
            user_uuid=user_uuid,
            user_code=user_code,
            user_name=user_name,
            vendor_code=vendor.vendor_code,
            category_name=cat.category_name,
            service_name=svc.service_name,
            biller_id=biller_row.biller_id,
            biller_name=biller_row.biller_name,
            masked_identifier=resolved_masked,
            masked_mobile=mask_mobile(clean_mobile),
            customer_name=(dc.get("customerName") or "").strip() or None,
            fetch_ref_id=str(dc["fetchRefId"]),
            bill_number=str(dc.get("billNumber") or dc["fetchRefId"]),
            bill_date=str(dc.get("billDate")) if dc.get("billDate") else None,
            due_date=str(dc.get("dueDate")) if dc.get("dueDate") else None,
            bill_period=str(dc.get("billPeriod")) if dc.get("billPeriod") else None,
            outstanding_amount=float(outstanding_amt),
            min_amount_due=float(min_due_amt),
            min_permissible_amount=min_perm,
            max_permissible_amount=max_perm,
            bill_amount=float(charges["bill_amount"]),
            service_charge=float(charges["service_charge"]),
            gst_amount=float(charges["gst_amount"]),
            total_debit=float(charges["total_debit"]),
            mdr_config_snapshot=snapshot,
            wallet_debit_status="NOT_STARTED",
            reversal_status="NONE",
            bbps_status="FETCHED",
            status_message=res.get("statusMsg") or "Bill fetched successfully",
        )
        db.add(txn)
        await db.flush()

        db.add(
            BbpsBillFetchHistoryModel(
                bbps_transactions_ref_id=txn.bbps_transactions_ref_id,
                company_ref_id=txn.company_ref_id,
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                vendor_ref_id=txn.vendor_ref_id,
                category_ref_id=txn.category_ref_id,
                service_ref_id=txn.service_ref_id,
                biller_ref_id=txn.biller_ref_id,
                order_id=txn.order_id,
                fetch_ref_id=txn.fetch_ref_id,
                request_payload={**fetch_req_payload, "cardNumber": mask_identifier(clean_card), "mobileNo": mask_mobile(clean_mobile)},
                response_payload=res,
            )
        )
        await cls._audit(db, txn, "BILL_FETCHED", user_name or user_code or "retailer", {"fetch_ref_id": txn.fetch_ref_id})
        await db.commit()
        await db.refresh(txn)

        if is_cc_test_mode:
            wallet_bal = await ServiceTestWalletEngine.get_balance(
                db,
                cmp_ref_id=company_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                retailer_uuid=user_uuid,
            )
        else:
            wallet_bal = await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, user_uuid)
        wallet_bal_d = _d2(wallet_bal)
        min_due_unsupported_reason = None
        if not supports_min_due:
            if min_due_amt <= Decimal("0.00"):
                min_due_unsupported_reason = "Biller did not provide a minimum due amount for this bill. Only full payment is available."
            else:
                min_due_unsupported_reason = "This BBPS biller does not permit partial or minimum due payment. Only full payment is available."
        return {
            **cls.serialize_transaction(txn),
            "is_variable_amount": max_perm > min_perm and min_perm > 0,
            "supports_min_due": supports_min_due,
            "min_due_unsupported_reason": min_due_unsupported_reason,
            "full_charges": {
                "bill_amount": float(charges["bill_amount"]),
                "service_charge": float(charges["service_charge"]),
                "gst_amount": float(charges["gst_amount"]),
                "total_debit": float(charges["total_debit"]),
                "balance_after_debit": float(_d2(wallet_bal_d - charges["total_debit"])),
            },
            "min_due_charges": (
                {
                    "bill_amount": float(min_due_charges["bill_amount"]),
                    "service_charge": float(min_due_charges["service_charge"]),
                    "gst_amount": float(min_due_charges["gst_amount"]),
                    "total_debit": float(min_due_charges["total_debit"]),
                    "balance_after_debit": float(_d2(wallet_bal_d - min_due_charges["total_debit"])),
                }
                if min_due_charges
                else None
            ),
            "valid_till": dc.get("validTill"),
            "unbilled_amount": float(_d2(dc.get("unbilledAmount") or 0)),
            "available_wallet_balance": float(wallet_bal_d),
            "balance_after_debit": float(_d2(wallet_bal_d - charges["total_debit"])),
        }

    # ------------------------------------------------------------------
    # Step 3–7: Confirm -> CR/DR Debit -> BBPS Pay -> Status/Reversal
    # ------------------------------------------------------------------

    @classmethod
    async def confirm_and_pay(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        user_ref_id: int,
        user_type_ref_id: int,
        user_uuid: uuid.UUID,
        user_code: Optional[str],
        actor_email: str,
        order_id: str,
        payment_mode: str = "FULL",
        confirmed_amount: Optional[float] = None,
        customer_pan: Optional[str] = None,
        card_number: Optional[str] = None,
        mock_scenario: Optional[str] = None,
        allow_mock_scenario_control: bool = False,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        txn = (
            await db.execute(
                select(BbpsTransactionModel).where(
                    BbpsTransactionModel.order_id == order_id.strip(),
                    BbpsTransactionModel.company_ref_id == company_ref_id,
                    BbpsTransactionModel.user_ref_id == user_ref_id,
                )
            )
        ).scalars().first()
        if not txn:
            raise LookupError("Fetched bill transaction not found.")

        if txn.bbps_status in ("SUCCESS", "PENDING") or txn.wallet_debit_status == "SUCCESS":
            raise ValueError(f"Duplicate payment blocked: order {txn.order_id} is already '{txn.bbps_status}'.")
        if txn.bbps_status == "FAILED":
            raise ValueError("This transaction has already failed. Please fetch the bill again.")

        cc_mode = await ServiceTestModeGuard.resolve(db, txn.company_ref_id, "CREDIT_CARD")
        is_cc_test_mode = bool(cc_mode.is_test_mode)
        is_mock_bill = bool((txn.order_id or "").startswith("MOCKCC") or (txn.mdr_config_snapshot or {}).get("is_mock"))
        if is_mock_bill and not is_cc_test_mode:
            raise ValueError("Cannot pay a TEST bill while Credit Card service is in LIVE mode. Please fetch the bill again.")
        effective_scenario = (mock_scenario or "SUCCESS").strip().upper() if (is_cc_test_mode and allow_mock_scenario_control and mock_scenario) else "SUCCESS"

        vendor = await cls.resolve_active_vendor(
            db, txn.company_ref_id, txn.category_ref_id, txn.service_ref_id, txn.biller_ref_id
        )

        mode = (payment_mode or "FULL").strip().upper()
        if mode not in ("FULL", "MINIMUM"):
            raise ValueError("Invalid payment mode. Must be FULL or MINIMUM.")

        min_p = _d2(txn.min_permissible_amount)
        max_p = _d2(txn.max_permissible_amount)
        if mode == "MINIMUM":
            min_due_d = _d2(txn.min_amount_due)
            full_d = _d2(txn.outstanding_amount or txn.bill_amount)
            if not (min_due_d > Decimal("0.00") and min_due_d < full_d and max_p > min_p and min_p <= min_due_d <= max_p):
                raise ValueError("Minimum due / partial payment is not supported by this BBPS biller. Only full payment is available.")
            bill_d = min_due_d
        else:
            bill_d = _d2(txn.outstanding_amount or txn.bill_amount)
            if confirmed_amount is not None:
                req_amt = _d2(confirmed_amount)
                if req_amt != bill_d:
                    if not (max_p > min_p and min_p <= req_amt <= max_p):
                        raise ValueError(f"Amount modification not allowed. Must be within [{min_p}, {max_p}].")
                    bill_d = req_amt

        charges, snapshot = await cls.calculate_charges(
            db, txn.company_ref_id, txn.category_ref_id, txn.service_ref_id, bill_d, txn.biller_ref_id, vendor.bbps_vendors_ref_id
        )
        comm_calc = snapshot.pop("_commercial_calc", None)
        snapshot = {
            **snapshot,
            "payment_mode": mode,
            "is_mock": is_cc_test_mode,
            "execution_mode": cc_mode.current_mode,
        }

        # Revalidate wallet balance on backend BEFORE calling wallet debit
        if is_cc_test_mode:
            wallet_bal_before = _d2(
                await ServiceTestWalletEngine.get_balance(
                    db,
                    cmp_ref_id=txn.company_ref_id,
                    user_type_ref_id=txn.user_type_ref_id,
                    user_ref_id=txn.user_ref_id,
                    retailer_uuid=user_uuid,
                )
            )
        else:
            wallet_bal_before = _d2(await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, user_uuid))
        if wallet_bal_before < charges["total_debit"]:
            raise ValueError(
                f"Insufficient {'TEST ' if is_cc_test_mode else ''}wallet balance. Required: ₹{charges['total_debit']:.2f}, Available: ₹{wallet_bal_before:.2f}."
            )

        txn.bill_amount = float(charges["bill_amount"])
        txn.service_charge = float(charges["service_charge"])
        txn.gst_amount = float(charges["gst_amount"])
        txn.total_debit = float(charges["total_debit"])
        txn.mdr_config_snapshot = snapshot

        # STEP 4: Existing CR/DR debit SP (or isolated Test Wallet Engine in Test Mode)
        if is_cc_test_mode:
            w_adj = await ServiceTestWalletEngine.adjust_balance(
                db,
                cmp_ref_id=txn.company_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                user_ref_id=txn.user_ref_id,
                retailer_uuid=user_uuid,
                retailer_code=user_code,
                order_id=txn.order_id,
                ledger_txn_id=f"TCC-{txn.order_id}",
                entry_type="DEBIT",
                amount=float(charges["total_debit"]),
                service_name="BBPS_CC_BILL_PAY_TEST",
                narration=f"[TEST MODE] BBPS {txn.service_name} ({txn.biller_name} {txn.masked_identifier})",
                mock_scenario=effective_scenario,
                principal_amount=float(charges["bill_amount"]),
                service_fee_amount=float(charges["service_charge"]),
                gst_amount=float(charges["gst_amount"]),
            )
            txn.wallet_debit_txn_id = f"TCC-{txn.order_id}"
            txn.wallet_debit_status = "SUCCESS"
            txn.wallet_balance_before = float(w_adj.balance_before)
            txn.wallet_balance_after = float(w_adj.balance_after)
            await cls._audit(db, txn, "TEST_WALLET_DEBIT_SUCCESS", actor_email, {"debit_txn_id": txn.wallet_debit_txn_id, "total_debit": txn.total_debit})
            await db.commit()
        else:
            debit_dto = WalletAdjustmentDTO(
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                retailer_code=user_code,
                user_id=str(user_uuid),
                entry_type="DEBIT",
                amount=float(charges["total_debit"]),
                payout_amount=float(charges["bill_amount"]),
                charge_amount=float(charges["service_charge"]),
                gst_amount=float(charges["gst_amount"]),
                service_name="BBPS_CC_BILL_PAY",
                wallet_type="MAIN",
                user_type="RETAILER",
                txn_id=txn.order_id,
                ref_id=txn.fetch_ref_id,
                table_ref_id=str(txn.public_id),
                company_ref_id=txn.company_ref_id,
                narration=f"BBPS {txn.service_name} ({txn.biller_name} {txn.masked_identifier})",
                actor_id=str(user_uuid),
                actor_name=actor_email,
            )
            debit_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, debit_dto)
            if not debit_res.success:
                txn.wallet_debit_status = "FAILED"
                txn.bbps_status = "DEBIT_FAILED"
                txn.status_message = debit_res.error_message or "Insufficient wallet balance or debit failed."
                await cls._audit(db, txn, "WALLET_DEBIT_FAILED", actor_email, {"error": txn.status_message})
                await db.commit()
                raise ValueError(txn.status_message)

            txn.wallet_debit_txn_id = debit_res.txn_id
            txn.wallet_debit_status = "SUCCESS"
            txn.wallet_balance_before = debit_res.balance_before
            txn.wallet_balance_after = debit_res.balance_after
            await cls._audit(db, txn, "WALLET_DEBIT_SUCCESS", actor_email, {"debit_txn_id": debit_res.txn_id, "total_debit": txn.total_debit})
            await db.commit()

        # STEP 5: Call active BBPS vendor Pay API ONLY after confirmed debit (or mock response in Test Mode)
        pay_body: Dict[str, Any] = {
            "orderId": txn.order_id,
            "fetchRefId": txn.fetch_ref_id,
            "amount": f"{charges['bill_amount']:.2f}",
            "customerPan": (customer_pan or "").strip(),
        }
        if not is_cc_test_mode and card_number and card_number.strip():
            pay_body["cardNumber"] = "".join(ch for ch in card_number if ch.isdigit())

        try:
            if is_cc_test_mode:
                pay_res = cls._mock_cc_vendor_response("/CCBillPay", pay_body, mock_scenario=effective_scenario)
            else:
                pay_res = await cls._post_vendor(vendor, "/CCBillPay", pay_body)
        except Exception as exc:
            txn.bbps_status = "PENDING"
            txn.status_message = f"BBPS request timeout/error ({exc}). Use Status Check to confirm."
            await cls._audit(db, txn, "BBPS_PAY_TIMEOUT", actor_email, {"error": str(exc)})
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        status_code = str(pay_res.get("statusCode") or "").upper()
        dc = pay_res.get("dataContent") or {}
        if isinstance(dc, dict):
            txn.bbps_operator_id = dc.get("OperatorId") or txn.bbps_operator_id
            inner_status = str(dc.get("Status") or pay_res.get("status") or "").strip().upper()
        else:
            inner_status = str(pay_res.get("status") or "").strip().upper()

        db.add(
            BbpsPaymentRequestHistoryModel(
                bbps_transactions_ref_id=txn.bbps_transactions_ref_id,
                company_ref_id=txn.company_ref_id,
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                vendor_ref_id=txn.vendor_ref_id,
                category_ref_id=txn.category_ref_id,
                service_ref_id=txn.service_ref_id,
                biller_ref_id=txn.biller_ref_id,
                order_id=txn.order_id,
                vendor_txn_id=txn.bbps_operator_id,
                request_payload={k: v for k, v in pay_body.items() if k != "cardNumber"},
                response_payload=pay_res,
                status_code=status_code,
            )
        )

        if status_code == "TUP" or inner_status == "PENDING":
            txn.bbps_status = "PENDING"
            txn.status_message = pay_res.get("statusMsg") or "Payment pending confirmation from BBPS."
            if comm_calc and not is_cc_test_mode:
                from app.application.commercial_charges_service import CommercialChargesService

                await CommercialChargesService.upsert_transaction_snapshot(
                    db,
                    txn_reference=txn.order_id,
                    cmp_ref_id=txn.company_ref_id,
                    vendor_ref_id=txn.vendor_ref_id,
                    service_ref_id=txn.service_ref_id,
                    calc=comm_calc,
                    txn_status="PENDING",
                )
            await cls._audit(db, txn, "BBPS_PAY_PENDING", actor_email, {"status_code": status_code})
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        if status_code == "TXN" and inner_status in ("SUCCESS", "TXN", ""):
            txn.bbps_status = "SUCCESS"
            txn.status_message = pay_res.get("statusMsg") or "Transaction Successful"
            if comm_calc and not is_cc_test_mode:
                from app.application.commercial_charges_service import CommercialChargesService

                await CommercialChargesService.upsert_transaction_snapshot(
                    db,
                    txn_reference=txn.order_id,
                    cmp_ref_id=txn.company_ref_id,
                    vendor_ref_id=txn.vendor_ref_id,
                    service_ref_id=txn.service_ref_id,
                    calc=comm_calc,
                    txn_status="SUCCESS",
                )
            await cls._audit(db, txn, "BBPS_PAY_SUCCESS", actor_email, {"operator_id": txn.bbps_operator_id})
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        txn.status_message = pay_res.get("statusMsg") or "BBPS Bill Payment Failed"
        await cls._execute_exact_reversal(db, txn, actor_email=actor_email, reason=txn.status_message)
        if comm_calc and not is_cc_test_mode:
            from app.application.commercial_charges_service import CommercialChargesService

            await CommercialChargesService.upsert_transaction_snapshot(
                db,
                txn_reference=txn.order_id,
                cmp_ref_id=txn.company_ref_id,
                vendor_ref_id=txn.vendor_ref_id,
                service_ref_id=txn.service_ref_id,
                calc=comm_calc,
                txn_status="REVERSED" if txn.reversal_status == "REVERSED" else "FAILED",
            )
        await db.commit()
        await db.refresh(txn)
        return cls.serialize_transaction(txn)

    @classmethod
    async def check_status(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        order_id: str,
        user_ref_id: Optional[int],
        is_admin: bool,
        actor_email: str,
        mock_scenario: Optional[str] = None,
        allow_mock_scenario_control: bool = False,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(BbpsTransactionModel).where(
            BbpsTransactionModel.order_id == order_id.strip(),
            BbpsTransactionModel.company_ref_id == company_ref_id,
        )
        if not is_admin and user_ref_id is not None:
            stmt = stmt.where(BbpsTransactionModel.user_ref_id == user_ref_id)
        txn = (await db.execute(stmt)).scalars().first()
        if not txn:
            raise LookupError("Transaction not found.")

        cc_mode = await ServiceTestModeGuard.resolve(db, txn.company_ref_id, "CREDIT_CARD")
        is_cc_test_mode = bool(cc_mode.is_test_mode or (txn.order_id or "").startswith("MOCKCC") or (txn.mdr_config_snapshot or {}).get("is_mock"))
        vendor = await cls.resolve_active_vendor(
            db, txn.company_ref_id, txn.category_ref_id, txn.service_ref_id, txn.biller_ref_id
        )
        if is_cc_test_mode:
            effective_scenario = (mock_scenario or "SUCCESS").strip().upper() if (allow_mock_scenario_control and mock_scenario) else "SUCCESS"
            res = cls._mock_cc_vendor_response("/BbpsCheckStatus", {"OrderId": txn.order_id}, mock_scenario=effective_scenario)
        else:
            res = await cls._post_vendor(vendor, "/BbpsCheckStatus", {"OrderId": txn.order_id})

        dc = res.get("dataContent")
        if isinstance(dc, dict):
            inner = str(dc.get("status") or res.get("status") or "").strip().upper()
            txn.bbps_operator_id = dc.get("OperatorId") or txn.bbps_operator_id
            txn.bbps_txn_id = dc.get("TransactionId") or txn.bbps_txn_id
        elif isinstance(dc, str):
            inner = dc.strip().upper()
        else:
            inner = str(res.get("status") or "").strip().upper()

        db.add(
            BbpsStatusCheckHistoryModel(
                bbps_transactions_ref_id=txn.bbps_transactions_ref_id,
                company_ref_id=txn.company_ref_id,
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                vendor_ref_id=txn.vendor_ref_id,
                category_ref_id=txn.category_ref_id,
                service_ref_id=txn.service_ref_id,
                biller_ref_id=txn.biller_ref_id,
                order_id=txn.order_id,
                checked_status=inner,
                response_payload=res,
            )
        )

        if inner in ("SUCCESS", "COMPLETED"):
            txn.bbps_status = "SUCCESS"
            txn.status_message = res.get("statusMsg") or "Transaction Successful"
        elif inner in ("PENDING", "TUP"):
            txn.bbps_status = "PENDING"
            txn.status_message = res.get("statusMsg") or "Transaction Pending"
        elif inner in ("FAILED", "FAILURE", "ERR"):
            txn.status_message = res.get("statusMsg") or "Transaction Failed"
            await cls._execute_exact_reversal(db, txn, actor_email=actor_email, reason=txn.status_message)

        if not (bool((txn.order_id or "").startswith("MOCKCC") or (txn.mdr_config_snapshot or {}).get("is_mock"))):
            from app.application.commercial_charges_service import CommercialChargesService
            await CommercialChargesService.update_snapshot_status(
                db, txn.order_id, "REVERSED" if txn.reversal_status == "REVERSED" else txn.bbps_status
            )

        await cls._audit(db, txn, "STATUS_CHECK", actor_email, {"checked_status": inner})
        await db.commit()
        await db.refresh(txn)
        return cls.serialize_transaction(txn)

    @classmethod
    async def _execute_exact_reversal(
        cls,
        db: AsyncSession,
        txn: BbpsTransactionModel,
        actor_email: str,
        reason: Optional[str] = None,
    ) -> None:
        if txn.wallet_debit_status != "SUCCESS":
            txn.bbps_status = "FAILED"
            return

        existing_rev = (
            await db.execute(
                select(BbpsReversalHistoryModel).where(
                    BbpsReversalHistoryModel.bbps_transactions_ref_id == txn.bbps_transactions_ref_id,
                    BbpsReversalHistoryModel.reversal_status == "REVERSED",
                )
            )
        ).scalars().first()
        if (txn.reversal_status == "REVERSED" and txn.reversal_txn_id) or existing_rev:
            txn.bbps_status = "REVERSED"
            txn.reversal_status = "REVERSED"
            if not txn.reversal_txn_id:
                txn.reversal_txn_id = existing_rev.reversal_txn_id if existing_rev else f"REV-{txn.order_id}"
            return

        rev_ref_id = f"REV-{txn.order_id}"
        is_test_txn = bool(
            (txn.order_id or "").startswith("MOCKCC")
            or (txn.mdr_config_snapshot or {}).get("is_mock")
            or (txn.wallet_debit_txn_id or "").startswith("TCC-")
        )
        if is_test_txn:
            test_rev = await ServiceTestWalletEngine.adjust_balance(
                db,
                cmp_ref_id=txn.company_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                user_ref_id=txn.user_ref_id,
                retailer_uuid=txn.user_uuid,
                retailer_code=txn.user_code,
                order_id=txn.order_id,
                ledger_txn_id=f"TREV-{txn.order_id}",
                entry_type="CREDIT",
                amount=float(_d2(txn.total_debit)),
                service_name="BBPS_CC_REVERSAL_TEST",
                narration=f"[TEST MODE] Reversal for BBPS {txn.service_name} – Original TID: {txn.order_id}",
                mock_scenario="REVERSED",
                principal_amount=float(_d2(txn.bill_amount)),
                service_fee_amount=float(_d2(txn.service_charge)),
                gst_amount=float(_d2(txn.gst_amount)),
            )
            if not test_rev.success and test_rev.error_code != "DUPLICATE_TRANSACTION":
                txn.bbps_status = "FAILED"
                txn.reversal_status = "FAILED"
                return
            txn.bbps_status = "REVERSED"
            txn.reversal_txn_id = rev_ref_id
            txn.reversal_status = "REVERSED"
            txn.reversal_amount = float(_d2(txn.total_debit))
        else:
            rev_dto = WalletAdjustmentDTO(
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                retailer_code=txn.user_code,
                user_id=str(txn.user_uuid),
                entry_type="CREDIT",
                amount=float(_d2(txn.total_debit)),
                payout_amount=float(_d2(txn.bill_amount)),
                charge_amount=float(_d2(txn.service_charge)),
                gst_amount=float(_d2(txn.gst_amount)),
                service_name="BBPS",
                wallet_type="MAIN",
                user_type="RETAILER",
                txn_id=txn.order_id,
                ref_id=rev_ref_id,
                table_ref_id=str(txn.public_id),
                company_ref_id=txn.company_ref_id,
                narration=f"Reversal for BBPS {txn.service_name} – Original TID: {txn.order_id}",
                actor_id=str(txn.user_uuid),
                actor_name=actor_email,
            )
            rev_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, rev_dto)
            if rev_res.success or rev_res.error_code == "DUPLICATE_TRANSACTION":
                txn.bbps_status = "REVERSED"
                txn.reversal_txn_id = rev_ref_id
                txn.reversal_status = "REVERSED"
                txn.reversal_amount = float(_d2(txn.total_debit))
            else:
                txn.bbps_status = "FAILED"
                txn.reversal_status = "FAILED"

        db.add(
            BbpsReversalHistoryModel(
                bbps_transactions_ref_id=txn.bbps_transactions_ref_id,
                company_ref_id=txn.company_ref_id,
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                vendor_ref_id=txn.vendor_ref_id,
                category_ref_id=txn.category_ref_id,
                service_ref_id=txn.service_ref_id,
                biller_ref_id=txn.biller_ref_id,
                order_id=txn.order_id,
                reversal_txn_id=rev_ref_id,
                reversal_amount=float(_d2(txn.total_debit)),
                reversal_status=txn.reversal_status,
                reason=reason,
            )
        )
        await cls._audit(db, txn, "REVERSAL_EXECUTED", actor_email, {"reversal_txn_id": rev_ref_id, "reversal_status": txn.reversal_status})

    @staticmethod
    def serialize_transaction(t: BbpsTransactionModel) -> Dict[str, Any]:
        return {
            "bbps_transactions_ref_id": t.bbps_transactions_ref_id,
            "public_id": str(t.public_id),
            "order_id": t.order_id,
            "company_ref_id": t.company_ref_id,
            "user_ref_id": t.user_ref_id,
            "user_type_ref_id": t.user_type_ref_id,
            "vendor_ref_id": t.vendor_ref_id,
            "category_ref_id": t.category_ref_id,
            "service_ref_id": t.service_ref_id,
            "biller_ref_id": t.biller_ref_id,
            "retailer_ref_id": t.user_ref_id,
            "retailer_code": t.user_code,
            "retailer_name": t.user_name,
            "vendor_code": t.vendor_code,
            "category_name": t.category_name,
            "service_name": t.service_name,
            "biller_id": t.biller_id,
            "biller_name": t.biller_name,
            "masked_card_number": t.masked_identifier,
            "masked_identifier": t.masked_identifier,
            "masked_mobile": t.masked_mobile,
            "customer_name": t.customer_name,
            "fetch_ref_id": t.fetch_ref_id,
            "bill_number": t.bill_number,
            "bill_date": t.bill_date,
            "due_date": t.due_date,
            "bill_period": t.bill_period,
            "outstanding_amount": float(t.outstanding_amount),
            "original_outstanding_amount": float(t.outstanding_amount),
            "min_amount_due": float(t.min_amount_due),
            "payment_mode": (t.mdr_config_snapshot or {}).get("payment_mode", "FULL"),
            "min_permissible_amount": float(t.min_permissible_amount),
            "max_permissible_amount": float(t.max_permissible_amount),
            "bill_amount": float(t.bill_amount),
            "service_charge": float(t.service_charge),
            "gst_amount": float(t.gst_amount),
            "total_debit": float(t.total_debit),
            "mdr_config_snapshot": {
                k: v for k, v in (t.mdr_config_snapshot or {}).items() if not str(k).startswith("_")
            } if t.mdr_config_snapshot else None,
            "wallet_debit_txn_id": t.wallet_debit_txn_id,
            "wallet_debit_status": t.wallet_debit_status,
            "wallet_balance_before": float(t.wallet_balance_before) if t.wallet_balance_before is not None else None,
            "wallet_balance_after": float(t.wallet_balance_after) if t.wallet_balance_after is not None else None,
            "reversal_txn_id": t.reversal_txn_id,
            "reversal_status": t.reversal_status,
            "reversal_amount": float(t.reversal_amount) if t.reversal_amount is not None else None,
            "bbps_operator_id": t.bbps_operator_id,
            "bbps_txn_id": t.bbps_txn_id,
            "bbps_status": t.bbps_status,
            "status_message": t.status_message,
            "is_mock": bool((t.order_id or "").startswith("MOCKCC") or (t.mdr_config_snapshot or {}).get("is_mock")),
            "execution_mode": "TEST" if ((t.order_id or "").startswith("MOCKCC") or (t.mdr_config_snapshot or {}).get("is_mock")) else "LIVE",
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        }


bbps_unified_service = BbpsUnifiedService()
