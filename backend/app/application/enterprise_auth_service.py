import os
import re
import math
import uuid
import random
import hashlib
import logging
import ipaddress
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, Tuple

import httpx
from fastapi import Request
from sqlalchemy import select, update, text, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import AsyncSessionLocal
from app.infrastructure.db.auth_models import (
    AuthUserModel,
    LoginHistoryModel,
    TrustedDeviceModel,
    DeviceRegistryModel,
    DeviceFingerprintModel,
    DeviceSessionModel,
    SecurityEventModel,
    AuditLoginModel,
    AuditActivityModel,
    OtpTransactionModel,
    FailedLoginAttemptModel,
    RiskAssessmentModel,
    BrowserRegistryModel,
    LocationHistoryModel,
)
from app.infrastructure.db.models import (
    RetailerModel,
    RetailerContactModel,
    CompanyModel,
)
from app.application.kyc_document_reader_service import KycDocumentReaderService
from app.infrastructure.adapters.global_notification_platform_client import (
    global_notification_platform_client,
)

logger = logging.getLogger("enterprise_auth_service")

DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

_SCHEMA_ENSURED_BIND_KEYS: set[str] = set()

_LOGIN_HISTORY_EXTRA_COLS: list[tuple[str, str, str]] = [
    ("tenant_ref_id", "BIGINT", "INTEGER"),
    ("company_ref_id", "BIGINT", "INTEGER"),
    ("retailer_ref_id", "BIGINT", "INTEGER"),
    ("user_type_ref_id", "BIGINT", "INTEGER"),
    ("district", "VARCHAR(100)", "VARCHAR(100)"),
    ("postal_code", "VARCHAR(20)", "VARCHAR(20)"),
    ("latitude", "DOUBLE PRECISION", "FLOAT"),
    ("longitude", "DOUBLE PRECISION", "FLOAT"),
    ("location_accuracy", "DOUBLE PRECISION", "FLOAT"),
    ("location_address", "TEXT", "TEXT"),
    ("location_captured_at", "TIMESTAMPTZ", "DATETIME"),
    ("location_permission_status", "VARCHAR(50)", "VARCHAR(50)"),
    ("capture_source", "VARCHAR(50)", "VARCHAR(50)"),
    ("location_source", "VARCHAR(50)", "VARCHAR(50)"),
    ("device_type", "VARCHAR(50)", "VARCHAR(50)"),
    ("device_model", "VARCHAR(150)", "VARCHAR(150)"),
    ("browser_version", "VARCHAR(100)", "VARCHAR(100)"),
    ("os_version", "VARCHAR(100)", "VARCHAR(100)"),
    ("user_agent", "TEXT", "TEXT"),
    ("login_timezone", "VARCHAR(100)", "VARCHAR(100)"),
    ("email_notification_status", "VARCHAR(50)", "VARCHAR(50)"),
    ("email_notified_at", "TIMESTAMPTZ", "DATETIME"),
    ("email_notification_id", "VARCHAR(150)", "VARCHAR(150)"),
    ("details", "JSONB", "JSON"),
]

_LOCATION_HISTORY_EXTRA_COLS: list[tuple[str, str, str]] = [
    ("tenant_ref_id", "BIGINT", "INTEGER"),
    ("company_ref_id", "BIGINT", "INTEGER"),
    ("retailer_ref_id", "BIGINT", "INTEGER"),
    ("login_event_id", "UUID", "CHAR(36)"),
    ("session_id", "VARCHAR(100)", "VARCHAR(100)"),
    ("district", "VARCHAR(100)", "VARCHAR(100)"),
    ("postal_code", "VARCHAR(20)", "VARCHAR(20)"),
    ("address", "TEXT", "TEXT"),
    ("accuracy_meters", "DOUBLE PRECISION", "FLOAT"),
    ("captured_at", "TIMESTAMPTZ", "DATETIME"),
    ("permission_status", "VARCHAR(50)", "VARCHAR(50)"),
    ("capture_source", "VARCHAR(50)", "VARCHAR(50)"),
    ("location_source", "VARCHAR(50)", "VARCHAR(50)"),
    ("timezone", "VARCHAR(100)", "VARCHAR(100)"),
    ("device_type", "VARCHAR(50)", "VARCHAR(50)"),
    ("device_model", "VARCHAR(150)", "VARCHAR(150)"),
    ("os_name", "VARCHAR(100)", "VARCHAR(100)"),
    ("os_version", "VARCHAR(100)", "VARCHAR(100)"),
    ("browser_name", "VARCHAR(100)", "VARCHAR(100)"),
    ("browser_version", "VARCHAR(100)", "VARCHAR(100)"),
    ("user_agent", "TEXT", "TEXT"),
]


