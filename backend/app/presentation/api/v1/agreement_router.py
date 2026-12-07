"""
Admin & Retailer Agreement Management, Digital Signing & PDF Download Router.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.agreement_service import AgreementService
from app.application.dependencies import get_current_token_payload, get_optional_current_user
from app.application.menu_favorite_service import MenuFavoriteService
from app.core.database import get_db
from app.infrastructure.db.agreement_models import (
    CompanyAgreementAssetModel,
    RetailerAgreementModel,
)

router = APIRouter(tags=["Retailer Agreement & Digital Signing"])


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for") or ""
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def require_agreement_admin(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    if not identity.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin authorization required.")
    role_upper = str(payload.get("role") or payload.get("user_type") or "").upper()
    return {
        "company_ref_id": int(identity.company_ref_id),
        "is_super_admin": role_upper in ("SUPER_ADMIN", "SUPERADMIN"),
        "user_ref_id": int(identity.user_ref_id or 0),
        "actor_email": identity.actor_email or "admin",
        "ip": _client_ip(request),
    }


async def require_agreement_retailer(
    request: Request,
    payload: dict = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    identity = await MenuFavoriteService.resolve_authenticated_identity(
        db=db, request=request, token_payload=payload, current_user=current_user
    )
    if identity.is_admin or int(identity.user_type_ref_id or 0) != 2:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Retailer authorization required.")
    return {
        "company_ref_id": int(identity.company_ref_id),
        "user_type_ref_id": int(identity.user_type_ref_id or 2),
        "user_ref_id": int(identity.user_ref_id or 0),
        "retailer_ref_id": int(identity.retailer_ref_id or identity.user_ref_id or 0),
        "actor_email": identity.actor_email or identity.retailer_code or "retailer",
        "ip": _client_ip(request),
        "ua": request.headers.get("user-agent", ""),
    }


def _scope_cmp(admin: Dict[str, Any], requested_cmp: Optional[int]) -> int:
    if requested_cmp is not None and not admin["is_super_admin"] and int(requested_cmp) != admin["company_ref_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company access denied.")
    return int(requested_cmp) if (requested_cmp is not None and admin["is_super_admin"]) else admin["company_ref_id"]


class ToggleIn(BaseModel):
    is_active: bool


class RejectIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class SignIn(BaseModel):
    accepted: bool
    signature_base64: str = Field(..., min_length=50)


# ----------------------------------------------------------------------
# Admin Endpoints
# ----------------------------------------------------------------------

@router.get("/admin/agreements/assets")
async def admin_list_assets(
    asset_type: Optional[str] = Query(None),
    cmp_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    items = await AgreementService.list_assets(db, cid, asset_type)
    return {"code": 200, "success": True, "items": items}


@router.post("/admin/agreements/assets/logo")
async def admin_upload_logo(
    file: UploadFile = File(...),
    cmp_ref_id: Optional[int] = Form(None),
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    raw = await file.read()
    try:
        item = await AgreementService.upload_asset(
            db,
            cmp_ref_id=cid,
            asset_type="LOGO",
            file_name=file.filename or "logo.png",
            mime_type=file.content_type or "image/png",
            raw_bytes=raw,
            actor_email=admin["actor_email"],
            ip_address=admin["ip"],
        )
        return {"code": 200, "success": True, "item": item}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.post("/admin/agreements/assets/director-signature")
async def admin_upload_director_signature(
    file: UploadFile = File(...),
    director_name: str = Form(...),
    director_designation: str = Form(...),
    effective_from: Optional[str] = Form(None),
    effective_to: Optional[str] = Form(None),
    cmp_ref_id: Optional[int] = Form(None),
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    raw = await file.read()
    eff_from_dt = datetime.fromisoformat(f"{effective_from}T00:00:00+00:00") if effective_from else None
    eff_to_dt = datetime.fromisoformat(f"{effective_to}T23:59:59+00:00") if effective_to else None
    try:
        item = await AgreementService.upload_asset(
            db,
            cmp_ref_id=cid,
            asset_type="DIRECTOR_SIGNATURE",
            file_name=file.filename or "director_signature.png",
            mime_type=file.content_type or "image/png",
            raw_bytes=raw,
            actor_email=admin["actor_email"],
            ip_address=admin["ip"],
            director_name=director_name,
            director_designation=director_designation,
            effective_from=eff_from_dt,
            effective_to=eff_to_dt,
        )
        return {"code": 200, "success": True, "item": item}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.patch("/admin/agreements/assets/{asset_ref_id}/toggle")
async def admin_toggle_asset(
    asset_ref_id: int,
    req: ToggleIn,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await AgreementService.toggle_asset(
            db,
            cmp_ref_id=admin["company_ref_id"],
            asset_ref_id=asset_ref_id,
            is_active=req.is_active,
            actor_email=admin["actor_email"],
            ip_address=admin["ip"],
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.get("/admin/agreements/assets/{asset_ref_id}/preview")
async def admin_preview_asset(
    asset_ref_id: int,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(CompanyAgreementAssetModel).where(
                CompanyAgreementAssetModel.company_agreement_assets_ref_id == int(asset_ref_id),
                CompanyAgreementAssetModel.cmp_ref_id == admin["company_ref_id"],
            )
        )
    ).scalars().first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found.")
    raw = AgreementService.read_private_bytes(row.storage_key)
    return Response(content=raw, media_type=row.mime_type, headers={"Cache-Control": "no-store"})


@router.get("/admin/agreements/versions")
async def admin_list_versions(
    cmp_ref_id: Optional[int] = Query(None),
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    items = await AgreementService.list_versions(db, cid)
    return {"code": 200, "success": True, "items": items}


@router.post("/admin/agreements/versions")
async def admin_create_version(
    version_number: str = Form(...),
    title: str = Form(...),
    content_text: Optional[str] = Form(None),
    effective_date: Optional[str] = Form(None),
    publish_now: bool = Form(False),
    cmp_ref_id: Optional[int] = Form(None),
    file: Optional[UploadFile] = File(None),
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    fbytes = await file.read() if file else None
    fname = file.filename if file else None
    eff_dt = datetime.fromisoformat(f"{effective_date}T00:00:00+00:00") if effective_date else None
    try:
        item = await AgreementService.create_version(
            db,
            cmp_ref_id=cid,
            version_number=version_number,
            title=title,
            content_text=content_text,
            actor_email=admin["actor_email"],
            effective_date=eff_dt,
            publish_now=publish_now,
            file_name=fname,
            file_bytes=fbytes,
            ip_address=admin["ip"],
        )
        return {"code": 200, "success": True, "item": item}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.post("/admin/agreements/versions/{version_ref_id}/publish")
async def admin_publish_version(
    version_ref_id: int,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await AgreementService.publish_version(
            db,
            cmp_ref_id=admin["company_ref_id"],
            version_ref_id=version_ref_id,
            actor_email=admin["actor_email"],
            ip_address=admin["ip"],
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.patch("/admin/agreements/versions/{version_ref_id}/toggle")
async def admin_toggle_version(
    version_ref_id: int,
    req: ToggleIn,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await AgreementService.toggle_version(
            db,
            cmp_ref_id=admin["company_ref_id"],
            version_ref_id=version_ref_id,
            is_active=req.is_active,
            actor_email=admin["actor_email"],
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.get("/admin/agreements/list")
async def admin_list_agreements(
    cmp_ref_id: Optional[int] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    cid = _scope_cmp(admin, cmp_ref_id)
    items = await AgreementService.list_agreements(
        db,
        cmp_ref_id=cid,
        status_filter=status_filter,
        search=search,
        date_from=date_from,
        date_to=date_to,
    )
    return {"code": 200, "success": True, "items": items}


@router.get("/admin/agreements/{agreement_ref_id}")
async def admin_get_agreement_detail(
    agreement_ref_id: int,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    agr = (
        await db.execute(
            select(RetailerAgreementModel).where(
                RetailerAgreementModel.retailer_agreements_ref_id == int(agreement_ref_id),
                RetailerAgreementModel.cmp_ref_id == admin["company_ref_id"],
            )
        )
    ).scalars().first()
    if not agr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agreement not found.")
    data = AgreementService._serialize_agreement(agr)
    data["agreement_content_snapshot"] = agr.agreement_content_snapshot
    return {"code": 200, "success": True, "item": data}


@router.post("/admin/agreements/{agreement_ref_id}/approve")
async def admin_approve_agreement(
    agreement_ref_id: int,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await AgreementService.approve_agreement(
            db,
            cmp_ref_id=admin["company_ref_id"],
            agreement_ref_id=agreement_ref_id,
            actor_email=admin["actor_email"],
            actor_user_ref_id=admin["user_ref_id"],
            ip_address=admin["ip"],
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.post("/admin/agreements/{agreement_ref_id}/reject")
async def admin_reject_agreement(
    agreement_ref_id: int,
    req: RejectIn,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await AgreementService.reject_agreement(
            db,
            cmp_ref_id=admin["company_ref_id"],
            agreement_ref_id=agreement_ref_id,
            reason=req.reason,
            actor_email=admin["actor_email"],
            actor_user_ref_id=admin["user_ref_id"],
            ip_address=admin["ip"],
        )
        return {"code": 200, "success": True, "item": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.get("/admin/agreements/{agreement_ref_id}/download")
async def admin_download_agreement_pdf(
    agreement_ref_id: int,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        pdf_bytes, fname, sha = await AgreementService.get_download_pdf_bytes(
            db,
            cmp_ref_id=admin["company_ref_id"],
            agreement_ref_id=agreement_ref_id,
            actor_email=admin["actor_email"],
            actor_role="ADMIN",
            ip_address=admin["ip"],
        )
        hdrs = {"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"}
        if sha:
            hdrs["X-Document-SHA256"] = sha
        return Response(content=pdf_bytes, media_type="application/pdf", headers=hdrs)
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.get("/admin/agreements/{agreement_ref_id}/signature/{kind}")
async def admin_view_agreement_signature(
    agreement_ref_id: int,
    kind: str,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    agr = (
        await db.execute(
            select(RetailerAgreementModel).where(
                RetailerAgreementModel.retailer_agreements_ref_id == int(agreement_ref_id),
                RetailerAgreementModel.cmp_ref_id == admin["company_ref_id"],
            )
        )
    ).scalars().first()
    if not agr:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agreement not found.")
    key = agr.retailer_signature_key if kind == "retailer" else agr.company_signature_key
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signature not available.")
    raw = AgreementService.read_private_bytes(key)
    return Response(content=raw, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/admin/agreements/{agreement_ref_id}/audit")
async def admin_agreement_audit(
    agreement_ref_id: int,
    admin: Dict[str, Any] = Depends(require_agreement_admin),
    db: AsyncSession = Depends(get_db),
):
    items = await AgreementService.list_audit_logs(
        db, cmp_ref_id=admin["company_ref_id"], agreement_ref_id=agreement_ref_id
    )
    return {"code": 200, "success": True, "items": items}


# ----------------------------------------------------------------------
# Retailer Endpoints
# ----------------------------------------------------------------------

@router.get("/retailer/agreement/current")
async def retailer_get_current_agreement(
    ret: Dict[str, Any] = Depends(require_agreement_retailer),
    db: AsyncSession = Depends(get_db),
):
    try:
        data = await AgreementService.get_retailer_portal_state(
            db, cmp_ref_id=ret["company_ref_id"], retailer_ref_id=ret["retailer_ref_id"]
        )
        return {"code": 200, "success": True, **data}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))


@router.get("/retailer/agreement/logo")
async def retailer_get_company_logo(
    ret: Dict[str, Any] = Depends(require_agreement_retailer),
    db: AsyncSession = Depends(get_db),
):
    await AgreementService.ensure_tables_and_seed(db)
    logo = (
        await db.execute(
            select(CompanyAgreementAssetModel)
            .where(
                CompanyAgreementAssetModel.cmp_ref_id == ret["company_ref_id"],
                CompanyAgreementAssetModel.asset_type == "LOGO",
                CompanyAgreementAssetModel.is_active == True,
            )
            .order_by(desc(CompanyAgreementAssetModel.company_agreement_assets_ref_id))
        )
    ).scalars().first()
    if not logo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active company logo not found.")
    raw = AgreementService.read_private_bytes(logo.storage_key)
    return Response(content=raw, media_type=logo.mime_type, headers={"Cache-Control": "no-store"})


@router.post("/retailer/agreement/sign")
async def retailer_sign_agreement(
    req: SignIn,
    ret: Dict[str, Any] = Depends(require_agreement_retailer),
    db: AsyncSession = Depends(get_db),
):
    try:
        item = await AgreementService.sign_retailer_agreement(
            db,
            cmp_ref_id=ret["company_ref_id"],
            user_type_ref_id=ret["user_type_ref_id"],
            user_ref_id=ret["user_ref_id"],
            retailer_ref_id=ret["retailer_ref_id"],
            accepted=req.accepted,
            signature_base64=req.signature_base64,
            actor_email=ret["actor_email"],
            ip_address=ret["ip"],
            user_agent=ret["ua"],
        )
        return {"code": 200, "success": True, "agreement": item}
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))


@router.get("/retailer/agreement/download")
async def retailer_download_agreement_pdf(
    agreement_ref_id: Optional[int] = Query(None),
    ret: Dict[str, Any] = Depends(require_agreement_retailer),
    db: AsyncSession = Depends(get_db),
):
    try:
        pdf_bytes, fname, sha = await AgreementService.get_download_pdf_bytes(
            db,
            cmp_ref_id=ret["company_ref_id"],
            agreement_ref_id=agreement_ref_id,
            retailer_ref_id=ret["retailer_ref_id"],
            actor_email=ret["actor_email"],
            actor_role="RETAILER",
            ip_address=ret["ip"],
        )
        hdrs = {"Content-Disposition": f'attachment; filename="{fname}"', "Cache-Control": "no-store"}
        if sha:
            hdrs["X-Document-SHA256"] = sha
        return Response(content=pdf_bytes, media_type="application/pdf", headers=hdrs)
    except LookupError as le:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(le))
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(ve))
