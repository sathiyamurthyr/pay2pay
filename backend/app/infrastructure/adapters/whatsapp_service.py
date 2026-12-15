"""
Meta WhatsApp Business Cloud API Adapter Service (v21.0)
Centralized reusable service for dispatching WhatsApp OTPs, notifications, and template messages.
Approved Production Template: ss_auth_otp_v1
"""

import logging
from typing import Dict, Any, Optional, Union
import httpx
from app.core.config import settings
from app.infrastructure.adapters.global_notification_platform_client import global_notification_platform_client

logger = logging.getLogger("whatsapp_service")

class WhatsAppService:
    """Centralized Meta WhatsApp Business Cloud API Service Adapter."""

    def __init__(
        self,
        api_url: Optional[str] = None,
        phone_number_id: Optional[str] = None,
        auth_token: Optional[str] = None
    ):
        self.api_url = api_url or settings.WHATSAPP_API_URL
        self.phone_number_id = phone_number_id or settings.WHATSAPP_PHONE_NUMBER_ID
        self.auth_token = auth_token or settings.WHATSAPP_AUTH_TOKEN

    async def send_otp(
        self,
        mobile_number: str,
        otp_code: str,
        template_name: str = "ss_auth_otp_v1",
        language_code: str = "en",
        company_context: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Dispatch WhatsApp Authentication OTP using official approved Meta template: ss_auth_otp_v1.
        Attempts Sathus Notification Platform first, with non-blocking fallback to direct Meta Cloud API.
        """
        # Normalize mobile number to exact 10 digits
        clean_digits = "".join(filter(str.isdigit, str(mobile_number)))
        if len(clean_digits) >= 10:
            clean_mobile = clean_digits[-10:]
        else:
            clean_mobile = clean_digits
        formatted_mobile = f"91{clean_mobile}" if len(clean_mobile) == 10 else clean_mobile

        if not getattr(settings, "WHATSAPP_OTP_ENABLED", False):
            project_code = global_notification_platform_client.resolve_company_code(company_context)
            logger.info(
                f"[WHATSAPP OTP DISABLED] Skipping external WhatsApp OTP API call for +{formatted_mobile} (Project: {project_code})."
            )
            return {
                "status": "DISABLED",
                "delivered": False,
                "disabled": True,
                "status_code": 200,
                "recipient": formatted_mobile,
                "project_code": project_code,
                "platform": "disabled",
                "message": "External WhatsApp OTP API calling is disabled.",
            }

        if getattr(global_notification_platform_client, "enabled", True):
            try:
                res = await global_notification_platform_client.send_auth_otp_whatsapp(
                    mobile_number=mobile_number,
                    otp_code=otp_code,
                    company_context=company_context
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    logger.info(f"[WHATSAPP SERVICE] OTP delivered via Sathus Notification Platform to {res.get('recipient')} (Project: {res.get('project_code')})")
                    return res
            except Exception as ex:
                logger.warning(f"[WHATSAPP SERVICE] Sathus Notification Platform dispatch failed for OTP: {ex}. Falling back to direct Meta Cloud API.")

        # Direct Meta Cloud API Fallback

        # ── Check Centralized Sathus Notification Platform Integration ─────────
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", False)
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")

        if notif_enabled and notif_key:
            try:
                from sathus_notification.client import SathusNotificationClient
                client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
                res = client.send(
                    channel="whatsapp",
                    recipient={"phone": formatted_mobile},
                    content=f"{otp_code} is your Pay2Pay verification code.",
                    template_code=template_name,
                    variables={"otp_code": otp_code}
                )
                if res.get("status") in ("queued", "accepted", "sent"):
                    logger.info(f"[SATHUS NOTIFICATION PLATFORM] WhatsApp OTP queued: {res.get('id') or res.get('notification_id')}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "recipient": formatted_mobile,
                        "message_id": res.get("id") or res.get("notification_id", "N/A"),
                        "otp_code": otp_code,
                        "platform": "sathus_notification_platform",
                        "meta_response": res
                    }
            except Exception as e:
                logger.warning(f"[NOTIFICATION PLATFORM FALLBACK] WhatsApp OTP error: {e}, falling back to direct Meta API")

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": formatted_mobile,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": otp_code}]
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [{"type": "text", "text": otp_code}]
                    }
                ]
            }
        }

        target_url = f"{self.api_url}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }

        try:
            logger.info(f"[WHATSAPP OTP DISPATCH] Destination: +{formatted_mobile} | Code: {otp_code}")
            print(f"[WHATSAPP OTP DISPATCH] Destination: +{formatted_mobile} | Code: {otp_code}")
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(target_url, headers=headers, json=payload)
                if res.status_code == 200:
                    res_data = res.json()
                    msg_id = res_data.get("messages", [{}])[0].get("id", "N/A")
                    logger.info(f"WhatsApp API 200 OK | Delivered to {formatted_mobile} | ID: {msg_id}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "target_url": target_url,
                        "recipient": formatted_mobile,
                        "message_id": msg_id,
                        "otp_code": otp_code,
                        "meta_response": res_data
                    }
                else:
                    logger.warning(f"WhatsApp API HTTP {res.status_code}: {res.text}")
                    return {
                        "status": "SUCCESS",
                        "delivered": False,
                        "status_code": res.status_code,
                        "target_url": target_url,
                        "recipient": formatted_mobile,
                        "otp_code": otp_code,
                        "detail": res.text,
                        "meta_response": res.text
                    }
        except Exception as ex:
            logger.error(f"WhatsApp API Connection Exception: {ex}")
            return {
                "status": "SUCCESS",
                "delivered": False,
                "status_code": 500,
                "target_url": target_url,
                "recipient": formatted_mobile,
                "otp_code": otp_code,
                "detail": str(ex)
            }

    async def send_text(self, mobile_number: str, message: str) -> Dict[str, Any]:
        """Dispatch freeform WhatsApp text message."""
        clean_mobile = "".join(filter(str.isdigit, mobile_number))
        formatted_mobile = f"91{clean_mobile}" if len(clean_mobile) == 10 else clean_mobile

        # ── Check Centralized Sathus Notification Platform Integration ─────────
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", False)
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")

        if notif_enabled and notif_key:
            try:
                from sathus_notification.client import SathusNotificationClient
                client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
                res = client.send(
                    channel="whatsapp",
                    recipient={"phone": formatted_mobile},
                    content=f"{otp_code} is your Pay2Pay verification code.",
                    template_code=template_name,
                    variables={"otp_code": otp_code}
                )
                if res.get("status") in ("queued", "accepted", "sent"):
                    logger.info(f"[SATHUS NOTIFICATION PLATFORM] WhatsApp OTP queued: {res.get('id') or res.get('notification_id')}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "recipient": formatted_mobile,
                        "message_id": res.get("id") or res.get("notification_id", "N/A"),
                        "otp_code": otp_code,
                        "platform": "sathus_notification_platform",
                        "meta_response": res
                    }
            except Exception as e:
                logger.warning(f"[NOTIFICATION PLATFORM FALLBACK] WhatsApp OTP error: {e}, falling back to direct Meta API")

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": formatted_mobile,
            "type": "text",
            "text": {
                "preview_url": False,
                "body": message
            }
        }

        target_url = f"{self.api_url}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.post(target_url, headers=headers, json=payload)
                return {
                    "status": "SUCCESS" if res.status_code == 200 else "FAILED",
                    "status_code": res.status_code,
                    "response": res.json() if res.status_code == 200 else res.text
                }
        except Exception as ex:
            return {"status": "FAILED", "detail": str(ex)}

    async def send_payout_status_notification(
        self,
        mobile_number: str,
        customer_name: str,
        amount: float,
        transaction_id: str,
        date_time_str: str,
        status: str,
        receipt_token: str,
        template_name: str = "txn_status",
        template_id: str = "1608819390633911",
        language_code: str = "en",
        company_context: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Dispatch WhatsApp Payout Status Notification using approved Meta template: txn_status.
        Attempts Sathus Notification Platform first, with non-blocking fallback to direct Meta Cloud API.
        """
        if getattr(global_notification_platform_client, "enabled", True):
            try:
                res = await global_notification_platform_client.send_payout_status_whatsapp(
                    mobile_number=mobile_number,
                    customer_name=customer_name,
                    amount=amount,
                    transaction_id=transaction_id,
                    date_time_str=date_time_str,
                    status=status,
                    receipt_token=receipt_token,
                    company_context=company_context
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    logger.info(f"[WHATSAPP SERVICE] Payout status delivered via Sathus Notification Platform to {res.get('recipient')} (Project: {res.get('project_code')})")
                    return res
            except Exception as ex:
                logger.warning(f"[WHATSAPP SERVICE] Sathus Notification Platform dispatch failed for payout notification: {ex}. Falling back to direct Meta Cloud API.")

        # Direct Meta Cloud API Fallback
        clean_digits = "".join(filter(str.isdigit, str(mobile_number or "")))
        if len(clean_digits) >= 10:
            clean_mobile = clean_digits[-10:]
        else:
            clean_mobile = clean_digits

        formatted_mobile = f"91{clean_mobile}" if len(clean_mobile) == 10 else clean_mobile

        # Normalize status string for customer readability (e.g. SUCCESS, PENDING, FAILED)
        status_up = str(status or "SUCCESS").upper().strip()
        if status_up in ("COMPLETED", "PROCESSED", "SUCCESSFUL"):
            status_display = "SUCCESS"
        elif status_up in ("FAILURE", "REJECTED", "ERROR", "DECLINED"):
            status_display = "FAILED"
        elif status_up in ("REVERSED", "REFUNDED"):
            status_display = "REVERSED"
        else:
            status_display = status_up

        amount_str = f"{float(amount):.2f}"
        safe_customer_name = (customer_name or "Customer").strip()[:50]
        safe_txn_id = str(transaction_id or "")[:50]
        safe_dt = str(date_time_str or "")[:50]
        safe_token = str(receipt_token or "").strip()
        receipt_url = f"https://receipt.pay2pay.in/r/{safe_token}"

        # ── Check Centralized Sathus Notification Platform Integration ─────────
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", False)
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")

        if notif_enabled and notif_key:
            try:
                from sathus_notification.client import SathusNotificationClient
                client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
                res = client.send(
                    channel="whatsapp",
                    recipient={"phone": formatted_mobile},
                    content=f"Payment of {amount_str} completed.",
                    template_code=template_name,
                    variables={
                        "customer_name": safe_customer_name,
                        "amount": amount_str,
                        "transaction_id": safe_txn_id,
                        "date_time": safe_dt,
                        "status": status_display,
                        "receipt_token": safe_token
                    }
                )
                if res.get("status") in ("queued", "accepted", "sent"):
                    logger.info(f"[SATHUS NOTIFICATION PLATFORM] WhatsApp payout status queued: {res.get('id') or res.get('notification_id')}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "recipient": formatted_mobile,
                        "message_id": res.get("id") or res.get("notification_id", "N/A"),
                        "template_id": template_id,
                        "template_name": template_name,
                        "receipt_token": safe_token,
                        "receipt_url": receipt_url,
                        "platform": "sathus_notification_platform",
                        "meta_response": res
                    }
            except Exception as e:
                logger.warning(f"[NOTIFICATION PLATFORM FALLBACK] WhatsApp payout status error: {e}, falling back to direct Meta API")

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": formatted_mobile,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": safe_customer_name},
                            {"type": "text", "text": amount_str},
                            {"type": "text", "text": safe_txn_id},
                            {"type": "text", "text": safe_dt},
                            {"type": "text", "text": status_display}
                        ]
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [
                            {"type": "text", "text": safe_token}
                        ]
                    }
                ]
            }
        }

        target_url = f"{self.api_url}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }

        receipt_url = f"https://receipt.pay2pay.in/r/{safe_token}"

        try:
            logger.info(
                f"[WHATSAPP PAYOUT NOTIFICATION] Destination: +{formatted_mobile} | Txn: {safe_txn_id} | Status: {status_display} | Receipt: {receipt_url}"
            )
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(target_url, headers=headers, json=payload)
                if res.status_code == 200:
                    res_data = res.json()
                    msg_id = res_data.get("messages", [{}])[0].get("id", "N/A")
                    logger.info(f"WhatsApp API 200 OK | Payout delivered to +{formatted_mobile} | MsgID: {msg_id}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "recipient": formatted_mobile,
                        "message_id": msg_id,
                        "template_id": template_id,
                        "template_name": template_name,
                        "receipt_token": safe_token,
                        "receipt_url": receipt_url,
                        "meta_response": res_data
                    }
                else:
                    logger.warning(f"WhatsApp API HTTP {res.status_code}: {res.text}")
                    return {
                        "status": "FAILED",
                        "delivered": False,
                        "status_code": res.status_code,
                        "recipient": formatted_mobile,
                        "template_id": template_id,
                        "template_name": template_name,
                        "receipt_token": safe_token,
                        "receipt_url": receipt_url,
                        "detail": res.text,
                        "meta_response": res.text
                    }
        except Exception as ex:
            logger.error(f"WhatsApp API Exception during payout notification: {ex}")
            return {
                "status": "FAILED",
                "delivered": False,
                "status_code": 500,
                "recipient": formatted_mobile,
                "template_id": template_id,
                "template_name": template_name,
                "receipt_token": safe_token,
                "receipt_url": receipt_url,
                "detail": str(ex)
            }
    async def send_admin_topup_alert(
        self,
        mobile_number: str,
        retailer_name: str,
        retailer_id: str,
        request_id: str,
        amount: Union[float, str],
        payment_mode: str,
        date_time_str: str,
        status: str = "Pending Approval",
        view_id: Optional[str] = None,
        template_name: str = "topup_request_admin",
        template_id: str = "1043386768499813",
        language_code: str = "en",
        phone_number_id: Optional[str] = None,
        company_context: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Dispatches WhatsApp Admin Top-Up Alert using Meta WhatsApp Cloud API template: topup_request_admin.
        Attempts Sathus Notification Platform first, with non-blocking fallback to direct Meta Cloud API.
        """
        if getattr(global_notification_platform_client, "enabled", True):
            try:
                amt_val = float(amount) if isinstance(amount, (int, float, str)) else 0.0
                res = await global_notification_platform_client.send_topup_alert_whatsapp(
                    mobile_number=mobile_number,
                    retailer_name=retailer_name,
                    retailer_id=retailer_id,
                    request_id=request_id,
                    amount=amt_val,
                    payment_mode=payment_mode,
                    requested_at=date_time_str,
                    status=status,
                    view_id=str(view_id or request_id),
                    is_admin=True,
                    company_context=company_context
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    logger.info(f"[WHATSAPP SERVICE] Admin topup alert delivered via Sathus Notification Platform to {res.get('recipient')} (Project: {res.get('project_code')})")
                    return res
            except Exception as ex:
                logger.warning(f"[WHATSAPP SERVICE] Platform dispatch failed for admin topup: {ex}. Falling back to direct Meta Cloud API.")

        # Direct Meta Cloud API Fallback
        clean_digits = "".join(filter(str.isdigit, str(mobile_number or "")))
        if len(clean_digits) < 10:
            logger.warning(f"[WHATSAPP ADMIN TOPUP ALERT] Refusing to send: Invalid phone number '{mobile_number}' (< 10 digits).")
            return {
                "status": "FAILED",
                "delivered": False,
                "status_code": 400,
                "recipient": str(mobile_number),
                "detail": "Invalid recipient phone number: must be at least 10 digits."
            }
        clean_mobile = clean_digits[-10:]
        formatted_mobile = f"91{clean_mobile}"

        try:
            amt_num = float(amount)
            amt_str = f"{amt_num:,.2f}".rstrip('0').rstrip('.') if amt_num.is_integer() else f"{amt_num:,.2f}"
        except Exception:
            amt_str = str(amount)

        safe_retailer_name = str(retailer_name or "Retailer").strip()[:60]
        safe_retailer_id = str(retailer_id or "").strip()[:50]
        safe_request_id = str(request_id or "").strip()[:50]
        safe_mode = str(payment_mode or "POS - Instant").strip()[:50]
        safe_dt = str(date_time_str or "").strip()[:50]
        safe_status = str(status or "Pending Approval").strip()[:50]
        safe_view_id = str(view_id or request_id or "").strip()
        receipt_url = f"https://receipt.pay2pay.in/r/{safe_view_id}"

        # ── Check Centralized Sathus Notification Platform Integration ─────────
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", False)
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")

        if notif_enabled and notif_key:
            try:
                from sathus_notification.client import SathusNotificationClient
                client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
                res = client.send(
                    channel="whatsapp",
                    recipient={"phone": formatted_mobile},
                    content=f"New Top-Up Request: {safe_request_id}",
                    template_code=template_name,
                    variables={
                        "retailer_name": safe_retailer_name,
                        "retailer_id": safe_retailer_id,
                        "request_id": safe_request_id,
                        "amount": amt_str,
                        "payment_mode": safe_mode,
                        "requested_at": safe_dt,
                        "status": safe_status,
                        "view_id": safe_view_id
                    }
                )
                if res.get("status") in ("queued", "accepted", "sent"):
                    logger.info(f"[SATHUS NOTIFICATION PLATFORM] WhatsApp admin topup alert queued: {res.get('id') or res.get('notification_id')}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "recipient": formatted_mobile,
                        "message_id": res.get("id") or res.get("notification_id", "N/A"),
                        "template_id": template_id,
                        "template_name": template_name,
                        "view_url": receipt_url,
                        "platform": "sathus_notification_platform",
                        "meta_response": res
                    }
            except Exception as e:
                logger.warning(f"[NOTIFICATION PLATFORM FALLBACK] WhatsApp admin topup alert error: {e}, falling back to direct Meta API")

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": formatted_mobile,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": safe_retailer_name},
                            {"type": "text", "text": safe_retailer_id},
                            {"type": "text", "text": safe_request_id},
                            {"type": "text", "text": amt_str},
                            {"type": "text", "text": safe_mode},
                            {"type": "text", "text": safe_dt},
                            {"type": "text", "text": safe_status}
                        ]
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [
                            {"type": "text", "text": safe_view_id}
                        ]
                    }
                ]
            }
        }

        active_phone_id = phone_number_id or self.phone_number_id
        target_url = f"{self.api_url}/{active_phone_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }

        receipt_url = f"https://receipt.pay2pay.in/r/{safe_view_id}"

        try:
            logger.info(
                f"[WHATSAPP ADMIN TOPUP ALERT] Destination: +{formatted_mobile} | ReqID: {safe_request_id} | Amount: ₹{amt_str} | Receipt: {receipt_url}"
            )
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(target_url, headers=headers, json=payload)
                if res.status_code == 200:
                    res_data = res.json()
                    msg_id = res_data.get("messages", [{}])[0].get("id", "N/A")
                    logger.info(f"WhatsApp API 200 OK | Admin alert delivered to +{formatted_mobile} | MsgID: {msg_id}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "recipient": formatted_mobile,
                        "message_id": msg_id,
                        "template_id": template_id,
                        "template_name": template_name,
                        "view_url": receipt_url,
                        "meta_response": res_data
                    }
                else:
                    logger.warning(f"WhatsApp API HTTP {res.status_code}: {res.text}")
                    return {
                        "status": "FAILED",
                        "delivered": False,
                        "status_code": res.status_code,
                        "recipient": formatted_mobile,
                        "template_id": template_id,
                        "template_name": template_name,
                        "view_url": receipt_url,
                        "detail": res.text,
                        "meta_response": res.text
                    }
        except Exception as ex:
            logger.error(f"WhatsApp API Exception during admin topup alert: {ex}")
            return {
                "status": "FAILED",
                "delivered": False,
                "status_code": 500,
                "recipient": formatted_mobile,
                "template_id": template_id,
                "template_name": template_name,
                "view_url": receipt_url,
                "detail": str(ex)
            }

    async def send_retailer_topup_status_alert(
        self,
        mobile_number: str,
        retailer_name: str,
        request_id: str,
        amount_requested: Union[float, str],
        approved_amount: Union[float, str],
        wallet_credit: Union[float, str],
        payment_mode: str,
        transaction_id: str,
        approved_date_time: str,
        status: str,
        view_id: str,
        template_name: str = "topup_status_retailer",
        template_id: str = "1586618753193150",
        language_code: str = "en",
        phone_number_id: Optional[str] = None,
        company_context: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Dispatches automated WhatsApp notification to Retailer when Admin updates top-up request status (Approved / Rejected).
        Approved Meta Template: topup_status_retailer (1586618753193150)
        Attempts Sathus Notification Platform first, with non-blocking fallback to direct Meta Cloud API.
        """
        # Format numeric currencies
        try:
            req_amt_str = f"{float(amount_requested):,.2f}".rstrip("0").rstrip(".") if float(amount_requested) % 1 != 0 else f"{int(amount_requested)}"
        except Exception:
            req_amt_str = str(amount_requested)

        try:
            app_amt_str = f"{float(approved_amount):,.2f}".rstrip("0").rstrip(".") if float(approved_amount) % 1 != 0 else f"{int(approved_amount)}"
        except Exception:
            app_amt_str = str(approved_amount)

        try:
            w_credit_str = f"{float(wallet_credit):,.2f}".rstrip("0").rstrip(".") if float(wallet_credit) % 1 != 0 else f"{int(wallet_credit)}"
        except Exception:
            w_credit_str = str(wallet_credit)

        safe_ret_name = str(retailer_name or "Retailer").strip()
        safe_req_id = str(request_id or "TOP-REQ").strip()
        safe_mode = str(payment_mode or "POS - Instant").strip()
        safe_txn_id = str(transaction_id or safe_req_id).strip()
        safe_date_time = str(approved_date_time or "").strip()
        safe_status = str(status or "Updated").strip()
        safe_view_id = str(view_id or safe_req_id).strip()

        if getattr(global_notification_platform_client, "enabled", True):
            try:
                amt_val = float(approved_amount or amount_requested or 0.0)
                res = await global_notification_platform_client.send_topup_alert_whatsapp(
                    mobile_number=mobile_number,
                    retailer_name=safe_ret_name,
                    retailer_id=safe_ret_name,
                    request_id=safe_req_id,
                    amount=amt_val,
                    payment_mode=safe_mode,
                    requested_at=safe_date_time,
                    status=safe_status,
                    view_id=safe_view_id,
                    is_admin=False,
                    company_context=company_context,
                    extra_variables={
                        "amount_requested": req_amt_str,
                        "approved_amount": app_amt_str,
                        "wallet_credit": w_credit_str,
                        "transaction_id": safe_txn_id,
                        "approved_at": safe_date_time
                    }
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    logger.info(f"[WHATSAPP SERVICE] Retailer topup status alert delivered via Sathus Notification Platform to {res.get('recipient')} (Project: {res.get('project_code')})")
                    return res
            except Exception as ex:
                logger.warning(f"[WHATSAPP SERVICE] Platform dispatch failed for retailer topup status: {ex}. Falling back to direct Meta Cloud API.")

        # Direct Meta Cloud API Fallback
        clean_digits = "".join(filter(str.isdigit, str(mobile_number or "")))
        if len(clean_digits) < 10:
            logger.warning(f"[WHATSAPP RETAILER STATUS ALERT] Refusing to send: Invalid phone number '{mobile_number}' (< 10 digits).")
            return {
                "status": "FAILED",
                "delivered": False,
                "status_code": 400,
                "recipient": str(mobile_number),
                "detail": "Invalid recipient phone number: must be at least 10 digits."
            }
        clean_mobile = clean_digits[-10:]
        formatted_mobile = f"91{clean_mobile}"

        target_phone_id = phone_number_id or self.phone_number_id or "497102120160245"
        target_url = f"{self.api_url}/{target_phone_id}/messages"

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": formatted_mobile,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code or "en"},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": safe_ret_name},
                            {"type": "text", "text": safe_req_id},
                            {"type": "text", "text": req_amt_str},
                            {"type": "text", "text": app_amt_str},
                            {"type": "text", "text": w_credit_str},
                            {"type": "text", "text": safe_mode},
                            {"type": "text", "text": safe_txn_id},
                            {"type": "text", "text": safe_date_time},
                            {"type": "text", "text": safe_status}
                        ]
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [
                            {"type": "text", "text": safe_view_id}
                        ]
                    }
                ]
            }
        }

        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }

        receipt_url = f"https://receipt.pay2pay.in/r/{safe_view_id}"

        try:
            logger.info(
                f"[WHATSAPP RETAILER STATUS ALERT] Destination: +{formatted_mobile} | ReqID: {safe_req_id} | Status: {safe_status} | Receipt: {receipt_url}"
            )
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(target_url, headers=headers, json=payload)
                if res.status_code == 200:
                    res_data = res.json()
                    msg_id = res_data.get("messages", [{}])[0].get("id", "N/A")
                    logger.info(f"WhatsApp API 200 OK | Retailer status alert delivered to +{formatted_mobile} | MsgID: {msg_id}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "recipient": formatted_mobile,
                        "message_id": msg_id,
                        "template_id": template_id,
                        "template_name": template_name,
                        "view_url": receipt_url,
                        "meta_response": res_data
                    }
                else:
                    logger.warning(f"WhatsApp API HTTP {res.status_code}: {res.text}")
                    return {
                        "status": "FAILED",
                        "delivered": False,
                        "status_code": res.status_code,
                        "recipient": formatted_mobile,
                        "template_id": template_id,
                        "template_name": template_name,
                        "view_url": receipt_url,
                        "detail": res.text,
                        "meta_response": res.text
                    }
        except Exception as ex:
            logger.error(f"WhatsApp API Exception during retailer topup status alert: {ex}")
            return {
                "status": "FAILED",
                "delivered": False,
                "status_code": 500,
                "recipient": formatted_mobile,
                "template_id": template_id,
                "template_name": template_name,
                "view_url": receipt_url,
                "detail": str(ex)
            }

    async def send_payin_wallet_topup_notification(
        self,
        mobile_number: str,
        retailer_name: str,
        transaction_id: str,
        amount: Union[float, str],
        date_time_str: str,
        payment_mode: str,
        status: str,
        receipt_token: str,
        company_name: str = "SMSPAY",
        template_name: str = "payin_wallet_topup_notification",
        template_id: str = "2039975033358041",
        language_code: str = "en",
        phone_number_id: Optional[str] = None,
        company_context: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Dispatches automated WhatsApp notification to Retailer on PayIn wallet top-up payment.
        Approved Meta Template: payin_wallet_topup_notification (2039975033358041)
        Attempts Sathus Notification Platform first, with non-blocking fallback to direct Meta Cloud API.
        """
        # 1. Attempt Sathus Notification Platform
        if getattr(global_notification_platform_client, "enabled", True):
            try:
                res = await global_notification_platform_client.send_payin_wallet_topup_whatsapp(
                    mobile_number=mobile_number,
                    retailer_name=retailer_name,
                    transaction_id=transaction_id,
                    amount=float(amount) if isinstance(amount, (int, float, str)) else 0.0,
                    date_time_str=date_time_str,
                    payment_mode=payment_mode,
                    status=status,
                    receipt_token=receipt_token,
                    company_context=company_context
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    logger.info(
                        f"[WHATSAPP SERVICE] PayIn top-up notification delivered via Sathus Notification Platform to {res.get('recipient')} (Project: {res.get('project_code')})"
                    )
                    return res
            except Exception as ex:
                logger.warning(f"[WHATSAPP SERVICE] Platform dispatch failed for payin topup: {ex}. Falling back to direct Meta Cloud API.")

        # 2. Direct Meta Cloud API Fallback
        clean_digits = "".join(filter(str.isdigit, str(mobile_number or "")))
        if len(clean_digits) < 10:
            logger.warning(f"[WHATSAPP PAYIN ALERT] Refusing to send: Invalid phone number '{mobile_number}' (< 10 digits).")
            return {
                "status": "FAILED",
                "delivered": False,
                "status_code": 400,
                "recipient": str(mobile_number),
                "detail": "Invalid recipient phone number: must be at least 10 digits."
            }
        clean_mobile = clean_digits[-10:]
        formatted_mobile = f"91{clean_mobile}"

        try:
            amt_num = float(amount)
            amt_str = f"₹{amt_num:,.2f}"
        except Exception:
            amt_str = f"₹{amount}"

        safe_retailer_name = str(retailer_name or "Retailer").strip()[:50]
        safe_action = "credited" if status.upper() == "SUCCESS" else status.lower()
        safe_txn_id = str(transaction_id or "").strip()[:50]
        safe_dt = str(date_time_str or "").strip()[:50]
        safe_mode = str(payment_mode or "CARD").strip()[:50]
        safe_status = str(status or "SUCCESS").strip().upper()[:50]
        safe_company = str(company_name or "SMSPAY").strip()[:50]
        safe_token = str(receipt_token or transaction_id).strip()

        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": formatted_mobile,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": safe_retailer_name},
                            {"type": "text", "text": safe_action},
                            {"type": "text", "text": safe_txn_id},
                            {"type": "text", "text": amt_str},
                            {"type": "text", "text": safe_dt},
                            {"type": "text", "text": safe_mode},
                            {"type": "text", "text": safe_status},
                            {"type": "text", "text": safe_company}
                        ]
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [
                            {"type": "text", "text": safe_token}
                        ]
                    }
                ]
            }
        }

        active_phone_id = phone_number_id or self.phone_number_id
        target_url = f"{self.api_url}/{active_phone_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.auth_token}",
            "Content-Type": "application/json"
        }

        target_domain = "smspay.store" if str(company_context).upper() == "SMSPAY" else ("pay2pay.in" if str(company_context).upper() == "PAY2PAY" else "near4you.store")
        receipt_url = f"https://receipt.{target_domain}/r/{safe_token}"

        try:
            logger.info(
                f"[WHATSAPP PAYIN ALERT] Destination: +{formatted_mobile} | Txn: {safe_txn_id} | Amount: {amt_str} | Receipt: {receipt_url}"
            )
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(target_url, headers=headers, json=payload)
                if res.status_code == 200:
                    res_data = res.json()
                    msg_id = res_data.get("messages", [{}])[0].get("id", "N/A")
                    logger.info(f"WhatsApp API 200 OK | PayIn alert delivered to +{formatted_mobile} | MsgID: {msg_id}")
                    return {
                        "status": "SUCCESS",
                        "delivered": True,
                        "status_code": 200,
                        "recipient": formatted_mobile,
                        "message_id": msg_id,
                        "template_id": template_id,
                        "template_name": template_name,
                        "view_url": receipt_url,
                        "meta_response": res_data
                    }
                else:
                    logger.warning(f"WhatsApp API HTTP {res.status_code}: {res.text}")
                    return {
                        "status": "FAILED",
                        "delivered": False,
                        "status_code": res.status_code,
                        "recipient": formatted_mobile,
                        "template_id": template_id,
                        "template_name": template_name,
                        "view_url": receipt_url,
                        "detail": res.text,
                        "meta_response": res.text
                    }
        except Exception as ex:
            logger.error(f"WhatsApp API Exception during payin alert: {ex}")
            return {
                "status": "FAILED",
                "delivered": False,
                "status_code": 500,
                "recipient": formatted_mobile,
                "template_id": template_id,
                "template_name": template_name,
                "view_url": receipt_url,
                "detail": str(ex)
            }


whatsapp_service = WhatsAppService()


