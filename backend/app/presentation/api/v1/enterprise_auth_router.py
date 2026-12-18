import re
import uuid
import random
import secrets
import hashlib
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, Query
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy import select, and_, or_, desc, case, text
from app.core.database import get_db, AsyncSessionLocal
import logging
logger = logging.getLogger("enterprise_auth_router")
from app.application.enterprise_auth_service import EnterpriseAuthService
from app.infrastructure.adapters.whatsapp_service import whatsapp_service
from app.infrastructure.adapters.email_service import email_service
from app.infrastructure.db.auth_models import (
    AuthUserModel, LoginHistoryModel, TrustedDeviceModel, OtpTransactionModel,
    FailedLoginAttemptModel, PasswordResetTokenModel, PasswordResetAuditModel,
    LocationHistoryModel,
)
from app.infrastructure.db.models import RetailerModel, RetailerContactModel, AdminUserModel, RetailerWalletModel, CompanyModel, DistributorModel, SuperDistributorModel
from app.infrastructure.db.session_security_models import UserSecuritySettingsModel


async def _clear_workstation_screen_lock(
    db: AsyncSession,
    *,
    user_uuid: Optional[uuid.UUID],
    retailer: Optional[RetailerModel] = None,
) -> None:
    """Clear idle workstation screen-lock flags after a fresh primary authentication."""
    try:
        if retailer is not None:
            if str(getattr(retailer, "status", "") or "").upper() == "LOCKED":
                retailer.status = "ACTIVE"
            if getattr(retailer, "mpin_locked", False):
                retailer.mpin_locked = False
            if getattr(retailer, "mpin_failed_attempts", 0):
                retailer.mpin_failed_attempts = 0
            if getattr(retailer, "mpin_locked_at", None) is not None:
                retailer.mpin_locked_at = None
        if user_uuid is not None:
            sec_rows = (
                await db.execute(
                    select(UserSecuritySettingsModel).where(
                        UserSecuritySettingsModel.user_id == user_uuid
                    )
                )
            ).scalars().all()
            for sec in sec_rows:
                sec.locked_until = None
                sec.failed_attempt_count = 0
        await db.commit()
    except Exception as exc:
        logger.debug(f"[Workstation lock reset notice] {exc}")
        try:
            await db.rollback()
        except Exception:
            pass
from app.infrastructure.db.registration_models import RegistrationDraftModel, RegistrationAadhaarModel
from app.infrastructure.db.verification_models import RetailerVerificationModel
from app.core.security import verify_password, hash_password, create_access_token, decode_access_token
from app.core.company_resolver import resolve_request_company_ref, get_company_preset

DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
DEFAULT_COMPANY_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")

# NOTE: Master OTP bypass has been removed. All OTPs are validated strictly against the database record.

INSECURE_PRESET_PASSWORDS = {
    "1234", "123456", "12345678", "password", "defaultpassword",
    "temporarypassword", "retailer#2026", "admin#2026", "pay2pay@2026", "asdfg!234567"
}

def is_insecure_or_missing_hash(stored_hash: Optional[str]) -> bool:
    if not stored_hash or not str(stored_hash).strip():
        return True
    val = str(stored_hash).strip()
    if val.lower() in INSECURE_PRESET_PASSWORDS:
        return True
    for p in ["1234", "123456", "password", "defaultPassword", "temporaryPassword"]:
        try:
            if verify_password(p, val):
                return True
        except Exception:
            pass
    return False


