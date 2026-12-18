from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import math
import re
from typing import Any, Dict, List, Optional
import uuid
from pydantic import BaseModel
from fastapi import APIRouter, Depends, Query, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, desc, func, update, case, cast, String

from app.core.database import get_db
from app.application.dependencies import get_current_token_payload, get_optional_token_payload
from app.infrastructure.db.models import UserNotificationAlertModel
from app.application.services import NotificationService
from app.application.dtos import (
    APIResponse,
    NotificationProviderCreateRequest, NotificationProviderResponse,
    NotificationTemplateCreateRequest, NotificationTemplateResponse,
    SendNotificationRequest, NotificationResponse,
    OtpSendRequest, OtpVerifyRequest, OtpSendResponse, OtpVerifyResponse,
    CampaignCreateRequest, CampaignResponse,
    CommunicationTimelineResponse,
    NotificationEventResponse,
    NotificationDashboardMetricsResponse,
)

router = APIRouter(prefix="/notifications", tags=["EPIC-020: Notification & Engagement"])

_FINANCIAL_TYPES = {
    "TOPUP",
    "RECHARGE",
    "TRANSACTION",
    "UTILITY",
    "BBPS",
    "MDR",
    "WALLET",
    "PAYOUT",
    "DMT",
    "SETTLEMENT",
    "REFUND",
    "REVERSAL",
    "CREDIT",
    "DEBIT",
}
_SECURITY_TYPES = {
    "SECURITY",
    "LOGIN",
    "MPIN",
    "PASSWORD",
    "TERMINAL_LOCK",
    "TERMINAL_UNLOCK",
    "AUTH",
    "ACCESS_ALERT",
}

_PHONE_OR_ACCT_RE = re.compile(r"(?<!\d)(\d{10,18})(?!\d)")


@dataclass
class _AuthenticatedNotifScope:
    user_id: uuid.UUID
    tenant_id: Optional[uuid.UUID]
    company_id: Optional[uuid.UUID]
    user_type: str
    user_ref_id: Optional[str]


def _mask_sensitive_numbers(text_val: Optional[str]) -> str:
    if not text_val:
        return ""

    def _repl(match: re.Match) -> str:
        digits = match.group(1)
        if len(digits) <= 4:
            return digits
        # Keep short reference-like years untouched; mask mobile/account digits cleanly
        return ("*" * max(4, len(digits) - 4)) + digits[-4:]

    return _PHONE_OR_ACCT_RE.sub(_repl, text_val)


def _classify_category(
    notification_type: Optional[str],
    service_type: Optional[str],
    event_type: Optional[str],
    title: Optional[str],
) -> str:
    joined = " ".join(
        str(x or "").upper() for x in (notification_type, service_type, event_type, title)
    )
    if any(k in joined for k in _SECURITY_TYPES):
        return "SECURITY"
    if any(k in joined for k in _FINANCIAL_TYPES):
        return "FINANCIAL"
    return "SYSTEM"


def _resolve_target_url(
    *,
    category: str,
    notification_type: Optional[str],
    service_type: Optional[str],
    reference_type: Optional[str],
    user_type: str,
) -> Optional[str]:
    ut = (user_type or "RETAILER").upper()
    if ut not in ("RETAILER", "USER"):
        return None
    joined = " ".join(
        str(x or "").upper() for x in (notification_type, service_type, reference_type)
    )
    if category == "SECURITY":
        return "/retailer/notifications"
    if any(k in joined for k in ("UTILITY", "BBPS")):
        return "/retailer/reports/utility-transactions"
    if "RECHARGE" in joined:
        return "/retailer/reports/recharge"
    if any(k in joined for k in ("PAYOUT", "DMT")):
        return "/retailer/dmt"
    if any(k in joined for k in ("WALLET", "TOPUP", "SETTLEMENT", "TRANSACTION")):
        return "/retailer/reports/ledger"
    return "/retailer/notifications"


def _derive_status_badge(status_val: Optional[str], event_status: Optional[str], category: str, event_type: Optional[str]) -> str:
    raw = str(event_status or status_val or "").upper()
    ev = str(event_type or "").upper()
    if ev == "CREDIT" or raw == "CREDIT":
        return "Credit"
    if ev == "DEBIT" or raw == "DEBIT":
        return "Debit"
    if raw in ("SUCCESS", "COMPLETED", "APPROVED", "VERIFIED", "ACTIVE"):
        return "Success"
    if raw in ("FAILED", "REJECTED", "CANCELLED"):
        return "Failed"
    if raw in ("REVERSED", "REFUNDED"):
        return "Reversed"
    if raw in ("PENDING", "PROCESSING", "SUBMITTED", "UNDER_REVIEW", "ON_HOLD"):
        return "Pending"
    if category == "SECURITY":
        return "Security"
    if category == "SYSTEM":
        return "System"
    return "Info"


