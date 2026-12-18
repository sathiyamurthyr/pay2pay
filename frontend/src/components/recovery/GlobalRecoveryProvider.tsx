"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { GlobalRecoveryScreen } from "@/components/recovery/GlobalRecoveryScreen";
import {
  canPerformSafeRecoveryReload,
  classifyRecoveryError,
  computeBackoffDelayMs,
  getInFlightFinancialTransactions,
  RecoveryErrorDescriptor,
  RecoveryServiceIndicators,
  reportSanitizedRecoveryEvent,
  subscribeRecoveryEvents,
} from "@/lib/recovery-manager";

interface GlobalErrorBoundaryProps {
  children: React.ReactNode;
  onRenderError?: (descriptor: RecoveryErrorDescriptor) => void;
}

interface GlobalErrorBoundaryState {
  hasError: boolean;
  descriptor: RecoveryErrorDescriptor | null;
}

export class GlobalErrorBoundary extends React.Component<
  GlobalErrorBoundaryProps,
  GlobalErrorBoundaryState
> {
  constructor(props: GlobalErrorBoundaryProps) {
    super(props);
    this.state = { hasError: false, descriptor: null };
  }

  static getDerivedStateFromError(error: Error): GlobalErrorBoundaryState {
    const desc = classifyRecoveryError({
      message: error?.message || "Unexpected rendering failure",
      source: "RENDER",
      module: typeof window !== "undefined" ? window.location.pathname : "app",
    });
    return { hasError: true, descriptor: desc };
  }

  componentDidCatch(error: Error): void {
    const desc =
      this.state.descriptor ||
      classifyRecoveryError({
        message: error?.message || "Unexpected rendering failure",
        source: "RENDER",
        module: typeof window !== "undefined" ? window.location.pathname : "app",
      });
    this.props.onRenderError?.(desc);
  }

  render() {
    if (this.state.hasError && this.state.descriptor) {
      return null;
    }
    return this.props.children;
  }
}

const DEFAULT_INDICATORS: RecoveryServiceIndicators = {
  internet: "CHECKING",
  applicationServer: "CHECKING",
  database: "CHECKING",
  authenticationSession: "CHECKING",
  applicationAvailability: "RECOVERING",
};

