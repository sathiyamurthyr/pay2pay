"""
Customer Digital Identity Card Service
=======================================
- Issues opaque, non-guessable QR tokens bound to (company_ref_id, customer_id).
- Validates & resolves QR tokens server-side with rate limiting, revocation, and company isolation.
- Generates scannable QR PNG, high-res 1200x760 branded Card PNG (Pillow), and Card PDF (ReportLab).
- Never exposes full PAN, Aadhaar, email, or full mobile number on public QR endpoints.
"""

import io
import logging
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import qrcode
from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.company_resolver import COMPANY_MAPPINGS, COMPANY_REF_TO_CODE
from app.infrastructure.db.customer_models import CustomerModel
from app.infrastructure.db.ekyc_models import CustomerIdentityVerificationTxnModel
from app.infrastructure.db.models import AuditLogModel

logger = logging.getLogger("customer_identity_card")

# Simple in-memory per-IP rate limit: max 30 lookups per 60s
_QR_RATE_LIMIT: Dict[str, list[float]] = {}
QR_RATE_LIMIT_MAX = 30
QR_RATE_LIMIT_WINDOW = 60.0


def _check_rate_limit(ip_address: str) -> None:
    now = time.time()
    bucket = [t for t in _QR_RATE_LIMIT.get(ip_address, []) if now - t < QR_RATE_LIMIT_WINDOW]
    if len(bucket) >= QR_RATE_LIMIT_MAX:
        raise HTTPException(status_code=429, detail="Too many verification requests. Please try again shortly.")
    bucket.append(now)
    _QR_RATE_LIMIT[ip_address] = bucket


def _mask_mobile(mobile: Optional[str]) -> str:
    clean = "".join(filter(str.isdigit, mobile or ""))[-10:]
    if len(clean) != 10:
        return "XXXXXX0000"
    return f"XXXXXX{clean[-4:]}"


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (162, 10, 58)) -> tuple[int, int, int]:
    clean = (hex_color or "").strip().lstrip("#")
    if len(clean) == 6:
        try:
            return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))
        except ValueError:
            pass
    return fallback


async def _get_company_branding(db: AsyncSession, company_ref_id: int) -> Dict[str, Any]:
    comp_code = COMPANY_REF_TO_CODE.get(company_ref_id, "NEAR4YOU")
    base = dict(COMPANY_MAPPINGS.get(comp_code, COMPANY_MAPPINGS["NEAR4YOU"]))
    try:
        res = await db.execute(
            text(
                """
                SELECT cb.display_name, cb.primary_colour, cb.secondary_colour, cb.logo_url, c.company_name
                FROM public.company c
                LEFT JOIN public.company_branding cb ON cb.company_id = c.public_id
                WHERE c.company_ref_id = :cref AND c.is_deleted = false
                LIMIT 1
                """
            ),
            {"cref": company_ref_id},
        )
        row = res.fetchone()
        if row:
            if row[0]:
                base["display_name"] = row[0]
            if row[1]:
                base["primary_colour"] = row[1]
            if row[2]:
                base["secondary_colour"] = row[2]
            if row[3]:
                base["logo_url"] = row[3]
            if row[4]:
                base["company_name"] = row[4]
    except Exception:
        pass
    return base


