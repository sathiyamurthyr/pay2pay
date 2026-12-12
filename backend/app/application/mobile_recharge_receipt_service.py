"""
Dedicated Mobile Recharge Receipt, QR Verification & A4 PDF Generator Service.

Strict guarantees:
- Authoritative backend transaction data & server-side tenant/retailer authorization.
- Omits registered company legal names, addresses, CIN/GSTIN, and financial GST/TDS/commission
  or wallet-debit breakdowns from receipt output.
- Displays full unmasked customer mobile number on authenticated receipt views & PDFs,
  while keeping QR verification payload strictly opaque (no MPIN, tokens, credentials, or
  sensitive customer PII embedded in the QR string).
- Renders Recharge Successful confirmation strictly ONLY when transaction status is SUCCESS.
"""

from __future__ import annotations

import base64
import io
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import qrcode
from fastapi import Request
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.application.mobile_recharge_service import MobileRechargeService
from app.core.company_resolver import (
    COMPANY_MAPPINGS,
    COMPANY_REF_TO_CODE,
    get_company_preset,
    resolve_receipt_base_url,
)
from app.core.security import GlobalReceiptSecurity
from app.infrastructure.db.mobile_recharge_models import MobileRechargeTransactionModel
from app.infrastructure.db.models import (
    CompanyBrandingModel,
    CompanyModel,
    RetailerModel,
)

IST = timezone(timedelta(hours=5, minutes=30))

APP_DIR = Path(__file__).resolve().parents[1]
SEED_LOGO_PATH = APP_DIR / "infrastructure" / "seed_assets" / "near4you_agreement_logo.png"
STATIC_LOGO_PATH = APP_DIR / "static" / "logo.png"
PUBLIC_BRANDING_DIR = APP_DIR.parents[1] / "frontend" / "public" / "branding"

OPERATOR_BADGE_COLORS: Dict[str, Tuple[str, str]] = {
    "JIO": ("#0F3CC9", "Jio"),
    "JIO_POSTPAID": ("#0F3CC9", "Jio"),
    "AIRTEL": ("#E40000", "Airtel"),
    "AIRTEL_POSTPAID": ("#E40000", "Airtel"),
    "VI": ("#EE2737", "Vi"),
    "VI_POSTPAID": ("#EE2737", "Vi"),
    "VODAFONE": ("#EE2737", "Vi"),
    "IDEA": ("#EE2737", "Vi"),
    "BSNL": ("#1D4ED8", "BSNL"),
    "BSNL_POSTPAID": ("#1D4ED8", "BSNL"),
    "MTNL": ("#059669", "MTNL"),
    "MTNL_POSTPAID": ("#059669", "MTNL"),
}


def _safe_text(val: Any, fallback: str = "--") -> str:
    s = str(val or "").strip()
    return s if s else fallback


def _clean_opt_str(val: Any) -> Optional[str]:
    if isinstance(val, str):
        s = val.strip()
        return s if s else None
    return None


def _format_ist_parts(dt_val: Optional[datetime]) -> Tuple[str, str, str]:
    if dt_val is None:
        now_ist = datetime.now(IST)
        return (
            now_ist.strftime("%d %b %Y"),
            now_ist.strftime("%I:%M %p"),
            now_ist.strftime("%d %b %Y, %I:%M %p"),
        )
    aware = dt_val if dt_val.tzinfo else dt_val.replace(tzinfo=timezone.utc)
    ist_dt = aware.astimezone(IST)
    date_part = ist_dt.strftime("%d %b %Y")
    time_part = ist_dt.strftime("%I:%M %p")
    return date_part, time_part, f"{date_part}, {time_part}"


def _format_service_label(service_mode: str) -> str:
    return "Postpaid Payment" if str(service_mode or "").upper() == "POSTPAID" else "Prepaid Recharge"


