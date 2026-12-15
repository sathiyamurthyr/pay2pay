"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  IconButton,
  InputAdornment,
  Menu,
  MenuItem,
  Paper,
  Popover,
  Skeleton,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  TableSortLabel,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";

import AccountBalanceWalletIcon from "@mui/icons-material/AccountBalanceWallet";
import ArrowDropDownIcon from "@mui/icons-material/ArrowDropDown";
import AssessmentIcon from "@mui/icons-material/Assessment";
import BarChartIcon from "@mui/icons-material/BarChart";
import CalendarMonthIcon from "@mui/icons-material/CalendarMonth";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ClearIcon from "@mui/icons-material/Clear";
import CloseIcon from "@mui/icons-material/Close";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import FileDownloadIcon from "@mui/icons-material/FileDownload";
import FullscreenIcon from "@mui/icons-material/Fullscreen";
import FullscreenExitIcon from "@mui/icons-material/FullscreenExit";
import PhoneAndroidIcon from "@mui/icons-material/PhoneAndroid";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import PrintIcon from "@mui/icons-material/Print";
import ReceiptIcon from "@mui/icons-material/Receipt";
import RefreshIcon from "@mui/icons-material/Refresh";
import ReplayIcon from "@mui/icons-material/Replay";
import SearchIcon from "@mui/icons-material/Search";
import ShareIcon from "@mui/icons-material/Share";
import SmartphoneIcon from "@mui/icons-material/Smartphone";
import BusinessIcon from "@mui/icons-material/Business";
import StorefrontIcon from "@mui/icons-material/Storefront";
import TableChartIcon from "@mui/icons-material/TableChart";
import TableRowsIcon from "@mui/icons-material/TableRows";
import TrendingUpIcon from "@mui/icons-material/TrendingUp";
import ViewColumnIcon from "@mui/icons-material/ViewColumn";
import VisibilityIcon from "@mui/icons-material/Visibility";

import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { OperatorLogo } from "@/components/recharge/OperatorLogo";
import { MobileRechargeReceiptModal } from "@/components/recharge/MobileRechargeReceiptModal";
import {
  extractApiError,
  mobileRechargeApi,
  type MobileRechargeTransaction,
} from "@/services/mobile-recharge-api";

export interface RechargeReportSummary {
  total_transactions: number;
  total_volume: number;
  total_debit_amount: number;
  total_commission: number;
  total_service_fee: number;
  total_gst: number;
  successful_transactions: number;
  successful_amount: number;
  pending_transactions: number;
  pending_amount: number;
  failed_transactions: number;
  failed_amount: number;
  reversed_transactions: number;
  reversed_amount: number;
  success_rate: number;
}

export interface RechargeOperatorOption {
  value: string;
  label: string;
  operator_name: string;
  service_mode: string;
  logo_url?: string | null;
}

export interface RechargeFilterOption {
  value: string;
  label: string;
  company_name?: string;
  company_code?: string;
  retailer_name?: string;
  retailer_code?: string;
}

export interface RechargeReportRow extends MobileRechargeTransaction {
  s_no?: number;
  date?: string;
  time?: string;
  date_time?: string;
}

function getDisplayRetailerName(
  row: Pick<RechargeReportRow, "retailer_name" | "retailer_code" | "company_name" | "company_code">
): string {
  const raw = String(row.retailer_name || "").trim();
  if (!raw || raw === "--") return "Retailer Name Unavailable";
  const upper = raw.toUpperCase();
  const forbidden = [
    row.retailer_code,
    row.company_code,
    row.company_name,
    "RETAILER",
    "RETAILER PARTNER",
    "RETAILER NAME UNAVAILABLE",
  ]
    .map((v) => String(v || "").trim().toUpperCase())
    .filter(Boolean);
  if (forbidden.includes(upper)) return "Retailer Name Unavailable";
  return raw;
}

export interface RechargeReportProps {
  portalType?: "retailer" | "admin" | "sd" | "dist";
  title?: string;
  subtitle?: string;
}

function formatToIstYmd(dateObj: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(dateObj);
}

function formatDateTime(dtStr?: string | null) {
  if (!dtStr) return { date: "--", time: "--" };
  try {
    const d = new Date(dtStr);
    if (Number.isNaN(d.getTime())) {
      return {
        date: dtStr.split("T")[0] || dtStr,
        time: dtStr.split("T")[1]?.slice(0, 5) || "",
      };
    }
    return {
      date: d.toLocaleDateString("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        year: "numeric",
      }),
      time: d.toLocaleTimeString("en-IN", {
        timeZone: "Asia/Kolkata",
        hour: "2-digit",
        minute: "2-digit",
        hour12: true,
      }),
    };
  } catch {
    return { date: dtStr, time: "" };
  }
}

function formatDisplayDateRange(from: string, to: string, preset: string): string {
  const today = formatToIstYmd();
  if (preset === "TODAY" || (from === today && to === today)) {
    const d = new Date();
    return `${d.toLocaleDateString("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
    })} (Today)`;
  }
  const y = new Date();
  y.setDate(y.getDate() - 1);
  const yesterday = formatToIstYmd(y);
  if (preset === "YESTERDAY" || (from === yesterday && to === yesterday)) {
    return `${y.toLocaleDateString("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
    })} (Yesterday)`;
  }
  if (preset === "ALL" || (!from && !to)) return "All Time";

  const formatStr = (s: string) => {
    if (!s) return "";
    const parts = s.split("-");
    if (parts.length === 3) {
      const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
      return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
    }
    return s;
  };
  if (from === to && from) return formatStr(from);
  return `${formatStr(from) || "Start"} – ${formatStr(to) || "Today"}`;
}

function getStatusBadge(status: string) {
  const s = (status || "").toUpperCase();
  if (s === "SUCCESS") {
    return {
      label: "SUCCESS",
      color: "#059669",
      bg: "rgba(16, 185, 129, 0.12)",
      border: "1px solid rgba(16, 185, 129, 0.3)",
    };
  }
  if (s === "PENDING" || s === "INITIATED" || s === "PROCESSING") {
    return {
      label: "PENDING",
      color: "#D97706",
      bg: "rgba(245, 158, 11, 0.12)",
      border: "1px solid rgba(245, 158, 11, 0.3)",
    };
  }
  if (s === "REVERSED" || s === "REFUNDED") {
    return {
      label: "REVERSED",
      color: "#7C3AED",
      bg: "rgba(124, 58, 237, 0.12)",
      border: "1px solid rgba(124, 58, 237, 0.3)",
    };
  }
  return {
    label: s || "FAILED",
    color: "#DC2626",
    bg: "rgba(239, 68, 68, 0.12)",
    border: "1px solid rgba(239, 68, 68, 0.3)",
  };
}

