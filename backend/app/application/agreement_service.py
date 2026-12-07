"""
Enterprise Retailer Agreement Management, Digital Signing & PDF Generation Service.

Security & Legal Guarantees:
- Private encrypted storage at rest (Fernet AES-128-CBC + HMAC-SHA256); never exposed in public/.
- Preserves original agreement.txt wording verbatim.
- Server-generated timestamps in Asia/Kolkata (IST) + UTC persistence.
- Immutable agreement content snapshot & immutable executed PDF with SHA-256 checksum.
- Strict company (cmp_ref_id) and retailer (retailer_ref_id) isolation.
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from pypdf import PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.infrastructure.db.agreement_models import (
    AgreementAuditLogModel,
    AgreementTemplateVersionModel,
    CompanyAgreementAssetModel,
    RetailerAgreementModel,
)
from app.infrastructure.db.models import (
    CompanyAddressModel,
    CompanyModel,
    RetailerAddressModel,
    RetailerContactModel,
    RetailerKycModel,
    RetailerModel,
)

logger = logging.getLogger("agreement_service")
IST = ZoneInfo("Asia/Kolkata")

SEED_DIR = Path(__file__).resolve().parent.parent / "infrastructure" / "seed_assets"
DEFAULT_STORAGE_ROOT = Path(__file__).resolve().parent.parent.parent / "private_storage"
PRIVATE_STORAGE_ROOT = Path(os.getenv("AGREEMENT_STORAGE_ROOT", str(DEFAULT_STORAGE_ROOT)))

ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_TEMPLATE_BYTES = 10 * 1024 * 1024  # 10 MB

DEFAULT_LEGAL_FLAGS = {
    "requires_legal_review": True,
    "flags": [
        "Clause 0: Contains IT Act 2000 electronic-record statement ('does not require any physical or digital signatures') — review before enforcing electronic signature.",
        "Header Date: Source text references 'April 14 2017' — retain verbatim until legal approves version update.",
        "Address Variations: Source text contains Chennai pin variations (600 228 / 600 258 / 600 128) — flagged for legal review.",
    ],
}


def _get_fernet() -> Fernet:
    secret = (getattr(settings, "SECRET_KEY", None) or "near4you-agreement-storage-key").encode("utf-8")
    digest = hashlib.sha256(secret).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _now_utc_and_ist() -> Tuple[datetime, str]:
    now_utc = datetime.now(timezone.utc)
    ist_str = now_utc.astimezone(IST).strftime("%d-%b-%Y %I:%M:%S %p IST")
    return now_utc, ist_str


def _mask_pan(pan: Optional[str]) -> str:
    clean = (pan or "").strip().upper()
    if len(clean) >= 6:
        return f"{clean[:3]}****{clean[-2:]}"
    return "Not Provided"


def _safe_filename(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]", "_", (name or "file").strip())[:80]


def _safe_part(val: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", (val or "").strip()).strip("_")
    return cleaned[:40] or "NA"


def _escape_xml(text_val: str) -> str:
    return (
        (text_val or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


class AgreementService:
    _tables_ready: bool = False

    @classmethod
    def save_private_bytes(cls, storage_key: str, raw_bytes: bytes) -> str:
        """Encrypts bytes at rest and writes strictly inside PRIVATE_STORAGE_ROOT."""
        clean_key = storage_key.lstrip("/").replace("..", "")
        target = (PRIVATE_STORAGE_ROOT / clean_key).resolve()
        if not str(target).startswith(str(PRIVATE_STORAGE_ROOT.resolve())):
            raise ValueError("Invalid storage key path.")
        target.parent.mkdir(parents=True, exist_ok=True)
        encrypted = _get_fernet().encrypt(raw_bytes)
        target.write_bytes(encrypted)
        return clean_key

    @classmethod
    def read_private_bytes(cls, storage_key: str) -> bytes:
        clean_key = storage_key.lstrip("/").replace("..", "")
        target = (PRIVATE_STORAGE_ROOT / clean_key).resolve()
        if not str(target).startswith(str(PRIVATE_STORAGE_ROOT.resolve())) or not target.exists():
            raise FileNotFoundError("Protected agreement asset not found.")
        return _get_fernet().decrypt(target.read_bytes())

    @classmethod
    async def ensure_tables_and_seed(cls, db: AsyncSession) -> None:
        if not cls._tables_ready:
            try:
                conn = await db.connection()
                await conn.run_sync(
                    lambda sc: (
                        CompanyAgreementAssetModel.__table__.create(sc, checkfirst=True),
                        AgreementTemplateVersionModel.__table__.create(sc, checkfirst=True),
                        RetailerAgreementModel.__table__.create(sc, checkfirst=True),
                        AgreementAuditLogModel.__table__.create(sc, checkfirst=True),
                    )
                )
                await db.commit()
                cls._tables_ready = True
            except Exception as exc:
                logger.warning("agreement tables creation warning: %s", exc)
                await db.rollback()

        try:
            # Seed initial v1.0 Agreement from verbatim agreement.txt for Near4You (cmp_ref_id=1)
            existing_ver = (
                await db.execute(
                    select(AgreementTemplateVersionModel.agreement_template_versions_ref_id)
                    .where(AgreementTemplateVersionModel.cmp_ref_id == 1)
                    .limit(1)
                )
            ).first()
            agr_file = SEED_DIR / "agreement.txt"
            if not existing_ver and agr_file.exists():
                content = agr_file.read_text(encoding="utf-8")
                now_utc, _ = _now_utc_and_ist()
                ver = AgreementTemplateVersionModel(
                    cmp_ref_id=1,
                    version_number="1.0",
                    title="Retail Partner & Business Correspondent Agent Agreement",
                    content_text=content,
                    source_file_type="TEXT",
                    effective_date=now_utc,
                    is_active=True,
                    is_published=True,
                    legal_review_flags=DEFAULT_LEGAL_FLAGS,
                    created_by="system_seed",
                    published_by="system_seed",
                    published_at=now_utc,
                )
                db.add(ver)

            # Seed initial Company Logo for cmp_ref_id=1 if present
            existing_logo = (
                await db.execute(
                    select(CompanyAgreementAssetModel.company_agreement_assets_ref_id)
                    .where(
                        CompanyAgreementAssetModel.cmp_ref_id == 1,
                        CompanyAgreementAssetModel.asset_type == "LOGO",
                    )
                    .limit(1)
                )
            ).first()
            logo_file = SEED_DIR / "near4you_agreement_logo.png"
            if not existing_logo and logo_file.exists():
                raw_logo = logo_file.read_bytes()
                key = f"company-assets/1/agreement/logo/{uuid.uuid4().hex}_near4you_logo.png"
                cls.save_private_bytes(key, raw_logo)
                db.add(
                    CompanyAgreementAssetModel(
                        cmp_ref_id=1,
                        asset_type="LOGO",
                        file_name="near4you_agreement_logo.png",
                        mime_type="image/png",
                        file_size=len(raw_logo),
                        storage_key=key,
                        sha256_hash=hashlib.sha256(raw_logo).hexdigest(),
                        is_active=True,
                        status="ACTIVE",
                        created_by="system_seed",
                        updated_by="system_seed",
                    )
                )
            await db.commit()
        except Exception as exc:
            logger.warning("agreement seed warning: %s", exc)
            await db.rollback()

    @classmethod
    async def log_audit(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        action: str,
        actor_email: str,
        actor_role: str,
        agreement_ref_id: Optional[int] = None,
        retailer_ref_id: Optional[int] = None,
        actor_user_ref_id: Optional[int] = None,
        ip_address: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        db.add(
            AgreementAuditLogModel(
                agreement_ref_id=agreement_ref_id,
                cmp_ref_id=int(cmp_ref_id),
                retailer_ref_id=retailer_ref_id,
                action=action,
                actor_user_ref_id=actor_user_ref_id,
                actor_email=actor_email,
                actor_role=actor_role,
                ip_address=ip_address,
                details=details or {},
            )
        )

    # ------------------------------------------------------------------
    # Admin Assets: Company Logo & Director Signature
    # ------------------------------------------------------------------

    @staticmethod
    def _serialize_asset(a: CompanyAgreementAssetModel) -> Dict[str, Any]:
        return {
            "ref_id": a.company_agreement_assets_ref_id,
            "public_id": str(a.public_id),
            "cmp_ref_id": a.cmp_ref_id,
            "asset_type": a.asset_type,
            "director_name": a.director_name,
            "director_designation": a.director_designation,
            "effective_from": a.effective_from.isoformat() if a.effective_from else None,
            "effective_to": a.effective_to.isoformat() if a.effective_to else None,
            "file_name": a.file_name,
            "mime_type": a.mime_type,
            "file_size": a.file_size,
            "sha256_hash": a.sha256_hash,
            "is_active": bool(a.is_active),
            "status": a.status,
            "created_by": a.created_by,
            "updated_by": a.updated_by,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }

    @classmethod
    async def list_assets(
        cls, db: AsyncSession, cmp_ref_id: int, asset_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(CompanyAgreementAssetModel).where(CompanyAgreementAssetModel.cmp_ref_id == int(cmp_ref_id))
        if asset_type:
            stmt = stmt.where(CompanyAgreementAssetModel.asset_type == asset_type.upper())
        rows = (await db.execute(stmt.order_by(desc(CompanyAgreementAssetModel.company_agreement_assets_ref_id)))).scalars().all()
        return [cls._serialize_asset(r) for r in rows]

    @classmethod
    async def upload_asset(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        asset_type: str,
        file_name: str,
        mime_type: str,
        raw_bytes: bytes,
        actor_email: str,
        ip_address: Optional[str] = None,
        director_name: Optional[str] = None,
        director_designation: Optional[str] = None,
        effective_from: Optional[datetime] = None,
        effective_to: Optional[datetime] = None,
        activate: bool = True,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        atype = asset_type.strip().upper()
        if atype not in ("LOGO", "DIRECTOR_SIGNATURE"):
            raise ValueError("Invalid asset_type. Must be LOGO or DIRECTOR_SIGNATURE.")
        if (mime_type or "").lower() not in ALLOWED_IMAGE_MIMES:
            raise ValueError("Unsupported image format. Allowed: PNG, JPG, WEBP.")
        if not raw_bytes or len(raw_bytes) > MAX_IMAGE_BYTES:
            raise ValueError("Image must be non-empty and at most 2 MB.")
        if atype == "DIRECTOR_SIGNATURE" and (not director_name or not director_designation):
            raise ValueError("Director Name and Designation are required for Director Signature.")

        folder = "logo" if atype == "LOGO" else "director-signature"
        key = f"company-assets/{int(cmp_ref_id)}/agreement/{folder}/{uuid.uuid4().hex}_{_safe_filename(file_name)}"
        cls.save_private_bytes(key, raw_bytes)

        if activate:
            prev_active = (
                await db.execute(
                    select(CompanyAgreementAssetModel).where(
                        CompanyAgreementAssetModel.cmp_ref_id == int(cmp_ref_id),
                        CompanyAgreementAssetModel.asset_type == atype,
                        CompanyAgreementAssetModel.is_active == True,
                    )
                )
            ).scalars().all()
            for p in prev_active:
                p.is_active = False
                p.status = "ARCHIVED"
                p.updated_by = actor_email

        row = CompanyAgreementAssetModel(
            cmp_ref_id=int(cmp_ref_id),
            asset_type=atype,
            director_name=director_name.strip() if director_name else None,
            director_designation=director_designation.strip() if director_designation else None,
            effective_from=effective_from,
            effective_to=effective_to,
            file_name=_safe_filename(file_name),
            mime_type=mime_type.lower(),
            file_size=len(raw_bytes),
            storage_key=key,
            sha256_hash=hashlib.sha256(raw_bytes).hexdigest(),
            is_active=bool(activate),
            status="ACTIVE" if activate else "INACTIVE",
            created_by=actor_email,
            updated_by=actor_email,
        )
        db.add(row)
        await db.flush()
        await db.refresh(row)
        await cls.log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            action=f"UPLOAD_{atype}",
            actor_email=actor_email,
            actor_role="ADMIN",
            ip_address=ip_address,
            details={"asset_ref_id": row.ref_id, "file_name": row.file_name, "director_name": row.director_name},
        )
        await db.commit()
        return cls._serialize_asset(row)

    @classmethod
    async def toggle_asset(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        asset_ref_id: int,
        is_active: bool,
        actor_email: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        row = (
            await db.execute(
                select(CompanyAgreementAssetModel).where(
                    CompanyAgreementAssetModel.company_agreement_assets_ref_id == int(asset_ref_id),
                    CompanyAgreementAssetModel.cmp_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not row:
            raise LookupError("Agreement asset not found.")
        if is_active:
            others = (
                await db.execute(
                    select(CompanyAgreementAssetModel).where(
                        CompanyAgreementAssetModel.cmp_ref_id == int(cmp_ref_id),
                        CompanyAgreementAssetModel.asset_type == row.asset_type,
                        CompanyAgreementAssetModel.company_agreement_assets_ref_id != row.company_agreement_assets_ref_id,
                        CompanyAgreementAssetModel.is_active == True,
                    )
                )
            ).scalars().all()
            for o in others:
                o.is_active = False
                o.status = "INACTIVE"
        row.is_active = bool(is_active)
        row.status = "ACTIVE" if is_active else "DISABLED"
        row.updated_by = actor_email
        await cls.log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            action=f"TOGGLE_{row.asset_type}",
            actor_email=actor_email,
            actor_role="ADMIN",
            ip_address=ip_address,
            details={"asset_ref_id": row.ref_id, "is_active": is_active},
        )
        await db.commit()
        await db.refresh(row)
        return cls._serialize_asset(row)

    # ------------------------------------------------------------------
    # Admin Agreement Templates & Versions
    # ------------------------------------------------------------------

    @staticmethod
    def _serialize_version(v: AgreementTemplateVersionModel) -> Dict[str, Any]:
        return {
            "ref_id": v.agreement_template_versions_ref_id,
            "public_id": str(v.public_id),
            "cmp_ref_id": v.cmp_ref_id,
            "version_number": v.version_number,
            "title": v.title,
            "content_text": v.content_text,
            "source_file_type": v.source_file_type,
            "effective_date": v.effective_date.isoformat() if v.effective_date else None,
            "is_active": bool(v.is_active),
            "is_published": bool(v.is_published),
            "legal_review_flags": v.legal_review_flags,
            "created_by": v.created_by,
            "published_by": v.published_by,
            "published_at": v.published_at.isoformat() if v.published_at else None,
            "created_at": v.created_at.isoformat() if v.created_at else None,
        }

    @classmethod
    async def list_versions(cls, db: AsyncSession, cmp_ref_id: int) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        rows = (
            await db.execute(
                select(AgreementTemplateVersionModel)
                .where(AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id))
                .order_by(desc(AgreementTemplateVersionModel.agreement_template_versions_ref_id))
            )
        ).scalars().all()
        return [cls._serialize_version(r) for r in rows]

    @classmethod
    async def create_version(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        version_number: str,
        title: str,
        content_text: Optional[str],
        actor_email: str,
        effective_date: Optional[datetime] = None,
        publish_now: bool = False,
        file_name: Optional[str] = None,
        file_bytes: Optional[bytes] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        ver_str = version_number.strip()
        if not ver_str or not title.strip():
            raise ValueError("Version number and title are required.")

        dup = (
            await db.execute(
                select(AgreementTemplateVersionModel).where(
                    AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id),
                    AgreementTemplateVersionModel.version_number == ver_str,
                )
            )
        ).scalars().first()
        if dup:
            raise ValueError(f"Agreement version '{ver_str}' already exists for this company.")

        source_key = None
        source_type = "TEXT"
        extracted_text = (content_text or "").strip()

        if file_bytes and file_name:
            if len(file_bytes) > MAX_TEMPLATE_BYTES:
                raise ValueError("Template file exceeds 10 MB limit.")
            ext = Path(file_name).suffix.lower()
            if ext not in (".txt", ".docx", ".pdf"):
                raise ValueError("Unsupported template format. Allowed: .txt, .docx, .pdf")
            source_key = f"company-assets/{int(cmp_ref_id)}/agreement/templates/{uuid.uuid4().hex}_{_safe_filename(file_name)}"
            cls.save_private_bytes(source_key, file_bytes)
            if ext == ".txt":
                source_type = "TEXT"
                if not extracted_text:
                    extracted_text = file_bytes.decode("utf-8", errors="replace").strip()
            elif ext == ".docx":
                source_type = "DOCX"
                if not extracted_text:
                    import docx

                    doc = docx.Document(io.BytesIO(file_bytes))
                    extracted_text = "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
            else:
                source_type = "PDF"

        if not extracted_text:
            raise ValueError("Agreement content text is required.")

        now_utc, _ = _now_utc_and_ist()
        if publish_now:
            prev_pub = (
                await db.execute(
                    select(AgreementTemplateVersionModel).where(
                        AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id),
                        AgreementTemplateVersionModel.is_published == True,
                    )
                )
            ).scalars().all()
            for p in prev_pub:
                p.is_active = False

        row = AgreementTemplateVersionModel(
            cmp_ref_id=int(cmp_ref_id),
            version_number=ver_str,
            title=title.strip(),
            content_text=extracted_text,
            source_file_key=source_key,
            source_file_type=source_type,
            effective_date=effective_date or now_utc,
            is_active=True,
            is_published=bool(publish_now),
            legal_review_flags=DEFAULT_LEGAL_FLAGS,
            created_by=actor_email,
            published_by=actor_email if publish_now else None,
            published_at=now_utc if publish_now else None,
        )
        db.add(row)
        await db.flush()
        await db.refresh(row)
        await cls.log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            action="CREATE_TEMPLATE_VERSION",
            actor_email=actor_email,
            actor_role="ADMIN",
            ip_address=ip_address,
            details={"version_ref_id": row.ref_id, "version_number": ver_str, "published": publish_now},
        )
        await db.commit()
        return cls._serialize_version(row)

    @classmethod
    async def publish_version(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        version_ref_id: int,
        actor_email: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        row = (
            await db.execute(
                select(AgreementTemplateVersionModel).where(
                    AgreementTemplateVersionModel.agreement_template_versions_ref_id == int(version_ref_id),
                    AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not row:
            raise LookupError("Agreement version not found.")

        others = (
            await db.execute(
                select(AgreementTemplateVersionModel).where(
                    AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id),
                    AgreementTemplateVersionModel.agreement_template_versions_ref_id != row.agreement_template_versions_ref_id,
                    AgreementTemplateVersionModel.is_active == True,
                )
            )
        ).scalars().all()
        for o in others:
            o.is_active = False

        now_utc, _ = _now_utc_and_ist()
        row.is_published = True
        row.is_active = True
        row.published_by = actor_email
        row.published_at = now_utc
        await cls.log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            action="PUBLISH_TEMPLATE_VERSION",
            actor_email=actor_email,
            actor_role="ADMIN",
            ip_address=ip_address,
            details={"version_ref_id": row.ref_id, "version_number": row.version_number},
        )
        await db.commit()
        await db.refresh(row)
        return cls._serialize_version(row)

    @classmethod
    async def toggle_version(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        version_ref_id: int,
        is_active: bool,
        actor_email: str,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        row = (
            await db.execute(
                select(AgreementTemplateVersionModel).where(
                    AgreementTemplateVersionModel.agreement_template_versions_ref_id == int(version_ref_id),
                    AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not row:
            raise LookupError("Agreement version not found.")
        row.is_active = bool(is_active)
        await db.commit()
        await db.refresh(row)
        return cls._serialize_version(row)

    # ------------------------------------------------------------------
    # Retailer Profile Auto-Population & Signing
    # ------------------------------------------------------------------

    @classmethod
    async def build_retailer_snapshot(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        retailer_ref_id: int,
    ) -> Tuple[Dict[str, Any], List[str]]:
        comp = (
            await db.execute(select(CompanyModel).where(CompanyModel.company_ref_id == int(cmp_ref_id)))
        ).scalars().first()
        ret = (
            await db.execute(
                select(RetailerModel).where(
                    RetailerModel.retailer_ref_id == int(retailer_ref_id),
                    RetailerModel.company_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not ret:
            raise LookupError("Retailer profile not found for this company.")

        comp_addr = None
        if comp:
            comp_addr = (
                await db.execute(select(CompanyAddressModel).where(CompanyAddressModel.company_id == comp.public_id))
            ).scalars().first()
        ret_contact = (
            await db.execute(select(RetailerContactModel).where(RetailerContactModel.retailer_id == ret.public_id))
        ).scalars().first()
        ret_addr = (
            await db.execute(select(RetailerAddressModel).where(RetailerAddressModel.retailer_id == ret.public_id))
        ).scalars().first()
        ret_kyc = (
            await db.execute(select(RetailerKycModel).where(RetailerKycModel.retailer_id == ret.public_id))
        ).scalars().first()

        _, ist_str = _now_utc_and_ist()
        addr_parts = [
            p
            for p in [
                getattr(ret_addr, "address", None),
                getattr(ret_addr, "city", None),
                getattr(ret_addr, "state", None),
                getattr(ret_addr, "pincode", None),
            ]
            if p and str(p).strip()
        ]
        full_addr = ", ".join(addr_parts)

        snap = {
            "retailer_ref_id": ret.retailer_ref_id,
            "retailer_id": ret.retailer_code,
            "retailer_name": ret.owner_name or ret.legal_name or ret.store_name or "",
            "business_name": ret.store_name or ret.legal_name or ret.owner_name or "",
            "registered_business_address": full_addr,
            "retail_outlet_address": full_addr,
            "mobile_number": getattr(ret_contact, "mobile", None) or "",
            "email_address": getattr(ret_contact, "email", None) or "",
            "pan_masked": _mask_pan(getattr(ret_kyc, "pan_number", None)),
            "gstin": getattr(ret_kyc, "gst_number", None) or "Not Applicable",
            "company_ref_id": int(cmp_ref_id),
            "company_name": comp.display_name or comp.company_name if comp else "Company",
            "company_legal_name": comp.legal_name or comp.company_name if comp else "SATHUS Technology Private Limited",
            "company_address": (
                f"{comp_addr.address or ''} {comp_addr.city or ''} {comp_addr.state or ''} {comp_addr.pincode or ''}".strip()
                if comp_addr
                else "Pl No. 8/47, Sri Ambal Nagar Annexe, Kovur, Chennai - 600 228"
            ),
            "agreement_date_ist": ist_str,
        }
        missing: List[str] = []
        if not snap["retailer_name"].strip():
            missing.append("Retailer Name")
        if not snap["mobile_number"].strip():
            missing.append("Mobile Number")
        if not snap["email_address"].strip():
            missing.append("Email Address")
        return snap, missing

    @staticmethod
    def _serialize_agreement(a: RetailerAgreementModel) -> Dict[str, Any]:
        return {
            "ref_id": a.retailer_agreements_ref_id,
            "public_id": str(a.public_id),
            "agreement_reference": a.agreement_reference,
            "cmp_ref_id": a.cmp_ref_id,
            "user_type_ref_id": a.user_type_ref_id,
            "user_ref_id": a.user_ref_id,
            "retailer_ref_id": a.retailer_ref_id,
            "agreement_version_ref_id": a.agreement_version_ref_id,
            "version_number": a.version_number,
            "status": a.status,
            "retailer_snapshot": a.retailer_snapshot,
            "retailer_accepted": bool(a.retailer_accepted),
            "retailer_signed_at": a.retailer_signed_at.isoformat() if a.retailer_signed_at else None,
            "retailer_signed_ist": a.retailer_signed_ist,
            "director_name": a.director_name,
            "director_designation": a.director_designation,
            "company_approved_by": a.company_approved_by,
            "company_signed_at": a.company_signed_at.isoformat() if a.company_signed_at else None,
            "company_signed_ist": a.company_signed_ist,
            "rejected_reason": a.rejected_reason,
            "has_executed_pdf": bool(a.executed_pdf_key),
            "pdf_sha256": a.pdf_sha256,
            "created_at": a.created_at.isoformat() if a.created_at else None,
            "updated_at": a.updated_at.isoformat() if a.updated_at else None,
        }

    @classmethod
    async def get_retailer_portal_state(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        retailer_ref_id: int,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        active_ver = (
            await db.execute(
                select(AgreementTemplateVersionModel)
                .where(
                    AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id),
                    AgreementTemplateVersionModel.is_published == True,
                    AgreementTemplateVersionModel.is_active == True,
                )
                .order_by(desc(AgreementTemplateVersionModel.agreement_template_versions_ref_id))
            )
        ).scalars().first()

        active_logo = (
            await db.execute(
                select(CompanyAgreementAssetModel)
                .where(
                    CompanyAgreementAssetModel.cmp_ref_id == int(cmp_ref_id),
                    CompanyAgreementAssetModel.asset_type == "LOGO",
                    CompanyAgreementAssetModel.is_active == True,
                )
                .order_by(desc(CompanyAgreementAssetModel.company_agreement_assets_ref_id))
            )
        ).scalars().first()

        snap, missing = await cls.build_retailer_snapshot(
            db, cmp_ref_id=cmp_ref_id, retailer_ref_id=retailer_ref_id
        )

        agreements = (
            await db.execute(
                select(RetailerAgreementModel)
                .where(
                    RetailerAgreementModel.cmp_ref_id == int(cmp_ref_id),
                    RetailerAgreementModel.retailer_ref_id == int(retailer_ref_id),
                )
                .order_by(desc(RetailerAgreementModel.retailer_agreements_ref_id))
            )
        ).scalars().all()

        current_agr = None
        if active_ver:
            current_agr = next(
                (a for a in agreements if a.agreement_version_ref_id == active_ver.agreement_template_versions_ref_id),
                None,
            )

        return {
            "has_active_agreement": active_ver is not None,
            "requires_signature": bool(
                active_ver and (current_agr is None or current_agr.status in ("DRAFT", "PENDING_RETAILER_SIGNATURE", "REJECTED"))
            ),
            "active_version": cls._serialize_version(active_ver) if active_ver else None,
            "has_company_logo": active_logo is not None,
            "retailer_details": snap,
            "missing_mandatory_fields": missing,
            "current_agreement": cls._serialize_agreement(current_agr) if current_agr else None,
            "history": [cls._serialize_agreement(a) for a in agreements],
        }

    @classmethod
    async def sign_retailer_agreement(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_ref_id: int,
        accepted: bool,
        signature_base64: str,
        actor_email: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        if not accepted:
            raise ValueError("You must explicitly accept the Agreement Terms and Self-Declaration before signing.")

        active_ver = (
            await db.execute(
                select(AgreementTemplateVersionModel)
                .where(
                    AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id),
                    AgreementTemplateVersionModel.is_published == True,
                    AgreementTemplateVersionModel.is_active == True,
                )
                .order_by(desc(AgreementTemplateVersionModel.agreement_template_versions_ref_id))
            )
        ).scalars().first()
        if not active_ver:
            raise LookupError("No active published agreement version found for this company.")

        snap, missing = await cls.build_retailer_snapshot(
            db, cmp_ref_id=cmp_ref_id, retailer_ref_id=retailer_ref_id
        )
        if missing:
            raise ValueError(f"Mandatory retailer profile fields missing: {', '.join(missing)}")

        raw_sig = _decode_signature_base64(signature_base64)
        existing = (
            await db.execute(
                select(RetailerAgreementModel).where(
                    RetailerAgreementModel.cmp_ref_id == int(cmp_ref_id),
                    RetailerAgreementModel.retailer_ref_id == int(retailer_ref_id),
                    RetailerAgreementModel.agreement_version_ref_id == active_ver.agreement_template_versions_ref_id,
                )
            )
        ).scalars().first()

        if existing and existing.status in ("RETAILER_SIGNED", "PENDING_COMPANY_APPROVAL", "COMPANY_APPROVED", "FULLY_EXECUTED"):
            raise ValueError("You have already signed this agreement version.")

        now_utc, ist_str = _now_utc_and_ist()
        if existing:
            agr = existing
        else:
            agr_ref = f"AGR-{cmp_ref_id}-{retailer_ref_id}-{uuid.uuid4().hex[:8].upper()}"
            agr = RetailerAgreementModel(
                agreement_reference=agr_ref,
                cmp_ref_id=int(cmp_ref_id),
                user_type_ref_id=int(user_type_ref_id),
                user_ref_id=int(user_ref_id),
                retailer_ref_id=int(retailer_ref_id),
                agreement_version_ref_id=active_ver.agreement_template_versions_ref_id,
                version_number=active_ver.version_number,
            )
            db.add(agr)
            await db.flush()
            await db.refresh(agr)

        sig_key = f"retailer-agreements/{int(cmp_ref_id)}/{int(retailer_ref_id)}/{agr.ref_id}/retailer-signature/{uuid.uuid4().hex}.png"
        cls.save_private_bytes(sig_key, raw_sig)

        snap["agreement_date_ist"] = ist_str
        agr.retailer_snapshot = snap
        agr.agreement_content_snapshot = active_ver.content_text
        agr.retailer_accepted = True
        agr.retailer_signature_key = sig_key
        agr.retailer_signed_at = now_utc
        agr.retailer_signed_ist = ist_str
        agr.retailer_ip_address = ip_address
        agr.retailer_user_agent = (user_agent or "")[:500]
        agr.status = "PENDING_COMPANY_APPROVAL"
        agr.rejected_reason = None

        await cls.log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            agreement_ref_id=agr.ref_id,
            retailer_ref_id=retailer_ref_id,
            action="RETAILER_SIGNED",
            actor_user_ref_id=user_ref_id,
            actor_email=actor_email,
            actor_role="RETAILER",
            ip_address=ip_address,
            details={"version_number": active_ver.version_number, "signed_ist": ist_str},
        )
        await db.commit()
        await db.refresh(agr)
        return cls._serialize_agreement(agr)

    # ------------------------------------------------------------------
    # Admin Agreement Dashboard, Approval, Rejection & PDF Generation
    # ------------------------------------------------------------------

    @classmethod
    async def list_agreements(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: Optional[int] = None,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(RetailerAgreementModel)
        if cmp_ref_id is not None:
            stmt = stmt.where(RetailerAgreementModel.cmp_ref_id == int(cmp_ref_id))
        if status_filter and status_filter.upper() != "ALL":
            stmt = stmt.where(RetailerAgreementModel.status == status_filter.upper())
        if date_from:
            stmt = stmt.where(RetailerAgreementModel.created_at >= datetime.fromisoformat(f"{date_from}T00:00:00+00:00"))
        if date_to:
            stmt = stmt.where(RetailerAgreementModel.created_at <= datetime.fromisoformat(f"{date_to}T23:59:59+00:00"))

        rows = (await db.execute(stmt.order_by(desc(RetailerAgreementModel.retailer_agreements_ref_id)).limit(limit))).scalars().all()
        items = [cls._serialize_agreement(r) for r in rows]
        if search and search.strip():
            q = search.strip().lower()
            items = [
                it
                for it in items
                if q in (it.get("agreement_reference") or "").lower()
                or q in str((it.get("retailer_snapshot") or {}).get("retailer_id") or "").lower()
                or q in str((it.get("retailer_snapshot") or {}).get("retailer_name") or "").lower()
                or q in str((it.get("retailer_snapshot") or {}).get("business_name") or "").lower()
            ]
        return items

    @classmethod
    async def approve_agreement(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        agreement_ref_id: int,
        actor_email: str,
        actor_user_ref_id: Optional[int] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        agr = (
            await db.execute(
                select(RetailerAgreementModel).where(
                    RetailerAgreementModel.retailer_agreements_ref_id == int(agreement_ref_id),
                    RetailerAgreementModel.cmp_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not agr:
            raise LookupError("Retailer agreement not found.")
        if agr.status == "FULLY_EXECUTED":
            raise ValueError("Agreement is already fully executed and immutable.")
        if agr.status not in ("RETAILER_SIGNED", "PENDING_COMPANY_APPROVAL"):
            raise ValueError(f"Agreement cannot be approved from status '{agr.status}'.")

        director_asset = (
            await db.execute(
                select(CompanyAgreementAssetModel)
                .where(
                    CompanyAgreementAssetModel.cmp_ref_id == int(cmp_ref_id),
                    CompanyAgreementAssetModel.asset_type == "DIRECTOR_SIGNATURE",
                    CompanyAgreementAssetModel.is_active == True,
                )
                .order_by(desc(CompanyAgreementAssetModel.company_agreement_assets_ref_id))
            )
        ).scalars().first()
        if not director_asset:
            raise ValueError("Active Director Signature must be uploaded before approving agreements.")

        logo_asset = (
            await db.execute(
                select(CompanyAgreementAssetModel)
                .where(
                    CompanyAgreementAssetModel.cmp_ref_id == int(cmp_ref_id),
                    CompanyAgreementAssetModel.asset_type == "LOGO",
                    CompanyAgreementAssetModel.is_active == True,
                )
                .order_by(desc(CompanyAgreementAssetModel.company_agreement_assets_ref_id))
            )
        ).scalars().first()

        now_utc, ist_str = _now_utc_and_ist()
        dir_sig_bytes = cls.read_private_bytes(director_asset.storage_key)
        comp_sig_key = f"retailer-agreements/{int(cmp_ref_id)}/{agr.retailer_ref_id}/{agr.ref_id}/company-signature/{uuid.uuid4().hex}.png"
        cls.save_private_bytes(comp_sig_key, dir_sig_bytes)

        agr.director_asset_ref_id = director_asset.ref_id
        agr.director_name = director_asset.director_name
        agr.director_designation = director_asset.director_designation
        agr.company_signature_key = comp_sig_key
        agr.company_logo_key = logo_asset.storage_key if logo_asset else None
        agr.company_approved_by = actor_email
        agr.company_signed_at = now_utc
        agr.company_signed_ist = ist_str
        agr.status = "FULLY_EXECUTED"

        # Generate immutable AES-256 PAN-encrypted executed PDF & SHA-256
        norm_pan = await cls.resolve_normalized_pan(
            db, cmp_ref_id=cmp_ref_id, retailer_ref_id=agr.retailer_ref_id
        )
        snap = dict(agr.retailer_snapshot or {})
        if not snap.get("pan_masked") or snap.get("pan_masked") == "Not Provided":
            snap["pan_masked"] = _mask_pan(norm_pan)
            agr.retailer_snapshot = snap
        raw_pdf_bytes = cls.build_agreement_pdf(
            agr=agr,
            logo_bytes=cls.read_private_bytes(logo_asset.storage_key) if logo_asset else None,
            retailer_sig_bytes=cls.read_private_bytes(agr.retailer_signature_key) if agr.retailer_signature_key else None,
            director_sig_bytes=dir_sig_bytes,
            include_company_countersign=True,
        )
        pdf_bytes = cls.encrypt_pdf_aes256(raw_pdf_bytes, norm_pan)
        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
        pdf_key = f"retailer-agreements/{int(cmp_ref_id)}/{agr.retailer_ref_id}/{agr.ref_id}/executed-pdf/{agr.agreement_reference}.pdf"
        cls.save_private_bytes(pdf_key, pdf_bytes)

        agr.executed_pdf_key = pdf_key
        agr.pdf_sha256 = pdf_sha

        await cls.log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            agreement_ref_id=agr.ref_id,
            retailer_ref_id=agr.retailer_ref_id,
            action="COMPANY_APPROVED_AND_EXECUTED",
            actor_user_ref_id=actor_user_ref_id,
            actor_email=actor_email,
            actor_role="ADMIN",
            ip_address=ip_address,
            details={"director_name": director_asset.director_name, "pdf_sha256": pdf_sha, "signed_ist": ist_str},
        )
        await db.commit()
        await db.refresh(agr)
        return cls._serialize_agreement(agr)

    @classmethod
    async def reject_agreement(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        agreement_ref_id: int,
        reason: str,
        actor_email: str,
        actor_user_ref_id: Optional[int] = None,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables_and_seed(db)
        agr = (
            await db.execute(
                select(RetailerAgreementModel).where(
                    RetailerAgreementModel.retailer_agreements_ref_id == int(agreement_ref_id),
                    RetailerAgreementModel.cmp_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not agr:
            raise LookupError("Retailer agreement not found.")
        if agr.status == "FULLY_EXECUTED":
            raise ValueError("Fully executed agreement cannot be rejected.")
        agr.status = "REJECTED"
        agr.rejected_reason = (reason or "Rejected by Admin").strip()
        await cls.log_audit(
            db,
            cmp_ref_id=cmp_ref_id,
            agreement_ref_id=agr.ref_id,
            retailer_ref_id=agr.retailer_ref_id,
            action="COMPANY_REJECTED",
            actor_user_ref_id=actor_user_ref_id,
            actor_email=actor_email,
            actor_role="ADMIN",
            ip_address=ip_address,
            details={"reason": agr.rejected_reason},
        )
        await db.commit()
        await db.refresh(agr)
        return cls._serialize_agreement(agr)

    @classmethod
    async def get_download_pdf_bytes(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        agreement_ref_id: Optional[int] = None,
        retailer_ref_id: Optional[int] = None,
        actor_email: str,
        actor_role: str,
        ip_address: Optional[str] = None,
    ) -> Tuple[bytes, str, Optional[str]]:
        await cls.ensure_tables_and_seed(db)
        agr = None
        if agreement_ref_id is not None:
            stmt = select(RetailerAgreementModel).where(
                RetailerAgreementModel.retailer_agreements_ref_id == int(agreement_ref_id),
                RetailerAgreementModel.cmp_ref_id == int(cmp_ref_id),
            )
            if retailer_ref_id is not None:
                stmt = stmt.where(RetailerAgreementModel.retailer_ref_id == int(retailer_ref_id))
            agr = (await db.execute(stmt)).scalars().first()
        elif retailer_ref_id is not None:
            agr = (
                await db.execute(
                    select(RetailerAgreementModel)
                    .where(
                        RetailerAgreementModel.cmp_ref_id == int(cmp_ref_id),
                        RetailerAgreementModel.retailer_ref_id == int(retailer_ref_id),
                    )
                    .order_by(desc(RetailerAgreementModel.retailer_agreements_ref_id))
                )
            ).scalars().first()

        if agr and agr.executed_pdf_key and agr.status == "FULLY_EXECUTED":
            norm_pan = await cls.resolve_normalized_pan(
                db, cmp_ref_id=cmp_ref_id, retailer_ref_id=agr.retailer_ref_id
            )
            pdf_bytes = cls.read_private_bytes(agr.executed_pdf_key)
            if not PdfReader(io.BytesIO(pdf_bytes)).is_encrypted:
                pdf_bytes = cls.encrypt_pdf_aes256(pdf_bytes, norm_pan)
            fname = cls.build_pdf_filename(agr, agr.retailer_snapshot or {})
            await cls.log_audit(
                db,
                cmp_ref_id=cmp_ref_id,
                agreement_ref_id=agr.ref_id,
                retailer_ref_id=agr.retailer_ref_id,
                action="PDF_DOWNLOADED",
                actor_email=actor_email,
                actor_role=actor_role,
                ip_address=ip_address,
                details={"sha256": agr.pdf_sha256, "encrypted": True},
            )
            await db.commit()
            return pdf_bytes, fname, agr.pdf_sha256

        target_ret_ref = int(agr.retailer_ref_id if agr else (retailer_ref_id or 0))
        norm_pan = await cls.resolve_normalized_pan(
            db, cmp_ref_id=cmp_ref_id, retailer_ref_id=target_ret_ref
        )

        # If not yet executed, generate an unsigned/pending preview PDF using active version + retailer snapshot
        active_ver = (
            await db.execute(
                select(AgreementTemplateVersionModel)
                .where(
                    AgreementTemplateVersionModel.cmp_ref_id == int(cmp_ref_id),
                    AgreementTemplateVersionModel.is_published == True,
                    AgreementTemplateVersionModel.is_active == True,
                )
                .order_by(desc(AgreementTemplateVersionModel.agreement_template_versions_ref_id))
            )
        ).scalars().first()
        if not active_ver:
            raise LookupError("No active agreement found for PDF generation.")

        logo_asset = (
            await db.execute(
                select(CompanyAgreementAssetModel)
                .where(
                    CompanyAgreementAssetModel.cmp_ref_id == int(cmp_ref_id),
                    CompanyAgreementAssetModel.asset_type == "LOGO",
                    CompanyAgreementAssetModel.is_active == True,
                )
                .order_by(desc(CompanyAgreementAssetModel.company_agreement_assets_ref_id))
            )
        ).scalars().first()

        snap = dict(agr.retailer_snapshot if agr else (await cls.build_retailer_snapshot(db, cmp_ref_id=cmp_ref_id, retailer_ref_id=int(retailer_ref_id or 0)))[0])
        if not snap.get("pan_masked") or snap.get("pan_masked") == "Not Provided":
            snap["pan_masked"] = _mask_pan(norm_pan)
        preview_agr = agr or RetailerAgreementModel(
            agreement_reference=f"PREVIEW-{cmp_ref_id}-{retailer_ref_id or 0}",
            cmp_ref_id=int(cmp_ref_id),
            user_type_ref_id=2,
            user_ref_id=int(retailer_ref_id or 0),
            retailer_ref_id=int(retailer_ref_id or 0),
            agreement_version_ref_id=active_ver.ref_id,
            version_number=active_ver.version_number,
            status="PENDING_RETAILER_SIGNATURE",
            retailer_snapshot=snap,
            agreement_content_snapshot=active_ver.content_text,
        )
        raw_pdf_bytes = cls.build_agreement_pdf(
            agr=preview_agr,
            logo_bytes=cls.read_private_bytes(logo_asset.storage_key) if logo_asset else None,
            retailer_sig_bytes=cls.read_private_bytes(agr.retailer_signature_key) if (agr and agr.retailer_signature_key) else None,
            director_sig_bytes=None,
            include_company_countersign=False,
        )
        pdf_bytes = cls.encrypt_pdf_aes256(raw_pdf_bytes, norm_pan)
        fname = cls.build_pdf_filename(preview_agr, snap)
        return pdf_bytes, fname, None

    @classmethod
    async def resolve_normalized_pan(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        retailer_ref_id: int,
    ) -> str:
        """Retrieves retailer PAN from verified KYC record and normalizes to UPPERCASE without spaces."""
        ret = (
            await db.execute(
                select(RetailerModel).where(
                    RetailerModel.retailer_ref_id == int(retailer_ref_id),
                    RetailerModel.company_ref_id == int(cmp_ref_id),
                )
            )
        ).scalars().first()
        if not ret:
            raise LookupError("Retailer record not found for PAN verification.")
        kyc = (
            await db.execute(select(RetailerKycModel).where(RetailerKycModel.retailer_id == ret.public_id))
        ).scalars().first()
        raw_pan = getattr(kyc, "pan_number", None) if kyc else None
        norm_pan = re.sub(r"\s+", "", (raw_pan or "")).strip().upper()
        if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", norm_pan):
            raise ValueError(
                "Valid registered PAN number is required to generate your password-protected agreement PDF. Please update and verify your KYC information."
            )
        return norm_pan

    @staticmethod
    def encrypt_pdf_aes256(raw_pdf_bytes: bytes, user_password: str) -> bytes:
        """Applies AES-256 encryption and verifies decryption before returning."""
        if not user_password:
            raise ValueError("PDF password cannot be empty.")
        reader = PdfReader(io.BytesIO(raw_pdf_bytes))
        writer = PdfWriter()
        writer.append_pages_from_reader(reader)
        owner_password = secrets.token_urlsafe(32)
        writer.encrypt(
            user_password=user_password,
            owner_password=owner_password,
            algorithm="AES-256",
            permissions_flag=UserAccessPermissions.PRINT,
        )
        out = io.BytesIO()
        writer.write(out)
        enc_bytes = out.getvalue()

        verify = PdfReader(io.BytesIO(enc_bytes))
        if not verify.is_encrypted:
            raise RuntimeError("PDF encryption verification failed: output is not encrypted.")
        if verify.decrypt(user_password) == 0:
            raise RuntimeError("PDF encryption verification failed: user password could not decrypt.")
        return enc_bytes

    @staticmethod
    def build_pdf_filename(agr: RetailerAgreementModel, snap: Dict[str, Any]) -> str:
        r_name = _safe_part(str(snap.get("retailer_name") or snap.get("business_name") or "Retailer"))
        r_id = _safe_part(str(snap.get("retailer_id") or agr.retailer_ref_id))
        a_ref = _safe_part(agr.agreement_reference)
        return f"Retailer_Agreement_{r_name}_{r_id}_{a_ref}_Signed.pdf"

    @classmethod
    def build_agreement_pdf(
        cls,
        *,
        agr: RetailerAgreementModel,
        logo_bytes: Optional[bytes],
        retailer_sig_bytes: Optional[bytes],
        director_sig_bytes: Optional[bytes],
        include_company_countersign: bool,
    ) -> bytes:
        snap = agr.retailer_snapshot or {}
        comp_legal = snap.get("company_legal_name") or "SATHUS Technology Private Limited"
        comp_addr = snap.get("company_address") or "Pl No. 8/47, Sri Ambal Nagar Annexe, Kovur, Chennai - 600 228"
        buf = io.BytesIO()

        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=16 * mm,
            rightMargin=16 * mm,
            topMargin=20 * mm,
            bottomMargin=18 * mm,
            title=f"Retailer Agreement {agr.agreement_reference}",
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("AgrTitle", parent=styles["Heading1"], fontSize=13, leading=16, textColor=colors.HexColor("#A20A3A"), spaceAfter=4)
        sub_style = ParagraphStyle("AgrSub", parent=styles["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#475569"))
        body_style = ParagraphStyle("AgrBody", parent=styles["Normal"], fontSize=8.8, leading=12.5, spaceAfter=4, alignment=4)
        label_style = ParagraphStyle("AgrLabel", parent=styles["Normal"], fontSize=8.5, leading=11.5, textColor=colors.HexColor("#0F172A"))

        story: List[Any] = []

        # Header block with Company Logo + Legal Name + Reference
        logo_flow: Any = ""
        if logo_bytes:
            try:
                logo_flow = RLImage(io.BytesIO(logo_bytes), width=18 * mm, height=18 * mm, kind="proportional")
            except Exception:
                logo_flow = ""

        header_info = Paragraph(
            f"<b>{_escape_xml(comp_legal)}</b><br/>"
            f"<font size=8 color='#475569'>{_escape_xml(comp_addr)}</font><br/>"
            f"<font size=8 color='#A20A3A'><b>Agreement Ref:</b> {_escape_xml(agr.agreement_reference)} | "
            f"<b>Version:</b> v{_escape_xml(agr.version_number)} | <b>Status:</b> {_escape_xml(agr.status)}</font>",
            label_style,
        )
        hdr_tbl = Table([[logo_flow, header_info]], colWidths=[22 * mm, 154 * mm])
        hdr_tbl.setStyle(
            TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 0), (-1, -1), 1.2, colors.HexColor("#A20A3A")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ])
        )
        story.append(hdr_tbl)
        story.append(Spacer(1, 5 * mm))
        story.append(Paragraph("RETAIL PARTNER &amp; BUSINESS CORRESPONDENT AGENT AGREEMENT", title_style))
        story.append(Spacer(1, 2 * mm))

        # Auto-populated Retailer Details Table
        ret_rows = [
            [Paragraph("<b>Retailer Name</b>", label_style), Paragraph(_escape_xml(str(snap.get("retailer_name") or "-")), sub_style),
             Paragraph("<b>Retailer ID</b>", label_style), Paragraph(_escape_xml(str(snap.get("retailer_id") or "-")), sub_style)],
            [Paragraph("<b>Business Name</b>", label_style), Paragraph(_escape_xml(str(snap.get("business_name") or "-")), sub_style),
             Paragraph("<b>Agreement Date</b>", label_style), Paragraph(_escape_xml(str(snap.get("agreement_date_ist") or "-")), sub_style)],
            [Paragraph("<b>Mobile Number</b>", label_style), Paragraph(_escape_xml(str(snap.get("mobile_number") or "-")), sub_style),
             Paragraph("<b>Email Address</b>", label_style), Paragraph(_escape_xml(str(snap.get("email_address") or "-")), sub_style)],
            [Paragraph("<b>PAN (Masked)</b>", label_style), Paragraph(_escape_xml(str(snap.get("pan_masked") or "-")), sub_style),
             Paragraph("<b>GSTIN</b>", label_style), Paragraph(_escape_xml(str(snap.get("gstin") or "-")), sub_style)],
            [Paragraph("<b>Outlet Address</b>", label_style), Paragraph(_escape_xml(str(snap.get("retail_outlet_address") or "-")), sub_style),
             Paragraph("<b>Company Ref</b>", label_style), Paragraph(f"#{agr.cmp_ref_id}", sub_style)],
        ]
        ret_tbl = Table(ret_rows, colWidths=[30 * mm, 58 * mm, 30 * mm, 58 * mm])
        ret_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#FAF8F9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#FAF8F9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ])
        )
        story.append(ret_tbl)
        story.append(Spacer(1, 5 * mm))

        # Verbatim Agreement Body
        content = agr.agreement_content_snapshot or ""
        for para in content.splitlines():
            line = para.strip()
            if not line:
                story.append(Spacer(1, 2 * mm))
            else:
                story.append(Paragraph(_escape_xml(line), body_style))

        story.append(Spacer(1, 8 * mm))

        # Signature Section (KeepTogether so signature image is never separated from name & timestamp)
        ret_sig_img: Any = Paragraph("<i>Pending Retailer Signature</i>", sub_style)
        if retailer_sig_bytes:
            try:
                ret_sig_img = RLImage(io.BytesIO(retailer_sig_bytes), width=42 * mm, height=16 * mm, kind="proportional")
            except Exception:
                ret_sig_img = Paragraph("<i>[Signature Captured]</i>", sub_style)

        dir_sig_img: Any = Paragraph("<i>Pending Company Approval</i>", sub_style)
        if include_company_countersign and director_sig_bytes:
            try:
                dir_sig_img = RLImage(io.BytesIO(director_sig_bytes), width=42 * mm, height=16 * mm, kind="proportional")
            except Exception:
                dir_sig_img = Paragraph("<i>[Authorized Signature]</i>", sub_style)

        ret_block = Paragraph(
            f"<b>Retailer Signature</b><br/>"
            f"Name: {_escape_xml(str(snap.get('retailer_name') or '-'))}<br/>"
            f"Retailer ID: {_escape_xml(str(snap.get('retailer_id') or '-'))}<br/>"
            f"Signed At: {_escape_xml(str(agr.retailer_signed_ist or 'Pending'))}<br/>"
            f"IP: {_escape_xml(str(agr.retailer_ip_address or '-'))}",
            sub_style,
        )
        dir_block = Paragraph(
            f"<b>For and on behalf of {_escape_xml(comp_legal)}</b><br/>"
            f"Director: {_escape_xml(str(agr.director_name or 'Pending Approval'))}<br/>"
            f"Designation: {_escape_xml(str(agr.director_designation or '-'))}<br/>"
            f"Countersigned At: {_escape_xml(str(agr.company_signed_ist or 'Pending'))}",
            sub_style,
        )

        sig_tbl = Table(
            [[ret_sig_img, dir_sig_img], [ret_block, dir_block]],
            colWidths=[88 * mm, 88 * mm],
        )
        sig_tbl.setStyle(
            TableStyle([
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ])
        )
        story.append(KeepTogether([sig_tbl]))

        def _draw_footer(canvas_obj, _doc):
            canvas_obj.saveState()
            canvas_obj.setFont("Helvetica", 7.5)
            canvas_obj.setFillColor(colors.HexColor("#64748B"))
            canvas_obj.drawString(16 * mm, 10 * mm, f"Ref: {agr.agreement_reference} | Version v{agr.version_number}")
            canvas_obj.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {canvas_obj.getPageNumber()}")
            canvas_obj.restoreState()

        doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
        return buf.getvalue()

    @classmethod
    async def list_audit_logs(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        agreement_ref_id: Optional[int] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        await cls.ensure_tables_and_seed(db)
        stmt = select(AgreementAuditLogModel).where(AgreementAuditLogModel.cmp_ref_id == int(cmp_ref_id))
        if agreement_ref_id is not None:
            stmt = stmt.where(AgreementAuditLogModel.agreement_ref_id == int(agreement_ref_id))
        rows = (await db.execute(stmt.order_by(desc(AgreementAuditLogModel.agreement_audit_logs_ref_id)).limit(limit))).scalars().all()
        return [
            {
                "ref_id": r.agreement_audit_logs_ref_id,
                "agreement_ref_id": r.agreement_ref_id,
                "action": r.action,
                "actor_email": r.actor_email,
                "actor_role": r.actor_role,
                "ip_address": r.ip_address,
                "details": r.details,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


def _decode_signature_base64(sig_b64: str) -> bytes:
    val = (sig_b64 or "").strip()
    if not val:
        raise ValueError("Signature image is required.")
    if "," in val and val.startswith("data:"):
        val = val.split(",", 1)[1]
    try:
        raw = base64.b64decode(val, validate=True)
    except Exception:
        raise ValueError("Invalid base64 signature payload.")
    if len(raw) < 150 or len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Signature image must be a valid non-empty PNG/JPG under 2 MB.")
    return raw
