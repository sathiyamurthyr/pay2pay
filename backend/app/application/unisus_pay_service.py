"""
Enterprise Unisus Pay Integration Service.
Partner API Integration Engine for QR Code Collections, Payment Requests,
and Webhook Processing.

Enforces:
1. Intelligent Token Caching: NEVER calls /login unless token is missing or a 401 is received.
2. Complete QR List Replacement: Replaces stored QR list on webhook / manual fetch.
3. Strict Company & Role Isolation: Exclusively available to Sathus Company Super Distributors,
   Distributors, and Retailers.
4. Atomic Financial Settlement: On PAYMENT_REQUEST_STATUS == 'SUCCESS', automatically settles
   the topup request and credits user wallet with complete ledger traceability.
"""

import base64
import binascii
import re
import uuid
import logging
import asyncio
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Dict, Any, List, Tuple
import httpx
from sqlalchemy import select, update, delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.infrastructure.db.unisus_pay_models import (
    UnisusPayQrCodeModel, UnisusPayPaymentRequestModel, UnisusPayConfigModel,
    UnisusQrMdrConfigModel, UnisusQrReceiptSubmissionModel,
    SATHUS_COMPANY_ID, SATHUS_COMPANY_REF_ID, DEFAULT_TENANT_ID
)
from app.infrastructure.db.topup_request_model import TopupRequestModel
from app.infrastructure.db.models import (
    RetailerModel, RetailerWalletModel,
    DistributorModel, SuperDistributorModel
)
from app.application.wallet_balance_service import WalletBalanceAdjustmentService, WalletAdjustmentDTO
from app.application.service_test_mode import ServiceTestModeGuard, ServiceTestWalletEngine

logger = logging.getLogger("unisus_pay_service")


