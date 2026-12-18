/**
 * Enterprise Global Error Recovery & Connectivity Manager
 * - Exponential backoff retry schedule: 1s -> 2s -> 5s -> 10s -> 20s -> 30s max (+ jitter)
 * - Safe classification across NETWORK, SERVER, APPLICATION, SECURITY, INFRASTRUCTURE, MAINTENANCE
 * - Financial Transaction Safety: never automatically repeats an in-flight financial debit/payment
 * - Strictly sanitizes references and never logs or stores MPINs, passwords, tokens, or PII
 */

export type RecoveryErrorCategory =
  | "NETWORK"
  | "SERVER"
  | "APPLICATION"
  | "SECURITY"
  | "INFRASTRUCTURE"
  | "MAINTENANCE";

import { registerCriticalTabWorkflow, unregisterCriticalTabWorkflow } from "./single-tab-manager";

export type ServiceIndicatorState =
  | "CONNECTED"
  | "CHECKING"
  | "DISCONNECTED"
  | "RECOVERING"
  | "MAINTENANCE";

export interface RecoveryServiceIndicators {
  internet: ServiceIndicatorState;
  applicationServer: ServiceIndicatorState;
  database: ServiceIndicatorState;
  authenticationSession: ServiceIndicatorState;
  applicationAvailability: ServiceIndicatorState;
}

export interface RecoveryErrorDescriptor {
  category: RecoveryErrorCategory;
  title: string;
  message: string;
  httpStatus?: number;
  referenceId: string;
  correlationId?: string;
  module: string;
  shouldAutoRetry: boolean;
  requiresFullReload?: boolean;
  timestamp: string;
}

export interface InFlightFinancialTxn {
  id: string;
  module: string;
  startedAt: string;
  verifyRoute?: string;
}

export const BACKOFF_INTERVALS_MS = [1000, 2000, 5000, 10000, 20000, 30000] as const;

const INFLIGHT_FIN_KEY = "sathus_inflight_financial_txn";
const RECOVERY_RELOAD_KEY = "sathus_frontend_recovery_reloads";
const MAX_RELOADS_WINDOW_MS = 25000;
const MAX_RELOADS_IN_WINDOW = 2;

export function generateErrorReferenceId(prefix: string): string {
  const cleanPrefix = (prefix || "APP").replace(/[^A-Z0-9]/gi, "").toUpperCase().slice(0, 6) || "APP";
  const timePart = Date.now().toString(36).toUpperCase().slice(-5);
  let randPart = "R000";
  try {
    if (typeof globalThis !== "undefined" && globalThis.crypto?.getRandomValues) {
      const buf = new Uint32Array(1);
      globalThis.crypto.getRandomValues(buf);
      randPart = buf[0].toString(36).toUpperCase().padStart(4, "0").slice(0, 4);
    } else {
      randPart = Math.floor(1000 + Math.random() * 8999).toString(36).toUpperCase();
    }
  } catch {}
  return `ERR-${cleanPrefix}-${timePart}-${randPart}`;
}

/**
 * Computes exponential backoff with +/- 20% randomized jitter capped at 30 seconds.
 */
export function computeBackoffDelayMs(attemptIndex: number, randomUnit?: number): number {
  const clampedIdx = Math.max(0, Math.min(attemptIndex, BACKOFF_INTERVALS_MS.length - 1));
  const base = BACKOFF_INTERVALS_MS[clampedIdx];
  const unit = typeof randomUnit === "number" && Number.isFinite(randomUnit) ? randomUnit : Math.random();
  const jitter = (unit * 0.4 - 0.2) * base;
  return Math.max(800, Math.min(30000, Math.round(base + jitter)));
}

export function isFinancialEndpoint(url?: string): boolean {
  if (!url) return false;
  const u = url.toLowerCase();
  return (
    u.includes("/bbps/utility/pay") ||
    u.includes("/mobile-recharge/prepaid/recharge") ||
    u.includes("/mobile-recharge/postpaid/pay-bill") ||
    u.includes("/mobile-recharge/pay") ||
    u.includes("/recharge/execute") ||
    u.includes("/dmt/transfer") ||
    u.includes("/payout/bulkpe/initiate") ||
    u.includes("/payouts/execute") ||
    u.includes("/payout/transfer") ||
    u.includes("/payin/initiate") ||
    u.includes("/wallet/debit") ||
    u.includes("/cc-bill-pay/pay")
  );
}

