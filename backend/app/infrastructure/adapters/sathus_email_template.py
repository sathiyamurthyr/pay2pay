"""
Sathus Technology Standard Responsive Email Template & Policy Guard
=================================================================
Single reusable, email-client-compatible (table-based, inline CSS, responsive max-width 600px)
HTML + plain-text email builder strictly aligned with Sathus Technology branding:
- Primary Burgundy: #A20A3A
- Secondary Orange: #FF9933
- Canvas Background: #FFFFFF
- Subtle Panel: #FAF8F9
- Text Charcoal: #1E1B1C / Muted: #5C5559 / Border: #E6E1E4
- Strict exclusion of blue/navy/purple primary branding or unrelated gradients.
"""

from __future__ import annotations

import html
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

OFFICIAL_SENDER_NAME = "Sathus Technology"
OFFICIAL_SENDER_EMAIL = "noreply@sathus.in"
OFFICIAL_PUBLIC_LOGO_URL = "https://login.near4you.store/branding/logo_transparent.png"
OFFICIAL_CID_LOGO = "sathus_brand_logo"

BRAND_PRIMARY = "#A20A3A"
BRAND_SECONDARY = "#FF9933"
BRAND_BG = "#FFFFFF"
BRAND_SUBTLE = "#FAF8F9"
BRAND_TEXT = "#1E1B1C"
BRAND_MUTED = "#5C5559"
BRAND_BORDER = "#E6E1E4"

_FORBIDDEN_GMAIL_DOMAINS = ("gmail.com", "googlemail.com")
_FORBIDDEN_GMAIL_HOSTS = ("smtp.gmail.com", "smtp.googlemail.com", "smtp-relay.gmail.com")

_REPO_LOGO_PATH = (
    Path(__file__).resolve().parents[2] / "infrastructure" / "seed_assets" / "near4you_agreement_logo.png"
)


def get_sathus_logo_bytes() -> Optional[bytes]:
    """Loads the verified Sathus Technology emblem from repository assets for inline CID embedding."""
    try:
        if _REPO_LOGO_PATH.exists():
            return _REPO_LOGO_PATH.read_bytes()
    except Exception:
        pass
    return None


def is_gmail_address_or_host(value: Optional[str]) -> bool:
    """Returns True if the given SMTP host or email address belongs to Gmail/Googlemail."""
    raw = (value or "").strip().lower()
    if not raw:
        return False
    if raw in _FORBIDDEN_GMAIL_HOSTS or raw.endswith(".gmail.com") or raw.endswith(".googlemail.com"):
        return True
    if "@" in raw:
        domain = raw.rsplit("@", 1)[-1].strip()
        return domain in _FORBIDDEN_GMAIL_DOMAINS
    return False


def enforce_non_gmail_transport(
    *,
    smtp_server: str,
    from_email: str,
    smtp_username: str = "",
) -> Tuple[bool, Optional[str]]:
    """
    Validates that outgoing mail never routes through Gmail SMTP or sends from a Gmail identity.
    Returns (is_valid, reason_if_blocked).
    """
    if is_gmail_address_or_host(smtp_server):
        return False, "Blocked forbidden Gmail SMTP host configuration."
    if is_gmail_address_or_host(from_email):
        return False, "Blocked forbidden Gmail sender identity."
    if smtp_username and is_gmail_address_or_host(smtp_username):
        return False, "Blocked forbidden Gmail SMTP authentication account."
    return True, None


def _tone_palette(tone: str) -> Dict[str, str]:
    key = (tone or "neutral").strip().lower()
    if key == "success":
        return {"bg": "#ECFDF5", "border": "#A7F3D0", "text": "#065F46", "accent": "#059669"}
    if key == "warning":
        return {"bg": "#FFF4E8", "border": "#FF9933", "text": "#7C3A00", "accent": BRAND_SECONDARY}
    if key in ("danger", "security", "error"):
        return {"bg": "#FEF2F2", "border": "#FECACA", "text": "#991B1B", "accent": BRAND_PRIMARY}
    return {"bg": BRAND_SUBTLE, "border": BRAND_BORDER, "text": BRAND_TEXT, "accent": BRAND_PRIMARY}


