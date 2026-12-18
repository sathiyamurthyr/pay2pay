"""
Isolated Enterprise Mobile Prepaid & Postpaid Recharge Service (EarthlyPath).

Key guarantees:
- Strict tenant & user scoping using server-derived (cmp_ref_id, user_type_ref_id, user_ref_id).
- Reuses WalletBalanceAdjustmentService for atomic wallet debits, exact reversals,
  and idempotent post-SUCCESS retailer commission credits.
- Prepaid recharges validate selected plans against live EarthlyPath /PlanFetchApi cache
  unless admin explicitly authorizes custom prepaid amounts for the company.
- Postpaid payments strictly lock and consume server-persisted bill-fetch records from
  EarthlyPath /DoPostpaidBillFetch using billValidationId and fetched billAmount.
- Never stores or exposes unmasked provider credentials or database schema details.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from sqlalchemy import and_, asc, bindparam, case, desc, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.earthlypath_recharge_client import (
    EarthlyPathCredentials,
    EarthlyPathNormalizedStatus,
)
from app.application.mobile_recharge_provider import (
    MOCK_SCENARIO_DEFINITIONS,
    MobileRechargeProviderResolver,
    RechargeEnvironmentConfig,
    normalize_mock_scenario,
    resolve_recharge_environment,
)
from app.application.ledger_standardization import sanitize_customer_recharge_message
from app.application.wallet_balance_service import (
    WalletAdjustmentDTO,
    WalletAdjustmentResult,
    WalletBalanceAdjustmentService,
)
from app.infrastructure.db.bbps_models import BbpsVendorModel
from app.infrastructure.db.customer_models import CustomerServiceConfigurationModel
from app.infrastructure.db.mobile_recharge_models import (
    MobileRechargeAuditLogModel,
    MobileRechargeBillFetchModel,
    MobileRechargeCircleModel,
    MobileRechargeMockWalletLedgerModel,
    MobileRechargeMockWalletModel,
    MobileRechargeOperatorModel,
    MobileRechargePlanCacheModel,
    MobileRechargeRuleConfigModel,
    MobileRechargeTransactionModel,
    MobileRechargeVendorConfigModel,
)
from app.infrastructure.db.models import CompanyModel, RetailerModel

logger = logging.getLogger("mobile_recharge_service")

# Exact 40 telecom circles documented in EarthlyPath Api-Documentation.html
EARTHLYPATH_CIRCLES: List[Tuple[str, str, int]] = [
    ("1", "Gujarat", 1),
    ("2", "Andhra Pradesh", 2),
    ("3", "Assam", 3),
    ("4", "Bihar", 4),
    ("5", "Chennai", 5),
    ("6", "Delhi", 6),
    ("7", "Haryana", 7),
    ("8", "Himachal Pradesh", 8),
    ("9", "Jammu & Kashmir", 9),
    ("10", "Karnataka", 10),
    ("11", "Kerala", 11),
    ("12", "Kolkata", 12),
    ("13", "Maharashtra & Goa (except Mumbai)", 13),
    ("14", "Madhya Pradesh", 14),
    ("15", "Mumbai", 15),
    ("16", "North East", 16),
    ("17", "Orissa", 17),
    ("18", "Punjab", 18),
    ("19", "Rajasthan", 19),
    ("20", "Tamil Nadu", 20),
    ("21", "Uttar Pradesh", 21),
    ("22", "Andman & Nicobar", 22),
    ("23", "West Bengal", 23),
    ("24", "Jharkhand", 24),
    ("25", "Chhattisgarh", 25),
    ("26", "Uttrakhand", 26),
    ("27", "Arunachal Pradesh", 27),
    ("28", "Chandigarh", 28),
    ("29", "Dadra & Nagar Haveli", 29),
    ("30", "Daman & Diu", 30),
    ("31", "Lakshadweep", 31),
    ("32", "Manipur", 32),
    ("33", "Meghalaya", 33),
    ("34", "Mizoram", 34),
    ("35", "Nagaland", 35),
    ("36", "Puducherry", 36),
    ("37", "Sikkim", 37),
    ("38", "Telangana", 38),
    ("39", "Tripura", 39),
    ("40", "ODISHA", 40),
]

# Official EarthlyPath OpCodes verified from https://partner.earthlypath.com/Api-Documentation.html
# All standard Prepaid & Postpaid operators are enabled by default and can be disabled from Admin.
DEFAULT_OPERATOR_LOGOS_BY_CODE: Dict[str, str] = {
    "JIO": "/operator-logos/jio.svg",
    "JIO_POSTPAID": "/operator-logos/jio.svg",
    "AIRTEL": "/operator-logos/airtel.svg",
    "AIRTEL_POSTPAID": "/operator-logos/airtel.svg",
    "VI": "/operator-logos/vi.svg",
    "VI_POSTPAID": "/operator-logos/vi.svg",
    "VODAFONE": "/operator-logos/vi.svg",
    "IDEA": "/operator-logos/vi.svg",
    "BSNL": "/operator-logos/bsnl.svg",
    "BSNL_POSTPAID": "/operator-logos/bsnl.svg",
    "MTNL": "/operator-logos/mtnl.svg",
    "MTNL_POSTPAID": "/operator-logos/mtnl.svg",
}

DEFAULT_OPERATOR_LOGOS_BY_EP_CODE: Dict[str, str] = {
    "156": "/operator-logos/jio.svg",
    "159": "/operator-logos/jio.svg",
    "182": "/operator-logos/airtel.svg",
    "157": "/operator-logos/airtel.svg",
    "185": "/operator-logos/vi.svg",
    "160": "/operator-logos/vi.svg",
    "183": "/operator-logos/bsnl.svg",
    "158": "/operator-logos/bsnl.svg",
    "184": "/operator-logos/mtnl.svg",
}


def _resolve_default_operator_logo(
    operator_code: Optional[str] = None,
    earthlypath_op_code: Optional[str] = None,
) -> Optional[str]:
    ep_clean = (earthlypath_op_code or "").strip()
    if ep_clean and ep_clean in DEFAULT_OPERATOR_LOGOS_BY_EP_CODE:
        return DEFAULT_OPERATOR_LOGOS_BY_EP_CODE[ep_clean]
    code_clean = (operator_code or "").strip().upper()
    if code_clean and code_clean in DEFAULT_OPERATOR_LOGOS_BY_CODE:
        return DEFAULT_OPERATOR_LOGOS_BY_CODE[code_clean]
    return None


DEFAULT_OPERATORS: List[Dict[str, Any]] = [
    {
        "service_mode": "PREPAID",
        "operator_code": "JIO",
        "operator_name": "Reliance Jio",
        "earthlypath_op_code": "156",
        "logo_url": "/operator-logos/jio.svg",
        "is_verified_code": True,
        "supports_plan_fetch": True,
        "supports_bill_fetch": False,
        "is_active": True,
        "display_order": 1,
    },
    {
        "service_mode": "PREPAID",
        "operator_code": "AIRTEL",
        "operator_name": "Bharti Airtel",
        "earthlypath_op_code": "182",
        "logo_url": "/operator-logos/airtel.svg",
        "is_verified_code": True,
        "supports_plan_fetch": True,
        "supports_bill_fetch": False,
        "is_active": True,
        "display_order": 2,
    },
    {
        "service_mode": "PREPAID",
        "operator_code": "VI",
        "operator_name": "Vodafone Idea (Vi)",
        "earthlypath_op_code": "185",
        "logo_url": "/operator-logos/vi.svg",
        "is_verified_code": True,
        "supports_plan_fetch": True,
        "supports_bill_fetch": False,
        "is_active": True,
        "display_order": 3,
    },
    {
        "service_mode": "PREPAID",
        "operator_code": "BSNL",
        "operator_name": "BSNL Mobile",
        "earthlypath_op_code": "183",
        "logo_url": "/operator-logos/bsnl.svg",
        "is_verified_code": True,
        "supports_plan_fetch": True,
        "supports_bill_fetch": False,
        "is_active": True,
        "display_order": 4,
    },
    {
        "service_mode": "PREPAID",
        "operator_code": "MTNL",
        "operator_name": "MTNL Mobile",
        "earthlypath_op_code": "184",
        "logo_url": "/operator-logos/mtnl.svg",
        "is_verified_code": True,
        "supports_plan_fetch": True,
        "supports_bill_fetch": False,
        "is_active": True,
        "display_order": 5,
    },
    {
        "service_mode": "POSTPAID",
        "operator_code": "JIO_POSTPAID",
        "operator_name": "Jio Postpaid",
        "earthlypath_op_code": "159",
        "logo_url": "/operator-logos/jio.svg",
        "is_verified_code": True,
        "supports_plan_fetch": False,
        "supports_bill_fetch": True,
        "is_active": True,
        "display_order": 11,
    },
    {
        "service_mode": "POSTPAID",
        "operator_code": "AIRTEL_POSTPAID",
        "operator_name": "Airtel Postpaid",
        "earthlypath_op_code": "157",
        "logo_url": "/operator-logos/airtel.svg",
        "is_verified_code": True,
        "supports_plan_fetch": False,
        "supports_bill_fetch": True,
        "is_active": True,
        "display_order": 12,
    },
    {
        "service_mode": "POSTPAID",
        "operator_code": "VI_POSTPAID",
        "operator_name": "Vi Postpaid",
        "earthlypath_op_code": "160",
        "logo_url": "/operator-logos/vi.svg",
        "is_verified_code": True,
        "supports_plan_fetch": False,
        "supports_bill_fetch": True,
        "is_active": True,
        "display_order": 13,
    },
    {
        "service_mode": "POSTPAID",
        "operator_code": "BSNL_POSTPAID",
        "operator_name": "BSNL Postpaid",
        "earthlypath_op_code": "158",
        "logo_url": "/operator-logos/bsnl.svg",
        "is_verified_code": True,
        "supports_plan_fetch": False,
        "supports_bill_fetch": True,
        "is_active": True,
        "display_order": 14,
    },
]

PLAN_CACHE_TTL_HOURS = 6
BILL_FETCH_TTL_MINUTES = 30
DUPLICATE_WINDOW_SECONDS = 60


def _d2(val: Any) -> Decimal:
    return Decimal(str(val or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _mask_mobile(mobile: str) -> str:
    digits = "".join(ch for ch in (mobile or "") if ch.isdigit())
    if len(digits) <= 4:
        return "XXXXXX"
    return f"{'X' * (len(digits) - 4)}{digits[-4:]}"


def _mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}...{s[-4:]}"


def _clean_mobile(mobile: str) -> str:
    digits = "".join(ch for ch in (mobile or "").strip() if ch.isdigit())
    if len(digits) != 10:
        raise ValueError("Enter a valid 10-digit mobile number.")
    return digits


def _compute_percent_or_fixed(amount: Decimal, kind: str, value: Any, fixed_extra: Any = 0) -> Decimal:
    k = (kind or "NONE").strip().upper()
    v = Decimal(str(value or "0"))
    fx = _d2(fixed_extra)
    if k == "NONE":
        return Decimal("0.00")
    if k == "PERCENTAGE":
        return (amount * v / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if k == "FIXED":
        return _d2(v if v > Decimal("0.00") else fx)
    if k == "PERCENT_PLUS_FIXED":
        pct = (amount * v / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return (pct + fx).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return Decimal("0.00")


def _extract_provider_error(raw: Dict[str, Any], default: str) -> str:
    return str(raw.get("statusMsg") or raw.get("message") or raw.get("error") or default).strip()


class MobileRechargeService:
    _tables_created: bool = False
    _seeded_companies: set[int] = set()

    @classmethod
    def reset_runtime_cache(cls) -> None:
        cls._tables_created = False
        cls._seeded_companies.clear()

    @classmethod
    async def ensure_company_ready(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        actor_user_type_ref_id: int = 1,
        actor_user_ref_id: int = 0,
    ) -> None:
        if not cls._tables_created:
            try:
                conn = await db.connection()
                await conn.run_sync(
                    lambda sc: (
                        MobileRechargeVendorConfigModel.__table__.create(sc, checkfirst=True),
                        MobileRechargeOperatorModel.__table__.create(sc, checkfirst=True),
                        MobileRechargeCircleModel.__table__.create(sc, checkfirst=True),
                        MobileRechargeRuleConfigModel.__table__.create(sc, checkfirst=True),
                        MobileRechargePlanCacheModel.__table__.create(sc, checkfirst=True),
                        MobileRechargeBillFetchModel.__table__.create(sc, checkfirst=True),
                        MobileRechargeTransactionModel.__table__.create(sc, checkfirst=True),
                        MobileRechargeAuditLogModel.__table__.create(sc, checkfirst=True),
                        MobileRechargeMockWalletModel.__table__.create(sc, checkfirst=True),
                        MobileRechargeMockWalletLedgerModel.__table__.create(sc, checkfirst=True),
                    )
                )
                if conn.dialect.name == "postgresql":
                    for ddl in (
                        "ALTER TABLE mobile_recharge_rule_configs ADD COLUMN IF NOT EXISTS vendor_commission_type VARCHAR(20) NOT NULL DEFAULT 'PERCENTAGE'",
                        "ALTER TABLE mobile_recharge_rule_configs ADD COLUMN IF NOT EXISTS vendor_commission_value NUMERIC(10,4) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE mobile_recharge_rule_configs ADD COLUMN IF NOT EXISTS vendor_gst_applicable BOOLEAN NOT NULL DEFAULT TRUE",
                        "ALTER TABLE mobile_recharge_rule_configs ADD COLUMN IF NOT EXISTS vendor_gst_rate NUMERIC(6,2) NOT NULL DEFAULT 18.0",
                        "ALTER TABLE mobile_recharge_rule_configs ADD COLUMN IF NOT EXISTS company_commission_type VARCHAR(20) NOT NULL DEFAULT 'PERCENTAGE'",
                        "ALTER TABLE mobile_recharge_rule_configs ADD COLUMN IF NOT EXISTS company_commission_value NUMERIC(10,4) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE mobile_recharge_rule_configs ADD COLUMN IF NOT EXISTS company_gst_applicable BOOLEAN NOT NULL DEFAULT TRUE",
                        "ALTER TABLE mobile_recharge_rule_configs ADD COLUMN IF NOT EXISTS company_gst_rate NUMERIC(6,2) NOT NULL DEFAULT 18.0",
                        "ALTER TABLE mobile_recharge_transactions ADD COLUMN IF NOT EXISTS vendor_commission_amount NUMERIC(12,2) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE mobile_recharge_transactions ADD COLUMN IF NOT EXISTS vendor_gst_amount NUMERIC(12,2) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE mobile_recharge_transactions ADD COLUMN IF NOT EXISTS company_commission_amount NUMERIC(12,2) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE mobile_recharge_transactions ADD COLUMN IF NOT EXISTS company_gst_amount NUMERIC(12,2) NOT NULL DEFAULT 0.0",
                        "ALTER TABLE mobile_recharge_transactions ADD COLUMN IF NOT EXISTS execution_environment VARCHAR(20) NOT NULL DEFAULT 'PROD'",
                        "ALTER TABLE mobile_recharge_transactions ADD COLUMN IF NOT EXISTS execution_mode VARCHAR(20) NOT NULL DEFAULT 'LIVE'",
                        "ALTER TABLE mobile_recharge_transactions ADD COLUMN IF NOT EXISTS is_mock BOOLEAN NOT NULL DEFAULT FALSE",
                        "ALTER TABLE mobile_recharge_transactions ADD COLUMN IF NOT EXISTS mock_scenario VARCHAR(50)",
                        "ALTER TABLE mobile_recharge_bill_fetches ADD COLUMN IF NOT EXISTS execution_environment VARCHAR(20) NOT NULL DEFAULT 'PROD'",
                        "ALTER TABLE mobile_recharge_bill_fetches ADD COLUMN IF NOT EXISTS execution_mode VARCHAR(20) NOT NULL DEFAULT 'LIVE'",
                        "ALTER TABLE mobile_recharge_bill_fetches ADD COLUMN IF NOT EXISTS is_mock BOOLEAN NOT NULL DEFAULT FALSE",
                    ):
                        await conn.execute(text(ddl))
                await db.commit()
            except Exception as exc:
                await db.rollback()
                logger.warning("Mobile recharge schema creation note: %s", exc)
            cls._tables_created = True

        if cmp_ref_id in cls._seeded_companies:
            return

        # Seed Circles idempotently for this company
        existing_circles = {
            c.circle_id
            for c in (
                await db.execute(
                    select(MobileRechargeCircleModel).where(
                        MobileRechargeCircleModel.cmp_ref_id == cmp_ref_id
                    )
                )
            ).scalars().all()
        }
        for cid, cname, order in EARTHLYPATH_CIRCLES:
            if cid not in existing_circles:
                db.add(
                    MobileRechargeCircleModel(
                        cmp_ref_id=cmp_ref_id,
                        user_type_ref_id=actor_user_type_ref_id,
                        user_ref_id=actor_user_ref_id,
                        circle_id=cid,
                        circle_name=cname,
                        is_active=True,
                        display_order=order,
                    )
                )

        # Seed Default Operators idempotently for this company; promote untouched system seeds to active by default
        existing_op_rows = (
            await db.execute(
                select(MobileRechargeOperatorModel).where(
                    MobileRechargeOperatorModel.cmp_ref_id == cmp_ref_id
                )
            )
        ).scalars().all()
        existing_ops = {(o.service_mode, o.operator_code): o for o in existing_op_rows}
        for op in DEFAULT_OPERATORS:
            key = (op["service_mode"], op["operator_code"])
            existing_row = existing_ops.get(key)
            if existing_row is None:
                db.add(
                    MobileRechargeOperatorModel(
                        cmp_ref_id=cmp_ref_id,
                        user_type_ref_id=actor_user_type_ref_id,
                        user_ref_id=actor_user_ref_id,
                        service_mode=op["service_mode"],
                        operator_code=op["operator_code"],
                        operator_name=op["operator_name"],
                        earthlypath_op_code=op["earthlypath_op_code"],
                        vendor_code="EARTHLYPATH",
                        is_verified_code=op["is_verified_code"],
                        supports_plan_fetch=op["supports_plan_fetch"],
                        supports_bill_fetch=op["supports_bill_fetch"],
                        logo_url=op.get("logo_url"),
                        is_active=op["is_active"],
                        display_order=op["display_order"],
                        created_by="SYSTEM_SEED",
                    )
                )
            else:
                if not existing_row.logo_url and op.get("logo_url"):
                    existing_row.logo_url = op["logo_url"]
                if (
                    existing_row.created_by == "SYSTEM_SEED"
                    and (not existing_row.earthlypath_op_code or existing_row.updated_by in (None, "SYSTEM_DEFAULT_ENABLE"))
                ):
                    # Sync official EarthlyPath OpCodes & default activation on untouched system-seeded rows
                    if not existing_row.earthlypath_op_code and op["earthlypath_op_code"]:
                        existing_row.earthlypath_op_code = op["earthlypath_op_code"]
                        existing_row.is_verified_code = bool(op["is_verified_code"])
                    if existing_row.updated_by in (None, "SYSTEM_DEFAULT_ENABLE") and not existing_row.is_active and op["is_active"]:
                        existing_row.is_active = True
                        existing_row.updated_by = "SYSTEM_DEFAULT_ENABLE"

        # Seed Default Company Rule Configs for PREPAID & POSTPAID (user_type_ref_id=2 Retailer)
        for mode in ("PREPAID", "POSTPAID"):
            existing_rule = (
                await db.execute(
                    select(MobileRechargeRuleConfigModel).where(
                        MobileRechargeRuleConfigModel.cmp_ref_id == cmp_ref_id,
                        MobileRechargeRuleConfigModel.user_type_ref_id == 2,
                        MobileRechargeRuleConfigModel.service_mode == mode,
                        MobileRechargeRuleConfigModel.operator_code.is_(None),
                    )
                )
            ).scalars().first()
            if not existing_rule:
                is_postpaid_default = mode == "POSTPAID"
                db.add(
                    MobileRechargeRuleConfigModel(
                        cmp_ref_id=cmp_ref_id,
                        user_type_ref_id=2,
                        user_ref_id=actor_user_ref_id,
                        service_mode=mode,
                        operator_code=None,
                        is_service_enabled=True,
                        allow_custom_prepaid_amount=False,
                        commission_type="FIXED",
                        commission_value=1.0,
                        vendor_commission_type="PERCENTAGE",
                        vendor_commission_value=0.30 if is_postpaid_default else 0.0,
                        vendor_gst_applicable=True,
                        vendor_gst_rate=18.0,
                        company_commission_type="PERCENTAGE",
                        company_commission_value=0.0,
                        company_gst_applicable=True,
                        company_gst_rate=18.0,
                        fee_type="NONE",
                        fee_value=0.0,
                        fixed_fee=0.0,
                        gst_percent=18.0,
                        min_amount=10.0,
                        max_amount=50000.0,
                        updated_by="SYSTEM_SEED",
                    )
                )

        await db.commit()
        cls._seeded_companies.add(cmp_ref_id)

    @classmethod
    async def _log_audit(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        event_type: str,
        actor_email: Optional[str],
        transaction_ref_id: Optional[int] = None,
        order_id: Optional[str] = None,
        request_payload: Optional[Dict[str, Any]] = None,
        response_payload: Optional[Dict[str, Any]] = None,
        remarks: Optional[str] = None,
    ) -> None:
        safe_req = (
            {k: v for k, v in request_payload.items() if k not in ("tokenKey", "authorised_key", "mpin")}
            if request_payload
            else None
        )
        db.add(
            MobileRechargeAuditLogModel(
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                transaction_ref_id=transaction_ref_id,
                order_id=order_id,
                event_type=event_type,
                actor_email=actor_email,
                request_payload=safe_req,
                response_payload=response_payload,
                remarks=remarks,
            )
        )

    @classmethod
    async def _check_platform_service_enabled(
        cls,
        db: AsyncSession,
        cmp_ref_id: int,
        service_mode: str,
    ) -> None:
        """
        Respects both platform RECHARGE toggle AND company-level PREPAID/POSTPAID rule toggle.
        """
        cfg_rows = (
            await db.execute(
                select(CustomerServiceConfigurationModel).where(
                    CustomerServiceConfigurationModel.is_deleted == False,
                    CustomerServiceConfigurationModel.service_code.in_(
                        ["RECHARGE", f"MOBILE_{service_mode.upper()}"]
                    ),
                    or_(
                        CustomerServiceConfigurationModel.company_ref_id == cmp_ref_id,
                        CustomerServiceConfigurationModel.company_ref_id.is_(None),
                    ),
                )
            )
        ).scalars().all()

        # Evaluate company-specific row first over global row
        by_code: Dict[str, CustomerServiceConfigurationModel] = {}
        for row in cfg_rows:
            code = row.service_code.upper()
            existing = by_code.get(code)
            if existing is None or row.company_ref_id == cmp_ref_id:
                by_code[code] = row

        for code in ("RECHARGE", f"MOBILE_{service_mode.upper()}"):
            cfg = by_code.get(code)
            if cfg is not None and not bool(cfg.is_enabled):
                raise PermissionError(
                    f"Mobile {service_mode.title()} service is currently disabled for your company."
                )

    @classmethod
    async def _resolve_vendor_credentials(
        cls,
        db: AsyncSession,
        cmp_ref_id: int,
    ) -> Tuple[EarthlyPathCredentials, Optional[MobileRechargeVendorConfigModel]]:
        """
        Resolves company-scoped EarthlyPath credentials:
        1. Dedicated MobileRechargeVendorConfigModel for cmp_ref_id
        2. Read-only fallback to active company-scoped BbpsVendorModel (EARTHLYPATH) if configured
        """
        dedicated = (
            await db.execute(
                select(MobileRechargeVendorConfigModel).where(
                    MobileRechargeVendorConfigModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeVendorConfigModel.vendor_code == "EARTHLYPATH",
                )
            )
        ).scalars().first()

        if dedicated:
            if not dedicated.is_active:
                raise ValueError("EarthlyPath mobile recharge provider is currently disabled for this company.")
            if dedicated.authorised_key and dedicated.token_key:
                return (
                    EarthlyPathCredentials(
                        base_url=dedicated.base_url,
                        authorised_key=dedicated.authorised_key,
                        token_key=dedicated.token_key,
                        timeout_seconds=int(dedicated.timeout_seconds or 30),
                    ),
                    dedicated,
                )

        # Read-only fallback to existing company BBPS vendor credentials (same EarthlyPath partner keys)
        bbps_vendor = (
            await db.execute(
                select(BbpsVendorModel).where(
                    BbpsVendorModel.company_ref_id == cmp_ref_id,
                    BbpsVendorModel.is_active == True,
                    or_(
                        BbpsVendorModel.vendor_code == "EARTHLYPATH",
                        BbpsVendorModel.base_url.ilike("%earthlypath%"),
                    ),
                )
            )
        ).scalars().first()

        if bbps_vendor and bbps_vendor.authorised_key and bbps_vendor.token_key:
            return (
                EarthlyPathCredentials(
                    base_url=bbps_vendor.base_url,
                    authorised_key=bbps_vendor.authorised_key,
                    token_key=bbps_vendor.token_key,
                    timeout_seconds=int(dedicated.timeout_seconds if dedicated else 30),
                ),
                dedicated,
            )

        raise ValueError(
            "EarthlyPath API credentials (AuthorisedKey and tokenKey) are not configured for this company. "
            "Please configure them in Admin -> Mobile Recharge Configuration."
        )

    @classmethod
    async def _resolve_rule_and_amounts(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        service_mode: str,
        operator_code: Optional[str],
        principal_amount: Decimal,
    ) -> Tuple[MobileRechargeRuleConfigModel, Dict[str, Decimal]]:
        rules = (
            await db.execute(
                select(MobileRechargeRuleConfigModel).where(
                    MobileRechargeRuleConfigModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeRuleConfigModel.service_mode == service_mode.upper(),
                    MobileRechargeRuleConfigModel.user_type_ref_id.in_([user_type_ref_id, 2]),
                )
            )
        ).scalars().all()

        # Priority: (exact user_type + exact operator) > (exact user_type + default) > (retailer default)
        selected: Optional[MobileRechargeRuleConfigModel] = None
        best_score = -1
        op_upper = (operator_code or "").strip().upper()
        for r in rules:
            r_op = (r.operator_code or "").strip().upper()
            if r_op and r_op != op_upper:
                continue
            score = (2 if r.user_type_ref_id == user_type_ref_id else 0) + (1 if r_op else 0)
            if score > best_score:
                best_score = score
                selected = r

        if not selected:
            raise ValueError(f"Service rules not found for {service_mode}.")
        if not selected.is_service_enabled:
            raise PermissionError(
                f"Mobile {service_mode.title()} is disabled by administrator for your company."
            )

        min_a = _d2(selected.min_amount)
        max_a = _d2(selected.max_amount)
        if principal_amount < min_a or principal_amount > max_a:
            raise ValueError(f"Amount must be between ₹{min_a:.2f} and ₹{max_a:.2f}.")

        commission = _compute_percent_or_fixed(
            principal_amount, selected.commission_type, selected.commission_value
        )
        v_comm = _compute_percent_or_fixed(
            principal_amount, selected.vendor_commission_type, selected.vendor_commission_value
        )
        v_gst = (
            (v_comm * Decimal(str(selected.vendor_gst_rate or 0)) / Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if bool(selected.vendor_gst_applicable) and v_comm > Decimal("0.00")
            else Decimal("0.00")
        )
        c_comm = _compute_percent_or_fixed(
            principal_amount, selected.company_commission_type, selected.company_commission_value
        )
        c_gst = (
            (c_comm * Decimal(str(selected.company_gst_rate or 0)) / Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if bool(selected.company_gst_applicable) and c_comm > Decimal("0.00")
            else Decimal("0.00")
        )
        service_fee = _compute_percent_or_fixed(
            principal_amount, selected.fee_type, selected.fee_value, selected.fixed_fee
        )
        gst_pct = Decimal(str(selected.gst_percent if selected.gst_percent is not None else 18))
        fee_gst = (
            (service_fee * gst_pct / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if service_fee > Decimal("0.00")
            else Decimal("0.00")
        )
        commission_gst = (
            (commission * gst_pct / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if commission > Decimal("0.00")
            else Decimal("0.00")
        )
        total_gst = (fee_gst + commission_gst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        initial_debit = (principal_amount + service_fee + fee_gst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_debit_entries = (principal_amount + service_fee + fee_gst + commission_gst).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        total_credit_entries = commission.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        net_debit = (total_debit_entries - total_credit_entries).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        return selected, {
            "recharge_amount": principal_amount,
            "service_fee": service_fee,
            "fee_gst_amount": fee_gst,
            "commission_gst_amount": commission_gst,
            "gst_amount": total_gst,
            "commission_amount": commission,
            "vendor_commission_amount": v_comm,
            "vendor_gst_amount": v_gst,
            "company_commission_amount": c_comm,
            "company_gst_amount": c_gst,
            "initial_debit_amount": initial_debit,
            "total_debit_entries": total_debit_entries,
            "total_credit_entries": total_credit_entries,
            "total_debit_amount": net_debit,
            "net_debit_amount": net_debit,
        }

    @classmethod
    async def _resolve_mpin_config(
        cls,
        db: AsyncSession,
        *,
        retailer_uuid: Optional[uuid.UUID],
        cmp_ref_id: int,
    ) -> Dict[str, Any]:
        """Resolve retailer MPIN enabled state, lock state, and configured length (4 or 6)."""
        config: Dict[str, Any] = {
            "mpin_enabled": False,
            "mpin_locked": False,
            "mpin_length": 4,
            "max_attempts": 5,
            "failed_attempts": 0,
        }
        if not retailer_uuid:
            return config

        retailer = (
            await db.execute(
                select(RetailerModel).where(
                    RetailerModel.public_id == retailer_uuid,
                    RetailerModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not retailer:
            return config
        if retailer.company_ref_id and int(retailer.company_ref_id) != int(cmp_ref_id):
            return config

        has_mpin = bool(retailer.mpin_hash)
        pin_length = 4

        try:
            from app.infrastructure.db.payout_workflow_models import CustomerPinModel

            cp = (
                await db.execute(
                    select(CustomerPinModel).where(
                        CustomerPinModel.customer_id == retailer.public_id,
                        CustomerPinModel.is_deleted == False,
                    )
                )
            ).scalars().first()
            if cp and cp.pin_length in (4, 6):
                pin_length = int(cp.pin_length)
                if cp.hashed_pin:
                    has_mpin = True
        except Exception:
            pass

        if not has_mpin:
            try:
                from app.infrastructure.db.customer_models import CustomerModel

                cust = (
                    await db.execute(
                        select(CustomerModel).where(
                            CustomerModel.public_id == retailer.public_id,
                            CustomerModel.is_deleted == False,
                        )
                    )
                ).scalars().first()
                if cust and cust.mpin_hash:
                    has_mpin = True
            except Exception:
                pass

        if not has_mpin:
            try:
                from app.infrastructure.db.session_security_models import UserSecuritySettingsModel

                sec = (
                    await db.execute(
                        select(UserSecuritySettingsModel).where(
                            UserSecuritySettingsModel.user_id == retailer.public_id,
                            UserSecuritySettingsModel.is_deleted == False,
                        )
                    )
                ).scalars().first()
                if sec and sec.security_pin_hash:
                    has_mpin = True
            except Exception:
                pass

        if retailer.retailer_code:
            try:
                from app.infrastructure.db.models import RegistrationDraftModel

                draft = (
                    await db.execute(
                        select(RegistrationDraftModel)
                        .where(RegistrationDraftModel.registration_id == str(retailer.retailer_code))
                        .order_by(desc(RegistrationDraftModel.last_activity_at))
                    )
                ).scalars().first()
                if draft and isinstance(draft.draft_data, dict):
                    dl = draft.draft_data.get("mpin_length")
                    if dl in (4, 6):
                        pin_length = int(dl)
            except Exception:
                pass

        config["mpin_enabled"] = bool(has_mpin)
        config["mpin_locked"] = bool(retailer.mpin_locked)
        config["mpin_length"] = pin_length
        config["max_attempts"] = int(retailer.mpin_max_attempts or 5)
        config["failed_attempts"] = int(retailer.mpin_failed_attempts or 0)
        return config

    @classmethod
    async def _verify_optional_mpin(
        cls,
        db: AsyncSession,
        *,
        retailer_uuid: uuid.UUID,
        cmp_ref_id: int,
        mpin: Optional[str],
    ) -> None:
        from app.application.retailer_mpin_service import RetailerMpinService

        retailer = (
            await db.execute(
                select(RetailerModel).where(
                    RetailerModel.public_id == retailer_uuid,
                    RetailerModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not retailer:
            if mpin:
                raise PermissionError("Retailer profile not found.")
            return
        if retailer.company_ref_id and int(retailer.company_ref_id) != int(cmp_ref_id):
            raise PermissionError("Cross-company retailer mismatch.")
        if retailer.mpin_locked:
            raise PermissionError("Retailer MPIN is locked. Please contact administrator.")

        mpin_cfg = await cls._resolve_mpin_config(
            db, retailer_uuid=retailer_uuid, cmp_ref_id=cmp_ref_id
        )
        if not mpin_cfg["mpin_enabled"]:
            return
        if not mpin or not str(mpin).strip():
            raise PermissionError("Operator MPIN is required.")
        await RetailerMpinService.verify_retailer_mpin(db, retailer.public_id, str(mpin).strip())

    @staticmethod
    def _authorize_and_resolve_mock_scenario(
        *,
        env_cfg: RechargeEnvironmentConfig,
        mock_scenario: Optional[str],
        allow_mock_scenario_control: bool,
    ) -> Optional[str]:
        if mock_scenario is None or not str(mock_scenario).strip():
            return "SUCCESS" if env_cfg.is_mock else None
        if not env_cfg.is_mock:
            raise PermissionError(
                "Mock testing scenarios are strictly prohibited in live production mode."
            )
        if not allow_mock_scenario_control:
            raise PermissionError(
                "Mock scenario selection is restricted to authorized development/testing users."
            )
        return normalize_mock_scenario(mock_scenario)

    @classmethod
    async def _get_or_init_mock_wallet(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
    ) -> MobileRechargeMockWalletModel:
        wallet = (
            await db.execute(
                select(MobileRechargeMockWalletModel).where(
                    MobileRechargeMockWalletModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeMockWalletModel.user_type_ref_id == user_type_ref_id,
                    MobileRechargeMockWalletModel.user_ref_id == user_ref_id,
                )
            )
        ).scalars().first()
        if not wallet:
            wallet = MobileRechargeMockWalletModel(
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                retailer_uuid=retailer_uuid,
                balance=100000.00,
            )
            db.add(wallet)
            await db.flush()
        return wallet

    @classmethod
    async def _get_effective_wallet_balance(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        is_mock: bool,
    ) -> Decimal:
        if is_mock:
            wallet = await cls._get_or_init_mock_wallet(
                db,
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                retailer_uuid=retailer_uuid,
            )
            return _d2(wallet.balance)
        return _d2(await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, retailer_uuid))

    @classmethod
    async def _execute_mock_wallet_adjustment(
        cls,
        db: AsyncSession,
        *,
        txn: MobileRechargeTransactionModel,
        entry_type: str,
        amount: float,
        ledger_txn_id: str,
        service_name: str,
        narration: str,
        commission_amount: float = 0.0,
        principal_amount: Optional[float] = None,
        service_fee_amount: Optional[float] = None,
        gst_amount: Optional[float] = None,
    ) -> WalletAdjustmentResult:
        """
        Executes isolated DEV/MOCK wallet debit/credit on MobileRechargeMockWalletModel.
        NEVER touches RetailerWalletModel, wallet_balance_update SP, or production ledgers.
        """
        wallet = await cls._get_or_init_mock_wallet(
            db,
            cmp_ref_id=txn.cmp_ref_id,
            user_type_ref_id=txn.user_type_ref_id,
            user_ref_id=txn.user_ref_id,
            retailer_uuid=txn.retailer_uuid,
        )
        amt_d = _d2(amount)
        p_comp = _d2(txn.recharge_amount if principal_amount is None else principal_amount)
        f_comp = _d2(txn.service_fee if service_fee_amount is None else service_fee_amount)
        g_comp = _d2(txn.gst_amount if gst_amount is None else gst_amount)
        before_d = _d2(wallet.balance)
        entry_up = entry_type.strip().upper()
        now_iso = datetime.now(timezone.utc).isoformat()

        if entry_up == "DEBIT":
            if before_d < amt_d:
                return WalletAdjustmentResult(
                    success=False,
                    txn_id=ledger_txn_id,
                    entry_type="DEBIT",
                    amount=float(amt_d),
                    payout_amount=float(p_comp),
                    charge_amount=float(f_comp),
                    gst_amount=float(g_comp),
                    balance_before=float(before_d),
                    balance_after=float(before_d),
                    status="FAILED",
                    error_code="INSUFFICIENT_MOCK_BALANCE",
                    error_message="Insufficient mock test wallet balance.",
                    service_name=service_name,
                    wallet_type="MOCK_SANDBOX",
                    user_ref_id=txn.user_ref_id,
                    user_type_ref_id=txn.user_type_ref_id,
                    user_code=txn.retailer_code,
                    user_name=txn.retailer_name,
                    narration=narration,
                    timestamp=now_iso,
                )
            after_d = (before_d - amt_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            after_d = (before_d + amt_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        wallet.balance = float(after_d)
        db.add(
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=txn.cmp_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                user_ref_id=txn.user_ref_id,
                retailer_uuid=txn.retailer_uuid,
                order_id=txn.order_id,
                txn_id=ledger_txn_id,
                entry_type=entry_up,
                service_name=service_name,
                amount=float(amt_d),
                principal_amount=float(p_comp),
                service_fee=float(f_comp),
                gst_amount=float(g_comp),
                commission_amount=float(_d2(commission_amount)),
                balance_before=float(before_d),
                balance_after=float(after_d),
                mock_scenario=txn.mock_scenario,
                narration=narration,
            )
        )
        await db.commit()
        return WalletAdjustmentResult(
            success=True,
            txn_id=ledger_txn_id,
            entry_type=entry_up,
            amount=float(amt_d),
            payout_amount=float(p_comp),
            charge_amount=float(f_comp),
            gst_amount=float(g_comp),
            balance_before=float(before_d),
            balance_after=float(after_d),
            status="SUCCESS",
            service_name=service_name,
            wallet_type="MOCK_SANDBOX",
            user_ref_id=txn.user_ref_id,
            user_type_ref_id=txn.user_type_ref_id,
            user_code=txn.retailer_code,
            user_name=txn.retailer_name,
            narration=narration,
            timestamp=now_iso,
        )

    # ------------------------------------------------------------------
    # Retailer Metadata & Lookup Endpoints
    # ------------------------------------------------------------------

    @classmethod
    async def get_catalog(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: Optional[uuid.UUID] = None,
        service_mode: Optional[str] = None,
        include_inactive: bool = False,
        allow_mock_scenario_control: bool = False,
    ) -> Dict[str, Any]:
        await cls.ensure_company_ready(
            db,
            cmp_ref_id=cmp_ref_id,
            actor_user_type_ref_id=user_type_ref_id,
            actor_user_ref_id=user_ref_id,
        )

        op_stmt = select(MobileRechargeOperatorModel).where(
            MobileRechargeOperatorModel.cmp_ref_id == cmp_ref_id
        )
        if service_mode:
            op_stmt = op_stmt.where(MobileRechargeOperatorModel.service_mode == service_mode.upper())
        if not include_inactive:
            op_stmt = op_stmt.where(MobileRechargeOperatorModel.is_active == True)
        ops = (
            await db.execute(
                op_stmt.order_by(
                    MobileRechargeOperatorModel.display_order.asc(),
                    MobileRechargeOperatorModel.operator_name.asc(),
                )
            )
        ).scalars().all()

        circles = (
            await db.execute(
                select(MobileRechargeCircleModel)
                .where(
                    MobileRechargeCircleModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeCircleModel.is_active == True,
                )
                .order_by(MobileRechargeCircleModel.display_order.asc())
            )
        ).scalars().all()

        rules = (
            await db.execute(
                select(MobileRechargeRuleConfigModel).where(
                    MobileRechargeRuleConfigModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeRuleConfigModel.user_type_ref_id == user_type_ref_id,
                )
            )
        ).scalars().all()

        prepaid_enabled = True
        postpaid_enabled = True
        try:
            await cls._check_platform_service_enabled(db, cmp_ref_id, "PREPAID")
        except PermissionError:
            prepaid_enabled = False
        try:
            await cls._check_platform_service_enabled(db, cmp_ref_id, "POSTPAID")
        except PermissionError:
            postpaid_enabled = False

        for r in rules:
            if r.operator_code is None:
                if r.service_mode == "PREPAID" and not r.is_service_enabled:
                    prepaid_enabled = False
                if r.service_mode == "POSTPAID" and not r.is_service_enabled:
                    postpaid_enabled = False

        mpin_config = await cls._resolve_mpin_config(
            db, retailer_uuid=retailer_uuid, cmp_ref_id=cmp_ref_id
        )

        try:
            from app.application.service_test_mode import ServiceTestModeGuard

            tm_cfg = await ServiceTestModeGuard.resolve(db, cmp_ref_id, "RECHARGE")
            env_cfg, _ = MobileRechargeProviderResolver.resolve(force_mock=tm_cfg.is_test_mode)
        except Exception:
            env_cfg = resolve_recharge_environment()
        if not env_cfg.recharge_enabled:
            prepaid_enabled = False
            postpaid_enabled = False

        mock_wallet_balance: Optional[float] = None
        if env_cfg.is_mock and retailer_uuid is not None:
            mock_bal_d = await cls._get_effective_wallet_balance(
                db,
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                retailer_uuid=retailer_uuid,
                is_mock=True,
            )
            await db.commit()
            mock_wallet_balance = float(mock_bal_d)

        can_control_scenarios = bool(env_cfg.is_mock and allow_mock_scenario_control)

        return {
            "prepaid_enabled": prepaid_enabled,
            "postpaid_enabled": postpaid_enabled,
            "is_mock_mode": env_cfg.is_mock,
            "recharge_enabled": env_cfg.recharge_enabled,
            "mode_label": (
                "DEV / MOCK"
                if env_cfg.is_mock
                else ("DISABLED" if not env_cfg.recharge_enabled else "LIVE")
            ),
            "can_select_mock_scenario": can_control_scenarios,
            "mock_scenarios": MOCK_SCENARIO_DEFINITIONS if can_control_scenarios else [],
            "mock_wallet_balance": mock_wallet_balance,
            "mpin_config": mpin_config,
            "operators": [
                {
                    "operator_ref_id": o.mobile_recharge_operators_ref_id,
                    "service_mode": o.service_mode,
                    "operator_code": o.operator_code,
                    "operator_name": o.operator_name,
                    "earthlypath_op_code": o.earthlypath_op_code if include_inactive else None,
                    "has_verified_provider_code": bool(o.is_verified_code and o.earthlypath_op_code),
                    "supports_plan_fetch": o.supports_plan_fetch,
                    "supports_bill_fetch": o.supports_bill_fetch,
                    "min_amount": float(o.min_amount),
                    "max_amount": float(o.max_amount),
                    "logo_url": o.logo_url or _resolve_default_operator_logo(o.operator_code, o.earthlypath_op_code),
                    "is_active": o.is_active,
                }
                for o in ops
            ],
            "circles": [
                {
                    "circle_ref_id": c.mobile_recharge_circles_ref_id,
                    "circle_id": c.circle_id,
                    "circle_name": c.circle_name,
                }
                for c in circles
            ],
            "rules": [
                {
                    "rule_ref_id": r.mobile_recharge_rule_configs_ref_id,
                    "user_type_ref_id": r.user_type_ref_id,
                    "service_mode": r.service_mode,
                    "operator_code": r.operator_code,
                    "is_service_enabled": r.is_service_enabled,
                    "allow_custom_prepaid_amount": r.allow_custom_prepaid_amount,
                    "commission_type": r.commission_type,
                    "commission_value": float(r.commission_value),
                    "vendor_commission_type": r.vendor_commission_type,
                    "vendor_commission_value": float(r.vendor_commission_value or 0),
                    "vendor_gst_applicable": bool(r.vendor_gst_applicable),
                    "vendor_gst_rate": float(r.vendor_gst_rate or 0),
                    "company_commission_type": r.company_commission_type,
                    "company_commission_value": float(r.company_commission_value or 0),
                    "company_gst_applicable": bool(r.company_gst_applicable),
                    "company_gst_rate": float(r.company_gst_rate or 0),
                    "fee_type": r.fee_type,
                    "fee_value": float(r.fee_value),
                    "fixed_fee": float(r.fixed_fee),
                    "gst_percent": float(r.gst_percent),
                    "min_amount": float(r.min_amount),
                    "max_amount": float(r.max_amount),
                }
                for r in rules
            ],
        }

    # ------------------------------------------------------------------
    # Prepaid Plan Fetch (EarthlyPath /PlanFetchApi)
    # ------------------------------------------------------------------

    @classmethod
    async def _resolve_effective_provider(
        cls, db: AsyncSession, cmp_ref_id: int
    ) -> Tuple[Any, Any]:
        from app.application.service_test_mode import ServiceTestModeGuard

        try:
            tm_cfg = await ServiceTestModeGuard.resolve(db, cmp_ref_id, "RECHARGE")
            force_mock = bool(tm_cfg.is_test_mode)
        except Exception:
            force_mock = False
        return MobileRechargeProviderResolver.resolve(force_mock=force_mock)

    @classmethod
    async def fetch_prepaid_plans(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        actor_email: str,
        operator_code: str,
        circle_id: str,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        env_cfg, provider = await cls._resolve_effective_provider(db, cmp_ref_id)
        await cls.ensure_company_ready(
            db, cmp_ref_id=cmp_ref_id, actor_user_type_ref_id=user_type_ref_id, actor_user_ref_id=user_ref_id
        )
        await cls._check_platform_service_enabled(db, cmp_ref_id, "PREPAID")

        op = (
            await db.execute(
                select(MobileRechargeOperatorModel).where(
                    MobileRechargeOperatorModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeOperatorModel.service_mode == "PREPAID",
                    MobileRechargeOperatorModel.operator_code == operator_code.strip().upper(),
                )
            )
        ).scalars().first()
        if not op or not op.is_active:
            raise ValueError("Selected prepaid operator is not active for your company.")
        if not op.earthlypath_op_code or not op.is_verified_code:
            raise ValueError(
                f"EarthlyPath operator code for {op.operator_name} is not configured yet. Please contact administrator."
            )

        circle = (
            await db.execute(
                select(MobileRechargeCircleModel).where(
                    MobileRechargeCircleModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeCircleModel.circle_id == str(circle_id).strip(),
                    MobileRechargeCircleModel.is_active == True,
                )
            )
        ).scalars().first()
        if not circle:
            raise ValueError("Invalid or inactive telecom circle selected.")

        now = datetime.now(timezone.utc)
        if not force_refresh:
            cache_stmt = select(MobileRechargePlanCacheModel).where(
                MobileRechargePlanCacheModel.cmp_ref_id == cmp_ref_id,
                MobileRechargePlanCacheModel.operator_code == op.operator_code,
                MobileRechargePlanCacheModel.circle_id == circle.circle_id,
                MobileRechargePlanCacheModel.expires_at > now,
            )
            if env_cfg.is_mock:
                cache_stmt = cache_stmt.where(MobileRechargePlanCacheModel.plan_hash.like("MOCK:%"))
            else:
                cache_stmt = cache_stmt.where(~MobileRechargePlanCacheModel.plan_hash.like("MOCK:%"))
            cached = (
                await db.execute(cache_stmt.order_by(MobileRechargePlanCacheModel.amount.asc()))
            ).scalars().all()
            if cached:
                return cls._format_plan_list(op, circle, cached, source="mock" if env_cfg.is_mock else "cache")

        creds = None
        if not env_cfg.is_mock:
            creds, _ = await cls._resolve_vendor_credentials(db, cmp_ref_id)
        raw = await provider.fetch_plans(
            operator_code=op.operator_code,
            earthlypath_op_code=op.earthlypath_op_code,
            circle_id=circle.circle_id,
            creds=creds,
        )
        dc = raw.get("dataContent") or {}
        records = dc.get("records") if isinstance(dc, dict) else None
        status_code = str(raw.get("statusCode") or "").upper()
        if status_code not in ("TXN", "1") or not isinstance(records, dict):
            raise RuntimeError(_extract_provider_error(raw, "Unable to fetch prepaid plans from provider."))

        # Clear stale cached entries for this mode/company/operator/circle and insert authoritative plans
        old_stmt = select(MobileRechargePlanCacheModel).where(
            MobileRechargePlanCacheModel.cmp_ref_id == cmp_ref_id,
            MobileRechargePlanCacheModel.operator_code == op.operator_code,
            MobileRechargePlanCacheModel.circle_id == circle.circle_id,
        )
        if env_cfg.is_mock:
            old_stmt = old_stmt.where(MobileRechargePlanCacheModel.plan_hash.like("MOCK:%"))
        else:
            old_stmt = old_stmt.where(~MobileRechargePlanCacheModel.plan_hash.like("MOCK:%"))
        old_rows = (await db.execute(old_stmt)).scalars().all()
        for row in old_rows:
            await db.delete(row)
        await db.flush()

        expires_at = now + timedelta(hours=PLAN_CACHE_TTL_HOURS)
        inserted: List[MobileRechargePlanCacheModel] = []
        for cat_name, items in records.items():
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                try:
                    amt_d = _d2(item.get("Rs") or item.get("rs") or item.get("amount") or 0)
                except Exception:
                    continue
                if amt_d <= Decimal("0.00"):
                    continue
                validity = str(item.get("Validity") or item.get("validity") or "").strip()
                desc_txt = str(item.get("Desc") or item.get("desc") or item.get("description") or "").strip()
                last_upd = str(item.get("LastUpdate") or item.get("lastUpdate") or "").strip() or None
                digest = hashlib.sha256(
                    f"{op.operator_code}|{circle.circle_id}|{cat_name}|{amt_d}|{validity}|{desc_txt}".encode("utf-8")
                ).hexdigest()
                phash = f"MOCK:{digest[:59]}" if env_cfg.is_mock else digest
                model = MobileRechargePlanCacheModel(
                    cmp_ref_id=cmp_ref_id,
                    user_type_ref_id=user_type_ref_id,
                    user_ref_id=user_ref_id,
                    operator_code=op.operator_code,
                    earthlypath_op_code=op.earthlypath_op_code,
                    circle_id=circle.circle_id,
                    category_name=str(cat_name).strip(),
                    plan_hash=phash,
                    amount=float(amt_d),
                    validity=validity,
                    description=desc_txt,
                    last_update=last_upd,
                    raw_plan_json=item,
                    expires_at=expires_at,
                )
                db.add(model)
                inserted.append(model)

        await cls._log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            event_type="PLAN_FETCH",
            actor_email=actor_email,
            request_payload={
                "operator_code": op.operator_code,
                "circle_id": circle.circle_id,
                "execution_mode": env_cfg.execution_mode,
                "environment": env_cfg.environment,
            },
            response_payload={"plan_count": len(inserted), "statusCode": status_code},
            remarks=f"Fetched {len(inserted)} prepaid plans ({env_cfg.execution_mode}) for {op.operator_code}/{circle.circle_name}",
        )
        await db.commit()
        for m in inserted:
            await db.refresh(m)

        return cls._format_plan_list(op, circle, inserted, source="mock" if env_cfg.is_mock else "earthlypath")

    @staticmethod
    def _format_plan_list(
        op: MobileRechargeOperatorModel,
        circle: MobileRechargeCircleModel,
        rows: List[MobileRechargePlanCacheModel],
        source: str,
    ) -> Dict[str, Any]:
        categories: List[str] = []
        plans: List[Dict[str, Any]] = []
        for r in rows:
            if r.category_name not in categories:
                categories.append(r.category_name)
            plans.append(
                {
                    "plan_ref_id": r.mobile_recharge_plan_cache_ref_id,
                    "category": r.category_name,
                    "amount": float(r.amount),
                    "validity": r.validity,
                    "description": r.description,
                    "last_update": r.last_update,
                }
            )
        return {
            "source": source,
            "operator_code": op.operator_code,
            "operator_name": op.operator_name,
            "circle_id": circle.circle_id,
            "circle_name": circle.circle_name,
            "categories": categories,
            "plans": plans,
        }

    # ------------------------------------------------------------------
    # Prepaid Recharge Execution (/DoRecharge)
    # ------------------------------------------------------------------

    @classmethod
    async def execute_prepaid_recharge(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        retailer_code: Optional[str],
        retailer_name: Optional[str],
        actor_email: str,
        mobile_number: str,
        operator_code: str,
        circle_id: str,
        plan_ref_id: Optional[int] = None,
        amount: Optional[float] = None,
        idempotency_key: Optional[str] = None,
        mpin: Optional[str] = None,
        mock_scenario: Optional[str] = None,
        allow_mock_scenario_control: bool = False,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        env_cfg, provider = await cls._resolve_effective_provider(db, cmp_ref_id)
        resolved_scenario = cls._authorize_and_resolve_mock_scenario(
            env_cfg=env_cfg,
            mock_scenario=mock_scenario,
            allow_mock_scenario_control=allow_mock_scenario_control,
        )
        await cls.ensure_company_ready(
            db, cmp_ref_id=cmp_ref_id, actor_user_type_ref_id=user_type_ref_id, actor_user_ref_id=user_ref_id
        )
        await cls._check_platform_service_enabled(db, cmp_ref_id, "PREPAID")
        await cls._verify_optional_mpin(db, retailer_uuid=retailer_uuid, cmp_ref_id=cmp_ref_id, mpin=mpin)

        clean_mob = _clean_mobile(mobile_number)
        clean_op = operator_code.strip().upper()
        clean_circle = str(circle_id).strip()
        clean_idemp = idempotency_key.strip() if idempotency_key else None

        # 1. Idempotency replay guard scoped strictly by cmp_ref_id + user_type_ref_id + user_ref_id
        if clean_idemp:
            existing_idemp = (
                await db.execute(
                    select(MobileRechargeTransactionModel).where(
                        MobileRechargeTransactionModel.cmp_ref_id == cmp_ref_id,
                        MobileRechargeTransactionModel.user_type_ref_id == user_type_ref_id,
                        MobileRechargeTransactionModel.user_ref_id == user_ref_id,
                        MobileRechargeTransactionModel.idempotency_key == clean_idemp,
                    )
                )
            ).scalars().first()
            if existing_idemp:
                return cls.serialize_transaction(existing_idemp, is_idempotent=True)

        op = (
            await db.execute(
                select(MobileRechargeOperatorModel).where(
                    MobileRechargeOperatorModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeOperatorModel.service_mode == "PREPAID",
                    MobileRechargeOperatorModel.operator_code == clean_op,
                )
            )
        ).scalars().first()
        if not op or not op.is_active:
            raise ValueError("Selected prepaid operator is unavailable or disabled.")
        if not op.earthlypath_op_code or not op.is_verified_code:
            raise ValueError(f"Operator code not configured for {op.operator_name}.")

        circle = (
            await db.execute(
                select(MobileRechargeCircleModel).where(
                    MobileRechargeCircleModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeCircleModel.circle_id == clean_circle,
                    MobileRechargeCircleModel.is_active == True,
                )
            )
        ).scalars().first()
        if not circle:
            raise ValueError("Invalid or inactive circle selected.")

        # 2. Strict Plan Verification (No arbitrary custom amounts unless explicitly allowed by admin rule)
        plan_row: Optional[MobileRechargePlanCacheModel] = None
        now = datetime.now(timezone.utc)
        if plan_ref_id is not None:
            plan_row = (
                await db.execute(
                    select(MobileRechargePlanCacheModel).where(
                        MobileRechargePlanCacheModel.mobile_recharge_plan_cache_ref_id == int(plan_ref_id),
                        MobileRechargePlanCacheModel.cmp_ref_id == cmp_ref_id,
                        MobileRechargePlanCacheModel.operator_code == op.operator_code,
                        MobileRechargePlanCacheModel.circle_id == circle.circle_id,
                    )
                )
            ).scalars().first()
            if not plan_row:
                raise ValueError("Selected recharge plan was not found for this operator and circle.")
            if str(plan_row.plan_hash or "").startswith("MOCK:") != env_cfg.is_mock:
                raise ValueError("Selected plan belongs to a different execution mode. Please refresh plans.")
            exp = plan_row.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < now:
                raise ValueError("Selected plan cache expired. Please refresh plans and select again.")
            principal_d = _d2(plan_row.amount)
            if amount is not None and _d2(amount) != principal_d:
                raise ValueError("Recharge amount does not match the selected provider plan.")
        else:
            # No plan_ref_id provided — only allowed if admin rule allows custom amounts
            rule_probe, _ = await cls._resolve_rule_and_amounts(
                db,
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                service_mode="PREPAID",
                operator_code=op.operator_code,
                principal_amount=_d2(amount or 0),
            )
            if not rule_probe.allow_custom_prepaid_amount:
                raise ValueError("Please select a valid operator plan from Browse Plans before recharging.")
            principal_d = _d2(amount)

        _, amounts = await cls._resolve_rule_and_amounts(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            service_mode="PREPAID",
            operator_code=op.operator_code,
            principal_amount=principal_d,
        )

        # 3. Duplicate in-flight / recent transaction guard
        cutoff = now - timedelta(seconds=DUPLICATE_WINDOW_SECONDS)
        recent_dup = (
            await db.execute(
                select(MobileRechargeTransactionModel).where(
                    MobileRechargeTransactionModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeTransactionModel.user_type_ref_id == user_type_ref_id,
                    MobileRechargeTransactionModel.user_ref_id == user_ref_id,
                    MobileRechargeTransactionModel.service_mode == "PREPAID",
                    MobileRechargeTransactionModel.mobile_number == clean_mob,
                    MobileRechargeTransactionModel.operator_code == op.operator_code,
                    MobileRechargeTransactionModel.recharge_amount == float(principal_d),
                    MobileRechargeTransactionModel.status.in_(["INITIATED", "PENDING", "SUCCESS"]),
                    MobileRechargeTransactionModel.created_at >= cutoff,
                )
            )
        ).scalars().first()
        if recent_dup:
            raise ValueError(
                f"Duplicate recharge blocked: a ₹{principal_d:.2f} recharge for this number is already {recent_dup.status} (Order {recent_dup.order_id})."
            )

        creds = None
        if not env_cfg.is_mock:
            creds, _ = await cls._resolve_vendor_credentials(db, cmp_ref_id)

        # 4. Wallet Balance Check + Persistence of Initiated Transaction
        bal_before = await cls._get_effective_wallet_balance(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            is_mock=env_cfg.is_mock,
        )
        if bal_before < amounts["initial_debit_amount"]:
            raise ValueError(
                f"Insufficient wallet balance. Required: ₹{amounts['initial_debit_amount']:.2f}, Available: ₹{bal_before:.2f}."
            )

        order_id = f"{'MOCKPR' if env_cfg.is_mock else 'N4YPR'}{now.strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        txn = MobileRechargeTransactionModel(
            order_id=order_id,
            idempotency_key=clean_idemp,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            retailer_code=retailer_code,
            retailer_name=retailer_name,
            actor_email=actor_email,
            service_mode="PREPAID",
            mobile_number=clean_mob,
            masked_mobile=clean_mob,
            operator_code=op.operator_code,
            operator_name=op.operator_name,
            earthlypath_op_code=op.earthlypath_op_code,
            circle_id=circle.circle_id,
            circle_name=circle.circle_name,
            plan_cache_ref_id=plan_row.mobile_recharge_plan_cache_ref_id if plan_row else None,
            plan_category=plan_row.category_name if plan_row else "CUSTOM",
            plan_validity=plan_row.validity if plan_row else None,
            plan_description=plan_row.description if plan_row else None,
            recharge_amount=float(amounts["recharge_amount"]),
            service_fee=float(amounts["service_fee"]),
            gst_amount=float(amounts["fee_gst_amount"]),
            commission_amount=0.0,
            vendor_commission_amount=float(amounts["vendor_commission_amount"]),
            vendor_gst_amount=float(amounts["vendor_gst_amount"]),
            company_commission_amount=float(amounts["company_commission_amount"]),
            company_gst_amount=float(amounts["company_gst_amount"]),
            total_debit_amount=float(amounts["initial_debit_amount"]),
            vendor_code="EARTHLYPATH_MOCK" if env_cfg.is_mock else "EARTHLYPATH",
            execution_environment=env_cfg.environment,
            execution_mode=env_cfg.execution_mode,
            is_mock=env_cfg.is_mock,
            mock_scenario=resolved_scenario,
            status="INITIATED",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(txn)
        await db.flush()

        # 5. Atomic Wallet Debit BEFORE Provider Call
        debit_ok = await cls._execute_wallet_debit(db, txn, service_name="MOBILE_PREPAID_RECHARGE")
        if not debit_ok:
            await db.commit()
            await db.refresh(txn)
            raise ValueError(txn.status_message or "Wallet debit failed.")

        # 6. Dispatch via Provider Mode Resolver (Mock OR Live)
        amt_str = (
            str(int(principal_d))
            if principal_d == principal_d.to_integral_value()
            else f"{principal_d:.2f}"
        )
        try:
            norm = await provider.do_prepaid_recharge(
                order_id=txn.order_id,
                mobile_number=txn.mobile_number,
                amount_str=amt_str,
                earthlypath_op_code=txn.earthlypath_op_code,
                creds=creds,
                mock_scenario=resolved_scenario,
            )
        except Exception as exc:
            txn.status = "PENDING"
            txn.status_message = f"Provider request pending/timeout ({exc}). Verify via Status Check."
            await cls._log_audit(
                db,
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
                order_id=txn.order_id,
                event_type="PROVIDER_TIMEOUT",
                actor_email=actor_email,
                request_payload={
                    "execution_mode": env_cfg.execution_mode,
                    "environment": env_cfg.environment,
                    "mock_scenario": resolved_scenario,
                },
                remarks=str(exc),
            )
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        await cls._finalize_provider_outcome(
            db,
            txn=txn,
            norm=norm,
            actor_email=actor_email,
            event_type="MOCK_PROVIDER_RESPONSE" if env_cfg.is_mock else "PROVIDER_RESPONSE",
            simulate_reversal_failure=(env_cfg.is_mock and resolved_scenario == "REVERSAL_FAILURE"),
        )
        return cls.serialize_transaction(txn)

    # ------------------------------------------------------------------
    # Postpaid Bill Fetch (/DoPostpaidBillFetch) & Payment (/DoPostpaidBillPayment)
    # ------------------------------------------------------------------

    @classmethod
    async def fetch_postpaid_bill(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        actor_email: str,
        mobile_number: str,
        operator_code: str,
    ) -> Dict[str, Any]:
        env_cfg, provider = await cls._resolve_effective_provider(db, cmp_ref_id)
        await cls.ensure_company_ready(
            db, cmp_ref_id=cmp_ref_id, actor_user_type_ref_id=user_type_ref_id, actor_user_ref_id=user_ref_id
        )
        await cls._check_platform_service_enabled(db, cmp_ref_id, "POSTPAID")

        clean_mob = _clean_mobile(mobile_number)
        clean_op = operator_code.strip().upper()
        op = (
            await db.execute(
                select(MobileRechargeOperatorModel).where(
                    MobileRechargeOperatorModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeOperatorModel.service_mode == "POSTPAID",
                    MobileRechargeOperatorModel.operator_code == clean_op,
                )
            )
        ).scalars().first()
        if not op or not op.is_active:
            raise ValueError("Selected postpaid operator is unavailable or disabled.")
        if not op.earthlypath_op_code or not op.is_verified_code:
            raise ValueError(
                f"EarthlyPath operator code for {op.operator_name} is not configured yet. Please contact administrator."
            )

        creds = None
        if not env_cfg.is_mock:
            creds, _ = await cls._resolve_vendor_credentials(db, cmp_ref_id)
        raw = await provider.do_postpaid_bill_fetch(
            consumer_no=clean_mob,
            operator_code=op.operator_code,
            earthlypath_op_code=op.earthlypath_op_code,
            creds=creds,
        )
        status_code = str(raw.get("statusCode") or "").upper()
        dc = raw.get("dataContent") or {}
        if status_code not in ("TXN", "1") or not isinstance(dc, dict) or not dc.get("billValidationId"):
            raise RuntimeError(_extract_provider_error(raw, "Unable to fetch postpaid mobile bill."))

        bill_amt_d = _d2(dc.get("billAmount") or 0)
        if bill_amt_d <= Decimal("0.00"):
            raise RuntimeError("No payable postpaid bill due amount returned.")

        bill_rule, amounts = await cls._resolve_rule_and_amounts(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            service_mode="POSTPAID",
            operator_code=op.operator_code,
            principal_amount=bill_amt_d,
        )
        bill_gst_pct = float(Decimal(str(bill_rule.gst_percent if bill_rule.gst_percent is not None else 18)))

        now = datetime.now(timezone.utc)
        fetch_ref = f"{'MOCKPF' if env_cfg.is_mock else 'N4YPF'}{now.strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        bf = MobileRechargeBillFetchModel(
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            fetch_reference=fetch_ref,
            mobile_number=clean_mob,
            operator_code=op.operator_code,
            earthlypath_op_code=op.earthlypath_op_code,
            bill_validation_id=str(dc.get("billValidationId")).strip(),
            consumer_no=str(dc.get("consumerNo") or clean_mob).strip(),
            consumer_name=str(dc.get("consumerName") or "").strip() or None,
            bill_date=str(dc.get("billDate") or "").strip() or None,
            due_date=str(dc.get("dueDate") or "").strip() or None,
            bill_amount=float(amounts["recharge_amount"]),
            service_fee=float(amounts["service_fee"]),
            gst_amount=float(amounts["gst_amount"]),
            commission_amount=float(amounts["commission_amount"]),
            total_debit_amount=float(amounts["total_debit_amount"]),
            is_consumed=False,
            execution_environment=env_cfg.environment,
            execution_mode=env_cfg.execution_mode,
            is_mock=env_cfg.is_mock,
            raw_response=raw,
            expires_at=now + timedelta(minutes=BILL_FETCH_TTL_MINUTES),
        )
        db.add(bf)
        await cls._log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            event_type="BILL_FETCH",
            actor_email=actor_email,
            request_payload={
                "mobile": clean_mob,
                "operator_code": op.operator_code,
                "execution_mode": env_cfg.execution_mode,
                "environment": env_cfg.environment,
            },
            response_payload={
                "fetch_reference": fetch_ref,
                "bill_amount": float(bill_amt_d),
                "billValidationId": bf.bill_validation_id,
            },
        )
        await db.commit()
        await db.refresh(bf)

        return {
            "fetch_reference": bf.fetch_reference,
            "bill_fetch_ref_id": bf.mobile_recharge_bill_fetches_ref_id,
            "mobile_number": bf.mobile_number,
            "masked_mobile": bf.mobile_number,
            "operator_code": bf.operator_code,
            "operator_name": op.operator_name,
            "logo_url": op.logo_url or _resolve_default_operator_logo(op.operator_code, op.earthlypath_op_code),
            "consumer_no": bf.consumer_no,
            "consumer_name": bf.consumer_name,
            "bill_date": bf.bill_date,
            "due_date": bf.due_date,
            "bill_validation_id": bf.bill_validation_id,
            "bill_amount": float(bf.bill_amount),
            "service_fee": float(bf.service_fee),
            "fee_gst_amount": float(amounts["fee_gst_amount"]),
            "commission_gst_amount": float(amounts["commission_gst_amount"]),
            "gst_percent": bill_gst_pct,
            "gst_amount": float(bf.gst_amount),
            "commission_amount": float(bf.commission_amount),
            "initial_debit_amount": float(amounts["initial_debit_amount"]),
            "total_debit_entries": float(amounts["total_debit_entries"]),
            "total_credit_entries": float(amounts["total_credit_entries"]),
            "total_debit_amount": float(bf.total_debit_amount),
            "net_debit_amount": float(amounts["net_debit_amount"]),
            "is_mock": bool(bf.is_mock),
            "execution_mode": bf.execution_mode,
            "expires_at": bf.expires_at.isoformat(),
        }

    @classmethod
    async def preview_recharge_quote(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        service_mode: str,
        operator_code: str,
        amount: float,
    ) -> Dict[str, Any]:
        """Authoritative rule-based quote (commission, GST on commission, fee, net wallet debit)."""
        mode_up = service_mode.strip().upper()
        op_up = operator_code.strip().upper()
        principal_d = _d2(amount)
        if principal_d <= Decimal("0.00"):
            raise ValueError("Recharge amount must be greater than zero.")
        await cls.ensure_company_ready(
            db,
            cmp_ref_id=cmp_ref_id,
            actor_user_type_ref_id=user_type_ref_id,
            actor_user_ref_id=user_ref_id,
        )
        rule, amounts = await cls._resolve_rule_and_amounts(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            service_mode=mode_up,
            operator_code=op_up,
            principal_amount=principal_d,
        )
        gst_pct = Decimal(str(rule.gst_percent if rule.gst_percent is not None else 18))
        return {
            "service_mode": mode_up,
            "operator_code": op_up,
            "principal_amount": float(amounts["recharge_amount"]),
            "service_fee": float(amounts["service_fee"]),
            "fee_gst_amount": float(amounts["fee_gst_amount"]),
            "commission_amount": float(amounts["commission_amount"]),
            "commission_gst_amount": float(amounts["commission_gst_amount"]),
            "gst_percent": float(gst_pct),
            "gst_amount": float(amounts["gst_amount"]),
            "initial_debit_amount": float(amounts["initial_debit_amount"]),
            "total_debit_entries": float(amounts["total_debit_entries"]),
            "total_credit_entries": float(amounts["total_credit_entries"]),
            "total_debit_amount": float(amounts["total_debit_amount"]),
            "net_debit_amount": float(amounts["net_debit_amount"]),
        }

    @classmethod
    async def pay_postpaid_bill(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        retailer_code: Optional[str],
        retailer_name: Optional[str],
        actor_email: str,
        fetch_reference: str,
        confirmed_amount: Optional[float] = None,
        idempotency_key: Optional[str] = None,
        mpin: Optional[str] = None,
        mock_scenario: Optional[str] = None,
        allow_mock_scenario_control: bool = False,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        env_cfg, provider = await cls._resolve_effective_provider(db, cmp_ref_id)
        resolved_scenario = cls._authorize_and_resolve_mock_scenario(
            env_cfg=env_cfg,
            mock_scenario=mock_scenario,
            allow_mock_scenario_control=allow_mock_scenario_control,
        )
        await cls.ensure_company_ready(
            db, cmp_ref_id=cmp_ref_id, actor_user_type_ref_id=user_type_ref_id, actor_user_ref_id=user_ref_id
        )
        await cls._check_platform_service_enabled(db, cmp_ref_id, "POSTPAID")
        await cls._verify_optional_mpin(db, retailer_uuid=retailer_uuid, cmp_ref_id=cmp_ref_id, mpin=mpin)

        clean_idemp = idempotency_key.strip() if idempotency_key else None
        if clean_idemp:
            existing_idemp = (
                await db.execute(
                    select(MobileRechargeTransactionModel).where(
                        MobileRechargeTransactionModel.cmp_ref_id == cmp_ref_id,
                        MobileRechargeTransactionModel.user_type_ref_id == user_type_ref_id,
                        MobileRechargeTransactionModel.user_ref_id == user_ref_id,
                        MobileRechargeTransactionModel.idempotency_key == clean_idemp,
                    )
                )
            ).scalars().first()
            if existing_idemp:
                return cls.serialize_transaction(existing_idemp, is_idempotent=True)

        bf = (
            await db.execute(
                select(MobileRechargeBillFetchModel).where(
                    MobileRechargeBillFetchModel.fetch_reference == fetch_reference.strip(),
                    MobileRechargeBillFetchModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeBillFetchModel.user_type_ref_id == user_type_ref_id,
                    MobileRechargeBillFetchModel.user_ref_id == user_ref_id,
                )
            )
        ).scalars().first()
        if not bf:
            raise LookupError("Fetched postpaid bill record not found for your account.")
        if bf.is_consumed:
            raise ValueError(
                f"Duplicate payment blocked: fetched bill {bf.fetch_reference} was already submitted (Order {bf.consumed_order_id})."
            )
        if bool(getattr(bf, "is_mock", False)) != env_cfg.is_mock:
            raise PermissionError(
                "Cross-mode bill payment blocked: fetched bill mode does not match current execution mode."
            )

        now = datetime.now(timezone.utc)
        exp = bf.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            raise ValueError("Fetched bill has expired. Please fetch the postpaid bill again.")

        # Reject any attempt to override fetched bill amount from client
        fetched_amt_d = _d2(bf.bill_amount)
        if confirmed_amount is not None and _d2(confirmed_amount) != fetched_amt_d:
            raise ValueError("Postpaid bill amount cannot be modified after provider bill fetch.")

        op = (
            await db.execute(
                select(MobileRechargeOperatorModel).where(
                    MobileRechargeOperatorModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeOperatorModel.service_mode == "POSTPAID",
                    MobileRechargeOperatorModel.operator_code == bf.operator_code,
                )
            )
        ).scalars().first()
        if not op or not op.is_active:
            raise ValueError("Postpaid operator is no longer active.")

        _, amounts = await cls._resolve_rule_and_amounts(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            service_mode="POSTPAID",
            operator_code=op.operator_code,
            principal_amount=fetched_amt_d,
        )

        creds = None
        if not env_cfg.is_mock:
            creds, _ = await cls._resolve_vendor_credentials(db, cmp_ref_id)
        bal_before = await cls._get_effective_wallet_balance(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            is_mock=env_cfg.is_mock,
        )
        if bal_before < amounts["initial_debit_amount"]:
            raise ValueError(
                f"Insufficient wallet balance. Required: ₹{amounts['initial_debit_amount']:.2f}, Available: ₹{bal_before:.2f}."
            )

        order_id = f"{'MOCKPO' if env_cfg.is_mock else 'N4YPO'}{now.strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        bf.is_consumed = True
        bf.consumed_order_id = order_id

        txn = MobileRechargeTransactionModel(
            order_id=order_id,
            idempotency_key=clean_idemp,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            retailer_code=retailer_code,
            retailer_name=retailer_name,
            actor_email=actor_email,
            service_mode="POSTPAID",
            mobile_number=bf.mobile_number,
            masked_mobile=bf.mobile_number,
            operator_code=op.operator_code,
            operator_name=op.operator_name,
            earthlypath_op_code=bf.earthlypath_op_code,
            bill_fetch_ref_id=bf.mobile_recharge_bill_fetches_ref_id,
            bill_validation_id=bf.bill_validation_id,
            consumer_name=bf.consumer_name,
            bill_date=bf.bill_date,
            due_date=bf.due_date,
            recharge_amount=float(amounts["recharge_amount"]),
            service_fee=float(amounts["service_fee"]),
            gst_amount=float(amounts["fee_gst_amount"]),
            commission_amount=0.0,
            vendor_commission_amount=float(amounts["vendor_commission_amount"]),
            vendor_gst_amount=float(amounts["vendor_gst_amount"]),
            company_commission_amount=float(amounts["company_commission_amount"]),
            company_gst_amount=float(amounts["company_gst_amount"]),
            total_debit_amount=float(amounts["initial_debit_amount"]),
            vendor_code="EARTHLYPATH_MOCK" if env_cfg.is_mock else "EARTHLYPATH",
            execution_environment=env_cfg.environment,
            execution_mode=env_cfg.execution_mode,
            is_mock=env_cfg.is_mock,
            mock_scenario=resolved_scenario,
            status="INITIATED",
            ip_address=ip_address,
            user_agent=user_agent,
        )
        db.add(txn)
        await db.flush()

        debit_ok = await cls._execute_wallet_debit(db, txn, service_name="MOBILE_POSTPAID_BILL")
        if not debit_ok:
            await db.commit()
            await db.refresh(txn)
            raise ValueError(txn.status_message or "Wallet debit failed.")

        try:
            norm = await provider.do_postpaid_bill_payment(
                order_id=txn.order_id,
                consumer_no=bf.consumer_no,
                consumer_name=bf.consumer_name or "Customer",
                bill_due_date=bf.due_date or "",
                bill_amount_str=f"{fetched_amt_d:.2f}",
                earthlypath_op_code=bf.earthlypath_op_code,
                bill_validation_id=bf.bill_validation_id,
                consumer_mobile_no=bf.mobile_number,
                creds=creds,
                mock_scenario=resolved_scenario,
            )
        except Exception as exc:
            txn.status = "PENDING"
            txn.status_message = f"Provider request pending/timeout ({exc}). Verify via Status Check."
            await cls._log_audit(
                db,
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
                order_id=txn.order_id,
                event_type="PROVIDER_TIMEOUT",
                actor_email=actor_email,
                request_payload={
                    "execution_mode": env_cfg.execution_mode,
                    "environment": env_cfg.environment,
                    "mock_scenario": resolved_scenario,
                },
                remarks=str(exc),
            )
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        await cls._finalize_provider_outcome(
            db,
            txn=txn,
            norm=norm,
            actor_email=actor_email,
            event_type="MOCK_PROVIDER_RESPONSE" if env_cfg.is_mock else "PROVIDER_RESPONSE",
            simulate_reversal_failure=(env_cfg.is_mock and resolved_scenario == "REVERSAL_FAILURE"),
        )
        return cls.serialize_transaction(txn)

    # ------------------------------------------------------------------
    # Shared Wallet Movement, Outcome Finalization, Commission & Reversal
    # ------------------------------------------------------------------

    @classmethod
    async def _execute_wallet_debit(
        cls,
        db: AsyncSession,
        txn: MobileRechargeTransactionModel,
        *,
        service_name: str,
    ) -> bool:
        narration = (
            f"Mobile {'Postpaid Bill Payment' if str(txn.service_mode or '').upper() == 'POSTPAID' else 'Prepaid Recharge'}"
            f" – {txn.operator_name} ({txn.mobile_number or txn.masked_mobile}) – TID: {txn.order_id}"
        )
        if bool(getattr(txn, "is_mock", False)):
            res = await cls._execute_mock_wallet_adjustment(
                db,
                txn=txn,
                entry_type="DEBIT",
                amount=float(_d2(txn.total_debit_amount)),
                ledger_txn_id=f"MOCK-DR-{txn.order_id}",
                service_name=service_name,
                narration=f"[MOCK] {narration}",
                commission_amount=0.0,
                principal_amount=float(_d2(txn.recharge_amount)),
                service_fee_amount=float(_d2(txn.service_fee)),
                gst_amount=float(_d2(txn.gst_amount)),
            )
        else:
            dto = WalletAdjustmentDTO(
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                retailer_code=txn.retailer_code,
                user_id=str(txn.retailer_uuid),
                entry_type="DEBIT",
                amount=float(_d2(txn.total_debit_amount)),
                payout_amount=float(_d2(txn.recharge_amount)),
                charge_amount=float(_d2(txn.service_fee)),
                gst_amount=float(_d2(txn.gst_amount)),
                service_name=service_name,
                wallet_type="MAIN",
                user_type="RETAILER",
                txn_id=txn.order_id,
                ref_id=txn.bill_validation_id or txn.operator_code,
                table_ref_id=str(txn.public_id),
                company_ref_id=txn.cmp_ref_id,
                narration=narration,
                actor_id=str(txn.retailer_uuid),
                actor_name=txn.actor_email or txn.retailer_code or "Retailer",
            )
            res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, dto)
        if not res.success:
            txn.wallet_debit_status = "FAILED"
            txn.status = "FAILED"
            txn.status_message = res.error_message or "Wallet debit failed."
            await cls._log_audit(
                db,
                cmp_ref_id=txn.cmp_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                user_ref_id=txn.user_ref_id,
                transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
                order_id=txn.order_id,
                event_type="MOCK_WALLET_DEBIT_FAILED" if txn.is_mock else "WALLET_DEBIT_FAILED",
                actor_email=txn.actor_email,
                remarks=txn.status_message,
            )
            return False

        txn.wallet_debit_txn_id = res.txn_id
        txn.wallet_debit_status = "SUCCESS"
        txn.opening_balance = res.balance_before
        txn.closing_balance = res.balance_after
        await cls._log_audit(
            db,
            cmp_ref_id=txn.cmp_ref_id,
            user_type_ref_id=txn.user_type_ref_id,
            user_ref_id=txn.user_ref_id,
            transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
            order_id=txn.order_id,
            event_type="MOCK_WALLET_DEBIT_SUCCESS" if txn.is_mock else "WALLET_DEBIT_SUCCESS",
            actor_email=txn.actor_email,
            response_payload={
                "debit_txn_id": res.txn_id,
                "total_debit": txn.total_debit_amount,
                "is_mock": bool(txn.is_mock),
            },
        )
        await db.commit()
        return True

    @classmethod
    async def _has_ledger_entry(
        cls,
        db: AsyncSession,
        *,
        txn: MobileRechargeTransactionModel,
        ledger_txn_id: str,
        entry_type: str,
    ) -> bool:
        entry_up = entry_type.strip().upper()
        if bool(getattr(txn, "is_mock", False)):
            found = (
                await db.execute(
                    select(MobileRechargeMockWalletLedgerModel.mobile_recharge_mock_wallet_ledger_ref_id).where(
                        MobileRechargeMockWalletLedgerModel.order_id == txn.order_id,
                        MobileRechargeMockWalletLedgerModel.txn_id == ledger_txn_id,
                        MobileRechargeMockWalletLedgerModel.entry_type == entry_up,
                    )
                )
            ).first()
            return found is not None

        try:
            async with db.begin_nested():
                found = (
                    await db.execute(
                        text(
                            "SELECT 1 FROM transactions "
                            "WHERE (txn_id = :tid OR (txn_id = :oid AND ref_id = :tid)) AND entry_type = :et "
                            "AND (retailer_id = :rid OR retailer_ref_id = :uid OR user_ref_id = :uid) "
                            "LIMIT 1"
                        ),
                        {
                            "tid": ledger_txn_id,
                            "oid": txn.order_id,
                            "et": entry_up,
                            "rid": str(txn.retailer_uuid),
                            "uid": int(txn.user_ref_id),
                        },
                    )
                ).first()
                return found is not None
        except Exception:
            try:
                async with db.begin_nested():
                    found = (
                        await db.execute(
                            text(
                                "SELECT 1 FROM transactions "
                                "WHERE (txn_id = :tid OR (txn_id = :oid AND ref_id = :tid)) AND entry_type = :et AND user_ref_id = :uid LIMIT 1"
                            ),
                            {"tid": ledger_txn_id, "oid": txn.order_id, "et": entry_up, "uid": int(txn.user_ref_id)},
                        )
                    ).first()
                    return found is not None
            except Exception:
                return False

    @classmethod
    async def _credit_commission_idempotently(
        cls,
        db: AsyncSession,
        txn: MobileRechargeTransactionModel,
        actor_email: str,
    ) -> None:
        if txn.reversal_status == "REVERSED":
            return

        mode_label = (
            "Postpaid Bill Payment"
            if str(txn.service_mode or "").upper() == "POSTPAID"
            else "Prepaid Recharge"
        )
        mob_display = txn.mobile_number or txn.masked_mobile
        principal_d = _d2(txn.recharge_amount)

        fee_d = _d2(txn.service_fee)
        fee_gst_d = Decimal("0.00")
        comm_d = _d2(txn.commission_amount)
        comm_gst_d = Decimal("0.00")
        try:
            _, resolved_amts = await cls._resolve_rule_and_amounts(
                db,
                cmp_ref_id=txn.cmp_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                service_mode=txn.service_mode,
                operator_code=txn.operator_code,
                principal_amount=principal_d,
            )
            comm_d = resolved_amts["commission_amount"]
            comm_gst_d = resolved_amts["commission_gst_amount"]
            fee_d = resolved_amts["service_fee"]
            fee_gst_d = resolved_amts["fee_gst_amount"]
        except Exception:
            if comm_d > Decimal("0.00"):
                comm_gst_d = (comm_d * Decimal("18.00") / Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )

        # 1. Credit Commission as a separate CREDIT ledger entry
        if comm_d > Decimal("0.00") and not (
            txn.commission_credit_status == "CREDITED" and txn.commission_credit_txn_id
        ):
            comm_ref_id = f"MOCK-COMM-{txn.order_id}" if txn.is_mock else f"COMM-{txn.order_id}"
            already_comm = await cls._has_ledger_entry(
                db, txn=txn, ledger_txn_id=comm_ref_id, entry_type="CREDIT"
            )
            if already_comm:
                txn.commission_credit_txn_id = comm_ref_id
                txn.commission_credit_status = "CREDITED"
                txn.commission_amount = float(comm_d)
            else:
                narration = (
                    f"Commission Credit – Mobile {mode_label}"
                    f" – {txn.operator_name} ({mob_display}) – TID: {txn.order_id}"
                )
                if bool(getattr(txn, "is_mock", False)):
                    res = await cls._execute_mock_wallet_adjustment(
                        db,
                        txn=txn,
                        entry_type="CREDIT",
                        amount=float(comm_d),
                        ledger_txn_id=comm_ref_id,
                        service_name="MOCK_COMMISSION",
                        narration=f"[MOCK] {narration}",
                        commission_amount=float(comm_d),
                        principal_amount=0.0,
                        service_fee_amount=0.0,
                        gst_amount=0.0,
                    )
                else:
                    dto = WalletAdjustmentDTO(
                        user_ref_id=txn.user_ref_id,
                        user_type_ref_id=txn.user_type_ref_id,
                        retailer_code=txn.retailer_code,
                        user_id=str(txn.retailer_uuid),
                        entry_type="CREDIT",
                        amount=float(comm_d),
                        payout_amount=float(comm_d),
                        charge_amount=0.0,
                        gst_amount=0.0,
                        service_name="COMMISSION",
                        wallet_type="MAIN",
                        user_type="RETAILER",
                        txn_id=comm_ref_id,
                        ref_id=txn.order_id,
                        table_ref_id=str(txn.public_id),
                        company_ref_id=txn.cmp_ref_id,
                        narration=narration,
                        actor_id=str(txn.retailer_uuid),
                        actor_name=actor_email,
                    )
                    res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, dto)
                if res.success:
                    txn.commission_credit_txn_id = comm_ref_id
                    txn.commission_credit_status = "CREDITED"
                    txn.commission_amount = float(comm_d)
                    txn.closing_balance = res.balance_after
                    await cls._log_audit(
                        db,
                        cmp_ref_id=txn.cmp_ref_id,
                        user_type_ref_id=txn.user_type_ref_id,
                        user_ref_id=txn.user_ref_id,
                        transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
                        order_id=txn.order_id,
                        event_type="MOCK_COMMISSION_CREDIT" if txn.is_mock else "COMMISSION_CREDIT",
                        actor_email=actor_email,
                        response_payload={
                            "commission_txn_id": txn.commission_credit_txn_id,
                            "amount": float(comm_d),
                            "is_mock": bool(txn.is_mock),
                        },
                    )
                elif getattr(res, "error_code", None) == "DUPLICATE_TRANSACTION":
                    # Existing ledger row already recorded for this TID; sync transaction flags cleanly
                    txn.commission_credit_txn_id = comm_ref_id
                    txn.commission_credit_status = "CREDITED"
                    txn.commission_amount = float(comm_d)

        # 2. Debit GST (18% of Commission) as a separate DEBIT ledger entry
        actual_comm_d = (
            _d2(txn.commission_amount)
            if txn.commission_credit_status == "CREDITED"
            else Decimal("0.00")
        )
        applied_comm_gst_d = Decimal("0.00")
        if txn.commission_credit_status == "CREDITED" and comm_gst_d > Decimal("0.00"):
            gst_ref_id = f"MOCK-GST-{txn.order_id}" if txn.is_mock else f"GST-{txn.order_id}"
            already_gst = await cls._has_ledger_entry(
                db, txn=txn, ledger_txn_id=gst_ref_id, entry_type="DEBIT"
            )
            if already_gst:
                applied_comm_gst_d = comm_gst_d
            else:
                gst_narration = (
                    f"GST Debit (18% on Commission) – Mobile {mode_label}"
                    f" – {txn.operator_name} ({mob_display}) – TID: {txn.order_id}"
                )
                if bool(getattr(txn, "is_mock", False)):
                    gst_res = await cls._execute_mock_wallet_adjustment(
                        db,
                        txn=txn,
                        entry_type="DEBIT",
                        amount=float(comm_gst_d),
                        ledger_txn_id=gst_ref_id,
                        service_name="MOCK_GST",
                        narration=f"[MOCK] {gst_narration}",
                        commission_amount=0.0,
                        principal_amount=0.0,
                        service_fee_amount=0.0,
                        gst_amount=float(comm_gst_d),
                    )
                else:
                    gst_dto = WalletAdjustmentDTO(
                        user_ref_id=txn.user_ref_id,
                        user_type_ref_id=txn.user_type_ref_id,
                        retailer_code=txn.retailer_code,
                        user_id=str(txn.retailer_uuid),
                        entry_type="DEBIT",
                        amount=float(comm_gst_d),
                        payout_amount=float(comm_gst_d),
                        charge_amount=0.0,
                        gst_amount=0.0,
                        service_name="GST",
                        wallet_type="MAIN",
                        user_type="RETAILER",
                        txn_id=gst_ref_id,
                        ref_id=txn.order_id,
                        table_ref_id=str(txn.public_id),
                        company_ref_id=txn.cmp_ref_id,
                        narration=gst_narration,
                        actor_id=str(txn.retailer_uuid),
                        actor_name=actor_email,
                    )
                    gst_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, gst_dto)

                if gst_res.success:
                    applied_comm_gst_d = comm_gst_d
                    txn.closing_balance = gst_res.balance_after
                    await cls._log_audit(
                        db,
                        cmp_ref_id=txn.cmp_ref_id,
                        user_type_ref_id=txn.user_type_ref_id,
                        user_ref_id=txn.user_ref_id,
                        transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
                        order_id=txn.order_id,
                        event_type="MOCK_COMMISSION_GST_DEBIT" if txn.is_mock else "COMMISSION_GST_DEBIT",
                        actor_email=actor_email,
                        response_payload={
                            "gst_txn_id": gst_ref_id,
                            "amount": float(comm_gst_d),
                            "is_mock": bool(txn.is_mock),
                        },
                    )
                elif gst_res.error_code == "DUPLICATE_TRANSACTION":
                    applied_comm_gst_d = comm_gst_d

        total_gst_d = (fee_gst_d + applied_comm_gst_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        net_wallet_debit_d = (principal_d + fee_d + total_gst_d - actual_comm_d).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        txn.service_fee = float(fee_d)
        txn.gst_amount = float(total_gst_d)
        txn.commission_amount = float(actual_comm_d)
        txn.total_debit_amount = float(net_wallet_debit_d)

    @classmethod
    async def _execute_exact_reversal(
        cls,
        db: AsyncSession,
        txn: MobileRechargeTransactionModel,
        actor_email: str,
        reason: str,
        simulate_reversal_failure: bool = False,
    ) -> None:
        if txn.wallet_debit_status != "SUCCESS":
            txn.commission_amount = 0.0
            txn.gst_amount = 0.0
            txn.status = "FAILED"
            return
        if txn.reversal_status == "REVERSED" and txn.reversal_txn_id:
            txn.status = "REVERSED"
            return

        rev_ref_id = f"MOCK-REV-{txn.order_id}" if txn.is_mock else f"REV-{txn.order_id}"
        rev_service = (
            "MOBILE_POSTPAID_BILL"
            if str(txn.service_mode or "").upper() == "POSTPAID"
            else "MOBILE_PREPAID_RECHARGE"
        )
        # Keep wallet ledger narration customer-safe (never copy raw vendor balance errors into retailer ledger);
        # raw vendor reason stays preserved in MobileRechargeTransactionModel.status_message & audit log remarks.
        ledger_reason_summary = sanitize_customer_recharge_message(
            reason,
            status="REVERSED",
            reversal_status="REVERSED",
            reversal_confirmed=True,
        )["summary"]
        mode_label = (
            "Postpaid Bill Payment"
            if str(txn.service_mode or "").upper() == "POSTPAID"
            else "Prepaid Recharge"
        )
        mob_display = txn.mobile_number or txn.masked_mobile
        narration = (
            f"Reversal for Mobile {mode_label}"
            f" – {txn.operator_name} ({mob_display}) – Original TID: {txn.order_id}: {ledger_reason_summary[:120]}"
        )

        if bool(getattr(txn, "is_mock", False)) and simulate_reversal_failure:
            txn.status = "FAILED"
            txn.reversal_status = "REVERSAL_PENDING"
            await cls._log_audit(
                db,
                cmp_ref_id=txn.cmp_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                user_ref_id=txn.user_ref_id,
                transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
                order_id=txn.order_id,
                event_type="MOCK_REVERSAL_FAILED",
                actor_email=actor_email,
                response_payload={"reversal_status": "REVERSAL_PENDING", "is_mock": True},
                remarks=reason,
            )
            return

        had_credited_comm = bool(
            txn.commission_credit_status == "CREDITED"
            and txn.commission_credit_txn_id
            and _d2(txn.commission_amount) > Decimal("0.00")
        )
        credited_comm_d = _d2(txn.commission_amount) if had_credited_comm else Decimal("0.00")

        gst_ref_id = f"MOCK-GST-{txn.order_id}" if txn.is_mock else f"GST-{txn.order_id}"
        had_comm_gst_debit = False
        debited_comm_gst_d = Decimal("0.00")
        if had_credited_comm:
            had_comm_gst_debit = await cls._has_ledger_entry(
                db, txn=txn, ledger_txn_id=gst_ref_id, entry_type="DEBIT"
            )
            if had_comm_gst_debit:
                debited_comm_gst_d = (credited_comm_d * Decimal("18.00") / Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if debited_comm_gst_d > _d2(txn.gst_amount):
                    debited_comm_gst_d = _d2(txn.gst_amount)

        fee_gst_d = max(Decimal("0.00"), _d2(txn.gst_amount) - debited_comm_gst_d).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        initial_debit_d = (
            _d2(txn.recharge_amount) + _d2(txn.service_fee) + fee_gst_d
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        already_rev_principal = await cls._has_ledger_entry(
            db, txn=txn, ledger_txn_id=rev_ref_id, entry_type="CREDIT"
        )
        if already_rev_principal:
            res = SimpleNamespace(
                success=True,
                balance_after=txn.closing_balance,
                error_code=None,
                error_message=None,
            )
        elif bool(getattr(txn, "is_mock", False)):
            res = await cls._execute_mock_wallet_adjustment(
                db,
                txn=txn,
                entry_type="CREDIT",
                amount=float(initial_debit_d),
                ledger_txn_id=rev_ref_id,
                service_name=f"MOCK_{rev_service}_REVERSAL",
                narration=f"[MOCK] {narration}",
                commission_amount=0.0,
                principal_amount=float(_d2(txn.recharge_amount)),
                service_fee_amount=float(_d2(txn.service_fee)),
                gst_amount=float(fee_gst_d),
            )
        else:
            dto = WalletAdjustmentDTO(
                user_ref_id=txn.user_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                retailer_code=txn.retailer_code,
                user_id=str(txn.retailer_uuid),
                entry_type="CREDIT",
                amount=float(initial_debit_d),
                payout_amount=float(_d2(txn.recharge_amount)),
                charge_amount=float(_d2(txn.service_fee)),
                gst_amount=float(fee_gst_d),
                service_name=rev_service,
                wallet_type="MAIN",
                user_type="RETAILER",
                txn_id=txn.order_id,
                ref_id=rev_ref_id,
                table_ref_id=str(txn.public_id),
                company_ref_id=txn.cmp_ref_id,
                narration=narration,
                actor_id=str(txn.retailer_uuid),
                actor_name=actor_email,
            )
            res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, dto)
        if res.success or getattr(res, "error_code", None) == "DUPLICATE_TRANSACTION":
            net_reversed_d = initial_debit_d
            txn.closing_balance = res.balance_after

            # Reverse Commission CR and GST DR accurately if they were previously posted on a SUCCESS txn
            if had_credited_comm:
                rev_comm_id = f"MOCK-REV-COMM-{txn.order_id}" if txn.is_mock else f"REV-COMM-{txn.order_id}"
                already_rev_comm = await cls._has_ledger_entry(
                    db, txn=txn, ledger_txn_id=rev_comm_id, entry_type="DEBIT"
                )
                if not already_rev_comm:
                    comm_rev_narr = (
                        f"Commission Reversal – Mobile {mode_label}"
                        f" – {txn.operator_name} ({mob_display}) – Original TID: {txn.order_id}"
                    )
                    if bool(getattr(txn, "is_mock", False)):
                        rc_res = await cls._execute_mock_wallet_adjustment(
                            db,
                            txn=txn,
                            entry_type="DEBIT",
                            amount=float(credited_comm_d),
                            ledger_txn_id=rev_comm_id,
                            service_name="MOCK_COMM_REVERSAL",
                            narration=f"[MOCK] {comm_rev_narr}",
                            commission_amount=float(credited_comm_d),
                            principal_amount=0.0,
                            service_fee_amount=0.0,
                            gst_amount=0.0,
                        )
                    else:
                        rc_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(
                            db,
                            WalletAdjustmentDTO(
                                user_ref_id=txn.user_ref_id,
                                user_type_ref_id=txn.user_type_ref_id,
                                retailer_code=txn.retailer_code,
                                user_id=str(txn.retailer_uuid),
                                entry_type="DEBIT",
                                amount=float(credited_comm_d),
                                payout_amount=float(credited_comm_d),
                                charge_amount=0.0,
                                gst_amount=0.0,
                                service_name="COMMISSION",
                                wallet_type="MAIN",
                                user_type="RETAILER",
                                txn_id=rev_comm_id,
                                ref_id=txn.order_id,
                                table_ref_id=str(txn.public_id),
                                company_ref_id=txn.cmp_ref_id,
                                narration=comm_rev_narr,
                                actor_id=str(txn.retailer_uuid),
                                actor_name=actor_email,
                            ),
                        )
                    if rc_res.success:
                        txn.closing_balance = rc_res.balance_after
                        net_reversed_d -= credited_comm_d
                txn.commission_credit_status = "REVERSED"

            if had_comm_gst_debit and debited_comm_gst_d > Decimal("0.00"):
                rev_gst_id = f"MOCK-REV-GST-{txn.order_id}" if txn.is_mock else f"REV-GST-{txn.order_id}"
                already_rev_gst = await cls._has_ledger_entry(
                    db, txn=txn, ledger_txn_id=rev_gst_id, entry_type="CREDIT"
                )
                if not already_rev_gst:
                    gst_rev_narr = (
                        f"GST Credit Reversal – Mobile {mode_label}"
                        f" – {txn.operator_name} ({mob_display}) – Original TID: {txn.order_id}"
                    )
                    if bool(getattr(txn, "is_mock", False)):
                        rg_res = await cls._execute_mock_wallet_adjustment(
                            db,
                            txn=txn,
                            entry_type="CREDIT",
                            amount=float(debited_comm_gst_d),
                            ledger_txn_id=rev_gst_id,
                            service_name="MOCK_GST_REVERSAL",
                            narration=f"[MOCK] {gst_rev_narr}",
                            commission_amount=0.0,
                            principal_amount=0.0,
                            service_fee_amount=0.0,
                            gst_amount=float(debited_comm_gst_d),
                        )
                    else:
                        rg_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(
                            db,
                            WalletAdjustmentDTO(
                                user_ref_id=txn.user_ref_id,
                                user_type_ref_id=txn.user_type_ref_id,
                                retailer_code=txn.retailer_code,
                                user_id=str(txn.retailer_uuid),
                                entry_type="CREDIT",
                                amount=float(debited_comm_gst_d),
                                payout_amount=float(debited_comm_gst_d),
                                charge_amount=0.0,
                                gst_amount=0.0,
                                service_name="GST",
                                wallet_type="MAIN",
                                user_type="RETAILER",
                                txn_id=rev_gst_id,
                                ref_id=txn.order_id,
                                table_ref_id=str(txn.public_id),
                                company_ref_id=txn.cmp_ref_id,
                                narration=gst_rev_narr,
                                actor_id=str(txn.retailer_uuid),
                                actor_name=actor_email,
                            ),
                        )
                    if rg_res.success:
                        txn.closing_balance = rg_res.balance_after
                        net_reversed_d += debited_comm_gst_d

            txn.commission_amount = 0.0
            txn.gst_amount = float(fee_gst_d) if not had_comm_gst_debit else 0.0
            txn.total_debit_amount = float(net_reversed_d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            txn.reversal_txn_id = rev_ref_id
            txn.reversal_status = "REVERSED"
            txn.reversal_amount = float(net_reversed_d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            txn.status = "REVERSED"
            await cls._log_audit(
                db,
                cmp_ref_id=txn.cmp_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                user_ref_id=txn.user_ref_id,
                transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
                order_id=txn.order_id,
                event_type="MOCK_REVERSAL" if txn.is_mock else "REVERSAL",
                actor_email=actor_email,
                response_payload={
                    "reversal_txn_id": txn.reversal_txn_id,
                    "reversal_amount": txn.reversal_amount,
                    "is_mock": bool(txn.is_mock),
                },
                remarks=reason,
            )
        else:
            txn.commission_amount = 0.0
            txn.gst_amount = float(fee_gst_d)
            txn.status = "FAILED"
            txn.reversal_status = "REVERSAL_PENDING"

    @classmethod
    async def _finalize_provider_outcome(
        cls,
        db: AsyncSession,
        *,
        txn: MobileRechargeTransactionModel,
        norm: EarthlyPathNormalizedStatus,
        actor_email: str,
        event_type: str,
        simulate_reversal_failure: bool = False,
    ) -> None:
        txn.provider_status_code = norm.status_code or txn.provider_status_code
        txn.provider_status = norm.inner_status or txn.provider_status
        txn.vendor_txn_id = norm.vendor_txn_id or txn.vendor_txn_id
        txn.operator_ref = norm.operator_ref or txn.operator_ref
        txn.voucher_code = norm.voucher_code or txn.voucher_code
        txn.status_message = norm.message

        await cls._log_audit(
            db,
            cmp_ref_id=txn.cmp_ref_id,
            user_type_ref_id=txn.user_type_ref_id,
            user_ref_id=txn.user_ref_id,
            transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
            order_id=txn.order_id,
            event_type=event_type,
            actor_email=actor_email,
            response_payload=norm.raw_response,
            remarks=f"Normalized state={norm.state} mode={txn.execution_mode}",
        )

        if norm.state == "SUCCESS":
            txn.status = "SUCCESS"
            txn.completed_at = txn.completed_at or datetime.now(timezone.utc)
            await cls._credit_commission_idempotently(db, txn, actor_email)
        elif norm.state == "PENDING":
            txn.status = "PENDING"
        else:
            await cls._execute_exact_reversal(
                db,
                txn,
                actor_email=actor_email,
                reason=norm.message,
                simulate_reversal_failure=simulate_reversal_failure,
            )

        await db.commit()
        await db.refresh(txn)
        if not bool(getattr(txn, "is_mock", False)) and txn.status in ("SUCCESS", "FAILED", "REVERSED"):
            try:
                from app.application.notification_event_service import (
                    notification_event_service,
                    recharge_notification_event,
                )

                ev = recharge_notification_event(
                    user_id=txn.retailer_uuid,
                    tenant_id=uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb"),
                    txn_id=txn.order_id,
                    event_status="REVERSED" if txn.reversal_status == "REVERSED" else str(txn.status or "SUCCESS"),
                    amount=float(txn.recharge_amount or 0.0),
                    operator=txn.operator_name,
                    mobile_number=txn.masked_mobile,
                    usertype_ref_id=int(txn.user_type_ref_id) if txn.user_type_ref_id is not None else None,
                    user_ref_id=str(txn.user_ref_id) if txn.user_ref_id is not None else None,
                    company_ref_id=int(txn.cmp_ref_id) if txn.cmp_ref_id is not None else None,
                )
                await notification_event_service.emit_safe(db, ev)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Status Check & Provider Callback Verification
    # ------------------------------------------------------------------

    @classmethod
    async def sync_transaction_status(
        cls,
        db: AsyncSession,
        *,
        order_id: str,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        is_admin: bool,
        actor_email: str,
        mock_scenario: Optional[str] = None,
        allow_mock_scenario_control: bool = False,
    ) -> Dict[str, Any]:
        env_cfg, provider = await cls._resolve_effective_provider(db, cmp_ref_id)
        resolved_scenario = cls._authorize_and_resolve_mock_scenario(
            env_cfg=env_cfg,
            mock_scenario=mock_scenario,
            allow_mock_scenario_control=allow_mock_scenario_control,
        )

        stmt = select(MobileRechargeTransactionModel).where(
            MobileRechargeTransactionModel.order_id == order_id.strip(),
            MobileRechargeTransactionModel.cmp_ref_id == cmp_ref_id,
        )
        if not is_admin:
            stmt = stmt.where(
                MobileRechargeTransactionModel.user_type_ref_id == user_type_ref_id,
                MobileRechargeTransactionModel.user_ref_id == user_ref_id,
            )
        txn = (await db.execute(stmt)).scalars().first()
        if not txn:
            raise LookupError("Mobile recharge transaction not found.")

        if bool(getattr(txn, "is_mock", False)) != env_cfg.is_mock:
            raise PermissionError(
                f"Cannot sync {txn.execution_mode} transaction while service is in {env_cfg.execution_mode} mode."
            )

        if txn.status in ("SUCCESS", "REVERSED"):
            return cls.serialize_transaction(txn, include_vendor_details=is_admin)

        creds = None
        if not env_cfg.is_mock:
            creds, _ = await cls._resolve_vendor_credentials(db, txn.cmp_ref_id)

        try:
            norm = await provider.check_status(
                order_id=txn.order_id,
                creds=creds,
                mock_scenario=resolved_scenario,
            )
        except TimeoutError as exc:
            txn.status = "PENDING"
            txn.status_message = f"Provider status check pending/timeout ({exc})."
            await cls._log_audit(
                db,
                cmp_ref_id=txn.cmp_ref_id,
                user_type_ref_id=txn.user_type_ref_id,
                user_ref_id=txn.user_ref_id,
                transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
                order_id=txn.order_id,
                event_type="STATUS_CHECK_TIMEOUT",
                actor_email=actor_email,
                remarks=str(exc),
            )
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn, include_vendor_details=is_admin)

        await cls._finalize_provider_outcome(
            db,
            txn=txn,
            norm=norm,
            actor_email=actor_email,
            event_type="MOCK_STATUS_CHECK" if env_cfg.is_mock else "STATUS_CHECK",
            simulate_reversal_failure=(env_cfg.is_mock and resolved_scenario == "REVERSAL_FAILURE"),
        )
        return cls.serialize_transaction(txn, include_vendor_details=is_admin)

    @classmethod
    async def process_provider_callback(
        cls,
        db: AsyncSession,
        *,
        agent_id: Optional[str],
        transaction_id: Optional[str],
        operator_id: Optional[str],
        raw_status: Optional[str],
        amount: Optional[str],
        msg: Optional[str],
        supplied_secret: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Handles EarthlyPath GET/POST callback notifications safely:
        1. Validates backend environment guard.
        2. Locates transaction by order_id (agentId) or vendor_txn_id (TransactionId).
        3. Verifies callback_secret if configured on the company's vendor record (in LIVE mode).
        4. Logs raw callback, then performs authoritative server-side verification
           via the resolved provider before confirming SUCCESS or triggering atomic reversal.
        """
        filters = []
        if agent_id and agent_id.strip():
            filters.append(MobileRechargeTransactionModel.order_id == agent_id.strip())
        if transaction_id and transaction_id.strip():
            filters.append(MobileRechargeTransactionModel.vendor_txn_id == transaction_id.strip())
        if not filters:
            raise ValueError("Missing transaction reference in callback.")

        txn = (
            await db.execute(select(MobileRechargeTransactionModel).where(or_(*filters)))
        ).scalars().first()
        if not txn:
            raise LookupError("Referenced recharge transaction not found.")

        env_cfg, provider = await cls._resolve_effective_provider(db, txn.cmp_ref_id)

        if bool(getattr(txn, "is_mock", False)) != env_cfg.is_mock:
            raise PermissionError(
                f"Callback rejected: transaction mode ({txn.execution_mode}) does not match active mode ({env_cfg.execution_mode})."
            )

        creds = None
        if not env_cfg.is_mock:
            creds, dedicated_cfg = await cls._resolve_vendor_credentials(db, txn.cmp_ref_id)
            if dedicated_cfg and dedicated_cfg.callback_secret:
                expected = dedicated_cfg.callback_secret.strip()
                actual = (supplied_secret or "").strip()
                if not actual or not hmac.compare_digest(expected, actual):
                    raise PermissionError("Invalid callback verification secret.")

        await cls._log_audit(
            db,
            cmp_ref_id=txn.cmp_ref_id,
            user_type_ref_id=txn.user_type_ref_id,
            user_ref_id=txn.user_ref_id,
            transaction_ref_id=txn.mobile_recharge_transactions_ref_id,
            order_id=txn.order_id,
            event_type="CALLBACK",
            actor_email="MOCK_WEBHOOK" if env_cfg.is_mock else "EARTHLYPATH_WEBHOOK",
            request_payload={
                "agentId": agent_id,
                "TransactionId": transaction_id,
                "OperatorId": operator_id,
                "status": raw_status,
                "Amount": amount,
                "Msg": msg,
                "execution_mode": env_cfg.execution_mode,
            },
        )
        await db.commit()

        if txn.status in ("SUCCESS", "REVERSED"):
            return cls.serialize_transaction(txn)

        # Authoritative re-verification via resolved provider
        try:
            norm = await provider.check_status(order_id=txn.order_id, creds=creds)
        except Exception as exc:
            # If status API is momentarily unreachable, do NOT reverse or finalize solely from unverified query params
            logger.warning("Callback status verification deferred for %s: %s", txn.order_id, exc)
            return cls.serialize_transaction(txn)

        await cls._finalize_provider_outcome(
            db,
            txn=txn,
            norm=norm,
            actor_email="MOCK_WEBHOOK" if env_cfg.is_mock else "EARTHLYPATH_WEBHOOK",
            event_type="CALLBACK_VERIFIED_STATUS",
        )
        return cls.serialize_transaction(txn)

    # ------------------------------------------------------------------
    # Reports & Receipts (Tenant & User Isolated)
    # ------------------------------------------------------------------

    @staticmethod
    def _encode_txn_cursor(created_at: Optional[datetime], ref_id: int) -> str:
        payload = {
            "id": int(ref_id),
            "ts": created_at.isoformat() if created_at else None,
        }
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii")

    @staticmethod
    def _decode_txn_cursor(cursor: str) -> Tuple[Optional[datetime], int]:
        try:
            padded = cursor.strip()
            padded += "=" * (-len(padded) % 4)
            data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
            ref_id = int(data["id"])
            if ref_id <= 0:
                raise ValueError("Invalid cursor id")
            ts_raw = data.get("ts")
            ts = datetime.fromisoformat(ts_raw) if ts_raw else None
            return ts, ref_id
        except Exception as exc:
            raise ValueError("Invalid pagination cursor.") from exc

    @classmethod
    async def list_retailer_transactions_page(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        service_mode: Optional[str] = None,
        status_filter: Optional[str] = None,
        execution_mode_filter: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        cursor: Optional[str] = None,
        limit: int = 5,
    ) -> Dict[str, Any]:
        """
        High-performance, column-projected, keyset-paginated recent transactions report
        for the Retailer Portal. Fetches only required display columns and limits rows at SQL level.
        """
        safe_limit = max(1, min(int(limit or 5), 50))
        M = MobileRechargeTransactionModel
        stmt = select(
            M.mobile_recharge_transactions_ref_id,
            M.order_id,
            M.service_mode,
            M.operator_code,
            M.operator_name,
            M.mobile_number,
            M.masked_mobile,
            M.circle_name,
            M.recharge_amount,
            M.service_fee,
            M.gst_amount,
            M.total_debit_amount,
            M.commission_amount,
            M.commission_credit_status,
            M.operator_ref,
            M.status,
            M.status_message,
            M.reversal_status,
            M.reversal_txn_id,
            M.reversal_amount,
            M.execution_environment,
            M.execution_mode,
            M.is_mock,
            M.mock_scenario,
            M.created_at,
        ).where(
            M.cmp_ref_id == cmp_ref_id,
            M.user_type_ref_id == user_type_ref_id,
            M.user_ref_id == user_ref_id,
        )

        if execution_mode_filter and execution_mode_filter.upper() != "ALL":
            em_up = execution_mode_filter.strip().upper()
            if em_up in ("MOCK", "LIVE"):
                stmt = stmt.where(M.execution_mode == em_up)
        if service_mode and service_mode.upper() != "ALL":
            stmt = stmt.where(M.service_mode == service_mode.upper())
        if status_filter and status_filter.upper() != "ALL":
            stmt = stmt.where(M.status == status_filter.upper())
        if search and search.strip():
            q = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    M.order_id.ilike(q),
                    M.operator_name.ilike(q),
                    M.operator_ref.ilike(q),
                )
            )
        if date_from:
            stmt = stmt.where(M.created_at >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
        if date_to:
            stmt = stmt.where(M.created_at <= datetime.fromisoformat(f"{date_to}T23:59:59+00:00"))

        if cursor and cursor.strip():
            cursor_ts, cursor_id = cls._decode_txn_cursor(cursor)
            anchor_ts = (
                select(M.created_at)
                .where(
                    M.mobile_recharge_transactions_ref_id == cursor_id,
                    M.cmp_ref_id == cmp_ref_id,
                    M.user_type_ref_id == user_type_ref_id,
                    M.user_ref_id == user_ref_id,
                )
                .scalar_subquery()
            )
            if cursor_ts is not None:
                stmt = stmt.where(
                    or_(
                        M.created_at < anchor_ts,
                        and_(
                            M.created_at == anchor_ts,
                            M.mobile_recharge_transactions_ref_id < cursor_id,
                        ),
                    )
                )
            else:
                stmt = stmt.where(M.mobile_recharge_transactions_ref_id < cursor_id)

        rows = (
            await db.execute(
                stmt.order_by(desc(M.created_at), desc(M.mobile_recharge_transactions_ref_id)).limit(
                    safe_limit + 1
                )
            )
        ).all()

        has_more = len(rows) > safe_limit
        page_rows = rows[:safe_limit]
        ledger_fin_map = await cls._build_ledger_financial_map(db, page_rows)

        items: List[Dict[str, Any]] = []
        for r in page_rows:
            lf = ledger_fin_map.get(r.order_id, {})
            is_reversal_confirmed = bool(
                r.status == "REVERSED"
                and r.reversal_status == "REVERSED"
                and r.reversal_txn_id
                and r.reversal_amount is not None
            )
            customer_copy = sanitize_customer_recharge_message(
                r.status_message,
                status=r.status,
                reversal_status=r.reversal_status,
                reversal_confirmed=is_reversal_confirmed,
            )
            items.append(
                {
                    "transaction_ref_id": r.mobile_recharge_transactions_ref_id,
                    "order_id": r.order_id,
                    "service_mode": r.service_mode,
                    "operator_code": r.operator_code,
                    "operator_name": r.operator_name,
                    "logo_url": _resolve_default_operator_logo(r.operator_code),
                    "mobile_number": r.mobile_number or r.masked_mobile,
                    "masked_mobile": r.mobile_number or r.masked_mobile,
                    "circle_name": r.circle_name,
                    "recharge_amount": float(lf.get("recharge_amount", r.recharge_amount)),
                    "service_fee": float(lf.get("service_fee", r.service_fee)),
                    "gst_amount": float(lf.get("gst_amount", r.gst_amount)),
                    "total_debit_amount": float(lf.get("total_debit_amount", r.total_debit_amount)),
                    "commission_amount": float(lf.get("commission_amount", r.commission_amount)),
                    "commission_credit_status": r.commission_credit_status,
                    "operator_ref": r.operator_ref,
                    "status": r.status,
                    "status_message": customer_copy["message"],
                    "customer_title": customer_copy["title"],
                    "customer_message": customer_copy["message"],
                    "reversal_status": r.reversal_status,
                    "reversal_confirmed": is_reversal_confirmed,
                    "execution_environment": r.execution_environment or "PROD",
                    "execution_mode": r.execution_mode or "LIVE",
                    "is_mock": bool(r.is_mock),
                    "mock_scenario": r.mock_scenario if r.is_mock else None,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
            )

        next_cursor = None
        if has_more and page_rows:
            last_row = page_rows[-1]
            next_cursor = cls._encode_txn_cursor(
                last_row.created_at, last_row.mobile_recharge_transactions_ref_id
            )

        return {
            "items": items,
            "count": len(items),
            "has_more": has_more,
            "next_cursor": next_cursor,
            "limit": safe_limit,
        }

    @staticmethod
    def _parse_ist_date_bounds(
        date_from: Optional[str],
        date_to: Optional[str],
    ) -> Tuple[Optional[datetime], Optional[datetime]]:
        ist = timezone(timedelta(hours=5, minutes=30))

        def _parse_day(raw: Optional[str], *, end_of_day: bool) -> Optional[datetime]:
            if not raw or not str(raw).strip():
                return None
            clean = str(raw).strip()
            if "T" in clean:
                clean = clean.split("T", 1)[0]
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
                try:
                    dt = datetime.strptime(clean, fmt)
                    if end_of_day:
                        dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=ist)
                    else:
                        dt = dt.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=ist)
                    return dt.astimezone(timezone.utc)
                except ValueError:
                    continue
            return None

        return _parse_day(date_from, end_of_day=False), _parse_day(date_to, end_of_day=True)

    @staticmethod
    async def _build_company_lookup(
        db: AsyncSession, cmp_ids: Set[int]
    ) -> Dict[int, Dict[str, str]]:
        lookup: Dict[int, Dict[str, str]] = {}
        clean_ids = {int(c) for c in cmp_ids if c is not None}
        if not clean_ids:
            return lookup
        comp_rows = (
            await db.execute(
                select(
                    CompanyModel.company_ref_id,
                    CompanyModel.company_code,
                    CompanyModel.display_name,
                    CompanyModel.company_name,
                    CompanyModel.legal_name,
                    CompanyModel.short_name,
                ).where(CompanyModel.company_ref_id.in_(clean_ids))
            )
        ).all()
        for cr in comp_rows:
            if cr.company_ref_id is None:
                continue
            lookup[int(cr.company_ref_id)] = {
                "company_code": cr.company_code or "",
                "company_name": cr.display_name or cr.company_name or cr.company_code or "",
                "raw_company_name": cr.company_name or "",
                "display_name": cr.display_name or "",
                "legal_name": cr.legal_name or "",
                "short_name": cr.short_name or "",
            }
        return lookup

    @staticmethod
    async def _build_retailer_lookup(
        db: AsyncSession, rows: Sequence[Any]
    ) -> Tuple[Dict[Tuple[int, str], Any], Dict[Tuple[int, int], Any]]:
        by_cmp_uuid: Dict[Tuple[int, str], Any] = {}
        by_cmp_ref: Dict[Tuple[int, int], Any] = {}
        if not rows:
            return by_cmp_uuid, by_cmp_ref

        ret_uuids = {getattr(r, "retailer_uuid", None) for r in rows if getattr(r, "retailer_uuid", None) is not None}
        ret_refs = {int(r.user_ref_id) for r in rows if getattr(r, "user_ref_id", None) is not None}
        cmp_ids = {int(r.cmp_ref_id) for r in rows if getattr(r, "cmp_ref_id", None) is not None}

        conds = []
        if ret_uuids:
            conds.append(RetailerModel.public_id.in_(ret_uuids))
        if ret_refs:
            conds.append(RetailerModel.retailer_ref_id.in_(ret_refs))
        if not conds:
            return by_cmp_uuid, by_cmp_ref

        stmt = select(RetailerModel).where(
            RetailerModel.is_deleted == False,
            or_(*conds),
        )
        if cmp_ids:
            stmt = stmt.where(RetailerModel.company_ref_id.in_(cmp_ids))
        ret_rows = (await db.execute(stmt)).scalars().all()
        for ret in ret_rows:
            if ret.company_ref_id is None:
                continue
            c_id = int(ret.company_ref_id)
            if getattr(ret, "public_id", None) is not None:
                by_cmp_uuid[(c_id, str(ret.public_id))] = ret
            if getattr(ret, "retailer_ref_id", None) is not None:
                by_cmp_ref[(c_id, int(ret.retailer_ref_id))] = ret
        return by_cmp_uuid, by_cmp_ref

    @staticmethod
    def _resolve_row_retailer_info(
        row: Any,
        *,
        ret_by_cmp_uuid: Dict[Tuple[int, str], Any],
        ret_by_cmp_ref: Dict[Tuple[int, int], Any],
        company_meta: Optional[Dict[str, str]] = None,
    ) -> Tuple[str, Optional[str]]:
        cmp_val = getattr(row, "cmp_ref_id", None)
        cmp_id = int(cmp_val) if cmp_val is not None else None
        ret_rec = None
        if cmp_id is not None:
            r_uuid = getattr(row, "retailer_uuid", None)
            if r_uuid is not None:
                ret_rec = ret_by_cmp_uuid.get((cmp_id, str(r_uuid)))
            u_ref = getattr(row, "user_ref_id", None)
            if ret_rec is None and u_ref is not None:
                ret_rec = ret_by_cmp_ref.get((cmp_id, int(u_ref)))

        raw_code = (
            (str(getattr(ret_rec, "retailer_code", None) or "").strip() if ret_rec else "")
            or str(getattr(row, "retailer_code", None) or "").strip()
        )
        resolved_code = raw_code or None

        forbidden = {"", "--", "RETAILER", "RETAILER PARTNER", "RETAILER NAME UNAVAILABLE"}
        if resolved_code:
            forbidden.add(resolved_code.upper())
        if company_meta:
            for ck in ("company_code", "company_name", "raw_company_name", "display_name", "legal_name", "short_name"):
                cv = str(company_meta.get(ck) or "").strip()
                if cv:
                    forbidden.add(cv.upper())

        candidates: List[Optional[str]] = []
        if ret_rec is not None:
            candidates.extend([
                getattr(ret_rec, "owner_name", None),
                getattr(ret_rec, "store_name", None),
            ])
        stored_name = getattr(row, "retailer_name", None)
        if stored_name and "@" not in str(stored_name):
            candidates.append(stored_name)

        for cand in candidates:
            val = str(cand or "").strip()
            if val and val.upper() not in forbidden:
                return val, resolved_code
        return "Retailer Name Unavailable", resolved_code

    @classmethod
    def _build_report_filters(
        cls,
        *,
        cmp_ref_id: Optional[int],
        user_type_ref_id: Optional[int],
        user_ref_id: Optional[int],
        is_admin: bool,
        retailer_ref_id: Optional[int] = None,
        service_mode: Optional[str] = None,
        operator_code: Optional[str] = None,
        status_filter: Optional[str] = None,
        execution_mode_filter: Optional[str] = None,
        order_id: Optional[str] = None,
        mobile: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> List[Any]:
        M = MobileRechargeTransactionModel
        clauses: List[Any] = []
        if cmp_ref_id is not None:
            clauses.append(M.cmp_ref_id == cmp_ref_id)

        if not is_admin:
            clauses.append(M.user_type_ref_id == user_type_ref_id)
            clauses.append(M.user_ref_id == user_ref_id)
        elif retailer_ref_id is not None:
            clauses.append(M.user_ref_id == int(retailer_ref_id))

        if service_mode and service_mode.strip().upper() != "ALL":
            sm_up = service_mode.strip().upper()
            if sm_up in ("PREPAID", "POSTPAID"):
                clauses.append(M.service_mode == sm_up)

        if operator_code and operator_code.strip().upper() != "ALL":
            clauses.append(M.operator_code == operator_code.strip().upper())

        if status_filter and status_filter.strip().upper() != "ALL":
            st_up = status_filter.strip().upper()
            if st_up == "PENDING":
                clauses.append(M.status.in_(("PENDING", "INITIATED", "PROCESSING")))
            else:
                clauses.append(M.status == st_up)

        if execution_mode_filter and execution_mode_filter.strip().upper() != "ALL":
            em_up = execution_mode_filter.strip().upper()
            if em_up in ("MOCK", "LIVE"):
                clauses.append(M.execution_mode == em_up)

        if order_id and order_id.strip():
            oq = f"%{order_id.strip()}%"
            if is_admin:
                clauses.append(or_(M.order_id.ilike(oq), M.vendor_txn_id.ilike(oq), M.operator_ref.ilike(oq)))
            else:
                clauses.append(M.order_id.ilike(oq))

        if mobile and mobile.strip():
            mq = f"%{mobile.strip()}%"
            clauses.append(or_(M.mobile_number.ilike(mq), M.masked_mobile.ilike(mq)))

        if search and search.strip():
            q = f"%{search.strip()}%"
            search_ors = [
                M.order_id.ilike(q),
                M.operator_name.ilike(q),
                M.operator_code.ilike(q),
                M.operator_ref.ilike(q),
                M.vendor_txn_id.ilike(q),
                M.masked_mobile.ilike(q),
                M.mobile_number.ilike(q),
                M.circle_name.ilike(q),
            ]
            if is_admin:
                search_ors.extend([M.retailer_code.ilike(q), M.retailer_name.ilike(q), M.reversal_txn_id.ilike(q)])
            clauses.append(or_(*search_ors))

        start_utc, end_utc = cls._parse_ist_date_bounds(date_from, date_to)
        if start_utc is not None:
            clauses.append(M.created_at >= start_utc)
        if end_utc is not None:
            clauses.append(M.created_at <= end_utc)

        return clauses

    @classmethod
    async def _build_ledger_financial_map(
        cls,
        db: AsyncSession,
        rows: Sequence[Any],
    ) -> Dict[str, Dict[str, float]]:
        """
        Reconcile report financial columns (AMOUNT, COMMISSION, GST & FEE, WALLET DEBIT)
        from authoritative wallet ledger tables (`mobile_recharge_mock_wallet_ledger`
        for mock transactions and `transactions` for live transactions).
        """
        result: Dict[str, Dict[str, float]] = {}
        if not rows:
            return result

        from app.application.ledger_standardization import (
            classify_ledger_component,
            resolve_original_txn_id,
        )

        mock_rows_by_oid: Dict[str, Any] = {}
        live_rows_by_oid: Dict[str, Any] = {}
        for r in rows:
            oid = str(getattr(r, "order_id", "") or "").strip()
            if not oid:
                continue
            if bool(getattr(r, "is_mock", False)):
                mock_rows_by_oid[oid] = r
            else:
                live_rows_by_oid[oid] = r

        if mock_rows_by_oid:
            ledger_rows = (
                await db.execute(
                    select(
                        MobileRechargeMockWalletLedgerModel.order_id,
                        MobileRechargeMockWalletLedgerModel.txn_id,
                        MobileRechargeMockWalletLedgerModel.entry_type,
                        MobileRechargeMockWalletLedgerModel.service_name,
                        MobileRechargeMockWalletLedgerModel.amount,
                        MobileRechargeMockWalletLedgerModel.principal_amount,
                        MobileRechargeMockWalletLedgerModel.service_fee,
                        MobileRechargeMockWalletLedgerModel.gst_amount,
                        MobileRechargeMockWalletLedgerModel.commission_amount,
                    ).where(MobileRechargeMockWalletLedgerModel.order_id.in_(list(mock_rows_by_oid.keys())))
                )
            ).all()

            grouped_mock: Dict[str, List[Any]] = {}
            for lr in ledger_rows:
                grouped_mock.setdefault(str(lr.order_id), []).append(lr)

            for oid, lr_list in grouped_mock.items():
                row_obj = mock_rows_by_oid[oid]
                principal_d = Decimal("0.00")
                fee_d = Decimal("0.00")
                gst_d = Decimal("0.00")
                comm_d = Decimal("0.00")
                debit_d = Decimal("0.00")
                credit_d = Decimal("0.00")
                for lr in lr_list:
                    et = str(lr.entry_type or "").strip().upper()
                    svc = str(lr.service_name or "").strip().upper()
                    l_tid = str(lr.txn_id or "").strip().upper()
                    amt_d = _d2(lr.amount)
                    if et == "DEBIT":
                        debit_d += amt_d
                        if svc == "MOCK_COMM_REVERSAL" or l_tid.startswith("MOCK-REV-COMM-"):
                            comm_d -= _d2(lr.commission_amount) if _d2(lr.commission_amount) > 0 else amt_d
                        elif svc == "MOCK_GST" or l_tid.startswith("MOCK-GST-"):
                            gst_d += _d2(lr.gst_amount) if _d2(lr.gst_amount) > 0 else amt_d
                        else:
                            if _d2(lr.principal_amount) > 0:
                                principal_d += _d2(lr.principal_amount)
                            fee_d += _d2(lr.service_fee)
                            gst_d += _d2(lr.gst_amount)
                    elif et == "CREDIT":
                        credit_d += amt_d
                        if svc == "MOCK_COMMISSION" or l_tid.startswith("MOCK-COMM-"):
                            comm_d += _d2(lr.commission_amount) if _d2(lr.commission_amount) > 0 else amt_d
                        elif svc == "MOCK_GST_REVERSAL" or l_tid.startswith("MOCK-REV-GST-"):
                            gst_d -= _d2(lr.gst_amount) if _d2(lr.gst_amount) > 0 else amt_d
                        elif svc.endswith("_REVERSAL") or l_tid.startswith("MOCK-REV-"):
                            fee_d -= _d2(lr.service_fee)
                            gst_d -= _d2(lr.gst_amount)

                if principal_d <= Decimal("0.00"):
                    principal_d = _d2(getattr(row_obj, "recharge_amount", 0))
                status_up = str(getattr(row_obj, "status", "") or "").upper()
                net_debit_d = (
                    _d2(getattr(row_obj, "total_debit_amount", 0))
                    if status_up == "REVERSED"
                    else max(Decimal("0.00"), debit_d - credit_d)
                )
                result[oid] = {
                    "recharge_amount": float(principal_d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                    "service_fee": float(max(Decimal("0.00"), fee_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                    "gst_amount": float(max(Decimal("0.00"), gst_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                    "commission_amount": float(max(Decimal("0.00"), comm_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                    "total_debit_amount": float(net_debit_d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                }

        if live_rows_by_oid:
            lookup_ids: List[str] = []
            for oid in live_rows_by_oid:
                lookup_ids.extend(
                    [oid, f"COMM-{oid}", f"GST-{oid}", f"REV-{oid}", f"REV-COMM-{oid}", f"REV-GST-{oid}"]
                )
            live_ledger_rows: List[Any] = []
            try:
                async with db.begin_nested():
                    stmt_live = text(
                        "SELECT txn_id, ref_id, service_name, entry_type, amount, narration "
                        "FROM transactions "
                        "WHERE txn_id IN :lookup_ids OR ref_id IN :lookup_ids"
                    ).bindparams(bindparam("lookup_ids", expanding=True))
                    live_ledger_rows = (await db.execute(stmt_live, {"lookup_ids": lookup_ids})).all()
            except Exception:
                live_ledger_rows = []

            grouped_live: Dict[str, List[Any]] = {}
            for lr in live_ledger_rows:
                raw_tid = str(lr.txn_id or "").strip()
                raw_ref = str(lr.ref_id or "").strip()
                target_oid, _, _ = resolve_original_txn_id(raw_tid, raw_ref)
                if target_oid not in live_rows_by_oid:
                    if raw_tid in live_rows_by_oid:
                        target_oid = raw_tid
                    elif raw_ref in live_rows_by_oid:
                        target_oid = raw_ref
                    else:
                        stripped_ref, _, _ = resolve_original_txn_id(raw_ref, None)
                        if stripped_ref in live_rows_by_oid:
                            target_oid = stripped_ref
                if target_oid in live_rows_by_oid:
                    grouped_live.setdefault(target_oid, []).append(lr)

            for oid, lr_list in grouped_live.items():
                row_obj = live_rows_by_oid[oid]
                principal_d = Decimal("0.00")
                fee_d = Decimal("0.00")
                gst_d = Decimal("0.00")
                comm_d = Decimal("0.00")
                debit_d = Decimal("0.00")
                credit_d = Decimal("0.00")
                for lr in lr_list:
                    et = str(lr.entry_type or "").strip().upper()
                    t_up = str(lr.txn_id or "").strip().upper()
                    r_up = str(lr.ref_id or "").strip().upper()
                    s_up = str(lr.service_name or "").strip().upper()
                    amt_d = _d2(lr.amount)
                    comp = classify_ledger_component(
                        lr.narration,
                        raw_service=lr.service_name,
                        is_reversal=t_up.startswith(("REV-", "REFUND-")) or r_up.startswith(("REV-", "REFUND-")),
                    )
                    if et == "DEBIT":
                        debit_d += amt_d
                        if s_up == "COMMISSION" or t_up.startswith(("COMM-", "REV-COMM-")) or r_up.startswith(("COMM-", "REV-COMM-")) or comp == "Commission":
                            comm_d -= amt_d
                        elif s_up in ("GST", "GST_CREDIT") or t_up.startswith("GST-") or r_up.startswith("GST-") or comp == "GST":
                            gst_d += amt_d
                        elif comp == "Service Charge":
                            fee_d += amt_d
                        else:
                            principal_d += amt_d
                    elif et == "CREDIT":
                        credit_d += amt_d
                        if s_up == "COMMISSION" or t_up.startswith("COMM-") or r_up.startswith("COMM-") or comp == "Commission":
                            comm_d += amt_d
                        elif s_up in ("GST", "GST_CREDIT") or t_up.startswith("REV-GST-") or r_up.startswith("REV-GST-") or comp == "GST":
                            gst_d -= amt_d
                        elif comp == "Service Charge":
                            fee_d -= amt_d

                if debit_d <= Decimal("0.00"):
                    continue
                stored_principal_d = _d2(getattr(row_obj, "recharge_amount", 0))
                stored_fee_d = _d2(getattr(row_obj, "service_fee", 0))
                if principal_d <= Decimal("0.00") or (
                    fee_d == Decimal("0.00")
                    and stored_fee_d > Decimal("0.00")
                    and stored_principal_d > Decimal("0.00")
                    and principal_d > stored_principal_d
                ):
                    principal_d = stored_principal_d
                status_up = str(getattr(row_obj, "status", "") or "").upper()
                net_debit_d = (
                    _d2(getattr(row_obj, "total_debit_amount", 0))
                    if status_up == "REVERSED"
                    else max(Decimal("0.00"), debit_d - credit_d)
                )
                result[oid] = {
                    "recharge_amount": float(principal_d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                    "service_fee": float(max(Decimal("0.00"), fee_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                    "gst_amount": float(max(Decimal("0.00"), gst_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                    "commission_amount": float(max(Decimal("0.00"), comm_d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                    "total_debit_amount": float(net_debit_d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                }

        return result

    @classmethod
    async def get_transactions_report_grid(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: Optional[int],
        user_type_ref_id: Optional[int],
        user_ref_id: Optional[int],
        is_admin: bool,
        is_super_admin: bool = False,
        caller_cmp_ref_id: Optional[int] = None,
        retailer_ref_id: Optional[int] = None,
        service_mode: Optional[str] = None,
        operator_code: Optional[str] = None,
        status_filter: Optional[str] = None,
        execution_mode_filter: Optional[str] = None,
        order_id: Optional[str] = None,
        mobile: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
        page: int = 1,
        limit: int = 10,
    ) -> Dict[str, Any]:
        """
        Dedicated Recharge Transaction Report grid mirroring PayIn Report architecture
        with strict Recharge-only data separation, server-side summary aggregates,
        sorting, and offset pagination.
        """
        M = MobileRechargeTransactionModel
        ist = timezone(timedelta(hours=5, minutes=30))
        safe_page = max(1, int(page or 1))
        safe_limit = max(1, min(int(limit or 10), 100))
        offset = (safe_page - 1) * safe_limit

        clauses = cls._build_report_filters(
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            is_admin=is_admin,
            retailer_ref_id=retailer_ref_id,
            service_mode=service_mode,
            operator_code=operator_code,
            status_filter=status_filter,
            execution_mode_filter=execution_mode_filter,
            order_id=order_id,
            mobile=mobile,
            search=search,
            date_from=date_from,
            date_to=date_to,
        )

        # 1. Single aggregate query for KPI summary cards and footer totals
        agg_stmt = select(
            func.count(M.mobile_recharge_transactions_ref_id).label("total_count"),
            func.coalesce(
                func.sum(case((M.status == "SUCCESS", M.recharge_amount), else_=0)), 0
            ).label("total_volume"),
            func.coalesce(
                func.sum(case((M.status == "SUCCESS", M.total_debit_amount), else_=0)), 0
            ).label("total_debit_amount"),
            func.coalesce(
                func.sum(case((M.status == "SUCCESS", M.commission_amount), else_=0)), 0
            ).label("total_commission"),
            func.coalesce(
                func.sum(case((M.status == "SUCCESS", M.service_fee), else_=0)), 0
            ).label("total_service_fee"),
            func.coalesce(
                func.sum(case((M.status == "SUCCESS", M.gst_amount), else_=0)), 0
            ).label("total_gst"),
            func.coalesce(
                func.sum(case((M.status == "SUCCESS", 1), else_=0)), 0
            ).label("successful_transactions"),
            func.coalesce(
                func.sum(case((M.status.in_(("PENDING", "INITIATED", "PROCESSING")), 1), else_=0)), 0
            ).label("pending_transactions"),
            func.coalesce(
                func.sum(case((M.status.in_(("PENDING", "INITIATED", "PROCESSING")), M.recharge_amount), else_=0)),
                0,
            ).label("pending_amount"),
            func.coalesce(
                func.sum(case((M.status == "FAILED", 1), else_=0)), 0
            ).label("failed_transactions"),
            func.coalesce(
                func.sum(case((M.status == "FAILED", M.recharge_amount), else_=0)), 0
            ).label("failed_amount"),
            func.coalesce(
                func.sum(case((M.status == "REVERSED", 1), else_=0)), 0
            ).label("reversed_transactions"),
            func.coalesce(
                func.sum(case((M.status == "REVERSED", M.recharge_amount), else_=0)), 0
            ).label("reversed_amount"),
        ).where(*clauses)

        agg_row = (await db.execute(agg_stmt)).first()
        total_records = int(agg_row.total_count or 0) if agg_row else 0
        total_volume = float(agg_row.total_volume or 0) if agg_row else 0.0
        total_debit = float(agg_row.total_debit_amount or 0) if agg_row else 0.0
        total_commission = float(agg_row.total_commission or 0) if agg_row else 0.0
        total_service_fee = float(agg_row.total_service_fee or 0) if agg_row else 0.0
        total_gst = float(agg_row.total_gst or 0) if agg_row else 0.0
        succ_txns = int(agg_row.successful_transactions or 0) if agg_row else 0
        pending_txns = int(agg_row.pending_transactions or 0) if agg_row else 0
        pending_amt = float(agg_row.pending_amount or 0) if agg_row else 0.0
        failed_txns = int(agg_row.failed_transactions or 0) if agg_row else 0
        failed_amt = float(agg_row.failed_amount or 0) if agg_row else 0.0
        reversed_txns = int(agg_row.reversed_transactions or 0) if agg_row else 0
        reversed_amt = float(agg_row.reversed_amount or 0) if agg_row else 0.0
        succ_rate = round((succ_txns / total_records) * 100, 1) if total_records > 0 else 0.0

        summary_data = {
            "total_transactions": total_records,
            "total_volume": round(total_volume, 2),
            "total_debit_amount": round(total_debit, 2),
            "total_commission": round(total_commission, 2),
            "total_service_fee": round(total_service_fee, 2),
            "total_gst": round(total_gst, 2),
            "successful_transactions": succ_txns,
            "successful_amount": round(total_volume, 2),
            "pending_transactions": pending_txns,
            "pending_amount": round(pending_amt, 2),
            "failed_transactions": failed_txns,
            "failed_amount": round(failed_amt, 2),
            "reversed_transactions": reversed_txns,
            "reversed_amount": round(reversed_amt, 2),
            "success_rate": succ_rate,
        }

        # 2. Whitelisted sort column + direction
        sort_map = {
            "created_at": M.created_at,
            "order_id": M.order_id,
            "service_mode": M.service_mode,
            "operator_name": M.operator_name,
            "recharge_amount": M.recharge_amount,
            "commission_amount": M.commission_amount,
            "total_debit_amount": M.total_debit_amount,
            "status": M.status,
        }
        sort_col = sort_map.get((sort_by or "created_at").strip(), M.created_at)
        is_asc = str(sort_dir or "desc").strip().lower() == "asc"
        order_exprs = (
            (asc(sort_col), asc(M.mobile_recharge_transactions_ref_id))
            if is_asc
            else (desc(sort_col), desc(M.mobile_recharge_transactions_ref_id))
        )

        # 3. Column-projected paginated rows query
        data_stmt = (
            select(
                M.mobile_recharge_transactions_ref_id,
                M.public_id,
                M.order_id,
                M.cmp_ref_id,
                M.user_type_ref_id,
                M.user_ref_id,
                M.retailer_uuid,
                M.retailer_code,
                M.retailer_name,
                M.service_mode,
                M.operator_code,
                M.operator_name,
                M.mobile_number,
                M.masked_mobile,
                M.circle_name,
                M.recharge_amount,
                M.service_fee,
                M.gst_amount,
                M.commission_amount,
                M.vendor_commission_amount,
                M.vendor_gst_amount,
                M.company_commission_amount,
                M.company_gst_amount,
                M.total_debit_amount,
                M.wallet_debit_txn_id,
                M.commission_credit_txn_id,
                M.commission_credit_status,
                M.reversal_txn_id,
                M.reversal_status,
                M.reversal_amount,
                M.vendor_txn_id,
                M.operator_ref,
                M.execution_environment,
                M.execution_mode,
                M.is_mock,
                M.mock_scenario,
                M.status,
                M.status_message,
                M.created_at,
                M.completed_at,
            )
            .where(*clauses)
            .order_by(*order_exprs)
            .limit(safe_limit)
            .offset(offset)
        )
        raw_rows = (await db.execute(data_stmt)).all()

        company_lookup = await cls._build_company_lookup(
            db, {int(r.cmp_ref_id) for r in raw_rows if r.cmp_ref_id is not None}
        )
        ret_by_cmp_uuid, ret_by_cmp_ref = await cls._build_retailer_lookup(db, raw_rows)
        ledger_fin_map = await cls._build_ledger_financial_map(db, raw_rows)

        items: List[Dict[str, Any]] = []
        for idx, r in enumerate(raw_rows):
            is_reversal_confirmed = bool(
                r.status == "REVERSED"
                and r.reversal_status == "REVERSED"
                and r.reversal_txn_id
                and r.reversal_amount is not None
            )
            customer_copy = sanitize_customer_recharge_message(
                r.status_message,
                status=r.status,
                reversal_status=r.reversal_status,
                reversal_confirmed=is_reversal_confirmed,
            )
            created_dt = r.created_at
            if created_dt is not None:
                dt_aware = created_dt if created_dt.tzinfo else created_dt.replace(tzinfo=timezone.utc)
                dt_ist = dt_aware.astimezone(ist)
                date_str = dt_ist.strftime("%d %b %Y")
                time_str = dt_ist.strftime("%I:%M %p")
            else:
                date_str = "--"
                time_str = "--"

            comp_meta = company_lookup.get(int(r.cmp_ref_id), {}) if r.cmp_ref_id is not None else {}
            resolved_ret_name, resolved_ret_code = cls._resolve_row_retailer_info(
                r,
                ret_by_cmp_uuid=ret_by_cmp_uuid,
                ret_by_cmp_ref=ret_by_cmp_ref,
                company_meta=comp_meta,
            )
            fin_ov = ledger_fin_map.get(str(r.order_id or "").strip(), {})
            item_dict: Dict[str, Any] = {
                "s_no": offset + idx + 1,
                "transaction_ref_id": r.mobile_recharge_transactions_ref_id,
                "public_id": str(r.public_id),
                "tid": (r.vendor_txn_id or r.order_id) if is_admin else r.order_id,
                "order_id": r.order_id,
                "cmp_ref_id": r.cmp_ref_id,
                "user_type_ref_id": r.user_type_ref_id,
                "user_ref_id": r.user_ref_id,
                "retailer_code": resolved_ret_code,
                "retailer_name": resolved_ret_name,
                "service_mode": r.service_mode,
                "operator_code": r.operator_code,
                "operator_name": r.operator_name,
                "logo_url": _resolve_default_operator_logo(r.operator_code),
                "mobile_number": r.mobile_number or r.masked_mobile,
                "masked_mobile": r.mobile_number or r.masked_mobile,
                "circle_name": r.circle_name,
                "recharge_amount": fin_ov.get("recharge_amount", float(r.recharge_amount)),
                "service_fee": fin_ov.get("service_fee", float(r.service_fee)),
                "gst_amount": fin_ov.get("gst_amount", float(r.gst_amount)),
                "commission_amount": fin_ov.get("commission_amount", float(r.commission_amount)),
                "total_debit_amount": fin_ov.get("total_debit_amount", float(r.total_debit_amount)),
                "wallet_debit_txn_id": r.wallet_debit_txn_id,
                "commission_credit_txn_id": r.commission_credit_txn_id,
                "commission_credit_status": r.commission_credit_status,
                "reversal_txn_id": r.reversal_txn_id,
                "reversal_status": r.reversal_status,
                "reversal_amount": float(r.reversal_amount) if r.reversal_amount is not None else None,
                "reversal_confirmed": is_reversal_confirmed,
                "vendor_txn_id": r.vendor_txn_id if is_admin else None,
                "operator_ref": r.operator_ref,
                "execution_environment": r.execution_environment or "PROD",
                "execution_mode": r.execution_mode or "LIVE",
                "is_mock": bool(r.is_mock),
                "mock_scenario": r.mock_scenario if (is_admin or r.is_mock) else None,
                "status": r.status,
                "status_message": r.status_message if is_admin else customer_copy["message"],
                "customer_title": customer_copy["title"],
                "customer_message": customer_copy["message"],
                "date": date_str,
                "time": time_str,
                "date_time": f"{date_str} {time_str}" if date_str != "--" else "--",
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            }
            if is_admin:
                item_dict.update(
                    {
                        "company_name": comp_meta.get("company_name") or "",
                        "company_code": comp_meta.get("company_code") or "",
                        "vendor_commission_amount": float(r.vendor_commission_amount or 0),
                        "vendor_gst_amount": float(r.vendor_gst_amount or 0),
                        "company_commission_amount": float(r.company_commission_amount or 0),
                        "company_gst_amount": float(r.company_gst_amount or 0),
                    }
                )
            items.append(item_dict)

        # 4. Dynamic operator filter options for company (or across companies for super admin)
        op_stmt = select(
            MobileRechargeOperatorModel.operator_code,
            MobileRechargeOperatorModel.operator_name,
            MobileRechargeOperatorModel.service_mode,
            MobileRechargeOperatorModel.logo_url,
        ).where(MobileRechargeOperatorModel.is_active == True)
        if cmp_ref_id is not None:
            op_stmt = op_stmt.where(MobileRechargeOperatorModel.cmp_ref_id == cmp_ref_id)
        op_rows = (await db.execute(op_stmt.order_by(MobileRechargeOperatorModel.operator_name))).all()

        operators_seen: Dict[str, Dict[str, Any]] = {}
        for op in op_rows:
            if op.operator_code not in operators_seen:
                operators_seen[op.operator_code] = {
                    "value": op.operator_code,
                    "label": f"{op.operator_name} ({op.service_mode})",
                    "operator_name": op.operator_name,
                    "service_mode": op.service_mode,
                    "logo_url": op.logo_url or _resolve_default_operator_logo(op.operator_code),
                }
        operators_options = list(operators_seen.values())

        companies_options: List[Dict[str, Any]] = []
        retailers_options: List[Dict[str, Any]] = []
        if is_admin:
            comp_opt_stmt = select(
                CompanyModel.company_ref_id,
                CompanyModel.company_code,
                CompanyModel.display_name,
                CompanyModel.company_name,
            )
            if not is_super_admin and caller_cmp_ref_id is not None:
                comp_opt_stmt = comp_opt_stmt.where(CompanyModel.company_ref_id == caller_cmp_ref_id)
            elif not is_super_admin and cmp_ref_id is not None:
                comp_opt_stmt = comp_opt_stmt.where(CompanyModel.company_ref_id == cmp_ref_id)
            comp_opt_rows = (await db.execute(comp_opt_stmt.order_by(CompanyModel.company_ref_id))).all()
            companies_options = [
                {
                    "value": str(c.company_ref_id),
                    "label": f"{c.display_name or c.company_name or c.company_code} ({c.company_code})",
                    "company_name": c.display_name or c.company_name or c.company_code,
                    "company_code": c.company_code,
                }
                for c in comp_opt_rows
                if c.company_ref_id is not None
            ]

            ret_stmt = select(
                M.cmp_ref_id,
                M.user_ref_id,
                func.max(M.retailer_name).label("retailer_name"),
                func.max(M.retailer_code).label("retailer_code"),
            ).group_by(M.cmp_ref_id, M.user_ref_id)
            if cmp_ref_id is not None:
                ret_stmt = ret_stmt.where(M.cmp_ref_id == cmp_ref_id)
            ret_rows = (await db.execute(ret_stmt.order_by(asc(M.user_ref_id)))).all()
            ret_opt_cmp = await cls._build_company_lookup(
                db, {int(rr.cmp_ref_id) for rr in ret_rows if rr.cmp_ref_id is not None}
            )
            _, ret_opt_by_ref = await cls._build_retailer_lookup(db, ret_rows)
            seen_ret_vals: set[str] = set()
            for rr in ret_rows:
                val_str = str(rr.user_ref_id)
                if val_str in seen_ret_vals:
                    continue
                seen_ret_vals.add(val_str)
                cm_opt = ret_opt_cmp.get(int(rr.cmp_ref_id), {}) if rr.cmp_ref_id is not None else {}
                rname, rcode = cls._resolve_row_retailer_info(
                    rr,
                    ret_by_cmp_uuid={},
                    ret_by_cmp_ref=ret_opt_by_ref,
                    company_meta=cm_opt,
                )
                retailers_options.append(
                    {
                        "value": val_str,
                        "label": f"{rname} ({rcode})" if rcode else rname,
                        "retailer_name": rname,
                        "retailer_code": rcode,
                    }
                )
            retailers_options.sort(key=lambda x: str(x["retailer_name"]).lower())

        total_pages = max(1, (total_records + safe_limit - 1) // safe_limit)
        filter_opts: Dict[str, Any] = {
            "operators": operators_options,
            "service_modes": [
                {"value": "PREPAID", "label": "Prepaid"},
                {"value": "POSTPAID", "label": "Postpaid"},
            ],
            "statuses": [
                {"value": "SUCCESS", "label": "Success"},
                {"value": "PENDING", "label": "Pending"},
                {"value": "FAILED", "label": "Failed"},
                {"value": "REVERSED", "label": "Reversed"},
            ],
        }
        if is_admin:
            filter_opts["companies"] = companies_options
            filter_opts["retailers"] = retailers_options
            filter_opts["execution_modes"] = [
                {"value": "LIVE", "label": "Live Vendor"},
                {"value": "MOCK", "label": "Dev / Mock"},
            ]

        return {
            "items": items,
            "pagination": {
                "page": safe_page,
                "limit": safe_limit,
                "total_records": total_records,
                "total_pages": total_pages,
            },
            "summary": summary_data,
            "footer_totals": {
                "total_transactions": total_records,
                "total_volume": round(total_volume, 2),
                "total_debit_amount": round(total_debit, 2),
                "total_commission": round(total_commission, 2),
                "total_service_fee": round(total_service_fee, 2),
                "total_gst": round(total_gst, 2),
            },
            "filter_options": filter_opts,
        }

    @classmethod
    async def list_report_export_rows(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: Optional[int],
        user_type_ref_id: Optional[int],
        user_ref_id: Optional[int],
        is_admin: bool,
        retailer_ref_id: Optional[int] = None,
        service_mode: Optional[str] = None,
        operator_code: Optional[str] = None,
        status_filter: Optional[str] = None,
        execution_mode_filter: Optional[str] = None,
        order_id: Optional[str] = None,
        mobile: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 5000,
    ) -> List[Dict[str, Any]]:
        M = MobileRechargeTransactionModel
        clauses = cls._build_report_filters(
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            is_admin=is_admin,
            retailer_ref_id=retailer_ref_id,
            service_mode=service_mode,
            operator_code=operator_code,
            status_filter=status_filter,
            execution_mode_filter=execution_mode_filter,
            order_id=order_id,
            mobile=mobile,
            search=search,
            date_from=date_from,
            date_to=date_to,
        )
        safe_limit = max(1, min(int(limit or 5000), 5000))
        rows = (
            await db.execute(
                select(M)
                .where(*clauses)
                .order_by(desc(M.created_at), desc(M.mobile_recharge_transactions_ref_id))
                .limit(safe_limit)
            )
        ).scalars().all()
        comp_lookup = await cls._build_company_lookup(
            db, {int(r.cmp_ref_id) for r in rows if r.cmp_ref_id is not None}
        )
        exp_ret_uuid, exp_ret_ref = await cls._build_retailer_lookup(db, rows)
        exp_ledger_fin = await cls._build_ledger_financial_map(db, rows)
        serialized: List[Dict[str, Any]] = []
        for r in rows:
            item = cls.serialize_transaction(r, include_vendor_details=is_admin)
            fin_ov = exp_ledger_fin.get(str(r.order_id or "").strip(), {})
            if fin_ov:
                item["recharge_amount"] = fin_ov["recharge_amount"]
                item["service_fee"] = fin_ov["service_fee"]
                item["gst_amount"] = fin_ov["gst_amount"]
                item["commission_amount"] = fin_ov["commission_amount"]
                item["total_debit_amount"] = fin_ov["total_debit_amount"]
            cm = comp_lookup.get(int(r.cmp_ref_id), {}) if r.cmp_ref_id is not None else {}
            rname, rcode = cls._resolve_row_retailer_info(
                r,
                ret_by_cmp_uuid=exp_ret_uuid,
                ret_by_cmp_ref=exp_ret_ref,
                company_meta=cm,
            )
            item["retailer_name"] = rname
            item["retailer_code"] = rcode
            if is_admin:
                item["company_name"] = cm.get("company_name") or ""
                item["company_code"] = cm.get("company_code") or ""
            serialized.append(item)
        return serialized

    @classmethod
    async def list_transactions(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: Optional[int],
        user_type_ref_id: Optional[int],
        user_ref_id: Optional[int],
        is_admin: bool,
        service_mode: Optional[str] = None,
        status_filter: Optional[str] = None,
        execution_mode_filter: Optional[str] = None,
        exclude_mock: bool = False,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        stmt = select(MobileRechargeTransactionModel)
        if cmp_ref_id is not None:
            stmt = stmt.where(MobileRechargeTransactionModel.cmp_ref_id == cmp_ref_id)
        if not is_admin:
            stmt = stmt.where(
                MobileRechargeTransactionModel.user_type_ref_id == user_type_ref_id,
                MobileRechargeTransactionModel.user_ref_id == user_ref_id,
            )
        if exclude_mock:
            stmt = stmt.where(MobileRechargeTransactionModel.is_mock == False)
        if execution_mode_filter and execution_mode_filter.upper() != "ALL":
            em_up = execution_mode_filter.strip().upper()
            if em_up in ("MOCK", "LIVE"):
                stmt = stmt.where(MobileRechargeTransactionModel.execution_mode == em_up)
        if service_mode and service_mode.upper() != "ALL":
            stmt = stmt.where(MobileRechargeTransactionModel.service_mode == service_mode.upper())
        if status_filter and status_filter.upper() != "ALL":
            stmt = stmt.where(MobileRechargeTransactionModel.status == status_filter.upper())
        if search and search.strip():
            q = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    MobileRechargeTransactionModel.order_id.ilike(q),
                    MobileRechargeTransactionModel.mobile_number.ilike(q),
                    MobileRechargeTransactionModel.operator_name.ilike(q),
                    MobileRechargeTransactionModel.operator_ref.ilike(q),
                    MobileRechargeTransactionModel.retailer_code.ilike(q),
                    MobileRechargeTransactionModel.retailer_name.ilike(q),
                )
            )
        if date_from:
            stmt = stmt.where(
                MobileRechargeTransactionModel.created_at >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00")
            )
        if date_to:
            stmt = stmt.where(
                MobileRechargeTransactionModel.created_at <= datetime.fromisoformat(f"{date_to}T23:59:59+00:00")
            )

        rows = (
            await db.execute(stmt.order_by(desc(MobileRechargeTransactionModel.created_at)).limit(limit))
        ).scalars().all()
        comp_lookup = await cls._build_company_lookup(
            db, {int(r.cmp_ref_id) for r in rows if r.cmp_ref_id is not None}
        )
        lst_ret_uuid, lst_ret_ref = await cls._build_retailer_lookup(db, rows)
        ledger_fin_map = await cls._build_ledger_financial_map(db, rows)
        out_list: List[Dict[str, Any]] = []
        for r in rows:
            item = cls.serialize_transaction(r, include_vendor_details=is_admin)
            lf = ledger_fin_map.get(r.order_id, {})
            if lf:
                item["recharge_amount"] = float(lf.get("recharge_amount", item["recharge_amount"]))
                item["service_fee"] = float(lf.get("service_fee", item["service_fee"]))
                item["gst_amount"] = float(lf.get("gst_amount", item["gst_amount"]))
                item["commission_amount"] = float(lf.get("commission_amount", item["commission_amount"]))
                item["total_debit_amount"] = float(lf.get("total_debit_amount", item["total_debit_amount"]))
            cm = comp_lookup.get(int(r.cmp_ref_id), {}) if r.cmp_ref_id is not None else {}
            rname, rcode = cls._resolve_row_retailer_info(
                r,
                ret_by_cmp_uuid=lst_ret_uuid,
                ret_by_cmp_ref=lst_ret_ref,
                company_meta=cm,
            )
            item["retailer_name"] = rname
            item["retailer_code"] = rcode
            out_list.append(item)
        return out_list

    @classmethod
    async def get_transaction(
        cls,
        db: AsyncSession,
        *,
        order_id: str,
        cmp_ref_id: Optional[int],
        user_type_ref_id: int,
        user_ref_id: int,
        is_admin: bool,
    ) -> Dict[str, Any]:
        stmt = select(MobileRechargeTransactionModel).where(
            MobileRechargeTransactionModel.order_id == order_id.strip(),
        )
        if cmp_ref_id is not None:
            stmt = stmt.where(MobileRechargeTransactionModel.cmp_ref_id == cmp_ref_id)
        if not is_admin:
            stmt = stmt.where(
                MobileRechargeTransactionModel.user_type_ref_id == user_type_ref_id,
                MobileRechargeTransactionModel.user_ref_id == user_ref_id,
            )
        txn = (await db.execute(stmt)).scalars().first()
        if not txn:
            raise LookupError("Transaction not found.")
        comp_lookup = await cls._build_company_lookup(
            db, {int(txn.cmp_ref_id)} if txn.cmp_ref_id is not None else set()
        )
        ret_by_uuid, ret_by_ref = await cls._build_retailer_lookup(db, [txn])
        cm = comp_lookup.get(int(txn.cmp_ref_id), {}) if txn.cmp_ref_id is not None else {}
        rname, rcode = cls._resolve_row_retailer_info(
            txn,
            ret_by_cmp_uuid=ret_by_uuid,
            ret_by_cmp_ref=ret_by_ref,
            company_meta=cm,
        )
        out = cls.serialize_transaction(txn, include_vendor_details=is_admin)
        out["retailer_name"] = rname
        out["retailer_code"] = rcode
        return out

    # ------------------------------------------------------------------
    # Admin Configuration & Monitoring Helpers
    # ------------------------------------------------------------------

    @classmethod
    async def get_admin_overview(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
    ) -> Dict[str, Any]:
        catalog = await cls.get_catalog(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            include_inactive=True,
            allow_mock_scenario_control=True,
        )
        vc = (
            await db.execute(
                select(MobileRechargeVendorConfigModel).where(
                    MobileRechargeVendorConfigModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeVendorConfigModel.vendor_code == "EARTHLYPATH",
                )
            )
        ).scalars().first()

        bbps_fallback = None
        if not vc or not vc.authorised_key or not vc.token_key:
            bbps_fallback = (
                await db.execute(
                    select(BbpsVendorModel).where(
                        BbpsVendorModel.company_ref_id == cmp_ref_id,
                        BbpsVendorModel.is_active == True,
                        or_(
                            BbpsVendorModel.vendor_code == "EARTHLYPATH",
                            BbpsVendorModel.base_url.ilike("%earthlypath%"),
                        ),
                    )
                )
            ).scalars().first()

        rules = (
            await db.execute(
                select(MobileRechargeRuleConfigModel)
                .where(MobileRechargeRuleConfigModel.cmp_ref_id == cmp_ref_id)
                .order_by(
                    MobileRechargeRuleConfigModel.service_mode.asc(),
                    MobileRechargeRuleConfigModel.user_type_ref_id.asc(),
                )
            )
        ).scalars().all()

        return {
            "cmp_ref_id": cmp_ref_id,
            "recharge_status": resolve_recharge_environment().to_admin_dict(),
            "vendor": {
                "vendor_code": "EARTHLYPATH",
                "vendor_name": vc.vendor_name if vc else "EarthlyPath",
                "base_url": vc.base_url if vc else (bbps_fallback.base_url if bbps_fallback else "https://api.Earthlypath.com/api"),
                "authorised_key_masked": _mask_secret(vc.authorised_key) if vc and vc.authorised_key else (_mask_secret(bbps_fallback.authorised_key) if bbps_fallback else ""),
                "token_key_masked": _mask_secret(vc.token_key) if vc and vc.token_key else (_mask_secret(bbps_fallback.token_key) if bbps_fallback else ""),
                "using_shared_bbps_credentials": bool((not vc or not vc.authorised_key) and bbps_fallback),
                "has_callback_secret": bool(vc and vc.callback_secret),
                "timeout_seconds": int(vc.timeout_seconds) if vc else 30,
                "is_active": vc.is_active if vc else True,
            },
            "prepaid_enabled": catalog["prepaid_enabled"],
            "postpaid_enabled": catalog["postpaid_enabled"],
            "operators": catalog["operators"],
            "circles_count": len(catalog["circles"]),
            "rules": [
                {
                    "rule_ref_id": r.mobile_recharge_rule_configs_ref_id,
                    "cmp_ref_id": r.cmp_ref_id,
                    "user_type_ref_id": r.user_type_ref_id,
                    "service_mode": r.service_mode,
                    "operator_code": r.operator_code,
                    "is_service_enabled": r.is_service_enabled,
                    "allow_custom_prepaid_amount": r.allow_custom_prepaid_amount,
                    "commission_type": r.commission_type,
                    "commission_value": float(r.commission_value),
                    "vendor_commission_type": r.vendor_commission_type,
                    "vendor_commission_value": float(r.vendor_commission_value or 0),
                    "vendor_gst_applicable": bool(r.vendor_gst_applicable),
                    "vendor_gst_rate": float(r.vendor_gst_rate or 0),
                    "company_commission_type": r.company_commission_type,
                    "company_commission_value": float(r.company_commission_value or 0),
                    "company_gst_applicable": bool(r.company_gst_applicable),
                    "company_gst_rate": float(r.company_gst_rate or 0),
                    "fee_type": r.fee_type,
                    "fee_value": float(r.fee_value),
                    "fixed_fee": float(r.fixed_fee),
                    "gst_percent": float(r.gst_percent),
                    "min_amount": float(r.min_amount),
                    "max_amount": float(r.max_amount),
                }
                for r in rules
            ],
        }

    @classmethod
    async def upsert_vendor_config(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        actor_email: str,
        base_url: str,
        authorised_key: Optional[str],
        token_key: Optional[str],
        callback_secret: Optional[str],
        timeout_seconds: int,
        is_active: bool,
    ) -> Dict[str, Any]:
        await cls.ensure_company_ready(
            db, cmp_ref_id=cmp_ref_id, actor_user_type_ref_id=user_type_ref_id, actor_user_ref_id=user_ref_id
        )
        vc = (
            await db.execute(
                select(MobileRechargeVendorConfigModel).where(
                    MobileRechargeVendorConfigModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeVendorConfigModel.vendor_code == "EARTHLYPATH",
                )
            )
        ).scalars().first()
        if vc:
            vc.base_url = base_url.strip().rstrip("/")
            if authorised_key and authorised_key.strip():
                vc.authorised_key = authorised_key.strip()
            if token_key and token_key.strip():
                vc.token_key = token_key.strip()
            if callback_secret is not None and callback_secret.strip():
                vc.callback_secret = callback_secret.strip()
            vc.timeout_seconds = max(5, min(90, int(timeout_seconds or 30)))
            vc.is_active = bool(is_active)
            vc.updated_by = actor_email
        else:
            vc = MobileRechargeVendorConfigModel(
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                vendor_code="EARTHLYPATH",
                vendor_name="EarthlyPath",
                base_url=base_url.strip().rstrip("/"),
                authorised_key=(authorised_key or "").strip(),
                token_key=(token_key or "").strip(),
                callback_secret=(callback_secret or "").strip() or None,
                timeout_seconds=max(5, min(90, int(timeout_seconds or 30))),
                is_active=bool(is_active),
                created_by=actor_email,
                updated_by=actor_email,
            )
            db.add(vc)

        await cls._log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            event_type="CONFIG_UPDATE",
            actor_email=actor_email,
            remarks="Updated EarthlyPath vendor configuration",
        )
        await db.commit()
        return await cls.get_admin_overview(
            db, cmp_ref_id=cmp_ref_id, user_type_ref_id=user_type_ref_id, user_ref_id=user_ref_id
        )

    @classmethod
    async def upsert_operator(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        actor_email: str,
        service_mode: str,
        operator_code: str,
        operator_name: str,
        earthlypath_op_code: Optional[str],
        is_verified_code: bool,
        is_active: bool,
        min_amount: float,
        max_amount: float,
        logo_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_company_ready(
            db, cmp_ref_id=cmp_ref_id, actor_user_type_ref_id=user_type_ref_id, actor_user_ref_id=user_ref_id
        )
        mode = service_mode.strip().upper()
        code = operator_code.strip().upper()
        ep_code = earthlypath_op_code.strip() if earthlypath_op_code and earthlypath_op_code.strip() else None

        row = (
            await db.execute(
                select(MobileRechargeOperatorModel).where(
                    MobileRechargeOperatorModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeOperatorModel.service_mode == mode,
                    MobileRechargeOperatorModel.operator_code == code,
                )
            )
        ).scalars().first()
        if row:
            row.operator_name = operator_name.strip()
            row.earthlypath_op_code = ep_code
            row.is_verified_code = bool(is_verified_code and ep_code)
            row.is_active = bool(is_active)
            row.min_amount = float(min_amount)
            row.max_amount = float(max_amount)
            if logo_url is not None:
                row.logo_url = logo_url.strip() or None
            row.updated_by = actor_email
        else:
            row = MobileRechargeOperatorModel(
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                service_mode=mode,
                operator_code=code,
                operator_name=operator_name.strip(),
                earthlypath_op_code=ep_code,
                is_verified_code=bool(is_verified_code and ep_code),
                supports_plan_fetch=(mode == "PREPAID"),
                supports_bill_fetch=(mode == "POSTPAID"),
                min_amount=float(min_amount),
                max_amount=float(max_amount),
                logo_url=(logo_url.strip() if logo_url and logo_url.strip() else _resolve_default_operator_logo(code, ep_code)),
                is_active=bool(is_active),
                created_by=actor_email,
                updated_by=actor_email,
            )
            db.add(row)

        await cls._log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            event_type="CONFIG_UPDATE",
            actor_email=actor_email,
            remarks=f"Updated operator {mode}/{code} -> ep_code={ep_code}, active={is_active}",
        )
        await db.commit()
        return await cls.get_admin_overview(
            db, cmp_ref_id=cmp_ref_id, user_type_ref_id=user_type_ref_id, user_ref_id=user_ref_id
        )

    @classmethod
    async def upsert_rule_config(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        target_user_type_ref_id: int,
        user_ref_id: int,
        actor_email: str,
        service_mode: str,
        operator_code: Optional[str],
        is_service_enabled: bool,
        allow_custom_prepaid_amount: bool,
        commission_type: str,
        commission_value: float,
        fee_type: str,
        fee_value: float,
        fixed_fee: float,
        gst_percent: float,
        min_amount: float,
        max_amount: float,
        vendor_commission_type: str = "PERCENTAGE",
        vendor_commission_value: float = 0.0,
        vendor_gst_applicable: bool = True,
        vendor_gst_rate: float = 18.0,
        company_commission_type: str = "PERCENTAGE",
        company_commission_value: float = 0.0,
        company_gst_applicable: bool = True,
        company_gst_rate: float = 18.0,
    ) -> Dict[str, Any]:
        await cls.ensure_company_ready(
            db, cmp_ref_id=cmp_ref_id, actor_user_type_ref_id=target_user_type_ref_id, actor_user_ref_id=user_ref_id
        )
        mode = service_mode.strip().upper()
        op_code = operator_code.strip().upper() if operator_code and operator_code.strip() else None

        stmt = select(MobileRechargeRuleConfigModel).where(
            MobileRechargeRuleConfigModel.cmp_ref_id == cmp_ref_id,
            MobileRechargeRuleConfigModel.user_type_ref_id == target_user_type_ref_id,
            MobileRechargeRuleConfigModel.service_mode == mode,
        )
        if op_code is None:
            stmt = stmt.where(MobileRechargeRuleConfigModel.operator_code.is_(None))
        else:
            stmt = stmt.where(MobileRechargeRuleConfigModel.operator_code == op_code)

        v_type = vendor_commission_type.strip().upper()
        c_type = company_commission_type.strip().upper()
        row = (await db.execute(stmt)).scalars().first()
        if row:
            row.is_service_enabled = bool(is_service_enabled)
            row.allow_custom_prepaid_amount = bool(allow_custom_prepaid_amount)
            row.commission_type = commission_type.strip().upper()
            row.commission_value = float(commission_value)
            row.vendor_commission_type = v_type
            row.vendor_commission_value = float(vendor_commission_value)
            row.vendor_gst_applicable = bool(vendor_gst_applicable)
            row.vendor_gst_rate = float(vendor_gst_rate)
            row.company_commission_type = c_type
            row.company_commission_value = float(company_commission_value)
            row.company_gst_applicable = bool(company_gst_applicable)
            row.company_gst_rate = float(company_gst_rate)
            row.fee_type = fee_type.strip().upper()
            row.fee_value = float(fee_value)
            row.fixed_fee = float(fixed_fee)
            row.gst_percent = float(gst_percent)
            row.min_amount = float(min_amount)
            row.max_amount = float(max_amount)
            row.updated_by = actor_email
        else:
            row = MobileRechargeRuleConfigModel(
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=target_user_type_ref_id,
                user_ref_id=user_ref_id,
                service_mode=mode,
                operator_code=op_code,
                is_service_enabled=bool(is_service_enabled),
                allow_custom_prepaid_amount=bool(allow_custom_prepaid_amount),
                commission_type=commission_type.strip().upper(),
                commission_value=float(commission_value),
                vendor_commission_type=v_type,
                vendor_commission_value=float(vendor_commission_value),
                vendor_gst_applicable=bool(vendor_gst_applicable),
                vendor_gst_rate=float(vendor_gst_rate),
                company_commission_type=c_type,
                company_commission_value=float(company_commission_value),
                company_gst_applicable=bool(company_gst_applicable),
                company_gst_rate=float(company_gst_rate),
                fee_type=fee_type.strip().upper(),
                fee_value=float(fee_value),
                fixed_fee=float(fixed_fee),
                gst_percent=float(gst_percent),
                min_amount=float(min_amount),
                max_amount=float(max_amount),
                updated_by=actor_email,
            )
            db.add(row)

        await cls._log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=target_user_type_ref_id,
            user_ref_id=user_ref_id,
            event_type="CONFIG_UPDATE",
            actor_email=actor_email,
            remarks=f"Updated rule for {mode}/{op_code or 'ALL'} user_type={target_user_type_ref_id}",
        )
        await db.commit()

        # Synchronize default PREPAID/POSTPAID Vendor & Company rates to CommercialChargesService in isolated transaction
        if op_code is None:
            try:
                from app.application.commercial_charges_service import CommercialChargesService
                from app.infrastructure.db.bbps_models import BbpsServiceModel
                from app.infrastructure.db.commercial_charges_models import (
                    CompanyCommercialChargeModel,
                    VendorCommercialChargeModel,
                )

                await CommercialChargesService.ensure_tables_and_seed(db)
                svc_code = "MOBILE_POSTPAID_BILL" if mode == "POSTPAID" else "MOBILE_PREPAID_RECHARGE"
                svc_obj = (
                    await db.execute(select(BbpsServiceModel).where(BbpsServiceModel.service_code == svc_code))
                ).scalars().first()
                v_obj = (
                    await db.execute(
                        select(BbpsVendorModel)
                        .where(BbpsVendorModel.company_ref_id == cmp_ref_id, BbpsVendorModel.is_active == True)
                        .order_by(BbpsVendorModel.priority.asc())
                    )
                ).scalars().first()
                if svc_obj and v_obj:
                    mapped_v_type = "FIXED" if v_type == "FIXED" else "PERCENTAGE"
                    mapped_c_type = "FIXED" if c_type == "FIXED" else "PERCENTAGE"
                    existing_vc = (
                        await db.execute(
                            select(VendorCommercialChargeModel).where(
                                VendorCommercialChargeModel.cmp_ref_id == cmp_ref_id,
                                VendorCommercialChargeModel.vendor_ref_id == v_obj.bbps_vendors_ref_id,
                                VendorCommercialChargeModel.service_ref_id == svc_obj.bbps_services_ref_id,
                            )
                        )
                    ).scalars().first()
                    await CommercialChargesService.upsert_vendor_charge(
                        db,
                        actor_email=actor_email,
                        config_ref_id=existing_vc.vendor_commercial_charges_ref_id if existing_vc else None,
                        payload={
                            "cmp_ref_id": cmp_ref_id,
                            "vendor_ref_id": v_obj.bbps_vendors_ref_id,
                            "service_ref_id": svc_obj.bbps_services_ref_id,
                            "charge_type": mapped_v_type,
                            "charge_value": 0.0 if v_type == "NONE" else float(vendor_commission_value),
                            "fixed_charge": 0.0,
                            "gst_applicable": bool(vendor_gst_applicable),
                            "gst_rate": float(vendor_gst_rate),
                            "is_enabled": bool(is_service_enabled),
                        },
                    )
                    existing_cc = (
                        await db.execute(
                            select(CompanyCommercialChargeModel).where(
                                CompanyCommercialChargeModel.cmp_ref_id == cmp_ref_id,
                                CompanyCommercialChargeModel.service_ref_id == svc_obj.bbps_services_ref_id,
                            )
                        )
                    ).scalars().first()
                    await CommercialChargesService.upsert_company_charge(
                        db,
                        actor_email=actor_email,
                        config_ref_id=existing_cc.company_commercial_charges_ref_id if existing_cc else None,
                        payload={
                            "cmp_ref_id": cmp_ref_id,
                            "service_ref_id": svc_obj.bbps_services_ref_id,
                            "charge_type": mapped_c_type,
                            "charge_value": 0.0 if c_type == "NONE" else float(company_commission_value),
                            "fixed_charge": 0.0,
                            "gst_applicable": bool(company_gst_applicable),
                            "gst_rate": float(company_gst_rate),
                            "is_enabled": bool(is_service_enabled),
                        },
                    )
                    await db.commit()
            except Exception as sync_err:
                await db.rollback()
                logger.warning("Non-blocking commercial charges sync note: %s", sync_err)

        return await cls.get_admin_overview(
            db, cmp_ref_id=cmp_ref_id, user_type_ref_id=target_user_type_ref_id, user_ref_id=user_ref_id
        )

    @classmethod
    async def get_provider_balance(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
    ) -> Dict[str, Any]:
        env_cfg, provider = await cls._resolve_effective_provider(db, cmp_ref_id)
        creds = None
        if not env_cfg.is_mock:
            creds, _ = await cls._resolve_vendor_credentials(db, cmp_ref_id)
        return await provider.check_balance(creds=creds)

    @staticmethod
    def serialize_transaction(
        t: MobileRechargeTransactionModel,
        is_idempotent: bool = False,
        include_vendor_details: bool = False,
    ) -> Dict[str, Any]:
        is_reversal_confirmed = bool(
            t.status == "REVERSED"
            and t.reversal_status == "REVERSED"
            and t.reversal_txn_id
            and t.reversal_amount is not None
        )
        customer_copy = sanitize_customer_recharge_message(
            t.status_message,
            status=t.status,
            reversal_status=t.reversal_status,
            reversal_confirmed=is_reversal_confirmed,
        )
        fee_val = float(t.service_fee or 0)
        gst_val = float(t.gst_amount or 0)
        comm_val = float(t.commission_amount or 0)
        if fee_val <= 0.0 and comm_val > 0.0:
            fee_gst_val = 0.0
            comm_gst_val = gst_val
        elif comm_val > 0.0 and gst_val > 0.0:
            comm_gst_val = min(gst_val, round(comm_val * 0.18, 2))
            fee_gst_val = round(max(0.0, gst_val - comm_gst_val), 2)
        else:
            fee_gst_val = gst_val
            comm_gst_val = 0.0
        return {
            "transaction_ref_id": t.mobile_recharge_transactions_ref_id,
            "public_id": str(t.public_id),
            "order_id": t.order_id,
            "cmp_ref_id": t.cmp_ref_id,
            "user_type_ref_id": t.user_type_ref_id,
            "user_ref_id": t.user_ref_id,
            "retailer_code": t.retailer_code,
            "retailer_name": t.retailer_name,
            "service_mode": t.service_mode,
            "mobile_number": t.mobile_number or t.masked_mobile,
            "masked_mobile": t.mobile_number or t.masked_mobile,
            "operator_code": t.operator_code,
            "operator_name": t.operator_name,
            "logo_url": _resolve_default_operator_logo(t.operator_code),
            "circle_id": t.circle_id,
            "circle_name": t.circle_name,
            "plan_category": t.plan_category,
            "plan_validity": t.plan_validity,
            "plan_description": t.plan_description,
            "bill_validation_id": t.bill_validation_id,
            "consumer_name": t.consumer_name,
            "bill_date": t.bill_date,
            "due_date": t.due_date,
            "recharge_amount": float(t.recharge_amount),
            "service_fee": fee_val,
            "fee_gst_amount": fee_gst_val,
            "commission_gst_amount": comm_gst_val,
            "gst_amount": gst_val,
            "commission_amount": comm_val,
            "vendor_commission_amount": float(getattr(t, "vendor_commission_amount", 0) or 0),
            "vendor_gst_amount": float(getattr(t, "vendor_gst_amount", 0) or 0),
            "company_commission_amount": float(getattr(t, "company_commission_amount", 0) or 0),
            "company_gst_amount": float(getattr(t, "company_gst_amount", 0) or 0),
            "total_debit_entries": round(float(t.recharge_amount or 0) + fee_val + gst_val, 2),
            "total_credit_entries": round(comm_val, 2),
            "net_wallet_debit": round(float(t.total_debit_amount or 0), 2),
            "total_debit_amount": float(t.total_debit_amount),
            "opening_balance": float(t.opening_balance) if t.opening_balance is not None else None,
            "closing_balance": float(t.closing_balance) if t.closing_balance is not None else None,
            "wallet_debit_txn_id": t.wallet_debit_txn_id,
            "wallet_debit_status": t.wallet_debit_status,
            "commission_credit_txn_id": t.commission_credit_txn_id,
            "commission_credit_status": t.commission_credit_status,
            "reversal_txn_id": t.reversal_txn_id,
            "reversal_status": t.reversal_status,
            "reversal_amount": float(t.reversal_amount) if t.reversal_amount is not None else None,
            "reversal_confirmed": is_reversal_confirmed,
            "vendor_code": t.vendor_code,
            "vendor_txn_id": t.vendor_txn_id,
            "operator_ref": t.operator_ref,
            "voucher_code": t.voucher_code,
            "execution_environment": getattr(t, "execution_environment", "PROD"),
            "execution_mode": getattr(t, "execution_mode", "LIVE"),
            "is_mock": bool(getattr(t, "is_mock", False)),
            "mock_scenario": getattr(t, "mock_scenario", None) if (include_vendor_details or getattr(t, "is_mock", False)) else None,
            "provider_status_code": t.provider_status_code if include_vendor_details else None,
            "provider_status": t.provider_status if include_vendor_details else None,
            "status_message": t.status_message if include_vendor_details else customer_copy["message"],
            "vendor_status_message": t.status_message if include_vendor_details else None,
            "customer_title": customer_copy["title"],
            "customer_message": customer_copy["message"],
            "status": t.status,
            "is_idempotent": is_idempotent,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        }
