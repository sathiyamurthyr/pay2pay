import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

export type UserPortalRole = "RETAILER" | "DIST" | "SD" | "ADMIN" | "SUPER_ADMIN" | "AUDIT";

export interface PortalConfig {
  portal: UserPortalRole;
  prefix: string;
  dashboard: string;
  login: string;
}

export const PORTAL_CONFIGS: Record<UserPortalRole, PortalConfig> = {
  RETAILER: {
    portal: "RETAILER",
    prefix: "/retailer",
    dashboard: "/retailer/dashboard",
    login: "/retailer/login",
  },
  DIST: {
    portal: "DIST",
    prefix: "/dist",
    dashboard: "/dist/dashboard",
    login: "/dist/login",
  },
  SD: {
    portal: "SD",
    prefix: "/sd",
    dashboard: "/sd/dashboard",
    login: "/sd/login",
  },
  ADMIN: {
    portal: "ADMIN",
    prefix: "/admin",
    dashboard: "/admin/dashboard",
    login: "/admin/login",
  },
  SUPER_ADMIN: {
    portal: "SUPER_ADMIN",
    prefix: "/super-admin",
    dashboard: "/super-admin/dashboard",
    login: "/super-admin/login",
  },
  AUDIT: {
    portal: "AUDIT",
    prefix: "/audit",
    dashboard: "/audit/dashboard",
    login: "/audit/login",
  },
};

export function normalizeUserRole(rawRole?: string | null): UserPortalRole {
  if (!rawRole) return "RETAILER";
  const upper = rawRole.trim().toUpperCase();

  if (upper === "AUDIT_USER" || upper === "AUDIT") {
    return "AUDIT";
  }
  if (upper === "SUPER_ADMIN" || upper === "SUPERADMIN" || upper === "SUPER-ADMIN") {
    return "SUPER_ADMIN";
  }
  if (upper === "ADMIN" || upper === "PLATFORM_ADMIN" || upper === "OPERATIONS_ADMIN") {
    return "ADMIN";
  }
  if (upper === "SD" || upper === "SUPER_DISTRIBUTOR" || upper === "SUPER DISTRIBUTOR") {
    return "SD";
  }
  if (upper === "DIST" || upper === "DISTRIBUTOR") {
    return "DIST";
  }
  return "RETAILER";
}

export function resolvePortalRoute(rawRole?: string | null): PortalConfig {
  const role = normalizeUserRole(rawRole);
  return PORTAL_CONFIGS[role];
}

/**
 * Safely decodes JWT claims without external dependencies in Edge runtime
 */
function getJwtClaims(token?: string | null): Record<string, any> | null {
  if (!token || typeof token !== "string") return null;
  try {
    const parts = token.split(".");
    if (parts.length < 2) return null;
    const base64Url = parts[1];
    const base64 = base64Url.replace(/-/g, "+").replace(/_/g, "/");
    const jsonStr = decodeURIComponent(
      atob(base64)
        .split("")
        .map((c) => "%" + ("00" + c.charCodeAt(0).toString(16)).slice(-2))
        .join("")
    );
    return JSON.parse(jsonStr);
  } catch {
    return null;
  }
}

/**
 * Validates token presence, structural integrity, and expiration time
 */
