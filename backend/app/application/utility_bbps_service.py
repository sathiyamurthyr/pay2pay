"""
Unified Utility Bill Payment & Recharge Engine (`bbps_transactions`).

Reuses:
- Existing `bbps_*` unified database tables (`BbpsVendorModel`, `BbpsCategoryModel`,
  `BbpsServiceModel`, `BbpsBillerMasterModel`, `BbpsChargeConfigModel`,
  `BbpsTransactionModel`, `BbpsBillFetchHistoryModel`, `BbpsPaymentRequestHistoryModel`,
  `BbpsStatusCheckHistoryModel`, `BbpsReversalHistoryModel`, `BbpsTransactionAuditLogModel`).
- Existing `EarthlyPathRechargeClient` & `classify_earthlypath_response`.
- Existing `WalletBalanceAdjustmentService` for atomic wallet debits & reversals.
- Existing `BbpsUnifiedService` for fee/GST calculations and exact reversals.
- Existing `MobileRechargeService` for MPIN verification and vendor credential fallback.
"""

from __future__ import annotations

import csv
import hmac
import io
import logging
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.core.config import settings
from app.core.redis_cache import CentralizedCacheManager

import httpx
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import asc, case, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.bbps_service import (
    BbpsUnifiedService,
    _d2,
    mask_identifier,
    mask_mobile,
)
from app.application.earthlypath_recharge_client import (
    EarthlyPathCredentials,
    EarthlyPathRechargeClient,
    classify_earthlypath_response,
)
from app.application.mobile_recharge_service import (
    EARTHLYPATH_CIRCLES,
    MobileRechargeService,
)
from app.application.utility_bbps_catalog import (
    CATEGORY_METADATA,
    EARTHLYPATH_UTILITY_OPERATORS,
    MISSING_UTILITY_CATEGORIES,
    build_biller_input_schema,
)
from app.application.wallet_balance_service import (
    WalletAdjustmentDTO,
    WalletBalanceAdjustmentService,
)
from app.infrastructure.db.bbps_models import (
    BbpsBillFetchHistoryModel,
    BbpsBillerMasterModel,
    BbpsCategoryModel,
    BbpsChargeConfigModel,
    BbpsPaymentRequestHistoryModel,
    BbpsServiceModel,
    BbpsStatusCheckHistoryModel,
    BbpsTransactionModel,
    BbpsVendorModel,
    BbpsVendorServiceMappingModel,
    DEFAULT_TENANT_ID,
)
from app.infrastructure.db.customer_models import CustomerServiceConfigurationModel
from app.infrastructure.db.mobile_recharge_models import (
    MobileRechargePlanCacheModel,
    MobileRechargeVendorConfigModel,
)
from app.infrastructure.db.models import (
    CompanyConfigurationModel,
    CompanyModel,
    RetailerModel,
)

logger = logging.getLogger("utility_bbps_service")

DEFAULT_EARTHLYPATH_BASE_URL = "https://api.Earthlypath.com/api"
FETCH_TTL_MINUTES = 25


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _safe_str(val: Any) -> str:
    return str(val or "").strip()