export const GlobalRecoveryProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { branding } = useCompanyBranding();
  const pathname = usePathname();
  const router = useRouter();

  const [activeError, setActiveError] = useState<RecoveryErrorDescriptor | null>(null);
  const [indicators, setIndicators] = useState<RecoveryServiceIndicators>(DEFAULT_INDICATORS);
  const [retryAttempt, setRetryAttempt] = useState<number>(0);
  const [nextRetrySeconds, setNextRetrySeconds] = useState<number | null>(null);
  const [isChecking, setIsChecking] = useState<boolean>(false);
  const [isPausedOffline, setIsPausedOffline] = useState<boolean>(false);
  const [reloadLoopBlocked, setReloadLoopBlocked] = useState<boolean>(false);

  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const countdownTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const checkingRef = useRef<boolean>(false);
  const mountedRef = useRef<boolean>(true);
  const activeErrorRef = useRef<RecoveryErrorDescriptor | null>(null);
  const attemptRef = useRef<number>(0);

  useEffect(() => {
    activeErrorRef.current = activeError;
  }, [activeError]);

  useEffect(() => {
    attemptRef.current = retryAttempt;
  }, [retryAttempt]);

  const clearTimers = useCallback(() => {
    if (retryTimerRef.current) {
      clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    if (countdownTimerRef.current) {
      clearInterval(countdownTimerRef.current);
      countdownTimerRef.current = null;
    }
  }, []);

  const hasLocalSessionToken = useCallback((): boolean => {
    if (typeof document === "undefined") return false;
    const ck = document.cookie || "";
    return (
      ck.includes("p2p_retailer_token=") ||
      ck.includes("p2p_admin_token=") ||
      ck.includes("p2p_super_admin_token=") ||
      ck.includes("p2p_access_token=") ||
      ck.includes("pay2pay_access_token=") ||
      ck.includes("access_token=")
    );
  }, []);

  const runHealthProbe = useCallback(
    async (isManual: boolean): Promise<void> => {
      if (!mountedRef.current || checkingRef.current) return;
      const err = activeErrorRef.current;
      if (!err) return;

      if (err.category === "SECURITY") {
        setIndicators({
          internet: typeof navigator !== "undefined" && navigator.onLine === false ? "DISCONNECTED" : "CONNECTED",
          applicationServer: "CONNECTED",
          database: "CONNECTED",
          authenticationSession: "DISCONNECTED",
          applicationAvailability: "CONNECTED",
        });
        setNextRetrySeconds(null);
        return;
      }

      if (typeof navigator !== "undefined" && navigator.onLine === false) {
        setIsPausedOffline(true);
        setIndicators({
          internet: "DISCONNECTED",
          applicationServer: "DISCONNECTED",
          database: "DISCONNECTED",
          authenticationSession: hasLocalSessionToken() ? "CHECKING" : "DISCONNECTED",
          applicationAvailability: "DISCONNECTED",
        });
        setNextRetrySeconds(null);
        return;
      }

      setIsPausedOffline(false);
      checkingRef.current = true;
      setIsChecking(true);
      setIndicators((prev) => ({
        ...prev,
        internet: "CHECKING",
        applicationServer: "CHECKING",
        database: "CHECKING",
        applicationAvailability: "CHECKING",
      }));

      let serverOk = false;
      let dbOk = false;
      let maintenance = false;
      let authState: RecoveryServiceIndicators["authenticationSession"] = "CHECKING";

      try {
        const ctrl = new AbortController();
        const timeout = setTimeout(() => ctrl.abort(), 5000);
        const res = await fetch(`/api/v1/health/status?probe=1&_t=${Date.now()}`, {
          method: "GET",
          cache: "no-store",
          signal: ctrl.signal,
          headers: { "X-Sathus-Recovery-Probe": "1" },
        });
        clearTimeout(timeout);

        if (!res.ok) {
          throw new Error(`HTTP_${res.status}`);
        }
        const data = await res.json();
        const svcs = data?.services || {};
        maintenance = Boolean(data?.maintenance_mode);
        serverOk = true;
        dbOk = svcs.database === "CONNECTED" || Boolean(data?.db);
        if (svcs.authentication_session === "CONNECTED") {
          authState = "CONNECTED";
        } else if (svcs.authentication_session === "EXPIRED") {
          authState = "DISCONNECTED";
        } else {
          authState = hasLocalSessionToken() ? "RECOVERING" : "CONNECTED";
        }
      } catch {
        serverOk = false;
        dbOk = false;
        authState = hasLocalSessionToken() ? "RECOVERING" : "DISCONNECTED";
      }

      if (!mountedRef.current) return;

      const updatedIndicators: RecoveryServiceIndicators = {
        internet: typeof navigator !== "undefined" && navigator.onLine === false ? "DISCONNECTED" : serverOk ? "CONNECTED" : "RECOVERING",
        applicationServer: maintenance ? "MAINTENANCE" : serverOk ? "CONNECTED" : "DISCONNECTED",
        database: dbOk ? "CONNECTED" : "DISCONNECTED",
        authenticationSession: authState,
        applicationAvailability: maintenance ? "MAINTENANCE" : serverOk && dbOk ? "CONNECTED" : "RECOVERING",
      };
      setIndicators(updatedIndicators);

      const currentAttempts = attemptRef.current;
      const inFlight = getInFlightFinancialTransactions();

      if (!maintenance && serverOk && dbOk) {
        if (authState === "DISCONNECTED" && hasLocalSessionToken()) {
          // Session expired while offline: escalate cleanly to security state instead of blind retry
          setActiveError((prev) =>
            prev
              ? {
                  ...prev,
                  category: "SECURITY",
                  title: "Authentication Session Expired",
                  message: "Connectivity is restored, but your session expired. Please sign in again safely.",
                  shouldAutoRetry: false,
                  timestamp: new Date().toISOString(),
                }
              : prev
          );
          checkingRef.current = false;
          setIsChecking(false);
          return;
        }

        // Report sanitized recovery telemetry now that backend is healthy
        void reportSanitizedRecoveryEvent({
          errorReference: err.referenceId,
          errorCategory: err.category,
          correlationId: err.correlationId,
          module: err.module,
          httpStatus: err.httpStatus,
          recoveryAttempts: currentAttempts + 1,
          recoveryOutcome: "RECOVERED",
        });

        clearTimers();
        checkingRef.current = false;
        setIsChecking(false);
        setRetryAttempt(0);
        setNextRetrySeconds(null);

        // If full reload needed (e.g. render/chunk crash) AND no in-flight payment POST, safely replace GET URL once
        if (err.requiresFullReload && inFlight.length === 0) {
          if (canPerformSafeRecoveryReload()) {
            window.location.replace(window.location.href);
            return;
          }
          setReloadLoopBlocked(true);
          return;
        }

        // Soft recover without repeating any financial POST
        setActiveError(null);
        if (inFlight.length === 0) {
          router.refresh();
        }
        return;
      }

      checkingRef.current = false;
      setIsChecking(false);

      if (maintenance && err.category !== "MAINTENANCE") {
        setActiveError((prev) =>
          prev
            ? {
                ...prev,
                category: "MAINTENANCE",
                title: "Scheduled Maintenance in Progress",
                message: "Our services are temporarily undergoing maintenance. We will reconnect once complete.",
                httpStatus: 503,
                timestamp: new Date().toISOString(),
              }
            : prev
        );
      }

      // Schedule next exponential backoff attempt (or keep idle when tab hidden)
      const nextAttemptIdx = isManual ? currentAttempts : currentAttempts + 1;
      setRetryAttempt(nextAttemptIdx);
      clearTimers();

      if (typeof document !== "undefined" && document.visibilityState === "hidden") {
        setNextRetrySeconds(null);
        return;
      }

      const delayMs = maintenance ? 30000 : computeBackoffDelayMs(nextAttemptIdx);
      const targetTs = Date.now() + delayMs;
      setNextRetrySeconds(Math.max(1, Math.ceil(delayMs / 1000)));
      countdownTimerRef.current = setInterval(() => {
        const rem = Math.max(0, Math.ceil((targetTs - Date.now()) / 1000));
        setNextRetrySeconds(rem);
      }, 500);
      retryTimerRef.current = setTimeout(() => {
        clearTimers();
        void runHealthProbe(false);
      }, delayMs);
    },
    [clearTimers, hasLocalSessionToken, router]
  );

  const activateRecovery = useCallback(
    (descriptor: RecoveryErrorDescriptor) => {
      if (activeErrorRef.current && activeErrorRef.current.category === descriptor.category) {
        return;
      }
      clearTimers();
      setReloadLoopBlocked(false);
      setRetryAttempt(0);
      setActiveError(descriptor);
      activeErrorRef.current = descriptor;
      setTimeout(() => {
        void runHealthProbe(true);
      }, 50);
    },
    [clearTimers, runHealthProbe]
  );

  // Subscribe to API client errors
  useEffect(() => {
    return subscribeRecoveryEvents((descriptor) => {
      activateRecovery(descriptor);
    });
  }, [activateRecovery]);

  // Monitor browser online/offline, visibility, runtime & unhandled chunk errors
  useEffect(() => {
    if (typeof window === "undefined") return;

    const handleOffline = () => {
      setIsPausedOffline(true);
      activateRecovery(
        classifyRecoveryError({
          isOffline: true,
          source: "NETWORK",
          module: pathname || "portal",
        })
      );
    };

    const handleOnline = () => {
      setIsPausedOffline(false);
      if (activeErrorRef.current) {
        setRetryAttempt(0);
        void runHealthProbe(true);
      }
    };

    const handleVisibility = () => {
      if (!activeErrorRef.current) return;
      if (document.visibilityState === "visible") {
        void runHealthProbe(true);
      } else {
        clearTimers();
        setNextRetrySeconds(null);
      }
    };

    const handleWindowError = (event: ErrorEvent) => {
      const msg = event?.message || "";
      if (/ChunkLoadError|Loading chunk|Loading CSS chunk/i.test(msg)) {
        activateRecovery(
          classifyRecoveryError({
            message: msg,
            source: "RENDER",
            module: pathname || "portal",
          })
        );
      }
    };

    const handleUnhandledRejection = (event: PromiseRejectionEvent) => {
      const reason: any = event?.reason;
      const msg = String(reason?.message || reason || "");
      if (/ChunkLoadError|Loading chunk/i.test(msg)) {
        activateRecovery(
          classifyRecoveryError({
            message: msg,
            source: "RENDER",
            module: pathname || "portal",
          })
        );
      }
    };

    if (navigator.onLine === false) {
      handleOffline();
    }

    window.addEventListener("offline", handleOffline);
    window.addEventListener("online", handleOnline);
    document.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("error", handleWindowError);
    window.addEventListener("unhandledrejection", handleUnhandledRejection);

    return () => {
      clearTimers();
      window.removeEventListener("offline", handleOffline);
      window.removeEventListener("online", handleOnline);
      document.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("error", handleWindowError);
      window.removeEventListener("unhandledrejection", handleUnhandledRejection);
    };
  }, [activateRecovery, clearTimers, pathname, runHealthProbe]);

  // Stop background timers on route change cleanup / unmount
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      clearTimers();
    };
  }, [clearTimers]);

  const handleManualRetry = () => {
    setReloadLoopBlocked(false);
    setRetryAttempt(0);
    if (activeErrorRef.current?.requiresFullReload && getInFlightFinancialTransactions().length === 0) {
      window.location.replace(window.location.href);
      return;
    }
    void runHealthProbe(true);
  };

  const handleSecurityRedirect = () => {
    clearTimers();
    setActiveError(null);
    const p = (pathname || "").toLowerCase();
    const target = p.startsWith("/admin") ? "/admin/login" : p.startsWith("/super-admin") ? "/super-admin/login" : "/retailer/login";
    window.location.replace(target);
  };

  const handleVerifyFinancial = (route?: string) => {
    if (route) {
      setActiveError(null);
      router.push(route);
    }
  };

  const inFlightTxns = getInFlightFinancialTransactions();

  return (
    <GlobalErrorBoundary onRenderError={activateRecovery}>
      {children}
      {activeError ? (
        <GlobalRecoveryScreen
          descriptor={activeError}
          indicators={indicators}
          companyName={branding?.company_name || branding?.legal_name || "SATHUS TECHNOLOGY PRIVATE LIMITED"}
          logoUrl={branding?.logo_url || "/branding/logo.svg"}
          supportEmail={branding?.support_email}
          supportPhone={branding?.support_phone}
          website={branding?.website}
          retryAttempt={retryAttempt}
          nextRetrySeconds={nextRetrySeconds}
          isChecking={isChecking}
          isPausedOffline={isPausedOffline}
          reloadLoopBlocked={reloadLoopBlocked}
          inFlightTxns={inFlightTxns}
          onRetryNow={handleManualRetry}
          onDismissSecurityRedirect={handleSecurityRedirect}
          onVerifyFinancialStatus={handleVerifyFinancial}
        />
      ) : null}
    </GlobalErrorBoundary>
  );
};
