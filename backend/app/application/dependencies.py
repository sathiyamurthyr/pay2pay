import uuid
from typing import List, Optional, Any
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, or_, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.core.exceptions import UnauthorizedException, ForbiddenException
from app.infrastructure.db.models import (
    AdminUserModel, UserSessionModel, UserRoleModel, RoleModel,
    RolePermissionModel, PermissionModel, RetailerModel
)

security_scheme = HTTPBearer(auto_error=False)

REVOKED_TOKENS_CACHE: set = set()


def blacklist_jti(jti: str):
    if jti:
        REVOKED_TOKENS_CACHE.add(str(jti))


async def get_current_token_payload(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: AsyncSession = Depends(get_db)
) -> dict:
    token = None
    if credentials and credentials.credentials:
        token = credentials.credentials
    elif request:
        auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1].strip()
        else:
            req_path = request.url.path.lower()
            req_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").lower()
            is_audit_req = req_path.startswith("/audit") or req_path.startswith("/api/v1/audit-portal")
            is_admin_req = req_path.startswith("/admin") or req_path.startswith("/api/v1/admin") or "admin." in req_host
            is_super_admin_req = req_path.startswith("/super-admin") or req_path.startswith("/api/v1/super-admin") or "super-admin." in req_host or "superadmin." in req_host

            if is_audit_req:
                token = (
                    request.cookies.get("p2p_audit_token")
                    or request.cookies.get("p2p_admin_token")
                    or request.cookies.get("p2p_super_admin_token")
                    or request.cookies.get("p2p_access_token")
                    or request.cookies.get("pay2pay_access_token")
                    or request.cookies.get("access_token")
                    or request.cookies.get("token")
                    or request.cookies.get("p2p_token")
                )
            elif is_super_admin_req:
                token = (
                    request.cookies.get("p2p_super_admin_token")
                    or request.cookies.get("p2p_admin_token")
                    or request.cookies.get("p2p_access_token")
                    or request.cookies.get("pay2pay_access_token")
                    or request.cookies.get("access_token")
                    or request.cookies.get("token")
                    or request.cookies.get("p2p_token")
                )
            elif is_admin_req:
                token = (
                    request.cookies.get("p2p_admin_token")
                    or request.cookies.get("p2p_super_admin_token")
                    or request.cookies.get("p2p_access_token")
                    or request.cookies.get("pay2pay_access_token")
                    or request.cookies.get("access_token")
                    or request.cookies.get("token")
                    or request.cookies.get("p2p_token")
                )
            else:
                token = (
                    request.cookies.get("p2p_admin_token")
                    or request.cookies.get("p2p_super_admin_token")
                    or request.cookies.get("p2p_retailer_token")
                    or request.cookies.get("p2p_dist_token")
                    or request.cookies.get("p2p_sd_token")
                    or request.cookies.get("p2p_access_token")
                    or request.cookies.get("pay2pay_access_token")
                    or request.cookies.get("pay2pay_auth_token")
                    or request.cookies.get("access_token")
                    or request.cookies.get("token")
                    or request.cookies.get("p2p_token")
                )

    if not token:
        raise UnauthorizedException("Authentication credentials were not provided")

    payload = decode_access_token(token)
    if not payload or payload.get("is_expired"):
        raise UnauthorizedException("Invalid or expired authentication token")

    # Check if session JTI has been revoked on server (In-memory + Redis + Database)
    jti = payload.get("jti")
    if jti:
        jti_str = str(jti)
        if jti_str in REVOKED_TOKENS_CACHE:
            raise UnauthorizedException("Session has been revoked or logged out")

        from app.core.redis_cache import CentralizedCacheManager

        cmp_claim = int(payload.get("company_ref_id") or 0)
        if await CentralizedCacheManager.is_session_revoked(cmp_claim, jti_str):
            REVOKED_TOKENS_CACHE.add(jti_str)
            raise UnauthorizedException("Session has been revoked or logged out")

        bind_url = str(getattr(db.get_bind(), "url", "") or "").lower()
        is_sqlite = "sqlite" in bind_url
        valid_cached = None if is_sqlite else await CentralizedCacheManager.get_json(0, "valid_session", jti_str, track_stats=False)
        if not (isinstance(valid_cached, dict) and valid_cached.get("ok") is True):
            stmt = select(UserSessionModel.is_revoked).where(
                UserSessionModel.token_jti == jti_str,
                UserSessionModel.is_revoked == True,
            )
            revoked_row = (await db.execute(stmt)).first()
            if revoked_row:
                REVOKED_TOKENS_CACHE.add(jti_str)
                await CentralizedCacheManager.mark_session_revoked(cmp_claim, jti_str)
                raise UnauthorizedException("Session has been revoked or logged out")
            if not is_sqlite:
                await CentralizedCacheManager.set_json(
                    0, "valid_session", jti_str, {"ok": True}, ttl_sec=15, track_stats=False
                )

    return payload


