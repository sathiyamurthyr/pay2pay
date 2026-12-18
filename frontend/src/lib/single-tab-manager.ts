/**
 * Enterprise Single Active Browser Tab Manager (Pure In-Memory)
 * - Generates a cryptographically unique tabId strictly in memory (zero localStorage/sessionStorage/IndexedDB)
 * - Tracks critical in-flight workflows in memory for safe beforeunload prompting
 * - Coordinates BroadcastChannel cross-tab ownership & duplicate-tab blocking events
 */

export type TabPortalType = "RETAILER" | "ADMIN";
export type TabOwnershipState = "CHECKING" | "ACTIVE" | "BLOCKED";

export interface TabScopeIdentity {
  companyId: string | number;
  userTypeRefId: string | number;
  userRefId: string | number;
  userId: string;
  sessionId?: string;
  portal: TabPortalType;
}

function generateSecureTabId(): string {
  try {
    if (typeof globalThis !== "undefined" && globalThis.crypto) {
      if (typeof globalThis.crypto.randomUUID === "function") {
        return `tab_${globalThis.crypto.randomUUID().replace(/-/g, "")}`;
      }
      if (typeof globalThis.crypto.getRandomValues === "function") {
        const bytes = new Uint8Array(16);
        globalThis.crypto.getRandomValues(bytes);
        const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
        return `tab_${hex}`;
      }
    }
  } catch {}
  return `tab_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 12)}`;
}

// Strict in-memory singleton per browser tab runtime
const IN_MEMORY_TAB_ID: string = generateSecureTabId();
let currentPortalContext: TabPortalType = "RETAILER";
let currentOwnershipState: TabOwnershipState = "CHECKING";

// Active critical workflows kept strictly in memory (prevents closing mid-transaction / unsaved critical forms)
const criticalWorkflowRegistry = new Set<string>();
let tabUserInteracted = false;
let intentionalTabExit = false;

export function markTabUserInteracted(): void {
  tabUserInteracted = true;
}

export function hasTabUserInteracted(): boolean {
  if (tabUserInteracted) return true;
  try {
    if (typeof navigator !== "undefined") {
      const ua = (navigator as unknown as { userActivation?: { hasBeenActive?: boolean } }).userActivation;
      if (ua?.hasBeenActive) {
        tabUserInteracted = true;
        return true;
      }
    }
  } catch {}
  return false;
}

export function markIntentionalTabExit(intentional: boolean): void {
  intentionalTabExit = intentional;
}

export function isIntentionalTabExit(): boolean {
  return intentionalTabExit;
}

export function getInMemoryTabId(): string {
  return IN_MEMORY_TAB_ID;
}

export function setCurrentTabPortalContext(portal: TabPortalType): void {
  currentPortalContext = portal;
}

export function getCurrentTabPortalContext(): TabPortalType {
  return currentPortalContext;
}

export function setCurrentTabOwnershipState(state: TabOwnershipState): void {
  currentOwnershipState = state;
}

export function getCurrentTabOwnershipState(): TabOwnershipState {
  return currentOwnershipState;
}

export function registerCriticalTabWorkflow(workflowKey: string): void {
  if (workflowKey) criticalWorkflowRegistry.add(workflowKey);
}

export function unregisterCriticalTabWorkflow(workflowKey: string): void {
  if (workflowKey) criticalWorkflowRegistry.delete(workflowKey);
}

export function hasActiveCriticalTabWorkflow(): boolean {
  return criticalWorkflowRegistry.size > 0;
}

export function clearAllCriticalTabWorkflows(): void {
  criticalWorkflowRegistry.clear();
}

export function resolveTabPortalFromLocation(pathname?: string, hostname?: string, port?: string): TabPortalType {
  const path = (pathname || (typeof window !== "undefined" ? window.location.pathname : "")).toLowerCase();
  const host = (hostname || (typeof window !== "undefined" ? window.location.hostname : "")).toLowerCase();
  const p = port || (typeof window !== "undefined" ? window.location.port : "");

  if (
    p === "4002" ||
    p === "4003" ||
    host.startsWith("admin.") ||
    host.startsWith("super-admin.") ||
    host.startsWith("superadmin.") ||
    path.startsWith("/admin") ||
    path.startsWith("/super-admin")
  ) {
    return "ADMIN";
  }
  return "RETAILER";
}

export function buildBroadcastChannelName(scope: TabScopeIdentity): string {
  const s = scope.sessionId || `${scope.userId}:${scope.portal}`;
  return `sathus_single_tab:${scope.portal}:${scope.companyId}:${scope.userTypeRefId}:${scope.userRefId}:${scope.userId}:${s}`;
}

export interface TabBroadcastMessage {
  type: "TAB_HELLO" | "TAB_OWNER_ACK" | "TAB_RELEASED";
  tabId: string;
  portal: TabPortalType;
  userId: string;
  sentAt: number;
}

type DuplicateBlockedListener = () => void;
const blockedListeners = new Set<DuplicateBlockedListener>();

export function subscribeDuplicateTabBlocked(listener: DuplicateBlockedListener): () => void {
  blockedListeners.add(listener);
  return () => {
    blockedListeners.delete(listener);
  };
}

export function emitDuplicateTabBlocked(): void {
  currentOwnershipState = "BLOCKED";
  blockedListeners.forEach((fn) => {
    try {
      fn();
    } catch {}
  });
}
