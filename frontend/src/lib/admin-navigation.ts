import type React from "react";
import {
  LayoutDashboard, Building2, Users, UserPlus, ShieldCheck, Key,
  ScrollText, Settings, UserCircle, CreditCard, Network,
  ArrowLeftRight, Store, TrendingUp, Receipt, Code, Webhook, ShieldAlert, FileText,
  Sliders, UploadCloud, Cpu, BookOpen, Wallet, Scale, Send, BarChart3, Activity,
  Ticket, Landmark, GitMerge, CheckSquare, Bell, Zap, Fingerprint, Volume2, Music,
  Globe, Sparkles, Search, AlertTriangle, Layers, Megaphone, Terminal, Star, Pin,
  MessageSquare, Briefcase, Smartphone, Clock,
} from "lucide-react";

export interface AdminNavItem {
  menu_ref_id?: number;
  menu_code?: string;
  label: string;
  href: string;
  icon: React.ElementType;
  badge?: string;
}

export interface AdminNavCategory {
  category: string;
  icon?: React.ElementType;
  items: AdminNavItem[];
}

export const ADMIN_ICON_MAP: Record<string, React.ElementType> = {
  LayoutDashboard, Building2, Users, UserPlus, ShieldCheck, Key,
  ScrollText, Settings, UserCircle, CreditCard, Network,
  ArrowLeftRight, Store, TrendingUp, Receipt, Code, Webhook, ShieldAlert, FileText,
  Sliders, UploadCloud, Cpu, BookOpen, Wallet, Scale, Send, BarChart3, Activity,
  Ticket, Landmark, GitMerge, CheckSquare, Bell, Zap, Fingerprint, Volume2, Music,
  Globe, Sparkles, Search, AlertTriangle, Layers, Megaphone, Terminal, Star, Pin,
  MessageSquare, Briefcase, Smartphone, Clock,
};

export const ADMIN_NAV: AdminNavCategory[] = [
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

export interface AdminNavigationUserLike {
  email?: string | null;
  roles?: string[] | null;
  user_type?: string | null;
}

export function buildAdminNavigation(params: {
  permittedMenus: any[] | null;
  user: AdminNavigationUserLike | null | undefined;
  isNear4You: boolean;
}): AdminNavCategory[] {
  const { permittedMenus, user, isNear4You } = params;
  let baseNav: AdminNavCategory[] = [];

  if (permittedMenus && permittedMenus.length > 0) {
    const grouped = new Map<string, AdminNavItem[]>();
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
        Overview: ["Dashboard"],
        "Company & Organization": ["Super Distributors", "Distributors", "Retailers", "POS Machines"],
        "Platform Configuration & Policies": ["Customer Policy"],
        "Communications & Alerts": ["System Notifications", "Announcements"],
        "Approvals & Operations": ["Retailer KYC Approvals", "Distributor KYC Approvals", "Super Distributor KYC Approvals"],
        "Reports, Monitoring & Error Audit": [
          "Master Transaction Report",
          "Transaction Ledger",
          "PayIn Report",
          "Recharge Report",
          "Utility / BBPS Transaction Report",
          "Payout Report",
          "GST Report",
          "Settlement Processing Batches",
          "Settlement Journals",
          "Retailer Analytics",
          "POS Machine Analytics",
          "Audit Explorer",
          "MIS Reconciliation",
        ],
      };
      baseNav = ADMIN_NAV.map((cat) => {
        const allowed = allowedLabels[cat.category];
        if (!allowed) return null;
        const filteredItems = cat.items.filter((item) => allowed.includes(item.label));
        return filteredItems.length > 0 ? { ...cat, items: filteredItems } : null;
      }).filter(Boolean) as AdminNavCategory[];
    } else if (isRm) {
      const allowedLabels: Record<string, string[]> = {
        Overview: ["Dashboard"],
        "Company & Organization": ["Organization Hierarchy", "Relationship Managers", "Hierarchy Transfers", "Super Distributors", "Distributors", "Retailers", "POS Machines"],
        "Approvals & Operations": ["Retailer KYC Approvals", "Distributor KYC Approvals", "Super Distributor KYC Approvals"],
        "Reports, Monitoring & Error Audit": [
          "Master Transaction Report",
          "Transaction Ledger",
          "PayIn Report",
          "Recharge Report",
          "Utility / BBPS Transaction Report",
          "Payout Report",
          "GST Report",
          "Retailer Analytics",
          "POS Machine Analytics",
        ],
      };
      baseNav = ADMIN_NAV.map((cat) => {
        const allowed = allowedLabels[cat.category];
        if (!allowed) return null;
        const filteredItems = cat.items.filter((item) => allowed.includes(item.label));
        return filteredItems.length > 0 ? { ...cat, items: filteredItems } : null;
      }).filter(Boolean) as AdminNavCategory[];
    } else if (isFinance) {
      const allowedLabels: Record<string, string[]> = {
        Overview: ["Dashboard"],
        "Approvals & Operations": ["Topup Requests", "Financial Approvals", "Wallet Adjustments"],
        "Wallet, Banking & Settlements": ["Manual Top-up", "Payout Switch", "Entity Wallets", "Chart of Accounts", "Settlement Transactions", "Settlement Batches"],
        "Platform Configuration & Policies": ["Financial MDR Rules", "Financial GST Rules", "Financial TDS Rules", "Financial Commission Rules", "Financial Settlement Rules"],
        "Reports, Monitoring & Error Audit": [
          "Master Transaction Report",
          "Transaction Ledger",
          "PayIn Report",
          "Recharge Report",
          "Utility / BBPS Transaction Report",
          "Payout Report",
          "GST Report",
          "Daily Open/Close Report",
          "Settlement Processing Batches",
          "Settlement Journals",
          "MIS Reconciliation",
        ],
      };
      baseNav = ADMIN_NAV.map((cat) => {
        const allowed = allowedLabels[cat.category];
        if (!allowed) return null;
        const filteredItems = cat.items.filter((item) => allowed.includes(item.label));
        return filteredItems.length > 0 ? { ...cat, items: filteredItems } : null;
      }).filter(Boolean) as AdminNavCategory[];
    } else if (isCompliance) {
      const allowedLabels: Record<string, string[]> = {
        Overview: ["Dashboard"],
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
      }).filter(Boolean) as AdminNavCategory[];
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

  return baseNav;
}