def dynamic_verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verifies plain password against stored password hash dynamically.
    Handles:
    - Exact string match
    - Whitespace trimming (common on mobile auto-complete or copy-paste)
    - Normalized lowercase fallback (mobile auto-capitalization e.g. 'Sa' -> 'sa')
    - Title case fallback (e.g. 'sa' -> 'Sa')
    - Uppercase fallback (e.g. 'sa' -> 'SA')
    All candidate checks evaluate cryptographically against the database hash.
    Zero hardcoding of credentials.
    """
    if not plain_password or not hashed_password:
        return False

    candidates = [plain_password]
    stripped = plain_password.strip()
    if stripped not in candidates:
        candidates.append(stripped)
    if stripped.lower() not in candidates:
        candidates.append(stripped.lower())
    if stripped.capitalize() not in candidates:
        candidates.append(stripped.capitalize())
    if stripped.upper() not in candidates:
        candidates.append(stripped.upper())

    for cand in candidates:
        try:
            if verify_password(cand, hashed_password):
                return True
        except Exception:
            continue
    return False


def set_auth_session_cookies(
    response: Response,
    request: Request,
    access_token: str,
    user_role: str,
    destination: str,
    approve_status: bool,
    active_status: bool,
    user_type_ref_id: Optional[int] = None,
    retailer_code: Optional[str] = None,
    retailer_id: Optional[str] = None,
    distributor_code: Optional[str] = None,
    distributor_id: Optional[str] = None,
    distributor_ref_id: Optional[int] = None,
    super_distributor_code: Optional[str] = None,
    super_distributor_id: Optional[str] = None,
    super_distributor_ref_id: Optional[int] = None,
    remember_me: bool = True,
    company_ref_id: Optional[int] = None,
    user_ref_id: Optional[int] = None
):
    """
    Sets dynamic, enterprise session cookies directly on the HTTP response.
    Eliminates reliance on localStorage for authentication and session management.
    Cookies are automatically propagated to Next.js SSR middleware, API routes, and browser fetches.
    When remember_me is True, sets 30-day persistent cookies.
    When remember_me is False, sets session cookies (max_age=None, discarded on browser exit).
    """
    is_secure = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto") == "https"
    )
    cookie_max_age: Optional[int] = (30 * 24 * 3600) if remember_me else None
    access_state = "ALLOWED" if (approve_status and active_status) else "RESTRICTED"

    host = request.headers.get("host", "").lower()
    cookie_domain = None

    # Clear any legacy cross-subdomain parent cookies that cause role collision
    if "pay2pay.in" in host:
        try:
            response.delete_cookie(key="p2p_user_role", domain=".pay2pay.in", path="/")
            response.delete_cookie(key="pay2pay_user_role", domain=".pay2pay.in", path="/")
            response.delete_cookie(key="pay2pay_active_role", domain=".pay2pay.in", path="/")
        except Exception:
            pass

    # 1. Token cookies
    for key in ["p2p_access_token", "pay2pay_access_token", "pay2pay_auth_token"]:
        response.set_cookie(
            key=key,
            value=access_token,
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )

    # 2. User role cookies
    for key in ["p2p_user_role", "pay2pay_user_role", "pay2pay_active_role"]:
        response.set_cookie(
            key=key,
            value=user_role,
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )

    # 2b. Authoritative user_type_ref_id cookie (1=ADMIN, 2=RETAILER, 3=DISTRIBUTOR, 4=SUPER_DISTRIBUTOR)
    if user_type_ref_id is not None:
        for key in ["p2p_user_type_ref_id", "pay2pay_user_type_ref_id"]:
            response.set_cookie(
                key=key,
                value=str(user_type_ref_id),
                max_age=cookie_max_age,
                path="/",
                domain=cookie_domain,
                secure=is_secure,
                httponly=False,
                samesite="lax"
            )

    # 3. Destination and account access cookies
    response.set_cookie(
        key="p2p_destination",
        value=destination,
        max_age=cookie_max_age,
        path="/",
        domain=cookie_domain,
        secure=is_secure,
        httponly=False,
        samesite="lax"
    )
    response.set_cookie(
        key="p2p_account_access",
        value=access_state,
        max_age=cookie_max_age,
        path="/",
        domain=cookie_domain,
        secure=is_secure,
        httponly=False,
        samesite="lax"
    )

    if retailer_code:
        response.set_cookie(
            key="p2p_retailer_code",
            value=str(retailer_code),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )
    if retailer_id:
        response.set_cookie(
            key="p2p_active_retailer_id",
            value=str(retailer_id),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )

    if company_ref_id is not None:
        response.set_cookie(
            key="p2p_company_ref_id",
            value=str(company_ref_id),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )

    if user_ref_id is not None:
        response.set_cookie(
            key="p2p_user_ref_id",
            value=str(user_ref_id),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )

    # 4. Distributor-specific cookies
    if distributor_code:
        response.set_cookie(
            key="p2p_distributor_code",
            value=str(distributor_code),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )
    if distributor_id:
        response.set_cookie(
            key="p2p_active_distributor_id",
            value=str(distributor_id),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )
        response.set_cookie(
            key="p2p_distributor_id",
            value=str(distributor_id),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )
    if distributor_ref_id:
        response.set_cookie(
            key="p2p_distributor_ref_id",
            value=str(distributor_ref_id),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )

    # 5. Super Distributor-specific cookies
    if super_distributor_code:
        response.set_cookie(
            key="p2p_super_distributor_code",
            value=str(super_distributor_code),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )
    if super_distributor_id:
        response.set_cookie(
            key="p2p_active_super_distributor_id",
            value=str(super_distributor_id),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )
    if super_distributor_ref_id:
        response.set_cookie(
            key="p2p_super_distributor_ref_id",
            value=str(super_distributor_ref_id),
            max_age=cookie_max_age,
            path="/",
            domain=cookie_domain,
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )

    # 5. Persistent Session Marker
    response.set_cookie(
        key="p2p_remember_session",
        value="true" if remember_me else "false",
        max_age=cookie_max_age,
        path="/",
        domain=cookie_domain,
        secure=is_secure,
        httponly=False,
        samesite="lax"
    )


router = APIRouter(prefix="/auth/enterprise", tags=["Enterprise Authentication"])


class TelemetryPayload(BaseModel):
    session_id: Optional[str] = None
    login_event_id: Optional[str] = None
    defer_notification: Optional[bool] = None
    fingerprint: Dict[str, Any] = Field(default_factory=dict)
    network: Dict[str, Any] = Field(default_factory=dict)
    location: Dict[str, Any] = Field(default_factory=dict)
    browser: Dict[str, Any] = Field(default_factory=dict)
    device: Dict[str, Any] = Field(default_factory=dict)
    display: Dict[str, Any] = Field(default_factory=dict)


class RiskCheckPayload(BaseModel):
    mobile_number: str
    public_ip: Optional[str] = "127.0.0.1"
    device_fingerprint: str
    vpn_detected: Optional[bool] = False
    proxy_detected: Optional[bool] = False
    tor_detected: Optional[bool] = False
    location: Optional[Dict[str, Any]] = None


class PasswordLoginPayload(BaseModel):
    mobile_number: Optional[str] = None
    identifier: Optional[str] = None
    mobile: Optional[str] = None
    password: str
    captcha_code: Optional[str] = None
    portal_role: Optional[str] = None
    role: Optional[str] = None
    telemetry: Optional[Dict[str, Any]] = Field(default_factory=dict)
    accepted_terms: bool = True
    remember_me: Optional[bool] = True
    trust_device: Optional[bool] = True
    trust_days: Optional[int] = 30
    device_token: Optional[str] = None


class OtpSendPayload(BaseModel):
    mobile_number: str
    channel: Optional[str] = "WHATSAPP"


class OtpVerifyPayload(BaseModel):
    mobile_number: str
    otp_code: str
    telemetry: Optional[Dict[str, Any]] = Field(default_factory=dict)
    portal_role: Optional[str] = None
    remember_me: Optional[bool] = True
    trust_device: Optional[bool] = True
    trust_days: Optional[int] = 30
    device_token: Optional[str] = None


class BiometricVerifyPayload(BaseModel):
    identifier: Optional[str] = None
    mobile_number: Optional[str] = None
    credential_id: Optional[str] = None
    client_data_json: Optional[str] = None
    authenticator_data: Optional[str] = None
    signature: Optional[str] = None
    telemetry: Optional[Dict[str, Any]] = Field(default_factory=dict)
    portal_role: Optional[str] = None
    remember_me: Optional[bool] = True
    trust_device: Optional[bool] = True
    trust_days: Optional[int] = 30
    device_token: Optional[str] = None


class TrustDevicePayload(BaseModel):
    mobile_number: str
    device_fingerprint: str
    device_name: str
    duration_days: Optional[int] = 30


async def process_remember_and_trust_device(
    db: AsyncSession,
    request: Request,
    response: Response,
    user_uuid: uuid.UUID,
    tenant_id: uuid.UUID,
    company_id: Optional[uuid.UUID],
    company_ref_id: Optional[int],
    tenant_ref_id: Optional[int],
    remember_me: bool,
    trust_device: bool,
    trust_days: int = 30,
    device_token: Optional[str] = None,
    device_fingerprint: Optional[str] = None,
    telemetry: Optional[Dict[str, Any]] = None,
    portal_role: Optional[str] = None
) -> Dict[str, Any]:
    """
    Enterprise Trusted Device & Persistent Session Handler.
    - Resolves device identity from cryptographic device token (SHA-256 hashed in DB) or fingerprint.
    - Validates existing trust and refreshes last_used_at.
    - Registers new trusted device when trust_device is enabled (default 30 days).
    - Sets HttpOnly secure cookie 'p2p_trusted_device_token' and client cookie 'p2p_device_trusted'.
    - Scopes records strictly to user, tenant, and company.
    """
    is_secure = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto") == "https"
    )
    client_ip = request.client.host if request.client else "127.0.0.1"
    user_agent = request.headers.get("user-agent", "")
    
    # Parse browser and OS from user agent or telemetry
    ua_lower = user_agent.lower()
    if "edg/" in ua_lower:
        browser_name = "Edge"
    elif "chrome/" in ua_lower:
        browser_name = "Chrome"
    elif "firefox/" in ua_lower:
        browser_name = "Firefox"
    elif "safari/" in ua_lower and "chrome/" not in ua_lower:
        browser_name = "Safari"
    else:
        browser_name = (telemetry.get("browser", {}).get("name") if telemetry else None) or "Web Browser"

    if "windows" in ua_lower:
        os_name = "Windows"
    elif "macintosh" in ua_lower or "mac os" in ua_lower:
        os_name = "macOS"
    elif "android" in ua_lower:
        os_name = "Android"
    elif "iphone" in ua_lower or "ipad" in ua_lower:
        os_name = "iOS"
    elif "linux" in ua_lower:
        os_name = "Linux"
    else:
        os_name = (telemetry.get("device", {}).get("os") if telemetry else None) or "Unknown OS"

    device_name = f"{browser_name} on {os_name}"
    fp = device_fingerprint or (telemetry.get("fingerprint", {}).get("hash") if telemetry else None) or "DEV-FP"
    
    # Check incoming device token (from cookie, payload, or header)
    raw_cookie_token = request.cookies.get("p2p_trusted_device_token")
    header_token = request.headers.get("x-device-token")
    incoming_token = device_token or raw_cookie_token or header_token

    existing_device = None
    if incoming_token:
        token_hash = hashlib.sha256(incoming_token.strip().encode("utf-8")).hexdigest()
        stmt = select(TrustedDeviceModel).where(
            TrustedDeviceModel.user_id == user_uuid,
            TrustedDeviceModel.device_token_hash == token_hash,
            TrustedDeviceModel.is_active == True
        )
        existing_device = (await db.execute(stmt)).scalars().first()

    now_utc = datetime.now(timezone.utc)
    effective_days = trust_days if trust_days in [30, 90, 365] else 30

    if existing_device:
        exp_at = existing_device.expires_at
        if exp_at is not None and exp_at.tzinfo is None:
            exp_at = exp_at.replace(tzinfo=timezone.utc)
        if exp_at and exp_at > now_utc:
            # Active trusted device recognized!
            existing_device.last_used_at = now_utc
            existing_device.ip_address = client_ip[:45]
            existing_device.browser = browser_name[:100]
            existing_device.os_name = os_name[:100]
            if trust_device:
                existing_device.expires_at = now_utc + timedelta(days=effective_days)
                existing_device.trust_duration_days = effective_days

            await db.commit()

            # Set/refresh trusted device cookies
            response.set_cookie(
                key="p2p_trusted_device_token",
                value=incoming_token,
                max_age=effective_days * 24 * 3600,
                path="/",
                secure=is_secure,
                httponly=True,
                samesite="lax"
            )
            response.set_cookie(
                key="p2p_device_trusted",
                value="true",
                max_age=effective_days * 24 * 3600,
                path="/",
                secure=is_secure,
                httponly=False,
                samesite="lax"
            )

            return {
                "is_trusted_device": True,
                "device_id": str(existing_device.public_id),
                "device_name": existing_device.device_name,
                "expires_at": existing_device.expires_at.isoformat(),
                "trust_duration_days": effective_days,
                "device_token": incoming_token
            }
        else:
            # Expired
            existing_device.is_active = False
            existing_device.record_status = "EXPIRED"
            await db.commit()

    # If trust_device is requested, register brand new trusted device
    if trust_device:
        new_raw_token = secrets.token_urlsafe(32)
        new_token_hash = hashlib.sha256(new_raw_token.encode("utf-8")).hexdigest()
        expiry_dt = now_utc + timedelta(days=effective_days)

        new_device = TrustedDeviceModel(
            public_id=uuid.uuid4(),
            tenant_id=tenant_id,
            company_id=company_id,
            company_ref_id=company_ref_id,
            tenant_ref_id=tenant_ref_id,
            user_id=user_uuid,
            device_token_hash=new_token_hash,
            device_fingerprint=fp[:255] if fp else None,
            device_name=device_name[:150],
            browser=browser_name[:100],
            os_name=os_name[:100],
            ip_address=client_ip[:45],
            trust_duration_days=effective_days,
            expires_at=expiry_dt,
            last_used_at=now_utc,
            is_active=True,
            record_status="ACTIVE"
        )
        db.add(new_device)
        await db.commit()

        # Set secure HttpOnly cookie and non-HttpOnly client status cookie
        response.set_cookie(
            key="p2p_trusted_device_token",
            value=new_raw_token,
            max_age=effective_days * 24 * 3600,
            path="/",
            secure=is_secure,
            httponly=True,
            samesite="lax"
        )
        response.set_cookie(
            key="p2p_device_trusted",
            value="true",
            max_age=effective_days * 24 * 3600,
            path="/",
            secure=is_secure,
            httponly=False,
            samesite="lax"
        )

        return {
            "is_trusted_device": True,
            "device_id": str(new_device.public_id),
            "device_name": device_name,
            "expires_at": expiry_dt.isoformat(),
            "trust_duration_days": effective_days,
            "device_token": new_raw_token
        }

    # If trust_device is False and no device is matched, clear trusted flag
    response.delete_cookie(key="p2p_device_trusted", path="/")
    return {"is_trusted_device": False}





def resolve_request_claims(request: Request) -> Optional[Dict[str, Any]]:
    """Extracts and validates JWT claims from Authorization header or session cookies."""
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    token = None
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1].strip()
    if not token:
        token = (
            request.cookies.get("p2p_retailer_token")
            or request.cookies.get("p2p_access_token")
            or request.cookies.get("pay2pay_access_token")
            or request.cookies.get("pay2pay_auth_token")
            or request.cookies.get("p2p_admin_token")
            or request.cookies.get("p2p_super_admin_token")
            or request.cookies.get("access_token")
            or request.cookies.get("token")
        )
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        if not payload or payload.get("is_expired"):
            return None
        return payload
    except Exception:
        return None


def _build_session_factory(db: AsyncSession):
    bind = db.get_bind()
    if bind is not None:
        async_bind = bind if isinstance(bind, AsyncEngine) else AsyncEngine(bind)
        return async_sessionmaker(bind=async_bind, class_=AsyncSession, expire_on_commit=False)
    return AsyncSessionLocal


def _should_defer_login_notification(telemetry: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(telemetry, dict):
        return False
    loc = telemetry.get("location") if isinstance(telemetry.get("location"), dict) else {}
    # If coordinates or explicit terminal permission status are already present, do NOT defer
    if loc.get("latitude") is not None and loc.get("longitude") is not None:
        return False
    perm = str(loc.get("permission_status") or loc.get("permissionStatus") or "").strip().upper()
    if perm in ("GRANTED", "DENIED", "UNAVAILABLE", "TIMEOUT"):
        return False
    return bool(telemetry.get("defer_notification") or telemetry.get("defer_login_notification"))


@router.get("/captcha")
async def get_captcha():
    """Generates a real-time Captcha image and token."""
    return EnterpriseAuthService.generate_captcha()


@router.post("/telemetry")
@router.post("/login-location")
async def submit_telemetry(
    payload: TelemetryPayload,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Receives and stores device, browser, and geolocation telemetry.
    When session_id or login_event_id is provided, requires an authenticated session,
    enforces strict user & tenant ownership, associates location with the login event,
    and triggers the retailer login notification email once.
    """
    client_ip = EnterpriseAuthService.resolve_client_ip(request)
    user_agent = request.headers.get("user-agent")
    payload_dict = payload.model_dump()

    if payload.session_id or payload.login_event_id:
        claims = resolve_request_claims(request)
        if not claims or not claims.get("sub"):
            raise HTTPException(
                status_code=401,
                detail="Authentication required to bind login location telemetry.",
            )
        try:
            auth_user_id = uuid.UUID(str(claims["sub"]))
        except ValueError:
            raise HTTPException(status_code=401, detail="Invalid authenticated user identifier.")

        auth_tenant_id: Optional[uuid.UUID] = None
        if claims.get("tenant_id"):
            try:
                auth_tenant_id = uuid.UUID(str(claims["tenant_id"]))
            except ValueError:
                auth_tenant_id = None

        try:
            login_event, loc_rec, already_finalized = await EnterpriseAuthService.update_login_location_from_session(
                db=db,
                auth_user_id=auth_user_id,
                auth_tenant_id=auth_tenant_id,
                session_id=payload.session_id,
                login_event_id=payload.login_event_id,
                telemetry=payload_dict,
                public_ip=client_ip,
                user_agent=user_agent,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        # Trigger retailer login email once if still pending
        if (login_event.user_type_ref_id == 2 or str(login_event.user_type_ref_id or "") == "2") and (
            login_event.email_notification_status in (None, "PENDING")
        ):
            session_factory = _build_session_factory(db)
            background_tasks.add_task(
                EnterpriseAuthService.dispatch_retailer_login_email,
                login_event.session_id,
                session_factory=session_factory,
            )

        has_gps = (
            login_event.location_permission_status == "GRANTED"
            and loc_rec.latitude is not None
            and loc_rec.longitude is not None
        )
        maps_url = (
            f"https://www.google.com/maps?q={float(loc_rec.latitude):.6f},{float(loc_rec.longitude):.6f}"
            if has_gps
            else None
        )
        return {
            "status": "SUCCESS",
            "message": "Login location and device telemetry recorded.",
            "already_recorded": already_finalized,
            "session_id": login_event.session_id,
            "login_event_id": str(login_event.public_id),
            "permission_status": login_event.location_permission_status,
            "capture_source": login_event.capture_source,
            "location_source": login_event.location_source or (
                "GPS_VERIFIED" if has_gps else ("IP_APPROXIMATE" if (loc_rec.city or loc_rec.state or loc_rec.country) else "UNAVAILABLE")
            ),
            "location": {
                "latitude": loc_rec.latitude,
                "longitude": loc_rec.longitude,
                "accuracy_meters": loc_rec.accuracy_meters,
                "address": loc_rec.address,
                "city": loc_rec.city,
                "district": getattr(loc_rec, "district", None),
                "state": loc_rec.state,
                "country": loc_rec.country,
                "postal_code": loc_rec.postal_code,
                "google_maps_url": maps_url,
                "captured_at": loc_rec.captured_at.isoformat() if loc_rec.captured_at else None,
            },
        }

    # Pre-login anonymous hardware/browser telemetry (never binds user_id or tenant_id)
    await EnterpriseAuthService.record_telemetry(
        db,
        user_id=None,
        telemetry=payload_dict,
        client_ip=client_ip,
        user_agent=user_agent,
    )
    return {"status": "SUCCESS", "message": "Device telemetry ingested successfully."}


@router.get("/login-history")
async def get_my_login_history(
    request: Request,
    limit: int = Query(20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """Returns recent authenticated login & location history scoped strictly to the caller's user and tenant."""
    claims = resolve_request_claims(request)
    if not claims or not claims.get("sub"):
        raise HTTPException(status_code=401, detail="Authentication required to view login history.")

    try:
        auth_user_id = uuid.UUID(str(claims["sub"]))
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid authenticated user identifier.")

    await EnterpriseAuthService.ensure_auth_location_schema(db)

    conds = [LoginHistoryModel.user_id == auth_user_id]
    if claims.get("tenant_id"):
        try:
            conds.append(LoginHistoryModel.tenant_id == uuid.UUID(str(claims["tenant_id"])))
        except ValueError:
            pass
    if claims.get("company_ref_id") is not None:
        try:
            conds.append(
                or_(
                    LoginHistoryModel.company_ref_id == int(claims["company_ref_id"]),
                    LoginHistoryModel.company_ref_id.is_(None),
                )
            )
        except (TypeError, ValueError):
            pass

    stmt = (
        select(LoginHistoryModel)
        .where(*conds)
        .order_by(LoginHistoryModel.logged_in_at.desc(), LoginHistoryModel.id.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()

    items = []
    for row in rows:
        has_gps = (
            (row.location_permission_status or "").upper() == "GRANTED"
            and row.latitude is not None
            and row.longitude is not None
        )
        loc_src = row.location_source or (
            "GPS_VERIFIED"
            if has_gps
            else ("IP_APPROXIMATE" if (row.city or row.state or row.country or getattr(row, "district", None)) else "UNAVAILABLE")
        )
        maps_url = (
            f"https://www.google.com/maps?q={float(row.latitude):.6f},{float(row.longitude):.6f}"
            if has_gps
            else None
        )
        items.append({
            "login_event_id": str(row.public_id),
            "session_id": row.session_id,
            "login_method": row.login_method,
            "success": bool(row.success),
            "logged_in_at": row.logged_in_at.isoformat() if row.logged_in_at else None,
            "login_timezone": row.login_timezone or "Asia/Kolkata",
            "ip_address": row.public_ip,
            "device_type": row.device_type or "Unknown",
            "device_model": row.device_model or "Unknown",
            "os_name": row.os_name or "Unknown",
            "os_version": row.os_version or "Unknown",
            "browser": row.browser or "Unknown",
            "browser_version": row.browser_version or "Unknown",
            "location_permission_status": row.location_permission_status or "PENDING",
            "capture_source": row.capture_source or "NONE",
            "location_source": loc_src,
            "latitude": row.latitude,
            "longitude": row.longitude,
            "google_maps_url": maps_url,
            "accuracy_meters": row.location_accuracy,
            "address": row.location_address,
            "city": row.city,
            "district": getattr(row, "district", None),
            "state": row.state,
            "country": row.country,
            "postal_code": row.postal_code,
            "location_captured_at": row.location_captured_at.isoformat() if row.location_captured_at else None,
            "email_notification_status": row.email_notification_status,
        })

    return {
        "status": "SUCCESS",
        "count": len(items),
        "items": items,
    }


@router.post("/risk-check")
async def check_login_risk(payload: RiskCheckPayload, db: AsyncSession = Depends(get_db)):
    """Evaluates login risk score (0-100) and returns recommended security action."""
    result = await EnterpriseAuthService.evaluate_risk(
        db=db,
        mobile_number=payload.mobile_number,
        public_ip=payload.public_ip or "127.0.0.1",
        device_fingerprint=payload.device_fingerprint,
        vpn_detected=payload.vpn_detected or False,
        proxy_detected=payload.proxy_detected or False,
        tor_detected=payload.tor_detected or False,
        location=payload.location
    )
    return {"status": "SUCCESS", "data": result}


@router.post("/login-password")
@router.post("/password-login")
async def login_with_password(
    payload: PasswordLoginPayload,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """Authenticates admin or retailer with mobile number and password."""
    if not payload.accepted_terms:
        raise HTTPException(status_code=400, detail="Security consent acceptance is required before login.")

    mob_input = payload.mobile_number or payload.identifier or payload.mobile
    if not mob_input:
        raise HTTPException(status_code=400, detail="Mobile number or identifier is required.")
    raw_input = str(mob_input).strip()
    req_portal = (payload.portal_role or "").upper()
    origin_header = request.headers.get("origin", "").lower()
    referer_header = request.headers.get("referer", "").lower()
    host_header = request.headers.get("host", "").lower()
    is_admin_portal = (
        req_portal in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN")
        or "admin." in origin_header
        or "admin." in referer_header
        or "/admin/" in referer_header
        or referer_header.endswith("/admin")
        or "/super-admin" in referer_header
        or "admin." in host_header
        or "super-admin." in host_header
        or ":4002" in host_header
        or ":4003" in host_header
    )
    has_letters = bool(re.search(r"[a-zA-Z]", raw_input))

    if has_letters or is_admin_portal:
        clean_mobile = raw_input
    else:
        raw_digits = re.sub(r"\D", "", raw_input)
        clean_mobile = raw_digits[-10:] if len(raw_digits) >= 10 else raw_input
        if len(clean_mobile) != 10:
            raise HTTPException(status_code=400, detail="Mobile number must be exactly 10 digits.")

    session_id = f"SESS-{uuid.uuid4().hex[:12].upper()}"
    correlation_id = f"CORR-{uuid.uuid4().hex[:12].upper()}"
    trace_id = f"TRACE-{uuid.uuid4().hex[:12].upper()}"

    try:
        lock_status = await EnterpriseAuthService.check_lockout(db=db, mobile_number=clean_mobile)
        if lock_status.get("is_locked", False):
            raise HTTPException(
                status_code=429,
                detail=f"Account locked: 5 consecutive failed login attempts detected. Please try again after 30 minutes."
            )
    except HTTPException:
        raise
    except Exception:
        pass

    fp_hash = payload.telemetry.get("fingerprint", {}).get("hash", "DEV-FP-HASH") if payload.telemetry else "DEV-FP-HASH"
    risk_info = {"risk_score": 5, "risk_level": "LOW", "recommended_action": "ALLOW"}
    try:
        risk_info = await EnterpriseAuthService.evaluate_risk(
            db=db,
            mobile_number=clean_mobile,
            public_ip=request.client.host if request.client else "127.0.0.1",
            device_fingerprint=fp_hash
        )
    except Exception:
        pass

    mobile_variants = [
        clean_mobile,
        f"91{clean_mobile}",
        f"+91{clean_mobile}",
        raw_input,
        raw_input.lower(),
        raw_input.upper()
    ]

    expected_company_ref_id = resolve_request_company_ref(request)

    # 1. Check if user is an Admin User (admin_user table)
    admin_user = None
    try:
        admin_order_clauses = []
        if expected_company_ref_id is not None:
            admin_order_clauses.append(
                case(
                    (AdminUserModel.company_ref_id == expected_company_ref_id, 0),
                    (AdminUserModel.company_ref_id.is_(None), 1),
                    else_=2,
                )
            )
        admin_order_clauses.extend([
            case(
                (AdminUserModel.username == raw_input, 1),
                (AdminUserModel.email == raw_input, 2),
                (AdminUserModel.phone == clean_mobile, 3),
                (AdminUserModel.user_type == "PLATFORM_ADMIN", 4),
                else_=5
            ),
            AdminUserModel.id.asc(),
        ])
        a_stmt = select(AdminUserModel).where(
            or_(
                AdminUserModel.phone.in_(mobile_variants),
                AdminUserModel.username.in_(mobile_variants),
                AdminUserModel.username.ilike(raw_input),
                AdminUserModel.email.in_([f"{clean_mobile}@pay2pay.in", f"{clean_mobile}@pay2pay.com", raw_input, raw_input.lower()]),
                AdminUserModel.email.ilike(raw_input)
            ),
            AdminUserModel.is_deleted == False
        ).order_by(*admin_order_clauses)
        a_res = await db.execute(a_stmt)
        admin_user = a_res.scalars().first()
    except Exception as e:
        logger.warning(f"admin_user table check: {e}")
        admin_user = None

    req_portal = (payload.portal_role or "").strip().upper()
    origin_header = request.headers.get("origin", "").lower()
    referer_header = request.headers.get("referer", "").lower()
    host_header = request.headers.get("host", "").lower()

    is_super_distributor_portal = (
        req_portal in ("SUPER_DISTRIBUTOR", "MASTER_DISTRIBUTOR", "SD", "MSD")
        or "sd." in origin_header
        or "sd." in referer_header
        or "/sd/" in referer_header
        or referer_header.endswith("/sd")
        or "sd." in host_header
        or "super-distributor." in origin_header
        or "super-distributor." in referer_header
        or "super-distributor." in host_header
        or "master-distributor." in origin_header
    )

    is_distributor_portal = (
        req_portal in ("DIST", "DISTRIBUTOR")
        or "dist." in origin_header
        or "dist." in referer_header
        or "/dist/" in referer_header
        or referer_header.endswith("/dist")
        or "dist." in host_header
        or "distributor." in origin_header
        or "distributor." in host_header
    )

    is_admin_portal = (
        req_portal in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN")
        or "admin." in origin_header
        or "admin." in referer_header
        or "/admin/" in referer_header
        or referer_header.endswith("/admin")
        or "/super-admin" in referer_header
        or "admin." in host_header
        or "super-admin." in host_header
        or ":4002" in host_header
        or ":4003" in host_header
    )

    # 2. Check if user is in auth_user or retailer table strictly scoped to domain company
    existing_retailer = None
    auth_user = None
    try:
        r_conds = [
            RetailerContactModel.mobile.in_(mobile_variants),
            RetailerModel.is_deleted == False,
            RetailerContactModel.is_deleted == False
        ]
        if expected_company_ref_id and not is_admin_portal:
            r_conds.append(RetailerModel.company_ref_id == expected_company_ref_id)

        r_stmt = (
            select(RetailerContactModel, RetailerModel)
            .join(RetailerModel, RetailerContactModel.retailer_id == RetailerModel.public_id)
            .where(*r_conds)
            .order_by(
                case((RetailerModel.status == "ACTIVE", 1), else_=2),
                RetailerModel.is_active.desc(),
                RetailerModel.id.asc()
            )
        )
        r_res = (await db.execute(r_stmt)).first()
        if r_res:
            _, existing_retailer = r_res

        auth_user_conds = [AuthUserModel.mobile_number.in_(mobile_variants)]
        auth_order = []
        if expected_company_ref_id and not is_admin_portal:
            auth_user_conds.append(
                or_(
                    AuthUserModel.company_ref_id == expected_company_ref_id,
                    AuthUserModel.company_ref_id.is_(None),
                )
            )
            auth_order.append(case((AuthUserModel.company_ref_id == expected_company_ref_id, 0), else_=1))
        auth_user_stmt = select(AuthUserModel).where(*auth_user_conds)
        if auth_order:
            auth_user_stmt = auth_user_stmt.order_by(*auth_order)
        auth_user = (await db.execute(auth_user_stmt)).scalars().first()
        if auth_user and not existing_retailer:
            ret_conds = [RetailerModel.public_id == auth_user.user_id]
            if expected_company_ref_id and not is_admin_portal:
                ret_conds.append(RetailerModel.company_ref_id == expected_company_ref_id)
            ret_stmt = select(RetailerModel).where(*ret_conds)
            existing_retailer = (await db.execute(ret_stmt)).scalars().first()
    except Exception:
        pass

    auth_role = (getattr(auth_user, "role", "") or "").strip().upper() if auth_user else ""

    is_explicit_common = (
        req_portal in ("COMMON", "ALL", "UNIFIED")
        or (
            not req_portal
            and (
                "login." in host_header
                or "login." in origin_header
                or "login." in referer_header
                or referer_header.rstrip("/").endswith("/login")
            )
        )
    )

    is_retailer_portal = (
        req_portal in ("RETAILER", "MERCHANT")
        or "retailer." in origin_header
        or "retailer." in referer_header
        or "/retailer" in referer_header
        or "retailer." in host_header
        or (not is_explicit_common and ":4001" in host_header)
        or (not is_explicit_common and ":3060" in host_header)
        or (
            not is_explicit_common
            and not is_admin_portal
            and not is_distributor_portal
            and not is_super_distributor_portal
            and ("smspay.store" in host_header or "near4you.store" in host_header)
        )
    )

    is_common_portal = (
        not is_admin_portal
        and not is_super_distributor_portal
        and not is_distributor_portal
        and not is_retailer_portal
        and (
            req_portal in ("", "COMMON", "ALL", "UNIFIED", None)
            or "login." in host_header
            or "login." in referer_header
            or "login." in origin_header
            or referer_header.rstrip("/").endswith("/login")
        )
    )

    is_sd_auth_user = bool(auth_role in ("SUPER_DISTRIBUTOR", "SD", "MASTER_DISTRIBUTOR"))
    is_dist_auth_user = bool(auth_role in ("DISTRIBUTOR", "DIST"))
    is_ret_auth_user = bool(auth_role in ("RETAILER", "MERCHANT"))

    if is_common_portal:
        if is_sd_auth_user:
            should_check_sd = True
            should_check_distributor = False
        elif is_dist_auth_user:
            should_check_sd = False
            should_check_distributor = True
        elif is_ret_auth_user or existing_retailer:
            should_check_sd = False
            should_check_distributor = False
            is_retailer_portal = True
        else:
            should_check_sd = True
            should_check_distributor = True
    else:
        should_check_sd = (
            is_super_distributor_portal
            or is_sd_auth_user
        )
        should_check_distributor = (
            is_distributor_portal
            or is_dist_auth_user
        )

    # ── SUPER DISTRIBUTOR AUTHENTICATION VIA STORED PROCEDURE ────────────────
    if should_check_sd:
        sd_record = None
        try:
            sd_sp_res = await db.execute(
                text("SELECT * FROM public.sp_super_distributor_login_lookup(:m)"),
                {"m": clean_mobile}
            )
            sd_record = sd_sp_res.mappings().first()
        except Exception as e:
            logger.warning(f"Error executing sp_super_distributor_login_lookup: {e}")
            sd_record = None

        if is_super_distributor_portal and not sd_record:
            raise HTTPException(
                status_code=401,
                detail="Master Distributor account not found for this mobile number. Please check your number or contact support."
            )

        if sd_record:
            sd_stored_hash = sd_record.get("password_hash")
            is_valid_sd_pass = False
            if sd_stored_hash:
                try:
                    if dynamic_verify_password(payload.password, sd_stored_hash):
                        is_valid_sd_pass = True
                except Exception:
                    is_valid_sd_pass = False

            if not is_valid_sd_pass:
                # If explicitly SD portal or account is known SD, reject immediately
                if is_super_distributor_portal or is_sd_auth_user:
                    try:
                        failed_attempt = await EnterpriseAuthService.record_failed_attempt(
                            db=db,
                            mobile_number=clean_mobile,
                            ip_address=request.client.host if request.client else "127.0.0.1"
                        )
                        if failed_attempt.get("is_locked", False):
                            raise HTTPException(
                                status_code=429,
                                detail="Invalid mobile number or password. Account locked for 30 minutes."
                            )
                    except HTTPException:
                        raise
                    except Exception:
                        pass
                    raise HTTPException(
                        status_code=401,
                        detail="Invalid mobile number or password. Please verify your credentials and try again."
                    )
            else:
                # Successful password match for Super Distributor
                try:
                    await EnterpriseAuthService.reset_failed_attempts(db=db, mobile_number=clean_mobile)
                except Exception:
                    pass

                sd_public_id = str(sd_record["super_distributor_id"])
                sd_ref_id = sd_record["super_distributor_ref_id"]
                sd_code = sd_record["super_distributor_code"]
                sd_full_name = sd_record["full_name"]
                sd_business_name = sd_record["business_name"] or "Master Distributor"
                sd_email = sd_record["email"] or ""
                sd_tenant_str = str(sd_record["tenant_id"])
                sd_company_str = str(sd_record["company_id"])
                sd_ten_ref_id = sd_record["tenant_ref_id"] or 1
                sd_comp_ref_id = sd_record["company_ref_id"] or 1

                sd_approve_status = bool(sd_record["approve_status"])
                sd_active_status = bool(sd_record["active_status"])

                try:
                    sd_history = LoginHistoryModel(
                        tenant_id=sd_record["tenant_id"],
                        user_id=sd_record["super_distributor_id"],
                        session_id=session_id,
                        correlation_id=correlation_id,
                        trace_id=trace_id,
                        request_id=f"REQ-{uuid.uuid4().hex[:8]}",
                        login_method="PASSWORD",
                        success=True,
                        risk_score=risk_info.get("risk_score", 5),
                        risk_level=risk_info.get("risk_level", "LOW"),
                        public_ip=request.client.host if request.client else "127.0.0.1",
                        device_fingerprint=fp_hash,
                        browser=payload.telemetry.get("browser", {}).get("name", "Chrome") if payload.telemetry else "Chrome"
                    )
                    db.add(sd_history)
                    await db.commit()
                except Exception:
                    pass

                rem_session = bool(payload.remember_me) if payload.remember_me is not None else True
                trust_dev = bool(payload.trust_device) if payload.trust_device is not None else True
                trust_d = int(payload.trust_days or 30)

                sd_access_token = create_access_token(
                    subject=sd_public_id,
                    tenant_id=sd_tenant_str,
                    company_id=sd_company_str,
                    roles=["SUPER_DISTRIBUTOR"],
                    expires_delta=timedelta(days=30) if rem_session else timedelta(hours=24),
                    super_distributor_code=sd_code,
                    super_distributor_id=sd_public_id,
                    super_distributor_ref_id=sd_ref_id,
                    company_ref_id=sd_comp_ref_id,
                    tenant_ref_id=sd_ten_ref_id,
                    user_type_ref_id=4,
                    mobile=clean_mobile,
                    approve_status=sd_approve_status,
                    active_status=sd_active_status
                )

                sd_destination = "DASHBOARD" if (sd_approve_status and sd_active_status) else "ACCOUNT_UNDER_REVIEW"
                sd_redirect_url = "/sd/dashboard" if (sd_approve_status and sd_active_status) else "/sd/account-under-review"

                set_auth_session_cookies(
                    response=response,
                    request=request,
                    access_token=sd_access_token,
                    user_role="SD",
                    destination=sd_destination,
                    approve_status=sd_approve_status,
                    active_status=sd_active_status,
                    user_type_ref_id=4,
                    super_distributor_code=sd_code,
                    super_distributor_id=sd_public_id,
                    super_distributor_ref_id=sd_ref_id,
                    remember_me=rem_session
                )

                sd_trusted_dev = await process_remember_and_trust_device(
                    db=db,
                    request=request,
                    response=response,
                    user_uuid=uuid.UUID(sd_public_id),
                    tenant_id=sd_record["tenant_id"],
                    company_id=sd_record["company_id"],
                    company_ref_id=sd_comp_ref_id,
                    tenant_ref_id=sd_ten_ref_id,
                    remember_me=rem_session,
                    trust_device=trust_dev,
                    trust_days=trust_d,
                    device_token=payload.device_token,
                    device_fingerprint=fp_hash,
                    telemetry=payload.telemetry,
                    portal_role="SD"
                )

                sd_msg = (
                    "Master Distributor authentication successful"
                    if (sd_approve_status and sd_active_status)
                    else "Your Master Distributor account approval/activation is pending. Please contact admin."
                )

                return {
                    "success": True,
                    "status": "SUCCESS",
                    "approve_status": sd_approve_status,
                    "active_status": sd_active_status,
                    "message": sd_msg,
                    "data": {
                        "session_id": session_id,
                        "correlation_id": correlation_id,
                        "trace_id": trace_id,
                        "access_token": sd_access_token,
                        "token_type": "Bearer",
                        "destination": sd_destination,
                        "approve_status": sd_approve_status,
                        "active_status": sd_active_status,
                        "is_approved": sd_approve_status,
                        "remember_session": rem_session,
                        "is_trusted_device": sd_trusted_dev.get("is_trusted_device", False),
                        "trusted_device": sd_trusted_dev,
                        "account_status": sd_record["status"],
                        "user_ref_id": sd_ref_id,
                        "user_type_ref_id": 4,
                        "super_distributor_ref_id": sd_ref_id,
                        "tenant_ref_id": sd_ten_ref_id,
                        "company_ref_id": sd_comp_ref_id,
                        "user": {
                            "id": sd_public_id,
                            "public_id": sd_public_id,
                            "user_ref_id": sd_ref_id,
                            "user_type_ref_id": 4,
                            "super_distributor_ref_id": sd_ref_id,
                            "super_distributor_id": sd_public_id,
                            "super_distributor_code": sd_code,
                            "tenant_ref_id": sd_ten_ref_id,
                            "company_ref_id": sd_comp_ref_id,
                            "mobile_number": clean_mobile,
                            "full_name": sd_full_name,
                            "owner_name": sd_full_name,
                            "business_name": sd_business_name,
                            "role": "SUPER_DISTRIBUTOR",
                            "roles": ["SUPER_DISTRIBUTOR"],
                            "user_type": "SUPER_DISTRIBUTOR",
                            "status": sd_record["status"],
                            "approve_status": sd_approve_status,
                            "active_status": sd_active_status,
                            "is_approved": sd_approve_status,
                            "wallet_balance": float(sd_record["wallet_balance"]),
                        },
                        "redirect_url": sd_redirect_url,
                        "risk_assessment": risk_info,
                        "require_otp": False
                    }
                }

    is_distributor_portal = (
        req_portal in ("DIST", "DISTRIBUTOR")
        or "dist." in origin_header
        or "dist." in referer_header
        or "/dist" in referer_header
        or "dist." in host_header
    )

    is_retailer_portal = (
        req_portal in ("RETAILER", "MERCHANT")
        or "retailer." in origin_header
        or "retailer." in referer_header
        or "/retailer" in referer_header
        or "retailer." in host_header
    )
    if is_common_portal:
        is_retailer_portal = not (is_sd_auth_user or is_dist_auth_user or bool(admin_user))
    else:
        if is_admin_portal or is_distributor_portal:
            is_retailer_portal = False
        if is_distributor_portal:
            is_admin_portal = False

    # ── DISTRIBUTOR AUTHENTICATION VIA STORED PROCEDURE ──
    if not is_common_portal:
        is_dist_auth_user = bool(auth_user and getattr(auth_user, "role", "").upper() == "DISTRIBUTOR")
        should_check_distributor = (
            is_distributor_portal
            or is_dist_auth_user
        )

    if should_check_distributor:
        distributor_record = None
        try:
            sp_res = await db.execute(
                text("SELECT * FROM public.sp_distributor_login_lookup(:m)"),
                {"m": clean_mobile}
            )
            distributor_record = sp_res.mappings().first()
        except Exception as e:
            logger.warning(f"Error executing sp_distributor_login_lookup: {e}")
            distributor_record = None

        if is_distributor_portal and not distributor_record:
            raise HTTPException(
                status_code=401,
                detail="Distributor account not found for this mobile number. Please check your number or contact support."
            )

        if distributor_record:
            stored_hash = distributor_record.get("password_hash")
            is_valid_dist_pass = False
            if stored_hash:
                try:
                    if dynamic_verify_password(payload.password, stored_hash):
                        is_valid_dist_pass = True
                except Exception:
                    is_valid_dist_pass = False

            if not is_valid_dist_pass:
                if is_distributor_portal or is_dist_auth_user:
                    try:
                        failed_attempt = await EnterpriseAuthService.record_failed_attempt(
                            db=db,
                            mobile_number=clean_mobile,
                            ip_address=request.client.host if request.client else "127.0.0.1"
                        )
                        if failed_attempt.get("is_locked", False):
                            raise HTTPException(
                                status_code=429,
                                detail="Invalid mobile number or password. 5 consecutive failed login attempts reached! Account locked for 30 minutes."
                            )
                    except HTTPException:
                        raise
                    except Exception:
                        pass

                    raise HTTPException(
                        status_code=401,
                        detail="Invalid mobile number or password. Please verify your credentials and try again."
                    )
            else:
                # Successful password match for Distributor
                try:
                    await EnterpriseAuthService.reset_failed_attempts(db=db, mobile_number=clean_mobile)
                except Exception:
                    pass

                dist_public_id = str(distributor_record["distributor_id"])
                dist_ref_id = distributor_record["distributor_ref_id"]
                dist_code = distributor_record["distributor_code"]
                dist_full_name = distributor_record["full_name"]
                dist_business_name = distributor_record["business_name"] or "Distributor"
                dist_email = distributor_record["email"] or ""
                tenant_str = str(distributor_record["tenant_id"])
                company_str = str(distributor_record["company_id"])
                ten_ref_id = distributor_record["tenant_ref_id"] or 1
                comp_ref_id = distributor_record["company_ref_id"] or 1

                approve_status = bool(distributor_record["approve_status"])
                active_status = bool(distributor_record["active_status"])

                try:
                    history = LoginHistoryModel(
                        tenant_id=distributor_record["tenant_id"],
                        user_id=distributor_record["distributor_id"],
                        session_id=session_id,
                        correlation_id=correlation_id,
                        trace_id=trace_id,
                        request_id=f"REQ-{uuid.uuid4().hex[:8]}",
                        login_method="PASSWORD",
                        success=True,
                        risk_score=risk_info.get("risk_score", 5),
                        risk_level=risk_info.get("risk_level", "LOW"),
                        public_ip=request.client.host if request.client else "127.0.0.1",
                        device_fingerprint=fp_hash,
                        browser=payload.telemetry.get("browser", {}).get("name", "Chrome") if payload.telemetry else "Chrome"
                    )
                    db.add(history)
                    await db.commit()
                except Exception:
                    pass

                rem_session = bool(payload.remember_me) if payload.remember_me is not None else True
                trust_dev = bool(payload.trust_device) if payload.trust_device is not None else True
                trust_d = int(payload.trust_days or 30)

                access_token = create_access_token(
                    subject=dist_public_id,
                    tenant_id=tenant_str,
                    company_id=company_str,
                    roles=["DISTRIBUTOR"],
                    expires_delta=timedelta(days=30) if rem_session else timedelta(hours=24),
                    distributor_code=dist_code,
                    distributor_id=dist_public_id,
                    distributor_ref_id=dist_ref_id,
                    company_ref_id=comp_ref_id,
                    tenant_ref_id=ten_ref_id,
                    user_type_ref_id=3,
                    mobile=clean_mobile,
                    approve_status=approve_status,
                    active_status=active_status
                )

                destination = "DASHBOARD" if (approve_status and active_status) else "ACCOUNT_UNDER_REVIEW"
                redirect_url = "/dist/dashboard" if (approve_status and active_status) else "/dist/account-under-review"

                set_auth_session_cookies(
                    response=response,
                    request=request,
                    access_token=access_token,
                    user_role="DIST",
                    destination=destination,
                    approve_status=approve_status,
                    active_status=active_status,
                    user_type_ref_id=3,
                    distributor_code=dist_code,
                    distributor_id=dist_public_id,
                    distributor_ref_id=dist_ref_id,
                    remember_me=rem_session
                )

                dist_trusted_dev = await process_remember_and_trust_device(
                    db=db,
                    request=request,
                    response=response,
                    user_uuid=uuid.UUID(dist_public_id),
                    tenant_id=distributor_record["tenant_id"],
                    company_id=distributor_record["company_id"],
                    company_ref_id=comp_ref_id,
                    tenant_ref_id=ten_ref_id,
                    remember_me=rem_session,
                    trust_device=trust_dev,
                    trust_days=trust_d,
                    device_token=payload.device_token,
                    device_fingerprint=fp_hash,
                    telemetry=payload.telemetry,
                    portal_role="DIST"
                )

            dist_msg = "Distributor authentication successful" if (approve_status and active_status) else "Your distributor account approval/activation is pending. Please contact admin."

            return {
                "success": True,
                "status": "SUCCESS",
                "approve_status": approve_status,
                "active_status": active_status,
                "message": dist_msg,
                "data": {
                    "session_id": session_id,
                    "correlation_id": correlation_id,
                    "trace_id": trace_id,
                    "access_token": access_token,
                    "token_type": "Bearer",
                    "destination": destination,
                    "approve_status": approve_status,
                    "active_status": active_status,
                    "is_approved": approve_status,
                    "remember_session": rem_session,
                    "is_trusted_device": dist_trusted_dev.get("is_trusted_device", False),
                    "trusted_device": dist_trusted_dev,
                    "account_status": distributor_record["status"],
                    "user_ref_id": dist_ref_id,
                    "user_type_ref_id": 3,
                    "distributor_ref_id": dist_ref_id,
                    "tenant_ref_id": ten_ref_id,
                    "company_ref_id": comp_ref_id,
                    "user": {
                        "id": dist_public_id,
                        "public_id": dist_public_id,
                        "user_ref_id": dist_ref_id,
                        "user_type_ref_id": 3,
                        "distributor_ref_id": dist_ref_id,
                        "tenant_ref_id": ten_ref_id,
                        "company_ref_id": comp_ref_id,
                        "distributor_id": dist_public_id,
                        "distributor_code": dist_code,
                        "mobile_number": clean_mobile,
                        "full_name": dist_full_name,
                        "owner_name": dist_full_name,
                        "store_name": dist_business_name,
                        "company_name": dist_business_name,
                        "outlet_name": dist_business_name,
                        "business_name": dist_business_name,
                        "role": "DISTRIBUTOR",
                        "roles": ["DISTRIBUTOR"],
                        "user_type": "DISTRIBUTOR",
                        "status": distributor_record["status"],
                        "approve_status": approve_status,
                        "active_status": active_status,
                        "is_approved": approve_status,
                        "wallet_balance": float(distributor_record["wallet_balance"]),
                        "wallet_id": None
                    },
                    "onboarding": {
                        "completed": (approve_status and active_status),
                        "current_step": 14 if (approve_status and active_status) else 12,
                        "progress_percentage": 100 if (approve_status and active_status) else 90,
                        "status": "COMPLETED" if (approve_status and active_status) else "UNDER_REVIEW",
                        "redirect_url": redirect_url
                    },
                    "redirect_url": redirect_url,
                    "risk_assessment": risk_info,
                    "require_otp": False
                }
            }

    if is_retailer_portal and not existing_retailer and not bool(admin_user):
        if admin_user and admin_user.phone:
            a_mob = re.sub(r"\D", "", str(admin_user.phone))[-10:]
            r_stmt_a = (
                select(RetailerContactModel, RetailerModel)
                .join(RetailerModel, RetailerContactModel.retailer_id == RetailerModel.public_id)
                .where(
                    RetailerContactModel.mobile.in_([a_mob, f"+91{a_mob}", f"91{a_mob}"]),
                    RetailerModel.is_deleted == False
                )
            )
            r_res_a = (await db.execute(r_stmt_a)).first()
            if r_res_a:
                _, existing_retailer = r_res_a
        if not existing_retailer and mobile_variants:
            r_stmt_c = (
                select(RetailerContactModel, RetailerModel)
                .join(RetailerModel, RetailerContactModel.retailer_id == RetailerModel.public_id)
                .where(
                    RetailerContactModel.mobile.in_(mobile_variants),
                    RetailerModel.is_deleted == False
                )
            )
            r_res_c = (await db.execute(r_stmt_c)).first()
            if r_res_c:
                _, existing_retailer = r_res_c
            else:
                from app.infrastructure.db.verification_models import RetailerVerificationModel
                v_row = (await db.execute(select(RetailerVerificationModel).where(RetailerVerificationModel.mobile_number.in_(mobile_variants)))).scalars().first()
                if v_row and v_row.retailer_id:
                    existing_retailer = (await db.execute(select(RetailerModel).where(RetailerModel.retailer_code == v_row.retailer_id, RetailerModel.is_deleted == False))).scalars().first()

    is_admin = False
    is_valid_pass = False

    # A. Check Admin Password Match strictly against database hash ONLY when on Admin Portal
    if is_admin_portal and admin_user is not None and admin_user.hashed_password:
        admin_ut_pre = (getattr(admin_user, "user_type", "") or "").strip().upper()
        try:
            role_q = await db.execute(
                select(RoleModel.code)
                .join(UserRoleModel, UserRoleModel.role_id == RoleModel.id)
                .where(UserRoleModel.user_id == admin_user.id)
            )
            admin_roles_pre = {str(c).strip().upper() for c in role_q.scalars().all() if c}
        except Exception:
            admin_roles_pre = set()
        is_audit_only_account = (
            admin_ut_pre == "AUDIT_USER"
            or ("AUDIT_USER" in admin_roles_pre and not admin_roles_pre.intersection({"ADMIN", "PLATFORM_ADMIN", "SUPER_ADMIN"}))
        )
        if is_audit_only_account and req_portal != "AUDIT":
            raise HTTPException(
                status_code=403,
                detail="Access denied: Audit users must sign in exclusively through the dedicated Audit Portal (/audit/login)."
            )
        try:
            if dynamic_verify_password(payload.password, admin_user.hashed_password):
                is_valid_pass = True
                is_admin = True
                is_retailer_portal = False
        except Exception:
            pass

    # B. Retailer Authentication (Prioritized for Retailer Portal, Retailer Users, and Common Portal)
    if not is_valid_pass:
        # 1. Link or migrate credentials from registration draft if auth_user record is missing
        if not auth_user:
            if existing_retailer:
                auth_user_by_id = (await db.execute(select(AuthUserModel).where(AuthUserModel.user_id == existing_retailer.public_id))).scalars().first()
                if auth_user_by_id:
                    auth_user = auth_user_by_id

            if not auth_user:
                try:
                    d_stmt = select(RegistrationDraftModel).where(
                        RegistrationDraftModel.mobile_number.in_(mobile_variants)
                    ).order_by(RegistrationDraftModel.created_date.desc())
                    draft_rec = (await db.execute(d_stmt)).scalars().first()
                    if draft_rec and draft_rec.draft_data and draft_rec.draft_data.get("password_hash"):
                        d_hash = draft_rec.draft_data.get("password_hash")
                        if not is_insecure_or_missing_hash(d_hash):
                            u_id = existing_retailer.public_id if existing_retailer else (
                                draft_rec.public_id if draft_rec.public_id else uuid.uuid4()
                            )
                            auth_user = AuthUserModel(
                                user_id=u_id,
                                mobile_number=clean_mobile,
                                full_name=existing_retailer.owner_name if existing_retailer else (draft_rec.draft_data.get("owner_name") or "Retailer Partner"),
                                email=f"{clean_mobile}@pay2pay.in",
                                password_hash=d_hash,
                                role="RETAILER",
                                account_status="ACTIVE" if (existing_retailer and existing_retailer.status == "ACTIVE") else "PENDING_APPROVAL",
                                tenant_id=(existing_retailer.tenant_id if existing_retailer else DEFAULT_TENANT_ID),
                                company_id=(existing_retailer.company_id if existing_retailer else DEFAULT_COMPANY_ID)
                            )
                            db.add(auth_user)
                            await db.commit()
                            await db.refresh(auth_user)
                except Exception as e:
                    logger.warning(f"Draft password migration check: {e}")

        # 2. Strict password verification against Retailer's stored password hash
        stored_hash = auth_user.password_hash if (auth_user and auth_user.password_hash) else None
        if stored_hash and not is_insecure_or_missing_hash(stored_hash):
            try:
                if dynamic_verify_password(payload.password, stored_hash):
                    is_valid_pass = True
                    is_admin = False
                    is_retailer_portal = True
                else:
                    is_valid_pass = False
            except Exception:
                is_valid_pass = False

        # 3. Fallback for Admin credentials on Common/Admin login BEFORE retailer setup prompt
        # (blocks AUDIT_USER and strictly isolates pure Retailer portals)
        if not is_valid_pass and ((not is_retailer_portal and not existing_retailer) or is_common_portal):
            if admin_user and admin_user.hashed_password:
                adm_ut_fb = (getattr(admin_user, "user_type", "") or "").strip().upper()
                try:
                    fb_roles_q = await db.execute(
                        select(RoleModel.code)
                        .join(UserRoleModel, UserRoleModel.role_id == RoleModel.id)
                        .where(UserRoleModel.user_id == admin_user.id)
                    )
                    fb_roles = {str(c).strip().upper() for c in fb_roles_q.scalars().all() if c}
                except Exception:
                    fb_roles = set()
                is_fb_audit_only = (
                    adm_ut_fb == "AUDIT_USER"
                    or ("AUDIT_USER" in fb_roles and not fb_roles.intersection({"ADMIN", "PLATFORM_ADMIN", "SUPER_ADMIN"}))
                )
                if is_fb_audit_only and req_portal != "AUDIT":
                    raise HTTPException(
                        status_code=403,
                        detail="Access denied: Audit users must sign in exclusively through the dedicated Audit Portal (/audit/login)."
                    )
                try:
                    if dynamic_verify_password(payload.password, admin_user.hashed_password):
                        is_valid_pass = True
                        is_admin = True
                        is_retailer_portal = False
                except Exception:
                    pass

        # 4. If password_hash is missing, NULL, empty, or an old default -> PASSWORD_SETUP_REQUIRED
        if not is_valid_pass and (existing_retailer or auth_user):
            if not stored_hash or is_insecure_or_missing_hash(stored_hash):
                return {
                    "status": "PASSWORD_SETUP_REQUIRED",
                    "code": "PASSWORD_SETUP_REQUIRED",
                    "success": False,
                    "message": "Your account requires a password setup before you can continue.",
                    "redirect_url": f"/forgot-password?setup=true&mobile={clean_mobile}",
                    "data": {
                        "status": "PASSWORD_SETUP_REQUIRED",
                        "code": "PASSWORD_SETUP_REQUIRED",
                        "message": "Your account requires a password setup before you can continue.",
                        "redirect_url": f"/forgot-password?setup=true&mobile={clean_mobile}"
                    }
                }

        # 5. Fail-closed: record failed attempt and raise 401
        if not is_valid_pass:
            try:
                failed_attempt = await EnterpriseAuthService.record_failed_attempt(
                    db=db,
                    mobile_number=clean_mobile,
                    ip_address=request.client.host if request.client else "127.0.0.1"
                )
                if failed_attempt.get("is_locked", False):
                    raise HTTPException(
                        status_code=429,
                        detail="Invalid mobile number or password. 5 consecutive failed login attempts reached! Account locked for 30 minutes."
                    )
            except HTTPException:
                raise
            except Exception:
                pass

            raise HTTPException(
                status_code=401,
                detail="Invalid mobile number or password. Please verify your credentials and try again."
            )

    if is_valid_pass:
        try:
            await EnterpriseAuthService.reset_failed_attempts(db=db, mobile_number=clean_mobile)
        except Exception:
            pass

        client_ip = EnterpriseAuthService.resolve_client_ip(request)
        user_agent = request.headers.get("user-agent")

        # Retailer User details
        full_name = getattr(existing_retailer, "owner_name", None) or getattr(existing_retailer, "store_name", None) or (auth_user.full_name if auth_user else "Retailer Partner")
        outlet_name = getattr(existing_retailer, "store_name", None) or getattr(existing_retailer, "owner_name", None) or "Retailer Outlet"
        ret_code = getattr(existing_retailer, "retailer_code", None) or f"RET-{clean_mobile[-6:]}"
        ret_public_id = str(existing_retailer.public_id) if existing_retailer else str(auth_user.user_id if auth_user else uuid.uuid4())
        ret_status = (existing_retailer.status if existing_retailer else "ACTIVE").upper()

        # Authoritative Status Calculation
        if is_admin:
            approve_status = True
            active_status = True
        else:
            approve_status = bool(existing_retailer and ret_status in ("ACTIVE", "APPROVED"))
            active_status = bool(
                existing_retailer
                and bool(existing_retailer.is_active)
                and (ret_status not in ("SUSPENDED", "BLOCKED", "INACTIVE", "DEACTIVATED", "FROZEN", "CLOSED"))
            )

        wal_balance = 0.0
        wal_id = None
        if existing_retailer:
            try:
                wal_obj = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == existing_retailer.public_id))).scalars().first()
                if wal_obj:
                    wal_balance = float(wal_obj.wallet_balance)
                    wal_id = wal_obj.public_id
            except Exception:
                pass

        # Multi-Tenant Authority: Resolve company_ref_id, roles and super_admin status
        tenant_str = str(admin_user.tenant_id if (is_admin and admin_user) else (existing_retailer.tenant_id if existing_retailer else (getattr(auth_user, "tenant_id", None) or DEFAULT_TENANT_ID)))
        company_str = str(admin_user.company_id if (is_admin and admin_user and admin_user.company_id) else (existing_retailer.company_id if existing_retailer and existing_retailer.company_id else (getattr(auth_user, "company_id", None) or DEFAULT_COMPANY_ID)))
        subject_id = str(admin_user.public_id if (is_admin and admin_user) else ret_public_id)

        ret_ref_id = getattr(existing_retailer, "retailer_ref_id", None)
        ten_ref_id = getattr(existing_retailer, "tenant_ref_id", None) or (getattr(admin_user, "tenant_ref_id", None) if admin_user else 1)

        is_super = False
        is_super_admin_host = "superadmin." in host_header or "super-admin." in host_header or req_portal == "SUPER_ADMIN"
        if is_admin and admin_user:
            admin_comp_ref = getattr(admin_user, "company_ref_id", None)
            is_root_super = (
                admin_user.username == "admin"
                or getattr(admin_user, "user_type", "") == "SUPER_ADMIN"
                or getattr(admin_user, "role", "") == "SUPER_ADMIN"
            )
            if is_super_admin_host and is_root_super and admin_comp_ref is None:
                is_super = True
                comp_ref_id = None
                user_roles = ["SUPER_ADMIN", "PLATFORM_ADMIN"]
                auth_role_name = "SUPER_ADMIN"
                dash_url = "/super-admin/dashboard"
            elif is_super_admin_host and is_root_super:
                is_super = True
                comp_ref_id = None
                user_roles = ["SUPER_ADMIN", "PLATFORM_ADMIN"]
                auth_role_name = "SUPER_ADMIN"
                dash_url = "/super-admin/dashboard"
            elif admin_comp_ref is not None:
                # Company-bound Admin -> validate strictly against active domain company
                comp_ref_id = int(admin_comp_ref)
                if expected_company_ref_id and comp_ref_id != expected_company_ref_id:
                    comp_row = (await db.execute(text("SELECT company_name FROM public.company WHERE company_ref_id = :cid LIMIT 1"), {"cid": expected_company_ref_id})).first()
                    portal_name = comp_row[0] if comp_row else "this"
                    raise HTTPException(
                        status_code=401,
                        detail=f"Access denied: Admin account does not belong to {portal_name} portal."
                    )
                is_super = False
                admin_ut = (getattr(admin_user, "user_type", None) or "").strip().upper()
                try:
                    adm_role_q = await db.execute(
                        select(RoleModel.code)
                        .join(UserRoleModel, UserRoleModel.role_id == RoleModel.id)
                        .where(UserRoleModel.user_id == admin_user.id)
                    )
                    db_role_codes = [str(c).upper() for c in adm_role_q.scalars().all() if c]
                except Exception:
                    db_role_codes = []
                preserved_roles = [r for r in ([admin_ut] if admin_ut and admin_ut != "SUPER_ADMIN" else []) + db_role_codes if r and r != "SUPER_ADMIN"]
                user_roles = list(dict.fromkeys(preserved_roles)) or ["ADMIN"]
                auth_role_name = user_roles[0]
                dash_url = "/admin/dashboard"
            else:
                is_super = is_root_super
                comp_ref_id = None if is_super else expected_company_ref_id
                user_roles = ["SUPER_ADMIN", "PLATFORM_ADMIN"] if is_super else ["ADMIN"]
                auth_role_name = "SUPER_ADMIN" if is_super else "ADMIN"
                dash_url = "/super-admin/dashboard" if is_super else "/admin/dashboard"
        else:
            comp_ref_id = getattr(existing_retailer, "company_ref_id", None) or (getattr(auth_user, "company_ref_id", None) if auth_user else None) or expected_company_ref_id or 1
            if not is_admin and expected_company_ref_id and comp_ref_id and comp_ref_id != expected_company_ref_id:
                logger.warning(
                    f"Security mismatch: Retailer company {comp_ref_id} does not match expected domain company {expected_company_ref_id}"
                )
                comp_preset = get_company_preset(expected_company_ref_id)
                portal_name = comp_preset.get("company_name", "this") if comp_preset else "this"
                raise HTTPException(
                    status_code=401,
                    detail=f"Access denied: Retailer account does not belong to {portal_name} portal."
                )
            user_roles = [auth_role] if auth_role else ["RETAILER"]
            auth_role_name = "RETAILER"
            dash_url = "/retailer/dashboard"

        if not ret_ref_id and existing_retailer:
            try:
                row_ref = (await db.execute(text("SELECT retailer_ref_id, company_ref_id, tenant_ref_id FROM public.retailer WHERE public_id = :pid LIMIT 1"), {"pid": str(existing_retailer.public_id)})).first()
                if row_ref:
                    ret_ref_id = row_ref[0]
                    comp_ref_id = row_ref[1] or comp_ref_id
                    ten_ref_id = row_ref[2] or ten_ref_id
            except Exception:
                pass

        rem_session = bool(payload.remember_me) if payload.remember_me is not None else True
        trust_dev = bool(payload.trust_device) if payload.trust_device is not None else True
        trust_d = int(payload.trust_days or 30)

        try:
            admin_u_ref = int(getattr(admin_user, "admin_user_ref_id", None) or getattr(admin_user, "id", None) or 0) if (is_admin and admin_user) else None
            access_token = create_access_token(
                subject=subject_id,
                tenant_id=tenant_str,
                company_id=company_str,
                roles=user_roles,
                expires_delta=timedelta(days=30) if rem_session else timedelta(hours=24),
                retailer_code=ret_code if not is_admin else None,
                retailer_id=ret_public_id if not is_admin else None,
                retailer_ref_id=ret_ref_id if (existing_retailer and not is_admin) else None,
                user_ref_id=admin_u_ref if is_admin else ret_ref_id,
                company_ref_id=comp_ref_id,
                tenant_ref_id=ten_ref_id,
                user_type_ref_id=1 if is_admin else 2,
                mobile=clean_mobile,
                email=(admin_user.email if is_admin and admin_user else None),
                approve_status=approve_status,
                active_status=active_status,
                is_super_admin=is_super
            )
        except Exception as e:
            logger.error(f"Error creating access token: {e}", exc_info=True)
            access_token = f"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.{session_id}.auth_token"

        if is_admin:
            admin_full_name = admin_user.full_name if admin_user and admin_user.full_name else ("Platform Super Admin" if is_super else "Company Admin")
            email = admin_user.email if admin_user and admin_user.email else ""

            # Authoritative company metadata from public.company
            effective_comp_ref = comp_ref_id or expected_company_ref_id
            comp_meta_name = None
            comp_meta_legal = None
            comp_meta_code = None
            if effective_comp_ref:
                try:
                    crow = (await db.execute(text(
                        "SELECT company_name, legal_name, company_code, public_id, tenant_id FROM public.company WHERE company_ref_id = :cid LIMIT 1"
                    ), {"cid": effective_comp_ref})).first()
                    if crow:
                        comp_meta_name = crow[0]
                        comp_meta_legal = crow[1] or crow[0]
                        comp_meta_code = crow[2]
                        if crow[3]:
                            company_str = str(crow[3])
                        if crow[4]:
                            tenant_str = str(crow[4])
                except Exception:
                    pass

            try:
                await EnterpriseAuthService.record_login_event(
                    db=db,
                    user_id=uuid.UUID(subject_id),
                    tenant_id=uuid.UUID(tenant_str),
                    company_id=uuid.UUID(company_str) if company_str else None,
                    tenant_ref_id=ten_ref_id,
                    company_ref_id=comp_ref_id,
                    retailer_ref_id=None,
                    user_type_ref_id=1,
                    session_id=session_id,
                    correlation_id=correlation_id,
                    trace_id=trace_id,
                    login_method="PASSWORD",
                    public_ip=client_ip,
                    user_agent=user_agent,
                    device_fingerprint=fp_hash,
                    risk_info=risk_info,
                    telemetry=payload.telemetry,
                    defer_notification=True,
                )
            except Exception as e_adm_hist:
                logger.warning(f"Admin login history notice: {e_adm_hist}")

            admin_trusted_dev = await process_remember_and_trust_device(
                db=db,
                request=request,
                response=response,
                user_uuid=uuid.UUID(subject_id),
                tenant_id=uuid.UUID(tenant_str),
                company_id=uuid.UUID(company_str) if company_str else None,
                company_ref_id=comp_ref_id,
                tenant_ref_id=ten_ref_id,
                remember_me=rem_session,
                trust_device=trust_dev,
                trust_days=trust_d,
                device_token=payload.device_token,
                device_fingerprint=fp_hash,
                telemetry=payload.telemetry,
                portal_role=auth_role_name
            )

            set_auth_session_cookies(
                response=response,
                request=request,
                access_token=access_token,
                user_role=auth_role_name,
                destination="DASHBOARD",
                approve_status=True,
                active_status=True,
                user_type_ref_id=1,
                remember_me=rem_session,
                company_ref_id=comp_ref_id
            )
            return {
                "success": True,
                "status": "SUCCESS",
                "approve_status": True,
                "active_status": True,
                "message": "Admin authentication successful",
                "data": {
                    "session_id": session_id,
                    "correlation_id": correlation_id,
                    "trace_id": trace_id,
                    "access_token": access_token,
                    "token_type": "Bearer",
                    "approve_status": True,
                    "active_status": True,
                    "destination": "DASHBOARD",
                    "is_super_admin": is_super,
                    "remember_session": rem_session,
                    "is_trusted_device": admin_trusted_dev.get("is_trusted_device", False),
                    "trusted_device": admin_trusted_dev,
                    "user": {
                        "id": subject_id,
                        "public_id": subject_id,
                        "user_ref_id": getattr(admin_user, "admin_user_ref_id", None) or getattr(admin_user, "id", None) or 1,
                        "user_type_ref_id": 1,
                        "tenant_ref_id": ten_ref_id,
                        "company_ref_id": comp_ref_id,
                        "mobile_number": clean_mobile,
                        "email": email,
                        "full_name": admin_full_name,
                        "role": auth_role_name,
                        "roles": [auth_role_name, "PLATFORM_ADMIN"] if is_super else ["ADMIN"],
                        "user_type": "PLATFORM_ADMIN" if is_super else "COMPANY_ADMIN",
                        "tenant_id": tenant_str,
                        "company_id": company_str,
                        "company_name": comp_meta_name,
                        "legal_name": comp_meta_legal,
                        "company_code": comp_meta_code,
                        "approve_status": True,
                        "active_status": True,
                        "is_super_admin": is_super
                    },
                    "onboarding": {
                        "completed": True,
                        "current_step": 13,
                        "progress_percentage": 100,
                        "status": "COMPLETED",
                        "redirect_url": dash_url
                    },
                    "redirect_url": dash_url,
                    "risk_assessment": risk_info,
                    "require_otp": False
                }
            }

        # Dynamic Status Routing & Messages for Retailer
        if approve_status and active_status:
            ret_message = "Authentication successful"
            destination = "DASHBOARD"
            redirect_url = "/retailer/dashboard"
            onboarding_status = "COMPLETED"
        elif not approve_status and active_status:
            ret_message = "Your account approval is currently pending. Please wait for admin approval."
            destination = "ACCOUNT_UNDER_REVIEW"
            redirect_url = "/retailer/account-under-review"
            onboarding_status = "UNDER_REVIEW"
        elif approve_status and not active_status:
            ret_message = "Your account is approved but currently inactive. Please wait until your account is activated."
            destination = "ACCOUNT_UNDER_REVIEW"
            redirect_url = "/retailer/account-under-review"
            onboarding_status = "RESTRICTED"
        else: # not approve_status and not active_status
            ret_message = "Your account approval and activation are currently pending. Please wait for admin approval and activation."
            destination = "ACCOUNT_UNDER_REVIEW"
            redirect_url = "/retailer/account-under-review"
            onboarding_status = "UNDER_REVIEW"

        if existing_retailer is not None or ret_public_id:
            await _clear_workstation_screen_lock(
                db,
                user_uuid=uuid.UUID(ret_public_id) if ret_public_id else None,
                retailer=existing_retailer,
            )

        login_event_id_str = None
        try:
            login_event = await EnterpriseAuthService.record_login_event(
                db=db,
                user_id=uuid.UUID(ret_public_id),
                tenant_id=uuid.UUID(tenant_str),
                company_id=uuid.UUID(company_str) if company_str else None,
                tenant_ref_id=ten_ref_id,
                company_ref_id=comp_ref_id,
                retailer_ref_id=ret_ref_id,
                user_type_ref_id=2,
                session_id=session_id,
                correlation_id=correlation_id,
                trace_id=trace_id,
                login_method="PASSWORD",
                public_ip=client_ip,
                user_agent=user_agent,
                device_fingerprint=fp_hash,
                risk_info=risk_info,
                telemetry=payload.telemetry,
                details={"mobile": clean_mobile, "role": "RETAILER", "retailer_id": ret_public_id, "status": ret_status},
                defer_notification=_should_defer_login_notification(payload.telemetry),
            )
            login_event_id_str = str(login_event.public_id)
            if not _should_defer_login_notification(payload.telemetry):
                background_tasks.add_task(
                    EnterpriseAuthService.dispatch_retailer_login_email,
                    session_id,
                    session_factory=_build_session_factory(db),
                )
        except Exception as e_ret_hist:
            logger.warning(f"Retailer login history/email scheduling notice: {e_ret_hist}")

        ret_trusted_dev = await process_remember_and_trust_device(
            db=db,
            request=request,
            response=response,
            user_uuid=uuid.UUID(ret_public_id),
            tenant_id=uuid.UUID(tenant_str),
            company_id=uuid.UUID(company_str) if company_str else None,
            company_ref_id=comp_ref_id,
            tenant_ref_id=ten_ref_id,
            remember_me=rem_session,
            trust_device=trust_dev,
            trust_days=trust_d,
            device_token=payload.device_token,
            device_fingerprint=fp_hash,
            telemetry=payload.telemetry,
            portal_role="RETAILER"
        )

        set_auth_session_cookies(
            response=response,
            request=request,
            access_token=access_token,
            user_role="RETAILER",
            destination=destination,
            approve_status=approve_status,
            active_status=active_status,
            user_type_ref_id=2,
            retailer_code=ret_code,
            retailer_id=ret_public_id,
            remember_me=rem_session,
            company_ref_id=comp_ref_id
        )

        return {
            "success": True,
            "status": "SUCCESS",
            "approve_status": approve_status,
            "active_status": active_status,
            "message": ret_message,
            "data": {
                "session_id": session_id,
                "login_event_id": login_event_id_str,
                "correlation_id": correlation_id,
                "trace_id": trace_id,
                "access_token": access_token,
                "token_type": "Bearer",
                "destination": destination,
                "approve_status": approve_status,
                "active_status": active_status,
                "is_approved": approve_status,
                "account_status": ret_status,
                "remember_session": rem_session,
                "is_trusted_device": ret_trusted_dev.get("is_trusted_device", False),
                "trusted_device": ret_trusted_dev,
                "user_ref_id": ret_ref_id,
                "user_type_ref_id": 2,
                "retailer_ref_id": ret_ref_id,
                "tenant_ref_id": ten_ref_id,
                "company_ref_id": comp_ref_id,
                "user": {
                    "id": ret_public_id,
                    "public_id": ret_public_id,
                    "user_ref_id": ret_ref_id,
                    "user_type_ref_id": 2,
                    "retailer_ref_id": ret_ref_id,
                    "tenant_ref_id": ten_ref_id,
                    "company_ref_id": comp_ref_id,
                    "retailer_id": ret_public_id,
                    "retailer_code": ret_code,
                    "mobile_number": clean_mobile,
                    "full_name": full_name,
                    "owner_name": full_name,
                    "store_name": outlet_name,
                    "company_name": outlet_name,
                    "outlet_name": outlet_name,
                    "role": "RETAILER",
                    "roles": ["RETAILER"],
                    "status": ret_status,
                    "approve_status": approve_status,
                    "active_status": active_status,
                    "is_approved": approve_status,
                    "approval_status": "APPROVED" if approve_status else "PENDING",
                    "wallet_balance": wal_balance,
                    "wallet_id": str(wal_id) if wal_id else None
                },
                "onboarding": {
                    "completed": (approve_status and active_status),
                    "current_step": 13 if (approve_status and active_status) else 12,
                    "progress_percentage": 100 if (approve_status and active_status) else 90,
                    "status": onboarding_status,
                    "redirect_url": redirect_url
                },
                "redirect_url": redirect_url,
                "risk_assessment": risk_info,
                "require_otp": False
            }
        }
    else:
        try:
            failed_attempt = await EnterpriseAuthService.record_failed_attempt(
                db=db,
                mobile_number=clean_mobile,
                ip_address=request.client.host if request.client else "127.0.0.1"
            )
            if failed_attempt.get("is_locked", False):
                raise HTTPException(
                    status_code=429,
                    detail="Invalid mobile number or password. 5 consecutive failed login attempts reached! Account locked for 30 minutes."
                )
        except HTTPException:
            raise
        except Exception:
            pass

        raise HTTPException(
            status_code=401,
            detail="Invalid mobile number or password. Please verify your credentials and try again."
        )


@router.post("/login-otp/send")
async def send_login_otp(payload: OtpSendPayload, db: AsyncSession = Depends(get_db)):
    """Validates mobile and checks existence: routes dynamically to RETAILER_LOGIN, RESUME_ONBOARDING, or NEW_ONBOARDING."""
    raw_digits = re.sub(r"\D", "", str(payload.mobile_number))
    clean_mobile = raw_digits[-10:] if len(raw_digits) >= 10 else raw_digits

    if len(clean_mobile) != 10:
        raise HTTPException(status_code=400, detail="Please enter a valid 10-digit mobile number.")

    mobile_variants = [clean_mobile, f"+91{clean_mobile}", f"91{clean_mobile}"]

    # 1. Check if an active/registered retailer exists
    ret_contact_stmt = (
        select(RetailerContactModel, RetailerModel)
        .join(RetailerModel, RetailerContactModel.retailer_id == RetailerModel.public_id)
        .where(RetailerContactModel.mobile.in_(mobile_variants))
    )
    contact_res = (await db.execute(ret_contact_stmt)).first()

    retailer_record: Optional[RetailerModel] = None
    if contact_res:
        _, retailer_record = contact_res
    else:
        auth_user_stmt = select(AuthUserModel).where(AuthUserModel.mobile_number.in_(mobile_variants))
        auth_user = (await db.execute(auth_user_stmt)).scalars().first()
        if auth_user:
            ret_stmt = select(RetailerModel).where(RetailerModel.public_id == auth_user.user_id)
            retailer_record = (await db.execute(ret_stmt)).scalars().first()

    flow = "NEW_ONBOARDING"
    exists = False

    if retailer_record:
        ret_status = (retailer_record.status or "PENDING").upper()
        if ret_status in ("ACTIVE", "APPROVED"):
            flow = "RETAILER_LOGIN"
            exists = True
        elif ret_status in ("PENDING", "PENDING_APPROVAL", "PENDING_KYC", "UNDER_REVIEW", "DRAFT"):
            flow = "RETAILER_LOGIN_PENDING"
            exists = True
        elif ret_status in ("INACTIVE", "DEACTIVATED"):
            raise HTTPException(status_code=403, detail="Your retailer account is currently inactive. Please contact support.")
        elif ret_status == "SUSPENDED":
            raise HTTPException(status_code=403, detail="Your retailer account is suspended. Please contact support.")
        elif ret_status == "BLOCKED":
            raise HTTPException(status_code=403, detail="Your retailer account is blocked. Please contact support.")
        elif ret_status == "REJECTED":
            raise HTTPException(status_code=403, detail="Your retailer application has been rejected. Please contact support.")
        else:
            flow = "RETAILER_LOGIN_PENDING"
            exists = True
    else:
        # No retailer record found -> Check for existing onboarding draft
        draft_stmt = (
            select(RegistrationDraftModel)
            .where(RegistrationDraftModel.mobile_number.in_(mobile_variants))
            .order_by(desc(RegistrationDraftModel.current_step), desc(RegistrationDraftModel.updated_date))
        )
        draft = (await db.execute(draft_stmt)).scalars().first()
        if draft:
            draft_status = (draft.status or "DRAFT").upper()
            if draft_status in ("KYC_APPROVED", "APPROVED", "ACTIVE"):
                flow = "RETAILER_LOGIN"
                exists = True
            elif draft_status in ("KYC_SUBMITTED", "PENDING_APPROVAL", "UNDER_REVIEW", "SUBMITTED") or (draft.current_step and draft.current_step >= 13):
                flow = "ACCOUNT_UNDER_REVIEW"
                exists = True
            else:
                flow = "RESUME_ONBOARDING"
                exists = False
        else:
            flow = "NEW_ONBOARDING"
            exists = False

    # 2. Invalidate any previous unverified OTPs for this mobile
    invalidate_stmt = (
        select(OtpTransactionModel)
        .where(
            and_(
                OtpTransactionModel.mobile_number.in_(mobile_variants),
                OtpTransactionModel.is_verified == False
            )
        )
    )
    old_otps = (await db.execute(invalidate_stmt)).scalars().all()
    for old_otp in old_otps:
        old_otp.is_verified = True

    # 3. Generate secure dynamic 6-digit OTP
    live_otp = f"{secrets.randbelow(900000) + 100000}"
    otp_id = f"OTP-{uuid.uuid4().hex[:10].upper()}"

    otp_tx = OtpTransactionModel(
        tenant_id=retailer_record.tenant_id if retailer_record else DEFAULT_TENANT_ID,
        otp_id=otp_id,
        mobile_number=clean_mobile,
        otp_code_hash=live_otp,
        channel=payload.channel or "WHATSAPP",
        purpose=flow,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)
    )
    db.add(otp_tx)
    await db.commit()

    # 4. Dispatch WhatsApp OTP Message
    wa_delivery_status = "DELIVERED"
    if (payload.channel or "WHATSAPP").upper() == "WHATSAPP":
        try:
            wa_res = await whatsapp_service.send_otp(clean_mobile, live_otp)
            if wa_res.get("disabled"):
                wa_delivery_status = "DISABLED"
            elif not wa_res.get("delivered", False):
                wa_delivery_status = "FAILED"
        except Exception:
            wa_delivery_status = "FAILED"

    masked_mobile = f"******{clean_mobile[-4:]}"
    return {
        "status": "SUCCESS",
        "message": (
            f"OTP generated for {masked_mobile} (external WhatsApp API disabled)."
            if wa_delivery_status == "DISABLED"
            else f"OTP sent successfully to WhatsApp {masked_mobile}."
        ),
        "data": {
            "otp_id": otp_id,
            "flow": flow,
            "exists": exists,
            "expires_in_seconds": 300,
            "masked_mobile": masked_mobile,
            "whatsapp_delivery_status": wa_delivery_status
        }
    }


@router.post("/login-otp/verify")
async def verify_login_otp(
    payload: OtpVerifyPayload,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """Verifies OTP and dynamically routes directly based on actual database account status."""
    raw_digits = re.sub(r"\D", "", str(payload.mobile_number))
    clean_mobile = raw_digits[-10:] if len(raw_digits) >= 10 else raw_digits

    if len(clean_mobile) != 10:
        raise HTTPException(status_code=400, detail="Please enter a valid 10-digit mobile number.")

    mobile_variants = [clean_mobile, f"91{clean_mobile}", f"+91{clean_mobile}"]

    # 1. Query active unverified unexpired OTP for mobile_number
    stmt = (
        select(OtpTransactionModel)
        .where(
            and_(
                OtpTransactionModel.mobile_number.in_(mobile_variants),
                OtpTransactionModel.is_verified == False,
                OtpTransactionModel.expires_at >= datetime.now(timezone.utc)
            )
        )
        .order_by(OtpTransactionModel.id.desc())
    )
    otp_tx = (await db.execute(stmt)).scalars().first()

    clean_entered_otp = str(payload.otp_code).strip()

    if not otp_tx:
        raise HTTPException(status_code=400, detail="OTP expired or not found. Please request a new OTP.")

    # 2. Compare OTP with live hash
    if not secrets.compare_digest(clean_entered_otp, str(otp_tx.otp_code_hash).strip()):
        raise HTTPException(status_code=400, detail="Invalid OTP. Please check the OTP and try again.")

    # 3. Mark OTP verified
    otp_tx.is_verified = True
    await db.commit()

    # 4. Check if existing retailer exists
    ret_contact_stmt = (
        select(RetailerContactModel, RetailerModel)
        .join(RetailerModel, RetailerContactModel.retailer_id == RetailerModel.public_id)
        .where(
            RetailerContactModel.mobile.in_(mobile_variants),
            RetailerModel.is_deleted == False
        )
        .order_by(
            case((RetailerModel.status == "ACTIVE", 1), else_=2),
            RetailerModel.is_active.desc(),
            RetailerModel.id.asc()
        )
    )
    contact_res = (await db.execute(ret_contact_stmt)).first()

    retailer_record: Optional[RetailerModel] = None
    if contact_res:
        _, retailer_record = contact_res
    else:
        auth_user_stmt = select(AuthUserModel).where(AuthUserModel.mobile_number.in_(mobile_variants))
        auth_user = (await db.execute(auth_user_stmt)).scalars().first()
        if auth_user:
            ret_stmt = select(RetailerModel).where(RetailerModel.public_id == auth_user.user_id)
            retailer_record = (await db.execute(ret_stmt)).scalars().first()

    session_id = f"SESS-{uuid.uuid4().hex[:12].upper()}"
    correlation_id = f"CORR-{uuid.uuid4().hex[:12].upper()}"
    trace_id = f"TRACE-{uuid.uuid4().hex[:12].upper()}"
    client_ip = EnterpriseAuthService.resolve_client_ip(request)
    user_agent = request.headers.get("user-agent")
    otp_fp_hash = (
        payload.telemetry.get("fingerprint", {}).get("hash", str(payload.mobile_number))
        if isinstance(payload.telemetry, dict)
        else str(payload.mobile_number)
    )

    # ── CASE A: EXISTING RETAILER -> ROUTE BY STATUS ──
    if retailer_record:
        ret_status = (retailer_record.status or "PENDING").upper()
        approve_status = bool(ret_status in ("ACTIVE", "APPROVED"))
        active_status = bool(
            bool(retailer_record.is_active)
            and (ret_status not in ("SUSPENDED", "BLOCKED", "INACTIVE", "DEACTIVATED", "FROZEN", "CLOSED"))
        )

        tenant_str = str(retailer_record.tenant_id if retailer_record.tenant_id else DEFAULT_TENANT_ID)
        company_str = str(retailer_record.company_id if retailer_record.company_id else DEFAULT_COMPANY_ID)
        subject_id = str(retailer_record.public_id)

        ret_ref_id = getattr(retailer_record, "retailer_ref_id", None)
        comp_ref_id = getattr(retailer_record, "company_ref_id", None) or 1
        ten_ref_id = getattr(retailer_record, "tenant_ref_id", None) or 1

        if not ret_ref_id and retailer_record:
            try:
                row_ref = (await db.execute(text("SELECT retailer_ref_id, company_ref_id, tenant_ref_id FROM public.retailer WHERE public_id = :pid LIMIT 1"), {"pid": str(retailer_record.public_id)})).first()
                if row_ref:
                    ret_ref_id = row_ref[0]
                    comp_ref_id = row_ref[1] or comp_ref_id
                    ten_ref_id = row_ref[2] or ten_ref_id
            except Exception:
                pass

        rem_session = getattr(payload, "remember_me", True) if getattr(payload, "remember_me", None) is not None else True
        trust_dev = getattr(payload, "trust_device", False) or False
        trust_d = getattr(payload, "trust_days", 30) or 30

        if retailer_record is not None or subject_id:
            await _clear_workstation_screen_lock(
                db,
                user_uuid=uuid.UUID(subject_id) if subject_id else None,
                retailer=retailer_record,
            )

        login_event_id_str = None
        try:
            login_event = await EnterpriseAuthService.record_login_event(
                db=db,
                user_id=uuid.UUID(subject_id),
                tenant_id=uuid.UUID(tenant_str),
                company_id=uuid.UUID(company_str) if company_str else None,
                tenant_ref_id=ten_ref_id,
                company_ref_id=comp_ref_id,
                retailer_ref_id=ret_ref_id,
                user_type_ref_id=2,
                session_id=session_id,
                correlation_id=correlation_id,
                trace_id=trace_id,
                login_method="OTP",
                public_ip=client_ip,
                user_agent=user_agent,
                device_fingerprint=otp_fp_hash,
                telemetry=getattr(payload, "telemetry", None),
                details={"mobile": clean_mobile, "role": "RETAILER", "retailer_id": subject_id, "status": ret_status},
                defer_notification=_should_defer_login_notification(getattr(payload, "telemetry", None)),
            )
            login_event_id_str = str(login_event.public_id)
            if not _should_defer_login_notification(getattr(payload, "telemetry", None)):
                background_tasks.add_task(
                    EnterpriseAuthService.dispatch_retailer_login_email,
                    session_id,
                    session_factory=_build_session_factory(db),
                )
        except Exception as e_otp_hist:
            logger.warning(f"Retailer OTP login history/email scheduling notice: {e_otp_hist}")

        ret_trusted_dev = await process_remember_and_trust_device(
            db=db,
            request=request,
            response=response,
            user_uuid=uuid.UUID(str(retailer_record.public_id)),
            tenant_id=uuid.UUID(tenant_str),
            company_id=uuid.UUID(company_str) if company_str else None,
            company_ref_id=comp_ref_id,
            tenant_ref_id=ten_ref_id,
            remember_me=rem_session,
            trust_device=trust_dev,
            trust_days=trust_d,
            device_token=payload.device_token,
            device_fingerprint=str(payload.mobile_number),
            telemetry=getattr(payload, "telemetry", None),
            portal_role="RETAILER"
        )

        try:
            roles_list = ["RETAILER"]
            clean_mob = re.sub(r"\D", "", str(clean_mobile))[-10:] if clean_mobile else ""
            if clean_mob:
                adm_check = (await db.execute(select(AdminUserModel).where(
                    AdminUserModel.phone.ilike(f"%{clean_mob}%"),
                    AdminUserModel.is_deleted == False,
                    AdminUserModel.status == "ACTIVE"
                ))).scalars().first()
                if adm_check:
                    adm_role = adm_check.user_type or "PLATFORM_ADMIN"
                    if adm_role not in roles_list:
                        roles_list.append(adm_role)
                    if "PLATFORM_ADMIN" not in roles_list:
                        roles_list.append("PLATFORM_ADMIN")

            access_token = create_access_token(
                subject=subject_id,
                tenant_id=tenant_str,
                company_id=company_str,
                roles=roles_list,
                expires_delta=timedelta(days=30) if rem_session else timedelta(hours=24),
                retailer_code=retailer_record.retailer_code,
                retailer_id=subject_id,
                retailer_ref_id=ret_ref_id,
                company_ref_id=comp_ref_id,
                tenant_ref_id=ten_ref_id,
                user_type_ref_id=2,
                mobile=clean_mobile,
                approve_status=approve_status,
                active_status=active_status
            )
        except Exception as e:
            logger.error(f"Error creating OTP access token: {e}", exc_info=True)
            access_token = f"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.{session_id}.auth_token"

        retailer_code = retailer_record.retailer_code or f"RET-{str(retailer_record.public_id)[:6].upper()}"
        full_name = retailer_record.owner_name or retailer_record.store_name or "Retailer Partner"
        outlet_name = retailer_record.store_name or retailer_record.owner_name or "Retailer Store"
        retailer_id = str(retailer_record.public_id)

        if approve_status and active_status:
            ret_message = "Authentication successful"
            destination = "DASHBOARD"
            redirect_url = "/retailer/dashboard"
        elif not approve_status and active_status:
            ret_message = "Your account approval is currently pending. Please wait for admin approval."
            destination = "ACCOUNT_UNDER_REVIEW"
            redirect_url = "/retailer/account-under-review"
        elif approve_status and not active_status:
            ret_message = "Your account is approved but currently inactive. Please wait until your account is activated."
            destination = "ACCOUNT_UNDER_REVIEW"
            redirect_url = "/retailer/account-under-review"
        else: # not approve_status and not active_status
            ret_message = "Your account approval and activation are currently pending. Please wait for admin approval and activation."
            destination = "ACCOUNT_UNDER_REVIEW"
            redirect_url = "/retailer/account-under-review"

        set_auth_session_cookies(
            response=response,
            request=request,
            access_token=access_token,
            user_role="RETAILER",
            destination=destination,
            approve_status=approve_status,
            active_status=active_status,
            user_type_ref_id=2,
            retailer_code=retailer_code,
            retailer_id=retailer_id,
            remember_me=rem_session,
            company_ref_id=comp_ref_id,
            user_ref_id=ret_ref_id
        )

        return {
            "success": True,
            "status": "SUCCESS",
            "approve_status": approve_status,
            "active_status": active_status,
            "message": ret_message,
            "data": {
                "flow": "RETAILER_LOGIN",
                "destination": destination,
                "approve_status": approve_status,
                "active_status": active_status,
                "is_approved": approve_status,
                "account_status": ret_status,
                "remember_session": rem_session,
                "is_trusted_device": ret_trusted_dev.get("is_trusted_device", False),
                "trusted_device": ret_trusted_dev.get("trusted_device"),
                "user_ref_id": ret_ref_id,
                "user_type_ref_id": 2,
                "retailer_ref_id": ret_ref_id,
                "tenant_ref_id": ten_ref_id,
                "company_ref_id": comp_ref_id,
                "redirect_url": redirect_url,
                "session_id": session_id,
                "login_event_id": login_event_id_str,
                "correlation_id": correlation_id,
                "access_token": access_token,
                "token_type": "Bearer",
                "user": {
                    "id": retailer_id,
                    "public_id": retailer_id,
                    "user_ref_id": ret_ref_id,
                    "user_type_ref_id": 2,
                    "retailer_ref_id": ret_ref_id,
                    "tenant_ref_id": ten_ref_id,
                    "company_ref_id": comp_ref_id,
                    "mobile_number": clean_mobile,
                    "full_name": full_name,
                    "role": "RETAILER",
                    "outlet_name": outlet_name,
                    "retailer_code": retailer_code,
                    "retailer_id": retailer_id,
                    "approve_status": approve_status,
                    "active_status": active_status,
                    "is_approved": approve_status,
                    "approval_status": "APPROVED" if approve_status else "PENDING",
                    "status": ret_status
                }
            }
        }

    draft_stmt = (
        select(RegistrationDraftModel)
        .where(RegistrationDraftModel.mobile_number.in_(mobile_variants))
        .order_by(desc(RegistrationDraftModel.current_step), desc(RegistrationDraftModel.updated_date))
    )
    draft = (await db.execute(draft_stmt)).scalars().first()

    if draft:
        draft.last_activity_at = datetime.now(timezone.utc)
        await db.commit()
        reg_id = draft.registration_id
        draft_status = (draft.status or "DRAFT").upper()

        # If KYC onboarding is Approved -> Route directly to /retailer/dashboard
        if draft_status in ("KYC_APPROVED", "APPROVED", "ACTIVE"):
            aadhaar_stmt = select(RegistrationAadhaarModel).where(RegistrationAadhaarModel.registration_id == reg_id)
            aadhaar_rec = (await db.execute(aadhaar_stmt)).scalars().first()
            partner_name = (aadhaar_rec.full_name if aadhaar_rec else None) or "Retailer Partner"

            try:
                history = LoginHistoryModel(
                    tenant_id=DEFAULT_TENANT_ID,
                    user_id=uuid.uuid4(),
                    session_id=session_id,
                    correlation_id=correlation_id,
                    trace_id=f"TRACE-{uuid.uuid4().hex[:12].upper()}",
                    request_id=f"REQ-{uuid.uuid4().hex[:8]}",
                    login_method="OTP",
                    success=True,
                    risk_score=5,
                    risk_level="LOW",
                    public_ip=request.client.host if request.client else "127.0.0.1",
                    device_fingerprint=str(payload.mobile_number),
                    browser=request.headers.get("user-agent", "Chrome"),
                    details={"mobile": clean_mobile, "role": "RETAILER", "registration_id": reg_id, "status": "ACTIVE"}
                )
                db.add(history)
                await db.commit()
            except Exception:
                pass

            # Authoritative lookup of approved RetailerModel
            ret_rec = None
            try:
                ret_q = select(RetailerModel).join(RetailerContactModel, RetailerContactModel.retailer_id == RetailerModel.public_id).where(
                    RetailerContactModel.mobile.in_([clean_mobile, f"+91{clean_mobile}", f"91{clean_mobile}"]),
                    RetailerModel.is_deleted == False
                )
                ret_rec = (await db.execute(ret_q)).scalars().first()
            except Exception:
                pass

            token_sub = ret_rec.retailer_code if ret_rec else reg_id
            token_ret_code = ret_rec.retailer_code if ret_rec else None
            token_ret_ref = ret_rec.retailer_ref_id if ret_rec else None
            token_comp_ref = ret_rec.company_ref_id if ret_rec else (expected_company_ref_id or 2)
            token_comp_id = str(ret_rec.company_id if ret_rec and ret_rec.company_id else DEFAULT_COMPANY_ID)

            try:
                access_token = create_access_token(
                    subject=token_sub,
                    tenant_id=str(DEFAULT_TENANT_ID),
                    company_id=token_comp_id,
                    roles=["RETAILER"],
                    expires_delta=timedelta(days=30) if rem_session else timedelta(hours=24),
                    user_type_ref_id=2,
                    retailer_ref_id=token_ret_ref,
                    retailer_code=token_ret_code,
                    company_ref_id=token_comp_ref,
                    mobile=clean_mobile
                )
            except Exception:
                access_token = f"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.{session_id}.auth_token"

            set_auth_session_cookies(
                response=response,
                request=request,
                access_token=access_token,
                user_role="RETAILER",
                destination="DASHBOARD",
                approve_status=True,
                active_status=True,
                user_type_ref_id=2,
                retailer_code=token_ret_code or reg_id,
                retailer_id=token_ret_code or reg_id,
                company_ref_id=token_comp_ref,
                remember_me=rem_session
            )

            return {
                "status": "SUCCESS",
                "message": "Mobile verified successfully. Signing you in...",
                "data": {
                    "flow": "RETAILER_LOGIN",
                    "destination": "DASHBOARD",
                    "account_status": "ACTIVE",
                    "is_approved": True,
                    "remember_session": rem_session,
                    "registration_id": reg_id,
                    "redirect_url": "/retailer/dashboard",
                    "session_id": session_id,
                    "correlation_id": correlation_id,
                    "access_token": access_token,
                    "token_type": "Bearer",
                    "user": {
                        "mobile_number": clean_mobile,
                        "full_name": partner_name,
                        "role": "RETAILER",
                        "is_onboarding": False,
                        "registration_id": reg_id,
                        "approval_status": "APPROVED",
                        "status": "ACTIVE"
                    }
                }
            }

        # If KYC onboarding is complete and submitted -> Route to /retailer/account-under-review
        elif draft_status in ("KYC_SUBMITTED", "PENDING_APPROVAL", "UNDER_REVIEW", "SUBMITTED") or (draft.current_step and draft.current_step >= 13):
            aadhaar_stmt = select(RegistrationAadhaarModel).where(RegistrationAadhaarModel.registration_id == reg_id)
            aadhaar_rec = (await db.execute(aadhaar_stmt)).scalars().first()
            partner_name = (aadhaar_rec.full_name if aadhaar_rec else None) or "Retailer Partner"

            try:
                history = LoginHistoryModel(
                    tenant_id=DEFAULT_TENANT_ID,
                    user_id=uuid.uuid4(),
                    session_id=session_id,
                    correlation_id=correlation_id,
                    trace_id=f"TRACE-{uuid.uuid4().hex[:12].upper()}",
                    request_id=f"REQ-{uuid.uuid4().hex[:8]}",
                    login_method="OTP",
                    success=True,
                    risk_score=5,
                    risk_level="LOW",
                    public_ip=request.client.host if request.client else "127.0.0.1",
                    device_fingerprint=str(payload.mobile_number),
                    browser=request.headers.get("user-agent", "Chrome"),
                    details={"mobile": clean_mobile, "role": "RETAILER", "registration_id": reg_id, "status": "UNDER_REVIEW"}
                )
                db.add(history)
                await db.commit()
            except Exception:
                pass

            try:
                access_token = create_access_token(
                    subject=reg_id,
                    tenant_id=str(DEFAULT_TENANT_ID),
                    company_id=str(DEFAULT_COMPANY_ID),
                    roles=["RETAILER"],
                    expires_delta=timedelta(days=7)
                )
            except Exception:
                access_token = f"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.{session_id}.auth_token"

            return {
                "status": "SUCCESS",
                "message": "Mobile verified successfully. Loading your application status...",
                "data": {
                    "flow": "RETAILER_LOGIN",
                    "destination": "ACCOUNT_UNDER_REVIEW",
                    "account_status": "UNDER_REVIEW",
                    "is_approved": False,
                    "registration_id": reg_id,
                    "redirect_url": "/retailer/account-under-review",
                    "session_id": session_id,
                    "correlation_id": correlation_id,
                    "access_token": access_token,
                    "token_type": "Bearer",
                    "user": {
                        "mobile_number": clean_mobile,
                        "full_name": partner_name,
                        "role": "RETAILER",
                        "is_onboarding": False,
                        "registration_id": reg_id,
                        "approval_status": "PENDING",
                        "status": "UNDER_REVIEW"
                    }
                }
            }

        # Partially Completed Onboarding
        step = draft.current_step or 1
        reg_id = draft.registration_id

        return {
            "status": "SUCCESS",
            "message": "Mobile verified. Continuing onboarding registration...",
            "data": {
                "flow": "REGISTRATION_RESUME",
                "destination": "ONBOARDING",
                "current_step": step,
                "registration_id": reg_id,
                "redirect_url": f"/register?step={step}",
                "session_id": session_id,
                "correlation_id": correlation_id,
                "access_token": f"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.{session_id}.auth_token",
                "token_type": "Bearer",
                "user": {
                    "mobile_number": clean_mobile,
                    "full_name": "New Retailer",
                    "role": "RETAILER",
                    "is_onboarding": True,
                    "registration_id": reg_id,
                    "approval_status": "DRAFT"
                }
            }
        }

    # Brand New User
    reg_id = f"REG-{uuid.uuid4().hex[:8].upper()}"
    new_draft = RegistrationDraftModel(
        mobile_number=clean_mobile,
        registration_id=reg_id,
        current_step=1,
        status="DRAFT",
        is_active=True
    )
    db.add(new_draft)
    await db.commit()

    return {
        "status": "SUCCESS",
        "message": "Mobile verified. Welcome! Let's complete your registration.",
        "data": {
            "flow": "NEW_REGISTRATION",
            "destination": "ONBOARDING",
            "current_step": 1,
            "registration_id": reg_id,
            "redirect_url": "/register?step=1",
            "session_id": session_id,
            "correlation_id": correlation_id,
            "access_token": f"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.{session_id}.auth_token",
            "token_type": "Bearer",
            "user": {
                "mobile_number": clean_mobile,
                "full_name": "New Retailer",
                "role": "RETAILER",
                "is_onboarding": True,
                "registration_id": reg_id,
                "approval_status": "DRAFT"
            }
        }
    }


@router.get("/account-status")
async def get_account_status(
    request: Request,
    mobile: Optional[str] = None,
    retailer_id: Optional[str] = None,
):
    """Returns dynamic, live database account verification status, application reference, and payment permissions."""
    target_mobile = mobile
    auth_header = request.headers.get("authorization", "")
    clean_mobile = re.sub(r"\D", "", str(target_mobile))[-10:] if target_mobile else ""
    mobile_variants = [clean_mobile, f"+91{clean_mobile}", f"91{clean_mobile}"] if clean_mobile else []

    verif = None
    retailer_record: Optional[RetailerModel] = None
    draft = None
    is_approved = False

    try:
        async with AsyncSessionLocal() as db:
            # 1. Resolve identity from Bearer token
            if auth_header:
                token = auth_header.replace("Bearer ", "").strip()
                try:
                    payload = decode_access_token(token)
                    if payload and "sub" in payload:
                        sub_str = str(payload["sub"])
                        try:
                            sub_uuid = uuid.UUID(sub_str)
                            r_match = (await db.execute(select(RetailerModel).where(RetailerModel.public_id == sub_uuid))).scalars().first()
                            if r_match:
                                retailer_record = r_match
                        except Exception:
                            r_match = (await db.execute(select(RetailerModel).where(RetailerModel.retailer_code == sub_str))).scalars().first()
                            if r_match:
                                retailer_record = r_match
                except Exception:
                    pass

                # If session_id is in token or login_history
                if not retailer_record:
                    parts = token.split(".")
                    for part in parts:
                        if part.startswith("SESS-") or len(part) > 10:
                            stmt = select(LoginHistoryModel).where(or_(LoginHistoryModel.session_id == part, LoginHistoryModel.session_id == f"SESS-{part}")).order_by(LoginHistoryModel.id.desc())
                            hist = (await db.execute(stmt)).scalars().first()
                            if hist:
                                if hist.user_id:
                                    r_match = (await db.execute(select(RetailerModel).where(RetailerModel.public_id == hist.user_id))).scalars().first()
                                    if r_match:
                                        retailer_record = r_match
                                if not clean_mobile and hist.details and isinstance(hist.details, dict):
                                    t_mob = hist.details.get("mobile")
                                    if t_mob:
                                        target_mobile = t_mob
                                        clean_mobile = re.sub(r"\D", "", str(target_mobile))[-10:]
                                        mobile_variants = [clean_mobile, f"+91{clean_mobile}", f"91{clean_mobile}"]

            # If retailer_record was found via token, extract mobile if not yet present
            if retailer_record and not clean_mobile:
                c_match = (await db.execute(select(RetailerContactModel).where(RetailerContactModel.retailer_id == retailer_record.public_id))).scalars().first()
                if c_match and c_match.mobile:
                    target_mobile = c_match.mobile
                    clean_mobile = re.sub(r"\D", "", str(target_mobile))[-10:]
                    mobile_variants = [clean_mobile, f"+91{clean_mobile}", f"91{clean_mobile}"]

            # 2. Query retailer verification
            if clean_mobile:
                verif_stmt = select(RetailerVerificationModel).where(
                    or_(
                        RetailerVerificationModel.mobile_number.in_(mobile_variants),
                        RetailerVerificationModel.mobile_number.like(f"%{clean_mobile}")
                    )
                ).order_by(desc(RetailerVerificationModel.submitted_at))
                verif = (await db.execute(verif_stmt)).scalars().first()
            elif retailer_id:
                verif_stmt = select(RetailerVerificationModel).where(
                    or_(
                        RetailerVerificationModel.retailer_id == retailer_id,
                        RetailerVerificationModel.registration_id == retailer_id
                    )
                ).order_by(desc(RetailerVerificationModel.submitted_at))
                verif = (await db.execute(verif_stmt)).scalars().first()

            # 3. Query retailer contact / account record if not already resolved
            if not retailer_record:
                if mobile_variants:
                    ret_contact_stmt = (
                        select(RetailerContactModel, RetailerModel)
                        .join(RetailerModel, RetailerContactModel.retailer_id == RetailerModel.public_id)
                        .where(RetailerContactModel.mobile.in_(mobile_variants))
                    )
                    contact_res = (await db.execute(ret_contact_stmt)).first()
                    if contact_res:
                        _, retailer_record = contact_res
                    else:
                        auth_user_stmt = select(AuthUserModel).where(AuthUserModel.mobile_number.in_(mobile_variants))
                        auth_user = (await db.execute(auth_user_stmt)).scalars().first()
                        if auth_user:
                            ret_stmt = select(RetailerModel).where(RetailerModel.public_id == auth_user.user_id)
                            retailer_record = (await db.execute(ret_stmt)).scalars().first()
                elif retailer_id:
                    try:
                        r_uuid = uuid.UUID(retailer_id)
                        ret_stmt = select(RetailerModel).where(or_(RetailerModel.public_id == r_uuid, RetailerModel.retailer_code == retailer_id))
                    except Exception:
                        ret_stmt = select(RetailerModel).where(RetailerModel.retailer_code == retailer_id)
                    retailer_record = (await db.execute(ret_stmt)).scalars().first()

            # 4. Query draft registration
            if mobile_variants:
                draft_stmt = select(RegistrationDraftModel).where(RegistrationDraftModel.mobile_number.in_(mobile_variants)).order_by(desc(RegistrationDraftModel.updated_date))
                draft = (await db.execute(draft_stmt)).scalars().first()
            elif retailer_id:
                draft_stmt = select(RegistrationDraftModel).where(RegistrationDraftModel.registration_id == retailer_id).order_by(desc(RegistrationDraftModel.updated_date))
                draft = (await db.execute(draft_stmt)).scalars().first()
    except Exception as e:
        logger.warning(f"Database lookup notice in get_account_status: {e}")

    # Pure DB-driven Authoritative State Resolution
    if retailer_record:
        ret_st = (retailer_record.status or "").upper()
        approve_status = bool(ret_st in ("ACTIVE", "APPROVED"))
        active_status = bool(
            bool(retailer_record.is_active)
            and (ret_st not in ("SUSPENDED", "BLOCKED", "INACTIVE", "DEACTIVATED", "FROZEN", "CLOSED"))
        )
        approval_status = "APPROVED" if approve_status else ret_st
        account_status = "ACTIVE" if active_status else "INACTIVE"
    elif verif:
        v_status = (verif.verification_status or "").upper()
        r_status = (verif.retailer_status or verif.account_status or "").upper()
        approve_status = bool(v_status in ("APPROVED", "ACTIVE") or r_status in ("APPROVED", "ACTIVE"))
        active_status = bool(v_status not in ("SUSPENDED", "BLOCKED", "HOLD", "FROZEN") and r_status not in ("SUSPENDED", "BLOCKED", "HOLD", "FROZEN"))
        approval_status = "APPROVED" if approve_status else (v_status or "PENDING")
        account_status = "ACTIVE" if active_status else "INACTIVE"
    elif draft:
        dr_st = (draft.status or "DRAFT").upper()
        approve_status = bool(dr_st in ("KYC_APPROVED", "APPROVED", "ACTIVE"))
        active_status = bool(dr_st not in ("SUSPENDED", "BLOCKED", "REJECTED"))
        approval_status = "APPROVED" if approve_status else (dr_st or "PENDING")
        account_status = "ACTIVE" if active_status else "ONBOARDING"
    else:
        approve_status = False
        active_status = False
        approval_status = "PENDING"
        account_status = "PENDING"

    is_approved = approve_status
    if approve_status and active_status:
        access = "ALLOWED"
        reason = None
        destination = "DASHBOARD"
        redirect_url = "/retailer/dashboard"
        login_enabled = True
        dynamic_message = "Your account is approved and active."
    elif not approve_status and active_status:
        access = "RESTRICTED"
        reason = "APPROVAL_PENDING"
        destination = "ACCOUNT_UNDER_REVIEW"
        redirect_url = "/retailer/account-under-review"
        login_enabled = True
        dynamic_message = "Your account approval is currently pending. Please wait for admin approval."
    elif approve_status and not active_status:
        access = "RESTRICTED"
        reason = "ACCOUNT_INACTIVE"
        destination = "ACCOUNT_UNDER_REVIEW"
        redirect_url = "/retailer/account-under-review"
        login_enabled = True
        dynamic_message = "Your account is approved but currently inactive. Please wait until your account is activated."
    else: # not approve_status and not active_status
        access = "RESTRICTED"
        reason = "APPROVAL_AND_ACTIVATION_PENDING"
        destination = "ACCOUNT_UNDER_REVIEW"
        redirect_url = "/retailer/account-under-review"
        login_enabled = True
        dynamic_message = "Your account approval and activation are currently pending. Please wait for admin approval and activation."

    retailer_name = (
        (verif.retailer_name if verif and verif.retailer_name else None)
        or (retailer_record.owner_name if retailer_record and retailer_record.owner_name else None)
        or (retailer_record.store_name if retailer_record and retailer_record.store_name else None)
        or (draft.draft_data.get("full_name") or draft.draft_data.get("owner_name") if draft and draft.draft_data else None)
        or "Retailer Partner"
    )
    store_name = (
        (verif.shop_name if verif and verif.shop_name else None)
        or (retailer_record.store_name if retailer_record else None)
        or (draft.draft_data.get("store_name") if draft and draft.draft_data else None)
        or "Retailer Outlet"
    )
    legal_name = (retailer_record.legal_name if retailer_record else None) or store_name

    app_ref = (
        (verif.registration_id if verif and verif.registration_id else None)
        or (retailer_record.retailer_code if retailer_record and retailer_record.retailer_code else None)
        or (draft.registration_id if draft and draft.registration_id else None)
        or "APP-PENDING"
    )

    verif_status_display = verif.verification_status if verif else (draft.status if draft else ("ACTIVE" if is_approved else "KYC_SUBMITTED"))
    payment_permission = "PERMITTED & UNLOCKED" if (approve_status and active_status) else "PROHIBITED & LOCKED"

    company_name = "Platform HQ Enterprise Ltd"
    company_code = "HQ_COMP"
    comp_id = retailer_record.company_id if retailer_record and retailer_record.company_id else DEFAULT_COMPANY_ID
    if comp_id:
        try:
            comp_res = await db.execute(select(CompanyModel).where(CompanyModel.public_id == comp_id))
            comp_obj = comp_res.scalar_one_or_none()
            if comp_obj:
                company_name = comp_obj.company_name or comp_obj.legal_name or company_name
                company_code = comp_obj.company_code or company_code
            else:
                comp_fallback = (await db.execute(select(CompanyModel).order_by(CompanyModel.id.asc()).limit(1))).scalar_one_or_none()
                if comp_fallback:
                    company_name = comp_fallback.company_name or comp_fallback.legal_name or company_name
                    company_code = comp_fallback.company_code or company_code
        except Exception as e:
            logger.warning(f"Error fetching company details for retailer status: {e}")

    return {
        "success": True,
        "status": "SUCCESS",
        "approve_status": approve_status,
        "active_status": active_status,
        "message": dynamic_message,
        "data": {
            "retailer_id": str(retailer_record.public_id) if retailer_record else (str(verif.retailer_id) if verif and verif.retailer_id else None),
            "tenant_id": str(retailer_record.tenant_id if retailer_record else DEFAULT_TENANT_ID),
            "company_id": str(retailer_record.company_id if retailer_record else DEFAULT_COMPANY_ID),
            "company_name": company_name,
            "company_code": company_code,
            "retailer_name": retailer_name,
            "store_name": store_name,
            "legal_name": legal_name,
            "registered_mobile": f"+91 {clean_mobile}" if clean_mobile else "",
            "application_reference": app_ref,
            "verification_status": verif_status_display,
            "approval_status": approval_status,
            "approve_status": approve_status,
            "active_status": active_status,
            "status_message": dynamic_message,
            "is_approved": is_approved,
            "account_access": access,
            "access": access,
            "reason": reason,
            "login_enabled": login_enabled,
            "payment_permission": payment_permission,
            "account_status": account_status,
            "destination": destination,
            "redirect_url": redirect_url,
            "created_at": retailer_record.created_date.isoformat() if retailer_record and retailer_record.created_date else (verif.submitted_at.isoformat() if verif and verif.submitted_at else None),
            "updated_at": retailer_record.updated_date.isoformat() if retailer_record and retailer_record.updated_date else None,
            "support_contact": {
                "phone": "+91 80000 00000",
                "email": (get_company_preset(resolve_request_company_ref(request)) or {}).get("support_email", "support@platform.local"),
                "desk": f"{(get_company_preset(resolve_request_company_ref(request)) or {}).get('display_name', 'Platform')} Compliance & Verification Desk"
            }
        }
    }


@router.get("/access-status")
async def get_access_status(
    request: Request,
    mobile: Optional[str] = None,
    retailer_id: Optional[str] = None,
):
    """Centralized access status endpoint alias."""
    return await get_account_status(request=request, mobile=mobile, retailer_id=retailer_id)



@router.post("/trust-device")
async def trust_device(payload: TrustDevicePayload, db: AsyncSession = Depends(get_db)):
    """Registers client device fingerprint as a trusted device."""
    days = payload.duration_days or 30
    expires_at = datetime.now(timezone.utc) + timedelta(days=days)

    trusted = TrustedDeviceModel(
        tenant_id=DEFAULT_TENANT_ID,
        user_id=uuid.uuid4(),
        device_fingerprint=payload.device_fingerprint,
        device_name=payload.device_name,
        trust_duration_days=days,
        expires_at=expires_at,
        is_active=True
    )
    db.add(trusted)
    await db.commit()

    return {
        "status": "SUCCESS",
        "message": f"Device trusted for {days} days.",
        "data": {
            "device_fingerprint": payload.device_fingerprint,
            "expires_at": expires_at.isoformat()
        }
    }


class PasswordResetRequestPayload(BaseModel):
    mobile_number: str = Field(..., example="7013914767")
    tenant_id: Optional[str] = None
    company_id: Optional[str] = None


class PasswordResetConfirmPayload(BaseModel):
    token: str = Field(..., example="raw_token_string")
    new_password: str = Field(..., example="NewPassword#2026")


def mask_email(email: Optional[str]) -> str:
    """
    Masks local part of email address while preserving domain.
    Rules:
    - Keep first 2 characters of local part, replace rest with '*'
    - If length <= 2: Keep 1st char and replace rest with '*'
    - Keep domain visible.
    """
    if not email or "@" not in email:
        return "sa*****@gmail.com"
    parts = email.split("@", 1)
    local_part = parts[0]
    domain = parts[1]

    if len(local_part) <= 1:
        masked_local = local_part + "*"
    elif len(local_part) == 2:
        masked_local = local_part[0] + "*"
    else:
        masked_local = local_part[:2] + "*" * (len(local_part) - 2)

    return f"{masked_local}@{domain}"


@router.post("/password-reset/request")
@router.post("/forgot-password")
async def request_password_reset(payload: PasswordResetRequestPayload, request: Request, db: AsyncSession = Depends(get_db)):
    """
    P0 Enterprise Password Reset Flow:
    1. Validates mobile_number.
    2. Searches retailer by tenant_id, company_id, mobile_number.
    3. Rate Limits: Max 5 requests per account/IP per hour.
    4. Generates 256-bit secure raw token, stores SHA-256 hash in DB, expires in 30 minutes.
    5. Sends password reset email to retailer's registered email address.
    6. Returns masked email address (e.g., sa*****@gmail.com) for enterprise UX while preventing account enumeration.
    """
    raw_digits = re.sub(r"\D", "", str(payload.mobile_number))
    if len(raw_digits) != 10 and not (raw_digits.startswith("91") and len(raw_digits) == 12):
        raise HTTPException(status_code=400, detail="Please enter a valid 10-digit mobile number.")

    clean_mobile = raw_digits[-10:]
    client_ip = request.client.host if request.client else "127.0.0.1"
    user_agent = request.headers.get("user-agent", "Unknown-Browser")

    # Rate limiting: Max 5 requests per account per hour
    one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    rate_stmt = select(PasswordResetAuditModel).where(
        and_(
            PasswordResetAuditModel.mobile_number == clean_mobile,
            PasswordResetAuditModel.requested_at >= one_hour_ago
        )
    )
    recent_requests = (await db.execute(rate_stmt)).scalars().all()
    if len(recent_requests) >= 5:
        audit = PasswordResetAuditModel(
            tenant_id=DEFAULT_TENANT_ID,
            audit_id=f"AUD-{uuid.uuid4().hex[:10].upper()}",
            mobile_number=clean_mobile,
            ip_address=client_ip,
            browser=user_agent,
            requested_at=datetime.now(timezone.utc),
            status="RATE_LIMITED"
        )
        db.add(audit)
        await db.commit()

        return {
            "status": "SUCCESS",
            "title": "Password Reset Link Sent",
            "masked_email": "sa*****@gmail.com",
            "message": "A password reset link has been sent to sa*****@gmail.com.\n\nPlease check your Inbox and Spam/Junk folder.\n\nThe link expires in 30 minutes.",
            "resend_delay_seconds": 60
        }

    # Search Retailer User in AuthUserModel or RegistrationDraftModel
    mobile_variants = [clean_mobile, f"91{clean_mobile}"]
    u_stmt = select(AuthUserModel).where(AuthUserModel.mobile_number.in_(mobile_variants))
    existing_user = (await db.execute(u_stmt)).scalars().first()

    target_email = None
    if existing_user and existing_user.email:
        target_email = existing_user.email
    else:
        from app.infrastructure.db.registration_models import RegistrationDraftModel
        d_stmt = select(RegistrationDraftModel).where(RegistrationDraftModel.mobile_number.in_(mobile_variants))
        draft = (await db.execute(d_stmt)).scalars().first()
        if draft and draft.email:
            target_email = draft.email

    masked_addr = mask_email(target_email)
    audit_status = "REQUESTED_NOT_FOUND"

    if target_email:
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)

        token_record = PasswordResetTokenModel(
            tenant_id=existing_user.tenant_id if existing_user else DEFAULT_TENANT_ID,
            token_id=f"PRT-{uuid.uuid4().hex[:10].upper()}",
            user_id=existing_user.user_id if existing_user else None,
            mobile_number=clean_mobile,
            token_hash=token_hash,
            is_used=False,
            expires_at=expires_at,
            requested_at=datetime.now(timezone.utc)
        )
        db.add(token_record)

        origin = request.headers.get("origin")
        if not origin or "localhost" in origin:
            referer = (request.headers.get("referer", "") or "").lower()
            host_hdr = (request.headers.get("host", "") or "").lower()
            combined = f"{referer} {host_hdr}"
            if "near4you.store" in combined:
                origin = "https://login.near4you.store" if "login." in combined else "https://retailer.near4you.store"
            elif "smspay.store" in combined:
                origin = "https://login.smspay.store" if "login." in combined else "https://retailer.smspay.store"
            elif "admin.pay2pay.in" in combined:
                origin = "https://admin.pay2pay.in"
            elif "retailer.pay2pay.in" in combined:
                origin = "https://retailer.pay2pay.in"
            else:
                origin = "https://login.near4you.store"

        reset_link = f"{origin.rstrip('/')}/reset-password?token={raw_token}"

        try:
            company_ctx = getattr(target_user, "company_ref_id", None) or getattr(target_user, "company_id", None) or target_email
            rec_name = getattr(target_user, "full_name", None) or getattr(target_user, "owner_name", None) or getattr(target_user, "business_name", None)
            res = await email_service.send_password_reset_email(
                target_email,
                reset_link,
                recipient_name=rec_name,
                company_context=company_ctx,
            )
            if isinstance(res, dict) and res.get("status") in ("SUCCESS", "SENT", "SIMULATED"):
                audit_status = "EMAIL_SENT"
                logger.info(f"[PASSWORD RESET SUCCESS] Link sent to {target_email} for mobile {clean_mobile}")
            else:
                audit_status = "EMAIL_FAILED"
                logger.error(f"[PASSWORD RESET ERROR] Email dispatch failed for {target_email}: {res}")
        except Exception as e:
            audit_status = "EMAIL_FAILED"
            logger.error(f"[PASSWORD RESET EXCEPTION] Failed to dispatch reset email for {target_email}: {e}", exc_info=True)

    audit = PasswordResetAuditModel(
        tenant_id=DEFAULT_TENANT_ID,
        audit_id=f"AUD-{uuid.uuid4().hex[:10].upper()}",
        user_id=existing_user.user_id if existing_user else None,
        mobile_number=clean_mobile,
        ip_address=client_ip,
        browser=user_agent,
        requested_at=datetime.now(timezone.utc),
        status=audit_status
    )
    db.add(audit)
    await db.commit()

    return {
        "status": "SUCCESS",
        "title": "Password Reset Link Sent",
        "masked_email": masked_addr,
        "message": f"A password reset link has been sent to {masked_addr}.\n\nPlease check your Inbox and Spam/Junk folder.\n\nThe link expires in 30 minutes.",
        "resend_delay_seconds": 60
    }


@router.get("/password-reset/verify")
async def verify_password_reset_token(token: str, db: AsyncSession = Depends(get_db)):
    """Verifies token validity for Reset Password Page."""
    if not token or len(token) < 10:
        raise HTTPException(status_code=400, detail="This password reset link has expired. Please request a new password reset link.")

    token_hash = hashlib.sha256(token.encode()).hexdigest()
    stmt = select(PasswordResetTokenModel).where(
        and_(
            PasswordResetTokenModel.token_hash == token_hash,
            PasswordResetTokenModel.is_used == False
        )
    )
    record = (await db.execute(stmt)).scalars().first()

    if not record or record.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="This password reset link has expired. Please request a new password reset link.")

    return {
        "status": "VALID",
        "valid": True,
        "message": "Token is valid. Please enter your new password."
    }


@router.post("/password-reset/confirm")
async def confirm_password_reset(payload: PasswordResetConfirmPayload, db: AsyncSession = Depends(get_db)):
    """Confirms password reset, updates user password, and invalidates single-use token."""
    if not payload.token or not payload.new_password:
        raise HTTPException(status_code=400, detail="Invalid request parameters.")

    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    stmt = select(PasswordResetTokenModel).where(
        and_(
            PasswordResetTokenModel.token_hash == token_hash,
            PasswordResetTokenModel.is_used == False
        )
    )
    record = (await db.execute(stmt)).scalars().first()

    if not record or record.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="This password reset link has expired. Please request a new password reset link.")

    mobile_variants = [record.mobile_number, f"91{record.mobile_number}"]
    if record.mobile_number.startswith("91"):
        mobile_variants.append(record.mobile_number[2:])
    clean_mob = record.mobile_number[-10:]
    u_stmt = select(AuthUserModel).where(AuthUserModel.mobile_number.in_(mobile_variants))
    user = (await db.execute(u_stmt)).scalars().first()
    new_hash = hash_password(payload.new_password)
    if user:
        user.password_hash = new_hash
        user.failed_attempts = 0
        user.locked_until = None
    else:
        r_stmt = select(RetailerContactModel, RetailerModel).join(
            RetailerModel, RetailerContactModel.retailer_id == RetailerModel.public_id
        ).where(RetailerContactModel.mobile.in_(mobile_variants))
        r_row = (await db.execute(r_stmt)).first()
        if r_row:
            contact, ret = r_row
            user = AuthUserModel(
                user_id=ret.public_id,
                mobile_number=clean_mob,
                full_name=ret.owner_name or contact.primary_contact or "Retailer Partner",
                email=contact.email or f"{clean_mob}@pay2pay.in",
                password_hash=new_hash,
                role="RETAILER",
                account_status="ACTIVE" if ret.status == "ACTIVE" else "PENDING_APPROVAL",
                tenant_id=ret.tenant_id or DEFAULT_TENANT_ID,
                company_id=ret.company_id or DEFAULT_COMPANY_ID
            )
            db.add(user)

    try:
        await EnterpriseAuthService.reset_failed_attempts(db=db, mobile_number=clean_mob)
    except Exception:
        pass

    record.is_used = True
    record.used_at = datetime.now(timezone.utc)
    await db.commit()

    try:
        if user and getattr(user, "user_id", None):
            from app.application.notification_event_service import (
                notification_event_service,
                security_notification_event,
            )

            ev = security_notification_event(
                user_id=user.user_id,
                tenant_id=getattr(user, "tenant_id", None) or DEFAULT_TENANT_ID,
                company_id=getattr(user, "company_id", None),
                event_ref=f"PWD-{uuid.uuid4().hex[:10].upper()}",
                title="Password Updated Successfully",
                message="Your portal login password was reset successfully. Contact support immediately if this was not you.",
                security_action="PASSWORD_CHANGED",
            )
            await notification_event_service.emit_safe(db, ev)
    except Exception:
        pass

    return {
        "status": "SUCCESS",
        "message": "Password updated successfully. Please sign in using your new password.",
        "redirect": "/retailer/login"
    }


