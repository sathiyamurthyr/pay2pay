"use client";

import React, { useState, useEffect, useCallback, useMemo, useRef } from "react";
import { useRouter } from "next/navigation";
import { getApiBaseUrl } from "@/lib/api-config";
import Link from "next/link";
import {
  Box,
  Typography,
  Grid,
  Button,
  Chip,
  Paper,
  TableContainer,
  Table,
  TableHead,
  TableRow,
  TableCell,
  TableBody,
  IconButton,
  Divider,
  Tooltip,
  Badge,
  Tab,
  Tabs,
  Stack,
  Dialog,
  Skeleton,
  Alert,
} from "@mui/material";
import RefreshIcon from "@mui/icons-material/Refresh";
import NotificationsIcon from "@mui/icons-material/Notifications";
import WarningIcon from "@mui/icons-material/Warning";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";
import CloseIcon from "@mui/icons-material/Close";
import AddCircleIcon from "@mui/icons-material/AddCircle";
import HistoryIcon from "@mui/icons-material/History";
import LockIcon from "@mui/icons-material/Lock";
import AccountBalanceWalletIcon from "@mui/icons-material/AccountBalanceWallet";
import PercentIcon from "@mui/icons-material/Percent";
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import SendIcon from "@mui/icons-material/Send";
import FingerprintIcon from "@mui/icons-material/Fingerprint";
import QrCodeIcon from "@mui/icons-material/QrCode";
import PhoneAndroidIcon from "@mui/icons-material/PhoneAndroid";
import ReceiptIcon from "@mui/icons-material/Receipt";
import CreditCardIcon from "@mui/icons-material/CreditCard";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import ReceiptLongIcon from "@mui/icons-material/ReceiptLong";
import ArrowForwardIcon from "@mui/icons-material/ArrowForward";
import SearchIcon from "@mui/icons-material/Search";
import ShieldIcon from "@mui/icons-material/Shield";
import WifiOffIcon from "@mui/icons-material/WifiOff";
import SupportAgentIcon from "@mui/icons-material/SupportAgent";
import LogoutIcon from "@mui/icons-material/Logout";
import { DashboardAnnouncementModal } from "@/components/common/DashboardAnnouncementModal";
import { useWalletSync } from "@/context/WalletSyncProvider";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { useRetailerApprovalGuard } from "@/hooks/useRetailerApprovalGuard";
import { useContactSupportModal } from "@/context/ContactSupportModalContext";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { useAuth } from "@/lib/auth";
import NotificationCenter from "@/app-shell/components/NotificationCenter";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  BarChart,
  Bar
} from "recharts";

interface HeaderWalletData {
  greeting: string;
  retailer_name: string;
  owner_name: string;
  company_name: string;
  retailer_code: string;
  wallet_balance: number;
  available_balance: number;
  blocked_balance: number;
  todays_debit: number;
  todays_credit: number;
  todays_commission: number;
  unread_notifications_count: number;
  current_time_iso?: string;
  retailer_info?: {
    role_title?: string;
    approval_status?: string;
  };
}

interface FinancialKPIData {
  todays_transfer: number;
  todays_wallet_debit: number;
  todays_commission: number;
  todays_gst: number;
  todays_tds: number;
  settlement_pending_amount: number;
  settlement_completed_amount: number;
  wallet_balance: number;
  payin_today?: {
    amount: number;
    gst: number;
    reporting_date?: string;
  };
  payout_today?: {
    amount: number;
    charges: number;
    reporting_date?: string;
  };
  total_payin_today?: number;
  total_payin_gst_today?: number;
  total_payout_today?: number;
  total_payout_charges_today?: number;
  commission_today?: number;
  gst_today?: number;
}

interface OperationsKPIData {
  pending_transactions: number;
  processing_transactions: number;
  successful_transactions: number;
  failed_transactions: number;
  reversed_transactions: number;
  todays_customers: number;
  todays_beneficiaries: number;
  average_processing_time_seconds: number;
  success_rate_pct: number;
  business_health: string;
}

interface ChartItem {
  date: string;
  amount?: number;
  count?: number;
  commission?: number;
  credits?: number;
  debits?: number;
  closing_balance?: number;
  settled?: number;
  pending?: number;
}

interface LiveFeedItem {
  transaction_id: string;
  transaction_number: string;
  vendor_ref: string;
  amount: number;
  net_debit: number;
  mode: string;
  utr_number: string;
  status: string;
  initiated_at: string;
}

interface AlertItem {
  id: string;
  priority: string;
  title: string;
  message: string;
  timestamp: string;
}

interface ActivityItem {
  id: string;
  type: string;
  title: string;
  desc: string;
  time: string;
}

interface SystemHealthService {
  name: string;
  status: string;
  code: string;
  latency_ms: number;
}

const formatAmount = (val?: number | null): string => {
  if (val === undefined || val === null || isNaN(Number(val))) return "0.00";
  return Number(val).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
};

const formatDateTime = (dateStr?: string) => {
  if (!dateStr) return "--";
  try {
    const d = new Date(dateStr);
    return d.toLocaleString("en-IN", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    });
  } catch {
    return dateStr;
  }
};

/**
 * Dynamic Dual-Curve Swoosh accepting brand primary & secondary colors.
 */
const DualCurveSwoosh: React.FC<{ primaryColor?: string; secondaryColor?: string }> = ({
  primaryColor = "#2563EB",
  secondaryColor = "#1E40AF"
}) => (
  <svg
    viewBox="0 0 120 45"
    preserveAspectRatio="none"
    fill="none"
    style={{
      position: "absolute",
      bottom: 0,
      right: 0,
      width: 96,
      height: 38,
      pointerEvents: "none",
      userSelect: "none",
      borderBottomRightRadius: "16px",
      overflow: "hidden",
    }}
  >
    {/* Secondary Accent Ribbon */}
    <path
      d="M 5,45 C 45,42 70,25 120,0 L 120,16 C 75,36 45,45 5,45 Z"
      fill={secondaryColor}
    />
    {/* Primary Wave */}
    <path
      d="M 20,45 C 60,45 80,32 120,14 L 120,45 Z"
      fill={primaryColor}
    />
  </svg>
);

/**
 * Section Error Card providing in-place retry without breaking other dashboard components.
 */
const SectionErrorCard: React.FC<{
  title: string;
  message?: string;
  onRetry: () => void;
  loading?: boolean;
}> = ({ title, message = "Unable to load data at this time.", onRetry, loading = false }) => (
  <Paper
    elevation={0}
    sx={{
      p: 2.25,
      borderRadius: "16px",
      bgcolor: "#FEF2F2",
      border: "1.5px solid #FECACA",
      display: "flex",
      alignItems: "center",
      justifyContent: "space-between",
      flexWrap: "wrap",
      gap: 1.5,
      width: "100%",
    }}
  >
    <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
      <Box
        sx={{
          width: 36,
          height: 36,
          borderRadius: "10px",
          bgcolor: "#FEE2E2",
          color: "#DC2626",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          flexShrink: 0,
        }}
      >
        <WarningAmberIcon sx={{ fontSize: 20 }} />
      </Box>
      <Box>
        <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#991B1B" }}>
          {title}
        </Typography>
        <Typography sx={{ fontSize: "11.5px", color: "#B91C1C", mt: 0.25 }}>
          {message}
        </Typography>
      </Box>
    </Box>
    <Button
      variant="outlined"
      size="small"
      onClick={onRetry}
      disabled={loading}
      startIcon={<RefreshIcon sx={{ fontSize: 16 }} />}
      sx={{
        borderColor: "#DC2626",
        color: "#991B1B",
        fontSize: "12px",
        fontWeight: 700,
        textTransform: "none",
        borderRadius: "8px",
        "&:hover": { borderColor: "#991B1B", bgcolor: "#FEE2E2" },
      }}
    >
      {loading ? "Retrying..." : "Retry"}
    </Button>
  </Paper>
);

const QUICK_SERVICES = [
  {
    id: "dmt",
    title: "DMT",
    subtitle: "Direct Money Transfer",
    route: "/retailer/dmt",
    requiresApproval: true,
    icon: <SendIcon sx={{ fontSize: 20 }} />,
  },
  {
    id: "aeps",
    title: "AEPS",
    subtitle: "Aadhaar ATM & MicroATM",
    route: "/retailer/aeps",
    requiresApproval: true,
    icon: <FingerprintIcon sx={{ fontSize: 20 }} />,
  },
  {
    id: "upi",
    title: "UPI",
    subtitle: "Dynamic QR & Collect",
    route: "/retailer/upi",
    requiresApproval: true,
    icon: <QrCodeIcon sx={{ fontSize: 20 }} />,
  },
  {
    id: "recharge",
    title: "Recharge",
    subtitle: "Prepaid, Postpaid, DTH",
    route: "/retailer/recharge",
    requiresApproval: false,
    icon: <PhoneAndroidIcon sx={{ fontSize: 20 }} />,
  },
  {
    id: "bbps",
    title: "BBPS & Utility",
    subtitle: "Electricity, Gas, FASTag, DTH",
    route: "/retailer/bbps",
    requiresApproval: false,
    icon: <ReceiptIcon sx={{ fontSize: 20 }} />,
  },
  {
    id: "pos",
    title: "Card to Cash",
    subtitle: "mPOS / POS Swipe Cashout",
    route: "/retailer/card-to-cash",
    requiresApproval: true,
    icon: <CreditCardIcon sx={{ fontSize: 20 }} />,
  },
];

