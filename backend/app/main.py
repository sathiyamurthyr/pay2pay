from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.core.database import settings, engine, Base
from app.core.exceptions import DomainException
from app.core.security import decode_access_token
from app.application.dependencies import is_audit_only_principal
from app.presentation.api.v1 import (
    auth, tenants, companies, users, roles, permissions, audit, settings as sys_settings, profile, dashboard, organization, retailers, machines, settlements, developer, compliance, financial_config, settlement_intake, settlement_processing, wallet_ledger, payouts, reporting, operations, crm, fraud, finance_accounting, bpm, eip, notifications, customer, beneficiary, policy, dmt, aeps, audio, secrets, upload, verification, retailer_services, payout_workflow, ekyc, epic014_beneficiary_router, customer_mpin
)
import app.infrastructure.db.models  # Register all models with Base.metadata
import app.infrastructure.db.auth_models
import app.infrastructure.db.payout_workflow_models
import app.infrastructure.db.ekyc_models
import app.infrastructure.db.epic014_models
import app.infrastructure.db.beneficiary_verification_models
import app.infrastructure.db.error_management_models as _error_management_models
import app.infrastructure.db.enterprise_payout_models as _enterprise_payout_models
import app.infrastructure.db.swipe_settlement_models as _swipe_settlement_models
import app.infrastructure.db.registration_models  # Registration Draft & KYC tables for progressive onboarding
import app.infrastructure.db.session_security_models  # Session security & PIN authentication tables
import app.infrastructure.db.upi_vendor_models  # UPI Vendor Configuration & Audit models
import app.infrastructure.db.crypto_models  # Retailer Encrypted Records & Envelope tables
import app.infrastructure.db.company_profile_models  # Admin Company Profile Management tables
import app.infrastructure.db.menu_favorite_models  # Dynamic Menu, Role-Menu & Reference-ID Favorites tables
import app.infrastructure.db.retailer_card_models  # Retailer Credit Card Management table
import app.infrastructure.db.demo_models  # INSPEL Vendor Demo Portal single unified `demo` table
from app.presentation.api.v1 import beneficiary_verification
from app.presentation.api.v1 import enterprise_payout_execution_router
from app.presentation.api.v1 import payout_report_router
from app.presentation.api.v1 import payout_ledger_report_router
from app.presentation.api.v1 import swipe_settlement_report_router
from app.presentation.api.v1 import retailer_dashboard_router

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
)

import os
import asyncio
from pathlib import Path
from fastapi.staticfiles import StaticFiles

# Ensure uploads directory exists and mount it
uploads_dir = Path("uploads")
uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

@app.on_event("startup")
async def startup_db():
    app.state.is_shutting_down = False
    # Reload trigger for bank master 1000 limit
    print("ALL REGISTERED ROUTES:", [r.path for r in app.routes if hasattr(r, 'path')])
    try:
        async def _create_tables():
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        await asyncio.wait_for(_create_tables(), timeout=5.0)
        try:
            from app.core.database import AsyncSessionLocal
            from app.application.menu_favorite_service import MenuFavoriteService
            from app.application.demo_portal_service import DemoPortalService
            from app.application.enterprise_auth_service import EnterpriseAuthService
            async with AsyncSessionLocal() as seed_db:
                await asyncio.wait_for(EnterpriseAuthService.ensure_auth_location_schema(seed_db), timeout=5.0)
                await asyncio.wait_for(MenuFavoriteService.ensure_seeded(seed_db), timeout=5.0)
                await asyncio.wait_for(DemoPortalService.ensure_demo_vendor_seeded(seed_db), timeout=5.0)
                from app.application.audit_compliance_service import AuditComplianceService
                await asyncio.wait_for(AuditComplianceService.ensure_audit_role_seeded(seed_db), timeout=5.0)
        except Exception as seed_err:
            print(f"[STARTUP MENU SEED NOTICE] {seed_err}")
    except asyncio.TimeoutError:
        print("[STARTUP DB WARNING] Table creation timed out (DB may be locked) — continuing startup.")
    if getattr(settings, "AUTO_MAIL_DAILY_STATEMENT_ENABLED", False):
        from app.core.statement_scheduler import background_daily_statement_scheduler
        asyncio.create_task(background_daily_statement_scheduler())
    else:
        print("[STATEMENT SCHEDULER] Auto mail daily account statement report sending is STOPPED/DISABLED.")
    from app.core.urbanrupee_scheduler import background_urbanrupee_status_poller
    # Official UrbanRupee automated 5-minute status check (runs only if UrbanRupee priority is 1)
    asyncio.create_task(background_urbanrupee_status_poller(300))

    # Validate Mobile Recharge environment configuration & safety guard at startup
    from app.application.mobile_recharge_provider import validate_recharge_startup_config
    validate_recharge_startup_config()

    # Start Redis Pub/Sub cross-worker cache invalidation listener
    from app.core.redis_cache import CentralizedCacheManager
    await CentralizedCacheManager.start_invalidation_listener()


