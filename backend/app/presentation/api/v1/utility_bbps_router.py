"""
Unified Retailer Utility Bill Payments Router (`/bbps/utility`).

Reuses:
- `MenuFavoriteService.resolve_authenticated_identity` for strict server-side
  `company_ref_id`, `user_type_ref_id`, and `user_ref_id` extraction.
- `UtilityBbpsService` backed by the unified `bbps_transactions` schema and
  existing `WalletBalanceAdjustmentService` + `EarthlyPathRechargeClient`.
"""

from __future__ import annotations

import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import (
    REVOKED_TOKENS_CACHE,
    get_current_token_payload,
    security_scheme,
)
from app.application.menu_favorite_service import MenuFavoriteService
from app.application.utility_bbps_service import UtilityBbpsService
from app.core.database import AsyncSessionLocal, get_db
from app.core.domain_resolver import extract_host
from app.core.redis_cache import CentralizedCacheManager
from app.core.security import decode_access_token

router = APIRouter(prefix="/bbps/utility", tags=["Unified Utility Bill Payments (BBPS)"])


async def resolve_utility_identity(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=None
    )
    cmp_ref_id = int(identity.company_ref_id or 0)
    if cmp_ref_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unable to resolve authenticated company context.",
        )

    sub_uuid = uuid.UUID(str(payload.get("sub") or identity.user_public_id))
    user_ref_id = int(identity.retailer_ref_id or identity.user_ref_id or 0)
    user_type_ref_id = int(identity.user_type_ref_id or (1 if identity.is_admin else 2))
    role_upper = str(payload.get("role") or payload.get("user_type") or "").upper()
    roles_upper = [str(r).upper() for r in (payload.get("roles") or [])]
    is_super_admin = bool(identity.is_super_admin) or (
        bool(identity.is_admin)
        and (
            role_upper in ("SUPER_ADMIN", "SUPERADMIN", "PLATFORM_ADMIN", "ROOT_ADMIN")
            or any(r in ("SUPER_ADMIN", "SUPERADMIN", "PLATFORM_ADMIN", "ROOT_ADMIN") for r in roles_upper)
        )
    )

    return {
        "company_ref_id": cmp_ref_id,
        "user_type_ref_id": user_type_ref_id,
        "user_ref_id": user_ref_id,
        "user_uuid": sub_uuid,
        "retailer_code": identity.retailer_code,
        "retailer_name": getattr(identity, "retailer_name", None) or identity.actor_email or identity.retailer_code,
        "actor_email": identity.actor_email or identity.retailer_code or "retailer",
        "is_admin": bool(identity.is_admin),
        "is_super_admin": is_super_admin,
        "domain_host": extract_host(request) or "default",
    }


def _resolve_utility_report_scope(
    caller: Dict[str, Any],
    *,
    portal: Optional[str],
    cmp_ref_id: Optional[int],
    company_ref_id: Optional[int],
    retailer_ref_id: Optional[int],
    all_companies: bool,
) -> tuple[bool, Optional[int], Optional[int]]:
    is_admin_portal = (portal or "").strip().lower() == "admin" and bool(caller.get("is_admin"))
    # Backwards-compat: if admin caller accesses /transactions directly without portal param, treat as admin
    if portal is None and bool(caller.get("is_admin")):
        is_admin_portal = True
    if not is_admin_portal:
        return False, int(caller["company_ref_id"]), int(caller["user_ref_id"])
    requested_cmp = cmp_ref_id if cmp_ref_id is not None else company_ref_id
    if all_companies:
        if not caller.get("is_super_admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-company utility report access denied.",
            )
        return True, None, retailer_ref_id
    caller_cmp = int(caller["company_ref_id"])
    if requested_cmp is not None and int(requested_cmp) != caller_cmp and not caller.get("is_super_admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-company utility report access denied.",
        )
    target_cmp = int(requested_cmp) if requested_cmp is not None else caller_cmp
    return True, target_cmp, retailer_ref_id


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


class UtilityDthPlanFetchIn(BaseModel):
    biller_id: str = Field(..., min_length=1, max_length=60)
    circle_id: str = Field("20", min_length=1, max_length=20)
    force_refresh: bool = False


class UtilityBillFetchIn(BaseModel):
    category_code: str = Field(..., min_length=2, max_length=50)
    biller_id: str = Field(..., min_length=1, max_length=100)
    inputs: Dict[str, Any] = Field(default_factory=dict)


