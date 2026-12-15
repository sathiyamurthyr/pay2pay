"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Image from "next/image";
import { OperatorLogo } from "@/components/recharge/OperatorLogo";
import {
  AlertCircle,
  Coins,
  FileText,
  Loader2,
  Lock,
  Phone,
  Receipt,
  ShieldCheck,
  Smartphone,
  Wallet,
  X,
} from "lucide-react";

const formatInr = (val?: number | null) =>
  `₹${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export interface UtilityConfirmDetails {
  categoryName: string;
  customerReference: string;
  customerName?: string | null;
  billReference: string;
  billDate?: string | null;
  dueDate?: string | null;
  convenienceFee: number;
  gstAmount: number;
  lateCharges?: number;
  isVariableAmount?: boolean;
  minAmount?: number;
  maxAmount?: number;
  editableAmount?: string;
  onEditableAmountChange?: (val: string) => void;
  billExpired?: boolean;
}

export interface ConfirmRechargeModalProps {
  serviceMode: "PREPAID" | "POSTPAID" | "UTILITY";
  mobileNumber: string;
  operatorCode: string;
  providerOpCode?: string | null;
  operatorName: string;
  operatorLogoUrl?: string | null;
  customOperatorLogo?: React.ReactNode;
  modalTitle?: string;
  processingText?: string | null;
  utilityDetails?: UtilityConfirmDetails;
  onClearError?: () => void;
  principalAmount: number;
  serviceFeeAndGst?: number;
  commissionAmount?: number;
  commissionGstAmount?: number;
  gstPercent?: number;
  totalDebitEntries?: number;
  totalCreditEntries?: number;
  walletDebitTotal: number;
  walletBalance?: number | null;
  pinLength: 4 | 6;
  mpinLocked?: boolean;
  submitting: boolean;
  errorMessage: string | null;
  companyLogoUrl?: string | null;
  companyName?: string | null;
  onClose: () => void;
  /**
   * Automatically invoked once when all `pinLength` digits are entered.
   * Return `true` when authorization completed/closed or `false` to reset PIN for retry.
   */
  onAutoSubmit: (mpin: string) => Promise<boolean>;
}

export function ConfirmRechargeModal({
  serviceMode,
  mobileNumber,
  operatorCode,
  providerOpCode,
  operatorName,
  operatorLogoUrl,
  customOperatorLogo,
  modalTitle,
  processingText,
  utilityDetails,
  onClearError,
  principalAmount,
  serviceFeeAndGst = 0,
  commissionAmount = 0,
  commissionGstAmount = 0,
  gstPercent = 18,
  totalDebitEntries,
  totalCreditEntries,
  walletDebitTotal,
  walletBalance,
  pinLength,
  mpinLocked = false,
  submitting,
  errorMessage,
  companyLogoUrl,
  companyName,
  onClose,
  onAutoSubmit,
}: ConfirmRechargeModalProps) {
  const effectiveLength: 4 | 6 = pinLength === 6 ? 6 : 4;
  const isUtility = serviceMode === "UTILITY" && Boolean(utilityDetails);
  const insufficientUtilityBalance = Boolean(
    isUtility && typeof walletBalance === "number" && walletBalance < walletDebitTotal
  );
  const isUtilityBlocked = Boolean(
    isUtility && (utilityDetails?.billExpired || insufficientUtilityBalance)
  );
  const pinDisabled = submitting || mpinLocked || isUtilityBlocked;
  const [digits, setDigits] = useState<string[]>(() => Array(effectiveLength).fill(""));
  const [companyLogoFailed, setCompanyLogoFailed] = useState(false);
  const digitsRef = useRef<string[]>(Array(effectiveLength).fill(""));
  const inputRefs = useRef<Array<HTMLInputElement | null>>([]);
  const localSubmitGuardRef = useRef<boolean>(false);

  const brandName = (companyName || "Near4You").trim();
  const logoSrc = (companyLogoUrl || "/branding/logo.svg").trim();
  const showCompanyLogoImg = Boolean(logoSrc && !companyLogoFailed);
  const round2 = (v: number) => Math.round((v + Number.EPSILON) * 100) / 100;
  const computedTotalDr = round2(principalAmount + serviceFeeAndGst + commissionGstAmount);
  const resolvedTotalDr = round2(totalDebitEntries ?? computedTotalDr);
  const resolvedTotalCr = round2(totalCreditEntries ?? commissionAmount);
  const resolvedNetDebit = round2(walletDebitTotal);
  const estimatedAfterDebit =
    typeof walletBalance === "number" ? Math.max(0, round2(walletBalance - resolvedNetDebit)) : null;

  // Focus first PIN box on open and clear digits cleanly on unmount
  useEffect(() => {
    const raf = window.requestAnimationFrame(() => {
      if (!mpinLocked && !isUtilityBlocked) {
        inputRefs.current[0]?.focus();
      }
    });
    return () => {
      window.cancelAnimationFrame(raf);
      digitsRef.current = Array(effectiveLength).fill("");
      localSubmitGuardRef.current = false;
    };
  }, [effectiveLength, isUtilityBlocked, mpinLocked]);

  // Allow Escape to close ONLY when authorization is not actively in flight
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting && !localSubmitGuardRef.current) {
        onClose();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, submitting]);

  const resetDigitsForRetry = useCallback(() => {
    const empty = Array(effectiveLength).fill("");
    digitsRef.current = empty;
    setDigits(empty);
    localSubmitGuardRef.current = false;
    window.requestAnimationFrame(() => {
      if (!mpinLocked) {
        inputRefs.current[0]?.focus();
      }
    });
  }, [effectiveLength, mpinLocked]);

  const triggerAutoSubmit = useCallback(
    async (completePin: string) => {
      // Strict synchronous lock prevents double API calls across rapid events/rerenders/paste
      if (localSubmitGuardRef.current || submitting || mpinLocked || isUtilityBlocked) {
        return;
      }
      if (!/^\d+$/.test(completePin) || completePin.length !== effectiveLength) {
        return;
      }
      localSubmitGuardRef.current = true;
      const succeeded = await onAutoSubmit(completePin);
      if (!succeeded) {
        resetDigitsForRetry();
      }
    },
    [effectiveLength, isUtilityBlocked, mpinLocked, onAutoSubmit, resetDigitsForRetry, submitting]
  );

  const applyDigitsFromIndex = (startIndex: number, numericChars: string) => {
    if (localSubmitGuardRef.current || pinDisabled) return;
    if (!numericChars) return;
    onClearError?.();

    const next = [...digitsRef.current];
    const chars = numericChars.split("");

    // If user typed in a box that already had content, overwrite cleanly or spread full paste from 0
    if (chars.length >= effectiveLength) {
      for (let i = 0; i < effectiveLength; i++) {
        next[i] = chars[i] || "";
      }
    } else {
      let cursor = startIndex;
      for (const ch of chars) {
        if (cursor >= effectiveLength) break;
        next[cursor] = ch;
        cursor += 1;
      }
    }

    digitsRef.current = next;
    setDigits(next);

    if (next.every((d) => /^\d$/.test(d)) && next.length === effectiveLength) {
      void triggerAutoSubmit(next.join(""));
      return;
    }

    const nextEmpty = next.findIndex((d, idx) => idx > startIndex && d === "");
    const fallbackTarget = next.findIndex((d) => d === "");
    const focusTarget =
      nextEmpty !== -1 ? nextEmpty : fallbackTarget !== -1 ? fallbackTarget : effectiveLength - 1;
    inputRefs.current[focusTarget]?.focus();
  };

  const handleBoxChange = (idx: number, rawValue: string) => {
    if (localSubmitGuardRef.current || pinDisabled) return;
    const clean = rawValue.replace(/\D/g, "");
    if (!clean) {
      onClearError?.();
      const next = [...digitsRef.current];
      next[idx] = "";
      digitsRef.current = next;
      setDigits(next);
      return;
    }
    // Mobile soft keyboards or quick single-digit overwrite: take newest digit if length 2 when replacing
    const prevVal = digitsRef.current[idx];
    const payload =
      prevVal && clean.length === 2
        ? clean.startsWith(prevVal)
          ? clean.slice(1)
          : clean.slice(0, 1)
        : clean;
    applyDigitsFromIndex(idx, payload);
  };

  const handleBoxKeyDown = (idx: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (localSubmitGuardRef.current || pinDisabled) {
      e.preventDefault();
      return;
    }
    if (e.key === "Backspace") {
      e.preventDefault();
      const next = [...digitsRef.current];
      if (next[idx]) {
        next[idx] = "";
        digitsRef.current = next;
        setDigits(next);
      } else if (idx > 0) {
        next[idx - 1] = "";
        digitsRef.current = next;
        setDigits(next);
        inputRefs.current[idx - 1]?.focus();
      }
      return;
    }
    if (e.key === "ArrowLeft" && idx > 0) {
      e.preventDefault();
      inputRefs.current[idx - 1]?.focus();
      return;
    }
    if (e.key === "ArrowRight" && idx < effectiveLength - 1) {
      e.preventDefault();
      inputRefs.current[idx + 1]?.focus();
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    if (localSubmitGuardRef.current || pinDisabled) return;
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, effectiveLength);
    if (!pasted) return;
    applyDigitsFromIndex(0, pasted);
  };

  return (
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center p-3 sm:p-4 overflow-hidden bg-slate-950/45 backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-recharge-modal-title"
      data-testid="confirm-recharge-modal"
    >
      <div
        data-testid="confirm-recharge-card"
        className="recharge-confirm-modal relative rounded-[24px] sm:rounded-[26px] border border-white/80 transition-all"
        style={{
          background:
            "radial-gradient(circle at 0% 100%, rgba(162, 10, 58, 0.14) 0%, transparent 45%), radial-gradient(circle at 100% 0%, rgba(255, 153, 51, 0.16) 0%, transparent 45%), linear-gradient(155deg, rgba(255,255,255,0.95) 0%, rgba(250,248,249,0.90) 62%, rgba(255,243,238,0.93) 100%)",
          backdropFilter: "blur(26px) saturate(160%)",
          WebkitBackdropFilter: "blur(26px) saturate(160%)",
          boxShadow:
            "0 28px 70px -14px rgba(162, 10, 58, 0.28), 0 0 0 1px rgba(255, 255, 255, 0.6)",
        }}
      >
        {/* 1. Frosted Burgundy-to-Orange Header */}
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
                className="hidden sm:inline text-xs sm:text-[13px] font-extrabold tracking-tight"
                style={{ color: "var(--company-primary, #A20A3A)" }}
              >
                {brandName}
              </span>
            </div>

            <span className="h-5 w-px bg-white/35 shrink-0" aria-hidden="true" />

            <div className="flex items-center gap-2 min-w-0">
              <span className="w-7 h-7 rounded-lg bg-white/15 border border-white/25 flex items-center justify-center shrink-0">
                {isUtility ? (
                  <Receipt className="w-4 h-4 text-white" aria-hidden="true" />
                ) : (
                  <Smartphone className="w-4 h-4 text-white" aria-hidden="true" />
                )}
              </span>
              <h3
                id="confirm-recharge-modal-title"
                className="text-[13.5px] sm:text-[15px] font-bold tracking-tight text-white truncate"
              >
                {modalTitle ||
                  (serviceMode === "UTILITY"
                    ? "Confirm Utility Payment"
                    : serviceMode === "PREPAID"
                      ? "Confirm Mobile Recharge"
                      : "Confirm Postpaid Bill Payment")}
              </h3>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close confirmation modal"
            className="w-8 h-8 rounded-full bg-white/20 hover:bg-white/30 border border-white/30 text-white flex items-center justify-center transition-colors shrink-0 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="relative p-3.5 sm:p-5 space-y-3 sm:space-y-3.5 max-h-[calc(100dvh-92px)] overflow-y-auto">
          {isUtility && utilityDetails ? (
            <div
              className="rounded-2xl bg-white/80 backdrop-blur-md border border-white/90 px-3.5 sm:px-4 py-1 divide-y divide-slate-200/65"
              style={{
                boxShadow:
                  "0 6px 22px rgba(162, 10, 58, 0.06), inset 0 1px 0 rgba(255, 255, 255, 0.9)",
              }}
            >
              <div className="py-2 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
                <span className="text-slate-600 font-medium shrink-0">Service / Biller</span>
                <span className="inline-flex items-center justify-end gap-2 font-semibold text-slate-900 min-w-0">
                  {customOperatorLogo || (
                    <OperatorLogo
                      operatorCode={operatorCode}
                      providerOpCode={providerOpCode}
                      operatorName={operatorName}
                      logoUrl={operatorLogoUrl}
                      size="sm"
                    />
                  )}
                  <span className="text-right leading-tight">
                    <span className="block break-words">{operatorName}</span>
                    <span className="block text-[10px] font-medium text-slate-500">
                      {utilityDetails.categoryName}
                    </span>
                  </span>
                </span>
              </div>

              <div className="py-1.5 flex items-center justify-between gap-3 text-xs min-w-0">
                <span className="text-slate-600 font-medium shrink-0">Customer Reference</span>
                <span className="font-bold font-mono text-slate-900 tabular-nums text-right truncate">
                  {utilityDetails.customerReference}
                </span>
              </div>

              {utilityDetails.customerName && (
                <div className="py-1.5 flex items-center justify-between gap-3 text-xs min-w-0">
                  <span className="text-slate-600 font-medium shrink-0">Customer Name</span>
                  <span className="font-bold text-slate-900 text-right truncate">
                    {utilityDetails.customerName}
                  </span>
                </div>
              )}

              <div className="py-1.5 flex items-center justify-between gap-3 text-xs min-w-0">
                <span className="text-slate-600 font-medium shrink-0">Bill Reference</span>
                <span className="font-semibold font-mono text-slate-900 text-right truncate">
                  {utilityDetails.billReference}
                </span>
              </div>

              {(utilityDetails.billDate || utilityDetails.dueDate) && (
                <div className="py-1.5 flex items-center justify-between gap-3 text-[11px] min-w-0">
                  <span className="text-slate-500 font-medium">
                    Bill Date: <strong className="text-slate-800">{utilityDetails.billDate || "—"}</strong>
                  </span>
                  <span className="text-slate-500 font-medium text-right">
                    Due Date: <strong className="text-slate-800">{utilityDetails.dueDate || "—"}</strong>
                  </span>
                </div>
              )}

              <div className="py-1.5 flex items-center justify-between gap-3 text-xs min-w-0">
                <span className="text-slate-600 font-medium">Bill Amount</span>
                <span className="font-bold text-slate-900 tabular-nums">{formatInr(principalAmount)}</span>
              </div>

              {Number(utilityDetails.lateCharges || 0) > 0 && (
                <div className="py-1.5 flex items-center justify-between gap-3 text-xs min-w-0">
                  <span className="text-slate-600 font-medium">Late Charges</span>
                  <span className="font-semibold text-rose-700 tabular-nums">
                    {formatInr(utilityDetails.lateCharges)}
                  </span>
                </div>
              )}

              <div className="py-1.5 flex items-center justify-between gap-3 text-xs min-w-0">
                <span className="text-slate-600 font-medium">Convenience Fee &amp; GST</span>
                <span className="font-semibold text-slate-900 tabular-nums">
                  {formatInr(utilityDetails.convenienceFee)} + {formatInr(utilityDetails.gstAmount)}
                </span>
              </div>

              {utilityDetails.isVariableAmount && utilityDetails.onEditableAmountChange && (
                <div className="py-2 space-y-1">
                  <label
                    htmlFor="confirm-variable-amount"
                    className="block text-[11px] font-bold text-slate-700"
                  >
                    Payable Amount (₹{utilityDetails.minAmount ?? 0} – ₹{utilityDetails.maxAmount ?? 0})
                  </label>
                  <input
                    id="confirm-variable-amount"
                    type="number"
                    step="0.01"
                    disabled={submitting}
                    value={utilityDetails.editableAmount || ""}
                    onChange={(e) => utilityDetails.onEditableAmountChange?.(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg border border-slate-300 bg-white text-sm font-bold text-slate-900 tabular-nums focus:outline-none focus:border-[#A20A3A]"
                  />
                </div>
              )}

              <div className="py-2 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
                <span className="flex items-center gap-2 text-slate-800 font-bold shrink-0">
                  <Wallet
                    className="w-4 h-4 shrink-0"
                    style={{ color: "var(--company-primary, #A20A3A)" }}
                    aria-hidden="true"
                  />
                  <span className="flex flex-col leading-tight">
                    <span>Total Wallet Debit</span>
                    <span className="text-[10px] font-medium text-slate-500">
                      {typeof walletBalance === "number" ? `Avail: ${formatInr(walletBalance)}` : ""}
                      {estimatedAfterDebit !== null ? ` · Est. After: ${formatInr(estimatedAfterDebit)}` : ""}
                    </span>
                  </span>
                </span>
                <span
                  className="text-base font-extrabold tabular-nums shrink-0"
                  style={{ color: "var(--company-primary, #A20A3A)" }}
                  data-testid="confirm-net-wallet-debit"
                >
                  {formatInr(resolvedNetDebit)}
                </span>
              </div>
            </div>
          ) : (
          /* 2. Frosted Transaction Summary Panel */
          <div
            className="rounded-2xl bg-white/75 backdrop-blur-md border border-white/90 px-3.5 sm:px-4 py-0.5 divide-y divide-slate-200/65"
            style={{
              boxShadow:
                "0 6px 22px rgba(162, 10, 58, 0.06), inset 0 1px 0 rgba(255, 255, 255, 0.9)",
            }}
          >
            <div className="py-2 sm:py-2.5 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
              <span className="flex items-center gap-2 text-slate-600 font-medium shrink-0">
                <Phone
                  className="w-4 h-4 shrink-0"
                  style={{ color: "var(--company-primary, #A20A3A)" }}
                  aria-hidden="true"
                />
                <span>Mobile Number</span>
              </span>
              <span className="font-bold text-slate-900 tabular-nums truncate">{mobileNumber}</span>
            </div>

            <div className="py-2 sm:py-2.5 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
              <span className="flex items-center gap-2 text-slate-600 font-medium shrink-0">
                <FileText
                  className="w-4 h-4 shrink-0"
                  style={{ color: "var(--company-primary, #A20A3A)" }}
                  aria-hidden="true"
                />
                <span>Operator</span>
              </span>
              <span className="inline-flex items-center justify-end gap-2 font-semibold text-slate-900 min-w-0">
                <OperatorLogo
                  operatorCode={operatorCode}
                  providerOpCode={providerOpCode}
                  operatorName={operatorName}
                  logoUrl={operatorLogoUrl}
                  size="sm"
                />
                <span className="break-words text-right">{operatorName}</span>
              </span>
            </div>

            <div className="py-2 sm:py-2.5 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
              <span className="flex items-center gap-2 text-slate-600 font-medium shrink-0">
                <Coins
                  className="w-4 h-4 shrink-0"
                  style={{ color: "var(--company-primary, #A20A3A)" }}
                  aria-hidden="true"
                />
                <span>Principal Amount</span>
                <span className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide bg-rose-50 text-rose-700 border border-rose-200">
                  DR
                </span>
              </span>
              <span className="font-bold text-slate-900 tabular-nums shrink-0">
                {formatInr(principalAmount)}
              </span>
            </div>

            {serviceFeeAndGst > 0 && (
              <div className="py-1.5 sm:py-2 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
                <span className="flex items-center gap-1.5 text-slate-600 font-medium">
                  <span>Service Fee &amp; GST</span>
                  <span className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide bg-rose-50 text-rose-700 border border-rose-200">
                    DR
                  </span>
                </span>
                <span className="font-semibold text-rose-700 tabular-nums shrink-0">
                  {formatInr(serviceFeeAndGst)}
                </span>
              </div>
            )}

            <div className="py-1.5 sm:py-2 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
              <span className="flex items-center gap-1.5 text-slate-600 font-medium">
                <span>Retailer Commission (on Success)</span>
                <span className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide bg-emerald-50 text-emerald-700 border border-emerald-200">
                  CR
                </span>
              </span>
              <span className="font-bold text-emerald-700 tabular-nums shrink-0">
                +{formatInr(commissionAmount)}
              </span>
            </div>

            <div className="py-1.5 sm:py-2 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
              <span className="flex items-center gap-1.5 text-slate-600 font-medium">
                <span>
                  GST on Commission ({Number.isInteger(gstPercent) ? gstPercent : gstPercent.toFixed(2)}%)
                </span>
                <span className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide bg-rose-50 text-rose-700 border border-rose-200">
                  DR
                </span>
              </span>
              <span className="font-semibold text-rose-700 tabular-nums shrink-0">
                {formatInr(commissionGstAmount)}
              </span>
            </div>

            <div className="py-1.5 sm:py-2 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0 bg-slate-50/70 -mx-3.5 sm:-mx-4 px-3.5 sm:px-4">
              <span className="flex items-center gap-1.5 text-slate-800 font-semibold">
                <span>Total Debit Entries</span>
                <span className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide bg-rose-50 text-rose-700 border border-rose-200">
                  DR
                </span>
              </span>
              <span
                className="font-bold text-slate-900 tabular-nums shrink-0"
                data-testid="confirm-total-debit-entries"
              >
                {formatInr(resolvedTotalDr)}
              </span>
            </div>

            <div className="py-1.5 sm:py-2 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0 bg-slate-50/70 -mx-3.5 sm:-mx-4 px-3.5 sm:px-4">
              <span className="flex items-center gap-1.5 text-slate-800 font-semibold">
                <span>Total Credit Entries</span>
                <span className="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide bg-emerald-50 text-emerald-700 border border-emerald-200">
                  CR
                </span>
              </span>
              <span
                className="font-bold text-emerald-700 tabular-nums shrink-0"
                data-testid="confirm-total-credit-entries"
              >
                {formatInr(resolvedTotalCr)}
              </span>
            </div>

            <div className="py-2 sm:py-2.5 flex items-center justify-between gap-3 text-xs sm:text-[13px] min-w-0">
              <span className="flex items-center gap-2 text-slate-800 font-bold shrink-0">
                <Wallet
                  className="w-4 h-4 shrink-0"
                  style={{ color: "var(--company-primary, #A20A3A)" }}
                  aria-hidden="true"
                />
                <span className="flex flex-col leading-tight">
                  <span>Net Wallet Debit</span>
                  <span className="text-[10px] font-medium text-slate-500">
                    Total DR − Total CR
                    {typeof walletBalance === "number" ? ` · Bal: ${formatInr(walletBalance)}` : ""}
                  </span>
                </span>
              </span>
              <span
                className="text-sm sm:text-[15px] font-extrabold tabular-nums shrink-0"
                style={{ color: "var(--company-primary, #A20A3A)" }}
                data-testid="confirm-net-wallet-debit"
              >
                {formatInr(resolvedNetDebit)}
              </span>
            </div>
          </div>
          )}

          {/* 3. Operator MPIN Primary Authorization Control */}
          <div className="space-y-2.5 sm:space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <label
                htmlFor="mr-mpin-box-0"
                className="inline-flex flex-wrap items-center gap-1.5 text-xs sm:text-[13px] font-bold text-slate-900"
              >
                <ShieldCheck
                  className="w-4 h-4 shrink-0"
                  style={{ color: "var(--company-primary, #A20A3A)" }}
                  aria-hidden="true"
                />
                <span>Operator MPIN</span>
                <span className="font-medium text-slate-500">
                  (Required if MPIN is enabled)
                </span>
              </label>
            </div>

            <p id="mr-mpin-helper" className="sr-only">
              Enter 4 or 6 digit MPIN. Configured length is {effectiveLength} digits.
            </p>

            {/* Segmented Masked PIN Boxes */}
            <div
              className={`flex items-center justify-center py-0.5 ${
                effectiveLength === 6 ? "gap-1.5 sm:gap-2.5" : "gap-2.5 sm:gap-3"
              }`}
              role="group"
              aria-label={`Enter ${effectiveLength}-digit Operator MPIN`}
              aria-describedby="mr-mpin-helper"
            >
              {digits.map((digit, idx) => {
                const isFilled = digit !== "";
                return (
                  <input
                    key={idx}
                    id={`mr-mpin-box-${idx}`}
                    ref={(el) => {
                      inputRefs.current[idx] = el;
                    }}
                    type="password"
                    inputMode="numeric"
                    pattern="[0-9]*"
                    autoComplete={idx === 0 ? "one-time-code" : "off"}
                    maxLength={effectiveLength}
                    value={digit}
                    disabled={pinDisabled}
                    aria-label={`Operator MPIN digit ${idx + 1} of ${effectiveLength}`}
                    placeholder="•"
                    data-testid={`mpin-digit-${idx}`}
                    onChange={(e) => handleBoxChange(idx, e.target.value)}
                    onKeyDown={(e) => handleBoxKeyDown(idx, e)}
                    onPaste={handlePaste}
                    className={`${
                      effectiveLength === 6
                        ? "w-10 h-11 sm:w-12 sm:h-12 text-lg"
                        : "w-12 h-12 sm:w-14 sm:h-14 text-xl"
                    } rounded-2xl text-center font-black tracking-widest bg-white/90 text-[#A20A3A] placeholder:text-slate-300 border-2 transition-all focus:outline-none disabled:opacity-60 disabled:cursor-not-allowed ${
                      errorMessage
                        ? "border-rose-400 focus:border-rose-500 focus:ring-4 focus:ring-rose-500/15"
                        : isFilled
                          ? "border-[var(--company-primary,#A20A3A)] shadow-[0_4px_14px_rgba(162,10,58,0.12)]"
                          : "border-[#A20A3A]/35 focus:border-[var(--company-primary,#A20A3A)] focus:ring-4 focus:ring-[#A20A3A]/15"
                    }`}
                  />
                );
              })}
            </div>

            {/* Failure / Lockout Alert */}
            {errorMessage && (
              <div
                role="alert"
                aria-live="assertive"
                className="rounded-xl border border-rose-200 bg-rose-50/90 px-3.5 py-2.5 text-xs text-rose-800 flex items-start gap-2"
              >
                {mpinLocked ? (
                  <Lock className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" aria-hidden="true" />
                ) : (
                  <AlertCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" aria-hidden="true" />
                )}
                <span className="font-medium leading-snug">{errorMessage}</span>
              </div>
            )}

            {/* Status / Loading Pill + Cancel Only (No Confirm/Pay/Submit Button) */}
            {submitting ? (
              <div className="flex justify-center pt-1">
                <div
                  role="status"
                  aria-live="polite"
                  data-testid="authorizing-status-pill"
                  className="inline-flex items-center gap-2.5 px-5 py-2.5 rounded-full border text-xs sm:text-[13px] font-bold shadow-sm"
                  style={{
                    backgroundColor: "rgba(162, 10, 58, 0.10)",
                    borderColor: "rgba(162, 10, 58, 0.22)",
                    color: "var(--company-primary, #A20A3A)",
                  }}
                >
                  <Loader2 className="w-4 h-4 animate-spin shrink-0" aria-hidden="true" />
                  <span>{processingText || "Authorizing transaction..."}</span>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <span className="text-[11px] font-medium text-slate-600">
                  {mpinLocked
                    ? "Operator MPIN is locked. Contact administrator to unlock."
                    : `Enter ${effectiveLength}-digit MPIN — authorizes automatically`}
                </span>
                <button
                  type="button"
                  onClick={onClose}
                  className="px-3.5 py-1.5 rounded-xl text-xs font-semibold border border-slate-300/80 bg-white/80 text-slate-700 hover:bg-white transition-colors cursor-pointer"
                >
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