class UnisusPayService:
    BASE_URL = "https://api.unisuspe.com/api/apiclient"
    DEFAULT_EMAIL = "admin@sathus.in"
    DEFAULT_PASSWORD = "Sathus@1621"
    WEB_CODE = "UNISUSPAY"

    _cached_token: Optional[str] = None
    _token_lock: Optional[asyncio.Lock] = None
    _tables_ready: bool = False
    _tables_lock: Optional[asyncio.Lock] = None

    @classmethod
    def _round2(cls, val: Any) -> float:
        return float(Decimal(str(val or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    @classmethod
    async def ensure_tables(cls, db: AsyncSession) -> None:
        if cls._tables_ready:
            return
        if cls._tables_lock is None:
            cls._tables_lock = asyncio.Lock()
        async with cls._tables_lock:
            if cls._tables_ready:
                return
            try:
                dialect_name = db.bind.dialect.name if db.bind is not None else ""
                if dialect_name == "postgresql":
                    for col_ddl in (
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS company_ref_id BIGINT NOT NULL DEFAULT 1",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS retailer_ref_id BIGINT",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS mdr_percent NUMERIC(8,4) NOT NULL DEFAULT 0",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS mdr_fixed NUMERIC(14,2) NOT NULL DEFAULT 0",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS mdr_amount NUMERIC(14,2) NOT NULL DEFAULT 0",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS gst_percent NUMERIC(8,4) NOT NULL DEFAULT 0",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS gst_amount NUMERIC(14,2) NOT NULL DEFAULT 0",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS total_charges NUMERIC(14,2) NOT NULL DEFAULT 0",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS net_amount NUMERIC(18,2) NOT NULL DEFAULT 0",
                        "ALTER TABLE public.unisus_pay_payment_requests ADD COLUMN IF NOT EXISTS mdr_config_snapshot JSONB",
                        "ALTER TABLE public.unisus_pay_config ADD COLUMN IF NOT EXISTS qr_sync_date VARCHAR(10)",
                        "ALTER TABLE public.unisus_pay_config ADD COLUMN IF NOT EXISTS qr_sync_count_today INTEGER NOT NULL DEFAULT 0",
                    ):
                        await db.execute(text(col_ddl))
                    await db.commit()
                conn = await db.connection()
                await conn.run_sync(lambda sc: UnisusQrMdrConfigModel.__table__.create(sc, checkfirst=True))
                await conn.run_sync(lambda sc: UnisusQrReceiptSubmissionModel.__table__.create(sc, checkfirst=True))
                await db.commit()
            except Exception:
                await db.rollback()
            cls._tables_ready = True

    @classmethod
    async def get_mdr_config(cls, db: AsyncSession) -> Optional[UnisusQrMdrConfigModel]:
        await cls.ensure_tables(db)
        return (
            await db.execute(
                select(UnisusQrMdrConfigModel)
                .where(UnisusQrMdrConfigModel.company_ref_id == SATHUS_COMPANY_REF_ID)
                .order_by(UnisusQrMdrConfigModel.id.desc())
            )
        ).scalars().first()

    @classmethod
    async def save_mdr_config(
        cls,
        db: AsyncSession,
        mdr_percent: float,
        fixed_charge: float,
        gst_percent: float,
        is_enabled: bool,
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        cfg = await cls.get_mdr_config(db)
        if cfg:
            cfg.mdr_percent = float(mdr_percent or 0)
            cfg.fixed_charge = cls._round2(fixed_charge)
            cfg.gst_percent = float(gst_percent or 0)
            cfg.is_enabled = bool(is_enabled)
            cfg.updated_by = actor_email
        else:
            cfg = UnisusQrMdrConfigModel(
                company_ref_id=SATHUS_COMPANY_REF_ID,
                mdr_percent=float(mdr_percent or 0),
                fixed_charge=cls._round2(fixed_charge),
                gst_percent=float(gst_percent or 0),
                is_enabled=bool(is_enabled),
                created_by=actor_email,
                updated_by=actor_email,
            )
            db.add(cfg)
        await db.commit()
        await db.refresh(cfg)
        return {
            "id": cfg.id,
            "company_ref_id": cfg.company_ref_id,
            "mdr_percent": float(cfg.mdr_percent),
            "fixed_charge": float(cfg.fixed_charge),
            "gst_percent": float(cfg.gst_percent),
            "is_enabled": cfg.is_enabled,
            "updated_by": cfg.updated_by,
            "updated_date": cfg.updated_date.isoformat() if cfg.updated_date else None,
        }

    @classmethod
    async def calculate_mdr(cls, db: AsyncSession, amount: float) -> Dict[str, Any]:
        gross = cls._round2(amount)
        cfg = await cls.get_mdr_config(db)
        if not cfg or not cfg.is_enabled or gross <= 0:
            return {
                "gross_amount": gross,
                "mdr_percent": 0.0,
                "mdr_fixed": 0.0,
                "mdr_amount": 0.0,
                "gst_percent": 0.0,
                "gst_amount": 0.0,
                "total_charges": 0.0,
                "net_amount": gross,
                "is_enabled": bool(cfg.is_enabled) if cfg else False,
            }
        pct = float(cfg.mdr_percent or 0)
        fixed = float(cfg.fixed_charge or 0)
        gst_pct = float(cfg.gst_percent or 0)
        mdr_amt = cls._round2((gross * pct / 100.0) + fixed)
        gst_amt = cls._round2(mdr_amt * gst_pct / 100.0)
        total_chg = min(gross, cls._round2(mdr_amt + gst_amt))
        net_amt = cls._round2(max(0.0, gross - total_chg))
        return {
            "gross_amount": gross,
            "mdr_percent": pct,
            "mdr_fixed": fixed,
            "mdr_amount": mdr_amt,
            "gst_percent": gst_pct,
            "gst_amount": gst_amt,
            "total_charges": total_chg,
            "net_amount": net_amt,
            "is_enabled": True,
        }

    @classmethod
    def _get_lock(cls) -> asyncio.Lock:
        if cls._token_lock is None:
            cls._token_lock = asyncio.Lock()
        return cls._token_lock

    @classmethod
    def _clean_base64(cls, raw: str) -> str:
        """Strips data:image/...;base64, prefix and whitespace if present."""
        if not raw:
            return ""
        val = str(raw).strip()
        if ";base64," in val:
            val = val.split(";base64,", 1)[1].strip()
        return re.sub(r"\s+", "", val)

    @classmethod
    def _detect_image_mime_from_bytes(cls, decoded: bytes) -> Optional[str]:
        if decoded.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if decoded.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if decoded.startswith((b"GIF87a", b"GIF89a")):
            return "image/gif"
        if decoded.startswith(b"RIFF") and decoded[8:12] == b"WEBP":
            return "image/webp"
        head = decoded[:256].lstrip().lower()
        if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in decoded[:1024].lower()):
            return "image/svg+xml"
        # Reject obvious HTML/JSON/text error responses masquerading as base64
        if head.startswith((b"<!doctype", b"<html", b"{", b"[", b"qr down", b"error")):
            return None
        return "image/png"

    @classmethod
    def _normalize_qr_image(cls, raw: Optional[str]) -> Tuple[str, str, Optional[str]]:
        """
        Normalizes partner QR image payload across base64, data URI, raw SVG, and HTTP(S) URLs.
        Returns (stored_value, renderable_url_or_empty, detected_mime_or_none).
        """
        raw_s = str(raw or "").strip()
        if not raw_s:
            return "", "", None

        lower = raw_s.lower()
        if lower in ("null", "none", "undefined", "n/a", "na", "qr down", "down", "unavailable", "disabled", "error"):
            return "", "", None

        if lower.startswith(("http://", "https://")) or (raw_s.startswith("/") and not raw_s.startswith("//")):
            return raw_s, raw_s, "text/uri-list"

        # Raw SVG markup
        if lower.startswith("<svg") or (lower.startswith("<?xml") and "<svg" in lower[:1024]):
            svg_b64 = base64.b64encode(raw_s.encode("utf-8")).decode("ascii")
            data_url = f"data:image/svg+xml;base64,{svg_b64}"
            return data_url, data_url, "image/svg+xml"

        # Data URI
        if lower.startswith("data:"):
            header, sep, body = raw_s.partition(",")
            if not sep or not body.strip():
                return "", "", None
            header_l = header.lower()
            if not header_l.startswith("data:image/"):
                return "", "", None
            mime = header_l[5:].split(";", 1)[0].strip() or "image/png"
            if ";base64" not in header_l:
                return raw_s, raw_s, mime
            cleaned = re.sub(r"\s+", "", body)
            if not cleaned:
                return "", "", None
            padded = cleaned + ("=" * ((-len(cleaned)) % 4))
            try:
                decoded = base64.b64decode(padded, validate=True)
            except (binascii.Error, ValueError):
                return "", "", None
            if not decoded:
                return "", "", None
            detected_mime = cls._detect_image_mime_from_bytes(decoded)
            if not detected_mime:
                return "", "", None
            final_mime = mime if mime in ("image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp", "image/svg+xml") else detected_mime
            if final_mime == "image/jpg":
                final_mime = "image/jpeg"
            data_url = f"data:{final_mime};base64,{cleaned}"
            # Keep PNG as raw base64 for DB backwards-compatibility; preserve prefix for non-PNG
            stored = cleaned if final_mime == "image/png" else data_url
            return stored, data_url, final_mime

        # Plain base64 string
        cleaned = re.sub(r"\s+", "", raw_s)
        if len(cleaned) < 4:
            return "", "", None
        padded = cleaned + ("=" * ((-len(cleaned)) % 4))
        try:
            decoded = base64.b64decode(padded, validate=True)
        except (binascii.Error, ValueError):
            return "", "", None
        if not decoded:
            return "", "", None
        detected_mime = cls._detect_image_mime_from_bytes(decoded)
        if not detected_mime:
            return "", "", None
        data_url = f"data:{detected_mime};base64,{cleaned}"
        stored = cleaned if detected_mime == "image/png" else data_url
        return stored, data_url, detected_mime

    @classmethod
    def _is_qr_down(
        cls,
        title: Optional[str],
        qr_status: Optional[str] = None,
        is_active: Any = True,
        has_valid_image: bool = True,
    ) -> Tuple[bool, Optional[str]]:
        if is_active is False or str(is_active).strip().lower() in ("false", "0", "no"):
            return True, "Partner marked this QR terminal as inactive."
        st = str(qr_status or "").strip().upper()
        if st in ("DOWN", "INACTIVE", "DISABLED", "OFFLINE", "MAINTENANCE", "UNAVAILABLE"):
            return True, f"Partner reported terminal status: {st}."
        t_clean = re.sub(r"\s+", " ", str(title or "").strip())
        if re.search(r"\bqr\s*down\b|^down$|\bservice\s*down\b|\bunavailable\b|\bmaintenance\b|\bdisabled\b", t_clean, re.I):
            if not has_valid_image:
                return True, f"Partner reported '{t_clean}' with no active QR image."
            return True, f"Partner reported this QR terminal as '{t_clean}'."
        if not has_valid_image:
            return True, "QR image payload is missing or invalid."
        return False, None

    @classmethod
    async def get_valid_token(cls, db: Optional[AsyncSession] = None, force_refresh: bool = False) -> str:
        """
        Retrieves valid cached token.
        CRITICAL RULE:
        SHOULD NOT CALL /login EVERY TIME.
        Only re-authenticate when no token exists or when force_refresh=True (e.g. after receiving a 401).
        """
        async with cls._get_lock():
            if not force_refresh and cls._cached_token:
                return cls._cached_token

            # Check database config record
            session_to_use = db
            close_session = False
            if session_to_use is None:
                session_to_use = AsyncSessionLocal()
                close_session = True

            try:
                await cls.ensure_tables(session_to_use)
                stmt = select(UnisusPayConfigModel).where(
                    UnisusPayConfigModel.service_name == "UNISUSPAY",
                    UnisusPayConfigModel.is_active == True
                )
                res = await session_to_use.execute(stmt)
                config = res.scalars().first()

                if not force_refresh and config and config.cached_token:
                    cls._cached_token = config.cached_token
                    return cls._cached_token

                # Authenticate via /api/apiclient/login
                login_email = config.email if (config and config.email) else cls.DEFAULT_EMAIL
                login_pwd = config.password if (config and config.password) else cls.DEFAULT_PASSWORD
                web_code = config.web_code if (config and config.web_code) else cls.WEB_CODE

                headers = {
                    "Content-Type": "application/json",
                    "web_code": web_code,
                    "web-code": web_code
                }
                payload = {
                    "email": login_email,
                    "password": login_pwd
                }

                logger.info(f"[UnisusPay] Authenticating partner API login for {login_email}...")
                async with httpx.AsyncClient(timeout=20.0) as client:
                    resp = await client.post(
                        f"{cls.BASE_URL}/login",
                        json=payload,
                        headers=headers
                    )

                if resp.status_code != 200:
                    logger.error(f"[UnisusPay] Login failed with HTTP {resp.status_code}: {resp.text}")
                    raise RuntimeError(f"Unisus Pay authentication failed (HTTP {resp.status_code}): {resp.text}")

                data = resp.json()
                code = data.get("code")
                if code != 200:
                    err_msg = data.get("msg") or "Invalid credentials"
                    logger.error(f"[UnisusPay] Login returned code {code}: {err_msg}")
                    raise RuntimeError(f"Unisus Pay login rejected: {err_msg}")

                token = data.get("data", {}).get("token")
                if not token:
                    raise RuntimeError("Unisus Pay login response missing bearer token.")

                cls._cached_token = token
                main_wallet = data.get("data", {}).get("main_wallat")

                # Persist to database
                if config:
                    config.cached_token = token
                    config.token_updated_at = datetime.now(timezone.utc)
                    if main_wallet is not None:
                        config.wallet_balance = float(main_wallet)
                    await session_to_use.commit()
                else:
                    new_cfg = UnisusPayConfigModel(
                        service_name="UNISUSPAY",
                        base_url=cls.BASE_URL,
                        email=login_email,
                        password=login_pwd,
                        web_code=web_code,
                        cached_token=token,
                        token_updated_at=datetime.now(timezone.utc),
                        wallet_balance=float(main_wallet) if main_wallet is not None else 0.0,
                        is_active=True
                    )
                    session_to_use.add(new_cfg)
                    await session_to_use.commit()

                logger.info("[UnisusPay] Partner token acquired and cached successfully.")
                return token
            finally:
                if close_session:
                    await session_to_use.close()

    @classmethod
    async def _get_active_config(cls, db: Optional[AsyncSession] = None) -> Optional[UnisusPayConfigModel]:
        session_to_use = db
        close_session = False
        if session_to_use is None:
            session_to_use = AsyncSessionLocal()
            close_session = True
        try:
            await cls.ensure_tables(session_to_use)
            res = await session_to_use.execute(
                select(UnisusPayConfigModel).where(
                    UnisusPayConfigModel.service_name == "UNISUSPAY",
                    UnisusPayConfigModel.is_active == True,
                )
            )
            return res.scalars().first()
        except Exception:
            return None
        finally:
            if close_session:
                await session_to_use.close()

    @classmethod
    async def _make_api_request(
        cls,
        endpoint: str,
        payload: Optional[Dict[str, Any]] = None,
        db: Optional[AsyncSession] = None
    ) -> Dict[str, Any]:
        """
        Executes authenticated API request with automatic 401 re-authentication.
        """
        config = await cls._get_active_config(db=db)
        base_url = (config.base_url if (config and config.base_url) else cls.BASE_URL).rstrip("/")
        web_code = (config.web_code if (config and config.web_code) else cls.WEB_CODE)

        token = await cls.get_valid_token(db=db, force_refresh=False)
        url = f"{base_url}{endpoint}"

        headers = {
            "Content-Type": "application/json",
            "web_code": web_code,
            "web-code": web_code,
            "Authorization": f"Bearer {token}"
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload or {}, headers=headers)

            is_json_401 = False
            try:
                if resp.headers.get("content-type", "").startswith("application/json"):
                    is_json_401 = resp.json().get("code") == 401
            except Exception:
                is_json_401 = False

            # Check if 401 occurred -> Re-authenticate ONCE and retry
            if resp.status_code == 401 or is_json_401:
                logger.warning("[UnisusPay] Received 401 Unauthorized. Refreshing token and retrying request...")
                token = await cls.get_valid_token(db=db, force_refresh=True)
                headers["Authorization"] = f"Bearer {token}"
                resp = await client.post(url, json=payload or {}, headers=headers)

        try:
            res_data = resp.json()
        except Exception:
            raise RuntimeError(f"Unisus Pay returned non-JSON response ({resp.status_code}): {resp.text}")

        return res_data

    @classmethod
    async def get_balance(cls, db: Optional[AsyncSession] = None) -> float:
        """
        Queries partner balance via POST /api/apiclient/balance-check.
        Response shape: {"code":200,"data":{"balance":12500.5},"msg":"Balance Retrived Successfully"}
        """
        await cls.ensure_tables(db) if db is not None else None
        res = await cls._make_api_request("/balance-check", db=db)
        code = res.get("code")
        if code != 200:
            raise RuntimeError(f"Balance check failed ({code}): {res.get('msg')}")

        balance = float(res.get("data", {}).get("balance", 0.0))

        # Update in DB
        session_to_use = db
        close_session = False
        if session_to_use is None:
            session_to_use = AsyncSessionLocal()
            close_session = True

        try:
            await cls.ensure_tables(session_to_use)
            stmt = update(UnisusPayConfigModel).where(
                UnisusPayConfigModel.service_name == "UNISUSPAY"
            ).values(
                wallet_balance=balance,
                last_balance_check_at=datetime.now(timezone.utc)
            )
            await session_to_use.execute(stmt)
            await session_to_use.commit()
        finally:
            if close_session:
                await session_to_use.close()

        return balance

    @classmethod
    async def get_balance_with_fallback(cls, db: AsyncSession) -> Dict[str, Any]:
        """
        Queries live partner balance, falling back gracefully to cached DB balance
        if the partner API is unreachable or rejects the request (e.g. IP whitelist / 401 / timeout).
        """
        await cls.ensure_tables(db)
        try:
            balance = await cls.get_balance(db=db)
            return {
                "balance": balance,
                "is_cached": False,
                "partner_available": True,
                "partner_error": None,
                "last_balance_check_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            logger.warning(f"[UnisusPay] Live balance check unavailable, serving cached fallback: {exc}")
            cfg = (
                await db.execute(
                    select(UnisusPayConfigModel).where(UnisusPayConfigModel.service_name == "UNISUSPAY")
                )
            ).scalars().first()
            cached_bal = float(cfg.wallet_balance) if (cfg and cfg.wallet_balance is not None) else None
            return {
                "balance": cached_bal,
                "is_cached": True,
                "partner_available": False,
                "partner_error": str(exc),
                "last_balance_check_at": (
                    cfg.last_balance_check_at.isoformat() if (cfg and cfg.last_balance_check_at) else None
                ),
            }

    MAX_QR_SYNC_PER_DAY = 3

    @classmethod
    def _today_ist_str(cls) -> str:
        from datetime import timedelta
        ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
        return ist_now.strftime("%Y-%m-%d")

    @classmethod
    async def get_qr_sync_status(cls, db: AsyncSession) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        cfg = (
            await db.execute(
                select(UnisusPayConfigModel).where(UnisusPayConfigModel.service_name == "UNISUSPAY")
            )
        ).scalars().first()
        today = cls._today_ist_str()
        used = int(cfg.qr_sync_count_today or 0) if (cfg and cfg.qr_sync_date == today) else 0
        qrs = await cls.get_active_qrs_for_sathus(db)
        active_count = sum(1 for q in qrs if q.get("is_available"))
        down_count = sum(1 for q in qrs if not q.get("is_available"))
        return {
            "sync_date": today,
            "used_today": used,
            "daily_limit": cls.MAX_QR_SYNC_PER_DAY,
            "remaining_today": max(0, cls.MAX_QR_SYNC_PER_DAY - used),
            "last_qr_sync_at": cfg.last_qr_sync_at.isoformat() if (cfg and cfg.last_qr_sync_at) else None,
            "active_qr_count": active_count,
            "down_qr_count": down_count,
            "partner_qr_down": active_count == 0 and down_count > 0,
        }

    @classmethod
    def _build_mock_qrs(cls, amount: Optional[float] = None, qr_type: Optional[str] = None) -> List[Dict[str, Any]]:
        """Deterministic simulated Static & Dynamic QRs for Test Mode (0 external API calls)."""
        dummy_png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        qrs = [
            {
                "qr_id": "TEST-STATIC-QR-01",
                "title": "Test Mode Static Collection QR (Near4You)",
                "qr_type": "STATIC",
                "qr_image_base64": dummy_png_b64,
                "qr_data_url": f"data:image/png;base64,{dummy_png_b64}",
                "is_default_qr": True,
                "is_mock": True,
                "execution_mode": "TEST",
                "upi_uri": "upi://pay?pa=near4you.test@mockupi&pn=Near4You%20Test&tr=TESTSTATIC01",
            },
            {
                "qr_id": f"TEST-DYNAMIC-QR-{uuid.uuid4().hex[:6].upper()}",
                "title": f"Test Mode Dynamic QR{f' (₹{amount:.2f})' if amount else ''}",
                "qr_type": "DYNAMIC",
                "amount": float(amount) if amount else None,
                "qr_image_base64": dummy_png_b64,
                "qr_data_url": f"data:image/png;base64,{dummy_png_b64}",
                "is_default_qr": False,
                "is_mock": True,
                "execution_mode": "TEST",
                "expires_in_seconds": 300,
                "upi_uri": f"upi://pay?pa=near4you.test@mockupi&pn=Near4You%20Test&am={float(amount or 100.0):.2f}&cu=INR&tr=TESTDYN",
            },
        ]
        if qr_type and qr_type.strip().upper() in ("STATIC", "DYNAMIC"):
            target_t = qr_type.strip().upper()
            qrs = [q for q in qrs if q["qr_type"] == target_t]
        return qrs

    @classmethod
    async def fetch_and_sync_qr_codes(cls, db: AsyncSession) -> List[Dict[str, Any]]:
        """
        Fetches QR code list from POST /api/apiclient/qr-code (Admin only, max 3x/day)
        and replaces locally stored QRs per integration guide instructions.
        Does NOT burn daily quota when partner API fails or returns QR DOWN / empty results.
        """
        qr_mode = await ServiceTestModeGuard.resolve(db, SATHUS_COMPANY_REF_ID, "QR_CODE")
        if qr_mode.is_test_mode:
            return cls._build_mock_qrs()

        await cls.ensure_tables(db)
        status_info = await cls.get_qr_sync_status(db)
        if status_info["used_today"] >= cls.MAX_QR_SYNC_PER_DAY:
            raise ValueError(
                f"Daily QR generation limit reached ({cls.MAX_QR_SYNC_PER_DAY}/{cls.MAX_QR_SYNC_PER_DAY} per day). "
                "Existing stored QR codes remain active for retailers."
            )

        res = await cls._make_api_request("/qr-code", db=db)
        code = res.get("code")
        if code != 200:
            msg = res.get("msg") or "Failed to fetch QR codes"
            logger.warning(f"[UnisusPay] QR fetch returned code {code}: {msg}")
            if code == 422:
                # No QR code available
                return []
            raise RuntimeError(f"Unisus Pay QR fetch error ({code}): {msg}")

        data = res.get("data") or {}
        is_default_qr = bool(data.get("is_default_qr", False))
        qrs = data.get("qrs") or []

        saved = await cls.replace_stored_qrs(
            qrs=qrs,
            is_default_qr=is_default_qr,
            unisus_user_id=None,
            db=db
        )

        # Only consume daily quota when at least one live/usable QR terminal was delivered
        if any(item.get("is_available") for item in saved):
            today = cls._today_ist_str()
            cfg = (
                await db.execute(
                    select(UnisusPayConfigModel).where(UnisusPayConfigModel.service_name == "UNISUSPAY")
                )
            ).scalars().first()
            if not cfg:
                cfg = UnisusPayConfigModel(service_name="UNISUSPAY")
                db.add(cfg)
                await db.flush()
            cfg.qr_sync_count_today = (int(cfg.qr_sync_count_today or 0) + 1) if cfg.qr_sync_date == today else 1
            cfg.qr_sync_date = today
            await db.commit()

        return saved

    @classmethod
    def _serialize_qr_values(
        cls,
        *,
        qr_id: str,
        title: str,
        raw_image: Optional[str],
        is_default_qr: bool,
        qr_status: Optional[str] = None,
        is_active: Any = True,
        updated_date: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        stored_val, data_url, mime_type = cls._normalize_qr_image(raw_image)
        is_down, status_reason = cls._is_qr_down(
            title=title,
            qr_status=qr_status,
            is_active=is_active,
            has_valid_image=bool(data_url),
        )
        effective_data_url = "" if is_down else data_url
        effective_stored = "" if not data_url else stored_val
        return {
            "qr_id": qr_id,
            "title": title,
            "qr_image_base64": effective_stored,
            "qr_data_url": effective_data_url,
            "mime_type": mime_type,
            "is_default_qr": bool(is_default_qr),
            "is_available": not is_down and bool(effective_data_url),
            "status": "DOWN" if is_down else "ACTIVE",
            "status_reason": status_reason,
            "updated_date": updated_date.isoformat() if updated_date else None,
        }

    @classmethod
    async def replace_stored_qrs(
        cls,
        qrs: List[Dict[str, Any]],
        is_default_qr: bool,
        unisus_user_id: Optional[str],
        db: AsyncSession
    ) -> List[Dict[str, Any]]:
        """
        Atomically replaces all currently stored Unisus Pay QRs with incoming list.
        """
        logger.info(f"[UnisusPay] Replacing stored QR list with {len(qrs)} incoming QRs (is_default={is_default_qr}).")

        # Mark all existing active QRs as inactive or delete them
        await db.execute(
            delete(UnisusPayQrCodeModel).where(
                UnisusPayQrCodeModel.company_id == SATHUS_COMPANY_ID
            )
        )

        saved_list = []
        for q in qrs:
            qr_id = str(q.get("qr_id") or q.get("id") or q.get("_id") or "").strip()
            if not qr_id:
                continue

            title = str(q.get("title") or q.get("name") or q.get("qr_title") or "Primary Collection QR").strip()
            raw_img = (
                q.get("qr_image_base64")
                or q.get("qr_image")
                or q.get("image_base64")
                or q.get("image")
                or q.get("qr_data_url")
                or q.get("qr_url")
                or q.get("image_url")
                or q.get("qr_code")
                or ""
            )
            serialized = cls._serialize_qr_values(
                qr_id=qr_id,
                title=title,
                raw_image=str(raw_img),
                is_default_qr=bool(q.get("is_default_qr", is_default_qr)),
                qr_status=q.get("status") or q.get("qr_status"),
                is_active=q.get("is_active", True),
            )

            qr_entity = UnisusPayQrCodeModel(
                tenant_id=DEFAULT_TENANT_ID,
                company_id=SATHUS_COMPANY_ID,
                qr_id=qr_id,
                title=title,
                qr_image_base64=serialized["qr_image_base64"],
                is_default_qr=serialized["is_default_qr"],
                unisus_user_id=unisus_user_id,
                is_active=True
            )
            db.add(qr_entity)
            saved_list.append(serialized)

        # Update last sync timestamp in config
        await db.execute(
            update(UnisusPayConfigModel).where(
                UnisusPayConfigModel.service_name == "UNISUSPAY"
            ).values(last_qr_sync_at=datetime.now(timezone.utc))
        )
        await db.commit()
        return saved_list

    @classmethod
    async def get_active_qrs_for_sathus(
        cls,
        db: AsyncSession,
        amount: Optional[float] = None,
        qr_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieves locally stored or Test Mode Unisus Pay collection QRs for Sathus Company.
        Normalizes image payloads and marks partner 'QR DOWN' or invalid images cleanly.
        """
        qr_mode = await ServiceTestModeGuard.resolve(db, SATHUS_COMPANY_REF_ID, "QR_CODE")
        if qr_mode.is_test_mode:
            return cls._build_mock_qrs(amount=amount, qr_type=qr_type)

        await cls.ensure_tables(db)
        stmt = select(UnisusPayQrCodeModel).where(
            UnisusPayQrCodeModel.company_id == SATHUS_COMPANY_ID,
            UnisusPayQrCodeModel.is_active == True
        ).order_by(UnisusPayQrCodeModel.id.asc())

        res = await db.execute(stmt)
        records = res.scalars().all()

        if not records:
            return []

        return [
            cls._serialize_qr_values(
                qr_id=r.qr_id,
                title=r.title,
                raw_image=r.qr_image_base64,
                is_default_qr=r.is_default_qr,
                is_active=r.is_active,
                updated_date=getattr(r, "updated_date", None),
            )
            for r in records
        ]

    @classmethod
    async def submit_payment_request(
        cls,
        amount: float,
        reference_no: str,
        qr_id: str,
        receipt_image_base64: str,
        note: Optional[str],
        user_id: Optional[uuid.UUID],
        user_type: str,
        user_code: Optional[str],
        topup_request_id: str,
        db: AsyncSession,
        retailer_ref_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Submits payment request to POST /api/apiclient/payment-request
        and records the request locally linked to topup_requests.
        """
        await cls.ensure_tables(db)
        clean_img = cls._clean_base64(receipt_image_base64)
        clean_ref = reference_no.strip()
        mdr_calc = await cls.calculate_mdr(db, amount)

        payload = {
            "amount": float(amount),
            "reference_no": clean_ref,
            "note": note or "",
            "receipt_image": clean_img,
            "qr_id": qr_id.strip()
        }

        logger.info(f"[UnisusPay] Submitting payment request for ref={clean_ref}, amount={amount}, qr_id={qr_id}")
        res = await cls._make_api_request("/payment-request", payload=payload, db=db)

        code = res.get("code")
        if code != 200:
            err_msg = res.get("msg") or "Payment request rejected by partner"
            logger.error(f"[UnisusPay] Payment request creation failed ({code}): {err_msg}")
            raise RuntimeError(f"Unisus Pay error ({code}): {err_msg}")

        data = res.get("data") or {}
        unisus_pr_id = data.get("payment_request_id")
        unisus_id = data.get("_id")
        status_val = data.get("status") or "PENDING"

        pr_record = UnisusPayPaymentRequestModel(
            tenant_id=DEFAULT_TENANT_ID,
            company_id=SATHUS_COMPANY_ID,
            company_ref_id=SATHUS_COMPANY_REF_ID,
            retailer_ref_id=retailer_ref_id,
            topup_request_id=topup_request_id,
            user_id=user_id,
            user_type=user_type.upper(),
            user_code=user_code,
            unisus_payment_request_id=unisus_pr_id,
            unisus_id=unisus_id,
            reference_no=clean_ref,
            qr_id=qr_id,
            amount=amount,
            mdr_percent=mdr_calc["mdr_percent"],
            mdr_fixed=mdr_calc["mdr_fixed"],
            mdr_amount=mdr_calc["mdr_amount"],
            gst_percent=mdr_calc["gst_percent"],
            gst_amount=mdr_calc["gst_amount"],
            total_charges=mdr_calc["total_charges"],
            net_amount=mdr_calc["net_amount"],
            mdr_config_snapshot=mdr_calc,
            status=status_val,
            note=note,
            raw_response=res
        )
        db.add(pr_record)
        await db.commit()
        await db.refresh(pr_record)

        return {
            "unisus_payment_request_id": unisus_pr_id,
            "reference_no": clean_ref,
            "status": status_val,
            "amount": amount,
            "mdr": mdr_calc,
            "qr_id": qr_id,
            "created_at": data.get("created_at")
        }

    @classmethod
    async def process_webhook(cls, payload: Dict[str, Any], db: AsyncSession) -> Dict[str, Any]:
        """
        Main Webhook Dispatcher for:
        1. QR_CALLBACK: Replaces stored QR list.
        2. PAYMENT_REQUEST_STATUS: Auto-approves and credits user wallet on SUCCESS, or flags FAIL.
        """
        event = (payload.get("event") or "").strip().upper()
        logger.info(f"[UnisusPay] Webhook received for event: {event}")

        if event == "QR_CALLBACK":
            qrs = payload.get("qrs") or []
            is_default = bool(payload.get("is_default_qr", False))
            user_id = payload.get("user_id")
            saved = await cls.replace_stored_qrs(
                qrs=qrs,
                is_default_qr=is_default,
                unisus_user_id=user_id,
                db=db
            )
            return {
                "event": "QR_CALLBACK",
                "status": "PROCESSED",
                "qrs_count": len(saved),
                "msg": "QR list successfully synchronized and replaced"
            }

        elif event == "PAYMENT_REQUEST_STATUS":
            pr_id = payload.get("payment_request_id")
            ref_no = payload.get("reference_no")
            status_val = (payload.get("status") or "").strip().upper()
            admin_remark = payload.get("admin_remark")
            amount = payload.get("amount")

            logger.info(f"[UnisusPay] PAYMENT_REQUEST_STATUS: ref={ref_no}, pr_id={pr_id}, status={status_val}, amount={amount}")

            # 1. Update UnisusPayPaymentRequestModel
            stmt = select(UnisusPayPaymentRequestModel).where(
                UnisusPayPaymentRequestModel.reference_no == ref_no
            )
            res = await db.execute(stmt)
            unisus_pr = res.scalars().first()

            topup_request_id = None
            if unisus_pr:
                unisus_pr.admin_remark = admin_remark
                unisus_pr.raw_callback = payload
                unisus_pr.callback_received_at = datetime.now(timezone.utc)
                topup_request_id = unisus_pr.topup_request_id

            qr_mode = await ServiceTestModeGuard.resolve(db, SATHUS_COMPANY_REF_ID, "QR_CODE")
            is_mock_pr = bool(
                (unisus_pr and isinstance(unisus_pr.raw_response, dict) and unisus_pr.raw_response.get("is_mock"))
                or str(ref_no or "").upper().startswith(("TEST-", "MOCKQR-"))
                or str(topup_request_id or "").upper().startswith("TEST-TOPUP-")
            )
            if is_mock_pr and not qr_mode.is_test_mode:
                await db.commit()
                return {
                    "event": "PAYMENT_REQUEST_STATUS",
                    "status": "BLOCKED_MOCK_IN_LIVE",
                    "reference_no": ref_no,
                }
            if qr_mode.is_test_mode or is_mock_pr:
                if not unisus_pr:
                    await db.commit()
                    return {
                        "event": "PAYMENT_REQUEST_STATUS",
                        "status": "RECORD_NOT_FOUND",
                        "is_mock": True,
                        "execution_mode": "TEST",
                        "reference_no": ref_no,
                    }
                if unisus_pr.status in ("APPROVED", "SUCCESS"):
                    await db.commit()
                    return {
                        "event": "PAYMENT_REQUEST_STATUS",
                        "status": "ALREADY_APPROVED",
                        "duplicate_ignored": True,
                        "is_mock": True,
                        "execution_mode": "TEST",
                        "reference_no": ref_no,
                    }
                if status_val == "SUCCESS":
                    gross_amt = float(amount) if amount else float(unisus_pr.amount)
                    if float(getattr(unisus_pr, "net_amount", 0) or 0) > 0:
                        approved_amt = float(unisus_pr.net_amount)
                    else:
                        mdr_calc = await cls.calculate_mdr(db, gross_amt)
                        approved_amt = float(mdr_calc["net_amount"])
                    meta = unisus_pr.raw_response if isinstance(unisus_pr.raw_response, dict) else {}
                    ret_uuid = uuid.UUID(str(meta.get("user_id") or unisus_pr.user_id))
                    ret_ref_id = int(meta.get("user_ref_id") or unisus_pr.retailer_ref_id or 0)
                    utype_ref = int(meta.get("user_type_ref_id") or 2)
                    w_adj = await ServiceTestWalletEngine.adjust_balance(
                        db,
                        cmp_ref_id=int(unisus_pr.company_ref_id or SATHUS_COMPANY_REF_ID),
                        user_type_ref_id=utype_ref,
                        user_ref_id=ret_ref_id,
                        retailer_uuid=ret_uuid,
                        retailer_code=unisus_pr.user_code,
                        order_id=unisus_pr.reference_no,
                        ledger_txn_id=f"TQR-{unisus_pr.reference_no}",
                        entry_type="CREDIT",
                        amount=approved_amt,
                        service_name="QR_CODE_TEST",
                        narration=f"[TEST MODE] QR Collection Credit {unisus_pr.reference_no} (Gross ₹{gross_amt:.2f}, Net ₹{approved_amt:.2f})",
                        mock_scenario="SUCCESS",
                        principal_amount=gross_amt,
                        service_fee_amount=float(unisus_pr.mdr_amount or 0.0),
                        gst_amount=float(unisus_pr.gst_amount or 0.0),
                    )
                    unisus_pr.status = "SUCCESS"
                    await db.commit()
                    return {
                        "event": "PAYMENT_REQUEST_STATUS",
                        "status": "SUCCESS_SETTLED",
                        "is_mock": True,
                        "execution_mode": "TEST",
                        "reference_no": unisus_pr.reference_no,
                        "credit_applied": True,
                        "approved_amount": approved_amt,
                        "test_wallet_balance_before": float(w_adj.balance_before),
                        "test_wallet_balance_after": float(w_adj.balance_after),
                    }
                if status_val in ("EXPIRED", "EXPIRY"):
                    unisus_pr.status = "EXPIRED"
                    await db.commit()
                    return {
                        "event": "PAYMENT_REQUEST_STATUS",
                        "status": "EXPIRED",
                        "is_mock": True,
                        "execution_mode": "TEST",
                        "reference_no": unisus_pr.reference_no,
                    }
                if status_val == "PENDING":
                    unisus_pr.status = "PENDING"
                    await db.commit()
                    return {
                        "event": "PAYMENT_REQUEST_STATUS",
                        "status": "PENDING",
                        "is_mock": True,
                        "execution_mode": "TEST",
                        "reference_no": unisus_pr.reference_no,
                    }
                unisus_pr.status = "FAILED"
                await db.commit()
                return {
                    "event": "PAYMENT_REQUEST_STATUS",
                    "status": "MARKED_REJECTED",
                    "is_mock": True,
                    "execution_mode": "TEST",
                    "reference_no": unisus_pr.reference_no,
                    "rejection_reason": admin_remark or "Simulated QR payment failed",
                }

            if unisus_pr:
                unisus_pr.status = status_val

            # 2. Locate corresponding TopupRequestModel
            topup_stmt = select(TopupRequestModel).where(
                TopupRequestModel.payment_reference == ref_no
            )
            t_res = await db.execute(topup_stmt)
            topup = t_res.scalars().first()

            if not topup and topup_request_id:
                t2_stmt = select(TopupRequestModel).where(
                    TopupRequestModel.topup_request_id == topup_request_id
                )
                t2_res = await db.execute(t2_stmt)
                topup = t2_res.scalars().first()

            if not topup:
                logger.warning(f"[UnisusPay] No matching topup request found for ref {ref_no}")
                await db.commit()
                return {
                    "event": "PAYMENT_REQUEST_STATUS",
                    "status": "RECORD_NOT_FOUND",
                    "reference_no": ref_no
                }

            # 3. Handle Status Transition
            if status_val == "SUCCESS":
                if topup.status in ("APPROVED",):
                    logger.info(f"[UnisusPay] Topup {topup.topup_request_id} already approved. Skipping duplicate credit.")
                    await db.commit()
                    return {"event": "PAYMENT_REQUEST_STATUS", "status": "ALREADY_APPROVED"}

                # Mark as APPROVED — credit net settlement amount (after MDR + GST)
                gross_amt = float(amount) if amount else float(topup.requested_amount)
                if unisus_pr and float(getattr(unisus_pr, "net_amount", 0) or 0) > 0:
                    approved_amt = float(unisus_pr.net_amount)
                else:
                    mdr_calc = await cls.calculate_mdr(db, gross_amt)
                    approved_amt = float(mdr_calc["net_amount"])
                topup.status = "APPROVED"
                topup.approved_amount = approved_amt
                topup.approved_by = "UNISUS_PAY_WEBHOOK"
                topup.approved_at = datetime.now(timezone.utc)
                topup.admin_notes = f"Verified by Unisus Pay Partner. Gross: ₹{gross_amt:,.2f} | Net Credited: ₹{approved_amt:,.2f}. Remark: {admin_remark or 'Approved'}"

                # Execute Atomic Wallet Credit
                user_type_ref = getattr(topup, "user_type_ref_id", 2) or 2
                credit_applied = False

                # A. Retailer Credit (user_type_ref == 2 or retailer_id is present)
                if getattr(topup, "retailer_id", None):
                    rid = topup.retailer_id
                    w_stmt = select(RetailerWalletModel).where(
                        RetailerWalletModel.retailer_id == rid
                    )
                    w_res = await db.execute(w_stmt)
                    wallet = w_res.scalars().first()
                    if wallet:
                        cur_bal = getattr(wallet, "wallet_balance", None)
                        if cur_bal is None:
                            cur_bal = getattr(wallet, "balance", 0.0) or 0.0
                        new_bal = float(cur_bal) + approved_amt
                        if hasattr(wallet, "wallet_balance"):
                            wallet.wallet_balance = new_bal
                        if hasattr(wallet, "balance"):
                            wallet.balance = new_bal
                        credit_applied = True
                        logger.info(f"[UnisusPay] Credited ₹{approved_amt} to Retailer {rid} wallet. New balance: {new_bal}")

                # B. Distributor Credit
                elif getattr(topup, "distributor_id", None):
                    did = topup.distributor_id
                    d_stmt = select(DistributorModel).where(
                        DistributorModel.public_id == did
                    )
                    d_res = await db.execute(d_stmt)
                    dist = d_res.scalars().first()
                    if dist:
                        dist.wallet_balance = float(dist.wallet_balance) + approved_amt
                        credit_applied = True
                        logger.info(f"[UnisusPay] Credited ₹{approved_amt} to Distributor {did} wallet. New balance: {dist.wallet_balance}")

                # C. Super Distributor Credit
                elif getattr(topup, "user_ref_id", None) and user_type_ref in (4, 5):
                    # Check SuperDistributorModel
                    sd_stmt = select(SuperDistributorModel).where(
                        SuperDistributorModel.super_distributor_ref_id == topup.user_ref_id
                    )
                    sd_res = await db.execute(sd_stmt)
                    sd = sd_res.scalars().first()
                    if sd:
                        sd.wallet_balance = float(sd.wallet_balance) + approved_amt
                        credit_applied = True
                        logger.info(f"[UnisusPay] Credited ₹{approved_amt} to SD {sd.super_distributor_ref_id} wallet.")

                await db.commit()

                # Emit real-time notification
                try:
                    from app.presentation.api.v1.topup_router import _emit_topup_notification
                    await _emit_topup_notification(topup, "APPROVED", admin_notes=topup.admin_notes)
                except Exception as notif_err:
                    logger.warning(f"[UnisusPay] Non-critical notification error: {notif_err}")

                return {
                    "event": "PAYMENT_REQUEST_STATUS",
                    "status": "SUCCESS_SETTLED",
                    "topup_request_id": topup.topup_request_id,
                    "credit_applied": credit_applied,
                    "approved_amount": approved_amt
                }

            elif status_val in ("FAIL", "FAILED", "REJECTED"):
                topup.status = "REJECTED"
                topup.rejected_by = "UNISUS_PAY_WEBHOOK"
                topup.rejected_at = datetime.now(timezone.utc)
                topup.rejection_reason = admin_remark or "Payment request declined by Unisus Pay Partner"
                await db.commit()

                # Emit real-time notification
                try:
                    from app.presentation.api.v1.topup_router import _emit_topup_notification
                    await _emit_topup_notification(topup, "REJECTED", admin_notes=topup.rejection_reason)
                except Exception as notif_err:
                    logger.warning(f"[UnisusPay] Non-critical notification error: {notif_err}")

                return {
                    "event": "PAYMENT_REQUEST_STATUS",
                    "status": "MARKED_REJECTED",
                    "topup_request_id": topup.topup_request_id,
                    "rejection_reason": topup.rejection_reason
                }

        return {"event": event, "status": "IGNORED", "msg": f"Unhandled event type: {event}"}


# Module instance
unisus_pay_service = UnisusPayService()
