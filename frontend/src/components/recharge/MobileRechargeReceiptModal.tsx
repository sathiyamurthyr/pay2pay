"use client";

import React, { useCallback, useEffect, useState } from "react";
import Image from "next/image";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  Download,
  Globe,
  Mail,
  Phone,
  QrCode,
  RefreshCw,
  Share2,
  Store,
  X,
} from "lucide-react";
import { OperatorLogo } from "@/components/recharge/OperatorLogo";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import {
  extractApiError,
  mobileRechargeApi,
  type MobileRechargeReceiptPayload,
  type MobileRechargeTransaction,
} from "@/services/mobile-recharge-api";

export interface MobileRechargeReceiptCardProps {
  transaction?: MobileRechargeTransaction | null;
  receiptPayload?: MobileRechargeReceiptPayload | null;
  loading?: boolean;
  onSyncPending?: (orderId: string) => void;
  syncingPending?: boolean;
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

export function MobileRechargeReceiptCard({
  transaction,
  receiptPayload,
  loading = false,
  onSyncPending,
  syncingPending = false,
  isPublicVerification = false,
}: MobileRechargeReceiptCardProps) {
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
  const orderId = t?.order_id || transaction?.order_id || "";
  const tid =
    t?.tid ||
    transaction?.wallet_debit_txn_id ||
    transaction?.vendor_txn_id ||
    transaction?.order_id ||
    "";
  const statusUp = String(t?.status || transaction?.status || "PENDING").toUpperCase();
  const isSuccess = statusUp === "SUCCESS";
  const isPending = statusUp === "PENDING" || statusUp === "INITIATED" || statusUp === "PROCESSING";
  const isReversed = statusUp === "REVERSED" || statusUp === "REFUNDED";

  const serviceMode = String(t?.service_mode || transaction?.service_mode || "PREPAID").toUpperCase();
  const serviceLabel =
    t?.service_type_label || (serviceMode === "POSTPAID" ? "Postpaid Payment" : "Prepaid Recharge");
  const operatorCode = t?.operator_code || transaction?.operator_code || "";
  const operatorName = t?.operator_name || transaction?.operator_name || "Telecom Operator";
  const operatorLogoUrl = t?.logo_url ?? transaction?.logo_url;
  const circleName = t?.circle_name || transaction?.circle_name || "—";
  const operatorRef = t?.operator_ref || transaction?.operator_ref || "—";
  const amountVal = Number(t?.recharge_amount ?? transaction?.recharge_amount ?? 0);
  const rawMobile =
    t?.mobile_number ||
    transaction?.mobile_number ||
    transaction?.masked_mobile ||
    "--";

  const ist = formatIstParts(t?.completed_at || t?.created_at || transaction?.completed_at || transaction?.created_at);
  const txDate = t?.transaction_date || ist.date;
  const txTime = t?.transaction_time || ist.time;
  const txDateTime = t?.date_time || ist.dateTime;

  const retailerName =
    t?.retailer_name || transaction?.retailer_name || "Retailer Partner";
  const retailerId =
    t?.retailer_id ||
    transaction?.retailer_code ||
    (transaction?.user_ref_id ? `RT-${transaction.user_ref_id}` : "--");

  const brandInfo = receiptPayload?.brand;
  const brandDisplayName = brandInfo?.display_name || branding?.display_name || "Near4You";
  const brandLogoUrl =
    brandInfo?.logo_url ||
    branding?.logo_url ||
    "/branding/logo_transparent.png";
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
    `${brandDisplayName.replace(/[^A-Za-z0-9]/g, "") || "Near4You"}_Recharge_Receipt_${(tid || orderId).replace(/[^A-Za-z0-9_-]/g, "")}.pdf`;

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

  const handleDownloadPdf = async () => {
    if (!orderId) return;
    setDownloadingPdf(true);
    try {
      const { blob, contentDisposition } = await mobileRechargeApi.downloadReceiptPdf(orderId);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = extractFilenameFromHeader(contentDisposition, pdfFilename);
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showNotice("ok", "PDF receipt downloaded.");
    } catch (err) {
      showNotice("err", extractApiError(err, "Unable to generate PDF receipt."));
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleShareReceipt = async () => {
    if (!orderId) return;
    setSharingReceipt(true);
    try {
      const shareText = [
        `${brandDisplayName} Mobile Recharge Receipt`,
        `Status: ${statusUp}`,
        `Operator: ${operatorName} (${serviceLabel})`,
        `Mobile: ${rawMobile}`,
        `Amount: ₹${amountVal.toFixed(2)}`,
        `TID: ${tid}`,
        `Order ID: ${orderId}`,
      ].join(" | ");

      if (typeof navigator !== "undefined" && typeof navigator.share === "function") {
        // Prefer native PDF file share when supported by the browser/device
        if (!isPublicVerification && typeof navigator.canShare === "function") {
          try {
            const { blob } = await mobileRechargeApi.downloadReceiptPdf(orderId);
            const pdfFile = new File([blob], pdfFilename, { type: "application/pdf" });
            if (navigator.canShare({ files: [pdfFile] })) {
              await navigator.share({
                title: "Mobile Recharge Receipt",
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
            title: "Mobile Recharge Receipt",
            text: shareText,
            ...(verifyUrl ? { url: verifyUrl } : {}),
          });
          showNotice("ok", "Receipt link shared successfully.");
          return;
        } catch (err: unknown) {
          if ((err as { name?: string })?.name === "AbortError") return;
        }
      }

      // Clipboard fallback (opaque verification URL or non-sensitive receipt reference)
      const copyTarget = verifyUrl || `${brandDisplayName} Receipt | Order ID: ${orderId} | TID: ${tid}`;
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

  if (!transaction && !t) return null;

  return (
    <div
      data-testid="mobile-recharge-receipt-card"
      className="relative w-full bg-white rounded-3xl border border-slate-200 shadow-xl overflow-hidden text-slate-900"
    >
      {/* Decorative Burgundy & Orange Wave Accents */}
      <div className="absolute top-0 left-0 w-28 sm:w-36 h-24 sm:h-28 pointer-events-none z-0 overflow-hidden">
        <svg viewBox="0 0 140 120" fill="none" className="w-full h-full">
          <path d="M0 0H140C92 10 34 45 0 120V0Z" fill={primaryColor} />
        </svg>
      </div>
      <div className="absolute top-0 right-0 w-24 sm:w-32 h-24 sm:h-28 pointer-events-none z-0 overflow-hidden">
        <svg viewBox="0 0 120 120" fill="none" className="w-full h-full">
          <path d="M120 0V110C106 60 72 20 0 0H120Z" fill={secondaryColor} />
        </svg>
      </div>

      {/* Inline Action Toast */}
      {actionToast && (
        <div
          className={`fixed bottom-5 left-1/2 -translate-x-1/2 z-[150] px-4 py-2 rounded-full shadow-lg text-xs font-bold flex items-center gap-2 border ${
            actionToast.type === "ok"
              ? "bg-emerald-600 text-white border-emerald-400"
              : "bg-rose-600 text-white border-rose-400"
          }`}
        >
          {actionToast.type === "ok" ? <Check className="w-3.5 h-3.5" /> : <AlertCircle className="w-3.5 h-3.5" />}
          <span>{actionToast.msg}</span>
        </div>
      )}

      {/* 1. Receipt Header & Branding (Brand Logo + Display Name ONLY — NO company legal details) */}
      <div className="relative z-10 pt-6 pb-4 px-5 sm:px-8 text-center border-b border-orange-200/80">
        <div className="inline-flex items-center justify-center gap-2.5 px-4 py-1.5 rounded-2xl bg-white/95 border border-slate-100 shadow-sm">
          {!logoFailed && brandLogoUrl ? (
            <Image
              src={brandLogoUrl}
              alt={brandDisplayName}
              width={36}
              height={36}
              unoptimized
              onError={() => setLogoFailed(true)}
              className="h-9 w-9 object-contain"
            />
          ) : (
            <span
              className="w-8 h-8 rounded-xl flex items-center justify-center text-white font-black text-sm"
              style={{ backgroundColor: primaryColor }}
            >
              {brandDisplayName.charAt(0).toUpperCase()}
            </span>
          )}
          <span
            className="text-xl sm:text-2xl font-black tracking-tight"
            style={{ color: primaryColor }}
          >
            {brandDisplayName}
          </span>
        </div>

        {brandTagline && (
          <p className="text-[11px] font-medium text-slate-500 mt-1.5">{brandTagline}</p>
        )}

        <div className="mt-3 flex items-center justify-center gap-2 flex-wrap">
          <h2 className="text-sm sm:text-base font-extrabold tracking-[0.14em] uppercase text-slate-900">
            MOBILE RECHARGE RECEIPT
          </h2>
          {(t?.is_mock ?? transaction?.is_mock) && (
            <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">
              DEV MOCK
            </span>
          )}
        </div>
      </div>

      {/* Main Content */}
      <div className="relative z-10 p-4 sm:p-7 space-y-4">
        {/* 2. Success Confirmation (strictly ONLY when backend confirms SUCCESS) */}
        <div
          data-testid="receipt-status-banner"
          className={`rounded-2xl border p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 ${
            isSuccess
              ? "bg-emerald-50 border-emerald-200 text-emerald-900"
              : isPending
                ? "bg-amber-50 border-amber-200 text-amber-900"
                : isReversed
                  ? "bg-violet-50 border-violet-200 text-violet-900"
                  : "bg-rose-50 border-rose-200 text-rose-900"
          }`}
        >
          <div className="flex items-start sm:items-center gap-3.5">
            <div
              className={`w-11 h-11 rounded-full flex items-center justify-center text-white shrink-0 shadow-sm ${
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
                <CheckCircle2 className="w-6 h-6" />
              ) : isPending ? (
                <Clock className="w-6 h-6" />
              ) : (
                <AlertCircle className="w-6 h-6" />
              )}
            </div>
            <div>
              <h3 className="text-base sm:text-lg font-extrabold leading-tight">
                {isSuccess
                  ? "Recharge Successful"
                  : isPending
                    ? "Recharge Pending"
                    : isReversed
                      ? "Transaction Failed & Reversed"
                      : "Recharge Failed"}
              </h3>
              <p className="text-xs sm:text-[13px] opacity-90 mt-0.5">
                {isSuccess
                  ? "Your mobile recharge has been completed successfully."
                  : t?.status_message ||
                    transaction?.customer_message ||
                    "Please check transaction status for latest operator confirmation."}
              </p>
            </div>
          </div>

          <span
            className={`self-start sm:self-center px-3 py-1 rounded-full text-xs font-extrabold tracking-wide text-white shrink-0 ${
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

        {/* 3. Horizontal Recharge Summary */}
        <div className="rounded-2xl bg-slate-50 border border-slate-200 p-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Operator
              </p>
              <div className="mt-1.5 flex items-center gap-2 min-w-0">
                <OperatorLogo
                  operatorCode={operatorCode}
                  operatorName={operatorName}
                  logoUrl={operatorLogoUrl}
                  size="sm"
                />
                <div className="min-w-0">
                  <p className="text-xs sm:text-[13px] font-bold text-slate-900 truncate">
                    {operatorName}
                  </p>
                  <p className="text-[11px] font-medium text-slate-500">{serviceLabel}</p>
                </div>
              </div>
            </div>

            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Mobile Number
              </p>
              <p
                data-testid="receipt-unmasked-mobile"
                className="mt-1.5 text-sm sm:text-base font-extrabold font-mono text-slate-900 break-all"
              >
                {rawMobile}
              </p>
            </div>

            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Recharge Amount
              </p>
              <p
                className="mt-1 text-lg sm:text-xl font-black tabular-nums"
                style={{ color: primaryColor }}
              >
                ₹{amountVal.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </p>
            </div>

            <div className="min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Date &amp; Time
              </p>
              <p className="mt-1.5 text-xs sm:text-[13px] font-bold text-slate-900">{txDateTime}</p>
            </div>
          </div>
        </div>

        {/* 4. Retailer Information Section (ONLY Retailer Name & Retailer ID) */}
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="flex items-center gap-2 pb-2.5 mb-3 border-b border-slate-100">
            <span
              className="w-7 h-7 rounded-lg flex items-center justify-center text-white shrink-0"
              style={{ backgroundColor: primaryColor }}
            >
              <Store className="w-4 h-4" />
            </span>
            <h4 className="text-xs sm:text-sm font-extrabold uppercase tracking-wide text-slate-900">
              Retailer Information
            </h4>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs sm:text-sm">
            <div className="flex sm:block items-center justify-between gap-2">
              <span className="text-slate-500 font-medium block text-xs">Retailer Name</span>
              <span className="font-bold text-slate-900 break-words">{retailerName}</span>
            </div>
            <div className="flex sm:block items-center justify-between gap-2">
              <span className="text-slate-500 font-medium block text-xs">Retailer ID</span>
              <span className="font-bold font-mono text-slate-900 break-all">{retailerId}</span>
            </div>
          </div>
        </div>

        {/* 5 & 6. Transaction Details Beside QR Verification Panel (NO Financial Summary) */}
        <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-stretch">
          {/* Transaction Details */}
          <div className="md:col-span-8 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="flex items-center justify-between pb-2.5 mb-3 border-b border-slate-100">
              <h4
                className="text-xs sm:text-sm font-extrabold uppercase tracking-wide"
                style={{ color: primaryColor }}
              >
                Transaction Details
              </h4>
              {loading && (
                <span className="text-[11px] text-slate-400 flex items-center gap-1">
                  <RefreshCw className="w-3 h-3 animate-spin" />
                  Syncing...
                </span>
              )}
            </div>

            <div className="divide-y divide-slate-100 text-xs sm:text-[13px]">
              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Transaction ID (TID)</span>
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="font-bold font-mono text-slate-900 break-all text-right">
                    {tid || "--"}
                  </span>
                  {tid && (
                    <button
                      type="button"
                      onClick={() => void handleCopy(tid, "tid", "Transaction ID")}
                      aria-label="Copy Transaction ID"
                      className="p-1 rounded hover:bg-slate-100 text-slate-500 shrink-0 cursor-pointer"
                    >
                      {copiedField === "tid" ? (
                        <Check className="w-3.5 h-3.5 text-emerald-600" />
                      ) : (
                        <Copy className="w-3.5 h-3.5" />
                      )}
                    </button>
                  )}
                </div>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Order ID</span>
                <span className="font-semibold font-mono text-slate-900 break-all text-right">
                  {orderId || "--"}
                </span>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Service Type</span>
                <span className="font-bold text-slate-900 text-right">{serviceLabel}</span>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Operator</span>
                <span className="inline-flex items-center gap-1.5 font-bold text-slate-900">
                  <OperatorLogo
                    operatorCode={operatorCode}
                    operatorName={operatorName}
                    logoUrl={operatorLogoUrl}
                    size="xs"
                  />
                  <span>{operatorName}</span>
                </span>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Mobile Number</span>
                <span className="font-bold font-mono text-slate-900 break-all text-right">
                  {rawMobile}
                </span>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Circle</span>
                <span className="font-semibold text-slate-900 text-right">{circleName}</span>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Operator Reference</span>
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="font-semibold font-mono text-slate-900 break-all text-right">
                    {operatorRef}
                  </span>
                  {operatorRef !== "—" && (
                    <button
                      type="button"
                      onClick={() => void handleCopy(operatorRef, "opref", "Operator Reference")}
                      aria-label="Copy Operator Reference"
                      className="p-1 rounded hover:bg-slate-100 text-slate-500 shrink-0 cursor-pointer"
                    >
                      {copiedField === "opref" ? (
                        <Check className="w-3.5 h-3.5 text-emerald-600" />
                      ) : (
                        <Copy className="w-3.5 h-3.5" />
                      )}
                    </button>
                  )}
                </div>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Transaction Status</span>
                <span
                  className={`font-extrabold ${
                    isSuccess
                      ? "text-emerald-700"
                      : isPending
                        ? "text-amber-700"
                        : isReversed
                          ? "text-violet-700"
                          : "text-rose-700"
                  }`}
                >
                  {statusUp}
                </span>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Transaction Date</span>
                <span className="font-semibold text-slate-900 text-right">{txDate}</span>
              </div>

              <div className="py-2 flex items-center justify-between gap-3">
                <span className="text-slate-500 shrink-0">Transaction Time</span>
                <span className="font-semibold text-slate-900 text-right">{txTime}</span>
              </div>
            </div>
          </div>

          {/* 6. QR Verification Panel */}
          <div className="md:col-span-4 rounded-2xl border border-slate-200 bg-slate-50/80 p-4 flex flex-col items-center justify-center text-center">
            <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wide mb-2.5" style={{ color: primaryColor }}>
              <QrCode className="w-4 h-4" />
              <span>Verify Receipt</span>
            </div>

            {qrDataUri ? (
              <div className="p-2 bg-white rounded-xl border border-slate-200 shadow-xs">
                <Image
                  src={qrDataUri}
                  alt={`Verification QR for ${orderId}`}
                  width={144}
                  height={144}
                  unoptimized
                  className="w-32 h-32 sm:w-36 sm:h-36 object-contain"
                />
              </div>
            ) : loading ? (
              <div className="w-32 h-32 rounded-xl bg-slate-200 animate-pulse" />
            ) : (
              <div className="w-full p-3 rounded-xl bg-white border border-dashed border-slate-300 text-[11px] text-slate-500">
                Verification Reference:
                <p className="font-mono font-bold text-slate-800 mt-1 break-all">{orderId}</p>
              </div>
            )}

            <p className="text-xs font-bold text-slate-800 mt-3">Scan QR to verify</p>
            <p className="text-[11px] text-slate-500 mt-0.5 break-all font-mono">{orderId}</p>
          </div>
        </div>

        {/* 8 & 9. Share Receipt & Download PDF Actions */}
        {!isPublicVerification && (
          <div className="pt-2 flex flex-col sm:flex-row items-stretch sm:items-center justify-center gap-3">
            {isPending && onSyncPending && (
              <button
                type="button"
                onClick={() => onSyncPending(orderId)}
                disabled={syncingPending}
                className="inline-flex items-center justify-center gap-2 px-5 py-3 rounded-full text-xs sm:text-sm font-bold bg-amber-500 hover:bg-amber-600 text-white shadow-sm disabled:opacity-60 cursor-pointer"
              >
                <RefreshCw className={`w-4 h-4 ${syncingPending ? "animate-spin" : ""}`} />
                <span>{syncingPending ? "Checking..." : "Check Live Status"}</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => void handleShareReceipt()}
              disabled={sharingReceipt}
              data-testid="receipt-share-btn"
              className="inline-flex items-center justify-center gap-2 px-6 py-3 rounded-full text-xs sm:text-sm font-bold bg-white border-2 hover:bg-rose-50/60 transition-all disabled:opacity-60 cursor-pointer"
              style={{ color: primaryColor, borderColor: primaryColor }}
            >
              <Share2 className="w-4 h-4" />
              <span>{sharingReceipt ? "Sharing..." : "Share Receipt"}</span>
            </button>

            <button
              type="button"
              onClick={() => void handleDownloadPdf()}
              disabled={downloadingPdf}
              data-testid="receipt-download-pdf-btn"
              className="inline-flex items-center justify-center gap-2 px-6 py-3 rounded-full text-xs sm:text-sm font-bold text-white shadow-md hover:opacity-95 transition-all disabled:opacity-60 cursor-pointer"
              style={{
                background: `linear-gradient(120deg, ${primaryColor} 0%, #EA580C 60%, ${secondaryColor} 100%)`,
              }}
            >
              <Download className="w-4 h-4" />
              <span>{downloadingPdf ? "Generating PDF..." : "Download PDF"}</span>
            </button>
          </div>
        )}
      </div>

      {/* 10. Footer (Configured Support Details ONLY + Thank You Message) */}
      <footer
        className="relative z-10 text-white px-5 sm:px-8 py-4 text-center"
        style={{
          background: `linear-gradient(135deg, ${primaryColor} 0%, #880E32 65%, ${secondaryColor} 145%)`,
        }}
      >
        <p className="text-sm font-extrabold tracking-tight">
          Thank you for using {brandDisplayName}!
        </p>

        {(supportPhone || supportEmail || website) && (
          <div className="mt-2 flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-xs text-white/90">
            {supportPhone && (
              <a href={`tel:${supportPhone}`} className="inline-flex items-center gap-1 hover:underline">
                <Phone className="w-3.5 h-3.5" />
                <span>{supportPhone}</span>
              </a>
            )}
            {supportEmail && (
              <a href={`mailto:${supportEmail}`} className="inline-flex items-center gap-1 hover:underline">
                <Mail className="w-3.5 h-3.5" />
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
                <Globe className="w-3.5 h-3.5" />
                <span>{website.replace(/^https?:\/\//i, "")}</span>
              </a>
            )}
          </div>
        )}
      </footer>
    </div>
  );
}

export interface MobileRechargeReceiptModalProps {
  open: boolean;
  transaction: MobileRechargeTransaction | null;
  onClose: () => void;
  onSyncPending?: (orderId: string) => void;
  syncingPending?: boolean;
}

export function MobileRechargeReceiptModal({
  open,
  transaction,
  onClose,
  onSyncPending,
  syncingPending = false,
}: MobileRechargeReceiptModalProps) {
  const [payload, setPayload] = useState<MobileRechargeReceiptPayload | null>(null);
  const [loading, setLoading] = useState(false);

  const orderId = transaction?.order_id || "";

  useEffect(() => {
    if (!open || !orderId) {
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setLoading(true);
      mobileRechargeApi
        .getReceiptData(orderId, controller.signal)
        .then((res) => {
          if (!controller.signal.aborted && res?.transaction) {
            setPayload(res);
          }
        })
        .catch(() => {
          // Graceful fallback to passed transaction snapshot while offline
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

  if (!open || !transaction) return null;

  return (
    <div
      className="fixed inset-0 z-[135] flex items-center justify-center p-2.5 sm:p-4 bg-slate-950/55 backdrop-blur-sm overflow-y-auto"
      role="dialog"
      aria-modal="true"
      aria-label="Mobile Recharge Receipt"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="relative w-full max-w-3xl my-auto">
        <button
          type="button"
          onClick={onClose}
          aria-label="Close receipt modal"
          className="absolute right-3 top-3 z-30 w-9 h-9 rounded-full bg-white/95 hover:bg-white border border-slate-200 text-slate-700 shadow-md flex items-center justify-center cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>

        <MobileRechargeReceiptCard
          transaction={transaction}
          receiptPayload={payload}
          loading={loading}
          onSyncPending={onSyncPending}
          syncingPending={syncingPending}
        />
      </div>
    </div>
  );
}
