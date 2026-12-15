import type { UtilityTransactionRecord } from "@/services/utility-bbps-api";

export interface UtilityReceiptPdfOptions {
  transaction: UtilityTransactionRecord;
  brandName: string;
  primaryColor?: string;
  secondaryColor?: string;
  supportPhone?: string | null;
  supportEmail?: string | null;
  website?: string | null;
}

function fmtInr(value?: number | null): string {
  return `Rs. ${Number(value || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function fmtIstDateTime(isoStr?: string | null): string {
  try {
    const d = isoStr ? new Date(isoStr) : new Date();
    if (Number.isNaN(d.getTime())) return "--";
    return d.toLocaleString("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    });
  } catch {
    return "--";
  }
}

function wrapJpegBytesInA4Pdf(jpegBytes: Uint8Array, widthPx: number, heightPx: number): Uint8Array {
  const pageW = 595.28; // A4 width in pt
  const pageH = 841.89; // A4 height in pt
  const encoder = new TextEncoder();
  const chunks: Uint8Array[] = [];
  const offsets: number[] = [0];
  let bytePos = 0;

  const pushStr = (s: string) => {
    const bytes = encoder.encode(s);
    chunks.push(bytes);
    bytePos += bytes.length;
  };
  const pushBytes = (b: Uint8Array) => {
    chunks.push(b);
    bytePos += b.length;
  };

  pushStr("%PDF-1.4\n%\xFF\xFF\xFF\xFF\n");

  offsets.push(bytePos);
  pushStr("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");

  offsets.push(bytePos);
  pushStr("2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n");

  offsets.push(bytePos);
  pushStr(
    `3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pageW.toFixed(2)} ${pageH.toFixed(2)}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>\nendobj\n`
  );

  offsets.push(bytePos);
  pushStr(
    `4 0 obj\n<< /Type /XObject /Subtype /Image /Width ${widthPx} /Height ${heightPx} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpegBytes.length} >>\nstream\n`
  );
  pushBytes(jpegBytes);
  pushStr("\nendstream\nendobj\n");

  const contentStream = `q\n${pageW.toFixed(2)} 0 0 ${pageH.toFixed(2)} 0 0 cm\n/Im0 Do\nQ\n`;
  offsets.push(bytePos);
  pushStr(`5 0 obj\n<< /Length ${contentStream.length} >>\nstream\n${contentStream}endstream\nendobj\n`);

  const xrefPos = bytePos;
  pushStr(`xref\n0 ${offsets.length}\n0000000000 65535 f \n`);
  for (let i = 1; i < offsets.length; i += 1) {
    pushStr(`${String(offsets[i]).padStart(10, "0")} 00000 n \n`);
  }
  pushStr(`trailer\n<< /Size ${offsets.length} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF`);

  const totalLen = chunks.reduce((acc, c) => acc + c.length, 0);
  const out = new Uint8Array(totalLen);
  let cursor = 0;
  for (const c of chunks) {
    out.set(c, cursor);
    cursor += c.length;
  }
  return out;
}

export function buildUtilityReceiptPdfFilename(
  brandName: string,
  txn: UtilityTransactionRecord
): string {
  const safeBrand = brandName.replace(/[^A-Za-z0-9]/g, "") || "Near4You";
  const ref = (txn.order_id || txn.wallet_debit_txn_id || "RECEIPT").replace(/[^A-Za-z0-9_-]/g, "");
  return `${safeBrand}_Utility_Receipt_${ref}.pdf`;
}

export async function generateUtilityReceiptPdfBlob(
  opts: UtilityReceiptPdfOptions
): Promise<{ blob: Blob; filename: string }> {
  const {
    transaction: t,
    brandName,
    primaryColor = "#A20A3A",
    secondaryColor = "#FF9933",
    supportPhone,
    supportEmail,
    website,
  } = opts;

  const width = 1240;
  const height = 1754;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    throw new Error("Canvas rendering context unavailable in this browser.");
  }

  // White A4 background
  ctx.fillStyle = "#FFFFFF";
  ctx.fillRect(0, 0, width, height);

  // Header band
  const headerGrad = ctx.createLinearGradient(0, 0, width, 180);
  headerGrad.addColorStop(0, primaryColor);
  headerGrad.addColorStop(0.65, "#BA243D");
  headerGrad.addColorStop(1, secondaryColor);
  ctx.fillStyle = headerGrad;
  ctx.fillRect(0, 0, width, 180);

  ctx.fillStyle = "#FFFFFF";
  ctx.font = "bold 44px sans-serif";
  ctx.fillText(brandName || "Near4You", 70, 82);
  ctx.font = "bold 24px sans-serif";
  ctx.fillStyle = "rgba(255,255,255,0.92)";
  ctx.fillText("UTILITY BILL PAYMENT RECEIPT", 70, 128);

  const statusUp =
    t.reversal_status === "REVERSED" ? "REVERSED" : (t.bbps_status || "PENDING").toUpperCase();
  ctx.textAlign = "right";
  ctx.font = "bold 28px sans-serif";
  ctx.fillStyle = "#FFFFFF";
  ctx.fillText(`STATUS: ${statusUp}`, width - 70, 96);
  ctx.font = "20px monospace";
  ctx.fillText(t.order_id, width - 70, 134);
  ctx.textAlign = "left";

  // Summary Box
  ctx.fillStyle = "#FAF8F9";
  ctx.strokeStyle = "#E6E1E4";
  ctx.lineWidth = 2;
  ctx.fillRect(60, 220, width - 120, 180);
  ctx.strokeRect(60, 220, width - 120, 180);

  ctx.fillStyle = "#5C5559";
  ctx.font = "bold 18px sans-serif";
  ctx.fillText("BILLER / SERVICE", 90, 265);
  ctx.fillText("PAYMENT DATE & TIME", 680, 265);

  ctx.fillStyle = "#1E1B1C";
  ctx.font = "bold 28px sans-serif";
  ctx.fillText(String(t.biller_name || "-").slice(0, 36), 90, 310);
  ctx.font = "22px sans-serif";
  ctx.fillStyle = "#5C5559";
  ctx.fillText(t.category_name || t.service_name || "Utility", 90, 348);

  ctx.fillStyle = "#1E1B1C";
  ctx.font = "bold 26px sans-serif";
  ctx.fillText(fmtIstDateTime(t.updated_at || t.created_at), 680, 310);
  ctx.fillStyle = primaryColor;
  ctx.font = "bold 34px sans-serif";
  ctx.fillText(`Total Debit: ${fmtInr(t.total_debit)}`, 680, 362);

  // Detail Rows
  const rows: Array<[string, string]> = [
    ["Company", t.company_name || brandName],
    ["Retailer Name", t.retailer_name || "Retailer Partner"],
    ["Retailer ID", t.retailer_code || (t.user_ref_id ? `RT-${t.user_ref_id}` : "--")],
    ["Transaction ID (Order ID)", t.order_id],
    ["Wallet Txn ID", t.wallet_debit_txn_id || "--"],
    ["Provider Reference", t.bbps_operator_id || t.bbps_txn_id || "--"],
    ["Service Category", t.category_name || "--"],
    ["Biller Name", t.biller_name || "--"],
    ["Customer Name", t.customer_name || "--"],
    ["Customer Reference (Masked)", t.masked_identifier || "--"],
    ["Bill Reference / Number", t.bill_number || "--"],
    ["Bill Date", t.bill_date || "--"],
    ["Due Date", t.due_date || "--"],
    ["Bill Amount", fmtInr(t.bill_amount)],
    ["Convenience Fee", fmtInr(t.service_charge)],
    ["Applicable GST", fmtInr(t.gst_amount)],
    ["Total Wallet Debit", fmtInr(t.total_debit)],
    ["Payment Status", statusUp],
  ];

  if (typeof t.wallet_balance_before === "number") {
    rows.push(["Wallet Balance Before", fmtInr(t.wallet_balance_before)]);
  }
  if (typeof (t.wallet_balance_after ?? t.balance_after_debit) === "number") {
    rows.push([
      "Wallet Balance After",
      fmtInr(t.wallet_balance_after ?? t.balance_after_debit),
    ]);
  }
  if (t.reversal_status === "REVERSED" && t.reversal_txn_id) {
    rows.push(["Reversal Reference", `${t.reversal_txn_id} (${fmtInr(t.reversal_amount)})`]);
  }

  let y = 460;
  for (let i = 0; i < rows.length; i += 1) {
    const [label, value] = rows[i];
    if (i % 2 === 0) {
      ctx.fillStyle = "#FAF8F9";
      ctx.fillRect(60, y - 34, width - 120, 48);
    }
    ctx.fillStyle = "#5C5559";
    ctx.font = "bold 21px sans-serif";
    ctx.fillText(label, 84, y);
    ctx.textAlign = "right";
    ctx.fillStyle = label === "Total Wallet Debit" ? primaryColor : "#1E1B1C";
    ctx.font = label === "Total Wallet Debit" ? "bold 24px sans-serif" : "bold 21px sans-serif";
    ctx.fillText(String(value).slice(0, 48), width - 84, y);
    ctx.textAlign = "left";
    y += 50;
  }

  // Footer
  ctx.fillStyle = primaryColor;
  ctx.fillRect(0, height - 120, width, 120);
  ctx.textAlign = "center";
  ctx.fillStyle = "#FFFFFF";
  ctx.font = "bold 24px sans-serif";
  ctx.fillText(`Thank you for using ${brandName}!`, width / 2, height - 68);
  ctx.font = "19px sans-serif";
  const supportLine = [supportPhone, supportEmail, website].filter(Boolean).join("  |  ");
  ctx.fillText(
    supportLine || "This is a system-generated receipt.",
    width / 2,
    height - 32
  );

  const dataUrl = canvas.toDataURL("image/jpeg", 0.92);
  const b64 = dataUrl.split(",")[1] || "";
  const binStr = atob(b64);
  const jpegBytes = new Uint8Array(binStr.length);
  for (let i = 0; i < binStr.length; i += 1) {
    jpegBytes[i] = binStr.charCodeAt(i);
  }

  const pdfBytes = wrapJpegBytesInA4Pdf(jpegBytes, width, height);
  const arrayBuf = pdfBytes.buffer.slice(
    pdfBytes.byteOffset,
    pdfBytes.byteOffset + pdfBytes.byteLength
  ) as ArrayBuffer;
  return {
    blob: new Blob([arrayBuf], { type: "application/pdf" }),
    filename: buildUtilityReceiptPdfFilename(brandName, t),
  };
}