export function classifyRecoveryError(input: {
  status?: number;
  httpStatus?: number;
  code?: string;
  message?: string;
  isOffline?: boolean;
  source?: "API" | "RENDER" | "RUNTIME" | "INIT" | "NETWORK";
  module?: string;
  correlationId?: string;
}): RecoveryErrorDescriptor {
  const status = input.status ?? input.httpStatus;
  const codeUp = (input.code || "").toUpperCase();
  const msgRaw = (input.message || "").toLowerCase();
  const mod = (input.module || "Portal").slice(0, 60);
  const nowIso = new Date().toISOString();

  if (status === 401 || status === 403 || msgRaw.includes("session expired") || msgRaw.includes("unauthorized")) {
    return {
      category: "SECURITY",
      title: "Authentication Session Attention Required",
      message: "Your security session has expired or requires re-authentication before continuing.",
      httpStatus: status,
      referenceId: generateErrorReferenceId("SEC"),
      correlationId: input.correlationId,
      module: mod,
      shouldAutoRetry: false,
      timestamp: nowIso,
    };
  }

  if (
    status === 503 &&
    (msgRaw.includes("maintenance") || msgRaw.includes("draining") || codeUp.includes("MAINTENANCE"))
  ) {
    return {
      category: "MAINTENANCE",
      title: "Scheduled Maintenance in Progress",
      message: "Our services are temporarily undergoing maintenance. Connection checks will resume at extended intervals.",
      httpStatus: 503,
      referenceId: generateErrorReferenceId("MNT"),
      correlationId: input.correlationId,
      module: mod,
      shouldAutoRetry: true,
      timestamp: nowIso,
    };
  }

  if (
    input.isOffline ||
    codeUp === "ERR_NETWORK" ||
    codeUp === "ECONNABORTED" ||
    codeUp === "ETIMEDOUT" ||
    msgRaw.includes("network error") ||
    msgRaw.includes("failed to fetch") ||
    msgRaw.includes("timeout")
  ) {
    return {
      category: "NETWORK",
      title: "We're reconnecting you",
      message: "Your network connection appears interrupted or timed out. Please wait while we restore connectivity.",
      httpStatus: status,
      referenceId: generateErrorReferenceId("NET"),
      correlationId: input.correlationId,
      module: mod,
      shouldAutoRetry: true,
      timestamp: nowIso,
    };
  }

  if (status === 502 || status === 503 || status === 504 || status === 500) {
    return {
      category: "SERVER",
      title: "We're reconnecting you",
      message: "Our services are temporarily unavailable. Please wait while we restore your connection.",
      httpStatus: status,
      referenceId: generateErrorReferenceId(String(status)),
      correlationId: input.correlationId,
      module: mod,
      shouldAutoRetry: true,
      timestamp: nowIso,
    };
  }

  if (
    msgRaw.includes("database") ||
    msgRaw.includes("redis") ||
    msgRaw.includes("postgres") ||
    msgRaw.includes("infrastructure")
  ) {
    return {
      category: "INFRASTRUCTURE",
      title: "We're reconnecting you",
      message: "Core backend infrastructure is temporarily unavailable. Automatic recovery checks are active.",
      httpStatus: status,
      referenceId: generateErrorReferenceId("INF"),
      correlationId: input.correlationId,
      module: mod,
      shouldAutoRetry: true,
      timestamp: nowIso,
    };
  }

  const isChunkOrRender =
    input.source === "RENDER" ||
    msgRaw.includes("chunkloaderror") ||
    msgRaw.includes("loading chunk");

  return {
    category: "APPLICATION",
    title: "We're reconnecting you",
    message: isChunkOrRender
      ? "The application interface encountered a temporary loading interruption and is restoring safely."
      : "An unexpected application error occurred while communicating with the platform.",
    httpStatus: status,
    referenceId: generateErrorReferenceId("APP"),
    correlationId: input.correlationId,
    module: mod,
    shouldAutoRetry: true,
    requiresFullReload: isChunkOrRender,
    timestamp: nowIso,
  };
}

