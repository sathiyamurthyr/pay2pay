"use client";

import React from "react";
import {
  BACKOFF_INTERVALS_MS,
  InFlightFinancialTxn,
  RecoveryErrorDescriptor,
  RecoveryServiceIndicators,
  ServiceIndicatorState,
} from "@/lib/recovery-manager";

export interface GlobalRecoveryScreenProps {
  descriptor: RecoveryErrorDescriptor;
  indicators: RecoveryServiceIndicators;
  companyName?: string;
  logoUrl?: string | null;
  supportEmail?: string | null;
  supportPhone?: string | null;
  website?: string | null;
  retryAttempt: number;
  nextRetrySeconds: number | null;
  isChecking: boolean;
  isPausedOffline: boolean;
  reloadLoopBlocked: boolean;
  inFlightTxns: InFlightFinancialTxn[];
  onRetryNow: () => void;
  onDismissSecurityRedirect?: () => void;
  onVerifyFinancialStatus?: (route?: string) => void;
}

const INDICATOR_META: Array<{
  key: keyof RecoveryServiceIndicators;
  label: string;
  desc: string;
}> = [
  { key: "internet", label: "1. Internet Connection", desc: "Device network & browser reachability" },
  { key: "applicationServer", label: "2. Application Server", desc: "Core API gateway reachability" },
  { key: "database", label: "3. Database Connectivity", desc: "Transactional persistence availability" },
  { key: "authenticationSession", label: "4. Authentication Session", desc: "Portal security session readiness" },
  { key: "applicationAvailability", label: "5. Application Availability", desc: "Web interface & portal responsiveness" },
];

function badgeStyle(state: ServiceIndicatorState): {
  label: string;
  bg: string;
  border: string;
  color: string;
} {
  switch (state) {
    case "CONNECTED":
      return { label: "Connected", bg: "#ECFDF5", border: "#A7F3D0", color: "#065F46" };
    case "CHECKING":
      return { label: "Checking", bg: "#FFF5EB", border: "#FFD8B0", color: "#9A4D00" };
    case "RECOVERING":
      return { label: "Recovering", bg: "#FFF5EB", border: "#FF9933", color: "#9A4D00" };
    case "MAINTENANCE":
      return { label: "Maintenance", bg: "#FFF5EB", border: "#FF9933", color: "#A20A3A" };
    case "DISCONNECTED":
    default:
      return { label: "Disconnected", bg: "#FEF2F2", border: "#FECACA", color: "#991B1B" };
  }
}

