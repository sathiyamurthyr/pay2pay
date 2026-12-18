"""
Sathus Global Notification Platform Client Adapter
===================================================
Centralized, multi-company, multi-domain notification client connecting Pay2Pay,
SMSPAY, and Near4You to the Sathus Notification Platform (mail.sathus.in & Meta WhatsApp).

Features:
- Dynamic Project & Domain Resolution (SMSPAY, Near4You, Pay2Pay)
- DKIM & SPF Compliant Sender Identity (donotreply@{verified_domain})
- Dynamic Responsive Branded Email Templates & Base64 PDF Attachments
- Approved Meta WhatsApp Templates (ss_auth_otp_v1, txn_status, topup_request_admin, topup_status_retailer)
- Resilient non-blocking fallback to local services if platform is unreachable
"""

import os
import html
import uuid
import base64
import asyncio
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Dict, Any, Optional, Union, List

import httpx
try:
    from sathus_notification.client import SathusNotificationClient
except ImportError:
    try:
        from app.infrastructure.adapters.sathus_notification.client import SathusNotificationClient
    except ImportError:
        try:
            from app.sathus_notification.client import SathusNotificationClient
        except ImportError:
            class SathusNotificationClient:  # type: ignore
                """Fallback client when notification package is not installed."""
                def __init__(self, api_key: str, base_url: str = "http://localhost:8000"):
                    self.api_key = api_key
                    self.base_url = base_url.rstrip("/")
                    self.headers = {"X-API-Key": self.api_key, "Content-Type": "application/json"}

                async def send_async(self, **kwargs) -> Dict[str, Any]:
                    return {"status": "MOCK", "detail": "Notification platform package not installed"}

                async def send_event_async(self, **kwargs) -> Dict[str, Any]:
                    return {"status": "MOCK", "detail": "Notification platform package not installed"}

from app.core.config import settings
from app.infrastructure.adapters.sathus_email_template import (
    BRAND_PRIMARY,
    OFFICIAL_CID_LOGO,
    OFFICIAL_PUBLIC_LOGO_URL,
    OFFICIAL_SENDER_EMAIL,
    OFFICIAL_SENDER_NAME,
    render_sathus_email,
)

logger = logging.getLogger("global_notification_platform")

# Company Metadata Presets (standardized on Sathus Technology branding & noreply@sathus.in)
COMPANY_CONFIGS = {
    "PAY2PAY": {
        "project_code": "PAY2PAY",
        "name": "Sathus Technology (Pay2Pay Portal)",
        "domain": "pay2pay.in",
        "sender_email": OFFICIAL_SENDER_EMAIL,
        "sender_name": OFFICIAL_SENDER_NAME,
        "support_email": "support@pay2pay.in",
        "primary_color": BRAND_PRIMARY,
        "api_key_attr": "NOTIFICATION_PLATFORM_API_KEY_PAY2PAY",
    },
    "SMSPAY": {
        "project_code": "SMSPAY",
        "name": "Sathus Technology (SMSPAY Portal)",
        "domain": "smspay.store",
        "sender_email": OFFICIAL_SENDER_EMAIL,
        "sender_name": OFFICIAL_SENDER_NAME,
        "support_email": "support@smspay.store",
        "primary_color": BRAND_PRIMARY,
        "api_key_attr": "NOTIFICATION_PLATFORM_API_KEY_SMSPAY",
    },
    "NEAR4YOU": {
        "project_code": "NEAR4YOU",
        "name": "Sathus Technology (Near4You Portal)",
        "domain": "near4you.store",
        "sender_email": OFFICIAL_SENDER_EMAIL,
        "sender_name": OFFICIAL_SENDER_NAME,
        "support_email": "support@near4you.store",
        "primary_color": BRAND_PRIMARY,
        "api_key_attr": "NOTIFICATION_PLATFORM_API_KEY_NEAR4YOU",
    },
}

