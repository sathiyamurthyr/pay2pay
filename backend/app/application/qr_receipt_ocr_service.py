"""
QR Payment Receipt OCR Extraction & Secure Storage Service (Near4You Only).
Extracts structured payment fields from JPG/JPEG/PNG/PDF receipts without inventing
missing fields ("Not Detected" when absent) and stores original files securely.
"""

from __future__ import annotations

import io
import logging
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageEnhance, ImageOps

logger = logging.getLogger("qr_receipt_ocr_service")

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}
ALLOWED_MIME_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "application/pdf",
}
MAX_RECEIPT_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
NOT_DETECTED = "Not Detected"

RECEIPT_FIELDS = (
    "transaction_id",
    "utr_number",
    "amount",
    "upi_id",
    "payer_name",
    "payee_name",
    "payment_date",
    "payment_time",
    "payment_status",
    "bank_name",
    "payment_method",
    "remarks",
)

INDIAN_BANKS = [
    "State Bank of India",
    "HDFC Bank",
    "ICICI Bank",
    "Axis Bank",
    "Kotak Mahindra Bank",
    "Kotak Bank",
    "Punjab National Bank",
    "Bank of Baroda",
    "Canara Bank",
    "Union Bank of India",
    "IndusInd Bank",
    "Yes Bank",
    "IDFC First Bank",
    "Federal Bank",
    "Indian Bank",
    "Central Bank of India",
    "Bank of India",
    "UCO Bank",
    "South Indian Bank",
    "Karur Vysya Bank",
    "City Union Bank",
    "RBL Bank",
    "Paytm Payments Bank",
    "Airtel Payments Bank",
    "Jio Payments Bank",
    "HDFC",
    "ICICI",
    "SBI",
    "PNB",
    "AXIS",
    "KOTAK",
]

STORAGE_ROOT = Path(os.environ.get("NEAR4YOU_RECEIPT_DIR", "uploads/near4you_receipts")).resolve()