def render_sathus_email(
    *,
    title: str,
    category: str,
    greeting_name: str,
    intro_html: str,
    intro_text: str,
    rows: Optional[Iterable[Tuple[str, Any]]] = None,
    highlight_label: Optional[str] = None,
    highlight_value: Optional[str] = None,
    highlight_subtext: Optional[str] = None,
    highlight_tone: str = "neutral",
    action_label: Optional[str] = None,
    action_url: Optional[str] = None,
    security_note_html: Optional[str] = None,
    security_note_text: Optional[str] = None,
    notice_banner_html: Optional[str] = None,
    notice_banner_text: Optional[str] = None,
    notice_tone: str = "neutral",
    extra_section_html: Optional[str] = None,
    extra_section_text: Optional[str] = None,
    portal_subtitle: str = "Enterprise Retailer & Operations Portal",
    support_email: Optional[str] = None,
    support_phone: Optional[str] = None,
    company_legal_name: str = "Sathus Technology Private Limited",
    use_cid_logo: bool = True,
) -> Dict[str, str]:
    """
    Renders a responsive, compact, email-client-compatible Sathus Technology HTML + plain-text pair.
    All dynamic text values supplied in `rows`, `title`, `category`, etc. are HTML-escaped cleanly.
    """
    e_title = html.escape(title)
    e_category = html.escape(category.upper())
    e_greeting = html.escape(greeting_name or "Valued Partner")
    e_subtitle = html.escape(portal_subtitle)
    e_legal = html.escape(company_legal_name)
    year = datetime.now(timezone.utc).year

    logo_src = f"cid:{OFFICIAL_CID_LOGO}" if use_cid_logo else OFFICIAL_PUBLIC_LOGO_URL

    # Optional status / notice banner
    banner_block = ""
    if notice_banner_html:
        pal = _tone_palette(notice_tone)
        banner_block = (
            f"<tr><td style='padding:0 24px 14px 24px;'>"
            f"<div style='background-color:{pal['bg']};border:1px solid {pal['border']};"
            f"border-left:4px solid {pal['accent']};border-radius:8px;padding:11px 14px;"
            f"font-size:13px;line-height:1.45;color:{pal['text']};'>{notice_banner_html}</div>"
            f"</td></tr>"
        )

    # Optional prominent highlight box (OTP / Amount / Status badge)
    highlight_block = ""
    if highlight_value:
        pal = _tone_palette(highlight_tone)
        e_hlabel = html.escape(highlight_label or "")
        e_hval = html.escape(str(highlight_value))
        sub_html = (
            f"<div style='margin-top:6px;font-size:12px;color:{BRAND_MUTED};'>{html.escape(highlight_subtext)}</div>"
            if highlight_subtext
            else ""
        )
        label_html = (
            f"<div style='font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.8px;color:{pal['text']};margin-bottom:4px;'>{e_hlabel}</div>"
            if e_hlabel
            else ""
        )
        highlight_block = (
            f"<tr><td style='padding:4px 24px 16px 24px;'>"
            f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='background-color:{pal['bg']};border:1px solid {pal['border']};border-radius:10px;'>"
            f"<tr><td align='center' style='padding:16px 14px;'>"
            f"{label_html}"
            f"<div style='font-size:26px;font-weight:800;letter-spacing:1.5px;color:{BRAND_PRIMARY};font-family:Segoe UI,Arial,monospace;'>{e_hval}</div>"
            f"{sub_html}"
            f"</td></tr></table></td></tr>"
        )

    # Clean 2-column detail rows table
    rows_list: List[Tuple[str, Any]] = [r for r in (rows or []) if r[1] is not None and str(r[1]).strip() != ""]
    rows_block = ""
    if rows_list:
        tr_html = []
        for idx, (k, v) in enumerate(rows_list):
            border_css = f"border-bottom:1px solid {BRAND_BORDER};" if idx < len(rows_list) - 1 else ""
            tr_html.append(
                f"<tr>"
                f"<td style='padding:9px 12px;{border_css}font-size:12.5px;color:{BRAND_MUTED};width:42%;vertical-align:top;'>{html.escape(str(k))}</td>"
                f"<td align='right' style='padding:9px 12px;{border_css}font-size:12.5px;font-weight:700;color:{BRAND_TEXT};word-break:break-word;vertical-align:top;'>{html.escape(str(v))}</td>"
                f"</tr>"
            )
        rows_block = (
            f"<tr><td style='padding:0 24px 16px 24px;'>"
            f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' "
            f"style='background-color:{BRAND_SUBTLE};border:1px solid {BRAND_BORDER};border-radius:10px;border-collapse:separate;'>"
            f"{''.join(tr_html)}"
            f"</table></td></tr>"
        )

    # Primary CTA Button (#A20A3A solid burgundy)
    action_block = ""
    if action_label and action_url:
        e_act_label = html.escape(action_label)
        e_act_url = html.escape(action_url)
        action_block = (
            f"<tr><td align='center' style='padding:4px 24px 16px 24px;'>"
            f"<a href='{e_act_url}' target='_blank' "
            f"style='display:inline-block;background-color:{BRAND_PRIMARY};color:#FFFFFF;"
            f"font-size:13.5px;font-weight:700;text-decoration:none;padding:12px 26px;border-radius:8px;'>"
            f"{e_act_label}</a>"
            f"<div style='margin-top:8px;font-size:11px;color:{BRAND_MUTED};word-break:break-all;'>"
            f"Or open link: <a href='{e_act_url}' style='color:{BRAND_PRIMARY};text-decoration:underline;'>{e_act_url}</a>"
            f"</div></td></tr>"
        )

    # Security / Important Notice Box
    sec_block = ""
    if security_note_html:
        sec_block = (
            f"<tr><td style='padding:0 24px 18px 24px;'>"
            f"<div style='background-color:{BRAND_SUBTLE};border:1px solid {BRAND_BORDER};"
            f"border-left:4px solid {BRAND_SECONDARY};border-radius:8px;padding:12px 14px;"
            f"font-size:12px;line-height:1.5;color:{BRAND_MUTED};'>"
            f"{security_note_html}</div></td></tr>"
        )

    # Footer support line (verified support address only; never invent or allow gmail)
    clean_support = (support_email or "").strip()
    if is_gmail_address_or_host(clean_support):
        clean_support = ""
    support_bits: List[str] = []
    if clean_support:
        e_sup = html.escape(clean_support)
        support_bits.append(
            f"Support: <a href='mailto:{e_sup}' style='color:{BRAND_PRIMARY};text-decoration:none;font-weight:600;'>{e_sup}</a>"
        )
    if support_phone:
        support_bits.append(f"Helpline: {html.escape(str(support_phone).strip())}")
    support_line_html = (
        f"<div style='margin-top:4px;font-size:11px;color:{BRAND_MUTED};'>{' &bull; '.join(support_bits)}</div>"
        if support_bits
        else ""
    )

    html_body = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{e_title}</title>
