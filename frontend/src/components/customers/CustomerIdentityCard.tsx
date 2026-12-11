"use client";

import React, { useEffect, useState } from "react";
import { Share2, Download, Printer, Copy, Check, ShieldCheck, MessageCircle, FileText, RefreshCw } from "lucide-react";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";

export interface CustomerIdentityCardProps {
  customerName: string;
  customerNumber: string;
  maskedMobile: string;
  registrationDate?: string;
  verificationMethod?: string;
  verificationStatus?: string;
  qrToken?: string;
}

export const CustomerIdentityCard: React.FC<CustomerIdentityCardProps> = ({
  customerName,
  customerNumber,
  maskedMobile,
  registrationDate,
  verificationMethod = "PAN",
  verificationStatus = "VERIFIED",
  qrToken,
}) => {
  const branding = useCompanyBranding();
  const [copied, setCopied] = useState(false);
  const [qrLoaded, setQrLoaded] = useState(false);
  const [qrError, setQrError] = useState(false);
  const [qrRetryKey, setQrRetryKey] = useState(0);

  useEffect(() => {
    setQrLoaded(false);
    setQrError(false);
  }, [qrToken, qrRetryKey]);

  const companyName = branding.display_name || branding.company_name || "Enterprise";
  const legalName = branding.legal_name || branding.company_name || companyName;
  const primaryColor = branding.primary_colour || "var(--company-primary)";
  const secondaryColor = branding.secondary_colour || "var(--company-secondary)";
  const logoUrl = branding.logo_url || "/branding/logo.svg";

  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const verifyUrl = qrToken ? `${origin}/verify-customer/${qrToken}` : "";
  const qrImageUrl = qrToken ? `/api/v1/payout-workflow/customer-card/qr/${qrToken}?v=${qrRetryKey}` : "";
  const pngDownloadUrl = qrToken ? `/api/v1/payout-workflow/customer-card/download/png/${qrToken}` : "";
  const pdfDownloadUrl = qrToken ? `/api/v1/payout-workflow/customer-card/download/pdf/${qrToken}` : "";

  const handleCopyLink = async () => {
    if (!verifyUrl) return;
    try {
      await navigator.clipboard.writeText(verifyUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {}
  };

  const handleNativeShare = async () => {
    if (!verifyUrl) return;
    const shareText = `${companyName} Verified Customer Card\nName: ${customerName}\nCustomer ID: ${customerNumber}\nVerify: ${verifyUrl}`;
    try {
      if (navigator.share) {
        if (pngDownloadUrl && navigator.canShare) {
          try {
            const resp = await fetch(pngDownloadUrl);
            if (resp.ok) {
              const blob = await resp.blob();
              const file = new File([blob], `Customer_Card_${customerNumber}.png`, { type: "image/png" });
              if (navigator.canShare({ files: [file] })) {
                await navigator.share({ title: `${companyName} Customer Card`, text: shareText, files: [file] });
                return;
              }
            }
          } catch {}
        }
        await navigator.share({ title: `${companyName} Customer Card`, text: shareText, url: verifyUrl });
        return;
      }
      await handleCopyLink();
    } catch {}
  };

  const handleWhatsAppShare = () => {
    if (!verifyUrl) return;
    const text = encodeURIComponent(
      `${companyName} - Verified Digital Customer Card\nName: ${customerName}\nCustomer ID: ${customerNumber}\nVerify Link: ${verifyUrl}`
    );
    window.open(`https://wa.me/?text=${text}`, "_blank", "noopener,noreferrer");
  };

  const handlePrint = () => {
    window.print();
  };

  const formattedDate =
    registrationDate ||
    new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });

  return (
    <div className="w-full max-w-[680px] mx-auto space-y-4">
      <style jsx global>{`
        @media print {
          body * {
            visibility: hidden !important;
          }
          .customer-id-card-print-area,
          .customer-id-card-print-area * {
            visibility: visible !important;
          }
          .customer-id-card-print-area {
            position: fixed !important;
            left: 50% !important;
            top: 50% !important;
            transform: translate(-50%, -50%) !important;
            width: 540px !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
          }
        }
      `}</style>

      {/* ── Premium Digital Membership / Identity Card ── */}
      <div
        className="customer-id-card-print-area relative w-full rounded-2xl overflow-hidden shadow-xl text-white select-none"
        style={{
          background: `linear-gradient(135deg, ${primaryColor} 0%, ${secondaryColor} 160%)`,
          border: "1px solid rgba(255, 255, 255, 0.22)",
        }}
      >
        {/* Top Accent Strip */}
        <div className="h-1.5 w-full" style={{ backgroundColor: secondaryColor }} />

        {/* Subtle Decorative Watermark */}
        <div
          className="pointer-events-none absolute -right-12 -top-12 w-48 h-48 rounded-full opacity-10"
          style={{ backgroundColor: "#FFFFFF" }}
        />

        <div className="p-5 sm:p-6 space-y-5 relative z-10">
          {/* Card Header: Logo, Company Name & Verified Badge */}
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-10 h-10 rounded-xl bg-white p-1.5 flex items-center justify-center shrink-0 shadow-sm">
                <img src={logoUrl} alt={companyName} className="max-w-full max-h-full object-contain" />
              </div>
              <div className="min-w-0 text-left">
                <p className="text-sm sm:text-base font-extrabold tracking-tight truncate">{companyName}</p>
                <p className="text-[10px] font-bold uppercase tracking-widest opacity-85">
                  Digital Customer Identity Card
                </p>
              </div>
            </div>

            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-emerald-500/90 text-white text-[10px] font-extrabold uppercase tracking-wider shrink-0 shadow-sm">
              <ShieldCheck className="w-3.5 h-3.5" />
              {verificationMethod} {verificationStatus}
            </span>
          </div>

          {/* Card Body: Customer Details + QR Code */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-end justify-between gap-4">
            <div className="space-y-3 text-left flex-1 min-w-0">
              <div>
                <p className="text-[10px] uppercase tracking-wider opacity-75 font-semibold">Customer Name</p>
                <p className="text-base sm:text-xl font-black tracking-tight uppercase break-words leading-snug">
                  {customerName || "Verified Customer"}
                </p>
              </div>

              <div className="grid grid-cols-1 xs:grid-cols-2 sm:grid-cols-2 gap-3">
                <div className="min-w-0">
                  <p className="text-[10px] uppercase tracking-wider opacity-75 font-semibold">Customer ID</p>
                  <p className="text-xs sm:text-sm font-mono font-bold tracking-wide break-all">{customerNumber}</p>
                </div>
                <div className="min-w-0">
                  <p className="text-[10px] uppercase tracking-wider opacity-75 font-semibold">Mobile (Masked)</p>
                  <p className="text-xs sm:text-sm font-mono font-bold">{maskedMobile}</p>
                </div>
              </div>

              <div className="grid grid-cols-1 xs:grid-cols-2 sm:grid-cols-2 gap-3">
                <div className="min-w-0">
                  <p className="text-[10px] uppercase tracking-wider opacity-75 font-semibold">Registered Date</p>
                  <p className="text-xs font-semibold">{formattedDate}</p>
                </div>
                <div className="min-w-0">
                  <p className="text-[10px] uppercase tracking-wider opacity-75 font-semibold">Issued By</p>
                  <p className="text-[11px] sm:text-xs font-semibold break-words leading-snug">{legalName}</p>
                </div>
              </div>
            </div>

            {/* Scannable QR Code */}
            {qrToken && (
              <div className="bg-white rounded-xl p-2.5 flex flex-col items-center justify-center shrink-0 self-center sm:self-end shadow-md min-w-[120px] min-h-[132px]">
                {!qrError ? (
                  <div className="relative w-24 h-24 sm:w-28 sm:h-28 flex items-center justify-center">
                    {!qrLoaded && (
                      <div className="absolute inset-0 rounded-lg bg-slate-100 animate-pulse flex items-center justify-center">
                        <span className="text-[10px] font-semibold text-slate-400">Loading QR...</span>
                      </div>
                    )}
                    <img
                      src={qrImageUrl}
                      alt="Customer Verification QR"
                      onLoad={() => {
                        setQrLoaded(true);
                        setQrError(false);
                      }}
                      onError={() => {
                        setQrLoaded(false);
                        setQrError(true);
                      }}
                      className={`w-24 h-24 sm:w-28 sm:h-28 object-contain transition-opacity ${
                        qrLoaded ? "opacity-100" : "opacity-0"
                      }`}
                    />
                  </div>
                ) : (
                  <div className="w-24 h-24 sm:w-28 sm:h-28 flex flex-col items-center justify-center text-center gap-1.5 px-1">
                    <span className="text-[10px] font-bold text-rose-600 leading-tight">QR unavailable</span>
                    <button
                      type="button"
                      onClick={() => setQrRetryKey((k) => k + 1)}
                      className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-100 hover:bg-slate-200 text-slate-700 text-[10px] font-bold cursor-pointer"
                    >
                      <RefreshCw className="w-3 h-3" />
                      Retry
                    </button>
                  </div>
                )}
                <span className="text-[9px] font-extrabold text-slate-800 tracking-wider mt-1 uppercase">
                  Scan to Verify
                </span>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ── Action Toolbar: Share, WhatsApp, Copy, PDF, PNG, Print ── */}
      {qrToken && (
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 print:hidden">
          <button
            type="button"
            onClick={handleNativeShare}
            className="h-10 w-full px-3 rounded-xl border border-[var(--company-border)] bg-[var(--surface-background)] text-[var(--company-text)] hover:border-[var(--company-primary)] active:scale-[0.98] disabled:opacity-50 text-xs font-bold flex items-center justify-center gap-1.5 whitespace-nowrap transition-all cursor-pointer"
          >
            <Share2 className="w-3.5 h-3.5 shrink-0 text-[var(--company-primary)]" />
            Share Card
          </button>

          <button
            type="button"
            onClick={handleWhatsAppShare}
            className="h-10 w-full px-3 rounded-xl border border-[#86EFAC] bg-[#DCFCE7] text-[#166534] hover:bg-[#BBF7D0] active:scale-[0.98] disabled:opacity-50 text-xs font-bold flex items-center justify-center gap-1.5 whitespace-nowrap transition-all cursor-pointer"
          >
            <MessageCircle className="w-3.5 h-3.5 shrink-0" />
            WhatsApp
          </button>

          <button
            type="button"
            onClick={handleCopyLink}
            className="h-10 w-full px-3 rounded-xl border border-[var(--company-border)] bg-[var(--surface-background)] text-[var(--company-text)] hover:border-[var(--company-primary)] active:scale-[0.98] disabled:opacity-50 text-xs font-bold flex items-center justify-center gap-1.5 whitespace-nowrap transition-all cursor-pointer"
          >
            {copied ? <Check className="w-3.5 h-3.5 shrink-0 text-emerald-600" /> : <Copy className="w-3.5 h-3.5 shrink-0 text-[var(--company-primary)]" />}
            {copied ? "Link Copied" : "Copy Link"}
          </button>

          <a
            href={pdfDownloadUrl}
            download={`Customer_Card_${customerNumber}.pdf`}
            className="h-10 w-full px-3 rounded-xl border border-[var(--company-border)] bg-[var(--surface-background)] text-[var(--company-text)] hover:border-[var(--company-primary)] active:scale-[0.98] text-xs font-bold flex items-center justify-center gap-1.5 whitespace-nowrap transition-all no-underline"
          >
            <FileText className="w-3.5 h-3.5 shrink-0 text-[var(--company-primary)]" />
            Download PDF
          </a>

          <a
            href={pngDownloadUrl}
            download={`Customer_Card_${customerNumber}.png`}
            className="h-10 w-full px-3 rounded-xl border border-[var(--company-border)] bg-[var(--surface-background)] text-[var(--company-text)] hover:border-[var(--company-primary)] active:scale-[0.98] text-xs font-bold flex items-center justify-center gap-1.5 whitespace-nowrap transition-all no-underline"
          >
            <Download className="w-3.5 h-3.5 shrink-0 text-[var(--company-primary)]" />
            Download PNG
          </a>

          <button
            type="button"
            onClick={handlePrint}
            className="h-10 w-full px-3 rounded-xl border border-[var(--company-border)] bg-[var(--surface-background)] text-[var(--company-text)] hover:border-[var(--company-primary)] active:scale-[0.98] disabled:opacity-50 text-xs font-bold flex items-center justify-center gap-1.5 whitespace-nowrap transition-all cursor-pointer"
          >
            <Printer className="w-3.5 h-3.5 shrink-0 text-[var(--company-primary)]" />
            Print Card
          </button>
        </div>
      )}
    </div>
  );
};