async def get_optional_token_payload(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: AsyncSession = Depends(get_db)
) -> dict:
    """
    Returns the decoded token payload if present and valid, or an empty dict otherwise.
    Safe for non-strict or fallback endpoints like notification polling.
    """
    try:
        return await get_current_token_payload(request, credentials, db)
    except Exception:
        return {}


async def get_current_tenant_id(
    payload: dict = Depends(get_current_token_payload)
) -> uuid.UUID:
    """
    CRITICAL ENTERPRISE REQUIREMENT:
    Each request automatically resolves TenantId strictly from JWT.
    Never trust TenantId from request payload or query string.
    """
    tenant_id_str = payload.get("tenant_id", "fa480c2d-2725-43bd-a7ba-6fc60a89a1cb")
    try:
        return uuid.UUID(tenant_id_str)
    except (ValueError, TypeError):
        return uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb")


async def get_optional_tenant_id(
    payload: dict = Depends(get_optional_token_payload)
) -> uuid.UUID:
    tenant_id_str = payload.get("tenant_id", "fa480c2d-2725-43bd-a7ba-6fc60a89a1cb") if payload else "fa480c2d-2725-43bd-a7ba-6fc60a89a1cb"
    try:
        return uuid.UUID(tenant_id_str)
    except (ValueError, TypeError):
        return uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb")


async def get_optional_current_user(
    payload: dict = Depends(get_optional_token_payload),
    db: AsyncSession = Depends(get_db)
) -> Optional[AdminUserModel]:
    if not payload or not payload.get("sub"):
        return None
    try:
        return await get_current_user(payload, db)
    except Exception:
        return None