// ─── In-Flight Financial Safety Registry (Zero PII / Zero Tokens / Zero PINs) ───
const activeFinancialTxns = new Map<string, InFlightFinancialTxn>();

function syncInFlightStorage() {
  if (typeof window === "undefined") return;
  try {
    const arr = Array.from(activeFinancialTxns.values());
    if (arr.length === 0) {
      sessionStorage.removeItem(INFLIGHT_FIN_KEY);
    } else {
      sessionStorage.setItem(INFLIGHT_FIN_KEY, JSON.stringify(arr));
    }
  } catch {}
}

export function markFinancialTransactionInFlight(txn: {
  id: string;
  module: string;
  verifyRoute?: string;
}): void {
  if (!txn?.id) return;
  activeFinancialTxns.set(txn.id, {
    id: String(txn.id).slice(0, 64),
    module: String(txn.module || "Payment").slice(0, 64),
    startedAt: new Date().toISOString(),
    verifyRoute: txn.verifyRoute,
  });
  registerCriticalTabWorkflow(`fin:${txn.id}`);
  syncInFlightStorage();
}

export function clearFinancialTransactionInFlight(id?: string): void {
  if (!id) {
    activeFinancialTxns.forEach((_, k) => unregisterCriticalTabWorkflow(`fin:${k}`));
    activeFinancialTxns.clear();
  } else {
    activeFinancialTxns.delete(id);
    unregisterCriticalTabWorkflow(`fin:${id}`);
  }
  syncInFlightStorage();
}

export function getInFlightFinancialTransactions(): InFlightFinancialTxn[] {
  if (activeFinancialTxns.size > 0) {
    return Array.from(activeFinancialTxns.values());
  }
  if (typeof window !== "undefined") {
    try {
      const raw = sessionStorage.getItem(INFLIGHT_FIN_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          const cutoff = Date.now() - 10 * 60 * 1000;
          return parsed.filter((x: any) => x?.id && new Date(x.startedAt || 0).getTime() >= cutoff);
        }
      }
    } catch {}
  }
  return [];
}

export function canPerformSafeRecoveryReload(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const now = Date.now();
    const raw = sessionStorage.getItem(RECOVERY_RELOAD_KEY) || "[]";
    const parsed = JSON.parse(raw);
    const recent = Array.isArray(parsed)
      ? parsed.filter((ts: number) => typeof ts === "number" && now - ts < MAX_RELOADS_WINDOW_MS)
      : [];
    if (recent.length >= MAX_RELOADS_IN_WINDOW) {
      return false;
    }
    recent.push(now);
    sessionStorage.setItem(RECOVERY_RELOAD_KEY, JSON.stringify(recent));
    return true;
  } catch {
    return true;
  }
}

// ─── Event Bus for ApiClient -> GlobalRecoveryProvider ─────────────────────────
type RecoveryListener = (descriptor: RecoveryErrorDescriptor) => void;
const listeners = new Set<RecoveryListener>();

export function subscribeRecoveryEvents(fn: RecoveryListener): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

export function emitRecoveryError(descriptor: RecoveryErrorDescriptor): void {
  listeners.forEach((fn) => {
    try {
      fn(descriptor);
    } catch {}
  });
}

export async function reportSanitizedRecoveryEvent(params: {
  errorReference: string;
  errorCategory: RecoveryErrorCategory;
  correlationId?: string;
  module?: string;
  httpStatus?: number;
  recoveryAttempts: number;
  recoveryOutcome: "DETECTED" | "RECOVERED" | "FAILED" | "MAINTENANCE";
}): Promise<void> {
  if (typeof window === "undefined" || navigator.onLine === false) return;
  try {
    await fetch("/api/v1/observability/client-events", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Sathus-Recovery-Probe": "1",
      },
      body: JSON.stringify({
        error_reference: params.errorReference.slice(0, 64),
        error_category: params.errorCategory,
        correlation_id: params.correlationId?.slice(0, 64) || null,
        module: (params.module || window.location.pathname || "portal").slice(0, 80),
        http_status: typeof params.httpStatus === "number" ? params.httpStatus : null,
        recovery_attempts: Math.max(0, params.recoveryAttempts),
        recovery_outcome: params.recoveryOutcome,
      }),
    });
  } catch {
    // Non-blocking telemetry
  }
}