class QrReceiptOcrService:
    """Validates receipt uploads, runs OCR/PDF text extraction, and parses payment fields."""

    @staticmethod
    def validate_upload(filename: str, content_type: Optional[str], raw_bytes: bytes) -> Tuple[str, str]:
        if not raw_bytes:
            raise ValueError("Uploaded receipt file is empty.")
        if len(raw_bytes) > MAX_RECEIPT_SIZE_BYTES:
            raise ValueError("Receipt file exceeds maximum allowed size of 10 MB.")

        ext = Path(filename or "").suffix.lower()
        mime = (content_type or "").lower().split(";")[0].strip()

        if ext not in ALLOWED_EXTENSIONS:
            raise ValueError("Unsupported file type. Allowed formats: JPG, JPEG, PNG, PDF.")
        if mime and mime not in ALLOWED_MIME_TYPES and mime != "application/octet-stream":
            raise ValueError("Unsupported MIME type. Allowed formats: JPG, JPEG, PNG, PDF.")

        if ext in (".jpg", ".jpeg"):
            normalized_mime = "image/jpeg"
        elif ext == ".png":
            normalized_mime = "image/png"
        else:
            normalized_mime = "application/pdf"

        # Basic magic-byte check to prevent spoofed file extensions
        if ext == ".pdf" and not raw_bytes.startswith(b"%PDF"):
            raise ValueError("Invalid PDF file header.")
        if ext == ".png" and not raw_bytes.startswith(b"\x89PNG"):
            raise ValueError("Invalid PNG file header.")
        if ext in (".jpg", ".jpeg") and not raw_bytes.startswith(b"\xff\xd8\xff"):
            raise ValueError("Invalid JPEG file header.")

        return ext, normalized_mime

    @staticmethod
    def save_receipt_file(raw_bytes: bytes, ext: str) -> str:
        now = datetime.now(timezone.utc)
        target_dir = STORAGE_ROOT / f"{now.year:04d}" / f"{now.month:02d}"
        target_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{uuid.uuid4().hex}{ext}"
        full_path = target_dir / fname
        full_path.write_bytes(raw_bytes)
        return str(full_path)

    @classmethod
    def _ocr_image_bytes(cls, raw_bytes: bytes) -> Tuple[str, List[Tuple[str, float]], str]:
        """Runs Tesseract OCR on image bytes, returning (full_text, [(word, conf)], engine)."""
        if not shutil.which("tesseract"):
            return "", [], "tesseract_unavailable"

        import pytesseract

        img = Image.open(io.BytesIO(raw_bytes))
        img = ImageOps.exif_transpose(img)
        if img.mode != "RGB":
            img = img.convert("RGB")
        # Upscale small screenshots for better OCR accuracy
        w, h = img.size
        if max(w, h) < 1200:
            scale = 2
            img = img.resize((w * scale, h * scale), Image.Resampling.LANCZOS)
        gray = ImageOps.grayscale(img)
        # Invert dark-mode screenshots (e.g. GPay/PhonePe dark theme) for Tesseract
        hist = gray.histogram()
        total_px = sum(hist) or 1
        mean_luma = sum(i * c for i, c in enumerate(hist)) / total_px
        if mean_luma < 115:
            gray = ImageOps.invert(gray)
        gray = ImageEnhance.Contrast(gray).enhance(1.6)

        data = pytesseract.image_to_data(gray, config="--psm 6", output_type=pytesseract.Output.DICT)
        words: List[Tuple[str, float]] = []
        lines_map: Dict[Tuple[int, int, int], List[str]] = {}
        n = len(data.get("text", []))
        for i in range(n):
            txt = (data["text"][i] or "").strip()
            try:
                conf = float(data["conf"][i])
            except Exception:
                conf = -1.0
            if txt:
                words.append((txt, max(0.0, conf) if conf >= 0 else 0.0))
                key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
                lines_map.setdefault(key, []).append(txt)

        full_text = "\n".join(" ".join(ws) for ws in lines_map.values())

        # Sparse-text pass (--psm 11) catches large isolated hero amounts (e.g. GPay/PhonePe ₹100)
        # that uniform block mode (--psm 6) can skip due to font-size jumps.
        try:
            sparse_text = pytesseract.image_to_string(gray, config="--psm 11") or ""
            sparse_lines = [ln.strip() for ln in sparse_text.splitlines() if ln.strip()]
            existing_set = set(ln.strip() for ln in full_text.splitlines() if ln.strip())
            extra = [ln for ln in sparse_lines if ln not in existing_set]
            if extra:
                full_text = f"{full_text}\n" + "\n".join(extra)
        except Exception:
            pass

        return full_text, words, "pytesseract"

    @classmethod
    def _extract_pdf_text(cls, raw_bytes: bytes) -> Tuple[str, List[Tuple[str, float]], str]:
        text_parts: List[str] = []
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw_bytes))
            for page in reader.pages[:3]:
                t = (page.extract_text() or "").strip()
                if t:
                    text_parts.append(t)
        except Exception as exc:
            logger.warning(f"[QrReceiptOCR] pypdf extraction failed: {exc}")

        combined = "\n".join(text_parts).strip()
        if len(combined) >= 20:
            words = [(w, 95.0) for w in combined.split()]
            return combined, words, "pypdf"

        # Fallback: scanned PDF -> image via pdf2image + tesseract
        if shutil.which("tesseract"):
            try:
                from pdf2image import convert_from_bytes

                images = convert_from_bytes(raw_bytes, first_page=1, last_page=1, dpi=200)
                if images:
                    buf = io.BytesIO()
                    images[0].save(buf, format="PNG")
                    return cls._ocr_image_bytes(buf.getvalue())
            except Exception as exc:
                logger.warning(f"[QrReceiptOCR] pdf2image fallback failed: {exc}")

        return combined, [(w, 90.0) for w in combined.split()], "pypdf" if combined else "pdf_no_text"

    @staticmethod
    def _word_confidence(value: str, words: List[Tuple[str, float]], default_conf: float = 0.0) -> float:
        if not value or value == NOT_DETECTED:
            return 0.0
        if not words:
            return default_conf
        tokens = [t.lower() for t in re.split(r"[\s:/,\-]+", value) if len(t) >= 2]
        matched: List[float] = []
        for tok in tokens:
            for w, conf in words:
                if tok in w.lower() or w.lower() in tok:
                    matched.append(conf)
                    break
        if matched:
            return round(sum(matched) / len(matched), 1)
        avg = sum(c for _, c in words) / len(words)
        return round(avg, 1)

    @classmethod
    def parse_receipt_text(
        cls,
        text: str,
        words: List[Tuple[str, float]],
        ocr_engine: str,
    ) -> Dict[str, Any]:
        """
        Parses raw OCR / PDF text into the 12 standardized receipt fields.
        Never invents missing values; unavailable fields are set to 'Not Detected'.
        """
        cleaned = (text or "").replace("\r", "\n")
        lines = [ln.strip() for ln in cleaned.split("\n") if ln.strip()]
        flat = "\n".join(lines)

        fields: Dict[str, str] = {k: NOT_DETECTED for k in RECEIPT_FIELDS}

        # 1. UTR / RRN / Reference Number (typically 12 digits or labelled ref)
        utr_patterns = [
            r"(?:UTR(?:\s*(?:No|Number|#))?|UPI\s*Ref(?:erence)?(?:\s*(?:No|ID))?|RRN|Ref(?:erence)?\s*(?:No|Number|ID))\s*[:\-]?\s*([A-Z0-9]{8,24})",
            r"\b(\d{12})\b",
        ]
        for pat in utr_patterns:
            m = re.search(pat, flat, re.IGNORECASE)
            if m:
                candidate = m.group(1).strip()
                # Avoid matching 10-digit phone numbers on generic pattern
                if pat == utr_patterns[1] and len(candidate) != 12:
                    continue
                fields["utr_number"] = candidate
                break

        # 2. Transaction ID (T..., CIC..., UPI..., or labelled Transaction/Txn ID)
        tx_patterns = [
            r"(?:Transaction\s*ID|Txn\s*ID|UPI\s*Transaction\s*ID|Google\s*Transaction\s*ID|Order\s*ID|Payment\s*ID)\s*[:\-]?\s*([A-Z0-9\-_]{6,40})",
            r"\b(T\d{16,25})\b",
            r"\b(CIC[A-Z0-9]{10,25})\b",
        ]
        for pat in tx_patterns:
            m = re.search(pat, flat, re.IGNORECASE)
            if m:
                fields["transaction_id"] = m.group(1).strip()
                break

        # 3. Amount (INR / Rs / ₹, misread currency glyphs, labelled, comma-grouped, or standalone amount line)
        amt_patterns = [
            r"(?:₹|Rs\.?|INR|[€£¥%?])\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)",
            r"(?:Amount|Paid(?:\s+to)?|Total|Debited|Credited|Sent|Received|Transfer\s*Amount|Txn\s*Amount)\s*[:\-]?\s*(?:\n\s*)?(?:₹|Rs\.?|INR|[€£¥%?])?\s*([0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)",
            r"\b([0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3}(?:\.[0-9]{1,2})?|[0-9]{1,3},[0-9]{3}(?:\.[0-9]{1,2})?)\b",
        ]
        for pat in amt_patterns:
            m = re.search(pat, flat, re.IGNORECASE)
            if m:
                raw_amt = m.group(1).replace(",", "").strip()
                try:
                    val = float(raw_amt)
                    if 0 < val < 100000000:
                        fields["amount"] = f"{val:.2f}"
                        break
                except ValueError:
                    pass

        if fields["amount"] == NOT_DETECTED:
            # Standalone numeric line (e.g. GPay/PhonePe big amount when Tesseract drops ₹ or reads ₹ as Z/F/R/t/*)
            for ln in lines:
                m_dec = re.match(r"^(?:[^\dA-Za-z]{1,2}\s*|[ZzFfRrTt]\s*)?([1-9][0-9]{0,2}(?:,[0-9]{2,3})*\.[0-9]{2}|[1-9][0-9]{0,5}\.[0-9]{2})$", ln)
                m_int = re.match(r"^(?:[^\dA-Za-z]{1,2}\s*|[ZzFfRrTt]\s*)?([1-9][0-9]{0,2}(?:,[0-9]{2,3})*|[1-9][0-9]{1,5})$", ln)
                cand = (m_dec or m_int).group(1) if (m_dec or m_int) else None
                if not cand:
                    continue
                cand_clean = cand.replace(",", "")
                if cand_clean in (fields["utr_number"], fields["transaction_id"]):
                    continue
                # Tesseract frequently misreads the Indian Rupee glyph '₹' adjacent to a 3-digit
                # hero amount (e.g. '₹100' -> '2100', '₹500' -> '2500') without a comma.
                if (
                    ocr_engine == "pytesseract"
                    and "," not in cand
                    and "." not in cand
                    and len(cand_clean) == 4
                    and cand_clean.startswith("2")
                ):
                    cand_clean = cand_clean[1:]
                val = float(cand_clean)
                # Skip likely 4-digit years when integer
                if m_int and 2000 <= val <= 2099:
                    continue
                if 1 <= val <= 5000000:
                    fields["amount"] = f"{val:.2f}"
                    break

        # 4. UPI ID (VPA)
        upi_matches = re.findall(r"\b([a-zA-Z0-9.\-_]{2,64}@[a-zA-Z0-9]{2,32})\b", flat)
        if upi_matches:
            # Filter out common email domains
            vpas = [u for u in upi_matches if not u.lower().endswith((".com", ".in", ".org", ".net"))]
            if vpas:
                fields["upi_id"] = ", ".join(dict.fromkeys(vpas[:2]))

        # 5. Payer Name & Payee Name
        payer_m = re.search(
            r"(?:From|Paid\s*by|Payer(?:\s*Name)?|Sender(?:\s*Name)?|Debited\s*from)\s*[:\-]\s*([A-Za-z0-9 .&\-]{2,60})",
            flat,
            re.IGNORECASE,
        )
        if payer_m:
            fields["payer_name"] = payer_m.group(1).strip()

        payee_m = re.search(
            r"(?:To|Paid\s*to|Payee(?:\s*Name)?|Receiver(?:\s*Name)?|Credited\s*to|Merchant)\s*[:\-]\s*([A-Za-z0-9 .&\-]{2,60})",
            flat,
            re.IGNORECASE,
        )
        if payee_m:
            fields["payee_name"] = payee_m.group(1).strip()

        # 6. Payment Date
        date_patterns = [
            r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{2,4})\b",
            r"\b(\d{4}[-/]\d{2}[-/]\d{2})\b",
            r"\b(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b",
        ]
        for pat in date_patterns:
            m = re.search(pat, flat, re.IGNORECASE)
            if m:
                fields["payment_date"] = m.group(1).strip()
                break

        # 7. Payment Time
        time_m = re.search(r"\b(\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)?)\b", flat)
        if time_m:
            fields["payment_time"] = time_m.group(1).strip()

        # 8. Payment Status (explicit only)
        if re.search(r"\b(Payment\s+Successful|Transaction\s+Successful|Completed|Success|Paid\s+Successfully)\b", flat, re.IGNORECASE):
            fields["payment_status"] = "Success"
        elif re.search(r"\b(Pending|Processing|In\s+Progress|Awaiting)\b", flat, re.IGNORECASE):
            fields["payment_status"] = "Pending"
        elif re.search(r"\b(Failed|Declined|Rejected|Cancelled)\b", flat, re.IGNORECASE):
            fields["payment_status"] = "Failed"

        # 9. Bank Name
        bank_label = re.search(r"(?:Bank\s*Name|Source\s*Bank|Bank)\s*[:\-]\s*([A-Za-z .&]{3,50})", flat, re.IGNORECASE)
        if bank_label:
            fields["bank_name"] = bank_label.group(1).strip()
        else:
            for b in INDIAN_BANKS:
                if re.search(rf"\b{re.escape(b)}\b", flat, re.IGNORECASE):
                    fields["bank_name"] = b
                    break

        # 10. Payment Method
        if re.search(r"\b(QR\s*Pay|Scan\s*(?:&|and)\s*Pay|QR\s*Code)\b", flat, re.IGNORECASE):
            fields["payment_method"] = "QR"
        elif re.search(r"\b(IMPS|NEFT|RTGS)\b", flat, re.IGNORECASE):
            m = re.search(r"\b(IMPS|NEFT|RTGS)\b", flat, re.IGNORECASE)
            fields["payment_method"] = f"Bank Transfer ({m.group(1).upper()})" if m else "Bank Transfer"
        elif re.search(r"\bUPI\b", flat, re.IGNORECASE) or fields["upi_id"] != NOT_DETECTED:
            fields["payment_method"] = "UPI"

        # 11. Remarks
        rem_m = re.search(r"(?:Remarks?|Note|Message|Description)\s*[:\-]\s*([^\n]{2,120})", flat, re.IGNORECASE)
        if rem_m:
            fields["remarks"] = rem_m.group(1).strip()

        confidence_scores: Dict[str, Any] = {}
        detected_confs: List[float] = []
        for k in RECEIPT_FIELDS:
            c = cls._word_confidence(fields[k], words)
            confidence_scores[k] = c
            if fields[k] != NOT_DETECTED and c > 0:
                detected_confs.append(c)

        confidence_scores["overall"] = round(sum(detected_confs) / len(detected_confs), 1) if detected_confs else 0.0

        return {
            "ocr_data": {**fields, "raw_text": flat[:4000], "ocr_engine": ocr_engine},
            "confidence_scores": confidence_scores,
            "ocr_engine": ocr_engine,
        }

    @classmethod
    def extract_receipt_data(cls, raw_bytes: bytes, ext: str) -> Dict[str, Any]:
        if ext == ".pdf":
            text, words, engine = cls._extract_pdf_text(raw_bytes)
        else:
            text, words, engine = cls._ocr_image_bytes(raw_bytes)
        return cls.parse_receipt_text(text=text, words=words, ocr_engine=engine)


qr_receipt_ocr_service = QrReceiptOcrService()