class EnterpriseAuthService:

    @staticmethod
    async def ensure_auth_location_schema(db: AsyncSession) -> None:
        """Idempotently ensures login/location tracking columns exist on existing DB tables."""
        try:
            bind = db.get_bind()
            dialect_name = bind.dialect.name if bind else "postgresql"
            bind_key = f"{dialect_name}:{id(bind)}"
            if bind_key in _SCHEMA_ENSURED_BIND_KEYS:
                return

            if dialect_name == "sqlite":
                for tbl, cols in (
                    ("enterprise_login_history", _LOGIN_HISTORY_EXTRA_COLS),
                    ("location_history", _LOCATION_HISTORY_EXTRA_COLS),
                    ("browser_registry", [("user_id", "UUID", "CHAR(36)")]),
                ):
                    info_rows = (await db.execute(text(f"PRAGMA table_info({tbl})"))).fetchall()
                    existing_cols = {row[1] for row in info_rows}
                    if not existing_cols:
                        continue
                    for col_name, _, sqlite_type in cols:
                        if col_name not in existing_cols:
                            await db.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {sqlite_type}"))
            else:
                for tbl, cols in (
                    ("enterprise_login_history", _LOGIN_HISTORY_EXTRA_COLS),
                    ("location_history", _LOCATION_HISTORY_EXTRA_COLS),
                    ("browser_registry", [("user_id", "UUID", "CHAR(36)")]),
                ):
                    for col_name, pg_type, _ in cols:
                        await db.execute(
                            text(f"ALTER TABLE IF EXISTS {tbl} ADD COLUMN IF NOT EXISTS {col_name} {pg_type}")
                        )
                await db.execute(
                    text(
                        "CREATE UNIQUE INDEX IF NOT EXISTS ix_location_history_session_id "
                        "ON location_history (session_id) WHERE session_id IS NOT NULL"
                    )
                )
            await db.commit()
            _SCHEMA_ENSURED_BIND_KEYS.add(bind_key)
        except Exception as exc:
            logger.warning(f"Auth location schema sync notice: {exc}")
            try:
                await db.rollback()
            except Exception:
                pass

    @staticmethod
    def resolve_client_ip(request: Optional[Request]) -> str:
        """Extracts authoritative client IP address from reverse proxy headers or socket, never substituting server IP."""
        if request is None:
            return "127.0.0.1"
        server_ips = {
            x.strip()
            for x in (os.getenv("SERVER_PUBLIC_IP", "157.20.172.186") or "").split(",")
            if x.strip()
        }
        for hdr in ("cf-connecting-ip", "x-forwarded-for", "x-real-ip", "x-client-ip"):
            raw = request.headers.get(hdr)
            if raw:
                for part in raw.split(","):
                    candidate = part.strip()
                    if candidate and candidate.lower() != "unknown" and candidate not in server_ips:
                        return candidate[:45]
        if request.client and request.client.host:
            host_ip = str(request.client.host).strip()
            if host_ip not in server_ips:
                return host_ip[:45]
        return "127.0.0.1"

    @staticmethod
    def is_public_client_ip(ip_str: Optional[str]) -> bool:
        """Returns True strictly for routable public client IPs distinct from loopback, private, and known server IPs."""
        if not ip_str:
            return False
        clean_ip = str(ip_str).strip()
        if not clean_ip or clean_ip.lower() in ("unknown", "localhost"):
            return False
        server_ips = {
            x.strip()
            for x in (os.getenv("SERVER_PUBLIC_IP", "157.20.172.186") or "").split(",")
            if x.strip()
        }
        if clean_ip in server_ips:
            return False
        try:
            addr = ipaddress.ip_address(clean_ip)
        except ValueError:
            return False
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_reserved
            or addr.is_multicast
            or addr.is_unspecified
        ):
            return False
        if addr.version == 4 and addr in ipaddress.ip_network("100.64.0.0/10"):
            return False
        return True

    @staticmethod
    async def resolve_approximate_ip_location(public_ip: Optional[str]) -> Optional[Dict[str, Any]]:
        """
        Resolves coarse IP-based administrative location (city, district, state, country, postal_code)
        only for genuine public client IPs when browser GPS permission is denied or unavailable.
        Never substitutes server IPs or invents coordinates.
        """
        if not EnterpriseAuthService.is_public_client_ip(public_ip):
            return None
        if os.getenv("PYTEST_CURRENT_TEST") and os.getenv("ALLOW_LIVE_IP_LOOKUP_IN_TEST") != "1":
            return None
        clean_ip = str(public_ip).strip()
        try:
            url = f"https://ipwho.is/{clean_ip}"
            async with httpx.AsyncClient(timeout=2.5) as client:
                res = await client.get(url, headers={"User-Agent": "Sathus-Enterprise-Auth/1.0"})
                if res.status_code != 200:
                    return None
                data = res.json()
                if not isinstance(data, dict) or data.get("success") is False:
                    return None
                city = (str(data.get("city") or "").strip()) or None
                state = (str(data.get("region") or "").strip()) or None
                country = (str(data.get("country") or "").strip()) or None
                postal_code = (str(data.get("postal") or "").strip()) or None
                if not (city or state or country):
                    return None
                return {
                    "city": city,
                    "district": city,
                    "state": state,
                    "country": country,
                    "postal_code": postal_code,
                    "location_source": "IP_APPROXIMATE",
                }
        except Exception as exc:
            logger.debug(f"[IP Location Lookup Notice] {exc}")
            return None

    @staticmethod
    def parse_user_agent(
        user_agent: Optional[str],
        client_telemetry: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Reliably parses Device Type, OS/version, Browser/version, and Model from User-Agent
        merged with validated client telemetry without inventing unknown hardware models.
        """
        tele = client_telemetry if isinstance(client_telemetry, dict) else {}
        tele_browser = tele.get("browser") if isinstance(tele.get("browser"), dict) else {}
        tele_device = tele.get("device") if isinstance(tele.get("device"), dict) else {}

        ua = str(user_agent or tele_browser.get("userAgent") or "").strip()
        ua_lower = ua.lower()

        # 1. Operating System & Version
        os_name = "Unknown"
        os_version = "Unknown"
        if "ipad" in ua_lower:
            os_name = "iPadOS"
            m = re.search(r"CPU OS (\d+[_\.\d]*)", ua, re.IGNORECASE)
            if m:
                os_version = m.group(1).replace("_", ".")
        elif "iphone" in ua_lower or "ipod" in ua_lower:
            os_name = "iOS"
            m = re.search(r"OS (\d+[_\.\d]*)", ua, re.IGNORECASE)
            if m:
                os_version = m.group(1).replace("_", ".")
        elif "android" in ua_lower:
            os_name = "Android"
            m = re.search(r"Android\s+([0-9]+(?:\.[0-9]+)*)", ua, re.IGNORECASE)
            if m:
                os_version = m.group(1)
        elif "windows nt" in ua_lower:
            os_name = "Windows"
            m = re.search(r"Windows NT\s+([0-9.]+)", ua, re.IGNORECASE)
            win_map = {
                "10.0": "10/11",
                "6.3": "8.1",
                "6.2": "8",
                "6.1": "7",
                "6.0": "Vista",
            }
            if m:
                os_version = win_map.get(m.group(1), m.group(1))
        elif "macintosh" in ua_lower or "mac os x" in ua_lower:
            os_name = "macOS"
            m = re.search(r"Mac OS X\s+(\d+[_\.\d]*)", ua, re.IGNORECASE)
            if m:
                os_version = m.group(1).replace("_", ".")
        elif "cros" in ua_lower:
            os_name = "ChromeOS"
        elif "linux" in ua_lower:
            os_name = "Linux"

        # 2. Browser & Version (order matters)
        browser_name = "Unknown"
        browser_version = "Unknown"
        engine = "Unknown"
        browser_patterns = [
            ("Edge", r"Edg(?:e|A|iOS)?/([0-9]+(?:\.[0-9]+)*)", "Blink"),
            ("Opera", r"(?:OPR|Opera)/([0-9]+(?:\.[0-9]+)*)", "Blink"),
            ("Samsung Internet", r"SamsungBrowser/([0-9]+(?:\.[0-9]+)*)", "Blink"),
            ("Chrome", r"CriOS/([0-9]+(?:\.[0-9]+)*)", "WebKit"),
            ("Firefox", r"(?:FxiOS|Firefox)/([0-9]+(?:\.[0-9]+)*)", "Gecko"),
            ("Chrome", r"Chrome/([0-9]+(?:\.[0-9]+)*)", "Blink"),
            ("Safari", r"Version/([0-9]+(?:\.[0-9]+)*).*Safari/", "WebKit"),
        ]
        for b_name, pattern, b_engine in browser_patterns:
            m = re.search(pattern, ua, re.IGNORECASE)
            if m:
                browser_name = b_name
                browser_version = m.group(1)
                engine = b_engine
                break
        if browser_name == "Unknown" and "safari/" in ua_lower and "chrome/" not in ua_lower:
            browser_name = "Safari"
            engine = "WebKit"

        # 3. Device Type (Desktop / Mobile / Tablet)
        client_type = str(tele_device.get("type") or "").strip().upper()
        if "ipad" in ua_lower or "tablet" in ua_lower or "playbook" in ua_lower or "silk/" in ua_lower:
            device_type = "Tablet"
        elif "android" in ua_lower and "mobile" not in ua_lower:
            device_type = "Tablet"
        elif client_type == "TABLET":
            device_type = "Tablet"
        elif (
            "iphone" in ua_lower
            or "ipod" in ua_lower
            or "mobi" in ua_lower
            or "blackberry" in ua_lower
            or "opera mini" in ua_lower
            or "iemobile" in ua_lower
            or client_type == "MOBILE"
        ):
            device_type = "Mobile"
        elif ua:
            device_type = "Desktop"
        elif client_type in ("DESKTOP", "LAPTOP"):
            device_type = "Desktop"
        else:
            device_type = "Unknown"

        # 4. Device Model (only when reliably detectable)
        device_model = "Unknown"
        if "iphone" in ua_lower:
            device_model = "iPhone"
        elif "ipad" in ua_lower:
            device_model = "iPad"
        elif "android" in ua_lower:
            m_build = re.search(r"Android[^;)]*;\s*([^;)]+?)\s*(?:Build/|[)])", ua, re.IGNORECASE)
            if m_build:
                cand = m_build.group(1).strip()
                if cand and cand.lower() not in ("k", "wv", "mobile", "linux"):
                    device_model = cand[:120]

        # Merge reliable client telemetry when server UA didn't capture it
        c_browser_name = str(tele_browser.get("name") or "").strip()
        c_browser_ver = str(tele_browser.get("version") or "").strip()
        c_os_name = str(tele_device.get("os_name") or "").strip()
        c_os_ver = str(tele_device.get("os_version") or "").strip()
        c_model = str(tele_device.get("model") or "").strip()

        if browser_name == "Unknown" and c_browser_name:
            browser_name = c_browser_name[:100]
        if browser_version == "Unknown" and c_browser_ver and not c_browser_ver.startswith("5.0 ("):
            browser_version = c_browser_ver[:100]
        if os_name == "Unknown" and c_os_name:
            os_name = c_os_name[:100]
        if os_version == "Unknown" and c_os_ver:
            os_version = c_os_ver[:100]
        if device_model == "Unknown" and c_model and c_model.lower() != "unknown":
            device_model = c_model[:150]

        return {
            "device_type": device_type,
            "os_name": os_name,
            "os_version": os_version,
            "browser_name": browser_name,
            "browser_version": browser_version,
            "device_model": device_model,
            "engine": engine,
            "user_agent": ua[:1000] if ua else "",
        }

    @staticmethod
    def normalize_permission_status(raw_status: Optional[str], has_coords: bool) -> str:
        if raw_status:
            norm = str(raw_status).strip().upper()
            alias_map = {
                "GRANTED": "GRANTED",
                "ALLOW": "GRANTED",
                "ALLOWED": "GRANTED",
                "DENIED": "DENIED",
                "BLOCKED": "DENIED",
                "PERMISSION_DENIED": "DENIED",
                "UNAVAILABLE": "UNAVAILABLE",
                "POSITION_UNAVAILABLE": "UNAVAILABLE",
                "NOT_SUPPORTED": "UNAVAILABLE",
                "TIMEOUT": "TIMEOUT",
                "TIMED_OUT": "TIMEOUT",
                "PROMPT": "PROMPT",
                "PENDING": "PENDING",
                "NOT_REQUESTED": "PENDING",
            }
            if norm in alias_map:
                return alias_map[norm]
        return "GRANTED" if has_coords else "PENDING"

    @staticmethod
    def parse_valid_coordinates(
        location: Optional[Dict[str, Any]],
    ) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        if not isinstance(location, dict):
            return None, None, None
        raw_lat = location.get("latitude")
        raw_lon = location.get("longitude")
        if raw_lat is None or raw_lon is None:
            return None, None, None
        try:
            lat = float(raw_lat)
            lon = float(raw_lon)
        except (TypeError, ValueError):
            return None, None, None
        if not (math.isfinite(lat) and math.isfinite(lon)):
            return None, None, None
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return None, None, None

        acc = None
        raw_acc = location.get("accuracy_meters") if location.get("accuracy_meters") is not None else location.get("accuracy")
        if raw_acc is not None:
            try:
                acc_val = float(raw_acc)
                if math.isfinite(acc_val) and acc_val >= 0:
                    acc = round(acc_val, 2)
            except (TypeError, ValueError):
                acc = None
        return round(lat, 6), round(lon, 6), acc

    @staticmethod
    def parse_captured_timestamp(raw_ts: Any) -> Optional[datetime]:
        if isinstance(raw_ts, datetime):
            return raw_ts if raw_ts.tzinfo else raw_ts.replace(tzinfo=timezone.utc)
        if isinstance(raw_ts, (int, float)) and math.isfinite(float(raw_ts)):
            sec = float(raw_ts) / 1000.0 if float(raw_ts) > 1e12 else float(raw_ts)
            return datetime.fromtimestamp(sec, tz=timezone.utc)
        if isinstance(raw_ts, str) and raw_ts.strip():
            try:
                dt = datetime.fromisoformat(raw_ts.strip().replace("Z", "+00:00"))
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                return None
        return None

    @staticmethod
    def generate_captcha() -> Dict[str, str]:
        """Generates a random 6-character Captcha string and token."""
        chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        code = "".join(random.choices(chars, k=6))
        captcha_token = str(uuid.uuid4())
        return {
            "captcha_token": captcha_token,
            "captcha_code": code,
            "captcha_svg": (
                "<svg width='120' height='40' xmlns='http://www.w3.org/2000/svg'>"
                "<rect width='100%' height='100%' fill='#F1F5F9'/>"
                f"<text x='15' y='28' font-family='monospace' font-size='22' font-weight='900' "
                f"fill='#0F172A' letter-spacing='4'>{code}</text></svg>"
            ),
        }

    @staticmethod
    async def evaluate_risk(
        db: AsyncSession,
        mobile_number: str,
        public_ip: str,
        device_fingerprint: str,
        vpn_detected: bool = False,
        proxy_detected: bool = False,
        tor_detected: bool = False,
        location: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Calculates risk score (0-100) and returns recommended action."""
        score = 0
        risk_factors = []

        if tor_detected:
            score += 60
            risk_factors.append("TOR Exit Node Detected")
        elif vpn_detected or proxy_detected:
            score += 35
            risk_factors.append("VPN / Proxy Connection Detected")

        t_stmt = select(TrustedDeviceModel).where(
            TrustedDeviceModel.device_fingerprint == device_fingerprint,
            TrustedDeviceModel.is_active == True,
            TrustedDeviceModel.expires_at > datetime.now(timezone.utc),
        )
        trusted = (await db.execute(t_stmt)).scalars().first()
        if not trusted:
            score += 20
            risk_factors.append("Unrecognized Device Fingerprint")

        f_stmt = select(FailedLoginAttemptModel).where(
            FailedLoginAttemptModel.mobile_number == mobile_number
        )
        failed_attempt = (await db.execute(f_stmt)).scalars().first()
        if failed_attempt and failed_attempt.failed_count >= 3:
            score += 30
            risk_factors.append(f"Multiple Failed Login Attempts ({failed_attempt.failed_count})")

        if location and location.get("country") and location.get("country") != "India":
            score += 25
            risk_factors.append(f"International Login Location ({location.get('country')})")

        if score >= 75:
            risk_level = "CRITICAL"
            action = "BLOCK"
        elif score >= 50:
            risk_level = "HIGH"
            action = "REQUIRE_MFA"
        elif score >= 25:
            risk_level = "MEDIUM"
            action = "OTP_VERIFICATION"
        else:
            risk_level = "LOW"
            action = "ALLOW"

        assessment_id = f"RISK-{uuid.uuid4().hex[:12].upper()}"
        risk_record = RiskAssessmentModel(
            tenant_id=DEFAULT_TENANT_ID,
            assessment_id=assessment_id,
            score=min(100, score),
            risk_level=risk_level,
            recommended_action=action,
            risk_factors={
                "factors": risk_factors,
                "vpn": vpn_detected,
                "proxy": proxy_detected,
                "tor": tor_detected,
            },
        )
        db.add(risk_record)
        await db.commit()

        return {
            "assessment_id": assessment_id,
            "risk_score": min(100, score),
            "risk_level": risk_level,
            "recommended_action": action,
            "risk_factors": risk_factors,
        }

    @staticmethod
    async def record_telemetry(
        db: AsyncSession,
        user_id: Optional[uuid.UUID],
        telemetry: Dict[str, Any],
        *,
        tenant_id: Optional[uuid.UUID] = None,
        company_id: Optional[uuid.UUID] = None,
        client_ip: str = "127.0.0.1",
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Stores client hardware, network, browser & fingerprint telemetry safely."""
        await EnterpriseAuthService.ensure_auth_location_schema(db)
        effective_tenant = tenant_id or DEFAULT_TENANT_ID
        ua_info = EnterpriseAuthService.parse_user_agent(user_agent, telemetry)
        try:
            fp = telemetry.get("fingerprint", {}) if isinstance(telemetry.get("fingerprint"), dict) else {}
            fp_hash = fp.get("hash") or hashlib.sha256(
                f"{user_id or 'anon'}:{ua_info['user_agent']}:{telemetry.get('display', {})}".encode("utf-8")
            ).hexdigest()

            fp_stmt = select(DeviceFingerprintModel).where(DeviceFingerprintModel.fingerprint_hash == fp_hash)
            existing_fp = (await db.execute(fp_stmt)).scalars().first()
            loc_dict = telemetry.get("location") if isinstance(telemetry.get("location"), dict) else {}
            disp_dict = telemetry.get("display") if isinstance(telemetry.get("display"), dict) else {}
            brow_dict = telemetry.get("browser") if isinstance(telemetry.get("browser"), dict) else {}
            dev_dict = telemetry.get("device") if isinstance(telemetry.get("device"), dict) else {}

            if not existing_fp:
                new_fp = DeviceFingerprintModel(
                    tenant_id=effective_tenant,
                    company_id=company_id,
                    fingerprint_hash=fp_hash,
                    ip_address=client_ip[:50],
                    canvas_hash=fp.get("canvas"),
                    webgl_hash=fp.get("webgl"),
                    audio_hash=fp.get("audio"),
                    fonts_hash=fp.get("fonts"),
                    screen_geometry=disp_dict.get("geometry"),
                    timezone=loc_dict.get("timezone"),
                    language=brow_dict.get("language"),
                    os=f"{ua_info['os_name']} {ua_info['os_version']}".strip()[:50],
                    browser=f"{ua_info['browser_name']} {ua_info['browser_version']}".strip()[:50],
                )
                db.add(new_fp)
            else:
                existing_fp.ip_address = client_ip[:50]
                existing_fp.os = f"{ua_info['os_name']} {ua_info['os_version']}".strip()[:50]
                existing_fp.browser = f"{ua_info['browser_name']} {ua_info['browser_version']}".strip()[:50]

            dev_id = dev_dict.get("id") or f"DEV-{fp_hash[:16]}"
            dev_stmt = select(DeviceRegistryModel).where(DeviceRegistryModel.device_id == dev_id)
            existing_dev = (await db.execute(dev_stmt)).scalars().first()
            if not existing_dev:
                new_dev = DeviceRegistryModel(
                    tenant_id=effective_tenant,
                    company_id=company_id,
                    device_id=dev_id,
                    user_id=user_id,
                    device_type=ua_info["device_type"][:50],
                    manufacturer=dev_dict.get("manufacturer"),
                    model=ua_info["device_model"][:100],
                    os_name=ua_info["os_name"][:100],
                    os_version=ua_info["os_version"][:50],
                    cpu_cores=dev_dict.get("cpu_cores"),
                    ram_gb=dev_dict.get("ram_gb"),
                    touch_support=bool(dev_dict.get("touch_support", False)),
                    webauthn_support=bool(dev_dict.get("webauthn_support", False)),
                )
                db.add(new_dev)
            else:
                if user_id and not existing_dev.user_id:
                    existing_dev.user_id = user_id
                existing_dev.device_type = ua_info["device_type"][:50]
                existing_dev.model = ua_info["device_model"][:100]
                existing_dev.os_name = ua_info["os_name"][:100]
                existing_dev.os_version = ua_info["os_version"][:50]

            # Persist BrowserRegistryModel
            b_hash = hashlib.sha256(
                f"{ua_info['browser_name']}:{ua_info['browser_version']}:{ua_info['user_agent']}".encode("utf-8")
            ).hexdigest()[:24]
            browser_id = f"BRW-{b_hash}"
            br_stmt = select(BrowserRegistryModel).where(BrowserRegistryModel.browser_id == browser_id)
            existing_br = (await db.execute(br_stmt)).scalars().first()
            if not existing_br:
                db.add(
                    BrowserRegistryModel(
                        tenant_id=effective_tenant,
                        company_id=company_id,
                        user_id=user_id,
                        browser_id=browser_id,
                        browser_name=ua_info["browser_name"][:100],
                        browser_version=ua_info["browser_version"][:50],
                        engine=ua_info["engine"][:100],
                        user_agent=ua_info["user_agent"] or "Unknown",
                    )
                )

            await db.commit()
            return {"fingerprint_hash": fp_hash, "device_id": dev_id, "browser_id": browser_id, "ua": ua_info}
        except Exception as e:
            logger.warning(f"Telemetry recording notice: {e}")
            try:
                await db.rollback()
            except Exception:
                pass
            return {"ua": ua_info}

    @staticmethod
    async def record_login_event(
        db: AsyncSession,
        *,
        user_id: uuid.UUID,
        tenant_id: uuid.UUID,
        company_id: Optional[uuid.UUID],
        tenant_ref_id: Optional[int],
        company_ref_id: Optional[int],
        retailer_ref_id: Optional[int],
        user_type_ref_id: Optional[int],
        session_id: str,
        correlation_id: str,
        trace_id: str,
        login_method: str,
        public_ip: str,
        user_agent: Optional[str],
        device_fingerprint: Optional[str] = None,
        risk_info: Optional[Dict[str, Any]] = None,
        telemetry: Optional[Dict[str, Any]] = None,
        details: Optional[Dict[str, Any]] = None,
        defer_notification: bool = False,
    ) -> LoginHistoryModel:
        """
        Records a login event in enterprise_login_history and persists device/browser/location telemetry.
        """
        await EnterpriseAuthService.ensure_auth_location_schema(db)
        tele = telemetry if isinstance(telemetry, dict) else {}
        ua_info = EnterpriseAuthService.parse_user_agent(user_agent, tele)
        loc_dict = tele.get("location") if isinstance(tele.get("location"), dict) else {}
        tz_name = str(loc_dict.get("timezone") or "Asia/Kolkata").strip()[:100] or "Asia/Kolkata"

        lat, lon, acc = EnterpriseAuthService.parse_valid_coordinates(loc_dict)
        has_coords = lat is not None and lon is not None
        perm_status = EnterpriseAuthService.normalize_permission_status(
            loc_dict.get("permission_status") or loc_dict.get("permissionStatus"),
            has_coords=has_coords,
        )
        if perm_status != "GRANTED":
            lat, lon, acc = None, None, None
            has_coords = False

        captured_at = EnterpriseAuthService.parse_captured_timestamp(
            loc_dict.get("captured_at") or loc_dict.get("timestamp")
        )
        capture_source = "BROWSER_GPS" if has_coords else "NONE"

        city = None
        district = None
        state = None
        country = None
        postal_code = None
        address = None
        location_source = "UNAVAILABLE"
        if has_coords:
            geo = await KycDocumentReaderService.reverse_geocode_coordinates(lat, lon)
            city = (geo.get("city") or loc_dict.get("city") or None)
            district = (geo.get("district") or loc_dict.get("district") or None)
            state = (geo.get("state") or loc_dict.get("state") or None)
            country = (geo.get("country") or loc_dict.get("country") or None)
            postal_code = (geo.get("postal_code") or loc_dict.get("postal_code") or None)
            address = (geo.get("formatted_address") or loc_dict.get("address") or None)
            location_source = "GPS_VERIFIED"
            if not captured_at:
                captured_at = datetime.now(timezone.utc)
        elif perm_status != "PENDING":
            ip_geo = await EnterpriseAuthService.resolve_approximate_ip_location(public_ip)
            if ip_geo:
                city = ip_geo.get("city")
                district = ip_geo.get("district")
                state = ip_geo.get("state")
                country = ip_geo.get("country")
                postal_code = ip_geo.get("postal_code")
                location_source = "IP_APPROXIMATE"

        await EnterpriseAuthService.record_telemetry(
            db,
            user_id=user_id,
            telemetry=tele,
            tenant_id=tenant_id,
            company_id=company_id,
            client_ip=public_ip,
            user_agent=user_agent,
        )

        # Idempotent lookup by session_id
        existing_hist = (
            await db.execute(select(LoginHistoryModel).where(LoginHistoryModel.session_id == session_id))
        ).scalars().first()
        if existing_hist:
            return existing_hist

        event_uuid = uuid.uuid4()
        history = LoginHistoryModel(
            public_id=event_uuid,
            tenant_id=tenant_id,
            company_id=company_id,
            tenant_ref_id=tenant_ref_id,
            company_ref_id=company_ref_id,
            retailer_ref_id=retailer_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_id=user_id,
            session_id=session_id,
            correlation_id=correlation_id,
            trace_id=trace_id,
            request_id=f"REQ-{uuid.uuid4().hex[:8]}",
            login_method=login_method,
            success=True,
            risk_score=(risk_info or {}).get("risk_score", 5),
            risk_level=(risk_info or {}).get("risk_level", "LOW"),
            public_ip=public_ip[:45],
            city=city[:100] if city else None,
            district=district[:100] if district else None,
            state=state[:100] if state else None,
            country=country[:100] if country else None,
            postal_code=postal_code[:20] if postal_code else None,
            latitude=lat,
            longitude=lon,
            location_accuracy=acc,
            location_address=address,
            location_captured_at=captured_at,
            location_permission_status=perm_status,
            capture_source=capture_source,
            location_source=location_source,
            device_fingerprint=(device_fingerprint or "DEV-FP-HASH")[:255],
            device_type=ua_info["device_type"][:50],
            device_model=ua_info["device_model"][:150],
            browser=ua_info["browser_name"][:100],
            browser_version=ua_info["browser_version"][:100],
            os_name=ua_info["os_name"][:100],
            os_version=ua_info["os_version"][:100],
            user_agent=ua_info["user_agent"],
            login_timezone=tz_name,
            email_notification_status="PENDING",
            details=details,
        )
        db.add(history)
        await db.flush()

        # Also upsert LocationHistoryModel for this login event when permission_status is resolved or provided
        if has_coords or perm_status != "PENDING":
            await EnterpriseAuthService._upsert_location_history(
                db=db,
                login_event=history,
                ua_info=ua_info,
                public_ip=public_ip,
                tz_name=tz_name,
                lat=lat,
                lon=lon,
                acc=acc,
                captured_at=captured_at,
                perm_status=perm_status,
                capture_source=capture_source,
                location_source=location_source,
                city=city,
                district=district,
                state=state,
                country=country,
                postal_code=postal_code,
                address=address,
            )

        await db.commit()
        await db.refresh(history)
        return history

    @staticmethod
    async def _upsert_location_history(
        *,
        db: AsyncSession,
        login_event: LoginHistoryModel,
        ua_info: Dict[str, Any],
        public_ip: str,
        tz_name: str,
        lat: Optional[float],
        lon: Optional[float],
        acc: Optional[float],
        captured_at: Optional[datetime],
        perm_status: str,
        capture_source: str,
        location_source: str,
        city: Optional[str],
        district: Optional[str],
        state: Optional[str],
        country: Optional[str],
        postal_code: Optional[str],
        address: Optional[str],
    ) -> LocationHistoryModel:
        loc_rec = (
            await db.execute(
                select(LocationHistoryModel).where(LocationHistoryModel.session_id == login_event.session_id)
            )
        ).scalars().first()
        if not loc_rec:
            loc_rec = LocationHistoryModel(
                public_id=uuid.uuid4(),
                tenant_id=login_event.tenant_id,
                company_id=login_event.company_id,
                tenant_ref_id=login_event.tenant_ref_id,
                company_ref_id=login_event.company_ref_id,
                retailer_ref_id=login_event.retailer_ref_id,
                user_id=login_event.user_id,
                login_event_id=login_event.public_id,
                session_id=login_event.session_id,
                country=country[:100] if country else None,
                state=state[:100] if state else None,
                district=district[:100] if district else None,
                city=city[:100] if city else None,
                postal_code=postal_code[:20] if postal_code else None,
                address=address,
                latitude=lat,
                longitude=lon,
                accuracy_meters=acc,
                captured_at=captured_at or datetime.now(timezone.utc),
                permission_status=perm_status[:50],
                capture_source=capture_source[:50],
                location_source=location_source[:50],
                timezone=tz_name[:100],
                device_type=ua_info["device_type"][:50],
                device_model=ua_info["device_model"][:150],
                os_name=ua_info["os_name"][:100],
                os_version=ua_info["os_version"][:100],
                browser_name=ua_info["browser_name"][:100],
                browser_version=ua_info["browser_version"][:100],
                user_agent=ua_info["user_agent"],
                ip_address=public_ip[:45],
            )
            db.add(loc_rec)
        else:
            # Update only if previous record had no GPS and new callback resolves status/coordinates
            if not (loc_rec.permission_status == "GRANTED" and loc_rec.latitude is not None):
                loc_rec.country = country[:100] if country else loc_rec.country
                loc_rec.state = state[:100] if state else loc_rec.state
                loc_rec.district = district[:100] if district else loc_rec.district
                loc_rec.city = city[:100] if city else loc_rec.city
                loc_rec.postal_code = postal_code[:20] if postal_code else loc_rec.postal_code
                loc_rec.address = address or loc_rec.address
                loc_rec.latitude = lat
                loc_rec.longitude = lon
                loc_rec.accuracy_meters = acc
                loc_rec.captured_at = captured_at or loc_rec.captured_at or datetime.now(timezone.utc)
                loc_rec.permission_status = perm_status[:50]
                loc_rec.capture_source = capture_source[:50]
                loc_rec.location_source = location_source[:50]
                loc_rec.timezone = tz_name[:100]
                loc_rec.device_type = ua_info["device_type"][:50]
                loc_rec.device_model = ua_info["device_model"][:150]
                loc_rec.os_name = ua_info["os_name"][:100]
                loc_rec.os_version = ua_info["os_version"][:100]
                loc_rec.browser_name = ua_info["browser_name"][:100]
                loc_rec.browser_version = ua_info["browser_version"][:100]
                loc_rec.user_agent = ua_info["user_agent"]
                loc_rec.ip_address = public_ip[:45]
        return loc_rec

    @staticmethod
    async def update_login_location_from_session(
        db: AsyncSession,
        *,
        auth_user_id: uuid.UUID,
        auth_tenant_id: Optional[uuid.UUID],
        session_id: Optional[str],
        login_event_id: Optional[str],
        telemetry: Dict[str, Any],
        public_ip: str,
        user_agent: Optional[str],
    ) -> Tuple[LoginHistoryModel, LocationHistoryModel, bool]:
        """
        Associates captured browser geolocation & device details with an authenticated login event.
        Enforces strict user & tenant ownership and deduplicates repeated callbacks.
        Returns (login_history, location_history, already_finalized).
        """
        await EnterpriseAuthService.ensure_auth_location_schema(db)
        conds = [LoginHistoryModel.user_id == auth_user_id]
        if auth_tenant_id:
            conds.append(LoginHistoryModel.tenant_id == auth_tenant_id)

        target_uuid: Optional[uuid.UUID] = None
        if login_event_id:
            try:
                target_uuid = uuid.UUID(str(login_event_id))
            except ValueError:
                target_uuid = None

        if session_id and target_uuid:
            conds.append(
                or_(
                    LoginHistoryModel.session_id == session_id,
                    LoginHistoryModel.public_id == target_uuid,
                )
            )
        elif session_id:
            conds.append(LoginHistoryModel.session_id == session_id)
        elif target_uuid:
            conds.append(LoginHistoryModel.public_id == target_uuid)
        else:
            raise ValueError("session_id or login_event_id is required to bind location.")

        stmt = select(LoginHistoryModel).where(*conds).order_by(LoginHistoryModel.id.desc())
        login_event = (await db.execute(stmt)).scalars().first()
        if not login_event:
            # Check if the session exists under another user/tenant -> security violation
            exists_other = None
            if session_id:
                exists_other = (
                    await db.execute(select(LoginHistoryModel.id).where(LoginHistoryModel.session_id == session_id))
                ).scalar_one_or_none()
            elif target_uuid:
                exists_other = (
                    await db.execute(select(LoginHistoryModel.id).where(LoginHistoryModel.public_id == target_uuid))
                ).scalar_one_or_none()
            if exists_other is not None:
                raise PermissionError("Access denied: login event belongs to a different user or tenant.")
            raise LookupError("Login session event not found.")

        ua_info = EnterpriseAuthService.parse_user_agent(user_agent, telemetry)
        loc_dict = telemetry.get("location") if isinstance(telemetry.get("location"), dict) else {}
        tz_name = str(loc_dict.get("timezone") or login_event.login_timezone or "Asia/Kolkata").strip()[:100]

        lat, lon, acc = EnterpriseAuthService.parse_valid_coordinates(loc_dict)
        has_coords = lat is not None and lon is not None
        perm_status = EnterpriseAuthService.normalize_permission_status(
            loc_dict.get("permission_status") or loc_dict.get("permissionStatus"),
            has_coords=has_coords,
        )
        if perm_status != "GRANTED":
            lat, lon, acc = None, None, None
            has_coords = False

        # Deduplicate repeated callbacks for an already-finalized login event
        existing_loc = (
            await db.execute(
                select(LocationHistoryModel).where(LocationHistoryModel.session_id == login_event.session_id)
            )
        ).scalars().first()
        already_finalized = bool(
            existing_loc is not None
            and login_event.location_permission_status in ("GRANTED", "DENIED", "UNAVAILABLE", "TIMEOUT")
            and (
                login_event.location_permission_status == "GRANTED"
                or perm_status != "GRANTED"
            )
        )
        if already_finalized:
            return login_event, existing_loc, True

        captured_at = (
            EnterpriseAuthService.parse_captured_timestamp(
                loc_dict.get("captured_at") or loc_dict.get("timestamp")
            )
            or datetime.now(timezone.utc)
        )
        capture_source = "BROWSER_GPS" if has_coords else "NONE"

        city = None
        district = None
        state = None
        country = None
        postal_code = None
        address = None
        location_source = "UNAVAILABLE"
        if has_coords:
            geo = await KycDocumentReaderService.reverse_geocode_coordinates(lat, lon)
            city = geo.get("city") or (str(loc_dict.get("city")).strip() if loc_dict.get("city") else None)
            district = geo.get("district") or (str(loc_dict.get("district")).strip() if loc_dict.get("district") else None)
            state = geo.get("state") or (str(loc_dict.get("state")).strip() if loc_dict.get("state") else None)
            country = geo.get("country") or (str(loc_dict.get("country")).strip() if loc_dict.get("country") else None)
            postal_code = geo.get("postal_code") or (
                str(loc_dict.get("postal_code")).strip() if loc_dict.get("postal_code") else None
            )
            address = geo.get("formatted_address") or (
                str(loc_dict.get("address")).strip() if loc_dict.get("address") else None
            )
            location_source = "GPS_VERIFIED"
        else:
            ip_geo = await EnterpriseAuthService.resolve_approximate_ip_location(public_ip)
            if ip_geo:
                city = ip_geo.get("city")
                district = ip_geo.get("district")
                state = ip_geo.get("state")
                country = ip_geo.get("country")
                postal_code = ip_geo.get("postal_code")
                location_source = "IP_APPROXIMATE"

        await EnterpriseAuthService.record_telemetry(
            db,
            user_id=auth_user_id,
            telemetry=telemetry,
            tenant_id=login_event.tenant_id,
            company_id=login_event.company_id,
            client_ip=public_ip,
            user_agent=user_agent,
        )

        # Update LoginHistoryModel with captured location + refined device/browser info
        login_event.public_ip = public_ip[:45]
        login_event.city = city[:100] if city else None
        login_event.district = district[:100] if district else None
        login_event.state = state[:100] if state else None
        login_event.country = country[:100] if country else None
        login_event.postal_code = postal_code[:20] if postal_code else None
        login_event.latitude = lat
        login_event.longitude = lon
        login_event.location_accuracy = acc
        login_event.location_address = address
        login_event.location_captured_at = captured_at
        login_event.location_permission_status = perm_status[:50]
        login_event.capture_source = capture_source[:50]
        login_event.location_source = location_source[:50]
        login_event.device_type = ua_info["device_type"][:50]
        login_event.device_model = ua_info["device_model"][:150]
        login_event.browser = ua_info["browser_name"][:100]
        login_event.browser_version = ua_info["browser_version"][:100]
        login_event.os_name = ua_info["os_name"][:100]
        login_event.os_version = ua_info["os_version"][:100]
        login_event.user_agent = ua_info["user_agent"]
        login_event.login_timezone = tz_name[:100]

        loc_rec = await EnterpriseAuthService._upsert_location_history(
            db=db,
            login_event=login_event,
            ua_info=ua_info,
            public_ip=public_ip,
            tz_name=tz_name,
            lat=lat,
            lon=lon,
            acc=acc,
            captured_at=captured_at,
            perm_status=perm_status,
            capture_source=capture_source,
            location_source=location_source,
            city=city,
            district=district,
            state=state,
            country=country,
            postal_code=postal_code,
            address=address,
        )

        await db.commit()
        await db.refresh(login_event)
        await db.refresh(loc_rec)
        return login_event, loc_rec, False

    @staticmethod
    async def dispatch_retailer_login_email(
        session_id: str,
        *,
        db_session: Optional[AsyncSession] = None,
        session_factory: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Idempotently sends the retailer login security email for a given login session_id.
        Uses an atomic status claim so duplicate notifications are prevented across concurrent callbacks.
        """
        owns_session = db_session is None
        factory = session_factory or AsyncSessionLocal
        db = db_session or factory()
        try:
            await EnterpriseAuthService.ensure_auth_location_schema(db)

            # Atomically claim email dispatch for this session_id
            claim_stmt = (
                update(LoginHistoryModel)
                .where(
                    LoginHistoryModel.session_id == session_id,
                    or_(
                        LoginHistoryModel.email_notification_status.is_(None),
                        LoginHistoryModel.email_notification_status == "PENDING",
                    ),
                )
                .values(email_notification_status="SENDING")
            )
            claim_res = await db.execute(claim_stmt)
            await db.commit()

            if (claim_res.rowcount or 0) == 0:
                return {"status": "SKIPPED_DUPLICATE", "delivered": False, "session_id": session_id}

            login_event = (
                await db.execute(select(LoginHistoryModel).where(LoginHistoryModel.session_id == session_id))
            ).scalars().first()
            if not login_event:
                return {"status": "NOT_FOUND", "delivered": False, "session_id": session_id}

            # Resolve retailer + registered email strictly server-side
            retailer = (
                await db.execute(
                    select(RetailerModel).where(
                        RetailerModel.public_id == login_event.user_id,
                        RetailerModel.is_deleted == False,
                    )
                )
            ).scalars().first()

            contact = (
                await db.execute(
                    select(RetailerContactModel).where(
                        RetailerContactModel.retailer_id == login_event.user_id,
                        RetailerContactModel.is_deleted == False,
                    )
                )
            ).scalars().first()

            auth_user = (
                await db.execute(select(AuthUserModel).where(AuthUserModel.user_id == login_event.user_id))
            ).scalars().first()

            recipient_email = None
            if contact and contact.email and "@" in contact.email:
                recipient_email = contact.email.strip()
            elif auth_user and auth_user.email and "@" in auth_user.email:
                recipient_email = auth_user.email.strip()

            if not recipient_email:
                login_event.email_notification_status = "SKIPPED"
                await db.commit()
                return {"status": "SKIPPED", "delivered": False, "reason": "No registered retailer email found"}

            retailer_name = (
                (retailer.owner_name if retailer and retailer.owner_name else None)
                or (retailer.store_name if retailer and retailer.store_name else None)
                or (contact.primary_contact if contact and contact.primary_contact else None)
                or (auth_user.full_name if auth_user and auth_user.full_name else None)
                or "Retailer Partner"
            )
            retailer_code = (
                (retailer.retailer_code if retailer and retailer.retailer_code else None)
                or (str(login_event.retailer_ref_id) if login_event.retailer_ref_id else str(login_event.user_id)[:8].upper())
            )

            company_ctx: Any = login_event.company_ref_id
            if login_event.company_id:
                comp = (
                    await db.execute(select(CompanyModel).where(CompanyModel.public_id == login_event.company_id))
                ).scalars().first()
                if comp:
                    company_ctx = comp

            res = await global_notification_platform_client.send_retailer_login_notification_email(
                recipient_email=recipient_email,
                retailer_name=retailer_name,
                retailer_id=retailer_code,
                login_timestamp=login_event.logged_in_at,
                timezone_name=login_event.login_timezone or "Asia/Kolkata",
                device_type=login_event.device_type,
                os_name=login_event.os_name,
                os_version=login_event.os_version,
                browser_name=login_event.browser,
                browser_version=login_event.browser_version,
                ip_address=login_event.public_ip,
                permission_status=login_event.location_permission_status,
                capture_source=login_event.capture_source,
                location_source=login_event.location_source,
                latitude=login_event.latitude,
                longitude=login_event.longitude,
                accuracy_meters=login_event.location_accuracy,
                location_address=login_event.location_address,
                city=login_event.city,
                district=login_event.district,
                state=login_event.state,
                country=login_event.country,
                postal_code=login_event.postal_code,
                company_context=company_ctx,
                idempotency_key=f"retailer_login_{session_id}",
            )

            status_str = str(res.get("status") or "FAILED").upper()
            if res.get("delivered") or status_str in ("SUCCESS", "SENT"):
                login_event.email_notification_status = "SENT"
                login_event.email_notified_at = datetime.now(timezone.utc)
                login_event.email_notification_id = str(res.get("notification_id") or "")[:150] or None
            elif status_str == "SIMULATED":
                login_event.email_notification_status = "SIMULATED"
                login_event.email_notified_at = datetime.now(timezone.utc)
            elif status_str == "SKIPPED":
                login_event.email_notification_status = "SKIPPED"
            else:
                login_event.email_notification_status = "FAILED"
            await db.commit()

            try:
                from app.application.notification_event_service import (
                    notification_event_service,
                    security_notification_event,
                )

                loc_parts = [p for p in (login_event.city, login_event.state, login_event.country) if p]
                loc_str = ", ".join(loc_parts) if loc_parts else "Verified Session"
                dev_str = login_event.device_type or login_event.os_name or "Web Portal"
                br_str = login_event.browser or "Browser"
                sec_msg = f"Your account was logged in from {loc_str}. Device: {dev_str} · Browser: {br_str}"
                sec_ev = security_notification_event(
                    user_id=login_event.user_id,
                    tenant_id=login_event.tenant_id or uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb"),
                    company_id=login_event.company_id,
                    event_ref=f"LOGIN-{session_id[:16].upper()}",
                    title="New Login Detected",
                    message=sec_msg,
                    security_action="LOGIN",
                    device_label=dev_str,
                    browser_label=br_str,
                    location_label=loc_str,
                    usertype_ref_id=login_event.user_type_ref_id,
                    user_ref_id=str(login_event.retailer_ref_id) if login_event.retailer_ref_id else None,
                    company_ref_id=login_event.company_ref_id,
                )
                await notification_event_service.emit_safe(db, sec_ev)
            except Exception:
                pass

            return res
        except Exception as exc:
            logger.error(f"[RETAILER LOGIN EMAIL ERROR] session={session_id}: {exc}")
            try:
                stmt_fail = (
                    update(LoginHistoryModel)
                    .where(LoginHistoryModel.session_id == session_id)
                    .values(email_notification_status="FAILED")
                )
                await db.execute(stmt_fail)
                await db.commit()
            except Exception:
                pass
            return {"status": "FAILED", "delivered": False, "detail": str(exc)}
        finally:
            if owns_session:
                await db.close()

    @staticmethod
    async def create_audit_entry(
        db: AsyncSession,
        user_id: Optional[uuid.UUID],
        session_id: str,
        ip_address: str,
        user_agent: str,
        status: str,
        details: Dict[str, Any],
        tenant_id: Optional[uuid.UUID] = None,
    ) -> None:
        """Writes audit entry to audit_login table."""
        audit = AuditLoginModel(
            tenant_id=tenant_id or DEFAULT_TENANT_ID,
            user_id=user_id,
            session_id=session_id,
            ip_address=ip_address,
            user_agent=user_agent,
            status=status,
            details=details,
        )
        db.add(audit)
        await db.commit()

    @staticmethod
    async def check_lockout(db: AsyncSession, mobile_number: str) -> Dict[str, Any]:
        """Checks if account is currently locked due to >= 5 failed login attempts in past 30 minutes."""
        now = datetime.now(timezone.utc)
        stmt = select(FailedLoginAttemptModel).where(FailedLoginAttemptModel.mobile_number == mobile_number)
        record = (await db.execute(stmt)).scalars().first()

        if not record:
            return {"is_locked": False, "failed_count": 0, "remaining_seconds": 0}

        if record.failed_count >= 5:
            last_failed = record.last_failed_at
            if last_failed.tzinfo is None:
                last_failed = last_failed.replace(tzinfo=timezone.utc)
            elapsed = (now - last_failed).total_seconds()
            lock_duration = 1800  # 30 minutes
            if elapsed < lock_duration:
                remaining_seconds = int(lock_duration - elapsed)
                return {
                    "is_locked": True,
                    "failed_count": record.failed_count,
                    "remaining_seconds": remaining_seconds,
                    "remaining_minutes": max(1, int(remaining_seconds / 60)),
                }
            else:
                record.failed_count = 0
                await db.commit()

        return {"is_locked": False, "failed_count": record.failed_count, "remaining_seconds": 0}

    @staticmethod
    async def record_failed_attempt(db: AsyncSession, mobile_number: str, ip_address: str) -> Dict[str, Any]:
        """Increments failed attempt counter for mobile_number and checks 30-min block threshold."""
        now = datetime.now(timezone.utc)
        stmt = select(FailedLoginAttemptModel).where(FailedLoginAttemptModel.mobile_number == mobile_number)
        record = (await db.execute(stmt)).scalars().first()

        if not record:
            record = FailedLoginAttemptModel(
                tenant_id=DEFAULT_TENANT_ID,
                mobile_number=mobile_number,
                ip_address=ip_address,
                failed_count=1,
                last_failed_at=now,
            )
            db.add(record)
        else:
            last_failed = record.last_failed_at
            if last_failed.tzinfo is None:
                last_failed = last_failed.replace(tzinfo=timezone.utc)
            elapsed = (now - last_failed).total_seconds()
            if elapsed > 1800:
                record.failed_count = 1
            else:
                record.failed_count += 1
            record.last_failed_at = now
            record.ip_address = ip_address

        await db.commit()

        is_locked = record.failed_count >= 5
        remaining_seconds = 1800 if is_locked else 0
        return {
            "failed_count": record.failed_count,
            "attempts_remaining": max(0, 5 - record.failed_count),
            "is_locked": is_locked,
            "remaining_seconds": remaining_seconds,
            "remaining_minutes": int(remaining_seconds / 60),
        }

    @staticmethod
    async def reset_failed_attempts(db: AsyncSession, mobile_number: str) -> None:
        """Resets failed attempts count upon successful login."""
        stmt = select(FailedLoginAttemptModel).where(FailedLoginAttemptModel.mobile_number == mobile_number)
        record = (await db.execute(stmt)).scalars().first()
        if record:
            record.failed_count = 0
            await db.commit()