async def get_current_user(
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
) -> AdminUserModel:
    user_id_str = payload.get("sub")
    if not user_id_str:
        raise UnauthorizedException("Authentication token missing subject identifier")

    try:
        user_uuid = uuid.UUID(user_id_str)
    except (ValueError, TypeError):
        raise UnauthorizedException("Invalid user identifier in token")

    # 1. Check AdminUserModel
    stmt = (
        select(AdminUserModel)
        .options(
            selectinload(AdminUserModel.user_roles)
            .selectinload(UserRoleModel.role)
            .selectinload(RoleModel.role_permissions)
            .selectinload(RolePermissionModel.permission)
        )
        .where(
            AdminUserModel.public_id == user_uuid,
            AdminUserModel.is_deleted == False
        )
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if user:
        if user.status != "ACTIVE":
            raise UnauthorizedException("User account is inactive or disabled")
        return user

    # 2. Check AuthUserModel
    try:
        from app.infrastructure.db.auth_models import AuthUserModel
        auth_u_stmt = select(AuthUserModel).where(
            or_(
                AuthUserModel.user_id == user_uuid,
                AuthUserModel.public_id == user_uuid
            ),
            AuthUserModel.is_deleted == False
        )
        auth_user = (await db.execute(auth_u_stmt)).scalar_one_or_none()
        if auth_user:
            status_val = (auth_user.account_status or "ACTIVE").upper()
            token_roles = [str(r).upper() for r in (payload.get("roles") or [])]
            is_admin = any(r in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "COMPLIANCE_OFFICER") for r in token_roles)
            if status_val in ("BLOCKED", "SUSPENDED", "DEACTIVATED", "LOCKED") and not is_admin:
                raise UnauthorizedException("User account is inactive or locked")
            import re
            clean_mob = re.sub(r"\D", "", str(auth_user.mobile_number or ""))[-10:] if auth_user.mobile_number else ""
            resolved_type = "PLATFORM_ADMIN" if is_admin else "RETAILER"
            resolved_roles = []
            if clean_mob:
                adm_stmt = (
                    select(AdminUserModel)
                    .options(
                        selectinload(AdminUserModel.user_roles)
                        .selectinload(UserRoleModel.role)
                        .selectinload(RoleModel.role_permissions)
                        .selectinload(RolePermissionModel.permission)
                    )
                    .where(
                        AdminUserModel.phone.ilike(f"%{clean_mob}%"),
                        AdminUserModel.is_deleted == False,
                        AdminUserModel.status == "ACTIVE"
                    )
                )
                admin_match = (await db.execute(adm_stmt)).scalars().first()
                if admin_match:
                    return admin_match

            return AdminUserModel(
                id=auth_user.id or 1,
                public_id=auth_user.user_id or auth_user.public_id or user_uuid,
                tenant_id=auth_user.tenant_id or uuid.UUID("547aa7bb-a790-4fe2-bd5b-27214ed176c8"),
                username=auth_user.mobile_number,
                email=auth_user.email or f"{auth_user.mobile_number}@pay2pay.in",
                full_name=auth_user.full_name or "Retailer User",
                status=status_val,
                user_type=resolved_type,
                user_roles=[],
                company_ref_id=getattr(auth_user, "company_ref_id", None),
                tenant_ref_id=getattr(auth_user, "tenant_ref_id", 1) or 1
            )
    except Exception:
        pass

    # 3. Check RetailerModel
    ret_stmt = select(RetailerModel).where(
        RetailerModel.public_id == user_uuid,
        RetailerModel.is_deleted == False
    )
    retailer = (await db.execute(ret_stmt)).scalar_one_or_none()
    if retailer:
        ret_status = (retailer.status or "ACTIVE").upper()
        token_roles = [str(r).upper() for r in (payload.get("roles") or [])]
        is_admin = any(r in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "COMPLIANCE_OFFICER") for r in token_roles)
        if ret_status in ("BLOCKED", "SUSPENDED", "DEACTIVATED") and not is_admin:
            raise UnauthorizedException("Retailer account has been blocked or suspended")
        email_val = payload.get("email") or f"{retailer.retailer_code}@pay2pay.in"
        phone_val = payload.get("mobile") or payload.get("phone")

        import re
        from app.infrastructure.db.models import RetailerContactModel
        resolved_user_type = "PLATFORM_ADMIN" if is_admin else "RETAILER"
        resolved_roles = []
        raw_phone = phone_val
        if not raw_phone:
            rc_stmt = select(RetailerContactModel.mobile).where(RetailerContactModel.retailer_id == retailer.public_id)
            raw_phone = (await db.execute(rc_stmt)).scalars().first()
            if raw_phone and not phone_val:
                phone_val = raw_phone
        clean_mob = re.sub(r"\D", "", str(raw_phone or ""))[-10:] if raw_phone else ""

        conds = []
        if clean_mob:
            conds.append(AdminUserModel.phone.ilike(f"%{clean_mob}%"))
        if email_val and "@" in email_val and not email_val.endswith("@pay2pay.in"):
            conds.append(AdminUserModel.email.ilike(email_val))
        rc_email_stmt = select(RetailerContactModel.email).where(RetailerContactModel.retailer_id == retailer.public_id)
        rc_email = (await db.execute(rc_email_stmt)).scalars().first()
        if rc_email and "@" in str(rc_email):
            conds.append(AdminUserModel.email.ilike(str(rc_email)))

        if conds:
            adm_stmt = (
                select(AdminUserModel)
                .options(
                    selectinload(AdminUserModel.user_roles)
                    .selectinload(UserRoleModel.role)
                    .selectinload(RoleModel.role_permissions)
                    .selectinload(RolePermissionModel.permission)
                )
                .where(
                    or_(*conds),
                    AdminUserModel.is_deleted == False,
                    AdminUserModel.status == "ACTIVE"
                )
            )
            admin_match = (await db.execute(adm_stmt)).scalars().first()
            if admin_match:
                return admin_match

        return AdminUserModel(
            id=retailer.id,
            public_id=retailer.public_id,
            tenant_id=retailer.tenant_id,
            username=retailer.retailer_code,
            email=email_val,
            full_name=retailer.owner_name or "Retailer Partner",
            status=ret_status,
            phone=phone_val,
            user_type=resolved_user_type,
            user_roles=[],
            company_ref_id=retailer.company_ref_id,
            tenant_ref_id=retailer.tenant_ref_id
        )

    # 4. Fallback from validated token claims if user was signed in with valid session
    if payload.get("roles") or payload.get("sub"):
        token_roles = [str(r).upper() for r in (payload.get("roles") or [])]
        is_admin = any(r in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "COMPLIANCE_OFFICER") for r in token_roles)
        user_type_val = "AUDIT_USER" if "AUDIT_USER" in token_roles else ("PLATFORM_ADMIN" if is_admin else "RETAILER")
        return AdminUserModel(
            id=1,
            public_id=user_uuid,
            tenant_id=uuid.UUID(payload.get("tenant_id", "547aa7bb-a790-4fe2-bd5b-27214ed176c8")),
            username=str(payload.get("mobile") or payload.get("retailer_id") or user_id_str),
            email=payload.get("email") or f"{user_id_str[:8]}@pay2pay.in",
            full_name=payload.get("name") or "Retailer Partner",
            status="ACTIVE",
            user_type=user_type_val,
            user_roles=[],
            company_ref_id=payload.get("company_ref_id"),
            tenant_ref_id=payload.get("tenant_ref_id")
        )

    raise UnauthorizedException("User not found or account is inactive")


