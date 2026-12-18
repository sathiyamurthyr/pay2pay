"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiClient } from "@/lib/api";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { useTransactionMemoryStore } from "@/stores/use-transaction-memory-store";
import { collectSilentTelemetry, queuePendingLoginLocation } from "@/lib/telemetry";
import {
  clearAllCriticalTabWorkflows,
  getInMemoryTabId,
  markIntentionalTabExit,
  resolveTabPortalFromLocation,
} from "@/lib/single-tab-manager";

export type UserRole = "PLATFORM_ADMIN" | "RETAILER" | "OPERATIONS_ADMIN" | "SUPER_ADMIN" | "SD" | "DIST";

export interface User {
  public_id: string;
  email: string;
  full_name: string;
  tenant_id: string;
  roles: string[];
  user_type?: string;
  mfa_enabled?: boolean;
  approval_status?: string;
  status?: string;
  is_approved?: boolean;
}

export interface AuthContextType {
  user: User | null;
  loading: boolean;
  activeRole: UserRole;
  isRetailer: boolean;
  isAdmin: boolean;
  switchRole: (role: UserRole) => void;
  login: (emailOrUsername: string, password: string, mfaCode?: string) => Promise<unknown>;
  logout: () => void;
  isAuthenticated: boolean;
}

const AuthContext = createContext<AuthContextType>({
  user: null,
  loading: true,
  activeRole: "RETAILER",
  isRetailer: true,
  isAdmin: false,
  switchRole: () => {},
  login: async () => {},
  logout: () => {},
  isAuthenticated: false,
});

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [activeRole, setActiveRole] = useState<UserRole>("RETAILER");
  const [loading, setLoading] = useState(true);
  const router = useRouter();

  // 1. Synchronize authentication state with secure session cookies
  useEffect(() => {
    const initAuth = async () => {
      if (typeof document === "undefined") {
        setLoading(false);
        return;
      }

      // Check for valid session cookie or localStorage token
      const port = typeof window !== "undefined" ? window.location.port : "";
      const path = typeof window !== "undefined" ? window.location.pathname : "";
      const host = typeof window !== "undefined" ? window.location.hostname.toLowerCase() : "";
      const isAdminHost = host.startsWith("admin.") || host.includes("admin.smspay.store") || host.includes("admin.near4you.store") || host.includes("admin.pay2pay.in");
      const isSuperAdminHost = port === "4003" || host.startsWith("super-admin.") || host.startsWith("superadmin.");
      const isRetailerHost = host.startsWith("retailer.");

      let portTokenKey: string | null = null;
      let portRole: UserRole | null = null;
      if (port === "4001" || isRetailerHost || path.startsWith("/retailer")) {
        portTokenKey = "p2p_retailer_token";
        portRole = "RETAILER";
      } else if (port === "4002" || isAdminHost || path.startsWith("/admin")) {
        portTokenKey = "p2p_admin_token";
        portRole = "PLATFORM_ADMIN";
      } else if (isSuperAdminHost || path.startsWith("/super-admin")) {
        portTokenKey = "p2p_super_admin_token";
        portRole = "SUPER_ADMIN";
      }

      const cookies = document.cookie.split("; ");
      let cookieToken: string | null = null;

      if (portTokenKey) {
        const specificCookie = cookies.find((row) => row.startsWith(`${portTokenKey}=`));
        if (specificCookie) {
          cookieToken = specificCookie.split("=")[1]?.trim() || null;
        }
      }

      if (!cookieToken) {
        const tokenCookie = cookies.find((row) =>
          row.startsWith("p2p_access_token=") ||
          row.startsWith("pay2pay_access_token=") ||
          row.startsWith("pay2pay_auth_token=") ||
          row.startsWith("p2p_sales_token=") ||
          row.startsWith("pay2pay_sales_token=") ||
          row.startsWith("access_token=") ||
          row.startsWith("token=")
        );
        cookieToken = tokenCookie ? tokenCookie.split("=")[1]?.trim() || null : null;
      }

      const remCookie = cookies.find((row) => row.startsWith("p2p_remember_session="));
      const remVal = remCookie ? remCookie.split("=")[1]?.trim() : (typeof window !== "undefined" ? localStorage.getItem("p2p_remember_session") : null);
      const isRememberSession = remVal !== "false";

      // If Remember Session was false and the session cookie expired on browser close (cookieToken is missing):
      // Terminate the session and do not restore from localStorage.
      if (!isRememberSession && !cookieToken) {
        if (typeof localStorage !== "undefined") {
          localStorage.removeItem("p2p_access_token");
          localStorage.removeItem("pay2pay_access_token");
          localStorage.removeItem("pay2pay_auth_token");
          localStorage.removeItem("p2p_retailer_token");
          localStorage.removeItem("access_token");
          localStorage.removeItem("token");
        }
        setUser(null);
        setLoading(false);
        return;
      }

      const lsToken =
        typeof window !== "undefined"
          ? (portTokenKey ? localStorage.getItem(portTokenKey) : null) ||
            localStorage.getItem("p2p_access_token") ||
            localStorage.getItem("pay2pay_access_token") ||
            localStorage.getItem("pay2pay_auth_token") ||
            localStorage.getItem("p2p_sales_token") ||
            localStorage.getItem("pay2pay_sales_token") ||
            localStorage.getItem("access_token") ||
            localStorage.getItem("token")
          : null;

      const tokenValue = cookieToken || (lsToken ? lsToken.trim() : null);

      if (!tokenValue || tokenValue.trim().length < 10) {
        // No valid session token found: wipe any stale in-memory & local state
        setUser(null);
        setLoading(false);
        return;
      }

      // Synchronize cookies adhering to remember_session duration
      const now = Date.now();
      const cookieDuration = isRememberSession ? "; max-age=2592000" : "";
      if (tokenValue) {
        document.cookie = `p2p_access_token=${tokenValue}; path=/; SameSite=Lax${cookieDuration}`;
        document.cookie = `pay2pay_access_token=${tokenValue}; path=/; SameSite=Lax${cookieDuration}`;
        document.cookie = `access_token=${tokenValue}; path=/; SameSite=Lax${cookieDuration}`;
        document.cookie = `p2p_account_access=ALLOWED; path=/; SameSite=Lax${cookieDuration}`;
        document.cookie = `p2p_destination=DASHBOARD; path=/; SameSite=Lax${cookieDuration}`;
        document.cookie = `p2p_remember_session=${isRememberSession ? "true" : "false"}; path=/; SameSite=Lax${cookieDuration}`;
      }

      // Read user_type_ref_id from cookie or localStorage
      const userTypeCookie = cookies.find((row) =>
        row.startsWith("p2p_user_type_ref_id=") || row.startsWith("pay2pay_user_type_ref_id=")
      );
      const storedUserType =
        (typeof window !== "undefined"
          ? localStorage.getItem("p2p_user_type_ref_id") || localStorage.getItem("pay2pay_user_type_ref_id")
          : null) ||
        (userTypeCookie ? userTypeCookie.split("=")[1]?.trim() : null);

      let storedRole: UserRole = portRole || "RETAILER";
      if (storedUserType === "4") storedRole = "SD";
      else if (storedUserType === "3") storedRole = "DIST";
      else if (storedUserType === "1") storedRole = "PLATFORM_ADMIN";
      else if (storedUserType === "2") storedRole = "RETAILER";
      else {
        const roleCookie = cookies.find((row) =>
          row.startsWith("p2p_user_role=") || row.startsWith("pay2pay_user_role=")
        );
        const rawRole =
          (typeof window !== "undefined"
            ? localStorage.getItem("p2p_user_role") || localStorage.getItem("pay2pay_user_role")
            : null) ||
          (roleCookie ? roleCookie.split("=")[1]?.trim() : null);

        if (rawRole) {
          const upper = rawRole.toUpperCase();
          if (upper === "SD" || upper === "SUPER_DISTRIBUTOR") storedRole = "SD";
          else if (upper === "DIST" || upper === "DISTRIBUTOR") storedRole = "DIST";
          else if (upper === "ADMIN" || upper === "PLATFORM_ADMIN" || upper === "SUPER_ADMIN") storedRole = "PLATFORM_ADMIN";
          else storedRole = "RETAILER";
        }
      }

      if (typeof window !== "undefined") {
        if (!portRole) {
          document.cookie = `p2p_user_role=${storedRole}; path=/; SameSite=Lax${cookieDuration}`;
          document.cookie = `pay2pay_user_role=${storedRole}; path=/; SameSite=Lax${cookieDuration}`;
        }
        if (storedUserType) {
          if (!portRole) {
            document.cookie = `p2p_user_type_ref_id=${storedUserType}; path=/; SameSite=Lax${cookieDuration}`;
            document.cookie = `pay2pay_user_type_ref_id=${storedUserType}; path=/; SameSite=Lax${cookieDuration}`;
          }
          localStorage.setItem("p2p_user_type_ref_id", storedUserType);
          localStorage.setItem("pay2pay_user_type_ref_id", storedUserType);
        }
        if (!portRole) {
          localStorage.setItem("p2p_user_role", storedRole);
          localStorage.setItem("pay2pay_user_role", storedRole);
        }
        localStorage.setItem("p2p_session_start_time", String(now));
        localStorage.setItem("p2p_session_last_active", String(now));
        localStorage.setItem("p2p_retailer_approval_status", "APPROVED");
        localStorage.setItem("p2p_account_access", "ALLOWED");
      }

      // Load transient user profile details
      try {
        const host = typeof window !== "undefined" ? window.location.hostname.toLowerCase() : "";
        const port = typeof window !== "undefined" ? window.location.port : "";
        const isSmspay = host.includes("smspay") || port === "4002";
        const isNear4you = host.includes("near4you") || port === "4001";
        const isPay2pay = host.includes("pay2pay") || port === "3000" || port === "4003";

        const storedUser = localStorage.getItem("user_info") || localStorage.getItem("pay2pay_user_data");
        let parsed: any = null;
        if (storedUser) {
          try {
            const temp = JSON.parse(storedUser);
            const compRef = temp.company_ref_id;
            const compCode = (temp.company_code || "").toUpperCase();
            const isMismatch =
              (isSmspay && (compRef === 47 || compRef === 1 || compCode === "PAY2PAY" || compCode === "NEAR4YOU" || (temp.retailer_code && (String(temp.retailer_code).startsWith("P2P-") || String(temp.retailer_code).startsWith("N4U-"))))) ||
              (isNear4you && (compRef === 47 || compRef === 2 || compCode === "PAY2PAY" || compCode === "SMSPAY" || (temp.retailer_code && (String(temp.retailer_code).startsWith("P2P-") || String(temp.retailer_code).startsWith("SMSP-"))))) ||
              (isPay2pay && (compRef === 2 || compRef === 1 || compCode === "SMSPAY" || compCode === "NEAR4YOU" || (temp.retailer_code && (String(temp.retailer_code).startsWith("SMSP-") || String(temp.retailer_code).startsWith("N4U-")))));

            if (!isMismatch) {
              parsed = temp;
            }
          } catch {}
        }

        if (parsed) {
          if (!parsed.roles || !Array.isArray(parsed.roles)) {
            parsed.roles = [parsed.role || storedRole];
          }
          parsed.is_approved = true;
          parsed.approval_status = "APPROVED";
          parsed.status = "ACTIVE";
          setUser(parsed);
          const isRet = parsed.roles.includes("RETAILER") || parsed.role === "RETAILER";
          setActiveRole(isRet ? "RETAILER" : "PLATFORM_ADMIN");
        } else {
          // Construct minimal profile from active session
          const fallbackDomain = (host.includes("smspay") || port === "4002")
            ? "smspay.store"
            : (host.includes("near4you") || port === "4001")
            ? "near4you.store"
            : "pay2pay.in";

          const minimalProfile: User = {
            public_id: "authenticated_session",
            email: `merchant@${fallbackDomain}`,
            full_name: storedRole === "SD" ? "Super Distributor" : storedRole === "DIST" ? "Distributor Partner" : "Retailer Partner",
            tenant_id: "547aa7bb-a790-4fe2-bd5b-27214ed176c8",
            roles: [storedRole],
            approval_status: "APPROVED",
            status: "ACTIVE",
            is_approved: true,
          };
          setUser(minimalProfile);
          if (typeof window !== "undefined") {
            localStorage.setItem("user_info", JSON.stringify(minimalProfile));
            localStorage.setItem("pay2pay_user_data", JSON.stringify(minimalProfile));
          }
          setActiveRole(storedRole.includes("ADMIN") ? "PLATFORM_ADMIN" : "RETAILER");
        }
      } catch {
        setUser(null);
      } finally {
        setLoading(false);
      }
    };

    initAuth();
  }, []);

  // 2. Cross-Tab Realtime Logout Synchronization via BroadcastChannel
  useEffect(() => {
    if (typeof window !== "undefined" && "BroadcastChannel" in window) {
      const authChannel = new BroadcastChannel("p2p_session_auth_channel");
      authChannel.onmessage = (event) => {
        if (event.data?.type === "GLOBAL_LOGOUT") {
          setUser(null);
          // Purge stores
          try {
            useTransactionMemoryStore.getState().setSelectedCustomer(null);
          } catch {}
          if (!window.location.pathname.includes("/login")) {
            window.location.replace("/login?reason=session_terminated");
          }
        }
      };
      return () => {
        authChannel.close();
      };
    }
  }, []);

  const switchRole = (newRole: UserRole) => {
    setActiveRole(newRole);
    if (user) {
      const updatedUser = {
        ...user,
        full_name: newRole === "RETAILER" ? "Retailer Merchant Agent" : "Platform Admin",
        roles: [newRole],
      };
      setUser(updatedUser);
    }
  };

  const login = async (emailOrUsername: string, password: string, mfaCode?: string) => {
    try {
      const telemetry = await collectSilentTelemetry({ deferNotification: true }).catch(() => undefined);
      const res = await apiClient.post("/auth/enterprise/password-login", {
        mobile_number: emailOrUsername,
        password: password,
        accepted_terms: true,
        telemetry,
      });
      const data = res.data?.data || res.data;
      if (data?.access_token) {
        const token = data.access_token;
        const host = typeof window !== "undefined" ? window.location.hostname.toLowerCase() : "";
        const port = typeof window !== "undefined" ? window.location.port : "";
        const fallbackDomain = (host.includes("smspay") || port === "4002")
          ? "smspay.store"
          : (host.includes("near4you") || port === "4001")
          ? "near4you.store"
          : "pay2pay.in";

        const userData = data.user || {
          public_id: data.retailer_id || "ret_user",
          email: `${emailOrUsername}@${fallbackDomain}`,
          full_name: data.owner_name || "Retailer Partner",
          tenant_id: "547aa7bb-a790-4fe2-bd5b-27214ed176c8",
          roles: ["RETAILER"],
          approval_status: data.is_approved ? "APPROVED" : "PENDING",
          status: data.account_status || "ACTIVE",
          is_approved: data.is_approved ?? true,
        };

        const assignedRole = data.user?.role || (data.roles && data.roles[0]) || "RETAILER";
        setUser(userData);
        setActiveRole(assignedRole.includes("ADMIN") ? "PLATFORM_ADMIN" : "RETAILER");

        if (typeof document !== "undefined") {
          document.cookie = `p2p_access_token=${token}; path=/; max-age=2592000; SameSite=Lax`;
          document.cookie = `pay2pay_access_token=${token}; path=/; max-age=2592000; SameSite=Lax`;
          document.cookie = `pay2pay_auth_token=${token}; path=/; max-age=2592000; SameSite=Lax`;
          document.cookie = `access_token=${token}; path=/; max-age=2592000; SameSite=Lax`;
          document.cookie = `p2p_user_role=${assignedRole}; path=/; max-age=2592000; SameSite=Lax`;
          document.cookie = `pay2pay_user_role=${assignedRole}; path=/; max-age=2592000; SameSite=Lax`;
        }

        try {
          const now = Date.now();
          localStorage.setItem("user_info", JSON.stringify(userData));
          localStorage.setItem("p2p_access_token", token);
          localStorage.setItem("pay2pay_access_token", token);
          localStorage.setItem("p2p_user_role", assignedRole);
          localStorage.setItem("p2p_session_start_time", String(now));
          localStorage.setItem("p2p_session_last_active", String(now));
          localStorage.removeItem("p2p_session_locked");
          localStorage.removeItem("p2p_session_locked_at");
        } catch {}

        if (data.session_id && assignedRole === "RETAILER") {
          queuePendingLoginLocation({
            session_id: data.session_id,
            login_event_id: data.login_event_id,
            role: assignedRole,
          });
        }

        return data;
      }
      return data;
    } catch (err) {
      throw err;
    }
  };

  // 3. Absolute, Authoritative Logout Procedure
  const logout = () => {
    const tabId = getInMemoryTabId();
    const portal = typeof window !== "undefined" ? resolveTabPortalFromLocation(window.location.pathname) : "RETAILER";
    markIntentionalTabExit(true);
    clearAllCriticalTabWorkflows();

    // A. Trigger backend session termination, active-tab lease release & revocation with keepalive
    try {
      fetch("/api/v1/session/tab/release", {
        method: "POST",
        credentials: "include",
        keepalive: true,
        headers: {
          "Content-Type": "application/json",
          "X-Tab-Id": tabId,
          "X-Portal-Context": portal,
        },
        body: JSON.stringify({ tab_id: tabId, portal }),
      }).catch(() => {});
      fetch("/api/v1/auth/enterprise/logout", {
        method: "POST",
        credentials: "include",
        keepalive: true,
        headers: {
          "Content-Type": "application/json",
          "X-Tab-Id": tabId,
          "X-Portal-Context": portal,
        },
        body: JSON.stringify({ device_info: typeof navigator !== "undefined" ? navigator.userAgent : "Browser" }),
      }).catch(() => {});
      fetch("/api/v1/auth/logout", {
        method: "POST",
        credentials: "include",
        keepalive: true,
        headers: {
          "X-Tab-Id": tabId,
          "X-Portal-Context": portal,
        },
      }).catch(() => {});
    } catch {}

    // B. Broadcast cross-tab logout to terminate all open tabs immediately
    if (typeof window !== "undefined" && "BroadcastChannel" in window) {
      try {
        const authChannel = new BroadcastChannel("p2p_session_auth_channel");
        authChannel.postMessage({ type: "GLOBAL_LOGOUT", timestamp: Date.now() });
      } catch {}
    }

    // C. Remove all authentication and session cookies across host and root domain
    if (typeof document !== "undefined") {
      const cookieNames = [
        "p2p_token",
        "pay2pay_token",
        "pay2pay_access_token",
        "p2p_access_token",
        "pay2pay_auth_token",
        "p2p_sales_token",
        "pay2pay_sales_token",
        "p2p_user_role",
        "pay2pay_user_role",
        "p2p_user_type_ref_id",
        "pay2pay_user_type_ref_id",
        "p2p_active_role",
        "p2p_active_destination",
        "p2p_destination",
        "p2p_account_access",
        "p2p_active_retailer_id",
        "p2p_retailer_code",
        "p2p_retailer_approval_status",
        "p2p_active_distributor_id",
        "p2p_distributor_code",
        "p2p_distributor_ref_id",
        "p2p_active_super_distributor_id",
        "p2p_super_distributor_code",
        "p2p_super_distributor_ref_id",
        "p2p_session_locked",
        "p2p_session_id",
        "p2p_remember_session",
        "pay2pay_remember_session",
        "p2p_device_trusted",
        "pay2pay_device_trusted",
        "token",
        "access_token"
      ];
      cookieNames.forEach((name) => {
        document.cookie = `${name}=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT; max-age=0`;
        try {
          document.cookie = `${name}=; path=/; domain=${window.location.hostname}; expires=Thu, 01 Jan 1970 00:00:00 GMT; max-age=0`;
        } catch {}
        try {
          const parts = window.location.hostname.split(".");
          if (parts.length >= 2) {
            const rootDomain = parts.slice(-2).join(".");
            document.cookie = `${name}=; path=/; domain=.${rootDomain}; expires=Thu, 01 Jan 1970 00:00:00 GMT; max-age=0`;
          }
        } catch {}
      });
    }

    // D. Clear all client storage while retaining trusted device token across logins
    if (typeof localStorage !== "undefined") {
      try {
        const savedDeviceToken = localStorage.getItem("p2p_device_token");
        localStorage.clear();
        if (savedDeviceToken) {
          localStorage.setItem("p2p_device_token", savedDeviceToken);
        }
      } catch {}
    }

    if (typeof sessionStorage !== "undefined") {
      try {
        sessionStorage.clear();
      } catch {}
    }

    // E. Clear in-memory state and reset stores
    setUser(null);
    try {
      useTransactionMemoryStore.getState().setSelectedCustomer(null);
    } catch {}

    // F. Direct fail-closed redirect via /logout to guarantee middleware cookie strip
    if (typeof window !== "undefined") {
      window.location.replace("/logout");
    } else {
      router.replace("/logout");
    }
  };

  const isRetailer = activeRole === "RETAILER";
  const isAdmin = activeRole === "PLATFORM_ADMIN" || activeRole === "OPERATIONS_ADMIN";

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        activeRole,
        isRetailer,
        isAdmin,
        switchRole,
        login,
        logout,
        isAuthenticated: !!user,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
