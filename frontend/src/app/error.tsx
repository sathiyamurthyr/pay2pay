"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { GlobalRecoveryScreen } from "@/components/recovery/GlobalRecoveryScreen";
import {
  classifyRecoveryError,
  computeBackoffDelayMs,
  getInFlightFinancialTransactions,
  RecoveryErrorDescriptor,
  RecoveryServiceIndicators,
  reportSanitizedRecoveryEvent,
} from "@/lib/recovery-manager";

interface RouteErrorProps {
  error: Error & { digest?: string };
  reset: () => void;
}

export default function RouteError({ error, reset }: RouteErrorProps) {
  const { branding } = useCompanyBranding();
  const [descriptor] = useState<RecoveryErrorDescriptor>(() =>
    classifyRecoveryError({
      message: error?.message || "Unexpected route error",
      source: "RENDER",
      module: typeof window !== "undefined" ? window.location.pathname : "app",
    })
  );
  const [indicators, setIndicators] = useState<RecoveryServiceIndicators>({
    internet: typeof navigator !== "undefined" && !navigator.onLine ? "DISCONNECTED" : "CONNECTED",
    applicationServer: "CHECKING",
    database: "CHECKING",
    authenticationSession: "CHECKING",
    applicationAvailability: "RECOVERING",
  });
  const [retryAttempt, setRetryAttempt] = useState(0);
  const [nextRetrySeconds, setNextRetrySeconds] = useState<number | null>(null);
  const [isChecking, setIsChecking] = useState(false);
  const attemptRef = useRef(0);

  useEffect(() => {
    reportSanitizedRecoveryEvent({
      errorCategory: descriptor.category,
      errorReference: descriptor.referenceId,
      module: descriptor.module,
      recoveryAttempts: 0,
      recoveryOutcome: "DETECTED",
    });
  }, [descriptor]);

  const runCheck = useCallback(async () => {
    setIsChecking(true);
    try {
      const res = await fetch("/api/v1/health/status", {
        method: "GET",
        credentials: "include",
        cache: "no-store",
        headers: { "X-Sathus-Recovery-Probe": "1" },
      });
      if (res.ok) {
        setIndicators({
          internet: "CONNECTED",
          applicationServer: "CONNECTED",
          database: "CONNECTED",
          authenticationSession: "CONNECTED",
          applicationAvailability: "CONNECTED",
        });
        reportSanitizedRecoveryEvent({
          errorCategory: descriptor.category,
          errorReference: descriptor.referenceId,
          module: descriptor.module,
          recoveryAttempts: attemptRef.current,
          recoveryOutcome: "RECOVERED",
          httpStatus: res.status,
        });
        reset();
        return;
      }
      setIndicators((prev) => ({
        ...prev,
        applicationServer: res.status === 503 ? "MAINTENANCE" : "DISCONNECTED",
        applicationAvailability: "RECOVERING",
      }));
    } catch {
      setIndicators((prev) => ({
        ...prev,
        internet: typeof navigator !== "undefined" && !navigator.onLine ? "DISCONNECTED" : "CONNECTED",
        applicationServer: "DISCONNECTED",
        applicationAvailability: "RECOVERING",
      }));
    } finally {
      setIsChecking(false);
    }
  }, [descriptor, reset]);

  useEffect(() => {
    let active = true;
    const delay = computeBackoffDelayMs(attemptRef.current);
    setNextRetrySeconds(Math.ceil(delay / 1000));

    const timer = setTimeout(() => {
      if (!active) return;
      attemptRef.current += 1;
      setRetryAttempt(attemptRef.current);
      runCheck();
    }, delay);

    const tick = setInterval(() => {
      setNextRetrySeconds((prev) => (prev && prev > 1 ? prev - 1 : prev));
    }, 1000);

    return () => {
      active = false;
      clearTimeout(timer);
      clearInterval(tick);
    };
  }, [retryAttempt, runCheck]);

  return (
    <GlobalRecoveryScreen
      descriptor={descriptor}
      indicators={indicators}
      companyName={branding?.company_name || branding?.legal_name || "SATHUS TECHNOLOGY PRIVATE LIMITED"}
      logoUrl={branding?.logo_url || "/branding/logo.svg"}
      supportEmail={branding?.support_email || null}
      supportPhone={branding?.support_phone || null}
      website={branding?.website || null}
      retryAttempt={retryAttempt}
      nextRetrySeconds={nextRetrySeconds}
      isChecking={isChecking}
      isPausedOffline={typeof navigator !== "undefined" && !navigator.onLine}
      reloadLoopBlocked={false}
      inFlightTxns={getInFlightFinancialTransactions()}
      onRetryNow={() => {
        attemptRef.current += 1;
        setRetryAttempt(attemptRef.current);
        runCheck();
      }}
    />
  );
}