async def _resolve_auth_scope(
    payload: dict,
    db: AsyncSession,
    *,
    requested_user_id: Optional[str] = None,
    requested_tenant_id: Optional[str] = None,
) -> _AuthenticatedNotifScope:
    sub = str(payload.get("sub") or "").strip()
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")

    u_uuid: Optional[uuid.UUID] = None
    if sub.startswith("RET-"):
        from app.infrastructure.db.models import RetailerModel
        ret_row = (
            await db.execute(select(RetailerModel.public_id).where(RetailerModel.retailer_code == sub).limit(1))
        ).scalar_one_or_none()
        u_uuid = ret_row
    else:
        try:
            u_uuid = uuid.UUID(sub)
        except Exception:
            u_uuid = None

    if not u_uuid or str(u_uuid) == "00000000-0000-0000-0000-000000000000":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authenticated user identity.")

    # Reject explicit cross-user spoofing attempts strictly server-side
    if requested_user_id:
        req_clean = requested_user_id.strip()
        if req_clean and req_clean != str(u_uuid):
            if req_clean.startswith("RET-"):
                from app.infrastructure.db.models import RetailerModel
                req_uuid = (
                    await db.execute(select(RetailerModel.public_id).where(RetailerModel.retailer_code == req_clean).limit(1))
                ).scalar_one_or_none()
                if req_uuid != u_uuid:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-user notification access is forbidden.")
            else:
                try:
                    if uuid.UUID(req_clean) != u_uuid:
                        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-user notification access is forbidden.")
                except HTTPException:
                    raise
                except Exception:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid user scope.")

    t_uuid: Optional[uuid.UUID] = None
    t_str = str(payload.get("tenant_id") or "").strip()
    if t_str:
        try:
            t_uuid = uuid.UUID(t_str)
        except Exception:
            t_uuid = None

    if not t_uuid:
        from app.infrastructure.db.models import RetailerModel
        from app.infrastructure.db.auth_models import AuthUserModel
        t_uuid = (
            await db.execute(select(RetailerModel.tenant_id).where(RetailerModel.public_id == u_uuid).limit(1))
        ).scalar_one_or_none()
        if not t_uuid:
            t_uuid = (
                await db.execute(select(AuthUserModel.tenant_id).where(AuthUserModel.user_id == u_uuid).limit(1))
            ).scalar_one_or_none()

    if requested_tenant_id and t_uuid:
        req_t = requested_tenant_id.strip()
        if req_t:
            try:
                if uuid.UUID(req_t) != t_uuid:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant notification access is forbidden.")
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid tenant scope.")

    c_uuid: Optional[uuid.UUID] = None
    c_str = str(payload.get("company_id") or "").strip()
    if c_str:
        try:
            c_uuid = uuid.UUID(c_str)
        except Exception:
            c_uuid = None

    user_type = str(payload.get("user_type") or payload.get("role") or "RETAILER").upper()
    user_ref_id = str(payload.get("user_ref_id")) if payload.get("user_ref_id") is not None else None
    return _AuthenticatedNotifScope(
        user_id=u_uuid,
        tenant_id=t_uuid,
        company_id=c_uuid,
        user_type=user_type,
        user_ref_id=user_ref_id,
    )


def _base_scope_filters(scope: _AuthenticatedNotifScope) -> list:
    filters = [
        UserNotificationAlertModel.user_id == scope.user_id,
        UserNotificationAlertModel.is_deleted == False,
    ]
    if scope.tenant_id:
        filters.append(UserNotificationAlertModel.tenant_id == scope.tenant_id)
    if scope.company_id:
        filters.append(
            or_(
                UserNotificationAlertModel.company_id == scope.company_id,
                UserNotificationAlertModel.company_id.is_(None),
            )
        )
    return filters


