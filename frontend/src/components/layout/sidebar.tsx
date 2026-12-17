"use client";

import React, { useState, useMemo, useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard, Building2, Users, UserPlus, ShieldCheck, Key,
  ScrollText, Settings, UserCircle, CreditCard, ChevronRight, ChevronDown, Network,
  ArrowLeftRight, Store, TrendingUp, Receipt, Code, Webhook, ShieldAlert, FileText,
  Sliders, UploadCloud, Cpu, BookOpen, Wallet, Scale, Send, BarChart3, Activity,
  Ticket, Landmark, GitMerge, CheckSquare, Bell, Zap, Fingerprint, Volume2, Music,
  Globe, Sparkles, Search, X, PanelLeftClose, PanelLeftOpen, AlertTriangle, Layers,
  Megaphone, Terminal, Star, Pin, MessageSquare, Briefcase, Smartphone, Clock
} from "lucide-react";

import { useAuth } from "@/lib/auth";
import api from "@/lib/api";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { notificationSoundService } from "@/services/notification-sound-service";

// Delegated sidebar feedback sound via centralized NotificationSoundService
const playStarSound = (isAdded: boolean) => {
  if (isAdded) {
    notificationSoundService.playSuccess("sidebar-star-add");
  } else {
    notificationSoundService.playWarning("sidebar-star-remove");
  }
};

interface NavItem {
  menu_ref_id?: number;
  menu_code?: string;
  label: string;
  href: string;
  icon: React.ElementType;
  badge?: string;
}

interface NavCategory {
  category: string;
  icon?: React.ElementType;
  items: NavItem[];
}

interface FavoriteItem {
  favorite_ref_id?: number;
  menu_ref_id?: number;
  public_id?: string;
  menu_href: string;
  menu_label: string;
  menu_category?: string;
  icon_name?: string;
  display_order?: number;
}

const ADMIN_ICON_MAP: Record<string, React.ElementType> = {
  LayoutDashboard, Building2, Users, UserPlus, ShieldCheck, Key,
  ScrollText, Settings, UserCircle, CreditCard, Network,
  ArrowLeftRight, Store, TrendingUp, Receipt, Code, Webhook, ShieldAlert, FileText,
  Sliders, UploadCloud, Cpu, BookOpen, Wallet, Scale, Send, BarChart3, Activity,
  Ticket, Landmark, GitMerge, CheckSquare, Bell, Zap, Fingerprint, Volume2, Music,
  Globe, Sparkles, Search, AlertTriangle, Layers, Megaphone, Terminal, Star, Pin,
  MessageSquare, Briefcase, Smartphone, Clock,
};

