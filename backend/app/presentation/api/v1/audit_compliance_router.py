"""
Enterprise Audit Management & Tax Compliance Router (`/api/v1/audit-portal/*`).

Completely isolated from operational Admin & Retailer menus and endpoints:
- Dedicated Audit Portal login (`POST /audit-portal/auth/login`) issuing `p2p_audit_token`
- Strict RBAC + company/domain/service-scope isolation
- Admin-only AUDIT_USER provisioning & assignment
- Read-only source inspection + Service-wise GST, TDS, Other Taxes, Reconciliation
- Maker-Checker Audit Observations, Evidence Vault, Period Locking, Historical Snapshots
- Real Excel (.xlsx), CSV (.csv), and PDF (.pdf) exports + full Export & Activity Audit Logs
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.audit_compliance_service import AuditComplianceService, _derive_fy_and_quarter, _normalize_service_code, _r2
from app.application.audit_export_service import AuditExportService
from app.application.dependencies import blacklist_jti, get_current_user, is_audit_only_principal
from app.core.company_resolver import resolve_request_company_ref
from app.core.database import get_db
from app.core.security import create_access_token, decode_access_token, password_hash, verify_password
from app.infrastructure.db.audit_compliance_models import (
    AuditEvidenceModel,
    AuditExportLogModel,
    AuditObservationHistoryModel,
    AuditObservationModel,
    AuditPeriodLockModel,
    AuditPortalActivityLogModel,
    AuditReconciliationItemModel,
    AuditSnapshotModel,
    AuditUserAssignmentModel,
    GstReturnFilingModel,
    OtherTaxObligationModel,
    TaxRuleConfigModel,
    TdsChallanDepositModel,
    TdsDeductionRegisterModel,
)
from app.infrastructure.db.models import AdminUserModel, CompanyModel, RoleModel, UserRoleModel, UserSessionModel

router = APIRouter(prefix="/audit-portal", tags=["Enterprise Audit & Tax Compliance Portal"])

AUDIT_MENU_ITEMS = [
    {"key": "dashboard", "label": "Audit Dashboard", "href": "/audit/dashboard"},
    {"key": "gst", "label": "GST Audit", "href": "/audit/gst"},
    {"key": "tds", "label": "TDS Audit", "href": "/audit/tds"},
    {"key": "other-taxes", "label": "Other Tax Reports", "href": "/audit/other-taxes"},
    {"key": "reconciliation", "label": "Audit & Reconciliation", "href": "/audit/reconciliation"},
    {"key": "exports", "label": "Reports & Exports", "href": "/audit/exports"},
    {"key": "users", "label": "Audit User Management", "href": "/audit/users", "admin_only": True},
    {"key": "activity-log", "label": "Audit Activity Log", "href": "/audit/activity-log"},
]


# ==============================================================================
# AUTHENTICATION & STRICT AUDIT RBAC CONTEXT
# ==============================================================================


class AuditPortalLoginPayload(BaseModel):
    identifier: Optional[str] = None
    email: Optional[str] = None
    password: str = Field(..., min_length=1)
    remember_me: Optional[bool] = True


class AuditUserCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=255)
    email: str = Field(..., min_length=5, max_length=255)
    username: Optional[str] = Field(None, max_length=100)
    password: str = Field(..., min_length=8, max_length=128)
    domain_scope: Optional[str] = Field(None, max_length=255)
    reporting_scope: str = Field("FULL_COMPANY", max_length=64)
    service_scope: Optional[List[str]] = None
    can_export: bool = True
    can_create_observations: bool = True
    can_upload_evidence: bool = True
    can_verify_reconciliation: bool = True
    expires_at: Optional[datetime] = None


class AuditUserUpdateRequest(BaseModel):
    status: Optional[str] = Field(None, pattern="^(ACTIVE|INACTIVE)$")
    domain_scope: Optional[str] = Field(None, max_length=255)
    reporting_scope: Optional[str] = Field(None, max_length=64)
    service_scope: Optional[List[str]] = None
    can_export: Optional[bool] = None
    can_create_observations: Optional[bool] = None
    can_upload_evidence: Optional[bool] = None
    can_verify_reconciliation: Optional[bool] = None


class AuditContext:
    def __init__(
        self,
        *,
        user_id: str,
        user_ref_id: int,
        email: str,
        full_name: str,
        role: str,
        is_audit_user: bool,
        is_admin: bool,
        is_super_admin: bool,
        company_ref_id: int,
        tenant_ref_id: int,
        domain_scope: Optional[str],
        reporting_scope: str,
        service_scope: Optional[List[str]],
        permission_scope: Dict[str, Any],
        jti: Optional[str] = None,
    ):
        self.user_id = user_id
        self.user_ref_id = user_ref_id
        self.email = email
        self.full_name = full_name
        self.role = role
        self.is_audit_user = is_audit_user
        self.is_admin = is_admin
        self.is_super_admin = is_super_admin
        self.company_ref_id = company_ref_id
        self.tenant_ref_id = tenant_ref_id
        self.domain_scope = domain_scope
        self.reporting_scope = reporting_scope
        self.service_scope = service_scope
        self.permission_scope = permission_scope
        self.jti = jti

    def require_perm(self, key: str) -> None:
        if self.is_admin or self.is_super_admin:
            return
        if not bool(self.permission_scope.get(key, False)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission denied: '{key}' is not enabled for this Audit User assignment.",
            )


async def _extract_audit_token_payload(request: Request, db: AsyncSession) -> Dict[str, Any]:
    token: Optional[str] = None
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1].strip()
    if not token:
        token = (
            request.cookies.get("p2p_audit_token")
            or request.cookies.get("p2p_admin_token")
            or request.cookies.get("p2p_super_admin_token")
            or request.cookies.get("p2p_access_token")
            or request.cookies.get("pay2pay_access_token")
            or request.cookies.get("access_token")
        )
    if not token:
        raise HTTPException(status_code=401, detail="Audit Portal authentication credentials required.")

    payload = decode_access_token(token)
    if not payload or payload.get("is_expired"):
        raise HTTPException(status_code=401, detail="Invalid or expired Audit Portal session.")

    jti = payload.get("jti")
    if jti:
        revoked = (
            await db.execute(
                select(UserSessionModel).where(UserSessionModel.token_jti == str(jti), UserSessionModel.is_revoked == True)
            )
        ).scalars().first()
        if revoked:
            raise HTTPException(status_code=401, detail="Audit Portal session has been revoked.")
    return payload


async def get_audit_portal_context(
    request: Request,
    company_ref_id_param: Optional[int] = Query(None, alias="company_ref_id"),
    db: AsyncSession = Depends(get_db),
) -> AuditContext:
    await AuditComplianceService.ensure_tables(db)
    payload = await _extract_audit_token_payload(request, db)
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="Invalid token subject.")
    try:
        user_uuid = uuid.UUID(str(sub))
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid user identifier.")

    admin_user = (
        await db.execute(
            select(AdminUserModel).where(AdminUserModel.public_id == user_uuid, AdminUserModel.is_deleted == False)
        )
    ).scalars().first()
    if not admin_user or str(admin_user.status).upper() != "ACTIVE":
        raise HTTPException(status_code=403, detail="Only active Audit Users or authorized Admins can access the Audit Portal.")

    roles_up = {str(r).strip().upper() for r in (payload.get("roles") or [])}
    ut_up = (getattr(admin_user, "user_type", "") or "").strip().upper()
    is_audit_only = is_audit_only_principal(payload=payload, user=admin_user)
    is_super = (
        not is_audit_only
        and (
            "SUPER_ADMIN" in roles_up
            or ut_up == "SUPER_ADMIN"
            or admin_user.username == "admin"
            or payload.get("is_super_admin") is True
        )
        and getattr(admin_user, "company_ref_id", None) is None
    )
    is_admin = (
        not is_audit_only
        and (
            is_super
            or ut_up in ("ADMIN", "PLATFORM_ADMIN", "SUPER_ADMIN", "FINANCE", "COMPLIANCE")
            or bool(roles_up.intersection({"ADMIN", "PLATFORM_ADMIN", "SUPER_ADMIN", "FINANCE", "COMPLIANCE"}))
        )
    )
    if not is_audit_only and not is_admin:
        raise HTTPException(status_code=403, detail="Access denied: Audit Portal authorization required.")

    bound_comp = getattr(admin_user, "company_ref_id", None)
    if bound_comp is None and payload.get("company_ref_id") is not None:
        try:
            bound_comp = int(payload.get("company_ref_id"))
        except (ValueError, TypeError):
            bound_comp = None

    effective_comp: Optional[int] = bound_comp
    if is_super and company_ref_id_param is not None:
        effective_comp = int(company_ref_id_param)
    elif not is_super and company_ref_id_param is not None and bound_comp is not None and int(company_ref_id_param) != int(bound_comp):
        raise HTTPException(
            status_code=403,
            detail="Cross-company access denied: Cannot query another company's audit records.",
        )

    if effective_comp is None:
        effective_comp = resolve_request_company_ref(request) or 1

    # Verify active assignment for AUDIT_USER
    domain_scope = payload.get("domain_scope")
    reporting_scope = payload.get("reporting_scope") or "FULL_COMPANY"
    service_scope = payload.get("service_scope")
    perm_scope: Dict[str, Any] = payload.get("permission_scope") or {
        "can_export": True,
        "can_create_observations": True,
        "can_upload_evidence": True,
        "can_verify_reconciliation": True,
    }

    if is_audit_only:
        assign = (
            await db.execute(
                select(AuditUserAssignmentModel).where(
                    AuditUserAssignmentModel.admin_user_id == admin_user.id,
                    AuditUserAssignmentModel.company_ref_id == effective_comp,
                    AuditUserAssignmentModel.status == "ACTIVE",
                )
            )
        ).scalars().first()
        if not assign:
            raise HTTPException(
                status_code=403,
                detail="Audit User assignment is inactive or not authorized for this company.",
            )
        if assign.expires_at is not None:
            exp = assign.expires_at.replace(tzinfo=timezone.utc) if assign.expires_at.tzinfo is None else assign.expires_at
            if exp <= datetime.now(timezone.utc):
                raise HTTPException(status_code=403, detail="Audit User assignment has expired.")

        req_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(":")[0].lower()
        if assign.domain_scope and req_host not in ("", "localhost", "127.0.0.1", "testserver"):
            if assign.domain_scope.lower() != req_host:
                raise HTTPException(
                    status_code=403,
                    detail=f"Domain scope violation: Audit access restricted to '{assign.domain_scope}'.",
                )
        domain_scope = assign.domain_scope
        reporting_scope = assign.reporting_scope
        service_scope = assign.service_scope
        perm_scope = assign.permission_scope or perm_scope

    return AuditContext(
        user_id=str(admin_user.public_id),
        user_ref_id=int(getattr(admin_user, "admin_user_ref_id", None) or admin_user.id or 0),
        email=admin_user.email or admin_user.username,
        full_name=admin_user.full_name or "Audit User",
        role="AUDIT_USER" if is_audit_only else ("SUPER_ADMIN" if is_super else "ADMIN"),
        is_audit_user=is_audit_only,
        is_admin=is_admin,
        is_super_admin=is_super,
        company_ref_id=int(effective_comp),
        tenant_ref_id=int(getattr(admin_user, "tenant_ref_id", 1) or 1),
        domain_scope=domain_scope,
        reporting_scope=reporting_scope,
        service_scope=service_scope,
        permission_scope=perm_scope,
        jti=str(payload.get("jti")) if payload.get("jti") else None,
    )


async def require_audit_admin(ctx: AuditContext = Depends(get_audit_portal_context)) -> AuditContext:
    if ctx.is_audit_user or not ctx.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required. AUDIT_USER cannot create or modify audit user assignments.",
        )
    return ctx


async def _ensure_period_not_locked(
    db: AsyncSession, company_ref_id: int, financial_year: str, tax_period: str, module_scope: str
) -> None:
    lock = (
        await db.execute(
            select(AuditPeriodLockModel).where(
                AuditPeriodLockModel.company_ref_id == company_ref_id,
                AuditPeriodLockModel.financial_year == financial_year,
                AuditPeriodLockModel.tax_period == tax_period,
                AuditPeriodLockModel.module_scope.in_(("ALL", module_scope)),
                AuditPeriodLockModel.is_locked == True,
            )
        )
    ).scalars().first()
    if lock:
        raise HTTPException(
            status_code=423,
            detail=f"Period {tax_period} ({financial_year}) is locked for {lock.module_scope} by {lock.locked_by_email}. Unlock required before modification.",
        )


@router.post("/auth/login", summary="Dedicated Audit Portal Login")
async def audit_portal_login(
    payload: AuditPortalLoginPayload,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    await AuditComplianceService.ensure_audit_role_seeded(db)
    ident = (payload.identifier or payload.email or "").strip()
    if not ident:
        raise HTTPException(status_code=422, detail="Email or username is required.")

    admin_user = (
        await db.execute(
            select(AdminUserModel).where(
                or_(AdminUserModel.email == ident, AdminUserModel.username == ident),
                AdminUserModel.is_deleted == False,
            )
        )
    ).scalars().first()
    if not admin_user or not admin_user.hashed_password or not verify_password(payload.password, admin_user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid Audit Portal credentials.")

    if str(admin_user.status).upper() != "ACTIVE":
        raise HTTPException(status_code=403, detail="Audit account is inactive or deactivated.")

    ut_up = (getattr(admin_user, "user_type", "") or "").strip().upper()
    role_rows = (
        await db.execute(
            select(RoleModel.code)
            .join(UserRoleModel, UserRoleModel.role_id == RoleModel.id)
            .where(UserRoleModel.user_id == admin_user.id)
        )
    ).scalars().all()
    role_codes = {str(c).upper() for c in role_rows if c}
    is_admin_acct = ut_up in ("ADMIN", "PLATFORM_ADMIN", "SUPER_ADMIN") or bool(
        role_codes.intersection({"ADMIN", "PLATFORM_ADMIN", "SUPER_ADMIN"})
    )
    is_audit_acct = ut_up == "AUDIT_USER" or "AUDIT_USER" in role_codes

    assign = (
        await db.execute(
            select(AuditUserAssignmentModel).where(
                AuditUserAssignmentModel.admin_user_id == admin_user.id,
                AuditUserAssignmentModel.status == "ACTIVE",
            )
        )
    ).scalars().first()

    if not is_audit_acct and not is_admin_acct:
        raise HTTPException(status_code=403, detail="Account does not hold AUDIT_USER or Admin privileges.")

    comp_ref = getattr(admin_user, "company_ref_id", None) or (assign.company_ref_id if assign else None) or resolve_request_company_ref(request) or 1
    if is_audit_acct and not is_admin_acct:
        if not assign:
            raise HTTPException(status_code=403, detail="No active Audit User assignment found for this account.")
        if assign.expires_at is not None:
            exp = assign.expires_at.replace(tzinfo=timezone.utc) if assign.expires_at.tzinfo is None else assign.expires_at
            if exp <= datetime.now(timezone.utc):
                raise HTTPException(status_code=403, detail="Audit User assignment has expired.")
        comp_ref = assign.company_ref_id
        req_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(":")[0].lower()
        if assign.domain_scope and req_host not in ("", "localhost", "127.0.0.1", "testserver") and assign.domain_scope.lower() != req_host:
            raise HTTPException(status_code=403, detail=f"Domain scope restriction: Use '{assign.domain_scope}'.")

    comp_meta = await AuditComplianceService.resolve_company_meta(db, int(comp_ref))
    jti = str(uuid.uuid4())
    is_audit_only = is_audit_acct and not is_admin_acct
    token_roles = ["AUDIT_USER"] if is_audit_only else list(role_codes or {ut_up or "ADMIN"})
    rem = bool(payload.remember_me) if payload.remember_me is not None else True

    admin_id_pk = admin_user.id
    admin_public_id_str = str(admin_user.public_id)
    admin_email_str = admin_user.email or admin_user.username
    admin_full_name_str = admin_user.full_name
    admin_tenant_uuid = admin_user.tenant_id
    assign_domain_scope = assign.domain_scope if assign else None
    assign_reporting_scope = assign.reporting_scope if assign else "FULL_COMPANY"
    assign_service_scope = assign.service_scope if assign else None
    assign_perm_scope = (
        dict(assign.permission_scope)
        if assign and assign.permission_scope
        else {
            "can_export": True,
            "can_create_observations": True,
            "can_upload_evidence": True,
            "can_verify_reconciliation": True,
        }
    )
    resolved_tenant_uuid = (
        uuid.UUID(str(comp_meta["tenant_id"])) if comp_meta.get("tenant_id") else admin_tenant_uuid
    )
    resolved_role = "AUDIT_USER" if is_audit_only else token_roles[0]
    resolved_user_type = "AUDIT_USER" if is_audit_only else ut_up
    resolved_user_type_ref = 5 if is_audit_only else 1

    access_token = create_access_token(
        subject=admin_public_id_str,
        tenant_id=str(comp_meta["tenant_id"] or admin_tenant_uuid),
        company_id=str(comp_meta["company_id"] or ""),
        roles=token_roles,
        jti=jti,
        expires_delta=timedelta(days=7 if rem else 1),
        company_ref_id=int(comp_ref),
        tenant_ref_id=int(comp_meta["tenant_ref_id"] or 1),
        user_type=resolved_user_type,
        user_type_ref_id=resolved_user_type_ref,
        email=admin_email_str,
        audit_portal_only=is_audit_only,
        domain_scope=assign_domain_scope,
        reporting_scope=assign_reporting_scope,
        service_scope=assign_service_scope,
        permission_scope=assign_perm_scope,
    )

    try:
        db.add(
            UserSessionModel(
                user_id=admin_id_pk,
                tenant_id=resolved_tenant_uuid,
                token_jti=jti,
                ip_address=request.client.host if request.client else "127.0.0.1",
                user_agent=(request.headers.get("user-agent") or "")[:500],
                expires_at=datetime.now(timezone.utc) + timedelta(days=7 if rem else 1),
                is_revoked=False,
            )
        )
        await db.commit()
    except Exception:
        await db.rollback()

    is_secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    max_age = 7 * 24 * 3600 if rem else None
    response.set_cookie("p2p_audit_token", access_token, max_age=max_age, path="/", secure=is_secure, httponly=False, samesite="lax")
    response.set_cookie("p2p_user_role", resolved_role, max_age=max_age, path="/", secure=is_secure, httponly=False, samesite="lax")
    response.set_cookie("p2p_user_type_ref_id", str(resolved_user_type_ref), max_age=max_age, path="/", secure=is_secure, httponly=False, samesite="lax")
    response.set_cookie("p2p_destination", "AUDIT_DASHBOARD", max_age=max_age, path="/", secure=is_secure, httponly=False, samesite="lax")

    await AuditComplianceService.log_activity(
        db,
        company_ref_id=int(comp_ref),
        tenant_ref_id=int(comp_meta["tenant_ref_id"] or 1),
        domain_scope=assign_domain_scope,
        actor_user_id=admin_public_id_str,
        actor_email=admin_email_str,
        actor_role=resolved_role,
        action="AUDIT_PORTAL_LOGIN",
        resource_type="SESSION",
        resource_ref=jti,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )

    return {
        "code": 200,
        "success": True,
        "access_token": access_token,
        "token_type": "Bearer",
        "redirect_url": "/audit/dashboard",
        "user": {
            "public_id": admin_public_id_str,
            "email": admin_email_str,
            "full_name": admin_full_name_str,
            "role": resolved_role,
            "user_type": resolved_user_type,
            "user_type_ref_id": resolved_user_type_ref,
            "company_ref_id": int(comp_ref),
            "company_name": comp_meta["company_name"],
            "domain_scope": assign_domain_scope,
            "reporting_scope": assign_reporting_scope,
            "service_scope": assign_service_scope,
            "permission_scope": assign_perm_scope,
        },
        "menus": [m for m in AUDIT_MENU_ITEMS if not (m.get("admin_only") and is_audit_only)],
    }


@router.post("/auth/logout", summary="Audit Portal Logout")
async def audit_portal_logout(
    request: Request,
    response: Response,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    if ctx.jti:
        blacklist_jti(ctx.jti)
        sess = (await db.execute(select(UserSessionModel).where(UserSessionModel.token_jti == ctx.jti))).scalars().first()
        if sess:
            sess.is_revoked = True
            await db.commit()
    response.delete_cookie("p2p_audit_token", path="/")
    await AuditComplianceService.log_activity(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        actor_role=ctx.role,
        action="AUDIT_PORTAL_LOGOUT",
        resource_type="SESSION",
        resource_ref=ctx.jti,
    )
    return {"code": 200, "success": True, "msg": "Logged out of Audit Portal."}


@router.get("/auth/me", summary="Get Current Audit Portal Profile & Permissions")
async def audit_portal_me(
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    comp_meta = await AuditComplianceService.resolve_company_meta(db, ctx.company_ref_id)
    services = await AuditComplianceService.discover_services(db, ctx.company_ref_id, allowed_services=ctx.service_scope)
    return {
        "code": 200,
        "success": True,
        "user": {
            "public_id": ctx.user_id,
            "email": ctx.email,
            "full_name": ctx.full_name,
            "role": ctx.role,
            "is_audit_user": ctx.is_audit_user,
            "is_admin": ctx.is_admin,
            "company_ref_id": ctx.company_ref_id,
            "company_name": comp_meta["company_name"],
            "gstin": comp_meta["gstin"],
            "domain_scope": ctx.domain_scope,
            "reporting_scope": ctx.reporting_scope,
            "service_scope": ctx.service_scope,
            "permission_scope": ctx.permission_scope,
        },
        "menus": [m for m in AUDIT_MENU_ITEMS if not (m.get("admin_only") and ctx.is_audit_user)],
        "services": services,
    }


# ==============================================================================
# ADMIN-ONLY AUDIT USER MANAGEMENT
# ==============================================================================


@router.get("/users", summary="List Company Audit User Assignments (Admin Only)")
async def list_audit_users(
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AuditUserAssignmentModel)
            .where(AuditUserAssignmentModel.company_ref_id == ctx.company_ref_id)
            .order_by(desc(AuditUserAssignmentModel.created_at))
        )
    ).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "assignment_ref_id": r.audit_user_assignments_ref_id,
                "public_id": str(r.public_id),
                "admin_user_id": r.admin_user_id,
                "email": r.audit_email,
                "full_name": r.full_name,
                "company_ref_id": r.company_ref_id,
                "domain_scope": r.domain_scope,
                "reporting_scope": r.reporting_scope,
                "service_scope": r.service_scope,
                "permission_scope": r.permission_scope,
                "status": r.status,
                "assigned_by_email": r.assigned_by_email,
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/users", summary="Create & Assign Dedicated AUDIT_USER (Admin Only)")
async def create_audit_user(
    req: AuditUserCreateRequest,
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    await AuditComplianceService.ensure_audit_role_seeded(db)
    comp_meta = await AuditComplianceService.resolve_company_meta(db, ctx.company_ref_id)
    clean_email = req.email.strip().lower()
    uname = (req.username or clean_email.split("@")[0]).strip()

    existing = (
        await db.execute(
            select(AdminUserModel).where(or_(AdminUserModel.email == clean_email, AdminUserModel.username == uname))
        )
    ).scalars().first()
    if existing:
        if str(existing.user_type).upper() != "AUDIT_USER":
            raise HTTPException(
                status_code=422,
                detail="Email/username belongs to an operational account. Dedicated AUDIT_USER accounts must be distinct.",
            )
        adm = existing
    else:
        adm = AdminUserModel(
            tenant_id=uuid.UUID(str(comp_meta["tenant_id"])) if comp_meta.get("tenant_id") else uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb"),
            company_id=uuid.UUID(str(comp_meta["company_id"])) if comp_meta.get("company_id") else None,
            tenant_ref_id=comp_meta["tenant_ref_id"] or 1,
            company_ref_id=ctx.company_ref_id,
            email=clean_email,
            username=uname,
            hashed_password=password_hash.hash(req.password),
            full_name=req.full_name.strip(),
            user_type="AUDIT_USER",
            status="ACTIVE",
            created_by=ctx.email,
        )
        db.add(adm)
        await db.flush()

        role_row = (await db.execute(select(RoleModel).where(RoleModel.code == "AUDIT_USER"))).scalars().first()
        if role_row:
            db.add(
                UserRoleModel(
                    user_id=adm.id,
                    role_id=role_row.id,
                    tenant_id=adm.tenant_id,
                    company_id=adm.company_id,
                )
            )

    dup_assign = (
        await db.execute(
            select(AuditUserAssignmentModel).where(
                AuditUserAssignmentModel.admin_user_id == adm.id,
                AuditUserAssignmentModel.company_ref_id == ctx.company_ref_id,
            )
        )
    ).scalars().first()
    if dup_assign:
        raise HTTPException(status_code=422, detail="Audit User assignment already exists for this company.")

    perm_scope = {
        "can_export": bool(req.can_export),
        "can_create_observations": bool(req.can_create_observations),
        "can_upload_evidence": bool(req.can_upload_evidence),
        "can_verify_reconciliation": bool(req.can_verify_reconciliation),
    }
    assign = AuditUserAssignmentModel(
        tenant_ref_id=ctx.tenant_ref_id,
        company_ref_id=ctx.company_ref_id,
        admin_user_id=adm.id,
        admin_user_public_id=adm.public_id,
        audit_email=clean_email,
        full_name=req.full_name.strip(),
        domain_scope=(req.domain_scope or "").strip() or None,
        reporting_scope=req.reporting_scope,
        service_scope=req.service_scope,
        permission_scope=perm_scope,
        status="ACTIVE",
        assigned_by_user_id=ctx.user_id,
        assigned_by_email=ctx.email,
        expires_at=req.expires_at,
    )
    db.add(assign)
    await db.commit()
    await db.refresh(assign)

    await AuditComplianceService.log_activity(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        actor_role=ctx.role,
        action="AUDIT_USER_CREATED",
        resource_type="AUDIT_USER",
        resource_ref=clean_email,
        details={"domain_scope": assign.domain_scope, "reporting_scope": assign.reporting_scope, "permission_scope": perm_scope},
    )

    return {
        "code": 200,
        "success": True,
        "assignment": {
            "assignment_ref_id": assign.audit_user_assignments_ref_id,
            "public_id": str(assign.public_id),
            "email": assign.audit_email,
            "full_name": assign.full_name,
            "company_ref_id": assign.company_ref_id,
            "domain_scope": assign.domain_scope,
            "reporting_scope": assign.reporting_scope,
            "service_scope": assign.service_scope,
            "permission_scope": assign.permission_scope,
            "status": assign.status,
        },
    }


@router.patch("/users/{assignment_ref_id}", summary="Update or Deactivate Audit User Assignment (Admin Only)")
async def update_audit_user(
    assignment_ref_id: int,
    req: AuditUserUpdateRequest,
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    assign = (
        await db.execute(
            select(AuditUserAssignmentModel).where(
                AuditUserAssignmentModel.audit_user_assignments_ref_id == assignment_ref_id,
                AuditUserAssignmentModel.company_ref_id == ctx.company_ref_id,
            )
        )
    ).scalars().first()
    if not assign:
        raise HTTPException(status_code=404, detail="Audit User assignment not found.")

    if req.status is not None:
        assign.status = req.status
        adm = (await db.execute(select(AdminUserModel).where(AdminUserModel.id == assign.admin_user_id))).scalars().first()
        if adm:
            adm.status = req.status
    if req.domain_scope is not None:
        assign.domain_scope = req.domain_scope.strip() or None
    if req.reporting_scope is not None:
        assign.reporting_scope = req.reporting_scope
    if req.service_scope is not None:
        assign.service_scope = req.service_scope
    ps = dict(assign.permission_scope or {})
    for field in ("can_export", "can_create_observations", "can_upload_evidence", "can_verify_reconciliation"):
        val = getattr(req, field)
        if val is not None:
            ps[field] = bool(val)
    assign.permission_scope = ps
    await db.commit()

    await AuditComplianceService.log_activity(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        actor_role=ctx.role,
        action="AUDIT_USER_UPDATED",
        resource_type="AUDIT_USER",
        resource_ref=assign.audit_email,
        details={"status": assign.status, "permission_scope": ps},
    )
    return {"code": 200, "success": True, "status": assign.status, "permission_scope": ps}


# ==============================================================================
# DASHBOARD, SERVICES & INDEPENDENT GST REPORTING
# ==============================================================================


@router.get("/dashboard", summary="Audit Executive Dashboard (Read-Only Database Metrics)")
async def audit_dashboard(
    financial_year: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    data = await AuditComplianceService.get_audit_dashboard(
        db,
        ctx.company_ref_id,
        domain=ctx.domain_scope,
        financial_year=financial_year,
        date_from=date_from,
        date_to=date_to,
        allowed_services=ctx.service_scope,
    )
    return {"code": 200, "success": True, **data}


@router.get("/services", summary="List Independently Audited Services")
async def list_audited_services(
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    services = await AuditComplianceService.discover_services(db, ctx.company_ref_id, allowed_services=ctx.service_scope)
    return {"code": 200, "success": True, "services": services}


@router.get("/gst/service/{service_code}", summary="Independent Service-Wise GST Audit Report")
async def get_service_gst_report(
    service_code: str,
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    financial_year: Optional[str] = Query(None),
    month: Optional[str] = Query(None),
    vendor: Optional[str] = Query(None),
    gstin: Optional[str] = Query(None),
    invoice_number: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    gst_rate: Optional[float] = Query(None),
    place_of_supply: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    norm_svc = _normalize_service_code(service_code)
    if ctx.service_scope and "ALL" not in [s.upper() for s in ctx.service_scope]:
        allowed = {_normalize_service_code(s) for s in ctx.service_scope}
        if norm_svc not in allowed:
            raise HTTPException(status_code=403, detail=f"Audit User scope does not include service '{norm_svc}'.")

    report = await AuditComplianceService.get_gst_service_report(
        db,
        ctx.company_ref_id,
        norm_svc,
        date_from=date_from,
        date_to=date_to,
        financial_year=financial_year,
        month=month,
        vendor=vendor,
        gstin=gstin,
        invoice_number=invoice_number,
        status_filter=status_filter,
        gst_rate=gst_rate,
        place_of_supply=place_of_supply,
    )
    return {"code": 200, "success": True, **report}


@router.get("/gst/transaction/{service_code}/{txn_ref}", summary="Transaction Traceability Drill-Down")
async def get_gst_transaction_drilldown(
    service_code: str,
    txn_ref: str,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    data = await AuditComplianceService.get_transaction_traceability(db, ctx.company_ref_id, service_code, txn_ref)
    return {"code": 200, "success": True, **data}


@router.get("/gst/reconciliation", summary="GST Reconciliation (Books vs Returns vs Tax Paid)")
async def get_gst_reconciliation(
    financial_year: Optional[str] = Query(None),
    service_code: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    data = await AuditComplianceService.get_gst_reconciliation(
        db,
        ctx.company_ref_id,
        financial_year=financial_year,
        service_code=service_code,
        allowed_services=ctx.service_scope,
    )
    return {"code": 200, "success": True, **data}


class GstFilingCreateRequest(BaseModel):
    financial_year: str
    tax_period: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    service_code: str = "ALL"
    return_type: str = Field(..., pattern="^(GSTR1|GSTR2B|GSTR3B|PMT06)$")
    gstin: Optional[str] = None
    books_taxable_value: float = 0.0
    books_output_gst: float = 0.0
    books_itc_eligible: float = 0.0
    return_taxable_value: Optional[float] = None
    return_output_gst: Optional[float] = None
    return_itc_claimed: Optional[float] = None
    tax_paid_cash: float = 0.0
    tax_paid_itc: float = 0.0
    adjustment_amount: float = 0.0
    filing_status: str = Field("FILED", pattern="^(FILED|PENDING|NOT_AVAILABLE)$")
    arn_reference: Optional[str] = None
    remarks: Optional[str] = None


@router.post("/gst/filings", summary="Record GST Return Filing / Tax Payment for Reconciliation (Admin Only)")
async def create_gst_filing(
    req: GstFilingCreateRequest,
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    svc_norm = "ALL" if req.service_code.upper() == "ALL" else _normalize_service_code(req.service_code)
    await _ensure_period_not_locked(db, ctx.company_ref_id, req.financial_year, req.tax_period, "GST")

    net_payable = _r2(max(0.0, req.books_output_gst - req.books_itc_eligible - req.adjustment_amount))
    paid_tot = _r2(req.tax_paid_cash + req.tax_paid_itc)
    if req.return_output_gst is None or req.filing_status != "FILED":
        rec_st = "PENDING"
    elif abs(req.books_output_gst - req.return_output_gst) <= 0.01 and abs(net_payable - paid_tot) <= 0.01:
        rec_st = "RECONCILED"
    else:
        rec_st = "MISMATCH"

    row = GstReturnFilingModel(
        tenant_ref_id=ctx.tenant_ref_id,
        company_ref_id=ctx.company_ref_id,
        domain_scope=ctx.domain_scope,
        financial_year=req.financial_year,
        tax_period=req.tax_period,
        service_code=svc_norm,
        return_type=req.return_type,
        gstin=req.gstin,
        books_taxable_value=_r2(req.books_taxable_value),
        books_output_gst=_r2(req.books_output_gst),
        books_itc_eligible=_r2(req.books_itc_eligible),
        return_taxable_value=_r2(req.return_taxable_value) if req.return_taxable_value is not None else None,
        return_output_gst=_r2(req.return_output_gst) if req.return_output_gst is not None else None,
        return_itc_claimed=_r2(req.return_itc_claimed) if req.return_itc_claimed is not None else None,
        tax_paid_cash=_r2(req.tax_paid_cash),
        tax_paid_itc=_r2(req.tax_paid_itc),
        adjustment_amount=_r2(req.adjustment_amount),
        reconciliation_status=rec_st,
        filing_status=req.filing_status,
        arn_reference=req.arn_reference,
        filed_at=datetime.now(timezone.utc) if req.filing_status == "FILED" else None,
        remarks=req.remarks,
        created_by=ctx.email,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"code": 200, "success": True, "filing_ref_id": row.gst_return_filings_ref_id, "reconciliation_status": rec_st}


# ==============================================================================
# INDEPENDENT TDS & OTHER STATUTORY TAXES + RULES
# ==============================================================================


@router.get("/tds/summary", summary="Independent TDS Reports (Service-Wise, Vendor-Wise, Section-Wise, Registers)")
async def get_tds_summary(
    financial_year: Optional[str] = Query(None),
    quarter: Optional[str] = Query(None),
    service_code: Optional[str] = Query(None),
    section_code: Optional[str] = Query(None),
    vendor: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    data = await AuditComplianceService.get_tds_reports(
        db,
        ctx.company_ref_id,
        financial_year=financial_year,
        quarter=quarter,
        service_code=service_code,
        section_code=section_code,
        vendor=vendor,
    )
    return {"code": 200, "success": True, **data}


class TdsChallanCreateRequest(BaseModel):
    challan_no: str
    bsr_code: Optional[str] = None
    deposit_date: date
    section_code: str
    financial_year: str
    quarter: str = Field(..., pattern="^Q[1-4]$")
    total_tds_amount: float = Field(..., ge=0)
    interest_amount: float = 0.0
    penalty_amount: float = 0.0
    return_form: str = "26Q"
    return_status: str = Field("FILED", pattern="^(FILED|PENDING|NOT_AVAILABLE)$")
    acknowledgement_no: Optional[str] = None
    remarks: Optional[str] = None


@router.post("/tds/challans", summary="Record TDS Challan Deposit (Admin Only)")
async def create_tds_challan(
    req: TdsChallanCreateRequest,
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    ch = TdsChallanDepositModel(
        tenant_ref_id=ctx.tenant_ref_id,
        company_ref_id=ctx.company_ref_id,
        domain_scope=ctx.domain_scope,
        challan_no=req.challan_no.strip(),
        bsr_code=req.bsr_code,
        deposit_date=req.deposit_date,
        section_code=req.section_code.upper(),
        financial_year=req.financial_year,
        quarter=req.quarter,
        total_tds_amount=_r2(req.total_tds_amount),
        interest_amount=_r2(req.interest_amount),
        penalty_amount=_r2(req.penalty_amount),
        return_form=req.return_form,
        return_status=req.return_status,
        acknowledgement_no=req.acknowledgement_no,
        remarks=req.remarks,
        created_by=ctx.email,
    )
    db.add(ch)
    await db.commit()
    await db.refresh(ch)
    return {"code": 200, "success": True, "challan_ref_id": ch.tds_challan_deposits_ref_id}


class TdsDeductionCreateRequest(BaseModel):
    service_code: str
    vendor_code: Optional[str] = None
    vendor_name: str
    vendor_pan: Optional[str] = None
    section_code: str
    gross_payment_amount: float = Field(..., gt=0)
    tds_rate_percent: float = Field(..., ge=0, le=100)
    tds_deducted_amount: Optional[float] = None
    tds_deposited_amount: float = 0.0
    challan_deposit_ref_id: Optional[int] = None
    deduction_date: date
    source_table: Optional[str] = None
    source_txn_ref: Optional[str] = None
    remarks: Optional[str] = None


@router.post("/tds/deductions", summary="Record TDS Deduction Entry Respecting Section Rules (Admin Only)")
async def create_tds_deduction(
    req: TdsDeductionCreateRequest,
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    fy, qtr, ym = _derive_fy_and_quarter(datetime(req.deduction_date.year, req.deduction_date.month, req.deduction_date.day, tzinfo=timezone.utc))
    await _ensure_period_not_locked(db, ctx.company_ref_id, fy, ym, "TDS")

    # Apply effective-date TDS rule check if configured
    rule = (
        await db.execute(
            select(TaxRuleConfigModel).where(
                TaxRuleConfigModel.company_ref_id == ctx.company_ref_id,
                TaxRuleConfigModel.tax_category == "TDS",
                TaxRuleConfigModel.section_code == req.section_code.upper(),
                TaxRuleConfigModel.is_active == True,
                TaxRuleConfigModel.effective_from <= req.deduction_date,
                or_(TaxRuleConfigModel.effective_to.is_(None), TaxRuleConfigModel.effective_to >= req.deduction_date),
            )
        )
    ).scalars().first()
    if rule and float(req.gross_payment_amount) < float(rule.threshold_amount or 0) and req.tds_deducted_amount is None:
        ded_amt = 0.0
    else:
        ded_amt = _r2(req.tds_deducted_amount if req.tds_deducted_amount is not None else (req.gross_payment_amount * req.tds_rate_percent / 100.0))

    dep_amt = _r2(req.tds_deposited_amount)
    rec_st = "RECONCILED" if (req.challan_deposit_ref_id and abs(ded_amt - dep_amt) <= 0.01) else ("MISMATCH" if dep_amt > ded_amt + 0.01 else "PENDING")

    row = TdsDeductionRegisterModel(
        tenant_ref_id=ctx.tenant_ref_id,
        company_ref_id=ctx.company_ref_id,
        domain_scope=ctx.domain_scope,
        source_table=req.source_table,
        source_txn_ref=req.source_txn_ref,
        service_code=_normalize_service_code(req.service_code),
        vendor_code=req.vendor_code,
        vendor_name=req.vendor_name,
        vendor_pan=req.vendor_pan,
        section_code=req.section_code.upper(),
        gross_payment_amount=_r2(req.gross_payment_amount),
        tds_rate_percent=float(req.tds_rate_percent),
        tds_deducted_amount=ded_amt,
        tds_deposited_amount=dep_amt,
        challan_deposit_ref_id=req.challan_deposit_ref_id,
        deduction_date=req.deduction_date,
        financial_year=fy,
        quarter=qtr,
        reconciliation_status=rec_st,
        remarks=req.remarks,
        created_by=ctx.email,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"code": 200, "success": True, "register_ref_id": row.tds_deduction_register_ref_id, "tds_deducted_amount": ded_amt}


@router.get("/other-taxes", summary="Independent Other Statutory Tax Reports (Professional Tax, etc.)")
async def get_other_taxes(
    financial_year: Optional[str] = Query(None),
    tax_category: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    data = await AuditComplianceService.get_other_tax_reports(
        db, ctx.company_ref_id, financial_year=financial_year, tax_category=tax_category
    )
    return {"code": 200, "success": True, **data}


class OtherTaxCreateRequest(BaseModel):
    tax_category: str = Field(..., min_length=2, max_length=60)
    tax_type: str = Field(..., min_length=2, max_length=120)
    applicability_status: str = Field("APPLICABLE", pattern="^(APPLICABLE|EXEMPT|NOT_APPLICABLE)$")
    state_code: Optional[str] = None
    financial_year: str
    tax_period: str
    taxable_base: float = 0.0
    tax_rate_percent: float = 0.0
    tax_amount: Optional[float] = None
    paid_amount: float = 0.0
    challan_reference: Optional[str] = None
    payment_status: str = Field("PENDING", pattern="^(PAID|PARTIAL|PENDING|NOT_AVAILABLE)$")
    filing_status: str = Field("PENDING", pattern="^(FILED|PENDING|NOT_AVAILABLE)$")
    notes: Optional[str] = None


@router.post("/other-taxes", summary="Record Other Statutory Tax Obligation (Admin Only)")
async def create_other_tax(
    req: OtherTaxCreateRequest,
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    await _ensure_period_not_locked(db, ctx.company_ref_id, req.financial_year, req.tax_period, "OTHER_TAX")
    amt = 0.0 if req.applicability_status != "APPLICABLE" else _r2(
        req.tax_amount if req.tax_amount is not None else (req.taxable_base * req.tax_rate_percent / 100.0)
    )
    row = OtherTaxObligationModel(
        tenant_ref_id=ctx.tenant_ref_id,
        company_ref_id=ctx.company_ref_id,
        domain_scope=ctx.domain_scope,
        tax_category=req.tax_category.upper(),
        tax_type=req.tax_type,
        applicability_status=req.applicability_status,
        state_code=req.state_code,
        financial_year=req.financial_year,
        tax_period=req.tax_period,
        taxable_base=_r2(req.taxable_base),
        tax_rate_percent=float(req.tax_rate_percent),
        tax_amount=amt,
        paid_amount=_r2(req.paid_amount),
        challan_reference=req.challan_reference,
        payment_status=req.payment_status,
        filing_status=req.filing_status,
        reconciliation_status="RECONCILED" if (req.payment_status == "PAID" and req.filing_status == "FILED" and abs(amt - req.paid_amount) <= 0.01) else "PENDING",
        notes=req.notes,
        created_by=ctx.email,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"code": 200, "success": True, "obligation_ref_id": row.other_tax_obligations_ref_id}


class TaxRuleCreateRequest(BaseModel):
    tax_category: str = Field(..., pattern="^(GST|TDS|OTHER_TAX)$")
    tax_code: str
    tax_name: str
    service_code: str = "ALL"
    section_code: Optional[str] = None
    sac_hsn_code: Optional[str] = None
    rate_percent: float = 0.0
    cgst_percent: float = 0.0
    sgst_percent: float = 0.0
    igst_percent: float = 0.0
    cess_percent: float = 0.0
    threshold_amount: float = 0.0
    applies_to: str = "SERVICE_CHARGE"
    applicability_notes: Optional[str] = None
    effective_from: date
    effective_to: Optional[date] = None


@router.get("/tax-rules", summary="List Effective-Date Statutory Tax Rules")
async def list_tax_rules(
    tax_category: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(TaxRuleConfigModel).where(TaxRuleConfigModel.company_ref_id == ctx.company_ref_id)
    if tax_category and tax_category.upper() != "ALL":
        stmt = stmt.where(TaxRuleConfigModel.tax_category == tax_category.upper())
    rules = (await db.execute(stmt.order_by(desc(TaxRuleConfigModel.effective_from)))).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "rule_ref_id": r.tax_rule_configs_ref_id,
                "tax_category": r.tax_category,
                "tax_code": r.tax_code,
                "tax_name": r.tax_name,
                "service_code": r.service_code,
                "section_code": r.section_code,
                "sac_hsn_code": r.sac_hsn_code,
                "rate_percent": float(r.rate_percent),
                "threshold_amount": float(r.threshold_amount),
                "applies_to": r.applies_to,
                "effective_from": r.effective_from.isoformat(),
                "effective_to": r.effective_to.isoformat() if r.effective_to else None,
                "is_active": r.is_active,
            }
            for r in rules
        ],
    }


@router.post("/tax-rules", summary="Create Effective-Date Tax Rule (Admin Only)")
async def create_tax_rule(
    req: TaxRuleCreateRequest,
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    rule = TaxRuleConfigModel(
        tenant_ref_id=ctx.tenant_ref_id,
        company_ref_id=ctx.company_ref_id,
        tax_category=req.tax_category,
        tax_code=req.tax_code.upper(),
        tax_name=req.tax_name,
        service_code="ALL" if req.service_code.upper() == "ALL" else _normalize_service_code(req.service_code),
        section_code=req.section_code.upper() if req.section_code else None,
        sac_hsn_code=req.sac_hsn_code,
        rate_percent=req.rate_percent,
        cgst_percent=req.cgst_percent,
        sgst_percent=req.sgst_percent,
        igst_percent=req.igst_percent,
        cess_percent=req.cess_percent,
        threshold_amount=_r2(req.threshold_amount),
        applies_to=req.applies_to,
        applicability_notes=req.applicability_notes,
        effective_from=req.effective_from,
        effective_to=req.effective_to,
        is_active=True,
        created_by=ctx.email,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)
    return {"code": 200, "success": True, "rule_ref_id": rule.tax_rule_configs_ref_id}


# ==============================================================================
# RECONCILIATION, DISCREPANCIES, OBSERVATIONS (MAKER-CHECKER), EVIDENCE
# ==============================================================================


class VerifyReconciliationRequest(BaseModel):
    audit_category: str = Field("GST", pattern="^(GST|TDS|OTHER_TAX|TRANSACTION)$")
    service_code: str
    source_table: str
    source_txn_ref: str
    invoice_number: Optional[str] = None
    vendor_code: Optional[str] = None
    expected_amount: float = 0.0
    recorded_amount: float = 0.0
    reconciliation_status: Optional[str] = Field(None, pattern="^(RECONCILED|PENDING|MISMATCH)$")
    verification_notes: Optional[str] = None


@router.get("/reconciliation/transactions", summary="Transaction Verification & Discrepancy Register")
async def list_reconciliation_transactions(
    service_code: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="reconciliation_status"),
    financial_year: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    extracted = await AuditComplianceService.fetch_all_service_transactions(
        db,
        ctx.company_ref_id,
        service_code=service_code,
        financial_year=financial_year,
        allowed_services=ctx.service_scope,
    )
    items = extracted["rows"]
    if status_filter and status_filter.upper() != "ALL":
        items = [r for r in items if r["reconciliation_status"] == status_filter.upper()]

    discrepancies = (
        await db.execute(
            select(AuditReconciliationItemModel)
            .where(AuditReconciliationItemModel.company_ref_id == ctx.company_ref_id)
            .order_by(desc(AuditReconciliationItemModel.updated_at))
        )
    ).scalars().all()

    return {
        "code": 200,
        "success": True,
        "company": extracted["company"],
        "financial_year": extracted["financial_year"],
        "items": items[:250],
        "discrepancy_register": [
            {
                "recon_ref_id": d.audit_reconciliation_items_ref_id,
                "audit_category": d.audit_category,
                "service_code": d.service_code,
                "source_table": d.source_table,
                "source_txn_ref": d.source_txn_ref,
                "expected_amount": _r2(d.expected_amount),
                "recorded_amount": _r2(d.recorded_amount),
                "variance_amount": _r2(d.variance_amount),
                "reconciliation_status": d.reconciliation_status,
                "verification_notes": d.verification_notes,
                "verified_by_email": d.verified_by_email,
                "verified_at": d.verified_at.isoformat() if d.verified_at else None,
            }
            for d in discrepancies
        ],
    }


@router.post("/reconciliation/verify", summary="Verify Transaction or Log Discrepancy (Read-Only Source)")
async def verify_reconciliation_item(
    req: VerifyReconciliationRequest,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    ctx.require_perm("can_verify_reconciliation")
    svc = _normalize_service_code(req.service_code)
    variance = _r2(req.recorded_amount - req.expected_amount)
    st_val = req.reconciliation_status or ("RECONCILED" if abs(variance) <= 0.01 else "MISMATCH")

    existing = (
        await db.execute(
            select(AuditReconciliationItemModel).where(
                AuditReconciliationItemModel.company_ref_id == ctx.company_ref_id,
                AuditReconciliationItemModel.service_code == svc,
                AuditReconciliationItemModel.source_txn_ref == req.source_txn_ref,
            )
        )
    ).scalars().first()
    if existing:
        existing.expected_amount = _r2(req.expected_amount)
        existing.recorded_amount = _r2(req.recorded_amount)
        existing.variance_amount = variance
        existing.reconciliation_status = st_val
        existing.verification_notes = req.verification_notes
        existing.verified_by_user_id = ctx.user_id
        existing.verified_by_email = ctx.email
        existing.verified_at = datetime.now(timezone.utc)
        item = existing
    else:
        item = AuditReconciliationItemModel(
            tenant_ref_id=ctx.tenant_ref_id,
            company_ref_id=ctx.company_ref_id,
            domain_scope=ctx.domain_scope,
            audit_category=req.audit_category,
            service_code=svc,
            source_table=req.source_table,
            source_txn_ref=req.source_txn_ref,
            invoice_number=req.invoice_number,
            vendor_code=req.vendor_code,
            expected_amount=_r2(req.expected_amount),
            recorded_amount=_r2(req.recorded_amount),
            variance_amount=variance,
            reconciliation_status=st_val,
            verification_notes=req.verification_notes,
            verified_by_user_id=ctx.user_id,
            verified_by_email=ctx.email,
            verified_at=datetime.now(timezone.utc),
        )
        db.add(item)
    await db.commit()
    await db.refresh(item)
    await AuditComplianceService.log_activity(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        actor_role=ctx.role,
        action="TRANSACTION_VERIFIED",
        resource_type="RECONCILIATION_ITEM",
        resource_ref=req.source_txn_ref,
        details={"status": st_val, "variance": variance},
    )
    return {
        "code": 200,
        "success": True,
        "recon_ref_id": item.audit_reconciliation_items_ref_id,
        "reconciliation_status": item.reconciliation_status,
        "variance_amount": variance,
    }


class ObservationCreateRequest(BaseModel):
    severity: str = Field(..., pattern="^(CRITICAL|HIGH|MEDIUM|LOW)$")
    category: str = Field("GENERAL", pattern="^(GST|TDS|OTHER_TAX|RECONCILIATION|GENERAL)$")
    service_code: Optional[str] = None
    source_table: Optional[str] = None
    source_txn_ref: Optional[str] = None
    tax_report_ref: Optional[str] = None
    title: str = Field(..., min_length=3, max_length=255)
    finding_details: str = Field(..., min_length=5)
    recommended_action: Optional[str] = None
    discrepancy_amount: float = 0.0


class ObservationReviewRequest(BaseModel):
    action: str = Field(..., pattern="^(IN_REVIEW|SUBMIT_FOR_REVIEW|APPROVE|RESOLVED|CLOSE|CLOSED|REJECT|REJECTED|REOPEN)$")
    review_notes: str = Field(..., min_length=3)


@router.get("/observations", summary="List Company Audit Observations")
async def list_observations(
    status_filter: Optional[str] = Query(None, alias="status"),
    severity: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditObservationModel).where(AuditObservationModel.company_ref_id == ctx.company_ref_id)
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(AuditObservationModel.status == status_filter.upper())
    if severity and severity.upper() != "ALL":
        stmt = stmt.where(AuditObservationModel.severity == severity.upper())
    rows = (await db.execute(stmt.order_by(desc(AuditObservationModel.created_at)))).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "observation_ref_id": o.audit_observations_ref_id,
                "public_id": str(o.public_id),
                "observation_code": o.observation_code,
                "severity": o.severity,
                "category": o.category,
                "service_code": o.service_code,
                "source_table": o.source_table,
                "source_txn_ref": o.source_txn_ref,
                "tax_report_ref": o.tax_report_ref,
                "title": o.title,
                "finding_details": o.finding_details,
                "recommended_action": o.recommended_action,
                "discrepancy_amount": _r2(o.discrepancy_amount),
                "status": o.status,
                "created_by_user_id": o.created_by_user_id,
                "created_by_email": o.created_by_email,
                "reviewed_by_email": o.reviewed_by_email,
                "reviewed_at": o.reviewed_at.isoformat() if o.reviewed_at else None,
                "review_notes": o.review_notes,
                "created_at": o.created_at.isoformat() if o.created_at else None,
            }
            for o in rows
        ],
    }


@router.post("/observations", summary="Create Audit Observation")
async def create_observation(
    req: ObservationCreateRequest,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    ctx.require_perm("can_create_observations")
    obs = await AuditComplianceService.create_observation(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        domain_scope=ctx.domain_scope,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        payload=req.model_dump(),
    )
    await AuditComplianceService.log_activity(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        actor_role=ctx.role,
        action="OBSERVATION_CREATED",
        resource_type="AUDIT_OBSERVATION",
        resource_ref=obs.observation_code,
        details={"severity": obs.severity, "title": obs.title},
    )
    return {
        "code": 200,
        "success": True,
        "observation_ref_id": obs.audit_observations_ref_id,
        "observation_code": obs.observation_code,
        "status": obs.status,
    }


@router.post("/observations/{observation_ref_id}/review", summary="Maker-Checker Review / Status Transition")
async def review_observation(
    observation_ref_id: int,
    req: ObservationReviewRequest,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    obs = await AuditComplianceService.review_observation(
        db,
        observation_ref_id=observation_ref_id,
        company_ref_id=ctx.company_ref_id,
        reviewer_user_id=ctx.user_id,
        reviewer_email=ctx.email,
        action=req.action,
        review_notes=req.review_notes,
    )
    await AuditComplianceService.log_activity(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        actor_role=ctx.role,
        action=f"OBSERVATION_{req.action}",
        resource_type="AUDIT_OBSERVATION",
        resource_ref=obs.observation_code,
    )
    return {
        "code": 200,
        "success": True,
        "observation_ref_id": obs.audit_observations_ref_id,
        "status": obs.status,
        "reviewed_by_email": obs.reviewed_by_email,
    }


@router.get("/observations/{observation_ref_id}/history", summary="Immutable Observation Modification History")
async def get_observation_history(
    observation_ref_id: int,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AuditObservationHistoryModel)
            .where(
                AuditObservationHistoryModel.observation_ref_id == observation_ref_id,
                AuditObservationHistoryModel.company_ref_id == ctx.company_ref_id,
            )
            .order_by(AuditObservationHistoryModel.created_at.asc())
        )
    ).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "history_ref_id": h.audit_observation_history_ref_id,
                "action": h.action,
                "previous_status": h.previous_status,
                "new_status": h.new_status,
                "changes": h.changes_json,
                "actor_email": h.actor_email,
                "comment": h.comment,
                "created_at": h.created_at.isoformat(),
            }
            for h in rows
        ],
    }


@router.get("/evidences", summary="List Supporting Audit Evidences")
async def list_evidences(
    observation_ref_id: Optional[int] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditEvidenceModel).where(AuditEvidenceModel.company_ref_id == ctx.company_ref_id)
    if observation_ref_id is not None:
        stmt = stmt.where(AuditEvidenceModel.observation_ref_id == observation_ref_id)
    rows = (await db.execute(stmt.order_by(desc(AuditEvidenceModel.uploaded_at)))).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "evidence_ref_id": e.audit_evidences_ref_id,
                "evidence_code": e.evidence_code,
                "observation_ref_id": e.observation_ref_id,
                "source_txn_ref": e.source_txn_ref,
                "file_name": e.file_name,
                "mime_type": e.mime_type,
                "file_size_bytes": e.file_size_bytes,
                "sha256_hash": e.sha256_hash,
                "description": e.description,
                "uploaded_by_email": e.uploaded_by_email,
                "uploaded_at": e.uploaded_at.isoformat() if e.uploaded_at else None,
            }
            for e in rows
        ],
    }


@router.post("/evidences", summary="Upload Supporting Audit Evidence")
async def upload_evidence(
    file: UploadFile = File(...),
    observation_ref_id: Optional[int] = Form(None),
    source_txn_ref: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    ctx.require_perm("can_upload_evidence")
    raw_bytes = await file.read()
    ev = await AuditComplianceService.save_evidence_file(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        filename=file.filename or "evidence.pdf",
        mime_type=file.content_type or "application/octet-stream",
        raw_bytes=raw_bytes,
        observation_ref_id=observation_ref_id,
        source_txn_ref=source_txn_ref,
        description=description,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
    )
    await AuditComplianceService.log_activity(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        actor_role=ctx.role,
        action="EVIDENCE_UPLOADED",
        resource_type="AUDIT_EVIDENCE",
        resource_ref=ev.evidence_code,
        details={"file_name": ev.file_name, "sha256_hash": ev.sha256_hash},
    )
    return {
        "code": 200,
        "success": True,
        "evidence_ref_id": ev.audit_evidences_ref_id,
        "evidence_code": ev.evidence_code,
        "sha256_hash": ev.sha256_hash,
    }


@router.get("/evidences/{evidence_code}/download", summary="Download Evidence File")
async def download_evidence(
    evidence_code: str,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    ev = (
        await db.execute(
            select(AuditEvidenceModel).where(
                AuditEvidenceModel.evidence_code == evidence_code,
                AuditEvidenceModel.company_ref_id == ctx.company_ref_id,
            )
        )
    ).scalars().first()
    if not ev or not Path(ev.storage_path).is_file():
        raise HTTPException(status_code=404, detail="Audit evidence file not found.")
    return FileResponse(path=ev.storage_path, media_type=ev.mime_type, filename=ev.file_name)


# ==============================================================================
# PERIOD LOCKS, HISTORICAL SNAPSHOTS, EXPORTS & ACTIVITY LOGS
# ==============================================================================


class PeriodLockRequest(BaseModel):
    financial_year: str
    tax_period: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    module_scope: str = Field("ALL", pattern="^(ALL|GST|TDS|OTHER_TAX)$")
    is_locked: bool = True
    lock_reason: Optional[str] = None


@router.get("/period-locks", summary="List Audit Period Locks")
async def list_period_locks(
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AuditPeriodLockModel)
            .where(AuditPeriodLockModel.company_ref_id == ctx.company_ref_id)
            .order_by(desc(AuditPeriodLockModel.locked_at))
        )
    ).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "lock_ref_id": r.audit_period_locks_ref_id,
                "financial_year": r.financial_year,
                "tax_period": r.tax_period,
                "module_scope": r.module_scope,
                "is_locked": r.is_locked,
                "locked_by_email": r.locked_by_email,
                "locked_at": r.locked_at.isoformat() if r.locked_at else None,
                "lock_reason": r.lock_reason,
            }
            for r in rows
        ],
    }


@router.post("/period-locks", summary="Lock or Unlock Historical Audit Period (Admin Only)")
async def set_period_lock(
    req: PeriodLockRequest,
    ctx: AuditContext = Depends(require_audit_admin),
    db: AsyncSession = Depends(get_db),
):
    existing = (
        await db.execute(
            select(AuditPeriodLockModel).where(
                AuditPeriodLockModel.company_ref_id == ctx.company_ref_id,
                AuditPeriodLockModel.financial_year == req.financial_year,
                AuditPeriodLockModel.tax_period == req.tax_period,
                AuditPeriodLockModel.module_scope == req.module_scope,
            )
        )
    ).scalars().first()
    if existing:
        existing.is_locked = req.is_locked
        existing.lock_reason = req.lock_reason
        if req.is_locked:
            existing.locked_by_email = ctx.email
            existing.locked_at = datetime.now(timezone.utc)
        else:
            existing.unlocked_by_email = ctx.email
            existing.unlocked_at = datetime.now(timezone.utc)
        row = existing
    else:
        row = AuditPeriodLockModel(
            tenant_ref_id=ctx.tenant_ref_id,
            company_ref_id=ctx.company_ref_id,
            financial_year=req.financial_year,
            tax_period=req.tax_period,
            module_scope=req.module_scope,
            is_locked=req.is_locked,
            locked_by_user_id=ctx.user_id,
            locked_by_email=ctx.email,
            lock_reason=req.lock_reason,
        )
        db.add(row)
    await db.commit()
    await db.refresh(row)
    return {"code": 200, "success": True, "lock_ref_id": row.audit_period_locks_ref_id, "is_locked": row.is_locked}


class SnapshotCreateRequest(BaseModel):
    snapshot_type: str = Field("DASHBOARD", pattern="^(DASHBOARD|GST|TDS|OTHER_TAX|RECONCILIATION)$")
    financial_year: Optional[str] = None
    service_code: Optional[str] = None


@router.get("/snapshots", summary="List Immutable Historical Audit Snapshots")
async def list_snapshots(
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AuditSnapshotModel)
            .where(AuditSnapshotModel.company_ref_id == ctx.company_ref_id)
            .order_by(desc(AuditSnapshotModel.created_at))
            .limit(50)
        )
    ).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "snapshot_ref_id": s.audit_snapshots_ref_id,
                "snapshot_code": s.snapshot_code,
                "snapshot_type": s.snapshot_type,
                "reporting_period": s.reporting_period,
                "data_hash": s.data_hash,
                "metrics": s.metrics_json,
                "created_by_email": s.created_by_email,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in rows
        ],
    }


@router.post("/snapshots", summary="Freeze Point-in-Time Historical Audit Snapshot")
async def create_snapshot(
    req: SnapshotCreateRequest,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    if req.snapshot_type == "GST" and req.service_code:
        metrics = await AuditComplianceService.get_gst_service_report(
            db, ctx.company_ref_id, req.service_code, financial_year=req.financial_year
        )
    elif req.snapshot_type == "TDS":
        metrics = await AuditComplianceService.get_tds_reports(db, ctx.company_ref_id, financial_year=req.financial_year)
    elif req.snapshot_type == "OTHER_TAX":
        metrics = await AuditComplianceService.get_other_tax_reports(db, ctx.company_ref_id, financial_year=req.financial_year)
    else:
        metrics = await AuditComplianceService.get_audit_dashboard(
            db, ctx.company_ref_id, financial_year=req.financial_year, allowed_services=ctx.service_scope
        )
    snap = await AuditComplianceService.create_snapshot(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        domain_scope=ctx.domain_scope,
        snapshot_type=req.snapshot_type,
        reporting_period=metrics.get("reporting_period") or metrics.get("financial_year") or "Current",
        filters_json={"financial_year": req.financial_year, "service_code": req.service_code},
        metrics_json=metrics,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
    )
    return {
        "code": 200,
        "success": True,
        "snapshot_ref_id": snap.audit_snapshots_ref_id,
        "snapshot_code": snap.snapshot_code,
        "data_hash": snap.data_hash,
    }


class ExportGenerateRequest(BaseModel):
    report_type: str = Field(..., pattern="^(DASHBOARD|GST_SERVICE|GST_RECONCILIATION|TDS_SUMMARY|OTHER_TAXES|RECONCILIATION_DISCREPANCIES|OBSERVATIONS)$")
    export_format: str = Field("XLSX", pattern="^(XLSX|CSV|PDF)$")
    service_code: Optional[str] = None
    financial_year: Optional[str] = None
    quarter: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    vendor: Optional[str] = None
    gstin: Optional[str] = None


@router.post("/exports/generate", summary="Generate & Log Excel, CSV, or PDF Audit Report")
async def generate_audit_export(
    req: ExportGenerateRequest,
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    ctx.require_perm("can_export")
    comp_meta = await AuditComplianceService.resolve_company_meta(db, ctx.company_ref_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    filters_used = req.model_dump(exclude={"export_format", "report_type"})

    summary_rows: List[tuple] = []
    columns: List[tuple] = []
    rows: List[Dict[str, Any]] = []
    src_refs: List[str] = []
    fy_label = req.financial_year or "Current FY"
    period_label = req.quarter or (f"{req.date_from}..{req.date_to}" if req.date_from or req.date_to else fy_label)

    if req.report_type == "GST_SERVICE":
        svc = _normalize_service_code(req.service_code or "DMT")
        rep = await AuditComplianceService.get_gst_service_report(
            db, ctx.company_ref_id, svc, financial_year=req.financial_year, date_from=req.date_from, date_to=req.date_to, vendor=req.vendor, gstin=req.gstin
        )
        title = f"Service-Wise GST Audit Report — {svc}"
        fy_label = rep["financial_year"]
        period_label = rep["reporting_period"]
        src_refs = rep["source_tables"]
        sm = rep["summary"]
        summary_rows = [
            ("Service", svc),
            ("Gross Value (INR)", sm["gross_transaction_value"]),
            ("Taxable Value (INR)", sm["taxable_value"]),
            ("Exempt Value (INR)", sm["exempt_value"]),
            ("CGST (INR)", sm["cgst"]),
            ("SGST (INR)", sm["sgst"]),
            ("IGST (INR)", sm["igst"]),
            ("Total GST (INR)", sm["total_gst"]),
            ("Reconciliation Status", sm["reconciliation_status"]),
        ]
        columns = [
            ("txn_ref", "Transaction Ref"),
            ("invoice_number", "Invoice No"),
            ("txn_date", "Date"),
            ("status", "Status"),
            ("gross_amount", "Gross (INR)"),
            ("taxable_value", "Taxable (INR)"),
            ("exempt_value", "Exempt (INR)"),
            ("cgst", "CGST (INR)"),
            ("sgst", "SGST (INR)"),
            ("igst", "IGST (INR)"),
            ("total_gst", "Total GST (INR)"),
            ("reconciliation_status", "Recon Status"),
        ]
        rows = rep["items"]
    elif req.report_type == "GST_RECONCILIATION":
        rep = await AuditComplianceService.get_gst_reconciliation(db, ctx.company_ref_id, financial_year=req.financial_year, service_code=req.service_code)
        title = "GST Reconciliation Report (Books vs Returns vs Payments)"
        fy_label = rep["financial_year"]
        src_refs = ["gst_return_filings"]
        summary_rows = [(k.replace("_", " ").title(), v) for k, v in rep["summary"].items()]
        columns = [
            ("tax_period", "Period"),
            ("service_code", "Service"),
            ("return_type", "Return"),
            ("books_taxable_value", "Books Taxable"),
            ("books_output_gst", "Books GST"),
            ("books_itc_eligible", "Eligible ITC"),
            ("net_gst_payable_books", "Net Payable"),
            ("return_output_gst", "Return GST"),
            ("total_tax_paid", "Tax Paid"),
            ("variance_amount", "Variance"),
            ("reconciliation_status", "Recon Status"),
        ]
        rows = rep["items"]
    elif req.report_type == "TDS_SUMMARY":
        rep = await AuditComplianceService.get_tds_reports(db, ctx.company_ref_id, financial_year=req.financial_year, quarter=req.quarter, service_code=req.service_code, vendor=req.vendor)
        title = "TDS Audit & Reconciliation Report"
        fy_label = rep["financial_year"]
        period_label = rep["reporting_period"]
        src_refs = ["tds_deduction_register", "tds_challan_deposits"]
        summary_rows = [(k.replace("_", " ").title(), v) for k, v in rep["summary"].items()]
        columns = [
            ("source_txn_ref", "Reference"),
            ("service_code", "Service"),
            ("vendor_name", "Vendor"),
            ("section_code", "Section"),
            ("gross_payment_amount", "Gross (INR)"),
            ("tds_rate_percent", "Rate %"),
            ("tds_deducted", "TDS Deducted"),
            ("tds_deposited", "TDS Deposited"),
            ("outstanding_tds", "Outstanding"),
            ("challan_reference", "Challan"),
            ("reconciliation_status", "Recon Status"),
        ]
        rows = rep["deduction_register"]
    elif req.report_type == "OTHER_TAXES":
        rep = await AuditComplianceService.get_other_tax_reports(db, ctx.company_ref_id, financial_year=req.financial_year)
        title = "Other Statutory Taxes Liability Report"
        fy_label = rep["financial_year"]
        src_refs = ["other_tax_obligations"]
        summary_rows = [(k.replace("_", " ").title(), v) for k, v in rep["summary"].items()]
        columns = [
            ("tax_category", "Category"),
            ("tax_type", "Tax Type"),
            ("applicability_status", "Applicability"),
            ("tax_period", "Period"),
            ("taxable_base", "Base (INR)"),
            ("tax_rate_percent", "Rate %"),
            ("tax_amount", "Tax (INR)"),
            ("paid_amount", "Paid (INR)"),
            ("outstanding_amount", "Outstanding (INR)"),
            ("reconciliation_status", "Status"),
        ]
        rows = rep["items"]
    elif req.report_type == "OBSERVATIONS":
        obs = (await db.execute(select(AuditObservationModel).where(AuditObservationModel.company_ref_id == ctx.company_ref_id))).scalars().all()
        title = "Audit Exception & Observations Report"
        src_refs = ["audit_observations"]
        columns = [
            ("observation_code", "Code"),
            ("severity", "Severity"),
            ("category", "Category"),
            ("service_code", "Service"),
            ("title", "Title"),
            ("discrepancy_amount", "Amount (INR)"),
            ("status", "Status"),
            ("created_by_email", "Auditor"),
        ]
        rows = [
            {
                "observation_code": o.observation_code,
                "severity": o.severity,
                "category": o.category,
                "service_code": o.service_code or "-",
                "title": o.title,
                "discrepancy_amount": _r2(o.discrepancy_amount),
                "status": o.status,
                "created_by_email": o.created_by_email,
            }
            for o in obs
        ]
    else:
        dash = await AuditComplianceService.get_audit_dashboard(db, ctx.company_ref_id, financial_year=req.financial_year, allowed_services=ctx.service_scope)
        title = "Audit Executive Summary Report"
        fy_label = dash["financial_year"]
        period_label = dash["reporting_period"]
        src_refs = ["service_wise_comparison"]
        summary_rows = [(k.replace("_", " ").title(), v) for k, v in dash["kpis"].items()]
        columns = [
            ("service_code", "Service"),
            ("service_name", "Service Name"),
            ("total_transactions", "Txns"),
            ("gross_transaction_value", "Gross (INR)"),
            ("taxable_value", "Taxable (INR)"),
            ("cgst", "CGST"),
            ("sgst", "SGST"),
            ("igst", "IGST"),
            ("total_gst", "Total GST"),
            ("tds_amount", "TDS"),
            ("reconciliation_status", "Recon Status"),
        ]
        rows = dash["service_wise_comparison"]

    content, sha256, filename, media_type = AuditExportService.generate_export(
        export_format=req.export_format,
        report_title=title,
        report_type=req.report_type,
        metadata={
            "company_ref_id": ctx.company_ref_id,
            "company_name": comp_meta["company_name"],
            "domain": ctx.domain_scope or "DEFAULT",
            "reporting_period": period_label,
            "financial_year": fy_label,
            "generated_at": now_iso,
            "generated_by": ctx.email,
            "filters": filters_used,
            "source_references": src_refs,
        },
        summary_rows=summary_rows,
        columns=columns,
        rows=rows,
    )

    exp_ref = f"EXP-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M')}-{uuid.uuid4().hex[:6].upper()}"
    db.add(
        AuditExportLogModel(
            export_ref=exp_ref,
            tenant_ref_id=ctx.tenant_ref_id,
            company_ref_id=ctx.company_ref_id,
            domain_scope=ctx.domain_scope,
            report_type=req.report_type,
            export_format=req.export_format,
            reporting_period=str(period_label),
            filters_json=filters_used,
            source_references=src_refs,
            row_count=len(rows),
            file_sha256=sha256,
            generated_by_user_id=ctx.user_id,
            generated_by_email=ctx.email,
        )
    )
    await db.commit()

    await AuditComplianceService.log_activity(
        db,
        company_ref_id=ctx.company_ref_id,
        tenant_ref_id=ctx.tenant_ref_id,
        actor_user_id=ctx.user_id,
        actor_email=ctx.email,
        actor_role=ctx.role,
        action="REPORT_EXPORTED",
        resource_type=req.report_type,
        resource_ref=exp_ref,
        details={"format": req.export_format, "row_count": len(rows), "sha256": sha256},
    )

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Audit-Export-Ref": exp_ref,
            "X-Audit-Export-Sha256": sha256,
        },
    )


@router.get("/exports/logs", summary="Export Activity Log")
async def list_export_logs(
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AuditExportLogModel)
            .where(AuditExportLogModel.company_ref_id == ctx.company_ref_id)
            .order_by(desc(AuditExportLogModel.created_at))
            .limit(100)
        )
    ).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "export_ref_id": r.audit_export_logs_ref_id,
                "export_ref": r.export_ref,
                "report_type": r.report_type,
                "export_format": r.export_format,
                "reporting_period": r.reporting_period,
                "row_count": r.row_count,
                "file_sha256": r.file_sha256,
                "generated_by_email": r.generated_by_email,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/activity-logs", summary="Audit Portal Activity Log")
async def list_audit_portal_activity_logs(
    action: Optional[str] = Query(None),
    ctx: AuditContext = Depends(get_audit_portal_context),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditPortalActivityLogModel).where(
        AuditPortalActivityLogModel.company_ref_id == ctx.company_ref_id
    )
    if action and action.upper() != "ALL":
        stmt = stmt.where(AuditPortalActivityLogModel.action == action.upper())
    rows = (await db.execute(stmt.order_by(desc(AuditPortalActivityLogModel.created_at)).limit(150))).scalars().all()
    return {
        "code": 200,
        "success": True,
        "items": [
            {
                "activity_ref_id": a.audit_portal_activity_logs_ref_id,
                "actor_email": a.actor_email,
                "actor_role": a.actor_role,
                "action": a.action,
                "resource_type": a.resource_type,
                "resource_ref": a.resource_ref,
                "details": a.details_json,
                "ip_address": a.ip_address,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in rows
        ],
    }
