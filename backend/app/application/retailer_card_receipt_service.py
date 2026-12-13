"""
Dedicated Credit Card Payment Receipt, QR Verification & A4 PDF Generator Service.

Reuses Near4You's shared receipt branding, QR generation, and A4 PDF visual framework
from `mobile_recharge_receipt_service.py` while keeping Credit Card data, persistence,
and failure/reversal rules completely isolated from Recharge receipts.

Strict guarantees:
- Authoritative backend transaction lookup scoped by (company_ref_id, retailer_ref_id).
- PCI-safe: NEVER stores or exposes full PAN, CVV, PIN, or credentials.
- Clearly distinguishes payment outcomes:
  * SUCCESS
  * PENDING / TIMEOUT
  * FAILED_NO_DEBIT (failed before wallet debit)
  * FAILED_REFUND_PENDING (debited, refund pending confirmation)
  * REVERSED (debited, reversed back to wallet)
- Reuses `retailer_card_audit_logs` (`CC_PAYMENT_RECEIPT`) and `bbps_transactions`
  without creating duplicate receipt frameworks or tables.
"""

from __future__ import annotations

import io
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, Request, status
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.application.mobile_recharge_receipt_service import (
    MobileRechargeReceiptService,
    _clean_opt_str,
    _format_ist_parts,
    _resolve_brand_logo_disk_path,
    _safe_text,
)
from app.core.company_resolver import (
    COMPANY_MAPPINGS,
    COMPANY_REF_TO_CODE,
    get_company_preset,
)
from app.core.security import GlobalReceiptSecurity
from app.infrastructure.db.bbps_models import BbpsTransactionModel
from app.infrastructure.db.models import (
    CompanyBrandingModel,
    CompanyModel,
    RetailerModel,
)
from app.infrastructure.db.retailer_card_models import RetailerCardAuditLogModel


def _parse_iso_dt(val: Any) -> Optional[datetime]:
    if isinstance(val, datetime):
        return val
    if not isinstance(val, str) or not val.strip():
        return None
    try:
        s = val.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s)
    except Exception:
        return None


def _mask_card_last4_only(masked_or_last4: Any, last4: Any = None) -> str:
    l4 = re.sub(r"\D", "", str(last4 or ""))[-4:]
    if not l4:
        digits = re.sub(r"\D", "", str(masked_or_last4 or ""))
        l4 = digits[-4:] if len(digits) >= 4 else ""
    if l4:
        return f"XXXX XXXX XXXX {l4}"
    raw = str(masked_or_last4 or "").strip()
    return raw if raw else "XXXX XXXX XXXX ----"


def _compute_refund_lifecycle(
    *,
    status_up: str,
    wallet_debit_status: str,
    reversal_status: str,
    status_message: Optional[str],
) -> Tuple[str, str, str]:
    """
    Returns (failure_stage_code, status_headline, status_detail_text) cleanly distinguishing:
    - SUCCESS
    - PENDING
    - REVERSED (refund completed)
    - FAILED_REFUND_PENDING (debited, refund pending)
    - FAILED_NO_DEBIT (failed without wallet debit)
    """
    st = (status_up or "PENDING").upper()
    w_deb = (wallet_debit_status or "NOT_STARTED").upper()
    rev = (reversal_status or "NONE").upper()

    if st == "SUCCESS":
        return (
            "SUCCESS",
            "Payment Successful",
            status_message or "Your credit card bill payment has been completed successfully.",
        )
    if st in ("PENDING", "INITIATED", "PROCESSING", "PENDING_PROVIDER", "TIMEOUT"):
        return (
            "PENDING",
            "Payment Pending Confirmation",
            status_message
            or "Payment is awaiting final confirmation from the biller/payment provider.",
        )
    if st == "REVERSED" or rev == "REVERSED":
        return (
            "REVERSED",
            "Payment Failed & Reversed",
            status_message
            or "Payment failed and the debited amount has been refunded to your wallet.",
        )
    if w_deb == "SUCCESS" and rev != "REVERSED":
        return (
            "FAILED_REFUND_PENDING",
            "Payment Failed (Refund Pending)",
            status_message
            or "Payment failed after wallet debit. Refund reversal is pending confirmation.",
        )
    return (
        "FAILED_NO_DEBIT",
        "Payment Failed (No Wallet Debit)",
        status_message
        or "Payment could not be completed. No amount was debited from your wallet.",
    )


