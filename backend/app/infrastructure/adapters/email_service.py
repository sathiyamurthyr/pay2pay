"""
Pay2Pay Enterprise Email Dispatcher Service
Handles HTML email templates and SMTP transmission for Email OTP Verification & Account Notifications.
"""

import asyncio
import logging
import smtplib
import time
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from typing import Dict, Any, Optional

from app.core.config import settings
from app.infrastructure.adapters.global_notification_platform_client import global_notification_platform_client

logger = logging.getLogger("email_service")

class EmailService:
    """Centralized Email Adapter for Pay2Pay Enterprise Platform."""

    def __init__(
        self,
        smtp_server: Optional[str] = None,
        smtp_port: Optional[int] = None,
        smtp_username: Optional[str] = None,
        smtp_password: Optional[str] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None
    ):
        self.smtp_server = smtp_server if smtp_server is not None else getattr(settings, "SMTP_SERVER", "smtp.gmail.com")
        self.smtp_port = smtp_port if smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        self.smtp_username = smtp_username if smtp_username is not None else getattr(settings, "SMTP_USERNAME", "")
        self.smtp_password = smtp_password if smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")
        self.from_email = from_email if from_email is not None else getattr(settings, "SMTP_FROM_EMAIL", "")
        self.from_name = from_name if from_name is not None else getattr(settings, "SMTP_FROM_NAME", "FinTech Platform")

    def _build_otp_html(self, otp_code: str, recipient_email: str) -> str:
        return f"""
        <!DOCTYPE html>
        <html>
        <head>
          <meta charset="utf-8">
          <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; background-color: #0f172a; margin: 0; padding: 20px; color: #f8fafc; }}
            .container {{ max-width: 520px; margin: 0 auto; background-color: #1e293b; border-radius: 20px; border: 1px solid #334155; overflow: hidden; box-shadow: 0 25px 50px -12px rgba(0,0,0,0.5); }}
            .header {{ background: linear-gradient(135deg, #2563eb, #4f46e5); padding: 24px; text-align: center; }}
            .logo {{ font-size: 24px; font-weight: 900; color: #ffffff; letter-spacing: -0.5px; }}
            .sub-logo {{ font-size: 11px; font-weight: 700; color: rgba(255,255,255,0.8); text-transform: uppercase; letter-spacing: 1.5px; margin-top: 2px; }}
            .content {{ padding: 32px 24px; text-align: center; }}
            .title {{ font-size: 20px; font-weight: 800; color: #ffffff; margin-bottom: 8px; }}
            .subtitle {{ font-size: 13px; color: #94a3b8; margin-bottom: 24px; font-weight: 500; }}
            .otp-box {{ background-color: #0f172a; border: 2px dashed #3b82f6; border-radius: 16px; padding: 20px; margin: 20px 0; display: inline-block; width: 80%; }}
            .otp-code {{ font-size: 36px; font-weight: 900; color: #60a5fa; letter-spacing: 8px; font-family: monospace; }}
            .expiry {{ font-size: 11px; font-weight: 700; color: #f59e0b; margin-top: 8px; }}
            .footer {{ background-color: #0f172a; padding: 16px 24px; text-align: center; font-size: 11px; color: #64748b; border-t: 1px solid #334155; }}
            .security-note {{ font-size: 11px; color: #64748b; line-height: 1.5; margin-top: 20px; text-align: left; background-color: #0f172a; padding: 12px; border-radius: 10px; border-left: 3px solid #3b82f6; }}
          </style>
        </head>
        <body>
          <div class="container">
            <div class="header">
              <div class="logo">{self.from_name or "FinTech Platform"}</div>
              <div class="sub-logo">Enterprise Retailer Platform</div>
            </div>
            <div class="content">
              <div class="title">Verify Your Email Address</div>
              <div class="subtitle">Use the verification code below to complete your retailer registration for <strong style="color: #60a5fa;">{recipient_email}</strong>.</div>
              <div class="otp-box">
                <div class="otp-code">{otp_code}</div>
                <div class="expiry">⏱ Valid for 10 minutes</div>
              </div>
              <div class="security-note">
                <strong>🔒 Security Reminder:</strong> Staff will never ask for your verification code, password, or MPIN over call or chat. Do not share this code with anyone.
              </div>
            </div>
            <div class="footer">
              &copy; {datetime.now(timezone.utc).year} {self.from_name or "FinTech Platform"}. All rights reserved.<br>
              Retailer Portal
            </div>
          </div>
        </body>
        </html>
        """

    def send_otp_sync(self, recipient_email: str, otp_code: str) -> Dict[str, Any]:
        """Synchronous helper for SMTP dispatch."""
        if not recipient_email or "@" not in recipient_email:
            return {"status": "ERROR", "message": "Invalid recipient email address."}

        # ── 1. Dispatch via Sathus Shared Notification Platform if configured ────
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", True)

        if notif_enabled and notif_key:
            try:
                from sathus_notification.client import SathusNotificationClient
                client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
                res = client.send_event(
                    event_type="AUTH_OTP",
                    event_category="AUTH",
                    recipient_email=recipient_email,
                    data={"otp_code": otp_code, "expiry_minutes": 10},
                    idempotency_key=f"otp_{recipient_email}_{otp_code}",
                    timeout=10.0
                )
                logger.info(f"[SATHUS NOTIFICATION PLATFORM SUCCESS] OTP dispatched to {recipient_email} (ID: {res.get('notification_id')})")
                return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email, "notification_id": res.get("notification_id"), "platform": "sathus_notification_platform"}
            except Exception as s_exc:
                logger.warning(f"[SATHUS NOTIFICATION PLATFORM WARNING] OTP dispatch via platform failed: {s_exc}. Falling back to direct SMTP.")

        smtp_server = self.smtp_server if self.smtp_server is not None else getattr(settings, "SMTP_SERVER", "smtp.gmail.com")
        smtp_port = self.smtp_port if self.smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        smtp_username = self.smtp_username if self.smtp_username is not None else getattr(settings, "SMTP_USERNAME", "")
        smtp_password = self.smtp_password if self.smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")
        from_email = self.from_email if self.from_email is not None else (getattr(settings, "SMTP_FROM_EMAIL", "") or smtp_username)
        from_name = self.from_name if self.from_name is not None else getattr(settings, "SMTP_FROM_NAME", "FinTech Platform")

        if smtp_password:
            # Gmail App passwords may contain spaces for readability - strip them for SMTP auth
            smtp_password = smtp_password.strip()

        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"{otp_code} is your Email Verification Code"
        msg["From"] = f"{from_name} <{from_email}>"
        msg["To"] = recipient_email

        plain_text = (
            f"Your Email Verification Code is: {otp_code}\n\n"
            f"This code is valid for 10 minutes.\n"
            f"Please do not share this code with anyone.\n\n"
            f"Regards,\n"
            f"{from_name}"
        )
        msg.attach(MIMEText(plain_text, "plain"))
        html_content = self._build_otp_html(otp_code, recipient_email)
        msg.attach(MIMEText(html_content, "html"))

        if not smtp_username or not smtp_password:
            logger.info(f"[EMAIL SERVICE SIMULATED] OTP {otp_code} for {recipient_email} (No SMTP Credentials configured)")
            return {
                "status": "SIMULATED",
                "delivered": False,
                "recipient": recipient_email,
                "otp_code": otp_code,
                "message": "SMTP credentials not configured. Outputting simulated OTP."
            }

        # Try Port 587 (STARTTLS) first, fallback to Port 465 (SSL)
        try:
            with smtplib.SMTP(smtp_server, int(smtp_port), timeout=12.0) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_username, smtp_password)
                server.send_message(msg)
            logger.info(f"[EMAIL SERVICE SUCCESS] Real Email OTP {otp_code} sent to {recipient_email} via Port {smtp_port}")
            return {
                "status": "SUCCESS",
                "delivered": True,
                "recipient": recipient_email,
                "otp_code": otp_code
            }
        except Exception as ex587:
            logger.warning(f"[EMAIL SERVICE 587 FAILED] Attempting Port 465 SSL fallback: {ex587}")
            try:
                with smtplib.SMTP_SSL(smtp_server, 465, timeout=12.0) as ssl_server:
                    ssl_server.ehlo()
                    ssl_server.login(smtp_username, smtp_password)
                    ssl_server.send_message(msg)
                logger.info(f"[EMAIL SERVICE SUCCESS] Real Email OTP {otp_code} sent to {recipient_email} via Port 465 SSL")
                return {
                    "status": "SUCCESS",
                    "delivered": True,
                    "recipient": recipient_email,
                    "otp_code": otp_code
                }
            except Exception as ex465:
                logger.error(f"[EMAIL SERVICE ERROR] Failed to send email to {recipient_email} via 587 and 465: {ex465}")
                return {
                    "status": "FAILED",
                    "delivered": False,
                    "recipient": recipient_email,
                    "detail": str(ex465)
                }

    async def send_otp(
        self,
        recipient_email: str,
        otp_code: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Async dispatch for Email OTP.
        Attempts Sathus Notification Platform (multi-project dynamic branding & DKIM) first,
        with non-blocking fallback to local SMTP.
        """
        if getattr(global_notification_platform_client, "enabled", True):
            try:
                res = await global_notification_platform_client.send_auth_otp_email(
                    recipient_email=recipient_email,
                    recipient_name=recipient_name or "Retailer",
                    otp_code=otp_code,
                    company_context=company_context or recipient_email
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    logger.info(f"[EMAIL SERVICE] OTP successfully delivered via Sathus Notification Platform for {recipient_email} (Project: {res.get('project_code')})")
                    return res
            except Exception as ex:
                logger.warning(f"[EMAIL SERVICE] Sathus Notification Platform dispatch failed for OTP to {recipient_email}: {ex}. Falling back to direct SMTP.")

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.send_otp_sync, recipient_email, otp_code)

    def send_password_reset_email_sync(self, recipient_email: str, reset_link: str) -> Dict[str, Any]:
        """Dispatch Enterprise Password Reset email with 30-min secure link."""
        if not recipient_email or "@" not in recipient_email:
            return {"status": "ERROR", "message": "Invalid recipient email address."}

        # ── 1. Dispatch via Sathus Shared Notification Platform if configured ────
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", True)

        if notif_enabled and notif_key:
            try:
                from sathus_notification.client import SathusNotificationClient
                client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
                res = client.send_event(
                    event_type="PASSWORD_RESET",
                    event_category="AUTH",
                    recipient_email=recipient_email,
                    data={"reset_link": reset_link},
                    timeout=10.0
                )
                logger.info(f"[SATHUS NOTIFICATION PLATFORM SUCCESS] Password reset dispatched to {recipient_email} (ID: {res.get('notification_id')})")
                return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email, "notification_id": res.get("notification_id"), "platform": "sathus_notification_platform"}
            except Exception as s_exc:
                logger.warning(f"[SATHUS NOTIFICATION PLATFORM WARNING] Password reset dispatch via platform failed: {s_exc}. Falling back to direct SMTP.")

        smtp_server = self.smtp_server if self.smtp_server is not None else getattr(settings, "SMTP_SERVER", "smtp.gmail.com")
        smtp_port = self.smtp_port if self.smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        smtp_username = self.smtp_username if self.smtp_username is not None else getattr(settings, "SMTP_USERNAME", "")
        smtp_password = self.smtp_password if self.smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")
        from_email = self.from_email if self.from_email is not None else getattr(settings, "SMTP_FROM_EMAIL", "") or smtp_username
        from_name = self.from_name if self.from_name is not None else getattr(settings, "SMTP_FROM_NAME", "FinTech Platform")
        brand_name = from_name or "FinTech Platform"

        if smtp_password:
            smtp_password = smtp_password.strip()

        subject = f"Reset Your {brand_name} Password"
        plain_text = (
            f"Hello,\n\n"
            f"We received a request to reset the password for your {brand_name} account.\n\n"
            f"Please click or visit the secure link below to create a new password:\n"
            f"{reset_link}\n\n"
            f"⏱ This link is valid for 30 minutes.\n\n"
            f"If you did not request this change, you can safely ignore this email.\n\n"
            f"Regards,\n"
            f"{brand_name} Security Team"
        )
        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
          <meta charset="utf-8">
          <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; background-color: #0f172a; margin: 0; padding: 20px; color: #f8fafc; }}
            .container {{ max-width: 520px; margin: 0 auto; background-color: #1e293b; border-radius: 20px; border: 1px solid #334155; overflow: hidden; box-shadow: 0 25px 50px -12px rgba(0,0,0,0.5); }}
            .header {{ background: linear-gradient(135deg, #2563eb, #4f46e5); padding: 24px; text-align: center; }}
            .logo {{ font-size: 24px; font-weight: 900; color: #ffffff; letter-spacing: -0.5px; }}
            .sub-logo {{ font-size: 11px; font-weight: 700; color: rgba(255,255,255,0.8); text-transform: uppercase; letter-spacing: 1.5px; margin-top: 2px; }}
            .content {{ padding: 32px 24px; text-align: left; }}
            .title {{ font-size: 20px; font-weight: 800; color: #ffffff; margin-bottom: 16px; text-align: center; }}
            .btn {{ display: block; width: 80%; margin: 24px auto; padding: 14px 20px; background: linear-gradient(135deg, #2563eb, #4f46e5); color: #ffffff !important; text-align: center; text-decoration: none; font-weight: 800; font-size: 14px; border-radius: 12px; box-shadow: 0 4px 12px rgba(37,99,235,0.3); }}
            .footer {{ background-color: #0f172a; padding: 16px 24px; text-align: center; font-size: 11px; color: #64748b; border-top: 1px solid #334155; }}
            .security-note {{ font-size: 12px; color: #94a3b8; line-height: 1.6; margin-top: 20px; background-color: #0f172a; padding: 16px; border-radius: 12px; border-left: 4px solid #3b82f6; }}
          </style>
        </head>
        <body>
          <div class="container">
            <div class="header">
              <div class="logo">{brand_name}</div>
              <div class="sub-logo">Enterprise Security Team</div>
            </div>
            <div class="content">
              <div class="title">Reset Your {brand_name} Password</div>
              <p style="font-size: 14px; color: #cbd5e1;">Hello,</p>
              <p style="font-size: 14px; color: #cbd5e1; line-height: 1.6;">
                We received a request to reset the password for your {brand_name} account.
              </p>
              <p style="font-size: 14px; color: #cbd5e1; line-height: 1.6;">
                Click the secure button below to create a new password:
              </p>
              <a href="{reset_link}" class="btn" target="_blank" style="color: #ffffff !important; text-decoration: none;">Reset Password</a>
              <p style="font-size: 12px; color: #94a3b8; word-break: break-all; margin-top: 16px;">
                Or copy and paste this link into your browser:<br>
                <a href="{reset_link}" style="color: #60a5fa;">{reset_link}</a>
              </p>
              <div class="security-note">
                ⏱ <strong>The link is valid for 30 minutes.</strong><br><br>
                If you did not request this change, you can safely ignore this email.
              </div>
              <p style="font-size: 13px; color: #94a3b8; margin-top: 24px;">
                Regards,<br>
                <strong style="color: #f8fafc;">{brand_name} Security Team</strong>
              </p>
            </div>
            <div class="footer">
              &copy; {brand_name}. All rights reserved.
            </div>
          </div>
        </body>
        </html>
        """

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_email}>"
        msg["To"] = recipient_email
        msg.attach(MIMEText(plain_text, "plain"))
        msg.attach(MIMEText(html_content, "html"))

        if not smtp_username or not smtp_password:
            logger.info(f"[EMAIL SERVICE SIMULATED] Password reset email for {recipient_email} | Link: {reset_link}")
            return {
                "status": "SIMULATED",
                "delivered": True,
                "recipient": recipient_email,
                "subject": subject
            }

        # Try Port 587 (STARTTLS) first, fallback to Port 465 (SSL)
        try:
            with smtplib.SMTP(smtp_server, int(smtp_port), timeout=12.0) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_username, smtp_password)
                server.send_message(msg)
            logger.info(f"[EMAIL SERVICE SUCCESS] Password reset email sent to {recipient_email} via Port {smtp_port}")
            return {
                "status": "SUCCESS",
                "delivered": True,
                "recipient": recipient_email,
                "subject": subject
            }
        except Exception as ex587:
            logger.warning(f"[EMAIL SERVICE 587 FAILED] Attempting Port 465 SSL fallback for reset email: {ex587}")
            try:
                with smtplib.SMTP_SSL(smtp_server, 465, timeout=12.0) as ssl_server:
                    ssl_server.ehlo()
                    ssl_server.login(smtp_username, smtp_password)
                    ssl_server.send_message(msg)
                logger.info(f"[EMAIL SERVICE SUCCESS] Password reset email sent to {recipient_email} via Port 465 SSL")
                return {
                    "status": "SUCCESS",
                    "delivered": True,
                    "recipient": recipient_email,
                    "subject": subject
                }
            except Exception as ex465:
                logger.error(f"[EMAIL SERVICE ERROR] Failed to send password reset email to {recipient_email} via 587 and 465: {ex465}")
                return {
                    "status": "FAILED",
                    "delivered": False,
                    "recipient": recipient_email,
                    "detail": str(ex465)
                }

    async def send_password_reset_email(
        self,
        recipient_email: str,
        reset_link: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Async dispatch for Enterprise Password Reset email.
        Attempts Sathus Notification Platform first with non-blocking fallback to direct SMTP.
        """
        if getattr(global_notification_platform_client, "enabled", True):
            try:
                res = await global_notification_platform_client.send_password_reset_email(
                    recipient_email=recipient_email,
                    recipient_name=recipient_name or "Retailer",
                    reset_link=reset_link,
                    company_context=company_context or recipient_email
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    logger.info(f"[EMAIL SERVICE] Password reset email delivered via Sathus Notification Platform for {recipient_email} (Project: {res.get('project_code')})")
                    return res
            except Exception as ex:
                logger.warning(f"[EMAIL SERVICE] Sathus Notification Platform dispatch failed for password reset to {recipient_email}: {ex}. Falling back to direct SMTP.")

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.send_password_reset_email_sync, recipient_email, reset_link)

    def _build_topup_approval_html(self, data: Dict[str, Any]) -> str:
        req_id = data.get("topup_request_id", "N/A")
        ret_name = data.get("retailer_name", "Valued Retailer")
        ret_code = data.get("retailer_code", "N/A")
        payment_mode = data.get("payment_method", "POS - Instant")
        payment_ref = data.get("payment_reference", "N/A")
        requested_amt = float(data.get("requested_amount", 0.0))
        mdr = float(data.get("mdr_charge", 0.0))
        gst = float(data.get("gst_amount", 0.0))
        charges = float(data.get("charges", 0.0))
        approved_amt = float(data.get("approved_amount", data.get("received_amount", requested_amt)))
        current_bal = float(data.get("current_balance", 0.0))
        approved_at = data.get("approved_at", "")
        admin_notes = data.get("admin_notes", "")
        txn_ref = data.get("transaction_reference", "N/A")

        fee_rows = ""
        if mdr > 0:
            fee_rows += f"""
            <tr>
              <td style="padding: 8px 0; color: #94a3b8; font-size: 13px;">MDR / Platform Fee:</td>
              <td style="padding: 8px 0; color: #f59e0b; font-weight: 700; text-align: right; font-size: 13px;">- ₹{mdr:,.2f}</td>
            </tr>
            """
        if gst > 0:
            fee_rows += f"""
            <tr>
              <td style="padding: 8px 0; color: #94a3b8; font-size: 13px;">GST (18%):</td>
              <td style="padding: 8px 0; color: #f59e0b; font-weight: 700; text-align: right; font-size: 13px;">- ₹{gst:,.2f}</td>
            </tr>
            """
        if charges > 0 and charges != mdr:
            fee_rows += f"""
            <tr>
              <td style="padding: 8px 0; color: #94a3b8; font-size: 13px;">Total Charges:</td>
              <td style="padding: 8px 0; color: #f59e0b; font-weight: 700; text-align: right; font-size: 13px;">- ₹{charges:,.2f}</td>
            </tr>
            """

        notes_section = ""
        if admin_notes:
            notes_section = f"""
            <div style="background-color: #0f172a; border-radius: 12px; padding: 12px 16px; margin: 16px 0; border-left: 3px solid #3b82f6; text-align: left;">
              <div style="font-size: 11px; font-weight: 700; color: #94a3b8; text-transform: uppercase;">Admin Remarks:</div>
              <div style="font-size: 13px; color: #e2e8f0; margin-top: 4px;">{admin_notes}</div>
            </div>
            """

        return f"""
        <!DOCTYPE html>
        <html>
        <head>
          <meta charset="utf-8">
          <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; background-color: #0b1329; margin: 0; padding: 20px; color: #f8fafc; }}
            .container {{ max-width: 560px; margin: 0 auto; background-color: #151f38; border-radius: 24px; border: 1px solid #293556; overflow: hidden; box-shadow: 0 25px 50px -12px rgba(0,0,0,0.6); }}
            .header {{ background: linear-gradient(135deg, #059669, #0d9488); padding: 28px 24px; text-align: center; }}
            .badge {{ display: inline-block; background-color: rgba(255,255,255,0.2); backdrop-filter: blur(8px); padding: 4px 12px; border-radius: 9999px; font-size: 11px; font-weight: 800; color: #ffffff; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 8px; }}
            .logo {{ font-size: 26px; font-weight: 900; color: #ffffff; letter-spacing: -0.5px; }}
            .sub-logo {{ font-size: 12px; font-weight: 700; color: rgba(255,255,255,0.9); text-transform: uppercase; letter-spacing: 1.5px; margin-top: 2px; }}
            .content {{ padding: 32px 24px; text-align: center; }}
            .title {{ font-size: 22px; font-weight: 800; color: #ffffff; margin-bottom: 6px; }}
            .subtitle {{ font-size: 13px; color: #94a3b8; margin-bottom: 24px; line-height: 1.5; }}
            .amount-box {{ background: linear-gradient(180deg, #0f172a, #1e293b); border: 2px solid #10b981; border-radius: 20px; padding: 22px 20px; margin: 20px 0; text-align: center; box-shadow: 0 10px 25px -5px rgba(16,185,129,0.2); }}
            .amount-label {{ font-size: 11px; font-weight: 800; color: #34d399; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 4px; }}
            .amount-value {{ font-size: 38px; font-weight: 900; color: #ffffff; font-family: monospace; }}
            .table-box {{ width: 100%; border-collapse: collapse; margin: 20px 0; text-align: left; }}
            .table-box td {{ padding: 10px 0; border-bottom: 1px solid #24304f; }}
            .footer {{ background-color: #0b1329; padding: 20px 24px; text-align: center; font-size: 11px; color: #64748b; border-top: 1px solid #293556; }}
            .security-note {{ font-size: 11px; color: #94a3b8; line-height: 1.5; margin-top: 20px; text-align: left; background-color: #0f172a; padding: 14px; border-radius: 12px; border-left: 3px solid #10b981; }}
          </style>
        </head>
        <body>
          <div class="container">
            <div class="header">
              <div class="badge">✓ Payment Verified</div>
              <div class="logo">{payload.get("company_name") or self.from_name or "FinTech Platform"}</div>
              <div class="sub-logo">Wallet Credit Confirmation</div>
            </div>
            <div class="content">
              <div class="title">Wallet Top-up Approved!</div>
              <div class="subtitle">Dear <strong style="color: #60a5fa;">{ret_name}</strong> ({ret_code}),<br>Your top-up request has been verified and funds have been credited to your live wallet.</div>
              
              <div class="amount-box">
                <div class="amount-label">Net Received &amp; Credited Amount</div>
                <div class="amount-value">₹{approved_amt:,.2f}</div>
                <div style="font-size: 12px; color: #94a3b8; margin-top: 6px;">Updated Wallet Balance: <strong style="color: #34d399;">₹{current_bal:,.2f}</strong></div>
              </div>

              <table class="table-box">
                <tr>
                  <td style="color: #94a3b8; font-size: 13px;">Top-up Request ID:</td>
                  <td style="color: #ffffff; font-weight: 700; text-align: right; font-family: monospace; font-size: 13px;">{req_id}</td>
                </tr>
                <tr>
                  <td style="color: #94a3b8; font-size: 13px;">Bank Ref / UTR:</td>
                  <td style="color: #ffffff; font-weight: 700; text-align: right; font-family: monospace; font-size: 13px;">{payment_ref}</td>
                </tr>
                <tr>
                  <td style="color: #94a3b8; font-size: 13px;">Payment Mode:</td>
                  <td style="color: #ffffff; font-weight: 700; text-align: right; font-size: 13px;">{payment_mode}</td>
                </tr>
                <tr>
                  <td style="color: #94a3b8; font-size: 13px;">Transaction Amount (Gross):</td>
                  <td style="color: #ffffff; font-weight: 700; text-align: right; font-size: 13px;">₹{requested_amt:,.2f}</td>
                </tr>
                {fee_rows}
                <tr>
                  <td style="color: #94a3b8; font-size: 13px; font-weight: 700;">Approved / Received Amount:</td>
                  <td style="color: #10b981; font-weight: 900; text-align: right; font-size: 14px;">₹{approved_amt:,.2f}</td>
                </tr>
                <tr>
                  <td style="color: #94a3b8; font-size: 13px;">Ledger Reference:</td>
                  <td style="color: #38bdf8; font-weight: 700; text-align: right; font-family: monospace; font-size: 12px;">{txn_ref}</td>
                </tr>
                <tr>
                  <td style="color: #94a3b8; font-size: 13px;">Approved At:</td>
                  <td style="color: #cbd5e1; font-weight: 600; text-align: right; font-size: 12px;">{approved_at}</td>
                </tr>
              </table>

              {notes_section}

              <div class="security-note">
                <strong>💡 Note:</strong> Your updated wallet balance is immediately available for payouts, DMT, BBPS, and recharge services.
              </div>
            </div>
            <div class="footer">
              &copy; {payload.get("company_name") or self.from_name or "FinTech Platform"} All rights reserved.<br>
              Need help? Contact support at <a href="mailto:{payload.get('support_email') or self.from_email or 'support@localhost'}" style="color: #38bdf8; text-decoration: none;">{payload.get('support_email') or self.from_email or 'Support'}</a>
            </div>
          </div>
        </body>
        </html>
        """

    def send_topup_approval_email_sync(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch Topup Approval Confirmation email to Retailer."""
        recipient_email = payload.get("recipient_email")
        if not recipient_email or "@" not in recipient_email:
            logger.info(f"[EMAIL SERVICE SKIPPED] No valid email address provided for topup approval: {recipient_email}")
            return {"status": "SKIPPED", "message": "No valid recipient email address."}

        # ── 1. Dispatch via Sathus Shared Notification Platform if configured ────
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", True)

        if notif_enabled and notif_key:
            try:
                from sathus_notification.client import SathusNotificationClient
                client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
                req_id = payload.get("topup_request_id", "N/A")
                res = client.send_event(
                    event_type="TOPUP_STATUS",
                    event_category="FINANCIAL",
                    recipient_email=recipient_email,
                    recipient_name=payload.get("retailer_name"),
                    title=f"Topup Approved: [Req: {req_id}]",
                    data=payload,
                    idempotency_key=f"topup_appr_{req_id}",
                    timeout=10.0
                )
                logger.info(f"[SATHUS NOTIFICATION PLATFORM SUCCESS] Topup confirmation dispatched to {recipient_email} (ID: {res.get('notification_id')})")
                return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email, "notification_id": res.get("notification_id"), "platform": "sathus_notification_platform"}
            except Exception as s_exc:
                logger.warning(f"[SATHUS NOTIFICATION PLATFORM WARNING] Topup dispatch via platform failed: {s_exc}. Falling back to direct SMTP.")

        smtp_server = self.smtp_server if self.smtp_server is not None else getattr(settings, "SMTP_SERVER", "smtp.gmail.com")
        smtp_port = self.smtp_port if self.smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        smtp_username = self.smtp_username if self.smtp_username is not None else getattr(settings, "SMTP_USERNAME", "")
        smtp_password = self.smtp_password if self.smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")
        from_email = self.from_email if self.from_email is not None else (getattr(settings, "SMTP_FROM_EMAIL", "") or smtp_username)
        from_name = self.from_name if self.from_name is not None else getattr(settings, "SMTP_FROM_NAME", "FinTech Platform")

        if smtp_password:
            smtp_password = smtp_password.strip()

        req_id = payload.get("topup_request_id", "N/A")
        approved_amt = float(payload.get("approved_amount", payload.get("received_amount", 0.0)))
        subject = f"Topup Approved: ₹{approved_amt:,.2f} Credited to Your Wallet [Req: {req_id}]"

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_email}>"
        msg["To"] = recipient_email

        html_content = self._build_topup_approval_html(payload)
        msg.attach(MIMEText(html_content, "html"))

        if not smtp_username or not smtp_password:
            logger.info(f"[EMAIL SERVICE SIMULATED] Topup approval email for {recipient_email} | Amount: ₹{approved_amt:,.2f}")
            return {"status": "SIMULATED", "delivered": True, "recipient": recipient_email}

        try:
            with smtplib.SMTP(smtp_server, int(smtp_port), timeout=12.0) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_username, smtp_password)
                server.send_message(msg)
            logger.info(f"[EMAIL SERVICE SUCCESS] Topup approval email sent to {recipient_email}")
            return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email}
        except Exception as ex587:
            logger.warning(f"[EMAIL SERVICE 587 FAILED] Attempting Port 465 SSL: {ex587}")
            try:
                with smtplib.SMTP_SSL(smtp_server, 465, timeout=12.0) as ssl_server:
                    ssl_server.ehlo()
                    ssl_server.login(smtp_username, smtp_password)
                    ssl_server.send_message(msg)
                logger.info(f"[EMAIL SERVICE SUCCESS] Topup approval email sent to {recipient_email} via Port 465 SSL")
                return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email}
            except Exception as ex465:
                logger.error(f"[EMAIL SERVICE ERROR] Failed to send topup approval email to {recipient_email}: {ex465}")
                return {"status": "FAILED", "delivered": False, "detail": str(ex465)}

    def send_statement_email_sync(
        self,
        recipient_email: str,
        recipient_name: str,
        statement_date_str: str,
        opening_balance: float,
        total_credit: float,
        total_debit: float,
        closing_balance: float,
        pdf_bytes: bytes,
        filename: str = "Pay2Pay_Statement.pdf",
        is_admin: bool = False,
        password_hint: Optional[str] = None,
        password_formula: Optional[str] = None,
        password_example: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Dispatches daily account statement email with password-protected PDF attachment.
        Subject: Pay2Pay Account Statement – [Statement Date]
        """
        if not recipient_email or "@" not in recipient_email:
            return {"status": "ERROR", "delivered": False, "message": "Invalid recipient email address."}

        # ── 1. Dispatch via Sathus Shared Notification Platform if enabled ────
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", True)

        if notif_enabled and notif_key:
            try:
                import base64
                from sathus_notification.client import SathusNotificationClient
                client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
                pdf_b64 = base64.b64encode(pdf_bytes).decode("utf-8")
                attachments = [{
                    "filename": filename,
                    "content_base64": pdf_b64,
                    "content_type": "application/pdf"
                }]
                idemp_key = f"stmt_{recipient_email}_{statement_date_str.replace(' ', '_')}_{'admin' if is_admin else 'ret'}"

                res = client.send_event(
                    event_type="ACCOUNT_STATEMENT",
                    event_category="FINANCIAL",
                    recipient_email=recipient_email,
                    recipient_name=recipient_name,
                    data={
                        "statement_date": statement_date_str,
                        "opening_balance": opening_balance,
                        "total_credit": total_credit,
                        "total_debit": total_debit,
                        "closing_balance": closing_balance,
                        "password_hint": password_hint or password_formula or "",
                        "is_admin": is_admin
                    },
                    attachments=attachments,
                    idempotency_key=idemp_key,
                    timeout=15.0
                )
                logger.info(f"[SATHUS NOTIFICATION PLATFORM SUCCESS] Statement notification dispatched for {recipient_email} (ID: {res.get('notification_id')})")
                return {
                    "status": "SUCCESS",
                    "delivered": True,
                    "recipient": recipient_email,
                    "notification_id": res.get("notification_id"),
                    "platform": "sathus_notification_platform"
                }
            except Exception as s_exc:
                logger.warning(f"[SATHUS NOTIFICATION PLATFORM WARNING] Dispatch via platform failed: {s_exc}. Falling back to direct SMTP.")

        smtp_server = self.smtp_server if self.smtp_server is not None else getattr(settings, "SMTP_SERVER", "smtp.gmail.com")
        smtp_port = self.smtp_port if self.smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        smtp_username = self.smtp_username if self.smtp_username is not None else getattr(settings, "SMTP_USERNAME", "")
        smtp_password = self.smtp_password if self.smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")
        from_email = self.from_email or getattr(settings, "SMTP_FROM_EMAIL", "") or smtp_username
        from_name = self.from_name or getattr(settings, "SMTP_FROM_NAME", "FinTech Platform")

        if smtp_password:
            smtp_password = smtp_password.strip()

        subject = f"{from_name} Account Statement – {statement_date_str}"

        # Build password instruction blocks for plain text and HTML
        pwd_box_html = ""
        pwd_text = ""
        if password_formula or password_hint:
            formula_val = password_formula or "First 4 characters of PAN (UPPERCASE) + Last 4 digits of Registered Mobile Number"
            example_val = password_example or "If PAN is ABCDE1234F & Mobile is 9876543210 -> Password is ABCD3210"
            hint_tr = f"""
                  <tr>
                    <td style="padding: 5px 0; color: #475569; vertical-align: top; width: 140px;"><strong>Password Pattern:</strong></td>
                    <td style="padding: 5px 0; color: #0284c7; font-family: monospace; font-size: 13px; font-weight: bold; letter-spacing: 1px;">{password_hint}</td>
                  </tr>
            """ if password_hint else ""

            pwd_box_html = f"""
              <div style="background-color: #f0fdf4; border: 1px solid #86efac; border-radius: 8px; padding: 16px; margin-bottom: 20px;">
                <div style="font-size: 13px; font-weight: bold; color: #166534; margin-bottom: 8px; display: flex; align-items: center;">
                  <span style="font-size: 16px; margin-right: 6px;">🔒</span> Password-Protected Statement Attached
                </div>
                <div style="font-size: 12px; color: #334155; line-height: 1.5; margin-bottom: 12px;">
                  Your daily statement is encrypted for security. To open the attached PDF, enter your combination password:
                </div>
                <div style="background-color: #ffffff; border: 1px dashed #22c55e; border-radius: 6px; padding: 10px 14px; margin-bottom: 10px;">
                  <div style="font-size: 10px; font-weight: 700; color: #15803d; text-transform: uppercase; letter-spacing: 0.5px;">Combination Formula:</div>
                  <div style="font-size: 13px; font-weight: 700; color: #0f172a; margin-top: 2px;">
                    {formula_val}
                  </div>
                </div>
                <table style="width: 100%; font-size: 11.5px; color: #475569; border-collapse: collapse;">
                  <tr>
                    <td style="padding: 4px 0; color: #475569; vertical-align: top; width: 140px;"><strong>Formula Example:</strong></td>
                    <td style="padding: 4px 0; color: #1e293b;">{example_val}</td>
                  </tr>
                  {hint_tr}
                </table>
              </div>
            """
            pwd_text = f"""
--------------------------------------------------
PASSWORD PROTECTION DETAILS:
Your statement PDF is password-protected for your security.
Formula: {formula_val}
Example: {example_val}
{f"Your Password Pattern: {password_hint}" if password_hint else ""}
--------------------------------------------------
"""
        else:
            pwd_box_html = """
              <div class="attachment-info">
                📎 <strong>Protected Statement Attached:</strong> Your statement has been attached as a password-protected PDF.
              </div>
            """

        brand_label = from_name or "FinTech Platform"

        # Plain text exact body
        plain_body = f"""Dear {recipient_name},

Please find attached your {brand_label} Account Statement for {statement_date_str}.

Opening Balance: ₹{opening_balance:,.2f}
Total Credit: ₹{total_credit:,.2f}
Total Debit: ₹{total_debit:,.2f}
Closing Balance: ₹{closing_balance:,.2f}
{pwd_text}
This is a system-generated statement.

Regards,
{brand_label}
"""

        # HTML styled body
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
          <meta charset="utf-8">
          <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; background-color: #f8fafc; margin: 0; padding: 24px; color: #1e293b; }}
            .card {{ max-width: 580px; margin: 0 auto; background-color: #ffffff; border-radius: 12px; border: 1px solid #e2e8f0; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05); }}
            .header {{ background-color: #0f172a; padding: 24px; text-align: center; color: #ffffff; }}
            .logo {{ font-size: 24px; font-weight: 800; letter-spacing: 1px; }}
            .company {{ font-size: 11px; font-weight: 600; color: #94a3b8; text-transform: uppercase; margin-top: 4px; }}
            .body-content {{ padding: 28px 24px; }}
            .greeting {{ font-size: 15px; font-weight: 600; margin-bottom: 12px; color: #0f172a; }}
            .intro {{ font-size: 13px; color: #475569; line-height: 1.6; margin-bottom: 20px; }}
            .summary-box {{ background-color: #f1f5f9; border-radius: 8px; padding: 16px; margin-bottom: 24px; border: 1px solid #cbd5e1; }}
            .summary-row {{ display: flex; justify-content: space-between; font-size: 13px; padding: 6px 0; border-bottom: 1px dashed #cbd5e1; }}
            .summary-row:last-child {{ border-bottom: none; }}
            .closing-row {{ display: flex; justify-content: space-between; font-size: 15px; font-weight: 800; color: #0284c7; padding-top: 10px; margin-top: 6px; border-top: 2px solid #94a3b8; }}
            .attachment-info {{ background-color: #eff6ff; border-left: 4px solid #2563eb; padding: 12px 16px; font-size: 12px; color: #1e40af; border-radius: 4px; margin-bottom: 20px; }}
            .footer {{ background-color: #f8fafc; padding: 16px 24px; font-size: 11px; color: #64748b; text-align: center; border-top: 1px solid #e2e8f0; }}
          </style>
        </head>
        <body>
          <div class="card">
            <div class="header">
              <div class="logo">{brand_label.upper()}</div>
              <div style="font-size: 12px; color: #38bdf8; margin-top: 6px; font-weight: bold;">ACCOUNT STATEMENT</div>
            </div>
            <div class="body-content">
              <div class="greeting">Dear {recipient_name},</div>
              <div class="intro">
                Please find attached your {brand_label} Account Statement for <strong>{statement_date_str}</strong>.
              </div>
              <div class="summary-box">
                <div class="summary-row">
                  <span>Opening Balance:</span>
                  <strong>₹{opening_balance:,.2f}</strong>
                </div>
                <div class="summary-row">
                  <span>Total Credit:</span>
                  <strong style="color: #16a34a;">+ ₹{total_credit:,.2f}</strong>
                </div>
                <div class="summary-row">
                  <span>Total Debit:</span>
                  <strong style="color: #dc2626;">- ₹{total_debit:,.2f}</strong>
                </div>
                <div class="closing-row">
                  <span>Closing Balance:</span>
                  <span>₹{closing_balance:,.2f}</span>
                </div>
              </div>
              {pwd_box_html}
              <p style="font-size: 11px; color: #94a3b8; margin: 0;">This is a system-generated statement.</p>
            </div>
            <div class="footer">
              Regards,<br>
              <strong>{brand_label}</strong>
            </div>
          </div>
        </body>
        </html>
        """

        msg = MIMEMultipart("mixed")
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_email}>"
        msg["To"] = recipient_email

        alt_part = MIMEMultipart("alternative")
        alt_part.attach(MIMEText(plain_body, "plain"))
        alt_part.attach(MIMEText(html_body, "html"))
        msg.attach(alt_part)

        if pdf_bytes:
            pdf_attachment = MIMEApplication(pdf_bytes, _subtype="pdf")
            pdf_attachment.add_header("Content-Disposition", "attachment", filename=filename)
            msg.attach(pdf_attachment)

        if not smtp_username or not smtp_password:
            print(f"[EMAIL SERVICE SIMULATED] Daily statement email for {recipient_email} | Closing: ₹{closing_balance:,.2f} (No SMTP credentials)")
            return {"status": "SIMULATED", "delivered": False, "recipient": recipient_email, "detail": "SMTP credentials not configured."}

        try:
            with smtplib.SMTP(smtp_server, int(smtp_port), timeout=15.0) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_username, smtp_password)
                server.send_message(msg)
            logger.info(f"[EMAIL SERVICE SUCCESS] Statement email sent to {recipient_email}")
            return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email}
        except Exception as ex587:
            logger.warning(f"[EMAIL SERVICE 587 FAILED] Attempting Port 465 SSL: {ex587}")
            try:
                with smtplib.SMTP_SSL(smtp_server, 465, timeout=15.0) as ssl_server:
                    ssl_server.ehlo()
                    ssl_server.login(smtp_username, smtp_password)
                    ssl_server.send_message(msg)
                logger.info(f"[EMAIL SERVICE SUCCESS] Statement email sent to {recipient_email} via Port 465 SSL")
                return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email}
            except Exception as ex465:
                logger.error(f"[EMAIL SERVICE ERROR] Failed to send statement email to {recipient_email}: {ex465}")
                return {"status": "FAILED", "delivered": False, "detail": str(ex465)}

    async def send_statement_email(
        self,
        recipient_email: str,
        recipient_name: str,
        statement_date_str: str,
        opening_balance: float,
        total_credit: float,
        total_debit: float,
        closing_balance: float,
        pdf_bytes: bytes,
        filename: str = "Pay2Pay_Statement.pdf",
        is_admin: bool = False,
        password_hint: Optional[str] = None,
        password_formula: Optional[str] = None,
        password_example: Optional[str] = None,
        company_context: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Async dispatch for daily account statement email with password-protected PDF.
        Attempts Sathus Notification Platform (mail.sathus.in, DKIM, base64 PDF attachment) first,
        with non-blocking fallback to local direct SMTP.
        """
        if getattr(global_notification_platform_client, "enabled", True):
            try:
                res = await global_notification_platform_client.send_statement_email(
                    recipient_email=recipient_email,
                    recipient_name=recipient_name,
                    statement_date=statement_date_str,
                    opening_balance=opening_balance,
                    total_credit=total_credit,
                    total_debit=total_debit,
                    closing_balance=closing_balance,
                    pdf_bytes=pdf_bytes,
                    filename=filename,
                    password_hint=password_hint,
                    company_context=company_context or recipient_email
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    logger.info(f"[EMAIL SERVICE] Statement email successfully delivered via Sathus Notification Platform for {recipient_email} (Project: {res.get('project_code')})")
                    return res
            except Exception as ex:
                logger.warning(f"[EMAIL SERVICE] Sathus Notification Platform statement dispatch failed for {recipient_email}: {ex}. Falling back to direct SMTP.")

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            self.send_statement_email_sync,
            recipient_email,
            recipient_name,
            statement_date_str,
            opening_balance,
            total_credit,
            total_debit,
            closing_balance,
            pdf_bytes,
            filename,
            is_admin,
            password_hint,
            password_formula,
            password_example
        )

    async def send_topup_approval_email(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Async wrapper for dispatching topup approval email."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.send_topup_approval_email_sync, payload)

    def send_payin_notification_email_sync(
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
        company_context: Optional[Any] = None,
        failure_reason: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Dispatches automated branded PayIn notification email (SUCCESS or FAILED) directly via local SMTP.
        """
        if not recipient_email or "@" not in recipient_email:
            return {"status": "ERROR", "delivered": False, "message": "Invalid recipient email address."}

        from app.core.company_resolver import get_company_preset

        comp_str = str(company_context or "").strip().upper()
        preset = None
        if comp_str.isdigit():
            preset = get_company_preset(int(comp_str))
        else:
            for cid in (1, 2, 47):
                cand = get_company_preset(cid)
                if cand and cand.get("company_code", "").upper() in comp_str:
                    preset = cand
                    break

        if preset:
            company_display = preset.get("company_name") or preset.get("display_name") or "FinTech Platform"
            brand_name = preset.get("display_name") or preset.get("company_code") or "FinTech Platform"
            primary_color = "#059669" if brand_name.upper() == "SMSPAY" else ("#A20A3A" if "NEAR4YOU" in brand_name.upper() else "#2563EB")
            domain = (preset.get("website") or "").replace("https://", "").replace("http://", "").strip("/")
        else:
            company_display = self.from_name or "FinTech Platform"
            brand_name = self.from_name or "FinTech Platform"
            primary_color = "#1E293B"
            domain = ""

        smtp_server = self.smtp_server if self.smtp_server is not None else getattr(settings, "SMTP_SERVER", "smtp.gmail.com")
        smtp_port = self.smtp_port if self.smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        smtp_username = self.smtp_username if self.smtp_username is not None else getattr(settings, "SMTP_USERNAME", "")
        smtp_password = self.smtp_password if self.smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")
        from_email = self.from_email or getattr(settings, "SMTP_FROM_EMAIL", "") or smtp_username or f"donotreply@{domain}"
        from_name = f"{brand_name} Notifications"

        if smtp_password:
            smtp_password = smtp_password.strip()

        safe_status = status.upper()
        safe_token = str(receipt_token or transaction_id).strip()
        receipt_url = f"https://receipt.{domain}/r/{safe_token}"

        is_success = safe_status == "SUCCESS"
        subject = f"Wallet Top-Up {safe_status} - {transaction_id} | {brand_name}"

        status_color = "#16a34a" if is_success else "#dc2626"
        card_bg = "#f0fdf4" if is_success else "#fef2f2"
        card_border = "#bbf7d0" if is_success else "#fecaca"
        card_title = "Total Credited Amount" if is_success else "Top-Up Payment Unsuccessful"
        card_sub = f"₹{float(net_credit or amount):,.2f}" if is_success else f"Attempted: ₹{float(amount):,.2f}"

        status_msg = (
            f"Your wallet top-up payment has been <strong>successfully processed</strong> and your main wallet has been credited."
            if is_success
            else f"Your wallet top-up payment attempt could not be completed.<br><span style='color: #dc2626;'>Reason: {failure_reason or 'Payment failed or declined at gateway.'}</span>"
        )

        credit_row = (
            f"<tr><td>Net Wallet Credit</td><td style='color: #16a34a;'>₹{float(net_credit or amount):,.2f}</td></tr>"
            if is_success
            else ""
        )
        fail_row = (
            f"<tr><td>Failure Note</td><td style='color: #dc2626;'>{failure_reason}</td></tr>"
            if failure_reason and not is_success
            else ""
        )

        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
          <meta charset="utf-8">
          <style>
            body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f8fafc; margin: 0; padding: 20px; color: #1e293b; }}
            .container {{ max-width: 580px; margin: 0 auto; background: #ffffff; border-radius: 16px; border: 1px solid #e2e8f0; overflow: hidden; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1); }}
            .header {{ background: {primary_color}; padding: 24px; text-align: center; color: #ffffff; }}
            .content {{ padding: 28px; }}
            .amount-card {{ background: {card_bg}; border: 1px solid {card_border}; border-radius: 12px; padding: 18px; text-align: center; margin: 20px 0; }}
            .table-details {{ width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 14px; }}
            .table-details td {{ padding: 10px 0; border-bottom: 1px solid #f1f5f9; }}
            .table-details td:last-child {{ text-align: right; font-weight: 600; color: #0f172a; }}
            .btn {{ display: block; text-align: center; background: {primary_color}; color: #ffffff !important; padding: 14px 24px; border-radius: 10px; font-weight: bold; text-decoration: none; margin: 24px 0 12px 0; }}
            .footer {{ background: #f8fafc; padding: 16px; text-align: center; font-size: 11px; color: #64748b; border-top: 1px solid #e2e8f0; }}
          </style>
        </head>
        <body>
          <div class="container">
            <div class="header">
              <h2 style="margin: 0; font-size: 20px; font-weight: 700;">{company_display}</h2>
              <p style="margin: 4px 0 0 0; font-size: 12px; opacity: 0.9;">Wallet Top-Up Notification</p>
            </div>
            <div class="content">
              <p style="font-size: 15px; margin-top: 0;">Hello <strong>{recipient_name}</strong>,</p>
              <p style="font-size: 14px; color: #475569;">{status_msg}</p>

              <div class="amount-card">
                <div style="font-size: 12px; font-weight: 600; color: {status_color}; text-transform: uppercase;">{card_title}</div>
                <div style="font-size: 28px; font-weight: 800; color: {status_color}; margin-top: 4px;">{card_sub}</div>
              </div>

              <table class="table-details">
                <tr><td>Transaction Ref ID (TID)</td><td style="font-family: monospace;">{transaction_id}</td></tr>
                <tr><td>Gross Payment</td><td>₹{float(amount):,.2f}</td></tr>
                {credit_row}
                <tr><td>Payment Date</td><td>{payment_date}</td></tr>
                <tr><td>Payment Mode</td><td>{payment_mode}</td></tr>
                <tr><td>Status</td><td style="color: {status_color}; font-weight: 700;">{safe_status}</td></tr>
                {fail_row}
              </table>

              <a href="{receipt_url}" class="btn" target="_blank">View Official Digital Receipt</a>
              <p style="text-align: center; font-size: 12px; color: #64748b; margin-top: 8px;">Receipt Link: <a href="{receipt_url}" style="color: {primary_color};">{receipt_url}</a></p>
            </div>
            <div class="footer">
              <p style="margin: 0;">Thank you for choosing {brand_name}.</p>
              <p style="margin: 4px 0 0 0;">This is an automated notification. Please do not reply to this email.</p>
            </div>
          </div>
        </body>
        </html>
        """

        plain_body = f"""
{brand_name} - Wallet Top-Up Notification
=========================================
Hello {recipient_name},

Transaction ID: {transaction_id}
Status: {safe_status}
Amount: INR {float(amount):,.2f}
Net Credit: INR {float(net_credit or amount):,.2f}
Date: {payment_date}
Payment Mode: {payment_mode}
{f"Reason: {failure_reason}" if failure_reason else ""}

View Official Digital Receipt: {receipt_url}

Thank you,
{company_display}
"""

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_email}>"
        msg["To"] = recipient_email
        msg.attach(MIMEText(plain_body, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        if not smtp_username or not smtp_password:
            logger.info(f"[EMAIL SERVICE SIMULATED] PayIn top-up email for {recipient_email} | Txn: {transaction_id} | Status: {safe_status} (No SMTP credentials)")
            return {"status": "SIMULATED", "delivered": False, "recipient": recipient_email, "detail": "SMTP credentials not configured."}

        try:
            with smtplib.SMTP(smtp_server, int(smtp_port), timeout=12.0) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_username, smtp_password)
                server.send_message(msg)
            logger.info(f"[EMAIL SERVICE SUCCESS] PayIn top-up email sent to {recipient_email} via Port {smtp_port}")
            return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email, "provider": "LOCAL_SMTP"}
        except Exception as ex587:
            logger.warning(f"[EMAIL SERVICE 587 FAILED] Attempting Port 465 SSL: {ex587}")
            try:
                with smtplib.SMTP_SSL(smtp_server, 465, timeout=12.0) as ssl_server:
                    ssl_server.ehlo()
                    ssl_server.login(smtp_username, smtp_password)
                    ssl_server.send_message(msg)
                logger.info(f"[EMAIL SERVICE SUCCESS] PayIn top-up email sent to {recipient_email} via Port 465 SSL")
                return {"status": "SUCCESS", "delivered": True, "recipient": recipient_email, "provider": "LOCAL_SMTP_SSL"}
            except Exception as ex465:
                logger.error(f"[EMAIL SERVICE ERROR] Failed to send PayIn top-up email to {recipient_email}: {ex465}")
                return {"status": "FAILED", "delivered": False, "detail": str(ex465)}

    async def send_payin_notification_email(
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
        company_context: Optional[Any] = None,
        failure_reason: Optional[str] = None
    ) -> Dict[str, Any]:
        """Async wrapper for dispatching PayIn notification email."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            self.send_payin_notification_email_sync,
            recipient_email,
            recipient_name,
            transaction_id,
            amount,
            net_credit,
            payment_mode,
            payment_date,
            status,
            receipt_token,
            company_context,
            failure_reason
        )

    def send_customer_registration_email_sync(
        self,
        recipient_email: str,
        customer_name: str,
        masked_mobile: str,
        customer_number: str,
        company_name: str = "Near4You",
        company_logo_url: str = "https://login.near4you.store/branding/logo.svg",
        support_email: str = "support@near4you.store",
        support_phone: str = "",
        primary_color: str = "#A20A3A",
    ) -> Dict[str, Any]:
        """Send non-blocking registration confirmation email from no-reply@sathus.in."""
        if not recipient_email or "@" not in recipient_email:
            return {"status": "SKIPPED", "delivered": False, "detail": "No valid recipient email."}

        smtp_server = self.smtp_server if self.smtp_server is not None else getattr(settings, "SMTP_SERVER", "smtp.gmail.com")
        smtp_port = self.smtp_port if self.smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        smtp_username = self.smtp_username if self.smtp_username is not None else getattr(settings, "SMTP_USERNAME", "")
        smtp_password = (self.smtp_password if self.smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")).strip()
        sender_email = "no-reply@sathus.in"
        brand_label = company_name or "Near4You"

        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"Welcome to {brand_label} – Customer Registration Successful"
        msg["From"] = f"{brand_label} <{sender_email}>"
        msg["To"] = recipient_email

        support_line = f"{support_email}" + (f" | {support_phone}" if support_phone else "")
        plain_text = (
            f"Welcome to {brand_label}!\n\n"
            f"Dear {customer_name},\n\n"
            f"Your customer registration is complete.\n"
            f"Customer ID: {customer_number}\n"
            f"Registered Mobile: {masked_mobile}\n"
            f"Registered Email: {recipient_email}\n\n"
            f"Support: {support_line}\n"
        )
        html_body = f"""
        <html><body style="font-family: 'Plus Jakarta Sans', Arial, sans-serif; background:#FAF8F9; padding:24px; color:#292329;">
          <div style="max-width:560px; margin:0 auto; background:#FFFFFF; border:1px solid #E8E2E5; border-radius:14px; overflow:hidden;">
            <div style="background:{primary_color}; padding:20px 24px; color:#FFFFFF; display:flex; align-items:center;">
              <img src="{company_logo_url}" alt="{brand_label}" style="height:32px; margin-right:12px; background:#FFFFFF; border-radius:6px; padding:3px;" />
              <div>
                <div style="font-size:18px; font-weight:800;">{brand_label}</div>
                <div style="font-size:12px; opacity:0.9;">Customer Registration Confirmation</div>
              </div>
            </div>
            <div style="padding:24px;">
              <p style="margin:0 0 12px; font-size:15px;">Dear <strong>{customer_name}</strong>,</p>
              <p style="margin:0 0 18px; font-size:14px; color:#475569;">Your customer profile has been verified and registered successfully.</p>
              <table style="width:100%; border-collapse:collapse; font-size:13px; background:#FAF8F9; border:1px solid #E8E2E5; border-radius:8px;">
                <tr><td style="padding:10px 14px; color:#64748B;">Customer Reference</td><td style="padding:10px 14px; font-weight:700;">{customer_number}</td></tr>
                <tr><td style="padding:10px 14px; color:#64748B;">Verified Name</td><td style="padding:10px 14px; font-weight:700;">{customer_name}</td></tr>
                <tr><td style="padding:10px 14px; color:#64748B;">Mobile Number</td><td style="padding:10px 14px; font-weight:700;">{masked_mobile}</td></tr>
                <tr><td style="padding:10px 14px; color:#64748B;">Email Address</td><td style="padding:10px 14px; font-weight:700;">{recipient_email}</td></tr>
              </table>
              <p style="margin:20px 0 0; font-size:12px; color:#64748B;">Need help? Contact {support_line}</p>
            </div>
          </div>
        </body></html>
        """
        msg.attach(MIMEText(plain_text, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        if not smtp_username or not smtp_password:
            logger.info(f"[EMAIL SIMULATED] Registration confirmation for {customer_number} ({recipient_email})")
            return {"status": "SIMULATED", "delivered": False, "recipient": recipient_email}

        try:
            with smtplib.SMTP(smtp_server, int(smtp_port), timeout=10.0) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(smtp_username, smtp_password)
                server.send_message(msg)
            return {"status": "SENT", "delivered": True, "recipient": recipient_email, "provider": "SMTP_587"}
        except Exception as ex587:
            try:
                with smtplib.SMTP_SSL(smtp_server, 465, timeout=10.0) as ssl_server:
                    ssl_server.ehlo()
                    ssl_server.login(smtp_username, smtp_password)
                    ssl_server.send_message(msg)
                return {"status": "SENT", "delivered": True, "recipient": recipient_email, "provider": "SMTP_465"}
            except Exception as ex465:
                logger.warning(f"[REGISTRATION EMAIL FAILED] {customer_number}: {ex587} / {ex465}")
                return {"status": "FAILED", "delivered": False, "detail": str(ex465)}

    async def send_customer_registration_email(self, **kwargs) -> Dict[str, Any]:
        """Async wrapper for registration confirmation email."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: self.send_customer_registration_email_sync(**kwargs))

    def send_login_notification_email_sync(
        self,
        *,
        recipient_email: str,
        subject: str,
        html_body: str,
        plain_text: str,
        company_context: Optional[Any] = None,
        max_attempts: int = 2,
    ) -> Dict[str, Any]:
        """Synchronously sends retailer login security notification email with retry and SSL fallback."""
        if not recipient_email or "@" not in recipient_email:
            return {"status": "SKIPPED", "delivered": False, "reason": "Invalid recipient email address."}

        smtp_server = self.smtp_server if self.smtp_server is not None else getattr(settings, "SMTP_SERVER", "smtp.gmail.com")
        smtp_port = self.smtp_port if self.smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        smtp_username = self.smtp_username if self.smtp_username is not None else getattr(settings, "SMTP_USERNAME", "")
        smtp_password = self.smtp_password if self.smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")
        from_email = self.from_email if self.from_email is not None else (getattr(settings, "SMTP_FROM_EMAIL", "") or smtp_username)
        from_name = self.from_name if self.from_name is not None else getattr(settings, "SMTP_FROM_NAME", "FinTech Platform")

        if smtp_password:
            smtp_password = smtp_password.strip()

        if not smtp_username or not smtp_password:
            logger.info(f"[EMAIL SERVICE SIMULATED] Login alert '{subject}' for {recipient_email} (No SMTP credentials configured)")
            return {
                "status": "SIMULATED",
                "delivered": False,
                "recipient": recipient_email,
                "subject": subject,
                "provider": "SIMULATED",
            }

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_email or smtp_username}>"
        msg["To"] = recipient_email
        msg.attach(MIMEText(plain_text, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        last_error: Optional[str] = None
        for attempt in range(1, max(1, max_attempts) + 1):
            try:
                with smtplib.SMTP(smtp_server, int(smtp_port), timeout=12.0) as server:
                    server.ehlo()
                    server.starttls()
                    server.ehlo()
                    server.login(smtp_username, smtp_password)
                    server.send_message(msg)
                logger.info(f"[EMAIL SERVICE SUCCESS] Login alert sent to {recipient_email} via Port {smtp_port}")
                return {
                    "status": "SENT",
                    "delivered": True,
                    "recipient": recipient_email,
                    "subject": subject,
                    "provider": f"SMTP_{smtp_port}",
                }
            except Exception as ex587:
                logger.warning(f"[LOGIN EMAIL ATTEMPT {attempt}] Port {smtp_port} failed for {recipient_email}: {ex587}")
                try:
                    with smtplib.SMTP_SSL(smtp_server, 465, timeout=12.0) as ssl_server:
                        ssl_server.ehlo()
                        ssl_server.login(smtp_username, smtp_password)
                        ssl_server.send_message(msg)
                    logger.info(f"[EMAIL SERVICE SUCCESS] Login alert sent to {recipient_email} via Port 465 SSL")
                    return {
                        "status": "SENT",
                        "delivered": True,
                        "recipient": recipient_email,
                        "subject": subject,
                        "provider": "SMTP_465",
                    }
                except Exception as ex465:
                    last_error = f"{ex587} / {ex465}"
                    logger.error(f"[LOGIN EMAIL ATTEMPT {attempt}] Failed for {recipient_email}: {last_error}")
                    if attempt < max_attempts:
                        time.sleep(0.5 * attempt)

        return {
            "status": "FAILED",
            "delivered": False,
            "recipient": recipient_email,
            "subject": subject,
            "detail": last_error or "SMTP delivery failed",
        }

    async def send_login_notification_email(
        self,
        *,
        recipient_email: str,
        subject: str,
        html_body: str,
        plain_text: str,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Async wrapper for retailer login security notification email."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.send_login_notification_email_sync(
                recipient_email=recipient_email,
                subject=subject,
                html_body=html_body,
                plain_text=plain_text,
                company_context=company_context,
            ),
        )


email_service = EmailService()