export const RetailerRechargeReport: React.FC<RechargeReportProps> = ({
  portalType = "retailer",
  title = "Mobile Recharge Transaction Report",
  subtitle = "Prepaid Recharge and Postpaid Bill Payment Transaction History",
}) => {
  const isAdmin = portalType === "admin";
  const branding = useCompanyBranding();
  const brandPrimary =
    branding?.primary_colour ||
    (branding?.company_code === "NEAR4YOU"
      ? "#A20A3A"
      : branding?.company_code === "PAY2PAY"
      ? "#2563EB"
      : "#0F3B7D");
  const brandSecondary =
    branding?.secondary_colour ||
    (branding?.company_code === "NEAR4YOU"
      ? "#EDC11E"
      : branding?.company_code === "PAY2PAY"
      ? "#1E40AF"
      : "#D4AF37");
  const { outlet } = useRetailerStore();

  // Authoritative component-memory state only (never stored in localStorage/sessionStorage)
  const [items, setItems] = useState<RechargeReportRow[]>([]);
  const [summary, setSummary] = useState<RechargeReportSummary | null>(null);
  const [footerTotals, setFooterTotals] = useState<{
    total_transactions: number;
    total_volume: number;
    total_debit_amount: number;
    total_commission: number;
    total_service_fee: number;
    total_gst: number;
  } | null>(null);
  const [operatorOptions, setOperatorOptions] = useState<RechargeOperatorOption[]>([]);
  const [companyOptions, setCompanyOptions] = useState<RechargeFilterOption[]>([]);
  const [retailerOptions, setRetailerOptions] = useState<RechargeFilterOption[]>([]);

  const [hasLoaded, setHasLoaded] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [totalRecords, setTotalRecords] = useState(0);
  const [lastUpdatedTime, setLastUpdatedTime] = useState("--");

  // Filters
  const [globalSearch, setGlobalSearch] = useState("");
  const [orderIdFilter, setOrderIdFilter] = useState("");
  const [mobileFilter, setMobileFilter] = useState("");
  const [companyFilter, setCompanyFilter] = useState("DEFAULT");
  const [retailerFilter, setRetailerFilter] = useState("ALL");
  const [serviceModeFilter, setServiceModeFilter] = useState("ALL");
  const [operatorFilter, setOperatorFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [executionModeFilter, setExecutionModeFilter] = useState("ALL");
  const [activePreset, setActivePreset] = useState("TODAY");
  const [fromDate, setFromDate] = useState(() => formatToIstYmd());
  const [toDate, setToDate] = useState(() => formatToIstYmd());

  const [customDateOpen, setCustomDateOpen] = useState(false);
  const [customFrom, setCustomFrom] = useState(() => formatToIstYmd());
  const [customTo, setCustomTo] = useState(() => formatToIstYmd());
  const didMountSearchRef = useRef(false);
  const fetchAbortRef = useRef<AbortController | null>(null);
  const detailAbortRef = useRef<AbortController | null>(null);

  // Pagination & Table UX
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(10);
  const [sortBy, setSortBy] = useState("created_at");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [density, setDensity] = useState<"compact" | "medium" | "comfortable">("medium");
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [hiddenColumns, setHiddenColumns] = useState<Set<string>>(new Set());

  // Popover / Menu Anchors
  const [densityAnchorEl, setDensityAnchorEl] = useState<null | HTMLElement>(null);
  const [columnsAnchorEl, setColumnsAnchorEl] = useState<null | HTMLElement>(null);
  const [exportAnchorEl, setExportAnchorEl] = useState<null | HTMLElement>(null);
  const [companyAnchorEl, setCompanyAnchorEl] = useState<null | HTMLElement>(null);
  const [retailerAnchorEl, setRetailerAnchorEl] = useState<null | HTMLElement>(null);
  const [orderIdAnchorEl, setOrderIdAnchorEl] = useState<null | HTMLElement>(null);
  const [mobileAnchorEl, setMobileAnchorEl] = useState<null | HTMLElement>(null);
  const [serviceAnchorEl, setServiceAnchorEl] = useState<null | HTMLElement>(null);
  const [operatorAnchorEl, setOperatorAnchorEl] = useState<null | HTMLElement>(null);
  const [statusAnchorEl, setStatusAnchorEl] = useState<null | HTMLElement>(null);
  const [modeAnchorEl, setModeAnchorEl] = useState<null | HTMLElement>(null);

  // Detail & Receipt Modals
  const [breakdownModalOpen, setBreakdownModalOpen] = useState(false);
  const [receiptDialogOpen, setReceiptDialogOpen] = useState(false);
  const [selectedTxn, setSelectedTxn] = useState<RechargeReportRow | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [syncingOrderId, setSyncingOrderId] = useState<string | null>(null);

  // Pill Toast
  const [toastOpen, setToastOpen] = useState(false);
  const [toastMessage, setToastMessage] = useState("");
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showToast = useCallback((msg: string) => {
    setToastMessage(msg);
    setToastOpen(true);
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToastOpen(false), 4000);
  }, []);

  const copyToClipboard = useCallback(
    (text: string, label: string) => {
      if (typeof navigator !== "undefined" && navigator.clipboard) {
        void navigator.clipboard.writeText(text);
        showToast(`${label} copied successfully!`);
      }
    },
    [showToast]
  );

  const executeReportFetch = useCallback(
    async (
      targetPage: number = page,
      targetLimit: number = rowsPerPage,
      filterOverrides?: {
        fromDate?: string;
        toDate?: string;
        orderId?: string;
        mobile?: string;
        search?: string;
        status?: string;
        serviceMode?: string;
        operatorCode?: string;
        companyRefId?: string;
        retailerRefId?: string;
        executionMode?: string;
      },
      targetSortBy: string = sortBy,
      targetSortDir: "asc" | "desc" = sortDir
    ) => {
      fetchAbortRef.current?.abort();
      const controller = new AbortController();
      fetchAbortRef.current = controller;

      setIsLoading(true);
      setHasLoaded(true);
      setErrorMessage(null);

      try {
        const activeFrom = filterOverrides?.fromDate !== undefined ? filterOverrides.fromDate : fromDate;
        const activeTo = filterOverrides?.toDate !== undefined ? filterOverrides.toDate : toDate;
        const activeOrder = filterOverrides?.orderId !== undefined ? filterOverrides.orderId : orderIdFilter;
        const activeMobile = filterOverrides?.mobile !== undefined ? filterOverrides.mobile : mobileFilter;
        const activeSearch = filterOverrides?.search !== undefined ? filterOverrides.search : globalSearch;
        const activeStatus = filterOverrides?.status !== undefined ? filterOverrides.status : statusFilter;
        const activeService = filterOverrides?.serviceMode !== undefined ? filterOverrides.serviceMode : serviceModeFilter;
        const activeOp = filterOverrides?.operatorCode !== undefined ? filterOverrides.operatorCode : operatorFilter;
        const activeCompany = filterOverrides?.companyRefId !== undefined ? filterOverrides.companyRefId : companyFilter;
        const activeRetailer = filterOverrides?.retailerRefId !== undefined ? filterOverrides.retailerRefId : retailerFilter;
        const activeMode = filterOverrides?.executionMode !== undefined ? filterOverrides.executionMode : executionModeFilter;

        const data = await mobileRechargeApi.getReportGrid(
          {
            page: targetPage + 1,
            limit: targetLimit,
            ...(activeFrom ? { from_date: activeFrom } : {}),
            ...(activeTo ? { to_date: activeTo } : {}),
            ...(activeOrder.trim() ? { order_id: activeOrder.trim() } : {}),
            ...(activeMobile.trim() ? { mobile: activeMobile.trim() } : {}),
            ...(activeSearch.trim() ? { search: activeSearch.trim() } : {}),
            ...(activeStatus !== "ALL" ? { status: activeStatus } : {}),
            ...(activeService !== "ALL" ? { service_mode: activeService } : {}),
            ...(activeOp !== "ALL" ? { operator_code: activeOp } : {}),
            ...(isAdmin && activeMode !== "ALL" ? { execution_mode: activeMode } : {}),
            ...(isAdmin && activeRetailer !== "ALL" && Number.isFinite(Number(activeRetailer))
              ? { retailer_ref_id: Number(activeRetailer) }
              : {}),
            ...(isAdmin && activeCompany === "ALL" ? { all_companies: true } : {}),
            ...(isAdmin && activeCompany !== "DEFAULT" && activeCompany !== "ALL" && Number.isFinite(Number(activeCompany))
              ? { cmp_ref_id: Number(activeCompany) }
              : {}),
            ...(portalType ? { portal: portalType } : {}),
            sort_by: targetSortBy,
            sort_dir: targetSortDir,
          },
          controller.signal
        );

        if (controller.signal.aborted) return;

        const rawItems = Array.isArray(data.items) ? data.items : [];
        setItems(rawItems);
        setTotalRecords(data.pagination?.total_records ?? rawItems.length);
        setFooterTotals(data.footer_totals ?? null);
        setSummary(data.summary ?? null);

        if (Array.isArray(data.filter_options?.operators)) {
          setOperatorOptions(data.filter_options.operators);
        }
        if (isAdmin && Array.isArray(data.filter_options?.companies)) {
          setCompanyOptions(data.filter_options.companies);
        }
        if (isAdmin && Array.isArray(data.filter_options?.retailers)) {
          setRetailerOptions(data.filter_options.retailers);
        }

        setLastUpdatedTime(
          new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })
        );
      } catch (err: unknown) {
        const errName = (err as { name?: string })?.name;
        if (errName === "CanceledError" || errName === "AbortError") return;
        setErrorMessage(extractApiError(err, "Failed to load Mobile Recharge report."));
        setItems([]);
        setTotalRecords(0);
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
          setIsRefreshing(false);
        }
      }
    },
    [
      page,
      rowsPerPage,
      fromDate,
      toDate,
      orderIdFilter,
      mobileFilter,
      globalSearch,
      statusFilter,
      serviceModeFilter,
      operatorFilter,
      companyFilter,
      retailerFilter,
      executionModeFilter,
      isAdmin,
      portalType,
      sortBy,
      sortDir,
    ]
  );

  // Initial fetch & unmount cleanup
  useEffect(() => {
    const initTimer = setTimeout(() => {
      void executeReportFetch(0, rowsPerPage);
    }, 0);
    return () => {
      clearTimeout(initTimer);
      fetchAbortRef.current?.abort();
      detailAbortRef.current?.abort();
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Debounced live search once mounted
  useEffect(() => {
    if (!didMountSearchRef.current) {
      didMountSearchRef.current = true;
      return;
    }
    const timer = setTimeout(() => {
      setPage(0);
      void executeReportFetch(0, rowsPerPage, { search: globalSearch });
    }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [globalSearch]);

  const handleSort = (field: string) => {
    const isAsc = sortBy === field && sortDir === "asc";
    const newDir: "asc" | "desc" = isAsc ? "desc" : "asc";
    setSortBy(field);
    setSortDir(newDir);
    void executeReportFetch(page, rowsPerPage, undefined, field, newDir);
  };

  const handleApplyFilters = () => {
    setPage(0);
    void executeReportFetch(0, rowsPerPage);
    showToast("Filters applied.");
  };

  const handleRefresh = () => {
    setIsRefreshing(true);
    void executeReportFetch(page, rowsPerPage);
  };

  const handleResetFilters = () => {
    const today = formatToIstYmd();
    setGlobalSearch("");
    setOrderIdFilter("");
    setMobileFilter("");
    setCompanyFilter("DEFAULT");
    setRetailerFilter("ALL");
    setServiceModeFilter("ALL");
    setOperatorFilter("ALL");
    setStatusFilter("ALL");
    setExecutionModeFilter("ALL");
    setActivePreset("TODAY");
    setFromDate(today);
    setToDate(today);
    setCustomFrom(today);
    setCustomTo(today);
    setPage(0);
    void executeReportFetch(0, rowsPerPage, {
      fromDate: today,
      toDate: today,
      orderId: "",
      mobile: "",
      search: "",
      status: "ALL",
      serviceMode: "ALL",
      operatorCode: "ALL",
      companyRefId: "DEFAULT",
      retailerRefId: "ALL",
      executionMode: "ALL",
    });
    showToast("Filters reset to default.");
  };

  const handleDatePreset = (preset: string) => {
    setActivePreset(preset);
    const today = formatToIstYmd();
    let nextFrom = "";
    let nextTo = "";

    if (preset === "TODAY") {
      nextFrom = today;
      nextTo = today;
    } else if (preset === "YESTERDAY") {
      const y = new Date();
      y.setDate(y.getDate() - 1);
      const yStr = formatToIstYmd(y);
      nextFrom = yStr;
      nextTo = yStr;
    } else if (preset === "THIS_MONTH") {
      nextFrom = `${today.slice(0, 7)}-01`;
      nextTo = today;
    } else if (preset === "7_DAYS") {
      const d = new Date();
      d.setDate(d.getDate() - 7);
      nextFrom = formatToIstYmd(d);
      nextTo = today;
    } else if (preset === "30_DAYS") {
      const d = new Date();
      d.setDate(d.getDate() - 30);
      nextFrom = formatToIstYmd(d);
      nextTo = today;
    }

    setFromDate(nextFrom);
    setToDate(nextTo);
    setCustomFrom(nextFrom);
    setCustomTo(nextTo);
    setPage(0);
    void executeReportFetch(0, rowsPerPage, { fromDate: nextFrom, toDate: nextTo });
  };

  const handleApplyCustomDates = () => {
    let f = customFrom?.trim() || "";
    let t = customTo?.trim() || "";
    const today = formatToIstYmd();

    if (!f && !t) {
      handleDatePreset("ALL");
      setCustomDateOpen(false);
      return;
    }
    if (!f && t) {
      f = t;
      setCustomFrom(t);
    } else if (f && !t) {
      t = today;
      setCustomTo(today);
    }
    if (f > t) {
      showToast("From Date cannot be later than To Date");
      return;
    }

    setFromDate(f);
    setToDate(t);
    setActivePreset("CUSTOM");
    setPage(0);
    setCustomDateOpen(false);
    void executeReportFetch(0, rowsPerPage, { fromDate: f, toDate: t });
    showToast("Custom date range applied");
  };

  const handleExportCsv = async () => {
    try {
      showToast("Preparing Mobile Recharge CSV export...");
      const blob = await mobileRechargeApi.exportReportCsv({
        ...(fromDate ? { from_date: fromDate } : {}),
        ...(toDate ? { to_date: toDate } : {}),
        ...(orderIdFilter.trim() ? { order_id: orderIdFilter.trim() } : {}),
        ...(mobileFilter.trim() ? { mobile: mobileFilter.trim() } : {}),
        ...(globalSearch.trim() ? { search: globalSearch.trim() } : {}),
        ...(statusFilter !== "ALL" ? { status: statusFilter } : {}),
        ...(serviceModeFilter !== "ALL" ? { service_mode: serviceModeFilter } : {}),
        ...(operatorFilter !== "ALL" ? { operator_code: operatorFilter } : {}),
        ...(isAdmin && executionModeFilter !== "ALL" ? { execution_mode: executionModeFilter } : {}),
        ...(isAdmin && retailerFilter !== "ALL" && Number.isFinite(Number(retailerFilter))
          ? { retailer_ref_id: Number(retailerFilter) }
          : {}),
        ...(isAdmin && companyFilter === "ALL" ? { all_companies: true } : {}),
        ...(isAdmin && companyFilter !== "DEFAULT" && companyFilter !== "ALL" && Number.isFinite(Number(companyFilter))
          ? { cmp_ref_id: Number(companyFilter) }
          : {}),
        ...(portalType ? { portal: portalType } : {}),
      });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `Mobile_Recharge_Report_${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      setExportAnchorEl(null);
      showToast("Mobile Recharge CSV exported successfully.");
    } catch (err: unknown) {
      showToast(extractApiError(err, "Unable to export Mobile Recharge CSV."));
      setExportAnchorEl(null);
    }
  };

  const toggleColumn = (colKey: string) => {
    setHiddenColumns((prev) => {
      const next = new Set(prev);
      if (next.has(colKey)) next.delete(colKey);
      else next.add(colKey);
      return next;
    });
  };

  const toggleFullscreen = () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(() => {});
      setIsFullscreen(true);
    } else {
      document.exitFullscreen().catch(() => {});
      setIsFullscreen(false);
    }
  };

  const loadDetailedTransactionOnDemand = useCallback(async (row: RechargeReportRow) => {
    detailAbortRef.current?.abort();
    const controller = new AbortController();
    detailAbortRef.current = controller;
    setLoadingDetail(true);
    try {
      const res = await mobileRechargeApi.getTransaction(row.order_id, controller.signal);
      if (controller.signal.aborted) return;
      if (res?.transaction) {
        setSelectedTxn((prev) => (prev && prev.order_id === row.order_id ? { ...prev, ...res.transaction } : res.transaction));
      }
    } catch {
      // Grid row snapshot remains available if detail enrichment fails
    } finally {
      if (!controller.signal.aborted) {
        setLoadingDetail(false);
      }
    }
  }, []);

  const openDetailsBreakdown = (item: RechargeReportRow) => {
    setSelectedTxn(item);
    setBreakdownModalOpen(true);
    void loadDetailedTransactionOnDemand(item);
  };

  const openReceiptModal = (item: RechargeReportRow, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setSelectedTxn(item);
    setReceiptDialogOpen(true);
    void loadDetailedTransactionOnDemand(item);
  };

  const handleSyncPendingStatus = async (item: RechargeReportRow, e: React.MouseEvent) => {
    e.stopPropagation();
    setSyncingOrderId(item.order_id);
    try {
      const res = await mobileRechargeApi.syncStatus(item.order_id);
      if (res?.transaction) {
        showToast(`Status updated: ${res.transaction.status}`);
        void executeReportFetch(page, rowsPerPage);
      }
    } catch (err) {
      showToast(extractApiError(err, "Unable to refresh recharge status."));
    } finally {
      setSyncingOrderId(null);
    }
  };

  const handleShareReceipt = async (item: RechargeReportRow) => {
    const receiptText = [
      `Mobile Recharge Receipt (${branding?.display_name || "Retailer Portal"})`,
      `Order ID: ${item.order_id}`,
      `Service: ${item.service_mode} | Operator: ${item.operator_name}`,
      `Mobile: ${item.mobile_number || item.masked_mobile}${item.circle_name ? ` (${item.circle_name})` : ""}`,
      `Amount: ₹${Number(item.recharge_amount || 0).toFixed(2)} | Status: ${item.status}`,
      item.operator_ref ? `Operator Ref: ${item.operator_ref}` : "",
    ]
      .filter(Boolean)
      .join("\n");

    if (typeof navigator !== "undefined" && navigator.share) {
      try {
        await navigator.share({
          title: `Mobile Recharge Receipt - ${item.order_id}`,
          text: receiptText,
        });
        showToast("Receipt details shared successfully!");
        return;
      } catch (err: unknown) {
        if ((err as { name?: string })?.name === "AbortError") return;
      }
    }
    copyToClipboard(receiptText, "Recharge receipt summary");
  };

  const handlePrintVerifiedReceipt = (item: RechargeReportRow) => {
    setSelectedTxn(item);
    setReceiptDialogOpen(true);
  };

  const uniqueOperatorFilters = useMemo(() => {
    const byCode = new Map<string, RechargeOperatorOption>();
    for (const op of operatorOptions) {
      if (!byCode.has(op.value)) {
        byCode.set(op.value, op);
      }
    }
    return Array.from(byCode.values());
  }, [operatorOptions]);

  const toggleableColumns = useMemo(
    () => [
      ...(isAdmin
        ? [
            { id: "s_no", label: "S.No" },
            { id: "order_id", label: "TID" },
            { id: "retailer", label: "Retailer Name & ID" },
            { id: "service_mode", label: "Service" },
            { id: "operator", label: "Operator" },
            { id: "mobile", label: "Mobile" },
          ]
        : [
            { id: "order_id", label: "Order ID" },
            { id: "service_mode", label: "Service" },
            { id: "operator_mobile", label: "Operator / Mobile" },
          ]),
      { id: "recharge_amount", label: "Amount (₹)" },
      { id: "commission_amount", label: "Commission (₹)" },
      { id: "gst_fee", label: "GST & Fee (₹)" },
      { id: "total_debit_amount", label: "Wallet Debit (₹)" },
      { id: "operator_ref", label: "Operator Ref" },
      { id: "status", label: "Status" },
      { id: "date_time", label: isAdmin ? "Datetime" : "Date & Time" },
    ],
    [isAdmin]
  );

  const visibleColSpan = 1 + toggleableColumns.filter((c) => !hiddenColumns.has(c.id)).length;

  return (
    <Box
      sx={{
        width: "100%",
        maxWidth: "100%",
        overflowX: "hidden",
        p: { xs: 1.5, sm: 2.5, md: 3 },
        position: "relative",
      }}
    >
      {/* ── 1. PAGE HEADER ── */}
      <Box sx={{ mb: 2.5 }}>
        <Stack
          direction={{ xs: "column", sm: "row" }}
          alignItems={{ xs: "flex-start", sm: "center" }}
          justifyContent="space-between"
          spacing={2}
        >
          <Box>
            <Stack direction="row" alignItems="center" spacing={1.5}>
              <Box
                sx={{
                  width: 40,
                  height: 40,
                  borderRadius: "12px",
                  background:
                    "linear-gradient(135deg, rgba(5, 150, 105, 0.15) 0%, rgba(4, 120, 87, 0.25) 100%)",
                  border: "1px solid rgba(5, 150, 105, 0.3)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  color: "#059669",
                }}
              >
                <PhoneAndroidIcon sx={{ fontSize: 22 }} />
              </Box>
              <Box>
                <Typography
                  variant="h5"
                  sx={{ fontWeight: 900, color: "#111827", letterSpacing: "-0.5px" }}
                >
                  {title}
                </Typography>
                <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>
                  {subtitle}
                </Typography>
              </Box>
            </Stack>
          </Box>

          <Stack direction="row" alignItems="center" spacing={1.5}>
            {outlet?.outlet_name && (
              <Chip
                icon={<StorefrontIcon sx={{ fontSize: 16 }} />}
                label={outlet.outlet_name}
                size="small"
                sx={{
                  fontWeight: 700,
                  bgcolor: "rgba(5, 150, 105, 0.08)",
                  color: "#059669",
                  border: "1px solid rgba(5, 150, 105, 0.2)",
                  display: { xs: "none", sm: "inline-flex" },
                }}
              />
            )}
            <Chip
              label={`Last Updated: ${lastUpdatedTime}`}
              size="small"
              sx={{
                fontWeight: 600,
                fontSize: "11px",
                bgcolor: "#F3F4F6",
                color: "#4B5563",
                border: "1px solid #E5E7EB",
              }}
            />
          </Stack>
        </Stack>
      </Box>

      {/* ── 2. SUMMARY KPI CARDS (4-CARD GRID) ── */}
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "repeat(1, 1fr)", sm: "repeat(2, 1fr)", lg: "repeat(4, 1fr)" },
          gap: { xs: 1.5, md: 2 },
          mb: 2.5,
        }}
      >
        {/* KPI 1: RECHARGE VOLUME */}
        <Paper
          elevation={0}
          sx={{
            p: 2,
            borderRadius: "14px",
            bgcolor: "#FFFFFF",
            border: "1px solid #E5E7EB",
            boxShadow: "0 2px 10px rgba(0,0,0,0.03)",
            transition: "all 0.2s ease-in-out",
            "&:hover": { transform: "translateY(-2px)", borderColor: "#059669" },
          }}
        >
          <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
            <Typography
              sx={{
                color: "#059669",
                fontWeight: 800,
                fontSize: "11px",
                textTransform: "uppercase",
                letterSpacing: "0.8px",
              }}
            >
              RECHARGE VOLUME
            </Typography>
            <Box
              sx={{
                width: 28,
                height: 28,
                borderRadius: "8px",
                bgcolor: "rgba(5, 150, 105, 0.1)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: "#059669",
              }}
            >
              <TrendingUpIcon sx={{ fontSize: 16 }} />
            </Box>
          </Stack>
          {isLoading ? (
            <Skeleton variant="text" width="65%" height={36} />
          ) : (
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: { xs: "20px", md: "24px" },
                lineHeight: 1.1,
                color: "#111827",
                mb: 0.3,
              }}
            >
              ₹
              {(summary?.total_volume ?? 0).toLocaleString("en-IN", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </Typography>
          )}
          <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
            {summary?.successful_transactions ?? 0} Completed Successfully (
            {summary?.total_transactions ?? 0} Total)
          </Typography>
        </Paper>

        {/* KPI 2: WALLET DEBIT */}
        <Paper
          elevation={0}
          sx={{
            p: 2,
            borderRadius: "14px",
            bgcolor: "#FFFFFF",
            border: "1px solid #E5E7EB",
            borderLeft: "4px solid #2563EB",
            boxShadow: "0 2px 10px rgba(0,0,0,0.03)",
            transition: "all 0.2s ease-in-out",
            "&:hover": { transform: "translateY(-2px)" },
          }}
        >
          <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
            <Typography
              sx={{
                color: "#2563EB",
                fontWeight: 800,
                fontSize: "11px",
                textTransform: "uppercase",
                letterSpacing: "0.8px",
              }}
            >
              WALLET DEBIT
            </Typography>
            <Box
              sx={{
                width: 28,
                height: 28,
                borderRadius: "8px",
                bgcolor: "rgba(37, 99, 235, 0.1)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: "#2563EB",
              }}
            >
              <AccountBalanceWalletIcon sx={{ fontSize: 16 }} />
            </Box>
          </Stack>
          {isLoading ? (
            <Skeleton variant="text" width="65%" height={36} />
          ) : (
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: { xs: "20px", md: "24px" },
                lineHeight: 1.1,
                color: "#2563EB",
                mb: 0.3,
              }}
            >
              ₹
              {(summary?.total_debit_amount ?? 0).toLocaleString("en-IN", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </Typography>
          )}
          <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
            {summary?.reversed_transactions ?? 0} Reversed (₹
            {(summary?.reversed_amount ?? 0).toFixed(2)})
          </Typography>
        </Paper>

        {/* KPI 3: COMMISSION & TAXES */}
        <Paper
          elevation={0}
          sx={{
            p: 2,
            borderRadius: "14px",
            bgcolor: "#FFFFFF",
            border: "1px solid #E5E7EB",
            borderLeft: "4px solid #10B981",
            boxShadow: "0 2px 10px rgba(0,0,0,0.03)",
            transition: "all 0.2s ease-in-out",
            "&:hover": { transform: "translateY(-2px)" },
          }}
        >
          <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
            <Typography
              sx={{
                color: "#10B981",
                fontWeight: 800,
                fontSize: "11px",
                textTransform: "uppercase",
                letterSpacing: "0.8px",
              }}
            >
              {isAdmin ? "COMMISSION & TAXES" : "COMMISSION EARNED"}
            </Typography>
            <Box
              sx={{
                width: 28,
                height: 28,
                borderRadius: "8px",
                bgcolor: "rgba(16, 185, 129, 0.1)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: "#10B981",
              }}
            >
              <ReceiptIcon sx={{ fontSize: 16 }} />
            </Box>
          </Stack>
          {isLoading ? (
            <Skeleton variant="text" width="65%" height={36} />
          ) : (
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: { xs: "20px", md: "24px" },
                lineHeight: 1.1,
                color: "#10B981",
                mb: 0.3,
              }}
            >
              +₹
              {(summary?.total_commission ?? 0).toLocaleString("en-IN", {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </Typography>
          )}
          <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
            GST: ₹{(summary?.total_gst ?? 0).toFixed(2)} · Fee: ₹
            {(summary?.total_service_fee ?? 0).toFixed(2)}
          </Typography>
        </Paper>

        {/* KPI 4: SUCCESS RATE */}
        <Paper
          elevation={0}
          sx={{
            p: 2,
            borderRadius: "14px",
            bgcolor: "#FFFFFF",
            border: "1px solid #E5E7EB",
            borderLeft: "4px solid #059669",
            boxShadow: "0 2px 10px rgba(0,0,0,0.03)",
            transition: "all 0.2s ease-in-out",
            "&:hover": { transform: "translateY(-2px)" },
          }}
        >
          <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
            <Typography
              sx={{
                color: "#059669",
                fontWeight: 800,
                fontSize: "11px",
                textTransform: "uppercase",
                letterSpacing: "0.8px",
              }}
            >
              RECHARGE RATE
            </Typography>
            <Box
              sx={{
                width: 28,
                height: 28,
                borderRadius: "8px",
                bgcolor: "rgba(5, 150, 105, 0.1)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: "#059669",
              }}
            >
              <CheckCircleIcon sx={{ fontSize: 16 }} />
            </Box>
          </Stack>
          {isLoading ? (
            <Skeleton variant="text" width="65%" height={36} />
          ) : (
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: { xs: "20px", md: "24px" },
                lineHeight: 1.1,
                color: "#059669",
                mb: 0.3,
              }}
            >
              {summary?.success_rate ?? 0}%
            </Typography>
          )}
          <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
            {summary?.successful_transactions ?? 0} Success · {summary?.failed_transactions ?? 0} Failed
            {" · "}
            {summary?.pending_transactions ?? 0} Pending
          </Typography>
        </Paper>
      </Box>

      {/* ── 3. DATE RANGE FILTER BAR ── */}
      <Paper
        elevation={0}
        sx={{
          p: 1.5,
          px: { xs: 1.5, sm: 2 },
          borderRadius: "14px",
          bgcolor: "#FFFFFF",
          border: "1px solid #E2E8F0",
          boxShadow: "0 2px 8px rgba(0, 0, 0, 0.04)",
          mb: 2,
        }}
      >
        <Stack
          direction={{ xs: "column", lg: "row" }}
          alignItems={{ xs: "stretch", lg: "center" }}
          justifyContent="space-between"
          spacing={1.5}
        >
          <Box
            sx={{
              display: "flex",
              alignItems: "center",
              gap: 0.8,
              overflowX: "auto",
              scrollbarWidth: "thin",
              scrollbarColor: "#CBD5E1 transparent",
              "&::-webkit-scrollbar": { height: "4px" },
              "&::-webkit-scrollbar-thumb": { bgcolor: "#CBD5E1", borderRadius: "4px" },
              pb: { xs: 0.5, lg: 0 },
            }}
          >
            <Stack
              direction="row"
              alignItems="center"
              spacing={0.6}
              sx={{ color: brandPrimary, mr: 0.8, flexShrink: 0 }}
            >
              <CalendarMonthIcon sx={{ fontSize: 18 }} />
              <Typography
                sx={{
                  fontSize: "11.5px",
                  fontWeight: 800,
                  color: "#0F172A",
                  textTransform: "uppercase",
                  letterSpacing: "0.6px",
                }}
              >
                Date Range:
              </Typography>
            </Stack>

            {[
              { key: "ALL", label: "All" },
              { key: "TODAY", label: "Today" },
              { key: "YESTERDAY", label: "Yesterday" },
              { key: "7_DAYS", label: "7 Days" },
              { key: "30_DAYS", label: "30 Days" },
              { key: "THIS_MONTH", label: "This Month" },
              { key: "CUSTOM", label: "Custom Range" },
            ].map((preset) => {
              const isSelected = activePreset === preset.key;
              return (
                <Box
                  key={preset.key}
                  onClick={() => {
                    if (preset.key === "CUSTOM") setCustomDateOpen(true);
                    else handleDatePreset(preset.key);
                  }}
                  sx={{
                    px: 1.8,
                    py: 0.6,
                    borderRadius: "999px",
                    cursor: "pointer",
                    whiteSpace: "nowrap",
                    fontSize: "12px",
                    fontWeight: isSelected ? 700 : 600,
                    color: isSelected ? "#FFFFFF" : "#475569",
                    bgcolor: isSelected ? brandPrimary : "#F8FAFC",
                    border: isSelected ? `1px solid ${brandPrimary}` : "1px solid #E2E8F0",
                    boxShadow: isSelected ? `0 2px 8px ${brandPrimary}40` : "none",
                    transition: "all 0.15s ease-in-out",
                    flexShrink: 0,
                    "&:hover": {
                      bgcolor: isSelected ? brandPrimary : "#F1F5F9",
                      color: isSelected ? "#FFFFFF" : "#0F172A",
                      borderColor: isSelected ? brandPrimary : "#CBD5E1",
                    },
                  }}
                >
                  {preset.label}
                </Box>
              );
            })}
          </Box>

          <Stack
            direction="row"
            alignItems="center"
            spacing={1}
            sx={{
              flexShrink: 0,
              flexWrap: "nowrap",
              justifyContent: { xs: "space-between", sm: "flex-end" },
              pt: { xs: 1, lg: 0 },
              borderTop: { xs: "1px solid #E2E8F0", lg: "none" },
            }}
          >
            <TextField
              type="date"
              size="small"
              label="From Date"
              value={customFrom}
              onChange={(e) => setCustomFrom(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") handleApplyCustomDates();
              }}
              InputLabelProps={{ shrink: true, sx: { color: "#475569", fontSize: "11px", fontWeight: 700 } }}
              inputProps={{ sx: { color: "#0F172A", fontSize: "12px", py: 0.5, px: 1, height: "18px" } }}
              sx={{
                width: { xs: "40%", sm: 145 },
                bgcolor: "#F8FAFC",
                borderRadius: "8px",
                border: "1px solid #CBD5E1",
                "& fieldset": { border: "none" },
                "&:hover": { borderColor: "#94A3B8" },
              }}
            />
            <TextField
              type="date"
              size="small"
              label="To Date"
              value={customTo}
              onChange={(e) => setCustomTo(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") handleApplyCustomDates();
              }}
              InputLabelProps={{ shrink: true, sx: { color: "#475569", fontSize: "11px", fontWeight: 700 } }}
              inputProps={{ sx: { color: "#0F172A", fontSize: "12px", py: 0.5, px: 1, height: "18px" } }}
              sx={{
                width: { xs: "40%", sm: 145 },
                bgcolor: "#F8FAFC",
                borderRadius: "8px",
                border: "1px solid #CBD5E1",
                "& fieldset": { border: "none" },
                "&:hover": { borderColor: "#94A3B8" },
              }}
            />
            <Button
              size="small"
              variant="contained"
              onClick={handleApplyCustomDates}
              sx={{
                minWidth: "auto",
                px: 1.8,
                py: 0.6,
                fontSize: "12px",
                fontWeight: 700,
                textTransform: "none",
                borderRadius: "8px",
                bgcolor: brandPrimary,
                color: "#FFFFFF",
                boxShadow: `0 2px 6px ${brandPrimary}40`,
                "&:hover": { bgcolor: brandSecondary },
              }}
            >
              Apply
            </Button>
          </Stack>
        </Stack>

        <Divider sx={{ my: 1, borderColor: "#E2E8F0" }} />
        <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ flexWrap: "wrap", gap: 1 }}>
          <Typography sx={{ fontSize: "12px", color: "#64748B", fontWeight: 500 }}>
            Showing records for{" "}
            <strong style={{ color: "#0F172A" }}>
              {formatDisplayDateRange(fromDate, toDate, activePreset)}
            </strong>
          </Typography>
          <Typography sx={{ fontSize: "11.5px", color: brandPrimary, fontWeight: 700 }}>
            {hasLoaded ? totalRecords : 0}{" "}
            {(hasLoaded ? totalRecords : 0) === 1 ? "transaction" : "transactions"} found
          </Typography>
        </Stack>
      </Paper>

      {/* ── 3B. FILTER PILL TOOLBAR ── */}
      <Box
        sx={{
          mb: 2,
          p: 1.5,
          borderRadius: "14px",
          bgcolor: "#FFFFFF",
          border: "1px solid #E5E7EB",
          boxShadow: "0 2px 8px rgba(0,0,0,0.03)",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: 1.5,
        }}
      >
        <Stack direction="row" alignItems="center" spacing={1} sx={{ flexWrap: "wrap", gap: 0.8 }}>
          {/* 1. Order ID */}
          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setOrderIdAnchorEl(e.currentTarget)}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 1.8,
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              color: orderIdFilter ? brandPrimary : "#374151",
              borderColor: orderIdFilter ? brandPrimary : "#D1D5DB",
              bgcolor: orderIdFilter ? `${brandPrimary}10` : "#FFFFFF",
            }}
          >
            {orderIdFilter
              ? `ID: ${orderIdFilter.slice(0, 12)}${orderIdFilter.length > 12 ? "..." : ""}`
              : isAdmin
              ? "TID / Order ID"
              : "Order ID"}
          </Button>

          {isAdmin && (
            <>
              {/* Admin: Company / Domain */}
              <Button
                size="small"
                variant="outlined"
                onClick={(e) => setCompanyAnchorEl(e.currentTarget)}
                endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
                sx={{
                  borderRadius: "20px",
                  height: 36,
                  px: 1.8,
                  fontSize: "12px",
                  fontWeight: 700,
                  textTransform: "none",
                  color: companyFilter !== "DEFAULT" ? brandPrimary : "#374151",
                  borderColor: companyFilter !== "DEFAULT" ? brandPrimary : "#D1D5DB",
                  bgcolor: companyFilter !== "DEFAULT" ? `${brandPrimary}10` : "#FFFFFF",
                }}
              >
                {companyFilter === "ALL"
                  ? "Company: All"
                  : companyFilter !== "DEFAULT"
                  ? `Company: ${
                      companyOptions.find((c) => c.value === companyFilter)?.company_code ||
                      companyFilter
                    }`
                  : "Company"}
              </Button>

              {/* Admin: Retailer */}
              <Button
                size="small"
                variant="outlined"
                onClick={(e) => setRetailerAnchorEl(e.currentTarget)}
                endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
                sx={{
                  borderRadius: "20px",
                  height: 36,
                  px: 1.8,
                  fontSize: "12px",
                  fontWeight: 700,
                  textTransform: "none",
                  color: retailerFilter !== "ALL" ? brandPrimary : "#374151",
                  borderColor: retailerFilter !== "ALL" ? brandPrimary : "#D1D5DB",
                  bgcolor: retailerFilter !== "ALL" ? `${brandPrimary}10` : "#FFFFFF",
                }}
              >
                {retailerFilter !== "ALL"
                  ? `Retailer: ${
                      retailerOptions.find((r) => r.value === retailerFilter)?.retailer_code ||
                      retailerFilter
                    }`
                  : "Retailer"}
              </Button>
            </>
          )}

          {/* 2. Mobile Number */}
          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setMobileAnchorEl(e.currentTarget)}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 1.8,
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              color: mobileFilter ? brandPrimary : "#374151",
              borderColor: mobileFilter ? brandPrimary : "#D1D5DB",
              bgcolor: mobileFilter ? `${brandPrimary}10` : "#FFFFFF",
            }}
          >
            {mobileFilter ? `Mobile: ${mobileFilter}` : "Mobile Number"}
          </Button>

          {/* 3. Service (Prepaid / Postpaid) */}
          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setServiceAnchorEl(e.currentTarget)}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 1.8,
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              color: serviceModeFilter !== "ALL" ? brandPrimary : "#374151",
              borderColor: serviceModeFilter !== "ALL" ? brandPrimary : "#D1D5DB",
              bgcolor: serviceModeFilter !== "ALL" ? `${brandPrimary}10` : "#FFFFFF",
            }}
          >
            {serviceModeFilter !== "ALL" ? `Service: ${serviceModeFilter}` : "Service"}
          </Button>

          {/* 4. Operator */}
          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setOperatorAnchorEl(e.currentTarget)}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 1.8,
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              color: operatorFilter !== "ALL" ? brandPrimary : "#374151",
              borderColor: operatorFilter !== "ALL" ? brandPrimary : "#D1D5DB",
              bgcolor: operatorFilter !== "ALL" ? `${brandPrimary}10` : "#FFFFFF",
            }}
          >
            {operatorFilter !== "ALL"
              ? `Operator: ${
                  uniqueOperatorFilters.find((o) => o.value === operatorFilter)?.operator_name ||
                  operatorFilter
                }`
              : "Operator"}
          </Button>

          {/* 5. Status */}
          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setStatusAnchorEl(e.currentTarget)}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 1.8,
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              color: statusFilter !== "ALL" ? brandPrimary : "#374151",
              borderColor: statusFilter !== "ALL" ? brandPrimary : "#D1D5DB",
              bgcolor: statusFilter !== "ALL" ? `${brandPrimary}10` : "#FFFFFF",
            }}
          >
            {statusFilter !== "ALL" ? `Status: ${statusFilter}` : "Status"}
          </Button>

          {isAdmin && (
            <Button
              size="small"
              variant="outlined"
              onClick={(e) => setModeAnchorEl(e.currentTarget)}
              endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
              sx={{
                borderRadius: "20px",
                height: 36,
                px: 1.8,
                fontSize: "12px",
                fontWeight: 700,
                textTransform: "none",
                color: executionModeFilter !== "ALL" ? brandPrimary : "#374151",
                borderColor: executionModeFilter !== "ALL" ? brandPrimary : "#D1D5DB",
                bgcolor: executionModeFilter !== "ALL" ? `${brandPrimary}10` : "#FFFFFF",
              }}
            >
              {executionModeFilter !== "ALL" ? `Mode: ${executionModeFilter}` : "Mode"}
            </Button>
          )}

          {/* 6. Reset */}
          <Button
            size="small"
            variant="outlined"
            onClick={handleResetFilters}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 2,
              fontSize: "12.5px",
              fontWeight: 700,
              textTransform: "none",
              color: "#4B5563",
              borderColor: "#D1D5DB",
            }}
          >
            Reset
          </Button>
        </Stack>

        {toastOpen && (
          <Box
            sx={{
              display: "inline-flex",
              alignItems: "center",
              gap: 1,
              bgcolor: "#ECFDF5",
              border: "1px solid #10B981",
              color: "#065F46",
              borderRadius: "20px",
              px: 2,
              py: 0.7,
              boxShadow: "0 2px 8px rgba(16, 185, 129, 0.15)",
            }}
          >
            <CheckCircleIcon sx={{ fontSize: 18, color: "#10B981" }} />
            <Typography sx={{ fontSize: "12.5px", fontWeight: 700 }}>{toastMessage}</Typography>
            <IconButton
              size="small"
              onClick={() => setToastOpen(false)}
              sx={{ p: 0.2, ml: 0.5, color: "#065F46" }}
            >
              <CloseIcon sx={{ fontSize: 14 }} />
            </IconButton>
          </Box>
        )}
      </Box>

      {/* ── 4. MASTER ACTIONS TOOLBAR ── */}
      <Paper
        elevation={0}
        sx={{
          p: 1.2,
          px: { xs: 1.5, sm: 2 },
          borderRadius: "12px",
          bgcolor: "#FFFFFF",
          border: "1px solid #E5E7EB",
          boxShadow: "0 2px 8px rgba(0,0,0,0.02)",
          mb: 2,
          display: "flex",
          flexDirection: { xs: "column", lg: "row" },
          alignItems: { xs: "stretch", lg: "center" },
          justifyContent: "space-between",
          gap: 1.5,
        }}
      >
        <Box sx={{ flex: 1, minWidth: { xs: "100%", lg: "320px" }, maxWidth: { lg: "440px" } }}>
          <TextField
            fullWidth
            size="small"
            placeholder={
              isAdmin
                ? "Search Order ID, TID, Retailer, Mobile, Operator, Ref..."
                : "Search Order ID, Mobile, Operator, Operator Ref..."
            }
            value={globalSearch}
            onChange={(e) => {
              setGlobalSearch(e.target.value);
              setPage(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleApplyFilters();
            }}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon sx={{ color: brandPrimary, fontSize: 18 }} />
                </InputAdornment>
              ),
              endAdornment: globalSearch ? (
                <InputAdornment position="end">
                  <IconButton
                    size="small"
                    onClick={() => {
                      setGlobalSearch("");
                      setPage(0);
                      void executeReportFetch(0, rowsPerPage, { search: "" });
                    }}
                  >
                    <ClearIcon sx={{ fontSize: 16 }} />
                  </IconButton>
                </InputAdornment>
              ) : null,
              sx: {
                bgcolor: "#F9FAFB",
                borderRadius: "8px",
                fontSize: "12.5px",
                height: "38px",
              },
            }}
          />
        </Box>

        <Stack
          direction="row"
          alignItems="center"
          spacing={1}
          sx={{ flexWrap: "wrap", justifyContent: { xs: "flex-start", lg: "flex-end" } }}
        >
          <Button
            size="small"
            variant="contained"
            onClick={handleApplyFilters}
            disabled={isLoading}
            startIcon={<PlayArrowIcon sx={{ fontSize: 16 }} />}
            sx={{
              height: "38px",
              fontSize: "12.5px",
              fontWeight: 800,
              textTransform: "none",
              borderRadius: "8px",
              bgcolor: "#059669",
              color: "#FFFFFF",
              boxShadow: "0 2px 6px rgba(5, 150, 105, 0.25)",
              "&:hover": { bgcolor: "#047857" },
            }}
          >
            Apply Filters
          </Button>

          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setDensityAnchorEl(e.currentTarget)}
            startIcon={<TableRowsIcon sx={{ fontSize: 16, color: "#059669" }} />}
            sx={{
              height: "38px",
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              borderRadius: "8px",
              color: "#374151",
              borderColor: "#D1D5DB",
            }}
          >
            {density === "compact" ? "Compact" : density === "comfortable" ? "Comfortable" : "Medium"}
          </Button>

          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setColumnsAnchorEl(e.currentTarget)}
            startIcon={<ViewColumnIcon sx={{ fontSize: 16, color: "#059669" }} />}
            sx={{
              height: "38px",
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              borderRadius: "8px",
              color: "#374151",
              borderColor: "#D1D5DB",
            }}
          >
            Columns
          </Button>

          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setExportAnchorEl(e.currentTarget)}
            startIcon={<FileDownloadIcon sx={{ fontSize: 16, color: "#059669" }} />}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              height: "38px",
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              borderRadius: "8px",
              color: "#374151",
              borderColor: "#D1D5DB",
            }}
          >
            Export
          </Button>

          <Tooltip title="Refresh Data">
            <IconButton
              size="small"
              onClick={handleRefresh}
              disabled={isLoading || isRefreshing}
              sx={{
                width: 38,
                height: 38,
                borderRadius: "8px",
                border: "1px solid #D1D5DB",
                color: "#059669",
              }}
            >
              <RefreshIcon
                sx={{
                  fontSize: 18,
                  animation: isRefreshing || isLoading ? "spin 0.8s linear infinite" : "none",
                }}
              />
            </IconButton>
          </Tooltip>

          <Tooltip title={isFullscreen ? "Exit Fullscreen" : "Fullscreen"}>
            <IconButton
              size="small"
              onClick={toggleFullscreen}
              sx={{
                width: 38,
                height: 38,
                borderRadius: "8px",
                border: "1px solid #D1D5DB",
                color: "#6B7280",
              }}
            >
              {isFullscreen ? (
                <FullscreenExitIcon sx={{ fontSize: 18 }} />
              ) : (
                <FullscreenIcon sx={{ fontSize: 18 }} />
              )}
            </IconButton>
          </Tooltip>

          <Typography sx={{ fontSize: "12px", color: "#6B7280", fontWeight: 700, pl: 1, whiteSpace: "nowrap" }}>
            Showing <strong style={{ color: "#111827" }}>{hasLoaded ? totalRecords : 0}</strong> records
          </Typography>
        </Stack>
      </Paper>

      {errorMessage && (
        <Alert
          severity="error"
          sx={{ mb: 2, borderRadius: "12px" }}
          action={
            <Button color="inherit" size="small" onClick={handleRefresh}>
              Retry
            </Button>
          }
        >
          {errorMessage}
        </Alert>
      )}

      {/* Menus for Density, Columns, Export */}
      <Menu
        anchorEl={densityAnchorEl}
        open={Boolean(densityAnchorEl)}
        onClose={() => setDensityAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "10px", width: 150, p: 0.5 } } }}
      >
        {(["compact", "medium", "comfortable"] as const).map((d) => (
          <MenuItem
            key={d}
            onClick={() => {
              setDensity(d);
              setDensityAnchorEl(null);
            }}
            sx={{ fontSize: "12px", fontWeight: density === d ? 800 : 500, textTransform: "capitalize" }}
          >
            {d}
          </MenuItem>
        ))}
      </Menu>

      <Menu
        anchorEl={columnsAnchorEl}
        open={Boolean(columnsAnchorEl)}
        onClose={() => setColumnsAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "10px", width: 230, p: 1, maxHeight: 380 } } }}
      >
        <Typography
          sx={{ fontSize: "11px", fontWeight: 800, color: "#059669", textTransform: "uppercase", px: 1, mb: 0.5 }}
        >
          Toggle Columns
        </Typography>
        <Divider sx={{ my: 0.5 }} />
        {toggleableColumns.map((col) => (
          <MenuItem
            key={col.id}
            onClick={() => toggleColumn(col.id)}
            sx={{ fontSize: "12px", py: 0.5, px: 1, display: "flex", alignItems: "center", gap: 1 }}
          >
            <Checkbox
              size="small"
              checked={!hiddenColumns.has(col.id)}
              sx={{ p: 0.2, "&.Mui-checked": { color: "#059669" } }}
            />
            <Typography sx={{ fontSize: "12px", fontWeight: !hiddenColumns.has(col.id) ? 700 : 400 }}>
              {col.label}
            </Typography>
          </MenuItem>
        ))}
      </Menu>

      <Menu
        anchorEl={exportAnchorEl}
        open={Boolean(exportAnchorEl)}
        onClose={() => setExportAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "10px", width: 200 } } }}
      >
        <MenuItem onClick={() => void handleExportCsv()} sx={{ fontSize: "12.5px", gap: 1.5, py: 1 }}>
          <TableChartIcon sx={{ fontSize: 17, color: "#059669" }} />
          Export to CSV / Excel
        </MenuItem>
        <MenuItem
          onClick={() => {
            if (items.length > 0) handlePrintVerifiedReceipt(items[0]);
            setExportAnchorEl(null);
          }}
          sx={{ fontSize: "12.5px", gap: 1.5, py: 1 }}
        >
          <PrintIcon sx={{ fontSize: 17, color: "#2563EB" }} />
          Print Latest Receipt
        </MenuItem>
      </Menu>

      {/* ── 5. ENTERPRISE DATA TABLE (DESKTOP) ── */}
      <Box sx={{ display: { xs: "none", md: "block" } }}>
        <Paper
          elevation={0}
          sx={{
            borderRadius: "14px",
            bgcolor: "#FFFFFF",
            border: "1px solid #E5E7EB",
            boxShadow: "0 2px 10px rgba(0,0,0,0.03)",
            overflow: "hidden",
            width: "100%",
          }}
        >
          <TableContainer sx={{ overflowX: "auto" }}>
            <Table sx={{ minWidth: isAdmin ? 1280 : 1080, tableLayout: "auto" }}>
              <TableHead>
                <TableRow sx={{ bgcolor: "#F9FAFB", borderBottom: "1px solid #E5E7EB" }}>
                  {isAdmin && !hiddenColumns.has("s_no") && (
                    <TableCell
                      sx={{
                        color: "#059669",
                        fontWeight: 800,
                        fontSize: "11px",
                        py: 1.4,
                        pl: 2,
                        whiteSpace: "nowrap",
                      }}
                    >
                      S.No
                    </TableCell>
                  )}

                  {!hiddenColumns.has("order_id") && (
                    <TableCell
                      onClick={() => handleSort("order_id")}
                      sx={{
                        color: "#059669",
                        fontWeight: 800,
                        fontSize: "11px",
                        textTransform: "uppercase",
                        py: 1.4,
                        pl: isAdmin ? 1.5 : 2,
                        whiteSpace: "nowrap",
                        cursor: "pointer",
                      }}
                    >
                      <TableSortLabel
                        active={sortBy === "order_id"}
                        direction={sortBy === "order_id" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("order_id");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        {isAdmin ? "TID" : "ORDER ID"}
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {isAdmin && !hiddenColumns.has("retailer") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      RETAILER NAME &amp; ID
                    </TableCell>
                  )}

                  {!hiddenColumns.has("service_mode") && (
                    <TableCell
                      onClick={() => handleSort("service_mode")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "service_mode"}
                        direction={sortBy === "service_mode" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("service_mode");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        SERVICE
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {isAdmin && !hiddenColumns.has("operator") && (
                    <TableCell
                      onClick={() => handleSort("operator_name")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "operator_name"}
                        direction={sortBy === "operator_name" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("operator_name");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        OPERATOR
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {isAdmin && !hiddenColumns.has("mobile") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      MOBILE
                    </TableCell>
                  )}

                  {!isAdmin && !hiddenColumns.has("operator_mobile") && (
                    <TableCell
                      onClick={() => handleSort("operator_name")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "operator_name"}
                        direction={sortBy === "operator_name" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("operator_name");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        OPERATOR / MOBILE
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("recharge_amount") && (
                    <TableCell
                      onClick={() => handleSort("recharge_amount")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, textAlign: "right", whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "recharge_amount"}
                        direction={sortBy === "recharge_amount" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("recharge_amount");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        AMOUNT (₹)
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("commission_amount") && (
                    <TableCell
                      onClick={() => handleSort("commission_amount")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, textAlign: "right", whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "commission_amount"}
                        direction={sortBy === "commission_amount" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("commission_amount");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        COMMISSION (₹)
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("gst_fee") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, textAlign: "right", whiteSpace: "nowrap" }}>
                      GST &amp; FEE (₹)
                    </TableCell>
                  )}

                  {!hiddenColumns.has("total_debit_amount") && (
                    <TableCell
                      onClick={() => handleSort("total_debit_amount")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, textAlign: "right", whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "total_debit_amount"}
                        direction={sortBy === "total_debit_amount" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("total_debit_amount");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        WALLET DEBIT (₹)
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("operator_ref") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      OPERATOR REF
                    </TableCell>
                  )}

                  {!hiddenColumns.has("status") && (
                    <TableCell
                      onClick={() => handleSort("status")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "status"}
                        direction={sortBy === "status" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("status");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        STATUS
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("date_time") && (
                    <TableCell
                      onClick={() => handleSort("created_at")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "created_at"}
                        direction={sortBy === "created_at" ? sortDir : "desc"}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleSort("created_at");
                        }}
                        sx={{
                          "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 },
                          "& .MuiTableSortLabel-icon": { color: "#059669 !important" },
                        }}
                      >
                        {isAdmin ? "DATETIME" : "DATE & TIME"}
                      </TableSortLabel>
                    </TableCell>
                  )}

                  <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, pr: 2, textAlign: "center", whiteSpace: "nowrap" }}>
                    ACTION
                  </TableCell>
                </TableRow>
              </TableHead>

              <TableBody>
                {isLoading ? (
                  [1, 2, 3, 4, 5].map((n) => (
                    <TableRow key={n}>
                      <TableCell colSpan={visibleColSpan} sx={{ py: 2.2 }}>
                        <Skeleton variant="text" height={26} />
                      </TableCell>
                    </TableRow>
                  ))
                ) : items.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={visibleColSpan} align="center" sx={{ py: 8 }}>
                      <AssessmentIcon sx={{ fontSize: 44, color: "#9CA3AF", mb: 1 }} />
                      <Typography sx={{ fontWeight: 800, fontSize: "15px", color: "#111827" }}>
                        No Mobile Recharge Records Found
                      </Typography>
                      <Typography variant="caption" sx={{ color: "#6B7280", display: "block", mt: 0.5 }}>
                        No recharge transactions match your selected date range or filters.
                      </Typography>
                    </TableCell>
                  </TableRow>
                ) : (
                  items.map((row, rowIdx) => {
                    const stBadge = getStatusBadge(row.status);
                    const dt = formatDateTime(row.created_at || row.date_time);

                    return (
                      <TableRow
                        key={row.order_id}
                        hover
                        onClick={() => openDetailsBreakdown(row)}
                        sx={{
                          cursor: "pointer",
                          height: density === "compact" ? 42 : density === "comfortable" ? 60 : 50,
                          "&:hover": { bgcolor: "rgba(5, 150, 105, 0.04)" },
                        }}
                      >
                        {isAdmin && !hiddenColumns.has("s_no") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 700, color: "#4B5563", fontFamily: "monospace", pl: 2, whiteSpace: "nowrap" }}>
                            {row.s_no ?? page * rowsPerPage + rowIdx + 1}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("order_id") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 700, fontFamily: "monospace", color: "#111827", pl: isAdmin ? 1.5 : 2, whiteSpace: "nowrap" }}>
                            <Stack spacing={0.3}>
                              <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
                                <Tooltip title={row.order_id}>
                                  <span style={{ maxWidth: 165, overflow: "hidden", textOverflow: "ellipsis", display: "inline-block" }}>
                                    {row.order_id}
                                  </span>
                                </Tooltip>
                                <Tooltip title={isAdmin ? "Copy TID" : "Copy Order ID"}>
                                  <IconButton
                                    size="small"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      copyToClipboard(row.order_id, isAdmin ? "TID" : "Order ID");
                                    }}
                                    sx={{ p: 0.3, opacity: 0.6, "&:hover": { opacity: 1 } }}
                                  >
                                    <ContentCopyIcon sx={{ fontSize: 13 }} />
                                  </IconButton>
                                </Tooltip>
                              </Box>
                              {isAdmin && row.vendor_txn_id && row.vendor_txn_id !== row.order_id && (
                                <Typography sx={{ fontSize: "10.5px", color: "#6B7280", fontFamily: "monospace" }}>
                                  Vendor Ref: {row.vendor_txn_id}
                                </Typography>
                              )}
                              {row.is_mock && (
                                <Chip
                                  label={`MOCK${row.mock_scenario ? ` · ${row.mock_scenario}` : ""}`}
                                  size="small"
                                  sx={{
                                    width: "fit-content",
                                    height: 18,
                                    fontSize: "9.5px",
                                    fontWeight: 800,
                                    bgcolor: "#FEF3C7",
                                    color: "#92400E",
                                    border: "1px solid #FCD34D",
                                  }}
                                />
                              )}
                            </Stack>
                          </TableCell>
                        )}

                        {isAdmin && !hiddenColumns.has("retailer") && (
                          <TableCell sx={{ fontSize: "12px", whiteSpace: "nowrap" }}>
                            <Typography sx={{ fontSize: "12px", color: "#111827", fontWeight: 700 }}>
                              {getDisplayRetailerName(row)}
                            </Typography>
                            <Typography sx={{ fontSize: "10.5px", color: "#6B7280", fontFamily: "monospace" }}>
                              Retailer ID: {row.retailer_code || "--"}
                            </Typography>
                          </TableCell>
                        )}

                        {!hiddenColumns.has("service_mode") && (
                          <TableCell sx={{ whiteSpace: "nowrap" }}>
                            <Chip
                              label={row.service_mode}
                              size="small"
                              sx={{
                                fontWeight: 800,
                                fontSize: "10.5px",
                                height: 22,
                                bgcolor:
                                  row.service_mode === "POSTPAID"
                                    ? "rgba(37, 99, 235, 0.08)"
                                    : "rgba(5, 150, 105, 0.08)",
                                color: row.service_mode === "POSTPAID" ? "#2563EB" : "#059669",
                                border:
                                  row.service_mode === "POSTPAID"
                                    ? "1px solid rgba(37, 99, 235, 0.25)"
                                    : "1px solid rgba(5, 150, 105, 0.25)",
                              }}
                            />
                          </TableCell>
                        )}

                        {isAdmin && !hiddenColumns.has("operator") && (
                          <TableCell sx={{ whiteSpace: "nowrap" }}>
                            <Box sx={{ display: "flex", alignItems: "center", gap: 1.2 }}>
                              <OperatorLogo
                                operatorCode={row.operator_code}
                                operatorName={row.operator_name}
                                logoUrl={row.logo_url}
                                size="sm"
                              />
                              <Box>
                                <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#111827" }}>
                                  {row.operator_name}
                                </Typography>
                                {row.circle_name && (
                                  <Typography sx={{ fontSize: "10.5px", color: "#6B7280" }}>
                                    {row.circle_name}
                                  </Typography>
                                )}
                              </Box>
                            </Box>
                          </TableCell>
                        )}

                        {isAdmin && !hiddenColumns.has("mobile") && (
                          <TableCell sx={{ fontSize: "12px", fontFamily: "monospace", fontWeight: 700, color: "#111827", whiteSpace: "nowrap" }}>
                            {row.mobile_number || row.masked_mobile || "--"}
                          </TableCell>
                        )}

                        {!isAdmin && !hiddenColumns.has("operator_mobile") && (
                          <TableCell sx={{ whiteSpace: "nowrap" }}>
                            <Box sx={{ display: "flex", alignItems: "center", gap: 1.2 }}>
                              <OperatorLogo
                                operatorCode={row.operator_code}
                                operatorName={row.operator_name}
                                logoUrl={row.logo_url}
                                size="sm"
                              />
                              <Box>
                                <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#111827" }}>
                                  {row.operator_name}
                                </Typography>
                                <Typography sx={{ fontSize: "11px", fontFamily: "monospace", color: "#6B7280" }}>
                                  {row.mobile_number || row.masked_mobile}
                                  {row.circle_name ? ` · ${row.circle_name}` : ""}
                                </Typography>
                              </Box>
                            </Box>
                          </TableCell>
                        )}

                        {!hiddenColumns.has("recharge_amount") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 700, textAlign: "right", color: "#111827", fontFamily: "monospace", whiteSpace: "nowrap" }}>
                            ₹{Number(row.recharge_amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("commission_amount") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 800, textAlign: "right", color: Number(row.commission_amount || 0) > 0 ? "#10B981" : "#6B7280", fontFamily: "monospace", whiteSpace: "nowrap" }}>
                            +₹{Number(row.commission_amount || 0).toFixed(2)}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("gst_fee") && (
                          <TableCell sx={{ fontSize: "12px", textAlign: "right", color: "#4B5563", fontFamily: "monospace", whiteSpace: "nowrap" }}>
                            ₹{(Number(row.gst_amount || 0) + Number(row.service_fee || 0)).toFixed(2)}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("total_debit_amount") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 700, textAlign: "right", color: "#2563EB", fontFamily: "monospace", whiteSpace: "nowrap" }}>
                            ₹{Number(row.total_debit_amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("operator_ref") && (
                          <TableCell sx={{ fontSize: "12px", fontFamily: "monospace", color: "#374151", whiteSpace: "nowrap" }}>
                            <Tooltip title={row.operator_ref || "--"}>
                              <span style={{ maxWidth: 140, overflow: "hidden", textOverflow: "ellipsis", display: "inline-block" }}>
                                {row.operator_ref || "--"}
                              </span>
                            </Tooltip>
                          </TableCell>
                        )}

                        {!hiddenColumns.has("status") && (
                          <TableCell sx={{ whiteSpace: "nowrap" }}>
                            <Stack spacing={0.3}>
                              <Chip
                                label={stBadge.label}
                                size="small"
                                sx={{
                                  width: "fit-content",
                                  fontWeight: 800,
                                  fontSize: "10.5px",
                                  height: 22,
                                  color: stBadge.color,
                                  bgcolor: stBadge.bg,
                                  border: stBadge.border,
                                }}
                              />
                              {row.reversal_txn_id && (
                                <Typography sx={{ fontSize: "10px", color: "#7C3AED", fontFamily: "monospace", fontWeight: 700 }}>
                                  Rev: {row.reversal_txn_id}
                                </Typography>
                              )}
                            </Stack>
                          </TableCell>
                        )}

                        {!hiddenColumns.has("date_time") && (
                          <TableCell sx={{ fontSize: "11.5px", whiteSpace: "nowrap" }}>
                            <Typography sx={{ fontSize: "12px", color: "#111827", fontWeight: 600 }}>
                              {row.date || dt.date}
                            </Typography>
                            <Typography sx={{ fontSize: "10.5px", color: "#6B7280" }}>
                              {row.time || dt.time}
                            </Typography>
                          </TableCell>
                        )}

                        <TableCell sx={{ textAlign: "center", pr: 2, whiteSpace: "nowrap" }} onClick={(e) => e.stopPropagation()}>
                          <Box sx={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 0.4 }}>
                            {row.status === "PENDING" && (
                              <Tooltip title="Sync Pending Status">
                                <IconButton
                                  size="small"
                                  disabled={syncingOrderId === row.order_id}
                                  onClick={(e) => void handleSyncPendingStatus(row, e)}
                                >
                                  <RefreshIcon
                                    sx={{
                                      fontSize: 16,
                                      color: "#D97706",
                                      animation: syncingOrderId === row.order_id ? "spin 0.8s linear infinite" : "none",
                                    }}
                                  />
                                </IconButton>
                              </Tooltip>
                            )}
                            <Tooltip title="View Recharge Breakdown">
                              <IconButton size="small" onClick={() => openDetailsBreakdown(row)}>
                                <VisibilityIcon sx={{ fontSize: 16, color: "#059669" }} />
                              </IconButton>
                            </Tooltip>
                            <Tooltip title="View Recharge Receipt">
                              <IconButton size="small" onClick={(e) => openReceiptModal(row, e)}>
                                <PrintIcon sx={{ fontSize: 16, color: "#2563EB" }} />
                              </IconButton>
                            </Tooltip>
                          </Box>
                        </TableCell>
                      </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableContainer>

          {hasLoaded && items.length > 0 && footerTotals && (
            <Box
              sx={{
                p: 1.5,
                px: 2,
                bgcolor: "#F9FAFB",
                borderTop: "1px solid #E5E7EB",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: 1,
              }}
            >
              <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#374151" }}>
                Filtered Total: <strong style={{ color: "#059669" }}>{footerTotals.total_transactions} Orders</strong>
              </Typography>
              <Stack direction="row" spacing={2.5} sx={{ flexWrap: "wrap" }}>
                <Typography sx={{ fontSize: "12px", color: "#4B5563" }}>
                  Volume:{" "}
                  <strong style={{ color: "#111827" }}>
                    ₹{Number(footerTotals.total_volume || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </strong>
                </Typography>
                <Typography sx={{ fontSize: "12px", color: "#4B5563" }}>
                  Commission:{" "}
                  <strong style={{ color: "#10B981" }}>
                    +₹{Number(footerTotals.total_commission || 0).toFixed(2)}
                  </strong>
                </Typography>
                <Typography sx={{ fontSize: "12px", color: "#4B5563" }}>
                  GST &amp; Fee:{" "}
                  <strong style={{ color: "#4B5563" }}>
                    ₹{(Number(footerTotals.total_gst || 0) + Number(footerTotals.total_service_fee || 0)).toFixed(2)}
                  </strong>
                </Typography>
                <Typography sx={{ fontSize: "12px", color: "#4B5563" }}>
                  Wallet Debit:{" "}
                  <strong style={{ color: "#2563EB" }}>
                    ₹{Number(footerTotals.total_debit_amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </strong>
                </Typography>
              </Stack>
            </Box>
          )}

          <TablePagination
            component="div"
            count={hasLoaded ? totalRecords : 0}
            page={page}
            onPageChange={(_, newPage) => {
              setPage(newPage);
              void executeReportFetch(newPage, rowsPerPage);
            }}
            rowsPerPage={rowsPerPage}
            onRowsPerPageChange={(e) => {
              const newLimit = parseInt(e.target.value, 10);
              setRowsPerPage(newLimit);
              setPage(0);
              void executeReportFetch(0, newLimit);
            }}
            rowsPerPageOptions={[10, 25, 50, 100]}
            sx={{ borderTop: "1px solid #E5E7EB" }}
          />
        </Paper>
      </Box>

      {/* ── 6. MOBILE RESPONSIVE CARDS VIEW ── */}
      <Box sx={{ display: { xs: "block", md: "none" } }}>
        {isLoading ? (
          <Stack spacing={1.5}>
            {[1, 2, 3].map((k) => (
              <Skeleton key={k} variant="rounded" height={140} sx={{ borderRadius: "12px" }} />
            ))}
          </Stack>
        ) : items.length === 0 ? (
          <Paper elevation={0} sx={{ p: 4, textAlign: "center", borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
            <Typography sx={{ fontWeight: 700, color: "#6B7280" }}>
              No Mobile Recharge transactions found
            </Typography>
          </Paper>
        ) : (
          <Stack spacing={1.5}>
            {items.map((row) => {
              const stBadge = getStatusBadge(row.status);
              const dt = formatDateTime(row.created_at || row.date_time);
              return (
                <Paper
                  key={row.order_id}
                  elevation={0}
                  onClick={() => openDetailsBreakdown(row)}
                  sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB", cursor: "pointer" }}
                >
                  <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mb: 1 }}>
                    <Box>
                      <Typography sx={{ fontSize: "12px", fontWeight: 800, color: "#111827", fontFamily: "monospace" }}>
                        {row.order_id}
                      </Typography>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>
                        {row.date || dt.date} · {row.time || dt.time}
                      </Typography>
                      {isAdmin && (
                        <Typography sx={{ fontSize: "10.5px", color: "#4B5563", mt: 0.2 }}>
                          {getDisplayRetailerName(row)} · Retailer ID: {row.retailer_code || "--"}
                        </Typography>
                      )}
                    </Box>
                    <Chip
                      label={stBadge.label}
                      size="small"
                      sx={{ fontSize: "10px", height: 20, color: stBadge.color, bgcolor: stBadge.bg, border: stBadge.border, fontWeight: 800 }}
                    />
                  </Stack>

                  <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ mt: 1.5 }}>
                    <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                      <OperatorLogo operatorCode={row.operator_code} operatorName={row.operator_name} logoUrl={row.logo_url} size="sm" />
                      <Box>
                        <Typography sx={{ fontSize: "12.5px", fontWeight: 700, color: "#111827" }}>
                          {row.operator_name} ({row.service_mode})
                        </Typography>
                        <Typography sx={{ fontSize: "11px", fontFamily: "monospace", color: "#6B7280" }}>
                          {row.mobile_number || row.masked_mobile}
                        </Typography>
                      </Box>
                    </Box>
                    <Box sx={{ textAlign: "right" }}>
                      <Typography sx={{ fontSize: "15px", fontWeight: 900, color: "#111827", fontFamily: "monospace" }}>
                        ₹{Number(row.recharge_amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                      </Typography>
                      <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "#10B981", fontFamily: "monospace" }}>
                        Comm: +₹{Number(row.commission_amount || 0).toFixed(2)}
                      </Typography>
                    </Box>
                  </Stack>

                  <Divider sx={{ my: 1.2 }} />
                  <Stack direction="row" alignItems="center" justifyContent="space-between">
                    <Typography sx={{ fontSize: "11px", color: "#4B5563", fontFamily: "monospace" }}>
                      Ref: {row.operator_ref || "--"}
                    </Typography>
                    <Button
                      size="small"
                      onClick={(e) => {
                        e.stopPropagation();
                        openReceiptModal(row, e);
                      }}
                      sx={{ fontSize: "11px", textTransform: "none", color: "#059669", fontWeight: 700 }}
                    >
                      Receipt →
                    </Button>
                  </Stack>
                </Paper>
              );
            })}
            <Paper elevation={0} sx={{ borderRadius: "12px", border: "1px solid #E5E7EB" }}>
              <TablePagination
                component="div"
                count={hasLoaded ? totalRecords : 0}
                page={page}
                onPageChange={(_, newPage) => {
                  setPage(newPage);
                  void executeReportFetch(newPage, rowsPerPage);
                }}
                rowsPerPage={rowsPerPage}
                onRowsPerPageChange={(e) => {
                  const newLimit = parseInt(e.target.value, 10);
                  setRowsPerPage(newLimit);
                  setPage(0);
                  void executeReportFetch(0, newLimit);
                }}
                rowsPerPageOptions={[10, 25, 50]}
              />
            </Paper>
          </Stack>
        )}
      </Box>

      {/* ── 7. FILTER POPOVERS & MENUS ── */}
      <Popover
        anchorEl={orderIdAnchorEl}
        open={Boolean(orderIdAnchorEl)}
        onClose={() => setOrderIdAnchorEl(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "left" }}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 280, p: 2, boxShadow: "0 8px 24px rgba(0,0,0,0.12)" } } }}
      >
        <Typography sx={{ fontSize: "12px", fontWeight: 800, color: brandPrimary, mb: 1, textTransform: "uppercase" }}>
          Filter by Order ID
        </Typography>
        <TextField
          fullWidth
          size="small"
          placeholder="e.g. RCG..."
          value={orderIdFilter}
          onChange={(e) => setOrderIdFilter(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              setOrderIdAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { orderId: orderIdFilter });
            }
          }}
          sx={{ mb: 1.5, "& input": { fontSize: "12px", fontFamily: "monospace" } }}
        />
        <Stack direction="row" spacing={1}>
          <Button
            fullWidth
            size="small"
            variant="contained"
            onClick={() => {
              setOrderIdAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { orderId: orderIdFilter });
            }}
            sx={{ bgcolor: brandPrimary, color: "#FFFFFF", fontWeight: 700, textTransform: "none", "&:hover": { bgcolor: brandSecondary } }}
          >
            Apply Filter
          </Button>
          <Button
            fullWidth
            size="small"
            variant="outlined"
            onClick={() => {
              setOrderIdFilter("");
              setOrderIdAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { orderId: "" });
            }}
            sx={{ color: "#6B7280", borderColor: "#D1D5DB", textTransform: "none" }}
          >
            Clear
          </Button>
        </Stack>
      </Popover>

      <Popover
        anchorEl={mobileAnchorEl}
        open={Boolean(mobileAnchorEl)}
        onClose={() => setMobileAnchorEl(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "left" }}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 280, p: 2, boxShadow: "0 8px 24px rgba(0,0,0,0.12)" } } }}
      >
        <Typography sx={{ fontSize: "12px", fontWeight: 800, color: brandPrimary, mb: 1, textTransform: "uppercase" }}>
          Filter by Mobile Number
        </Typography>
        <TextField
          fullWidth
          size="small"
          placeholder="Last 4 digits or full number"
          value={mobileFilter}
          onChange={(e) => setMobileFilter(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              setMobileAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { mobile: mobileFilter });
            }
          }}
          sx={{ mb: 1.5, "& input": { fontSize: "12px", fontFamily: "monospace" } }}
        />
        <Stack direction="row" spacing={1}>
          <Button
            fullWidth
            size="small"
            variant="contained"
            onClick={() => {
              setMobileAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { mobile: mobileFilter });
            }}
            sx={{ bgcolor: brandPrimary, color: "#FFFFFF", fontWeight: 700, textTransform: "none", "&:hover": { bgcolor: brandSecondary } }}
          >
            Apply Filter
          </Button>
          <Button
            fullWidth
            size="small"
            variant="outlined"
            onClick={() => {
              setMobileFilter("");
              setMobileAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { mobile: "" });
            }}
            sx={{ color: "#6B7280", borderColor: "#D1D5DB", textTransform: "none" }}
          >
            Clear
          </Button>
        </Stack>
      </Popover>

      <Menu
        anchorEl={serviceAnchorEl}
        open={Boolean(serviceAnchorEl)}
        onClose={() => setServiceAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 185, p: 0.5 } } }}
      >
        {[
          { key: "ALL", label: "All Services" },
          { key: "PREPAID", label: "Prepaid Recharge" },
          { key: "POSTPAID", label: "Postpaid Bill Pay" },
        ].map((s) => (
          <MenuItem
            key={s.key}
            onClick={() => {
              setServiceModeFilter(s.key);
              setServiceAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { serviceMode: s.key });
            }}
            sx={{ fontSize: "12px", fontWeight: serviceModeFilter === s.key ? 800 : 500 }}
          >
            {s.label}
          </MenuItem>
        ))}
      </Menu>

      <Menu
        anchorEl={operatorAnchorEl}
        open={Boolean(operatorAnchorEl)}
        onClose={() => setOperatorAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 240, p: 0.5, maxHeight: 340 } } }}
      >
        <MenuItem
          onClick={() => {
            setOperatorFilter("ALL");
            setOperatorAnchorEl(null);
            setPage(0);
            void executeReportFetch(0, rowsPerPage, { operatorCode: "ALL" });
          }}
          sx={{ fontSize: "12px", fontWeight: operatorFilter === "ALL" ? 800 : 500 }}
        >
          All Operators
        </MenuItem>
        {uniqueOperatorFilters.map((op) => (
          <MenuItem
            key={op.value}
            onClick={() => {
              setOperatorFilter(op.value);
              setOperatorAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { operatorCode: op.value });
            }}
            sx={{ fontSize: "12px", fontWeight: operatorFilter === op.value ? 800 : 500, gap: 1 }}
          >
            <OperatorLogo operatorCode={op.value} operatorName={op.operator_name} logoUrl={op.logo_url} size="xs" />
            <span>{op.label}</span>
          </MenuItem>
        ))}
      </Menu>

      <Menu
        anchorEl={statusAnchorEl}
        open={Boolean(statusAnchorEl)}
        onClose={() => setStatusAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 180, p: 0.5 } } }}
      >
        {[
          { key: "ALL", label: "All Statuses" },
          { key: "SUCCESS", label: "Success" },
          { key: "PENDING", label: "Pending" },
          { key: "FAILED", label: "Failed" },
          { key: "REVERSED", label: "Reversed" },
        ].map((s) => (
          <MenuItem
            key={s.key}
            onClick={() => {
              setStatusFilter(s.key);
              setStatusAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { status: s.key });
            }}
            sx={{ fontSize: "12px", fontWeight: statusFilter === s.key ? 800 : 500 }}
          >
            {s.label}
          </MenuItem>
        ))}
      </Menu>

      {isAdmin && (
        <>
          <Menu
            anchorEl={companyAnchorEl}
            open={Boolean(companyAnchorEl)}
            onClose={() => setCompanyAnchorEl(null)}
            slotProps={{ paper: { sx: { borderRadius: "12px", width: 250, p: 0.5, maxHeight: 340 } } }}
          >
            <MenuItem
              onClick={() => {
                setCompanyFilter("DEFAULT");
                setRetailerFilter("ALL");
                setCompanyAnchorEl(null);
                setPage(0);
                void executeReportFetch(0, rowsPerPage, { companyRefId: "DEFAULT", retailerRefId: "ALL" });
              }}
              sx={{ fontSize: "12px", fontWeight: companyFilter === "DEFAULT" ? 800 : 500 }}
            >
              Active Domain Company
            </MenuItem>
            {companyOptions.length > 1 && (
              <MenuItem
                onClick={() => {
                  setCompanyFilter("ALL");
                  setRetailerFilter("ALL");
                  setCompanyAnchorEl(null);
                  setPage(0);
                  void executeReportFetch(0, rowsPerPage, { companyRefId: "ALL", retailerRefId: "ALL" });
                }}
                sx={{ fontSize: "12px", fontWeight: companyFilter === "ALL" ? 800 : 500 }}
              >
                All Authorized Companies
              </MenuItem>
            )}
            {companyOptions.map((c) => (
              <MenuItem
                key={c.value}
                onClick={() => {
                  setCompanyFilter(c.value);
                  setRetailerFilter("ALL");
                  setCompanyAnchorEl(null);
                  setPage(0);
                  void executeReportFetch(0, rowsPerPage, { companyRefId: c.value, retailerRefId: "ALL" });
                }}
                sx={{ fontSize: "12px", fontWeight: companyFilter === c.value ? 800 : 500 }}
              >
                {c.label}
              </MenuItem>
            ))}
          </Menu>

          <Menu
            anchorEl={retailerAnchorEl}
            open={Boolean(retailerAnchorEl)}
            onClose={() => setRetailerAnchorEl(null)}
            slotProps={{ paper: { sx: { borderRadius: "12px", width: 260, p: 0.5, maxHeight: 340 } } }}
          >
            <MenuItem
              onClick={() => {
                setRetailerFilter("ALL");
                setRetailerAnchorEl(null);
                setPage(0);
                void executeReportFetch(0, rowsPerPage, { retailerRefId: "ALL" });
              }}
              sx={{ fontSize: "12px", fontWeight: retailerFilter === "ALL" ? 800 : 500 }}
            >
              All Retailers
            </MenuItem>
            {retailerOptions.map((r) => (
              <MenuItem
                key={r.value}
                onClick={() => {
                  setRetailerFilter(r.value);
                  setRetailerAnchorEl(null);
                  setPage(0);
                  void executeReportFetch(0, rowsPerPage, { retailerRefId: r.value });
                }}
                sx={{ fontSize: "12px", fontWeight: retailerFilter === r.value ? 800 : 500 }}
              >
                {r.label}
              </MenuItem>
            ))}
          </Menu>

          <Menu
            anchorEl={modeAnchorEl}
            open={Boolean(modeAnchorEl)}
            onClose={() => setModeAnchorEl(null)}
            slotProps={{ paper: { sx: { borderRadius: "12px", width: 175, p: 0.5 } } }}
          >
            {[
              { key: "ALL", label: "All Modes" },
              { key: "LIVE", label: "Live Vendor" },
              { key: "MOCK", label: "Dev / Mock" },
            ].map((m) => (
              <MenuItem
                key={m.key}
                onClick={() => {
                  setExecutionModeFilter(m.key);
                  setModeAnchorEl(null);
                  setPage(0);
                  void executeReportFetch(0, rowsPerPage, { executionMode: m.key });
                }}
                sx={{ fontSize: "12px", fontWeight: executionModeFilter === m.key ? 800 : 500 }}
              >
                {m.label}
              </MenuItem>
            ))}
          </Menu>
        </>
      )}

      {/* Custom Date Range Dialog */}
      <Dialog
        open={customDateOpen}
        onClose={() => setCustomDateOpen(false)}
        slotProps={{ paper: { sx: { borderRadius: "14px", p: 1, width: 340 } } }}
      >
        <DialogTitle sx={{ fontWeight: 800, fontSize: "15px" }}>Select Custom Date Range</DialogTitle>
        <DialogContent sx={{ display: "flex", flexDirection: "column", gap: 1.5, pt: "8px !important" }}>
          <TextField
            label="From Date"
            type="date"
            size="small"
            InputLabelProps={{ shrink: true }}
            value={customFrom}
            onChange={(e) => setCustomFrom(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleApplyCustomDates();
            }}
          />
          <TextField
            label="To Date"
            type="date"
            size="small"
            InputLabelProps={{ shrink: true }}
            value={customTo}
            onChange={(e) => setCustomTo(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleApplyCustomDates();
            }}
          />
        </DialogContent>
        <DialogActions sx={{ p: 2, pt: 0 }}>
          <Button onClick={() => setCustomDateOpen(false)} sx={{ textTransform: "none" }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            onClick={handleApplyCustomDates}
            sx={{ bgcolor: brandPrimary, color: "#FFFFFF", textTransform: "none", fontWeight: 800, "&:hover": { bgcolor: brandSecondary } }}
          >
            Apply Range
          </Button>
        </DialogActions>
      </Dialog>

      {/* ── 8. TRANSACTION BREAKDOWN MODAL (RECHARGE-SPECIFIC) ── */}
      <Dialog
        open={breakdownModalOpen}
        onClose={() => setBreakdownModalOpen(false)}
        maxWidth="sm"
        fullWidth
        slotProps={{
          paper: {
            sx: {
              borderRadius: "16px",
              p: 0,
              bgcolor: "#FFFFFF",
              overflow: "hidden",
              boxShadow: "0 20px 48px rgba(0,0,0,0.18)",
            },
          },
        }}
      >
        {selectedTxn && (
          <Box>
            <Box
              sx={{
                p: 2.2,
                px: 3,
                borderBottom: "1px solid #E5E7EB",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                bgcolor: "#FFFFFF",
              }}
            >
              <Box sx={{ display: "flex", alignItems: "center" }}>
                {branding?.logo_url ? (
                  <Box
                    component="img"
                    src={branding.logo_url}
                    alt={branding.display_name || "Logo"}
                    sx={{ height: 28, maxWidth: 140, objectFit: "contain" }}
                  />
                ) : (
                  <Typography sx={{ fontWeight: 900, fontSize: "20px", color: "#059669", letterSpacing: "-0.5px" }}>
                    {branding?.display_name || "RECHARGE"}
                  </Typography>
                )}
              </Box>
              <Typography sx={{ fontWeight: 800, fontSize: "16px", color: "#111827" }}>
                Recharge Breakdown
              </Typography>
              <IconButton size="small" onClick={() => setBreakdownModalOpen(false)} sx={{ color: "#6B7280" }}>
                <CloseIcon sx={{ fontSize: 20 }} />
              </IconButton>
            </Box>

            <Box sx={{ p: 3, maxHeight: "75vh", overflowY: "auto", display: "flex", flexDirection: "column", gap: 2 }}>
              {/* Card 1: Recharge Summary */}
              <Paper elevation={0} sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1.5 }}>
                  <SmartphoneIcon sx={{ color: "#059669", fontSize: 18 }} />
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#111827" }}>
                    Transaction Summary
                  </Typography>
                  {loadingDetail && (
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Updating...</Typography>
                  )}
                </Stack>

                <Stack direction="row" justifyContent="space-between" alignItems="flex-start">
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280", fontWeight: 600 }}>Order ID</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 800, fontFamily: "monospace", color: "#111827" }}>
                      {selectedTxn.order_id}
                    </Typography>
                  </Box>
                  <Box sx={{ textAlign: "right" }}>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280", fontWeight: 600, mb: 0.3 }}>Status</Typography>
                    <Chip
                      label={getStatusBadge(selectedTxn.status).label}
                      size="small"
                      sx={{
                        fontWeight: 800,
                        fontSize: "10.5px",
                        height: 22,
                        color: getStatusBadge(selectedTxn.status).color,
                        bgcolor: getStatusBadge(selectedTxn.status).bg,
                        border: getStatusBadge(selectedTxn.status).border,
                      }}
                    />
                  </Box>
                </Stack>

                <Typography sx={{ fontSize: "24px", fontWeight: 900, color: "#111827", mt: 1.5, lineHeight: 1.1 }}>
                  ₹{Number(selectedTxn.recharge_amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                </Typography>
                <Typography sx={{ fontSize: "11.5px", color: "#6B7280", mt: 0.5 }}>
                  Operator Ref: {selectedTxn.operator_ref || "--"}
                  {isAdmin && selectedTxn.vendor_txn_id ? ` · TID: ${selectedTxn.vendor_txn_id}` : ""}
                  {selectedTxn.execution_environment ? ` · Env: ${selectedTxn.execution_environment}` : ""}
                  {selectedTxn.is_mock
                    ? ` · MOCK${selectedTxn.mock_scenario ? ` (${selectedTxn.mock_scenario})` : ""}`
                    : selectedTxn.execution_mode
                    ? ` · ${selectedTxn.execution_mode}`
                    : ""}
                </Typography>
                {(selectedTxn.customer_message || selectedTxn.status_message) && (
                  <Typography sx={{ fontSize: "11.5px", color: "#4B5563", mt: 0.8 }}>
                    <strong>Description:</strong> {selectedTxn.customer_message || selectedTxn.status_message}
                  </Typography>
                )}
              </Paper>

              {isAdmin && (
                <Paper elevation={0} sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                  <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1.5 }}>
                    <BusinessIcon sx={{ color: "#059669", fontSize: 18 }} />
                    <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#111827" }}>
                      Company &amp; Retailer Scope
                    </Typography>
                  </Stack>
                  <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1.5 }}>
                    <Box>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Company / Domain</Typography>
                      <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#111827" }}>
                        {selectedTxn.company_name || `Company #${selectedTxn.cmp_ref_id}`}
                        {selectedTxn.company_code ? ` (${selectedTxn.company_code})` : ""}
                      </Typography>
                    </Box>
                    <Box>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Retailer Name &amp; ID</Typography>
                      <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#111827" }}>
                        {getDisplayRetailerName(selectedTxn)}
                      </Typography>
                      <Typography sx={{ fontSize: "11px", fontFamily: "monospace", color: "#6B7280" }}>
                        Retailer ID: {selectedTxn.retailer_code || "--"}
                      </Typography>
                    </Box>
                  </Box>
                </Paper>
              )}

              {/* Card 2: Operator & Subscriber Details */}
              <Paper elevation={0} sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1.5 }}>
                  <OperatorLogo
                    operatorCode={selectedTxn.operator_code}
                    operatorName={selectedTxn.operator_name}
                    logoUrl={selectedTxn.logo_url}
                    size="xs"
                  />
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#111827" }}>
                    Operator &amp; Subscriber Details
                  </Typography>
                </Stack>

                <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1.5 }}>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Service Type</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#111827" }}>
                      {selectedTxn.service_mode}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Operator</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#111827" }}>
                      {selectedTxn.operator_name}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Mobile Number</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 700, fontFamily: "monospace", color: "#111827" }}>
                      {selectedTxn.mobile_number || selectedTxn.masked_mobile || "--"}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Circle</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 700, color: "#111827" }}>
                      {selectedTxn.circle_name || "--"}
                    </Typography>
                  </Box>
                  {selectedTxn.plan_description && (
                    <Box sx={{ gridColumn: "span 2" }}>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>
                        Plan Details ({selectedTxn.plan_validity || selectedTxn.plan_category || "Prepaid"})
                      </Typography>
                      <Typography sx={{ fontSize: "12px", color: "#374151" }}>
                        {selectedTxn.plan_description}
                      </Typography>
                    </Box>
                  )}
                  {selectedTxn.consumer_name && (
                    <Box>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Consumer Name</Typography>
                      <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#111827" }}>
                        {selectedTxn.consumer_name}
                      </Typography>
                    </Box>
                  )}
                  {selectedTxn.bill_date && (
                    <Box>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Bill / Due Date</Typography>
                      <Typography sx={{ fontSize: "12px", color: "#374151" }}>
                        {selectedTxn.bill_date}
                        {selectedTxn.due_date ? ` / ${selectedTxn.due_date}` : ""}
                      </Typography>
                    </Box>
                  )}
                </Box>
              </Paper>

              {/* Card 3: Financial & Accounting Breakdown */}
              <Paper elevation={0} sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                <Stack direction="row" alignItems="center" spacing={1} sx={{ mb: 1.5 }}>
                  <BarChartIcon sx={{ color: "#059669", fontSize: 18 }} />
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#111827" }}>
                    Wallet &amp; Commission Breakdown
                  </Typography>
                </Stack>

                <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1.5, mb: 1.5 }}>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Principal Amount</Typography>
                    <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#111827" }}>
                      ₹{Number(selectedTxn.recharge_amount || 0).toFixed(2)}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Service Fee &amp; GST</Typography>
                    <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#111827" }}>
                      ₹{Number(selectedTxn.service_fee || 0).toFixed(2)} + ₹{Number(selectedTxn.gst_amount || 0).toFixed(2)}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Wallet Debit Amount</Typography>
                    <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#2563EB" }}>
                      ₹{Number(selectedTxn.total_debit_amount || 0).toFixed(2)}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Wallet Debit Txn ID</Typography>
                    <Typography sx={{ fontSize: "11.5px", fontFamily: "monospace", color: "#374151" }}>
                      {selectedTxn.wallet_debit_txn_id || "--"}
                    </Typography>
                  </Box>
                  {isAdmin && (
                    <>
                      <Box>
                        <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Vendor Comm / GST</Typography>
                        <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#374151" }}>
                          ₹{Number(selectedTxn.vendor_commission_amount || 0).toFixed(2)} / ₹{Number(selectedTxn.vendor_gst_amount || 0).toFixed(2)}
                        </Typography>
                      </Box>
                      <Box>
                        <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Company Comm / GST</Typography>
                        <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#374151" }}>
                          ₹{Number(selectedTxn.company_commission_amount || 0).toFixed(2)} / ₹{Number(selectedTxn.company_gst_amount || 0).toFixed(2)}
                        </Typography>
                      </Box>
                    </>
                  )}
                </Box>

                <Box
                  sx={{
                    bgcolor: "rgba(16, 185, 129, 0.12)",
                    border: "1px solid rgba(16, 185, 129, 0.25)",
                    borderRadius: "8px",
                    px: 1.5,
                    py: 1,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                  }}
                >
                  <Stack direction="row" alignItems="center" spacing={1}>
                    <AccountBalanceWalletIcon sx={{ fontSize: 16, color: "#059669" }} />
                    <Typography sx={{ fontSize: "12px", fontWeight: 800, color: "#059669" }}>
                      Commission Credited
                    </Typography>
                  </Stack>
                  <Typography sx={{ fontSize: "13.5px", fontWeight: 900, color: "#059669" }}>
                    +₹{Number(selectedTxn.commission_amount || 0).toFixed(2)}
                  </Typography>
                </Box>

                {(selectedTxn.reversal_txn_id || selectedTxn.status === "REVERSED") && (
                  <Box
                    sx={{
                      mt: 1.2,
                      bgcolor: "rgba(124, 58, 237, 0.08)",
                      border: "1px solid rgba(124, 58, 237, 0.25)",
                      borderRadius: "8px",
                      px: 1.5,
                      py: 1,
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                    }}
                  >
                    <Stack direction="row" alignItems="center" spacing={1}>
                      <ReplayIcon sx={{ fontSize: 16, color: "#7C3AED" }} />
                      <Typography sx={{ fontSize: "12px", fontWeight: 800, color: "#7C3AED" }}>
                        Reversal Ref: {selectedTxn.reversal_txn_id || "REVERSED"}
                      </Typography>
                    </Stack>
                    <Typography sx={{ fontSize: "13px", fontWeight: 900, color: "#7C3AED" }}>
                      +₹{Number(selectedTxn.reversal_amount ?? selectedTxn.total_debit_amount ?? 0).toFixed(2)}
                    </Typography>
                  </Box>
                )}
              </Paper>
            </Box>

            <Box
              sx={{
                p: 2,
                px: 3,
                bgcolor: "#F9FAFB",
                borderTop: "1px solid #E5E7EB",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                flexWrap: "wrap",
                gap: 1.2,
              }}
            >
              <Button
                variant="outlined"
                startIcon={<PrintIcon sx={{ fontSize: 16 }} />}
                onClick={() => setReceiptDialogOpen(true)}
                sx={{
                  color: "#059669",
                  borderColor: "#059669",
                  fontWeight: 700,
                  fontSize: "12px",
                  textTransform: "none",
                  borderRadius: "8px",
                  bgcolor: "#FFFFFF",
                }}
              >
                Print Receipt
              </Button>
              <Button
                variant="outlined"
                startIcon={<ShareIcon sx={{ fontSize: 16 }} />}
                onClick={() => void handleShareReceipt(selectedTxn)}
                sx={{
                  color: "#059669",
                  borderColor: "#059669",
                  fontWeight: 700,
                  fontSize: "12px",
                  textTransform: "none",
                  borderRadius: "8px",
                  bgcolor: "#FFFFFF",
                }}
              >
                Share Receipt
              </Button>
              <Button
                variant="contained"
                startIcon={<PrintIcon sx={{ fontSize: 16 }} />}
                onClick={() => handlePrintVerifiedReceipt(selectedTxn)}
                sx={{
                  bgcolor: "#059669",
                  color: "#FFFFFF",
                  fontWeight: 800,
                  fontSize: "12px",
                  textTransform: "none",
                  borderRadius: "8px",
                  "&:hover": { bgcolor: "#047857" },
                }}
              >
                Print Verified Receipt
              </Button>
            </Box>
          </Box>
        )}
      </Dialog>

      {/* ── 9. UNIFIED MOBILE RECHARGE RECEIPT MODAL (SHARE / PDF / QR) ── */}
      <MobileRechargeReceiptModal
        open={receiptDialogOpen}
        transaction={selectedTxn}
        onClose={() => setReceiptDialogOpen(false)}
      />
    </Box>
  );
};

export default RetailerRechargeReport;
