"use client";

import React, { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import Image from "next/image";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  CreditCard,
  Download,
  Globe,
  Mail,
  Phone,
  Printer,
  QrCode,
  RefreshCw,
  Share2,
  Store,
  X,
} from "lucide-react";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { BankLogoBadge, CardNetworkBadge } from "@/components/retailer/BankBrandBadge";
import {
  type CardPaymentTransactionReceipt,
  type CreditCardReceiptPayload,
  retailerCardsApi,
} from "@/services/retailer-cards-api";

export interface CreditCardReceiptCardProps {
  transaction?: CardPaymentTransactionReceipt | null;
  receiptPayload?: CreditCardReceiptPayload | null;
  loading?: boolean;
  isPublicVerification?: boolean;
}

function formatIstParts(isoStr?: string | null) {
  try {
    const d = isoStr ? new Date(isoStr) : new Date();
    if (Number.isNaN(d.getTime())) {
      return { date: "--", time: "--", dateTime: "--" };
    }
    const date = d.toLocaleDateString("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
    });
    const time = d.toLocaleTimeString("en-IN", {
      timeZone: "Asia/Kolkata",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    });
    return { date, time, dateTime: `${date}, ${time}` };
  } catch {
    return { date: "--", time: "--", dateTime: "--" };
  }
}

function extractFilenameFromHeader(header: string, fallback: string): string {
  const match = /filename\*?=(?:UTF-8'')?["']?([^;"'\n]+)["']?/i.exec(header || "");
  return match?.[1]?.trim() || fallback;
}

function maskLast4(val?: string | null): string {
  const s = String(val || "").trim();
  const digits = s.replace(/\D/g, "");
  if (digits.length >= 4) {
    return `XXXX XXXX XXXX ${digits.slice(-4)}`;
  }
  return s || "XXXX XXXX XXXX ----";
}