class UtilityPayIn(BaseModel):
    order_id: str = Field(..., min_length=6, max_length=80)
    confirmed_amount: Optional[float] = Field(None, gt=0)
    consumer_mobile_no: Optional[str] = Field(None, max_length=15)
    idempotency_key: Optional[str] = Field(None, max_length=120)
    mpin: Optional[str] = Field(None, min_length=4, max_length=6)


def _extract_bearer_or_cookie_token(request: Request, credentials: Optional[HTTPAuthorizationCredentials]) -> Optional[str]:
    if credentials and credentials.credentials:
        return credentials.credentials
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return auth_header.split(" ", 1)[1].strip()
    return (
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


@router.get("/catalog")
async def get_utility_catalog(
    request: Request,
    response: Response,
    category_code: Optional[str] = Query(None),
    biller_id: Optional[str] = Query(None),
    include_schemas: bool = Query(True),
    include_billers: bool = Query(True),
    include_wallet: bool = Query(True),
    include_mpin: bool = Query(True),
    search: Optional[str] = Query(None),
    page: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1, le=500),
    force_refresh: bool = Query(False),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
):
    """
    Lazy-DB catalog endpoint: when Redis holds verified session, domain context, identity,
    and BBPS directory metadata (and live wallet/MPIN aren't requested), skips PostgreSQL
    pool checkout (`pool_pre_ping`) completely for sub-25ms response times.
    """
    token = _extract_bearer_or_cookie_token(request, credentials)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication credentials were not provided")

    payload = decode_access_token(token)
    if not payload or payload.get("is_expired") or not payload.get("sub"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired authentication token")

    jti = payload.get("jti")
    jti_str = str(jti) if jti else ""
    cmp_claim = int(payload.get("company_ref_id") or 0)
    if jti_str:
        if jti_str in REVOKED_TOKENS_CACHE or await CentralizedCacheManager.is_session_revoked(cmp_claim, jti_str):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked or logged out")

    db_override = request.app.dependency_overrides.get(get_db)
    dom_host = extract_host(request) or "default"
    sub_str = str(payload.get("sub"))

    # Fast path: only attempt zero-DB lookup in production (no get_db override) when wallet & mpin are deferred
    tok_roles = {str(r).upper() for r in (payload.get("roles") or [])}
    if (
        db_override is None
        and not include_wallet
        and not include_mpin
        and not force_refresh
        and "AUDIT_USER" not in tok_roles
        and cmp_claim > 0
    ):
        valid_cached = (
            {"ok": True}
            if not jti_str
            else await CentralizedCacheManager.get_json(0, "valid_session", jti_str, track_stats=False)
        )
        ident_cached = await CentralizedCacheManager.get_json(
            cmp_claim, "ret_ident", sub_str, domain_scope=dom_host, track_stats=False
        )
        if (
            isinstance(valid_cached, dict)
            and valid_cached.get("ok")
            and isinstance(ident_cached, dict)
            and ident_cached.get("is_active") is True
        ):
            # Verify live authorization & domain/role versions match Redis before using cached read-only directory
            try:
                cid_ident = int(ident_cached["company_ref_id"])
                ut_ident = int(ident_cached.get("user_type_ref_id") or 2)
                cur_u_ver = await CentralizedCacheManager.get_namespace_version(cid_ident, "user_auth", scope=sub_str)
                cur_d_ver = await CentralizedCacheManager.get_namespace_version(0, "domain_cfg")
                cur_r_ver = await CentralizedCacheManager.get_namespace_version(0, "role_perm")
                if (
                    ident_cached.get("user_auth_ver") != cur_u_ver
                    or ident_cached.get("domain_ver") != cur_d_ver
                    or ident_cached.get("role_ver") != cur_r_ver
                ):
                    raise ValueError("Authorization version changed")

                ver = await CentralizedCacheManager.get_namespace_version(cid_ident, "bbps_catalog")
                t_cat = (category_code or "").strip().upper() or None
                t_bil = (biller_id or "").strip() or None
                if t_bil:
                    dk = f"v{ver}:d{cur_d_ver}:r{cur_r_ver}:bschema:{t_cat or 'ANY'}:{t_bil}"
                elif not include_billers:
                    dk = f"v{ver}:d{cur_d_ver}:r{cur_r_ver}:cats_only"
                else:
                    dk = f"v{ver}:d{cur_d_ver}:r{cur_r_ver}:dir:{t_cat or 'ALL'}:s{1 if include_schemas else 0}"
                cached_cat = await CentralizedCacheManager.get_json(
                    cid_ident,
                    "bbps_catalog",
                    dk,
                    user_type_ref_id=ut_ident,
                    domain_scope=dom_host,
                    track_stats=False,
                )
                if isinstance(cached_cat, dict) and not cached_cat.get("platform_disabled"):
                    data = await UtilityBbpsService.get_catalog(
                        None,  # Safe: L1/Redis hit with include_wallet=False & include_mpin=False never queries DB
                        company_ref_id=cid_ident,
                        user_ref_id=int(ident_cached["user_ref_id"]),
                        retailer_uuid=uuid.UUID(sub_str),
                        user_type_ref_id=ut_ident,
                        category_code=category_code,
                        biller_id=biller_id,
                        include_schemas=include_schemas,
                        include_billers=include_billers,
                        include_wallet=False,
                        include_mpin=False,
                        search=search,
                        page=page,
                        page_size=page_size,
                        force_refresh=False,
                        domain_scope=dom_host,
                    )
                    response.headers["X-Cache"] = str(data.get("cache_status", "HIT_REDIS"))
                    response.headers["X-DB-Time-Ms"] = "0.0"
                    return {"code": 200, "success": True, **data}
            except PermissionError as exc:
                raise _map_err(exc)
            except Exception:
                pass

    # Fallback / authoritative DB path (handles MISS, include_wallet=True, include_mpin=True, tests, and identity priming)
    async def _run_with_db(db: AsyncSession):
        if jti_str and db_override is None:
            valid_cached = await CentralizedCacheManager.get_json(0, "valid_session", jti_str, track_stats=False)
            if not (isinstance(valid_cached, dict) and valid_cached.get("ok")):
                from sqlalchemy import select as sa_select
                from app.infrastructure.db.models import UserSessionModel
                revoked_row = (
                    await db.execute(
                        sa_select(UserSessionModel.is_revoked).where(
                            UserSessionModel.token_jti == jti_str,
                            UserSessionModel.is_revoked == True,
                        )
                    )
                ).first()
                if revoked_row:
                    REVOKED_TOKENS_CACHE.add(jti_str)
                    await CentralizedCacheManager.mark_session_revoked(cmp_claim, jti_str)
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked or logged out")
                await CentralizedCacheManager.set_json(0, "valid_session", jti_str, {"ok": True}, ttl_sec=15, track_stats=False)
        elif jti_str and db_override is not None:
            from sqlalchemy import select as sa_select
            from app.infrastructure.db.models import UserSessionModel
            revoked_row = (
                await db.execute(
                    sa_select(UserSessionModel.is_revoked).where(
                        UserSessionModel.token_jti == jti_str,
                        UserSessionModel.is_revoked == True,
                    )
                )
            ).first()
            if revoked_row:
                REVOKED_TOKENS_CACHE.add(jti_str)
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked or logged out")

        identity = await MenuFavoriteService.resolve_authenticated_identity(
            db=db, request=request, token_payload=payload, current_user=None
        )
        cmp_ref_id = int(identity.company_ref_id or 0)
        if cmp_ref_id <= 0:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Unable to resolve authenticated company context.",
            )
        user_ref_id = int(identity.retailer_ref_id or identity.user_ref_id or 0)
        ut_ref_id = int(identity.user_type_ref_id or (1 if identity.is_admin else 2))
        user_uuid = uuid.UUID(str(payload.get("sub") or identity.user_public_id))

        if db_override is None and not identity.is_admin:
            cur_u_ver = await CentralizedCacheManager.get_namespace_version(cmp_ref_id, "user_auth", scope=sub_str)
            cur_d_ver = await CentralizedCacheManager.get_namespace_version(0, "domain_cfg")
            cur_r_ver = await CentralizedCacheManager.get_namespace_version(0, "role_perm")
            await CentralizedCacheManager.set_json(
                cmp_claim,
                "ret_ident",
                sub_str,
                {
                    "company_ref_id": cmp_ref_id,
                    "user_type_ref_id": ut_ref_id,
                    "user_ref_id": user_ref_id,
                    "retailer_code": identity.retailer_code,
                    "is_active": True,
                    "user_auth_ver": cur_u_ver,
                    "domain_ver": cur_d_ver,
                    "role_ver": cur_r_ver,
                },
                ttl_sec=15,
                domain_scope=dom_host,
                track_stats=False,
            )

        data = await UtilityBbpsService.get_catalog(
            db,
            company_ref_id=cmp_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=user_uuid,
            user_type_ref_id=ut_ref_id,
            category_code=category_code,
            biller_id=biller_id,
            include_schemas=include_schemas,
            include_billers=include_billers,
            include_wallet=include_wallet,
            include_mpin=include_mpin,
            search=search,
            page=page,
            page_size=page_size,
            force_refresh=force_refresh,
            domain_scope=dom_host,
        )
        response.headers["X-Cache"] = str(data.get("cache_status", "MISS"))
        response.headers["X-DB-Time-Ms"] = str(data.get("db_ms", 0.0))
        return {"code": 200, "success": True, **data}

    try:
        if db_override is not None:
            gen = db_override()
            db_sess = await anext(gen)
            try:
                return await _run_with_db(db_sess)
            finally:
                try:
                    await gen.aclose()
                except Exception:
                    pass
        else:
            async with AsyncSessionLocal() as db_sess:
                try:
                    return await _run_with_db(db_sess)
                except Exception:
                    await db_sess.rollback()
                    raise
    except Exception as exc:
        raise _map_err(exc)


