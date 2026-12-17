"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  Breadcrumbs,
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
import Link from "next/link";

import AccountBalanceWalletIcon from "@mui/icons-material/AccountBalanceWallet";
import ArrowDropDownIcon from "@mui/icons-material/ArrowDropDown";
import BarChartIcon from "@mui/icons-material/BarChart";
import BusinessIcon from "@mui/icons-material/Business";
import CalendarMonthIcon from "@mui/icons-material/CalendarMonth";
import CancelIcon from "@mui/icons-material/Cancel";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ClearIcon from "@mui/icons-material/Clear";
import CloseIcon from "@mui/icons-material/Close";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import DownloadIcon from "@mui/icons-material/Download";
import FileDownloadIcon from "@mui/icons-material/FileDownload";
import FullscreenIcon from "@mui/icons-material/Fullscreen";
import FullscreenExitIcon from "@mui/icons-material/FullscreenExit";
import HourglassTopIcon from "@mui/icons-material/HourglassTop";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import PrintIcon from "@mui/icons-material/Print";
import ReceiptLongIcon from "@mui/icons-material/ReceiptLong";
import RefreshIcon from "@mui/icons-material/Refresh";
import ReplayIcon from "@mui/icons-material/Replay";
import SearchIcon from "@mui/icons-material/Search";
import ShareIcon from "@mui/icons-material/Share";
import StorefrontIcon from "@mui/icons-material/Storefront";
import TableChartIcon from "@mui/icons-material/TableChart";
import TableRowsIcon from "@mui/icons-material/TableRows";
import ViewColumnIcon from "@mui/icons-material/ViewColumn";
import VisibilityIcon from "@mui/icons-material/Visibility";

import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { UtilityBillerLogo } from "@/components/retailer/UtilityBillerLogo";
import { MobileRechargeReceiptModal } from "@/components/recharge/MobileRechargeReceiptModal";
import { generateUtilityReceiptPdfBlob } from "@/utils/utilityReceiptPdf";
import {
  extractUtilityError,
  utilityBbpsApi,
  type UtilityReportBillerOption,
  type UtilityReportCategoryOption,
  type UtilityReportCompanyOption,
  type UtilityReportDomainOption,
  type UtilityReportRetailerOption,
  type UtilityReportSummary,
  type UtilityTransactionRecord,
} from "@/services/utility-bbps-api";