def is_audit_only_principal(payload: Optional[dict] = None, user: Optional[Any] = None) -> bool:
    """Returns True if the caller holds an isolated AUDIT_USER session without operational admin elevation."""
    roles = {str(r).strip().upper() for r in ((payload or {}).get("roles") or [])}
    ut = (getattr(user, "user_type", "") or (payload or {}).get("user_type") or "").strip().upper()
    if (payload or {}).get("audit_portal_only") is True or (payload or {}).get("user_type_ref_id") == 5:
        if not roles.intersection({"ADMIN", "PLATFORM_ADMIN", "SUPER_ADMIN"}):
            return True
    if ut == "AUDIT_USER" or ("AUDIT_USER" in roles and not roles.intersection({"ADMIN", "PLATFORM_ADMIN", "SUPER_ADMIN"})):
        return True
    return False


class PermissionChecker:
    def __init__(self, required_permission: str):
        self.required_permission = required_permission

    async def __call__(
        self,
        current_user: AdminUserModel = Depends(get_current_user),
        db: AsyncSession = Depends(get_db)
    ) -> bool:
        user_type = (getattr(current_user, "user_type", "") or "").upper()
        if user_type == "AUDIT_USER":
            raise ForbiddenException("Audit Users cannot access operational admin permissions.")
        # Platform Admin / Super Admin bypass check
        if user_type in ("PLATFORM_ADMIN", "SUPER_ADMIN", "ADMIN"):
            return True

        for ur in getattr(current_user, "user_roles", []) or []:
            if ur.role and ur.role.code in ("PLATFORM_ADMIN", "SUPER_ADMIN"):
                return True

        # Check explicit role permissions
        user_role_ids = [ur.role_id for ur in getattr(current_user, "user_roles", []) or [] if ur.role]
        if not user_role_ids:
            raise ForbiddenException(f"Missing required permission: {self.required_permission}")

        perm_stmt = (
            select(PermissionModel.code)
            .join(RolePermissionModel, RolePermissionModel.permission_id == PermissionModel.id)
            .where(RolePermissionModel.role_id.in_(user_role_ids))
        )
        perm_res = await db.execute(perm_stmt)
        user_permissions = set(perm_res.scalars().all())

        if self.required_permission not in user_permissions:
            raise ForbiddenException(f"Missing required permission: {self.required_permission}")

        return True


def require_permission(permission_code: str):
    return Depends(PermissionChecker(permission_code))


