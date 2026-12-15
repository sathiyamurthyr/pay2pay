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

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.dependencies import (
    get_current_token_payload,
    get_optional_current_user,
)
from app.application.menu_favorite_service import MenuFavoriteService
from app.application.utility_bbps_service import UtilityBbpsService
from app.core.database import get_db

router = APIRouter(prefix="/bbps/utility", tags=["Unified Utility Bill Payments (BBPS)"])


async def resolve_utility_identity(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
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

    return {
        "company_ref_id": cmp_ref_id,
        "user_type_ref_id": user_type_ref_id,
        "user_ref_id": user_ref_id,
        "user_uuid": sub_uuid,
        "retailer_code": identity.retailer_code,
        "retailer_name": getattr(identity, "retailer_name", None) or identity.actor_email or identity.retailer_code,
        "actor_email": identity.actor_email or identity.retailer_code or "retailer",
        "is_admin": bool(identity.is_admin),
    }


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


@router.get("/catalog")
async def get_utility_catalog(
    category_code: Optional[str] = Query(None),
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        data = await UtilityBbpsService.get_catalog(
            db,
            company_ref_id=caller["company_ref_id"],
            user_ref_id=caller["user_ref_id"],
            retailer_uuid=caller["user_uuid"],
            category_code=category_code,
        )
        return {"code": 200, "success": True, **data}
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
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    retailer_ref_id: Optional[int] = Query(None, ge=1),
    limit: int = Query(100, ge=1, le=500),
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    effective_user_ref = retailer_ref_id if caller["is_admin"] else caller["user_ref_id"]
    data = await UtilityBbpsService.list_transactions(
        db,
        company_ref_id=caller["company_ref_id"],
        user_ref_id=effective_user_ref,
        user_type_ref_id=None if caller["is_admin"] else caller["user_type_ref_id"],
        is_admin=caller["is_admin"],
        category_code=category_code,
        biller_id=biller_id,
        status_filter=status_filter,
        search=search,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
    )
    return {"code": 200, "success": True, **data}


@router.get("/transactions/{order_id}")
async def get_utility_transaction_detail(
    order_id: str,
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    try:
        txn = await UtilityBbpsService.get_transaction_detail(
            db,
            company_ref_id=caller["company_ref_id"],
            order_id=order_id,
            user_ref_id=None if caller["is_admin"] else caller["user_ref_id"],
            user_type_ref_id=None if caller["is_admin"] else caller["user_type_ref_id"],
            is_admin=caller["is_admin"],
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
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    retailer_ref_id: Optional[int] = Query(None, ge=1),
    caller: Dict[str, Any] = Depends(resolve_utility_identity),
    db: AsyncSession = Depends(get_db),
):
    effective_user_ref = retailer_ref_id if caller["is_admin"] else caller["user_ref_id"]
    data = await UtilityBbpsService.list_transactions(
        db,
        company_ref_id=caller["company_ref_id"],
        user_ref_id=effective_user_ref,
        user_type_ref_id=None if caller["is_admin"] else caller["user_type_ref_id"],
        is_admin=caller["is_admin"],
        category_code=category_code,
        biller_id=biller_id,
        status_filter=status_filter,
        search=search,
        date_from=date_from,
        date_to=date_to,
        limit=1000,
    )
    content, media_type, fname = UtilityBbpsService.export_report_bytes(
        rows=data["items"], fmt=fmt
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
