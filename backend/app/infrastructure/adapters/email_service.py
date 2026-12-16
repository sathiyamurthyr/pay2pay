"""
Sathus Technology Enterprise Email Dispatcher Service
===================================================
Centralized, domain-authenticated email dispatcher for Sathus Technology across
Retailer, Admin, Payment, Security, and Notification workflows.

Strict Infrastructure & Branding Policy:
- Official Sender: Sathus Technology <noreply@sathus.in>
- Explicit From, Sender, Reply-To, Return-Path, and Message-ID headers
- Verified TLS/SSL transport on domain SMTP (mail.sathus.in) — NEVER Gmail SMTP or Gmail senders
- Reusable table-based responsive Sathus branding (#A20A3A Burgundy, #FF9933 Orange, #FFFFFF bg)
- Inline official repo logo (CID embedding) + readable plain-text alternative on every email
- Controlled exponential backoff retry, permanent bounce classification, idempotency deduplication,
  delivery status ledger, and zero logging of SMTP passwords, OTPs, or reset tokens.
"""

from __future__ import annotations

import asyncio
import base64
from collections import deque
import hashlib
import html
import logging
import re
import smtplib
import ssl
import threading
import time
from datetime import datetime, timezone
from email.mime.application import MIMEApplication
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Deque, Dict, Iterable, List, Optional, Tuple

from app.core.config import settings
from app.infrastructure.adapters.global_notification_platform_client import (
    global_notification_platform_client,
)
from app.infrastructure.adapters.sathus_email_template import (
    OFFICIAL_CID_LOGO,
    OFFICIAL_SENDER_EMAIL,
    OFFICIAL_SENDER_NAME,
    enforce_non_gmail_transport,
    get_sathus_logo_bytes,
    is_gmail_address_or_host,
    render_sathus_email,
)

logger = logging.getLogger("email_service")

_EMAIL_REGEX = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")


def _mask_email(addr: Optional[str]) -> str:
    """Masks recipient email before logging to protect PII while aiding operational debugging."""
    raw = (addr or "").strip()
    if "@" not in raw:
        return "***"
    local, domain = raw.split("@", 1)
    if len(local) <= 2:
        masked_local = local[:1] + "***"
    else:
        masked_local = local[:2] + "***" + local[-1:]
    return f"{masked_local}@{domain}"


def _is_valid_email(addr: Optional[str]) -> bool:
    raw = (addr or "").strip()
    if not raw or len(raw) > 254 or any(c in raw for c in ("\r", "\n", "\x00")):
        return False
    return bool(_EMAIL_REGEX.match(raw))


