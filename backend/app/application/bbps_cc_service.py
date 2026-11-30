"""
Near4You Credit Card Bill Payment (BBPS) Service.
Implements the mandatory 6-step transaction sequence + definitive-failure reversal
using the existing WalletBalanceAdjustmentService (public.wallet_balance_update SP)
and dynamic vendor routing (EarthlyPath or any active Admin-configured vendor).
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import and_, delete, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.wallet_balance_service import (
    WalletAdjustmentDTO,
    WalletBalanceAdjustmentService,
)
from app.infrastructure.db.bbps_cc_models import (
    BbpsCcBillerCacheModel,
    BbpsCcServiceConfigModel,
    BbpsCcTransactionModel,
    BbpsVendorConfigModel,
    DEFAULT_TENANT_ID,
    NEAR4YOU_COMPANY_REF_ID,
)

logger = logging.getLogger("bbps_cc_service")


def _d2(val: Any) -> Decimal:
    return Decimal(str(val or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def mask_card_number(card_no: str) -> str:
    digits = "".join(ch for ch in (card_no or "") if ch.isdigit())
    if len(digits) <= 4:
        return "XXXX"
    return f"{'X' * (len(digits) - 4)}{digits[-4:]}"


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


class BbpsCcService:
    _tables_ready: bool = False

    @classmethod
    async def ensure_tables(cls, db: AsyncSession) -> None:
        if cls._tables_ready:
            return
        try:
            conn = await db.connection()
            await conn.run_sync(
                lambda sc: (
                    BbpsVendorConfigModel.__table__.create(sc, checkfirst=True),
                    BbpsCcServiceConfigModel.__table__.create(sc, checkfirst=True),
                    BbpsCcBillerCacheModel.__table__.create(sc, checkfirst=True),
                    BbpsCcTransactionModel.__table__.create(sc, checkfirst=True),
                )
            )
            await db.commit()
        except Exception as exc:
            await db.rollback()
            logger.warning(f"[BbpsCcService] ensure_tables note: {exc}")
        cls._tables_ready = True

    # ------------------------------------------------------------------
    # Dynamic Vendor & Charge Configuration (Near4You Admin Only)
    # ------------------------------------------------------------------

    @classmethod
    async def get_service_config(cls, db: AsyncSession) -> Optional[BbpsCcServiceConfigModel]:
        await cls.ensure_tables(db)
        return (
            await db.execute(
                select(BbpsCcServiceConfigModel).where(
                    BbpsCcServiceConfigModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID
                )
            )
        ).scalars().first()

    @classmethod
    async def save_service_config(
        cls,
        db: AsyncSession,
        is_enabled: bool,
        active_vendor_code: Optional[str],
        mdr_percent: float,
        fixed_charge: float,
        gst_percent: float,
        calc_method: str,
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        cfg = await cls.get_service_config(db)
        clean_vendor = active_vendor_code.strip().upper() if active_vendor_code else None
        if cfg:
            cfg.is_enabled = bool(is_enabled)
            cfg.active_vendor_code = clean_vendor
            cfg.mdr_percent = float(_d2(mdr_percent))
            cfg.fixed_charge = float(_d2(fixed_charge))
            cfg.gst_percent = float(_d2(gst_percent))
            cfg.calc_method = calc_method or "PERCENT_PLUS_FIXED"
            cfg.updated_by = actor_email
        else:
            cfg = BbpsCcServiceConfigModel(
                company_ref_id=NEAR4YOU_COMPANY_REF_ID,
                is_enabled=bool(is_enabled),
                active_vendor_code=clean_vendor,
                mdr_percent=float(_d2(mdr_percent)),
                fixed_charge=float(_d2(fixed_charge)),
                gst_percent=float(_d2(gst_percent)),
                calc_method=calc_method or "PERCENT_PLUS_FIXED",
                updated_by=actor_email,
            )
            db.add(cfg)
        await db.commit()
        await db.refresh(cfg)
        return cls.serialize_service_config(cfg)

    @staticmethod
    def serialize_service_config(cfg: Optional[BbpsCcServiceConfigModel]) -> Dict[str, Any]:
        if not cfg:
            return {
                "company_ref_id": NEAR4YOU_COMPANY_REF_ID,
                "is_enabled": True,
                "active_vendor_code": None,
                "mdr_percent": 0.0,
                "fixed_charge": 0.0,
                "gst_percent": 18.0,
                "calc_method": "PERCENT_PLUS_FIXED",
                "updated_by": None,
                "updated_at": None,
            }
        return {
            "bbps_cc_config_ref_id": cfg.bbps_cc_config_ref_id,
            "company_ref_id": cfg.company_ref_id,
            "is_enabled": cfg.is_enabled,
            "active_vendor_code": cfg.active_vendor_code,
            "mdr_percent": float(cfg.mdr_percent),
            "fixed_charge": float(cfg.fixed_charge),
            "gst_percent": float(cfg.gst_percent),
            "calc_method": cfg.calc_method,
            "updated_by": cfg.updated_by,
            "updated_at": cfg.updated_at.isoformat() if cfg.updated_at else None,
        }

    @classmethod
    async def list_vendors(cls, db: AsyncSession) -> List[Dict[str, Any]]:
        await cls.ensure_tables(db)
        rows = (
            await db.execute(
                select(BbpsVendorConfigModel)
                .where(BbpsVendorConfigModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID)
                .order_by(BbpsVendorConfigModel.priority.asc(), BbpsVendorConfigModel.bbps_vendor_ref_id.asc())
            )
        ).scalars().all()
        return [
            {
                "bbps_vendor_ref_id": v.bbps_vendor_ref_id,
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
        vendor_code: str,
        vendor_name: str,
        base_url: str,
        authorised_key: Optional[str],
        token_key: Optional[str],
        priority: int,
        is_active: bool,
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        code = vendor_code.strip().upper()
        existing = (
            await db.execute(
                select(BbpsVendorConfigModel).where(
                    BbpsVendorConfigModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
                    BbpsVendorConfigModel.vendor_code == code,
                )
            )
        ).scalars().first()
        if existing:
            existing.vendor_name = vendor_name.strip()
            existing.base_url = base_url.strip().rstrip("/")
            if authorised_key and authorised_key.strip():
                existing.authorised_key = authorised_key.strip()
            if token_key and token_key.strip():
                existing.token_key = token_key.strip()
            existing.priority = int(priority or 1)
            existing.is_active = bool(is_active)
            existing.updated_by = actor_email
            row = existing
        else:
            if not authorised_key or not token_key:
                raise ValueError("AuthorisedKey and tokenKey are required when adding a new BBPS vendor.")
            row = BbpsVendorConfigModel(
                company_ref_id=NEAR4YOU_COMPANY_REF_ID,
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
        await db.commit()
        await db.refresh(row)
        return {
            "bbps_vendor_ref_id": row.bbps_vendor_ref_id,
            "vendor_code": row.vendor_code,
            "vendor_name": row.vendor_name,
            "base_url": row.base_url,
            "authorised_key_masked": mask_secret(row.authorised_key),
            "token_key_masked": mask_secret(row.token_key),
            "priority": row.priority,
            "is_active": row.is_active,
        }

    @classmethod
    async def toggle_vendor(cls, db: AsyncSession, vendor_code: str, is_active: bool, actor_email: str) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        code = vendor_code.strip().upper()
        row = (
            await db.execute(
                select(BbpsVendorConfigModel).where(
                    BbpsVendorConfigModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
                    BbpsVendorConfigModel.vendor_code == code,
                )
            )
        ).scalars().first()
        if not row:
            raise LookupError(f"BBPS vendor '{code}' not found.")
        row.is_active = bool(is_active)
        row.updated_by = actor_email
        await db.commit()
        await db.refresh(row)
        return {"vendor_code": row.vendor_code, "is_active": row.is_active}

    @classmethod
    async def resolve_active_vendor(cls, db: AsyncSession) -> BbpsVendorConfigModel:
        """
        Resolves the active BBPS vendor dynamically:
        1. Checks Credit Card service is enabled in bbps_cc_service_config.
        2. Prefers active_vendor_code if configured and active; otherwise picks highest-priority active vendor.
        """
        cfg = await cls.get_service_config(db)
        if cfg and not cfg.is_enabled:
            raise PermissionError("Credit Card Bill Payment service is currently disabled by Near4You Admin.")

        if cfg and cfg.active_vendor_code:
            preferred = (
                await db.execute(
                    select(BbpsVendorConfigModel).where(
                        BbpsVendorConfigModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
                        BbpsVendorConfigModel.vendor_code == cfg.active_vendor_code,
                        BbpsVendorConfigModel.is_active == True,
                    )
                )
            ).scalars().first()
            if preferred:
                return preferred

        fallback = (
            await db.execute(
                select(BbpsVendorConfigModel)
                .where(
                    BbpsVendorConfigModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
                    BbpsVendorConfigModel.is_active == True,
                )
                .order_by(BbpsVendorConfigModel.priority.asc(), BbpsVendorConfigModel.bbps_vendor_ref_id.asc())
            )
        ).scalars().first()
        if not fallback:
            raise RuntimeError("No active BBPS vendor is configured/enabled for Near4You.")
        return fallback

    @classmethod
    async def calculate_charges(cls, db: AsyncSession, bill_amount: Decimal) -> Tuple[Dict[str, Decimal], Dict[str, Any]]:
        cfg = await cls.get_service_config(db)
        bill_d = _d2(bill_amount)
        if not cfg:
            snapshot = {
                "mdr_percent": 0.0,
                "fixed_charge": 0.0,
                "gst_percent": 18.0,
                "calc_method": "PERCENT_PLUS_FIXED",
            }
            return (
                {
                    "bill_amount": bill_d,
                    "service_charge": Decimal("0.00"),
                    "gst_amount": Decimal("0.00"),
                    "total_debit": bill_d,
                },
                snapshot,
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
        total_debit = (bill_d + charge + gst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        snapshot = {
            "mdr_percent": float(pct),
            "fixed_charge": float(fixed),
            "gst_percent": float(gst_pct),
            "calc_method": method,
        }
        return (
            {
                "bill_amount": bill_d,
                "service_charge": charge,
                "gst_amount": gst,
                "total_debit": total_debit,
            },
            snapshot,
        )

    # ------------------------------------------------------------------
    # Dynamic Vendor HTTP Client (EarthlyPath v1.0 contract)
    # ------------------------------------------------------------------

    @classmethod
    async def _post_vendor(
        cls,
        vendor: BbpsVendorConfigModel,
        endpoint: str,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        url = f"{vendor.base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        headers = {
            "AuthorisedKey": vendor.authorised_key,
            "Content-Type": "application/json",
        }
        body = {"tokenKey": vendor.token_key, **payload}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=body, headers=headers)
        try:
            data = resp.json()
        except Exception:
            raise RuntimeError(f"BBPS vendor returned non-JSON response ({resp.status_code}): {resp.text[:300]}")
        return data

    @classmethod
    async def get_vendor_balance(cls, db: AsyncSession) -> Dict[str, Any]:
        vendor = await cls.resolve_active_vendor(db)
        res = await cls._post_vendor(vendor, "/BalanceCheck", {})
        return {
            "vendor_code": vendor.vendor_code,
            "vendor_name": vendor.vendor_name,
            "balance": float((res.get("dataContent") or {}).get("Balance") or 0),
            "raw": res,
        }

    # ------------------------------------------------------------------
    # Step 1a: Get Credit Card Billers (cached daily)
    # ------------------------------------------------------------------

    @classmethod
    async def get_billers(cls, db: AsyncSession, force_refresh: bool = False) -> Dict[str, Any]:
        vendor = await cls.resolve_active_vendor(db)
        cached = (
            await db.execute(
                select(BbpsCcBillerCacheModel)
                .where(
                    BbpsCcBillerCacheModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
                    BbpsCcBillerCacheModel.vendor_code == vendor.vendor_code,
                )
                .order_by(BbpsCcBillerCacheModel.biller_name.asc())
            )
        ).scalars().all()

        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        is_fresh = bool(cached) and all(
            (c.synced_at.replace(tzinfo=timezone.utc) if c.synced_at.tzinfo is None else c.synced_at) >= cutoff
            for c in cached
        )

        if is_fresh and not force_refresh:
            return {
                "vendor_code": vendor.vendor_code,
                "vendor_name": vendor.vendor_name,
                "source": "cache",
                "billers": [
                    {
                        "billerId": c.biller_id,
                        "billerName": c.biller_name,
                        "categoryKey": c.category_key,
                        "categoryName": c.category_name,
                        "icon": c.icon_url,
                    }
                    for c in cached
                ],
            }

        res = await cls._post_vendor(
            vendor,
            "/CCBiller",
            {"requestType": "GETBILLERS", "categoryKey": "C15"},
        )
        if res.get("statusCode") not in ("TXN", "1", "SUCCESS") and str(res.get("status", "")).lower() != "success":
            if cached:
                return {
                    "vendor_code": vendor.vendor_code,
                    "vendor_name": vendor.vendor_name,
                    "source": "stale_cache",
                    "billers": [
                        {
                            "billerId": c.biller_id,
                            "billerName": c.biller_name,
                            "categoryKey": c.category_key,
                            "categoryName": c.category_name,
                            "icon": c.icon_url,
                        }
                        for c in cached
                    ],
                }
            raise RuntimeError(res.get("statusMsg") or "Failed to fetch Credit Card billers from BBPS.")

        items = res.get("dataContent") or []
        await db.execute(
            delete(BbpsCcBillerCacheModel).where(
                BbpsCcBillerCacheModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
                BbpsCcBillerCacheModel.vendor_code == vendor.vendor_code,
            )
        )
        out: List[Dict[str, Any]] = []
        for b in items:
            bid = str(b.get("billerId") or "").strip()
            bname = str(b.get("billerName") or "").strip()
            if not bid or not bname:
                continue
            db.add(
                BbpsCcBillerCacheModel(
                    company_ref_id=NEAR4YOU_COMPANY_REF_ID,
                    vendor_code=vendor.vendor_code,
                    biller_id=bid,
                    biller_name=bname,
                    category_key=str(b.get("categoryKey") or "C15"),
                    category_name=str(b.get("categoryName") or "Credit Card"),
                    icon_url=b.get("icon"),
                    raw_biller_json=b,
                )
            )
            out.append(
                {
                    "billerId": bid,
                    "billerName": bname,
                    "categoryKey": str(b.get("categoryKey") or "C15"),
                    "categoryName": str(b.get("categoryName") or "Credit Card"),
                    "icon": b.get("icon"),
                }
            )
        await db.commit()
        return {
            "vendor_code": vendor.vendor_code,
            "vendor_name": vendor.vendor_name,
            "source": "live",
            "billers": out,
        }

    # ------------------------------------------------------------------
    # Step 1b: Fetch Credit Card Bill (Does NOT auto-pay)
    # ------------------------------------------------------------------

    @classmethod
    async def fetch_bill(
        cls,
        db: AsyncSession,
        retailer_id: uuid.UUID,
        retailer_ref_id: Optional[int],
        retailer_code: Optional[str],
        retailer_name: Optional[str],
        biller_id: str,
        biller_name: Optional[str],
        card_number: str,
        mobile_no: str,
    ) -> Dict[str, Any]:
        vendor = await cls.resolve_active_vendor(db)
        clean_card = "".join(ch for ch in (card_number or "") if ch.isdigit())
        clean_mobile = "".join(ch for ch in (mobile_no or "") if ch.isdigit())
        if len(clean_card) < 12 or len(clean_card) > 19:
            raise ValueError("Enter a valid credit card number (12–19 digits).")
        if len(clean_mobile) != 10:
            raise ValueError("Enter a valid 10-digit mobile number.")

        # Resolve authoritative biller name from cache if omitted
        resolved_biller_name = (biller_name or "").strip()
        if not resolved_biller_name:
            b_row = (
                await db.execute(
                    select(BbpsCcBillerCacheModel).where(
                        BbpsCcBillerCacheModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
                        BbpsCcBillerCacheModel.biller_id == biller_id.strip(),
                    )
                )
            ).scalars().first()
            resolved_biller_name = b_row.biller_name if b_row else biller_id.strip()

        res = await cls._post_vendor(
            vendor,
            "/CCBiller",
            {
                "requestType": "FETCHBILL",
                "categoryKey": "C15",
                "billerId": biller_id.strip(),
                "cardNumber": clean_card,
                "mobileNo": clean_mobile,
            },
        )
        dc = res.get("dataContent") or {}
        if res.get("statusCode") not in ("TXN", "1", "SUCCESS") or not dc or not dc.get("fetchRefId"):
            raise RuntimeError(res.get("statusMsg") or "Unable to fetch credit card bill.")

        bill_amt = _d2(dc.get("billAmount") or dc.get("outstandingAmount") or 0)
        if bill_amt <= 0:
            raise RuntimeError("No payable bill amount returned by BBPS.")

        charges, snapshot = await cls.calculate_charges(db, bill_amt)
        order_id = f"N4YCC{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"

        min_perm = float(_d2(dc.get("minPermissibleAmount") or bill_amt))
        max_perm = float(_d2(dc.get("maxPermissibleAmount") or bill_amt))
        is_variable_amount = max_perm > min_perm and min_perm > 0

        txn = BbpsCcTransactionModel(
            order_id=order_id,
            company_ref_id=NEAR4YOU_COMPANY_REF_ID,
            tenant_id=DEFAULT_TENANT_ID,
            retailer_id=retailer_id,
            retailer_ref_id=retailer_ref_id,
            retailer_code=retailer_code,
            retailer_name=retailer_name,
            vendor_code=vendor.vendor_code,
            service_name="Credit Card Bill Payment",
            biller_id=biller_id.strip(),
            biller_name=resolved_biller_name,
            masked_card_number=mask_card_number(clean_card),
            masked_mobile=mask_mobile(clean_mobile),
            customer_name=(dc.get("customerName") or "").strip() or None,
            fetch_ref_id=str(dc["fetchRefId"]),
            bill_number=str(dc.get("billNumber") or dc["fetchRefId"]),
            bill_date=str(dc.get("billDate")) if dc.get("billDate") else None,
            due_date=str(dc.get("dueDate")) if dc.get("dueDate") else None,
            bill_period=str(dc.get("billPeriod")) if dc.get("billPeriod") else None,
            outstanding_amount=float(_d2(dc.get("outstandingAmount") or bill_amt)),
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
            status_message=res.get("statusMsg") or "Bill fetched successfully",
            fetch_response_json=res,
        )
        db.add(txn)
        await db.commit()
        await db.refresh(txn)

        wallet_bal = await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, retailer_id)
        return {
            **cls.serialize_transaction(txn),
            "is_variable_amount": is_variable_amount,
            "valid_till": dc.get("validTill"),
            "unbilled_amount": float(_d2(dc.get("unbilledAmount") or 0)),
            "available_wallet_balance": float(_d2(wallet_bal)),
            "balance_after_debit": float(_d2(Decimal(str(wallet_bal)) - charges["total_debit"])),
        }

    # ------------------------------------------------------------------
    # Step 3–7: Explicit Confirm -> CR/DR Debit -> BBPS Pay -> Status/Reversal
    # ------------------------------------------------------------------

    @classmethod
    async def confirm_and_pay(
        cls,
        db: AsyncSession,
        retailer_id: uuid.UUID,
        retailer_ref_id: Optional[int],
        retailer_code: Optional[str],
        actor_email: str,
        order_id: str,
        confirmed_amount: Optional[float] = None,
        customer_pan: Optional[str] = None,
        card_number: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        txn = (
            await db.execute(
                select(BbpsCcTransactionModel).where(
                    BbpsCcTransactionModel.order_id == order_id.strip(),
                    BbpsCcTransactionModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
                    BbpsCcTransactionModel.retailer_id == retailer_id,
                )
            )
        ).scalars().first()
        if not txn:
            raise LookupError("Fetched bill transaction not found.")

        # Idempotency & duplicate payment guard
        if txn.bbps_status in ("SUCCESS", "PENDING") or txn.wallet_debit_status == "SUCCESS":
            raise ValueError(
                f"Duplicate payment blocked: order {txn.order_id} is already in '{txn.bbps_status}' state."
            )
        if txn.bbps_status == "FAILED":
            raise ValueError("This bill transaction has already failed. Please fetch the bill again.")

        vendor = await cls.resolve_active_vendor(db)

        # Handle fixed vs variable bill amount strictly per BBPS permissible bounds
        bill_d = _d2(txn.bill_amount)
        if confirmed_amount is not None:
            req_amt = _d2(confirmed_amount)
            min_p = _d2(txn.min_permissible_amount)
            max_p = _d2(txn.max_permissible_amount)
            if req_amt != bill_d:
                if not (max_p > min_p and min_p <= req_amt <= max_p):
                    raise ValueError(
                        f"Amount modification not allowed. Must stay within [{min_p}, {max_p}] or equal fetched bill {bill_d}."
                    )
                bill_d = req_amt

        charges, snapshot = await cls.calculate_charges(db, bill_d)
        txn.bill_amount = float(charges["bill_amount"])
        txn.service_charge = float(charges["service_charge"])
        txn.gst_amount = float(charges["gst_amount"])
        txn.total_debit = float(charges["total_debit"])
        txn.mdr_config_snapshot = snapshot

        # STEP 4: Call existing CR/DR debit service (public.wallet_balance_update SP)
        debit_dto = WalletAdjustmentDTO(
            user_ref_id=retailer_ref_id,
            user_type_ref_id=2,
            retailer_code=retailer_code,
            user_id=str(retailer_id),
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
            company_ref_id=NEAR4YOU_COMPANY_REF_ID,
            narration=f"BBPS Credit Card Bill Pay ({txn.biller_name} {txn.masked_card_number})",
            actor_id=str(retailer_id),
            actor_name=actor_email,
        )
        debit_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, debit_dto)
        if not debit_res.success:
            txn.wallet_debit_status = "FAILED"
            txn.bbps_status = "DEBIT_FAILED"
            txn.status_message = debit_res.error_message or "Insufficient wallet balance or debit failed."
            await db.commit()
            await db.refresh(txn)
            raise ValueError(txn.status_message)

        txn.wallet_debit_txn_id = debit_res.txn_id
        txn.wallet_debit_status = "SUCCESS"
        txn.wallet_balance_before = debit_res.balance_before
        txn.wallet_balance_after = debit_res.balance_after
        await db.commit()

        # STEP 5: Call BBPS Bill Payment API ONLY after confirmed successful debit
        pay_body: Dict[str, Any] = {
            "orderId": txn.order_id,
            "fetchRefId": txn.fetch_ref_id,
            "amount": f"{charges['bill_amount']:.2f}",
            "customerPan": (customer_pan or "").strip(),
        }
        if card_number and card_number.strip():
            pay_body["cardNumber"] = "".join(ch for ch in card_number if ch.isdigit())

        try:
            pay_res = await cls._post_vendor(vendor, "/CCBillPay", pay_body)
        except Exception as exc:
            # Network uncertainty -> mark PENDING and allow status check; do NOT reverse on uncertainty
            txn.bbps_status = "PENDING"
            txn.status_message = f"BBPS request timeout/error ({exc}). Use Status Check to confirm."
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        txn.pay_response_json = pay_res
        status_code = str(pay_res.get("statusCode") or "").upper()
        dc = pay_res.get("dataContent") or {}
        if isinstance(dc, dict):
            txn.bbps_operator_id = dc.get("OperatorId") or txn.bbps_operator_id
            inner_status = str(dc.get("Status") or pay_res.get("status") or "").strip().upper()
        else:
            inner_status = str(pay_res.get("status") or "").strip().upper()

        if status_code == "TUP" or inner_status == "PENDING":
            txn.bbps_status = "PENDING"
            txn.status_message = pay_res.get("statusMsg") or "Payment is pending confirmation from BBPS."
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        if status_code == "TXN" and inner_status in ("SUCCESS", "TXN", ""):
            txn.bbps_status = "SUCCESS"
            txn.status_message = pay_res.get("statusMsg") or "Transaction Successful"
            await db.commit()
            await db.refresh(txn)
            return cls.serialize_transaction(txn)

        # Definitive failure -> STEP 7 exact reversal
        txn.status_message = pay_res.get("statusMsg") or "BBPS Bill Payment Failed"
        await cls._execute_exact_reversal(db, txn, actor_email=actor_email)
        await db.commit()
        await db.refresh(txn)
        return cls.serialize_transaction(txn)

    @classmethod
    async def check_status(
        cls,
        db: AsyncSession,
        order_id: str,
        retailer_id: Optional[uuid.UUID],
        is_admin: bool,
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        stmt = select(BbpsCcTransactionModel).where(
            BbpsCcTransactionModel.order_id == order_id.strip(),
            BbpsCcTransactionModel.company_ref_id == NEAR4YOU_COMPANY_REF_ID,
        )
        if not is_admin and retailer_id is not None:
            stmt = stmt.where(BbpsCcTransactionModel.retailer_id == retailer_id)
        txn = (await db.execute(stmt)).scalars().first()
        if not txn:
            raise LookupError("Transaction not found.")

        vendor = await cls.resolve_active_vendor(db)
        res = await cls._post_vendor(vendor, "/BbpsCheckStatus", {"OrderId": txn.order_id})
        txn.status_response_json = res

        dc = res.get("dataContent")
        if isinstance(dc, dict):
            inner = str(dc.get("status") or res.get("status") or "").strip().upper()
            txn.bbps_operator_id = dc.get("OperatorId") or txn.bbps_operator_id
            txn.bbps_txn_id = dc.get("TransactionId") or txn.bbps_txn_id
        elif isinstance(dc, str):
            inner = dc.strip().upper()
        else:
            inner = str(res.get("status") or "").strip().upper()

        if inner in ("SUCCESS", "COMPLETED"):
            txn.bbps_status = "SUCCESS"
            txn.status_message = res.get("statusMsg") or "Transaction Successful"
        elif inner in ("PENDING", "TUP"):
            txn.bbps_status = "PENDING"
            txn.status_message = res.get("statusMsg") or "Transaction Pending"
        elif inner in ("FAILED", "FAILURE", "ERR"):
            txn.status_message = res.get("statusMsg") or "Transaction Failed"
            await cls._execute_exact_reversal(db, txn, actor_email=actor_email)

        await db.commit()
        await db.refresh(txn)
        return cls.serialize_transaction(txn)

    @classmethod
    async def _execute_exact_reversal(
        cls,
        db: AsyncSession,
        txn: BbpsCcTransactionModel,
        actor_email: str,
    ) -> None:
        """
        Reverses the EXACT originally debited total_debit via existing CR/DR REFUND service.
        Idempotent: never reverses twice or if wallet debit never succeeded.
        """
        if txn.wallet_debit_status != "SUCCESS":
            txn.bbps_status = "FAILED"
            return
        if txn.reversal_status == "REVERSED" and txn.reversal_txn_id:
            txn.bbps_status = "FAILED"
            return

        rev_txn_id = f"REV-{txn.order_id}"
        rev_dto = WalletAdjustmentDTO(
            user_ref_id=txn.retailer_ref_id,
            user_type_ref_id=2,
            retailer_code=txn.retailer_code,
            user_id=str(txn.retailer_id),
            entry_type="CREDIT",
            amount=float(_d2(txn.total_debit)),
            payout_amount=float(_d2(txn.bill_amount)),
            charge_amount=float(_d2(txn.service_charge)),
            gst_amount=float(_d2(txn.gst_amount)),
            service_name="REFUND",
            wallet_type="MAIN",
            user_type="RETAILER",
            txn_id=rev_txn_id,
            ref_id=txn.order_id,
            table_ref_id=str(txn.public_id),
            company_ref_id=NEAR4YOU_COMPANY_REF_ID,
            narration=f"Reversal for failed BBPS CC Bill Pay {txn.order_id}",
            actor_id=str(txn.retailer_id),
            actor_name=actor_email,
        )
        rev_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db, rev_dto)
        txn.bbps_status = "FAILED"
        if rev_res.success:
            txn.reversal_txn_id = rev_res.txn_id
            txn.reversal_status = "REVERSED"
            txn.reversal_amount = float(_d2(txn.total_debit))
        else:
            txn.reversal_status = "FAILED"

    @staticmethod
    def serialize_transaction(t: BbpsCcTransactionModel) -> Dict[str, Any]:
        return {
            "bbps_cc_txn_ref_id": t.bbps_cc_txn_ref_id,
            "public_id": str(t.public_id),
            "order_id": t.order_id,
            "company_ref_id": t.company_ref_id,
            "retailer_ref_id": t.retailer_ref_id,
            "retailer_code": t.retailer_code,
            "retailer_name": t.retailer_name,
            "vendor_code": t.vendor_code,
            "service_name": t.service_name,
            "biller_id": t.biller_id,
            "biller_name": t.biller_name,
            "masked_card_number": t.masked_card_number,
            "masked_mobile": t.masked_mobile,
            "customer_name": t.customer_name,
            "fetch_ref_id": t.fetch_ref_id,
            "bill_number": t.bill_number,
            "bill_date": t.bill_date,
            "due_date": t.due_date,
            "bill_period": t.bill_period,
            "outstanding_amount": float(t.outstanding_amount),
            "min_amount_due": float(t.min_amount_due),
            "min_permissible_amount": float(t.min_permissible_amount),
            "max_permissible_amount": float(t.max_permissible_amount),
            "bill_amount": float(t.bill_amount),
            "service_charge": float(t.service_charge),
            "gst_amount": float(t.gst_amount),
            "total_debit": float(t.total_debit),
            "mdr_config_snapshot": t.mdr_config_snapshot,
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
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        }


bbps_cc_service = BbpsCcService()