export const GlobalRecoveryScreen: React.FC<GlobalRecoveryScreenProps> = ({
  descriptor,
  indicators,
  companyName = "SATHUS TECHNOLOGY PRIVATE LIMITED",
  logoUrl = "/branding/logo.svg",
  supportEmail,
  supportPhone,
  website,
  retryAttempt,
  nextRetrySeconds,
  isChecking,
  isPausedOffline,
  reloadLoopBlocked,
  inFlightTxns,
  onRetryNow,
  onDismissSecurityRedirect,
  onVerifyFinancialStatus,
}) => {
  const [imgFailed, setImgFailed] = React.useState(false);

  const lastCheckDisplay = React.useMemo(() => {
    try {
      return new Date(descriptor.timestamp).toLocaleTimeString("en-IN", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
    } catch {
      return descriptor.timestamp;
    }
  }, [descriptor.timestamp]);

  const retryStatusLabel = React.useMemo(() => {
    if (descriptor.category === "SECURITY") return "Manual sign-in required";
    if (descriptor.category === "MAINTENANCE") return "Maintenance window active (30s interval)";
    if (reloadLoopBlocked) return "Auto-reload paused — click Retry";
    if (isPausedOffline) return "Waiting for network connection";
    if (isChecking) return `Checking now (Attempt #${retryAttempt + 1})`;
    if (typeof nextRetrySeconds === "number") {
      return `Attempt #${retryAttempt + 1} in ${nextRetrySeconds}s`;
    }
    const maxSec = BACKOFF_INTERVALS_MS[Math.min(retryAttempt, BACKOFF_INTERVALS_MS.length - 1)] / 1000;
    return `Scheduled (~${maxSec}s backoff)`;
  }, [descriptor.category, isChecking, isPausedOffline, nextRetrySeconds, reloadLoopBlocked, retryAttempt]);

  const resolvedWebsiteHref = React.useMemo(() => {
    if (!website) return null;
    if (website.startsWith("http://") || website.startsWith("https://")) return website;
    return `https://${website}`;
  }, [website]);

  return (
    <div
      data-testid="global-recovery-screen"
      role="dialog"
      aria-modal="true"
      aria-labelledby="sathus-recovery-heading"
      className="fixed inset-0 z-[999999] overflow-y-auto flex items-center justify-center p-4 sm:p-6"
      style={{ backgroundColor: "#FFFFFF", color: "#292329" }}
    >
      <section
        className="w-full max-w-2xl rounded-2xl overflow-hidden shadow-xl transition-all"
        style={{
          backgroundColor: "#FFFFFF",
          border: "1px solid #E8E2E5",
          borderTop: "4px solid #A20A3A",
        }}
      >
        {/* Header */}
        <header
          className="px-6 py-4 flex flex-wrap items-center justify-between gap-3"
          style={{ backgroundColor: "#FAF8F9", borderBottom: "1px solid #E8E2E5" }}
        >
          <div className="flex items-center gap-3 min-w-0">
            <div
              className="w-12 h-12 rounded-xl flex items-center justify-center p-1.5 shrink-0"
              style={{ backgroundColor: "#FFFFFF", border: "1px solid #E8E2E5" }}
            >
              {!imgFailed && logoUrl ? (
                <img
                  src={logoUrl}
                  alt={companyName}
                  onError={() => setImgFailed(true)}
                  className="w-full h-full object-contain"
                />
              ) : (
                <span className="text-sm font-black" style={{ color: "#A20A3A" }}>
                  ST
                </span>
              )}
            </div>
            <div className="min-w-0">
              <div className="text-xs sm:text-sm font-extrabold tracking-wide uppercase truncate" style={{ color: "#292329" }}>
                {companyName}
              </div>
              <div className="text-[11px] font-semibold" style={{ color: "#625B60" }}>
                Enterprise Digital Payments &amp; Services Portal
              </div>
            </div>
          </div>

          <span
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-bold"
            style={{
              backgroundColor: "#FFF5EB",
              border: "1px solid #FF9933",
              color: "#9A4D00",
            }}
          >
            <span>{descriptor.category}</span>
            {descriptor.httpStatus ? <span>&bull; HTTP {descriptor.httpStatus}</span> : null}
          </span>
        </header>

        {/* Body */}
        <div className="p-6 space-y-5">
          <div className="flex items-start gap-4">
            <div
              className="w-12 h-12 rounded-2xl flex items-center justify-center shrink-0"
              style={{ backgroundColor: "#FFF0F4", border: "1px solid #F6C2D2" }}
              aria-hidden="true"
            >
              <div
                className={isChecking || descriptor.shouldAutoRetry ? "w-5 h-5 rounded-full animate-spin" : "w-3 h-3 rounded-full"}
                style={
                  isChecking || descriptor.shouldAutoRetry
                    ? { border: "2.5px solid rgba(162, 10, 58, 0.2)", borderTopColor: "#A20A3A" }
                    : { backgroundColor: "#A20A3A" }
                }
              />
            </div>
            <div>
              <h1 id="sathus-recovery-heading" className="text-xl sm:text-2xl font-extrabold" style={{ color: "#292329" }}>
                {descriptor.title || "We're reconnecting you"}
              </h1>
              <p className="text-sm mt-1 leading-relaxed" style={{ color: "#625B60" }}>
                {descriptor.message || "Our services are temporarily unavailable. Please wait while we restore your connection."}
              </p>
            </div>
          </div>

          {/* Financial Safety Banner */}
          {inFlightTxns.length > 0 && (
            <div
              data-testid="recovery-financial-safety-banner"
              className="p-3.5 rounded-xl text-xs space-y-2"
              style={{
                backgroundColor: "#FFF5EB",
                border: "1px solid #FF9933",
                borderLeft: "4px solid #A20A3A",
                color: "#292329",
              }}
            >
              <div>
                <strong style={{ color: "#A20A3A" }}>Financial Transaction Safety Active:</strong>{" "}
                An in-progress transaction ({inFlightTxns.map((t) => `${t.module} #${t.id}`).join(", ")}) will{" "}
                <strong>never</strong> be resubmitted automatically. Never retry payment until status is verified.
              </div>
              {onVerifyFinancialStatus && (
                <button
                  type="button"
                  onClick={() => onVerifyFinancialStatus(inFlightTxns[0]?.verifyRoute)}
                  className="px-3 py-1.5 rounded-lg text-[11px] font-bold text-white cursor-pointer"
                  style={{ backgroundColor: "#A20A3A" }}
                >
                  Verify Transaction Status After Recovery
                </button>
              )}
            </div>
          )}

          {/* 5 Service Indicators */}
          <div
            className="rounded-xl px-4 py-1"
            style={{ backgroundColor: "#FAF8F9", border: "1px solid #E8E2E5" }}
            aria-label="Service Availability Status"
          >
            {INDICATOR_META.map((row, idx) => {
              const badge = badgeStyle(indicators[row.key]);
              return (
                <div
                  key={row.key}
                  data-testid={`recovery-indicator-${row.key}`}
                  className="flex items-center justify-between gap-3 py-2.5"
                  style={idx < INDICATOR_META.length - 1 ? { borderBottom: "1px solid #E8E2E5" } : undefined}
                >
                  <div>
                    <div className="text-[13px] font-bold" style={{ color: "#292329" }}>
                      {row.label}
                    </div>
                    <div className="text-[11px]" style={{ color: "#625B60" }}>
                      {row.desc}
                    </div>
                  </div>
                  <span
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-bold shrink-0"
                    style={{
                      backgroundColor: badge.bg,
                      border: `1px solid ${badge.border}`,
                      color: badge.color,
                    }}
                  >
                    <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: badge.color }} />
                    {badge.label}
                  </span>
                </div>
              );
            })}
          </div>

          {/* Reference, Timestamp, Retry Status */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <div className="p-3 rounded-xl" style={{ backgroundColor: "#FAF8F9", border: "1px solid #E8E2E5" }}>
              <div className="text-[10px] font-bold uppercase tracking-wider" style={{ color: "#625B60" }}>
                Error Reference ID
              </div>
              <div
                data-testid="recovery-error-ref"
                className="text-xs font-mono font-bold mt-1 break-all"
                style={{ color: "#292329" }}
              >
                {descriptor.referenceId}
              </div>
            </div>
            <div className="p-3 rounded-xl" style={{ backgroundColor: "#FAF8F9", border: "1px solid #E8E2E5" }}>
              <div className="text-[10px] font-bold uppercase tracking-wider" style={{ color: "#625B60" }}>
                Last Connection Check
              </div>
              <div className="text-xs font-mono font-bold mt-1" style={{ color: "#292329" }}>
                {lastCheckDisplay}
              </div>
            </div>
            <div className="p-3 rounded-xl" style={{ backgroundColor: "#FAF8F9", border: "1px solid #E8E2E5" }}>
              <div className="text-[10px] font-bold uppercase tracking-wider" style={{ color: "#625B60" }}>
                Retry Status
              </div>
              <div
                data-testid="recovery-retry-status"
                className="text-xs font-mono font-bold mt-1"
                style={{ color: "#292329" }}
              >
                {retryStatusLabel}
              </div>
            </div>
          </div>

          {/* Actions */}
          <div className="flex flex-wrap items-center gap-3">
            {descriptor.category === "SECURITY" && onDismissSecurityRedirect ? (
              <button
                type="button"
                data-testid="recovery-security-signin-btn"
                onClick={onDismissSecurityRedirect}
                className="px-5 py-2.5 rounded-xl text-xs font-bold text-white cursor-pointer"
                style={{ backgroundColor: "#A20A3A", borderBottom: "2px solid #FF9933" }}
              >
                Sign In Again
              </button>
            ) : (
              <button
                type="button"
                data-testid="recovery-retry-btn"
                onClick={onRetryNow}
                disabled={isChecking}
                className="px-5 py-2.5 rounded-xl text-xs font-bold text-white cursor-pointer disabled:opacity-60 disabled:cursor-wait"
                style={{ backgroundColor: "#A20A3A", borderBottom: "2px solid #FF9933" }}
              >
                {isChecking ? "Checking Connection..." : "Retry Connection"}
              </button>
            )}
            <span className="text-xs" style={{ color: "#625B60" }}>
              {descriptor.shouldAutoRetry
                ? "Automatic checks pause when tab is hidden."
                : "Automatic retries disabled for security protection."}
            </span>
          </div>

          {/* Support Card */}
          <div
            className="p-3.5 rounded-xl flex flex-wrap items-center justify-between gap-2 text-xs"
            style={{
              backgroundColor: "#FAF8F9",
              border: "1px solid #E8E2E5",
              borderLeft: "3px solid #FF9933",
            }}
          >
            <div>
              <div className="font-bold" style={{ color: "#292329" }}>
                Support Desk &bull; {companyName}
              </div>
              <div style={{ color: "#625B60" }}>Quote Error Reference ID when contacting support.</div>
            </div>
            <div className="flex flex-wrap items-center gap-2 font-bold" style={{ color: "#A20A3A" }}>
              {supportEmail ? (
                <a href={`mailto:${supportEmail}`} className="hover:underline" style={{ color: "#A20A3A" }}>
                  {supportEmail}
                </a>
              ) : null}
              {supportPhone ? <span>&bull; {supportPhone}</span> : null}
              {resolvedWebsiteHref ? (
                <a
                  href={resolvedWebsiteHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:underline"
                  style={{ color: "#A20A3A" }}
                >
                  &bull; {website}
                </a>
              ) : null}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};

export default GlobalRecoveryScreen;