export const RetailerDashboardView: React.FC = () => {
  const router = useRouter();
  const { user, logout } = useAuth();
  const { walletData: headerWallet, syncWallet } = useWalletSync();
  const { isApproved } = useRetailerApprovalGuard();
  const { openContactSupportModal } = useContactSupportModal();
  const { wallet, outlet } = useRetailerStore();
  
  // Dynamic Domain & Company Branding Context
  const {
    branding,
    status: brandingStatus,
    error: brandingError,
    retry: retryBranding,
    isLoading: isBrandingLoading
  } = useCompanyBranding();

  // Dynamic Theme Palette derivation
  const isPay2Pay = branding?.company_code === "PAY2PAY";
  const isNear4You = branding?.company_code === "NEAR4YOU";
  const isSmsPay = branding?.company_code === "SMSPAY";

  const brandPrimary = branding?.primary_colour || (isPay2Pay ? "#2563EB" : isNear4You ? "#A20A3A" : "#0F3B7D");
  const brandSecondary = branding?.secondary_colour || (isPay2Pay ? "#1E40AF" : isNear4You ? "#EDC11E" : "#D4AF37");
  const brandLight = `${brandPrimary}12`;
  const brandName = branding?.display_name || branding?.company_name || "FinTech Platform";

  const walletGradient = useMemo(() => {
    return `linear-gradient(135deg, ${brandPrimary} 0%, ${brandSecondary} 100%)`;
  }, [brandPrimary, brandSecondary]);

  // Network State
  const [isOnline, setIsOnline] = useState<boolean>(true);
  useEffect(() => {
    if (typeof window === "undefined") return;
    setIsOnline(navigator.onLine);
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, []);

  // Modal & Notification states
  const [dashboardLockedModal, setDashboardLockedModal] = useState<{ label: string } | null>(null);
  const [payinTimeoutTid, setPayinTimeoutTid] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const urlParams = new URLSearchParams(window.location.search);
      const tidFromUrl = urlParams.get("payin_timeout");
      const tidFromStorage = sessionStorage.getItem("p2p_payin_timeout_tid");
      const resolvedTid = tidFromUrl || tidFromStorage;
      if (resolvedTid) {
        setPayinTimeoutTid(resolvedTid);
      }
    }
  }, []);

  const handleDismissTimeoutAlert = () => {
    setPayinTimeoutTid(null);
    if (typeof window !== "undefined") {
      sessionStorage.removeItem("p2p_payin_timeout_tid");
      const url = new URL(window.location.href);
      url.searchParams.delete("payin_timeout");
      window.history.replaceState({}, "", url.toString());
    }
  };

  // Section-Level API State & Errors
  const [loading, setLoading] = useState<boolean>(false);
  const [hasLoaded, setHasLoaded] = useState<boolean>(false);

  const [finKpis, setFinKpis] = useState<FinancialKPIData | null>(null);
  const [finKpisError, setFinKpisError] = useState<string | null>(null);

  const [opsKpis, setOpsKpis] = useState<OperationsKPIData | null>(null);
  const [opsKpisError, setOpsKpisError] = useState<string | null>(null);

  const [charts, setCharts] = useState<{
    transaction_trend: ChartItem[];
    commission_trend: ChartItem[];
    wallet_trend: ChartItem[];
    settlement_trend: ChartItem[];
  }>({
    transaction_trend: [],
    commission_trend: [],
    wallet_trend: [],
    settlement_trend: []
  });
  const [chartsError, setChartsError] = useState<string | null>(null);

  const [liveFeed, setLiveFeed] = useState<LiveFeedItem[]>([]);
  const [liveFeedError, setLiveFeedError] = useState<string | null>(null);

  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [alertsError, setAlertsError] = useState<string | null>(null);

  const [activities, setActivities] = useState<ActivityItem[]>([]);
  const [notifications, setNotifications] = useState<any[]>([]);
  const [systemHealth, setSystemHealth] = useState<SystemHealthService[]>([]);

  // Active Chart Tab & Timeframe
  const [chartTab, setChartTab] = useState<number>(0);
  const [timeframe, setTimeframe] = useState<string>("7D");
  const [navigatingRoute, setNavigatingRoute] = useState<string | null>(null);

  // IST today YYYY-MM-DD helper for consistent report filtering
  const todayIstYmd = useMemo(() => {
    try {
      return new Intl.DateTimeFormat("en-CA", {
        timeZone: "Asia/Kolkata",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
      }).format(new Date());
    } catch {
      return new Date().toISOString().slice(0, 10);
    }
  }, []);

  const buildTodayReportUrl = useCallback(
    (basePath: string, extraParams?: Record<string, string>) => {
      const params = new URLSearchParams({
        preset: "TODAY",
        from_date: todayIstYmd,
        to_date: todayIstYmd,
        ...(extraParams || {}),
      });
      return `${basePath}?${params.toString()}`;
    },
    [todayIstYmd]
  );

  const handleNavigate = useCallback(
    (route: string, options?: { requiresApproval?: boolean; label?: string }) => {
      if (options?.requiresApproval && !isApproved) {
        setDashboardLockedModal({ label: options.label || "Service" });
        return;
      }
      if (navigatingRoute === route) return;
      setNavigatingRoute(route);
      router.push(route);
    },
    [isApproved, navigatingRoute, router]
  );

  const handleCardKeyDown = useCallback(
    (e: React.KeyboardEvent, route: string, options?: { requiresApproval?: boolean; label?: string }) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        handleNavigate(route, options);
      }
    },
    [handleNavigate]
  );

  // Concurrency guard ref
  const isFetchingDataRef = useRef<boolean>(false);

  // Authoritative Dashboard Data Fetcher
  const fetchDashboardData = useCallback(async () => {
    // Fail-closed guard: Do not fetch dashboard data if domain or company is invalid
    if (brandingStatus === "DOMAIN_ERROR" || brandingStatus === "COMPANY_ERROR") {
      return;
    }

    if (isFetchingDataRef.current) return;
    isFetchingDataRef.current = true;
    setLoading(true);

    try {
      let authHeader: Record<string, string> = {};
      if (typeof window !== "undefined") {
        const cookies = document.cookie ? document.cookie.split("; ") : [];
        const tokenCookie = cookies.find(
          (row) =>
            row.startsWith("p2p_access_token=") ||
            row.startsWith("pay2pay_access_token=") ||
            row.startsWith("pay2pay_auth_token=") ||
            row.startsWith("p2p_retailer_token=") ||
            row.startsWith("access_token=") ||
            row.startsWith("token=")
        );
        const token =
          (tokenCookie ? tokenCookie.split("=").slice(1).join("=") : null) ||
          localStorage.getItem("p2p_retailer_token") ||
          localStorage.getItem("p2p_access_token") ||
          localStorage.getItem("access_token") ||
          localStorage.getItem("pay2pay_access_token") ||
          localStorage.getItem("pay2pay_auth_token") ||
          localStorage.getItem("retailer_token") ||
          localStorage.getItem("token") ||
          "";
        if (token && token.trim().length > 10) {
          authHeader = { Authorization: `Bearer ${token.trim()}` };
        }
      }

      const fetchAuth = async (url: string) => {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 12000);
        try {
          const res = await fetch(url, {
            credentials: "include",
            headers: { ...authHeader },
            signal: controller.signal
          });
          clearTimeout(timeoutId);
          return res;
        } catch (e) {
          clearTimeout(timeoutId);
          throw e;
        }
      };

      const baseUrl = `${getApiBaseUrl()}/payout/dashboard/retailer`;
      const qPrefix = "?user_type_ref_id=2";
      const qAnd = "&user_type_ref_id=2";
      const notifParams = new URLSearchParams({ limit: "15" });

      const [finRes, opsRes, chRes, feedRes, altRes, actRes, sysRes, notifRes] = await Promise.allSettled([
        fetchAuth(`${baseUrl}/financial-kpis${qPrefix}`),
        fetchAuth(`${baseUrl}/operations-kpis${qPrefix}`),
        fetchAuth(`${baseUrl}/charts?timeframe=${timeframe}${qAnd}`),
        fetchAuth(`${baseUrl}/live-feed${qPrefix}`),
        fetchAuth(`${baseUrl}/business-alerts${qPrefix}`),
        fetchAuth(`${baseUrl}/recent-activity${qPrefix}`),
        fetchAuth(`${baseUrl}/system-health`),
        fetchAuth(`/api/v1/notifications/recent?${notifParams.toString()}`)
      ]);

      // 1. Financial KPIs
      if (finRes.status === "fulfilled" && finRes.value.ok) {
        setFinKpis(await finRes.value.json());
        setFinKpisError(null);
      } else {
        setFinKpisError("Failed to load financial KPI metrics.");
      }

      // 2. Operations KPIs
      if (opsRes.status === "fulfilled" && opsRes.value.ok) {
        setOpsKpis(await opsRes.value.json());
        setOpsKpisError(null);
      } else {
        setOpsKpisError("Failed to load operations metrics.");
      }

      // 3. Charts
      if (chRes.status === "fulfilled" && chRes.value.ok) {
        setCharts(await chRes.value.json());
        setChartsError(null);
      } else {
        setChartsError("Failed to load analytics trends.");
      }

      // 4. Live Feed
      if (feedRes.status === "fulfilled" && feedRes.value.ok) {
        const feedJson = await feedRes.value.json();
        setLiveFeed(feedJson.items || []);
        setLiveFeedError(null);
      } else {
        setLiveFeedError("Failed to load transaction ledger records.");
      }

      // 5. Alerts
      if (altRes.status === "fulfilled" && altRes.value.ok) {
        const altJson = await altRes.value.json();
        setAlerts(altJson.alerts || []);
        setAlertsError(null);
      } else {
        setAlertsError("Failed to load business alerts.");
      }

      // 6. Activities
      if (actRes.status === "fulfilled" && actRes.value.ok) {
        setActivities((await actRes.value.json()).activities || []);
      }

      // 7. System Health
      if (sysRes.status === "fulfilled" && sysRes.value.ok) {
        setSystemHealth((await sysRes.value.json()).services || []);
      }

      // 8. Notifications
      if (notifRes.status === "fulfilled" && notifRes.value.ok) {
        const notifJson = await notifRes.value.json();
        const items = Array.isArray(notifJson?.data)
          ? notifJson.data
          : Array.isArray(notifJson)
          ? notifJson
          : Array.isArray(notifJson?.items)
          ? notifJson.items
          : [];
        setNotifications(items);
      }
    } catch (e) {
      console.error("Failed to load retailer dashboard data", e);
    } finally {
      setLoading(false);
      setHasLoaded(true);
      isFetchingDataRef.current = false;
    }
  }, [brandingStatus, timeframe]);

  // Section-Level Individual Retries
  const retryFinancialKpis = async () => {
    setFinKpisError(null);
    try {
      const res = await fetch(`${getApiBaseUrl()}/payout/dashboard/retailer/financial-kpis?user_type_ref_id=2`, {
        credentials: "include"
      });
      if (res.ok) {
        setFinKpis(await res.json());
      } else {
        setFinKpisError("Failed to load financial KPI metrics.");
      }
    } catch {
      setFinKpisError("Failed to load financial KPI metrics.");
    }
  };

  const retryOperationsKpis = async () => {
    setOpsKpisError(null);
    try {
      const res = await fetch(`${getApiBaseUrl()}/payout/dashboard/retailer/operations-kpis?user_type_ref_id=2`, {
        credentials: "include"
      });
      if (res.ok) {
        setOpsKpis(await res.json());
      } else {
        setOpsKpisError("Failed to load operations metrics.");
      }
    } catch {
      setOpsKpisError("Failed to load operations metrics.");
    }
  };

  const retryLiveFeed = async () => {
    setLiveFeedError(null);
    try {
      const res = await fetch(`${getApiBaseUrl()}/payout/dashboard/retailer/live-feed?user_type_ref_id=2`, {
        credentials: "include"
      });
      if (res.ok) {
        const feedJson = await res.json();
        setLiveFeed(feedJson.items || []);
      } else {
        setLiveFeedError("Failed to load transaction ledger records.");
      }
    } catch {
      setLiveFeedError("Failed to load transaction ledger records.");
    }
  };

  const retryCharts = async () => {
    setChartsError(null);
    try {
      const res = await fetch(`${getApiBaseUrl()}/payout/dashboard/retailer/charts?timeframe=${timeframe}&user_type_ref_id=2`, {
        credentials: "include"
      });
      if (res.ok) {
        setCharts(await res.json());
      } else {
        setChartsError("Failed to load analytics trends.");
      }
    } catch {
      setChartsError("Failed to load analytics trends.");
    }
  };

  const retryAlerts = async () => {
    setAlertsError(null);
    try {
      const res = await fetch(`${getApiBaseUrl()}/payout/dashboard/retailer/business-alerts?user_type_ref_id=2`, {
        credentials: "include"
      });
      if (res.ok) {
        const altJson = await res.json();
        setAlerts(altJson.alerts || []);
      } else {
        setAlertsError("Failed to load business alerts.");
      }
    } catch {
      setAlertsError("Failed to load business alerts.");
    }
  };

  useEffect(() => {
    if (brandingStatus === "RESOLVED") {
      fetchDashboardData();
    }
  }, [brandingStatus, fetchDashboardData]);

  // Synchronize notifications event
  useEffect(() => {
    const handleSync = (e: any) => {
      if (e.detail?.notifications && Array.isArray(e.detail.notifications)) {
        setNotifications(e.detail.notifications);
      }
    };
    window.addEventListener("pay2pay:notifications_synced", handleSync);
    return () => {
      window.removeEventListener("pay2pay:notifications_synced", handleSync);
    };
  }, []);

  // Keyboard Navigation Shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.altKey) {
        if (e.key.toLowerCase() === "s") {
          e.preventDefault();
          router.push("/retailer/dmt");
        } else if (e.key.toLowerCase() === "p") {
          e.preventDefault();
          router.push("/retailer/dmt/reports");
        } else if (e.key.toLowerCase() === "l") {
          e.preventDefault();
          router.push("/retailer/dmt/ledger");
        } else if (e.key.toLowerCase() === "m") {
          e.preventDefault();
          router.push("/retailer/pos/settlement-report");
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [router]);

  const getStatusChip = (st: string) => {
    const u = (st || "SUCCESS").toUpperCase();
    if (u === "SUCCESS" || u === "COMPLETED") {
      return (
        <Chip
          label="SUCCESS"
          size="small"
          sx={{
            bgcolor: "#DCFCE7",
            color: "#166534",
            fontWeight: 700,
            fontSize: "12px",
            height: "24px",
            border: "1px solid #BBF7D0",
          }}
        />
      );
    } else if (u === "PENDING" || u === "PROCESSING" || u === "INITIATED") {
      return (
        <Chip
          label={u}
          size="small"
          sx={{
            bgcolor: "#FFF8DC",
            color: "#B45309",
            fontWeight: 700,
            fontSize: "12px",
            height: "24px",
            border: "1px solid #FDE68A",
          }}
        />
      );
    } else if (u === "FAILED") {
      return (
        <Chip
          label="FAILED"
          size="small"
          sx={{
            bgcolor: "#FEE2E2",
            color: "#991B1B",
            fontWeight: 700,
            fontSize: "12px",
            height: "24px",
            border: "1px solid #FECACA",
          }}
        />
      );
    } else if (u === "REVERSED") {
      return (
        <Chip
          label="REVERSED"
          size="small"
          sx={{
            bgcolor: "#F1F5F9",
            color: "#475569",
            fontWeight: 700,
            fontSize: "12px",
            height: "24px",
            border: "1px solid #E2E8F0",
          }}
        />
      );
    }
    return (
      <Chip
        label={u}
        size="small"
        sx={{
          bgcolor: "#F1F5F9",
          color: "#334155",
          fontWeight: 700,
          fontSize: "12px",
          height: "24px",
        }}
      />
    );
  };

  const retailerName =
    headerWallet?.retailer_name ||
    headerWallet?.owner_name ||
    outlet.ownerName ||
    outlet.name ||
    user?.full_name ||
    "Retailer Partner";

  const retailerCode =
    headerWallet?.retailer_code ||
    outlet.code ||
    user?.email?.split("@")[0] ||
    "RET-10928";

  const accountType =
    headerWallet?.retailer_info?.role_title || "Enterprise Retailer";

  const currentDate = new Date().toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric"
  });

  const totTxns = opsKpis
    ? (opsKpis.successful_transactions + opsKpis.pending_transactions + opsKpis.processing_transactions + opsKpis.failed_transactions + opsKpis.reversed_transactions)
    : 0;

  // -------------------------------------------------------------------------
  // MANDATORY FAILURE STATE A: DOMAIN RESOLUTION FAILURE (FAIL CLOSED)
  // -------------------------------------------------------------------------
  if (brandingStatus === "DOMAIN_ERROR") {
    return (
      <Box
        sx={{
          minHeight: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: "#F8FAFC",
          p: 3,
        }}
      >
        <Paper
          elevation={0}
          sx={{
            maxWidth: 520,
            width: "100%",
            p: 4,
            borderRadius: "24px",
            border: "1.5px solid #E2E8F0",
            backgroundColor: "#FFFFFF",
            textAlign: "center",
            boxShadow: "0 20px 40px rgba(0,0,0,0.06)",
          }}
        >
          <Box
            sx={{
              width: 64,
              height: 64,
              borderRadius: "50%",
              bgcolor: "#FEF2F2",
              border: "2px solid #FECACA",
              color: "#DC2626",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              margin: "0 auto 20px auto",
            }}
          >
            <ShieldIcon sx={{ fontSize: 32 }} />
          </Box>
          <Typography variant="h5" sx={{ fontWeight: 900, color: "#0F172A", mb: 1.5 }}>
            Application Identity Configuration Error
          </Typography>
          <Typography variant="body1" sx={{ color: "#475569", fontSize: "14px", lineHeight: 1.6, mb: 2 }}>
            The hostname <Box component="span" sx={{ fontFamily: "monospace", fontWeight: 800, color: "#0F172A" }}>{brandingError?.domain || (typeof window !== "undefined" ? window.location.hostname : "unknown")}</Box> is not mapped to an authorized company identity.
          </Typography>
          <Typography variant="body2" sx={{ color: "#64748B", fontSize: "12.5px", mb: 3 }}>
            To safeguard security and prevent cross-tenant data exposure, the Retailer Dashboard has failed closed. Please access the platform using your verified enterprise domain.
          </Typography>
          <Box sx={{ p: 1.5, mb: 3, bgcolor: "#F1F5F9", borderRadius: "10px", fontSize: "11px", color: "#64748B", fontFamily: "monospace" }}>
            Correlation ID: {brandingError?.correlationId || "CID-DOM-ERROR"}
          </Box>
          <Stack spacing={1.5}>
            <Button
              variant="contained"
              fullWidth
              onClick={retryBranding}
              startIcon={<RefreshIcon />}
              sx={{
                bgcolor: "#0F172A",
                color: "#FFFFFF",
                py: 1.2,
                borderRadius: "12px",
                fontWeight: 700,
                textTransform: "none",
                "&:hover": { bgcolor: "#1E293B" },
              }}
            >
              Retry Domain Resolution
            </Button>
            <Button
              variant="text"
              fullWidth
              onClick={() => openContactSupportModal("Domain Identity Resolution Help")}
              sx={{ color: "#64748B", fontWeight: 700, textTransform: "none" }}
            >
              Contact Platform Support
            </Button>
          </Stack>
        </Paper>
      </Box>
    );
  }

  // -------------------------------------------------------------------------
  // MANDATORY FAILURE STATE B: COMPANY / TENANT RESOLUTION FAILURE (FAIL CLOSED)
  // -------------------------------------------------------------------------
  if (brandingStatus === "COMPANY_ERROR") {
    return (
      <Box
        sx={{
          minHeight: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: "#F8FAFC",
          p: 3,
        }}
      >
        <Paper
          elevation={0}
          sx={{
            maxWidth: 520,
            width: "100%",
            p: 4,
            borderRadius: "24px",
            border: "1.5px solid #FCD34D",
            backgroundColor: "#FFFFFF",
            textAlign: "center",
            boxShadow: "0 20px 40px rgba(0,0,0,0.06)",
          }}
        >
          <Box
            sx={{
              width: 64,
              height: 64,
              borderRadius: "50%",
              bgcolor: "#FFFBEB",
              border: "2px solid #FDE68A",
              color: "#D97706",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              margin: "0 auto 20px auto",
            }}
          >
            <WarningAmberIcon sx={{ fontSize: 32 }} />
          </Box>
          <Typography variant="h5" sx={{ fontWeight: 900, color: "#0F172A", mb: 1.5 }}>
            Unable to Identify Your Company Account
          </Typography>
          <Typography variant="body1" sx={{ color: "#475569", fontSize: "14px", lineHeight: 1.6, mb: 2 }}>
            Your authenticated session could not be mapped to an authorized company tenant on this domain.
          </Typography>
          <Typography variant="body2" sx={{ color: "#64748B", fontSize: "12.5px", mb: 3 }}>
            Financial data, wallet top-ups, and transaction services have been locked to protect your account. Please retry or contact customer support for tenant reassignment.
          </Typography>
          <Box sx={{ p: 1.5, mb: 3, bgcolor: "#F1F5F9", borderRadius: "10px", fontSize: "11px", color: "#64748B", fontFamily: "monospace" }}>
            Correlation ID: {brandingError?.correlationId || "CID-TENANT-ERROR"}
          </Box>
          <Stack spacing={1.5}>
            <Button
              variant="contained"
              fullWidth
              onClick={retryBranding}
              startIcon={<RefreshIcon />}
              sx={{
                bgcolor: "#D97706",
                color: "#FFFFFF",
                py: 1.2,
                borderRadius: "12px",
                fontWeight: 700,
                textTransform: "none",
                "&:hover": { bgcolor: "#B45309" },
              }}
            >
              Retry Verification
            </Button>
            <Button
              variant="outlined"
              fullWidth
              startIcon={<SupportAgentIcon />}
              onClick={() => openContactSupportModal("Company Tenant Association Assistance")}
              sx={{
                borderColor: "#CBD5E1",
                color: "#0F172A",
                py: 1.2,
                borderRadius: "12px",
                fontWeight: 700,
                textTransform: "none",
                "&:hover": { borderColor: "#94A3B8", bgcolor: "#F8FAFC" },
              }}
            >
              Contact Support
            </Button>
            <Button
              variant="text"
              fullWidth
              startIcon={<LogoutIcon />}
              onClick={logout}
              sx={{ color: "#DC2626", fontWeight: 700, textTransform: "none" }}
            >
              Sign Out & Switch Account
            </Button>
          </Stack>
        </Paper>
      </Box>
    );
  }

  // -------------------------------------------------------------------------
  // MANDATORY FAILURE STATE C: BRANDING CONFIGURATION ERROR (NEUTRAL SCREEN)
  // -------------------------------------------------------------------------
  if (brandingStatus === "BRANDING_ERROR" && !branding) {
    return (
      <Box
        sx={{
          minHeight: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: "#F8FAFC",
          p: 3,
        }}
      >
        <Paper
          elevation={0}
          sx={{
            maxWidth: 480,
            width: "100%",
            p: 4,
            borderRadius: "24px",
            border: "1px solid #E2E8F0",
            backgroundColor: "#FFFFFF",
            textAlign: "center",
            boxShadow: "0 20px 40px rgba(0,0,0,0.06)",
          }}
        >
          <Box
            sx={{
              width: 56,
              height: 56,
              borderRadius: "50%",
              bgcolor: "#F1F5F9",
              color: "#475569",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              margin: "0 auto 16px auto",
            }}
          >
            <WarningIcon sx={{ fontSize: 28 }} />
          </Box>
          <Typography variant="h6" sx={{ fontWeight: 800, color: "#0F172A", mb: 1 }}>
            Branding Configuration Error
          </Typography>
          <Typography variant="body2" sx={{ color: "#64748B", fontSize: "13px", mb: 3 }}>
            Failed to load verified company branding. Please check your network connection and retry.
          </Typography>
          <Button
            variant="contained"
            fullWidth
            onClick={retryBranding}
            startIcon={<RefreshIcon />}
            sx={{
              bgcolor: "#0F172A",
              color: "#FFFFFF",
              borderRadius: "12px",
              py: 1,
              fontWeight: 700,
              textTransform: "none",
            }}
          >
            Retry Configuration
          </Button>
        </Paper>
      </Box>
    );
  }

  return (
    <Box
      sx={{
        backgroundColor: "#FFFFFF",
        color: "#0F172A",
        minHeight: "100vh",
        p: { xs: 2, sm: 2.5, md: 3 },
        fontFamily: "'Inter', 'Source Sans 3', 'IBM Plex Sans', sans-serif"
      }}
    >
      <DashboardAnnouncementModal />

      {/* NETWORK DISCONNECTION WARNING BANNER */}
      {!isOnline && (
        <Paper
          elevation={0}
          sx={{
            p: 1.75,
            mb: 2.5,
            borderRadius: "14px",
            bgcolor: "#FEF2F2",
            border: "1.5px solid #FECACA",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 1.5,
          }}
        >
          <Box sx={{ display: "flex", alignItems: "center", gap: 1.25 }}>
            <WifiOffIcon sx={{ color: "#DC2626", fontSize: 20 }} />
            <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#991B1B" }}>
              Network Disconnected: You are currently offline. Real-time ledger synchronization is paused.
            </Typography>
          </Box>
          <Button
            size="small"
            onClick={fetchDashboardData}
            variant="outlined"
            sx={{
              borderColor: "#DC2626",
              color: "#991B1B",
              fontSize: "11.5px",
              fontWeight: 700,
              textTransform: "none",
              borderRadius: "8px",
            }}
          >
            Retry Connection
          </Button>
        </Paper>
      )}

      {/* SECTION A: COMPACT HEADER & RETAILER INFORMATION */}
      <Paper
        elevation={0}
        sx={{
          p: { xs: 2, md: 2.25 },
          mb: 3,
          borderRadius: "18px",
          backgroundColor: "#FFFFFF",
          border: "1px solid #E2E8F0",
          display: "flex",
          flexDirection: { xs: "column", sm: "row" },
          justifyContent: "space-between",
          alignItems: { xs: "flex-start", sm: "center" },
          gap: 1.5,
          boxShadow: "0 2px 8px rgba(0,0,0,0.02)",
        }}
      >
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap" }}>
          <Typography
            variant="h1"
            sx={{
              fontWeight: 800,
              color: "#0F172A",
              fontSize: { xs: "20px", sm: "22px", md: "24px" },
              letterSpacing: "-0.5px"
            }}
          >
            Retailer Dashboard
          </Typography>
          <Box sx={{ width: "1px", height: 20, bgcolor: "#E2E8F0", display: { xs: "none", sm: "block" } }} />
          <Typography variant="body1" sx={{ fontWeight: 700, color: "#1E293B", fontSize: "14px" }}>
            {retailerName}
          </Typography>
          <Chip
            label={retailerCode}
            size="small"
            sx={{
              backgroundColor: brandLight,
              color: brandPrimary,
              fontWeight: 700,
              fontSize: "12px",
              height: 24,
              border: `1px solid ${brandPrimary}33`,
            }}
          />
          <Chip
            label={accountType}
            size="small"
            sx={{
              backgroundColor: "#FFF8DC",
              color: "#B45309",
              fontWeight: 700,
              fontSize: "12px",
              height: 24,
              border: "1px solid #FDE68A",
              display: { xs: "none", md: "inline-flex" }
            }}
          />
          <Typography variant="body2" sx={{ color: "#475569", fontSize: "13px", fontWeight: 500, display: { xs: "none", md: "inline" } }}>
            {currentDate}
          </Typography>
        </Box>

        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
          <Chip
            icon={<Box sx={{ width: 7, height: 7, borderRadius: "50%", bgcolor: "#16A34A", ml: 1 }} />}
            label="Live"
            size="small"
            sx={{
              fontWeight: 700,
              fontSize: "12px",
              height: 26,
              color: "#166534",
              bgcolor: "#DCFCE7",
              border: "1px solid #BBF7D0",
            }}
          />
          <Tooltip title={hasLoaded ? "Refresh Dashboard Data" : "Click to Load Dashboard Data"}>
            <IconButton
              onClick={fetchDashboardData}
              disabled={loading}
              size="small"
              sx={{
                color: "#475569",
                backgroundColor: "#F8FAFC",
                border: "1px solid #E2E8F0",
                width: 36,
                height: 36,
                borderRadius: "10px",
                "&:hover": { backgroundColor: brandLight, color: brandPrimary, borderColor: `${brandPrimary}66` }
              }}
            >
              <RefreshIcon sx={{ fontSize: 18, animation: loading ? "spin 1s linear infinite" : "none" }} />
            </IconButton>
          </Tooltip>
          <NotificationCenter />
        </Box>
      </Paper>

      {/* PAYIN TIMEOUT NOTIFICATION BANNER */}
      {payinTimeoutTid && (
        <Paper
          elevation={0}
          sx={{
            p: 2,
            mb: 2.5,
            borderRadius: "14px",
            bgcolor: "#FFFBEB",
            border: "1px solid #FCD34D",
            display: "flex",
            alignItems: { xs: "flex-start", sm: "center" },
            justifyContent: "space-between",
            flexDirection: { xs: "column", sm: "row" },
            gap: 1.5,
            boxShadow: "0 2px 8px rgba(245, 158, 11, 0.08)"
          }}
        >
          <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
            <Box
              sx={{
                width: 36,
                height: 36,
                minWidth: 36,
                minHeight: 36,
                borderRadius: "10px",
                bgcolor: "#FEF3C7",
                color: "#D97706",
                display: "flex",
                alignItems: "center",
                justifyContent: "center"
              }}
            >
              <WarningIcon sx={{ fontSize: 20 }} />
            </Box>
            <Box>
              <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#92400E" }}>
                Payment verification timed out. Transaction ID:{" "}
                <Box component="span" sx={{ fontFamily: "monospace", fontWeight: 800, color: "#78350F" }}>
                  {payinTimeoutTid}
                </Box>
                . Please check Transaction History for the latest status.
              </Typography>
              <Typography sx={{ fontSize: "11.5px", color: "#B45309", mt: 0.3 }}>
                Your transaction remains pending in backend. If funds were debited, your wallet will be credited automatically once confirmed by the bank.
              </Typography>
            </Box>
          </Box>

          <Stack direction="row" spacing={1} sx={{ alignSelf: { xs: "flex-end", sm: "center" }, flexShrink: 0 }}>
            <Button
              variant="outlined"
              size="small"
              onClick={() => router.push("/retailer/transactions")}
              sx={{
                borderColor: "#D97706",
                color: "#92400E",
                fontSize: "12px",
                fontWeight: 700,
                textTransform: "none",
                "&:hover": { borderColor: "#B45309", bgcolor: "#FEF3C7" }
              }}
            >
              View Transactions
            </Button>
            <IconButton
              size="small"
              onClick={handleDismissTimeoutAlert}
              sx={{ color: "#92400E", "&:hover": { bgcolor: "#FEF3C7" } }}
              aria-label="Dismiss notification"
            >
              <CloseIcon sx={{ fontSize: 18 }} />
            </IconButton>
          </Stack>
        </Paper>
      )}

      {/* SECTION B: FINANCIAL SUMMARY (PAYIN TODAY, PAYOUT TODAY, COMMISSION & GST) */}
      <Grid container spacing={2.5} sx={{ mb: 3, alignItems: "stretch" }}>
        {/* 1. PAYIN TODAY */}
        <Grid size={{ xs: 12, md: 6, lg: 4.5 }} sx={{ display: "flex" }}>
          <Paper
            elevation={0}
            role="link"
            tabIndex={0}
            aria-label="View PayIn transactions for today"
            onClick={() => handleNavigate(buildTodayReportUrl("/retailer/reports/payin-transactions", { type: "PAYIN" }), { label: "PayIn Transactions" })}
            onKeyDown={(e) => handleCardKeyDown(e, buildTodayReportUrl("/retailer/reports/payin-transactions", { type: "PAYIN" }), { label: "PayIn Transactions" })}
            sx={{
              p: { xs: 2.2, sm: 2.5 },
              borderRadius: "20px",
              backgroundColor: "#FFFFFF",
              border: "1px solid #E2E8F0",
              boxShadow: "0 2px 10px rgba(0,0,0,0.02)",
              position: "relative",
              overflow: "hidden",
              width: "100%",
              height: "100%",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              cursor: "pointer",
              transition: "all 0.2s ease",
              "&:hover": { borderColor: "#059669", boxShadow: "0 8px 24px rgba(5,150,105,0.12)", transform: "translateY(-2px)" },
              "&:focus-visible": { outline: "2px solid #059669", outlineOffset: 2 },
            }}
          >
            <Box sx={{ position: "relative", zIndex: 1 }}>
              {/* Header Row */}
              <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", mb: 1.5 }}>
                <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                  <Box
                    sx={{
                      width: 44,
                      height: 44,
                      borderRadius: "14px",
                      bgcolor: "#ECFDF5",
                      color: "#059669",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      boxShadow: "0 2px 6px rgba(5, 150, 105, 0.12)",
                    }}
                  >
                    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <rect x="2" y="5" width="20" height="14" rx="3" />
                      <line x1="2" y1="10" x2="22" y2="10" />
                      <path d="M10 16l-3-3 3-3" />
                      <path d="M7 13h7" />
                    </svg>
                  </Box>
                  <Box>
                    <Typography sx={{ fontWeight: 800, color: "#0F172A", fontSize: "17px", letterSpacing: "-0.2px" }}>
                      PayIn Today
                    </Typography>
                    <Typography sx={{ color: "#64748B", fontSize: "12px", fontWeight: 500 }}>
                      Total Collection Amount
                    </Typography>
                  </Box>
                </Box>
                <Box sx={{ display: "flex", alignItems: "center", gap: 0.75 }}>
                  <Chip
                    label="PayIn"
                    size="small"
                    sx={{
                      bgcolor: "#DCFCE7",
                      color: "#15803D",
                      fontWeight: 800,
                      fontSize: "12px",
                      height: 24,
                      borderRadius: "9999px",
                      border: "1px solid #BBF7D0",
                    }}
                  />
                  <ArrowForwardIcon sx={{ fontSize: 16, color: "#059669" }} />
                </Box>
              </Box>

              {/* Main Big Amount */}
              {loading && !hasLoaded ? (
                <Skeleton variant="text" width={200} height={56} sx={{ my: 1.5 }} />
              ) : (
                <Typography
                  sx={{
                    fontWeight: 900,
                    color: "#059669",
                    fontSize: { xs: "28px", sm: "32px", md: "34px" },
                    lineHeight: 1.1,
                    letterSpacing: "-0.8px",
                    my: 1.8,
                  }}
                >
                  ₹{formatAmount(finKpis?.payin_today?.amount ?? finKpis?.total_payin_today ?? 0)}
                </Typography>
              )}
            </Box>

            {/* Footer Bar: Total GST */}
            <Box
              role="link"
              tabIndex={0}
              aria-label="View GST report for today"
              onClick={(e) => {
                e.stopPropagation();
                handleNavigate(buildTodayReportUrl("/retailer/reports/gst", { service: "PAYIN" }), { label: "GST Report" });
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.stopPropagation();
                  handleCardKeyDown(e, buildTodayReportUrl("/retailer/reports/gst", { service: "PAYIN" }), { label: "GST Report" });
                }
              }}
              sx={{
                position: "relative",
                zIndex: 2,
                pt: 1.5,
                mt: 1,
                borderTop: "1px solid #F1F5F9",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                cursor: "pointer",
                borderRadius: "8px",
                px: 0.5,
                "&:hover": { bgcolor: "rgba(5,150,105,0.06)" },
              }}
            >
              <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                <Box
                  sx={{
                    width: 24,
                    height: 24,
                    borderRadius: "6px",
                    bgcolor: "#DCFCE7",
                    color: "#059669",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <PercentIcon sx={{ fontSize: 14 }} />
                </Box>
                <Typography sx={{ color: "#475569", fontSize: "13px", fontWeight: 600 }}>
                  Total GST
                </Typography>
              </Box>
              <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
                <Typography sx={{ color: "#0F172A", fontSize: "14px", fontWeight: 800 }}>
                  ₹{formatAmount(finKpis?.payin_today?.gst ?? finKpis?.total_payin_gst_today ?? 0)}
                </Typography>
                <ArrowForwardIcon sx={{ fontSize: 13, color: "#64748B" }} />
              </Box>
            </Box>

            {/* Green Decorative Swoosh */}
            <DualCurveSwoosh primaryColor="#059669" secondaryColor="#34D399" />
          </Paper>
        </Grid>

        {/* 2. PAYOUT TODAY */}
        <Grid size={{ xs: 12, md: 6, lg: 4.5 }} sx={{ display: "flex" }}>
          <Paper
            elevation={0}
            role="link"
            tabIndex={0}
            aria-label="View PayOut transactions for today"
            onClick={() => handleNavigate(buildTodayReportUrl("/retailer/reports/payout-transactions", { type: "PAYOUT" }), { label: "PayOut Transactions" })}
            onKeyDown={(e) => handleCardKeyDown(e, buildTodayReportUrl("/retailer/reports/payout-transactions", { type: "PAYOUT" }), { label: "PayOut Transactions" })}
            sx={{
              p: { xs: 2.2, sm: 2.5 },
              borderRadius: "20px",
              backgroundColor: "#FFFFFF",
              border: "1px solid #E2E8F0",
              boxShadow: "0 2px 10px rgba(0,0,0,0.02)",
              position: "relative",
              overflow: "hidden",
              width: "100%",
              height: "100%",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              cursor: "pointer",
              transition: "all 0.2s ease",
              "&:hover": { borderColor: "#0284C7", boxShadow: "0 8px 24px rgba(2,132,199,0.12)", transform: "translateY(-2px)" },
              "&:focus-visible": { outline: "2px solid #0284C7", outlineOffset: 2 },
            }}
          >
            <Box sx={{ position: "relative", zIndex: 1 }}>
              {/* Header Row */}
              <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", mb: 1.5 }}>
                <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                  <Box
                    sx={{
                      width: 44,
                      height: 44,
                      borderRadius: "14px",
                      bgcolor: "#F0F9FF",
                      color: "#0284C7",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      boxShadow: "0 2px 6px rgba(2, 132, 199, 0.12)",
                    }}
                  >
                    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <rect x="2" y="5" width="20" height="14" rx="3" />
                      <line x1="2" y1="10" x2="22" y2="10" />
                      <path d="M14 16l3-3-3-3" />
                      <path d="M17 13H10" />
                    </svg>
                  </Box>
                  <Box>
                    <Typography sx={{ fontWeight: 800, color: "#0F172A", fontSize: "17px", letterSpacing: "-0.2px" }}>
                      PayOut Today
                    </Typography>
                    <Typography sx={{ color: "#64748B", fontSize: "12px", fontWeight: 500 }}>
                      Total Payout Amount
                    </Typography>
                  </Box>
                </Box>
                <Box sx={{ display: "flex", alignItems: "center", gap: 0.75 }}>
                  <Chip
                    label="PayOut"
                    size="small"
                    sx={{
                      bgcolor: "#E0F2FE",
                      color: "#0369A1",
                      fontWeight: 800,
                      fontSize: "12px",
                      height: 24,
                      borderRadius: "9999px",
                      border: "1px solid #BAE6FD",
                    }}
                  />
                  <ArrowForwardIcon sx={{ fontSize: 16, color: "#0284C7" }} />
                </Box>
              </Box>

              {/* Main Big Amount */}
              {loading && !hasLoaded ? (
                <Skeleton variant="text" width={200} height={56} sx={{ my: 1.5 }} />
              ) : (
                <Typography
                  sx={{
                    fontWeight: 900,
                    color: "#0284C7",
                    fontSize: { xs: "28px", sm: "32px", md: "34px" },
                    lineHeight: 1.1,
                    letterSpacing: "-0.8px",
                    my: 1.8,
                  }}
                >
                  ₹{formatAmount(finKpis?.payout_today?.amount ?? finKpis?.total_payout_today ?? finKpis?.todays_transfer ?? 0)}
                </Typography>
              )}
            </Box>

            {/* Footer Bar: Total Charges */}
            <Box
              role="link"
              tabIndex={0}
              aria-label="View payout charges and transaction report for today"
              onClick={(e) => {
                e.stopPropagation();
                handleNavigate(buildTodayReportUrl("/retailer/reports/transactions", { type: "PAYOUT", view: "charges" }), { label: "Charges Report" });
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.stopPropagation();
                  handleCardKeyDown(e, buildTodayReportUrl("/retailer/reports/transactions", { type: "PAYOUT", view: "charges" }), { label: "Charges Report" });
                }
              }}
              sx={{
                position: "relative",
                zIndex: 2,
                pt: 1.5,
                mt: 1,
                borderTop: "1px solid #F1F5F9",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                cursor: "pointer",
                borderRadius: "8px",
                px: 0.5,
                "&:hover": { bgcolor: "rgba(2,132,199,0.06)" },
              }}
            >
              <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                <Box
                  sx={{
                    width: 24,
                    height: 24,
                    borderRadius: "6px",
                    bgcolor: "#E0F2FE",
                    color: "#0284C7",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                    <ellipse cx="12" cy="5" rx="9" ry="3" />
                    <path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" />
                    <path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" />
                  </svg>
                </Box>
                <Typography sx={{ color: "#475569", fontSize: "13px", fontWeight: 600 }}>
                  Total Charges
                </Typography>
              </Box>
              <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
                <Typography sx={{ color: "#0F172A", fontSize: "14px", fontWeight: 800 }}>
                  ₹{formatAmount(finKpis?.payout_today?.charges ?? finKpis?.total_payout_charges_today ?? 0)}
                </Typography>
                <ArrowForwardIcon sx={{ fontSize: 13, color: "#64748B" }} />
              </Box>
            </Box>

            {/* Blue Decorative Swoosh */}
            <DualCurveSwoosh primaryColor="#0284C7" secondaryColor="#38BDF8" />
          </Paper>
        </Grid>

        {/* 3. STACKED COMMISSION TODAY & GST TODAY */}
        <Grid size={{ xs: 12, lg: 3 }} sx={{ display: "flex" }}>
          <Stack spacing={2} sx={{ width: "100%", height: "100%", justifyContent: "space-between" }}>
            {/* Commission Today */}
            <Paper
              elevation={0}
              role="link"
              tabIndex={0}
              aria-label="View commission report for today"
              onClick={() => handleNavigate(buildTodayReportUrl("/retailer/commission"), { label: "Commission Report" })}
              onKeyDown={(e) => handleCardKeyDown(e, buildTodayReportUrl("/retailer/commission"), { label: "Commission Report" })}
              sx={{
                p: { xs: 2, sm: 2.2 },
                borderRadius: "18px",
                backgroundColor: "#FFFFFF",
                border: "1px solid #E2E8F0",
                boxShadow: "0 2px 10px rgba(0,0,0,0.02)",
                flex: 1,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 2,
                cursor: "pointer",
                transition: "all 0.2s ease",
                "&:hover": { borderColor: "#F59E0B", boxShadow: "0 4px 16px rgba(245,158,11,0.12)", transform: "translateY(-2px)" },
                "&:focus-visible": { outline: "2px solid #F59E0B", outlineOffset: 2 },
              }}
            >
              <Box sx={{ display: "flex", alignItems: "center", gap: 2, minWidth: 0 }}>
                <Box
                  sx={{
                    width: 46,
                    height: 46,
                    borderRadius: "14px",
                    bgcolor: "#FEF3C7",
                    color: "#D97706",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    flexShrink: 0,
                  }}
                >
                  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <circle cx="8" cy="8" r="6" />
                    <path d="M18 9h1a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2h-1" />
                    <path d="M12 18h6a2 2 0 0 0 2-2v-1" />
                    <path d="M4 14v2a2 2 0 0 0 2 2h4" />
                  </svg>
                </Box>
                <Box sx={{ minWidth: 0 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "13px", fontWeight: 700 }}>
                    Commission Today
                  </Typography>
                  {loading && !hasLoaded ? (
                    <Skeleton variant="text" width={110} height={36} />
                  ) : (
                    <Typography sx={{ fontWeight: 900, color: "#0F172A", fontSize: { xs: "20px", sm: "22px" }, letterSpacing: "-0.4px", lineHeight: 1.2, mt: 0.2 }}>
                      ₹{formatAmount(finKpis?.commission_today ?? finKpis?.todays_commission ?? 0)}
                    </Typography>
                  )}
                </Box>
              </Box>
              <ArrowForwardIcon sx={{ fontSize: 16, color: "#D97706", flexShrink: 0 }} />
            </Paper>

            {/* GST Today */}
            <Paper
              elevation={0}
              role="link"
              tabIndex={0}
              aria-label="View GST report for today"
              onClick={() => handleNavigate(buildTodayReportUrl("/retailer/reports/gst"), { label: "GST Report" })}
              onKeyDown={(e) => handleCardKeyDown(e, buildTodayReportUrl("/retailer/reports/gst"), { label: "GST Report" })}
              sx={{
                p: { xs: 2, sm: 2.2 },
                borderRadius: "18px",
                backgroundColor: "#FFFFFF",
                border: "1px solid #E2E8F0",
                boxShadow: "0 2px 10px rgba(0,0,0,0.02)",
                flex: 1,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 2,
                cursor: "pointer",
                transition: "all 0.2s ease",
                "&:hover": { borderColor: "#8B5CF6", boxShadow: "0 4px 16px rgba(139,92,246,0.12)", transform: "translateY(-2px)" },
                "&:focus-visible": { outline: "2px solid #8B5CF6", outlineOffset: 2 },
              }}
            >
              <Box sx={{ display: "flex", alignItems: "center", gap: 2, minWidth: 0 }}>
                <Box
                  sx={{
                    width: 46,
                    height: 46,
                    borderRadius: "14px",
                    bgcolor: "#EDE9FE",
                    color: "#7C3AED",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    flexShrink: 0,
                  }}
                >
                  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <polyline points="14 2 14 8 20 8" />
                    <line x1="16" y1="13" x2="8" y2="13" />
                    <line x1="16" y1="17" x2="8" y2="17" />
                    <polyline points="10 9 9 9 8 9" />
                  </svg>
                </Box>
                <Box sx={{ minWidth: 0 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "13px", fontWeight: 700 }}>
                    GST Today
                  </Typography>
                  {loading && !hasLoaded ? (
                    <Skeleton variant="text" width={110} height={36} />
                  ) : (
                    <Typography sx={{ fontWeight: 900, color: "#0F172A", fontSize: { xs: "20px", sm: "22px" }, letterSpacing: "-0.4px", lineHeight: 1.2, mt: 0.2 }}>
                      ₹{formatAmount(finKpis?.gst_today ?? finKpis?.todays_gst ?? 0)}
                    </Typography>
                  )}
                </Box>
              </Box>
              <ArrowForwardIcon sx={{ fontSize: 16, color: "#7C3AED", flexShrink: 0 }} />
            </Paper>
          </Stack>
        </Grid>
      </Grid>

      {/* SECTION C: QUICK ACTIONS & WALLET MANAGEMENT */}
      <Grid container spacing={2.5} sx={{ mb: 3, alignItems: "stretch" }}>
        {/* QUICK ACTIONS (6 SERVICE SHORTCUTS) */}
        <Grid size={{ xs: 12, lg: 8 }} sx={{ display: "flex" }}>
          <Paper
            elevation={0}
            sx={{
              p: { xs: 2.2, sm: 2.5 },
              borderRadius: "20px",
              backgroundColor: "#FFFFFF",
              border: "1px solid #E2E8F0",
              boxShadow: "0 2px 10px rgba(0,0,0,0.02)",
              width: "100%",
              height: "100%",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
            }}
          >
            <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 2 }}>
              <Box>
                <Typography sx={{ fontWeight: 800, color: "#0F172A", fontSize: { xs: "18px", sm: "20px" }, letterSpacing: "-0.3px" }}>
                  Quick Actions
                </Typography>
                <Typography sx={{ color: "#475569", fontSize: "13px", mt: 0.25 }}>
                  Instant access to high-velocity financial services
                </Typography>
              </Box>
              <Chip
                label="6 Services Active"
                size="small"
                sx={{
                  bgcolor: "#FFF8DC",
                  color: "#B45309",
                  fontWeight: 700,
                  fontSize: "12px",
                  border: "1px solid #FDE68A",
                  height: 24,
                }}
              />
            </Box>

            <Grid container spacing={1.5} sx={{ flexGrow: 1 }}>
              {QUICK_SERVICES.map((s) => (
                <Grid size={{ xs: 6, sm: 4 }} key={s.id} sx={{ display: "flex" }}>
                  <Box
                    role="link"
                    tabIndex={0}
                    aria-label={`Open ${s.title} - ${s.subtitle}`}
                    onClick={() => handleNavigate(s.route, { requiresApproval: s.requiresApproval, label: s.title })}
                    onKeyDown={(e) => handleCardKeyDown(e, s.route, { requiresApproval: s.requiresApproval, label: s.title })}
                    sx={{
                      width: "100%",
                      p: { xs: 1.75, sm: 2 },
                      borderRadius: "16px",
                      backgroundColor: "#FFFFFF",
                      border: "1px solid #E2E8F0",
                      cursor: "pointer",
                      opacity: navigatingRoute === s.route ? 0.7 : 1,
                      transition: "all 0.2s cubic-bezier(0.4, 0, 0.2, 1)",
                      display: "flex",
                      flexDirection: "column",
                      justifyContent: "space-between",
                      minHeight: { xs: 104, sm: 112 },
                      "&:hover": {
                        borderColor: brandSecondary,
                        transform: "translateY(-3px)",
                        boxShadow: `0 8px 20px ${brandPrimary}15`,
                        backgroundColor: "#FAF8F9",
                      },
                      "&:focus-visible": { outline: `2px solid ${brandPrimary}`, outlineOffset: 2 },
                    }}
                  >
                    <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <Box
                        sx={{
                          width: 40,
                          height: 40,
                          borderRadius: "12px",
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                          backgroundColor: `${brandPrimary}15`,
                          color: brandPrimary,
                        }}
                      >
                        {s.icon}
                      </Box>
                      <ArrowForwardIcon sx={{ fontSize: 18, color: "#64748B" }} />
                    </Box>
                    <Box sx={{ mt: 1 }}>
                      <Typography sx={{ fontWeight: 800, color: "#0F172A", fontSize: "15px" }}>
                        {s.title}
                      </Typography>
                      <Typography sx={{ color: "#475569", fontSize: "13px", mt: 0.2, fontWeight: 500, lineHeight: 1.35 }}>
                        {s.subtitle}
                      </Typography>
                    </Box>
                  </Box>
                </Grid>
              ))}
            </Grid>
          </Paper>
        </Grid>

        {/* WALLET ACTIONS CARD */}
        <Grid size={{ xs: 12, lg: 4 }} sx={{ display: "flex" }}>
          <Paper
            elevation={0}
            role="link"
            tabIndex={0}
            aria-label="Open wallet overview"
            onClick={() => handleNavigate("/retailer/wallet", { label: "Wallet Overview" })}
            onKeyDown={(e) => handleCardKeyDown(e, "/retailer/wallet", { label: "Wallet Overview" })}
            sx={{
              p: { xs: 2.5, sm: 3 },
              borderRadius: "20px",
              background: `linear-gradient(135deg, ${brandLight} 0%, ${brandPrimary}18 55%, ${brandSecondary}22 100%)`,
              border: `1px solid ${brandPrimary}35`,
              boxShadow: `0 2px 10px ${brandPrimary}12`,
              width: "100%",
              height: "100%",
              position: "relative",
              overflow: "hidden",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              cursor: "pointer",
              transition: "all 0.2s ease",
              "&:hover": { borderColor: brandPrimary, boxShadow: `0 8px 24px ${brandPrimary}22`, transform: "translateY(-2px)" },
              "&:focus-visible": { outline: `2px solid ${brandPrimary}`, outlineOffset: 2 },
            }}
          >
            {/* Top row with Wallet Graphic & Available Balance */}
            <Box sx={{ position: "relative", zIndex: 1 }}>
              <Box sx={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 1.5, mb: 1.5 }}>
                <Box sx={{ display: "flex", alignItems: "center", gap: 2 }}>
                  <Box
                    sx={{
                      width: 52,
                      height: 38,
                      borderRadius: "10px",
                      bgcolor: brandPrimary,
                      color: "#FFFFFF",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      boxShadow: `0 4px 12px ${brandPrimary}40`,
                      position: "relative",
                      overflow: "hidden",
                      flexShrink: 0,
                    }}
                  >
                    <Box sx={{ position: "absolute", top: 4, left: 6, width: 8, height: 6, bgcolor: brandSecondary, borderRadius: "2px" }} />
                    <Box sx={{ position: "absolute", right: 6, width: 14, height: 10, bgcolor: `${brandSecondary}CC`, borderRadius: "3px", border: "1.5px solid #FFFFFF" }} />
                  </Box>
                  <Box>
                    <Typography sx={{ color: "#475569", fontSize: "12px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.4px" }}>
                      Available Balance
                    </Typography>
                    <Typography sx={{ color: "#0F172A", fontSize: "24px", fontWeight: 900, letterSpacing: "-0.5px", lineHeight: 1.15 }}>
                      ₹{formatAmount(headerWallet?.available_balance ?? headerWallet?.wallet_balance ?? finKpis?.wallet_balance ?? wallet?.availableBalance ?? 0)}
                    </Typography>
                  </Box>
                </Box>
                <ArrowForwardIcon sx={{ fontSize: 18, color: brandPrimary, flexShrink: 0 }} />
              </Box>
              <Typography sx={{ color: "#334155", fontSize: "13px", fontWeight: 600, lineHeight: 1.4 }}>
                Manage your wallet, view credit/debit history and download statements.
              </Typography>
            </Box>

            {/* Bottom Actions Row */}
            <Box sx={{ position: "relative", zIndex: 2, mt: { xs: 2, sm: 2.5 } }}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={1} useFlexGap sx={{ flexWrap: "wrap" }}>
                <Button
                  variant="contained"
                  size="small"
                  startIcon={<ReceiptLongIcon sx={{ fontSize: 16 }} />}
                  onClick={(e) => {
                    e.stopPropagation();
                    handleNavigate("/retailer/wallet-ledger", { label: "Wallet Ledger" });
                  }}
                  sx={{
                    py: 0.9,
                    px: 2,
                    fontSize: "12px",
                    fontWeight: 800,
                    borderRadius: "9999px",
                    backgroundColor: brandPrimary,
                    color: "#FFFFFF",
                    boxShadow: `0 4px 14px ${brandPrimary}40`,
                    "&:hover": {
                      backgroundColor: brandSecondary,
                      boxShadow: `0 6px 18px ${brandPrimary}55`,
                    },
                    textTransform: "none",
                  }}
                >
                  Wallet Ledger
                </Button>
                <Button
                  variant="outlined"
                  size="small"
                  startIcon={<HistoryIcon sx={{ fontSize: 16 }} />}
                  onClick={(e) => {
                    e.stopPropagation();
                    handleNavigate("/retailer/transactions", { label: "Wallet History" });
                  }}
                  sx={{
                    py: 0.9,
                    px: 2,
                    fontSize: "12px",
                    fontWeight: 700,
                    borderRadius: "9999px",
                    borderColor: brandPrimary,
                    color: brandPrimary,
                    backgroundColor: "rgba(255, 255, 255, 0.85)",
                    "&:hover": {
                      borderColor: brandSecondary,
                      backgroundColor: brandLight,
                    },
                    textTransform: "none",
                  }}
                >
                  Wallet History
                </Button>
                <Button
                  variant="outlined"
                  size="small"
                  startIcon={<AccountBalanceWalletIcon sx={{ fontSize: 16 }} />}
                  onClick={(e) => {
                    e.stopPropagation();
                    handleNavigate("/retailer/wallet-statement", { label: "Wallet Statements" });
                  }}
                  sx={{
                    py: 0.9,
                    px: 2,
                    fontSize: "12px",
                    fontWeight: 700,
                    borderRadius: "9999px",
                    borderColor: `${brandPrimary}80`,
                    color: brandPrimary,
                    backgroundColor: "rgba(255, 255, 255, 0.85)",
                    "&:hover": {
                      borderColor: brandPrimary,
                      backgroundColor: brandLight,
                    },
                    textTransform: "none",
                  }}
                >
                  Statements
                </Button>
              </Stack>
            </Box>

            {/* Subtle corner wave */}
            <DualCurveSwoosh primaryColor={brandPrimary} secondaryColor={brandSecondary} />
          </Paper>
        </Grid>
      </Grid>

      {/* SECTION D: TODAY'S BUSINESS (4 ESSENTIAL KPI CARDS) */}
      <Box sx={{ mb: 3 }}>
        <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: { xs: "flex-start", sm: "center" }, mb: 2, flexWrap: "wrap", gap: 1 }}>
          <Box>
            <Typography variant="h2" sx={{ fontWeight: 800, color: "#0F172A", fontSize: { xs: "18px", sm: "20px" }, letterSpacing: "-0.3px" }}>
              Today's Business
            </Typography>
            <Typography sx={{ color: "#475569", fontSize: "13px", mt: 0.25 }}>
              Real-time business summary for {new Date().toLocaleDateString("en-IN", { month: "short", day: "numeric", year: "numeric" })}
            </Typography>
          </Box>
        </Box>

        {finKpisError ? (
          <SectionErrorCard
            title="Failed to Load Financial KPIs"
            message={finKpisError}
            onRetry={retryFinancialKpis}
            loading={loading}
          />
        ) : (
          <Grid container spacing={2.5}>
            {/* 1. TOTAL TRANSACTIONS */}
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper
                elevation={0}
                role="link"
                tabIndex={0}
                aria-label="View all transactions for today"
                onClick={() => handleNavigate(buildTodayReportUrl("/retailer/reports/transactions"), { label: "Transactions Report" })}
                onKeyDown={(e) => handleCardKeyDown(e, buildTodayReportUrl("/retailer/reports/transactions"), { label: "Transactions Report" })}
                sx={{
                  p: { xs: 2.2, md: 2.5 },
                  borderRadius: "18px",
                  backgroundColor: "#FFFFFF",
                  border: "1px solid #E2E8F0",
                  boxShadow: "0 2px 8px rgba(0,0,0,0.03)",
                  position: "relative",
                  overflow: "hidden",
                  height: "100%",
                  minHeight: 140,
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                  cursor: "pointer",
                  transition: "all 0.2s ease",
                  "&:hover": { borderColor: brandPrimary, boxShadow: `0 6px 18px ${brandPrimary}15`, transform: "translateY(-2px)" },
                  "&:focus-visible": { outline: `2px solid ${brandPrimary}`, outlineOffset: 2 },
                }}
              >
                <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 1, mb: 1 }}>
                  <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                    <Box
                      sx={{
                        width: 40,
                        height: 40,
                        borderRadius: "12px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        backgroundColor: `${brandPrimary}15`,
                        color: brandPrimary,
                      }}
                    >
                      <ReceiptLongIcon sx={{ fontSize: 22 }} />
                    </Box>
                    <Box>
                      <Typography sx={{ color: "#475569", fontSize: "14px", fontWeight: 700 }}>
                        Total Transactions
                      </Typography>
                      <Typography sx={{ color: "#64748B", fontSize: "12px" }}>
                        Completed & Queued
                      </Typography>
                    </Box>
                  </Box>
                  <ArrowForwardIcon sx={{ fontSize: 16, color: brandPrimary }} />
                </Box>
                {loading && !hasLoaded ? (
                  <Skeleton variant="text" width={90} height={48} />
                ) : (
                  <Typography variant="h3" sx={{ fontWeight: 900, color: "#0F172A", fontSize: { xs: "28px", sm: "30px", md: "32px" }, letterSpacing: "-0.5px", mt: 0.5, zIndex: 1 }}>
                    {totTxns}
                  </Typography>
                )}
                <DualCurveSwoosh primaryColor={brandPrimary} secondaryColor={brandSecondary} />
              </Paper>
            </Grid>

            {/* 2. TOTAL TRANSACTION AMOUNT */}
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper
                elevation={0}
                role="link"
                tabIndex={0}
                aria-label="View transaction amount report for today"
                onClick={() => handleNavigate(buildTodayReportUrl("/retailer/reports/transactions"), { label: "Transactions Report" })}
                onKeyDown={(e) => handleCardKeyDown(e, buildTodayReportUrl("/retailer/reports/transactions"), { label: "Transactions Report" })}
                sx={{
                  p: { xs: 2.2, md: 2.5 },
                  borderRadius: "18px",
                  backgroundColor: "#FFFFFF",
                  border: "1px solid #E2E8F0",
                  boxShadow: "0 2px 8px rgba(0,0,0,0.03)",
                  position: "relative",
                  overflow: "hidden",
                  height: "100%",
                  minHeight: 140,
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                  cursor: "pointer",
                  transition: "all 0.2s ease",
                  "&:hover": { borderColor: brandSecondary, boxShadow: `0 6px 18px ${brandSecondary}22`, transform: "translateY(-2px)" },
                  "&:focus-visible": { outline: `2px solid ${brandPrimary}`, outlineOffset: 2 },
                }}
              >
                <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 1, mb: 1 }}>
                  <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                    <Box
                      sx={{
                        width: 40,
                        height: 40,
                        borderRadius: "12px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        backgroundColor: "#FFF8DC",
                        color: "#B45309",
                      }}
                    >
                      <TrendingUpIcon sx={{ fontSize: 22 }} />
                    </Box>
                    <Box>
                      <Typography sx={{ color: "#475569", fontSize: "14px", fontWeight: 700 }}>
                        Transaction Amount
                      </Typography>
                      <Typography sx={{ color: "#64748B", fontSize: "12px" }}>
                        Gross Throughput Volume
                      </Typography>
                    </Box>
                  </Box>
                  <ArrowForwardIcon sx={{ fontSize: 16, color: "#B45309" }} />
                </Box>
                {loading && !hasLoaded ? (
                  <Skeleton variant="text" width={130} height={48} />
                ) : (
                  <Typography variant="h3" sx={{ fontWeight: 900, color: "#0F172A", fontSize: { xs: "28px", sm: "30px", md: "32px" }, letterSpacing: "-0.5px", mt: 0.5, zIndex: 1 }}>
                    ₹{formatAmount(finKpis?.todays_transfer ?? headerWallet?.todays_transfer ?? ((headerWallet?.todays_debit ?? 0) + (headerWallet?.todays_credit ?? 0)))}
                  </Typography>
                )}
                <DualCurveSwoosh primaryColor={brandPrimary} secondaryColor={brandSecondary} />
              </Paper>
            </Grid>

            {/* 3. COMMISSION */}
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper
                elevation={0}
                role="link"
                tabIndex={0}
                aria-label="View commission report for today"
                onClick={() => handleNavigate(buildTodayReportUrl("/retailer/commission"), { label: "Commission Report" })}
                onKeyDown={(e) => handleCardKeyDown(e, buildTodayReportUrl("/retailer/commission"), { label: "Commission Report" })}
                sx={{
                  p: { xs: 2.2, md: 2.5 },
                  borderRadius: "18px",
                  backgroundColor: "#FFFFFF",
                  border: "1px solid #E2E8F0",
                  boxShadow: "0 2px 8px rgba(0,0,0,0.03)",
                  position: "relative",
                  overflow: "hidden",
                  height: "100%",
                  minHeight: 140,
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                  cursor: "pointer",
                  transition: "all 0.2s ease",
                  "&:hover": { borderColor: brandPrimary, boxShadow: `0 6px 18px ${brandPrimary}15`, transform: "translateY(-2px)" },
                  "&:focus-visible": { outline: `2px solid ${brandPrimary}`, outlineOffset: 2 },
                }}
              >
                <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 1, mb: 1 }}>
                  <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                    <Box
                      sx={{
                        width: 40,
                        height: 40,
                        borderRadius: "12px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        backgroundColor: `${brandPrimary}15`,
                        color: brandPrimary,
                      }}
                    >
                      <PercentIcon sx={{ fontSize: 22 }} />
                    </Box>
                    <Box>
                      <Typography sx={{ color: "#475569", fontSize: "14px", fontWeight: 700 }}>
                        Commission
                      </Typography>
                      <Typography sx={{ color: "#64748B", fontSize: "12px" }}>
                        Instant Net Earnings
                      </Typography>
                    </Box>
                  </Box>
                  <ArrowForwardIcon sx={{ fontSize: 16, color: brandPrimary }} />
                </Box>
                {loading && !hasLoaded ? (
                  <Skeleton variant="text" width={110} height={48} />
                ) : (
                  <Typography variant="h3" sx={{ fontWeight: 900, color: "#16A34A", fontSize: { xs: "28px", sm: "30px", md: "32px" }, letterSpacing: "-0.5px", mt: 0.5, zIndex: 1 }}>
                    +₹{formatAmount(finKpis?.todays_commission ?? headerWallet?.todays_commission ?? 0)}
                  </Typography>
                )}
                <DualCurveSwoosh primaryColor={brandPrimary} secondaryColor={brandSecondary} />
              </Paper>
            </Grid>

            {/* 4. PENDING SETTLEMENT */}
            <Grid size={{ xs: 12, sm: 6, md: 3 }}>
              <Paper
                elevation={0}
                role="link"
                tabIndex={0}
                aria-label="View settlement report"
                onClick={() => handleNavigate(buildTodayReportUrl("/retailer/reports/settlement"), { label: "Settlement Report" })}
                onKeyDown={(e) => handleCardKeyDown(e, buildTodayReportUrl("/retailer/reports/settlement"), { label: "Settlement Report" })}
                sx={{
                  p: { xs: 2.2, md: 2.5 },
                  borderRadius: "18px",
                  backgroundColor: "#FFFFFF",
                  border: "1px solid #E2E8F0",
                  boxShadow: "0 2px 8px rgba(0,0,0,0.03)",
                  position: "relative",
                  overflow: "hidden",
                  height: "100%",
                  minHeight: 140,
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                  cursor: "pointer",
                  transition: "all 0.2s ease",
                  "&:hover": { borderColor: brandSecondary, boxShadow: `0 6px 18px ${brandSecondary}22`, transform: "translateY(-2px)" },
                  "&:focus-visible": { outline: `2px solid ${brandPrimary}`, outlineOffset: 2 },
                }}
              >
                <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 1, mb: 1 }}>
                  <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
                    <Box
                      sx={{
                        width: 40,
                        height: 40,
                        borderRadius: "12px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        backgroundColor: "#FFF8DC",
                        color: "#B45309",
                      }}
                    >
                      <AccountBalanceIcon sx={{ fontSize: 22 }} />
                    </Box>
                    <Box>
                      <Typography sx={{ color: "#475569", fontSize: "14px", fontWeight: 700 }}>
                        Pending Settlement
                      </Typography>
                      <Typography sx={{ color: "#64748B", fontSize: "12px" }}>
                        Awaiting Bank Payout
                      </Typography>
                    </Box>
                  </Box>
                  <ArrowForwardIcon sx={{ fontSize: 16, color: "#B45309" }} />
                </Box>
                {loading && !hasLoaded ? (
                  <Skeleton variant="text" width={120} height={48} />
                ) : (
                  <Typography variant="h3" sx={{ fontWeight: 900, color: "#0F172A", fontSize: { xs: "28px", sm: "30px", md: "32px" }, letterSpacing: "-0.5px", mt: 0.5, zIndex: 1 }}>
                    ₹{formatAmount(headerWallet?.settlement_pending_amount ?? finKpis?.settlement_pending_amount)}
                  </Typography>
                )}
                <DualCurveSwoosh primaryColor={brandPrimary} secondaryColor={brandSecondary} />
              </Paper>
            </Grid>
          </Grid>
        )}
      </Box>

      {/* SECTION E: RECENT TRANSACTIONS (LATEST 5 RECORDS) */}
      <Paper
        elevation={0}
        sx={{
          p: { xs: 2.2, sm: 2.5 },
          mb: 3,
          borderRadius: "20px",
          backgroundColor: "#FFFFFF",
          border: "1px solid #E2E8F0",
          boxShadow: "0 2px 8px rgba(0,0,0,0.02)",
        }}
      >
        <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 2, flexWrap: "wrap", gap: 1 }}>
          <Box>
            <Typography variant="h2" sx={{ fontWeight: 800, color: "#0F172A", fontSize: { xs: "18px", sm: "20px" }, letterSpacing: "-0.3px" }}>
              Recent Transactions
            </Typography>
            <Typography sx={{ color: "#475569", fontSize: "13px", mt: 0.25 }}>
              Latest 5 records from your live business ledger
            </Typography>
          </Box>
          <Button
            variant="outlined"
            size="small"
            endIcon={<ArrowForwardIcon sx={{ fontSize: 16 }} />}
            onClick={() => router.push("/retailer/reports/transactions")}
            sx={{
              borderColor: "#E2E8F0",
              color: brandPrimary,
              fontWeight: 700,
              fontSize: "13px",
              borderRadius: "9999px",
              px: 2.2,
              py: 0.7,
              textTransform: "none",
              "&:hover": {
                borderColor: brandPrimary,
                backgroundColor: brandLight,
              },
            }}
          >
            View All
          </Button>
        </Box>

        {liveFeedError ? (
          <SectionErrorCard
            title="Failed to Load Transaction Records"
            message={liveFeedError}
            onRetry={retryLiveFeed}
            loading={loading}
          />
        ) : (
          <TableContainer sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead>
                <TableRow
                  sx={{
                    "& th": {
                      backgroundColor: "#F8FAFC",
                      color: "#475569",
                      fontWeight: 700,
                      fontSize: "12px",
                      py: 1.6,
                      letterSpacing: "0.3px",
                      textTransform: "uppercase",
                      borderBottom: "1px solid #E2E8F0",
                    },
                  }}
                >
                  <TableCell sx={{ width: 60 }}>#</TableCell>
                  <TableCell>Service</TableCell>
                  <TableCell>Date & Time</TableCell>
                  <TableCell align="right">Amount</TableCell>
                  <TableCell align="center">Status</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {loading && !hasLoaded ? (
                  [1, 2, 3, 4, 5].map((i) => (
                    <TableRow key={i}>
                      <TableCell><Skeleton width={20} /></TableCell>
                      <TableCell><Skeleton width={90} /></TableCell>
                      <TableCell><Skeleton width={120} /></TableCell>
                      <TableCell align="right"><Skeleton width={80} /></TableCell>
                      <TableCell align="center"><Skeleton width={70} /></TableCell>
                    </TableRow>
                  ))
                ) : liveFeed.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={5} align="center" sx={{ py: 4, color: "#64748B", fontSize: "14px" }}>
                      No transactions recorded today. Use Quick Actions above to begin transacting.
                    </TableCell>
                  </TableRow>
                ) : (
                  liveFeed.slice(0, 5).map((tx, idx) => (
                    <TableRow
                      key={tx.transaction_id || idx}
                      sx={{
                        "&:hover": { backgroundColor: "#F8FAFC" },
                        "& td": { borderBottom: "1px solid #F1F5F9", py: 1.6 },
                      }}
                    >
                      <TableCell sx={{ fontWeight: 600, color: "#64748B", fontSize: "13px" }}>
                        {idx + 1}
                      </TableCell>
                      <TableCell>
                        <Typography sx={{ fontWeight: 700, color: "#0F172A", fontSize: "14px" }}>
                          {tx.mode || "DMT / IMPS"}
                        </Typography>
                        <Typography sx={{ color: "#64748B", fontSize: "12px" }}>
                          {tx.transaction_number || tx.vendor_ref || "--"}
                        </Typography>
                      </TableCell>
                      <TableCell sx={{ color: "#334155", fontSize: "13px", fontWeight: 500 }}>
                        {formatDateTime(tx.initiated_at)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontWeight: 800, color: "#0F172A", fontSize: "15px" }}>
                        ₹{formatAmount(tx.amount)}
                      </TableCell>
                      <TableCell align="center">
                        {getStatusChip(tx.status)}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>

      {/* ADDITIONAL SECTIONS: INTERACTIVE ANALYTICS & BUSINESS INSIGHTS */}
      <Grid container spacing={2.5} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, md: 8 }}>
          <Paper elevation={0} sx={{ p: 2.5, borderRadius: "20px", backgroundColor: "#FFFFFF", border: "1px solid #E2E8F0" }}>
            <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 2, flexWrap: "wrap", gap: 1.5 }}>
              <Typography variant="h3" sx={{ fontWeight: 800, color: "#0F172A", fontSize: { xs: "18px", sm: "20px" }, letterSpacing: "-0.3px" }}>
                Interactive Analytics
              </Typography>
              <Box sx={{ display: "flex", gap: 1 }}>
                {["1D", "7D", "30D"].map((tf) => (
                  <Chip
                    key={tf}
                    label={tf}
                    size="small"
                    onClick={() => setTimeframe(tf)}
                    sx={{
                      backgroundColor: timeframe === tf ? brandPrimary : "#F8FAFC",
                      color: timeframe === tf ? "#FFFFFF" : "#475569",
                      fontWeight: 700,
                      fontSize: "12px",
                      px: 0.5,
                      cursor: "pointer",
                      border: timeframe === tf ? `1px solid ${brandPrimary}` : "1px solid #E2E8F0"
                    }}
                  />
                ))}
              </Box>
            </Box>

            <Tabs
              value={chartTab}
              onChange={(_, v) => setChartTab(v)}
              sx={{
                mb: 2,
                minHeight: 36,
                "& .MuiTab-root": {
                  minHeight: 36,
                  py: 0.5,
                  px: 2,
                  fontSize: "13px",
                  fontWeight: 700,
                  textTransform: "none",
                  color: "#475569",
                  "&.Mui-selected": { color: brandPrimary }
                },
                "& .MuiTabs-indicator": { backgroundColor: brandPrimary }
              }}
            >
              <Tab label="Transaction Volume" />
              <Tab label="Commission Earnings" />
              <Tab label="Settlements" />
            </Tabs>

            {chartsError ? (
              <SectionErrorCard
                title="Failed to Load Analytics Trend"
                message={chartsError}
                onRetry={retryCharts}
                loading={loading}
              />
            ) : (
              <Box sx={{ height: 260, width: "100%" }}>
                <ResponsiveContainer width="100%" height="100%">
                  {chartTab === 0 ? (
                    <AreaChart data={charts.transaction_trend} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                      <defs>
                        <linearGradient id="txGradient" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor={brandPrimary} stopOpacity={0.25} />
                          <stop offset="95%" stopColor={brandPrimary} stopOpacity={0.0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
                      <XAxis dataKey="date" stroke="#64748B" fontSize={11} tickLine={false} />
                      <YAxis stroke="#64748B" fontSize={11} tickLine={false} tickFormatter={(v) => `₹${v >= 1000 ? `${(v/1000).toFixed(0)}k` : v}`} />
                      <RechartsTooltip
                        contentStyle={{ backgroundColor: "#FFFFFF", border: "1px solid #E2E8F0", borderRadius: "10px", color: "#0F172A", fontSize: "12px" }}
                      />
                      <Area type="monotone" dataKey="amount" stroke={brandPrimary} strokeWidth={2.5} fillOpacity={1} fill="url(#txGradient)" />
                    </AreaChart>
                  ) : chartTab === 1 ? (
                    <BarChart data={charts.commission_trend} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
                      <XAxis dataKey="date" stroke="#64748B" fontSize={11} tickLine={false} />
                      <YAxis stroke="#64748B" fontSize={11} tickLine={false} tickFormatter={(v) => `₹${v}`} />
                      <RechartsTooltip
                        contentStyle={{ backgroundColor: "#FFFFFF", border: "1px solid #E2E8F0", borderRadius: "10px", color: "#0F172A", fontSize: "12px" }}
                      />
                      <Bar dataKey="commission" fill={brandSecondary} radius={[6, 6, 0, 0]} />
                    </BarChart>
                  ) : (
                    <AreaChart data={charts.settlement_trend} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                      <defs>
                        <linearGradient id="settleGradient" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor={brandSecondary} stopOpacity={0.3} />
                          <stop offset="95%" stopColor={brandSecondary} stopOpacity={0.0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
                      <XAxis dataKey="date" stroke="#64748B" fontSize={11} tickLine={false} />
                      <YAxis stroke="#64748B" fontSize={11} tickLine={false} tickFormatter={(v) => `₹${v >= 1000 ? `${(v/1000).toFixed(0)}k` : v}`} />
                      <RechartsTooltip
                        contentStyle={{ backgroundColor: "#FFFFFF", border: "1px solid #E2E8F0", borderRadius: "10px", color: "#0F172A", fontSize: "12px" }}
                      />
                      <Area type="monotone" dataKey="settled" stroke={brandSecondary} strokeWidth={2.5} fillOpacity={1} fill="url(#settleGradient)" />
                    </AreaChart>
                  )}
                </ResponsiveContainer>
              </Box>
            )}
          </Paper>
        </Grid>

        <Grid size={{ xs: 12, md: 4 }}>
          <Paper elevation={0} sx={{ p: 2.5, borderRadius: "20px", backgroundColor: "#FFFFFF", border: "1px solid #E2E8F0", height: "100%" }}>
            <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 2 }}>
              <Typography variant="h3" sx={{ fontWeight: 800, color: "#0F172A", fontSize: { xs: "18px", sm: "20px" }, letterSpacing: "-0.3px", display: "flex", alignItems: "center", gap: 1 }}>
                <WarningIcon sx={{ fontSize: 20, color: brandSecondary }} />
                Business Alerts
              </Typography>
              <Chip label={`${alerts.length} Active`} size="small" sx={{ bgcolor: brandLight, color: brandPrimary, fontWeight: 700, fontSize: "12px", border: `1px solid ${brandPrimary}33`, height: 24 }} />
            </Box>

            {alertsError ? (
              <SectionErrorCard
                title="Failed to Load Alerts"
                message={alertsError}
                onRetry={retryAlerts}
                loading={loading}
              />
            ) : (
              <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5, maxHeight: 290, overflowY: "auto", pr: 0.5 }}>
                {alerts.length === 0 ? (
                  <Box sx={{ p: 3, textAlign: "center", bgcolor: "#F8FAFC", borderRadius: "12px", border: "1px solid #E2E8F0" }}>
                    <Typography variant="body2" sx={{ color: "#475569", fontSize: "13px" }}>
                      All financial pipes and switches are operating nominally. Zero alerts.
                    </Typography>
                  </Box>
                ) : (
                  alerts.map((alt) => (
                    <Box
                      key={alt.id}
                      sx={{
                        p: 1.75,
                        borderRadius: "12px",
                        bgcolor: alt.priority === "HIGH" ? `${brandPrimary}0C` : "#F8FAFC",
                        border: alt.priority === "HIGH" ? `1px solid ${brandPrimary}33` : "1px solid #E2E8F0",
                      }}
                    >
                      <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 0.5 }}>
                        <Typography sx={{ fontWeight: 700, fontSize: "13px", color: alt.priority === "HIGH" ? brandPrimary : "#0F172A" }}>
                          {alt.title}
                        </Typography>
                        <Typography sx={{ fontSize: "11px", color: "#64748B" }}>
                          {alt.timestamp ? new Date(alt.timestamp).toLocaleTimeString("en-IN", { timeStyle: "short" }) : ""}
                        </Typography>
                      </Box>
                      <Typography sx={{ fontSize: "12px", color: "#475569", lineHeight: 1.45 }}>
                        {alt.message}
                      </Typography>
                    </Box>
                  ))
                )}
              </Box>
            )}
          </Paper>
        </Grid>
      </Grid>

      {/* DASHBOARD LOCKED FEATURE MODAL */}
      <Dialog
        open={Boolean(dashboardLockedModal)}
        onClose={() => setDashboardLockedModal(null)}
        slotProps={{
          paper: {
            sx: {
              borderRadius: "24px",
              bgcolor: "#FFFFFF",
              color: "#0F172A",
              p: 3.5,
              maxWidth: 440,
              width: "100%",
              border: "1px solid #E2E8F0",
              boxShadow: "0 24px 48px rgba(0,0,0,0.15)",
            },
          },
        }}
      >
        <Box sx={{ textAlign: "center", display: "flex", flexDirection: "column", alignItems: "center" }}>
          <Box sx={{ width: 56, height: 56, p: 1.5, borderRadius: "50%", bgcolor: `${brandPrimary}15`, border: `2px solid ${brandPrimary}33`, color: brandPrimary, mb: 2, display: "flex", alignItems: "center", justifyContent: "center" }}>
            <LockIcon sx={{ fontSize: 28 }} />
          </Box>
          <Typography variant="h6" sx={{ fontWeight: 900, color: "#0F172A", textAlign: "center" }}>
            {dashboardLockedModal?.label || "Action"} Restricted
          </Typography>
          <Typography variant="body2" sx={{ color: "#475569", mt: 1.5, textAlign: "center", fontSize: "13px", lineHeight: 1.5 }}>
            Your retailer account is currently <strong>PENDING ADMIN APPROVAL</strong>. Financial services, wallet top-ups, and transaction actions are restricted until Admin approves your application.
          </Typography>

          <Box sx={{ width: "100%", mt: 3, display: "flex", flexDirection: "column", gap: 1.5 }}>
            <Button
              onClick={() => {
                setDashboardLockedModal(null);
                openContactSupportModal("Account Approval Assistance");
              }}
              variant="contained"
              fullWidth
              sx={{
                bgcolor: brandPrimary,
                color: "#FFFFFF",
                fontWeight: 700,
                textTransform: "none",
                borderRadius: "9999px",
                py: 1,
                "&:hover": { bgcolor: brandSecondary }
              }}
            >
              Contact Support
            </Button>
            <Button
              onClick={() => setDashboardLockedModal(null)}
              variant="text"
              fullWidth
              sx={{ color: "#475569", fontWeight: 700, textTransform: "none", fontSize: "13px" }}
            >
              Dismiss
            </Button>
          </Box>
        </Box>
      </Dialog>
    </Box>
  );
};

export default RetailerDashboardView;