function isTokenValid(token?: string | null): boolean {
  if (!token || typeof token !== "string" || token.trim().length < 10) return false;
  const claims = getJwtClaims(token);
  if (!claims) return false;
  if (claims.exp && typeof claims.exp === "number") {
    // Treat as expired if exp is in the past (with 5-second skew window)
    if (claims.exp * 1000 <= Date.now() - 5000) {
      return false;
    }
  }
  return true;
}

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const host = request.headers.get("host") || "";
  const forwardedHost = request.headers.get("x-forwarded-host") || "";
  const effectiveHost = (forwardedHost || host).toLowerCase();
  const portMatch = host.match(/:(\d+)$/);
  const incomingPort = portMatch ? portMatch[1] : request.nextUrl.port || "";

  // Isolated routing for INSPEL Technologies Solutions Demo Portal (inspel.smspay.store)
  if (effectiveHost.startsWith("inspel.")) {
    if (
      pathname.startsWith("/api/") ||
      pathname.startsWith("/_next") ||
      pathname.startsWith("/branding") ||
      pathname.startsWith("/sounds") ||
      pathname.startsWith("/animations") ||
      pathname.startsWith("/payment-modes") ||
      pathname === "/favicon.ico"
    ) {
      return NextResponse.next();
    }
    const demoRouteMap: Record<string, string> = {
      "/": "/demo",
      "/login": "/demo/login",
      "/register": "/demo/register",
      "/catalogue": "/demo/catalogue",
      "/products": "/demo/catalogue",
      "/checkout": "/demo/checkout",
      "/payment-result": "/demo/payment-result",
      "/dashboard": "/demo/dashboard",
      "/contact": "/demo/contact",
    };
    if (demoRouteMap[pathname]) {
      const url = request.nextUrl.clone();
      url.pathname = demoRouteMap[pathname];
      return NextResponse.rewrite(url);
    }
    if (pathname.startsWith("/demo")) {
      return NextResponse.next();
    }
    const cleanHome = request.nextUrl.clone();
    cleanHome.pathname = "/";
    return NextResponse.redirect(cleanHome, 302);
  }

  // ── Dedicated Port and Subdomain Portal Enforcement ──
  // Port 4003 or super-admin.* / superadmin.*: Super Admin Portal
  // admin.* subdomains: Admin Portal
  // retailer.* subdomains: Retailer Portal
  const isAdminHost = host.startsWith("admin.") || host.includes("admin.smspay.store") || host.includes("admin.near4you.store") || host.includes("admin.pay2pay.in");
  const isSuperAdminHost = incomingPort === "4003" || host.startsWith("super-admin.") || host.startsWith("superadmin.");
  const isRetailerHost = host.startsWith("retailer.");

  let forcedPortal: PortalConfig | null = null;
  if (isRetailerHost) {
    forcedPortal = PORTAL_CONFIGS.RETAILER;
  } else if (isAdminHost) {
    forcedPortal = PORTAL_CONFIGS.ADMIN;
  } else if (isSuperAdminHost) {
    forcedPortal = PORTAL_CONFIGS.SUPER_ADMIN;
  }

  // ── Logout Route Handler: Clears ALL session cookies & redirects to appropriate login ──
  if (pathname === "/logout") {
    const defaultLogin = forcedPortal ? forcedPortal.login : "/login";
    const res = NextResponse.redirect(new URL(`${defaultLogin}?logout=true`, request.url));
    const allCookieNames = [
      "p2p_token", "pay2pay_token", "p2p_access_token", "pay2pay_access_token", "pay2pay_auth_token",
      "p2p_sales_token", "pay2pay_sales_token", "p2p_retailer_token", "p2p_dist_token", "p2p_sd_token", "p2p_admin_token", "p2p_super_admin_token", "p2p_audit_token",
      "p2p_user_role", "pay2pay_user_role", "p2p_user_type_ref_id", "pay2pay_user_type_ref_id",
      "p2p_user_role_4001", "p2p_user_role_4002", "p2p_user_role_4003",
      "p2p_active_role", "p2p_active_destination", "p2p_destination", "p2p_account_access",
      "p2p_active_retailer_id", "p2p_retailer_code", "p2p_retailer_approval_status",
      "p2p_active_distributor_id", "p2p_distributor_code", "p2p_distributor_ref_id",
      "p2p_active_super_distributor_id", "p2p_super_distributor_code", "p2p_super_distributor_ref_id",
      "p2p_session_locked", "p2p_session_locked_at", "p2p_session_last_active", "p2p_session_start_time", "p2p_session_id",
      "p2p_remember_session", "pay2pay_remember_session",
      "p2p_device_trusted", "pay2pay_device_trusted",
      "p2p_trusted_device_token", "pay2pay_trusted_device_token",
      "token", "access_token"
    ];
    allCookieNames.forEach((name) => {
      res.cookies.set(name, "", { path: "/", maxAge: 0, expires: new Date(0), sameSite: "lax" });
    });
    res.headers.set("Cache-Control", "no-store, no-cache, must-revalidate, proxy-revalidate, max-age=0");
    return res;
  }

  // ── Port-Aware Token and Role Resolution ──
  let token: string | undefined;
  let resolvedRole: UserPortalRole = "RETAILER";
  let isAuthenticated = false;

  if (forcedPortal) {
    if (isRetailerHost) {
      // Retailer portal preference
      const rawCandidate = request.cookies.get("p2p_retailer_token")?.value;
      if (rawCandidate && isTokenValid(rawCandidate)) {
        token = rawCandidate;
      }
      if (!token) {
        const candidate =
          request.cookies.get("p2p_token")?.value ||
          request.cookies.get("p2p_access_token")?.value ||
          request.cookies.get("pay2pay_access_token")?.value ||
          request.cookies.get("access_token")?.value;
        if (candidate && isTokenValid(candidate)) {
          const claims = getJwtClaims(candidate);
          const cRole = normalizeUserRole(Array.isArray(claims?.roles) ? claims.roles[0] : claims?.role);
          const cType = Number(claims?.user_type_ref_id);
          // Only accept candidate if it is a RETAILER or general user (not Admin/SD/Dist)
          if (cRole === "RETAILER" || cType === 2) {
            token = candidate;
          }
        }
      }
      resolvedRole = "RETAILER";
      isAuthenticated = Boolean(token && isTokenValid(token));
    } else if (isAdminHost) {
      // Admin portal preference
      const rawCandidate =
        request.cookies.get("p2p_admin_token")?.value ||
        request.cookies.get("p2p_super_admin_token")?.value;
      if (rawCandidate && isTokenValid(rawCandidate)) {
        token = rawCandidate;
      }
      if (!token) {
        const candidate =
          request.cookies.get("p2p_super_admin_token")?.value ||
          request.cookies.get("p2p_token")?.value ||
          request.cookies.get("p2p_access_token")?.value ||
          request.cookies.get("pay2pay_access_token")?.value ||
          request.cookies.get("access_token")?.value;
        if (candidate && isTokenValid(candidate)) {
          const claims = getJwtClaims(candidate);
          const cRole = normalizeUserRole(Array.isArray(claims?.roles) ? claims.roles[0] : claims?.role);
          const cType = Number(claims?.user_type_ref_id);
          if (cRole === "ADMIN" || cRole === "SUPER_ADMIN" || cType === 1) {
            token = candidate;
          }
        }
      }
      const claims = getJwtClaims(token);
      const cRole = normalizeUserRole(Array.isArray(claims?.roles) ? claims.roles[0] : claims?.role);
      resolvedRole = cRole === "SUPER_ADMIN" ? "SUPER_ADMIN" : "ADMIN";
      isAuthenticated = Boolean(token && isTokenValid(token));
    } else if (isSuperAdminHost) {
      // Super Admin portal preference
      const rawCandidate = request.cookies.get("p2p_super_admin_token")?.value;
      if (rawCandidate && isTokenValid(rawCandidate)) {
        token = rawCandidate;
      }
      if (!token) {
        const candidate =
          request.cookies.get("p2p_token")?.value ||
          request.cookies.get("p2p_access_token")?.value ||
          request.cookies.get("pay2pay_access_token")?.value ||
          request.cookies.get("access_token")?.value;
        if (candidate && isTokenValid(candidate)) {
          const claims = getJwtClaims(candidate);
          const cRole = normalizeUserRole(Array.isArray(claims?.roles) ? claims.roles[0] : claims?.role);
          const cType = Number(claims?.user_type_ref_id);
          if (cRole === "SUPER_ADMIN" || (cType === 1 && cRole === "SUPER_ADMIN")) {
            token = candidate;
          }
        }
      }
      resolvedRole = "SUPER_ADMIN";
      isAuthenticated = Boolean(token && isTokenValid(token));
    }
  } else {
    // Generic fallback (e.g. port 3000 or production domain without port)
    const rawCandidate =
      (pathname.startsWith("/audit") ? request.cookies.get("p2p_audit_token")?.value : undefined) ||
      request.cookies.get("p2p_audit_token")?.value ||
      request.cookies.get("p2p_token")?.value ||
      request.cookies.get("pay2pay_token")?.value ||
      request.cookies.get("p2p_access_token")?.value ||
      request.cookies.get("pay2pay_access_token")?.value ||
      request.cookies.get("pay2pay_auth_token")?.value ||
      request.cookies.get("p2p_sales_token")?.value ||
      request.cookies.get("pay2pay_sales_token")?.value ||
      request.cookies.get("access_token")?.value ||
      request.cookies.get("token")?.value ||
      request.headers.get("authorization");

    if (rawCandidate && isTokenValid(rawCandidate)) {
      token = rawCandidate;
    }

    isAuthenticated = Boolean(token && isTokenValid(token));

    const jwtClaims = getJwtClaims(token);
    const jwtUserType = jwtClaims?.user_type_ref_id;
    const cookieUserType =
      request.cookies.get("p2p_user_type_ref_id")?.value ||
      request.cookies.get("pay2pay_user_type_ref_id")?.value;
    const rawUserType = jwtUserType !== undefined ? jwtUserType : cookieUserType;
    const jwtRole = Array.isArray(jwtClaims?.roles) ? jwtClaims.roles[0] : jwtClaims?.role;
    const cookieRole =
      request.cookies.get("p2p_user_role")?.value ||
      request.cookies.get("pay2pay_user_role")?.value;

    if (rawUserType !== undefined && rawUserType !== null && String(rawUserType).trim() !== "") {
      const numId = Number(rawUserType);
      if (numId === 1) {
        const explicitRole = normalizeUserRole(jwtRole || cookieRole);
        resolvedRole = explicitRole === "SUPER_ADMIN" ? "SUPER_ADMIN" : "ADMIN";
      } else if (numId === 2) resolvedRole = "RETAILER";
      else if (numId === 3) resolvedRole = "DIST";
      else if (numId === 4) resolvedRole = "SD";
      else if (numId === 5) resolvedRole = "AUDIT";
      else resolvedRole = normalizeUserRole(jwtRole || cookieRole);
    } else {
      resolvedRole = normalizeUserRole(jwtRole || cookieRole);
    }
  }

  // If on an /audit route with an Audit token, ensure resolvedRole stays AUDIT (or ADMIN/SUPER_ADMIN)
  const auditCookieToken = request.cookies.get("p2p_audit_token")?.value;
  if (pathname.startsWith("/audit") && auditCookieToken && isTokenValid(auditCookieToken)) {
    token = auditCookieToken;
    isAuthenticated = true;
    const ac = getJwtClaims(auditCookieToken);
    const acRole = normalizeUserRole(Array.isArray(ac?.roles) ? ac.roles[0] : ac?.role);
    resolvedRole = acRole === "SUPER_ADMIN" ? "SUPER_ADMIN" : acRole === "ADMIN" ? "ADMIN" : "AUDIT";
  }

  const portalConfig = forcedPortal || resolvePortalRoute(resolvedRole);

  // Helper to add security & no-cache headers to responses
  const applySecurityHeaders = (res: NextResponse) => {
    res.headers.set("Cache-Control", "no-store, no-cache, must-revalidate, proxy-revalidate, max-age=0");
    res.headers.set("Pragma", "no-cache");
    res.headers.set("Expires", "0");
    res.headers.set("X-Content-Type-Options", "nosniff");
    res.headers.set("X-Frame-Options", "DENY");

    // Sync authoritative role cookies if authenticated and not in forced portal mode
    if (isAuthenticated && !forcedPortal) {
      res.cookies.set("p2p_user_role", resolvedRole, { path: "/", maxAge: 2592000, sameSite: "lax" });
      res.cookies.set("pay2pay_user_role", resolvedRole, { path: "/", maxAge: 2592000, sameSite: "lax" });
    }
    return res;
  };

  // 0. Static media & branding files (Always allow direct fetch)
  const isStaticOrMedia =
    pathname.startsWith("/branding") ||
    pathname.startsWith("/images") ||
    pathname.startsWith("/uploads") ||
    pathname.match(/\.(png|jpg|jpeg|gif|svg|webp|ico|webmanifest|mp4)$/i);

  if (isStaticOrMedia) {
    return NextResponse.next();
  }

  // 1. Dedicated Receipt Domain Isolation & Public Capability Routes
  const hostLower = host.toLowerCase();
  const isReceiptDomain =
    hostLower.startsWith("receipt.") ||
    hostLower.includes("receipt.smspay.store") ||
    hostLower.includes("receipt.near4you.store") ||
    hostLower.includes("receipt.pay2pay.in") ||
    hostLower.includes("receipt.smspay.in") ||
    hostLower.includes("receipt.near4you.in");

  if (isReceiptDomain) {
    // Strictly isolate receipt subdomains: NEVER allow portal routes (retailer, admin, dist, sd, dashboard, etc.)
    const isProtectedPortalRoute =
      pathname.startsWith("/retailer") ||
      pathname.startsWith("/admin") ||
      pathname.startsWith("/super-admin") ||
      pathname.startsWith("/dist") ||
      pathname.startsWith("/sd") ||
      pathname.startsWith("/dashboard") ||
      pathname.startsWith("/retailer-dashboard") ||
      pathname.startsWith("/admin-dashboard") ||
      pathname.startsWith("/operations") ||
      pathname.startsWith("/announcements") ||
      pathname.startsWith("/wallet-ledger");

    if (isProtectedPortalRoute) {
      return new NextResponse("Access Denied: Portal not available on receipt subdomain.", {
        status: 403,
        headers: { "Content-Type": "text/plain" }
      });
    }

    // Root rewrites directly to capability receipt route /r
    if (pathname === "/" || pathname === "") {
      return applySecurityHeaders(NextResponse.rewrite(new URL("/r", request.url)));
    }

    const isAllowedReceiptRoute =
      pathname.startsWith("/r/") ||
      pathname === "/r" ||
      pathname.startsWith("/receipt") ||
      pathname.startsWith("/payin/status");

    if (isAllowedReceiptRoute) {
      if (pathname.startsWith("/r/") && request.nextUrl.search) {
        // Strip any query parameters (referenceId, status, etc.) immediately at edge middleware
        const cleanUrl = new URL(pathname, request.url);
        return NextResponse.redirect(cleanUrl, 302);
      }
      return applySecurityHeaders(NextResponse.next());
    }

    // Any other path on receipt domain is forbidden (fail closed)
    return new NextResponse("Access Denied: Portal not available on receipt subdomain.", {
      status: 403,
      headers: { "Content-Type": "text/plain" }
    });
  }

  const isReceiptRoute =
    pathname.startsWith("/r/") ||
    pathname === "/r" ||
    pathname.startsWith("/receipt");

  const isLoginRoute =
    pathname === "/login" ||
    pathname === "/retailer/login" ||
    pathname === "/dist/login" ||
    pathname === "/sd/login" ||
    pathname === "/admin/login" ||
    pathname === "/super-admin/login" ||
    pathname === "/audit/login";

  const isPublicRoute =
    isReceiptRoute ||
    isLoginRoute ||
    pathname.startsWith("/checkout") ||
    pathname.startsWith("/retailer/payin/checkout") ||
    pathname.startsWith("/retailer/payin/status") ||
    pathname.startsWith("/retailer/payin/callback") ||
    pathname.startsWith("/payin/status") ||
    pathname.startsWith("/payin/callback") ||
    pathname.startsWith("/register") ||
    pathname.startsWith("/verify-customer") ||
    pathname.startsWith("/forgot-password") ||
    pathname.startsWith("/reset-password") ||
    pathname.startsWith("/design-system") ||
    pathname.startsWith("/global-security") ||
    pathname.startsWith("/developer/global-security") ||
    pathname.startsWith("/api/public") ||
    pathname === "/403";

  // Handle logout or session expiration parameter on login page: /login?logout=true or /login?reason=...
  const isLogoutQuery =
    request.nextUrl.searchParams.has("logout") ||
    request.nextUrl.searchParams.has("reason") ||
    request.nextUrl.searchParams.get("reason") === "session_terminated" ||
    request.nextUrl.searchParams.get("reason") === "session_expired";

  if (isLoginRoute && isLogoutQuery) {
    const targetLogin = forcedPortal ? forcedPortal.login : pathname;
    let res: NextResponse;
    if (pathname !== targetLogin) {
      const dest = new URL(targetLogin, request.url);
      dest.search = request.nextUrl.search;
      res = NextResponse.redirect(dest);
    } else {
      res = NextResponse.next();
    }
    const allCookieNames = [
      "p2p_token", "pay2pay_token", "p2p_access_token", "pay2pay_access_token", "pay2pay_auth_token",
      "p2p_sales_token", "pay2pay_sales_token", "p2p_retailer_token", "p2p_dist_token", "p2p_sd_token", "p2p_admin_token", "p2p_super_admin_token", "p2p_audit_token",
      "p2p_user_role", "pay2pay_user_role", "p2p_user_type_ref_id", "pay2pay_user_type_ref_id",
      "p2p_user_role_4001", "p2p_user_role_4002", "p2p_user_role_4003",
      "p2p_active_role", "p2p_active_destination", "p2p_destination", "p2p_account_access",
      "p2p_active_retailer_id", "p2p_retailer_code", "p2p_retailer_approval_status",
      "p2p_active_distributor_id", "p2p_distributor_code", "p2p_distributor_ref_id",
      "p2p_active_super_distributor_id", "p2p_super_distributor_code", "p2p_super_distributor_ref_id",
      "p2p_session_locked", "p2p_session_locked_at", "p2p_session_last_active", "p2p_session_start_time", "p2p_session_id",
      "p2p_remember_session", "pay2pay_remember_session",
      "p2p_device_trusted", "pay2pay_device_trusted",
      "p2p_trusted_device_token", "pay2pay_trusted_device_token",
      "token", "access_token"
    ];
    allCookieNames.forEach((name) => {
      res.cookies.set(name, "", { path: "/", maxAge: 0, expires: new Date(0), sameSite: "lax" });
    });
    res.headers.set("Cache-Control", "no-store, no-cache, must-revalidate, proxy-revalidate, max-age=0");
    return res;
  }

  // ── Port Enforced Login Redirection ──
  if (isLoginRoute) {
    if (isAuthenticated && !isLogoutQuery) {
      return applySecurityHeaders(
        NextResponse.redirect(new URL(pathname === "/audit/login" ? "/audit/dashboard" : portalConfig.dashboard, request.url))
      );
    }
    // Always allow dedicated /audit/login directly
    if (pathname === "/audit/login") {
      return applySecurityHeaders(NextResponse.next());
    }
    // If unauthenticated and on a dedicated port:
    if (forcedPortal) {
      // If user navigated to generic /login or wrong portal login, direct to this port's login
      if (pathname !== forcedPortal.login) {
        const dest = new URL(forcedPortal.login, request.url);
        dest.search = request.nextUrl.search;
        return applySecurityHeaders(
          NextResponse.redirect(dest)
        );
      }
    }
    return applySecurityHeaders(NextResponse.next());
  }

  // If visiting receipt portal domain on root, rewrite directly to /r
  if (isReceiptDomain && (pathname === "/" || pathname === "")) {
    return applySecurityHeaders(NextResponse.rewrite(new URL("/r", request.url)));
  }

  // If visiting another public route (like /register or /r/token), allow
  if (isPublicRoute) {
    if (pathname.startsWith("/r/") && request.nextUrl.search) {
      const cleanUrl = new URL(pathname, request.url);
      return NextResponse.redirect(cleanUrl, 302);
    }
    return applySecurityHeaders(NextResponse.next());
  }

  // 2. Unauthenticated user accessing ANY protected route -> Fail-closed redirect
  if (!isAuthenticated) {
    const loginTarget = pathname.startsWith("/audit") ? "/audit/login" : (forcedPortal ? forcedPortal.login : "/login");
    const loginUrl = new URL(loginTarget, request.url);
    if (pathname !== "/" && pathname !== "/dashboard" && pathname !== "/retailer-dashboard" && pathname !== "/admin-dashboard") {
      loginUrl.searchParams.set("redirect", pathname);
    }
    return applySecurityHeaders(NextResponse.redirect(loginUrl));
  }

  // Dedicated AUDIT_USER boundary: strictly deny access to ALL non-/audit/* routes (including shared paths)
  if (resolvedRole === "AUDIT" && !pathname.startsWith("/audit") && pathname !== "/logout" && pathname !== "/403") {
    return applySecurityHeaders(
      NextResponse.redirect(new URL(PORTAL_CONFIGS.AUDIT.dashboard, request.url))
    );
  }

  // 3. Authenticated Root/Dashboard aliases -> redirect to canonical portal dashboard
  if (pathname === "/" || pathname === "/dashboard" || pathname === "/retailer-dashboard") {
    return applySecurityHeaders(
      NextResponse.redirect(new URL(portalConfig.dashboard, request.url))
    );
  }

  if (pathname === "/admin-dashboard") {
    return applySecurityHeaders(
      NextResponse.redirect(new URL(PORTAL_CONFIGS.ADMIN.dashboard, request.url))
    );
  }

  // 4. Role-based and Port-based prefix boundary checks
  const allPrefixes = Object.values(PORTAL_CONFIGS).map((c) => c.prefix);
  const targetPrefix = allPrefixes.find((prefix) => pathname.startsWith(prefix));

  // Allow Admin & Super Admin to access the Audit Portal (/audit/*)
  if (pathname.startsWith("/audit") && (resolvedRole === "AUDIT" || resolvedRole === "ADMIN" || resolvedRole === "SUPER_ADMIN")) {
    return applySecurityHeaders(NextResponse.next());
  }

  if (forcedPortal) {
    // Retailer only (Port 4001 or retailer host)
    if (isRetailerHost && targetPrefix && targetPrefix !== "/retailer") {
      return applySecurityHeaders(
        NextResponse.redirect(new URL(PORTAL_CONFIGS.RETAILER.dashboard, request.url))
      );
    }
    // Admin only (Port 4002 or admin host)
    if (isAdminHost && targetPrefix && targetPrefix !== "/admin") {
      return applySecurityHeaders(
        NextResponse.redirect(new URL(PORTAL_CONFIGS.ADMIN.dashboard, request.url))
      );
    }
    // Super Admin (can access /super-admin and /admin)
    if (isSuperAdminHost && targetPrefix && targetPrefix !== "/super-admin" && targetPrefix !== "/admin") {
      return applySecurityHeaders(
        NextResponse.redirect(new URL(PORTAL_CONFIGS.SUPER_ADMIN.dashboard, request.url))
      );
    }
  } else {
    // Standard role prefix boundary check
    if (targetPrefix && targetPrefix !== portalConfig.prefix) {
      if (resolvedRole === "SUPER_ADMIN" && targetPrefix === "/admin") {
        return applySecurityHeaders(NextResponse.next());
      }
      return applySecurityHeaders(
        NextResponse.redirect(new URL(portalConfig.dashboard, request.url))
      );
    }
  }

  return applySecurityHeaders(NextResponse.next());
}

export const config = {
  matcher: [
    /*
     * Universal Matcher: Protect ALL routes except Next.js internals, static files, images, icons, and API routes.
     */
    "/((?!api|_next|branding|images|sounds|animations|payment-modes|favicon.*|apple-touch-icon.*|icon.*|site\\.webmanifest|.*\\.(?:png|jpg|jpeg|gif|svg|webp|ico|mp4|wav|mp3|ogg|webm)$|uploads).*)",
  ],
};