def _resolve_brand_logo_disk_path(brand_code: str, logo_url: Optional[str]) -> Optional[Path]:
    candidates: list[Path] = []
    if brand_code == "NEAR4YOU":
        candidates.extend(
            [
                PUBLIC_BRANDING_DIR / "logo_transparent.png",
                PUBLIC_BRANDING_DIR / "logo.png",
                SEED_LOGO_PATH,
                STATIC_LOGO_PATH,
            ]
        )
    elif brand_code == "PAY2PAY":
        candidates.extend([PUBLIC_BRANDING_DIR / "pay2pay-logo.png"])
    elif brand_code == "SMSPAY":
        candidates.extend([PUBLIC_BRANDING_DIR / "smspay-logo.png"])

    if logo_url and not logo_url.startswith("http"):
        rel = logo_url.lstrip("/")
        if rel.startswith("branding/"):
            candidates.insert(0, PUBLIC_BRANDING_DIR.parent / rel)

    for p in candidates:
        try:
            if p.exists() and p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg"):
                return p
        except OSError:
            continue
    return SEED_LOGO_PATH if SEED_LOGO_PATH.exists() else (STATIC_LOGO_PATH if STATIC_LOGO_PATH.exists() else None)


class MobileRechargeReceiptService:
    """Service layer generating authorized Recharge receipts, QR verification URLs, and PDFs."""

    @staticmethod
    def build_opaque_verification_token(txn: MobileRechargeTransactionModel) -> str:
        ts = int((txn.completed_at or txn.created_at or datetime.now(timezone.utc)).timestamp())
        return GlobalReceiptSecurity.encrypt_receipt_token(
            {
                "type": "MOBILE_RECHARGE",
                "tid": txn.order_id,
                "order_id": txn.order_id,
                "company_ref_id": int(txn.cmp_ref_id),
                "ts": ts,
            }
        )

    @staticmethod
    def resolve_verify_url(
        *,
        cmp_ref_id: int,
        verify_token: str,
        request: Optional[Request] = None,
    ) -> str:
        if request is not None:
            origin = (request.headers.get("origin") or "").strip().rstrip("/")
            if origin and ("localhost" in origin or "127.0.0.1" in origin):
                return f"{origin}/r/{verify_token}"
        base = resolve_receipt_base_url(company_ref_id=cmp_ref_id, request=request)
        return f"{base.rstrip('/')}/r/{verify_token}"

    @staticmethod
    def build_qr_png_bytes(verify_url: str, box_size: int = 8) -> bytes:
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=box_size,
            border=2,
        )
        qr.add_data(verify_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#1E1B1E", back_color="#FFFFFF").convert("RGB")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    @classmethod
    def build_qr_data_uri(cls, verify_url: str) -> str:
        raw = cls.build_qr_png_bytes(verify_url, box_size=6)
        return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")

    @classmethod
    async def resolve_brand_support_and_retailer(
        cls,
        db: AsyncSession,
        txn: MobileRechargeTransactionModel,
    ) -> Tuple[Dict[str, Any], Dict[str, str]]:
        """
        Resolves non-company-legal brand presentation + configured support contacts
        plus authoritative Retailer Name & Retailer ID.
        """
        preset = get_company_preset(int(txn.cmp_ref_id)) or COMPANY_MAPPINGS["NEAR4YOU"]
        code = (COMPANY_REF_TO_CODE.get(int(txn.cmp_ref_id)) or preset.get("company_code") or "NEAR4YOU").upper()

        comp: Optional[CompanyModel] = None
        branding_row: Optional[CompanyBrandingModel] = None
        try:
            comp = (
                await db.execute(
                    select(CompanyModel)
                    .options(selectinload(CompanyModel.contacts))
                    .where(
                        CompanyModel.company_ref_id == int(txn.cmp_ref_id),
                        CompanyModel.is_deleted == False,
                    )
                    .limit(1)
                )
            ).scalars().first()
            if comp is not None:
                branding_row = (
                    await db.execute(
                        select(CompanyBrandingModel)
                        .where(CompanyBrandingModel.company_id == comp.public_id)
                        .limit(1)
                    )
                ).scalars().first()
        except Exception:
            comp = None

        prim_contact = comp.contacts[0] if (comp and comp.contacts) else None

        display_name = (
            _clean_opt_str(comp.display_name if comp else None)
            or _clean_opt_str(preset.get("display_name"))
            or "Near4You"
        )
        logo_url = (
            _clean_opt_str(branding_row.logo_url if branding_row else None)
            or _clean_opt_str(preset.get("logo_url"))
            or "/branding/logo.svg"
        )
        primary_colour = (
            _clean_opt_str(branding_row.primary_colour if branding_row else None)
            or ("#A20A3A" if code == "NEAR4YOU" else "#2563EB")
        )
        secondary_colour = (
            _clean_opt_str(branding_row.secondary_colour if branding_row else None)
            or ("#FF9933" if code == "NEAR4YOU" else "#1E40AF")
        )
        website = _clean_opt_str(comp.website if comp else None) or _clean_opt_str(preset.get("website"))
        support_email = (
            _clean_opt_str(prim_contact.support_email if prim_contact else None)
            or _clean_opt_str(prim_contact.email if prim_contact else None)
            or _clean_opt_str(preset.get("support_email"))
        )
        support_phone = (
            _clean_opt_str(prim_contact.support_phone if prim_contact else None)
            or _clean_opt_str(prim_contact.mobile if prim_contact else None)
            or _clean_opt_str(preset.get("support_phone"))
        )

        # Resolve Retailer Name & Retailer ID cleanly (without company details)
        retailer_obj: Optional[RetailerModel] = None
        try:
            retailer_obj = (
                await db.execute(
                    select(RetailerModel)
                    .where(
                        RetailerModel.cmp_ref_id if hasattr(RetailerModel, "cmp_ref_id") else RetailerModel.company_ref_id == int(txn.cmp_ref_id),
                        or_(
                            RetailerModel.retailer_ref_id == int(txn.user_ref_id),
                            RetailerModel.public_id == txn.retailer_uuid,
                        ),
                    )
                    .limit(1)
                )
            ).scalars().first()
        except Exception:
            retailer_obj = None

        retailer_name = (
            _clean_opt_str(retailer_obj.store_name if retailer_obj else None)
            or _clean_opt_str(retailer_obj.owner_name if retailer_obj else None)
            or _clean_opt_str(retailer_obj.legal_name if retailer_obj else None)
            or _clean_opt_str(txn.retailer_name)
            or "Retailer Partner"
        )
        retailer_id = (
            _clean_opt_str(retailer_obj.retailer_code if retailer_obj else None)
            or _clean_opt_str(txn.retailer_code)
            or f"RT-{txn.user_ref_id}"
        )

        brand_info: Dict[str, Any] = {
            "company_code": code,
            "display_name": display_name,
            "tagline": None,
            "logo_url": logo_url,
            "primary_colour": primary_colour,
            "secondary_colour": secondary_colour,
            "website": website,
            "support_email": support_email,
            "support_phone": support_phone,
        }
        retailer_info = {
            "retailer_name": retailer_name,
            "retailer_id": retailer_id,
        }
        return brand_info, retailer_info

    @classmethod
    async def get_authorized_txn(
        cls,
        db: AsyncSession,
        *,
        order_id: str,
        cmp_ref_id: Optional[int],
        user_type_ref_id: int,
        user_ref_id: int,
        is_admin: bool,
    ) -> MobileRechargeTransactionModel:
        stmt = select(MobileRechargeTransactionModel).where(
            MobileRechargeTransactionModel.order_id == order_id.strip(),
        )
        if cmp_ref_id is not None or not is_admin:
            stmt = stmt.where(MobileRechargeTransactionModel.cmp_ref_id == int(cmp_ref_id))
        if not is_admin:
            stmt = stmt.where(
                MobileRechargeTransactionModel.user_type_ref_id == int(user_type_ref_id),
                MobileRechargeTransactionModel.user_ref_id == int(user_ref_id),
            )
        txn = (await db.execute(stmt)).scalars().first()
        if not txn:
            raise LookupError("Transaction not found.")
        return txn

    @classmethod
    async def build_receipt_payload(
        cls,
        db: AsyncSession,
        *,
        order_id: str,
        cmp_ref_id: Optional[int],
        user_type_ref_id: int,
        user_ref_id: int,
        is_admin: bool,
        request: Optional[Request] = None,
    ) -> Dict[str, Any]:
        txn = await cls.get_authorized_txn(
            db,
            order_id=order_id,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            is_admin=is_admin,
        )
        brand_info, retailer_info = await cls.resolve_brand_support_and_retailer(db, txn)
        serialized = MobileRechargeService.serialize_transaction(txn, include_vendor_details=False)

        date_str, time_str, date_time_str = _format_ist_parts(txn.completed_at or txn.created_at)
        tid_val = _clean_opt_str(txn.wallet_debit_txn_id) or _clean_opt_str(txn.vendor_txn_id) or txn.order_id
        verify_token = cls.build_opaque_verification_token(txn)
        verify_url = cls.resolve_verify_url(
            cmp_ref_id=int(txn.cmp_ref_id),
            verify_token=verify_token,
            request=request,
        )
        qr_data_uri = cls.build_qr_data_uri(verify_url)

        # Enforce zero Financial Summary (no GST/TDS/Commission/Wallet Debit breakdown) & NO company legal info
        receipt_txn = {
            "tid": tid_val,
            "order_id": txn.order_id,
            "service_mode": txn.service_mode,
            "service_type_label": _format_service_label(txn.service_mode),
            "operator_code": txn.operator_code,
            "operator_name": txn.operator_name,
            "logo_url": serialized.get("logo_url"),
            "mobile_number": txn.mobile_number,
            "circle_name": txn.circle_name,
            "operator_ref": txn.operator_ref,
            "recharge_amount": float(txn.recharge_amount),
            "status": (txn.status or "").upper(),
            "status_message": serialized.get("customer_message"),
            "is_mock": bool(txn.is_mock),
            "mock_scenario": txn.mock_scenario if txn.is_mock else None,
            "retailer_name": retailer_info["retailer_name"],
            "retailer_id": retailer_info["retailer_id"],
            "transaction_date": date_str,
            "transaction_time": time_str,
            "date_time": date_time_str,
            "created_at": serialized.get("created_at"),
            "completed_at": serialized.get("completed_at"),
        }

        safe_tid = re.sub(r"[^A-Za-z0-9_-]", "", tid_val) or txn.order_id
        safe_brand = re.sub(r"[^A-Za-z0-9]", "", brand_info["display_name"]) or "Near4You"

        return {
            "receipt_title": "MOBILE RECHARGE RECEIPT",
            "transaction": receipt_txn,
            "brand": brand_info,
            "verification": {
                "verify_token": verify_token,
                "verify_url": verify_url,
                "qr_data_uri": qr_data_uri,
            },
            "pdf_filename": f"{safe_brand}_Recharge_Receipt_{safe_tid}.pdf",
        }

    @classmethod
    async def build_receipt_pdf_bytes(
        cls,
        db: AsyncSession,
        *,
        order_id: str,
        cmp_ref_id: Optional[int],
        user_type_ref_id: int,
        user_ref_id: int,
        is_admin: bool,
        request: Optional[Request] = None,
    ) -> Tuple[bytes, str]:
        """Generates a crisp A4 portrait Near4You Mobile Recharge Receipt PDF using ReportLab."""
        payload = await cls.build_receipt_payload(
            db,
            order_id=order_id,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            is_admin=is_admin,
            request=request,
        )
        t = payload["transaction"]
        brand = payload["brand"]
        ver = payload["verification"]

        buf = io.BytesIO()
        page_w, page_h = A4  # 595.27 x 841.89 pt
        c = canvas.Canvas(buf, pagesize=A4)
        c.setTitle(f"{brand['display_name']} Mobile Recharge Receipt - {t['tid']}")

        burgundy = colors.HexColor(brand.get("primary_colour") or "#A20A3A")
        orange = colors.HexColor("#F97316")
        gold_accent = colors.HexColor("#FB923C")
        slate_dark = colors.HexColor("#0F172A")
        slate_muted = colors.HexColor("#64748B")
        border_light = colors.HexColor("#E2E8F0")
        card_tint = colors.HexColor("#F8FAFC")

        # ── Clean White Page Background ──
        c.setFillColor(colors.white)
        c.rect(0, 0, page_w, page_h, stroke=0, fill=1)

        # ── Top Decorative Burgundy & Orange Wave Accents ──
        p_left = c.beginPath()
        p_left.moveTo(0, page_h)
        p_left.lineTo(155, page_h)
        p_left.curveTo(95, page_h - 14, 38, page_h - 52, 0, page_h - 110)
        p_left.close()
        c.setFillColor(burgundy)
        c.drawPath(p_left, stroke=0, fill=1)

        p_right = c.beginPath()
        p_right.moveTo(page_w, page_h)
        p_right.lineTo(page_w, page_h - 95)
        p_right.curveTo(page_w - 35, page_h - 45, page_w - 90, page_h - 14, page_w - 145, page_h)
        p_right.close()
        c.setFillColor(orange)
        c.drawPath(p_right, stroke=0, fill=1)

        c.setFillColor(gold_accent)
        c.rect(36, page_h - 118, page_w - 72, 2.2, stroke=0, fill=1)

        # ── 1. Receipt Header (Logo + Brand Name + Receipt Title ONLY, NO Company Legal Name) ──
        logo_path = _resolve_brand_logo_disk_path(brand["company_code"], brand.get("logo_url"))
        header_y = page_h - 78
        if logo_path is not None:
            try:
                c.drawImage(
                    ImageReader(str(logo_path)),
                    (page_w / 2) - 58,
                    header_y + 10,
                    width=36,
                    height=36,
                    preserveAspectRatio=True,
                    mask="auto",
                )
            except Exception:
                pass
        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 19)
        c.drawString((page_w / 2) - 16, header_y + 22, brand["display_name"])

        if brand.get("tagline"):
            c.setFillColor(slate_muted)
            c.setFont("Helvetica", 8.5)
            c.drawCentredString(page_w / 2, header_y + 4, str(brand["tagline"]))

        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(page_w / 2, header_y - 26, "MOBILE RECHARGE RECEIPT")

        # ── 2. Status Banner (Green SUCCESS ONLY when backend confirms SUCCESS) ──
        st = str(t["status"] or "FAILED").upper()
        if st == "SUCCESS":
            st_bg = colors.HexColor("#ECFDF5")
            st_border = colors.HexColor("#86EFAC")
            st_fg = colors.HexColor("#15803D")
            st_title = "Recharge Successful"
            st_sub = "Your mobile recharge has been completed successfully."
        elif st in ("PENDING", "INITIATED", "PROCESSING"):
            st_bg = colors.HexColor("#FFFBEB")
            st_border = colors.HexColor("#FCD34D")
            st_fg = colors.HexColor("#B45309")
            st_title = "Transaction Pending"
            st_sub = t.get("status_message") or "Awaiting confirmation from telecom operator."
        elif st == "REVERSED":
            st_bg = colors.HexColor("#F5F3FF")
            st_border = colors.HexColor("#C4B5FD")
            st_fg = colors.HexColor("#6D28D9")
            st_title = "Transaction Failed & Reversed"
            st_sub = t.get("status_message") or "Transaction failed and amount has been reversed."
        else:
            st_bg = colors.HexColor("#FEF2F2")
            st_border = colors.HexColor("#FECACA")
            st_fg = colors.HexColor("#B91C1C")
            st_title = "Transaction Failed"
            st_sub = t.get("status_message") or "This recharge transaction did not complete."

        banner_top = header_y - 44
        banner_h = 54
        c.setFillColor(st_bg)
        c.setStrokeColor(st_border)
        c.setLineWidth(1)
        c.roundRect(36, banner_top - banner_h, page_w - 72, banner_h, 10, stroke=1, fill=1)

        # Status checkmark / circle badge
        cx, cy = 62, banner_top - (banner_h / 2)
        c.setFillColor(st_fg)
        c.circle(cx, cy, 12, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 11)
        c.drawCentredString(cx, cy - 4, "OK" if st == "SUCCESS" else ("..." if "PENDING" in st else "!"))

        c.setFillColor(st_fg)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(84, banner_top - 22, st_title)
        c.setFillColor(colors.HexColor("#334155"))
        c.setFont("Helvetica", 9.5)
        c.drawString(84, banner_top - 39, st_sub[:90])

        # Status Pill on right of banner
        c.setFillColor(st_fg)
        c.roundRect(page_w - 118, banner_top - 36, 70, 20, 10, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawCentredString(page_w - 83, banner_top - 29, st)

        # ── 3. Horizontal Recharge Summary Strip ──
        sum_top = banner_top - banner_h - 16
        sum_h = 68
        c.setFillColor(card_tint)
        c.setStrokeColor(border_light)
        c.roundRect(36, sum_top - sum_h, page_w - 72, sum_h, 10, stroke=1, fill=1)

        col_w = (page_w - 72) / 4.0
        # Col 1: Operator + emblem
        op_hex, op_short = OPERATOR_BADGE_COLORS.get(
            str(t["operator_code"] or "").upper(), ("#A20A3A", str(t["operator_name"] or "OP")[:3])
        )
        c.setFillColor(slate_muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(48, sum_top - 18, "OPERATOR")
        c.setFillColor(colors.HexColor(op_hex))
        c.circle(57, sum_top - 36, 9, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 6.5)
        c.drawCentredString(57, sum_top - 38.5, op_short[:3].upper())
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(71, sum_top - 35, str(t["operator_name"])[:18])
        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 7.8)
        c.drawString(71, sum_top - 49, t["service_type_label"])

        # Col 2: Complete Unmasked Mobile Number
        c.setFillColor(slate_muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(48 + col_w, sum_top - 18, "MOBILE NUMBER")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(48 + col_w, sum_top - 39, str(t["mobile_number"]))

        # Col 3: Recharge Amount (Helvetica uses crisp 'Rs.' to avoid missing glyph boxes)
        c.setFillColor(slate_muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(48 + col_w * 2, sum_top - 18, "RECHARGE AMOUNT")
        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 13)
        c.drawString(48 + col_w * 2, sum_top - 40, f"Rs. {float(t['recharge_amount']):,.2f}")

        # Col 4: Date & Time
        c.setFillColor(slate_muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(48 + col_w * 3, sum_top - 18, "DATE & TIME")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(48 + col_w * 3, sum_top - 35, str(t["transaction_date"]))
        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 8.5)
        c.drawString(48 + col_w * 3, sum_top - 49, str(t["transaction_time"]))

        # ── 4. Retailer Information Card (Retailer Name & Retailer ID ONLY — NO company details) ──
        ret_top = sum_top - sum_h - 14
        ret_h = 60
        c.setFillColor(colors.white)
        c.setStrokeColor(border_light)
        c.roundRect(36, ret_top - ret_h, page_w - 72, ret_h, 10, stroke=1, fill=1)

        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(48, ret_top - 19, "RETAILER INFORMATION")
        c.setStrokeColor(border_light)
        c.line(48, ret_top - 25, page_w - 48, ret_top - 25)

        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 8.5)
        c.drawString(48, ret_top - 40, "Retailer Name:")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(125, ret_top - 40, str(t["retailer_name"])[:38])

        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 8.5)
        c.drawString(340, ret_top - 40, "Retailer ID:")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(400, ret_top - 40, str(t["retailer_id"])[:24])

        # ── 5. Transaction Details + QR Verification Side-by-Side (NO Financial Summary) ──
        det_top = ret_top - ret_h - 14
        det_h = 248
        left_w = 342
        right_x = 36 + left_w + 14
        right_w = (page_w - 36) - right_x

        c.setFillColor(colors.white)
        c.setStrokeColor(border_light)
        c.roundRect(36, det_top - det_h, left_w, det_h, 10, stroke=1, fill=1)

        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(48, det_top - 20, "TRANSACTION DETAILS")
        c.setStrokeColor(border_light)
        c.line(48, det_top - 27, 36 + left_w - 12, det_top - 27)

        detail_rows = [
            ("Transaction ID (TID)", _safe_text(t.get("tid"))),
            ("Order ID", _safe_text(t.get("order_id"))),
            ("Service Type", _safe_text(t.get("service_type_label"))),
            ("Operator", _safe_text(t.get("operator_name"))),
            ("Mobile Number", _safe_text(t.get("mobile_number"))),
            ("Circle", _safe_text(t.get("circle_name"))),
            ("Operator Reference", _safe_text(t.get("operator_ref"))),
            ("Transaction Status", _safe_text(st)),
            ("Transaction Date", _safe_text(t.get("transaction_date"))),
            ("Transaction Time", _safe_text(t.get("transaction_time"))),
        ]

        row_y = det_top - 45
        for idx, (lbl, val) in enumerate(detail_rows):
            c.setFillColor(slate_muted)
            c.setFont("Helvetica", 8.5)
            c.drawString(48, row_y, lbl)
            c.setFillColor(st_fg if lbl == "Transaction Status" else slate_dark)
            c.setFont("Helvetica-Bold", 8.8)
            c.drawRightString(36 + left_w - 14, row_y, str(val)[:32])
            if idx < len(detail_rows) - 1:
                c.setStrokeColor(colors.HexColor("#F1F5F9"))
                c.line(48, row_y - 6, 36 + left_w - 14, row_y - 6)
            row_y -= 20.5

        # Right Card: QR Verification
        c.setFillColor(card_tint)
        c.setStrokeColor(border_light)
        c.roundRect(right_x, det_top - det_h, right_w, det_h, 10, stroke=1, fill=1)

        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(right_x + right_w / 2, det_top - 22, "VERIFY RECEIPT")

        qr_png = cls.build_qr_png_bytes(ver["verify_url"], box_size=7)
        qr_size = 122
        qr_x = right_x + (right_w - qr_size) / 2
        qr_y = det_top - 160
        c.setFillColor(colors.white)
        c.setStrokeColor(border_light)
        c.roundRect(qr_x - 6, qr_y - 6, qr_size + 12, qr_size + 12, 8, stroke=1, fill=1)
        c.drawImage(ImageReader(io.BytesIO(qr_png)), qr_x, qr_y, width=qr_size, height=qr_size)

        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 8)
        c.drawCentredString(right_x + right_w / 2, qr_y - 20, "Scan QR to verify")
        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 7.2)
        c.drawCentredString(right_x + right_w / 2, qr_y - 34, "Opaque Verification Reference:")
        c.setFont("Helvetica-Bold", 7.5)
        c.drawCentredString(right_x + right_w / 2, qr_y - 46, str(t["order_id"])[:24])

        # ── 6. Bottom Decorative Footer with Configured Support Info ──
        footer_h = 84
        c.setFillColor(burgundy)
        c.rect(0, 0, page_w, footer_h, stroke=0, fill=1)
        c.setFillColor(orange)
        c.rect(0, footer_h, page_w, 4, stroke=0, fill=1)

        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 11)
        c.drawCentredString(page_w / 2, footer_h - 24, f"Thank you for using {brand['display_name']}!")

        support_parts = []
        if brand.get("support_phone"):
            support_parts.append(f"Support: {brand['support_phone']}")
        if brand.get("support_email"):
            support_parts.append(f"Email: {brand['support_email']}")
        if brand.get("website"):
            support_parts.append(f"Web: {brand['website']}")

        if support_parts:
            c.setFillColor(colors.HexColor("#FDE68A"))
            c.setFont("Helvetica", 8.5)
            c.drawCentredString(page_w / 2, footer_h - 46, "   |   ".join(support_parts))

        c.setFillColor(colors.HexColor("#FECDD3"))
        c.setFont("Helvetica", 7.5)
        c.drawCentredString(page_w / 2, 14, "This is an electronically generated receipt.")

        c.showPage()
        c.save()
        return buf.getvalue(), payload["pdf_filename"]