class UtilityBbpsService:
    """Single reusable utility transaction engine backed by `bbps_transactions`."""

    _ready_companies: set[Tuple[int, int]] = set()
    _telemetry_lock = threading.Lock()
    _telemetry: Dict[str, Any] = {
        "catalog_requests": 0,
        "catalog_cache_hits": 0,
        "catalog_cache_misses": 0,
        "catalog_stale_serves": 0,
        "catalog_errors": 0,
        "schema_requests": 0,
        "schema_cache_hits": 0,
        "last_db_ms": 0.0,
        "total_db_ms": 0.0,
    }

    @classmethod
    def get_telemetry(cls) -> Dict[str, Any]:
        with cls._telemetry_lock:
            reqs = int(cls._telemetry["catalog_requests"])
            hits = int(cls._telemetry["catalog_cache_hits"])
            misses = int(cls._telemetry["catalog_cache_misses"])
            total_cache = hits + misses
            hit_ratio = round((hits / total_cache) * 100.0, 2) if total_cache > 0 else 0.0
            avg_db = round(float(cls._telemetry["total_db_ms"]) / misses, 2) if misses > 0 else 0.0
            return {
                **cls._telemetry,
                "catalog_requests": reqs,
                "cache_hit_ratio_pct": hit_ratio,
                "avg_miss_db_ms": avg_db,
            }

    @classmethod
    def _record_catalog_telemetry(
        cls,
        *,
        cache_hit: bool = False,
        stale: bool = False,
        db_ms: float = 0.0,
        error: bool = False,
        is_schema: bool = False,
    ) -> None:
        with cls._telemetry_lock:
            cls._telemetry["catalog_requests"] += 1
            if is_schema:
                cls._telemetry["schema_requests"] += 1
                if cache_hit:
                    cls._telemetry["schema_cache_hits"] += 1
            if cache_hit:
                cls._telemetry["catalog_cache_hits"] += 1
            else:
                cls._telemetry["catalog_cache_misses"] += 1
                cls._telemetry["last_db_ms"] = round(db_ms, 2)
                cls._telemetry["total_db_ms"] += db_ms
            if stale:
                cls._telemetry["catalog_stale_serves"] += 1
            if error:
                cls._telemetry["catalog_errors"] += 1

    @classmethod
    async def invalidate_company_catalog_cache(cls, company_ref_id: int) -> int:
        """
        O(1) cross-worker Redis & local cache invalidation for a company's BBPS categories,
        biller directory, schemas, and readiness flags whenever settings or billers change.
        """
        cid = int(company_ref_id)
        cls._ready_companies = {k for k in cls._ready_companies if k[1] != cid}
        return await CentralizedCacheManager.invalidate_company_bbps(cid)

    @staticmethod
    def _slim_input_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
        """Strips large parameter `fields[]` arrays for lightweight directory payloads."""
        return {
            "category_code": schema.get("category_code"),
            "operator_code": schema.get("operator_code"),
            "operator_name": schema.get("operator_name"),
            "supports_bill_fetch": bool(schema.get("supports_bill_fetch")),
            "supports_direct_pay": bool(schema.get("supports_direct_pay")),
            "supports_plan_fetch": bool(schema.get("supports_plan_fetch")),
            "fetch_endpoint": schema.get("fetch_endpoint") or "",
            "pay_endpoint": schema.get("pay_endpoint") or "",
            "direct_pay_endpoint": schema.get("direct_pay_endpoint") or "",
            "default_mode": schema.get("default_mode") or "FETCH_AND_PAY",
            "fields": [],
            "fields_deferred": True,
        }

    @classmethod
    async def ensure_company_utility_ready(
        cls, db: AsyncSession, company_ref_id: int, *, for_catalog_only: bool = False
    ) -> Optional[BbpsVendorModel]:
        """
        Ensures unified BBPS categories/services, active EarthlyPath vendor mirror,
        and documented utility billers exist cleanly for the company.
        Optimized to eliminate cold 118-query N+1 storms via batched lookups + Redis readiness marker.
        """
        bind_url = str(getattr(db.get_bind(), "url", "") or "").lower()
        is_sqlite = "sqlite" in bind_url
        bind_key = id(db.get_bind())
        cache_key = (bind_key, int(company_ref_id))

        redis_ready = None
        if not is_sqlite and cache_key not in cls._ready_companies:
            redis_ready = await CentralizedCacheManager.get_json(
                company_ref_id, "bbps_ready", "v2", track_stats=False
            )
            if isinstance(redis_ready, dict) and redis_ready.get("ready") is True:
                cls._ready_companies.add(cache_key)

        if cache_key in cls._ready_companies:
            if for_catalog_only and isinstance(redis_ready, dict) and redis_ready.get("vendor_ref_id"):
                return BbpsVendorModel(
                    bbps_vendors_ref_id=int(redis_ready["vendor_ref_id"]),
                    company_ref_id=int(company_ref_id),
                    vendor_code=str(redis_ready.get("vendor_code") or "EARTHLYPATH"),
                    is_active=bool(redis_ready.get("is_active", True)),
                    authorised_key="cached" if redis_ready.get("credentials_configured") else "",
                    token_key="cached" if redis_ready.get("credentials_configured") else "",
                )
            cached_vendor = (
                await db.execute(
                    select(BbpsVendorModel).where(
                        BbpsVendorModel.company_ref_id == company_ref_id,
                        or_(
                            BbpsVendorModel.vendor_code == "EARTHLYPATH",
                            BbpsVendorModel.base_url.ilike("%earthlypath%"),
                        ),
                    )
                    .order_by(BbpsVendorModel.is_active.desc(), BbpsVendorModel.priority.asc())
                )
            ).scalars().first()
            if cached_vendor and cached_vendor.authorised_key and cached_vendor.token_key:
                if not is_sqlite:
                    await CentralizedCacheManager.set_json(
                        company_ref_id,
                        "bbps_ready",
                        "v2",
                        {
                            "ready": True,
                            "vendor_ref_id": cached_vendor.bbps_vendors_ref_id,
                            "vendor_code": cached_vendor.vendor_code,
                            "is_active": bool(cached_vendor.is_active),
                            "credentials_configured": True,
                        },
                        ttl_sec=3600,
                        track_stats=False,
                    )
                return cached_vendor

        # Fast DB existence check before invoking heavy DDL/table-reflection `ensure_tables_and_seed`
        try:
            fast_vendor = (
                await db.execute(
                    select(BbpsVendorModel).where(
                        BbpsVendorModel.company_ref_id == company_ref_id,
                        or_(
                            BbpsVendorModel.vendor_code == "EARTHLYPATH",
                            BbpsVendorModel.base_url.ilike("%earthlypath%"),
                        ),
                    )
                    .order_by(BbpsVendorModel.is_active.desc(), BbpsVendorModel.priority.asc())
                )
            ).scalars().first()
            if fast_vendor:
                biller_cnt = (
                    await db.execute(
                        select(func.count(BbpsBillerMasterModel.bbps_biller_master_ref_id)).where(
                            BbpsBillerMasterModel.company_ref_id == company_ref_id,
                            BbpsBillerMasterModel.vendor_ref_id == fast_vendor.bbps_vendors_ref_id,
                            BbpsBillerMasterModel.is_active == True,
                        )
                    )
                ).scalar() or 0
                if int(biller_cnt) >= len(EARTHLYPATH_UTILITY_OPERATORS):
                    cls._ready_companies.add(cache_key)
                    if not is_sqlite:
                        await CentralizedCacheManager.set_json(
                            company_ref_id,
                            "bbps_ready",
                            "v2",
                            {
                                "ready": True,
                                "vendor_ref_id": fast_vendor.bbps_vendors_ref_id,
                                "vendor_code": fast_vendor.vendor_code,
                                "is_active": bool(fast_vendor.is_active),
                                "credentials_configured": bool(fast_vendor.authorised_key and fast_vendor.token_key),
                            },
                            ttl_sec=3600,
                            track_stats=False,
                        )
                    return fast_vendor
        except Exception:
            await db.rollback()

        await BbpsUnifiedService.ensure_tables_and_seed(db)

        # Batched category & service load (2 queries instead of 14 sequential round-trips)
        existing_cats = {
            c.category_code: c
            for c in (
                await db.execute(
                    select(BbpsCategoryModel).where(
                        BbpsCategoryModel.category_code.in_(list(CATEGORY_METADATA.keys()))
                    )
                )
            ).scalars().all()
        }
        cat_map: Dict[str, BbpsCategoryModel] = {}
        new_cats: List[BbpsCategoryModel] = []
        for cat_code, meta in CATEGORY_METADATA.items():
            cat_row = existing_cats.get(cat_code)
            if not cat_row:
                cat_row = BbpsCategoryModel(
                    category_code=cat_code,
                    category_name=meta["category_name"],
                    api_category_key=meta["api_category_key"],
                    is_active=True,
                )
                new_cats.append(cat_row)
            else:
                if not cat_row.is_active:
                    cat_row.is_active = True
                if not cat_row.api_category_key:
                    cat_row.api_category_key = meta["api_category_key"]
            cat_map[cat_code] = cat_row
        if new_cats:
            db.add_all(new_cats)
            await db.flush()

        svc_codes = [meta["service_code"] for meta in CATEGORY_METADATA.values()]
        existing_svcs = {
            s.service_code: s
            for s in (
                await db.execute(
                    select(BbpsServiceModel).where(BbpsServiceModel.service_code.in_(svc_codes))
                )
            ).scalars().all()
        }
        svc_map: Dict[str, BbpsServiceModel] = {}
        new_svcs: List[BbpsServiceModel] = []
        for cat_code, meta in CATEGORY_METADATA.items():
            svc_code = meta["service_code"]
            svc_row = existing_svcs.get(svc_code)
            if not svc_row:
                svc_row = BbpsServiceModel(
                    category_ref_id=cat_map[cat_code].bbps_categories_ref_id,
                    service_code=svc_code,
                    service_name=meta["service_name"],
                    is_active=True,
                )
                new_svcs.append(svc_row)
            elif not svc_row.is_active:
                svc_row.is_active = True
            svc_map[cat_code] = svc_row
        if new_svcs:
            db.add_all(new_svcs)
            await db.flush()

        # Resolve company vendor (bbps_vendors or mirror from mobile_recharge_vendor_config or placeholder metadata vendor)
        vendor = (
            await db.execute(
                select(BbpsVendorModel).where(
                    BbpsVendorModel.company_ref_id == company_ref_id,
                    or_(
                        BbpsVendorModel.vendor_code == "EARTHLYPATH",
                        BbpsVendorModel.base_url.ilike("%earthlypath%"),
                    ),
                )
                .order_by(BbpsVendorModel.is_active.desc(), BbpsVendorModel.priority.asc())
            )
        ).scalars().first()

        mr_vendor = (
            await db.execute(
                select(MobileRechargeVendorConfigModel).where(
                    MobileRechargeVendorConfigModel.cmp_ref_id == company_ref_id,
                    MobileRechargeVendorConfigModel.vendor_code == "EARTHLYPATH",
                )
            )
        ).scalars().first()

        if vendor and (not vendor.authorised_key or not vendor.token_key) and mr_vendor and mr_vendor.authorised_key and mr_vendor.token_key:
            vendor.base_url = mr_vendor.base_url or DEFAULT_EARTHLYPATH_BASE_URL
            vendor.authorised_key = mr_vendor.authorised_key
            vendor.token_key = mr_vendor.token_key
            vendor.is_active = bool(mr_vendor.is_active)
        elif not vendor:
            vendor = BbpsVendorModel(
                company_ref_id=company_ref_id,
                vendor_code="EARTHLYPATH",
                vendor_name="EarthlyPath Utility & BBPS",
                base_url=(mr_vendor.base_url if mr_vendor and mr_vendor.base_url else DEFAULT_EARTHLYPATH_BASE_URL),
                authorised_key=(mr_vendor.authorised_key if mr_vendor and mr_vendor.authorised_key else ""),
                token_key=(mr_vendor.token_key if mr_vendor and mr_vendor.token_key else ""),
                priority=1,
                is_active=bool(mr_vendor.is_active) if mr_vendor else True,
                created_by="SYSTEM",
                updated_by="SYSTEM",
            )
            db.add(vendor)
            await db.flush()

        # Ensure vendor-service mappings exist for all documented utility categories
        existing_maps = {
            (row[0], row[1])
            for row in (
                await db.execute(
                    select(
                        BbpsVendorServiceMappingModel.category_ref_id,
                        BbpsVendorServiceMappingModel.service_ref_id,
                    ).where(
                        BbpsVendorServiceMappingModel.company_ref_id == company_ref_id,
                        BbpsVendorServiceMappingModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                    )
                )
            ).all()
        }
        new_maps: List[BbpsVendorServiceMappingModel] = []
        for cat_code in CATEGORY_METADATA:
            c_ref = cat_map[cat_code].bbps_categories_ref_id
            s_ref = svc_map[cat_code].bbps_services_ref_id
            if (c_ref, s_ref) not in existing_maps:
                new_maps.append(
                    BbpsVendorServiceMappingModel(
                        company_ref_id=company_ref_id,
                        vendor_ref_id=vendor.bbps_vendors_ref_id,
                        category_ref_id=c_ref,
                        service_ref_id=s_ref,
                        priority=1,
                        is_enabled=True,
                        updated_by="SYSTEM",
                    )
                )
        if new_maps:
            db.add_all(new_maps)

        # Seed documented billers once (select only 2 columns, bulk insert new billers)
        existing_billers = {
            (row[0], row[1])
            for row in (
                await db.execute(
                    select(BbpsBillerMasterModel.service_ref_id, BbpsBillerMasterModel.biller_id).where(
                        BbpsBillerMasterModel.company_ref_id == company_ref_id,
                        BbpsBillerMasterModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                    )
                )
            ).all()
        }
        new_billers: List[BbpsBillerMasterModel] = []
        for op in EARTHLYPATH_UTILITY_OPERATORS:
            c_code = op["category"]
            c_row = cat_map[c_code]
            s_row = svc_map[c_code]
            b_key = (s_row.bbps_services_ref_id, str(op["code"]))
            if b_key not in existing_billers:
                new_billers.append(
                    BbpsBillerMasterModel(
                        company_ref_id=company_ref_id,
                        vendor_ref_id=vendor.bbps_vendors_ref_id,
                        category_ref_id=c_row.bbps_categories_ref_id,
                        service_ref_id=s_row.bbps_services_ref_id,
                        biller_id=str(op["code"]),
                        biller_name=op["name"],
                        is_active=True,
                        raw_biller_json=build_biller_input_schema(
                            c_code, str(op["code"]), op["name"]
                        ),
                    )
                )
                existing_billers.add(b_key)
        if new_billers:
            db.add_all(new_billers)

        await db.commit()
        cls._ready_companies.add(cache_key)
        if not is_sqlite:
            await CentralizedCacheManager.set_json(
                company_ref_id,
                "bbps_ready",
                "v2",
                {
                    "ready": True,
                    "vendor_ref_id": vendor.bbps_vendors_ref_id,
                    "vendor_code": vendor.vendor_code,
                    "is_active": bool(vendor.is_active),
                    "credentials_configured": bool(vendor.authorised_key and vendor.token_key),
                },
                ttl_sec=3600,
                track_stats=False,
            )
        return vendor

    @classmethod
    async def _check_bbps_platform_enabled(
        cls, db: AsyncSession, company_ref_id: int
    ) -> None:
        cfg_rows = (
            await db.execute(
                select(CustomerServiceConfigurationModel).where(
                    CustomerServiceConfigurationModel.is_deleted == False,
                    CustomerServiceConfigurationModel.service_code == "BBPS",
                    or_(
                        CustomerServiceConfigurationModel.company_ref_id == company_ref_id,
                        CustomerServiceConfigurationModel.company_ref_id.is_(None),
                    ),
                )
            )
        ).scalars().all()
        chosen = None
        for row in cfg_rows:
            if chosen is None or row.company_ref_id == company_ref_id:
                chosen = row
        if chosen is not None and not bool(chosen.is_enabled):
            raise PermissionError("BBPS Utility service is currently disabled for your company.")

    @classmethod
    async def _resolve_earthlypath_creds(
        cls, db: AsyncSession, company_ref_id: int
    ) -> Tuple[EarthlyPathCredentials, BbpsVendorModel]:
        vendor = await cls.ensure_company_utility_ready(db, company_ref_id)
        if not vendor or not vendor.is_active:
            raise ValueError("Utility BBPS provider is disabled for your company.")

        # Try bbps_vendors first, else fallback to mobile_recharge_vendor_config via MobileRechargeService
        if vendor.authorised_key and vendor.token_key:
            return (
                EarthlyPathCredentials(
                    base_url=vendor.base_url or DEFAULT_EARTHLYPATH_BASE_URL,
                    authorised_key=vendor.authorised_key,
                    token_key=vendor.token_key,
                    timeout_seconds=30,
                ),
                vendor,
            )

        creds, _ = await MobileRechargeService._resolve_vendor_credentials(db, company_ref_id)
        return creds, vendor

    @classmethod
    async def get_catalog(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        user_type_ref_id: int = 2,
        category_code: Optional[str] = None,
        biller_id: Optional[str] = None,
        include_schemas: bool = True,
        include_billers: bool = True,
        include_wallet: bool = True,
        include_mpin: bool = True,
        search: Optional[str] = None,
        page: Optional[int] = None,
        page_size: Optional[int] = None,
        force_refresh: bool = False,
        domain_scope: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Fetches company/domain/user-type isolated BBPS service categories, biller directory,
        optional detailed schemas, and live (never cached) wallet / MPIN metadata.
        """
        t_start = time.perf_counter()
        target_cat = (category_code or "").strip().upper() or None
        target_biller = (biller_id or "").strip() or None
        dom_key = (domain_scope or "default").strip().lower()
        ut_id = int(user_type_ref_id or 2)
        ver = await CentralizedCacheManager.get_namespace_version(company_ref_id, "bbps_catalog")
        dom_ver = await CentralizedCacheManager.get_namespace_version(0, "domain_cfg")
        role_ver = await CentralizedCacheManager.get_namespace_version(0, "role_perm")

        if target_biller:
            dir_cache_key = f"v{ver}:d{dom_ver}:r{role_ver}:bschema:{target_cat or 'ANY'}:{target_biller}"
            ttl_sec = int(getattr(settings, "BBPS_BILLER_SCHEMA_CACHE_TTL_SECONDS", 1800))
        elif not include_billers:
            dir_cache_key = f"v{ver}:d{dom_ver}:r{role_ver}:cats_only"
            ttl_sec = int(getattr(settings, "BBPS_CATEGORIES_CACHE_TTL_SECONDS", 1800))
        else:
            dir_cache_key = f"v{ver}:d{dom_ver}:r{role_ver}:dir:{target_cat or 'ALL'}:s{1 if include_schemas else 0}"
            ttl_sec = int(getattr(settings, "BBPS_BILLER_DIR_CACHE_TTL_SECONDS", 1200))

        stale_cache_key = f"stale:{dir_cache_key}"
        static_dir: Optional[Dict[str, Any]] = None
        cache_status = "MISS"
        is_stale = False
        db_ms = 0.0

        if not force_refresh:
            cached_val, layer = await CentralizedCacheManager.get_json_with_meta(
                company_ref_id,
                "bbps_catalog",
                dir_cache_key,
                user_type_ref_id=ut_id,
                domain_scope=dom_key,
            )
            if isinstance(cached_val, dict):
                if cached_val.get("platform_disabled"):
                    raise PermissionError("BBPS Utility service is currently disabled for your company.")
                static_dir = cached_val
                cache_status = f"HIT_{layer}"

        if static_dir is None:
            t_db0 = time.perf_counter()
            try:
                await cls._check_bbps_platform_enabled(db, company_ref_id)
                vendor = await cls.ensure_company_utility_ready(
                    db, company_ref_id, for_catalog_only=True
                )

                cats = (
                    await db.execute(
                        select(BbpsCategoryModel).where(
                            BbpsCategoryModel.category_code.in_(list(CATEGORY_METADATA.keys())),
                            BbpsCategoryModel.is_active == True,
                        )
                    )
                ).scalars().all()
                svcs = (
                    await db.execute(
                        select(BbpsServiceModel).where(BbpsServiceModel.is_active == True)
                    )
                ).scalars().all()
                svc_by_cat = {s.category_ref_id: s for s in svcs}

                chg_cfgs = {
                    (c.category_ref_id, c.service_ref_id): c
                    for c in (
                        await db.execute(
                            select(BbpsChargeConfigModel).where(
                                BbpsChargeConfigModel.company_ref_id == company_ref_id,
                                BbpsChargeConfigModel.biller_ref_id.is_(None),
                            )
                        )
                    ).scalars().all()
                }

                categories_out: List[Dict[str, Any]] = []
                enabled_cat_refs: List[int] = []
                order_idx = {k: i for i, k in enumerate(CATEGORY_METADATA.keys())}
                cats_sorted = sorted(cats, key=lambda c: order_idx.get(c.category_code, 99))

                for c in cats_sorted:
                    meta = CATEGORY_METADATA.get(c.category_code)
                    svc = svc_by_cat.get(c.bbps_categories_ref_id)
                    if not meta or not svc:
                        continue
                    cfg = chg_cfgs.get((c.bbps_categories_ref_id, svc.bbps_services_ref_id))
                    is_enabled = cfg.is_enabled if cfg is not None else True
                    if is_enabled:
                        enabled_cat_refs.append(c.bbps_categories_ref_id)
                    categories_out.append({
                        "category_ref_id": c.bbps_categories_ref_id,
                        "service_ref_id": svc.bbps_services_ref_id,
                        "category_code": c.category_code,
                        "category_name": meta["category_name"],
                        "service_code": svc.service_code,
                        "service_name": svc.service_name,
                        "description": meta["description"],
                        "supports_bill_fetch": meta["supports_bill_fetch"],
                        "supports_direct_pay": meta["supports_direct_pay"],
                        "supports_plan_fetch": meta["supports_plan_fetch"],
                        "fetch_endpoint": meta["fetch_endpoint"],
                        "pay_endpoint": meta["pay_endpoint"],
                        "direct_pay_endpoint": meta["direct_pay_endpoint"],
                        "default_mode": meta["default_mode"],
                        "icon_key": meta["icon_key"],
                        "is_enabled": is_enabled,
                    })

                billers_out: List[Dict[str, Any]] = []
                if include_billers or target_biller:
                    if include_schemas or target_biller:
                        biller_stmt = select(
                            BbpsBillerMasterModel.bbps_biller_master_ref_id,
                            BbpsBillerMasterModel.category_ref_id,
                            BbpsBillerMasterModel.service_ref_id,
                            BbpsBillerMasterModel.biller_id,
                            BbpsBillerMasterModel.biller_name,
                            BbpsBillerMasterModel.raw_biller_json,
                        )
                    else:
                        biller_stmt = select(
                            BbpsBillerMasterModel.bbps_biller_master_ref_id,
                            BbpsBillerMasterModel.category_ref_id,
                            BbpsBillerMasterModel.service_ref_id,
                            BbpsBillerMasterModel.biller_id,
                            BbpsBillerMasterModel.biller_name,
                        )
                    biller_stmt = biller_stmt.where(
                        BbpsBillerMasterModel.company_ref_id == company_ref_id,
                        BbpsBillerMasterModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                        BbpsBillerMasterModel.is_active == True,
                    )
                    if target_biller:
                        biller_stmt = biller_stmt.where(
                            BbpsBillerMasterModel.biller_id == target_biller
                        )
                    if target_cat and target_cat in CATEGORY_METADATA:
                        matched_cat = next((c for c in cats_sorted if c.category_code == target_cat), None)
                        if matched_cat:
                            biller_stmt = biller_stmt.where(
                                BbpsBillerMasterModel.category_ref_id == matched_cat.bbps_categories_ref_id
                            )
                    elif enabled_cat_refs:
                        biller_stmt = biller_stmt.where(
                            BbpsBillerMasterModel.category_ref_id.in_(enabled_cat_refs)
                        )

                    biller_rows = (
                        await db.execute(
                            biller_stmt.order_by(
                                BbpsBillerMasterModel.category_ref_id.asc(),
                                BbpsBillerMasterModel.biller_name.asc(),
                            )
                        )
                    ).all()
                    cat_code_by_ref = {c.bbps_categories_ref_id: c.category_code for c in cats_sorted}

                    for row in biller_rows:
                        b_ref_id = row[0]
                        c_ref_id = row[1]
                        s_ref_id = row[2]
                        b_id = row[3]
                        b_name = row[4]
                        c_code = cat_code_by_ref.get(c_ref_id)
                        if not c_code:
                            continue
                        if include_schemas or target_biller:
                            raw_json = row[5] if len(row) > 5 else None
                            schema = raw_json or build_biller_input_schema(c_code, b_id, b_name)
                        else:
                            meta = CATEGORY_METADATA[c_code]
                            schema = cls._slim_input_schema(
                                {
                                    "category_code": c_code,
                                    "operator_code": b_id,
                                    "operator_name": b_name,
                                    **meta,
                                }
                            )
                        billers_out.append({
                            "biller_ref_id": b_ref_id,
                            "category_code": c_code,
                            "service_ref_id": s_ref_id,
                            "biller_id": b_id,
                            "biller_name": b_name,
                            "input_schema": schema,
                        })

                credentials_configured = bool(vendor.authorised_key and vendor.token_key)
                if not credentials_configured:
                    mr_v = (
                        await db.execute(
                            select(MobileRechargeVendorConfigModel.authorised_key, MobileRechargeVendorConfigModel.token_key).where(
                                MobileRechargeVendorConfigModel.cmp_ref_id == company_ref_id,
                                MobileRechargeVendorConfigModel.vendor_code == "EARTHLYPATH",
                                MobileRechargeVendorConfigModel.is_active == True,
                            )
                        )
                    ).first()
                    credentials_configured = bool(mr_v and mr_v[0] and mr_v[1])

                db_ms = (time.perf_counter() - t_db0) * 1000.0
                static_dir = {
                    "vendor_code": vendor.vendor_code,
                    "credentials_configured": credentials_configured,
                    "categories": categories_out,
                    "billers": billers_out,
                    "unsupported_categories": MISSING_UTILITY_CATEGORIES,
                    "circles": [{"circle_id": cid, "circle_name": cname} for cid, cname, _ in EARTHLYPATH_CIRCLES],
                }
                await CentralizedCacheManager.set_json(
                    company_ref_id,
                    "bbps_catalog",
                    dir_cache_key,
                    static_dir,
                    ttl_sec=ttl_sec,
                    user_type_ref_id=ut_id,
                    domain_scope=dom_key,
                )
                # Store longer-lived stale fallback copy strictly for read-only directory resilience
                await CentralizedCacheManager.set_json(
                    company_ref_id,
                    "bbps_catalog",
                    stale_cache_key,
                    static_dir,
                    ttl_sec=max(ttl_sec * 4, 86400),
                    user_type_ref_id=ut_id,
                    domain_scope=dom_key,
                    track_stats=False,
                )
            except PermissionError:
                await CentralizedCacheManager.set_json(
                    company_ref_id,
                    "bbps_catalog",
                    dir_cache_key,
                    {"platform_disabled": True},
                    ttl_sec=60,
                    user_type_ref_id=ut_id,
                    domain_scope=dom_key,
                    track_stats=False,
                )
                raise
            except Exception as exc:
                db_ms = (time.perf_counter() - t_db0) * 1000.0
                stale_fallback = await CentralizedCacheManager.get_json(
                    company_ref_id,
                    "bbps_catalog",
                    stale_cache_key,
                    user_type_ref_id=ut_id,
                    domain_scope=dom_key,
                    track_stats=False,
                )
                if isinstance(stale_fallback, dict) and not stale_fallback.get("platform_disabled"):
                    static_dir = stale_fallback
                    cache_status = "STALE_CACHE"
                    is_stale = True
                    logger.warning("[BBPS CATALOG] Using stale fallback cache after refresh error: %s", str(exc)[:140])
                else:
                    cls._record_catalog_telemetry(cache_hit=False, db_ms=db_ms, error=True, is_schema=bool(target_biller))
                    raise

        # Apply optional in-memory search & pagination on cached billers (NEVER alters cached list)
        billers_filtered = static_dir.get("billers") or []
        if search:
            q = search.strip().lower()
            billers_filtered = [
                b for b in billers_filtered
                if q in str(b.get("biller_name", "")).lower() or q in str(b.get("biller_id", "")).lower()
            ]
        total_billers = len(billers_filtered)
        if page is not None and page_size is not None and page >= 1 and page_size >= 1:
            start_idx = (page - 1) * page_size
            billers_filtered = billers_filtered[start_idx : start_idx + page_size]

        # Fresh, NEVER-cached authoritative financial/security state when requested
        wallet_bal: Optional[float] = None
        if include_wallet:
            t_w = time.perf_counter()
            wallet_bal = float(_d2(await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, retailer_uuid)))
            db_ms += (time.perf_counter() - t_w) * 1000.0

        mpin_cfg: Optional[Dict[str, Any]] = None
        if include_mpin:
            t_m = time.perf_counter()
            mpin_cfg = await MobileRechargeService._resolve_mpin_config(
                db, retailer_uuid=retailer_uuid, cmp_ref_id=company_ref_id
            )
            db_ms += (time.perf_counter() - t_m) * 1000.0

        cls._record_catalog_telemetry(
            cache_hit=cache_status.startswith("HIT_"),
            stale=is_stale,
            db_ms=db_ms,
            is_schema=bool(target_biller),
        )
        total_ms = (time.perf_counter() - t_start) * 1000.0

        return {
            "company_ref_id": company_ref_id,
            "user_ref_id": user_ref_id,
            "vendor_code": static_dir["vendor_code"],
            "credentials_configured": static_dir["credentials_configured"],
            "wallet_balance": wallet_bal,
            "wallet_included": include_wallet,
            "mpin_config": mpin_cfg,
            "categories": static_dir["categories"],
            "billers": billers_filtered,
            "total_billers": total_billers,
            "page": page,
            "page_size": page_size,
            "schemas_included": bool(include_schemas or target_biller),
            "cache_status": cache_status,
            "stale": is_stale,
            "db_ms": round(db_ms, 2),
            "elapsed_ms": round(total_ms, 2),
            "unsupported_categories": static_dir["unsupported_categories"],
            "circles": static_dir["circles"],
        }

    @classmethod
    def _validate_and_normalize_inputs(
        cls,
        *,
        schema: Dict[str, Any],
        raw_inputs: Dict[str, Any],
        stage: str,  # "FETCH" | "DIRECT"
    ) -> Dict[str, Any]:
        fields = schema.get("fields") or []
        cleaned: Dict[str, Any] = {}
        flow_mode = str(raw_inputs.get("paymentFlowMode") or schema.get("default_mode") or "FETCH_AND_PAY").upper()

        for f in fields:
            fname = f["name"]
            fstage = f.get("stage", "BOTH")
            dep = f.get("depends_on")
            if dep:
                dep_val = str(cleaned.get(dep["field"]) or raw_inputs.get(dep["field"]) or flow_mode).upper()
                if dep_val != str(dep["equals"]).upper():
                    continue
            if stage == "FETCH" and fstage not in ("BOTH", "FETCH", "MODE"):
                continue
            if fstage == "PLAN":
                continue

            raw_val = raw_inputs.get(fname)
            val_str = _safe_str(raw_val)
            ftype = f.get("type", "text")
            if ftype == "uppercase_text":
                val_str = val_str.upper().replace(" ", "")

            is_req = bool(f.get("required"))
            if fname == "directAmount" and (stage == "DIRECT" or flow_mode in ("DIRECT_PAY", "DIRECT_RECHARGE")):
                is_req = True

            if is_req and not val_str:
                raise ValueError(f"{f['label']} is required.")

            if val_str:
                if ftype == "numeric":
                    try:
                        num = float(val_str)
                    except ValueError as exc:
                        raise ValueError(f"{f['label']} must be a valid numeric amount.") from exc
                    if f.get("min_value") is not None and num < float(f["min_value"]):
                        raise ValueError(f"{f['label']} must be at least ₹{f['min_value']}.")
                    if f.get("max_value") is not None and num > float(f["max_value"]):
                        raise ValueError(f"{f['label']} cannot exceed ₹{f['max_value']}.")
                    cleaned[fname] = f"{_d2(num):.2f}"
                else:
                    if f.get("min_length") and len(val_str) < int(f["min_length"]):
                        raise ValueError(f"{f['label']} must be at least {f['min_length']} characters.")
                    if f.get("max_length") and len(val_str) > int(f["max_length"]):
                        raise ValueError(f"{f['label']} must not exceed {f['max_length']} characters.")
                    if f.get("pattern") and not re.match(f["pattern"], val_str):
                        raise ValueError(f"Enter a valid {f['label']}.")
                    cleaned[fname] = val_str
            elif f.get("default"):
                cleaned[fname] = str(f["default"])

        return cleaned

    @classmethod
    async def fetch_dth_plans(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        biller_id: str,
        circle_id: str = "20",
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        await cls._check_bbps_platform_enabled(db, company_ref_id)
        creds, vendor = await cls._resolve_earthlypath_creds(db, company_ref_id)
        biller = (
            await db.execute(
                select(BbpsBillerMasterModel).where(
                    BbpsBillerMasterModel.company_ref_id == company_ref_id,
                    BbpsBillerMasterModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                    BbpsBillerMasterModel.biller_id == str(biller_id).strip(),
                )
            )
        ).scalars().first()
        if not biller:
            raise LookupError("DTH operator not found.")

        c_id = str(circle_id or "20").strip()
        op_code = f"DTH_{biller.biller_id}"
        now = datetime.now(timezone.utc)

        if not force_refresh:
            cached = (
                await db.execute(
                    select(MobileRechargePlanCacheModel).where(
                        MobileRechargePlanCacheModel.cmp_ref_id == company_ref_id,
                        MobileRechargePlanCacheModel.operator_code == op_code,
                        MobileRechargePlanCacheModel.circle_id == c_id,
                    )
                )
            ).scalars().all()
            if cached and all((_ensure_utc(p.expires_at) or now) > now for p in cached):
                return {
                    "source": "cache",
                    "operator_name": biller.biller_name,
                    "plans": [
                        {
                            "plan_ref_id": p.mobile_recharge_plan_cache_ref_id,
                            "category": p.category_name,
                            "amount": float(p.amount),
                            "validity": p.validity or "",
                            "description": p.description or "",
                        }
                        for p in cached
                    ],
                }

        try:
            raw = await EarthlyPathRechargeClient.fetch_plans(
                creds, operator_id=biller.biller_id, circle_id=c_id
            )
        except httpx.TimeoutException as exc:
            raise RuntimeError("DTH plan provider timed out. Please enter recharge amount manually or retry.") from exc

        records = (raw.get("dataContent") or {}).get("records") if isinstance(raw.get("dataContent"), dict) else None
        if not isinstance(records, dict):
            raise RuntimeError(raw.get("statusMsg") or "No plans returned by provider for this DTH operator.")

        plans_out: List[Dict[str, Any]] = []
        for cat_name, items in records.items():
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                try:
                    amt = float(item.get("Rs") or 0)
                except (TypeError, ValueError):
                    continue
                if amt <= 0:
                    continue
                plans_out.append({
                    "category": str(cat_name),
                    "amount": amt,
                    "validity": str(item.get("Validity") or ""),
                    "description": str(item.get("Desc") or ""),
                })
        return {
            "source": "live",
            "operator_name": biller.biller_name,
            "plans": plans_out,
        }

    @classmethod
    async def fetch_bill(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        user_ref_id: int,
        user_type_ref_id: int,
        user_uuid: uuid.UUID,
        user_code: Optional[str],
        user_name: Optional[str],
        category_code: str,
        biller_id: str,
        inputs: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Fetches a live utility bill from the documented EarthlyPath endpoint or creates
        a confirmation quote for Direct Pay / DTH Recharge (without fabricating a bill).
        Never debits the wallet during Fetch/Prepare.
        """
        cat_code = (category_code or "").strip().upper()
        if cat_code not in CATEGORY_METADATA:
            raise ValueError(f"Service category '{cat_code}' is not supported by the active provider.")

        await cls._check_bbps_platform_enabled(db, company_ref_id)
        creds, vendor = await cls._resolve_earthlypath_creds(db, company_ref_id)
        meta = CATEGORY_METADATA[cat_code]
        cat_row, svc_row = await BbpsUnifiedService.resolve_category_and_service(
            db, cat_code, meta["service_code"]
        )

        # Ensure service enabled for company
        cfg = (
            await db.execute(
                select(BbpsChargeConfigModel).where(
                    BbpsChargeConfigModel.company_ref_id == company_ref_id,
                    BbpsChargeConfigModel.category_ref_id == cat_row.bbps_categories_ref_id,
                    BbpsChargeConfigModel.service_ref_id == svc_row.bbps_services_ref_id,
                    BbpsChargeConfigModel.biller_ref_id.is_(None),
                )
            )
        ).scalars().first()
        if cfg and not cfg.is_enabled:
            raise PermissionError(f"{meta['category_name']} service is currently disabled by Company Admin.")

        biller = (
            await db.execute(
                select(BbpsBillerMasterModel).where(
                    BbpsBillerMasterModel.company_ref_id == company_ref_id,
                    BbpsBillerMasterModel.vendor_ref_id == vendor.bbps_vendors_ref_id,
                    BbpsBillerMasterModel.category_ref_id == cat_row.bbps_categories_ref_id,
                    BbpsBillerMasterModel.service_ref_id == svc_row.bbps_services_ref_id,
                    BbpsBillerMasterModel.biller_id == str(biller_id).strip(),
                    BbpsBillerMasterModel.is_active == True,
                )
            )
        ).scalars().first()
        if not biller:
            raise LookupError("Selected utility biller/operator was not found or is inactive for your company.")

        schema = biller.raw_biller_json or build_biller_input_schema(cat_code, biller.biller_id, biller.biller_name)
        requested_mode = str(inputs.get("paymentFlowMode") or schema.get("default_mode") or "FETCH_AND_PAY").upper()
        is_direct = requested_mode in ("DIRECT_PAY", "DIRECT_RECHARGE") or not meta["supports_bill_fetch"]

        cleaned = cls._validate_and_normalize_inputs(
            schema=schema,
            raw_inputs=inputs,
            stage="DIRECT" if is_direct else "FETCH",
        )
        consumer_no = cleaned["consumerNo"]
        consumer_mobile = cleaned.get("consumerMobileNo") or (consumer_no if cat_code == "POSTPAID" else "")

        order_id = f"N4YUTL{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
        valid_till = (datetime.now(timezone.utc) + timedelta(minutes=FETCH_TTL_MINUTES)).isoformat()

        if is_direct:
            amt_raw = cleaned.get("directAmount") or inputs.get("directAmount") or inputs.get("amount")
            if not amt_raw:
                raise ValueError("Payable amount is required for Direct Recharge / Prepaid Meter mode.")
            bill_d = _d2(amt_raw)
            if bill_d <= 0:
                raise ValueError("Payable amount must be greater than ₹0.00.")

            charges, snapshot = await BbpsUnifiedService.calculate_charges(
                db,
                company_ref_id,
                cat_row.bbps_categories_ref_id,
                svc_row.bbps_services_ref_id,
                bill_d,
                biller.bbps_biller_master_ref_id,
                vendor.bbps_vendors_ref_id,
            )
            comm_calc = snapshot.pop("_commercial_calc", None)
            masked_inputs = {
                k: (mask_identifier(v) if k in ("consumerNo", "consumerMobileNo") else v)
                for k, v in cleaned.items()
                if k not in ("directAmount", "paymentFlowMode")
            }
            flow_name = "DIRECT_RECHARGE" if cat_code == "DTH" else "DIRECT_PAY"
            snapshot.update({
                "payment_flow": flow_name,
                "supports_bill_fetch": False,
                "bill_fetched_from_provider": False,
                "valid_till": valid_till,
                "consumer_no": consumer_no,
                "consumer_mobile": consumer_mobile,
                "request_params": {k: v for k, v in cleaned.items() if k not in ("directAmount", "paymentFlowMode")},
                "request_params_masked": masked_inputs,
                "pay_endpoint": meta["direct_pay_endpoint"],
                "operator_code": biller.biller_id,
                "commission_amount": float((comm_calc or {}).get("retailer_commission_amount") or 0.0),
                "late_charges": 0.0,
                "bill_additional_info": {},
            })
            txn = BbpsTransactionModel(
                order_id=order_id,
                tenant_id=DEFAULT_TENANT_ID,
                company_ref_id=company_ref_id,
                user_ref_id=user_ref_id,
                user_type_ref_id=user_type_ref_id,
                vendor_ref_id=vendor.bbps_vendors_ref_id,
                category_ref_id=cat_row.bbps_categories_ref_id,
                service_ref_id=svc_row.bbps_services_ref_id,
                biller_ref_id=biller.bbps_biller_master_ref_id,
                user_uuid=user_uuid,
                user_code=user_code,
                user_name=user_name,
                vendor_code=vendor.vendor_code,
                category_name=cat_row.category_name,
                service_name=svc_row.service_name,
                biller_id=biller.biller_id,
                biller_name=biller.biller_name,
                masked_identifier=mask_identifier(consumer_no),
                masked_mobile=mask_mobile(consumer_mobile) if consumer_mobile else "N/A",
                customer_name=None,
                fetch_ref_id=f"DIRECT-{order_id}",
                bill_number=order_id,
                bill_date=None,
                due_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                bill_period="DIRECT",
                outstanding_amount=float(bill_d),
                min_amount_due=float(bill_d),
                min_permissible_amount=10.0,
                max_permissible_amount=100000.0,
                bill_amount=float(charges["bill_amount"]),
                service_charge=float(charges["service_charge"]),
                gst_amount=float(charges["gst_amount"]),
                total_debit=float(charges["total_debit"]),
                mdr_config_snapshot=snapshot,
                wallet_debit_status="NOT_STARTED",
                reversal_status="NONE",
                bbps_status="FETCHED",
                status_message="Direct payment confirmation ready (no bill fetch required).",
            )
            db.add(txn)
            await db.flush()
            await BbpsUnifiedService._audit(
                db, txn, "DIRECT_QUOTE_PREPARED", user_name or user_code or "retailer", {"flow": flow_name}
            )
            await db.commit()
            await db.refresh(txn)
            wallet_bal = _d2(await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, user_uuid))
            return cls._build_fetch_response(txn, wallet_bal, charges, {})

        # Live Provider Bill Fetch
        fetch_ep = meta["fetch_endpoint"]
        try:
            raw_res = await EarthlyPathRechargeClient.bbps_bill_fetch(
                creds,
                endpoint=fetch_ep,
                consumer_no=consumer_no,
                operator_code=biller.biller_id,
                param1=cleaned.get("Param1", ""),
                param2=cleaned.get("Param2", ""),
                mobile_no=cleaned.get("consumerMobileNo", ""),
                dob=cleaned.get("dob", ""),
            )
        except httpx.TimeoutException as exc:
            raise RuntimeError("Utility biller timed out while fetching bill details. Please try again.") from exc
        except httpx.HTTPError as exc:
            raise RuntimeError(f"Unable to reach utility biller gateway: {exc}") from exc

        sc = str(raw_res.get("statusCode") or "").strip().upper()
        st = str(raw_res.get("status") or "").strip().upper()
        dc = raw_res.get("dataContent") if isinstance(raw_res.get("dataContent"), dict) else {}
        val_id = str(dc.get("billValidationId") or dc.get("fetchRefId") or "").strip()

        if sc not in ("1", "TXN", "SUCCESS") and st not in ("TXN", "1", "SUCCESS"):
            raise RuntimeError(raw_res.get("statusMsg") or "Unable to fetch utility bill from biller.")
        if not dc or (not dc.get("billAmount") and not dc.get("outstandingAmount")):
            raise RuntimeError(raw_res.get("statusMsg") or "Bill not found or zero payable bill returned by biller.")

        bill_d = _d2(dc.get("billAmount") or dc.get("outstandingAmount") or 0)
        if bill_d <= 0:
            raise RuntimeError("No payable due amount returned by the biller.")

        if not val_id and cat_code != "FASTAG":
            raise RuntimeError(raw_res.get("statusMsg") or "Provider did not return a billValidationId.")
        if not val_id:
            val_id = f"FTG-{order_id}"

        charges, snapshot = await BbpsUnifiedService.calculate_charges(
            db,
            company_ref_id,
            cat_row.bbps_categories_ref_id,
            svc_row.bbps_services_ref_id,
            bill_d,
            biller.bbps_biller_master_ref_id,
            vendor.bbps_vendors_ref_id,
        )
        comm_calc = snapshot.pop("_commercial_calc", None)

        # Preserve any documented/returned additional info fields ONLY when present
        known_keys = {
            "billValidationId", "fetchRefId", "consumerNo", "consumerName",
            "billDate", "dueDate", "billAmount", "billNumber", "billPeriod",
            "outstandingAmount", "minAmountDue", "minPermissibleAmount", "maxPermissibleAmount",
        }
        additional_info = {
            k: v for k, v in dc.items() if k not in known_keys and v is not None and str(v).strip() != ""
        }

        late_fee = float(_d2(dc.get("lateFee") or dc.get("latePaymentCharges") or 0))
        min_perm = float(_d2(dc.get("minPermissibleAmount") or (10.0 if cat_code == "FASTAG" else bill_d)))
        max_perm = float(_d2(dc.get("maxPermissibleAmount") or (50000.0 if cat_code == "FASTAG" else bill_d)))

        # Store Param1=dob, Param2=email for Insurance pay per EarthlyPath documentation
        pay_param1 = cleaned.get("dob") if cat_code == "INSURANCE" else cleaned.get("Param1", "")
        pay_param2 = cleaned.get("email") if cat_code == "INSURANCE" else cleaned.get("Param2", "")
        masked_inputs = {
            k: (mask_identifier(v) if k in ("consumerNo", "consumerMobileNo") else v)
            for k, v in cleaned.items()
        }

        snapshot.update({
            "payment_flow": "FETCH_AND_PAY",
            "supports_bill_fetch": True,
            "bill_fetched_from_provider": True,
            "valid_till": str(dc.get("validTill") or valid_till),
            "consumer_no": consumer_no,
            "consumer_mobile": consumer_mobile,
            "pay_param1": pay_param1,
            "pay_param2": pay_param2,
            "request_params_masked": masked_inputs,
            "pay_endpoint": meta["pay_endpoint"],
            "operator_code": biller.biller_id,
            "commission_amount": float((comm_calc or {}).get("retailer_commission_amount") or 0.0),
            "late_charges": late_fee,
            "bill_additional_info": additional_info,
        })

        txn = BbpsTransactionModel(
            order_id=order_id,
            tenant_id=DEFAULT_TENANT_ID,
            company_ref_id=company_ref_id,
            user_ref_id=user_ref_id,
            user_type_ref_id=user_type_ref_id,
            vendor_ref_id=vendor.bbps_vendors_ref_id,
            category_ref_id=cat_row.bbps_categories_ref_id,
            service_ref_id=svc_row.bbps_services_ref_id,
            biller_ref_id=biller.bbps_biller_master_ref_id,
            user_uuid=user_uuid,
            user_code=user_code,
            user_name=user_name,
            vendor_code=vendor.vendor_code,
            category_name=cat_row.category_name,
            service_name=svc_row.service_name,
            biller_id=biller.biller_id,
            biller_name=biller.biller_name,
            masked_identifier=mask_identifier(consumer_no),
            masked_mobile=mask_mobile(consumer_mobile) if consumer_mobile else "N/A",
            customer_name=_safe_str(dc.get("consumerName")) or None,
            fetch_ref_id=val_id,
            bill_number=_safe_str(dc.get("billNumber")) or val_id,
            bill_date=_safe_str(dc.get("billDate")) or None,
            due_date=_safe_str(dc.get("dueDate")) or None,
            bill_period=_safe_str(dc.get("billPeriod")) or None,
            outstanding_amount=float(_d2(dc.get("outstandingAmount") or bill_d)),
            min_amount_due=float(_d2(dc.get("minAmountDue") or 0)),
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
            status_message=raw_res.get("statusMsg") or "Bill fetched successfully.",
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
                fetch_ref_id=val_id,
                request_payload={
                    "endpoint": fetch_ep,
                    "operatorCode": biller.biller_id,
                    "consumerNo": mask_identifier(consumer_no),
                },
                response_payload=raw_res,
            )
        )
        await BbpsUnifiedService._audit(
            db,
            txn,
            "BILL_FETCHED",
            user_name or user_code or "retailer",
            {"endpoint": fetch_ep, "bill_validation_id": val_id},
        )
        await db.commit()
        await db.refresh(txn)

        wallet_bal = _d2(await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, user_uuid))
        return cls._build_fetch_response(txn, wallet_bal, charges, additional_info)

    @classmethod
    def _build_fetch_response(
        cls,
        txn: BbpsTransactionModel,
        wallet_bal: Decimal,
        charges: Dict[str, Decimal],
        additional_info: Dict[str, Any],
    ) -> Dict[str, Any]:
        snap = txn.mdr_config_snapshot or {}
        base = cls.serialize_transaction(txn)
        return {
            **base,
            "is_variable_amount": float(txn.max_permissible_amount) > float(txn.min_permissible_amount) and float(txn.min_permissible_amount) > 0,
            "valid_till": snap.get("valid_till"),
            "available_wallet_balance": float(wallet_bal),
            "balance_after_debit": float(_d2(wallet_bal - charges["total_debit"])),
            "additional_info": additional_info,
        }

    @classmethod
    async def confirm_and_pay(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        user_ref_id: int,
        user_type_ref_id: int,
        user_uuid: uuid.UUID,
        user_code: Optional[str],
        actor_email: str,
        order_id: str,
        confirmed_amount: Optional[float] = None,
        consumer_mobile_no: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        mpin: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Strict Confirmation -> MPIN -> Expiry/Amount Check -> Atomic Wallet Debit ->
        Provider Payment -> Finalize / Pending / Auto-Reversal.
        """
        await cls._check_bbps_platform_enabled(db, company_ref_id)
        await MobileRechargeService._verify_optional_mpin(
            db, retailer_uuid=user_uuid, cmp_ref_id=company_ref_id, mpin=mpin
        )

        clean_idemp = idempotency_key.strip() if idempotency_key else None
        if clean_idemp:
            existing_rows = (
                await db.execute(
                    select(BbpsTransactionModel)
                    .where(
                        BbpsTransactionModel.company_ref_id == company_ref_id,
                        BbpsTransactionModel.user_ref_id == user_ref_id,
                        BbpsTransactionModel.user_type_ref_id == user_type_ref_id,
                    )
                    .order_by(desc(BbpsTransactionModel.bbps_transactions_ref_id))
                    .limit(50)
                )
            ).scalars().all()
            for r in existing_rows:
                if (r.mdr_config_snapshot or {}).get("idempotency_key") == clean_idemp:
                    return cls.serialize_transaction(r, is_idempotent=True)

        txn = (
            await db.execute(
                select(BbpsTransactionModel).where(
                    BbpsTransactionModel.order_id == order_id.strip(),
                    BbpsTransactionModel.company_ref_id == company_ref_id,
                    BbpsTransactionModel.user_ref_id == user_ref_id,
                    BbpsTransactionModel.user_type_ref_id == user_type_ref_id,
                )
            )
        ).scalars().first()
        if not txn:
            raise LookupError("Prepared bill record not found for your account.")

        if txn.bbps_status in ("SUCCESS", "PENDING") or txn.wallet_debit_status == "SUCCESS":
            if clean_idemp and (txn.mdr_config_snapshot or {}).get("idempotency_key") == clean_idemp:
                return cls.serialize_transaction(txn, is_idempotent=True)
            raise ValueError(f"Duplicate payment blocked: order {txn.order_id} is already '{txn.bbps_status}'.")
        if txn.bbps_status == "FAILED":
            raise ValueError("This bill quote has already failed. Please fetch the bill again.")

        snap = dict(txn.mdr_config_snapshot or {})
        valid_till_str = snap.get("valid_till")
        if valid_till_str:
            try:
                vt = _ensure_utc(datetime.fromisoformat(str(valid_till_str)))
                if vt and vt < datetime.now(timezone.utc):
                    raise ValueError("Fetched bill reference has expired. Please fetch the bill again.")
            except ValueError as exc:
                if "expired" in str(exc).lower():
                    raise

        bill_d = _d2(txn.outstanding_amount or txn.bill_amount)
        if confirmed_amount is not None:
            req_amt = _d2(confirmed_amount)
            if req_amt != bill_d:
                min_p = _d2(txn.min_permissible_amount)
                max_p = _d2(txn.max_permissible_amount)
                if not (max_p > min_p and min_p <= req_amt <= max_p):
                    raise ValueError(f"Bill amount modification not permitted (expected ₹{bill_d:.2f}).")
                bill_d = req_amt

        creds, vendor = await cls._resolve_earthlypath_creds(db, company_ref_id)
        charges, new_snap = await BbpsUnifiedService.calculate_charges(
            db,
            txn.company_ref_id,
            txn.category_ref_id,
            txn.service_ref_id,
            bill_d,
            txn.biller_ref_id,
            vendor.bbps_vendors_ref_id,
        )
        comm_calc = new_snap.pop("_commercial_calc", None)
        snap.update(new_snap)
        if clean_idemp:
            snap["idempotency_key"] = clean_idemp

        pay_mobile = _safe_str(consumer_mobile_no) or _safe_str(snap.get("consumer_mobile"))
        if pay_mobile:
            snap["consumer_mobile"] = pay_mobile
            txn.masked_mobile = mask_mobile(pay_mobile)

        wallet_bal_before = _d2(await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, user_uuid))
        if wallet_bal_before < charges["total_debit"]:
            raise ValueError(
                f"Insufficient wallet balance. Required: ₹{charges['total_debit']:.2f}, Available: ₹{wallet_bal_before:.2f}."
            )

        txn.bill_amount = float(charges["bill_amount"])
        txn.service_charge = float(charges["service_charge"])
        txn.gst_amount = float(charges["gst_amount"])
        txn.total_debit = float(charges["total_debit"])
        txn.mdr_config_snapshot = snap

        # Atomic wallet debit via existing CR/DR SP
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
            service_name="BBPS",
            wallet_type="MAIN",
            user_type="RETAILER",
            txn_id=txn.order_id,
            ref_id=txn.fetch_ref_id,
            table_ref_id=str(txn.public_id),
            company_ref_id=txn.company_ref_id,
            narration=f"BBPS {txn.category_name} - {txn.biller_name} ({txn.masked_identifier})",
            actor_id=str(user_uuid),
            actor_name=actor_email,
        )
        debit_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, debit_dto)
        if not debit_res.success:
            txn.wallet_debit_status = "FAILED"
            txn.bbps_status = "DEBIT_FAILED"
            txn.status_message = debit_res.error_message or "Wallet debit failed."
            await BbpsUnifiedService._audit(db, txn, "WALLET_DEBIT_FAILED", actor_email, {"error": txn.status_message})
            await db.commit()
            raise ValueError(txn.status_message)

        txn.wallet_debit_txn_id = debit_res.txn_id
        txn.wallet_debit_status = "SUCCESS"
        txn.wallet_balance_before = debit_res.balance_before
        txn.wallet_balance_after = debit_res.balance_after
        await BbpsUnifiedService._audit(
            db, txn, "WALLET_DEBIT_SUCCESS", actor_email, {"debit_txn_id": debit_res.txn_id, "total_debit": txn.total_debit}
        )
        await db.commit()

        # Execute Provider Payment ONLY after confirmed wallet debit
        flow = str(snap.get("payment_flow") or "FETCH_AND_PAY").upper()
        pay_ep = str(snap.get("pay_endpoint") or "/BbpsBillPayment")
        consumer_no = str(snap.get("consumer_no") or "")
        op_code = str(snap.get("operator_code") or txn.biller_id)
        param1 = str(snap.get("pay_param1") or snap.get("request_params", {}).get("Param1") or "")
        param2 = str(snap.get("pay_param2") or snap.get("request_params", {}).get("Param2") or "")

        try:
            if flow == "DIRECT_RECHARGE" or pay_ep == "/DoRecharge":
                pay_res = await EarthlyPathRechargeClient.do_dth_recharge(
                    creds,
                    order_id=txn.order_id,
                    subscriber_id=consumer_no,
                    amount=f"{charges['bill_amount']:.2f}",
                    op_code=op_code,
                    param1=param1,
                    param2=param2,
                )
            else:
                pay_res = await EarthlyPathRechargeClient.bbps_bill_payment(
                    creds,
                    endpoint=pay_ep,
                    order_id=txn.order_id,
                    consumer_no=consumer_no,
                    consumer_name=txn.customer_name or "Customer",
                    bill_due_date=txn.due_date or "",
                    bill_amount=f"{charges['bill_amount']:.2f}",
                    operator_code=op_code,
                    bill_validation_id=txn.fetch_ref_id if flow == "FETCH_AND_PAY" else "",
                    consumer_mobile_no=pay_mobile,
                    param1=param1,
                    param2=param2,
                )
        except Exception as exc:
            # Never blindly retry or reverse an unknown timeout!
            txn.bbps_status = "PENDING"
            txn.status_message = f"Provider response pending/timeout ({exc}). Verify final status via Check Status."
            await BbpsUnifiedService._audit(db, txn, "BBPS_PAY_TIMEOUT", actor_email, {"error": str(exc)})
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        norm = classify_earthlypath_response(pay_res, fallback_order_id=txn.order_id)
        if norm.operator_ref:
            txn.bbps_operator_id = norm.operator_ref
        if norm.vendor_txn_id:
            txn.bbps_txn_id = norm.vendor_txn_id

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
                vendor_txn_id=txn.bbps_operator_id or txn.bbps_txn_id,
                request_payload={
                    "endpoint": pay_ep,
                    "orderId": txn.order_id,
                    "operatorCode": op_code,
                    "consumerNo": txn.masked_identifier,
                    "amount": f"{charges['bill_amount']:.2f}",
                },
                response_payload=pay_res,
                status_code=norm.status_code,
            )
        )

        if norm.state == "PENDING":
            txn.bbps_status = "PENDING"
            txn.status_message = norm.message
            if comm_calc:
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
            await BbpsUnifiedService._audit(db, txn, "BBPS_PAY_PENDING", actor_email, {"status_code": norm.status_code})
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        if norm.state == "SUCCESS":
            txn.bbps_status = "SUCCESS"
            txn.status_message = norm.message
            if comm_calc:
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
            await cls._credit_commission_idempotently(db, txn, actor_email=actor_email)
            await BbpsUnifiedService._audit(db, txn, "BBPS_PAY_SUCCESS", actor_email, {"operator_id": txn.bbps_operator_id})
            await db.commit()
            await db.refresh(txn)
            await cls._emit_in_app_notification(db, txn)
            return cls.serialize_transaction(txn)

        # FAILED -> atomic exact reversal
        txn.status_message = norm.message
        await BbpsUnifiedService._execute_exact_reversal(
            db, txn, actor_email=actor_email, reason=txn.status_message
        )
        if comm_calc:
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
        await cls._emit_in_app_notification(db, txn)
        return cls.serialize_transaction(txn)

    @classmethod
    async def check_status(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        order_id: str,
        user_ref_id: Optional[int],
        user_type_ref_id: Optional[int],
        is_admin: bool,
        actor_email: str,
    ) -> Dict[str, Any]:
        stmt = select(BbpsTransactionModel).where(
            BbpsTransactionModel.order_id == order_id.strip(),
            BbpsTransactionModel.company_ref_id == company_ref_id,
        )
        if not is_admin:
            if user_ref_id is not None:
                stmt = stmt.where(BbpsTransactionModel.user_ref_id == user_ref_id)
            if user_type_ref_id is not None:
                stmt = stmt.where(BbpsTransactionModel.user_type_ref_id == user_type_ref_id)

        txn = (await db.execute(stmt)).scalars().first()
        if not txn:
            raise LookupError("Utility transaction not found.")

        creds, _ = await cls._resolve_earthlypath_creds(db, company_ref_id)
        try:
            raw_res = await EarthlyPathRechargeClient.check_status(creds, order_id=txn.order_id)
        except httpx.TimeoutException as exc:
            raise RuntimeError("Status check request timed out. Transaction remains unchanged.") from exc

        norm = classify_earthlypath_response(raw_res, fallback_order_id=txn.order_id)
        if norm.operator_ref:
            txn.bbps_operator_id = norm.operator_ref
        if norm.vendor_txn_id:
            txn.bbps_txn_id = norm.vendor_txn_id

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
                checked_status=norm.state,
                response_payload=raw_res,
            )
        )

        if norm.state == "SUCCESS":
            txn.bbps_status = "SUCCESS"
            txn.status_message = norm.message
            await cls._credit_commission_idempotently(db, txn, actor_email=actor_email)
        elif norm.state == "PENDING":
            txn.bbps_status = "PENDING"
            txn.status_message = norm.message
        elif norm.state == "FAILED":
            txn.status_message = norm.message
            await BbpsUnifiedService._execute_exact_reversal(
                db, txn, actor_email=actor_email, reason=txn.status_message
            )

        from app.application.commercial_charges_service import CommercialChargesService
        await CommercialChargesService.update_snapshot_status(
            db, txn.order_id, "REVERSED" if txn.reversal_status == "REVERSED" else txn.bbps_status
        )
        await BbpsUnifiedService._audit(db, txn, "STATUS_CHECK", actor_email, {"checked_status": norm.state})
        await db.commit()
        await db.refresh(txn)
        if txn.bbps_status in ("SUCCESS", "FAILED", "REVERSED") or txn.reversal_status == "REVERSED":
            await cls._emit_in_app_notification(db, txn)
        return cls.serialize_transaction(txn)

    @classmethod
    async def _emit_in_app_notification(cls, db: AsyncSession, txn: BbpsTransactionModel) -> None:
        try:
            from app.application.notification_event_service import (
                notification_event_service,
                utility_notification_event,
            )

            final_status = "REVERSED" if txn.reversal_status == "REVERSED" else str(txn.bbps_status or "PENDING").upper()
            ev = utility_notification_event(
                user_id=txn.user_uuid,
                tenant_id=txn.tenant_id or DEFAULT_TENANT_ID,
                order_id=txn.order_id,
                event_status=final_status,
                amount=float(txn.bill_amount or 0.0),
                biller_name=txn.biller_name,
                service_name=txn.service_name,
                masked_customer_ref=txn.masked_identifier,
                usertype_ref_id=int(txn.user_type_ref_id) if txn.user_type_ref_id is not None else None,
                user_ref_id=str(txn.user_ref_id) if txn.user_ref_id is not None else None,
                company_ref_id=int(txn.company_ref_id) if txn.company_ref_id is not None else None,
            )
            await notification_event_service.emit_safe(db, ev)
        except Exception:
            pass

    @classmethod
    async def _credit_commission_idempotently(
        cls,
        db: AsyncSession,
        txn: BbpsTransactionModel,
        *,
        actor_email: str,
    ) -> None:
        snap = dict(txn.mdr_config_snapshot or {})
        comm_d = _d2(snap.get("commission_amount") or 0)
        if comm_d <= Decimal("0.00"):
            return
        if snap.get("commission_credit_status") == "CREDITED" and snap.get("commission_credit_txn_id"):
            return
        if txn.reversal_status == "REVERSED":
            return

        comm_ref_id = f"COMM-{txn.order_id}"
        dto = WalletAdjustmentDTO(
            user_ref_id=txn.user_ref_id,
            user_type_ref_id=txn.user_type_ref_id,
            retailer_code=txn.user_code,
            user_id=str(txn.user_uuid),
            entry_type="CREDIT",
            amount=float(comm_d),
            payout_amount=float(comm_d),
            charge_amount=0.0,
            gst_amount=0.0,
            service_name="COMMISSION",
            wallet_type="MAIN",
            user_type="RETAILER",
            txn_id=txn.order_id,
            ref_id=comm_ref_id,
            table_ref_id=str(txn.public_id),
            company_ref_id=txn.company_ref_id,
            narration=f"Commission Credit - BBPS {txn.category_name} ({txn.biller_name} {txn.masked_identifier}) - TID: {txn.order_id}",
            actor_id=str(txn.user_uuid),
            actor_name=actor_email,
        )
        res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, dto)
        if res.success:
            snap["commission_credit_txn_id"] = comm_ref_id
            snap["commission_credit_status"] = "CREDITED"
            txn.mdr_config_snapshot = snap
            txn.wallet_balance_after = res.balance_after
            await BbpsUnifiedService._audit(
                db,
                txn,
                "COMMISSION_CREDIT",
                actor_email,
                {"commission_txn_id": comm_ref_id, "amount": float(comm_d)},
            )

    @classmethod
    async def process_provider_callback(
        cls,
        db: AsyncSession,
        *,
        agent_id: Optional[str],
        supplied_secret: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_id = _safe_str(agent_id)
        if not clean_id:
            raise ValueError("Missing agentId / OrderId in callback.")
        txn = (
            await db.execute(select(BbpsTransactionModel).where(BbpsTransactionModel.order_id == clean_id))
        ).scalars().first()
        if not txn:
            raise LookupError("Utility transaction not found for callback.")

        mr_v = (
            await db.execute(
                select(MobileRechargeVendorConfigModel).where(
                    MobileRechargeVendorConfigModel.cmp_ref_id == txn.company_ref_id,
                    MobileRechargeVendorConfigModel.vendor_code == "EARTHLYPATH",
                )
            )
        ).scalars().first()
        if mr_v and mr_v.callback_secret:
            if not supplied_secret or not hmac.compare_digest(mr_v.callback_secret, supplied_secret):
                raise PermissionError("Invalid callback signature/secret.")

        return await cls.check_status(
            db,
            company_ref_id=txn.company_ref_id,
            order_id=txn.order_id,
            user_ref_id=None,
            user_type_ref_id=None,
            is_admin=True,
            actor_email="earthlypath-callback",
        )

    @staticmethod
    def _parse_ist_date_bounds(
        date_from: Optional[str],
        date_to: Optional[str],
    ) -> Tuple[Optional[datetime], Optional[datetime]]:
        ist = timezone(timedelta(hours=5, minutes=30))

        def _parse_day(raw: Optional[str], *, end_of_day: bool) -> Optional[datetime]:
            s = _safe_str(raw)
            if not s:
                return None
            try:
                day_str = s[:10]
                dt = datetime.strptime(day_str, "%Y-%m-%d")
                if end_of_day:
                    dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999, tzinfo=ist)
                else:
                    dt = dt.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=ist)
                return dt.astimezone(timezone.utc)
            except Exception:
                return None

        return _parse_day(date_from, end_of_day=False), _parse_day(date_to, end_of_day=True)

    @classmethod
    async def _load_company_domain_metadata(
        cls,
        db: AsyncSession,
        cmp_ids: Optional[List[int]] = None,
    ) -> Tuple[Dict[int, Dict[str, Any]], Dict[int, List[str]]]:
        comp_stmt = select(
            CompanyModel.company_ref_id,
            CompanyModel.public_id,
            CompanyModel.company_code,
            CompanyModel.company_name,
            CompanyModel.display_name,
            CompanyModel.website,
        )
        if cmp_ids:
            comp_stmt = comp_stmt.where(CompanyModel.company_ref_id.in_(cmp_ids))
        comp_rows = (await db.execute(comp_stmt.order_by(CompanyModel.company_ref_id))).all()

        company_meta: Dict[int, Dict[str, Any]] = {}
        domains_by_cmp: Dict[int, List[str]] = {}
        pub_to_cmp: Dict[Any, int] = {}
        for cr in comp_rows:
            if cr.company_ref_id is None:
                continue
            cid = int(cr.company_ref_id)
            pub_to_cmp[cr.public_id] = cid
            company_meta[cid] = {
                "company_ref_id": cid,
                "company_code": cr.company_code or "",
                "company_name": cr.display_name or cr.company_name or cr.company_code or f"Company #{cid}",
            }
            doms: List[str] = []
            if cr.website:
                w = str(cr.website).strip().lower().split("://")[-1].split("/")[0].split(":")[0]
                if w and w not in doms:
                    doms.append(w)
            domains_by_cmp[cid] = doms

        if pub_to_cmp:
            try:
                cfg_rows = (
                    await db.execute(
                        select(
                            CompanyConfigurationModel.company_id,
                            CompanyConfigurationModel.config_value,
                        ).where(
                            CompanyConfigurationModel.company_id.in_(list(pub_to_cmp.keys())),
                            CompanyConfigurationModel.config_key == "domains",
                            CompanyConfigurationModel.is_deleted == False,
                        )
                    )
                ).all()
                for cfg in cfg_rows:
                    cid = pub_to_cmp.get(cfg.company_id)
                    if not cid:
                        continue
                    raw_val = cfg.config_value
                    if isinstance(raw_val, list):
                        for d in raw_val:
                            clean_d = str(d or "").strip().lower().split("://")[-1].split("/")[0].split(":")[0]
                            if clean_d and clean_d not in domains_by_cmp[cid]:
                                domains_by_cmp[cid].append(clean_d)
            except Exception:
                pass

        return company_meta, domains_by_cmp

    @staticmethod
    async def _build_utility_retailer_lookup(
        db: AsyncSession,
        rows: Sequence[Any],
        allowed_cmp_ids: Optional[List[int]] = None,
    ) -> Tuple[Dict[Tuple[int, str], Any], Dict[Tuple[int, int], Any]]:
        by_uuid: Dict[Tuple[int, str], Any] = {}
        by_ref: Dict[Tuple[int, int], Any] = {}
        ret_uuids = {getattr(r, "user_uuid", None) for r in rows if getattr(r, "user_uuid", None) is not None}
        ret_refs = {int(r.user_ref_id) for r in rows if getattr(r, "user_ref_id", None) is not None}
        conds = []
        if ret_uuids:
            conds.append(RetailerModel.public_id.in_(ret_uuids))
        if ret_refs:
            conds.append(RetailerModel.retailer_ref_id.in_(ret_refs))
        if not conds:
            return by_uuid, by_ref
        stmt = select(RetailerModel).where(RetailerModel.is_deleted == False, or_(*conds))
        if allowed_cmp_ids:
            stmt = stmt.where(RetailerModel.company_ref_id.in_(allowed_cmp_ids))
        for ret in (await db.execute(stmt)).scalars().all():
            if ret.company_ref_id is None:
                continue
            cid = int(ret.company_ref_id)
            if getattr(ret, "public_id", None) is not None:
                by_uuid[(cid, str(ret.public_id))] = ret
            if getattr(ret, "retailer_ref_id", None) is not None:
                by_ref[(cid, int(ret.retailer_ref_id))] = ret
        return by_uuid, by_ref

    @staticmethod
    def _resolve_utility_retailer_display(
        row: Any,
        *,
        by_uuid: Dict[Tuple[int, str], Any],
        by_ref: Dict[Tuple[int, int], Any],
        company_name: str,
    ) -> Tuple[str, str]:
        cid = int(getattr(row, "company_ref_id", 0) or 0)
        u_uuid = getattr(row, "user_uuid", None)
        u_ref = getattr(row, "user_ref_id", None)
        ret = (by_uuid.get((cid, str(u_uuid))) if u_uuid else None) or (
            by_ref.get((cid, int(u_ref))) if u_ref is not None else None
        )
        code = _safe_str(getattr(ret, "retailer_code", None) if ret else None) or _safe_str(getattr(row, "user_code", None))
        for cand in (
            getattr(ret, "store_name", None) if ret else None,
            getattr(ret, "owner_name", None) if ret else None,
            getattr(ret, "legal_name", None) if ret else None,
            getattr(row, "user_name", None),
        ):
            s = _safe_str(cand)
            if s and s.upper() not in (code.upper(), company_name.upper(), "RETAILER", "RETAILER PARTNER"):
                return s, code or (f"RET-{u_ref}" if u_ref is not None else "--")
        return (f"Retailer #{u_ref}" if u_ref is not None else "Retailer"), (code or (f"RET-{u_ref}" if u_ref is not None else "--"))

    @classmethod
    async def list_transactions(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: Optional[int],
        user_ref_id: Optional[int],
        user_type_ref_id: Optional[int],
        is_admin: bool,
        is_super_admin: bool = False,
        caller_cmp_ref_id: Optional[int] = None,
        domain_filter: Optional[str] = None,
        domain_scope: Optional[str] = None,
        category_code: Optional[str] = None,
        biller_id: Optional[str] = None,
        status_filter: Optional[str] = None,
        order_id: Optional[str] = None,
        customer_ref: Optional[str] = None,
        bill_number: Optional[str] = None,
        provider_ref: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
        page: int = 1,
        limit: int = 100,
        include_filter_options: bool = True,
    ) -> Dict[str, Any]:
        safe_page = max(1, int(page or 1))
        safe_limit = max(1, min(int(limit or 100), 5000))
        offset = (safe_page - 1) * safe_limit

        # Load authorized company & domain mappings for strict server-side isolation
        auth_cmp_scope: Optional[List[int]] = None
        if not is_admin:
            auth_cmp_scope = [int(company_ref_id)] if company_ref_id else []
        elif not is_super_admin:
            locked_cid = int(caller_cmp_ref_id or company_ref_id or 0)
            auth_cmp_scope = [locked_cid] if locked_cid > 0 else []

        all_comp_meta, all_domains_by_cmp = await cls._load_company_domain_metadata(db, auth_cmp_scope)

        selected_domain = _safe_str(domain_filter).lower().split("://")[-1].split("/")[0].split(":")[0]
        if selected_domain in ("", "all", "default"):
            selected_domain = ""

        # Resolve effective company_ref_id list enforcing authorized company & domain constraints
        target_cmp_ids: Optional[List[int]] = None
        if company_ref_id is not None:
            target_cmp_ids = [int(company_ref_id)]
        elif auth_cmp_scope is not None:
            target_cmp_ids = list(auth_cmp_scope)

        if selected_domain:
            domain_matched_cids = [
                cid
                for cid, doms in all_domains_by_cmp.items()
                if selected_domain in doms and (target_cmp_ids is None or cid in target_cmp_ids)
            ]
            target_cmp_ids = domain_matched_cids if domain_matched_cids else [-1]

        T = BbpsTransactionModel
        clauses: List[Any] = []
        if target_cmp_ids is not None:
            if len(target_cmp_ids) == 1:
                clauses.append(T.company_ref_id == target_cmp_ids[0])
            elif len(target_cmp_ids) > 1:
                clauses.append(T.company_ref_id.in_(target_cmp_ids))
            else:
                clauses.append(T.company_ref_id == -1)

        if not is_admin:
            if user_ref_id is not None:
                clauses.append(T.user_ref_id == user_ref_id)
            if user_type_ref_id is not None:
                clauses.append(T.user_type_ref_id == user_type_ref_id)
        elif user_ref_id is not None:
            clauses.append(T.user_ref_id == user_ref_id)

        if category_code and category_code.strip().upper() != "ALL":
            c_up = category_code.strip().upper()
            cat_row = (
                await db.execute(select(BbpsCategoryModel).where(BbpsCategoryModel.category_code == c_up))
            ).scalars().first()
            if cat_row:
                clauses.append(T.category_ref_id == cat_row.bbps_categories_ref_id)
            else:
                clauses.append(T.category_name.ilike(f"%{c_up}%"))

        if biller_id and biller_id.strip().upper() != "ALL":
            clauses.append(T.biller_id == biller_id.strip())

        if status_filter and status_filter.strip().upper() != "ALL":
            st_up = status_filter.strip().upper()
            if st_up == "REVERSED":
                clauses.append(or_(T.reversal_status == "REVERSED", T.bbps_status == "REVERSED"))
            elif st_up == "FAILED":
                clauses.append(T.reversal_status != "REVERSED")
                clauses.append(T.bbps_status.in_(("FAILED", "DEBIT_FAILED")))
            elif st_up == "PENDING":
                clauses.append(T.reversal_status != "REVERSED")
                clauses.append(T.bbps_status.in_(("PENDING", "INITIATED", "PROCESSING")))
            else:
                clauses.append(T.reversal_status != "REVERSED")
                clauses.append(T.bbps_status == st_up)
        else:
            # Exclude abandoned un-debited FETCHED quotes unless requested specifically
            clauses.append(T.bbps_status != "FETCHED")

        if order_id and order_id.strip():
            oid_like = f"%{order_id.strip()}%"
            clauses.append(or_(T.order_id.ilike(oid_like), T.wallet_debit_txn_id.ilike(oid_like)))

        if customer_ref and customer_ref.strip():
            c_like = f"%{customer_ref.strip()}%"
            clauses.append(or_(T.masked_identifier.ilike(c_like), T.masked_mobile.ilike(c_like), T.customer_name.ilike(c_like)))

        if bill_number and bill_number.strip():
            b_like = f"%{bill_number.strip()}%"
            clauses.append(or_(T.bill_number.ilike(b_like), T.fetch_ref_id.ilike(b_like)))

        if provider_ref and provider_ref.strip():
            p_like = f"%{provider_ref.strip()}%"
            clauses.append(or_(T.bbps_operator_id.ilike(p_like), T.bbps_txn_id.ilike(p_like), T.fetch_ref_id.ilike(p_like)))

        if search and search.strip():
            like = f"%{search.strip()}%"
            clauses.append(
                or_(
                    T.order_id.ilike(like),
                    T.masked_identifier.ilike(like),
                    T.bill_number.ilike(like),
                    T.customer_name.ilike(like),
                    T.biller_name.ilike(like),
                    T.category_name.ilike(like),
                    T.bbps_operator_id.ilike(like),
                    T.bbps_txn_id.ilike(like),
                    T.user_code.ilike(like),
                    T.user_name.ilike(like),
                )
            )

        dt_start_utc, dt_end_utc = cls._parse_ist_date_bounds(date_from, date_to)
        if dt_start_utc is not None:
            clauses.append(T.created_at >= dt_start_utc)
        if dt_end_utc is not None:
            clauses.append(T.created_at <= dt_end_utc)

        # 1. Single aggregate SQL query across ALL matching filtered records
        rev_cond = or_(T.reversal_status == "REVERSED", T.bbps_status == "REVERSED")
        active_fin_cond = (~rev_cond) & (T.bbps_status.in_(("SUCCESS", "PENDING")))
        agg_stmt = select(
            func.count(T.bbps_transactions_ref_id).label("total_count"),
            func.coalesce(
                func.sum(case(((~rev_cond) & (T.bbps_status == "SUCCESS"), 1), else_=0)), 0
            ).label("successful"),
            func.coalesce(
                func.sum(case(((~rev_cond) & (T.bbps_status.in_(("FAILED", "DEBIT_FAILED"))), 1), else_=0)), 0
            ).label("failed"),
            func.coalesce(
                func.sum(case(((~rev_cond) & (T.bbps_status.in_(("PENDING", "INITIATED", "PROCESSING"))), 1), else_=0)), 0
            ).label("pending"),
            func.coalesce(
                func.sum(case((rev_cond, 1), else_=0)), 0
            ).label("reversed"),
            func.coalesce(func.sum(case((active_fin_cond, T.bill_amount), else_=0)), 0).label("total_bill_amount"),
            func.coalesce(func.sum(case((active_fin_cond, T.service_charge), else_=0)), 0).label("total_convenience_fee"),
            func.coalesce(func.sum(case((active_fin_cond, T.gst_amount), else_=0)), 0).label("total_gst"),
            func.coalesce(func.sum(case((active_fin_cond, T.total_debit), else_=0)), 0).label("total_wallet_debit"),
        ).where(*clauses)

        agg = (await db.execute(agg_stmt)).first()
        total_records = int(agg.total_count or 0) if agg else 0
        succ = int(agg.successful or 0) if agg else 0
        fail = int(agg.failed or 0) if agg else 0
        pend = int(agg.pending or 0) if agg else 0
        rev = int(agg.reversed or 0) if agg else 0
        tot_bill = _d2(agg.total_bill_amount if agg else 0)
        tot_fee = _d2(agg.total_convenience_fee if agg else 0)
        tot_gst = _d2(agg.total_gst if agg else 0)
        tot_chg = _d2(tot_fee + tot_gst)
        tot_debit = _d2(agg.total_wallet_debit if agg else 0)

        # 2. Whitelisted sorting + server-side pagination
        sort_map = {
            "created_at": T.created_at,
            "order_id": T.order_id,
            "category_name": T.category_name,
            "biller_name": T.biller_name,
            "bill_number": T.bill_number,
            "bill_amount": T.bill_amount,
            "service_charge": T.service_charge,
            "gst_amount": T.gst_amount,
            "total_debit": T.total_debit,
            "bbps_status": T.bbps_status,
        }
        sort_col = sort_map.get(_safe_str(sort_by), T.created_at)
        is_asc = _safe_str(sort_dir).lower() == "asc"
        order_exprs = (
            (asc(sort_col), asc(T.bbps_transactions_ref_id))
            if is_asc
            else (desc(sort_col), desc(T.bbps_transactions_ref_id))
        )

        rows = (
            await db.execute(
                select(T)
                .where(*clauses)
                .order_by(*order_exprs)
                .limit(safe_limit)
                .offset(offset)
            )
        ).scalars().all()

        cat_by_ref = {
            c.bbps_categories_ref_id: c.category_code
            for c in (await db.execute(select(BbpsCategoryModel))).scalars().all()
        }
        ret_by_uuid, ret_by_ref = await cls._build_utility_retailer_lookup(
            db, rows, allowed_cmp_ids=target_cmp_ids
        )
        ist = timezone(timedelta(hours=5, minutes=30))

        items: List[Dict[str, Any]] = []
        for idx, r in enumerate(rows):
            ser = cls.serialize_transaction(r)
            cid = int(r.company_ref_id)
            cmeta = all_comp_meta.get(cid, {})
            comp_name = cmeta.get("company_name") or f"Company #{cid}"
            dom_list = all_domains_by_cmp.get(cid, [])
            resolved_domain = (
                selected_domain
                if (selected_domain and selected_domain in dom_list)
                else (
                    dom_list[0]
                    if dom_list
                    else (_safe_str(domain_scope).lower() or "--")
                )
            )
            ret_name, ret_code = cls._resolve_utility_retailer_display(
                r, by_uuid=ret_by_uuid, by_ref=ret_by_ref, company_name=comp_name
            )
            created_dt = r.created_at
            if created_dt is not None:
                dt_aware = created_dt if created_dt.tzinfo else created_dt.replace(tzinfo=timezone.utc)
                dt_ist = dt_aware.astimezone(ist)
                d_str = dt_ist.strftime("%d %b %Y")
                t_str = dt_ist.strftime("%I:%M %p")
            else:
                d_str, t_str = "--", "--"

            ser["s_no"] = offset + idx + 1
            ser["company_name"] = comp_name
            ser["company_code"] = cmeta.get("company_code") or ""
            ser["domain_name"] = resolved_domain
            ser["retailer_name"] = ret_name
            ser["retailer_code"] = ret_code
            ser["category_code"] = cat_by_ref.get(r.category_ref_id, "UTILITY")
            ser["date"] = d_str
            ser["time"] = t_str
            ser["date_time"] = f"{d_str} {t_str}" if d_str != "--" else "--"
            items.append(ser)

        # 3. Scoped filter options (Company -> Domain -> Retailer isolation)
        filter_options: Dict[str, Any] = {}
        if include_filter_options:
            cat_opts = [
                {
                    "value": code,
                    "label": meta["category_name"],
                    "category_code": code,
                    "category_name": meta["category_name"],
                }
                for code, meta in CATEGORY_METADATA.items()
            ]
            biller_stmt = select(
                BbpsBillerMasterModel.biller_id,
                BbpsBillerMasterModel.biller_name,
                BbpsBillerMasterModel.category_ref_id,
            ).where(BbpsBillerMasterModel.is_active == True)
            biller_cmp_scope = target_cmp_ids[0] if (target_cmp_ids and len(target_cmp_ids) == 1 and target_cmp_ids[0] > 0) else (caller_cmp_ref_id or company_ref_id)
            if biller_cmp_scope:
                biller_stmt = biller_stmt.where(BbpsBillerMasterModel.company_ref_id == biller_cmp_scope)
            if category_code and category_code.strip().upper() != "ALL":
                matched_cat_ref = next((ref for ref, code in cat_by_ref.items() if code == category_code.strip().upper()), None)
                if matched_cat_ref:
                    biller_stmt = biller_stmt.where(BbpsBillerMasterModel.category_ref_id == matched_cat_ref)
            biller_rows = (await db.execute(biller_stmt.order_by(BbpsBillerMasterModel.biller_name))).all()
            seen_b: set[str] = set()
            biller_opts: List[Dict[str, Any]] = []
            for br in biller_rows:
                if br.biller_id not in seen_b:
                    seen_b.add(br.biller_id)
                    biller_opts.append({
                        "value": br.biller_id,
                        "label": f"{br.biller_name} ({br.biller_id})",
                        "biller_name": br.biller_name,
                        "category_code": cat_by_ref.get(br.category_ref_id, "UTILITY"),
                    })

            filter_options = {
                "categories": cat_opts,
                "billers": biller_opts,
                "statuses": [
                    {"value": "SUCCESS", "label": "Success"},
                    {"value": "PENDING", "label": "Pending"},
                    {"value": "FAILED", "label": "Failed"},
                    {"value": "REVERSED", "label": "Reversed"},
                ],
            }

            if is_admin:
                company_opts = [
                    {
                        "value": str(cid),
                        "label": f"{meta['company_name']} ({meta['company_code']})" if meta.get("company_code") else meta["company_name"],
                        "company_name": meta["company_name"],
                        "company_code": meta.get("company_code") or "",
                        "domains": all_domains_by_cmp.get(cid, []),
                    }
                    for cid, meta in sorted(all_comp_meta.items())
                ]

                dom_scope_cids = (
                    [int(company_ref_id)]
                    if company_ref_id is not None and int(company_ref_id) > 0
                    else list(all_comp_meta.keys())
                )
                domain_opts: List[Dict[str, Any]] = []
                seen_doms: set[str] = set()
                for cid in dom_scope_cids:
                    for dom in all_domains_by_cmp.get(cid, []):
                        if dom not in seen_doms:
                            seen_doms.add(dom)
                            domain_opts.append({
                                "value": dom,
                                "label": dom,
                                "company_ref_id": cid,
                            })

                # Strictly scope retailers dropdown to selected company_ref_id + domain_filter
                ret_opt_stmt = select(RetailerModel).where(RetailerModel.is_deleted == False)
                if target_cmp_ids is not None:
                    if len(target_cmp_ids) == 1:
                        ret_opt_stmt = ret_opt_stmt.where(RetailerModel.company_ref_id == target_cmp_ids[0])
                    elif len(target_cmp_ids) > 1:
                        ret_opt_stmt = ret_opt_stmt.where(RetailerModel.company_ref_id.in_(target_cmp_ids))
                    else:
                        ret_opt_stmt = ret_opt_stmt.where(RetailerModel.company_ref_id == -1)
                ret_opt_rows = (await db.execute(ret_opt_stmt.order_by(RetailerModel.retailer_ref_id))).scalars().all()
                ret_opts: List[Dict[str, Any]] = []
                seen_ret_ids: set[int] = set()
                for rr in ret_opt_rows:
                    if rr.retailer_ref_id is None:
                        continue
                    rid = int(rr.retailer_ref_id)
                    if rid in seen_ret_ids:
                        continue
                    seen_ret_ids.add(rid)
                    rcid = int(rr.company_ref_id or 0)
                    cname = all_comp_meta.get(rcid, {}).get("company_name", "")
                    rname = _safe_str(getattr(rr, "store_name", None)) or _safe_str(getattr(rr, "owner_name", None)) or _safe_str(getattr(rr, "legal_name", None)) or f"Retailer #{rid}"
                    if rname.upper() == cname.upper():
                        rname = f"Retailer #{rid}"
                    rcode = _safe_str(getattr(rr, "retailer_code", None)) or f"RET-{rid}"
                    ret_opts.append({
                        "value": str(rid),
                        "label": f"{rname} ({rcode})",
                        "retailer_name": rname,
                        "retailer_code": rcode,
                        "company_ref_id": rcid,
                    })
                ret_opts.sort(key=lambda x: str(x["retailer_name"]).lower())

                filter_options["companies"] = company_opts
                filter_options["domains"] = domain_opts
                filter_options["retailers"] = ret_opts

        total_pages = max(1, (total_records + safe_limit - 1) // safe_limit)
        summary_data = {
            "total_transactions": total_records,
            "successful": succ,
            "failed": fail,
            "pending": pend,
            "reversed": rev,
            "total_bill_amount": float(tot_bill),
            "total_convenience_fee": float(tot_fee),
            "total_gst": float(tot_gst),
            "total_charges": float(tot_chg),
            "total_wallet_debit": float(tot_debit),
        }

        return {
            "count": len(items),
            "summary": summary_data,
            "footer_totals": summary_data,
            "pagination": {
                "page": safe_page,
                "limit": safe_limit,
                "total_records": total_records,
                "total_pages": total_pages,
            },
            "filter_options": filter_options,
            "items": items,
        }

    @classmethod
    async def get_transaction_detail(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: Optional[int],
        order_id: str,
        user_ref_id: Optional[int],
        user_type_ref_id: Optional[int],
        is_admin: bool,
        is_super_admin: bool = False,
        domain_scope: Optional[str] = None,
    ) -> Dict[str, Any]:
        stmt = select(BbpsTransactionModel).where(
            BbpsTransactionModel.order_id == order_id.strip(),
        )
        if company_ref_id is not None:
            stmt = stmt.where(BbpsTransactionModel.company_ref_id == company_ref_id)
        elif not (is_admin and is_super_admin):
            raise PermissionError("Company context is required.")
        if not is_admin:
            if user_ref_id is not None:
                stmt = stmt.where(BbpsTransactionModel.user_ref_id == user_ref_id)
            if user_type_ref_id is not None:
                stmt = stmt.where(BbpsTransactionModel.user_type_ref_id == user_type_ref_id)

        txn = (await db.execute(stmt)).scalars().first()
        if not txn:
            raise LookupError("Utility transaction not found.")

        cid = int(txn.company_ref_id)
        comp_meta, domains_by_cmp = await cls._load_company_domain_metadata(db, [cid])
        cmeta = comp_meta.get(cid, {})
        comp_name = cmeta.get("company_name") or f"Company #{cid}"
        dom_list = domains_by_cmp.get(cid, [])
        ret_by_uuid, ret_by_ref = await cls._build_utility_retailer_lookup(db, [txn], allowed_cmp_ids=[cid])
        ret_name, ret_code = cls._resolve_utility_retailer_display(
            txn, by_uuid=ret_by_uuid, by_ref=ret_by_ref, company_name=comp_name
        )
        cat_row = (
            await db.execute(
                select(BbpsCategoryModel).where(BbpsCategoryModel.category_ref_id == txn.category_ref_id)
                if hasattr(BbpsCategoryModel, "category_ref_id")
                else select(BbpsCategoryModel).where(BbpsCategoryModel.bbps_categories_ref_id == txn.category_ref_id)
            )
        ).scalars().first()

        fetches = (
            await db.execute(
                select(BbpsBillFetchHistoryModel).where(
                    BbpsBillFetchHistoryModel.bbps_transactions_ref_id == txn.bbps_transactions_ref_id
                )
            )
        ).scalars().all()
        pays = (
            await db.execute(
                select(BbpsPaymentRequestHistoryModel).where(
                    BbpsPaymentRequestHistoryModel.bbps_transactions_ref_id == txn.bbps_transactions_ref_id
                )
            )
        ).scalars().all()
        checks = (
            await db.execute(
                select(BbpsStatusCheckHistoryModel).where(
                    BbpsStatusCheckHistoryModel.bbps_transactions_ref_id == txn.bbps_transactions_ref_id
                )
            )
        ).scalars().all()

        out = cls.serialize_transaction(txn)
        out["company_name"] = comp_name
        out["company_code"] = cmeta.get("company_code") or ""
        out["domain_name"] = dom_list[0] if dom_list else (_safe_str(domain_scope).lower() or "--")
        out["retailer_name"] = ret_name
        out["retailer_code"] = ret_code
        out["category_code"] = cat_row.category_code if cat_row else "UTILITY"
        out["fetch_history"] = [
            {"fetch_ref_id": f.fetch_ref_id, "request": f.request_payload, "response": f.response_payload, "created_at": f.created_at.isoformat() if f.created_at else None}
            for f in fetches
        ]
        out["payment_history"] = [
            {"vendor_txn_id": p.vendor_txn_id, "status_code": p.status_code, "request": p.request_payload, "response": p.response_payload, "created_at": p.created_at.isoformat() if p.created_at else None}
            for p in pays
        ]
        out["status_checks"] = [
            {"checked_status": c.checked_status, "response": c.response_payload, "created_at": c.created_at.isoformat() if c.created_at else None}
            for c in checks
        ]
        return out

    @classmethod
    def serialize_transaction(
        cls, t: BbpsTransactionModel, *, is_idempotent: bool = False
    ) -> Dict[str, Any]:
        base = BbpsUnifiedService.serialize_transaction(t)
        snap = t.mdr_config_snapshot or {}
        return {
            **base,
            "commission_amount": float(snap.get("commission_amount") or 0.0),
            "late_charges": float(snap.get("late_charges") or 0.0),
            "payment_flow": snap.get("payment_flow") or "FETCH_AND_PAY",
            "bill_fetched_from_provider": bool(snap.get("bill_fetched_from_provider", True)),
            "request_params_masked": snap.get("request_params_masked") or {},
            "additional_info": snap.get("bill_additional_info") or {},
            "is_idempotent": is_idempotent,
        }

    @classmethod
    def export_report_bytes(
        cls, *, rows: List[Dict[str, Any]], fmt: str = "csv", is_admin: bool = True
    ) -> Tuple[bytes, str, str]:
        headers = (
            ["Transaction Date", "Transaction ID"]
            + (["Company", "Domain", "Retailer Name", "Retailer Reference"] if is_admin else [])
            + [
                "Service Category",
                "Biller Name",
                "Customer Reference",
                "Bill Reference",
                "Bill Date",
                "Due Date",
                "Bill Amount",
                "Convenience Fee",
                "GST",
                "Total Wallet Debit",
                "Commission",
                "Provider Reference",
                "Transaction Status",
                "Wallet Debit Status",
            ]
        )
        matrix = [
            (
                [r.get("date_time") or r.get("created_at") or "", r.get("order_id") or ""]
                + (
                    [
                        r.get("company_name") or f"Company #{r.get('company_ref_id')}",
                        r.get("domain_name") or "--",
                        r.get("retailer_name") or f"Retailer #{r.get('user_ref_id')}",
                        r.get("retailer_code") or f"RET-{r.get('user_ref_id')}",
                    ]
                    if is_admin
                    else []
                )
                + [
                    r.get("category_name") or "",
                    r.get("biller_name") or "",
                    r.get("masked_identifier") or "",
                    r.get("bill_number") or "",
                    r.get("bill_date") or "",
                    r.get("due_date") or "",
                    r.get("bill_amount") or 0,
                    r.get("service_charge") or 0,
                    r.get("gst_amount") or 0,
                    r.get("total_debit") if r.get("wallet_debit_status") == "SUCCESS" else (r.get("total_debit") or 0),
                    r.get("commission_amount") or 0,
                    r.get("bbps_operator_id") or r.get("bbps_txn_id") or "",
                    "REVERSED" if r.get("reversal_status") == "REVERSED" else (r.get("bbps_status") or ""),
                    r.get("wallet_debit_status") or "",
                ]
            )
            for r in rows
        ]

        if fmt.lower() == "xlsx":
            wb = Workbook()
            ws = wb.active
            ws.title = "Utility Bill Report"
            ws.append(headers)
            fill = PatternFill("solid", fgColor="1E293B")
            font = Font(bold=True, color="FFFFFF")
            for cell in ws[1]:
                cell.fill = fill
                cell.font = font
            for line in matrix:
                ws.append(line)
            out = io.BytesIO()
            wb.save(out)
            return (
                out.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "utility_bill_report.xlsx",
            )

        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(headers)
        w.writerows(matrix)
        return (
            buf.getvalue().encode("utf-8-sig"),
            "text/csv; charset=utf-8",
            "utility_bill_report.csv",
        )