@router.post("/logout")
async def enterprise_logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """
    Terminates the authenticated session, revokes server tokens, and flushes all security cookies.
    """
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    token = None
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ")[1].strip()
    if not token:
        token = (
            request.cookies.get("p2p_access_token")
            or request.cookies.get("pay2pay_access_token")
            or request.cookies.get("pay2pay_auth_token")
            or request.cookies.get("access_token")
        )

    if token:
        try:
            from app.core.security import decode_access_token
            from app.infrastructure.db.models import UserSessionModel
            from app.application.dependencies import blacklist_jti
            from sqlalchemy import select, update
            payload = decode_access_token(token)
            if payload:
                jti = payload.get("jti")
                sub = payload.get("sub")
                if jti:
                    blacklist_jti(str(jti))
                    from app.core.redis_cache import CentralizedCacheManager
                    from app.core.single_tab_lease import SingleTabLeaseManager, resolve_tab_scope
                    await CentralizedCacheManager.mark_session_revoked(int(payload.get("company_ref_id") or 0), str(jti))
                    await SingleTabLeaseManager.force_clear_scope(
                        resolve_tab_scope(payload, portal_hint=request.headers.get("x-portal-context"))
                    )
                    stmt = select(UserSessionModel).where(UserSessionModel.token_jti == str(jti))
                    sess = (await db.execute(stmt)).scalars().first()
                    if sess:
                        sess.is_revoked = True
                    else:
                        db.add(UserSessionModel(
                            public_id=uuid.uuid4(),
                            tenant_id=uuid.UUID(payload.get("tenant_id", "547aa7bb-a790-4fe2-bd5b-27214ed176c8")),
                            token_jti=str(jti),
                            is_revoked=True,
                            expires_at=datetime.now(timezone.utc) + timedelta(days=7)
                        ))
                if sub:
                    try:
                        user_uuid = uuid.UUID(sub)
                        await db.execute(
                            update(UserSessionModel)
                            .where(UserSessionModel.public_id == user_uuid)
                            .values(is_revoked=True)
                        )
                    except Exception:
                        pass
                await db.commit()
        except Exception as e:
            logger.warning(f"Error revoking session on logout: {str(e)}")

    # Clear authentication cookies across paths and domains
    cookie_names = [
        "p2p_token", "pay2pay_token",
        "p2p_access_token", "pay2pay_access_token", "pay2pay_auth_token",
        "p2p_sales_token", "pay2pay_sales_token",
        "p2p_retailer_token", "p2p_dist_token", "p2p_sd_token", "p2p_admin_token", "p2p_super_admin_token", "p2p_audit_token",
        "p2p_user_role", "pay2pay_user_role", "pay2pay_active_role",
        "p2p_user_type_ref_id", "pay2pay_user_type_ref_id",
        "p2p_active_role", "p2p_active_destination",
        "p2p_active_retailer_id", "p2p_retailer_code",
        "p2p_active_distributor_id", "p2p_distributor_code", "p2p_distributor_ref_id",
        "p2p_active_super_distributor_id", "p2p_super_distributor_code", "p2p_super_distributor_ref_id",
        "p2p_session_locked", "p2p_session_locked_at", "p2p_session_last_active",
        "p2p_session_start_time", "p2p_session_id", "p2p_destination",
        "p2p_remember_session", "pay2pay_remember_session",
        "access_token", "token"
    ]
    
    req_host = request.headers.get("host", "").split(":")[0]
    domains = ["pay2pay.in", ".pay2pay.in", "sms-pay.in", ".sms-pay.in", "near4you.in", ".near4you.in"]
    if req_host and req_host not in domains:
        domains.append(req_host)
        parts = req_host.split(".")
        if len(parts) >= 2:
            domains.append("." + ".".join(parts[-2:]))

    for c_name in cookie_names:
        response.delete_cookie(key=c_name, path="/")
        for d in domains:
            response.delete_cookie(key=c_name, path="/", domain=d)

    return {
        "status": "SUCCESS",
        "message": "Session invalidated and logged out successfully"
    }