// ─── ADMIN PORTAL MENU STRUCTURE (Standardized: 1 Functionality = 1 Menu = 1 Dedicated Page) ───
const ADMIN_NAV: NavCategory[] = [
  {
    category: "Overview",
    items: [
      { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
      { label: "Operations Live Status", href: "/ops-dashboard", icon: Activity },
    ],
  },
  {
    category: "Company & Organization",
    items: [
      { label: "Companies", href: "/companies", icon: Building2 },
      { label: "Company Profile", href: "/admin/company-profile", icon: Briefcase, badge: "Live" },
      { label: "Organization Hierarchy", href: "/organization", icon: Network },
      { label: "Relationship Managers", href: "/organization/rms", icon: UserCircle },
      { label: "Hierarchy Transfers", href: "/organization/transfers", icon: ArrowLeftRight },
      { label: "Super Distributors", href: "/admin/super-distributors", icon: Building2 },
      { label: "Distributors", href: "/admin/distributors", icon: Users },
      { label: "Retailers", href: "/retailers", icon: Store },
      { label: "Account Migration", href: "/admin/migration", icon: ArrowLeftRight, badge: "Admin" },
      { label: "POS Machines", href: "/machines", icon: CreditCard },
    ],
  },
  {
    category: "Users & Security",
    items: [
      { label: "Users", href: "/users", icon: Users },
      { label: "User Creation", href: "/users/create", icon: UserPlus, badge: "New" },
      { label: "Roles & Permissions", href: "/roles", icon: ShieldCheck },
      { label: "API Keys", href: "/developer/api-keys", icon: Key },
      { label: "Webhook Endpoints", href: "/developer/webhooks", icon: Webhook },
      { label: "Security Secrets", href: "/settings/secrets", icon: ShieldCheck },
      { label: "Secret Audit Logs", href: "/settings/secret-audit", icon: ScrollText },
    ],
  },
  {
    category: "Approvals & Operations",
    items: [
      { label: "Retailer KYC Approvals", href: "/approvals/retailers", icon: CheckSquare },
      { label: "Distributor KYC Approvals", href: "/approvals/distributors", icon: CheckSquare },
      { label: "Super Distributor KYC Approvals", href: "/approvals/super-distributors", icon: CheckSquare },
      { label: "Topup Requests", href: "/operations/topup-requests", icon: ArrowLeftRight, badge: "Live" },
      { label: "Deposit Approvals", href: "/admin/bank-deposits/approvals", icon: CheckSquare, badge: "New" },
      { label: "Wallet Adjustments", href: "/wallet-ledger/wallets", icon: Wallet },
      { label: "Financial Approvals", href: "/financial-config/approvals", icon: Scale },
      { label: "BPM Config Approvals", href: "/bpm/approvals", icon: CheckSquare },
      { label: "High-Value Tasks", href: "/bpm/tasks", icon: AlertTriangle },
      { label: "Manual Status Sync", href: "/admin/operations/transaction-status-update", icon: ArrowLeftRight },
    ],
  },
  {
    category: "Wallet, Banking & Settlements",
    items: [
      { label: "Entity Wallets", href: "/wallet-ledger/entity-wallets", icon: Wallet },
      { label: "Manual Top-up", href: "/wallet-ledger/manual-topup", icon: ArrowLeftRight },
      { label: "Chart of Accounts", href: "/wallet-ledger/chart-of-accounts", icon: BookOpen },
      { label: "Deposit Bank Accounts", href: "/admin/bank-deposits/banks", icon: Landmark, badge: "New" },
      { label: "Deposit Charges", href: "/admin/bank-deposits/charges", icon: Scale, badge: "New" },
      { label: "Payout Switch", href: "/payouts/gateways", icon: ArrowLeftRight, badge: "Live" },
      { label: "Payout Slabs", href: "/configuration/payout-slabs", icon: Layers, badge: "New" },
      { label: "Settlement Batches", href: "/settlements/batches", icon: Receipt },
      { label: "Settlement Transactions", href: "/settlements/transactions", icon: TrendingUp },
      { label: "Wallet Reconciliation", href: "/wallet-ledger/reconciliation", icon: Wallet },
    ],
  },
  {
    category: "Platform Configuration & Policies",
    items: [
      { label: "Service Availability", href: "/configuration/services", icon: Sliders, badge: "Live" },
      { label: "POS Settlement Modes", href: "/configuration/pos-modes", icon: Layers },
      { label: "POS MDR Config", href: "/machines/mdr", icon: Scale },
      { label: "POS Services Config", href: "/machines/services", icon: Sliders },
      { label: "Customer KYC Config", href: "/configuration/identity-verification", icon: ShieldCheck },
      { label: "Bank Verification Config", href: "/configuration/bank-verification", icon: Landmark },
      { label: "Customer Policy", href: "/policies", icon: Sliders },
      { label: "Beneficiary Policy", href: "/policies/evaluator", icon: Sliders },
      { label: "Monthly Limits", href: "/policies/monthly-limits", icon: Scale },
      { label: "Fraud & Risk Rules", href: "/fraud/rules", icon: ShieldAlert },
      { label: "Financial MDR Rules", href: "/financial-config/mdr", icon: Scale },
      { label: "Financial GST Rules", href: "/financial-config/gst", icon: Receipt },
      { label: "Financial TDS Rules", href: "/financial-config/tds", icon: FileText },
      { label: "Financial Commission Rules", href: "/financial-config/commission", icon: BookOpen },
      { label: "Financial Settlement Rules", href: "/financial-config/settlement", icon: Clock },
    ],
  },
  {
    category: "Mobile Recharge",
    items: [
      { label: "Recharge Provider & Balance", href: "/admin/mobile-recharge/provider", icon: Key, badge: "Live" },
      { label: "Recharge Operators", href: "/admin/mobile-recharge/operators", icon: Smartphone, badge: "Live" },
      { label: "Recharge Commissions", href: "/admin/mobile-recharge/commissions", icon: Sliders },
      { label: "Recharge Transactions", href: "/admin/mobile-recharge/transactions", icon: Receipt },
    ],
  },
  {
    category: "BBPS & QR Collections",
    items: [
      { label: "CC BBPS Transactions", href: "/admin/cc-bill-pay/transactions", icon: CreditCard },
      { label: "CC BBPS MDR Config", href: "/admin/cc-bill-pay/mdr", icon: Scale },
      { label: "CC BBPS Vendors", href: "/admin/cc-bill-pay/vendors", icon: Layers },
      { label: "QR PayIn Transactions", href: "/admin/qr-payin/transactions", icon: Zap },
      { label: "QR PayIn MDR Config", href: "/admin/qr-payin/mdr", icon: Scale },
      { label: "QR Partner Terminals", href: "/admin/qr-payin/terminals", icon: Wallet },
      { label: "QR Receipt OCR Reviews", href: "/admin/qr-payin/ocr-reviews", icon: FileText },
    ],
  },
  {
    category: "PayIn Management",
    items: [
      { label: "PayIn Dashboard", href: "/admin/payin/dashboard", icon: LayoutDashboard, badge: "Live" },
      { label: "Payment Gateways", href: "/admin/payin/gateways", icon: ArrowLeftRight, badge: "Dynamic" },
      { label: "Pricing Policy", href: "/admin/payin/policy", icon: ShieldCheck, badge: "Policy" },
      { label: "Company Config", href: "/admin/payin/companies", icon: Building2 },
      { label: "Vendor Management", href: "/admin/payin/vendors", icon: Layers },
      { label: "Company Vendors", href: "/admin/payin/company-vendors", icon: Network },
      { label: "Service Types", href: "/admin/payin/service-types", icon: Sliders },
      { label: "Payment Modes", href: "/admin/payin/payment-modes", icon: CreditCard },
      { label: "Card Types", href: "/admin/payin/card-types", icon: CreditCard },
      { label: "MDR Matrix", href: "/admin/payin/mdr", icon: Scale, badge: "Dynamic" },
      { label: "PayIn Transactions", href: "/admin/payin/transactions", icon: TrendingUp },
      { label: "Callback Logs", href: "/admin/payin/callbacks", icon: Terminal },
      { label: "Reconciliation", href: "/admin/payin/reconciliation", icon: Scale },
      { label: "Audit Logs", href: "/admin/payin/audit-logs", icon: ScrollText },
    ],
  },
  {
    category: "MDR & Commercial Management",
    items: [
      { label: "Commercial Configuration", href: "/admin/commercial", icon: Sliders, badge: "Live" },
      { label: "Vendor Commercial Charges", href: "/admin/commercial/vendor-charges", icon: Layers },
      { label: "Near4You Commercial Charges", href: "/admin/commercial/n4y-charges", icon: Scale, badge: "Retailer" },
      { label: "GST Configuration", href: "/admin/commercial/gst", icon: Receipt },
      { label: "Commercial Audit", href: "/admin/commercial/audit", icon: ScrollText },
      { label: "Profitability Report", href: "/admin/commercial/profitability", icon: TrendingUp },
    ],
  },
  {
    category: "Agreement Management",
    items: [
      { label: "Agreement Template", href: "/admin/agreements/template", icon: FileText },
      { label: "Company Logo", href: "/admin/agreements/logo", icon: Globe },
      { label: "Director Signature", href: "/admin/agreements/director-signature", icon: ShieldCheck },
      { label: "Agreement Versions", href: "/admin/agreements/versions", icon: Layers },
      { label: "Signed Agreements", href: "/admin/agreements", icon: ScrollText },
    ],
  },
  {
    category: "Communications & Alerts",
    items: [
      { label: "Admin WhatsApp Alerts", href: "/configuration/whatsapp-alerts/admin", icon: MessageSquare, badge: "Live" },
      { label: "Retailer WhatsApp Alerts", href: "/configuration/whatsapp-alerts/retailer", icon: MessageSquare },
      { label: "Announcements", href: "/announcements", icon: Megaphone, badge: "Live" },
      { label: "System Notifications", href: "/notifications", icon: Bell },
      { label: "Notification Templates", href: "/notifications/templates", icon: FileText },
    ],
  },
  {
    category: "Reports, Monitoring & Error Audit",
    items: [
      { label: "Master Transaction Report", href: "/admin/reports/transactions", icon: FileText, badge: "Master" },
      { label: "Transaction Ledger", href: "/admin/reports/transaction-ledger", icon: ScrollText },
      { label: "PayIn Report", href: "/admin/reports/payin-transactions", icon: TrendingUp, badge: "Live" },
      { label: "Recharge Report", href: "/admin/reports/recharge-transactions", icon: Smartphone, badge: "Live" },
      { label: "Utility / BBPS Transaction Report", href: "/admin/reports/utility-transactions", icon: Receipt, badge: "Live" },
      { label: "Payout Report", href: "/admin/reports/payout-transactions", icon: FileText },
      { label: "GST Report", href: "/admin/reports/gst", icon: Receipt, badge: "P0" },
      { label: "Daily Open/Close Report", href: "/admin/reports/daily-open-close", icon: BarChart3 },
      { label: "Settlement Processing Batches", href: "/settlement-processing/batches", icon: FileText },
      { label: "Settlement Journals", href: "/settlement-processing/journals", icon: FileText },
      { label: "Compliance & AML Reports", href: "/compliance/reports", icon: ShieldCheck },
      { label: "Audit Explorer", href: "/compliance/audit-explorer", icon: ScrollText },
      { label: "MIS Reconciliation", href: "/mis-dashboard", icon: Scale },
      { label: "Vendor API Error Logs", href: "/admin/error-management/api-logs", icon: ShieldAlert },
      { label: "Error Code Rules", href: "/admin/error-management/rules", icon: Sliders },
      { label: "Error Reversal Audit", href: "/admin/error-management/reversals", icon: ArrowLeftRight },
      { label: "Operations Alerts", href: "/operations/alerts", icon: Bell },
      { label: "BPM Queues", href: "/bpm/queues", icon: GitMerge },
      { label: "Developer API Monitor", href: "/developer-dashboard", icon: Code },
      { label: "Settlement Monitor", href: "/settlement-dashboard", icon: TrendingUp },
      { label: "Compliance Monitor", href: "/compliance-dashboard", icon: Landmark },
      { label: "Retailer Analytics", href: "/retailer-dashboard", icon: BarChart3 },
      { label: "POS Machine Analytics", href: "/machine-dashboard", icon: CreditCard },
    ],
  },
];

export interface SidebarProps {
  alwaysExpanded?: boolean;
}

export const Sidebar: React.FC<SidebarProps> = ({ alwaysExpanded = true }) => {
  const pathname = usePathname();
  const { user } = useAuth();
  const branding = useCompanyBranding();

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

  // Authoritative Dynamic Company Branding Resolution from public.company
  const brandInfo = useMemo(() => {
    const dispName = branding?.display_name || branding?.company_name || "Enterprise";
    return {
      name: dispName,
      portal: branding?.company_name || `${dispName} Admin`,
      logo: branding?.logo_url || "",
      primary: branding?.primary_colour || "#1E293B",
      secondary: branding?.secondary_colour || "#334155",
    };
  }, [branding]);
  const [isCollapsed, setIsCollapsed] = useState(alwaysExpanded ? false : true);
  const [searchQuery, setSearchQuery] = useState("");
  const [collapsedCategories, setCollapsedCategories] = useState<Record<string, boolean>>({});

  // Maintain state: Admin Portal is ALWAYS expanded; other portals retain collapsed default
  useEffect(() => {
    if (alwaysExpanded) {
      setIsCollapsed(false);
    } else {
      setIsCollapsed(true);
    }
  }, [pathname, alwaysExpanded]);

  // ── Database Menus & Favorites State ──
  const [permittedMenus, setPermittedMenus] = useState<any[] | null>(null);
  const [favorites, setFavorites] = useState<FavoriteItem[]>([]);
  const [loadingFavorites, setLoadingFavorites] = useState(false);

  // Fetch user permitted menus and favorites from DB on mount or when user changes
  const fetchFavorites = async () => {
    try {
      setLoadingFavorites(true);
      const res = await api.get("/api/v1/admin/favorites/permitted-menus", {
        headers: { "x-skip-auth-redirect": "true" },
      });
      if (Array.isArray(res.data?.menus)) {
        setPermittedMenus(res.data.menus);
      }
      if (Array.isArray(res.data?.favorites)) {
        setFavorites(res.data.favorites);
        return;
      }
      const favRes = await api.get("/api/v1/admin/favorites", {
        headers: { "x-skip-auth-redirect": "true" },
      });
      if (Array.isArray(favRes.data?.favorites)) {
        setFavorites(favRes.data.favorites);
      }
    } catch {
      setFavorites([]);
    } finally {
      setLoadingFavorites(false);
    }
  };

  useEffect(() => {
    if (user) {
      fetchFavorites();
    } else {
      setFavorites([]);
      setPermittedMenus(null);
    }
  }, [user?.public_id, user?.email]);

  const isSameNavFavorite = (fav: FavoriteItem, item: NavItem) => {
    if (fav.menu_ref_id !== undefined && item.menu_ref_id !== undefined) {
      return Number(fav.menu_ref_id) === Number(item.menu_ref_id);
    }
    return fav.menu_href === item.href && (!fav.menu_label || fav.menu_label === item.label);
  };

  // Handle Toggle Favorite
  const handleToggleFavorite = async (item: NavItem, categoryName: string, e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();

    const prevFavorites = favorites;
    const isFav = prevFavorites.some((f) => isSameNavFavorite(f, item));
    playStarSound(!isFav);

    // Optimistic state update
    if (isFav) {
      setFavorites((prev) => prev.filter((f) => !isSameNavFavorite(f, item)));
    } else {
      setFavorites((prev) => [
        ...prev,
        {
          menu_ref_id: item.menu_ref_id,
          menu_href: item.href,
          menu_label: item.label,
          menu_category: categoryName,
          icon_name: item.icon?.name || "Star",
        },
      ]);
    }

    try {
      const res = await api.post("/api/v1/admin/favorites/toggle", {
        menu_ref_id: item.menu_ref_id,
        menu_href: item.href,
        menu_label: item.label,
        menu_category: categoryName,
        icon_name: item.icon?.name || "Star",
      });
      if (res.data?.favorites && Array.isArray(res.data.favorites)) {
        setFavorites(res.data.favorites);
      }
    } catch (err) {
      console.error("Failed to toggle favorite in database", err);
      // Rollback cleanly to previous state / authoritative DB state
      setFavorites(prevFavorites);
      fetchFavorites();
    }
  };

  const navigation = useMemo(() => {
    let baseNav: NavCategory[] = [];

    if (permittedMenus && permittedMenus.length > 0) {
      const grouped = new Map<string, NavItem[]>();
      permittedMenus.forEach((m) => {
        const cat = m.menu_category || "General";
        const IconComp = (m.icon_name && ADMIN_ICON_MAP[m.icon_name]) || LayoutDashboard;
        if (!grouped.has(cat)) grouped.set(cat, []);
        grouped.get(cat)!.push({
          menu_ref_id: m.menu_ref_id,
          menu_code: m.menu_code,
          label: m.menu_label,
          href: m.menu_href,
          icon: IconComp,
          badge: m.badge_text || undefined,
        });
      });
      baseNav = Array.from(grouped.entries()).map(([category, items]) => ({ category, items }));
    } else {
      const email = (user?.email || "").toLowerCase();
      const roles = (user?.roles || []).map((r) => r.toLowerCase());
      const uType = (user?.user_type || "").toLowerCase();

      const isCrm = email.includes("crm") || roles.includes("crm_executive") || roles.includes("crm_manager") || uType.includes("crm");
      const isRm = email.includes("rm.") || email.startsWith("rm_") || roles.includes("regional_manager") || uType.includes("regional");
      const isFinance = roles.includes("finance") || roles.includes("settlement_mgr") || uType.includes("finance");
      const isCompliance = roles.includes("compliance") || uType.includes("compliance");

      baseNav = ADMIN_NAV;

      if (isCrm) {
        const allowedLabels: Record<string, string[]> = {
          "Overview": ["Dashboard"],
          "Company & Organization": ["Super Distributors", "Distributors", "Retailers", "POS Machines"],
          "Platform Configuration & Policies": ["Customer Policy"],
          "Communications & Alerts": ["System Notifications", "Announcements"],
          "Approvals & Operations": ["Retailer KYC Approvals", "Distributor KYC Approvals", "Super Distributor KYC Approvals"],
          "Reports, Monitoring & Error Audit": ["Master Transaction Report", "Transaction Ledger", "PayIn Report", "Recharge Report", "Payout Report", "GST Report", "Settlement Processing Batches", "Settlement Journals", "Retailer Analytics", "POS Machine Analytics", "Audit Explorer", "MIS Reconciliation"],
        };
        baseNav = ADMIN_NAV.map((cat) => {
          const allowed = allowedLabels[cat.category];
          if (!allowed) return null;
          const filteredItems = cat.items.filter((item) => allowed.includes(item.label));
          return filteredItems.length > 0 ? { ...cat, items: filteredItems } : null;
        }).filter(Boolean) as NavCategory[];
      } else if (isRm) {
        const allowedLabels: Record<string, string[]> = {
          "Overview": ["Dashboard"],
          "Company & Organization": ["Organization Hierarchy", "Relationship Managers", "Hierarchy Transfers", "Super Distributors", "Distributors", "Retailers", "POS Machines"],
          "Approvals & Operations": ["Retailer KYC Approvals", "Distributor KYC Approvals", "Super Distributor KYC Approvals"],
          "Reports, Monitoring & Error Audit": ["Master Transaction Report", "Transaction Ledger", "PayIn Report", "Recharge Report", "Payout Report", "GST Report", "Retailer Analytics", "POS Machine Analytics"],
        };
        baseNav = ADMIN_NAV.map((cat) => {
          const allowed = allowedLabels[cat.category];
          if (!allowed) return null;
          const filteredItems = cat.items.filter((item) => allowed.includes(item.label));
          return filteredItems.length > 0 ? { ...cat, items: filteredItems } : null;
        }).filter(Boolean) as NavCategory[];
      } else if (isFinance) {
        const allowedLabels: Record<string, string[]> = {
          "Overview": ["Dashboard"],
          "Approvals & Operations": ["Topup Requests", "Financial Approvals", "Wallet Adjustments"],
          "Wallet, Banking & Settlements": ["Manual Top-up", "Payout Switch", "Entity Wallets", "Chart of Accounts", "Settlement Transactions", "Settlement Batches"],
          "Platform Configuration & Policies": ["Financial MDR Rules", "Financial GST Rules", "Financial TDS Rules", "Financial Commission Rules", "Financial Settlement Rules"],
          "Reports, Monitoring & Error Audit": ["Master Transaction Report", "Transaction Ledger", "PayIn Report", "Recharge Report", "Payout Report", "GST Report", "Daily Open/Close Report", "Settlement Processing Batches", "Settlement Journals", "MIS Reconciliation"],
        };
        baseNav = ADMIN_NAV.map((cat) => {
          const allowed = allowedLabels[cat.category];
          if (!allowed) return null;
          const filteredItems = cat.items.filter((item) => allowed.includes(item.label));
          return filteredItems.length > 0 ? { ...cat, items: filteredItems } : null;
        }).filter(Boolean) as NavCategory[];
      } else if (isCompliance) {
        const allowedLabels: Record<string, string[]> = {
          "Overview": ["Dashboard"],
          "Users & Security": ["Security Secrets", "Secret Audit Logs"],
          "Platform Configuration & Policies": ["Customer Policy", "Beneficiary Policy", "Monthly Limits", "Fraud & Risk Rules"],
          "Approvals & Operations": ["Retailer KYC Approvals", "Distributor KYC Approvals", "Super Distributor KYC Approvals", "High-Value Tasks"],
          "Reports, Monitoring & Error Audit": ["Master Transaction Report", "Compliance & AML Reports", "Audit Explorer", "GST Report", "Compliance Monitor"],
        };
        baseNav = ADMIN_NAV.map((cat) => {
          const allowed = allowedLabels[cat.category];
          if (!allowed) return null;
          const filteredItems = cat.items.filter((item) => allowed.includes(item.label));
          return filteredItems.length > 0 ? { ...cat, items: filteredItems } : null;
        }).filter(Boolean) as NavCategory[];
      }
    }

    if (!isNear4You) {
      baseNav = baseNav
        .map((c) => ({
          ...c,
          items: c.items.filter(
            (it) => !it.href.startsWith("/admin/qr-payin") && !it.href.startsWith("/admin/cc-bill-pay")
          ),
        }))
        .filter((c) => c.items.length > 0);
    }

    const permittedFlat = baseNav.flatMap((c) => c.items);

    // Prepend Dynamic Favorites Category filtered strictly to permitted items
    if (favorites.length > 0) {
      const authorizedFavItems: NavItem[] = [];
      for (const fav of favorites) {
        const matched = permittedFlat.find((it) => isSameNavFavorite(fav, it));
        if (!matched) continue;
        authorizedFavItems.push({
          menu_ref_id: fav.menu_ref_id ?? matched.menu_ref_id,
          menu_code: matched.menu_code,
          label: fav.menu_label || matched.label,
          href: fav.menu_href || matched.href,
          icon: matched.icon || Star,
          badge: matched.badge,
        });
      }
      if (authorizedFavItems.length > 0) {
        return [
          {
            category: "Favorites",
            icon: Star,
            items: authorizedFavItems,
          },
          ...baseNav,
        ];
      }
    }

    return baseNav;
  }, [user, favorites, permittedMenus, isNear4You]);

  const toggleCategory = (cat: string) => {
    setCollapsedCategories((prev) => ({ ...prev, [cat]: !prev[cat] }));
  };

  const filteredCategories = useMemo(() => {
    if (!searchQuery.trim()) return navigation;
    const q = searchQuery.toLowerCase().trim();

    return navigation
      .map((cat) => {
        const matchingItems = cat.items.filter(
          (item) =>
            item.label.toLowerCase().includes(q) ||
            cat.category.toLowerCase().includes(q)
        );
        return { ...cat, items: matchingItems };
      })
      .filter((cat) => cat.items.length > 0);
  }, [navigation, searchQuery]);

  return (
    <aside
      className={`
        relative z-40 flex flex-col h-screen select-none shrink-0
        transition-all duration-300 ease-out
        ${isCollapsed ? "w-[64px]" : "w-[275px]"}
      `}
      style={{
        background: "rgba(15, 23, 42, 0.94)",
        backdropFilter: "blur(20px) saturate(180%)",
        WebkitBackdropFilter: "blur(20px) saturate(180%)",
        borderRight: "1px solid rgba(255, 255, 255, 0.10)",
        boxShadow: "inset -1px 0 0 0 rgba(255, 255, 255, 0.06), 0 20px 40px rgba(0, 0, 0, 0.4)",
      }}
    >
      {/* ── Brand Header ── */}
      <div
        className="h-14 px-3 flex items-center justify-between shrink-0"
        style={{ borderBottom: "1px solid rgba(255, 255, 255, 0.08)" }}
      >
        {!isCollapsed && (
          <div className="flex items-center gap-2.5 min-w-0 flex-1">
            <div
              className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0 overflow-hidden shadow-xs border"
              style={{
                background: `linear-gradient(135deg, ${brandInfo.primary} 0%, ${brandInfo.secondary} 100%)`,
                borderColor: `${brandInfo.secondary}4D`,
              }}
            >
              <img
                src={brandInfo.logo}
                alt={brandInfo.name}
                className="w-6 h-6 object-contain"
                onError={(e) => {
                  (e.target as HTMLElement).style.display = "none";
                }}
              />
            </div>
            <div className="min-w-0">
              <h1
                className="text-[14px] font-extrabold tracking-tight truncate leading-tight flex items-center gap-1"
                style={{ color: "#F8FAFC" }}
              >
                {brandInfo.name}
                <Sparkles className="w-3.5 h-3.5" style={{ color: brandInfo.secondary }} />
              </h1>
              <span
                className="text-[10px] font-mono font-bold tracking-wider block text-[#94A3B8]"
              >
                {brandInfo.portal}
              </span>
            </div>
          </div>
        )}

        {isCollapsed && (
          <div
            className="w-8 h-8 rounded-lg flex items-center justify-center mx-auto overflow-hidden shadow-xs border"
            style={{
              background: `linear-gradient(135deg, ${brandInfo.primary} 0%, ${brandInfo.secondary} 100%)`,
              borderColor: `${brandInfo.secondary}4D`,
            }}
          >
            <img
              src={brandInfo.logo}
              alt={brandInfo.name}
              className="w-6 h-6 object-contain"
              onError={(e) => {
                (e.target as HTMLElement).style.display = "none";
              }}
            />
          </div>
        )}

        {!alwaysExpanded && (
          <button
            onClick={() => setIsCollapsed(!isCollapsed)}
            className={`p-1.5 rounded-lg transition-all duration-200 focus:outline-none cursor-pointer hover:bg-white/10 ${
              isCollapsed ? "mx-auto" : "ml-1.5 shrink-0"
            }`}
            style={{
              border: "1px solid rgba(255, 255, 255, 0.1)",
              color: "#93C5FD",
            }}
            title={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {isCollapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
          </button>
        )}
      </div>

      {/* ── Glassmorphic Search Bar ── */}
      {!isCollapsed && (
        <div
          className="px-2.5 py-2 shrink-0"
          style={{ borderBottom: "1px solid rgba(255, 255, 255, 0.06)" }}
        >
          <div className="relative">
            <Search
              className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none text-[#94A3B8]"
            />
            <input
              id="sidebar-search"
              type="text"
              placeholder="Search menu…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-8.5 pr-7 py-1.5 text-[13px] rounded-lg focus:outline-none transition-all duration-200 font-semibold"
              style={{
                background: "rgba(255, 255, 255, 0.05)",
                border: "1px solid rgba(255, 255, 255, 0.10)",
                color: "#F8FAFC",
              }}
              onFocus={(e) => {
                e.target.style.borderColor = "rgba(96, 165, 250, 0.6)";
                e.target.style.boxShadow = "0 0 10px rgba(37, 99, 235, 0.25)";
              }}
              onBlur={(e) => {
                e.target.style.borderColor = "rgba(255, 255, 255, 0.10)";
                e.target.style.boxShadow = "none";
              }}
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery("")}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#94A3B8] hover:text-white"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>
      )}

      {/* ── Glassmorphic Navigation Menu with Sleek Scrollbar ── */}
      <nav
        className="flex-1 overflow-y-auto py-1.5 px-2 custom-scrollbar space-y-1.5"
        style={{
          scrollbarWidth: "thin",
          scrollbarColor: "rgba(255, 255, 255, 0.18) transparent",
        }}
      >
        {filteredCategories.length === 0 ? (
          <div className="px-3 py-6 text-center">
            <p className="text-[12px] font-bold text-[#94A3B8]">No results for &quot;{searchQuery}&quot;</p>
          </div>
        ) : (
          filteredCategories.map((cat) => {
            const isFavCat = cat.category === "Favorites";
            const isCategoryCollapsed = collapsedCategories[cat.category] && !searchQuery;
            const itemCount = cat.items.length;

            return (
              <div key={cat.category} className="space-y-0.5">
                {!isCollapsed && (
                  <button
                    onClick={() => toggleCategory(cat.category)}
                    className={`w-full flex items-center justify-between px-2.5 py-1 text-[11px] font-extrabold uppercase tracking-[0.1em] transition-colors duration-150 focus:outline-none ${
                      isFavCat ? "text-[#FBBF24] hover:text-[#FCD34D]" : "text-[#94A3B8] hover:text-[#F8FAFC]"
                    }`}
                  >
                    <span className="truncate flex items-center gap-1.5">
                      {isFavCat && <Star className="w-3 h-3 fill-[#F59E0B] text-[#F59E0B]" />}
                      {cat.category}
                    </span>
                    <div className="flex items-center gap-1 shrink-0">
                      <span
                        className={`px-1.5 py-0.2 rounded text-[9.5px] font-mono font-bold ${
                          isFavCat
                            ? "bg-[#FEF3C7]/20 border border-[#FDE68A]/30 text-[#FDE68A]"
                            : "bg-white/10 border border-white/12 text-[#93C5FD]"
                        }`}
                      >
                        {itemCount}
                      </span>
                      {isCategoryCollapsed ? (
                        <ChevronRight className="w-3 h-3 text-[#94A3B8]" />
                      ) : (
                        <ChevronDown className="w-3 h-3 text-[#94A3B8]" />
                      )}
                    </div>
                  </button>
                )}

                {(!isCategoryCollapsed || isCollapsed) && (
                  <div className="space-y-0.5">
                    {cat.items.map((item) => {
                      const Icon = item.icon;
                      const isActive =
                        pathname === item.href ||
                        (item.href === "/dashboard" && (pathname === "/super-admin/dashboard" || pathname === "/admin/dashboard" || pathname === "/super-admin")) ||
                        (item.href !== "/" && pathname?.startsWith(`${item.href}/`));

                      const isFavorited = favorites.some((f) => isSameNavFavorite(f, item));

                      return (
                        <Link
                          key={`${cat.category}-${item.menu_ref_id || item.label}-${item.href}`}
                          href={item.href}
                          prefetch={false}
                          title={isCollapsed ? item.label : undefined}
                          className={`
                            relative flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg
                            text-[13.5px] font-bold transition-all duration-150 outline-none group
                            ${isCollapsed ? "justify-center px-1.5" : ""}
                          `}
                          style={
                            isActive
                              ? {
                                  background: `linear-gradient(135deg, ${brandInfo.primary}66 0%, ${brandInfo.secondary}4D 100%)`,
                                  backdropFilter: "blur(12px)",
                                  WebkitBackdropFilter: "blur(12px)",
                                  color: "#FFFFFF",
                                  border: "1px solid rgba(147, 197, 253, 0.35)",
                                  boxShadow: `0 2px 10px ${brandInfo.primary}33, inset 0 1px 0 rgba(255, 255, 255, 0.2)`,
                                }
                              : {
                                  color: "#CBD5E1",
                                  border: "1px solid transparent",
                                }
                          }
                          onMouseEnter={(e) => {
                            if (!isActive) {
                              (e.currentTarget as HTMLElement).style.background = "rgba(255, 255, 255, 0.08)";
                              (e.currentTarget as HTMLElement).style.borderColor = "rgba(255, 255, 255, 0.12)";
                              (e.currentTarget as HTMLElement).style.color = "#F8FAFC";
                            }
                          }}
                          onMouseLeave={(e) => {
                            if (!isActive) {
                              (e.currentTarget as HTMLElement).style.background = "transparent";
                              (e.currentTarget as HTMLElement).style.borderColor = "transparent";
                              (e.currentTarget as HTMLElement).style.color = "#CBD5E1";
                            }
                          }}
                        >
                          {/* Active Glowing Left Pill */}
                          {isActive && (
                            <span
                              className="absolute left-0 top-1.5 bottom-1.5 w-1 rounded-r-full"
                              style={{
                                background: brandInfo.secondary || "#60A5FA",
                                boxShadow: `0 0 6px ${brandInfo.secondary || "#60A5FA"}`,
                              }}
                            />
                          )}

                          <Icon
                            className={`w-4 h-4 shrink-0 transition-transform duration-150 group-hover:scale-105 ${
                              isFavCat ? "text-[#F59E0B]" : ""
                            }`}
                            style={{
                              color: isActive ? "#60A5FA" : isFavCat ? "#F59E0B" : "#94A3B8",
                            }}
                          />

                          {!isCollapsed && (
                            <span className="truncate tracking-normal flex-1 text-[13.5px] leading-tight font-semibold">{item.label}</span>
                          )}

                          {!isCollapsed && item.badge && (
                            <span
                              className="ml-auto px-1.5 py-0.2 rounded text-[9.5px] font-bold shadow-2xs shrink-0"
                              style={{
                                background: `linear-gradient(135deg, ${brandInfo.primary} 0%, ${brandInfo.secondary} 100%)`,
                                color: "#FFFFFF",
                                border: "1px solid rgba(255,255,255,0.2)",
                              }}
                            >
                              {item.badge}
                            </span>
                          )}

                          {/* Interactive Favorite Star Button */}
                          {!isCollapsed && (
                            <button
                              type="button"
                              onClick={(e) => handleToggleFavorite(item, cat.category, e)}
                              title={isFavorited ? "Remove from Favorites (DB)" : "Pin to Favorites (DB)"}
                              className={`p-0.5 rounded transition-all shrink-0 cursor-pointer ${
                                isFavorited
                                  ? "opacity-100 text-[#F59E0B] hover:text-[#D97706] hover:scale-115"
                                  : "opacity-0 group-hover:opacity-60 hover:!opacity-100 text-[#94A3B8] hover:text-[#F59E0B] hover:scale-115"
                              }`}
                            >
                              <Star
                                className={`w-3.5 h-3.5 ${
                                  isFavorited ? "fill-[#F59E0B] text-[#F59E0B]" : "text-[#94A3B8] hover:text-[#F59E0B]"
                                }`}
                              />
                            </button>
                          )}
                        </Link>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })
        )}
      </nav>

      {/* ── Ultra-Compact Minimal Footer ── */}
      <div
        className="shrink-0 px-3 py-2 flex items-center justify-between"
        style={{ borderTop: "1px solid rgba(255, 255, 255, 0.08)", background: "rgba(15, 23, 42, 0.6)" }}
      >
        {!isCollapsed ? (
          <>
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="w-1.5 h-1.5 rounded-full bg-[#34D399] animate-pulse shrink-0" />
              <span className="text-[10px] font-mono font-bold text-[#94A3B8] truncate">
                asia-south1
              </span>
            </div>
            <span className="text-[9px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded bg-[#10B981]/15 text-[#34D399] border border-[#10B981]/20">
              Live
            </span>
          </>
        ) : (
          <div className="flex justify-center w-full">
            <span className="w-2 h-2 rounded-full bg-[#34D399] animate-pulse" />
          </div>
        )}
      </div>
    </aside>
  );
};

export default Sidebar;
