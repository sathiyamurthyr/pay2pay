"use client";

import React, { useState, useEffect, useCallback, useMemo } from "react";
import {
  Box,
  Typography,
  Stack,
  Paper,
  TextField,
  Button,
  Select,
  MenuItem,
  FormControl,
  InputLabel,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Chip,
  IconButton,
  Drawer,
  Divider,
  TablePagination,
  Skeleton,
  InputAdornment,
  Snackbar,
  Alert,
  Tooltip,
  Grid,
  CircularProgress,
  Autocomplete,
  Collapse,
} from "@mui/material";

// Icons
import SearchIcon from "@mui/icons-material/Search";
import FileDownloadIcon from "@mui/icons-material/FileDownload";
import RefreshIcon from "@mui/icons-material/Refresh";
import CloseIcon from "@mui/icons-material/Close";
import ReceiptIcon from "@mui/icons-material/Receipt";
import ClearIcon from "@mui/icons-material/Clear";
import VisibilityIcon from "@mui/icons-material/Visibility";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import CancelIcon from "@mui/icons-material/Cancel";
import AccessTimeIcon from "@mui/icons-material/AccessTime";
import ArrowDownwardIcon from "@mui/icons-material/ArrowDownward";
import ArrowUpwardIcon from "@mui/icons-material/ArrowUpward";
import FilterListIcon from "@mui/icons-material/FilterList";
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import LayersIcon from "@mui/icons-material/Layers";
import CheckIcon from "@mui/icons-material/Check";
import ErrorOutlinedIcon from "@mui/icons-material/ErrorOutlined";
import ReplayIcon from "@mui/icons-material/Replay";
import CalendarMonthIcon from "@mui/icons-material/CalendarMonth";
import AssessmentIcon from "@mui/icons-material/Assessment";

import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import {
  AdminTransactionReportAPI,
  AdminTransactionItem,
  AdminTransactionSummary,
  AdminTransactionFiltersResponse,
  AdminTransactionDetail,
  AdminTransactionQueryParams,
} from "@/services/admin-transaction-report-api";

// Format currency
const formatINR = (val: number | undefined | null): string => {
  if (val === undefined || val === null || isNaN(val)) return "₹0.00";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(val);
};

