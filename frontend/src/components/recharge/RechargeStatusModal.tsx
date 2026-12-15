"use client";

import React, { useEffect, useRef, useState } from "react";
import Image from "next/image";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clock,
  CloudOff,
  Copy,
  Printer,
  RefreshCw,
  X,
} from "lucide-react";
import type { MobileRechargeTransaction } from "@/services/mobile-recharge-api";
import type { UtilityTransactionRecord } from "@/services/utility-bbps-api";
import { notificationSoundService } from "@/services/notification-sound-service";

const formatInr = (val?: number | null) =>
  `₹${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export interface RechargeStatusModalProps {
  transaction?: MobileRechargeTransaction | null;
  utilityTransaction?: UtilityTransactionRecord | null;
  mode?: "RECHARGE" | "UTILITY";
  billerLogo?: React.ReactNode;
  companyLogoUrl?: string | null;
  companyName?: string | null;
  checkingStatus?: boolean;
  onCheckStatus?: () => void;
  onViewReceipt?: () => void;
  onClose: () => void;
}

export function RechargeStatusModal({
  transaction,
  utilityTransaction,
  mode = utilityTransaction ? "UTILITY" : "RECHARGE",
  billerLogo,
  companyLogoUrl,
  companyName,
  checkingStatus = false,
  onCheckStatus,
  onViewReceipt,
  onClose,
}: RechargeStatusModalProps) {
  const [companyLogoFailed, setCompanyLogoFailed] = useState(false);
  const [copied, setCopied] = useState(false);
  const playedSoundForRef = useRef<string | null>(null);

  const brandName = (companyName || "Near4You").trim();
  const logoSrc = (companyLogoUrl || "/branding/logo.svg").trim();
  const showCompanyLogoImg = Boolean(logoSrc && !companyLogoFailed);

  const isUtility = mode === "UTILITY" && Boolean(utilityTransaction);
  const orderId = utilityTransaction?.order_id || transaction?.order_id || "";
  const rawRevStatusUp = String(
    utilityTransaction?.reversal_status || transaction?.reversal_status || ""
  ).toUpperCase();
  const rawStatusUp = isUtility
    ? rawRevStatusUp === "REVERSED"
      ? "REVERSED"
      : String(utilityTransaction?.bbps_status || "FAILED").toUpperCase()
    : String(transaction?.status || "FAILED").toUpperCase();
  const statusUp = rawStatusUp;
  const revStatusUp = rawRevStatusUp;

  const reversalTxnId = utilityTransaction?.reversal_txn_id || transaction?.reversal_txn_id;

  // Only confirm reversal success when backend actually persisted wallet reversal confirmation
  const isReversalConfirmed = Boolean(
    statusUp === "REVERSED" &&
      revStatusUp === "REVERSED" &&
      reversalTxnId &&
      (transaction?.reversal_confirmed === undefined || transaction.reversal_confirmed === true)
  );

  const reversedAmountValue = Number(
    utilityTransaction?.reversal_amount ??
      utilityTransaction?.total_debit ??
      utilityTransaction?.bill_amount ??
      transaction?.reversal_amount ??
      transaction?.total_debit_amount ??
      transaction?.recharge_amount ??
      0
  );

  const rawCustomerMessage = (
    utilityTransaction?.status_message ||
    transaction?.customer_message ||
    transaction?.status_message ||
    ""
  ).trim();

  // Defense-in-depth client guard so vendor-internal balance strings can never display to Retailer
  const containsInternalVendorText =
    /insufficient\s*(balance|fund)|low\s*balance|wallet\s*balance|vendor\s*balance|merchant\s*balance|earthlypath/i.test(
      rawCustomerMessage
    );

  const isSuccess = statusUp === "SUCCESS";
  const isPending = statusUp === "PENDING" || statusUp === "INITIATED";

  const headingText = isUtility
    ? isSuccess
      ? "Utility Payment Successful"
      : isPending
        ? "Pending Verification"
        : isReversalConfirmed
          ? "Payment Failed — Wallet Reversed"
          : "Utility Payment Failed"
    : isSuccess
      ? "Recharge Successful"
      : isPending
        ? "Transaction Pending"
        : isReversalConfirmed
          ? "Transaction Failed & Reversed"
          : "Transaction Failed";

  const calloutTitle = isSuccess
    ? "Payment Completed"
    : isPending
      ? "Operator Confirmation Awaited"
      : transaction?.customer_title && !containsInternalVendorText
        ? transaction.customer_title
        : isUtility
          ? "Payment Declined"
          : "Service Temporary Down";

  const primaryCalloutLine = (() => {
    if (isSuccess) {
      if (isUtility && utilityTransaction) {
        return `${utilityTransaction.biller_name} • ${utilityTransaction.masked_identifier} • ${formatInr(
          utilityTransaction.total_debit
        )}`;
      }
      return `${transaction?.operator_name || ""} • ${transaction?.mobile_number || transaction?.masked_mobile || ""} • ${formatInr(
        transaction?.recharge_amount
      )}`;
    }
    if (isPending) {
      return !containsInternalVendorText && rawCustomerMessage
        ? rawCustomerMessage
        : "Awaiting operator confirmation. Please use Check Final Status shortly.";
    }
    if (containsInternalVendorText || !rawCustomerMessage) {
      return "Service Temporarily Unavailable.";
    }
    const withoutReversalSentence = rawCustomerMessage
      .replace(/Your amount(?:\s+of\s+₹[\d,]+(?:\.\d+)?)?\s+has been reversed to your wallet\.?/gi, "")
      .trim();
    return withoutReversalSentence || "Service Temporarily Unavailable.";
  })();

  const secondaryCalloutLine = (() => {
    if (isReversalConfirmed) {
      return `Your amount of ${formatInr(reversedAmountValue)} has been reversed to your wallet${
        reversalTxnId ? ` (Ref: ${reversalTxnId})` : ""
      }.`;
    }
    if (!isSuccess && !isPending) {
      if (revStatusUp === "REVERSAL_PENDING") {
        return "Wallet reversal verification is in progress. Please check Transaction History.";
      }
      return "Please check Transaction History or contact support if amount was debited.";
    }
    return null;
  })();

  // Play appropriate notification sound once per modal transaction outcome
  useEffect(() => {
    const soundKey = `${isUtility ? "utl" : "mr"}-status-modal-${orderId}-${statusUp}`;
    if (playedSoundForRef.current === soundKey) return;
    playedSoundForRef.current = soundKey;
    if (isSuccess) {
      notificationSoundService.playSuccess(soundKey);
    } else if (isPending) {
      notificationSoundService.playWarning(soundKey);
    } else {
      notificationSoundService.playError(soundKey);
    }
  }, [orderId, statusUp, isSuccess, isPending, isUtility]);

  // Support Escape key dismissal
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const handleCopyTid = async () => {
    if (!orderId) return;
    try {
      await navigator.clipboard.writeText(orderId);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Fallback ignored if clipboard unavailable
    }
  };

  return (
    <div
      className="fixed inset-0 z-[125] flex items-center justify-center p-3 sm:p-4 overflow-hidden bg-slate-950/45 backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-labelledby="recharge-status-modal-title"
      data-testid="recharge-status-modal"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        data-testid="recharge-status-card"
        className="recharge-confirm-modal relative rounded-[24px] sm:rounded-[26px] border border-white/85 transition-all"
        style={{
          background:
            "radial-gradient(circle at 0% 100%, rgba(162, 10, 58, 0.14) 0%, transparent 48%), radial-gradient(circle at 100% 0%, rgba(255, 153, 51, 0.16) 0%, transparent 48%), linear-gradient(155deg, rgba(255,255,255,0.96) 0%, rgba(250,248,249,0.92) 60%, rgba(255,241,238,0.94) 100%)",
          backdropFilter: "blur(26px) saturate(160%)",
          WebkitBackdropFilter: "blur(26px) saturate(160%)",
          boxShadow:
            "0 28px 70px -14px rgba(162, 10, 58, 0.30), 0 0 0 1px rgba(255, 255, 255, 0.65)",
        }}
      >
        {/* 1. Frosted Burgundy-to-Orange Brand Header */}
        <div
          className="relative px-3.5 sm:px-5 py-3 sm:py-3.5 flex items-center justify-between gap-2 text-white border-b border-white/25"
          style={{
            background:
              "linear-gradient(125deg, var(--company-primary, #A20A3A) 0%, #BA243D 55%, var(--company-secondary, #FF9933) 100%)",
          }}
        >
          <div className="flex items-center gap-2 sm:gap-2.5 min-w-0 flex-1">
            <div className="bg-white/95 px-2 sm:px-2.5 py-1 rounded-xl shadow-sm flex items-center gap-1.5 shrink-0">
              {showCompanyLogoImg ? (
                <Image
                  src={logoSrc}
                  alt={brandName}
                  width={22}
                  height={22}
                  unoptimized
                  onError={() => setCompanyLogoFailed(true)}
                  className="w-[22px] h-[22px] object-contain"
                />
              ) : (
                <span
                  className="w-5 h-5 rounded-md flex items-center justify-center text-[11px] font-black text-white"
                  style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
                >
                  {brandName.charAt(0).toUpperCase()}
                </span>
              )}
              <span
                className="text-xs sm:text-[13px] font-extrabold tracking-tight"
                style={{ color: "var(--company-primary, #A20A3A)" }}
              >
                {brandName}
              </span>
            </div>

            <span className="h-5 w-px bg-white/35 shrink-0" aria-hidden="true" />

            <div className="flex items-center gap-2 min-w-0">
              <span className="w-7 h-7 rounded-full bg-white/15 border border-white/25 flex items-center justify-center shrink-0">
                <AlertCircle className="w-4 h-4 text-white" aria-hidden="true" />
              </span>
              <h3
                id="recharge-status-modal-title"
                className="text-[14px] sm:text-[15.5px] font-bold tracking-tight text-white truncate"
              >
                {isUtility ? "Utility Payment Status" : "Recharge Status"}
              </h3>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close recharge status modal"
            className="w-8 h-8 rounded-full bg-white/20 hover:bg-white/30 border border-white/30 text-white flex items-center justify-center transition-colors shrink-0 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 2. Modal Body */}
        <div className="relative px-4 sm:px-6 pt-5 pb-5 sm:pb-6 flex flex-col items-center text-center space-y-4">
          {/* Status Visual Badge */}
          <div
            className={`relative w-[76px] h-[76px] rounded-full flex items-center justify-center border-2 ${
              isSuccess
                ? "bg-emerald-50 border-emerald-200/90 shadow-[0_8px_24px_rgba(22,163,74,0.20)]"
                : isPending
                  ? "bg-amber-50 border-amber-200/90 shadow-[0_8px_24px_rgba(217,119,6,0.20)]"
                  : "bg-rose-50/90 border-rose-200/90 shadow-[0_8px_26px_rgba(225,29,72,0.22)]"
            }`}
          >
            <div
              className={`w-[54px] h-[54px] rounded-full flex items-center justify-center text-white shadow-inner ${
                isSuccess
                  ? "bg-emerald-600"
                  : isPending
                    ? "bg-amber-500"
                    : "bg-gradient-to-br from-[#F43F5E] to-[#DC2626]"
              }`}
            >
              {isSuccess ? (
                <CheckCircle2 className="w-7 h-7 stroke-[2.6]" aria-hidden="true" />
              ) : isPending ? (
                <Clock className="w-7 h-7 stroke-[2.6]" aria-hidden="true" />
              ) : (
                <X className="w-7 h-7 stroke-[3]" aria-hidden="true" />
              )}
            </div>
          </div>

          {/* Primary Status Heading */}
          <h4
            data-testid="recharge-status-heading"
            className="text-lg sm:text-[21px] font-extrabold tracking-tight"
            style={{
              color: isSuccess ? "#14532D" : isPending ? "#78350F" : "#700626",
            }}
          >
            {headingText}
          </h4>

          {/* Original Transaction ID Pill */}
          <div className="w-full max-w-[390px] rounded-2xl border border-[#A20A3A]/15 bg-[#A20A3A]/[0.04] backdrop-blur-sm px-4 py-2.5 shadow-[inset_0_1px_0_rgba(255,255,255,0.8)]">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Transaction ID
            </p>
            <div className="mt-0.5 flex items-center justify-center gap-2">
              <span
                data-testid="recharge-status-tid"
                className="text-xs sm:text-[13.5px] font-extrabold tracking-wide tabular-nums break-all"
                style={{ color: "var(--company-primary, #A20A3A)" }}
              >
                {orderId}
              </span>
              <button
                type="button"
                onClick={handleCopyTid}
                aria-label="Copy Transaction ID"
                title={copied ? "Copied!" : "Copy Transaction ID"}
                className="p-1 rounded-lg hover:bg-[#A20A3A]/10 text-[#A20A3A] transition-colors shrink-0 cursor-pointer"
              >
                {copied ? (
                  <Check className="w-4 h-4 text-emerald-700" aria-hidden="true" />
                ) : (
                  <Copy className="w-4 h-4" aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          {/* Customer-Friendly Message Callout */}
          <div
            data-testid="recharge-status-callout"
            className="w-full rounded-2xl border border-[#A20A3A]/15 bg-white/80 backdrop-blur-md px-4 py-3.5 text-left flex items-start gap-3.5"
            style={{
              boxShadow:
                "0 6px 20px rgba(162, 10, 58, 0.07), inset 0 1px 0 rgba(255, 255, 255, 0.9)",
            }}
          >
            <div
              className="w-10 h-10 rounded-xl flex items-center justify-center shrink-0 mt-0.5 overflow-hidden"
              style={{
                backgroundColor: billerLogo
                  ? "#FFFFFF"
                  : isSuccess
                    ? "rgba(22, 163, 74, 0.10)"
                    : isPending
                      ? "rgba(217, 119, 6, 0.12)"
                      : "rgba(162, 10, 58, 0.08)",
                color: isSuccess
                  ? "#15803D"
                  : isPending
                    ? "#B45309"
                    : "var(--company-primary, #A20A3A)",
              }}
            >
              {billerLogo ? (
                billerLogo
              ) : isSuccess ? (
                <CheckCircle2 className="w-5 h-5" aria-hidden="true" />
              ) : isPending ? (
                <Clock className="w-5 h-5" aria-hidden="true" />
              ) : (
                <CloudOff className="w-5 h-5" aria-hidden="true" />
              )}
            </div>
            <div className="min-w-0 flex-1 space-y-1">
              <p
                className="text-sm font-extrabold tracking-tight"
                style={{
                  color: isSuccess ? "#14532D" : isPending ? "#78350F" : "#700626",
                }}
              >
                {calloutTitle}
              </p>
              <p className="text-xs sm:text-[13px] font-medium text-slate-700 leading-relaxed">
                {primaryCalloutLine}
              </p>
              {isUtility && utilityTransaction && (utilityTransaction.bbps_operator_id || utilityTransaction.bbps_txn_id) && (
                <p className="text-[11px] font-mono text-slate-500">
                  Operator Ref: <strong className="text-slate-800">{utilityTransaction.bbps_operator_id || utilityTransaction.bbps_txn_id}</strong>
                </p>
              )}
              {secondaryCalloutLine && (
                <p
                  data-testid="recharge-status-reversal-note"
                  className="text-xs sm:text-[13px] font-semibold text-slate-900 leading-relaxed"
                >
                  {secondaryCalloutLine}
                </p>
              )}
            </div>
          </div>

          {/* Action Buttons */}
          <div className="w-full flex flex-col sm:flex-row gap-2.5">
            {isPending && onCheckStatus && (
              <button
                type="button"
                disabled={checkingStatus}
                onClick={onCheckStatus}
                className="w-full sm:w-auto sm:flex-1 h-11 sm:h-12 shrink-0 rounded-full text-sm font-bold bg-[#FF9933] hover:bg-[#EA8A24] text-[#1E1B1C] shadow-sm inline-flex items-center justify-center gap-2 transition-all disabled:opacity-60 cursor-pointer"
              >
                <RefreshCw className={`w-4 h-4 ${checkingStatus ? "animate-spin" : ""}`} />
                <span>{checkingStatus ? "Checking Status..." : "Check Final Status"}</span>
              </button>
            )}

            {!isPending && onViewReceipt && (
              <button
                type="button"
                onClick={onViewReceipt}
                className="w-full sm:w-auto sm:flex-1 h-11 sm:h-12 shrink-0 rounded-full text-sm font-bold text-white shadow-md hover:opacity-95 active:scale-[0.99] inline-flex items-center justify-center gap-2 transition-all cursor-pointer"
                style={{
                  background:
                    "linear-gradient(120deg, var(--company-primary, #A20A3A) 0%, #D94E28 52%, var(--company-secondary, #FF9933) 100%)",
                  boxShadow: "0 10px 24px -6px rgba(162, 10, 58, 0.42)",
                }}
              >
                <Printer className="w-4 h-4" />
                <span>View Receipt</span>
              </button>
            )}

            {/* Primary / Secondary Close CTA */}
            <button
              type="button"
              onClick={onClose}
              data-testid="recharge-status-close-btn"
              className={`${
                (isPending && onCheckStatus) || (!isPending && onViewReceipt)
                  ? "w-full sm:w-36 h-11 sm:h-12 shrink-0 rounded-full text-sm font-bold bg-white border border-slate-300 text-slate-800 hover:bg-slate-50 transition-all cursor-pointer"
                  : "w-full h-11 sm:h-12 shrink-0 rounded-full text-sm sm:text-[15px] font-bold text-white shadow-md hover:opacity-95 active:scale-[0.99] transition-all cursor-pointer"
              }`}
              style={
                (isPending && onCheckStatus) || (!isPending && onViewReceipt)
                  ? undefined
                  : {
                      background:
                        "linear-gradient(120deg, var(--company-primary, #A20A3A) 0%, #D94E28 52%, var(--company-secondary, #FF9933) 100%)",
                      boxShadow: "0 10px 24px -6px rgba(162, 10, 58, 0.42)",
                    }
              }
            >
              Close
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