class EmailService:
    """Centralized, domain-authenticated Sathus Technology Email Dispatcher."""

    # Class-level bounded delivery telemetry & idempotency dedup store (safe for concurrent workers)
    _state_lock = threading.Lock()
    _idempotency_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
    _delivery_log: Deque[Dict[str, Any]] = deque(maxlen=500)
    _metrics: Dict[str, int] = {
        "sent": 0,
        "simulated": 0,
        "bounced": 0,
        "failed": 0,
        "blocked_gmail": 0,
        "deduplicated": 0,
        "invalid_recipient": 0,
    }

    def __init__(
        self,
        smtp_server: Optional[str] = None,
        smtp_port: Optional[int] = None,
        smtp_username: Optional[str] = None,
        smtp_password: Optional[str] = None,
        from_email: Optional[str] = None,
        from_name: Optional[str] = None,
        reply_to: Optional[str] = None,
    ):
        self.smtp_server = smtp_server if smtp_server is not None else getattr(settings, "SMTP_SERVER", "mail.sathus.in")
        self.smtp_port = smtp_port if smtp_port is not None else getattr(settings, "SMTP_PORT", 587)
        self.smtp_username = smtp_username if smtp_username is not None else getattr(settings, "SMTP_USERNAME", OFFICIAL_SENDER_EMAIL)
        self.smtp_password = smtp_password if smtp_password is not None else getattr(settings, "SMTP_PASSWORD", "")
        self.from_email = from_email if from_email is not None else getattr(settings, "SMTP_FROM_EMAIL", OFFICIAL_SENDER_EMAIL)
        self.from_name = from_name if from_name is not None else getattr(settings, "SMTP_FROM_NAME", OFFICIAL_SENDER_NAME)
        self.reply_to = reply_to

    # ── Configuration & Company Support Resolution ────────────────────────────
    def _resolve_support_meta(self, company_context: Optional[Any] = None) -> Dict[str, str]:
        """
        Resolves verified support metadata without ever inventing an unverified mailbox
        or exposing a Gmail address.
        """
        from app.core.company_resolver import get_company_preset

        preset = None
        if company_context is not None:
            comp_str = str(company_context).strip()
            if comp_str.isdigit():
                preset = get_company_preset(int(comp_str))
            else:
                upper = comp_str.upper()
                for cid in (47, 1, 2):
                    cand = get_company_preset(cid)
                    if not cand:
                        continue
                    code = str(cand.get("company_code", "")).upper()
                    name = str(cand.get("display_name", "")).upper()
                    site = str(cand.get("website", "")).lower()
                    if (code and code in upper) or (name and name in upper) or (
                        site and site.replace("https://", "").replace("http://", "").split("/")[0] in comp_str.lower()
                    ):
                        preset = cand
                        break

        if not preset:
            default_cid = getattr(settings, "DEFAULT_COMPANY_ID", 47)
            preset = get_company_preset(default_cid) or get_company_preset(1) or {}

        support_email = (self.reply_to or "").strip()
        if not support_email or is_gmail_address_or_host(support_email):
            cand_support = (preset.get("support_email") or "").strip()
            if cand_support and _is_valid_email(cand_support) and not is_gmail_address_or_host(cand_support):
                support_email = cand_support
            else:
                cfg_support = (getattr(settings, "SUPPORT_EMAIL", "") or "").strip()
                if cfg_support and _is_valid_email(cfg_support) and not is_gmail_address_or_host(cfg_support):
                    support_email = cfg_support
                else:
                    support_email = ""

        support_phone = (preset.get("support_phone") or getattr(settings, "SUPPORT_PHONE", "") or "").strip()
        legal_name = (
            getattr(settings, "COMPANY_NAME", "Sathus Technology Private Limited")
            or "Sathus Technology Private Limited"
        ).strip()
        website = (preset.get("website") or "").strip()
        return {
            "support_email": support_email,
            "support_phone": support_phone,
            "legal_name": legal_name,
            "website": website,
            "portal_brand": (preset.get("display_name") or OFFICIAL_SENDER_NAME).strip(),
        }

    def _resolve_transport_config(self) -> Tuple[Dict[str, Any], Optional[str]]:
        """
        Resolves runtime SMTP settings and enforces the mandatory Sathus non-Gmail policy.
        Returns (config_dict, policy_error_if_blocked).
        """
        smtp_server = (
            self.smtp_server
            if self.smtp_server is not None
            else getattr(settings, "SMTP_SERVER", "mail.sathus.in")
        ) or "mail.sathus.in"
        smtp_port = int(
            (self.smtp_port if self.smtp_port is not None else getattr(settings, "SMTP_PORT", 587)) or 587
        )
        smtp_username = (
            self.smtp_username
            if self.smtp_username is not None
            else getattr(settings, "SMTP_USERNAME", OFFICIAL_SENDER_EMAIL)
        )
        if smtp_username is None:
            smtp_username = OFFICIAL_SENDER_EMAIL
        smtp_password = (
            self.smtp_password
            if self.smtp_password is not None
            else getattr(settings, "SMTP_PASSWORD", "")
        ) or ""
        smtp_password = smtp_password.strip()

        raw_from_email = (
            self.from_email
            if self.from_email is not None
            else getattr(settings, "SMTP_FROM_EMAIL", OFFICIAL_SENDER_EMAIL)
        ) or OFFICIAL_SENDER_EMAIL

        # Enforce zero-Gmail transport & sender policy BEFORE normalizing display sender
        ok, violation = enforce_non_gmail_transport(
            smtp_server=str(smtp_server),
            from_email=str(raw_from_email),
            smtp_username=str(smtp_username),
        )
        if not ok:
            return {}, violation

        # Mandatory Official Sender Identity across all outgoing application emails
        return (
            {
                "smtp_server": str(smtp_server).strip(),
                "smtp_port": smtp_port,
                "smtp_username": str(smtp_username).strip(),
                "smtp_password": smtp_password,
                "from_email": OFFICIAL_SENDER_EMAIL,
                "from_name": OFFICIAL_SENDER_NAME,
            },
            None,
        )

    @classmethod
    def _record_delivery(
        cls,
        *,
        status: str,
        category: str,
        recipient_email: str,
        provider: str = "",
        detail: str = "",
        idempotency_key: Optional[str] = None,
    ) -> None:
        with cls._state_lock:
            stat_key = {
                "SUCCESS": "sent",
                "SENT": "sent",
                "SIMULATED": "simulated",
                "BOUNCED": "bounced",
                "FAILED": "failed",
                "BLOCKED": "blocked_gmail",
                "DEDUPLICATED": "deduplicated",
                "INVALID_RECIPIENT": "invalid_recipient",
            }.get(status.upper(), "failed")
            cls._metrics[stat_key] = cls._metrics.get(stat_key, 0) + 1
            cls._delivery_log.append(
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "status": status.upper(),
                    "category": category,
                    "recipient_masked": _mask_email(recipient_email),
                    "provider": provider,
                    "detail": detail[:240] if detail else "",
                    "idempotency_key": idempotency_key or "",
                }
            )

    @classmethod
    def get_delivery_metrics(cls) -> Dict[str, Any]:
        """Returns email queue/delivery health metrics without exposing sensitive PII or tokens."""
        with cls._state_lock:
            return {
                "sender": formataddr((OFFICIAL_SENDER_NAME, OFFICIAL_SENDER_EMAIL)),
                "metrics": dict(cls._metrics),
                "recent_events": list(cls._delivery_log)[-25:],
            }

    @classmethod
    def _check_idempotency(cls, idempotency_key: Optional[str], ttl_seconds: int = 300) -> Optional[Dict[str, Any]]:
        if not idempotency_key:
            return None
        now = time.monotonic()
        with cls._state_lock:
            # Prune expired keys opportunistically
            expired = [k for k, (ts, _) in cls._idempotency_cache.items() if now - ts > ttl_seconds]
            for k in expired:
                cls._idempotency_cache.pop(k, None)
            cached = cls._idempotency_cache.get(idempotency_key)
            if cached:
                res = dict(cached[1])
                res["deduplicated"] = True
                return res
        return None

    @classmethod
    def _store_idempotency(cls, idempotency_key: Optional[str], result: Dict[str, Any]) -> None:
        if not idempotency_key:
            return
        if result.get("status") in ("SUCCESS", "SENT"):
            with cls._state_lock:
                cls._idempotency_cache[idempotency_key] = (time.monotonic(), dict(result))

    def _try_platform_event_sync(
        self,
        *,
        event_type: str,
        event_category: str,
        recipient_email: str,
        data: Dict[str, Any],
        recipient_name: Optional[str] = None,
        title: Optional[str] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
        idempotency_key: Optional[str] = None,
        timeout: float = 10.0,
    ) -> Optional[Dict[str, Any]]:
        """Attempts dispatch via Sathus Shared Notification Platform when API key & flag are enabled."""
        _, violation = self._resolve_transport_config()
        if violation:
            return None
        notif_url = getattr(settings, "NOTIFICATION_PLATFORM_URL", "http://127.0.0.1:8150")
        notif_key = getattr(settings, "NOTIFICATION_PLATFORM_API_KEY", "")
        notif_enabled = getattr(settings, "NOTIFICATION_PLATFORM_ENABLED", True)
        if not (notif_enabled and notif_key):
            return None
        try:
            from sathus_notification.client import SathusNotificationClient

            client = SathusNotificationClient(api_key=notif_key, base_url=notif_url)
            kwargs: Dict[str, Any] = {
                "event_type": event_type,
                "event_category": event_category,
                "recipient_email": recipient_email,
                "data": data,
                "timeout": timeout,
            }
            if recipient_name is not None:
                kwargs["recipient_name"] = recipient_name
            if title is not None:
                kwargs["title"] = title
            if attachments is not None:
                kwargs["attachments"] = attachments
            if idempotency_key is not None:
                kwargs["idempotency_key"] = idempotency_key
            res = client.send_event(**kwargs)
            logger.info(
                "[SATHUS NOTIFICATION PLATFORM] event=%s dispatched to %s (id=%s)",
                event_type,
                _mask_email(recipient_email),
                res.get("notification_id"),
            )
            return {
                "status": "SUCCESS",
                "delivered": True,
                "recipient": recipient_email,
                "sender": OFFICIAL_SENDER_EMAIL,
                "notification_id": res.get("notification_id"),
                "platform": "sathus_notification_platform",
            }
        except Exception as exc:
            logger.warning(
                "[SATHUS NOTIFICATION PLATFORM] event=%s failed (%s). Falling back to direct SMTP.",
                event_type,
                str(exc)[:140],
            )
            return None

    # ── MIME Builder & Reliable SMTP Transmission Engine ──────────────────────
    def _build_mime_message(
        self,
        *,
        recipient_email: str,
        subject: str,
        html_body: str,
        plain_text: str,
        reply_to: str = "",
        attachments: Optional[List[Dict[str, Any]]] = None,
    ) -> MIMEMultipart:
        logo_bytes = get_sathus_logo_bytes()
        use_attachments = bool(attachments)

        alt_part = MIMEMultipart("alternative")
        alt_part.attach(MIMEText(plain_text or "", "plain", "utf-8"))
        alt_part.attach(MIMEText(html_body, "html", "utf-8"))

        related_part = MIMEMultipart("related")
        related_part.attach(alt_part)
        if logo_bytes and f"cid:{OFFICIAL_CID_LOGO}" in html_body:
            img = MIMEImage(logo_bytes, _subtype="png")
            img.add_header("Content-ID", f"<{OFFICIAL_CID_LOGO}>")
            img.add_header("Content-Disposition", "inline", filename="sathus-technology-logo.png")
            related_part.attach(img)

        if use_attachments:
            root = MIMEMultipart("mixed")
            root.attach(related_part)
            for att in attachments or []:
                content = att.get("bytes")
                if not content:
                    continue
                part = MIMEApplication(content, _subtype=att.get("subtype", "pdf"))
                fname = att.get("filename", "attachment.pdf")
                part.add_header("Content-Disposition", "attachment", filename=fname)
                root.attach(part)
        else:
            root = related_part

        sender_header = formataddr((OFFICIAL_SENDER_NAME, OFFICIAL_SENDER_EMAIL))
        root["Subject"] = subject.replace("\r", " ").replace("\n", " ").strip()
        root["From"] = sender_header
        root["Sender"] = sender_header
        root["To"] = recipient_email.strip()
        if reply_to and _is_valid_email(reply_to) and not is_gmail_address_or_host(reply_to):
            root["Reply-To"] = reply_to.strip()
        root["Return-Path"] = f"<{OFFICIAL_SENDER_EMAIL}>"
        root["Date"] = formatdate(localtime=True)
        root["Message-ID"] = make_msgid(domain="sathus.in")
        root["X-Auto-Response-Suppress"] = "OOF, AutoReply"
        return root

    def _send_smtp_once(
        self,
        *,
        cfg: Dict[str, Any],
        msg: MIMEMultipart,
        recipient_email: str,
        use_ssl_465: bool = False,
    ) -> None:
        tls_ctx = ssl.create_default_context()
        if use_ssl_465:
            with smtplib.SMTP_SSL(cfg["smtp_server"], 465, timeout=12.0, context=tls_ctx) as ssl_server:
                ssl_server.ehlo()
                ssl_server.login(cfg["smtp_username"], cfg["smtp_password"])
                ssl_server.send_message(
                    msg,
                    from_addr=OFFICIAL_SENDER_EMAIL,
                    to_addrs=[recipient_email.strip()],
                )
        else:
            with smtplib.SMTP(cfg["smtp_server"], cfg["smtp_port"], timeout=12.0) as server:
                server.ehlo()
                server.starttls(context=tls_ctx)
                server.ehlo()
                server.login(cfg["smtp_username"], cfg["smtp_password"])
                server.send_message(
                    msg,
                    from_addr=OFFICIAL_SENDER_EMAIL,
                    to_addrs=[recipient_email.strip()],
                )

    def _dispatch_smtp_sync(
        self,
        *,
        recipient_email: str,
        subject: str,
        html_body: str,
        plain_text: str,
        category: str,
        company_context: Optional[Any] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
        max_attempts: int = 3,
        idempotency_key: Optional[str] = None,
        success_status: str = "SUCCESS",
        extra_return: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Unified non-Gmail SMTP dispatcher with validation, dedup, bounce handling, and backoff retry."""
        if not _is_valid_email(recipient_email):
            self._record_delivery(
                status="INVALID_RECIPIENT",
                category=category,
                recipient_email=recipient_email,
                detail="Malformed or invalid recipient email address.",
                idempotency_key=idempotency_key,
            )
            return {
                "status": "ERROR",
                "delivered": False,
                "message": "Invalid recipient email address.",
                "detail": "Invalid recipient email address.",
            }

        dup = self._check_idempotency(idempotency_key)
        if dup is not None:
            self._record_delivery(
                status="DEDUPLICATED",
                category=category,
                recipient_email=recipient_email,
                provider=dup.get("provider", ""),
                idempotency_key=idempotency_key,
            )
            return dup

        cfg, policy_violation = self._resolve_transport_config()
        if policy_violation:
            logger.error("[EMAIL POLICY BLOCKED] category=%s recipient=%s reason=%s", category, _mask_email(recipient_email), policy_violation)
            self._record_delivery(
                status="BLOCKED",
                category=category,
                recipient_email=recipient_email,
                detail=policy_violation,
                idempotency_key=idempotency_key,
            )
            return {
                "status": "BLOCKED",
                "delivered": False,
                "error_code": "GMAIL_POLICY_VIOLATION",
                "message": policy_violation,
                "detail": policy_violation,
            }

        if not cfg["smtp_username"] or not cfg["smtp_password"]:
            logger.info(
                "[EMAIL SERVICE SIMULATED] category=%s recipient=%s sender=%s (SMTP credentials not configured)",
                category,
                _mask_email(recipient_email),
                OFFICIAL_SENDER_EMAIL,
            )
            self._record_delivery(
                status="SIMULATED",
                category=category,
                recipient_email=recipient_email,
                provider="SIMULATED",
                idempotency_key=idempotency_key,
            )
            res: Dict[str, Any] = {
                "status": "SIMULATED",
                "delivered": False,
                "recipient": recipient_email,
                "sender": OFFICIAL_SENDER_EMAIL,
                "provider": "SIMULATED",
                "message": "SMTP credentials not configured.",
            }
            if extra_return:
                res.update(extra_return)
            return res

        support = self._resolve_support_meta(company_context)
        msg = self._build_mime_message(
            recipient_email=recipient_email,
            subject=subject,
            html_body=html_body,
            plain_text=plain_text,
            reply_to=support["support_email"],
            attachments=attachments,
        )

        last_error: Optional[str] = None
        attempts = max(1, min(int(max_attempts), 4))
        for attempt in range(1, attempts + 1):
            try:
                self._send_smtp_once(cfg=cfg, msg=msg, recipient_email=recipient_email, use_ssl_465=False)
                provider_tag = f"SMTP_{cfg['smtp_port']}"
                logger.info(
                    "[EMAIL DISPATCHED] category=%s recipient=%s sender=%s via=%s",
                    category,
                    _mask_email(recipient_email),
                    OFFICIAL_SENDER_EMAIL,
                    provider_tag,
                )
                self._record_delivery(
                    status=success_status,
                    category=category,
                    recipient_email=recipient_email,
                    provider=provider_tag,
                    idempotency_key=idempotency_key,
                )
                res = {
                    "status": success_status,
                    "delivered": True,
                    "recipient": recipient_email,
                    "sender": OFFICIAL_SENDER_EMAIL,
                    "reply_to": support["support_email"] or OFFICIAL_SENDER_EMAIL,
                    "subject": subject,
                    "provider": provider_tag,
                }
                if extra_return:
                    res.update(extra_return)
                self._store_idempotency(idempotency_key, res)
                return res
            except smtplib.SMTPRecipientsRefused as bounce_exc:
                err_txt = f"Permanent recipient bounce: {bounce_exc}"
                logger.warning("[EMAIL BOUNCED] category=%s recipient=%s err=%s", category, _mask_email(recipient_email), err_txt)
                self._record_delivery(
                    status="BOUNCED",
                    category=category,
                    recipient_email=recipient_email,
                    provider=f"SMTP_{cfg['smtp_port']}",
                    detail=err_txt,
                    idempotency_key=idempotency_key,
                )
                return {
                    "status": "BOUNCED",
                    "delivered": False,
                    "bounced": True,
                    "recipient": recipient_email,
                    "detail": err_txt,
                }
            except smtplib.SMTPResponseException as smtp_exc:
                if 500 <= int(getattr(smtp_exc, "smtp_code", 0) or 0) < 600:
                    err_txt = f"Permanent SMTP {smtp_exc.smtp_code}: {smtp_exc.smtp_error}"
                    logger.warning("[EMAIL REJECTED 5XX] category=%s recipient=%s code=%s", category, _mask_email(recipient_email), smtp_exc.smtp_code)
                    self._record_delivery(
                        status="BOUNCED",
                        category=category,
                        recipient_email=recipient_email,
                        provider=f"SMTP_{cfg['smtp_port']}",
                        detail=err_txt,
                        idempotency_key=idempotency_key,
                    )
                    return {
                        "status": "BOUNCED",
                        "delivered": False,
                        "bounced": True,
                        "recipient": recipient_email,
                        "detail": err_txt,
                    }
                ex_primary: Exception = smtp_exc
            except Exception as ex587:
                ex_primary = ex587

            # Try Port 465 SSL fallback on same mail host when STARTTLS fails
            try:
                self._send_smtp_once(cfg=cfg, msg=msg, recipient_email=recipient_email, use_ssl_465=True)
                logger.info(
                    "[EMAIL DISPATCHED] category=%s recipient=%s sender=%s via=SMTP_465",
                    category,
                    _mask_email(recipient_email),
                    OFFICIAL_SENDER_EMAIL,
                )
                self._record_delivery(
                    status=success_status,
                    category=category,
                    recipient_email=recipient_email,
                    provider="SMTP_465",
                    idempotency_key=idempotency_key,
                )
                res = {
                    "status": success_status,
                    "delivered": True,
                    "recipient": recipient_email,
                    "sender": OFFICIAL_SENDER_EMAIL,
                    "reply_to": support["support_email"] or OFFICIAL_SENDER_EMAIL,
                    "subject": subject,
                    "provider": "SMTP_465",
                }
                if extra_return:
                    res.update(extra_return)
                self._store_idempotency(idempotency_key, res)
                return res
            except smtplib.SMTPRecipientsRefused as bounce_exc:
                err_txt = f"Permanent recipient bounce (465): {bounce_exc}"
                logger.warning("[EMAIL BOUNCED] category=%s recipient=%s", category, _mask_email(recipient_email))
                self._record_delivery(
                    status="BOUNCED",
                    category=category,
                    recipient_email=recipient_email,
                    provider="SMTP_465",
                    detail=err_txt,
                    idempotency_key=idempotency_key,
                )
                return {
                    "status": "BOUNCED",
                    "delivered": False,
                    "bounced": True,
                    "recipient": recipient_email,
                    "detail": err_txt,
                }
            except Exception as ex465:
                last_error = f"{ex_primary} / {ex465}"
                logger.warning(
                    "[EMAIL RETRY] attempt=%d/%d category=%s recipient=%s err=%s",
                    attempt,
                    attempts,
                    category,
                    _mask_email(recipient_email),
                    last_error[:180],
                )
                if attempt < attempts:
                    time.sleep(0.4 * (2 ** (attempt - 1)))

        logger.error(
            "[EMAIL FAILED] category=%s recipient=%s err=%s",
            category,
            _mask_email(recipient_email),
            (last_error or "Unknown SMTP failure")[:200],
        )
        self._record_delivery(
            status="FAILED",
            category=category,
            recipient_email=recipient_email,
            provider=f"SMTP_{cfg['smtp_port']}",
            detail=last_error or "SMTP delivery failed",
            idempotency_key=idempotency_key,
        )
        return {
            "status": "FAILED",
            "delivered": False,
            "recipient": recipient_email,
            "detail": last_error or "SMTP delivery failed",
        }

    # ── 1. OTP Verification Emails ────────────────────────────────────────────
    def _build_otp_content(
        self,
        otp_code: str,
        recipient_email: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, str]:
        support = self._resolve_support_meta(company_context or recipient_email)
        return render_sathus_email(
            title="Email Verification Code",
            category="VERIFICATION",
            greeting_name=recipient_name or "Valued Partner",
            intro_html=(
                f"Use the one-time verification code below to verify your email address "
                f"<strong>{html.escape(recipient_email)}</strong> on your Sathus Technology portal."
            ),
            intro_text=f"Use the one-time verification code below to verify {recipient_email} on your Sathus Technology portal.",
            highlight_label="One-Time Password (OTP)",
            highlight_value=str(otp_code),
            highlight_subtext="Valid for 10 minutes • Single use only",
            highlight_tone="warning",
            rows=[
                ("Account Email", recipient_email),
                ("Portal", support["portal_brand"]),
                ("Validity", "10 Minutes"),
            ],
            security_note_html=(
                "<strong>Security Reminder:</strong> Sathus Technology personnel will never ask for your OTP, "
                "password, or MPIN over phone, WhatsApp, or email. Never share this code with anyone."
            ),
            security_note_text="Sathus Technology staff will never ask for your OTP, password, or MPIN. Never share this code.",
            support_email=support["support_email"],
            support_phone=support["support_phone"],
            company_legal_name=support["legal_name"],
        )

    def _build_otp_html(
        self,
        otp_code: str,
        recipient_email: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> str:
        return self._build_otp_content(
            otp_code=otp_code,
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            company_context=company_context,
        )["html_body"]

    def send_otp_sync(
        self,
        recipient_email: str,
        otp_code: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Dispatches Email OTP via verified domain SMTP without exposing OTP in logs."""
        if not _is_valid_email(recipient_email):
            return {"status": "ERROR", "delivered": False, "message": "Invalid recipient email address."}

        plat = self._try_platform_event_sync(
            event_type="AUTH_OTP",
            event_category="AUTH",
            recipient_email=recipient_email,
            data={"otp_code": otp_code, "expiry_minutes": 10},
            idempotency_key=f"otp_{recipient_email}_{hashlib.sha256(str(otp_code).encode('utf-8')).hexdigest()[:12]}",
        )
        if plat is not None:
            return plat

        rendered = self._build_otp_content(
            otp_code=otp_code,
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            company_context=company_context,
        )
        # Never embed OTP in idempotency key or logs beyond safe transport
        otp_digest = hashlib.sha256(f"{recipient_email}:{otp_code}".encode("utf-8")).hexdigest()[:16]
        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject="Your Sathus Technology Verification Code",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category="AUTH_OTP",
            company_context=company_context or recipient_email,
            idempotency_key=f"otp_{otp_digest}",
            extra_return={"otp_code": otp_code},
        )

    async def send_otp(
        self,
        recipient_email: str,
        otp_code: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Async dispatch for Email OTP (Notification Platform when reachable, non-blocking SMTP fallback)."""
        if getattr(global_notification_platform_client, "enabled", True):
            try:
                res = await global_notification_platform_client.send_auth_otp_email(
                    recipient_email=recipient_email,
                    recipient_name=recipient_name or "Valued Partner",
                    otp_code=otp_code,
                    company_context=company_context or recipient_email,
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    return res
            except Exception as ex:
                logger.warning("[EMAIL SERVICE] Notification Platform OTP failed (%s). Using direct domain SMTP.", str(ex)[:120])

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.send_otp_sync(
                recipient_email,
                otp_code,
                recipient_name=recipient_name,
                company_context=company_context,
            ),
        )

    # ── 2. Password Reset Emails ──────────────────────────────────────────────
    def _build_password_reset_content(
        self,
        recipient_email: str,
        reset_link: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, str]:
        support = self._resolve_support_meta(company_context or recipient_email)
        return render_sathus_email(
            title="Reset Your Account Password",
            category="SECURITY",
            greeting_name=recipient_name or "Valued Partner",
            intro_html=(
                f"We received a password reset request for your Sathus Technology account "
                f"(<strong>{html.escape(recipient_email)}</strong>). Click the button below to choose a new password."
            ),
            intro_text=f"We received a password reset request for {recipient_email}. Use the secure link below to set a new password.",
            rows=[
                ("Account Email", recipient_email),
                ("Portal", support["portal_brand"]),
                ("Link Validity", "30 Minutes (Single Use)"),
            ],
            action_label="Reset Password Securely",
            action_url=reset_link,
            security_note_html=(
                "<strong>Did not request this reset?</strong> Your password has not been changed. "
                "You can safely ignore this email and immediately contact support if you suspect unauthorized activity."
            ),
            security_note_text="If you did not request a password reset, ignore this message or contact support.",
            support_email=support["support_email"],
            support_phone=support["support_phone"],
            company_legal_name=support["legal_name"],
        )

    def send_password_reset_email_sync(
        self,
        recipient_email: str,
        reset_link: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Dispatch Enterprise Password Reset email with 30-min secure link (never logs token)."""
        if not _is_valid_email(recipient_email):
            return {"status": "ERROR", "delivered": False, "message": "Invalid recipient email address."}

        plat = self._try_platform_event_sync(
            event_type="PASSWORD_RESET",
            event_category="AUTH",
            recipient_email=recipient_email,
            data={"reset_link": reset_link},
        )
        if plat is not None:
            return plat

        rendered = self._build_password_reset_content(
            recipient_email=recipient_email,
            reset_link=reset_link,
            recipient_name=recipient_name,
            company_context=company_context,
        )
        link_digest = hashlib.sha256(f"{recipient_email}:{reset_link}".encode("utf-8")).hexdigest()[:16]
        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject="Reset Your Sathus Technology Password",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category="PASSWORD_RESET",
            company_context=company_context or recipient_email,
            idempotency_key=f"pwdreset_{link_digest}",
        )

    async def send_password_reset_email(
        self,
        recipient_email: str,
        reset_link: str,
        recipient_name: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Async dispatch for Password Reset email."""
        if getattr(global_notification_platform_client, "enabled", True):
            try:
                res = await global_notification_platform_client.send_password_reset_email(
                    recipient_email=recipient_email,
                    recipient_name=recipient_name or "Valued Partner",
                    reset_link=reset_link,
                    company_context=company_context or recipient_email,
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    return res
            except Exception as ex:
                logger.warning("[EMAIL SERVICE] Notification Platform password reset failed (%s). Using direct SMTP.", str(ex)[:120])

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.send_password_reset_email_sync(
                recipient_email,
                reset_link,
                recipient_name=recipient_name,
                company_context=company_context,
            ),
        )

    # ── 3. Wallet Top-Up Approval Emails ──────────────────────────────────────
    def _build_topup_approval_content(self, data: Dict[str, Any]) -> Dict[str, str]:
        retailer_name = data.get("retailer_name") or "Valued Retailer"
        req_id = data.get("topup_request_id") or "N/A"
        req_amt = float(data.get("requested_amount") or 0.0)
        recv_amt = float(data.get("received_amount") or req_amt)
        appr_amt = float(data.get("approved_amount") or recv_amt)
        bank_name = data.get("bank_name") or "Bank Transfer"
        utr = data.get("utr_number") or "N/A"
        prev_bal = float(data.get("previous_balance") or 0.0)
        new_bal = float(data.get("new_balance") or (prev_bal + appr_amt))
        approved_at = data.get("approved_at") or datetime.now(timezone.utc).strftime("%d %b %Y, %I:%M %p IST")
        company_ctx = data.get("company_context") or data.get("company_id") or data.get("recipient_email")
        support = self._resolve_support_meta(company_ctx)

        return render_sathus_email(
            title="Wallet Top-Up Approved",
            category="WALLET CREDIT",
            greeting_name=retailer_name,
            intro_html=(
                f"Your wallet top-up request (<strong>{html.escape(str(req_id))}</strong>) has been verified "
                f"and approved. The funds are now credited to your Sathus Technology main wallet."
            ),
            intro_text=f"Your wallet top-up request ({req_id}) has been approved and credited to your wallet.",
            highlight_label="Credited Wallet Amount",
            highlight_value=f"₹{appr_amt:,.2f}",
            highlight_subtext=f"Updated Wallet Balance: ₹{new_bal:,.2f}",
            highlight_tone="success",
            rows=[
                ("Request ID", str(req_id)),
                ("Bank / Method", str(bank_name)),
                ("Bank UTR / Reference", str(utr)),
                ("Requested Amount", f"₹{req_amt:,.2f}"),
                ("Approved Amount", f"₹{appr_amt:,.2f}"),
                ("Previous Wallet Balance", f"₹{prev_bal:,.2f}"),
                ("New Wallet Balance", f"₹{new_bal:,.2f}"),
                ("Approved Timestamp", str(approved_at)),
            ],
            security_note_html="This credit is reflected immediately in your Retailer Portal wallet ledger.",
            security_note_text="This credit is reflected immediately in your Retailer Portal wallet ledger.",
            support_email=support["support_email"],
            support_phone=support["support_phone"],
            company_legal_name=support["legal_name"],
        )

    def _build_topup_approval_html(self, data: Dict[str, Any]) -> str:
        return self._build_topup_approval_content(data)["html_body"]

    def send_topup_approval_email_sync(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch Topup Approval Confirmation email to Retailer."""
        recipient_email = payload.get("recipient_email")
        if not recipient_email or not _is_valid_email(recipient_email):
            return {"status": "SKIPPED", "delivered": False, "message": "No valid recipient email address."}

        req_id = payload.get("topup_request_id", "N/A")
        plat = self._try_platform_event_sync(
            event_type="TOPUP_STATUS",
            event_category="FINANCIAL",
            recipient_email=recipient_email,
            recipient_name=payload.get("retailer_name"),
            title=f"Wallet Top-Up Approved [Req: {req_id}]",
            data=payload,
            idempotency_key=f"topup_appr_{req_id}",
        )
        if plat is not None:
            return plat

        approved_amt = float(payload.get("approved_amount", payload.get("received_amount", 0.0)))
        rendered = self._build_topup_approval_content(payload)
        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject=f"Sathus Technology – Wallet Top-Up Approved (₹{approved_amt:,.2f}) [Req: {req_id}]",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category="TOPUP_STATUS",
            company_context=payload.get("company_context") or payload.get("company_id") or recipient_email,
            idempotency_key=f"topup_appr_{req_id}_{recipient_email}",
        )

    async def send_topup_approval_email(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Async wrapper for dispatching topup approval email."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.send_topup_approval_email_sync, payload)

    # ── 4. Daily Account Statement Emails ─────────────────────────────────────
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
        filename: str = "Sathus_Statement.pdf",
        is_admin: bool = False,
        password_hint: Optional[str] = None,
        password_formula: Optional[str] = None,
        password_example: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Dispatches daily account statement email with password-protected PDF attachment."""
        if not _is_valid_email(recipient_email):
            return {"status": "ERROR", "delivered": False, "message": "Invalid recipient email address."}

        plat = self._try_platform_event_sync(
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
                "is_admin": is_admin,
            },
            attachments=[
                {
                    "filename": filename,
                    "content_base64": base64.b64encode(pdf_bytes).decode("utf-8"),
                    "content_type": "application/pdf",
                }
            ],
            idempotency_key=f"stmt_{recipient_email}_{statement_date_str.replace(' ', '_')}_{'admin' if is_admin else 'ret'}",
            timeout=15.0,
        )
        if plat is not None:
            return plat

        support = self._resolve_support_meta(company_context or recipient_email)
        role_label = "ADMIN STATEMENT" if is_admin else "ACCOUNT STATEMENT"
        pwd_parts = [p for p in [password_hint, password_formula, password_example] if p]
        pwd_note_html = (
            "<strong>PDF Password Instructions:</strong><br/>" + "<br/>".join(html.escape(str(p)) for p in pwd_parts)
            if pwd_parts
            else "The attached PDF statement is encrypted with your registered account password rule."
        )
        pwd_note_text = " | ".join(str(p) for p in pwd_parts) if pwd_parts else "The attached PDF is password-protected."

        rendered = render_sathus_email(
            title=f"Account Statement – {statement_date_str}",
            category=role_label,
            greeting_name=recipient_name or ("Administration" if is_admin else "Valued Partner"),
            intro_html=(
                f"Please find attached your encrypted PDF wallet statement for "
                f"<strong>{html.escape(statement_date_str)}</strong>."
            ),
            intro_text=f"Please find attached your encrypted PDF wallet statement for {statement_date_str}.",
            highlight_label="Closing Balance",
            highlight_value=f"₹{float(closing_balance):,.2f}",
            highlight_subtext=f"Statement Period: {statement_date_str}",
            highlight_tone="neutral",
            rows=[
                ("Statement Date", statement_date_str),
                ("Opening Balance", f"₹{float(opening_balance):,.2f}"),
                ("Total Credits", f"+ ₹{float(total_credit):,.2f}"),
                ("Total Debits", f"- ₹{float(total_debit):,.2f}"),
                ("Closing Balance", f"₹{float(closing_balance):,.2f}"),
                ("Attachment", filename),
            ],
            security_note_html=pwd_note_html,
            security_note_text=pwd_note_text,
            support_email=support["support_email"],
            support_phone=support["support_phone"],
            company_legal_name=support["legal_name"],
        )

        safe_date = statement_date_str.replace(" ", "_")
        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject=f"Sathus Technology Account Statement – {statement_date_str}",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category="ACCOUNT_STATEMENT",
            company_context=company_context or recipient_email,
            attachments=[{"filename": filename, "bytes": pdf_bytes, "subtype": "pdf"}],
            idempotency_key=f"stmt_{recipient_email}_{safe_date}_{'admin' if is_admin else 'ret'}",
        )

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
        filename: str = "Sathus_Statement.pdf",
        is_admin: bool = False,
        password_hint: Optional[str] = None,
        password_formula: Optional[str] = None,
        password_example: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Async dispatch for daily account statement email with encrypted PDF."""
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
                    company_context=company_context or recipient_email,
                )
                if res.get("status") == "SUCCESS" and res.get("delivered"):
                    return res
            except Exception as ex:
                logger.warning("[EMAIL SERVICE] Notification Platform statement failed (%s). Using direct SMTP.", str(ex)[:120])

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.send_statement_email_sync(
                recipient_email,
                recipient_name,
                statement_date_str,
                opening_balance,
                total_credit,
                total_debit,
                closing_balance,
                pdf_bytes,
                filename=filename,
                is_admin=is_admin,
                password_hint=password_hint,
                password_formula=password_formula,
                password_example=password_example,
                company_context=company_context,
            ),
        )

    # ── 5. PayIn / Wallet Receipt Emails ──────────────────────────────────────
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
        failure_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Dispatches standardized Sathus Payment Receipt / Top-Up status email."""
        if not _is_valid_email(recipient_email):
            return {"status": "ERROR", "delivered": False, "message": "Invalid recipient email address."}

        support = self._resolve_support_meta(company_context or recipient_email)
        domain = support["website"].replace("https://", "").replace("http://", "").strip("/")
        safe_token = str(receipt_token or transaction_id).strip()
        receipt_url = f"https://receipt.{domain}/r/{safe_token}" if domain else None

        safe_status = (status or "SUCCESS").strip().upper()
        is_success = safe_status == "SUCCESS"
        is_pending = safe_status in ("PENDING", "PROCESSING")

        tone = "success" if is_success else ("warning" if is_pending else "danger")
        highlight_lbl = "Net Wallet Credit" if is_success else ("Payment Pending" if is_pending else "Attempted Amount")
        highlight_val = f"₹{float(net_credit or amount):,.2f}" if is_success else f"₹{float(amount):,.2f}"

        rows: List[Tuple[str, Any]] = [
            ("Transaction ID", transaction_id),
            ("Payment Status", safe_status),
            ("Payment Mode", payment_mode),
            ("Paid Amount", f"₹{float(amount):,.2f}"),
            ("Payment Timestamp", payment_date),
        ]
        if is_success:
            rows.append(("Net Wallet Credit", f"₹{float(net_credit or amount):,.2f}"))
        elif failure_reason:
            rows.append(("Gateway / Status Note", failure_reason))

        intro_msg = (
            "Your wallet top-up payment has been <strong>successfully processed</strong> and your wallet balance has been updated."
            if is_success
            else (
                "Your payment is currently awaiting confirmation from the payment gateway. Please check the transaction report before retrying."
                if is_pending
                else f"Your wallet payment attempt could not be completed. Reason: {html.escape(failure_reason or 'Declined at gateway.')}"
            )
        )

        rendered = render_sathus_email(
            title=f"Wallet Top-Up {safe_status} – {transaction_id}",
            category="PAYMENT RECEIPT",
            greeting_name=recipient_name or "Valued Partner",
            intro_html=intro_msg,
            intro_text=re.sub(r"<[^>]+>", "", intro_msg),
            highlight_label=highlight_lbl,
            highlight_value=highlight_val,
            highlight_subtext=f"Transaction Ref: {transaction_id}",
            highlight_tone=tone,
            rows=rows,
            action_label="View Verified Payment Receipt" if receipt_url else None,
            action_url=receipt_url,
            security_note_html="Never retry a payment whose final status is Pending until its gateway settlement is verified.",
            security_note_text="Never retry a payment whose status is Pending until verified.",
            support_email=support["support_email"],
            support_phone=support["support_phone"],
            company_legal_name=support["legal_name"],
        )

        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject=f"Sathus Technology – Wallet Top-Up {safe_status} [{transaction_id}]",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category="PAYIN_RECEIPT",
            company_context=company_context or recipient_email,
            idempotency_key=f"payin_{transaction_id}_{safe_status}",
        )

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
        failure_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Async wrapper for dispatching PayIn notification email."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: self.send_payin_notification_email_sync(
                recipient_email,
                recipient_name,
                transaction_id,
                amount,
                net_credit,
                payment_mode,
                payment_date,
                status,
                receipt_token,
                company_context=company_context,
                failure_reason=failure_reason,
            ),
        )

    # ── 6. Customer / Retailer Registration & Welcome Emails ──────────────────
    def send_customer_registration_email_sync(
        self,
        recipient_email: str,
        customer_name: str,
        masked_mobile: str,
        customer_number: str,
        company_name: str = "Sathus Technology",
        company_logo_url: str = "",
        support_email: str = "",
        support_phone: str = "",
        primary_color: str = "#A20A3A",
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Sends non-blocking registration confirmation email using official Sathus Technology branding."""
        if not _is_valid_email(recipient_email):
            return {"status": "SKIPPED", "delivered": False, "detail": "No valid recipient email."}

        support = self._resolve_support_meta(company_context or company_name)
        final_support_email = (
            support_email
            if (support_email and _is_valid_email(support_email) and not is_gmail_address_or_host(support_email))
            else support["support_email"]
        )
        final_support_phone = support_phone or support["support_phone"]

        rendered = render_sathus_email(
            title="Registration Confirmed",
            category="REGISTRATION",
            greeting_name=customer_name or "Valued Customer",
            intro_html=(
                "Your customer profile has been verified and registered securely on the "
                "<strong>Sathus Technology</strong> platform."
            ),
            intro_text="Your customer profile has been verified and registered on the Sathus Technology platform.",
            highlight_label="Customer Reference Number",
            highlight_value=str(customer_number),
            highlight_subtext="Verified & Active Profile",
            highlight_tone="success",
            rows=[
                ("Customer Name", customer_name),
                ("Customer Number", customer_number),
                ("Registered Mobile", masked_mobile),
                ("Status", "Active & Verified"),
            ],
            security_note_html=(
                "Keep your Customer Reference Number safe for future transactions and support inquiries."
            ),
            security_note_text="Keep your Customer Reference Number safe for future inquiries.",
            support_email=final_support_email,
            support_phone=final_support_phone,
            company_legal_name=support["legal_name"],
        )

        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject="Welcome to Sathus Technology – Registration Confirmation",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category="REGISTRATION",
            company_context=company_context or company_name,
            idempotency_key=f"custreg_{customer_number}_{recipient_email}",
        )

    async def send_customer_registration_email(self, **kwargs) -> Dict[str, Any]:
        """Async wrapper for registration confirmation email."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: self.send_customer_registration_email_sync(**kwargs))

    def send_welcome_email_sync(
        self,
        *,
        recipient_email: str,
        recipient_name: str,
        user_ref_id: str,
        portal_url: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Dispatches Welcome & Onboarding Activation email for newly provisioned partners/retailers."""
        if not _is_valid_email(recipient_email):
            return {"status": "SKIPPED", "delivered": False, "detail": "Invalid recipient email."}

        support = self._resolve_support_meta(company_context or recipient_email)
        target_url = portal_url or "https://login.near4you.store"
        rendered = render_sathus_email(
            title="Welcome to Sathus Technology",
            category="WELCOME",
            greeting_name=recipient_name or "Valued Partner",
            intro_html=(
                "Your enterprise portal account has been provisioned and activated. "
                "You can now access digital payments, recharges, utility bill settlements, and live reports."
            ),
            intro_text="Your Sathus Technology portal account has been activated.",
            highlight_label="Partner Reference ID",
            highlight_value=str(user_ref_id),
            highlight_subtext="Account Status: Active",
            highlight_tone="success",
            rows=[
                ("Account Holder", recipient_name),
                ("Reference ID", user_ref_id),
                ("Registered Email", recipient_email),
                ("Portal Access", target_url),
            ],
            action_label="Open Retailer Portal",
            action_url=target_url,
            security_note_html="For your security, enable 4-digit MPIN authorization and never share credentials.",
            security_note_text="Never share your login password or 4-digit MPIN with anyone.",
            support_email=support["support_email"],
            support_phone=support["support_phone"],
            company_legal_name=support["legal_name"],
        )
        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject=f"Welcome to Sathus Technology – Account Activated [{user_ref_id}]",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category="WELCOME",
            company_context=company_context,
            idempotency_key=f"welcome_{user_ref_id}_{recipient_email}",
        )

    async def send_welcome_email(self, **kwargs) -> Dict[str, Any]:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: self.send_welcome_email_sync(**kwargs))

    # ── 7. Login Security Notification ────────────────────────────────────────
    def send_login_notification_email_sync(
        self,
        *,
        recipient_email: str,
        subject: str,
        html_body: str,
        plain_text: str,
        company_context: Optional[Any] = None,
        max_attempts: int = 3,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Synchronously sends retailer login security notification email with retry and bounce safety."""
        if not _is_valid_email(recipient_email):
            return {"status": "SKIPPED", "delivered": False, "reason": "Invalid recipient email address."}

        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject=subject,
            html_body=html_body,
            plain_text=plain_text,
            category="LOGIN_SECURITY",
            company_context=company_context or recipient_email,
            max_attempts=max_attempts,
            idempotency_key=idempotency_key,
            success_status="SENT",
        )

    async def send_login_notification_email(
        self,
        *,
        recipient_email: str,
        subject: str,
        html_body: str,
        plain_text: str,
        company_context: Optional[Any] = None,
        idempotency_key: Optional[str] = None,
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
                idempotency_key=idempotency_key,
            ),
        )

    # ── 8. Unified Financial / Utility / Recharge / DMT / Admin / Status Emails ─
    def send_transaction_notification_email_sync(
        self,
        *,
        recipient_email: str,
        recipient_name: str,
        event_type: str,
        transaction_id: str,
        amount: float,
        status: str,
        details: Optional[Iterable[Tuple[str, Any]]] = None,
        summary_line: Optional[str] = None,
        action_label: Optional[str] = None,
        action_url: Optional[str] = None,
        wallet_balance_after: Optional[float] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Standardized Sathus Technology template dispatcher for all transaction & operations events:
        WALLET_CREDIT, WALLET_DEBIT, RECHARGE_SUCCESS, RECHARGE_FAILURE, UTILITY_BILL_PAYMENT,
        DMT_TRANSACTION, PAYMENT_RECEIPT, REFUND_NOTIFICATION, SETTLEMENT_NOTIFICATION,
        VENDOR_NOTIFICATION, ADMIN_ALERT.
        """
        if not _is_valid_email(recipient_email):
            return {"status": "SKIPPED", "delivered": False, "detail": "Invalid recipient email."}

        support = self._resolve_support_meta(company_context or recipient_email)
        ev_upper = (event_type or "PAYMENT_RECEIPT").strip().upper()
        st_upper = (status or "INFO").strip().upper()

        event_meta = {
            "WALLET_CREDIT": ("Wallet Credited", "WALLET CREDIT", "success"),
            "WALLET_DEBIT": ("Wallet Debited", "WALLET DEBIT", "warning"),
            "RECHARGE_SUCCESS": ("Mobile / DTH Recharge Successful", "RECHARGE RECEIPT", "success"),
            "RECHARGE_FAILURE": ("Recharge Unsuccessful – Amount Refunded", "RECHARGE ALERT", "danger"),
            "UTILITY_BILL_PAYMENT": ("Utility Bill Payment Notification", "UTILITY BILL PAYMENT", "success"),
            "DMT_TRANSACTION": ("Domestic Money Transfer Notification", "MONEY TRANSFER", "success"),
            "PAYMENT_RECEIPT": ("Transaction Receipt", "PAYMENT RECEIPT", "success"),
            "REFUND_NOTIFICATION": ("Wallet Refund / Reversal Processed", "REFUND", "success"),
            "SETTLEMENT_NOTIFICATION": ("Bank Settlement Update", "SETTLEMENT", "success"),
            "VENDOR_NOTIFICATION": ("Provider / Vendor Operations Notice", "VENDOR ALERT", "warning"),
            "ADMIN_ALERT": ("System & Operations Admin Alert", "ADMIN ALERT", "warning"),
        }
        default_title, cat_label, base_tone = event_meta.get(
            ev_upper, ("Transaction Notification", ev_upper.replace("_", " "), "neutral")
        )
        tone = "danger" if st_upper in ("FAILED", "FAILURE", "DECLINED", "ERROR") else (
            "warning" if st_upper in ("PENDING", "PROCESSING", "HOLD") else base_tone
        )

        rows: List[Tuple[str, Any]] = [
            ("Transaction Reference", transaction_id),
            ("Event Type", cat_label.title()),
            ("Status", st_upper),
            ("Amount", f"₹{float(amount):,.2f}"),
        ]
        if wallet_balance_after is not None:
            rows.append(("Wallet Balance After", f"₹{float(wallet_balance_after):,.2f}"))
        for item in details or ():
            rows.append(item)

        intro_str = summary_line or (
            f"Transaction {transaction_id} ({cat_label.title()}) is marked as {st_upper} "
            f"for ₹{float(amount):,.2f}."
        )
        rendered = render_sathus_email(
            title=f"{default_title} – {transaction_id}",
            category=cat_label,
            greeting_name=recipient_name or "Valued Partner",
            intro_html=html.escape(intro_str),
            intro_text=intro_str,
            highlight_label="Transaction Amount",
            highlight_value=f"₹{float(amount):,.2f}",
            highlight_subtext=f"Status: {st_upper} • Ref: {transaction_id}",
            highlight_tone=tone,
            rows=rows,
            action_label=action_label,
            action_url=action_url,
            security_note_html=(
                "Keep this transaction reference for reconciliation or dispute support. "
                "Failed payments are automatically reversed per standard wallet policy."
            ),
            security_note_text="Retain this transaction reference for reconciliation or support.",
            support_email=support["support_email"],
            support_phone=support["support_phone"],
            company_legal_name=support["legal_name"],
        )

        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject=f"Sathus Technology – {default_title} [{transaction_id}]",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category=ev_upper,
            company_context=company_context or recipient_email,
            idempotency_key=f"txn_{ev_upper}_{transaction_id}_{st_upper}",
        )

    async def send_transaction_notification_email(self, **kwargs) -> Dict[str, Any]:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: self.send_transaction_notification_email_sync(**kwargs))

    def send_account_status_email_sync(
        self,
        *,
        recipient_email: str,
        recipient_name: str,
        user_ref_id: str,
        new_status: str,
        reason: Optional[str] = None,
        company_context: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Dispatches Account Suspension or Reactivation notification."""
        if not _is_valid_email(recipient_email):
            return {"status": "SKIPPED", "delivered": False, "detail": "Invalid recipient email."}

        support = self._resolve_support_meta(company_context or recipient_email)
        norm_status = (new_status or "UPDATED").strip().upper()
        is_suspended = norm_status in ("SUSPENDED", "INACTIVE", "LOCKED", "DISABLED", "BLOCKED")
        title = "Account Access Suspended" if is_suspended else "Account Reactivated"
        tone = "danger" if is_suspended else "success"
        intro = (
            f"Your Sathus Technology retailer account ({user_ref_id}) has been temporarily suspended."
            if is_suspended
            else f"Your Sathus Technology retailer account ({user_ref_id}) has been reactivated and restored to full access."
        )
        rows: List[Tuple[str, Any]] = [
            ("Account Name", recipient_name),
            ("User Reference ID", user_ref_id),
            ("Account Status", norm_status),
            ("Effective Timestamp", datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")),
        ]
        if reason:
            rows.append(("Compliance / Admin Note", reason))

        rendered = render_sathus_email(
            title=title,
            category="ACCOUNT STATUS",
            greeting_name=recipient_name or "Valued Partner",
            intro_html=html.escape(intro),
            intro_text=intro,
            highlight_label="Current Account Status",
            highlight_value=norm_status,
            highlight_tone=tone,
            rows=rows,
            security_note_html=(
                "Please contact official support if you require clarification or reactivation assistance."
                if is_suspended
                else "You may now sign in normally using your verified credentials."
            ),
            security_note_text="Contact official support if you need assistance.",
            support_email=support["support_email"],
            support_phone=support["support_phone"],
            company_legal_name=support["legal_name"],
        )
        return self._dispatch_smtp_sync(
            recipient_email=recipient_email,
            subject=f"Sathus Technology – {title} [{user_ref_id}]",
            html_body=rendered["html_body"],
            plain_text=rendered["plain_text"],
            category="ACCOUNT_STATUS",
            company_context=company_context or recipient_email,
            idempotency_key=f"acctstatus_{user_ref_id}_{norm_status}",
        )

    async def send_account_status_email(self, **kwargs) -> Dict[str, Any]:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: self.send_account_status_email_sync(**kwargs))


email_service = EmailService()