class GlobalNotificationPlatformClient:
    """Enterprise centralized notification client with dynamic multi-tenant resolution."""

    def __init__(self):
        url = os.getenv("NOTIFICATION_PLATFORM_URL") or getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        self.base_url = url
        self.fallback_url = "http://sathus_notification_api:8000"
        self.enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", True)

    def resolve_company_code(self, company_context: Any = None) -> str:
        """
        Dynamically resolves the company code ('PAY2PAY', 'SMSPAY', or 'NEAR4YOU')
        from string, integer company_ref_id, dict, or DB model.
        """
        if not company_context:
            return "PAY2PAY"

        # Check integer company_ref_id
        if isinstance(company_context, int):
            if company_context == 2:
                return "SMSPAY"
            if company_context == 1:
                return "NEAR4YOU"
            if company_context == 47:
                return "PAY2PAY"

        # Check string identifier
        if isinstance(company_context, str):
            clean = company_context.strip().upper()
            if "SMSPAY" in clean or "SMSPAY.STORE" in clean or "SMSPAY.IN" in clean:
                return "SMSPAY"
            if "NEAR4YOU" in clean or "NEAR 4 YOU" in clean or "NEAR4YOU.STORE" in clean:
                return "NEAR4YOU"
            if "PAY2PAY" in clean or "PAY2PAY.IN" in clean:
                return "PAY2PAY"
            # numeric string
            if clean == "2":
                return "SMSPAY"
            if clean == "1":
                return "NEAR4YOU"
            if clean == "47":
                return "PAY2PAY"

        # Check dictionary or model
        if isinstance(company_context, dict):
            code = str(company_context.get("company_code") or company_context.get("company_name") or company_context.get("domain") or "").upper()
            return self.resolve_company_code(code)

        # Check DB Model attributes
        for attr in ("company_code", "company_name", "website", "domain", "company_ref_id"):
            if hasattr(company_context, attr):
                val = getattr(company_context, attr)
                if val:
                    res = self.resolve_company_code(val)
                    if res != "PAY2PAY" or "PAY2PAY" in str(val).upper():
                        return res

        return "PAY2PAY"

    def get_client(self, company_context: Any = None, base_url: Optional[str] = None) -> tuple[SathusNotificationClient, Dict[str, Any]]:
        """Instantiates or returns SathusNotificationClient for the resolved company."""
        code = self.resolve_company_code(company_context)
        cfg = COMPANY_CONFIGS.get(code, COMPANY_CONFIGS["PAY2PAY"])
        api_key = getattr(settings, cfg["api_key_attr"], None) or os.getenv(cfg["api_key_attr"], "")
        client = SathusNotificationClient(api_key=api_key or "", base_url=base_url or self.base_url)
        return client, cfg

    # ── EMAIL DISPATCH METHODS ────────────────────────────────────────────────

    async def send_auth_otp_email(
        self,
        recipient_email: str,
        recipient_name: str,
        otp_code: str,
        valid_minutes: str = "10",
        company_context: Any = None,
        idempotency_key: Optional[str] = None
    ) -> Dict[str, Any]:
        """Dispatches dynamic branded Auth OTP email via Sathus Notification Platform."""
        if not self.enabled:
            return {"status": "FALLBACK_REQUIRED", "reason": "Platform disabled"}

        client, cfg = self.get_client(company_context)
        logger.info(f"[NOTIF PLATFORM] Sending AUTH_OTP email to {recipient_email} as {cfg['project_code']}...")

        try:
            res = await client.send_event_async(
                event_type="AUTH_OTP",
                event_category="AUTH",
                channel="email",
                recipient_email=recipient_email,
                recipient_name=recipient_name or f"{cfg['name']} User",
                data={
                    "otp_code": otp_code,
                    "valid_minutes": valid_minutes,
                    "company_name": cfg["name"],
                    "project_code": cfg["project_code"],
                },
                idempotency_key=idempotency_key or f"otp_{recipient_email}_{otp_code}",
                timeout=8.0
            )
            return {
                "status": "SUCCESS",
                "delivered": True,
                "provider": "SATHUS_NOTIFICATION_PLATFORM",
                "notification_id": res.get("notification_id"),
                "project_code": cfg["project_code"],
                "sender": cfg["sender_email"],
                "recipient": recipient_email,
                "data": res
            }
        except Exception as e:
            logger.warning(f"[NOTIF PLATFORM EMAIL OTP NOTICE] Delivery to {recipient_email} encountered error: {e}. Falling back to local SMTP.")
            return {"status": "FALLBACK_REQUIRED", "detail": str(e)}

    async def send_password_reset_email(
        self,
        recipient_email: str,
        recipient_name: str,
        reset_link: str,
        company_context: Any = None,
        idempotency_key: Optional[str] = None
    ) -> Dict[str, Any]:
        """Dispatches dynamic branded Password Reset email via Sathus Notification Platform."""
        if not self.enabled:
            return {"status": "FALLBACK_REQUIRED", "reason": "Platform disabled"}

        client, cfg = self.get_client(company_context)
        logger.info(f"[NOTIF PLATFORM] Sending PASSWORD_RESET email to {recipient_email} as {cfg['project_code']}...")

        try:
            res = await client.send_event_async(
                event_type="PASSWORD_RESET",
                event_category="AUTH",
                channel="email",
                recipient_email=recipient_email,
                recipient_name=recipient_name or f"{cfg['name']} User",
                data={
                    "reset_link": reset_link,
                    "company_name": cfg["name"],
                    "project_code": cfg["project_code"],
                },
                idempotency_key=idempotency_key or f"pwd_reset_{recipient_email}_{uuid.uuid4().hex[:8]}",
                timeout=8.0
            )
            return {
                "status": "SUCCESS",
                "delivered": True,
                "provider": "SATHUS_NOTIFICATION_PLATFORM",
                "notification_id": res.get("notification_id"),
                "project_code": cfg["project_code"],
                "sender": cfg["sender_email"],
                "recipient": recipient_email,
                "data": res
            }
        except Exception as e:
            logger.warning(f"[NOTIF PLATFORM PWD RESET NOTICE] Delivery to {recipient_email} encountered error: {e}. Falling back to local SMTP.")
            return {"status": "FALLBACK_REQUIRED", "detail": str(e)}

    async def send_statement_email(
        self,
        recipient_email: str,
        recipient_name: str,
        statement_date: str,
        opening_balance: float,
        total_credit: float,
        total_debit: float,
        closing_balance: float,
        pdf_bytes: bytes,
        filename: Optional[str] = None,
        password_hint: Optional[str] = None,
        company_context: Any = None,
        idempotency_key: Optional[str] = None
    ) -> Dict[str, Any]:
        """Dispatches dynamic branded daily account statement with PDF attachment via platform."""
        if not self.enabled:
            return {"status": "FALLBACK_REQUIRED", "reason": "Platform disabled"}

        client, cfg = self.get_client(company_context)
        file_name = filename or f"{cfg['project_code']}_Statement_{statement_date}.pdf"
        pdf_b64 = base64.b64encode(pdf_bytes).decode("utf-8") if pdf_bytes else None

        attachments = []
        if pdf_b64:
            attachments.append({
                "filename": file_name,
                "content_base64": pdf_b64,
                "content_type": "application/pdf"
            })

        logger.info(f"[NOTIF PLATFORM] Sending ACCOUNT_STATEMENT email to {recipient_email} as {cfg['project_code']}...")

        try:
            res = await client.send_event_async(
                event_type="ACCOUNT_STATEMENT",
                event_category="FINANCIAL",
                channel="email",
                recipient_email=recipient_email,
                recipient_name=recipient_name or "Retailer",
                title=f"{cfg['name']} Daily Account Statement",
                data={
                    "statement_date": statement_date,
                    "opening_balance": opening_balance,
                    "total_credit": total_credit,
                    "total_debit": total_debit,
                    "closing_balance": closing_balance,
                    "password_hint": password_hint or "PAN Number in UPPERCASE",
                    "company_name": cfg["name"],
                    "project_code": cfg["project_code"],
                },
                attachments=attachments,
                idempotency_key=idempotency_key or f"stmt_{recipient_email}_{statement_date}",
                timeout=12.0
            )
            return {
                "status": "SUCCESS",
                "delivered": True,
                "provider": "SATHUS_NOTIFICATION_PLATFORM",
                "notification_id": res.get("notification_id"),
                "project_code": cfg["project_code"],
                "sender": cfg["sender_email"],
                "recipient": recipient_email,
                "data": res
            }
        except Exception as e:
            logger.warning(f"[NOTIF PLATFORM STATEMENT NOTICE] Delivery to {recipient_email} encountered error: {e}. Falling back to local SMTP.")
            return {"status": "FALLBACK_REQUIRED", "detail": str(e)}

    # ── WHATSAPP DISPATCH METHODS ─────────────────────────────────────────────

    async def send_auth_otp_whatsapp(
        self,
        mobile_number: str,
        otp_code: str,
        company_context: Any = None,
        idempotency_key: Optional[str] = None
    ) -> Dict[str, Any]:
        """Dispatches WhatsApp Authentication OTP using official Meta template (ss_auth_otp_v1)."""
        clean_mobile = "".join(filter(str.isdigit, str(mobile_number)))
        formatted_mobile = f"+91{clean_mobile[-10:]}" if len(clean_mobile) >= 10 else f"+91{clean_mobile}"
        client, cfg = self.get_client(company_context)

        if not getattr(settings, "WHATSAPP_OTP_ENABLED", False):
            logger.info(f"[NOTIF PLATFORM WA OTP DISABLED] Skipping external WhatsApp OTP API call for {formatted_mobile} ({cfg['project_code']}).")
            return {
                "status": "DISABLED",
                "delivered": False,
                "disabled": True,
                "project_code": cfg["project_code"],
                "recipient": formatted_mobile,
                "reason": "External WhatsApp OTP API calling is disabled.",
            }

        if not self.enabled:
            return {"status": "FALLBACK_REQUIRED", "reason": "Platform disabled"}

        logger.info(f"[NOTIF PLATFORM] Sending WhatsApp OTP to {formatted_mobile} as {cfg['project_code']}...")

        try:
            res = await client.send_async(
                channel="whatsapp",
                recipient_phone=formatted_mobile,
                template_code="ss_auth_otp_v1",
                variables={"otp_code": otp_code},
                idempotency_key=idempotency_key or f"wa_otp_{clean_mobile}_{otp_code}",
                timeout=8.0
            )
            return {
                "status": "SUCCESS",
                "delivered": True,
                "provider": "SATHUS_NOTIFICATION_PLATFORM",
                "notification_id": res.get("notification_id"),
                "project_code": cfg["project_code"],
                "recipient": formatted_mobile,
                "data": res
            }
        except Exception as e:
            logger.warning(f"[NOTIF PLATFORM WA OTP NOTICE] Delivery to {formatted_mobile} encountered error: {e}. Falling back to Meta API.")
            return {"status": "FALLBACK_REQUIRED", "detail": str(e)}

    async def send_payout_status_whatsapp(
        self,
        mobile_number: str,
        customer_name: str,
        amount: float,
        transaction_id: str,
        date_time_str: str,
        status: str,
        receipt_token: str,
        company_context: Any = None,
        idempotency_key: Optional[str] = None
    ) -> Dict[str, Any]:
        """Dispatches WhatsApp Payout Status using official Meta template (txn_status)."""
        if not self.enabled:
            return {"status": "FALLBACK_REQUIRED", "reason": "Platform disabled"}

        client, cfg = self.get_client(company_context)
        clean_mobile = "".join(filter(str.isdigit, str(mobile_number)))
        formatted_mobile = f"+91{clean_mobile[-10:]}" if len(clean_mobile) >= 10 else f"+91{clean_mobile}"

        logger.info(f"[NOTIF PLATFORM] Sending WhatsApp Payout Status to {formatted_mobile} ({transaction_id}) as {cfg['project_code']}...")

        try:
            res = await client.send_async(
                channel="whatsapp",
                recipient_phone=formatted_mobile,
                template_code="txn_status",
                variables={
                    "customer_name": customer_name,
                    "amount": f"{amount:.2f}",
                    "transaction_id": transaction_id,
                    "date_time": date_time_str,
                    "status": status,
                    "receipt_token": receipt_token
                },
                idempotency_key=idempotency_key or f"wa_txn_{transaction_id}_{status}",
                timeout=8.0
            )
            return {
                "status": "SUCCESS",
                "delivered": True,
                "provider": "SATHUS_NOTIFICATION_PLATFORM",
                "notification_id": res.get("notification_id"),
                "project_code": cfg["project_code"],
                "recipient": formatted_mobile,
                "receipt_url": f"https://receipt.{cfg['domain']}/r/{receipt_token}",
                "data": res
            }
        except Exception as e:
            logger.warning(f"[NOTIF PLATFORM WA TXN NOTICE] Delivery to {formatted_mobile} encountered error: {e}. Falling back to Meta API.")
            return {"status": "FALLBACK_REQUIRED", "detail": str(e)}

    async def send_topup_alert_whatsapp(
        self,
        mobile_number: str,
        retailer_name: str,
        retailer_id: str,
        request_id: str,
        amount: float,
        payment_mode: str,
        requested_at: str,
        status: str,
        view_id: str,
        is_admin: bool = False,
        company_context: Any = None,
        idempotency_key: Optional[str] = None,
        extra_variables: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Dispatches WhatsApp Top-up Alert using Meta template (topup_request_admin or topup_status_retailer)."""
        if not self.enabled:
            return {"status": "FALLBACK_REQUIRED", "reason": "Platform disabled"}

        client, cfg = self.get_client(company_context)
        clean_mobile = "".join(filter(str.isdigit, str(mobile_number)))
        formatted_mobile = f"+91{clean_mobile[-10:]}" if len(clean_mobile) >= 10 else f"+91{clean_mobile}"
        template_name = "topup_request_admin" if is_admin else "topup_status_retailer"

        logger.info(f"[NOTIF PLATFORM] Sending WhatsApp Topup Alert ({template_name}) to {formatted_mobile} as {cfg['project_code']}...")

        if is_admin:
            variables = {
                "retailer_name": retailer_name,
                "retailer_id": retailer_id,
                "request_id": request_id,
                "amount": f"{amount:.2f}",
                "payment_mode": payment_mode,
                "requested_at": requested_at,
                "status": status,
                "view_id": view_id
            }
        else:
            extra = extra_variables or {}
            variables = {
                "retailer_name": retailer_name,
                "request_id": request_id,
                "amount_requested": str(extra.get("amount_requested") or f"{amount:.2f}"),
                "approved_amount": str(extra.get("approved_amount") or f"{amount:.2f}"),
                "wallet_credit": str(extra.get("wallet_credit") or f"{amount:.2f}"),
                "payment_mode": payment_mode,
                "transaction_id": str(extra.get("transaction_id") or request_id),
                "approved_at": str(extra.get("approved_at") or requested_at),
                "status": status,
                "view_id": view_id
            }

        try:
            res = await client.send_async(
                channel="whatsapp",
                recipient_phone=formatted_mobile,
                template_code=template_name,
                variables=variables,
                idempotency_key=idempotency_key or f"wa_topup_{request_id}_{status}",
                timeout=8.0
            )
            return {
                "status": "SUCCESS",
                "delivered": True,
                "provider": "SATHUS_NOTIFICATION_PLATFORM",
                "notification_id": res.get("notification_id"),
                "project_code": cfg["project_code"],
                "recipient": formatted_mobile,
                "data": res
            }
        except Exception as e:
            logger.warning(f"[NOTIF PLATFORM TOPUP WA NOTICE] Delivery to {formatted_mobile} encountered error: {e}. Falling back to Meta API.")
            return {"status": "FALLBACK_REQUIRED", "detail": str(e)}

    async def send_payin_wallet_topup_whatsapp(
        self,
        mobile_number: str,
        retailer_name: str,
        transaction_id: str,
        amount: float,
        date_time_str: str,
        payment_mode: str,
        status: str,
        receipt_token: str,
        company_context: Any = None,
        idempotency_key: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Dispatches WhatsApp Wallet Top-Up notification to Retailer using Meta template: payin_wallet_topup_notification.
        Template ID: 2039975033358041
        Variables:
            {{1}}: Retailer Name
            {{2}}: Outcome verb (e.g. "successful" or "credited")
            {{3}}: Transaction ID
            {{4}}: Amount (formatted with ₹)
            {{5}}: Payment Date
            {{6}}: Payment Mode
            {{7}}: Status
            {{8}}: Company Name
        Receipt parameter: receipt_token (points to https://receipt.sathus.in/r/{receipt_token})
        """
        if not self.enabled:
            return {"status": "FALLBACK_REQUIRED", "reason": "Platform disabled"}

        client, cfg = self.get_client(company_context)
        clean_mobile = "".join(filter(str.isdigit, str(mobile_number or "")))
        formatted_mobile = f"+91{clean_mobile[-10:]}" if len(clean_mobile) >= 10 else f"+91{clean_mobile}"

        company_display = "SMSPAY" if cfg["project_code"] == "SMSPAY" else ("Pay2Pay" if cfg["project_code"] == "PAY2PAY" else "Near4You")
        outcome_verb = "credited" if status.upper() == "SUCCESS" else status.lower()

        try:
            amt_num = float(amount)
            amt_str = f"₹{amt_num:,.2f}"
        except Exception:
            amt_str = f"₹{amount}"

        safe_token = str(receipt_token or transaction_id).strip()

        variables = {
            "1": retailer_name or "Retailer",
            "2": outcome_verb,
            "3": transaction_id,
            "4": amt_str,
            "5": date_time_str,
            "6": payment_mode or "CARD",
            "7": status.upper(),
            "8": company_display,
            "retailer_name": retailer_name or "Retailer",
            "outcome": outcome_verb,
            "transaction_id": transaction_id,
            "amount": amt_str,
            "payment_date": date_time_str,
            "payment_mode": payment_mode or "CARD",
            "status": status.upper(),
            "company_name": company_display,
            "receipt_token": safe_token,
            "button_param": safe_token,
            "view_id": safe_token,
            "receipt_url": f"https://receipt.{cfg['domain']}/r/{safe_token}"
        }

        logger.info(
            f"[NOTIF PLATFORM] Sending WhatsApp payin_wallet_topup_notification to {formatted_mobile} ({transaction_id}) as {cfg['project_code']}..."
        )

        try:
            res = await client.send_async(
                channel="whatsapp",
                recipient_phone=formatted_mobile,
                template_code="payin_wallet_topup_notification",
                variables=variables,
                idempotency_key=idempotency_key or f"wa_payin_{transaction_id}_{status}",
                timeout=8.0
            )
            return {
                "status": "SUCCESS",
                "delivered": True,
                "provider": "SATHUS_NOTIFICATION_PLATFORM",
                "notification_id": res.get("notification_id"),
                "project_code": cfg["project_code"],
                "recipient": formatted_mobile,
                "receipt_url": f"https://receipt.{cfg['domain']}/r/{safe_token}",
                "data": res
            }
        except Exception as e:
            # If default base_url failed due to network/host, attempt docker fallback URL
            if self.fallback_url and self.base_url != self.fallback_url:
                try:
                    logger.info(f"[NOTIF PLATFORM] Retrying WhatsApp with fallback URL {self.fallback_url}...")
                    fb_client, _ = self.get_client(company_context, base_url=self.fallback_url)
                    res = await fb_client.send_async(
                        channel="whatsapp",
                        recipient_phone=formatted_mobile,
                        template_code="payin_wallet_topup_notification",
                        variables=variables,
                        idempotency_key=idempotency_key or f"wa_payin_{transaction_id}_{status}",
                        timeout=8.0
                    )
                    self.base_url = self.fallback_url
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "provider": "SATHUS_NOTIFICATION_PLATFORM",
                        "notification_id": res.get("notification_id"),
                        "project_code": cfg["project_code"],
                        "recipient": formatted_mobile,
                        "receipt_url": f"https://receipt.{cfg['domain']}/r/{safe_token}",
                        "data": res
                    }
                except Exception as fb_err:
                    logger.warning(f"[NOTIF PLATFORM] Fallback retry also failed: {fb_err}")
            logger.warning(f"[NOTIF PLATFORM PAYIN WA NOTICE] Delivery to {formatted_mobile} encountered error: {e}. Falling back to Meta API.")
            return {"status": "FALLBACK_REQUIRED", "detail": str(e)}

    async def send_payin_wallet_topup_email(
        self,
        recipient_email: str,
        recipient_name: str,
        transaction_id: str,
        amount: float,
        net_credit: float,
        payment_mode: str,
        payment_date: str,
        status: str,
        receipt_token: str,
        company_context: Any = None,
        idempotency_key: Optional[str] = None,
        failure_reason: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Dispatches automated branded email notification to Retailer for wallet top-up payment confirmation (SUCCESS or FAILED).
        Uses Sathus Notification Platform first, with immediate automatic fallback to Local SMTP.
        """
        if not recipient_email or "@" not in recipient_email:
            logger.warning(f"[NOTIF PLATFORM] Skipping email: Invalid recipient email '{recipient_email}'")
            return {"status": "SKIPPED", "reason": "No valid email address"}

        client, cfg = self.get_client(company_context)
        safe_token = str(receipt_token or transaction_id).strip()
        receipt_url = f"https://receipt.{cfg['domain']}/r/{safe_token}"

        safe_status = status.upper()
        is_success = safe_status == "SUCCESS"
        is_pending = safe_status in ("PENDING", "PROCESSING")
        subject = f"Sathus Technology – Wallet Top-Up {safe_status} [{transaction_id}]"
        tone = "success" if is_success else ("warning" if is_pending else "danger")

        rows: List[tuple[str, Any]] = [
            ("Transaction Ref ID (TID)", transaction_id),
            ("Gross Payment", f"₹{float(amount):,.2f}"),
            ("Payment Date", payment_date),
            ("Payment Mode", payment_mode),
            ("Status", safe_status),
        ]
        if is_success:
            rows.insert(2, ("Net Wallet Credit", f"₹{float(net_credit or amount):,.2f}"))
        elif failure_reason:
            rows.append(("Failure Note", failure_reason))

        status_msg_html = (
            "Your wallet top-up payment has been <strong>successfully processed</strong> and your main wallet has been credited."
            if is_success
            else f"Your wallet top-up payment attempt could not be completed. Reason: {html.escape(failure_reason or 'Payment failed or declined at gateway.')}"
        )
        status_msg_text = (
            "Your wallet top-up payment has been successfully processed and your main wallet has been credited."
            if is_success
            else f"Your wallet top-up payment could not be completed. Reason: {failure_reason or 'Declined at gateway.'}"
        )

        rendered = render_sathus_email(
            title=f"Wallet Top-Up {safe_status} – {transaction_id}",
            category="PAYMENT RECEIPT",
            greeting_name=recipient_name or "Valued Partner",
            intro_html=status_msg_html,
            intro_text=status_msg_text,
            highlight_label="Total Credited Amount" if is_success else "Attempted Top-Up Amount",
            highlight_value=f"₹{float(net_credit or amount):,.2f}" if is_success else f"₹{float(amount):,.2f}",
            highlight_subtext=f"Transaction Ref: {transaction_id}",
            highlight_tone=tone,
            rows=rows,
            action_label="View Official Digital Receipt",
            action_url=receipt_url,
            security_note_html="Keep this transaction reference for audit and reconciliation.",
            security_note_text="Keep this transaction reference for audit and reconciliation.",
            support_email=cfg.get("support_email", ""),
            use_cid_logo=False,
        )
        html_body = rendered["html_body"]

        if self.enabled and getattr(client, "api_key", ""):
            logger.info(f"[NOTIF PLATFORM] Sending PayIn notification email as {cfg['project_code']}...")
            try:
                res = await client.send_async(
                    channel="email",
                    recipient_email=recipient_email,
                    recipient_name=recipient_name or "Retailer Partner",
                    custom_subject=subject,
                    custom_body=html_body,
                    idempotency_key=idempotency_key or f"email_payin_{transaction_id}_{status}",
                    timeout=10.0
                )
                return {
                    "status": "SUCCESS",
                    "delivered": True,
                    "provider": "SATHUS_NOTIFICATION_PLATFORM",
                    "notification_id": res.get("notification_id"),
                    "project_code": cfg["project_code"],
                    "sender": OFFICIAL_SENDER_EMAIL,
                    "recipient": recipient_email,
                    "data": res
                }
            except Exception as e:
                if self.fallback_url and self.base_url != self.fallback_url:
                    try:
                        logger.info(f"[NOTIF PLATFORM] Retrying email with fallback URL {self.fallback_url}...")
                        fb_client, _ = self.get_client(company_context, base_url=self.fallback_url)
                        res = await fb_client.send_async(
                            channel="email",
                            recipient_email=recipient_email,
                            recipient_name=recipient_name or "Retailer Partner",
                            custom_subject=subject,
                            custom_body=html_body,
                            idempotency_key=idempotency_key or f"email_payin_{transaction_id}_{status}",
                            timeout=10.0
                        )
                        self.base_url = self.fallback_url
                        return {
                            "status": "SUCCESS",
                            "delivered": True,
                            "provider": "SATHUS_NOTIFICATION_PLATFORM",
                            "notification_id": res.get("notification_id"),
                            "project_code": cfg["project_code"],
                            "sender": OFFICIAL_SENDER_EMAIL,
                            "recipient": recipient_email,
                            "data": res
                        }
                    except Exception as fb_err:
                        logger.warning(f"[NOTIF PLATFORM] Email fallback retry also failed: {fb_err}")
                logger.warning(f"[NOTIF PLATFORM PAYIN EMAIL NOTICE] Platform delivery error ({e}). Executing direct SMTP fallback.")

        # Direct SMTP Fallback
        from app.infrastructure.adapters.email_service import email_service
        return await email_service.send_payin_notification_email(
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            transaction_id=transaction_id,
            amount=amount,
            net_credit=net_credit,
            payment_mode=payment_mode,
            payment_date=payment_date,
            status=safe_status,
            receipt_token=safe_token,
            company_context=company_context,
            failure_reason=failure_reason
        )

    @staticmethod
    def _format_login_timestamp(login_timestamp: Optional[datetime], tz_name: Optional[str]) -> str:
        dt = login_timestamp or datetime.now(timezone.utc)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        chosen_tz = (tz_name or "Asia/Kolkata").strip() or "Asia/Kolkata"
        try:
            zone = ZoneInfo(chosen_tz)
            local_dt = dt.astimezone(zone)
            tz_abbr = local_dt.tzname() or chosen_tz
            return f"{local_dt.strftime('%d %b %Y, %I:%M:%S %p')} {tz_abbr} ({chosen_tz})"
        except Exception:
            ist = dt.astimezone(timezone.utc)
            return f"{ist.strftime('%d %b %Y, %H:%M:%S')} UTC"

    def build_retailer_login_notification_email_content(
        self,
        *,
        retailer_name: str,
        retailer_id: str,
        login_timestamp: Optional[datetime] = None,
        timezone_name: Optional[str] = "Asia/Kolkata",
        device_type: Optional[str] = None,
        os_name: Optional[str] = None,
        os_version: Optional[str] = None,
        browser_name: Optional[str] = None,
        browser_version: Optional[str] = None,
        ip_address: Optional[str] = None,
        permission_status: Optional[str] = None,
        capture_source: Optional[str] = None,
        location_source: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        accuracy_meters: Optional[float] = None,
        location_address: Optional[str] = None,
        city: Optional[str] = None,
        district: Optional[str] = None,
        state: Optional[str] = None,
        country: Optional[str] = None,
        postal_code: Optional[str] = None,
        company_context: Any = None,
    ) -> Dict[str, str]:
        code = self.resolve_company_code(company_context)
        cfg = COMPANY_CONFIGS.get(code, COMPANY_CONFIGS["NEAR4YOU"])
        support_email = cfg.get("support_email", f"support@{cfg['domain']}")

        subject = "New Login Detected – Retailer Account"
        formatted_time = self._format_login_timestamp(login_timestamp, timezone_name)

        perm_upper = (permission_status or "UNAVAILABLE").strip().upper()
        src_upper = (capture_source or "NONE").strip().upper()
        loc_src_upper = (location_source or "").strip().upper()
        has_coords = (
            latitude is not None
            and longitude is not None
            and perm_upper == "GRANTED"
        )

        if perm_upper == "GRANTED" and has_coords:
            perm_display = "Granted (Browser GPS)" if src_upper == "BROWSER_GPS" else "Granted"
        elif perm_upper == "DENIED":
            perm_display = "Denied by User"
        elif perm_upper == "TIMEOUT":
            perm_display = "Timed Out"
        elif perm_upper == "UNAVAILABLE":
            perm_display = "Unavailable"
        else:
            perm_display = perm_upper.replace("_", " ").title()

        os_display = f"{os_name or 'Unknown'} {os_version or ''}".strip()
        browser_display = f"{browser_name or 'Unknown'} {browser_version or ''}".strip()
        dev_type_display = (device_type or "Unknown").replace("_", " ").title()
        ip_display = ip_address or "Unknown"

        clean_city = (city or "").strip() or None
        clean_district = (district or "").strip() or None
        clean_state = (state or "").strip() or None
        clean_country = (country or "").strip() or None
        clean_postal = (postal_code or "").strip() or None

        if clean_district and clean_state:
            if clean_district.lower() == clean_state.lower() or (clean_city and clean_district.lower() == clean_city.lower()):
                district_state_display = clean_state
            else:
                district_state_display = f"{clean_district}, {clean_state}"
        else:
            district_state_display = clean_state or clean_district

        # Primary readable place line (never raw coordinates alone)
        place_parts: List[str] = []
        for candidate in (clean_city, district_state_display, clean_country):
            if candidate and not any(candidate.lower() == p.lower() for p in place_parts):
                place_parts.append(candidate)
        place_summary = ", ".join(place_parts)

        coarse_parts = [p for p in [clean_city, clean_state, clean_postal, clean_country] if p]
        coarse_region = ", ".join(coarse_parts)

        rows: List[tuple[str, Any]] = [
            ("Retailer Name", retailer_name or "Retailer Partner"),
            ("Retailer Reference ID", retailer_id or "--"),
            ("Login Date & Time", formatted_time),
            ("Device Type", dev_type_display),
            ("Operating System", os_display),
            ("Browser", browser_display),
            ("IP Address", ip_display),
            ("Location Permission", perm_display),
        ]

        location_card_html = ""
        location_card_text = ""

        if has_coords:
            lat_str = f"{float(latitude):.6f}"
            lng_str = f"{float(longitude):.6f}"
            coords_display = f"{lat_str}, {lng_str}"
            maps_url = f"https://www.google.com/maps?q={lat_str},{lng_str}"
            accuracy_display = f"±{float(accuracy_meters):.1f} m" if accuracy_meters is not None else "Not reported"

            if place_summary:
                card_place_display = place_summary
            elif location_address:
                card_place_display = location_address
            else:
                card_place_display = f"Verified GPS Region ({lat_str}, {lng_str})"

            parts = [p for p in [location_address, clean_city, clean_state, clean_postal, clean_country] if p]
            if location_address:
                extra = [p for p in [clean_city, clean_state, clean_postal, clean_country] if p and p.lower() not in location_address.lower()]
                address_display = ", ".join([location_address] + extra) if extra else location_address
            else:
                address_display = ", ".join(parts) if parts else card_place_display

            banner_html = f"<strong>Verified Sign-In Location (GPS-Verified):</strong> {html.escape(address_display)}"
            banner_text = f"Verified Sign-In Location (GPS-Verified): {address_display}"
            banner_tone = "success"

            e_place = html.escape(card_place_display)
            e_maps = html.escape(maps_url)
            e_addr = html.escape(address_display)
            location_card_html = (
                "<tr><td style='padding:0 24px 16px 24px;'>"
                "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
                "style='background-color:#FFFFFF;border:1.5px solid #A20A3A;border-top:4px solid #A20A3A;border-radius:12px;overflow:hidden;'>"
                "<tr><td style='padding:16px 18px;'>"
                "<table role='presentation' width='100%' cellpadding='0' cellspacing='0'>"
                "<tr>"
                "<td style='font-size:11px;font-weight:800;letter-spacing:0.8px;text-transform:uppercase;color:#A20A3A;'>Verified Login Location</td>"
                "<td align='right'><span style='display:inline-block;background-color:#FFF4E8;color:#9A4D00;border:1px solid #FF9933;border-radius:999px;padding:2px 9px;font-size:10px;font-weight:800;text-transform:uppercase;'>GPS-Verified</span></td>"
                "</tr>"
                "</table>"
                f"<a href='{e_maps}' target='_blank' rel='noopener noreferrer' style='display:block;text-decoration:none;margin-top:10px;'>"
                f"<div style='font-size:16px;font-weight:800;color:#292329;line-height:1.35;'>{e_place}</div>"
                f"<div style='margin-top:4px;font-size:12px;color:#625B60;line-height:1.45;'>{e_addr}</div>"
                "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='margin-top:10px;background-color:#FAF8F9;border:1px solid #E8E2E5;border-radius:8px;'>"
                "<tr>"
                f"<td style='padding:8px 12px;font-size:12px;color:#292329;font-family:Segoe UI,Arial,monospace;'><strong>Latitude:</strong> {lat_str}</td>"
                f"<td style='padding:8px 12px;font-size:12px;color:#292329;font-family:Segoe UI,Arial,monospace;'><strong>Longitude:</strong> {lng_str}</td>"
                "</tr>"
                "</table>"
                "</a>"
                "<div style='margin-top:14px;'>"
                f"<a href='{e_maps}' target='_blank' rel='noopener noreferrer' "
                "style='display:inline-block;background-color:#A20A3A;color:#FFFFFF;border-bottom:2px solid #FF9933;"
                "font-size:13px;font-weight:700;text-decoration:none;padding:10px 20px;border-radius:8px;'>"
                "View Location on Google Maps</a>"
                "</div>"
                "</td></tr></table></td></tr>"
            )
            location_card_text = (
                "Verified Login Location (GPS-Verified)\n"
                f"{card_place_display}\n"
                f"Latitude: {lat_str}\n"
                f"Longitude: {lng_str}\n"
                f"View Location on Google Maps: {maps_url}"
            )

            rows.extend(
                [
                    ("Location / City", clean_city or card_place_display),
                    ("District / State", district_state_display),
                    ("Country", clean_country),
                    ("Latitude", lat_str),
                    ("Longitude", lng_str),
                    ("Coordinates (Lat, Lng)", coords_display),
                    ("Location Accuracy", accuracy_display),
                    ("Location Source", "GPS-Verified (Browser GPS)"),
                ]
            )
        elif place_summary or coarse_region:
            approx_display = place_summary or coarse_region
            banner_html = f"<strong>Approximate Sign-In Location (IP-Based):</strong> {html.escape(approx_display)}"
            banner_text = f"Approximate Sign-In Location (IP-Based): {approx_display}"
            banner_tone = "neutral"
            e_approx = html.escape(approx_display)
            location_card_html = (
                "<tr><td style='padding:0 24px 16px 24px;'>"
                "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
                "style='background-color:#FFFFFF;border:1px solid #FF9933;border-top:4px solid #FF9933;border-radius:12px;overflow:hidden;'>"
                "<tr><td style='padding:14px 18px;'>"
                "<table role='presentation' width='100%' cellpadding='0' cellspacing='0'>"
                "<tr>"
                "<td style='font-size:11px;font-weight:800;letter-spacing:0.8px;text-transform:uppercase;color:#9A4D00;'>Approximate Login Location</td>"
                "<td align='right'><span style='display:inline-block;background-color:#FFF4E8;color:#9A4D00;border:1px solid #FF9933;border-radius:999px;padding:2px 9px;font-size:10px;font-weight:800;text-transform:uppercase;'>IP-Based</span></td>"
                "</tr>"
                "</table>"
                f"<div style='margin-top:8px;font-size:15px;font-weight:800;color:#292329;'>{e_approx}</div>"
                "<div style='margin-top:4px;font-size:11.5px;color:#625B60;'>Browser GPS location was not shared; approximate city/region resolved from login IP address.</div>"
                "</td></tr></table></td></tr>"
            )
            location_card_text = (
                "Approximate Login Location (IP-Based)\n"
                f"{approx_display}\n"
                "Browser GPS permission was not granted; approximate region resolved from login IP."
            )
            rows.extend(
                [
                    ("Location / City", clean_city),
                    ("District / State", district_state_display),
                    ("Country", clean_country),
                    ("Location Source", "Approximate (IP-Based)" if loc_src_upper in ("", "IP_APPROXIMATE", "UNAVAILABLE") else loc_src_upper),
                ]
            )
        else:
            address_display = "Location unavailable. Current device location was not shared or could not be determined."
            banner_html = "<strong>Location unavailable:</strong> Current device location was not shared or could not be determined."
            banner_text = "Location unavailable: Current device location was not shared or could not be determined."
            banner_tone = "warning"
            location_card_html = (
                "<tr><td style='padding:0 24px 16px 24px;'>"
                "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
                "style='background-color:#FFFFFF;border:1px solid #E8E2E5;border-top:4px solid #FF9933;border-radius:12px;'>"
                "<tr><td style='padding:14px 18px;'>"
                "<div style='font-size:11px;font-weight:800;letter-spacing:0.8px;text-transform:uppercase;color:#A20A3A;'>Location Unavailable</div>"
                "<div style='margin-top:6px;font-size:13px;font-weight:700;color:#292329;'>Location unavailable</div>"
                "<div style='margin-top:4px;font-size:11.5px;color:#625B60;'>Current device location was not shared or could not be determined.</div>"
                "</td></tr></table></td></tr>"
            )
            location_card_text = "Location unavailable — Current device location was not shared or could not be determined."
            rows.append(("Login Location", address_display))

        e_support = html.escape(support_email)
        rendered = render_sathus_email(
            title=subject,
            category="SECURITY",
            greeting_name=retailer_name or "Retailer Partner",
            intro_html=(
                "A new sign-in was detected on your <strong>Sathus Technology</strong> Retailer account. "
                "Please review the session, device, and location details below."
            ),
            intro_text="A new sign-in was detected on your Sathus Technology Retailer account. Review the details below.",
            notice_banner_html=banner_html,
            notice_banner_text=banner_text,
            notice_tone=banner_tone,
            extra_section_html=location_card_html,
            extra_section_text=location_card_text,
            rows=rows,
            security_note_html=(
                "<strong>Unrecognized sign-in activity?</strong> If you did not authorize this login, "
                "immediately change your password and 4-digit MPIN in the portal and contact support at "
                f"<a href='mailto:{e_support}' style='color:#A20A3A;font-weight:700;'>{e_support}</a>."
            ),
            security_note_text=f"If you did not recognize this login, reset your password & MPIN and contact {support_email}.",
            support_email=support_email,
            use_cid_logo=True,
        )

        return {
            "subject": subject,
            "html_body": rendered["html_body"],
            "plain_text": rendered["plain_text"],
            "project_code": cfg["project_code"],
            "brand_name": OFFICIAL_SENDER_NAME,
        }

    async def send_retailer_login_notification_email(
        self,
        *,
        recipient_email: str,
        retailer_name: str,
        retailer_id: str,
        login_timestamp: Optional[datetime] = None,
        timezone_name: Optional[str] = "Asia/Kolkata",
        device_type: Optional[str] = None,
        os_name: Optional[str] = None,
        os_version: Optional[str] = None,
        browser_name: Optional[str] = None,
        browser_version: Optional[str] = None,
        ip_address: Optional[str] = None,
        permission_status: Optional[str] = None,
        capture_source: Optional[str] = None,
        location_source: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        accuracy_meters: Optional[float] = None,
        location_address: Optional[str] = None,
        city: Optional[str] = None,
        district: Optional[str] = None,
        state: Optional[str] = None,
        country: Optional[str] = None,
        postal_code: Optional[str] = None,
        company_context: Any = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Dispatches retailer login security email via Sathus Notification Platform with retry, falling back to SMTP."""
        if not recipient_email or "@" not in recipient_email:
            return {"status": "SKIPPED", "delivered": False, "reason": "No valid email address"}

        content = self.build_retailer_login_notification_email_content(
            retailer_name=retailer_name,
            retailer_id=retailer_id,
            login_timestamp=login_timestamp,
            timezone_name=timezone_name,
            device_type=device_type,
            os_name=os_name,
            os_version=os_version,
            browser_name=browser_name,
            browser_version=browser_version,
            ip_address=ip_address,
            permission_status=permission_status,
            capture_source=capture_source,
            location_source=location_source,
            latitude=latitude,
            longitude=longitude,
            accuracy_meters=accuracy_meters,
            location_address=location_address,
            city=city,
            district=district,
            state=state,
            country=country,
            postal_code=postal_code,
            company_context=company_context,
        )

        idem = idempotency_key or f"retailer_login_{retailer_id}_{uuid.uuid4().hex[:10]}"
        if self.enabled:
            urls = [self.base_url]
            if self.fallback_url and self.fallback_url not in urls:
                urls.append(self.fallback_url)

            public_html = content["html_body"].replace(f"cid:{OFFICIAL_CID_LOGO}", OFFICIAL_PUBLIC_LOGO_URL)
            last_err: Optional[Exception] = None
            for attempt, target_url in enumerate(urls, start=1):
                try:
                    client, cfg = self.get_client(company_context, base_url=target_url)
                    if not getattr(client, "api_key", ""):
                        break
                    res = await client.send_async(
                        channel="email",
                        recipient_email=recipient_email,
                        recipient_name=retailer_name or "Retailer Partner",
                        custom_subject=content["subject"],
                        custom_body=public_html,
                        idempotency_key=idem,
                        timeout=8.0,
                    )
                    if res.get("status") not in ("MOCK", "ERROR", "FAILED"):
                        return {
                            "status": "SUCCESS",
                            "delivered": True,
                            "provider": "SATHUS_NOTIFICATION_PLATFORM",
                            "notification_id": res.get("notification_id"),
                            "project_code": cfg["project_code"],
                            "sender": OFFICIAL_SENDER_EMAIL,
                            "recipient": recipient_email,
                            "subject": content["subject"],
                            "data": res,
                        }
                except Exception as exc:
                    last_err = exc
                    logger.warning(
                        f"[NOTIF PLATFORM LOGIN EMAIL] Attempt {attempt} failed: {str(exc)[:140]}"
                    )
                    if attempt < len(urls):
                        await asyncio.sleep(0.25)

            if last_err:
                logger.warning(
                    f"[NOTIF PLATFORM LOGIN EMAIL] Falling back to direct SMTP: {str(last_err)[:140]}"
                )

        from app.infrastructure.adapters.email_service import email_service

        return await email_service.send_login_notification_email(
            recipient_email=recipient_email,
            subject=content["subject"],
            html_body=content["html_body"],
            plain_text=content["plain_text"],
            company_context=company_context,
            idempotency_key=idem,
        )


# Global Singleton Instance
global_notification_platform_client = GlobalNotificationPlatformClient()