class CustomerIdentityCardService:
    """Service for opaque QR tokens, public verification, and PNG/PDF card generation."""

    @classmethod
    def generate_opaque_token(cls) -> str:
        return f"CID-{secrets.token_urlsafe(24)}"

    @classmethod
    async def ensure_qr_token_for_txn(
        cls, db: AsyncSession, txn_row: CustomerIdentityVerificationTxnModel
    ) -> str:
        if not txn_row.qr_token:
            txn_row.qr_token = cls.generate_opaque_token()
            await db.flush()
        return txn_row.qr_token

    @classmethod
    async def issue_token_for_customer(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        tenant_id: uuid.UUID,
        customer_id: uuid.UUID,
        mobile_number: str,
        verified_name: str,
        verification_method: str = "AADHAAR",
    ) -> str:
        """Issue or reuse an opaque QR token for an existing verified customer (e.g. Aadhaar flow)."""
        stmt = (
            select(CustomerIdentityVerificationTxnModel)
            .where(
                CustomerIdentityVerificationTxnModel.customer_id == customer_id,
                CustomerIdentityVerificationTxnModel.company_ref_id == company_ref_id,
                CustomerIdentityVerificationTxnModel.qr_revoked == False,
            )
            .order_by(CustomerIdentityVerificationTxnModel.created_at.desc())
        )
        existing = (await db.execute(stmt)).scalars().first()
        if existing:
            return await cls.ensure_qr_token_for_txn(db, existing)

        token = cls.generate_opaque_token()
        row = CustomerIdentityVerificationTxnModel(
            public_id=uuid.uuid4(),
            company_ref_id=company_ref_id,
            tenant_id=tenant_id,
            customer_id=customer_id,
            mobile_number="".join(filter(str.isdigit, mobile_number or ""))[-10:] or "0000000000",
            verification_method=verification_method.upper(),
            masked_identifier="VERIFIED",
            identifier_hash=secrets.token_hex(16),
            idempotency_key=f"QR-{customer_id}-{int(time.time())}",
            charge_amount=0.0,
            verification_status="VERIFIED",
            verified_name=verified_name,
            qr_token=token,
        )
        db.add(row)
        await db.commit()
        return token

    @classmethod
    async def resolve_public_qr_token(
        cls,
        db: AsyncSession,
        token: str,
        request_company_ref: Optional[int] = None,
        ip_address: str = "127.0.0.1",
        user_agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        _check_rate_limit(ip_address or "127.0.0.1")

        clean_token = (token or "").strip()
        if not clean_token or len(clean_token) < 12:
            raise HTTPException(status_code=404, detail="Invalid or unknown customer verification token.")

        stmt = select(CustomerIdentityVerificationTxnModel).where(
            CustomerIdentityVerificationTxnModel.qr_token == clean_token
        )
        txn_row = (await db.execute(stmt)).scalars().first()
        if not txn_row or txn_row.verification_status != "VERIFIED" or not txn_row.customer_id:
            raise HTTPException(status_code=404, detail="Customer verification record not found.")

        if txn_row.qr_revoked:
            raise HTTPException(status_code=410, detail="This customer verification token has been revoked.")

        if txn_row.qr_expires_at and txn_row.qr_expires_at < datetime.now(timezone.utc):
            raise HTTPException(status_code=410, detail="This customer verification token has expired.")

        if request_company_ref is not None and int(txn_row.company_ref_id) != int(request_company_ref):
            raise HTTPException(status_code=403, detail="Cross-company customer verification is not permitted.")

        cust = (
            await db.execute(
                select(CustomerModel).where(
                    CustomerModel.public_id == txn_row.customer_id,
                    CustomerModel.is_deleted == False,
                )
            )
        ).scalars().first()
        if not cust:
            raise HTTPException(status_code=404, detail="Customer record not found.")

        branding = await _get_company_branding(db, txn_row.company_ref_id)

        # Snapshot ORM attributes BEFORE commit() expires the session objects
        reg_dt = cust.registration_date or cust.created_date or txn_row.created_at
        reg_str = reg_dt.strftime("%d %b %Y") if reg_dt else "Verified"
        customer_name_val = cust.full_name or txn_row.verified_name or "Verified Customer"
        customer_number_val = cust.customer_number
        masked_mobile_val = _mask_mobile(cust.mobile_number or txn_row.mobile_number)
        reg_status_val = cust.customer_status or "ACTIVE"
        verif_status_val = cust.kyc_status or "APPROVED"
        verif_method_val = txn_row.verification_method
        company_ref_val = txn_row.company_ref_id
        tenant_id_val = txn_row.tenant_id

        try:
            db.add(
                AuditLogModel(
                    public_id=uuid.uuid4(),
                    tenant_id=tenant_id_val,
                    action="QR_CUSTOMER_CARD_LOOKUP",
                    resource_type="CUSTOMER_IDENTITY_CARD",
                    resource_id=customer_number_val,
                    details={"company_ref_id": company_ref_val, "method": verif_method_val},
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
            )
            await db.commit()
        except Exception:
            await db.rollback()

        return {
            "qr_token": clean_token,
            "customer_name": customer_name_val,
            "customer_number": customer_number_val,
            "masked_mobile": masked_mobile_val,
            "registration_status": reg_status_val,
            "verification_status": verif_status_val,
            "verification_method": verif_method_val,
            "registration_date": reg_str,
            "company": {
                "company_ref_id": company_ref_val,
                "company_name": branding.get("company_name", "Near4You"),
                "display_name": branding.get("display_name", "Near4You"),
                "primary_colour": branding.get("primary_colour", "#A20A3A"),
                "secondary_colour": branding.get("secondary_colour", "#EDC11E"),
                "logo_url": branding.get("logo_url", "/branding/logo.svg"),
                "website": branding.get("website", "https://login.near4you.store"),
            },
        }

    @classmethod
    async def revoke_qr_token(cls, db: AsyncSession, company_ref_id: int, token: str) -> Dict[str, Any]:
        stmt = select(CustomerIdentityVerificationTxnModel).where(
            CustomerIdentityVerificationTxnModel.qr_token == token.strip()
        )
        txn_row = (await db.execute(stmt)).scalars().first()
        if not txn_row:
            raise HTTPException(status_code=404, detail="Token not found.")
        if txn_row.company_ref_id != company_ref_id:
            raise HTTPException(status_code=403, detail="Cross-company token revocation denied.")
        txn_row.qr_revoked = True
        await db.commit()
        return {"status": "REVOKED", "qr_token": token}

    @classmethod
    def build_qr_image(cls, verify_url: str, box_size: int = 8) -> Image.Image:
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=box_size,
            border=2,
        )
        qr.add_data(verify_url)
        qr.make(fit=True)
        return qr.make_image(fill_color="#0F172A", back_color="#FFFFFF").convert("RGB")

    @classmethod
    def build_qr_png_bytes(cls, verify_url: str) -> bytes:
        img = cls.build_qr_image(verify_url, box_size=8)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    @classmethod
    def build_card_png_bytes(cls, card: Dict[str, Any], verify_url: str) -> bytes:
        width, height = 1200, 740
        comp = card["company"]
        p_rgb = _hex_to_rgb(comp.get("primary_colour", "#A20A3A"), (162, 10, 58))
        s_rgb = _hex_to_rgb(comp.get("secondary_colour", "#EDC11E"), (237, 193, 30))

        img = Image.new("RGB", (width, height), p_rgb)
        draw = ImageDraw.Draw(img)

        # Subtle vertical/diagonal gradient blend between primary & darker shade
        dark_rgb = (max(0, int(p_rgb[0] * 0.55)), max(0, int(p_rgb[1] * 0.55)), max(0, int(p_rgb[2] * 0.55)))
        for y in range(height):
            ratio = y / height
            r = int(p_rgb[0] * (1 - ratio) + dark_rgb[0] * ratio)
            g = int(p_rgb[1] * (1 - ratio) + dark_rgb[1] * ratio)
            b = int(p_rgb[2] * (1 - ratio) + dark_rgb[2] * ratio)
            draw.line([(0, y), (width, y)], fill=(r, g, b))

        # Accent top bar & decorative circle
        draw.rectangle([0, 0, width, 12], fill=s_rgb)
        draw.rounded_rectangle([36, 36, width - 36, height - 36], radius=28, outline=(255, 255, 255), width=2)

        try:
            f_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 36)
            f_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
            f_name = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44)
            f_label = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
            f_val = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 26)
        except Exception:
            f_title = f_sub = f_name = f_label = f_val = ImageFont.load_default()

        brand_name = str(comp.get("display_name") or comp.get("company_name") or "Near4You").upper()
        draw.text((72, 72), brand_name, fill=(255, 255, 255), font=f_title)
        draw.text((72, 120), "VERIFIED DIGITAL CUSTOMER IDENTITY CARD", fill=s_rgb, font=f_sub)

        # Verified pill
        draw.rounded_rectangle([72, 178, 360, 224], radius=20, fill=(22, 163, 74))
        draw.text((92, 189), f"✓ {card['verification_method']} VERIFIED", fill=(255, 255, 255), font=f_sub)

        # Customer Name & Details
        draw.text((72, 278), "CUSTOMER NAME", fill=(226, 232, 240), font=f_label)
        draw.text((72, 310), str(card["customer_name"]).upper()[:28], fill=(255, 255, 255), font=f_name)

        draw.text((72, 405), "CUSTOMER ID", fill=(226, 232, 240), font=f_label)
        draw.text((72, 435), str(card["customer_number"]), fill=s_rgb, font=f_val)

        draw.text((420, 405), "MOBILE (MASKED)", fill=(226, 232, 240), font=f_label)
        draw.text((420, 435), str(card["masked_mobile"]), fill=(255, 255, 255), font=f_val)

        draw.text((72, 520), "REGISTERED ON", fill=(226, 232, 240), font=f_label)
        draw.text((72, 550), str(card["registration_date"]), fill=(255, 255, 255), font=f_val)

        draw.text((420, 520), "STATUS", fill=(226, 232, 240), font=f_label)
        draw.text((420, 550), str(card["registration_status"]), fill=(134, 239, 172), font=f_val)

        # QR Code Card on right
        qr_img = cls.build_qr_image(verify_url, box_size=8).resize((260, 260))
        draw.rounded_rectangle([850, 250, 1138, 575], radius=20, fill=(255, 255, 255))
        img.paste(qr_img, (864, 264))
        draw.text((885, 536), "SCAN TO VERIFY", fill=(15, 23, 42), font=f_label)

        draw.text((72, 650), f"Powered by {comp.get('company_name', brand_name)}", fill=(226, 232, 240), font=f_label)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    @classmethod
    def build_card_pdf_bytes(cls, card: Dict[str, Any], verify_url: str) -> bytes:
        png_bytes = cls.build_card_png_bytes(card, verify_url)
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=A4)
        page_w, page_h = A4

        c.setFont("Helvetica-Bold", 16)
        c.drawString(48, page_h - 60, f"{card['company'].get('display_name', 'Near4You')} — Digital Customer Identity Card")
        c.setFont("Helvetica", 10)
        c.drawString(48, page_h - 80, f"Customer Reference: {card['customer_number']}  |  Verification: {card['verification_method']} VERIFIED")

        card_img = ImageReader(io.BytesIO(png_bytes))
        card_w = page_w - 96
        card_h = card_w * (740 / 1200)
        c.drawImage(card_img, 48, page_h - 110 - card_h, width=card_w, height=card_h)

        c.setFont("Helvetica", 9)
        c.drawString(48, page_h - 140 - card_h, f"Scan QR or visit: {verify_url}")
        c.showPage()
        c.save()
        return buf.getvalue()