function formatInr(amount: number): string {
  return `₹${(Number.isFinite(amount) ? amount : 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function CreditCardReceiptCard({
  transaction,
  receiptPayload,
  loading = false,
  isPublicVerification = false,
}: CreditCardReceiptCardProps) {
  const branding = useCompanyBranding();
  const [logoFailed, setLogoFailed] = useState(false);
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const [actionToast, setActionToast] = useState<{ type: "ok" | "err"; msg: string } | null>(null);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [sharingReceipt, setSharingReceipt] = useState(false);

  const showNotice = useCallback((type: "ok" | "err", msg: string) => {
    setActionToast({ type, msg });
    setTimeout(() => {
      setActionToast((prev) => (prev?.msg === msg ? null : prev));
    }, 3500);
  }, []);

  const t = receiptPayload?.transaction;
  if (!transaction && !t) return null;

  const orderId = t?.order_id || transaction?.order_id || "";
  const tid = t?.tid || transaction?.tid || transaction?.order_id || "";
  const statusUp = String(t?.status || transaction?.status || "PENDING").toUpperCase();
  const walletDebitStatus = String(
    t?.wallet_debit_status || transaction?.wallet_debit_status || "NOT_STARTED"
  ).toUpperCase();
  const reversalStatus = String(
    t?.reversal_status || transaction?.reversal_status || "NONE"
  ).toUpperCase();

  const isSuccess = statusUp === "SUCCESS";
  const isPending =
    statusUp === "PENDING" ||
    statusUp === "INITIATED" ||
    statusUp === "PROCESSING" ||
    statusUp === "TIMEOUT" ||
    statusUp === "PENDING_PROVIDER";
  const isReversed = statusUp === "REVERSED" || reversalStatus === "REVERSED";
  const isRefundPending = !isSuccess && !isPending && walletDebitStatus === "SUCCESS" && !isReversed;

  const headline =
    t?.status_headline ||
    (isSuccess
      ? "Payment Successful"
      : isPending
        ? "Payment Pending Confirmation"
        : isReversed
          ? "Payment Failed & Reversed"
          : isRefundPending
            ? "Payment Failed (Refund Pending)"
            : "Payment Failed (No Wallet Debit)");

  const statusDetail =
    t?.status_message ||
    transaction?.status_message ||
    (isSuccess
      ? "Your credit card bill payment has been completed successfully."
      : isPending
        ? "Awaiting final payment confirmation from the card issuer / provider."
        : isReversed
          ? "Payment failed and the debited amount has been refunded."
          : isRefundPending
            ? "Payment failed after debit. Refund reversal is pending confirmation."
            : "Payment could not be completed. No amount was debited.");

  const cardHolderName = t?.card_name || transaction?.card_name || "Cardholder";
  const maskedCardNo = maskLast4(t?.masked_card_no || transaction?.masked_card_no);
  const bankName = t?.bank_name || transaction?.bank_name || "Credit Card Issuer";
  const bankShortCode = t?.bank_short_code ?? transaction?.bank_short_code;
  const cardType = t?.card_type || transaction?.card_type || "Credit Card";
  const cardRefId = t?.card_ref_id ?? transaction?.card_ref_id;
  const providerRef = t?.provider_ref || transaction?.provider_ref || "—";
  const paymentMode = String(t?.payment_mode || transaction?.payment_mode || "SINGLE").toUpperCase();

  const billAmt = Number(t?.bill_amount ?? transaction?.bill_amount ?? 0);
  const serviceFee = Number(t?.service_charge ?? transaction?.service_charge ?? 0);
  const gstAmt = Number(t?.gst_amount ?? transaction?.gst_amount ?? 0);
  const otherCharges = Number(t?.other_charges ?? transaction?.other_charges ?? 0);
  const totalPaid = Number(
    t?.total_payable ?? transaction?.total_payable ?? billAmt + serviceFee + gstAmt + otherCharges
  );

  const ist = formatIstParts(t?.confirmed_at || transaction?.confirmed_at);
  const txDateTime = t?.date_time || ist.dateTime;

  const retailerName =
    t?.retailer_name || transaction?.retailer_name || "Retailer Partner";
  const retailerId =
    t?.retailer_id || transaction?.retailer_code || "--";
  const isMock = Boolean(t?.is_mock ?? transaction?.is_mock);

  const brandInfo = receiptPayload?.brand;
  const brandDisplayName = brandInfo?.display_name || branding?.display_name || "Near4You";
  const brandLogoUrl =
    brandInfo?.logo_url || branding?.logo_url || "/branding/logo_transparent.png";
  const brandTagline = brandInfo?.tagline || null;
  const primaryColor = brandInfo?.primary_colour || branding?.primary_colour || "#A20A3A";
  const secondaryColor = brandInfo?.secondary_colour || "#F97316";

  const supportPhone = brandInfo?.support_phone || null;
  const supportEmail = brandInfo?.support_email || null;
  const website = brandInfo?.website || branding?.website || null;

  const verifyUrl = receiptPayload?.verification?.verify_url || "";
  const qrDataUri = receiptPayload?.verification?.qr_data_uri || "";
  const pdfFilename =
    receiptPayload?.pdf_filename ||
    `${brandDisplayName.replace(/[^A-Za-z0-9]/g, "") || "Near4You"}_CreditCard_Receipt_${(tid || orderId).replace(/[^A-Za-z0-9_-]/g, "")}.pdf`;

  const handleCopy = async (val: string, fieldKey: string, label: string) => {
    if (!val || val === "—" || val === "--") return;
    try {
      await navigator.clipboard.writeText(val);
      setCopiedField(fieldKey);
      showNotice("ok", `${label} copied!`);
      setTimeout(() => setCopiedField(null), 1800);
    } catch {
      showNotice("err", "Unable to copy to clipboard.");
    }
  };

  const handlePrint = () => {
    try {
      window.print();
    } catch {
      showNotice("err", "Unable to open print dialog.");
    }
  };

  const handleDownloadPdf = async () => {
    if (!orderId) return;
    setDownloadingPdf(true);
    try {
      const { blob, contentDisposition } = await retailerCardsApi.downloadReceiptPdf(orderId);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = extractFilenameFromHeader(contentDisposition, pdfFilename);
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showNotice("ok", "PDF receipt downloaded.");
    } catch {
      showNotice("err", "Unable to generate PDF receipt right now.");
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleShareReceipt = async () => {
    if (!orderId) return;
    setSharingReceipt(true);
    try {
      const shareText = [
        `${brandDisplayName} Credit Card Payment Receipt`,
        `Status: ${statusUp}`,
        `Bank: ${bankName} (${cardType})`,
        `Card: ${maskedCardNo}`,
        `Amount: ${formatInr(totalPaid)}`,
        `TID: ${tid}`,
        `Order ID: ${orderId}`,
      ].join(" | ");

      if (typeof navigator !== "undefined" && typeof navigator.share === "function") {
        if (!isPublicVerification && typeof navigator.canShare === "function") {
          try {
            const { blob } = await retailerCardsApi.downloadReceiptPdf(orderId);
            const pdfFile = new File([blob], pdfFilename, { type: "application/pdf" });
            if (navigator.canShare({ files: [pdfFile] })) {
              await navigator.share({
                title: "Credit Card Payment Receipt",
                text: shareText,
                files: [pdfFile],
              });
              showNotice("ok", "Receipt shared successfully.");
              return;
            }
          } catch (err: unknown) {
            if ((err as { name?: string })?.name === "AbortError") return;
          }
        }

        try {
          await navigator.share({
            title: "Credit Card Payment Receipt",
            text: shareText,
            ...(verifyUrl ? { url: verifyUrl } : {}),
          });
          showNotice("ok", "Receipt link shared successfully.");
          return;
        } catch (err: unknown) {
          if ((err as { name?: string })?.name === "AbortError") return;
        }
      }

      const copyTarget =
        verifyUrl || `${brandDisplayName} Credit Card Receipt | Order ID: ${orderId} | TID: ${tid}`;
      await navigator.clipboard.writeText(copyTarget);
      showNotice(
        "ok",
        verifyUrl ? "Secure receipt verification link copied!" : "Receipt reference copied!"
      );
    } catch {
      showNotice("err", "Unable to share receipt right now.");
    } finally {
      setSharingReceipt(false);
    }
  };

  return (
    <div
      data-testid="credit-card-receipt-card"
      className="relative w-full box-border bg-white rounded-3xl border border-slate-200 shadow-xl overflow-x-hidden text-slate-900"
    >
      {/* Decorative Burgundy & Orange Wave Accents */}
      <div className="absolute top-0 left-0 w-20 sm:w-28 h-14 sm:h-20 pointer-events-none z-0 overflow-hidden rounded-tl-3xl">
        <svg viewBox="0 0 140 120" fill="none" className="w-full h-full">
          <path d="M0 0H140C92 10 34 45 0 120V0Z" fill={primaryColor} />
        </svg>
      </div>
      <div className="absolute top-0 right-0 w-20 sm:w-24 h-14 sm:h-20 pointer-events-none z-0 overflow-hidden rounded-tr-3xl">
        <svg viewBox="0 0 120 120" fill="none" className="w-full h-full">
          <path d="M120 0V110C106 60 72 20 0 0H120Z" fill={secondaryColor} />
        </svg>
      </div>

      {/* Inline Action Toast */}
      {actionToast && (
        <div
          className={`fixed bottom-5 left-1/2 -translate-x-1/2 z-[1500] px-4 py-2 rounded-full shadow-lg text-xs font-bold flex items-center gap-2 border no-print ${
            actionToast.type === "ok"
              ? "bg-emerald-600 text-white border-emerald-400"
              : "bg-rose-600 text-white border-rose-400"
          }`}
        >
          {actionToast.type === "ok" ? <Check className="w-3.5 h-3.5" /> : <AlertCircle className="w-3.5 h-3.5" />}
          <span>{actionToast.msg}</span>
        </div>
      )}

      {/* 1. Receipt Header & Branding */}
      <div className="relative z-10 pt-3 pb-2 px-10 sm:px-8 text-center border-b border-orange-200/80">
        <div className="inline-flex items-center justify-center gap-2 px-3 py-1 rounded-xl bg-white/95 border border-slate-100 shadow-xs">
          {!logoFailed && brandLogoUrl ? (
            <Image
              src={brandLogoUrl}
              alt={brandDisplayName}
              width={28}
              height={28}
              unoptimized
              onError={() => setLogoFailed(true)}
              className="h-7 w-7 object-contain"
            />
          ) : (
            <span
              className="w-7 h-7 rounded-lg flex items-center justify-center text-white font-black text-xs"
              style={{ backgroundColor: primaryColor }}
            >
              {brandDisplayName.charAt(0).toUpperCase()}
            </span>
          )}
          <span
            className="text-lg sm:text-xl font-black tracking-tight leading-none"
            style={{ color: primaryColor }}
          >
            {brandDisplayName}
          </span>
        </div>

        {brandTagline && (
          <p className="text-[10px] font-medium text-slate-500 mt-1 leading-tight">{brandTagline}</p>
        )}

        <div className="mt-1.5 flex items-center justify-center gap-2 flex-wrap">
          <h2 className="text-xs sm:text-sm font-extrabold tracking-[0.12em] uppercase text-slate-900">
            CREDIT CARD PAYMENT RECEIPT
          </h2>
          {isMock && (
            <span
              data-testid="cc-receipt-test-badge"
              className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300"
            >
              TEST MODE
            </span>
          )}
        </div>
      </div>

      {/* Main Content */}
      <div className="relative z-10 p-3 sm:px-5 sm:py-3 space-y-2.5">
        {/* 2. Status Banner (strictly distinguishes SUCCESS, PENDING, REVERSED, REFUND PENDING, FAILED NO DEBIT) */}
        <div
          data-testid="cc-receipt-status-banner"
          className={`rounded-xl border px-3.5 py-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2 ${
            isSuccess
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : isPending
                ? "bg-amber-50 border-amber-200 text-amber-900"
                : isReversed
                  ? "bg-violet-50 border-violet-200 text-violet-900"
                  : "bg-rose-50 border-rose-200 text-rose-900"
          }`}
        >
          <div className="flex items-start sm:items-center gap-2.5 min-w-0">
            <div
              className={`w-8 h-8 rounded-full flex items-center justify-center text-white shrink-0 shadow-xs ${
                isSuccess
                  ? "bg-emerald-600"
                  : isPending
                    ? "bg-amber-500"
                    : isReversed
                      ? "bg-violet-600"
                      : "bg-rose-600"
              }`}
            >
              {isSuccess ? (
                <CheckCircle2 className="w-5 h-5" />
              ) : isPending ? (
                <Clock className="w-5 h-5" />
              ) : (
                <AlertCircle className="w-5 h-5" />
              )}
            </div>
            <div className="min-w-0">
              <h3 className="text-sm sm:text-[15px] font-extrabold leading-tight">{headline}</h3>
              <p className="text-[11px] sm:text-xs opacity-90 leading-snug">{statusDetail}</p>
            </div>
          </div>

          <span
            data-testid="cc-receipt-status-pill"
            className={`self-start sm:self-center px-2.5 py-0.5 rounded-full text-[11px] font-extrabold tracking-wide text-white shrink-0 ${
              isSuccess
                ? "bg-emerald-600"
                : isPending
                  ? "bg-amber-600"
                  : isReversed
                    ? "bg-violet-600"
                    : "bg-rose-600"
            }`}
          >
            {statusUp}
          </span>
        </div>

        {/* 3. Payment Summary Strip */}
        <div className="rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2.5">
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-2.5 sm:gap-3 items-center">
            <div className="min-w-0">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 leading-none">
                Card Issuer &amp; Network
              </p>
              <div className="mt-1 flex items-center gap-2 min-w-0">
                <BankLogoBadge bankName={bankName} shortCode={bankShortCode} size="sm" />
                <div className="min-w-0">
                  <p className="text-xs font-bold text-slate-900 truncate leading-tight">
                    {bankName}
                  </p>
                  <div className="flex items-center gap-1 mt-0.5">
                    <CardNetworkBadge cardType={cardType} />
                  </div>
                </div>
              </div>
            </div>

            <div className="min-w-0">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 leading-none">
                Cardholder &amp; Card No.
              </p>
              <p className="mt-1 text-xs font-bold text-slate-900 truncate leading-tight">
                {cardHolderName}
              </p>
              <p
                data-testid="cc-receipt-masked-card"
                className="text-xs font-extrabold font-mono text-slate-700 leading-tight"
              >
                {maskedCardNo}
              </p>
            </div>

            <div className="min-w-0">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 leading-none">
                {isSuccess ? "Total Paid" : "Attempted Amount"}
              </p>
              <p
                className="mt-0.5 text-base sm:text-lg font-black tabular-nums leading-tight"
                style={{ color: primaryColor }}
              >
                {formatInr(totalPaid)}
              </p>
            </div>

            <div className="min-w-0">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 leading-none">
                Date &amp; Time (IST)
              </p>
              <p className="mt-1 text-xs font-bold text-slate-900 leading-tight">{txDateTime}</p>
            </div>
          </div>
        </div>

        {/* 4. Retailer Information Section */}
        <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 shadow-xs">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 shrink-0">
              <span
                className="w-5 h-5 rounded-md flex items-center justify-center text-white shrink-0"
                style={{ backgroundColor: primaryColor }}
              >
                <Store className="w-3 h-3" />
              </span>
              <h4 className="text-[11px] sm:text-xs font-extrabold uppercase tracking-wide text-slate-900">
                Retailer Information
              </h4>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 sm:gap-6 flex-1 sm:max-w-xl">
              <div className="flex items-center justify-between sm:justify-end gap-2 min-w-0">
                <span className="text-slate-500 font-medium text-[11px] shrink-0">Retailer Name:</span>
                <span className="font-bold text-slate-900 truncate">{retailerName}</span>
              </div>
              <div className="flex items-center justify-between sm:justify-end gap-2 min-w-0">
                <span className="text-slate-500 font-medium text-[11px] shrink-0">Retailer ID:</span>
                <span className="font-bold font-mono text-slate-900 break-all">{retailerId}</span>
              </div>
            </div>
          </div>
        </div>

        {/* 5 & 6. Transaction Details + Payment Breakdown Beside QR Verification */}
        <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-stretch">
          {/* Transaction Details & Payment Breakdown */}
          <div className="md:col-span-8 lg:col-span-9 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 shadow-xs space-y-2">
            <div className="flex items-center justify-between pb-1 border-b border-slate-100">
              <h4
                className="text-[11px] sm:text-xs font-extrabold uppercase tracking-wide flex items-center gap-1.5"
                style={{ color: primaryColor }}
              >
                <CreditCard className="w-3.5 h-3.5" />
                <span>Transaction Details &amp; Payment Breakdown</span>
              </h4>
              {loading && (
                <span className="text-[11px] text-slate-400 flex items-center gap-1">
                  <RefreshCw className="w-3 h-3 animate-spin" />
                  Syncing...
                </span>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-5 gap-y-0 text-[11px] sm:text-xs">
              <div className="py-1 border-b border-slate-100 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">Transaction ID (TID)</span>
                <div className="flex items-center gap-1 min-w-0">
                  <span data-testid="cc-receipt-tid" className="font-bold font-mono text-slate-900 break-all text-right">
                    {tid || "--"}
                  </span>
                  {tid && (
                    <button
                      type="button"
                      onClick={() => void handleCopy(tid, "tid", "Transaction ID")}
                      aria-label="Copy Transaction ID"
                      className="p-0.5 rounded hover:bg-slate-100 text-slate-500 shrink-0 cursor-pointer no-print"
                    >
                      {copiedField === "tid" ? (
                        <Check className="w-3 h-3 text-emerald-600" />
                      ) : (
                        <Copy className="w-3 h-3" />
                      )}
                    </button>
                  )}
                </div>
              </div>

              <div className="py-1 border-b border-slate-100 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">Order ID</span>
                <span data-testid="cc-receipt-order-id" className="font-semibold font-mono text-slate-900 break-all text-right">
                  {orderId || "--"}
                </span>
              </div>

              <div className="py-1 border-b border-slate-100 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">Card Reference ID</span>
                <span className="font-semibold font-mono text-slate-900 text-right">
                  {cardRefId ? `CARD-${cardRefId}` : "--"}
                </span>
              </div>

              <div className="py-1 border-b border-slate-100 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">Provider Reference</span>
                <span className="font-semibold font-mono text-slate-900 break-all text-right">
                  {providerRef}
                </span>
              </div>

              <div className="py-1 border-b border-slate-100 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">Payment Mode</span>
                <span className="font-bold text-slate-900 text-right">
                  {paymentMode} ({isMock ? "TEST / MOCK" : "LIVE"})
                </span>
              </div>

              <div className="py-1 border-b border-slate-100 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">Wallet / Refund Status</span>
                <span className="font-semibold text-slate-900 text-right">
                  {walletDebitStatus} / {reversalStatus}
                </span>
              </div>

              <div className="py-1 border-b border-slate-100 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">Bill Amount</span>
                <span className="font-bold text-slate-900 tabular-nums text-right">{formatInr(billAmt)}</span>
              </div>

              <div className="py-1 border-b border-slate-100 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">Service Fee</span>
                <span className="font-semibold text-slate-900 tabular-nums text-right">{formatInr(serviceFee)}</span>
              </div>

              <div className="py-1 border-b border-slate-100 sm:border-b-0 flex items-center justify-between gap-2 min-w-0">
                <span className="text-slate-500 shrink-0">GST &amp; Other Charges</span>
                <span className="font-semibold text-slate-900 tabular-nums text-right">
                  {formatInr(gstAmt + otherCharges)}
                </span>
              </div>

              <div className="py-1 flex items-center justify-between gap-2 min-w-0">
                <span className="font-bold text-slate-800 shrink-0">Total Amount Paid</span>
                <span className="font-black tabular-nums text-right" style={{ color: primaryColor }}>
                  {formatInr(totalPaid)}
                </span>
              </div>
            </div>
          </div>

          {/* QR Verification Panel (only shows genuine QR when verification endpoint payload exists) */}
          <div className="md:col-span-4 lg:col-span-3 rounded-xl border border-slate-200 bg-slate-50/80 px-3 py-2.5 flex flex-col items-center justify-center text-center">
            <div
              className="flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wide mb-1.5"
              style={{ color: primaryColor }}
            >
              <QrCode className="w-3.5 h-3.5" />
              <span>Verify Receipt</span>
            </div>

            {qrDataUri ? (
              <div className="p-1.5 bg-white rounded-xl border border-slate-200 shadow-xs">
                <Image
                  src={qrDataUri}
                  alt={`Verification QR for ${orderId}`}
                  width={112}
                  height={112}
                  unoptimized
                  className="w-24 h-24 sm:w-28 sm:h-28 object-contain"
                />
              </div>
            ) : loading ? (
              <div className="w-24 h-24 sm:w-28 sm:h-28 rounded-xl bg-slate-200 animate-pulse" />
            ) : (
              <div className="w-full p-2.5 rounded-xl bg-white border border-dashed border-slate-300 text-[11px] text-slate-500">
                Verification Reference:
                <p className="font-mono font-bold text-slate-800 mt-1 break-all">{orderId}</p>
              </div>
            )}

            <p className="text-[11px] font-bold text-slate-800 mt-1.5 leading-tight">
              {qrDataUri ? "Scan QR to verify" : "Transaction Reference"}
            </p>
            <p className="text-[10px] text-slate-500 mt-0.5 break-all font-mono leading-tight">
              {orderId}
            </p>
          </div>
        </div>

        {/* 7. Share, Print & Download PDF Actions */}
        {!isPublicVerification && (
          <div className="pt-0.5 flex flex-col sm:flex-row items-stretch sm:items-center justify-center gap-2.5 no-print">
            <button
              type="button"
              onClick={() => void handleShareReceipt()}
              disabled={sharingReceipt}
              data-testid="cc-receipt-share-btn"
              className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-full text-xs sm:text-[13px] font-bold bg-white border-2 hover:bg-rose-50/60 transition-all disabled:opacity-60 cursor-pointer"
              style={{ color: primaryColor, borderColor: primaryColor }}
            >
              <Share2 className="w-3.5 h-3.5" />
              <span>{sharingReceipt ? "Sharing..." : "Share Receipt"}</span>
            </button>

            <button
              type="button"
              onClick={handlePrint}
              data-testid="cc-receipt-print-btn"
              className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-full text-xs sm:text-[13px] font-bold bg-slate-100 hover:bg-slate-200 text-slate-800 border border-slate-300 transition-all cursor-pointer"
            >
              <Printer className="w-3.5 h-3.5" />
              <span>Print Receipt</span>
            </button>

            <button
              type="button"
              onClick={() => void handleDownloadPdf()}
              disabled={downloadingPdf}
              data-testid="cc-receipt-download-pdf-btn"
              className="inline-flex items-center justify-center gap-2 px-5 py-2 rounded-full text-xs sm:text-[13px] font-bold text-white shadow-md hover:opacity-95 transition-all disabled:opacity-60 cursor-pointer"
              style={{
                background: `linear-gradient(120deg, ${primaryColor} 0%, #EA580C 60%, ${secondaryColor} 100%)`,
              }}
            >
              <Download className="w-3.5 h-3.5" />
              <span>{downloadingPdf ? "Generating PDF..." : "Download PDF"}</span>
            </button>
          </div>
        )}
      </div>

      {/* Footer */}
      <footer
        className="relative z-10 text-white px-4 sm:px-6 py-2.5 text-center"
        style={{
          background: `linear-gradient(135deg, ${primaryColor} 0%, #880E32 65%, ${secondaryColor} 145%)`,
        }}
      >
        <p className="text-xs sm:text-sm font-extrabold tracking-tight leading-tight">
          Thank you for using {brandDisplayName}!
        </p>

        {(supportPhone || supportEmail || website) && (
          <div className="mt-1 flex flex-wrap items-center justify-center gap-x-4 gap-y-0.5 text-[11px] text-white/90">
            {supportPhone && (
              <a href={`tel:${supportPhone}`} className="inline-flex items-center gap-1 hover:underline">
                <Phone className="w-3 h-3" />
                <span>{supportPhone}</span>
              </a>
            )}
            {supportEmail && (
              <a href={`mailto:${supportEmail}`} className="inline-flex items-center gap-1 hover:underline">
                <Mail className="w-3 h-3" />
                <span>{supportEmail}</span>
              </a>
            )}
            {website && (
              <a
                href={website.startsWith("http") ? website : `https://${website}`}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 hover:underline"
              >
                <Globe className="w-3 h-3" />
                <span>{website.replace(/^https?:\/\//i, "")}</span>
              </a>
            )}
          </div>
        )}
      </footer>
    </div>
  );
}

