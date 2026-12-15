"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Download,
  FileCheck2,
  FileSpreadsheet,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  Scale,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import apiClient from "@/lib/api";
import {
  clearAuditSession,
  type AuditedServiceMeta,
  type AuditUserSession,
} from "@/lib/audit-api";

interface AuditPortalContextValue {
  user: AuditUserSession | null;
  services: AuditedServiceMeta[];
  loading: boolean;
  refresh: () => Promise<void>;
}

const AuditPortalContext = createContext<AuditPortalContextValue>({
  user: null,
  services: [],
  loading: true,
  refresh: async () => {},
});

export function useAuditPortal() {
  return useContext(AuditPortalContext);
}

export function AuditPortalShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<AuditUserSession | null>(null);
  const [services, setServices] = useState<AuditedServiceMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [gstExpanded, setGstExpanded] = useState(true);

  const loadSession = useCallback(async () => {
    try {
      setLoading(true);
      const res = await apiClient.get("/api/v1/audit-portal/auth/me");
      setUser(res.data?.user || null);
      setServices(res.data?.services || []);
    } catch {
      setUser(null);
      if (pathname !== "/audit/login") {
        router.replace("/audit/login");
      }
    } finally {
      setLoading(false);
    }
  }, [pathname, router]);

  useEffect(() => {
    if (pathname === "/audit/login") {
      setLoading(false);
      return;
    }
    loadSession();
  }, [pathname, loadSession]);

  if (pathname === "/audit/login") {
    return <>{children}</>;
  }

  const handleLogout = async () => {
    try {
      await apiClient.post("/api/v1/audit-portal/auth/logout");
    } catch {}
    clearAuditSession();
    router.replace("/audit/login");
  };

  const navContent = (
    <div className="flex h-full flex-col bg-slate-950 text-slate-200">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-amber-500/15 text-amber-400">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <p className="text-sm font-bold tracking-tight text-white">Enterprise Audit</p>
            <p className="text-[11px] text-slate-400">Tax &amp; Compliance Portal</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="rounded p-1 text-slate-400 hover:bg-slate-800 lg:hidden"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4 text-sm">
        <Link
          href="/audit/dashboard"
          onClick={() => setMobileOpen(false)}
          className={`flex items-center gap-2.5 rounded-lg px-3 py-2 font-medium transition ${
            pathname === "/audit/dashboard"
              ? "bg-amber-500/15 text-amber-300"
              : "text-slate-300 hover:bg-slate-900 hover:text-white"
          }`}
        >
          <LayoutDashboard className="h-4 w-4 shrink-0" />
          Audit Dashboard
        </Link>

        {/* GST Audit Group */}
        <div className="pt-1">
          <button
            type="button"
            onClick={() => setGstExpanded((v) => !v)}
            className={`flex w-full items-center justify-between rounded-lg px-3 py-2 font-medium transition ${
              pathname.startsWith("/audit/gst")
                ? "bg-slate-900 text-amber-300"
                : "text-slate-300 hover:bg-slate-900 hover:text-white"
            }`}
          >
            <span className="flex items-center gap-2.5">
              <FileSpreadsheet className="h-4 w-4 shrink-0" />
              GST Audit
            </span>
            {gstExpanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          </button>
          {gstExpanded && (
            <div className="mt-1 space-y-0.5 pl-6">
              <Link
                href="/audit/gst"
                onClick={() => setMobileOpen(false)}
                className={`block rounded-md px-2.5 py-1.5 text-xs transition ${
                  pathname === "/audit/gst"
                    ? "bg-amber-500/15 text-amber-300 font-semibold"
                    : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                }`}
              >
                Service Overview &amp; ITC
              </Link>
              <Link
                href="/audit/gst/reconciliation"
                onClick={() => setMobileOpen(false)}
                className={`block rounded-md px-2.5 py-1.5 text-xs transition ${
                  pathname === "/audit/gst/reconciliation"
                    ? "bg-amber-500/15 text-amber-300 font-semibold"
                    : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                }`}
              >
                GST Reconciliation &amp; Filings
              </Link>
              {services.map((svc) => {
                const href = `/audit/gst/services/${encodeURIComponent(svc.service_code)}`;
                const active = pathname === href;
                return (
                  <Link
                    key={svc.service_code}
                    href={href}
                    onClick={() => setMobileOpen(false)}
                    className={`block truncate rounded-md px-2.5 py-1.5 text-xs transition ${
                      active
                        ? "bg-amber-500/15 text-amber-300 font-semibold"
                        : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                    }`}
                  >
                    {svc.service_code.replace(/_/g, " ")} GST
                  </Link>
                );
              })}
            </div>
          )}
        </div>

        <Link
          href="/audit/tds"
          onClick={() => setMobileOpen(false)}
          className={`flex items-center gap-2.5 rounded-lg px-3 py-2 font-medium transition ${
            pathname.startsWith("/audit/tds")
              ? "bg-amber-500/15 text-amber-300"
              : "text-slate-300 hover:bg-slate-900 hover:text-white"
          }`}
        >
          <Scale className="h-4 w-4 shrink-0" />
          TDS Audit
        </Link>

        <Link
          href="/audit/other-taxes"
          onClick={() => setMobileOpen(false)}
          className={`flex items-center gap-2.5 rounded-lg px-3 py-2 font-medium transition ${
            pathname.startsWith("/audit/other-taxes")
              ? "bg-amber-500/15 text-amber-300"
              : "text-slate-300 hover:bg-slate-900 hover:text-white"
          }`}
        >
          <FileCheck2 className="h-4 w-4 shrink-0" />
          Other Tax Reports
        </Link>

        <Link
          href="/audit/reconciliation"
          onClick={() => setMobileOpen(false)}
          className={`flex items-center gap-2.5 rounded-lg px-3 py-2 font-medium transition ${
            pathname.startsWith("/audit/reconciliation")
              ? "bg-amber-500/15 text-amber-300"
              : "text-slate-300 hover:bg-slate-900 hover:text-white"
          }`}
        >
          <Lock className="h-4 w-4 shrink-0" />
          Audit &amp; Reconciliation
        </Link>

        <Link
          href="/audit/exports"
          onClick={() => setMobileOpen(false)}
          className={`flex items-center gap-2.5 rounded-lg px-3 py-2 font-medium transition ${
            pathname.startsWith("/audit/exports")
              ? "bg-amber-500/15 text-amber-300"
              : "text-slate-300 hover:bg-slate-900 hover:text-white"
          }`}
        >
          <Download className="h-4 w-4 shrink-0" />
          Reports &amp; Exports
        </Link>

        {user?.is_admin && !user?.is_audit_user && (
          <Link
            href="/audit/users"
            onClick={() => setMobileOpen(false)}
            className={`flex items-center gap-2.5 rounded-lg px-3 py-2 font-medium transition ${
              pathname.startsWith("/audit/users")
                ? "bg-amber-500/15 text-amber-300"
                : "text-slate-300 hover:bg-slate-900 hover:text-white"
            }`}
          >
            <Users className="h-4 w-4 shrink-0" />
            Audit User Management
          </Link>
        )}

        <Link
          href="/audit/activity-log"
          onClick={() => setMobileOpen(false)}
          className={`flex items-center gap-2.5 rounded-lg px-3 py-2 font-medium transition ${
            pathname.startsWith("/audit/activity-log")
              ? "bg-amber-500/15 text-amber-300"
              : "text-slate-300 hover:bg-slate-900 hover:text-white"
          }`}
        >
          <Activity className="h-4 w-4 shrink-0" />
          Audit Activity Log
        </Link>
      </nav>

      <div className="border-t border-slate-800 p-3 text-xs">
        <div className="mb-2 rounded-lg bg-slate-900 px-3 py-2">
          <p className="truncate font-semibold text-white">{user?.full_name || "Audit Session"}</p>
          <p className="truncate text-[11px] text-slate-400">{user?.email || ""}</p>
          <div className="mt-1 flex items-center gap-1.5">
            <span className="inline-block rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-bold text-amber-300">
              {user?.role || "AUDIT_USER"}
            </span>
            <span className="inline-block rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
              READ-ONLY SOURCE
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-slate-900 hover:text-white"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out of Audit Portal
        </button>
      </div>
    </div>
  );

  return (
    <AuditPortalContext.Provider value={{ user, services, loading, refresh: loadSession }}>
      <div className="flex min-h-screen bg-slate-50 text-slate-900">
        {/* Desktop Sidebar */}
        <aside className="hidden w-64 shrink-0 border-r border-slate-800 lg:block">{navContent}</aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <div className="w-64 shrink-0">{navContent}</div>
            <div className="flex-1 bg-black/50" onClick={() => setMobileOpen(false)} />
          </div>
        )}

        {/* Main Workspace */}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 shadow-2xs sm:px-6">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                className="rounded-lg border border-slate-200 p-1.5 text-slate-700 hover:bg-slate-100 lg:hidden"
                aria-label="Open Audit Menu"
              >
                <Menu className="h-5 w-5" />
              </button>
              <div>
                <h1 className="text-sm font-bold text-slate-900 sm:text-base">
                  {user?.company_name || "Company Audit Workspace"}
                </h1>
                <p className="text-xs text-slate-500">
                  GSTIN: <span className="font-mono font-medium text-slate-700">{user?.gstin || "Pending"}</span>
                  {" · "}Domain: <span className="font-medium text-slate-700">{user?.domain_scope || "All Authorized"}</span>
                  {" · "}Scope: <span className="font-medium text-slate-700">{user?.reporting_scope || "FULL_COMPANY"}</span>
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 font-medium text-emerald-700">
                Isolated Audit Portal
              </span>
            </div>
          </header>

          <main className="flex-1 p-4 sm:p-6">
            {loading ? (
              <div className="flex h-64 items-center justify-center text-sm text-slate-500">
                Verifying Audit Portal session &amp; permissions...
              </div>
            ) : (
              children
            )}
          </main>
        </div>
      </div>
    </AuditPortalContext.Provider>
  );
}
