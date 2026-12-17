"use client";

import React, { useState, useEffect, useMemo } from "react";
import { useAuth } from "@/lib/auth";
import api from "@/lib/api";
import { LogOut, Building, Search, Bell, Crown, Monitor } from "lucide-react";
import { MultiDeviceSessionModal } from "@/components/auth/multi-device-session-modal";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { UniversalSearchDialog, UniversalSearchItem } from "@/components/common/universal-search-dialog";
import { buildAdminNavigation } from "@/lib/admin-navigation";

export const Navbar: React.FC = () => {
  const { user, logout } = useAuth();
  const { branding } = useCompanyBranding();
  const [showSessionModal, setShowSessionModal] = useState(false);
  const [universalSearchOpen, setUniversalSearchOpen] = useState(false);
  const [permittedMenus, setPermittedMenus] = useState<any[] | null>(null);

  const isNear4You = useMemo(() => {
    const companyRefId = Number((user as any)?.company_ref_id || (branding as any)?.company_ref_id || 0);
    const companyId = String((user as any)?.company_id || (branding as any)?.company_id || "").toLowerCase();
    const companyName = String(
      branding?.display_name || branding?.company_name || (user as any)?.company_name || ""
    ).toLowerCase();
    const domain = String((branding as any)?.domain_name || "").toLowerCase();
    return (
      companyRefId === 1 ||
      companyId === "c1111111-1111-1111-1111-111111111111" ||
      companyName.includes("near4you") ||
      companyName.includes("sathus") ||
      domain.includes("near4you")
    );
  }, [user, branding]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setUniversalSearchOpen((prev) => !prev);
      }
    };
    const handleMenusSync = (e: any) => {
      if (Array.isArray(e?.detail)) {
        setPermittedMenus(e.detail);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("p2p_admin_permitted_menus", handleMenusSync);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("p2p_admin_permitted_menus", handleMenusSync);
    };
  }, []);

  useEffect(() => {
    if (!universalSearchOpen || permittedMenus !== null || !user) return;
    api
      .get("/api/v1/admin/favorites/permitted-menus", {
        headers: { "x-skip-auth-redirect": "true" },
      })
      .then((res) => {
        if (Array.isArray(res.data?.menus)) {
          setPermittedMenus(res.data.menus);
        }
      })
      .catch(() => {});
  }, [universalSearchOpen, permittedMenus, user]);

  const adminSearchItems = useMemo<UniversalSearchItem[]>(() => {
    const nav = buildAdminNavigation({ permittedMenus, user, isNear4You });
    return nav.flatMap((cat) =>
      cat.items.map((item) => ({
        label: item.label,
        category: cat.category,
        path: item.href,
        icon: item.icon,
        badge: item.badge,
      }))
    );
  }, [permittedMenus, user, isNear4You]);

  const primaryColor = branding?.primary_colour || "#2563EB";
  const companyLabel = branding?.company_name || branding?.display_name || "Resolving Company…";

  const initials = user?.full_name
    ? user.full_name.split(" ").map((n: string) => n[0]).join("").slice(0, 2).toUpperCase()
    : user?.email?.charAt(0).toUpperCase() ?? "A";

  return (
    <>
      {/* Multi-Device Session Manager Modal */}
      <MultiDeviceSessionModal
        isOpen={showSessionModal}
        onClose={() => setShowSessionModal(false)}
        onProceed={() => setShowSessionModal(false)}
        userEmail={user?.email}
      />

      <header className="h-14 border-b border-[#E2E8F0] px-5 flex items-center justify-between sticky top-0 z-30 bg-white/90 backdrop-blur-md select-none shadow-xs">
        {/* Left: Authoritative Domain Company Info */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[#F1F5F9] border border-[#E2E8F0] max-w-[320px]">
            <Building className="w-3.5 h-3.5 shrink-0" style={{ color: primaryColor }} />
            <span className="text-[11px] font-medium text-[#475569] shrink-0">Company:</span>
            <span className="text-[12px] font-bold text-[#0F172A] truncate" title={companyLabel}>
              {companyLabel}
            </span>
          </div>

          {/* System Health */}
          <div className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border bg-[#F0FDF4] border-[#BBF7D0]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#16A34A] animate-pulse" />
            <span className="text-[11px] font-extrabold text-[#166534]">System Healthy</span>
          </div>
        </div>

        {/* Center: Global Search */}
        <div className="hidden md:flex items-center flex-1 max-w-md mx-6">
          <button
            type="button"
            onClick={() => setUniversalSearchOpen(true)}
            className="relative w-full text-left cursor-pointer group"
          >
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#94A3B8] group-hover:text-[#0F172A] transition-colors" />
            <div className="w-full pl-9 pr-16 py-2 bg-[#F8FAFC] border border-[#E2E8F0] rounded-lg text-[12px] text-[#94A3B8] group-hover:bg-white group-hover:border-[#CBD5E1] transition-all font-medium truncate">
              Search all menus, reports, settings…
            </div>
            <span className="absolute right-2.5 top-1/2 -translate-y-1/2 px-1.5 py-0.5 text-[10px] font-bold text-[#64748B] bg-white border border-[#E2E8F0] rounded">
              Ctrl+K
            </span>
          </button>
        </div>

        {/* Right: Actions & Profile */}
        <div className="flex items-center gap-3">
          {/* Platform Admin Badge */}
          <div
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border"
            style={{
              backgroundColor: `${primaryColor}12`,
              borderColor: `${primaryColor}35`,
              color: primaryColor,
            }}
          >
            <Crown className="w-3.5 h-3.5" style={{ color: primaryColor }} />
            <span className="text-[11px] font-extrabold tracking-wide">
              {branding?.display_name ? `${branding.display_name} Admin` : "Admin Portal"}
            </span>
          </div>

          {/* Active Sessions Monitor Button */}
          <button
            onClick={() => setShowSessionModal(true)}
            className="relative flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[#FCD34D] bg-[#FFFBEB] text-[#92400E] hover:bg-[#FEF3C7] hover:border-[#F59E0B] transition-all cursor-pointer group"
            title="Manage Active Device Sessions"
          >
            <Monitor className="w-3.5 h-3.5 text-[#D97706]" />
            <span className="text-[11px] font-extrabold hidden sm:inline">Sessions</span>
            {/* Badge: 3 active sessions */}
            <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-[#DC2626] text-white text-[9px] font-extrabold flex items-center justify-center border border-white">
              3
            </span>
          </button>

          {/* Notifications */}
          <button
            className="relative p-2 rounded-lg text-[#64748B] hover:text-[#2563EB] hover:bg-[#EFF6FF] transition-all"
            title="Notification Center"
          >
            <Bell className="w-4 h-4" />
            <span className="absolute top-1 right-1 w-2 h-2 rounded-full bg-red-500 border border-white" />
          </button>

          {/* Divider */}
          <div className="h-6 w-px bg-[#E2E8F0]" />

          {/* User Profile */}
          <div className="flex items-center gap-2.5">
            <div
              className="w-8 h-8 rounded-lg flex items-center justify-center font-extrabold text-[13px] text-white shadow-2xs"
              style={{ backgroundColor: primaryColor }}
            >
              {initials}
            </div>
            <div className="text-left hidden lg:block">
              <p className="text-[12px] font-extrabold text-[#0F172A] leading-tight">
                {user?.full_name || user?.email || "Admin"}
              </p>
              <span className="text-[10px] font-bold" style={{ color: primaryColor }}>
                {user?.role === "SUPER_ADMIN" ? "SUPER ADMIN" : `${branding?.company_code || ""} ADMIN`.trim()}
              </span>
            </div>
          </div>

          {/* Logout */}
          <button
            onClick={logout}
            className="flex items-center gap-1.5 px-3 py-1.5 text-[12px] font-bold text-[#DC2626] hover:bg-[#FEF2F2] rounded-lg border border-transparent hover:border-[#FCA5A5] transition-all cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Logout</span>
          </button>
        </div>
      </header>
      <UniversalSearchDialog
        open={universalSearchOpen}
        onClose={() => setUniversalSearchOpen(false)}
        items={adminSearchItems}
        placeholder="Search Admin menus, reports, configurations..."
      />
    </>
  );
};

export default Navbar;