export interface CreditCardReceiptModalProps {
  open: boolean;
  transaction: CardPaymentTransactionReceipt | null;
  onClose: () => void;
}

export function CreditCardReceiptModal({
  open,
  transaction,
  onClose,
}: CreditCardReceiptModalProps) {
  const [payload, setPayload] = useState<CreditCardReceiptPayload | null>(null);
  const [loading, setLoading] = useState(false);

  const orderId = transaction?.order_id || "";

  useEffect(() => {
    if (!open || !orderId) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setLoading(true);
      retailerCardsApi
        .getReceiptData(orderId, controller.signal)
        .then((res) => {
          if (!controller.signal.aborted && res?.transaction) {
            setPayload(res);
          }
        })
        .catch(() => {
          // Graceful fallback to confirmed transaction snapshot
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setLoading(false);
          }
        });
    }, 0);

    return () => {
      clearTimeout(timer);
      controller.abort();
      setPayload(null);
    };
  }, [open, orderId]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  useEffect(() => {
    if (!open || !transaction) return;
    const prevBodyOverflow = document.body.style.overflow;
    const prevHtmlOverflow = document.documentElement.style.overflow;
    document.body.style.overflow = "hidden";
    document.documentElement.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevBodyOverflow;
      document.documentElement.style.overflow = prevHtmlOverflow;
    };
  }, [open, transaction]);

  if (!open || !transaction || typeof document === "undefined") return null;

  return createPortal(
    <div
      data-testid="credit-card-receipt-backdrop"
      className="fixed inset-0 z-[1350] flex items-center justify-center p-3 sm:p-4 box-border bg-slate-950/55 backdrop-blur-sm overflow-hidden"
      role="dialog"
      aria-modal="true"
      aria-label="Credit Card Payment Receipt"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <style>{`
        @media print {
          body > *:not([data-testid="credit-card-receipt-backdrop"]) {
            display: none !important;
          }
          [data-testid="credit-card-receipt-backdrop"] {
            position: static !important;
            background: #ffffff !important;
            padding: 0 !important;
          }
          [data-testid="credit-card-receipt-dialog"] {
            max-height: none !important;
            width: 100% !important;
            box-shadow: none !important;
          }
          .no-print {
            display: none !important;
          }
        }
      `}</style>
      <div
        data-testid="credit-card-receipt-dialog"
        className="relative flex flex-col box-border max-h-[calc(100dvh-24px)] sm:max-h-[calc(100dvh-80px)] rounded-3xl shadow-2xl overflow-hidden"
        style={{
          width: "min(960px, calc(100vw - 32px))",
          boxSizing: "border-box",
        }}
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="Close receipt modal"
          className="absolute right-2.5 top-2.5 z-30 w-8 h-8 sm:w-9 sm:h-9 rounded-full bg-white/95 hover:bg-white border border-slate-200 text-slate-700 shadow-md flex items-center justify-center cursor-pointer no-print"
        >
          <X className="w-4 h-4" />
        </button>

        <div
          data-testid="credit-card-receipt-scroll"
          className="w-full flex-1 min-h-0 overflow-y-auto overflow-x-hidden overscroll-contain rounded-3xl"
        >
          <CreditCardReceiptCard
            transaction={transaction}
            receiptPayload={payload}
            loading={loading}
          />
        </div>
      </div>
    </div>,
    document.body
  );
}