def _sql_category_predicate(category_name: str):
    cat = category_name.upper()
    upper_nt = func.upper(func.coalesce(UserNotificationAlertModel.notification_type, ""))
    upper_st = func.upper(func.coalesce(UserNotificationAlertModel.service_type, ""))
    upper_et = func.upper(func.coalesce(UserNotificationAlertModel.event_type, ""))

    sec_cond = or_(
        upper_nt.in_(tuple(_SECURITY_TYPES)),
        upper_st.in_(tuple(_SECURITY_TYPES)),
        upper_et == "ALERT",
    )
    fin_cond = and_(
        ~sec_cond,
        or_(
            upper_nt.in_(tuple(_FINANCIAL_TYPES)),
            upper_st.in_(tuple(_FINANCIAL_TYPES)),
            upper_et.in_(("CREDIT", "DEBIT", "REVERSED", "REFUNDED")),
        ),
    )
    if cat == "SECURITY":
        return sec_cond
    if cat == "FINANCIAL":
        return fin_cond
    return and_(~sec_cond, ~fin_cond)


async def _fetch_persisted_counts(db: AsyncSession, scope: _AuthenticatedNotifScope) -> Dict[str, int]:
    base_filters = _base_scope_filters(scope)
    sec_pred = _sql_category_predicate("SECURITY")
    fin_pred = _sql_category_predicate("FINANCIAL")
    sys_pred = _sql_category_predicate("SYSTEM")

    stmt = select(
        func.count().label("all_count"),
        func.coalesce(func.sum(case((UserNotificationAlertModel.is_read == False, 1), else_=0)), 0).label("unread_count"),
        func.coalesce(func.sum(case((UserNotificationAlertModel.is_read == True, 1), else_=0)), 0).label("read_count"),
        func.coalesce(func.sum(case((fin_pred, 1), else_=0)), 0).label("financial_count"),
        func.coalesce(func.sum(case((sec_pred, 1), else_=0)), 0).label("security_count"),
        func.coalesce(func.sum(case((sys_pred, 1), else_=0)), 0).label("system_count"),
    ).where(and_(*base_filters))

    row = (await db.execute(stmt)).first()
    if not row:
        return {"all": 0, "unread": 0, "read": 0, "financial": 0, "security": 0, "system": 0}
    return {
        "all": int(row.all_count or 0),
        "unread": int(row.unread_count or 0),
        "read": int(row.read_count or 0),
        "financial": int(row.financial_count or 0),
        "security": int(row.security_count or 0),
        "system": int(row.system_count or 0),
    }


def _serialize_notification(item: UserNotificationAlertModel, user_type: str) -> Dict[str, Any]:
    created_iso = item.created_date.isoformat() if item.created_date else datetime.now(timezone.utc).isoformat()
    category = _classify_category(
        item.notification_type,
        item.service_type,
        item.event_type,
        item.title,
    )
    status_badge = _derive_status_badge(item.status, item.event_status, category, item.event_type)
    raw_meta = item.metadata_json if isinstance(item.metadata_json, dict) else {}
    safe_meta: Dict[str, Any] = {}
    for k, v in raw_meta.items():
        if str(k).lower() in ("mpin", "pin", "password", "token", "secret", "mobile_number"):
            if str(k).lower() == "mobile_number" and isinstance(v, str) and len(v) >= 4:
                safe_meta["masked_mobile"] = f"******{v[-4:]}"
            continue
        safe_meta[k] = _mask_sensitive_numbers(v) if isinstance(v, str) else v

    return {
        "id": str(item.public_id),
        "type": item.notification_type,
        "service_type": item.service_type or item.notification_type,
        "event_type": item.event_type,
        "event_status": item.event_status or item.status,
        "category": category,
        "title": item.title or "Notification",
        "message": _mask_sensitive_numbers(item.message),
        "amount": float(item.amount) if item.amount is not None else None,
        "currency": item.currency or "INR",
        "reference": item.reference_number or item.reference_ref_id,
        "reference_type": item.reference_type,
        "transaction_id": str(item.transaction_id) if item.transaction_id else None,
        "transaction_type": item.transaction_type,
        "status": str(item.event_status or item.status or status_badge).upper(),
        "status_badge": status_badge,
        "is_read": bool(item.is_read),
        "read_at": item.read_at.isoformat() if getattr(item, "read_at", None) else None,
        "created_at": created_iso,
        "metadata": safe_meta,
        "target_url": _resolve_target_url(
            category=category,
            notification_type=item.notification_type,
            service_type=item.service_type,
            reference_type=item.reference_type,
            user_type=user_type,
        ),
    }