export interface UtilityTransactionReportProps {
  portalType?: "retailer" | "admin";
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

function formatDateTime(dtStr?: string | null): { date: string; time: string } {
  if (!dtStr) return { date: "--", time: "--" };
  try {
    const dt = new Date(dtStr);
    if (!Number.isNaN(dt.getTime())) {
      return {
        date: dt.toLocaleDateString("en-IN", {
          timeZone: "Asia/Kolkata",
          day: "2-digit",
          month: "short",
          year: "numeric",
        }),
        time: dt.toLocaleTimeString("en-IN", {
          timeZone: "Asia/Kolkata",
          hour: "2-digit",
          minute: "2-digit",
          hour12: true,
        }),
      };
    }
    return { date: dtStr, time: "" };
  } catch {
    return { date: dtStr || "--", time: "" };
  }
}

function formatDisplayDateRange(from: string, to: string, preset: string): string {
  if (preset === "TODAY") {
    return `${new Date().toLocaleDateString("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
    })} (Today)`;
  }
  if (preset === "YESTERDAY") {
    const y = new Date();
    y.setDate(y.getDate() - 1);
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

function getEffectiveStatus(row: UtilityTransactionRecord): string {
  if ((row.reversal_status || "").toUpperCase() === "REVERSED") return "REVERSED";
  const st = (row.bbps_status || "PENDING").toUpperCase();
  if (st === "DEBIT_FAILED") return "FAILED";
  return st;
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

const EMPTY_SUMMARY: UtilityReportSummary = {
  total_transactions: 0,
  successful: 0,
  failed: 0,
  pending: 0,
  reversed: 0,
  total_bill_amount: 0,
  total_convenience_fee: 0,
  total_gst: 0,
  total_charges: 0,
  total_wallet_debit: 0,
};

const inr = (v?: number | null) =>
  `₹${Number(v || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export const UtilityTransactionReport: React.FC<UtilityTransactionReportProps> = ({
  portalType = "retailer",
  title = "Utility / BBPS Transaction Report",
  subtitle = "Unified BBPS Utility Bill Payments, Reconciliation & Receipt Audit History",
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

  const [items, setItems] = useState<UtilityTransactionRecord[]>([]);
  const [summary, setSummary] = useState<UtilityReportSummary>(EMPTY_SUMMARY);
  const [footerTotals, setFooterTotals] = useState<UtilityReportSummary | null>(null);

  const [categoryOptions, setCategoryOptions] = useState<UtilityReportCategoryOption[]>([]);
  const [billerOptions, setBillerOptions] = useState<UtilityReportBillerOption[]>([]);
  const [companyOptions, setCompanyOptions] = useState<UtilityReportCompanyOption[]>([]);
  const [domainOptions, setDomainOptions] = useState<UtilityReportDomainOption[]>([]);
  const [retailerOptions, setRetailerOptions] = useState<UtilityReportRetailerOption[]>([]);

  const [hasLoaded, setHasLoaded] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [totalRecords, setTotalRecords] = useState(0);
  const [lastUpdatedTime, setLastUpdatedTime] = useState("--");

  // Filters
  const [globalSearch, setGlobalSearch] = useState("");
  const [orderIdFilter, setOrderIdFilter] = useState("");
  const [customerRefFilter, setCustomerRefFilter] = useState("");
  const [billRefFilter, setBillRefFilter] = useState("");
  const [providerRefFilter, setProviderRefFilter] = useState("");
  const [companyFilter, setCompanyFilter] = useState("DEFAULT");
  const [domainFilter, setDomainFilter] = useState("ALL");
  const [retailerFilter, setRetailerFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [billerFilter, setBillerFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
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
  const [domainAnchorEl, setDomainAnchorEl] = useState<null | HTMLElement>(null);
  const [retailerAnchorEl, setRetailerAnchorEl] = useState<null | HTMLElement>(null);
  const [orderIdAnchorEl, setOrderIdAnchorEl] = useState<null | HTMLElement>(null);
  const [customerRefAnchorEl, setCustomerRefAnchorEl] = useState<null | HTMLElement>(null);
  const [billRefAnchorEl, setBillRefAnchorEl] = useState<null | HTMLElement>(null);
  const [providerRefAnchorEl, setProviderRefAnchorEl] = useState<null | HTMLElement>(null);
  const [categoryAnchorEl, setCategoryAnchorEl] = useState<null | HTMLElement>(null);
  const [billerAnchorEl, setBillerAnchorEl] = useState<null | HTMLElement>(null);
  const [statusAnchorEl, setStatusAnchorEl] = useState<null | HTMLElement>(null);

  // Detail & Receipt Modals
  const [breakdownModalOpen, setBreakdownModalOpen] = useState(false);
  const [receiptDialogOpen, setReceiptDialogOpen] = useState(false);
  const [selectedTxn, setSelectedTxn] = useState<UtilityTransactionRecord | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [syncingOrderId, setSyncingOrderId] = useState<string | null>(null);
  const [downloadingOrderId, setDownloadingOrderId] = useState<string | null>(null);

  // Toast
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
        customerRef?: string;
        billNumber?: string;
        providerRef?: string;
        search?: string;
        status?: string;
        categoryCode?: string;
        billerId?: string;
        companyRefId?: string;
        domain?: string;
        retailerRefId?: string;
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
        const activeCust = filterOverrides?.customerRef !== undefined ? filterOverrides.customerRef : customerRefFilter;
        const activeBill = filterOverrides?.billNumber !== undefined ? filterOverrides.billNumber : billRefFilter;
        const activeProv = filterOverrides?.providerRef !== undefined ? filterOverrides.providerRef : providerRefFilter;
        const activeSearch = filterOverrides?.search !== undefined ? filterOverrides.search : globalSearch;
        const activeStatus = filterOverrides?.status !== undefined ? filterOverrides.status : statusFilter;
        const activeCat = filterOverrides?.categoryCode !== undefined ? filterOverrides.categoryCode : categoryFilter;
        const activeBiller = filterOverrides?.billerId !== undefined ? filterOverrides.billerId : billerFilter;
        const activeCompany = filterOverrides?.companyRefId !== undefined ? filterOverrides.companyRefId : companyFilter;
        const activeDomain = filterOverrides?.domain !== undefined ? filterOverrides.domain : domainFilter;
        const activeRetailer = filterOverrides?.retailerRefId !== undefined ? filterOverrides.retailerRefId : retailerFilter;

        const data = await utilityBbpsApi.listTransactions(
          {
            page: targetPage + 1,
            limit: targetLimit,
            portal: portalType,
            ...(activeFrom ? { date_from: activeFrom } : {}),
            ...(activeTo ? { date_to: activeTo } : {}),
            ...(activeOrder.trim() ? { order_id: activeOrder.trim() } : {}),
            ...(activeCust.trim() ? { customer_ref: activeCust.trim() } : {}),
            ...(!isAdmin && activeBill.trim() ? { bill_number: activeBill.trim() } : {}),
            ...(isAdmin && activeProv.trim() ? { provider_ref: activeProv.trim() } : {}),
            ...(activeSearch.trim() ? { search: activeSearch.trim() } : {}),
            ...(activeStatus !== "ALL" ? { status: activeStatus } : {}),
            ...(activeCat !== "ALL" ? { category_code: activeCat } : {}),
            ...(activeBiller !== "ALL" ? { biller_id: activeBiller } : {}),
            ...(isAdmin && activeCompany === "ALL" ? { all_companies: true } : {}),
            ...(isAdmin && activeCompany !== "DEFAULT" && activeCompany !== "ALL" && Number.isFinite(Number(activeCompany))
              ? { cmp_ref_id: Number(activeCompany) }
              : {}),
            ...(isAdmin && activeDomain !== "ALL" ? { domain: activeDomain } : {}),
            ...(isAdmin && activeRetailer !== "ALL" && Number.isFinite(Number(activeRetailer))
              ? { retailer_ref_id: Number(activeRetailer) }
              : {}),
            sort_by: targetSortBy,
            sort_dir: targetSortDir,
          },
          { signal: controller.signal }
        );

        if (controller.signal.aborted) return;

        const rawItems = Array.isArray(data.items) ? data.items : [];
        setItems(rawItems);
        setTotalRecords(data.pagination?.total_records ?? data.count ?? rawItems.length);
        setSummary(data.summary ?? EMPTY_SUMMARY);
        setFooterTotals(data.footer_totals ?? data.summary ?? null);

        if (Array.isArray(data.filter_options?.categories)) {
          setCategoryOptions(data.filter_options.categories);
        }
        if (Array.isArray(data.filter_options?.billers)) {
          setBillerOptions(data.filter_options.billers);
        }
        if (isAdmin && Array.isArray(data.filter_options?.companies)) {
          setCompanyOptions(data.filter_options.companies);
        }
        if (isAdmin && Array.isArray(data.filter_options?.domains)) {
          setDomainOptions(data.filter_options.domains);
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
        setErrorMessage(extractUtilityError(err, "Failed to load Utility / BBPS Transaction Report."));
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
      customerRefFilter,
      billRefFilter,
      providerRefFilter,
      globalSearch,
      statusFilter,
      categoryFilter,
      billerFilter,
      companyFilter,
      domainFilter,
      retailerFilter,
      isAdmin,
      portalType,
      sortBy,
      sortDir,
    ]
  );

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
    setCustomerRefFilter("");
    setBillRefFilter("");
    setProviderRefFilter("");
    setCompanyFilter("DEFAULT");
    setDomainFilter("ALL");
    setRetailerFilter("ALL");
    setCategoryFilter("ALL");
    setBillerFilter("ALL");
    setStatusFilter("ALL");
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
      customerRef: "",
      billNumber: "",
      providerRef: "",
      search: "",
      status: "ALL",
      categoryCode: "ALL",
      billerId: "ALL",
      companyRefId: "DEFAULT",
      domain: "ALL",
      retailerRefId: "ALL",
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

  const handleExport = async (fmt: "csv" | "xlsx") => {
    setExportAnchorEl(null);
    try {
      showToast(`Preparing Utility Report ${fmt.toUpperCase()} export...`);
      await utilityBbpsApi.downloadReport(fmt, {
        portal: portalType,
        ...(fromDate ? { date_from: fromDate } : {}),
        ...(toDate ? { date_to: toDate } : {}),
        ...(orderIdFilter.trim() ? { order_id: orderIdFilter.trim() } : {}),
        ...(customerRefFilter.trim() ? { customer_ref: customerRefFilter.trim() } : {}),
        ...(!isAdmin && billRefFilter.trim() ? { bill_number: billRefFilter.trim() } : {}),
        ...(isAdmin && providerRefFilter.trim() ? { provider_ref: providerRefFilter.trim() } : {}),
        ...(globalSearch.trim() ? { search: globalSearch.trim() } : {}),
        ...(statusFilter !== "ALL" ? { status: statusFilter } : {}),
        ...(categoryFilter !== "ALL" ? { category_code: categoryFilter } : {}),
        ...(billerFilter !== "ALL" ? { biller_id: billerFilter } : {}),
        ...(isAdmin && companyFilter === "ALL" ? { all_companies: true } : {}),
        ...(isAdmin && companyFilter !== "DEFAULT" && companyFilter !== "ALL" && Number.isFinite(Number(companyFilter))
          ? { cmp_ref_id: Number(companyFilter) }
          : {}),
        ...(isAdmin && domainFilter !== "ALL" ? { domain: domainFilter } : {}),
        ...(isAdmin && retailerFilter !== "ALL" && Number.isFinite(Number(retailerFilter))
          ? { retailer_ref_id: Number(retailerFilter) }
          : {}),
      });
      showToast(`Utility Report ${fmt.toUpperCase()} exported successfully.`);
    } catch (err: unknown) {
      showToast(extractUtilityError(err, `Unable to export Utility Report ${fmt.toUpperCase()}.`));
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

  const loadDetailedTransactionOnDemand = useCallback(
    async (row: UtilityTransactionRecord) => {
      detailAbortRef.current?.abort();
      const controller = new AbortController();
      detailAbortRef.current = controller;
      setLoadingDetail(true);
      try {
        const res = await utilityBbpsApi.getTransactionDetail(row.order_id, {
          portal: portalType,
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (res?.transaction) {
          setSelectedTxn((prev) =>
            prev && prev.order_id === row.order_id ? { ...prev, ...res.transaction } : res.transaction
          );
        }
      } catch {
        // Keep row snapshot if live detail enrichment fails
      } finally {
        if (!controller.signal.aborted) {
          setLoadingDetail(false);
        }
      }
    },
    [portalType]
  );

  const openDetailsBreakdown = (item: UtilityTransactionRecord) => {
    setSelectedTxn(item);
    setBreakdownModalOpen(true);
    void loadDetailedTransactionOnDemand(item);
  };

  const openReceiptModal = (item: UtilityTransactionRecord, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setSelectedTxn(item);
    setReceiptDialogOpen(true);
    void loadDetailedTransactionOnDemand(item);
  };

  const handleDownloadReceiptPdf = async (item: UtilityTransactionRecord, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    const st = getEffectiveStatus(item);
    if (st === "PENDING" || st === "INITIATED" || st === "PROCESSING") {
      showToast("Receipt download is blocked until pending payment status is verified.");
      return;
    }
    setDownloadingOrderId(item.order_id);
    try {
      const { blob, filename } = await generateUtilityReceiptPdfBlob({
        transaction: item,
        brandName: branding?.display_name || branding?.company_name || "Near4You",
        primaryColor: brandPrimary,
        secondaryColor: brandSecondary,
      });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename || `Utility_Receipt_${item.order_id}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      showToast("Receipt PDF downloaded.");
    } catch (err: unknown) {
      showToast(extractUtilityError(err, "Unable to download receipt PDF."));
    } finally {
      setDownloadingOrderId(null);
    }
  };

  const handleSyncPendingStatus = async (item: UtilityTransactionRecord, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setSyncingOrderId(item.order_id);
    try {
      const res = await utilityBbpsApi.checkStatus(item.order_id);
      if (res?.transaction) {
        showToast(`Status updated: ${getEffectiveStatus(res.transaction)}`);
        setSelectedTxn((prev) => (prev && prev.order_id === item.order_id ? { ...prev, ...res.transaction } : prev));
        void executeReportFetch(page, rowsPerPage);
      }
    } catch (err) {
      showToast(extractUtilityError(err, "Unable to verify pending BBPS status."));
    } finally {
      setSyncingOrderId(null);
    }
  };

  const handleShareReceipt = async (item: UtilityTransactionRecord) => {
    const st = getEffectiveStatus(item);
    const receiptText = [
      `Utility / BBPS Receipt (${branding?.display_name || "Near4You"})`,
      `Order ID: ${item.order_id}`,
      `Category: ${item.category_name} | Biller: ${item.biller_name}`,
      `Customer Ref: ${item.masked_identifier}`,
      `Bill Amount: ₹${Number(item.bill_amount || 0).toFixed(2)} | Total Debit: ₹${Number(item.total_debit || 0).toFixed(2)} | Status: ${st}`,
      item.bbps_operator_id || item.bbps_txn_id ? `Provider Ref: ${item.bbps_operator_id || item.bbps_txn_id}` : "",
    ]
      .filter(Boolean)
      .join("\n");

    if (typeof navigator !== "undefined" && navigator.share) {
      try {
        await navigator.share({
          title: `Utility Receipt - ${item.order_id}`,
          text: receiptText,
        });
        showToast("Receipt details shared successfully!");
        return;
      } catch (err: unknown) {
        if ((err as { name?: string })?.name === "AbortError") return;
      }
    }
    copyToClipboard(receiptText, "Utility receipt summary");
  };

  const visibleBillerOptions = useMemo(() => {
    if (categoryFilter === "ALL") return billerOptions;
    return billerOptions.filter((b) => (b.category_code || "").toUpperCase() === categoryFilter.toUpperCase());
  }, [billerOptions, categoryFilter]);

  const toggleableColumns = useMemo(
    () =>
      isAdmin
        ? [
            { id: "date_time", label: "Transaction Date" },
            { id: "company", label: "Company" },
            { id: "domain", label: "Domain" },
            { id: "retailer_name", label: "Retailer Name" },
            { id: "retailer_code", label: "Retailer Reference" },
            { id: "order_id", label: "Transaction ID" },
            { id: "category", label: "Service Category" },
            { id: "biller", label: "Biller Name" },
            { id: "customer_ref", label: "Customer Reference" },
            { id: "bill_number", label: "Bill Reference" },
            { id: "bill_amount", label: "Bill Amount" },
            { id: "service_charge", label: "Convenience Fee" },
            { id: "gst_amount", label: "GST" },
            { id: "total_debit", label: "Total Debit" },
            { id: "provider_ref", label: "Provider Reference" },
            { id: "status", label: "Transaction Status" },
          ]
        : [
            { id: "date_time", label: "Transaction Date" },
            { id: "order_id", label: "Transaction ID" },
            { id: "category", label: "Service Category" },
            { id: "biller", label: "Biller Name" },
            { id: "customer_ref", label: "Customer Reference" },
            { id: "bill_number", label: "Bill Reference" },
            { id: "bill_amount", label: "Bill Amount" },
            { id: "service_charge", label: "Convenience Fee" },
            { id: "gst_amount", label: "Applicable GST" },
            { id: "total_debit", label: "Total Wallet Debit" },
            { id: "provider_ref", label: "Provider Reference" },
            { id: "status", label: "Transaction Status" },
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
      {/* ── 1. PAGE HEADER & BREADCRUMBS ── */}
      <Box sx={{ mb: 2.5 }}>
        <Breadcrumbs aria-label="breadcrumb" sx={{ mb: 0.75, fontSize: "12px", fontWeight: 600 }}>
          <Link
            href={isAdmin ? "/admin/dashboard" : "/retailer/dashboard"}
            style={{ color: "#6B7280", textDecoration: "none" }}
          >
            {isAdmin ? "Admin Portal" : "Retailer Portal"}
          </Link>
          <Typography sx={{ fontSize: "12px", fontWeight: 600, color: "#6B7280" }}>Reports</Typography>
          <Typography sx={{ fontSize: "12px", fontWeight: 700, color: brandPrimary }}>
            Utility / BBPS Transaction Report
          </Typography>
        </Breadcrumbs>

        <Stack
          direction={{ xs: "column", sm: "row" }}
          spacing={2}
          sx={{
            alignItems: { xs: "flex-start", sm: "center" },
            justifyContent: "space-between",
          }}
        >
          <Box>
            <Stack direction="row" spacing={1.5} sx={{ alignItems: "center" }}>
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
                <ReceiptLongIcon sx={{ fontSize: 22 }} />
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

          <Stack direction="row" spacing={1.5} sx={{ alignItems: "center" }}>
            {outlet?.name && (
              <Chip
                icon={<StorefrontIcon sx={{ fontSize: 16 }} />}
                label={outlet.name}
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

      {/* ── 2. SUMMARY KPI CARDS ── */}
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: {
            xs: "repeat(1, 1fr)",
            sm: "repeat(2, 1fr)",
            lg: isAdmin ? "repeat(3, 1fr)" : "repeat(4, 1fr)",
          },
          gap: { xs: 1.5, md: 2 },
          mb: 2.5,
        }}
      >
        {[
          {
            key: "total",
            title: isAdmin ? "TOTAL TRANSACTIONS" : "TOTAL TRANSACTIONS",
            value: String(summary.total_transactions),
            sub: `${summary.successful} Successful · ${summary.pending} Pending`,
            color: "#111827",
            accent: "#0F3B7D",
            icon: <ReceiptLongIcon sx={{ fontSize: 16 }} />,
          },
          {
            key: "success",
            title: isAdmin ? "SUCCESSFUL TRANSACTIONS" : "SUCCESSFUL",
            value: String(summary.successful),
            sub: "Verified Completed Bills",
            color: "#059669",
            accent: "#059669",
            icon: <CheckCircleIcon sx={{ fontSize: 16 }} />,
          },
          {
            key: "failed",
            title: isAdmin ? "FAILED TRANSACTIONS" : "FAILED",
            value: String(summary.failed),
            sub: "Declined / Operator Rejected",
            color: "#DC2626",
            accent: "#DC2626",
            icon: <CancelIcon sx={{ fontSize: 16 }} />,
          },
          {
            key: "pending",
            title: isAdmin ? "PENDING TRANSACTIONS" : "PENDING",
            value: String(summary.pending),
            sub: "Awaiting Provider Confirmation",
            color: "#D97706",
            accent: "#D97706",
            icon: <HourglassTopIcon sx={{ fontSize: 16 }} />,
          },
          {
            key: "reversed",
            title: isAdmin ? "REVERSED TRANSACTIONS" : "REVERSED",
            value: String(summary.reversed),
            sub: "Refunded to Retailer Wallet",
            color: "#7C3AED",
            accent: "#7C3AED",
            icon: <ReplayIcon sx={{ fontSize: 16 }} />,
          },
          {
            key: "bill_amount",
            title: "TOTAL BILL AMOUNT",
            value: inr(summary.total_bill_amount),
            sub: "Net Billed Principal",
            color: "#059669",
            accent: "#059669",
            icon: <BarChartIcon sx={{ fontSize: 16 }} />,
          },
          ...(isAdmin
            ? [
                {
                  key: "conv_fee",
                  title: "TOTAL CONVENIENCE FEE",
                  value: inr(summary.total_convenience_fee ?? 0),
                  sub: "Platform Convenience Charges",
                  color: "#0F766E",
                  accent: "#0F766E",
                  icon: <BarChartIcon sx={{ fontSize: 16 }} />,
                },
                {
                  key: "gst",
                  title: "TOTAL GST",
                  value: inr(summary.total_gst ?? 0),
                  sub: "Applicable Goods & Services Tax",
                  color: "#4B5563",
                  accent: "#6B7280",
                  icon: <BarChartIcon sx={{ fontSize: 16 }} />,
                },
              ]
            : []),
          {
            key: "wallet_debit",
            title: "TOTAL WALLET DEBIT",
            value: inr(summary.total_wallet_debit),
            sub: `Charges & GST: ${inr(summary.total_charges)}`,
            color: "#2563EB",
            accent: "#2563EB",
            icon: <AccountBalanceWalletIcon sx={{ fontSize: 16 }} />,
          },
        ].map((card) => (
          <Paper
            key={card.key}
            elevation={0}
            sx={{
              p: 2,
              borderRadius: "14px",
              bgcolor: "#FFFFFF",
              border: "1px solid #E5E7EB",
              borderLeft: `4px solid ${card.accent}`,
              boxShadow: "0 2px 10px rgba(0,0,0,0.03)",
              transition: "all 0.2s ease-in-out",
              "&:hover": { transform: "translateY(-2px)" },
            }}
          >
            <Stack direction="row" sx={{ mb: 1, alignItems: "center", justifyContent: "space-between" }}>
              <Typography
                sx={{
                  color: card.accent,
                  fontWeight: 800,
                  fontSize: "11px",
                  textTransform: "uppercase",
                  letterSpacing: "0.8px",
                }}
              >
                {card.title}
              </Typography>
              <Box
                sx={{
                  width: 28,
                  height: 28,
                  borderRadius: "8px",
                  bgcolor: `${card.accent}18`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  color: card.accent,
                }}
              >
                {card.icon}
              </Box>
            </Stack>
            {isLoading ? (
              <Skeleton variant="text" width="60%" height={34} />
            ) : (
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: { xs: "20px", md: "23px" },
                  lineHeight: 1.1,
                  color: card.color,
                  mb: 0.3,
                }}
              >
                {card.value}
              </Typography>
            )}
            <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
              {card.sub}
            </Typography>
          </Paper>
        ))}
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
          spacing={1.5}
          sx={{
            alignItems: { xs: "stretch", lg: "center" },
            justifyContent: "space-between",
          }}
        >
          <Box
            sx={{
              display: "flex",
              alignItems: "center",
              gap: 0.8,
              overflowX: "auto",
              scrollbarWidth: "thin",
              pb: { xs: 0.5, lg: 0 },
            }}
          >
            <Stack
              direction="row"
              spacing={0.6}
              sx={{ color: brandPrimary, mr: 0.8, flexShrink: 0, alignItems: "center" }}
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
                  }}
                >
                  {preset.label}
                </Box>
              );
            })}
          </Box>

          <Stack
            direction="row"
            spacing={1}
            sx={{
              alignItems: "center",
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
              slotProps={{
                inputLabel: { shrink: true, sx: { color: "#475569", fontSize: "11px", fontWeight: 700 } },
                htmlInput: { sx: { color: "#0F172A", fontSize: "12px", py: 0.5, px: 1, height: "18px" } },
              }}
              sx={{
                width: { xs: "40%", sm: 145 },
                bgcolor: "#F8FAFC",
                borderRadius: "8px",
                border: "1px solid #CBD5E1",
                "& fieldset": { border: "none" },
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
              slotProps={{
                inputLabel: { shrink: true, sx: { color: "#475569", fontSize: "11px", fontWeight: 700 } },
                htmlInput: { sx: { color: "#0F172A", fontSize: "12px", py: 0.5, px: 1, height: "18px" } },
              }}
              sx={{
                width: { xs: "40%", sm: 145 },
                bgcolor: "#F8FAFC",
                borderRadius: "8px",
                border: "1px solid #CBD5E1",
                "& fieldset": { border: "none" },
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
        <Stack direction="row" sx={{ flexWrap: "wrap", gap: 1, alignItems: "center", justifyContent: "space-between" }}>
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
        <Stack direction="row" spacing={1} sx={{ flexWrap: "wrap", gap: 0.8, alignItems: "center" }}>
          {/* Transaction ID */}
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
              ? `Txn ID: ${orderIdFilter.slice(0, 12)}${orderIdFilter.length > 12 ? "..." : ""}`
              : "Transaction ID"}
          </Button>

          {isAdmin && (
            <>
              {/* Admin: Company */}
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

              {/* Admin: Domain */}
              <Button
                size="small"
                variant="outlined"
                onClick={(e) => setDomainAnchorEl(e.currentTarget)}
                endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
                sx={{
                  borderRadius: "20px",
                  height: 36,
                  px: 1.8,
                  fontSize: "12px",
                  fontWeight: 700,
                  textTransform: "none",
                  color: domainFilter !== "ALL" ? brandPrimary : "#374151",
                  borderColor: domainFilter !== "ALL" ? brandPrimary : "#D1D5DB",
                  bgcolor: domainFilter !== "ALL" ? `${brandPrimary}10` : "#FFFFFF",
                }}
              >
                {domainFilter !== "ALL" ? `Domain: ${domainFilter}` : "Domain"}
              </Button>

              {/* Admin: Retailer (Strictly filtered by Company & Domain) */}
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

          {/* Service Category */}
          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setCategoryAnchorEl(e.currentTarget)}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 1.8,
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              color: categoryFilter !== "ALL" ? brandPrimary : "#374151",
              borderColor: categoryFilter !== "ALL" ? brandPrimary : "#D1D5DB",
              bgcolor: categoryFilter !== "ALL" ? `${brandPrimary}10` : "#FFFFFF",
            }}
          >
            {categoryFilter !== "ALL"
              ? `Category: ${
                  categoryOptions.find((c) => c.value === categoryFilter)?.category_name || categoryFilter
                }`
              : "Service Category"}
          </Button>

          {/* Biller / Provider */}
          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setBillerAnchorEl(e.currentTarget)}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 1.8,
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              color: billerFilter !== "ALL" ? brandPrimary : "#374151",
              borderColor: billerFilter !== "ALL" ? brandPrimary : "#D1D5DB",
              bgcolor: billerFilter !== "ALL" ? `${brandPrimary}10` : "#FFFFFF",
            }}
          >
            {billerFilter !== "ALL"
              ? `Biller: ${
                  billerOptions.find((b) => b.value === billerFilter)?.biller_name || billerFilter
                }`
              : isAdmin
              ? "Biller"
              : "Biller / Provider"}
          </Button>

          {/* Customer Reference */}
          <Button
            size="small"
            variant="outlined"
            onClick={(e) => setCustomerRefAnchorEl(e.currentTarget)}
            endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
            sx={{
              borderRadius: "20px",
              height: 36,
              px: 1.8,
              fontSize: "12px",
              fontWeight: 700,
              textTransform: "none",
              color: customerRefFilter ? brandPrimary : "#374151",
              borderColor: customerRefFilter ? brandPrimary : "#D1D5DB",
              bgcolor: customerRefFilter ? `${brandPrimary}10` : "#FFFFFF",
            }}
          >
            {customerRefFilter ? `Customer Ref: ${customerRefFilter}` : "Customer Reference"}
          </Button>

          {/* Retailer: Bill Reference | Admin: Provider Reference */}
          {!isAdmin ? (
            <Button
              size="small"
              variant="outlined"
              onClick={(e) => setBillRefAnchorEl(e.currentTarget)}
              endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
              sx={{
                borderRadius: "20px",
                height: 36,
                px: 1.8,
                fontSize: "12px",
                fontWeight: 700,
                textTransform: "none",
                color: billRefFilter ? brandPrimary : "#374151",
                borderColor: billRefFilter ? brandPrimary : "#D1D5DB",
                bgcolor: billRefFilter ? `${brandPrimary}10` : "#FFFFFF",
              }}
            >
              {billRefFilter ? `Bill Ref: ${billRefFilter}` : "Bill Reference"}
            </Button>
          ) : (
            <Button
              size="small"
              variant="outlined"
              onClick={(e) => setProviderRefAnchorEl(e.currentTarget)}
              endIcon={<ArrowDropDownIcon sx={{ fontSize: 16 }} />}
              sx={{
                borderRadius: "20px",
                height: 36,
                px: 1.8,
                fontSize: "12px",
                fontWeight: 700,
                textTransform: "none",
                color: providerRefFilter ? brandPrimary : "#374151",
                borderColor: providerRefFilter ? brandPrimary : "#D1D5DB",
                bgcolor: providerRefFilter ? `${brandPrimary}10` : "#FFFFFF",
              }}
            >
              {providerRefFilter ? `Provider Ref: ${providerRefFilter}` : "Provider Reference"}
            </Button>
          )}

          {/* Transaction Status */}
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
            {statusFilter !== "ALL" ? `Status: ${statusFilter}` : "Transaction Status"}
          </Button>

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
                ? "Search Transaction ID, Retailer, Biller, Customer Ref, Bill Ref..."
                : "Search Transaction ID, Biller, Customer Ref, Bill Ref..."
            }
            value={globalSearch}
            onChange={(e) => {
              setGlobalSearch(e.target.value);
              setPage(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleApplyFilters();
            }}
            slotProps={{
              input: {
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
              },
            }}
          />
        </Box>

        <Stack
          direction="row"
          spacing={1}
          sx={{ flexWrap: "wrap", alignItems: "center", justifyContent: { xs: "flex-start", lg: "flex-end" } }}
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
        slotProps={{ paper: { sx: { borderRadius: "10px", width: 240, p: 1, maxHeight: 400 } } }}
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
        slotProps={{ paper: { sx: { borderRadius: "10px", width: 220 } } }}
      >
        <MenuItem onClick={() => void handleExport("xlsx")} sx={{ fontSize: "12.5px", gap: 1.5, py: 1 }}>
          <TableChartIcon sx={{ fontSize: 17, color: "#059669" }} />
          Export to Excel (.xlsx)
        </MenuItem>
        <MenuItem onClick={() => void handleExport("csv")} sx={{ fontSize: "12.5px", gap: 1.5, py: 1 }}>
          <FileDownloadIcon sx={{ fontSize: 17, color: "#0F3B7D" }} />
          Export to CSV (.csv)
        </MenuItem>
        <MenuItem
          disabled={!items.some((r) => getEffectiveStatus(r) === "SUCCESS")}
          onClick={() => {
            const firstVerified = items.find((r) => getEffectiveStatus(r) === "SUCCESS");
            if (firstVerified) void handleDownloadReceiptPdf(firstVerified);
            setExportAnchorEl(null);
          }}
          sx={{ fontSize: "12.5px", gap: 1.5, py: 1 }}
        >
          <PrintIcon sx={{ fontSize: 17, color: "#2563EB" }} />
          Download Latest PDF Receipt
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
            <Table sx={{ minWidth: isAdmin ? 1560 : 1240, tableLayout: "auto" }}>
              <TableHead>
                <TableRow sx={{ bgcolor: "#F9FAFB", borderBottom: "1px solid #E5E7EB" }}>
                  {!hiddenColumns.has("date_time") && (
                    <TableCell
                      onClick={() => handleSort("created_at")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, pl: 2, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "created_at"}
                        direction={sortBy === "created_at" ? sortDir : "desc"}
                        onClick={(e) => { e.stopPropagation(); handleSort("created_at"); }}
                        sx={{ "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 }, "& .MuiTableSortLabel-icon": { color: "#059669 !important" } }}
                      >
                        Transaction Date
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {isAdmin && !hiddenColumns.has("company") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      Company
                    </TableCell>
                  )}
                  {isAdmin && !hiddenColumns.has("domain") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      Domain
                    </TableCell>
                  )}
                  {isAdmin && !hiddenColumns.has("retailer_name") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      Retailer Name
                    </TableCell>
                  )}
                  {isAdmin && !hiddenColumns.has("retailer_code") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      Retailer Reference
                    </TableCell>
                  )}

                  {!hiddenColumns.has("order_id") && (
                    <TableCell
                      onClick={() => handleSort("order_id")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "order_id"}
                        direction={sortBy === "order_id" ? sortDir : "desc"}
                        onClick={(e) => { e.stopPropagation(); handleSort("order_id"); }}
                        sx={{ "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 }, "& .MuiTableSortLabel-icon": { color: "#059669 !important" } }}
                      >
                        Transaction ID
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("category") && (
                    <TableCell
                      onClick={() => handleSort("category_name")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "category_name"}
                        direction={sortBy === "category_name" ? sortDir : "desc"}
                        onClick={(e) => { e.stopPropagation(); handleSort("category_name"); }}
                        sx={{ "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 }, "& .MuiTableSortLabel-icon": { color: "#059669 !important" } }}
                      >
                        Service Category
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("biller") && (
                    <TableCell
                      onClick={() => handleSort("biller_name")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "biller_name"}
                        direction={sortBy === "biller_name" ? sortDir : "desc"}
                        onClick={(e) => { e.stopPropagation(); handleSort("biller_name"); }}
                        sx={{ "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 }, "& .MuiTableSortLabel-icon": { color: "#059669 !important" } }}
                      >
                        Biller Name
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("customer_ref") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      Customer Reference
                    </TableCell>
                  )}

                  {!hiddenColumns.has("bill_number") && (
                    <TableCell
                      onClick={() => handleSort("bill_number")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "bill_number"}
                        direction={sortBy === "bill_number" ? sortDir : "desc"}
                        onClick={(e) => { e.stopPropagation(); handleSort("bill_number"); }}
                        sx={{ "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 }, "& .MuiTableSortLabel-icon": { color: "#059669 !important" } }}
                      >
                        Bill Reference
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("bill_amount") && (
                    <TableCell
                      align="right"
                      onClick={() => handleSort("bill_amount")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "bill_amount"}
                        direction={sortBy === "bill_amount" ? sortDir : "desc"}
                        onClick={(e) => { e.stopPropagation(); handleSort("bill_amount"); }}
                        sx={{ "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 }, "& .MuiTableSortLabel-icon": { color: "#059669 !important" } }}
                      >
                        Bill Amount
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("service_charge") && (
                    <TableCell align="right" sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      Convenience Fee
                    </TableCell>
                  )}

                  {!hiddenColumns.has("gst_amount") && (
                    <TableCell align="right" sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      {isAdmin ? "GST" : "Applicable GST"}
                    </TableCell>
                  )}

                  {!hiddenColumns.has("total_debit") && (
                    <TableCell
                      align="right"
                      onClick={() => handleSort("total_debit")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "total_debit"}
                        direction={sortBy === "total_debit" ? sortDir : "desc"}
                        onClick={(e) => { e.stopPropagation(); handleSort("total_debit"); }}
                        sx={{ "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 }, "& .MuiTableSortLabel-icon": { color: "#059669 !important" } }}
                      >
                        {isAdmin ? "Total Debit" : "Total Wallet Debit"}
                      </TableSortLabel>
                    </TableCell>
                  )}

                  {!hiddenColumns.has("provider_ref") && (
                    <TableCell sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap" }}>
                      Provider Reference
                    </TableCell>
                  )}

                  {!hiddenColumns.has("status") && (
                    <TableCell
                      onClick={() => handleSort("bbps_status")}
                      sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, whiteSpace: "nowrap", cursor: "pointer" }}
                    >
                      <TableSortLabel
                        active={sortBy === "bbps_status"}
                        direction={sortBy === "bbps_status" ? sortDir : "desc"}
                        onClick={(e) => { e.stopPropagation(); handleSort("bbps_status"); }}
                        sx={{ "&.MuiTableSortLabel-root": { color: "#059669", fontWeight: 800 }, "& .MuiTableSortLabel-icon": { color: "#059669 !important" } }}
                      >
                        Transaction Status
                      </TableSortLabel>
                    </TableCell>
                  )}

                  <TableCell align="center" sx={{ color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, pr: 2, whiteSpace: "nowrap" }}>
                    Action
                  </TableCell>
                </TableRow>
              </TableHead>

              <TableBody>
                {isLoading ? (
                  [1, 2, 3, 4, 5].map((k) => (
                    <TableRow key={k}>
                      <TableCell colSpan={visibleColSpan}>
                        <Skeleton variant="text" height={34} />
                      </TableCell>
                    </TableRow>
                  ))
                ) : items.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={visibleColSpan} sx={{ py: 7, textAlign: "center" }}>
                      <Typography sx={{ fontSize: "14px", fontWeight: 800, color: "#374151" }}>
                        No Utility / BBPS transactions found
                      </Typography>
                      <Typography sx={{ fontSize: "12px", color: "#6B7280", mt: 0.5 }}>
                        Adjust the date range or filter pills above to inspect matching BBPS payments.
                      </Typography>
                    </TableCell>
                  </TableRow>
                ) : (
                  items.map((row) => {
                    const effStatus = getEffectiveStatus(row);
                    const stBadge = getStatusBadge(effStatus);
                    const dt = formatDateTime(row.created_at || row.date_time);
                    const isPending = effStatus === "PENDING" || effStatus === "INITIATED" || effStatus === "PROCESSING";
                    const canDownloadReceipt = effStatus === "SUCCESS" || effStatus === "REVERSED";
                    const provRef = row.bbps_operator_id || row.bbps_txn_id || "--";
                    const pyVal = density === "compact" ? 0.7 : density === "comfortable" ? 1.8 : 1.15;

                    return (
                      <TableRow
                        key={row.order_id}
                        hover
                        onClick={() => openDetailsBreakdown(row)}
                        sx={{
                          cursor: "pointer",
                          "& td": { py: pyVal },
                          "&:hover": { bgcolor: "#F9FAFB" },
                        }}
                      >
                        {!hiddenColumns.has("date_time") && (
                          <TableCell sx={{ fontSize: "11.5px", pl: 2, whiteSpace: "nowrap" }}>
                            <Typography sx={{ fontSize: "12px", color: "#111827", fontWeight: 600 }}>
                              {row.date || dt.date}
                            </Typography>
                            <Typography sx={{ fontSize: "10.5px", color: "#6B7280" }}>
                              {row.time || dt.time}
                            </Typography>
                          </TableCell>
                        )}

                        {isAdmin && !hiddenColumns.has("company") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 700, color: "#111827", whiteSpace: "nowrap" }}>
                            {row.company_name || `Company #${row.company_ref_id}`}
                          </TableCell>
                        )}

                        {isAdmin && !hiddenColumns.has("domain") && (
                          <TableCell sx={{ fontSize: "11.5px", fontFamily: "monospace", color: "#4B5563", whiteSpace: "nowrap" }}>
                            {row.domain_name || "--"}
                          </TableCell>
                        )}

                        {isAdmin && !hiddenColumns.has("retailer_name") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 700, color: "#111827", whiteSpace: "nowrap" }}>
                            {row.retailer_name || `Retailer #${row.user_ref_id}`}
                          </TableCell>
                        )}

                        {isAdmin && !hiddenColumns.has("retailer_code") && (
                          <TableCell sx={{ fontSize: "11.5px", fontFamily: "monospace", color: "#4B5563", whiteSpace: "nowrap" }}>
                            {row.retailer_code || `RET-${row.user_ref_id}`}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("order_id") && (
                          <TableCell sx={{ fontSize: "12px", fontFamily: "monospace", fontWeight: 700, color: "#111827", whiteSpace: "nowrap" }}>
                            <Stack direction="row" spacing={0.5} sx={{ alignItems: "center" }}>
                              <span>{row.order_id}</span>
                              <IconButton
                                size="small"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  copyToClipboard(row.order_id, "Transaction ID");
                                }}
                                sx={{ p: 0.25, color: "#9CA3AF" }}
                              >
                                <ContentCopyIcon sx={{ fontSize: 12 }} />
                              </IconButton>
                            </Stack>
                          </TableCell>
                        )}

                        {!hiddenColumns.has("category") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 700, color: "#374151", whiteSpace: "nowrap" }}>
                            {row.category_name}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("biller") && (
                          <TableCell sx={{ whiteSpace: "nowrap" }}>
                            <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                              <UtilityBillerLogo
                                billerId={row.biller_id}
                                billerName={row.biller_name}
                                size="sm"
                              />
                              <Box>
                                <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#111827" }}>
                                  {row.biller_name}
                                </Typography>
                                {row.customer_name && (
                                  <Typography sx={{ fontSize: "10.5px", color: "#6B7280" }}>
                                    {row.customer_name}
                                  </Typography>
                                )}
                              </Box>
                            </Box>
                          </TableCell>
                        )}

                        {!hiddenColumns.has("customer_ref") && (
                          <TableCell sx={{ fontSize: "12px", fontFamily: "monospace", fontWeight: 700, color: "#111827", whiteSpace: "nowrap" }}>
                            {row.masked_identifier || "--"}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("bill_number") && (
                          <TableCell sx={{ fontSize: "12px", fontFamily: "monospace", color: "#374151", whiteSpace: "nowrap" }}>
                            {row.bill_number || "--"}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("bill_amount") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 700, textAlign: "right", color: "#111827", fontFamily: "monospace", whiteSpace: "nowrap" }}>
                            {inr(row.bill_amount)}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("service_charge") && (
                          <TableCell sx={{ fontSize: "12px", textAlign: "right", color: "#4B5563", fontFamily: "monospace", whiteSpace: "nowrap" }}>
                            {inr(row.service_charge)}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("gst_amount") && (
                          <TableCell sx={{ fontSize: "12px", textAlign: "right", color: "#4B5563", fontFamily: "monospace", whiteSpace: "nowrap" }}>
                            {inr(row.gst_amount)}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("total_debit") && (
                          <TableCell sx={{ fontSize: "12px", fontWeight: 800, textAlign: "right", color: "#2563EB", fontFamily: "monospace", whiteSpace: "nowrap" }}>
                            {inr(row.total_debit)}
                          </TableCell>
                        )}

                        {!hiddenColumns.has("provider_ref") && (
                          <TableCell sx={{ fontSize: "12px", fontFamily: "monospace", color: "#374151", whiteSpace: "nowrap" }}>
                            <Tooltip title={provRef}>
                              <span style={{ maxWidth: 150, overflow: "hidden", textOverflow: "ellipsis", display: "inline-block" }}>
                                {provRef}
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

                        <TableCell sx={{ textAlign: "center", pr: 2, whiteSpace: "nowrap" }} onClick={(e) => e.stopPropagation()}>
                          <Box sx={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 0.4 }}>
                            {isPending && (
                              <Tooltip title="Verify Pending Status">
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
                            <Tooltip title="View Details">
                              <IconButton size="small" aria-label={`View Details ${row.order_id}`} onClick={() => openDetailsBreakdown(row)}>
                                <VisibilityIcon sx={{ fontSize: 16, color: "#059669" }} />
                              </IconButton>
                            </Tooltip>
                            <Tooltip title={isPending ? "View Pending Advice / Verify" : "View Receipt"}>
                              <IconButton size="small" aria-label={`View Receipt ${row.order_id}`} onClick={(e) => openReceiptModal(row, e)}>
                                <PrintIcon sx={{ fontSize: 16, color: "#2563EB" }} />
                              </IconButton>
                            </Tooltip>
                            {canDownloadReceipt && (
                              <Tooltip title="Download Receipt PDF">
                                <IconButton
                                  size="small"
                                  aria-label={`Download Receipt ${row.order_id}`}
                                  disabled={downloadingOrderId === row.order_id}
                                  onClick={(e) => void handleDownloadReceiptPdf(row, e)}
                                >
                                  <DownloadIcon sx={{ fontSize: 16, color: brandPrimary }} />
                                </IconButton>
                              </Tooltip>
                            )}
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
                  Bill Amount: <strong style={{ color: "#111827" }}>{inr(footerTotals.total_bill_amount)}</strong>
                </Typography>
                <Typography sx={{ fontSize: "12px", color: "#4B5563" }}>
                  Charges &amp; GST: <strong style={{ color: "#4B5563" }}>{inr(footerTotals.total_charges)}</strong>
                </Typography>
                <Typography sx={{ fontSize: "12px", color: "#4B5563" }}>
                  Wallet Debit: <strong style={{ color: "#2563EB" }}>{inr(footerTotals.total_wallet_debit)}</strong>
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
              No Utility / BBPS transactions found
            </Typography>
          </Paper>
        ) : (
          <Stack spacing={1.5}>
            {items.map((row) => {
              const effStatus = getEffectiveStatus(row);
              const stBadge = getStatusBadge(effStatus);
              const dt = formatDateTime(row.created_at || row.date_time);
              const canDownload = effStatus === "SUCCESS" || effStatus === "REVERSED";
              return (
                <Paper
                  key={row.order_id}
                  elevation={0}
                  onClick={() => openDetailsBreakdown(row)}
                  sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB", cursor: "pointer" }}
                >
                  <Stack direction="row" sx={{ mb: 1, alignItems: "center", justifyContent: "space-between" }}>
                    <Box>
                      <Typography sx={{ fontSize: "12px", fontWeight: 800, color: "#111827", fontFamily: "monospace" }}>
                        {row.order_id}
                      </Typography>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>
                        {row.date || dt.date} · {row.time || dt.time}
                      </Typography>
                      {isAdmin && (
                        <Typography sx={{ fontSize: "10.5px", color: "#4B5563", mt: 0.2 }}>
                          {row.company_name || `Company #${row.company_ref_id}`} · {row.retailer_name} ({row.retailer_code})
                        </Typography>
                      )}
                    </Box>
                    <Chip
                      label={stBadge.label}
                      size="small"
                      sx={{ fontSize: "10px", height: 20, color: stBadge.color, bgcolor: stBadge.bg, border: stBadge.border, fontWeight: 800 }}
                    />
                  </Stack>

                  <Stack direction="row" sx={{ mt: 1.5, alignItems: "center", justifyContent: "space-between" }}>
                    <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                      <UtilityBillerLogo billerId={row.biller_id} billerName={row.biller_name} size="sm" />
                      <Box>
                        <Typography sx={{ fontSize: "12.5px", fontWeight: 700, color: "#111827" }}>
                          {row.biller_name}
                        </Typography>
                        <Typography sx={{ fontSize: "11px", fontFamily: "monospace", color: "#6B7280" }}>
                          {row.category_name} · {row.masked_identifier}
                        </Typography>
                      </Box>
                    </Box>
                    <Box sx={{ textAlign: "right" }}>
                      <Typography sx={{ fontSize: "15px", fontWeight: 900, color: "#111827", fontFamily: "monospace" }}>
                        {inr(row.bill_amount)}
                      </Typography>
                      <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "#2563EB", fontFamily: "monospace" }}>
                        Debit: {inr(row.total_debit)}
                      </Typography>
                    </Box>
                  </Stack>

                  <Divider sx={{ my: 1.2 }} />
                  <Stack direction="row" sx={{ alignItems: "center", justifyContent: "space-between" }}>
                    <Typography sx={{ fontSize: "11px", color: "#4B5563", fontFamily: "monospace" }}>
                      Ref: {row.bbps_operator_id || row.bbps_txn_id || "--"}
                    </Typography>
                    <Stack direction="row" spacing={1}>
                      {canDownload && (
                        <Button
                          size="small"
                          onClick={(e) => void handleDownloadReceiptPdf(row, e)}
                          sx={{ fontSize: "11px", textTransform: "none", color: brandPrimary, fontWeight: 700 }}
                        >
                          Download PDF
                        </Button>
                      )}
                      <Button
                        size="small"
                        onClick={(e) => openReceiptModal(row, e)}
                        sx={{ fontSize: "11px", textTransform: "none", color: "#059669", fontWeight: 700 }}
                      >
                        Receipt →
                      </Button>
                    </Stack>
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
      {/* Transaction ID Popover */}
      <Popover
        anchorEl={orderIdAnchorEl}
        open={Boolean(orderIdAnchorEl)}
        onClose={() => setOrderIdAnchorEl(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "left" }}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 280, p: 2, boxShadow: "0 8px 24px rgba(0,0,0,0.12)" } } }}
      >
        <Typography sx={{ fontSize: "12px", fontWeight: 800, color: brandPrimary, mb: 1, textTransform: "uppercase" }}>
          Filter by Transaction ID
        </Typography>
        <TextField
          fullWidth
          size="small"
          placeholder="e.g. N4YUTL..."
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
            sx={{ bgcolor: brandPrimary, color: "#FFFFFF", fontWeight: 700, textTransform: "none" }}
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

      {/* Customer Reference Popover */}
      <Popover
        anchorEl={customerRefAnchorEl}
        open={Boolean(customerRefAnchorEl)}
        onClose={() => setCustomerRefAnchorEl(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "left" }}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 280, p: 2, boxShadow: "0 8px 24px rgba(0,0,0,0.12)" } } }}
      >
        <Typography sx={{ fontSize: "12px", fontWeight: 800, color: brandPrimary, mb: 1, textTransform: "uppercase" }}>
          Filter by Customer Reference
        </Typography>
        <TextField
          fullWidth
          size="small"
          placeholder="Consumer / Account / Policy No."
          value={customerRefFilter}
          onChange={(e) => setCustomerRefFilter(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              setCustomerRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { customerRef: customerRefFilter });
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
              setCustomerRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { customerRef: customerRefFilter });
            }}
            sx={{ bgcolor: brandPrimary, color: "#FFFFFF", fontWeight: 700, textTransform: "none" }}
          >
            Apply Filter
          </Button>
          <Button
            fullWidth
            size="small"
            variant="outlined"
            onClick={() => {
              setCustomerRefFilter("");
              setCustomerRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { customerRef: "" });
            }}
            sx={{ color: "#6B7280", borderColor: "#D1D5DB", textTransform: "none" }}
          >
            Clear
          </Button>
        </Stack>
      </Popover>

      {/* Retailer Bill Reference Popover */}
      <Popover
        anchorEl={billRefAnchorEl}
        open={Boolean(billRefAnchorEl)}
        onClose={() => setBillRefAnchorEl(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "left" }}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 280, p: 2, boxShadow: "0 8px 24px rgba(0,0,0,0.12)" } } }}
      >
        <Typography sx={{ fontSize: "12px", fontWeight: 800, color: brandPrimary, mb: 1, textTransform: "uppercase" }}>
          Filter by Bill Reference
        </Typography>
        <TextField
          fullWidth
          size="small"
          placeholder="Bill number or fetch ref"
          value={billRefFilter}
          onChange={(e) => setBillRefFilter(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              setBillRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { billNumber: billRefFilter });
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
              setBillRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { billNumber: billRefFilter });
            }}
            sx={{ bgcolor: brandPrimary, color: "#FFFFFF", fontWeight: 700, textTransform: "none" }}
          >
            Apply Filter
          </Button>
          <Button
            fullWidth
            size="small"
            variant="outlined"
            onClick={() => {
              setBillRefFilter("");
              setBillRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { billNumber: "" });
            }}
            sx={{ color: "#6B7280", borderColor: "#D1D5DB", textTransform: "none" }}
          >
            Clear
          </Button>
        </Stack>
      </Popover>

      {/* Admin Provider Reference Popover */}
      <Popover
        anchorEl={providerRefAnchorEl}
        open={Boolean(providerRefAnchorEl)}
        onClose={() => setProviderRefAnchorEl(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "left" }}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 280, p: 2, boxShadow: "0 8px 24px rgba(0,0,0,0.12)" } } }}
      >
        <Typography sx={{ fontSize: "12px", fontWeight: 800, color: brandPrimary, mb: 1, textTransform: "uppercase" }}>
          Filter by Provider Reference
        </Typography>
        <TextField
          fullWidth
          size="small"
          placeholder="Operator Ref / BBPS Txn ID"
          value={providerRefFilter}
          onChange={(e) => setProviderRefFilter(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              setProviderRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { providerRef: providerRefFilter });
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
              setProviderRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { providerRef: providerRefFilter });
            }}
            sx={{ bgcolor: brandPrimary, color: "#FFFFFF", fontWeight: 700, textTransform: "none" }}
          >
            Apply Filter
          </Button>
          <Button
            fullWidth
            size="small"
            variant="outlined"
            onClick={() => {
              setProviderRefFilter("");
              setProviderRefAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { providerRef: "" });
            }}
            sx={{ color: "#6B7280", borderColor: "#D1D5DB", textTransform: "none" }}
          >
            Clear
          </Button>
        </Stack>
      </Popover>

      {/* Category Menu */}
      <Menu
        anchorEl={categoryAnchorEl}
        open={Boolean(categoryAnchorEl)}
        onClose={() => setCategoryAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 220, p: 0.5, maxHeight: 340 } } }}
      >
        <MenuItem
          onClick={() => {
            setCategoryFilter("ALL");
            setBillerFilter("ALL");
            setCategoryAnchorEl(null);
            setPage(0);
            void executeReportFetch(0, rowsPerPage, { categoryCode: "ALL", billerId: "ALL" });
          }}
          sx={{ fontSize: "12px", fontWeight: categoryFilter === "ALL" ? 800 : 500 }}
        >
          All Categories
        </MenuItem>
        {categoryOptions.map((c) => (
          <MenuItem
            key={c.value}
            onClick={() => {
              setCategoryFilter(c.value);
              setBillerFilter("ALL");
              setCategoryAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { categoryCode: c.value, billerId: "ALL" });
            }}
            sx={{ fontSize: "12px", fontWeight: categoryFilter === c.value ? 800 : 500 }}
          >
            {c.label}
          </MenuItem>
        ))}
      </Menu>

      {/* Biller Menu */}
      <Menu
        anchorEl={billerAnchorEl}
        open={Boolean(billerAnchorEl)}
        onClose={() => setBillerAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 290, p: 0.5, maxHeight: 360 } } }}
      >
        <MenuItem
          onClick={() => {
            setBillerFilter("ALL");
            setBillerAnchorEl(null);
            setPage(0);
            void executeReportFetch(0, rowsPerPage, { billerId: "ALL" });
          }}
          sx={{ fontSize: "12px", fontWeight: billerFilter === "ALL" ? 800 : 500 }}
        >
          All Billers
        </MenuItem>
        {visibleBillerOptions.map((b) => (
          <MenuItem
            key={b.value}
            onClick={() => {
              setBillerFilter(b.value);
              setBillerAnchorEl(null);
              setPage(0);
              void executeReportFetch(0, rowsPerPage, { billerId: b.value });
            }}
            sx={{ fontSize: "12px", fontWeight: billerFilter === b.value ? 800 : 500, gap: 1 }}
          >
            <UtilityBillerLogo billerId={b.value} billerName={b.biller_name} size="xs" />
            <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{b.biller_name}</span>
          </MenuItem>
        ))}
      </Menu>

      {/* Status Menu */}
      <Menu
        anchorEl={statusAnchorEl}
        open={Boolean(statusAnchorEl)}
        onClose={() => setStatusAnchorEl(null)}
        slotProps={{ paper: { sx: { borderRadius: "12px", width: 185, p: 0.5 } } }}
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
          {/* Admin Company Menu */}
          <Menu
            anchorEl={companyAnchorEl}
            open={Boolean(companyAnchorEl)}
            onClose={() => setCompanyAnchorEl(null)}
            slotProps={{ paper: { sx: { borderRadius: "12px", width: 260, p: 0.5, maxHeight: 340 } } }}
          >
            <MenuItem
              onClick={() => {
                setCompanyFilter("DEFAULT");
                setDomainFilter("ALL");
                setRetailerFilter("ALL");
                setCompanyAnchorEl(null);
                setPage(0);
                void executeReportFetch(0, rowsPerPage, { companyRefId: "DEFAULT", domain: "ALL", retailerRefId: "ALL" });
              }}
              sx={{ fontSize: "12px", fontWeight: companyFilter === "DEFAULT" ? 800 : 500 }}
            >
              Active Domain Company
            </MenuItem>
            {companyOptions.length > 1 && (
              <MenuItem
                onClick={() => {
                  setCompanyFilter("ALL");
                  setDomainFilter("ALL");
                  setRetailerFilter("ALL");
                  setCompanyAnchorEl(null);
                  setPage(0);
                  void executeReportFetch(0, rowsPerPage, { companyRefId: "ALL", domain: "ALL", retailerRefId: "ALL" });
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
                  setDomainFilter("ALL");
                  setRetailerFilter("ALL");
                  setCompanyAnchorEl(null);
                  setPage(0);
                  void executeReportFetch(0, rowsPerPage, { companyRefId: c.value, domain: "ALL", retailerRefId: "ALL" });
                }}
                sx={{ fontSize: "12px", fontWeight: companyFilter === c.value ? 800 : 500 }}
              >
                {c.label}
              </MenuItem>
            ))}
          </Menu>

          {/* Admin Domain Menu */}
          <Menu
            anchorEl={domainAnchorEl}
            open={Boolean(domainAnchorEl)}
            onClose={() => setDomainAnchorEl(null)}
            slotProps={{ paper: { sx: { borderRadius: "12px", width: 250, p: 0.5, maxHeight: 340 } } }}
          >
            <MenuItem
              onClick={() => {
                setDomainFilter("ALL");
                setRetailerFilter("ALL");
                setDomainAnchorEl(null);
                setPage(0);
                void executeReportFetch(0, rowsPerPage, { domain: "ALL", retailerRefId: "ALL" });
              }}
              sx={{ fontSize: "12px", fontWeight: domainFilter === "ALL" ? 800 : 500 }}
            >
              All Authorized Domains
            </MenuItem>
            {domainOptions.map((d) => (
              <MenuItem
                key={d.value}
                onClick={() => {
                  setDomainFilter(d.value);
                  setRetailerFilter("ALL");
                  setDomainAnchorEl(null);
                  setPage(0);
                  void executeReportFetch(0, rowsPerPage, { domain: d.value, retailerRefId: "ALL" });
                }}
                sx={{ fontSize: "12px", fontWeight: domainFilter === d.value ? 800 : 500 }}
              >
                {d.label}
              </MenuItem>
            ))}
          </Menu>

          {/* Admin Retailer Menu (Company & Domain Scoped) */}
          <Menu
            anchorEl={retailerAnchorEl}
            open={Boolean(retailerAnchorEl)}
            onClose={() => setRetailerAnchorEl(null)}
            slotProps={{ paper: { sx: { borderRadius: "12px", width: 280, p: 0.5, maxHeight: 360 } } }}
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
            type="date"
            size="small"
            label="From Date"
            value={customFrom}
            onChange={(e) => setCustomFrom(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            type="date"
            size="small"
            label="To Date"
            value={customTo}
            onChange={(e) => setCustomTo(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
        </DialogContent>
        <DialogActions sx={{ p: 2, pt: 0 }}>
          <Button size="small" onClick={() => setCustomDateOpen(false)} sx={{ textTransform: "none" }}>
            Cancel
          </Button>
          <Button
            size="small"
            variant="contained"
            onClick={handleApplyCustomDates}
            sx={{ bgcolor: brandPrimary, textTransform: "none", fontWeight: 700 }}
          >
            Apply Range
          </Button>
        </DialogActions>
      </Dialog>

      {/* ── 8. UTILITY TRANSACTION BREAKDOWN DETAILS MODAL ── */}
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
          <Box data-testid="utility-details-modal">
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
                    {branding?.display_name || "BBPS"}
                  </Typography>
                )}
              </Box>
              <Typography sx={{ fontWeight: 800, fontSize: "16px", color: "#111827" }}>
                Utility Transaction Breakdown
              </Typography>
              <IconButton size="small" aria-label="Close details modal" onClick={() => setBreakdownModalOpen(false)} sx={{ color: "#6B7280" }}>
                <CloseIcon sx={{ fontSize: 20 }} />
              </IconButton>
            </Box>

            <Box sx={{ p: 3, maxHeight: "75vh", overflowY: "auto", display: "flex", flexDirection: "column", gap: 2 }}>
              {/* Card 1: Transaction Summary */}
              <Paper elevation={0} sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                <Stack direction="row" spacing={1} sx={{ mb: 1.5, alignItems: "center" }}>
                  <ReceiptLongIcon sx={{ color: "#059669", fontSize: 18 }} />
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#111827" }}>
                    Transaction Summary
                  </Typography>
                  {loadingDetail && (
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Updating...</Typography>
                  )}
                </Stack>

                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280", fontWeight: 600 }}>Transaction ID</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 800, fontFamily: "monospace", color: "#111827" }}>
                      {selectedTxn.order_id}
                    </Typography>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280", mt: 0.3 }}>
                      {formatDateTime(selectedTxn.created_at).date}, {formatDateTime(selectedTxn.created_at).time}
                    </Typography>
                  </Box>
                  <Box sx={{ textAlign: "right" }}>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280", fontWeight: 600, mb: 0.3 }}>Final Status</Typography>
                    <Chip
                      label={getStatusBadge(getEffectiveStatus(selectedTxn)).label}
                      size="small"
                      sx={{
                        fontWeight: 800,
                        fontSize: "10.5px",
                        height: 22,
                        color: getStatusBadge(getEffectiveStatus(selectedTxn)).color,
                        bgcolor: getStatusBadge(getEffectiveStatus(selectedTxn)).bg,
                        border: getStatusBadge(getEffectiveStatus(selectedTxn)).border,
                      }}
                    />
                  </Box>
                </Stack>

                <Typography sx={{ fontSize: "24px", fontWeight: 900, color: "#111827", mt: 1.5, lineHeight: 1.1 }}>
                  {inr(selectedTxn.bill_amount)}
                </Typography>
                <Typography sx={{ fontSize: "11.5px", color: "#6B7280", mt: 0.5 }}>
                  Provider Ref: {selectedTxn.bbps_operator_id || selectedTxn.bbps_txn_id || "--"}
                </Typography>
                {selectedTxn.status_message && (
                  <Typography sx={{ fontSize: "11.5px", color: "#4B5563", mt: 0.8 }}>
                    <strong>Provider Response Status:</strong> {selectedTxn.status_message}
                  </Typography>
                )}
              </Paper>

              {/* Card 2: Company, Domain & Retailer Context */}
              <Paper elevation={0} sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                <Stack direction="row" spacing={1} sx={{ mb: 1.5, alignItems: "center" }}>
                  <BusinessIcon sx={{ color: "#059669", fontSize: 18 }} />
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#111827" }}>
                    Company, Domain &amp; Retailer Scope
                  </Typography>
                </Stack>
                <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1.5 }}>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Company</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#111827" }}>
                      {selectedTxn.company_name || `Company #${selectedTxn.company_ref_id}`}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Domain</Typography>
                    <Typography sx={{ fontSize: "12px", fontFamily: "monospace", fontWeight: 700, color: "#111827" }}>
                      {selectedTxn.domain_name || "--"}
                    </Typography>
                  </Box>
                  <Box sx={{ gridColumn: "span 2" }}>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Retailer</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#111827" }}>
                      {selectedTxn.retailer_name || `Retailer #${selectedTxn.user_ref_id}`}
                      {selectedTxn.retailer_code ? ` (${selectedTxn.retailer_code})` : ""}
                    </Typography>
                  </Box>
                </Box>
              </Paper>

              {/* Card 3: Biller & Customer Details */}
              <Paper elevation={0} sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                <Stack direction="row" spacing={1} sx={{ mb: 1.5, alignItems: "center" }}>
                  <UtilityBillerLogo billerId={selectedTxn.biller_id} billerName={selectedTxn.biller_name} size="sm" />
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#111827" }}>
                    Biller &amp; Customer Details
                  </Typography>
                </Stack>

                <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1.5 }}>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Service Category</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#111827" }}>
                      {selectedTxn.category_name}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Biller Name</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#111827" }}>
                      {selectedTxn.biller_name}
                    </Typography>
                  </Box>
                  {selectedTxn.customer_name && (
                    <Box>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Customer Name</Typography>
                      <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#111827" }}>
                        {selectedTxn.customer_name}
                      </Typography>
                    </Box>
                  )}
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Customer Reference</Typography>
                    <Typography sx={{ fontSize: "12.5px", fontWeight: 700, fontFamily: "monospace", color: "#111827" }}>
                      {selectedTxn.masked_identifier || "--"}
                    </Typography>
                  </Box>
                  {selectedTxn.bill_number && (
                    <Box>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Bill Reference</Typography>
                      <Typography sx={{ fontSize: "12px", fontWeight: 700, fontFamily: "monospace", color: "#111827" }}>
                        {selectedTxn.bill_number}
                      </Typography>
                    </Box>
                  )}
                  {selectedTxn.bill_date && (
                    <Box>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Bill Date</Typography>
                      <Typography sx={{ fontSize: "12px", color: "#374151" }}>{selectedTxn.bill_date}</Typography>
                    </Box>
                  )}
                  {selectedTxn.due_date && (
                    <Box>
                      <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Due Date</Typography>
                      <Typography sx={{ fontSize: "12px", color: "#374151" }}>{selectedTxn.due_date}</Typography>
                    </Box>
                  )}
                </Box>
              </Paper>

              {/* Card 4: Financial & Wallet Breakdown */}
              <Paper elevation={0} sx={{ p: 2, borderRadius: "12px", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                <Stack direction="row" spacing={1} sx={{ mb: 1.5, alignItems: "center" }}>
                  <BarChartIcon sx={{ color: "#059669", fontSize: 18 }} />
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#111827" }}>
                    Wallet &amp; Charges Breakdown
                  </Typography>
                </Stack>

                <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1.5, mb: 1.5 }}>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Bill Amount</Typography>
                    <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#111827" }}>
                      {inr(selectedTxn.bill_amount)}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Convenience Fee</Typography>
                    <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#111827" }}>
                      {inr(selectedTxn.service_charge)}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>GST</Typography>
                    <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#111827" }}>
                      {inr(selectedTxn.gst_amount)}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Total Wallet Debit</Typography>
                    <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#2563EB" }}>
                      {inr(selectedTxn.total_debit)}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Wallet Txn Reference</Typography>
                    <Typography sx={{ fontSize: "11.5px", fontFamily: "monospace", color: "#374151" }}>
                      {selectedTxn.wallet_debit_txn_id || "--"}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography sx={{ fontSize: "11px", color: "#6B7280" }}>Provider Txn Reference</Typography>
                    <Typography sx={{ fontSize: "11.5px", fontFamily: "monospace", color: "#374151" }}>
                      {selectedTxn.bbps_operator_id || selectedTxn.bbps_txn_id || "--"}
                    </Typography>
                  </Box>
                </Box>

                {(selectedTxn.reversal_txn_id || selectedTxn.reversal_status === "REVERSED") && (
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
                    <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
                      <ReplayIcon sx={{ fontSize: 16, color: "#7C3AED" }} />
                      <Typography sx={{ fontSize: "12px", fontWeight: 800, color: "#7C3AED" }}>
                        Reversal Ref: {selectedTxn.reversal_txn_id || "REVERSED"}
                      </Typography>
                    </Stack>
                    <Typography sx={{ fontSize: "13px", fontWeight: 900, color: "#7C3AED" }}>
                      +{inr(selectedTxn.reversal_amount ?? selectedTxn.total_debit)}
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
              {getEffectiveStatus(selectedTxn) === "PENDING" ? (
                <Button
                  variant="outlined"
                  startIcon={<RefreshIcon sx={{ fontSize: 16 }} />}
                  disabled={syncingOrderId === selectedTxn.order_id}
                  onClick={() => void handleSyncPendingStatus(selectedTxn)}
                  sx={{
                    color: "#D97706",
                    borderColor: "#D97706",
                    fontWeight: 700,
                    fontSize: "12px",
                    textTransform: "none",
                    borderRadius: "8px",
                    bgcolor: "#FFFFFF",
                  }}
                >
                  Verify Pending Status
                </Button>
              ) : (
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
                  View Receipt
                </Button>
              )}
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
                Share Summary
              </Button>
              {(getEffectiveStatus(selectedTxn) === "SUCCESS" || getEffectiveStatus(selectedTxn) === "REVERSED") && (
                <Button
                  variant="contained"
                  startIcon={<DownloadIcon sx={{ fontSize: 16 }} />}
                  disabled={downloadingOrderId === selectedTxn.order_id}
                  onClick={() => void handleDownloadReceiptPdf(selectedTxn)}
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
                  Download PDF Receipt
                </Button>
              )}
            </Box>
          </Box>
        )}
      </Dialog>

      {/* ── 9. SHARED RECEIPT MODAL (ADAPTED TO UTILITY BBPS + PENDING GUARD) ── */}
      <MobileRechargeReceiptModal
        open={receiptDialogOpen}
        utilityTransaction={selectedTxn}
        syncingPending={Boolean(selectedTxn && syncingOrderId === selectedTxn.order_id)}
        onSyncPending={async (oid) => {
          if (selectedTxn && selectedTxn.order_id === oid) {
            await handleSyncPendingStatus(selectedTxn);
          }
        }}
        onClose={() => setReceiptDialogOpen(false)}
      />
    </Box>
  );
};

export default UtilityTransactionReport;
