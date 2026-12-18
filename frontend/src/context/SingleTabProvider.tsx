"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { apiClient } from "@/lib/api";
import { getAuthToken } from "@/context/SessionSecurityProvider";
import { getInFlightFinancialTransactions } from "@/lib/recovery-manager";
import {
  buildBroadcastChannelName,
  getCurrentTabOwnershipState,
  getInMemoryTabId,
  hasTabUserInteracted,
  isIntentionalTabExit,
  markIntentionalTabExit,
  markTabUserInteracted,
  resolveTabPortalFromLocation,
  setCurrentTabOwnershipState,
  setCurrentTabPortalContext,
  subscribeDuplicateTabBlocked,
  TabBroadcastMessage,
  TabOwnershipState,
  TabScopeIdentity,
} from "@/lib/single-tab-manager";
import { SingleTabBlockedScreen } from "@/components/security/SingleTabBlockedScreen";

const HEARTBEAT_INTERVAL_MS = 10_000;

export const SingleTabProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, loading: authLoading } = useAuth();
  const { branding } = useCompanyBranding();
  const pathname = usePathname();

  const portal = useMemo(() => resolveTabPortalFromLocation(pathname || ""), [pathname]);
  const [tabState, setTabState] = useState<TabOwnershipState>("CHECKING");
  const [checking, setChecking] = useState<boolean>(false);

  const tabId = useMemo(() => getInMemoryTabId(), []);
  const stateRef = useRef<TabOwnershipState>("CHECKING");
  const bcRef = useRef<BroadcastChannel | null>(null);
  const hbTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const claimingRef = useRef<boolean>(false);
  const mountedRef = useRef<boolean>(true);
  const releasedRef = useRef<boolean>(false);

  useEffect(() => {
    setCurrentTabPortalContext(portal);
  }, [portal]);

  const updateState = useCallback((next: TabOwnershipState) => {
    stateRef.current = next;
    setCurrentTabOwnershipState(next);
    setTabState(next);
  }, []);

  const uAny = user as unknown as Record<string, unknown> | null;
  const scopeUserId = user ? String(user.id || uAny?.public_id || "").trim() : "";
  const scopeCompanyId = user ? String(uAny?.company_ref_id ?? uAny?.company_id ?? 0) : "";
  const scopeUserTypeRefId = user ? String(uAny?.user_type_ref_id ?? (portal === "ADMIN" ? 1 : 2)) : "";
  const scopeUserRefId = user ? String(uAny?.user_ref_id ?? uAny?.retailer_ref_id ?? uAny?.admin_user_ref_id ?? 0) : "";
  const scopeSessionId = user && typeof uAny?.session_id === "string" ? uAny.session_id : undefined;

  const userScope: TabScopeIdentity | null = useMemo(() => {
    if (!scopeUserId) return null;
    return {
      companyId: scopeCompanyId,
      userTypeRefId: scopeUserTypeRefId,
      userRefId: scopeUserRefId,
      userId: scopeUserId,
      sessionId: scopeSessionId,
      portal,
    };
  }, [portal, scopeCompanyId, scopeSessionId, scopeUserId, scopeUserRefId, scopeUserTypeRefId]);

  const claimServerOwnership = useCallback(async () => {
    if (!userScope || claimingRef.current || !mountedRef.current) return;
    claimingRef.current = true;
    setChecking(true);

    try {
      await apiClient.post(
        "/session/tab/claim",
        { tab_id: tabId, portal: userScope.portal },
        {
          headers: {
            "X-Tab-Id": tabId,
            "X-Portal-Context": userScope.portal,
          },
          _skipGlobalRecovery: true,
        } as Record<string, unknown>
      );
      if (mountedRef.current) {
        releasedRef.current = false;
        updateState("ACTIVE");
      }
    } catch (err: unknown) {
      const e = err as { response?: { status?: number } };
      if (!mountedRef.current) return;
      if (e?.response?.status === 409) {
        updateState("BLOCKED");
      } else if (!e?.response) {
        // Temporary network interruption: do NOT revoke an already-active owner,
        // and fail open cleanly if this was the sole tab initializing during flaky network
        if (stateRef.current === "CHECKING") {
          updateState("ACTIVE");
        }
      }
    } finally {
      claimingRef.current = false;
      if (mountedRef.current) setChecking(false);
    }
  }, [tabId, updateState, userScope]);

  const sendHeartbeat = useCallback(async () => {
    if (!userScope || stateRef.current !== "ACTIVE" || !mountedRef.current) return;
    if (typeof navigator !== "undefined" && navigator.onLine === false) {
      // Do not release or demote active tab due to temporary offline drop
      return;
    }
    try {
      await apiClient.post(
        "/session/tab/heartbeat",
        { tab_id: tabId, portal: userScope.portal },
        {
          headers: {
            "X-Tab-Id": tabId,
            "X-Portal-Context": userScope.portal,
          },
          _skipGlobalRecovery: true,
        } as Record<string, unknown>
      );
    } catch (err: unknown) {
      const e = err as { response?: { status?: number } };
      if (e?.response?.status === 409 && mountedRef.current) {
        updateState("BLOCKED");
      }
      // Transient 5xx or network timeout leaves ACTIVE tab intact
    }
  }, [tabId, updateState, userScope]);

  const releaseServerOwnership = useCallback(
    () => {
      if (!userScope || stateRef.current !== "ACTIVE" || releasedRef.current) return;
      releasedRef.current = true;

      const body = JSON.stringify({ tab_id: tabId, portal: userScope.portal });
      const tok = getAuthToken();

      // Broadcast first so peer blocked tabs receive immediate notification
      try {
        bcRef.current?.postMessage({
          type: "TAB_RELEASED",
          tabId,
          portal: userScope.portal,
          userId: userScope.userId,
          sentAt: Date.now(),
        } satisfies TabBroadcastMessage);
      } catch {}

      // sendBeacon survives Chromium pagehide/navigation reliably with same-origin cookies
      let beaconDispatched = false;
      if (typeof navigator !== "undefined" && typeof navigator.sendBeacon === "function") {
        try {
          const blob = new Blob([body], { type: "application/json" });
          beaconDispatched = navigator.sendBeacon("/api/v1/session/tab/release", blob);
        } catch {}
      }

      // Also dispatch keepalive fetch when a Bearer token is present or if sendBeacon failed
      if (typeof fetch !== "undefined" && (Boolean(tok) || !beaconDispatched)) {
        const headers: Record<string, string> = {
          "Content-Type": "application/json",
          "X-Tab-Id": tabId,
          "X-Portal-Context": userScope.portal,
        };
        if (tok) {
          headers.Authorization = `Bearer ${tok}`;
        }
        try {
          void fetch("/api/v1/session/tab/release", {
            method: "POST",
            credentials: "include",
            keepalive: true,
            headers,
            body,
          }).catch(() => {});
        } catch {}
      }
    },
    [tabId, userScope]
  );

  // Coordinate BroadcastChannel + atomic server lease + heartbeat + beforeunload/pagehide
  useEffect(() => {
    mountedRef.current = true;
    if (authLoading || !userScope) {
      return;
    }

    const channelName = buildBroadcastChannelName(userScope);
    let bc: BroadcastChannel | null = null;
    let sawOwnerViaBroadcast = false;

    if (typeof window !== "undefined" && typeof BroadcastChannel !== "undefined") {
      try {
        bc = new BroadcastChannel(channelName);
        bcRef.current = bc;
        bc.onmessage = (event: MessageEvent<TabBroadcastMessage>) => {
          const msg = event?.data;
          if (!msg || msg.tabId === tabId) return;

          if (msg.type === "TAB_HELLO") {
            if (stateRef.current === "ACTIVE") {
              bc?.postMessage({
                type: "TAB_OWNER_ACK",
                tabId,
                portal: userScope.portal,
                userId: userScope.userId,
                sentAt: Date.now(),
              } satisfies TabBroadcastMessage);
            }
          } else if (msg.type === "TAB_OWNER_ACK") {
            if (stateRef.current !== "ACTIVE") {
              sawOwnerViaBroadcast = true;
              updateState("BLOCKED");
            }
          } else if (msg.type === "TAB_RELEASED") {
            if (stateRef.current === "BLOCKED") {
              // Brief pause lets closing tab's keepalive release finish before server claim check
              setTimeout(() => {
                if (mountedRef.current && stateRef.current === "BLOCKED") {
                  void claimServerOwnership();
                }
              }, 120);
            }
          }
        };

        bc.postMessage({
          type: "TAB_HELLO",
          tabId,
          portal: userScope.portal,
          userId: userScope.userId,
          sentAt: Date.now(),
        } satisfies TabBroadcastMessage);
      } catch {}
    }

    // Small yield allows instant BroadcastChannel peer ACK to resolve before claiming,
    // while server-side Redis atomic SET NX enforces even across simultaneous tabs.
    const initTimer = setTimeout(() => {
      if (!sawOwnerViaBroadcast) {
        void claimServerOwnership();
      }
    }, 45);

    hbTimerRef.current = setInterval(() => {
      void sendHeartbeat();
    }, HEARTBEAT_INTERVAL_MS);

    const handlePageHide = () => {
      releaseServerOwnership();
    };

    const handleOnline = () => {
      if (stateRef.current === "ACTIVE") {
        void sendHeartbeat();
      }
    };

    const unsubBlocked = subscribeDuplicateTabBlocked(() => {
      if (mountedRef.current) {
        updateState("BLOCKED");
      }
    });

    window.addEventListener("pagehide", handlePageHide);
    window.addEventListener("unload", handlePageHide);
    window.addEventListener("online", handleOnline);

    return () => {
      mountedRef.current = false;
      clearTimeout(initTimer);
      if (hbTimerRef.current) clearInterval(hbTimerRef.current);
      window.removeEventListener("pagehide", handlePageHide);
      window.removeEventListener("unload", handlePageHide);
      window.removeEventListener("online", handleOnline);
      unsubBlocked();
      try {
        bc?.close();
      } catch {}
      bcRef.current = null;
    };
  }, [authLoading, claimServerOwnership, releaseServerOwnership, sendHeartbeat, tabId, updateState, userScope]);

  // Persistent global beforeunload protection for active authenticated tabs:
  // - Registered after user interaction (or existing browser userActivation)
  // - Independent of route changes and component re-renders (keyed only by isAuthenticated)
  // - Never triggers on blocked secondary tabs or deliberate logout
  // - Does NOT release ownership on beforeunload; pagehide/unload releases only after Leave confirmation
  const isAuthenticated = Boolean(userScope && !authLoading);
  const isAuthenticatedRef = useRef<boolean>(isAuthenticated);
  isAuthenticatedRef.current = isAuthenticated;

  useEffect(() => {
    if (!isAuthenticated || typeof window === "undefined") return;
    markIntentionalTabExit(false);

    let beforeUnloadAttached = false;
    const handleBeforeUnload = (event: BeforeUnloadEvent): string | undefined => {
      if (!isAuthenticatedRef.current) return undefined;
      if (isIntentionalTabExit()) return undefined;
      if (stateRef.current !== "ACTIVE" && getCurrentTabOwnershipState() !== "ACTIVE") {
        return undefined;
      }
      event.preventDefault();
      event.returnValue = "";
      return "";
    };

    const registerBeforeUnload = () => {
      if (beforeUnloadAttached) return;
      beforeUnloadAttached = true;
      window.addEventListener("beforeunload", handleBeforeUnload);
    };

    const interactionEvents: Array<keyof WindowEventMap> = [
      "pointerdown",
      "mousedown",
      "keydown",
      "touchstart",
      "input",
      "click",
    ];

    const onFirstInteraction = () => {
      markTabUserInteracted();
      registerBeforeUnload();
      interactionEvents.forEach((evt) => {
        window.removeEventListener(evt, onFirstInteraction, true);
      });
    };

    if (hasTabUserInteracted()) {
      registerBeforeUnload();
    } else {
      interactionEvents.forEach((evt) => {
        window.addEventListener(evt, onFirstInteraction, { capture: true, passive: true });
      });
    }

    return () => {
      interactionEvents.forEach((evt) => {
        window.removeEventListener(evt, onFirstInteraction, true);
      });
      if (beforeUnloadAttached) {
        window.removeEventListener("beforeunload", handleBeforeUnload);
        beforeUnloadAttached = false;
      }
    };
  }, [isAuthenticated]);

  const portalLabel = portal === "ADMIN" ? "Admin Portal" : "Retailer Portal";
  const inFlightTxns = getInFlightFinancialTransactions();

  return (
    <>
      {children}
      {userScope && tabState === "BLOCKED" && (
        <SingleTabBlockedScreen
          portalLabel={portalLabel}
          companyName={branding?.company_name || branding?.legal_name || "SATHUS TECHNOLOGY PRIVATE LIMITED"}
          logoUrl={branding?.logo_url || "/branding/logo.svg"}
          checking={checking}
          hasInFlightTx={inFlightTxns.length > 0}
          onRetryCheck={() => void claimServerOwnership()}
        />
      )}
    </>
  );
};

export default SingleTabProvider;