</head>
<body style="margin:0;padding:0;background-color:{BRAND_BG};font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:{BRAND_TEXT};-webkit-font-smoothing:antialiased;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:{BRAND_SUBTLE};padding:20px 10px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background-color:{BRAND_BG};border:1px solid {BRAND_BORDER};border-radius:14px;overflow:hidden;">
          <!-- Header -->
          <tr>
            <td style="background-color:{BRAND_PRIMARY};border-bottom:3px solid {BRAND_SECONDARY};padding:18px 24px;">
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
                <tr>
                  <td valign="middle">
                    <table role="presentation" cellpadding="0" cellspacing="0">
                      <tr>
                        <td style="background-color:#FFFFFF;border-radius:8px;padding:4px;" valign="middle">
                          <img src="{logo_src}" alt="{OFFICIAL_SENDER_NAME}" width="32" height="32" style="display:block;width:32px;height:32px;border:0;" />
                        </td>
                        <td style="padding-left:12px;" valign="middle">
                          <div style="font-size:17px;font-weight:800;color:#FFFFFF;line-height:1.2;">{OFFICIAL_SENDER_NAME}</div>
                          <div style="font-size:11px;color:#FFF4E8;font-weight:600;line-height:1.2;margin-top:2px;">{e_subtitle}</div>
                        </td>
                      </tr>
                    </table>
                  </td>
                  <td align="right" valign="middle">
                    <span style="display:inline-block;background-color:#FFF4E8;color:#7C3A00;border:1px solid {BRAND_SECONDARY};border-radius:999px;padding:3px 10px;font-size:10px;font-weight:800;letter-spacing:0.6px;text-transform:uppercase;">{e_category}</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Title & Greeting -->
          <tr>
            <td style="padding:22px 24px 12px 24px;">
              <h1 style="margin:0 0 10px 0;font-size:19px;font-weight:800;color:{BRAND_TEXT};line-height:1.3;">{e_title}</h1>
              <p style="margin:0 0 8px 0;font-size:14px;color:{BRAND_TEXT};line-height:1.5;">Hello <strong>{e_greeting}</strong>,</p>
              <div style="font-size:13.5px;color:{BRAND_MUTED};line-height:1.55;">{intro_html}</div>
            </td>
          </tr>

          {banner_block}
          {highlight_block}
          {extra_section_html or ""}
          {rows_block}
          {action_block}
          {sec_block}

          <!-- Footer -->
          <tr>
            <td style="background-color:{BRAND_SUBTLE};border-top:1px solid {BRAND_BORDER};padding:16px 24px;text-align:center;">
              <div style="font-size:12px;font-weight:700;color:{BRAND_TEXT};">&copy; {year} {e_legal}</div>
              {support_line_html}
              <div style="margin-top:6px;font-size:10.5px;color:{BRAND_MUTED};line-height:1.4;">
                This is an automated system notification sent by {OFFICIAL_SENDER_NAME} ({OFFICIAL_SENDER_EMAIL}). Please do not reply directly to this unmonitored sender address.
              </div>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    # Clean readable plain-text alternative
    plain_lines: List[str] = [
        f"{OFFICIAL_SENDER_NAME} | {category.upper()}",
        f"{title}",
        "=" * min(60, max(24, len(title))),
        "",
        f"Hello {greeting_name or 'Valued Partner'},",
        "",
        intro_text.strip(),
    ]
    if notice_banner_text:
        plain_lines.extend(["", notice_banner_text.strip()])
    if extra_section_text:
        plain_lines.extend(["", extra_section_text.strip()])
    if highlight_value:
        plain_lines.extend(["", f"{highlight_label or 'Details'}: {highlight_value}"])
        if highlight_subtext:
            plain_lines.append(highlight_subtext.strip())
    if rows_list:
        plain_lines.append("")
        for k, v in rows_list:
            plain_lines.append(f"- {k}: {v}")
    if action_label and action_url:
        plain_lines.extend(["", f"{action_label}: {action_url}"])
    if security_note_text:
        plain_lines.extend(["", f"Security Notice: {security_note_text.strip()}"])
    if clean_support or support_phone:
        plain_lines.extend(
            [
                "",
                "Support: " + " | ".join([x for x in [clean_support, support_phone] if x]),
            ]
        )
    plain_lines.extend(
        [
            "",
            f"-- {company_legal_name}",
            f"Automated system notification from {OFFICIAL_SENDER_NAME} <{OFFICIAL_SENDER_EMAIL}>. Do not reply directly to this email.",
        ]
    )

    return {
        "html_body": html_body,
        "plain_text": "\n".join(plain_lines).strip() + "\n",
    }