@router.post("/dth/plans")
async def fetch_utility_dth_plans(
    body: UtilityDthPlanFetchIn,
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        data = await UtilityBbpsService.fetch_dth_plans(
            db,
            company_ref_id=caller["company_ref_id"],
            biller_id=body.biller_id,
            circle_id=body.circle_id,
            force_refresh=body.force_refresh,
        )
        return {"code": 200, "success": True, **data}
    except Exception as exc:
        raise _map_err(exc)


@router.post("/fetch-bill")
async def fetch_utility_bill(
    body: UtilityBillFetchIn,
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        bill = await UtilityBbpsService.fetch_bill(
            db,
            company_ref_id=caller["company_ref_id"],
            user_ref_id=caller["user_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_uuid=caller["user_uuid"],
            user_code=caller.get("retailer_code"),
            user_name=caller.get("retailer_name"),
            category_code=body.category_code,
            biller_id=body.biller_id,
            inputs=body.inputs,
        )
        return {"code": 200, "success": True, "bill": bill}
    except Exception as exc:
        raise _map_err(exc)


@router.post("/pay")
async def confirm_and_pay_utility_bill(
    body: UtilityPayIn,
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await UtilityBbpsService.confirm_and_pay(
            db,
            company_ref_id=caller["company_ref_id"],
            user_ref_id=caller["user_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            user_uuid=caller["user_uuid"],
            user_code=caller.get("retailer_code"),
            actor_email=caller["actor_email"],
            order_id=body.order_id,
            confirmed_amount=body.confirmed_amount,
            consumer_mobile_no=body.consumer_mobile_no,
            idempotency_key=body.idempotency_key,
            mpin=body.mpin,
        )
        return {
            "code": 200,
            "success": txn["bbps_status"] not in ("FAILED", "DEBIT_FAILED") and txn["reversal_status"] != "REVERSED",
            "transaction": txn,
        }
    except Exception as exc:
        raise _map_err(exc)


@router.post("/status/{order_id}")
@router.get("/status/{order_id}")
async def check_utility_transaction_status(
    order_id: str,
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await UtilityBbpsService.check_status(
            db,
            company_ref_id=caller["company_ref_id"],
            order_id=order_id,
            user_ref_id=caller["user_ref_id"],
            user_type_ref_id=caller["user_type_ref_id"],
            is_admin=caller["is_admin"],
            actor_email=caller["actor_email"],
        )
        return {"code": 200, "success": True, "transaction": txn}
    except Exception as exc:
        raise _map_err(exc)


@router.get("/transactions")
async def list_utility_transactions(
    category_code: Optional[str] = Query(None),
    biller_id: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    order_id: Optional[str] = Query(None),
    customer_ref: Optional[str] = Query(None),
    bill_number: Optional[str] = Query(None),
    provider_ref: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    portal: Optional[str] = Query(None),
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    company_ref_id: Optional[int] = Query(None, ge=1),
    domain: Optional[str] = Query(None),
    retailer_ref_id: Optional[int] = Query(None, ge=1),
    all_companies: bool = Query(False),
    sort_by: str = Query("created_at"),
    sort_dir: str = Query("desc"),
    page: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=500),
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    is_admin_portal, target_cmp, target_user_ref = _resolve_utility_report_scope(
        caller,
        portal=portal,
        cmp_ref_id=cmp_ref_id,
        company_ref_id=company_ref_id,
        retailer_ref_id=retailer_ref_id,
        all_companies=all_companies,
    )
    eff_from = date_from or from_date
    eff_to = date_to or to_date
    try:
        data = await UtilityBbpsService.list_transactions(
            db,
            company_ref_id=target_cmp,
            user_ref_id=target_user_ref,
            user_type_ref_id=None if is_admin_portal else caller["user_type_ref_id"],
            is_admin=is_admin_portal,
            is_super_admin=bool(caller.get("is_super_admin")),
            caller_cmp_ref_id=int(caller["company_ref_id"]),
            domain_filter=domain if is_admin_portal else None,
            domain_scope=caller.get("domain_host"),
            category_code=category_code,
            biller_id=biller_id,
            status_filter=status_filter,
            order_id=order_id,
            customer_ref=customer_ref,
            bill_number=bill_number,
            provider_ref=provider_ref,
            search=search,
            date_from=eff_from,
            date_to=eff_to,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            limit=limit,
        )
        return {"code": 200, "success": True, **data}
    except Exception as exc:
        raise _map_err(exc)


@router.get("/transactions/{order_id}")
async def get_utility_transaction_detail(
    order_id: str,
    portal: Optional[str] = Query(None),
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    is_admin_portal = bool(caller.get("is_admin")) and (portal is None or portal.strip().lower() == "admin")
    try:
        txn = await UtilityBbpsService.get_transaction_detail(
            db,
            company_ref_id=None if (is_admin_portal and caller.get("is_super_admin")) else caller["company_ref_id"],
            order_id=order_id,
            user_ref_id=None if is_admin_portal else caller["user_ref_id"],
            user_type_ref_id=None if is_admin_portal else caller["user_type_ref_id"],
            is_admin=is_admin_portal,
            is_super_admin=bool(caller.get("is_super_admin")),
            domain_scope=caller.get("domain_host"),
        )
        return {"code": 200, "success": True, "transaction": txn}
    except Exception as exc:
        raise _map_err(exc)


@router.get("/reports/export")
async def export_utility_report(
    fmt: str = Query("csv", pattern=r"^(csv|xlsx)$"),
    category_code: Optional[str] = Query(None),
    biller_id: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    order_id: Optional[str] = Query(None),
    customer_ref: Optional[str] = Query(None),
    bill_number: Optional[str] = Query(None),
    provider_ref: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    portal: Optional[str] = Query(None),
    cmp_ref_id: Optional[int] = Query(None, ge=1),
    company_ref_id: Optional[int] = Query(None, ge=1),
    domain: Optional[str] = Query(None),
    retailer_ref_id: Optional[int] = Query(None, ge=1),
    all_companies: bool = Query(False),
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    is_admin_portal, target_cmp, target_user_ref = _resolve_utility_report_scope(
        caller,
        portal=portal,
        cmp_ref_id=cmp_ref_id,
        company_ref_id=company_ref_id,
        retailer_ref_id=retailer_ref_id,
        all_companies=all_companies,
    )
    eff_from = date_from or from_date
    eff_to = date_to or to_date
    data = await UtilityBbpsService.list_transactions(
        db,
        company_ref_id=target_cmp,
        user_ref_id=target_user_ref,
        user_type_ref_id=None if is_admin_portal else caller["user_type_ref_id"],
        is_admin=is_admin_portal,
        is_super_admin=bool(caller.get("is_super_admin")),
        caller_cmp_ref_id=int(caller["company_ref_id"]),
        domain_filter=domain if is_admin_portal else None,
        domain_scope=caller.get("domain_host"),
        category_code=category_code,
        biller_id=biller_id,
        status_filter=status_filter,
        order_id=order_id,
        customer_ref=customer_ref,
        bill_number=bill_number,
        provider_ref=provider_ref,
        search=search,
        date_from=eff_from,
        date_to=eff_to,
        limit=5000,
        include_filter_options=False,
    )
    content, media_type, fname = UtilityBbpsService.export_report_bytes(
        rows=data["items"], fmt=fmt, is_admin=is_admin_portal
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@router.get("/callback/earthlypath")
@router.post("/callback/earthlypath")
async def earthlypath_utility_callback(
    request: Request,
    agentId: Optional[str] = Query(None),
    secret: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    body_id: Optional[str] = agentId
    if request.method == "POST":
        try:
            raw = await request.json()
            if isinstance(raw, dict):
                body_id = body_id or raw.get("agentId") or raw.get("OrderId") or raw.get("orderId")
        except Exception:
            pass
    supplied_secret = secret or request.headers.get("x-callback-secret")
    try:
        txn = await UtilityBbpsService.process_provider_callback(
            db, agent_id=body_id, supplied_secret=supplied_secret
        )
        return {"success": True, "order_id": txn["order_id"], "status": txn["bbps_status"]}
    except Exception as exc:
        raise _map_err(exc)