@app.on_event("shutdown")
async def shutdown_graceful():
    app.state.is_shutting_down = True
    try:
        from app.core.redis_cache import CentralizedCacheManager
        await CentralizedCacheManager.stop_invalidation_listener()
    except Exception:
        pass
    await asyncio.sleep(0.25)
    try:
        await engine.dispose()
    except Exception:
        pass


# Enterprise CORS Configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"],
    allow_headers=["*"],
    expose_headers=["x-sathus-encrypted", "x-sathus-nonce", "x-sathus-timestamp"],
)

from app.core.api_payload_security_middleware import ApiPayloadSecurityMiddleware, get_server_public_key
app.add_middleware(ApiPayloadSecurityMiddleware)

from app.core.enterprise_api_logging_middleware import EnterpriseApiLoggingMiddleware
app.add_middleware(EnterpriseApiLoggingMiddleware)

from app.core.observability import ScalabilityAndRateLimitMiddleware, observability_router
app.add_middleware(ScalabilityAndRateLimitMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=500)


@app.middleware("http")
async def enforce_audit_user_isolation(request: Request, call_next):
    path = request.scope.get("path", "").lower()
    allowed_prefixes = (
        "/api/v1/audit-portal",
        "/audit-portal",
        "/v1/audit-portal",
        "/api/audit-portal",
        "/api/v1/auth/enterprise/logout",
        "/api/v1/auth/logout",
        "/api/v1/auth/verify-pin",
        "/api/v1/auth/pin/verify",
        "/api/v1/verify-pin",
        "/api/v1/auth/security/",
        "/api/v1/session/",
        "/api/v1/users/me/security-settings",
        "/api/v1/compliance/audit-logs",
        "/api/v1/notifications/",
        "/api/v1/company-branding",
        "/api/v1/companies/",
        "/company-branding",
        "/companies/",
        "/session/",
        "/auth/verify-pin",
        "/api/v1/security/public-key",
        "/api/v1/public-key",
        "/security/public-key",
        "/health",
        "/api/v1/health",
        "/api/v1/observability/client-events",
        "/api/v1/session/tab/",
    )
    if not any(path.startswith(p) for p in allowed_prefixes):
        token = None
        auth_h = request.headers.get("authorization") or request.headers.get("Authorization") or ""
        if auth_h.startswith("Bearer "):
            token = auth_h.split(" ", 1)[1].strip()
        else:
            token = (
                request.cookies.get("p2p_admin_token")
                or request.cookies.get("p2p_super_admin_token")
                or request.cookies.get("p2p_retailer_token")
                or request.cookies.get("p2p_dist_token")
                or request.cookies.get("p2p_sd_token")
                or request.cookies.get("p2p_access_token")
                or request.cookies.get("pay2pay_access_token")
                or request.cookies.get("p2p_audit_token")
            )
        if token:
            try:
                payload = decode_access_token(token)
                if payload and not payload.get("is_expired") and is_audit_only_principal(payload=payload):
                    return JSONResponse(
                        status_code=403,
                        content={
                            "success": False,
                            "detail": "Access denied: AUDIT_USER is strictly isolated to the Audit Portal.",
                        },
                    )
            except Exception:
                pass
    return await call_next(request)


@app.middleware("http")
async def enforce_single_active_tab(request: Request, call_next):
    """
    Server-side enforcement of the Single Active Browser Tab policy across
    Retailer Portal and Admin Portal once a tab claims an active session lease.
    """
    if request.method == "OPTIONS":
        return await call_next(request)

    path = (request.url.path or "").lower()
    exempt_prefixes = (
        "/health",
        "/api/v1/health",
        "/api/v1/observability/",
        "/api/v1/session/tab/",
        "/api/session/tab/",
        "/session/tab/",
        "/api/v1/auth/",
        "/auth/",
        "/api/v1/security/public-key",
        "/api/v1/public-key",
        "/security/public-key",
        "/api/v1/company-branding",
        "/api/v1/companies/",
        "/company-branding",
        "/companies/",
        "/session/lock",
        "/session/unlock",
        "/api/v1/session/lock",
        "/api/v1/session/unlock",
        "/api/v1/auth/verify-pin",
        "/verify-pin",
        "/api/v1/payin/reports/",
        "/payin/reports/",
    )
    if (
        any(path.startswith(p) for p in exempt_prefixes)
        or ((path.startswith("/api/v1/payin/") or path.startswith("/payin/")) and path.endswith("/status"))
        or "webhook" in path
        or "callback" in path
        or path in ("/", "/docs", "/openapi.json", "/redoc")
    ):
        return await call_next(request)

    token = None
    auth_h = request.headers.get("authorization") or request.headers.get("Authorization") or ""
    if auth_h.startswith("Bearer "):
        token = auth_h.split(" ", 1)[1].strip()
    else:
        token = (
            request.cookies.get("p2p_admin_token")
            or request.cookies.get("p2p_super_admin_token")
            or request.cookies.get("p2p_retailer_token")
            or request.cookies.get("p2p_access_token")
            or request.cookies.get("pay2pay_access_token")
        )

    if token:
        try:
            from app.core.security import decode_access_token
            from app.core.single_tab_lease import (
                SingleTabLeaseManager,
                is_valid_tab_id,
                resolve_tab_scope,
            )

            payload = decode_access_token(token)
            if payload and not payload.get("is_expired"):
                scope = resolve_tab_scope(
                    payload,
                    portal_hint=request.headers.get("x-portal-context"),
                )
                active_owner = await SingleTabLeaseManager.get_owner(scope)
                if active_owner:
                    req_tab = (request.headers.get("x-tab-id") or "").strip()
                    is_browser_req = bool(
                        req_tab
                        or request.headers.get("origin")
                        or request.headers.get("sec-fetch-mode")
                    )
                    if is_browser_req and (not is_valid_tab_id(req_tab) or req_tab != active_owner):
                        return JSONResponse(
                            status_code=409,
                            content={
                                "success": False,
                                "code": "DUPLICATE_TAB_BLOCKED",
                                "title": "Your account is already open in another browser tab.",
                                "detail": "Your account is already open in another browser tab. Please continue working in your existing tab. Close the other tab before opening a new session.",
                                "portal": scope.portal,
                            },
                        )
        except Exception:
            pass

    return await call_next(request)