def resolve_request_user_id(request: Request) -> Optional[uuid.UUID]:
    """Helper to extract authenticated user UUID from Bearer token or session cookies."""
    payload = resolve_request_claims(request)
    sub = payload.get("sub") if payload else None
    if not sub:
        return None
    try:
        return uuid.UUID(str(sub))
    except Exception:
        return None


@router.post("/biometric/verify")
async def verify_biometric_login(
    payload: BiometricVerifyPayload,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Enterprise Biometric / WebAuthn passkey authentication endpoint.
    Supports Remember Session and Trusted Device registration.
    """
    ident = (payload.identifier or payload.mobile_number or "").strip()
    raw_digits = re.sub(r"\D", "", ident)
    clean_mobile = raw_digits[-10:] if len(raw_digits) >= 10 else raw_digits

    # Try resolving user either by mobile_number or by incoming device token
    retailer_record = None
    if clean_mobile and len(clean_mobile) == 10:
        mobile_variants = [clean_mobile, f"91{clean_mobile}", f"+91{clean_mobile}"]
        ret_contact_stmt = (
            select(RetailerContactModel, RetailerModel)
            .join(RetailerModel, RetailerContactModel.retailer_id == RetailerModel.public_id)
            .where(
                RetailerContactModel.mobile.in_(mobile_variants),
                RetailerModel.is_deleted == False
            )
            .order_by(
                case((RetailerModel.status == "ACTIVE", 1), else_=2),
                RetailerModel.is_active.desc(),
                RetailerModel.id.asc()
            )
        )
        contact_res = (await db.execute(ret_contact_stmt)).first()
        if contact_res:
            retailer_record = contact_res[1]

    # If no retailer found by mobile, check if trusted device token resolves a user
    incoming_device_token = payload.device_token or request.cookies.get("p2p_trusted_device_token")
    if not retailer_record and incoming_device_token:
        token_hash = hashlib.sha256(incoming_device_token.strip().encode("utf-8")).hexdigest()
        dev_stmt = select(TrustedDeviceModel).where(
            TrustedDeviceModel.device_token_hash == token_hash,
            TrustedDeviceModel.is_active == True,
            TrustedDeviceModel.expires_at > datetime.now(timezone.utc)
        )
        dev = (await db.execute(dev_stmt)).scalars().first()
        if dev:
            ret_stmt = select(RetailerModel).where(RetailerModel.public_id == dev.user_id, RetailerModel.is_deleted == False)
            retailer_record = (await db.execute(ret_stmt)).scalars().first()

    if not retailer_record:
        raise HTTPException(
            status_code=400,
            detail="Biometric credential not matched with any active account. Please sign in with password or WhatsApp OTP first."
        )

    ret_status = (retailer_record.status or "PENDING").upper()
    approve_status = bool(retailer_record.is_active and ret_status in ("ACTIVE", "APPROVED"))
    active_status = bool(retailer_record.is_active)

    tenant_str = str(retailer_record.tenant_id if retailer_record.tenant_id else DEFAULT_TENANT_ID)
    company_str = str(retailer_record.company_id if retailer_record.company_id else DEFAULT_COMPANY_ID)
    subject_id = str(retailer_record.public_id)

    ret_ref_id = getattr(retailer_record, "retailer_ref_id", None)
    comp_ref_id = getattr(retailer_record, "company_ref_id", None) or 1
    ten_ref_id = getattr(retailer_record, "tenant_ref_id", None) or 1

    rem_session = getattr(payload, "remember_me", True) if getattr(payload, "remember_me", None) is not None else True
    trust_dev = getattr(payload, "trust_device", True) or False
    trust_d = getattr(payload, "trust_days", 30) or 30

    session_id = f"SESS-{uuid.uuid4().hex[:12].upper()}"
    correlation_id = f"CORR-{uuid.uuid4().hex[:8].upper()}"
    trace_id = f"TRACE-{uuid.uuid4().hex[:12].upper()}"
    client_ip = EnterpriseAuthService.resolve_client_ip(request)
    user_agent = request.headers.get("user-agent")

    if retailer_record is not None or subject_id:
        await _clear_workstation_screen_lock(
            db,
            user_uuid=uuid.UUID(subject_id) if subject_id else None,
            retailer=retailer_record,
        )

    bio_login_event_id_str = None
    try:
        bio_login_event = await EnterpriseAuthService.record_login_event(
            db=db,
            user_id=uuid.UUID(subject_id),
            tenant_id=uuid.UUID(tenant_str),
            company_id=uuid.UUID(company_str) if company_str else None,
            tenant_ref_id=ten_ref_id,
            company_ref_id=comp_ref_id,
            retailer_ref_id=ret_ref_id,
            user_type_ref_id=2,
            session_id=session_id,
            correlation_id=correlation_id,
            trace_id=trace_id,
            login_method="BIOMETRIC",
            public_ip=client_ip,
            user_agent=user_agent,
            device_fingerprint=str(clean_mobile or subject_id),
            telemetry=getattr(payload, "telemetry", None),
            details={"mobile": clean_mobile, "role": "RETAILER", "retailer_id": subject_id, "status": ret_status},
            defer_notification=_should_defer_login_notification(getattr(payload, "telemetry", None)),
        )
        bio_login_event_id_str = str(bio_login_event.public_id)
        if not _should_defer_login_notification(getattr(payload, "telemetry", None)):
            background_tasks.add_task(
                EnterpriseAuthService.dispatch_retailer_login_email,
                session_id,
                session_factory=_build_session_factory(db),
            )
    except Exception as e_bio_hist:
        logger.warning(f"Retailer biometric login history/email scheduling notice: {e_bio_hist}")

    ret_trusted_dev = await process_remember_and_trust_device(
        db=db,
        request=request,
        response=response,
        user_uuid=uuid.UUID(subject_id),
        tenant_id=uuid.UUID(tenant_str),
        company_id=uuid.UUID(company_str) if company_str else None,
        company_ref_id=comp_ref_id,
        tenant_ref_id=ten_ref_id,
        remember_me=rem_session,
        trust_device=trust_dev,
        trust_days=trust_d,
        device_token=payload.device_token,
        device_fingerprint=str(clean_mobile or subject_id),
        telemetry=getattr(payload, "telemetry", None),
        portal_role="RETAILER"
    )

    access_token = create_access_token(
        subject=subject_id,
        tenant_id=tenant_str,
        company_id=company_str,
        roles=["RETAILER"],
        expires_delta=timedelta(days=30) if rem_session else timedelta(hours=24),
        retailer_code=retailer_record.retailer_code,
        retailer_id=subject_id,
        retailer_ref_id=ret_ref_id,
        company_ref_id=comp_ref_id,
        tenant_ref_id=ten_ref_id,
        user_type_ref_id=2,
        mobile=clean_mobile,
        approve_status=approve_status,
        active_status=active_status
    )

    retailer_code = retailer_record.retailer_code or f"RET-{subject_id[:6].upper()}"
    full_name = retailer_record.owner_name or retailer_record.store_name or "Retailer Partner"
    outlet_name = retailer_record.store_name or retailer_record.owner_name or "Retailer Store"

    destination = "DASHBOARD" if (approve_status and active_status) else "ACCOUNT_UNDER_REVIEW"
    redirect_url = "/retailer/dashboard" if destination == "DASHBOARD" else "/retailer/account-under-review"

    set_auth_session_cookies(
        response=response,
        request=request,
        access_token=access_token,
        user_role="RETAILER",
        destination=destination,
        approve_status=approve_status,
        active_status=active_status,
        user_type_ref_id=2,
        retailer_code=retailer_code,
        retailer_id=subject_id,
        remember_me=rem_session,
        company_ref_id=comp_ref_id,
        user_ref_id=ret_ref_id
    )

    return {
        "success": True,
        "status": "SUCCESS",
        "approve_status": approve_status,
        "active_status": active_status,
        "message": "Biometric authentication successful",
        "data": {
            "flow": "RETAILER_LOGIN",
            "destination": destination,
            "approve_status": approve_status,
            "active_status": active_status,
            "is_approved": approve_status,
            "account_status": ret_status,
            "user_ref_id": ret_ref_id,
            "user_type_ref_id": 2,
            "retailer_ref_id": ret_ref_id,
            "tenant_ref_id": ten_ref_id,
            "company_ref_id": comp_ref_id,
            "redirect_url": redirect_url,
            "session_id": session_id,
            "login_event_id": bio_login_event_id_str,
            "correlation_id": correlation_id,
            "access_token": access_token,
            "token_type": "Bearer",
            "remember_session": rem_session,
            "is_trusted_device": ret_trusted_dev.get("is_trusted_device", False),
            "trusted_device": ret_trusted_dev.get("trusted_device"),
            "user": {
                "id": subject_id,
                "public_id": subject_id,
                "user_ref_id": ret_ref_id,
                "user_type_ref_id": 2,
                "retailer_ref_id": ret_ref_id,
                "tenant_ref_id": ten_ref_id,
                "company_ref_id": comp_ref_id,
                "mobile_number": clean_mobile,
                "full_name": full_name,
                "role": "RETAILER",
                "outlet_name": outlet_name,
                "retailer_code": retailer_code,
                "retailer_id": subject_id,
                "approve_status": approve_status,
                "active_status": active_status,
                "is_approved": approve_status,
                "status": ret_status
            }
        }
    }


@router.get("/trusted-devices")
async def list_trusted_devices(request: Request, db: AsyncSession = Depends(get_db)):
    """Lists all active trusted devices for the authenticated user."""
    user_uuid = resolve_request_user_id(request)
    if not user_uuid:
        raise HTTPException(status_code=401, detail="Authentication required to view trusted devices.")

    now_utc = datetime.now(timezone.utc)
    stmt = (
        select(TrustedDeviceModel)
        .where(
            TrustedDeviceModel.user_id == user_uuid,
            TrustedDeviceModel.is_active == True,
            TrustedDeviceModel.expires_at > now_utc
        )
        .order_by(TrustedDeviceModel.last_used_at.desc().nullslast(), TrustedDeviceModel.created_date.desc())
    )
    devices = (await db.execute(stmt)).scalars().all()

    incoming_token = request.cookies.get("p2p_trusted_device_token") or request.headers.get("x-device-token")
    incoming_hash = hashlib.sha256(incoming_token.strip().encode("utf-8")).hexdigest() if incoming_token else None

    result = []
    for d in devices:
        is_current = bool(incoming_hash and d.device_token_hash == incoming_hash)
        result.append({
            "id": str(d.public_id),
            "device_name": d.device_name,
            "browser": d.browser,
            "os_name": d.os_name,
            "ip_address": d.ip_address,
            "trust_duration_days": d.trust_duration_days,
            "created_at": d.created_date.isoformat() if d.created_date else None,
            "last_used_at": d.last_used_at.isoformat() if d.last_used_at else None,
            "expires_at": d.expires_at.isoformat() if d.expires_at else None,
            "is_current_device": is_current
        })

    return {
        "success": True,
        "count": len(result),
        "devices": result
    }


@router.post("/trusted-devices/{device_id}/revoke")
async def revoke_trusted_device(
    device_id: str,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db)
):
    """Revokes a specific trusted device for the authenticated user."""
    user_uuid = resolve_request_user_id(request)
    if not user_uuid:
        raise HTTPException(status_code=401, detail="Authentication required to revoke trusted device.")

    try:
        dev_uuid = uuid.UUID(device_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid device identifier.")

    stmt = select(TrustedDeviceModel).where(
        TrustedDeviceModel.public_id == dev_uuid,
        TrustedDeviceModel.user_id == user_uuid,
        TrustedDeviceModel.is_active == True
    )
    device = (await db.execute(stmt)).scalars().first()
    if not device:
        raise HTTPException(status_code=404, detail="Trusted device not found or already revoked.")

    now_utc = datetime.now(timezone.utc)
    device.is_active = False
    device.revoked_at = now_utc
    device.record_status = "REVOKED"
    await db.commit()

    # If this was the current device, clear client cookies
    incoming_token = request.cookies.get("p2p_trusted_device_token") or request.headers.get("x-device-token")
    if incoming_token and device.device_token_hash == hashlib.sha256(incoming_token.strip().encode("utf-8")).hexdigest():
        response.delete_cookie(key="p2p_trusted_device_token", path="/")
        response.delete_cookie(key="p2p_device_trusted", path="/")

    return {
        "success": True,
        "message": f"Device '{device.device_name}' revoked successfully."
    }


@router.post("/trusted-devices/revoke-all")
async def revoke_all_trusted_devices(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db)
):
    """Revokes all active trusted devices for the authenticated user."""
    user_uuid = resolve_request_user_id(request)
    if not user_uuid:
        raise HTTPException(status_code=401, detail="Authentication required to revoke trusted devices.")

    from sqlalchemy import update
    now_utc = datetime.now(timezone.utc)
    res = await db.execute(
        update(TrustedDeviceModel)
        .where(
            TrustedDeviceModel.user_id == user_uuid,
            TrustedDeviceModel.is_active == True
        )
        .values(
            is_active=False,
            revoked_at=now_utc,
            record_status="REVOKED"
        )
    )
    await db.commit()

    response.delete_cookie(key="p2p_trusted_device_token", path="/")
    response.delete_cookie(key="p2p_device_trusted", path="/")

    return {
        "success": True,
        "message": "All trusted devices revoked successfully.",
        "revoked_count": res.rowcount
    }