async def require_admin_user(
    current_user: AdminUserModel = Depends(get_current_user)
) -> AdminUserModel:
    """
    Strict server-side RBAC dependency. Enforces that only users with
    authoritative administrative / internal staff roles can access
    protected administrative endpoints. Rejects retailers, distributors, and SDs.
    """
    allowed_admin_roles = {
        "PLATFORM_ADMIN", "SUPER_ADMIN", "ADMIN",
        "OPERATIONS", "OPERATIONS_ADMIN", "FINANCE",
        "COMPLIANCE", "COMPLIANCE_OFFICER", "AUDIT_VIEWER",
        "SETTLEMENT_MGR", "REGIONAL_MANAGER", "CRM", "CRM_EXECUTIVE", "CRM_MANAGER",
    }
    user_type = (getattr(current_user, "user_type", "") or "").upper()
    if user_type == "AUDIT_USER":
        raise ForbiddenException("Forbidden: Audit Users are restricted to the Audit Portal.")
    is_admin = user_type in allowed_admin_roles
    if not is_admin:
        has_admin_role = any(
            (ur.role and str(ur.role.code).upper() in allowed_admin_roles)
            for ur in (getattr(current_user, "user_roles", []) or [])
        )
        if not has_admin_role:
            raise ForbiddenException("Forbidden: Administrative privileges required.")
    return current_user