@app.middleware("http")
async def normalize_api_path(request: Request, call_next):
    path = request.scope.get("path", "")
    if path.startswith("/api/v1/api/v1/"):
        request.scope["path"] = path.replace("/api/v1/api/v1/", "/api/v1/", 1)
    return await call_next(request)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(self)"
    if request.url.path.startswith("/api"):
        response.headers.setdefault("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        response.headers.setdefault("Pragma", "no-cache")
    if "Content-Security-Policy" not in response.headers:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: https: blob:; "
            "connect-src 'self' https: http: ws: wss:; "
            "frame-ancestors 'none';"
        )
    return response


@app.exception_handler(DomainException)
async def domain_exception_handler(request: Request, exc: DomainException):
    return JSONResponse(
        status_code=400,
        content={"success": False, "code": exc.code, "message": exc.message}
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    import logging
    logging.getLogger("pay2pay.security").error(
        f"Unhandled Server Error on {request.method} {request.url.path}: {exc}",
        exc_info=True
    )
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected internal server error occurred. Please contact support if the issue persists."
        }
    )


app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(tenants.router, prefix=settings.API_V1_STR)
from app.presentation.api.v1 import company_branding_router, company_profile_router, transaction_security_router
app.include_router(company_branding_router.router, prefix=settings.API_V1_STR)
app.include_router(company_branding_router.router, prefix="/api")
app.include_router(company_branding_router.router, prefix="")
app.include_router(company_profile_router.router, prefix=settings.API_V1_STR)
app.include_router(company_profile_router.router, prefix="/api")
app.include_router(company_profile_router.router, prefix="")
app.include_router(transaction_security_router.router, prefix=settings.API_V1_STR)
app.include_router(transaction_security_router.router, prefix="/api")
app.include_router(companies.router, prefix=settings.API_V1_STR)
app.include_router(users.router, prefix=settings.API_V1_STR)
app.include_router(roles.router, prefix=settings.API_V1_STR)
app.include_router(permissions.router, prefix=settings.API_V1_STR)
app.include_router(audit.router, prefix=settings.API_V1_STR)
app.include_router(sys_settings.router, prefix=settings.API_V1_STR)
app.include_router(profile.router, prefix=settings.API_V1_STR)
app.include_router(dashboard.router, prefix=settings.API_V1_STR)
app.include_router(dashboard.router, prefix="/api")
app.include_router(dashboard.router, prefix="")
app.include_router(dashboard.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(organization.router, prefix=settings.API_V1_STR)
app.include_router(organization.router, prefix="/v1")
app.include_router(organization.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(organization.router, prefix="/api")
app.include_router(organization.router, prefix="")

app.include_router(retailers.router, prefix=settings.API_V1_STR)
app.include_router(retailers.router, prefix="/v1")
app.include_router(retailers.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(retailers.router, prefix="/api")
app.include_router(retailers.router, prefix="")
app.include_router(machines.router, prefix=settings.API_V1_STR)
app.include_router(machines.router, prefix="/v1")
app.include_router(machines.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(machines.router, prefix="/api")
app.include_router(machines.router, prefix="/sales")
app.include_router(machines.router, prefix="")
app.include_router(settlements.router, prefix=settings.API_V1_STR)
app.include_router(developer.router, prefix=settings.API_V1_STR)
app.include_router(compliance.router, prefix=settings.API_V1_STR)
app.include_router(financial_config.router, prefix=settings.API_V1_STR)
app.include_router(settlement_intake.router, prefix=settings.API_V1_STR)
app.include_router(settlement_processing.router, prefix=settings.API_V1_STR)
app.include_router(wallet_ledger.router, prefix=settings.API_V1_STR)
app.include_router(wallet_ledger.router, prefix="/v1")
app.include_router(wallet_ledger.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(wallet_ledger.router, prefix="/api")
app.include_router(wallet_ledger.router, prefix="")
app.include_router(payouts.router, prefix=settings.API_V1_STR)
app.include_router(reporting.router, prefix=settings.API_V1_STR)
app.include_router(operations.router, prefix=settings.API_V1_STR)
app.include_router(crm.router, prefix=settings.API_V1_STR)
app.include_router(fraud.router, prefix=settings.API_V1_STR)
app.include_router(finance_accounting.router, prefix=settings.API_V1_STR)
app.include_router(bpm.router, prefix=settings.API_V1_STR)
app.include_router(eip.router, prefix=settings.API_V1_STR)
app.include_router(notifications.router, prefix=settings.API_V1_STR)
app.include_router(customer.router, prefix=settings.API_V1_STR)
app.include_router(beneficiary.router, prefix=settings.API_V1_STR)
app.include_router(beneficiary.router, prefix=f"{settings.API_V1_STR}/beneficiary", tags=["Beneficiary Context"])
app.include_router(policy.router, prefix=settings.API_V1_STR)
app.include_router(dmt.router, prefix=settings.API_V1_STR)
app.include_router(aeps.router, prefix=settings.API_V1_STR)
app.include_router(audio.router, prefix=settings.API_V1_STR)
app.include_router(secrets.router, prefix=settings.API_V1_STR)
app.include_router(upload.router, prefix=settings.API_V1_STR)
app.include_router(verification.router, prefix=settings.API_V1_STR)
app.include_router(retailer_services.router, prefix=settings.API_V1_STR)
app.include_router(payout_workflow.router, prefix=settings.API_V1_STR)
app.include_router(payout_workflow.router, prefix="/api")
app.include_router(payout_workflow.router, prefix="")
app.include_router(payout_workflow.router, prefix=f"{settings.API_V1_STR}/api/v1")
from app.presentation.api.v1 import public_receipt_router
app.include_router(public_receipt_router.router, prefix=settings.API_V1_STR)
app.include_router(public_receipt_router.router, prefix="/api")
app.include_router(public_receipt_router.router, prefix="")
app.include_router(ekyc.router, prefix=settings.API_V1_STR)
app.include_router(epic014_beneficiary_router.router, prefix=settings.API_V1_STR)
app.include_router(customer_mpin.router, prefix=settings.API_V1_STR)
from app.presentation.api.v1 import reverse_penny_drop_router
from app.presentation.api.v1 import bulkpe_payout_router
from app.presentation.api.v1 import urbanrupee_payout_router
from app.presentation.api.v1 import wowpe_payout_router
from app.presentation.api.v1 import utkaldigital_payout_router
from app.presentation.api.v1 import admin_payout_routing_router
from app.presentation.api.v1 import admin_error_management_router
from app.presentation.api.v1 import enterprise_auth_router
from app.presentation.api.v1 import transaction_router
from app.presentation.api.v1 import payout_callback_router
from app.presentation.api.v1 import payin_router
from app.presentation.api.v1 import admin_payin_router
app.include_router(beneficiary_verification.router, prefix=settings.API_V1_STR)
app.include_router(reverse_penny_drop_router.router, prefix=settings.API_V1_STR)
app.include_router(urbanrupee_payout_router.router, prefix=settings.API_V1_STR)
app.include_router(bulkpe_payout_router.router, prefix=settings.API_V1_STR)
app.include_router(wowpe_payout_router.router, prefix=settings.API_V1_STR)
app.include_router(wowpe_payout_router.notify_router)
app.include_router(utkaldigital_payout_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_payout_routing_router.router, prefix=settings.API_V1_STR)
app.include_router(payout_callback_router.router, prefix=settings.API_V1_STR)
app.include_router(payout_callback_router.router, prefix="/api")
app.include_router(payout_callback_router.router, prefix="")
app.include_router(payin_router.router, prefix=settings.API_V1_STR)
app.include_router(payin_router.router, prefix="/api")
app.include_router(payin_router.router, prefix="")
app.include_router(admin_payin_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_payin_router.router, prefix="/api")
from app.presentation.api.v1 import transaction_report_router
app.include_router(transaction_report_router.router, prefix=settings.API_V1_STR)
app.include_router(transaction_report_router.router, prefix="/api")
app.include_router(transaction_report_router.router, prefix="")
app.include_router(transaction_router.router, prefix=settings.API_V1_STR)
app.include_router(transaction_router.router, prefix="/api")
app.include_router(enterprise_auth_router.router, prefix=settings.API_V1_STR)
app.include_router(enterprise_auth_router.router, prefix="/api")
app.include_router(enterprise_auth_router.router, prefix="")
app.include_router(admin_error_management_router.router, prefix=settings.API_V1_STR)
app.include_router(enterprise_payout_execution_router.router, prefix=settings.API_V1_STR)
from app.presentation.api.v1 import payout_transaction_report_router
app.include_router(payout_transaction_report_router.router, prefix=settings.API_V1_STR)
app.include_router(payout_transaction_report_router.router, prefix="/api/v1")
app.include_router(payout_transaction_report_router.router, prefix=f"{settings.API_V1_STR}/payout")
app.include_router(payout_transaction_report_router.router, prefix="/api/v1/payout")
app.include_router(payout_transaction_report_router.router, prefix="/api/payout")
app.include_router(payout_transaction_report_router.router, prefix="/payout")
app.include_router(payout_transaction_report_router.router, prefix="")
app.include_router(payout_report_router.router, prefix=f"{settings.API_V1_STR}/payout")
app.include_router(payout_ledger_report_router.router, prefix=f"{settings.API_V1_STR}/payout")
from app.presentation.api.v1 import payin_report_router
app.include_router(payin_report_router.router, prefix=settings.API_V1_STR)
app.include_router(payin_report_router.router, prefix="/api/v1")
app.include_router(payin_report_router.router, prefix=f"{settings.API_V1_STR}/payin")
app.include_router(payin_report_router.router, prefix="/api/v1/payin")
app.include_router(payin_report_router.router, prefix="/api/payin")
app.include_router(payin_report_router.router, prefix="/payin")
app.include_router(payin_report_router.router, prefix="")
from app.presentation.api.v1 import retailer_verification_router
from app.presentation.api.v1 import company_onboarding_router
from app.presentation.api.v1 import admin_reports_router
from app.presentation.api.v1 import portal_reports_router
from app.presentation.api.v1 import gst_report_router
from app.presentation.api.v1 import session_security_router
from app.presentation.api.v1 import report_center_router
from app.presentation.api.v1 import progressive_onboarding_router
from app.presentation.api.v1 import admin_verification_router
from app.presentation.api.v1 import announcements_router
from app.presentation.api.v1 import admin_retailer_controller

app.include_router(announcements_router.router, prefix=settings.API_V1_STR)
app.include_router(announcements_router.router, prefix="/api")
app.include_router(announcements_router.router, prefix="")
app.include_router(retailer_dashboard_router.router, prefix=settings.API_V1_STR)
app.include_router(session_security_router.router, prefix=settings.API_V1_STR)
app.include_router(session_security_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(session_security_router.router, prefix="/api")
app.include_router(session_security_router.router, prefix="")
app.include_router(report_center_router.router, prefix=settings.API_V1_STR)
app.include_router(progressive_onboarding_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_verification_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_verification_router.router, prefix="/v1")
app.include_router(admin_verification_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_verification_router.router, prefix="/api")
app.include_router(admin_verification_router.router, prefix="")

app.include_router(retailer_verification_router.router, prefix=settings.API_V1_STR)
app.include_router(company_onboarding_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_reports_router.router, prefix=settings.API_V1_STR)
app.include_router(portal_reports_router.router, prefix=settings.API_V1_STR)

app.include_router(gst_report_router.router, prefix=settings.API_V1_STR)

from app.presentation.api.v1 import retailer_crypto_router
app.include_router(retailer_crypto_router.router, prefix=settings.API_V1_STR)
app.include_router(retailer_crypto_router.router, prefix="/api")
app.include_router(retailer_crypto_router.router, prefix="")
app.include_router(gst_report_router.router, prefix="/api/v1")
app.include_router(gst_report_router.router, prefix="/api")
app.include_router(gst_report_router.router, prefix="")

app.include_router(admin_retailer_controller.router, prefix=settings.API_V1_STR)
app.include_router(admin_retailer_controller.router, prefix="/v1")
app.include_router(admin_retailer_controller.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_retailer_controller.router, prefix="/api")
app.include_router(admin_retailer_controller.router, prefix="")

from app.presentation.api.v1 import admin_migration_router
app.include_router(admin_migration_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_migration_router.router, prefix="/v1")
app.include_router(admin_migration_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_migration_router.router, prefix="/api")
app.include_router(admin_migration_router.router, prefix="")
app.include_router(retailer_dashboard_router.router, prefix=f"{settings.API_V1_STR}/payout")
app.include_router(report_center_router.router, prefix=f"{settings.API_V1_STR}/payout")
app.include_router(progressive_onboarding_router.router, prefix=settings.API_V1_STR)
from app.presentation.api.v1 import retailer_profile_router
from app.presentation.api.v1 import enterprise_transaction_report_router
from app.presentation.api.v1 import admin_payout_slabs_router

app.include_router(enterprise_transaction_report_router.router, prefix=settings.API_V1_STR)
app.include_router(enterprise_transaction_report_router.router, prefix="/api")
app.include_router(enterprise_transaction_report_router.router, prefix="")
app.include_router(retailer_profile_router.router, prefix=settings.API_V1_STR)
app.include_router(retailer_profile_router.router, prefix="/api")
app.include_router(admin_payout_slabs_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_payout_slabs_router.router, prefix="/api")
app.include_router(admin_payout_slabs_router.router, prefix="")
app.include_router(retailer_profile_router.router, prefix="")

from app.presentation.api.v1 import enterprise_api_logs_router
app.include_router(enterprise_api_logs_router.router, prefix=settings.API_V1_STR)
app.include_router(enterprise_api_logs_router.router, prefix="/v1")
app.include_router(enterprise_api_logs_router.router, prefix="/api")
app.include_router(enterprise_api_logs_router.router, prefix="")

from app.presentation.api.v1 import topup_router
app.include_router(topup_router.router, prefix=settings.API_V1_STR)
app.include_router(topup_router.router, prefix="/v1")
app.include_router(topup_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(topup_router.router, prefix="/api")
app.include_router(topup_router.router, prefix="")

from app.presentation.api.v1 import unisus_pay_router
app.include_router(unisus_pay_router.router, prefix=settings.API_V1_STR)
app.include_router(unisus_pay_router.router, prefix="/v1")
app.include_router(unisus_pay_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(unisus_pay_router.router, prefix="/api")
app.include_router(unisus_pay_router.router, prefix="")

from app.presentation.api.v1 import bbps_cc_router
app.include_router(bbps_cc_router.router, prefix=settings.API_V1_STR)
app.include_router(bbps_cc_router.router, prefix="/v1")
app.include_router(bbps_cc_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(bbps_cc_router.router, prefix="/api")
app.include_router(bbps_cc_router.router, prefix="")

from app.presentation.api.v1 import commercial_charges_router
app.include_router(commercial_charges_router.router, prefix=settings.API_V1_STR)
app.include_router(commercial_charges_router.router, prefix="/v1")
app.include_router(commercial_charges_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(commercial_charges_router.router, prefix="/api")
app.include_router(commercial_charges_router.router, prefix="")

from app.presentation.api.v1 import agreement_router
app.include_router(agreement_router.router, prefix=settings.API_V1_STR)
app.include_router(agreement_router.router, prefix="/v1")
app.include_router(agreement_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(agreement_router.router, prefix="/api")
app.include_router(agreement_router.router, prefix="")

from app.presentation.api.v1 import admin_transaction_operations_router
app.include_router(admin_transaction_operations_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_transaction_operations_router.router, prefix="/v1")
app.include_router(admin_transaction_operations_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_transaction_operations_router.router, prefix="/api")
app.include_router(admin_transaction_operations_router.router, prefix="")

from app.presentation.api.v1 import whatsapp_config_router
app.include_router(whatsapp_config_router.router, prefix=settings.API_V1_STR)
app.include_router(whatsapp_config_router.router, prefix="/api")
app.include_router(whatsapp_config_router.router, prefix="")

from app.presentation.api.v1 import retailer_dashboard_router
app.include_router(retailer_dashboard_router.router, prefix=f"{settings.API_V1_STR}/payout")
app.include_router(retailer_dashboard_router.router, prefix=settings.API_V1_STR)
app.include_router(retailer_dashboard_router.router, prefix="/v1/payout")
app.include_router(retailer_dashboard_router.router, prefix="/v1")
app.include_router(retailer_dashboard_router.router, prefix="/api/payout")
app.include_router(retailer_dashboard_router.router, prefix="/api")
app.include_router(retailer_dashboard_router.router, prefix="")

from app.presentation.api.v1 import admin_retailer_mpin_router
app.include_router(admin_retailer_mpin_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_retailer_mpin_router.router, prefix="")
app.include_router(admin_retailer_mpin_router.verify_router, prefix=settings.API_V1_STR)
app.include_router(admin_retailer_mpin_router.verify_router, prefix="")

from app.presentation.api.v1 import admin_retailer_mapping_router
app.include_router(admin_retailer_mapping_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_retailer_mapping_router.router, prefix="")

from app.presentation.api.v1 import pos_mdr_router
app.include_router(pos_mdr_router.router, prefix=settings.API_V1_STR)
app.include_router(pos_mdr_router.router, prefix="/v1")
app.include_router(pos_mdr_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(pos_mdr_router.router, prefix="/api")
app.include_router(pos_mdr_router.router, prefix="")

from app.presentation.api.v1 import pos_mdr_request_router
app.include_router(pos_mdr_request_router.router, prefix=settings.API_V1_STR)
app.include_router(pos_mdr_request_router.router, prefix="/v1")
app.include_router(pos_mdr_request_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(pos_mdr_request_router.router, prefix="/api")
app.include_router(pos_mdr_request_router.router, prefix="")

from app.presentation.api.v1 import upi_vendor_router
app.include_router(upi_vendor_router.admin_router, prefix=settings.API_V1_STR)
app.include_router(upi_vendor_router.admin_router, prefix="/v1")
app.include_router(upi_vendor_router.admin_router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(upi_vendor_router.admin_router, prefix="/api")
app.include_router(upi_vendor_router.admin_router, prefix="")

app.include_router(upi_vendor_router.retailer_router, prefix=settings.API_V1_STR)
app.include_router(upi_vendor_router.retailer_router, prefix="/v1")
app.include_router(upi_vendor_router.retailer_router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(upi_vendor_router.retailer_router, prefix="/api")
app.include_router(upi_vendor_router.retailer_router, prefix="")

from app.presentation.api.v1 import reconciliation_router
app.include_router(reconciliation_router.router, prefix=settings.API_V1_STR)
app.include_router(reconciliation_router.router, prefix="/v1")
app.include_router(reconciliation_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(reconciliation_router.router, prefix="/api")
app.include_router(reconciliation_router.router, prefix="")


from app.presentation.api.v1 import wallet_adjustment_router
app.include_router(wallet_adjustment_router.router, prefix=settings.API_V1_STR)
app.include_router(wallet_adjustment_router.router, prefix="/v1")
app.include_router(wallet_adjustment_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(wallet_adjustment_router.router, prefix="/api")
app.include_router(wallet_adjustment_router.router, prefix="")

from app.presentation.api.v1 import admin_transaction_report_router
app.include_router(admin_transaction_report_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_transaction_report_router.router, prefix="/v1")
app.include_router(admin_transaction_report_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_transaction_report_router.router, prefix="/api")
app.include_router(admin_transaction_report_router.router, prefix="")

from app.presentation.api.v1 import admin_favorites_router
app.include_router(admin_favorites_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_favorites_router.router, prefix="/v1")
app.include_router(admin_favorites_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_favorites_router.router, prefix="/api")
app.include_router(admin_favorites_router.router, prefix="")

from app.presentation.api.v1 import user_favorites_router
app.include_router(user_favorites_router.router, prefix=settings.API_V1_STR)
app.include_router(user_favorites_router.router, prefix="/v1")
app.include_router(user_favorites_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(user_favorites_router.router, prefix="/api")
app.include_router(user_favorites_router.router, prefix="")


from app.presentation.api.v1 import admin_operation_wallets_router
app.include_router(admin_operation_wallets_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_operation_wallets_router.router, prefix="/v1")
app.include_router(admin_operation_wallets_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_operation_wallets_router.router, prefix="/api")
app.include_router(admin_operation_wallets_router.router, prefix="")

from app.presentation.api.v1 import admin_payout_routing_router
app.include_router(admin_payout_routing_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_payout_routing_router.router, prefix="/v1")
app.include_router(admin_payout_routing_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_payout_routing_router.router, prefix="/api")
app.include_router(admin_payout_routing_router.router, prefix="")

from app.presentation.api.v1 import services_router
app.include_router(services_router.router, prefix=settings.API_V1_STR)
app.include_router(services_router.router, prefix="/v1")
app.include_router(services_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(services_router.router, prefix="/api")
app.include_router(services_router.router, prefix="")


from app.presentation.api.v1 import urbanrupee_payout_router
app.include_router(urbanrupee_payout_router.router, prefix=settings.API_V1_STR)
app.include_router(urbanrupee_payout_router.router, prefix="/v1")
app.include_router(urbanrupee_payout_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(urbanrupee_payout_router.router, prefix="/api")
app.include_router(urbanrupee_payout_router.router, prefix="")

# Support /payouts alias as well
app.include_router(urbanrupee_payout_router.router, prefix=f"{settings.API_V1_STR}/payouts")
app.include_router(urbanrupee_payout_router.router, prefix="/payouts")

import app.infrastructure.db.recharge_models as _recharge_models
from app.presentation.api.v1 import recharge_router
app.include_router(recharge_router.router, prefix=settings.API_V1_STR)
app.include_router(recharge_router.router, prefix="/v1")
app.include_router(recharge_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(recharge_router.router, prefix="/api")
app.include_router(recharge_router.router, prefix="")

from app.presentation.api.v1 import daily_statements
app.include_router(daily_statements.router, prefix=settings.API_V1_STR)
app.include_router(daily_statements.router, prefix="/v1")
app.include_router(daily_statements.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(daily_statements.router, prefix="/api")
app.include_router(daily_statements.router, prefix="")
app.include_router(daily_statements.router, prefix=f"{settings.API_V1_STR}/admin")
from app.presentation.api.v1 import reconciliation_router
app.include_router(reconciliation_router.router, prefix=settings.API_V1_STR)
app.include_router(reconciliation_router.router, prefix="/v1")
app.include_router(reconciliation_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(reconciliation_router.router, prefix="/api")
app.include_router(reconciliation_router.router, prefix="")
app.include_router(reconciliation_router.router, prefix=f"{settings.API_V1_STR}/admin")
app.include_router(reconciliation_router.router, prefix="/admin")

import app.infrastructure.db.distributor_models as _distributor_models
from app.presentation.api.v1 import distributor_router as _distributor_router
app.include_router(_distributor_router.router, prefix=settings.API_V1_STR)
app.include_router(_distributor_router.router, prefix="/v1")
app.include_router(_distributor_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(_distributor_router.router, prefix="/api")
app.include_router(_distributor_router.router, prefix="")

from app.presentation.api.v1 import admin_org_mapping_router
app.include_router(admin_org_mapping_router.router, prefix=settings.API_V1_STR)
app.include_router(admin_org_mapping_router.router, prefix="/v1")
app.include_router(admin_org_mapping_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(admin_org_mapping_router.router, prefix="/api")
app.include_router(admin_org_mapping_router.router, prefix="")

import app.infrastructure.db.super_distributor_models as _super_distributor_models
from app.presentation.api.v1 import super_distributor_router as _super_distributor_router
app.include_router(_super_distributor_router.router, prefix=settings.API_V1_STR)
app.include_router(_super_distributor_router.router, prefix="/v1")
app.include_router(_super_distributor_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(_super_distributor_router.router, prefix="/api")
app.include_router(_super_distributor_router.router, prefix="")

import app.infrastructure.db.sales_models as _sales_models
from app.presentation.api.v1 import sales_router as _sales_router
app.include_router(_sales_router.router, prefix=settings.API_V1_STR)
app.include_router(_sales_router.router, prefix="/v1")
app.include_router(_sales_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(_sales_router.router, prefix="/api")
app.include_router(_sales_router.router, prefix="")

from app.presentation.api.v1 import retailer_cards_router as _retailer_cards_router
app.include_router(_retailer_cards_router.router, prefix=settings.API_V1_STR)
app.include_router(_retailer_cards_router.router, prefix="/v1")
app.include_router(_retailer_cards_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(_retailer_cards_router.router, prefix="/api")
app.include_router(_retailer_cards_router.router, prefix="")

from app.presentation.api.v1 import admin_sales_management_router as _admin_sales_management_router
app.include_router(_admin_sales_management_router.router, prefix=settings.API_V1_STR)
app.include_router(_admin_sales_management_router.router, prefix="/v1")
app.include_router(_admin_sales_management_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(_admin_sales_management_router.router, prefix="/api")
app.include_router(_admin_sales_management_router.router, prefix="")

from app.presentation.api.v1 import unisus_pay_router
app.include_router(unisus_pay_router.router, prefix=settings.API_V1_STR)
app.include_router(unisus_pay_router.router, prefix="/v1")
app.include_router(unisus_pay_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(unisus_pay_router.router, prefix="/api")
app.include_router(unisus_pay_router.router, prefix="")

from app.presentation.api.v1 import bbps_cc_router
app.include_router(bbps_cc_router.router, prefix=settings.API_V1_STR)
app.include_router(bbps_cc_router.router, prefix="/v1")
app.include_router(bbps_cc_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(bbps_cc_router.router, prefix="/api")
app.include_router(bbps_cc_router.router, prefix="")

from app.presentation.api.v1 import commercial_charges_router
app.include_router(commercial_charges_router.router, prefix=settings.API_V1_STR)
app.include_router(commercial_charges_router.router, prefix="/v1")
app.include_router(commercial_charges_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(commercial_charges_router.router, prefix="/api")
app.include_router(commercial_charges_router.router, prefix="")

from app.presentation.api.v1 import agreement_router
app.include_router(agreement_router.router, prefix=settings.API_V1_STR)
app.include_router(agreement_router.router, prefix="/v1")
app.include_router(agreement_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(agreement_router.router, prefix="/api")
app.include_router(agreement_router.router, prefix="")

from app.presentation.api.v1 import demo_portal_router
app.include_router(demo_portal_router.router, prefix=settings.API_V1_STR)
app.include_router(demo_portal_router.router, prefix="/api")
app.include_router(demo_portal_router.router, prefix="")

from app.presentation.api.v1 import bank_deposit_router
app.include_router(bank_deposit_router.router, prefix=settings.API_V1_STR)
app.include_router(bank_deposit_router.router, prefix="/v1")
app.include_router(bank_deposit_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(bank_deposit_router.router, prefix="/api")
app.include_router(bank_deposit_router.router, prefix="")

import app.infrastructure.db.mobile_recharge_models as _mobile_recharge_models
from app.presentation.api.v1 import mobile_recharge_router
app.include_router(mobile_recharge_router.router, prefix=settings.API_V1_STR)
app.include_router(mobile_recharge_router.router, prefix="/v1")
app.include_router(mobile_recharge_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(mobile_recharge_router.router, prefix="/api")
app.include_router(mobile_recharge_router.router, prefix="")

from app.presentation.api.v1 import utility_bbps_router
app.include_router(utility_bbps_router.router, prefix=settings.API_V1_STR)
app.include_router(utility_bbps_router.router, prefix="/v1")
app.include_router(utility_bbps_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(utility_bbps_router.router, prefix="/api")
app.include_router(utility_bbps_router.router, prefix="")

import app.infrastructure.db.audit_compliance_models as _audit_compliance_models
from app.presentation.api.v1 import audit_compliance_router
app.include_router(audit_compliance_router.router, prefix=settings.API_V1_STR)
app.include_router(audit_compliance_router.router, prefix="/v1")
app.include_router(audit_compliance_router.router, prefix=f"{settings.API_V1_STR}/api/v1")
app.include_router(audit_compliance_router.router, prefix="/api")
app.include_router(audit_compliance_router.router, prefix="")
app.include_router(observability_router)

@app.get("/health", tags=["Health"])
@app.get(f"{settings.API_V1_STR}/health", tags=["Health"])
@app.get(f"{settings.API_V1_STR}/payout-workflow/health", tags=["Health"])
async def health_check():
    return {
        "status": "HEALTHY",
        "api_status": "ONLINE",
        "db_status": "HEALTHY",
        "auth_required": False,
        "search_endpoint": "/customers/?query=",
        "version": settings.VERSION
    }

@app.get("/api/v1/security/public-key", tags=["Security Handshake"])
@app.get("/api/v1/public-key", tags=["Security Handshake"])
@app.get("/security/public-key", tags=["Security Handshake"])
def get_security_public_key_endpoint(request: Request):
    """Returns the RSA public key and application parameters for over-the-wire payload encryption with domain-aware app_id."""
    return get_server_public_key(request)