export default function AdminTransactionReport() {
  const branding = useCompanyBranding();
  const brandPrimary =
    branding?.primary_colour ||
    (branding?.company_code === "NEAR4YOU"
      ? "#A20A3A"
      : branding?.company_code === "PAY2PAY"
      ? "#2563EB"
      : "#0F3B7D");

  // Data States
  const [items, setItems] = useState<AdminTransactionItem[]>([]);
  const [summary, setSummary] = useState<AdminTransactionSummary | null>(null);
  const [filterOptions, setFilterOptions] = useState<AdminTransactionFiltersResponse>({
    companies: [],
    user_types: [],
    services: [],
    vendors: [],
    sources: [],
    statuses: [],
  });

  // Filter States
  const [companyId, setCompanyId] = useState<string>("ALL");
  const [userType, setUserType] = useState<string>("ALL");
  const [userId, setUserId] = useState<string>("ALL");
  const [vendorName, setVendorName] = useState<string>("ALL");
  const [serviceName, setServiceName] = useState<string>("ALL");
  const [transactionSource, setTransactionSource] = useState<string>("ALL");
  const [transactionType, setTransactionType] = useState<string>("ALL");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [fromDate, setFromDate] = useState<string>("");
  const [toDate, setToDate] = useState<string>("");
  const [minAmount, setMinAmount] = useState<string>("");
  const [maxAmount, setMaxAmount] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [debouncedSearch, setDebouncedSearch] = useState<string>("");

  // Pagination & Sorting
  const [page, setPage] = useState<number>(0);
  const [rowsPerPage, setRowsPerPage] = useState<number>(25);
  const [totalRecords, setTotalRecords] = useState<number>(0);
  const [sortBy, setSortBy] = useState<string>("created_at");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc");

  // UI States
  const [loading, setLoading] = useState<boolean>(true);
  const [summaryLoading, setSummaryLoading] = useState<boolean>(true);
  const [exporting, setExporting] = useState<boolean>(false);
  const [showAdvancedFilters, setShowAdvancedFilters] = useState<boolean>(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [toastMsg, setToastMsg] = useState<{ open: boolean; message: string; severity: "success" | "error" | "info" }>({
    open: false,
    message: "",
    severity: "info",
  });

  // Drawer Detail State
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [selectedTxn, setSelectedTxn] = useState<AdminTransactionDetail | null>(null);
  const [drawerLoading, setDrawerLoading] = useState<boolean>(false);

  // User search typeahead
  const [userSearchOptions, setUserSearchOptions] = useState<any[]>([]);
  const [userSearchLoading, setUserSearchLoading] = useState<boolean>(false);
  const [selectedUserObj, setSelectedUserObj] = useState<any | null>(null);

  // Debounce search input
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search);
      setPage(0);
    }, 400);
    return () => clearTimeout(timer);
  }, [search]);

  // Load initial filter metadata
  useEffect(() => {
    const loadFilters = async () => {
      try {
        const res = await AdminTransactionReportAPI.getFilterOptions();
        if (res.success && res.data) {
          setFilterOptions(res.data);
        }
      } catch (err) {
        console.error("Failed to load filter options", err);
      }
    };
    loadFilters();
  }, []);

  // Build Query Object
  const queryParams = useMemo<AdminTransactionQueryParams>(() => {
    return {
      company_id: companyId,
      user_type: userType,
      user_id: selectedUserObj ? selectedUserObj.id : (userId !== "ALL" ? userId : undefined),
      vendor_name: vendorName,
      service_name: serviceName,
      transaction_source: transactionSource,
      transaction_type: transactionType,
      status: statusFilter,
      from_date: fromDate || undefined,
      to_date: toDate || undefined,
      min_amount: minAmount ? parseFloat(minAmount) : undefined,
      max_amount: maxAmount ? parseFloat(maxAmount) : undefined,
      search: debouncedSearch || undefined,
      sort_by: sortBy,
      sort_order: sortOrder,
      page: page + 1,
      limit: rowsPerPage,
    };
  }, [
    companyId,
    userType,
    userId,
    selectedUserObj,
    vendorName,
    serviceName,
    transactionSource,
    transactionType,
    statusFilter,
    fromDate,
    toDate,
    minAmount,
    maxAmount,
    debouncedSearch,
    sortBy,
    sortOrder,
    page,
    rowsPerPage,
  ]);

  // Fetch Report Data
  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await AdminTransactionReportAPI.getTransactions(queryParams);
      if (res.success && res.data) {
        setItems(res.data.items || []);
        setTotalRecords(res.data.pagination?.total || 0);
      }
    } catch (err: any) {
      console.error("Error fetching transactions", err);
      setToastMsg({
        open: true,
        message: err?.response?.data?.detail?.message || "Failed to load transaction report",
        severity: "error",
      });
    } finally {
      setLoading(false);
    }
  }, [queryParams]);

  // Fetch Summary KPIs
  const fetchSummary = useCallback(async () => {
    setSummaryLoading(true);
    try {
      const res = await AdminTransactionReportAPI.getSummary(queryParams);
      if (res.success && res.data) {
        setSummary(res.data);
      }
    } catch (err) {
      console.error("Error fetching summary KPIs", err);
    } finally {
      setSummaryLoading(false);
    }
  }, [queryParams]);

  // Trigger data & summary fetch on query change
  useEffect(() => {
    fetchData();
    fetchSummary();
  }, [fetchData, fetchSummary]);

  // Handle Export CSV
  const handleExportCSV = () => {
    try {
      setExporting(true);
      const url = AdminTransactionReportAPI.getExportUrl(queryParams);
      window.open(url, "_blank");
      setToastMsg({
        open: true,
        message: "CSV Export initiated successfully.",
        severity: "success",
      });
    } catch (err) {
      setToastMsg({
        open: true,
        message: "Export failed. Please try again.",
        severity: "error",
      });
    } finally {
      setTimeout(() => setExporting(false), 2000);
    }
  };

  // Handle User Autocomplete search
  const handleUserSearchChange = async (val: string) => {
    if (!val || val.length < 2) {
      setUserSearchOptions([]);
      return;
    }
    setUserSearchLoading(true);
    try {
      const res = await AdminTransactionReportAPI.searchUsers(val);
      if (res.success && res.data) {
        setUserSearchOptions(res.data);
      }
    } catch (err) {
      console.error("User search failed", err);
    } finally {
      setUserSearchLoading(false);
    }
  };

  // Open Drawer Detail
  const handleOpenDetail = async (txnId: string) => {
    setDrawerLoading(true);
    setDrawerOpen(true);
    setSelectedTxn(null);
    try {
      const res = await AdminTransactionReportAPI.getTransactionDetail(txnId);
      if (res.success && res.data) {
        setSelectedTxn(res.data);
      }
    } catch (err: any) {
      setToastMsg({
        open: true,
        message: err?.response?.data?.detail?.message || "Failed to load transaction detail",
        severity: "error",
      });
    } finally {
      setDrawerLoading(false);
    }
  };

  // Copy to clipboard helper
  const copyToClipboard = (text: string, key: string) => {
    if (!text || text === "—") return;
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 2000);
  };

  // Reset all filters
  const handleResetFilters = () => {
    setCompanyId("ALL");
    setUserType("ALL");
    setUserId("ALL");
    setSelectedUserObj(null);
    setVendorName("ALL");
    setServiceName("ALL");
    setTransactionSource("ALL");
    setTransactionType("ALL");
    setStatusFilter("ALL");
    setFromDate("");
    setToDate("");
    setMinAmount("");
    setMaxAmount("");
    setSearch("");
    setPage(0);
  };

  // Date Presets
  const applyDatePreset = (preset: "today" | "yesterday" | "week" | "month") => {
    const now = new Date();
    let from = new Date();
    let to = new Date();

    if (preset === "today") {
      from = now;
      to = now;
    } else if (preset === "yesterday") {
      from.setDate(now.getDate() - 1);
      to.setDate(now.getDate() - 1);
    } else if (preset === "week") {
      from.setDate(now.getDate() - 7);
      to = now;
    } else if (preset === "month") {
      from.setDate(now.getDate() - 30);
      to = now;
    }

    const formatDateStr = (d: Date) => d.toISOString().split("T")[0];
    setFromDate(formatDateStr(from));
    setToDate(formatDateStr(to));
    setPage(0);
  };

  // Active filters count
  const activeFiltersCount = useMemo(() => {
    let count = 0;
    if (companyId !== "ALL") count++;
    if (userType !== "ALL") count++;
    if (selectedUserObj || userId !== "ALL") count++;
    if (vendorName !== "ALL") count++;
    if (serviceName !== "ALL") count++;
    if (transactionSource !== "ALL") count++;
    if (transactionType !== "ALL") count++;
    if (statusFilter !== "ALL") count++;
    if (fromDate) count++;
    if (toDate) count++;
    if (minAmount) count++;
    if (maxAmount) count++;
    if (debouncedSearch) count++;
    return count;
  }, [
    companyId,
    userType,
    selectedUserObj,
    userId,
    vendorName,
    serviceName,
    transactionSource,
    transactionType,
    statusFilter,
    fromDate,
    toDate,
    minAmount,
    maxAmount,
    debouncedSearch,
  ]);

  // Helper for Status Pill Badge (matches Recharge Report styling)
  const renderStatusBadge = (status: string) => {
    const st = (status || "SUCCESS").toUpperCase();
    if (st === "SUCCESS" || st === "SETTLED") {
      return (
        <Chip
          icon={<CheckCircleIcon sx={{ fontSize: "13px !important", color: "#059669 !important" }} />}
          label="SUCCESS"
          size="small"
          sx={{
            bgcolor: "rgba(16, 185, 129, 0.12)",
            color: "#059669",
            fontWeight: 800,
            fontSize: "10.5px",
            height: 22,
            border: "1px solid rgba(16, 185, 129, 0.3)",
          }}
        />
      );
    }
    if (st === "PENDING" || st === "PROCESSING" || st === "INITIATED") {
      return (
        <Chip
          icon={<AccessTimeIcon sx={{ fontSize: "13px !important", color: "#D97706 !important" }} />}
          label={st}
          size="small"
          sx={{
            bgcolor: "rgba(245, 158, 11, 0.12)",
            color: "#D97706",
            fontWeight: 800,
            fontSize: "10.5px",
            height: 22,
            border: "1px solid rgba(245, 158, 11, 0.3)",
          }}
        />
      );
    }
    if (st === "REVERSED" || st === "REFUNDED") {
      return (
        <Chip
          icon={<ReplayIcon sx={{ fontSize: "13px !important", color: "#7C3AED !important" }} />}
          label={st === "REFUNDED" ? "REFUNDED" : "REVERSED"}
          size="small"
          sx={{
            bgcolor: "rgba(124, 58, 237, 0.12)",
            color: "#7C3AED",
            fontWeight: 800,
            fontSize: "10.5px",
            height: 22,
            border: "1px solid rgba(124, 58, 237, 0.3)",
          }}
        />
      );
    }
    return (
      <Chip
        icon={<CancelIcon sx={{ fontSize: "13px !important", color: "#DC2626 !important" }} />}
        label={st}
        size="small"
        sx={{
          bgcolor: "rgba(239, 68, 68, 0.12)",
          color: "#DC2626",
          fontWeight: 800,
          fontSize: "10.5px",
          height: 22,
          border: "1px solid rgba(239, 68, 68, 0.3)",
        }}
      />
    );
  };

  return (
    <Box
      sx={{
        width: "100%",
        maxWidth: "100%",
        overflowX: "hidden",
        p: { xs: 1.5, sm: 2.5, md: 3 },
        position: "relative",
        color: "#111827",
      }}
    >
      {/* ─────────────────────────────────────────────────────────────
          1. HEADER SECTION
      ───────────────────────────────────────────────────────────── */}
      <Box sx={{ mb: 2.5 }}>
        <Stack
          direction={{ xs: "column", sm: "row" }}
          justifyContent="space-between"
          alignItems={{ xs: "flex-start", sm: "center" }}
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
                  flexShrink: 0,
                }}
              >
                <ReceiptIcon sx={{ fontSize: 22 }} />
              </Box>
              <Box>
                <Typography
                  variant="h5"
                  sx={{ fontWeight: 900, color: "#111827", letterSpacing: "-0.5px" }}
                >
                  Enterprise Transaction Report
                </Typography>
                <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>
                  Centralized Single-Source-of-Truth Financial Ledger across Companies, User Types, Vendors & Services
                </Typography>
              </Box>
            </Stack>
          </Box>

          <Stack direction="row" spacing={1.2} alignItems="center" flexWrap="wrap">
            <Button
              variant="outlined"
              size="small"
              startIcon={
                <RefreshIcon
                  sx={{
                    fontSize: 16,
                    animation: loading ? "spin 0.8s linear infinite" : "none",
                  }}
                />
              }
              onClick={() => {
                fetchData();
                fetchSummary();
              }}
              sx={{
                height: "38px",
                px: 1.8,
                color: "#059669",
                borderColor: "#D1D5DB",
                bgcolor: "#FFFFFF",
                fontSize: "12px",
                fontWeight: 700,
                textTransform: "none",
                borderRadius: "8px",
                "&:hover": { borderColor: "#059669", bgcolor: "rgba(5, 150, 105, 0.06)" },
              }}
            >
              Refresh
            </Button>

            <Button
              variant="contained"
              size="small"
              startIcon={exporting ? <CircularProgress size={16} color="inherit" /> : <FileDownloadIcon sx={{ fontSize: 16 }} />}
              onClick={handleExportCSV}
              disabled={exporting || loading}
              sx={{
                height: "38px",
                px: 2,
                bgcolor: "#059669",
                color: "#FFFFFF",
                fontSize: "12.5px",
                fontWeight: 800,
                textTransform: "none",
                borderRadius: "8px",
                boxShadow: "0 2px 6px rgba(5, 150, 105, 0.25)",
                "&:hover": { bgcolor: "#047857" },
              }}
            >
              Export CSV
            </Button>
          </Stack>
        </Stack>
      </Box>

      {/* ─────────────────────────────────────────────────────────────
          2. DYNAMIC SUMMARY KPI CARDS
      ───────────────────────────────────────────────────────────── */}
      <Grid container spacing={2} sx={{ mb: 2.5 }}>
        {/* Card 1: Total Volume & Count */}
        <Grid item xs={12} sm={6} lg={3}>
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
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
              <Typography
                sx={{
                  color: "#059669",
                  fontWeight: 800,
                  fontSize: "11px",
                  textTransform: "uppercase",
                  letterSpacing: "0.8px",
                }}
              >
                Total Transactions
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
                <LayersIcon sx={{ fontSize: 16 }} />
              </Box>
            </Stack>
            {summaryLoading ? (
              <Skeleton variant="text" width="65%" height={36} />
            ) : (
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: { xs: "20px", md: "24px" },
                  lineHeight: 1.1,
                  color: "#111827",
                  mb: 0.4,
                }}
              >
                {(summary?.total_count || 0).toLocaleString()}
              </Typography>
            )}
            <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
              Vol: <strong style={{ color: "#111827" }}>{formatINR(summary?.total_amount)}</strong>
            </Typography>
          </Paper>
        </Grid>

        {/* Card 2: Total Credit (CR) */}
        <Grid item xs={12} sm={6} lg={3}>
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
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
              <Typography
                sx={{
                  color: "#10B981",
                  fontWeight: 800,
                  fontSize: "11px",
                  textTransform: "uppercase",
                  letterSpacing: "0.8px",
                }}
              >
                Total Credit (CR)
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
                <ArrowDownwardIcon sx={{ fontSize: 16 }} />
              </Box>
            </Stack>
            {summaryLoading ? (
              <Skeleton variant="text" width="65%" height={36} />
            ) : (
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: { xs: "20px", md: "24px" },
                  lineHeight: 1.1,
                  color: "#10B981",
                  mb: 0.4,
                }}
              >
                {formatINR(summary?.total_credit)}
              </Typography>
            )}
            <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
              Inflow across all wallets
            </Typography>
          </Paper>
        </Grid>

        {/* Card 3: Total Debit (DR) */}
        <Grid item xs={12} sm={6} lg={3}>
          <Paper
            elevation={0}
            sx={{
              p: 2,
              borderRadius: "14px",
              bgcolor: "#FFFFFF",
              border: "1px solid #E5E7EB",
              borderLeft: "4px solid #EF4444",
              boxShadow: "0 2px 10px rgba(0,0,0,0.03)",
              transition: "all 0.2s ease-in-out",
              "&:hover": { transform: "translateY(-2px)" },
            }}
          >
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
              <Typography
                sx={{
                  color: "#EF4444",
                  fontWeight: 800,
                  fontSize: "11px",
                  textTransform: "uppercase",
                  letterSpacing: "0.8px",
                }}
              >
                Total Debit (DR)
              </Typography>
              <Box
                sx={{
                  width: 28,
                  height: 28,
                  borderRadius: "8px",
                  bgcolor: "rgba(239, 68, 68, 0.1)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  color: "#EF4444",
                }}
              >
                <ArrowUpwardIcon sx={{ fontSize: 16 }} />
              </Box>
            </Stack>
            {summaryLoading ? (
              <Skeleton variant="text" width="65%" height={36} />
            ) : (
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: { xs: "20px", md: "24px" },
                  lineHeight: 1.1,
                  color: "#EF4444",
                  mb: 0.4,
                }}
              >
                {formatINR(summary?.total_debit)}
              </Typography>
            )}
            <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
              Outflow &amp; Service Consumption
            </Typography>
          </Paper>
        </Grid>

        {/* Card 4: Net Movement */}
        <Grid item xs={12} sm={6} lg={3}>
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
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
              <Typography
                sx={{
                  color: "#2563EB",
                  fontWeight: 800,
                  fontSize: "11px",
                  textTransform: "uppercase",
                  letterSpacing: "0.8px",
                }}
              >
                Net Movement (CR - DR)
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
                <SwapHorizIcon sx={{ fontSize: 16 }} />
              </Box>
            </Stack>
            {summaryLoading ? (
              <Skeleton variant="text" width="65%" height={36} />
            ) : (
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: { xs: "20px", md: "24px" },
                  lineHeight: 1.1,
                  color: (summary?.net_movement || 0) >= 0 ? "#059669" : "#DC2626",
                  mb: 0.4,
                }}
              >
                {formatINR(summary?.net_movement)}
              </Typography>
            )}
            <Typography sx={{ color: "#6B7280", fontSize: "11.5px", fontWeight: 600 }}>
              Success: <b style={{ color: "#059669" }}>{summary?.successful_count || 0}</b> · Failed: <b style={{ color: "#DC2626" }}>{summary?.failed_count || 0}</b> · Rev: <b style={{ color: "#7C3AED" }}>{summary?.reversed_count || 0}</b>
            </Typography>
          </Paper>
        </Grid>
      </Grid>

      {/* ─────────────────────────────────────────────────────────────
          3. DYNAMIC FILTER TOOLBAR & CONTROLS
      ───────────────────────────────────────────────────────────── */}
      <Paper
        elevation={0}
        sx={{
          bgcolor: "#FFFFFF",
          border: "1px solid #E2E8F0",
          boxShadow: "0 2px 8px rgba(0, 0, 0, 0.04)",
          borderRadius: "14px",
          p: { xs: 1.5, sm: 2 },
          mb: 2,
        }}
      >
        {/* Row 1: Primary Dropdown Filters */}
        <Grid container spacing={1.5} alignItems="center">
          {/* Company Filter */}
          <Grid item xs={12} sm={6} md={2.4}>
            <FormControl fullWidth size="small">
              <InputLabel sx={{ color: "#475569", fontSize: "12.5px", fontWeight: 600 }}>Company</InputLabel>
              <Select
                value={companyId}
                label="Company"
                onChange={(e) => {
                  setCompanyId(e.target.value);
                  setPage(0);
                }}
                sx={{
                  bgcolor: "#F9FAFB",
                  color: "#111827",
                  fontSize: "12.5px",
                  fontWeight: 600,
                  borderRadius: "8px",
                  ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                  "&:hover .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                  "&.Mui-focused .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                }}
              >
                <MenuItem value="ALL">All Companies</MenuItem>
                {filterOptions.companies.map((c) => (
                  <MenuItem key={c.id} value={c.id}>
                    {c.name} ({c.code})
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          {/* User Type Filter */}
          <Grid item xs={12} sm={6} md={2.4}>
            <FormControl fullWidth size="small">
              <InputLabel sx={{ color: "#475569", fontSize: "12.5px", fontWeight: 600 }}>User Type</InputLabel>
              <Select
                value={userType}
                label="User Type"
                onChange={(e) => {
                  setUserType(e.target.value);
                  setPage(0);
                }}
                sx={{
                  bgcolor: "#F9FAFB",
                  color: "#111827",
                  fontSize: "12.5px",
                  fontWeight: 600,
                  borderRadius: "8px",
                  ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                  "&:hover .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                  "&.Mui-focused .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                }}
              >
                <MenuItem value="ALL">All User Types</MenuItem>
                {filterOptions.user_types.map((u) => (
                  <MenuItem key={u.code} value={u.code}>
                    {u.name}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          {/* Service Filter */}
          <Grid item xs={12} sm={6} md={2.4}>
            <FormControl fullWidth size="small">
              <InputLabel sx={{ color: "#475569", fontSize: "12.5px", fontWeight: 600 }}>Service</InputLabel>
              <Select
                value={serviceName}
                label="Service"
                onChange={(e) => {
                  setServiceName(e.target.value);
                  setPage(0);
                }}
                sx={{
                  bgcolor: "#F9FAFB",
                  color: "#111827",
                  fontSize: "12.5px",
                  fontWeight: 600,
                  borderRadius: "8px",
                  ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                  "&:hover .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                  "&.Mui-focused .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                }}
              >
                <MenuItem value="ALL">All Services</MenuItem>
                {filterOptions.services.map((s) => (
                  <MenuItem key={s} value={s}>
                    {s}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          {/* Transaction Source Filter */}
          <Grid item xs={12} sm={6} md={2.4}>
            <FormControl fullWidth size="small">
              <InputLabel sx={{ color: "#475569", fontSize: "12.5px", fontWeight: 600 }}>Txn Source</InputLabel>
              <Select
                value={transactionSource}
                label="Txn Source"
                onChange={(e) => {
                  setTransactionSource(e.target.value);
                  setPage(0);
                }}
                sx={{
                  bgcolor: "#F9FAFB",
                  color: "#111827",
                  fontSize: "12.5px",
                  fontWeight: 600,
                  borderRadius: "8px",
                  ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                  "&:hover .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                  "&.Mui-focused .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                }}
              >
                <MenuItem value="ALL">All Sources</MenuItem>
                {filterOptions.sources.map((src) => (
                  <MenuItem key={src.code} value={src.code}>
                    {src.name}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          {/* Status Filter */}
          <Grid item xs={12} sm={6} md={2.4}>
            <FormControl fullWidth size="small">
              <InputLabel sx={{ color: "#475569", fontSize: "12.5px", fontWeight: 600 }}>Status</InputLabel>
              <Select
                value={statusFilter}
                label="Status"
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(0);
                }}
                sx={{
                  bgcolor: "#F9FAFB",
                  color: "#111827",
                  fontSize: "12.5px",
                  fontWeight: 600,
                  borderRadius: "8px",
                  ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                  "&:hover .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                  "&.Mui-focused .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                }}
              >
                <MenuItem value="ALL">All Statuses</MenuItem>
                {filterOptions.statuses.map((st) => (
                  <MenuItem key={st} value={st}>
                    {st}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>
        </Grid>

        {/* Row 2: Search Box & Date Shortcuts */}
        <Grid container spacing={1.5} alignItems="center" sx={{ mt: 1 }}>
          {/* Universal Search */}
          <Grid item xs={12} md={5}>
            <TextField
              fullWidth
              size="small"
              placeholder="Search by Txn ID, Ref ID, Narration, User Name or Company..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon sx={{ color: brandPrimary, fontSize: 18 }} />
                  </InputAdornment>
                ),
                endAdornment: search ? (
                  <InputAdornment position="end">
                    <IconButton size="small" onClick={() => setSearch("")} sx={{ color: "#6B7280" }}>
                      <ClearIcon fontSize="small" />
                    </IconButton>
                  </InputAdornment>
                ) : null,
                sx: {
                  bgcolor: "#F9FAFB",
                  borderRadius: "8px",
                  fontSize: "12.5px",
                  height: "38px",
                  color: "#111827",
                  ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                  "&:hover .MuiOutlinedInput-notchedOutline": { borderColor: brandPrimary },
                },
              }}
            />
          </Grid>

          {/* Quick Date Presets */}
          <Grid item xs={12} md={5}>
            <Stack
              direction="row"
              spacing={0.8}
              alignItems="center"
              sx={{
                overflowX: "auto",
                scrollbarWidth: "thin",
                scrollbarColor: "#CBD5E1 transparent",
                "&::-webkit-scrollbar": { height: "4px" },
                "&::-webkit-scrollbar-thumb": { bgcolor: "#CBD5E1", borderRadius: "4px" },
                py: 0.3,
              }}
            >
              <Stack direction="row" alignItems="center" spacing={0.5} sx={{ color: brandPrimary, mr: 0.5, flexShrink: 0 }}>
                <CalendarMonthIcon sx={{ fontSize: 16 }} />
                <Typography sx={{ fontSize: "11px", color: "#0F172A", fontWeight: 800, textTransform: "uppercase", letterSpacing: "0.5px" }}>
                  Dates:
                </Typography>
              </Stack>
              <Button
                size="small"
                variant="outlined"
                onClick={() => applyDatePreset("today")}
                sx={{
                  px: 1.5,
                  py: 0.4,
                  borderRadius: "999px",
                  color: "#475569",
                  bgcolor: "#F8FAFC",
                  borderColor: "#E2E8F0",
                  fontSize: "11.5px",
                  fontWeight: 600,
                  minWidth: "auto",
                  whiteSpace: "nowrap",
                  textTransform: "none",
                  "&:hover": { bgcolor: "#F1F5F9", color: "#0F172A", borderColor: "#CBD5E1" },
                }}
              >
                Today
              </Button>
              <Button
                size="small"
                variant="outlined"
                onClick={() => applyDatePreset("yesterday")}
                sx={{
                  px: 1.5,
                  py: 0.4,
                  borderRadius: "999px",
                  color: "#475569",
                  bgcolor: "#F8FAFC",
                  borderColor: "#E2E8F0",
                  fontSize: "11.5px",
                  fontWeight: 600,
                  minWidth: "auto",
                  whiteSpace: "nowrap",
                  textTransform: "none",
                  "&:hover": { bgcolor: "#F1F5F9", color: "#0F172A", borderColor: "#CBD5E1" },
                }}
              >
                Yesterday
              </Button>
              <Button
                size="small"
                variant="outlined"
                onClick={() => applyDatePreset("week")}
                sx={{
                  px: 1.5,
                  py: 0.4,
                  borderRadius: "999px",
                  color: "#475569",
                  bgcolor: "#F8FAFC",
                  borderColor: "#E2E8F0",
                  fontSize: "11.5px",
                  fontWeight: 600,
                  minWidth: "auto",
                  whiteSpace: "nowrap",
                  textTransform: "none",
                  "&:hover": { bgcolor: "#F1F5F9", color: "#0F172A", borderColor: "#CBD5E1" },
                }}
              >
                Last 7 Days
              </Button>
              <Button
                size="small"
                variant="outlined"
                onClick={() => applyDatePreset("month")}
                sx={{
                  px: 1.5,
                  py: 0.4,
                  borderRadius: "999px",
                  color: "#475569",
                  bgcolor: "#F8FAFC",
                  borderColor: "#E2E8F0",
                  fontSize: "11.5px",
                  fontWeight: 600,
                  minWidth: "auto",
                  whiteSpace: "nowrap",
                  textTransform: "none",
                  "&:hover": { bgcolor: "#F1F5F9", color: "#0F172A", borderColor: "#CBD5E1" },
                }}
              >
                Last 30 Days
              </Button>
            </Stack>
          </Grid>

          {/* Toggle Advanced Filters & Reset */}
          <Grid item xs={12} md={2}>
            <Stack direction="row" spacing={1} justifyContent={{ xs: "flex-start", md: "flex-end" }} alignItems="center">
              <Button
                size="small"
                variant="outlined"
                startIcon={<FilterListIcon sx={{ fontSize: 16 }} />}
                onClick={() => setShowAdvancedFilters(!showAdvancedFilters)}
                sx={{
                  borderRadius: "20px",
                  height: 34,
                  px: 1.5,
                  color: showAdvancedFilters ? brandPrimary : "#374151",
                  borderColor: showAdvancedFilters ? brandPrimary : "#D1D5DB",
                  bgcolor: showAdvancedFilters ? `${brandPrimary}10` : "#FFFFFF",
                  textTransform: "none",
                  fontWeight: 700,
                  fontSize: "12px",
                  whiteSpace: "nowrap",
                }}
              >
                {showAdvancedFilters ? "Hide" : "More"} ({activeFiltersCount})
              </Button>

              {activeFiltersCount > 0 && (
                <Button
                  size="small"
                  variant="outlined"
                  onClick={handleResetFilters}
                  sx={{
                    borderRadius: "20px",
                    height: 34,
                    px: 1.5,
                    color: "#DC2626",
                    borderColor: "rgba(239, 68, 68, 0.35)",
                    bgcolor: "rgba(239, 68, 68, 0.04)",
                    textTransform: "none",
                    fontWeight: 700,
                    fontSize: "12px",
                    "&:hover": { bgcolor: "rgba(239, 68, 68, 0.1)", borderColor: "#DC2626" },
                  }}
                >
                  Reset
                </Button>
              )}
            </Stack>
          </Grid>
        </Grid>

        {/* Row 3: Collapsible Advanced Filters */}
        <Collapse in={showAdvancedFilters}>
          <Divider sx={{ my: 1.5, borderColor: "#E2E8F0" }} />
          <Grid container spacing={1.5} alignItems="center">
            {/* User Typeahead Autocomplete */}
            <Grid item xs={12} sm={6} md={3}>
              <Autocomplete
                size="small"
                options={userSearchOptions}
                getOptionLabel={(opt) => opt.display_label || opt.name || ""}
                loading={userSearchLoading}
                value={selectedUserObj}
                onChange={(_, val) => {
                  setSelectedUserObj(val);
                  setPage(0);
                }}
                onInputChange={(_, val) => handleUserSearchChange(val)}
                renderInput={(params) => (
                  <TextField
                    {...params}
                    placeholder="Search User / Store..."
                    label="User Typeahead"
                    InputLabelProps={{ sx: { color: "#475569", fontSize: "12.5px", fontWeight: 600 } }}
                    sx={{
                      bgcolor: "#F9FAFB",
                      borderRadius: "8px",
                      input: { color: "#111827", fontSize: "12.5px" },
                      ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                    }}
                  />
                )}
              />
            </Grid>

            {/* Vendor Filter */}
            <Grid item xs={12} sm={6} md={2}>
              <FormControl fullWidth size="small">
                <InputLabel sx={{ color: "#475569", fontSize: "12.5px", fontWeight: 600 }}>Vendor</InputLabel>
                <Select
                  value={vendorName}
                  label="Vendor"
                  onChange={(e) => {
                    setVendorName(e.target.value);
                    setPage(0);
                  }}
                  sx={{
                    bgcolor: "#F9FAFB",
                    color: "#111827",
                    fontSize: "12.5px",
                    fontWeight: 600,
                    borderRadius: "8px",
                    ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                  }}
                >
                  <MenuItem value="ALL">All Vendors</MenuItem>
                  {filterOptions.vendors.map((v) => (
                    <MenuItem key={v} value={v}>
                      {v}
                    </MenuItem>
                  ))}
                </Select>
              </FormControl>
            </Grid>

            {/* Txn Type Filter (CR/DR) */}
            <Grid item xs={12} sm={6} md={2}>
              <FormControl fullWidth size="small">
                <InputLabel sx={{ color: "#475569", fontSize: "12.5px", fontWeight: 600 }}>CR / DR</InputLabel>
                <Select
                  value={transactionType}
                  label="CR / DR"
                  onChange={(e) => {
                    setTransactionType(e.target.value);
                    setPage(0);
                  }}
                  sx={{
                    bgcolor: "#F9FAFB",
                    color: "#111827",
                    fontSize: "12.5px",
                    fontWeight: 600,
                    borderRadius: "8px",
                    ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                  }}
                >
                  <MenuItem value="ALL">All Entries</MenuItem>
                  <MenuItem value="CREDIT">Credit (CR) Only</MenuItem>
                  <MenuItem value="DEBIT">Debit (DR) Only</MenuItem>
                </Select>
              </FormControl>
            </Grid>

            {/* From Date */}
            <Grid item xs={12} sm={6} md={2.5}>
              <TextField
                fullWidth
                size="small"
                type="date"
                label="From Date"
                value={fromDate}
                onChange={(e) => {
                  setFromDate(e.target.value);
                  setPage(0);
                }}
                InputLabelProps={{ shrink: true, sx: { color: "#475569", fontSize: "12px", fontWeight: 700 } }}
                sx={{
                  bgcolor: "#F8FAFC",
                  borderRadius: "8px",
                  input: { color: "#0F172A", fontSize: "12.5px" },
                  ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                }}
              />
            </Grid>

            {/* To Date */}
            <Grid item xs={12} sm={6} md={2.5}>
              <TextField
                fullWidth
                size="small"
                type="date"
                label="To Date"
                value={toDate}
                onChange={(e) => {
                  setToDate(e.target.value);
                  setPage(0);
                }}
                InputLabelProps={{ shrink: true, sx: { color: "#475569", fontSize: "12px", fontWeight: 700 } }}
                sx={{
                  bgcolor: "#F8FAFC",
                  borderRadius: "8px",
                  input: { color: "#0F172A", fontSize: "12.5px" },
                  ".MuiOutlinedInput-notchedOutline": { borderColor: "#CBD5E1" },
                }}
              />
            </Grid>
          </Grid>
        </Collapse>
      </Paper>

      {/* ─────────────────────────────────────────────────────────────
          4. AUTHORITATIVE MASTER TRANSACTION TABLE
      ───────────────────────────────────────────────────────────── */}
      <Paper
        elevation={0}
        sx={{
          bgcolor: "#FFFFFF",
          border: "1px solid #E5E7EB",
          borderRadius: "14px",
          overflow: "hidden",
          boxShadow: "0 2px 10px rgba(0,0,0,0.03)",
          width: "100%",
        }}
      >
        <TableContainer
          sx={{
            maxHeight: "calc(100vh - 380px)",
            minHeight: 380,
            overflowX: "auto",
            scrollbarWidth: "thin",
            scrollbarColor: "#CBD5E1 transparent",
            "&::-webkit-scrollbar": { width: "6px", height: "6px" },
            "&::-webkit-scrollbar-track": { bgcolor: "transparent" },
            "&::-webkit-scrollbar-thumb": { bgcolor: "#CBD5E1", borderRadius: "6px" },
          }}
        >
          <Table stickyHeader size="small" sx={{ minWidth: 1480 }}>
            <TableHead>
              <TableRow sx={{ bgcolor: "#F9FAFB", borderBottom: "1px solid #E5E7EB" }}>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, pl: 2, minWidth: 145, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Date / Time
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 150, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Txn ID
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 120, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Company
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 155, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  User / Store
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 105, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  User Type
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 125, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Vendor
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 125, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Txn Source
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 135, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Service
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 75, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Type
                </TableCell>
                <TableCell align="right" sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 110, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  CR (₹)
                </TableCell>
                <TableCell align="right" sx={{ bgcolor: "#F9FAFB", color: "#DC2626", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 110, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  DR (₹)
                </TableCell>
                <TableCell align="right" sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 120, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Opening Bal (₹)
                </TableCell>
                <TableCell align="right" sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 120, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Closing Bal (₹)
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 110, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Status
                </TableCell>
                <TableCell sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, minWidth: 140, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Service Ref
                </TableCell>
                <TableCell align="center" sx={{ bgcolor: "#F9FAFB", color: "#059669", fontWeight: 800, fontSize: "11px", textTransform: "uppercase", py: 1.4, pr: 2, minWidth: 85, whiteSpace: "nowrap", borderBottom: "1px solid #E5E7EB" }}>
                  Action
                </TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {loading ? (
                Array.from({ length: 8 }).map((_, idx) => (
                  <TableRow key={idx}>
                    {Array.from({ length: 16 }).map((_, cIdx) => (
                      <TableCell key={cIdx} sx={{ py: 1.8, borderColor: "#F1F5F9" }}>
                        <Skeleton variant="text" height={24} />
                      </TableCell>
                    ))}
                  </TableRow>
                ))
              ) : items.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={16} align="center" sx={{ py: 8, borderColor: "transparent" }}>
                    <Box sx={{ textAlign: "center" }}>
                      <AssessmentIcon sx={{ fontSize: 44, color: "#9CA3AF", mb: 1 }} />
                      <Typography sx={{ fontWeight: 800, fontSize: "15px", color: "#111827" }}>
                        No transactions found
                      </Typography>
                      <Typography variant="caption" sx={{ color: "#6B7280", display: "block", mt: 0.5 }}>
                        Try adjusting your filters or search terms.
                      </Typography>
                    </Box>
                  </TableCell>
                </TableRow>
              ) : (
                items.map((row, index) => {
                  const isCredit = row.entry_type === "CREDIT";

                  return (
                    <TableRow
                      key={row.id || index}
                      hover
                      sx={{
                        height: 50,
                        "&:hover": { bgcolor: "rgba(5, 150, 105, 0.04) !important" },
                        "&:nth-of-type(even)": { bgcolor: "#FAFBFD" },
                        borderColor: "#F1F5F9",
                      }}
                    >
                      {/* Date / Time */}
                      <TableCell sx={{ fontSize: "11.5px", py: 1.2, pl: 2, borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Typography variant="body2" sx={{ fontWeight: 600, fontSize: "12px", color: "#111827" }}>
                          {row.date}
                        </Typography>
                        <Typography variant="caption" sx={{ color: "#6B7280", fontSize: "10.5px" }}>
                          {row.time}
                        </Typography>
                      </TableCell>

                      {/* Txn ID */}
                      <TableCell sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Stack direction="row" alignItems="center" spacing={0.5}>
                          <Tooltip title={row.txn_id}>
                            <Typography
                              variant="body2"
                              onClick={() => handleOpenDetail(row.txn_id)}
                              sx={{
                                fontFamily: "monospace",
                                fontWeight: 700,
                                fontSize: "12px",
                                color: "#111827",
                                cursor: "pointer",
                                maxWidth: 170,
                                overflow: "hidden",
                                textOverflow: "ellipsis",
                                "&:hover": { color: "#059669", textDecoration: "underline" },
                              }}
                            >
                              {row.txn_id}
                            </Typography>
                          </Tooltip>
                          <Tooltip title={copiedKey === `txn-${row.txn_id}` ? "Copied!" : "Copy Txn ID"}>
                            <IconButton
                              size="small"
                              onClick={() => copyToClipboard(row.txn_id, `txn-${row.txn_id}`)}
                              sx={{ p: 0.3, opacity: 0.65, "&:hover": { opacity: 1 }, color: copiedKey === `txn-${row.txn_id}` ? "#059669" : "#6B7280" }}
                            >
                              {copiedKey === `txn-${row.txn_id}` ? <CheckIcon sx={{ fontSize: 13 }} /> : <ContentCopyIcon sx={{ fontSize: 13 }} />}
                            </IconButton>
                          </Tooltip>
                        </Stack>
                      </TableCell>

                      {/* Company */}
                      <TableCell sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Chip
                          label={row.company_name || "—"}
                          size="small"
                          sx={{
                            bgcolor: "rgba(37, 99, 235, 0.08)",
                            color: "#2563EB",
                            border: "1px solid rgba(37, 99, 235, 0.2)",
                            fontWeight: 700,
                            fontSize: "11px",
                            height: 22,
                          }}
                        />
                      </TableCell>

                      {/* User / Store */}
                      <TableCell sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Typography variant="body2" sx={{ fontWeight: 700, fontSize: "12px", color: "#111827" }}>
                          {row.user_name}
                        </Typography>
                        <Typography variant="caption" sx={{ color: "#6B7280", fontSize: "10.5px", fontFamily: "monospace" }}>
                          {row.user_code !== "—" ? row.user_code : row.user_mobile}
                        </Typography>
                      </TableCell>

                      {/* User Type */}
                      <TableCell sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Chip
                          label={row.user_type}
                          size="small"
                          sx={{
                            bgcolor: "#F3F4F6",
                            color: "#374151",
                            border: "1px solid #E5E7EB",
                            fontWeight: 700,
                            fontSize: "10.5px",
                            height: 21,
                          }}
                        />
                      </TableCell>

                      {/* Vendor */}
                      <TableCell sx={{ color: "#374151", fontSize: "12px", fontWeight: 600, borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        {row.vendor_name}
                      </TableCell>

                      {/* Txn Source */}
                      <TableCell sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Chip
                          label={row.transaction_source}
                          size="small"
                          sx={{
                            bgcolor: "#F8FAFC",
                            color: "#475569",
                            border: "1px solid #E2E8F0",
                            fontWeight: 600,
                            fontSize: "10.5px",
                            height: 21,
                          }}
                        />
                      </TableCell>

                      {/* Service */}
                      <TableCell sx={{ color: "#111827", fontWeight: 700, fontSize: "12px", borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        {row.service_name}
                      </TableCell>

                      {/* Type (CR/DR Badge) */}
                      <TableCell sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Chip
                          label={isCredit ? "CR" : "DR"}
                          size="small"
                          sx={{
                            bgcolor: isCredit ? "rgba(16, 185, 129, 0.12)" : "rgba(239, 68, 68, 0.12)",
                            color: isCredit ? "#059669" : "#DC2626",
                            border: isCredit ? "1px solid rgba(16, 185, 129, 0.3)" : "1px solid rgba(239, 68, 68, 0.3)",
                            fontWeight: 800,
                            fontSize: "10.5px",
                            height: 22,
                            width: 40,
                          }}
                        />
                      </TableCell>

                      {/* CR Amount (Strict Financial Column) */}
                      <TableCell align="right" sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Typography
                          variant="body2"
                          sx={{
                            fontWeight: 800,
                            fontSize: "12.5px",
                            fontFamily: "monospace",
                            color: row.cr > 0 ? "#059669" : "#9CA3AF",
                          }}
                        >
                          {row.cr > 0 ? formatINR(row.cr) : "—"}
                        </Typography>
                      </TableCell>

                      {/* DR Amount (Strict Financial Column) */}
                      <TableCell align="right" sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Typography
                          variant="body2"
                          sx={{
                            fontWeight: 800,
                            fontSize: "12.5px",
                            fontFamily: "monospace",
                            color: row.dr > 0 ? "#DC2626" : "#9CA3AF",
                          }}
                        >
                          {row.dr > 0 ? formatINR(row.dr) : "—"}
                        </Typography>
                      </TableCell>

                      {/* Opening Balance */}
                      <TableCell align="right" sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Typography variant="body2" sx={{ fontWeight: 600, fontSize: "12px", fontFamily: "monospace", color: "#4B5563" }}>
                          {formatINR(row.opening_balance)}
                        </Typography>
                      </TableCell>

                      {/* Closing Balance */}
                      <TableCell align="right" sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Typography variant="body2" sx={{ fontWeight: 700, fontSize: "12px", fontFamily: "monospace", color: "#2563EB" }}>
                          {formatINR(row.closing_balance)}
                        </Typography>
                      </TableCell>

                      {/* Status */}
                      <TableCell sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        {renderStatusBadge(row.status)}
                      </TableCell>

                      {/* Service Ref */}
                      <TableCell sx={{ borderColor: "#F1F5F9", whiteSpace: "nowrap" }}>
                        <Tooltip title={row.service_reference || "—"}>
                          <Typography
                            variant="caption"
                            sx={{
                              fontFamily: "monospace",
                              color: "#374151",
                              fontSize: "11.5px",
                              maxWidth: 145,
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              display: "inline-block",
                            }}
                          >
                            {row.service_reference}
                          </Typography>
                        </Tooltip>
                      </TableCell>

                      {/* Action */}
                      <TableCell align="center" sx={{ borderColor: "#F1F5F9", pr: 2, whiteSpace: "nowrap" }}>
                        <Tooltip title="View Transaction Audit Trail">
                          <IconButton
                            size="small"
                            onClick={() => handleOpenDetail(row.txn_id)}
                            sx={{
                              color: "#059669",
                              bgcolor: "rgba(5, 150, 105, 0.08)",
                              "&:hover": { bgcolor: "rgba(5, 150, 105, 0.16)" },
                            }}
                          >
                            <VisibilityIcon sx={{ fontSize: 16 }} />
                          </IconButton>
                        </Tooltip>
                      </TableCell>
                    </TableRow>
                  );
                })
              )}
            </TableBody>
          </Table>
        </TableContainer>

        {/* Server-Side Pagination */}
        <TablePagination
          component="div"
          count={totalRecords}
          page={page}
          onPageChange={(_, newPage) => setPage(newPage)}
          rowsPerPage={rowsPerPage}
          onRowsPerPageChange={(e) => {
            setRowsPerPage(parseInt(e.target.value, 10));
            setPage(0);
          }}
          rowsPerPageOptions={[10, 25, 50, 100]}
          sx={{
            bgcolor: "#FFFFFF",
            color: "#374151",
            borderTop: "1px solid #E5E7EB",
            ".MuiTablePagination-selectLabel, .MuiTablePagination-displayedRows": {
              fontSize: "12px",
              color: "#4B5563",
              fontWeight: 600,
            },
            ".MuiTablePagination-select": {
              color: "#111827",
              fontSize: "12px",
              fontWeight: 700,
            },
            ".MuiSvgIcon-root": {
              color: "#059669",
            },
          }}
        />
      </Paper>

      {/* ─────────────────────────────────────────────────────────────
          5. INTERACTIVE DETAILS DRAWER & AUDIT TRAIL
      ───────────────────────────────────────────────────────────── */}
      <Drawer
        anchor="right"
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        PaperProps={{
          sx: {
            width: { xs: "100%", sm: 520, md: 580 },
            bgcolor: "#F8FAFC",
            color: "#111827",
            borderLeft: "1px solid #E5E7EB",
            p: { xs: 2, sm: 3 },
          },
        }}
      >
        {drawerLoading ? (
          <Box sx={{ p: 4, textAlign: "center" }}>
            <CircularProgress size={36} sx={{ color: "#059669", mb: 2 }} />
            <Typography variant="body2" sx={{ color: "#6B7280", fontWeight: 600 }}>
              Loading authoritative transaction lifecycle...
            </Typography>
          </Box>
        ) : !selectedTxn ? (
          <Box sx={{ p: 4, textAlign: "center" }}>
            <ErrorOutlinedIcon sx={{ fontSize: 48, color: "#DC2626", mb: 1 }} />
            <Typography variant="body1" sx={{ color: "#111827", fontWeight: 800 }}>
              Transaction Not Found
            </Typography>
          </Box>
        ) : (
          <Box>
            {/* Drawer Header */}
            <Stack direction="row" justifyContent="space-between" alignItems="flex-start" sx={{ mb: 2.5 }}>
              <Box>
                <Stack direction="row" spacing={1} alignItems="center">
                  <Typography variant="h6" sx={{ fontWeight: 900, color: "#111827" }}>
                    Transaction Details
                  </Typography>
                  {renderStatusBadge(selectedTxn.status)}
                </Stack>
                <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>
                  {selectedTxn.date_time}
                </Typography>
              </Box>
              <IconButton onClick={() => setDrawerOpen(false)} sx={{ color: "#6B7280", bgcolor: "#FFFFFF", border: "1px solid #E5E7EB" }}>
                <CloseIcon fontSize="small" />
              </IconButton>
            </Stack>

            {/* Financial Impact Card */}
            <Paper
              elevation={0}
              sx={{
                bgcolor: "#FFFFFF",
                border: "1px solid #E5E7EB",
                borderRadius: "14px",
                p: 2,
                mb: 2.5,
                boxShadow: "0 2px 8px rgba(0,0,0,0.03)",
              }}
            >
              <Stack direction="row" justifyContent="space-between" alignItems="center">
                <Box>
                  <Typography variant="caption" sx={{ color: "#6B7280", textTransform: "uppercase", fontWeight: 800, fontSize: "10.5px", letterSpacing: "0.6px" }}>
                    Transaction Amount
                  </Typography>
                  <Typography
                    variant="h4"
                    sx={{
                      fontWeight: 900,
                      fontFamily: "monospace",
                      color: selectedTxn.entry_type === "CREDIT" ? "#059669" : "#DC2626",
                      mt: 0.5,
                    }}
                  >
                    {selectedTxn.entry_type === "CREDIT" ? "+" : "-"} {formatINR(selectedTxn.amount)}
                  </Typography>
                </Box>
                <Chip
                  label={selectedTxn.entry_type}
                  sx={{
                    bgcolor: selectedTxn.entry_type === "CREDIT" ? "rgba(16, 185, 129, 0.12)" : "rgba(239, 68, 68, 0.12)",
                    color: selectedTxn.entry_type === "CREDIT" ? "#059669" : "#DC2626",
                    border: selectedTxn.entry_type === "CREDIT" ? "1px solid rgba(16, 185, 129, 0.3)" : "1px solid rgba(239, 68, 68, 0.3)",
                    fontWeight: 900,
                    fontSize: "12px",
                  }}
                />
              </Stack>

              <Divider sx={{ my: 1.5, borderColor: "#E5E7EB" }} />

              <Grid container spacing={1}>
                <Grid item xs={6}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>
                    Opening Balance
                  </Typography>
                  <Typography variant="body2" sx={{ fontWeight: 700, fontFamily: "monospace", color: "#374151" }}>
                    {formatINR(selectedTxn.opening_balance)}
                  </Typography>
                </Grid>
                <Grid item xs={6} sx={{ textAlign: "right" }}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>
                    Closing Balance
                  </Typography>
                  <Typography variant="body2" sx={{ fontWeight: 800, fontFamily: "monospace", color: "#2563EB" }}>
                    {formatINR(selectedTxn.closing_balance)}
                  </Typography>
                </Grid>
              </Grid>
            </Paper>

            {/* Entity & Transaction Meta Grid */}
            <Typography variant="subtitle2" sx={{ fontWeight: 800, color: "#059669", mb: 1, textTransform: "uppercase", fontSize: "11px", letterSpacing: "0.7px" }}>
              Core Metadata
            </Typography>
            <Paper elevation={0} sx={{ bgcolor: "#FFFFFF", border: "1px solid #E5E7EB", borderRadius: "12px", p: 2, mb: 2.5 }}>
              <Grid container spacing={1.5}>
                <Grid item xs={6}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>Txn ID</Typography>
                  <Typography variant="body2" sx={{ fontFamily: "monospace", fontWeight: 700, color: "#111827", wordBreak: "break-all" }}>
                    {selectedTxn.txn_id}
                  </Typography>
                </Grid>
                <Grid item xs={6}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>Company</Typography>
                  <Typography variant="body2" sx={{ fontWeight: 700, color: "#111827" }}>
                    {selectedTxn.company_name} ({selectedTxn.company_code})
                  </Typography>
                </Grid>
                <Grid item xs={6}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>User / Store</Typography>
                  <Typography variant="body2" sx={{ fontWeight: 700, color: "#111827" }}>
                    {selectedTxn.user_name}
                  </Typography>
                </Grid>
                <Grid item xs={6}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>User Type / Code</Typography>
                  <Typography variant="body2" sx={{ fontWeight: 700, color: "#111827" }}>
                    {selectedTxn.user_type} • {selectedTxn.user_code}
                  </Typography>
                </Grid>
                <Grid item xs={6}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>Service / Vendor</Typography>
                  <Typography variant="body2" sx={{ fontWeight: 700, color: "#111827" }}>
                    {selectedTxn.service_name} • {selectedTxn.vendor_name}
                  </Typography>
                </Grid>
                <Grid item xs={6}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>Wallet Type</Typography>
                  <Typography variant="body2" sx={{ fontWeight: 700, color: "#111827" }}>
                    {selectedTxn.wallet_type}
                  </Typography>
                </Grid>
                <Grid item xs={12}>
                  <Typography variant="caption" sx={{ color: "#6B7280", fontWeight: 600 }}>Service Ref / Narration</Typography>
                  <Typography variant="body2" sx={{ color: "#374151", fontSize: "12px", mt: 0.2 }}>
                    {selectedTxn.narration} ({selectedTxn.service_reference})
                  </Typography>
                </Grid>
              </Grid>
            </Paper>

            {/* Lifecycle Audit Trail */}
            <Typography variant="subtitle2" sx={{ fontWeight: 800, color: "#059669", mb: 1.5, textTransform: "uppercase", fontSize: "11px", letterSpacing: "0.7px" }}>
              Authoritative Lifecycle Audit Trail
            </Typography>
            <Box sx={{ pl: 1, borderLeft: "2px solid rgba(5, 150, 105, 0.25)", ml: 1, mb: 3 }}>
              {selectedTxn.audit_trail && selectedTxn.audit_trail.length > 0 ? (
                selectedTxn.audit_trail.map((step, sIdx) => (
                  <Box key={sIdx} sx={{ position: "relative", mb: 2, pl: 2 }}>
                    <Box
                      sx={{
                        position: "absolute",
                        left: -11,
                        top: 2,
                        width: 16,
                        height: 16,
                        borderRadius: "50%",
                        bgcolor: step.status === "SUCCESS" ? "#059669" : (step.status === "REVERSED" ? "#7C3AED" : "#2563EB"),
                        border: "2px solid #F8FAFC",
                      }}
                    />
                    <Stack direction="row" justifyContent="space-between" alignItems="center">
                      <Typography variant="body2" sx={{ fontWeight: 800, color: "#111827" }}>
                        {step.action}
                      </Typography>
                      <Chip
                        label={step.status}
                        size="small"
                        sx={{
                          height: 20,
                          fontSize: "10px",
                          fontWeight: 800,
                          bgcolor: "#F3F4F6",
                          color: "#374151",
                          border: "1px solid #E5E7EB",
                        }}
                      />
                    </Stack>
                    <Typography variant="caption" sx={{ color: "#4B5563", display: "block", mt: 0.3 }}>
                      {step.description}
                    </Typography>
                    <Typography variant="caption" sx={{ color: "#6B7280", fontSize: "10.5px" }}>
                      Actor: {step.actor} • {step.timestamp}
                    </Typography>
                  </Box>
                ))
              ) : (
                <Typography variant="caption" sx={{ color: "#6B7280" }}>
                  No extra audit events recorded.
                </Typography>
              )}
            </Box>
          </Box>
        )}
      </Drawer>

      {/* Toast Notification */}
      <Snackbar
        open={toastMsg.open}
        autoHideDuration={4000}
        onClose={() => setToastMsg({ ...toastMsg, open: false })}
        anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
      >
        <Alert
          onClose={() => setToastMsg({ ...toastMsg, open: false })}
          severity={toastMsg.severity}
          sx={{
            width: "100%",
            bgcolor: "#FFFFFF",
            color: "#111827",
            border: "1px solid #E5E7EB",
            boxShadow: "0 4px 16px rgba(0,0,0,0.08)",
            fontWeight: 600,
          }}
        >
          {toastMsg.message}
        </Alert>
      </Snackbar>
    </Box>
  );
}