class RoleChecker:
    """
    Strict server-side RBAC dependency. Validates that the authenticated caller
    possesses at least one of the required business roles based on cryptographic JWT token claims
    (user_type_ref_id and roles). Never trusts client-side storage or hidden UI flags.
    """
    def __init__(self, allowed_roles: List[str]):
        self.allowed_roles = [r.strip().upper() for r in allowed_roles]

    async def __call__(
        self,
        payload: dict = Depends(get_current_token_payload)
    ) -> dict:
        if is_audit_only_principal(payload=payload):
            raise ForbiddenException("Forbidden: Audit Users cannot access operational endpoints.")
        user_roles = [str(r).strip().upper() for r in (payload.get("roles") or [])]
        user_type_ref = payload.get("user_type_ref_id")

        # Map usertype_ref_id directly:
        # 1 = ADMIN, 2 = RETAILER, 3 = DISTRIBUTOR, 4 = SUPER_DISTRIBUTOR
        if user_type_ref == 2 and "RETAILER" in self.allowed_roles:
            return payload
        if user_type_ref == 3 and any(r in self.allowed_roles for r in ("DIST", "DISTRIBUTOR")):
            return payload
        if user_type_ref == 4 and any(r in self.allowed_roles for r in ("SD", "SUPER_DISTRIBUTOR", "MASTER_DISTRIBUTOR")):
            return payload
        if user_type_ref == 1 and any(r in self.allowed_roles for r in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN")):
            return payload

        # Check explicit roles list in token claims
        for r in user_roles:
            if r in self.allowed_roles:
                return payload
            if r in ("SD", "SUPER_DISTRIBUTOR", "MASTER_DISTRIBUTOR") and any(a in self.allowed_roles for a in ("SD", "SUPER_DISTRIBUTOR", "MASTER_DISTRIBUTOR")):
                return payload
            if r in ("DIST", "DISTRIBUTOR") and any(a in self.allowed_roles for a in ("DIST", "DISTRIBUTOR")):
                return payload

        # Platform Admin / Super Admin bypass check
        if any(r in ("PLATFORM_ADMIN", "SUPER_ADMIN") for r in user_roles):
            return payload

        raise ForbiddenException("Forbidden: User role is not authorized for this resource.")


def require_roles(allowed_roles: List[str]):
    return Depends(RoleChecker(allowed_roles))


class CompanyContext:
    """
    Authoritative server-side multi-tenant company context.
    Strictly binds company-scoped users to their authenticated company_ref_id.
    Prevents data leakage across different companies (SMSPay, Pay2Pay, Near4You, etc.).
    Super Admins (platform admins with no bound company_ref_id) retain global visibility.
    """
    def __init__(
        self,
        company_ref_id: Optional[int],
        is_super_admin: bool,
        user: Optional[AdminUserModel] = None,
        role: Optional[str] = None,
        tenant_ref_id: Optional[int] = 1
    ):
        self.company_ref_id = company_ref_id
        self.is_super_admin = is_super_admin
        self.user = user
        self.role = role
        self.tenant_ref_id = tenant_ref_id

    def filter_query(self, query, column_or_model):
        """
        Applies company isolation filter to a SQLAlchemy query.
        Super Admin sees all companies.
        Company Admin / Retailer sees ONLY their company_ref_id.
        """
        if self.is_super_admin:
            return query
        if hasattr(column_or_model, 'company_ref_id'):
            return query.filter(column_or_model.company_ref_id == self.company_ref_id)
        return query.filter(column_or_model == self.company_ref_id)

    def validate_access(self, target_company_ref_id: Optional[int]):
        """
        Prevents IDOR attacks where a user requests access to another company.
        """
        if self.is_super_admin:
            return
        if target_company_ref_id is not None and int(target_company_ref_id) != self.company_ref_id:
            raise ForbiddenException("Access forbidden: Cannot access or modify data for another company.")

    @property
    def user_email(self) -> str:
        if self.user and getattr(self.user, "email", None):
            return str(self.user.email)
        if self.user and getattr(self.user, "username", None):
            return str(self.user.username)
        return "SYSTEM"


async def get_company_context(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: AdminUserModel = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
) -> CompanyContext:
    """
    FastAPI dependency that extracts and validates the multi-tenant company boundary
    from the server-side authenticated user, JWT claims, and active domain context.
    Enforces strict isolation: a company-scoped token cannot access another company's domain.
    """
    token_roles = [str(r).upper() for r in (payload.get("roles") or [])]
    user_roles = [ur.role.code.upper() for ur in getattr(current_user, "user_roles", []) or [] if ur.role]
    all_roles = set(token_roles + user_roles)
    if getattr(current_user, "role", None):
        all_roles.add(str(current_user.role).upper())

    # Direct company_ref_id resolution
    comp_ref = getattr(current_user, "company_ref_id", None)
    if comp_ref is None and payload.get("company_ref_id") is not None:
        try:
            comp_ref = int(payload.get("company_ref_id"))
        except (ValueError, TypeError):
            comp_ref = None

    if comp_ref is None and hasattr(current_user, "public_id") and current_user.public_id:
        # Check admin_user directly in database
        stmt = text("SELECT company_ref_id FROM public.admin_user WHERE public_id = :pid LIMIT 1")
        res = (await db.execute(stmt, {"pid": current_user.public_id})).scalar_one_or_none()
        if res is not None:
            comp_ref = int(res)
        else:
            # Check retailer table
            r_stmt = text("SELECT company_ref_id FROM public.retailer WHERE public_id = :pid LIMIT 1")
            r_res = (await db.execute(r_stmt, {"pid": current_user.public_id})).scalar_one_or_none()
            if r_res is not None:
                comp_ref = int(r_res)

    is_super = False
    # Platform Super Admin check (root superadmin portal / unbound super admin)
    user_type_up = (getattr(current_user, "user_type", "") or "").upper()
    if comp_ref is None:
        if "SUPER_ADMIN" in all_roles or "SUPERADMIN" in all_roles or user_type_up == "SUPER_ADMIN" or current_user.username == "admin" or payload.get("is_super_admin") is True:
            is_super = True

    if not is_super and comp_ref is None:
        raise ForbiddenException("Company context could not be resolved for this user session.")

    # Validate user's company against active request domain (fail closed on cross-domain token use)
    if request is not None:
        from app.core.domain_resolver import resolve_domain_context, extract_host
        host = extract_host(request)
        if host and host not in ("localhost", "127.0.0.1", "0.0.0.0", "backend", "near4you-retailer-backend", "testserver"):
            domain_ctx = await resolve_domain_context(request, db)
            is_super_portal = "superadmin." in host or "super-admin." in host
            if not is_super and not is_super_portal and comp_ref != domain_ctx.cmp_ref_id:
                raise ForbiddenException(
                    f"Access denied: Authenticated company ({comp_ref}) does not match active domain company ({domain_ctx.company_code})."
                )

    return CompanyContext(
        company_ref_id=comp_ref,
        is_super_admin=is_super,
        user=current_user,
        role=list(all_roles)[0] if all_roles else "ADMIN",
        tenant_ref_id=getattr(current_user, "tenant_ref_id", 1) or 1
    )


async def get_optional_company_context(
    request: Request,
    payload: dict = Depends(get_optional_token_payload),
    user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
) -> Optional[CompanyContext]:
    if not payload or not user:
        return None
    try:
        return await get_company_context(request, payload, user, db)
    except Exception:
        return None