class RetailerCardReceiptService:
    """Authoritative Credit Card Payment receipt, opaque QR verifier, and A4 PDF builder."""

    @staticmethod
    def build_opaque_verification_token(
        *,
        order_id: str,
        company_ref_id: int,
        ts_val: Optional[datetime] = None,
    ) -> str:
        ts = int((ts_val or datetime.now(timezone.utc)).timestamp())
        return GlobalReceiptSecurity.encrypt_receipt_token(
            {
                "type": "CREDIT_CARD_PAYMENT",
                "tid": order_id,
                "order_id": order_id,
                "company_ref_id": int(company_ref_id),
                "ts": ts,
            }
        )

    @classmethod
    async def resolve_brand_support_and_retailer(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        retailer_ref_id: Optional[int],
        fallback_retailer_name: Optional[str] = None,
        fallback_retailer_code: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, str]]:
        preset = get_company_preset(int(company_ref_id)) or COMPANY_MAPPINGS["NEAR4YOU"]
        code = (
            COMPANY_REF_TO_CODE.get(int(company_ref_id))
            or preset.get("company_code")
            or "NEAR4YOU"
        ).upper()

        comp: Optional[CompanyModel] = None
        branding_row: Optional[CompanyBrandingModel] = None
        try:
            comp = (
                await db.execute(
                    select(CompanyModel)
                    .options(selectinload(CompanyModel.contacts))
                    .where(
                        CompanyModel.company_ref_id == int(company_ref_id),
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
            or "/branding/logo_transparent.png"
        )
        primary_colour = (
            _clean_opt_str(branding_row.primary_colour if branding_row else None)
            or ("#A20A3A" if code == "NEAR4YOU" else "#2563EB")
        )
        secondary_colour = (
            _clean_opt_str(branding_row.secondary_colour if branding_row else None)
            or ("#FF9933" if code == "NEAR4YOU" else "#1E40AF")
        )
        website = _clean_opt_str(comp.website if comp else None) or _clean_opt_str(
            preset.get("website")
        )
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

        brand_info = {
            "company_code": code,
            "display_name": display_name,
            "logo_url": logo_url,
            "tagline": None,
            "primary_colour": primary_colour,
            "secondary_colour": secondary_colour,
            "support_phone": support_phone,
            "support_email": support_email,
            "website": website,
        }

        ret_name = _clean_opt_str(fallback_retailer_name) or "Retailer Partner"
        ret_id = _clean_opt_str(fallback_retailer_code) or (
            f"RT-{retailer_ref_id}" if retailer_ref_id else "--"
        )
        if retailer_ref_id:
            try:
                ret = (
                    await db.execute(
                        select(RetailerModel)
                        .where(
                            RetailerModel.company_ref_id == int(company_ref_id),
                            RetailerModel.retailer_ref_id == int(retailer_ref_id),
                            RetailerModel.is_deleted == False,
                        )
                        .limit(1)
                    )
                ).scalars().first()
                if ret is not None:
                    r_code = _clean_opt_str(ret.retailer_code)
                    cand_name = _clean_opt_str(ret.owner_name) or _clean_opt_str(ret.store_name)
                    if r_code:
                        ret_id = r_code
                    if cand_name and (not r_code or cand_name.upper() != r_code.upper()):
                        ret_name = cand_name
            except Exception:
                pass

        return brand_info, {"retailer_name": ret_name, "retailer_id": ret_id}

    @classmethod
    async def get_authorized_receipt_record(
        cls,
        db: AsyncSession,
        *,
        order_id: str,
        company_ref_id: Optional[int],
        retailer_ref_id: Optional[int],
        is_admin: bool,
    ) -> Tuple[int, Optional[int], Dict[str, Any], Optional[datetime]]:
        """
        Finds the authorized Credit Card payment transaction from either:
        1. `retailer_card_audit_logs` (`action == 'CC_PAYMENT_RECEIPT'`)
        2. `bbps_transactions` (`BbpsTransactionModel`)
        Scoped strictly to company_ref_id & retailer_ref_id unless super/company admin.
        """
        clean_order = (order_id or "").strip()
        if not clean_order:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Credit card payment receipt reference is required.",
            )

        # 1. Check persisted CC_PAYMENT_RECEIPT audit snapshots
        stmt = (
            select(RetailerCardAuditLogModel)
            .where(RetailerCardAuditLogModel.action == "CC_PAYMENT_RECEIPT")
            .order_by(desc(RetailerCardAuditLogModel.ref_id))
        )
        if company_ref_id is not None:
            stmt = stmt.where(RetailerCardAuditLogModel.company_ref_id == int(company_ref_id))
        if not is_admin and retailer_ref_id is not None:
            stmt = stmt.where(RetailerCardAuditLogModel.retailer_ref_id == int(retailer_ref_id))

        rows = (await db.execute(stmt.limit(200))).scalars().all()
        for row in rows:
            if not row.details_json:
                continue
            try:
                parsed = json.loads(row.details_json)
            except Exception:
                continue
            if (
                str(parsed.get("order_id") or "") == clean_order
                or str(parsed.get("tid") or "") == clean_order
                or str(parsed.get("receipt_ref") or "") == clean_order
            ):
                parsed.setdefault("card_ref_id", row.card_ref_id)
                parsed.setdefault("masked_card_no", row.masked_card_no)
                return (
                    int(row.company_ref_id),
                    int(row.retailer_ref_id),
                    parsed,
                    row.created_at,
                )

        # 2. Fallback lookup in `bbps_transactions`
        bbps_stmt = select(BbpsTransactionModel).where(
            BbpsTransactionModel.order_id == clean_order
        )
        if company_ref_id is not None:
            bbps_stmt = bbps_stmt.where(
                BbpsTransactionModel.company_ref_id == int(company_ref_id)
            )
        if not is_admin and retailer_ref_id is not None:
            bbps_stmt = bbps_stmt.where(
                BbpsTransactionModel.user_ref_id == int(retailer_ref_id)
            )
        bbps_txn = (await db.execute(bbps_stmt)).scalars().first()
        if bbps_txn is not None:
            snap = dict(bbps_txn.mdr_config_snapshot or {})
            is_mock = bool(
                snap.get("is_mock") or (bbps_txn.order_id or "").startswith("MOCKCC")
            )
            mapped = {
                "order_id": bbps_txn.order_id,
                "tid": bbps_txn.wallet_debit_txn_id or bbps_txn.bbps_txn_id or bbps_txn.order_id,
                "receipt_ref": f"CCREC-{bbps_txn.order_id}",
                "provider_ref": bbps_txn.bbps_txn_id or bbps_txn.bbps_operator_id,
                "card_ref_id": snap.get("card_ref_id"),
                "card_name": bbps_txn.customer_name or "Cardholder",
                "masked_card_no": bbps_txn.masked_identifier,
                "bank_name": bbps_txn.biller_name,
                "card_type": snap.get("card_type") or "Credit Card",
                "bill_amount": float(bbps_txn.bill_amount or 0),
                "service_charge": float(bbps_txn.service_charge or 0),
                "gst_amount": float(bbps_txn.gst_amount or 0),
                "other_charges": 0.0,
                "total_payable": float(bbps_txn.total_debit or 0),
                "status": (
                    "REVERSED"
                    if (bbps_txn.reversal_status or "").upper() == "REVERSED"
                    else (bbps_txn.bbps_status or "PENDING").upper()
                ),
                "status_message": bbps_txn.status_message,
                "wallet_debit_status": bbps_txn.wallet_debit_status,
                "reversal_status": bbps_txn.reversal_status,
                "reversal_txn_id": bbps_txn.reversal_txn_id,
                "payment_mode": "SINGLE",
                "is_mock": is_mock,
                "execution_mode": "TEST" if is_mock else "LIVE",
                "mock_scenario": snap.get("mock_scenario"),
                "confirmed_at": (bbps_txn.updated_at or bbps_txn.created_at).isoformat()
                if (bbps_txn.updated_at or bbps_txn.created_at)
                else None,
                "retailer_name": bbps_txn.user_name,
                "retailer_code": bbps_txn.user_code,
            }
            return (
                int(bbps_txn.company_ref_id),
                int(bbps_txn.user_ref_id),
                mapped,
                bbps_txn.updated_at or bbps_txn.created_at,
            )

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Credit card payment receipt not found or access restricted.",
        )

    @classmethod
    async def build_receipt_payload(
        cls,
        db: AsyncSession,
        *,
        order_id: str,
        company_ref_id: Optional[int],
        retailer_ref_id: Optional[int],
        is_admin: bool,
        request: Optional[Request] = None,
    ) -> Dict[str, Any]:
        comp_id, ret_id, rec, row_created_at = await cls.get_authorized_receipt_record(
            db,
            order_id=order_id,
            company_ref_id=company_ref_id,
            retailer_ref_id=retailer_ref_id,
            is_admin=is_admin,
        )
        brand_info, retailer_info = await cls.resolve_brand_support_and_retailer(
            db,
            company_ref_id=comp_id,
            retailer_ref_id=ret_id,
            fallback_retailer_name=rec.get("retailer_name"),
            fallback_retailer_code=rec.get("retailer_code"),
        )

        confirmed_dt = _parse_iso_dt(rec.get("confirmed_at")) or row_created_at
        date_str, time_str, date_time_str = _format_ist_parts(confirmed_dt)

        raw_status = str(rec.get("status") or "PENDING").upper()
        w_deb_status = str(rec.get("wallet_debit_status") or "NOT_STARTED").upper()
        rev_status = str(rec.get("reversal_status") or "NONE").upper()
        failure_stage, status_headline, status_detail = _compute_refund_lifecycle(
            status_up=raw_status,
            wallet_debit_status=w_deb_status,
            reversal_status=rev_status,
            status_message=_clean_opt_str(rec.get("status_message")),
        )

        tid_val = _clean_opt_str(rec.get("tid")) or str(rec.get("order_id") or order_id)
        order_val = str(rec.get("order_id") or order_id)
        verify_token = cls.build_opaque_verification_token(
            order_id=order_val,
            company_ref_id=comp_id,
            ts_val=confirmed_dt,
        )
        verify_url = MobileRechargeReceiptService.resolve_verify_url(
            cmp_ref_id=comp_id,
            verify_token=verify_token,
            request=request,
        )
        qr_data_uri = MobileRechargeReceiptService.build_qr_data_uri(verify_url)

        masked_card = _mask_card_last4_only(rec.get("masked_card_no"), rec.get("card_last4"))
        bill_amt = float(rec.get("bill_amount") or 0)
        svc_charge = float(rec.get("service_charge") or 0)
        gst_amt = float(rec.get("gst_amount") or 0)
        other_amt = float(rec.get("other_charges") or 0)
        total_paid = float(rec.get("total_payable") or (bill_amt + svc_charge + gst_amt + other_amt))

        receipt_txn = {
            "tid": tid_val,
            "order_id": order_val,
            "receipt_ref": _clean_opt_str(rec.get("receipt_ref")) or order_val,
            "card_ref_id": rec.get("card_ref_id"),
            "card_name": _clean_opt_str(rec.get("card_name")) or "Cardholder",
            "masked_card_no": masked_card,
            "bank_name": _clean_opt_str(rec.get("bank_name")) or "Credit Card Issuer",
            "bank_short_code": _clean_opt_str(rec.get("bank_short_code")),
            "card_type": _clean_opt_str(rec.get("card_type")) or "Credit Card",
            "bill_amount": bill_amt,
            "service_charge": svc_charge,
            "gst_amount": gst_amt,
            "other_charges": other_amt,
            "total_payable": total_paid,
            "provider_ref": _clean_opt_str(rec.get("provider_ref")) or "—",
            "payment_mode": str(rec.get("payment_mode") or "SINGLE").upper(),
            "status": raw_status,
            "failure_stage": failure_stage,
            "status_headline": status_headline,
            "status_message": status_detail,
            "wallet_debit_status": w_deb_status,
            "reversal_status": rev_status,
            "reversal_txn_id": _clean_opt_str(rec.get("reversal_txn_id")),
            "is_mock": bool(rec.get("is_mock")),
            "execution_mode": "TEST" if rec.get("is_mock") else "LIVE",
            "mock_scenario": rec.get("mock_scenario") if rec.get("is_mock") else None,
            "retailer_name": retailer_info["retailer_name"],
            "retailer_id": retailer_info["retailer_id"],
            "transaction_date": date_str,
            "transaction_time": time_str,
            "date_time": date_time_str,
            "confirmed_at": confirmed_dt.isoformat() if confirmed_dt else None,
        }

        safe_tid = re.sub(r"[^A-Za-z0-9_-]", "", tid_val) or order_val
        safe_brand = re.sub(r"[^A-Za-z0-9]", "", brand_info["display_name"]) or "Near4You"

        return {
            "receipt_title": "CREDIT CARD PAYMENT RECEIPT",
            "transaction": receipt_txn,
            "brand": brand_info,
            "verification": {
                "verify_token": verify_token,
                "verify_url": verify_url,
                "qr_data_uri": qr_data_uri,
            },
            "pdf_filename": f"{safe_brand}_CreditCard_Receipt_{safe_tid}.pdf",
        }

    @classmethod
    async def build_receipt_pdf_bytes(
        cls,
        db: AsyncSession,
        *,
        order_id: str,
        company_ref_id: Optional[int],
        retailer_ref_id: Optional[int],
        is_admin: bool,
        request: Optional[Request] = None,
    ) -> Tuple[bytes, str]:
        """Generates an A4 portrait Credit Card Payment Receipt PDF matching Near4You's Recharge PDF design."""
        payload = await cls.build_receipt_payload(
            db,
            order_id=order_id,
            company_ref_id=company_ref_id,
            retailer_ref_id=retailer_ref_id,
            is_admin=is_admin,
            request=request,
        )
        t = payload["transaction"]
        brand = payload["brand"]
        ver = payload["verification"]

        buf = io.BytesIO()
        page_w, page_h = A4
        c = canvas.Canvas(buf, pagesize=A4)
        c.setTitle(f"{brand['display_name']} Credit Card Payment Receipt - {t['tid']}")

        burgundy = colors.HexColor(brand.get("primary_colour") or "#A20A3A")
        orange = colors.HexColor("#F97316")
        gold_accent = colors.HexColor("#FB923C")
        slate_dark = colors.HexColor("#0F172A")
        slate_muted = colors.HexColor("#64748B")
        border_light = colors.HexColor("#E2E8F0")
        card_tint = colors.HexColor("#F8FAFC")

        c.setFillColor(colors.white)
        c.rect(0, 0, page_w, page_h, stroke=0, fill=1)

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

        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 12)
        title_str = "CREDIT CARD PAYMENT RECEIPT"
        if t.get("is_mock"):
            title_str += "  [TEST MODE]"
        c.drawCentredString(page_w / 2, header_y - 24, title_str)

        st = str(t["status"] or "PENDING").upper()
        if st == "SUCCESS":
            st_bg = colors.HexColor("#ECFDF5")
            st_border = colors.HexColor("#86EFAC")
            st_fg = colors.HexColor("#15803D")
        elif st in ("PENDING", "INITIATED", "PROCESSING", "PENDING_PROVIDER", "TIMEOUT"):
            st_bg = colors.HexColor("#FFFBEB")
            st_border = colors.HexColor("#FCD34D")
            st_fg = colors.HexColor("#B45309")
        elif st == "REVERSED":
            st_bg = colors.HexColor("#F5F3FF")
            st_border = colors.HexColor("#C4B5FD")
            st_fg = colors.HexColor("#6D28D9")
        else:
            st_bg = colors.HexColor("#FEF2F2")
            st_border = colors.HexColor("#FECACA")
            st_fg = colors.HexColor("#B91C1C")

        banner_top = header_y - 42
        banner_h = 54
        c.setFillColor(st_bg)
        c.setStrokeColor(st_border)
        c.setLineWidth(1)
        c.roundRect(36, banner_top - banner_h, page_w - 72, banner_h, 10, stroke=1, fill=1)

        cx, cy = 62, banner_top - (banner_h / 2)
        c.setFillColor(st_fg)
        c.circle(cx, cy, 12, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 11)
        c.drawCentredString(cx, cy - 4, "OK" if st == "SUCCESS" else ("..." if "PENDING" in st else "!"))

        c.setFillColor(st_fg)
        c.setFont("Helvetica-Bold", 12.5)
        c.drawString(84, banner_top - 22, str(t.get("status_headline") or st))
        c.setFillColor(colors.HexColor("#334155"))
        c.setFont("Helvetica", 9)
        c.drawString(84, banner_top - 39, str(t.get("status_message") or "")[:90])

        c.setFillColor(st_fg)
        c.roundRect(page_w - 118, banner_top - 36, 70, 20, 10, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 8)
        c.drawCentredString(page_w - 83, banner_top - 29, st[:12])

        # Payment Summary Strip
        sum_top = banner_top - banner_h - 14
        sum_h = 68
        c.setFillColor(card_tint)
        c.setStrokeColor(border_light)
        c.roundRect(36, sum_top - sum_h, page_w - 72, sum_h, 10, stroke=1, fill=1)

        col_w = (page_w - 72) / 4.0
        c.setFillColor(slate_muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(48, sum_top - 18, "CARD ISSUER & TYPE")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(48, sum_top - 34, str(t["bank_name"])[:20])
        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 7.8)
        c.drawString(48, sum_top - 48, f"{t['card_type']} • {t['card_name']}"[:24])

        c.setFillColor(slate_muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(48 + col_w, sum_top - 18, "MASKED CARD NUMBER")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(48 + col_w, sum_top - 38, str(t["masked_card_no"]))

        c.setFillColor(slate_muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(48 + col_w * 2, sum_top - 18, "TOTAL PAID" if st == "SUCCESS" else "ATTEMPTED AMOUNT")
        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 12.5)
        c.drawString(48 + col_w * 2, sum_top - 39, f"Rs. {float(t['total_payable']):,.2f}")

        c.setFillColor(slate_muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(48 + col_w * 3, sum_top - 18, "DATE & TIME (IST)")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(48 + col_w * 3, sum_top - 34, str(t["transaction_date"]))
        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 8.2)
        c.drawString(48 + col_w * 3, sum_top - 48, str(t["transaction_time"]))

        # Retailer Info Card
        ret_top = sum_top - sum_h - 12
        ret_h = 54
        c.setFillColor(colors.white)
        c.setStrokeColor(border_light)
        c.roundRect(36, ret_top - ret_h, page_w - 72, ret_h, 10, stroke=1, fill=1)

        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(48, ret_top - 17, "RETAILER INFORMATION")
        c.setStrokeColor(border_light)
        c.line(48, ret_top - 23, page_w - 48, ret_top - 23)

        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 8.5)
        c.drawString(48, ret_top - 39, "Retailer Name:")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9.2)
        c.drawString(125, ret_top - 39, str(t["retailer_name"])[:38])

        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 8.5)
        c.drawString(340, ret_top - 39, "Retailer ID:")
        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 9.2)
        c.drawString(400, ret_top - 39, str(t["retailer_id"])[:24])

        # Transaction Details + Breakdown + QR Verification
        det_top = ret_top - ret_h - 12
        det_h = 310
        left_w = 342
        right_x = 36 + left_w + 14
        right_w = (page_w - 36) - right_x

        c.setFillColor(colors.white)
        c.setStrokeColor(border_light)
        c.roundRect(36, det_top - det_h, left_w, det_h, 10, stroke=1, fill=1)

        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(48, det_top - 19, "TRANSACTION DETAILS & PAYMENT BREAKDOWN")
        c.setStrokeColor(border_light)
        c.line(48, det_top - 25, 36 + left_w - 12, det_top - 25)

        detail_rows = [
            ("Transaction ID (TID)", _safe_text(t.get("tid"))),
            ("Order ID", _safe_text(t.get("order_id"))),
            ("Credit Card Ref ID", f"CARD-{t['card_ref_id']}" if t.get("card_ref_id") else "--"),
            ("Provider Reference", _safe_text(t.get("provider_ref"))),
            ("Payment Status", _safe_text(st)),
            ("Wallet / Refund Status", f"{t.get('wallet_debit_status')} / {t.get('reversal_status')}"),
            ("Payment Mode", f"{t.get('payment_mode')} ({t.get('execution_mode')})"),
            ("Bill Amount", f"Rs. {float(t['bill_amount']):,.2f}"),
            ("Service Fee", f"Rs. {float(t['service_charge']):,.2f}"),
            ("GST & Other Charges", f"Rs. {float(t['gst_amount']) + float(t.get('other_charges') or 0):,.2f}"),
            ("Total Amount Paid", f"Rs. {float(t['total_payable']):,.2f}"),
            ("Confirmation Time", _safe_text(t.get("date_time"))),
        ]

        row_y = det_top - 42
        for idx, (lbl, val) in enumerate(detail_rows):
            c.setFillColor(slate_muted if lbl != "Total Amount Paid" else burgundy)
            c.setFont("Helvetica-Bold" if lbl == "Total Amount Paid" else "Helvetica", 8.2)
            c.drawString(48, row_y, lbl)
            c.setFillColor(st_fg if lbl == "Payment Status" else (burgundy if lbl == "Total Amount Paid" else slate_dark))
            c.setFont("Helvetica-Bold", 8.5)
            c.drawRightString(36 + left_w - 14, row_y, str(val)[:32])
            if idx < len(detail_rows) - 1:
                c.setStrokeColor(colors.HexColor("#F1F5F9"))
                c.line(48, row_y - 5, 36 + left_w - 14, row_y - 5)
            row_y -= 21.5

        c.setFillColor(card_tint)
        c.setStrokeColor(border_light)
        c.roundRect(right_x, det_top - det_h, right_w, det_h, 10, stroke=1, fill=1)

        c.setFillColor(burgundy)
        c.setFont("Helvetica-Bold", 9)
        c.drawCentredString(right_x + right_w / 2, det_top - 22, "VERIFY RECEIPT")

        qr_png = MobileRechargeReceiptService.build_qr_png_bytes(ver["verify_url"], box_size=7)
        qr_size = 122
        qr_x = right_x + (right_w - qr_size) / 2
        qr_y = det_top - 165
        c.setFillColor(colors.white)
        c.setStrokeColor(border_light)
        c.roundRect(qr_x - 6, qr_y - 6, qr_size + 12, qr_size + 12, 8, stroke=1, fill=1)
        c.drawImage(ImageReader(io.BytesIO(qr_png)), qr_x, qr_y, width=qr_size, height=qr_size)

        c.setFillColor(slate_dark)
        c.setFont("Helvetica-Bold", 8)
        c.drawCentredString(right_x + right_w / 2, qr_y - 22, "Scan QR to verify")
        c.setFillColor(slate_muted)
        c.setFont("Helvetica", 7.2)
        c.drawCentredString(right_x + right_w / 2, qr_y - 36, "Opaque Verification Reference:")
        c.setFont("Helvetica-Bold", 7.5)
        c.drawCentredString(right_x + right_w / 2, qr_y - 49, str(t["order_id"])[:24])

        footer_h = 78
        c.setFillColor(burgundy)
        c.rect(0, 0, page_w, footer_h, stroke=0, fill=1)
        c.setFillColor(orange)
        c.rect(0, footer_h, page_w, 4, stroke=0, fill=1)

        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 11)
        c.drawCentredString(page_w / 2, footer_h - 22, f"Thank you for using {brand['display_name']}!")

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
            c.drawCentredString(page_w / 2, footer_h - 42, "   |   ".join(support_parts))

        c.setFillColor(colors.HexColor("#FECDD3"))
        c.setFont("Helvetica", 7.5)
        c.drawCentredString(page_w / 2, 13, "This is an electronically generated Credit Card receipt.")

        c.showPage()
        c.save()
        return buf.getvalue(), payload["pdf_filename"]