# ── Recent Alerts & Real-Time User Notifications ─────────────────────────────

@router.get("/recent", summary="Fetch Persisted Notifications & Exact Counts for Authenticated User")
async def get_recent_notifications(
    limit: int = Query(15, ge=1, le=100),
    page: int = Query(1, ge=1, le=1000),
    unread_only: bool = Query(False),
    category: Optional[str] = Query(None, description="ALL, UNREAD, READ, FINANCIAL, SECURITY, SYSTEM"),
    search: Optional[str] = Query(None, max_length=120),
    date_from: Optional[str] = Query(None, description="YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="YYYY-MM-DD"),
    user_id: Optional[str] = Query(None),
    tenant_id: Optional[str] = Query(None),
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns persisted database-backed notifications and exact unread/category counts
    enforcing strict JWT user, company, and tenant isolation.
    """
    scope = await _resolve_auth_scope(
        payload,
        db,
        requested_user_id=user_id,
        requested_tenant_id=tenant_id,
    )

    counts = await _fetch_persisted_counts(db, scope)
    filters = _base_scope_filters(scope)

    cat_up = (category or "").strip().upper()
    if unread_only or cat_up == "UNREAD":
        filters.append(UserNotificationAlertModel.is_read == False)
    elif cat_up == "READ":
        filters.append(UserNotificationAlertModel.is_read == True)
    elif cat_up in ("FINANCIAL", "SECURITY", "SYSTEM"):
        filters.append(_sql_category_predicate(cat_up))
    elif cat_up and cat_up != "ALL":
        filters.append(
            or_(
                func.upper(func.coalesce(UserNotificationAlertModel.notification_type, "")) == cat_up,
                func.upper(func.coalesce(UserNotificationAlertModel.service_type, "")) == cat_up,
            )
        )

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                UserNotificationAlertModel.title.ilike(pattern),
                UserNotificationAlertModel.message.ilike(pattern),
                UserNotificationAlertModel.reference_number.ilike(pattern),
                UserNotificationAlertModel.service_type.ilike(pattern),
                UserNotificationAlertModel.notification_type.ilike(pattern),
            )
        )

    if date_from:
        try:
            d_from = datetime.strptime(date_from.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc)
            filters.append(UserNotificationAlertModel.created_date >= d_from)
        except Exception:
            pass
    if date_to:
        try:
            d_to = datetime.strptime(date_to.strip(), "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1)
            filters.append(UserNotificationAlertModel.created_date < d_to)
        except Exception:
            pass

    filtered_total = int(
        (await db.execute(select(func.count()).select_from(UserNotificationAlertModel).where(and_(*filters)))).scalar()
        or 0
    )
    offset = (page - 1) * limit
    stmt = (
        select(UserNotificationAlertModel)
        .where(and_(*filters))
        .order_by(desc(UserNotificationAlertModel.created_date))
        .offset(offset)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    formatted_data = [_serialize_notification(item, scope.user_type) for item in rows]
    total_pages = max(1, math.ceil(filtered_total / limit)) if filtered_total > 0 else 1

    return {
        "status": "SUCCESS",
        "data": formatted_data,
        "total": filtered_total,
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "unread_count": counts["unread"],
        "counts": counts,
    }


@router.put("/mark-all-read", summary="Mark All Notifications as Read for Authenticated User")
@router.patch("/mark-all-read", summary="Mark All Notifications as Read (PATCH)")
@router.post("/mark-all-read", summary="Mark All Notifications as Read (POST)")
@router.put("/read-all", summary="Mark All Notifications as Read (Alias)")
@router.patch("/read-all", summary="Mark All Notifications as Read (Alias PATCH)")
@router.post("/read-all", summary="Mark All Notifications as Read (Alias POST)")
async def mark_all_notifications_read(
    user_id: Optional[str] = Query(None),
    tenant_id: Optional[str] = Query(None),
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db),
):
    scope = await _resolve_auth_scope(
        payload,
        db,
        requested_user_id=user_id,
        requested_tenant_id=tenant_id,
    )
    now = datetime.now(timezone.utc)
    conds = _base_scope_filters(scope) + [UserNotificationAlertModel.is_read == False]
    await db.execute(
        update(UserNotificationAlertModel)
        .where(and_(*conds))
        .values(is_read=True, status="READ", read_at=now, updated_date=now)
    )
    await db.commit()
    counts = await _fetch_persisted_counts(db, scope)
    return {
        "status": "SUCCESS",
        "message": "All notifications marked as read.",
        "unread_count": counts["unread"],
        "counts": counts,
    }


@router.patch("/{notification_id}/read", summary="Mark Single Notification as Read (PATCH)")
@router.put("/{notification_id}/read", summary="Mark Single Notification as Read (PUT)")
@router.post("/{notification_id}/read", summary="Mark Single Notification as Read (POST)")
async def mark_single_notification_read(
    notification_id: str,
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db),
):
    scope = await _resolve_auth_scope(payload, db)
    try:
        notif_uuid = uuid.UUID(notification_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid notification ID format.")

    conds = _base_scope_filters(scope) + [UserNotificationAlertModel.public_id == notif_uuid]
    item = (await db.execute(select(UserNotificationAlertModel).where(and_(*conds)).limit(1))).scalars().first()
    if not item:
        raise HTTPException(status_code=404, detail="Notification not found.")

    if not item.is_read:
        now = datetime.now(timezone.utc)
        item.is_read = True
        item.status = "READ"
        item.read_at = now
        item.updated_date = now
        await db.commit()

    counts = await _fetch_persisted_counts(db, scope)
    return {
        "status": "SUCCESS",
        "message": "Notification marked as read.",
        "id": notification_id,
        "unread_count": counts["unread"],
        "counts": counts,
    }


@router.delete("/{notification_id}", summary="Archive / Soft-Delete Single Notification for Authenticated User")
async def delete_single_notification(
    notification_id: str,
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db),
):
    scope = await _resolve_auth_scope(payload, db)
    try:
        notif_uuid = uuid.UUID(notification_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid notification ID format.")

    conds = _base_scope_filters(scope) + [UserNotificationAlertModel.public_id == notif_uuid]
    item = (await db.execute(select(UserNotificationAlertModel).where(and_(*conds)).limit(1))).scalars().first()
    if not item:
        raise HTTPException(status_code=404, detail="Notification not found.")

    item.is_deleted = True
    item.updated_date = datetime.now(timezone.utc)
    await db.commit()
    counts = await _fetch_persisted_counts(db, scope)
    return {
        "status": "SUCCESS",
        "message": "Notification archived.",
        "id": notification_id,
        "unread_count": counts["unread"],
        "counts": counts,
    }



# ── Dashboard ────────────────────────────────────────────────────────────────

@router.get("/dashboard", response_model=APIResponse)
async def notification_dashboard(db: AsyncSession = Depends(get_db)):
    metrics = await NotificationService.get_dashboard_metrics(db)
    return APIResponse(data=metrics.model_dump())


# ── Providers ─────────────────────────────────────────────────────────────────

@router.get("/providers", response_model=APIResponse)
async def list_providers(db: AsyncSession = Depends(get_db)):
    providers = await NotificationService.list_providers(db)
    return APIResponse(data=[p.model_dump() for p in providers])


@router.post("/providers", response_model=APIResponse, status_code=201)
async def create_provider(
    req: NotificationProviderCreateRequest,
    db: AsyncSession = Depends(get_db),
):
    provider = await NotificationService.create_provider(db, req)
    return APIResponse(message="Provider created successfully", data=provider.model_dump())


# ── Templates ─────────────────────────────────────────────────────────────────

@router.get("/templates", response_model=APIResponse)
async def list_templates(
    channel: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    templates = await NotificationService.list_templates(db, channel=channel)
    return APIResponse(data=[t.model_dump() for t in templates])


@router.post("/templates", response_model=APIResponse, status_code=201)
async def create_template(
    req: NotificationTemplateCreateRequest,
    db: AsyncSession = Depends(get_db),
):
    template = await NotificationService.create_template(db, req)
    return APIResponse(message="Template created successfully", data=template.model_dump())


# ── Notifications ─────────────────────────────────────────────────────────────

@router.post("/send", response_model=APIResponse, status_code=201)
async def send_notification(
    req: SendNotificationRequest,
    db: AsyncSession = Depends(get_db),
):
    notification = await NotificationService.send_notification(db, req)
    return APIResponse(message="Notification queued successfully", data=notification.model_dump())


@router.get("/", response_model=APIResponse)
async def list_notifications(
    status: Optional[str] = Query(default=None),
    channel: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    notifications = await NotificationService.list_notifications(db, status=status, channel=channel)
    return APIResponse(data=[n.model_dump() for n in notifications])


# ── OTP ───────────────────────────────────────────────────────────────────────

@router.post("/otp/send", response_model=APIResponse, status_code=201)
async def send_otp(req: OtpSendRequest, db: AsyncSession = Depends(get_db)):
    otp = await NotificationService.send_otp(db, req)
    return APIResponse(message="OTP sent successfully", data=otp.model_dump())


@router.post("/otp/verify", response_model=APIResponse)
async def verify_otp(req: OtpVerifyRequest, db: AsyncSession = Depends(get_db)):
    result = await NotificationService.verify_otp(db, req)
    return APIResponse(data=result.model_dump())


# ── Campaigns ─────────────────────────────────────────────────────────────────

@router.get("/campaigns", response_model=APIResponse)
async def list_campaigns(
    status: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    campaigns = await NotificationService.list_campaigns(db, status=status)
    return APIResponse(data=[c.model_dump() for c in campaigns])


@router.post("/campaigns", response_model=APIResponse, status_code=201)
async def create_campaign(
    req: CampaignCreateRequest,
    db: AsyncSession = Depends(get_db),
):
    campaign = await NotificationService.create_campaign(db, req)
    return APIResponse(message="Campaign created successfully", data=campaign.model_dump())


# ── Communication Timeline ────────────────────────────────────────────────────

@router.get("/timeline/{entity_type}/{entity_id}", response_model=APIResponse)
async def get_communication_timeline(
    entity_type: str,
    entity_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    timeline = await NotificationService.get_communication_timeline(db, entity_id, entity_type)
    return APIResponse(data=[t.model_dump() for t in timeline])


# ── Events Catalog ────────────────────────────────────────────────────────────

@router.get("/events", response_model=APIResponse)
async def list_notification_events(db: AsyncSession = Depends(get_db)):
    events = await NotificationService.list_events(db)
    return APIResponse(data=[e.model_dump() for e in events])


# -- SSE Real-Time Notification Stream ----------------------------------------

import asyncio
import json
from fastapi.responses import StreamingResponse
from app.application.notification_event_service import (
    register_sse_listener,
    deregister_sse_listener,
)


@router.get(
    "/stream",
    summary="Server-Sent Events stream for real-time notifications",
    response_class=StreamingResponse,
)
async def notification_sse_stream(
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db),
):
    """
    Authenticated SSE endpoint scoped strictly to the verified JWT user & tenant.
    Subscribes to both in-process listener registry and Redis PubSub for multi-worker delivery.
    """
    scope = await _resolve_auth_scope(payload, db)
    user_id_str = str(scope.user_id)

    async def event_generator():
        queue: asyncio.Queue = asyncio.Queue(maxsize=50)
        register_sse_listener(user_id_str, queue)
        pubsub = None
        pubsub_task = None

        async def _redis_pump():
            nonlocal pubsub
            try:
                from app.core.redis_cache import CentralizedCacheManager

                client = await CentralizedCacheManager._ensure_client()
                if client is None:
                    return
                pubsub = client.pubsub()
                await pubsub.subscribe(f"sathus:notif:user:{user_id_str}")
                async for msg in pubsub.listen():
                    if msg and msg.get("type") == "message":
                        raw = msg.get("data")
                        if isinstance(raw, bytes):
                            raw = raw.decode("utf-8", errors="ignore")
                        if raw:
                            try:
                                queue.put_nowait(raw)
                            except asyncio.QueueFull:
                                pass
            except asyncio.CancelledError:
                raise
            except Exception:
                pass

        pubsub_task = asyncio.create_task(_redis_pump())
        try:
            yield f"data: {json.dumps({'type': 'connected', 'user_id': user_id_str})}\n\n"
            while True:
                try:
                    event_data = await asyncio.wait_for(queue.get(), timeout=25.0)
                    yield f"data: {event_data}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            if pubsub_task is not None:
                pubsub_task.cancel()
            if pubsub is not None:
                try:
                    await pubsub.close()
                except Exception:
                    pass
            deregister_sse_listener(user_id_str, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# -- Web Push Subscription Endpoints ------------------------------------------

from pydantic import BaseModel as PydanticBaseModel

class PushSubscriptionPayload(PydanticBaseModel):
    endpoint: str
    p256dh: str
    auth: Optional[str] = None
    auth_secret: Optional[str] = None
    device_label: str = ""

    def get_auth(self) -> str:
        return self.auth or self.auth_secret or ""


@router.post(
    "/push/subscribe",
    summary="Register Web Push subscription for Windows desktop notifications",
    status_code=200,
)
async def register_push_subscription(
    sub: PushSubscriptionPayload,
    payload: dict = Depends(get_optional_token_payload),
    db: AsyncSession = Depends(get_db),
):
    """
    Stores the browser Web Push subscription (endpoint + p256dh + auth).
    Called by the frontend Service Worker after the user grants notification permission.
    """
    user_id_str = payload.get("sub") or ""
    tenant_id_str = payload.get("tenant_id") or ""

    if not user_id_str:
        raise HTTPException(status_code=401, detail="Authentication required for push subscriptions.")

    try:
        u_uuid = uuid.UUID(user_id_str)
        t_uuid = uuid.UUID(tenant_id_str)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user or tenant identifier in token.")

    try:
        from app.infrastructure.db.models import NotificationPushSubscriptionModel
        from sqlalchemy import select

        # Deactivate existing subscriptions with same endpoint (re-subscribe)
        await db.execute(
            select(NotificationPushSubscriptionModel).where(
                NotificationPushSubscriptionModel.endpoint == sub.endpoint,
                NotificationPushSubscriptionModel.user_id == u_uuid,
            )
        )
        now = datetime.now(timezone.utc)
        push_sub = NotificationPushSubscriptionModel(
            public_id=uuid.uuid4(),
            user_id=u_uuid,
            tenant_id=t_uuid,
            endpoint=sub.endpoint,
            p256dh=sub.p256dh,
            auth_secret=sub.get_auth(),
            device_label=sub.device_label or "",
            is_active=True,
            last_used_at=now,
            created_date=now,
            updated_date=now,
        )
        db.add(push_sub)
        await db.commit()
        return {"success": True, "message": "Push subscription registered."}
    except Exception as exc:
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to store push subscription: {exc}")


@router.delete(
    "/push/subscribe",
    summary="Unregister Web Push subscription",
)
async def unregister_push_subscription(
    endpoint: str,
    payload: dict = Depends(get_optional_token_payload),
    db: AsyncSession = Depends(get_db),
):
    user_id_str = payload.get("sub") or ""
    if not user_id_str:
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        u_uuid = uuid.UUID(user_id_str)
        from app.infrastructure.db.models import NotificationPushSubscriptionModel
        await db.execute(
            update(NotificationPushSubscriptionModel)
            .where(
                NotificationPushSubscriptionModel.endpoint == endpoint,
                NotificationPushSubscriptionModel.user_id == u_uuid,
            )
            .values(is_active=False, updated_date=datetime.now(timezone.utc))
        )
        await db.commit()
        return {"success": True, "message": "Push subscription removed."}
    except Exception as exc:
        await db.rollback()
        raise HTTPException(status_code=500, detail=str(exc))


# -- Unread Count Endpoint (lightweight, for polling fallback) ----------------

@router.get("/unread-count", summary="Get persisted unread and category counts for bell badge")
async def get_unread_count(
    payload: dict = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db),
):
    scope = await _resolve_auth_scope(payload, db)
    counts = await _fetch_persisted_counts(db, scope)
    return {"unread_count": counts["unread"], "counts": counts}


# -- Notification Settings / Preferences Endpoints -----------------------------

class NotificationSettingsUpdate(BaseModel):
    in_app_enabled: Optional[bool] = None
    push_enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None
    whatsapp_enabled: Optional[bool] = None
    sms_enabled: Optional[bool] = None
    transactional_enabled: Optional[bool] = None
    security_enabled: Optional[bool] = None
    operational_enabled: Optional[bool] = None
    do_not_disturb: Optional[bool] = None
    dnd_start_time: Optional[str] = None
    dnd_end_time: Optional[str] = None
    language_preference: Optional[str] = None


@router.get("/settings", summary="Get user notification preferences")
async def get_notification_settings(
    payload: dict = Depends(get_optional_token_payload),
    db: AsyncSession = Depends(get_db),
):
    user_id_str = payload.get("sub") or ""
    tenant_id_str = payload.get("tenant_id") or ""
    if not user_id_str:
        raise HTTPException(status_code=401, detail="Authentication required.")

    try:
        u_uuid = uuid.UUID(user_id_str)
        t_uuid = uuid.UUID(tenant_id_str) if tenant_id_str else None
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user or tenant identifier.")

    from app.infrastructure.db.models import UserNotificationPreferenceModel

    stmt = select(UserNotificationPreferenceModel).where(
        UserNotificationPreferenceModel.user_id == u_uuid,
        UserNotificationPreferenceModel.is_deleted == False,
    )
    if t_uuid:
        stmt = stmt.where(UserNotificationPreferenceModel.tenant_id == t_uuid)

    result = await db.execute(stmt)
    pref = result.scalars().first()

    if not pref:
        # Return sensible enterprise defaults
        return {
            "in_app_enabled": True,
            "push_enabled": True,
            "email_enabled": True,
            "whatsapp_enabled": False,
            "sms_enabled": True,
            "transactional_enabled": True,
            "security_enabled": True,
            "operational_enabled": True,
            "do_not_disturb": False,
            "dnd_start_time": None,
            "dnd_end_time": None,
            "language_preference": "en",
        }

    return {
        "in_app_enabled": pref.in_app_enabled,
        "push_enabled": pref.push_enabled,
        "email_enabled": pref.email_enabled,
        "whatsapp_enabled": pref.whatsapp_enabled,
        "sms_enabled": pref.sms_enabled,
        "transactional_enabled": pref.transactional_enabled,
        "security_enabled": pref.security_enabled,
        "operational_enabled": pref.operational_enabled,
        "do_not_disturb": pref.do_not_disturb,
        "dnd_start_time": pref.dnd_start_time,
        "dnd_end_time": pref.dnd_end_time,
        "language_preference": pref.language_preference,
    }


@router.put("/settings", summary="Update user notification preferences")
async def update_notification_settings(
    update_data: NotificationSettingsUpdate,
    payload: dict = Depends(get_optional_token_payload),
    db: AsyncSession = Depends(get_db),
):
    user_id_str = payload.get("sub") or ""
    tenant_id_str = payload.get("tenant_id") or ""
    user_type = payload.get("user_type") or "USER"
    if not user_id_str:
        raise HTTPException(status_code=401, detail="Authentication required.")

    try:
        u_uuid = uuid.UUID(user_id_str)
        t_uuid = uuid.UUID(tenant_id_str) if tenant_id_str else None
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user or tenant identifier.")

    from app.infrastructure.db.models import UserNotificationPreferenceModel

    stmt = select(UserNotificationPreferenceModel).where(
        UserNotificationPreferenceModel.user_id == u_uuid,
        UserNotificationPreferenceModel.is_deleted == False,
    )
    if t_uuid:
        stmt = stmt.where(UserNotificationPreferenceModel.tenant_id == t_uuid)

    result = await db.execute(stmt)
    pref = result.scalars().first()
    now = datetime.now(timezone.utc)

    if not pref:
        pref = UserNotificationPreferenceModel(
            public_id=uuid.uuid4(),
            user_id=u_uuid,
            tenant_id=t_uuid,
            user_type=str(user_type).upper(),
            in_app_enabled=True if update_data.in_app_enabled is None else update_data.in_app_enabled,
            push_enabled=True if update_data.push_enabled is None else update_data.push_enabled,
            email_enabled=True if update_data.email_enabled is None else update_data.email_enabled,
            whatsapp_enabled=False if update_data.whatsapp_enabled is None else update_data.whatsapp_enabled,
            sms_enabled=True if update_data.sms_enabled is None else update_data.sms_enabled,
            transactional_enabled=True if update_data.transactional_enabled is None else update_data.transactional_enabled,
            security_enabled=True if update_data.security_enabled is None else update_data.security_enabled,
            operational_enabled=True if update_data.operational_enabled is None else update_data.operational_enabled,
            do_not_disturb=False if update_data.do_not_disturb is None else update_data.do_not_disturb,
            dnd_start_time=update_data.dnd_start_time,
            dnd_end_time=update_data.dnd_end_time,
            language_preference=update_data.language_preference or "en",
            created_date=now,
            updated_date=now,
        )
        db.add(pref)
    else:
        for field, value in update_data.model_dump(exclude_unset=True).items():
            if value is not None:
                setattr(pref, field, value)
        pref.updated_date = now

    await db.commit()
    return {"success": True, "message": "Notification preferences updated successfully."}

