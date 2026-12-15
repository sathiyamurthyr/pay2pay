"use client";

import React, { useState } from "react";
import {
  Box,
  Button,
  Checkbox,
  Chip,
  Collapse,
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
  Stack,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import ArrowDropDownIcon from "@mui/icons-material/ArrowDropDown";
import CalendarMonthIcon from "@mui/icons-material/CalendarMonth";
import ClearIcon from "@mui/icons-material/Clear";
import FileDownloadIcon from "@mui/icons-material/FileDownload";
import FilterListIcon from "@mui/icons-material/FilterList";
import FullscreenIcon from "@mui/icons-material/Fullscreen";
import FullscreenExitIcon from "@mui/icons-material/FullscreenExit";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import RefreshIcon from "@mui/icons-material/Refresh";
import SearchIcon from "@mui/icons-material/Search";
import TableRowsIcon from "@mui/icons-material/TableRows";
import ViewColumnIcon from "@mui/icons-material/ViewColumn";

export type ReportDatePresetKey =
  | "ALL"
  | "TODAY"
  | "YESTERDAY"
  | "7_DAYS"
  | "30_DAYS"
  | "THIS_MONTH"
  | "CUSTOM";

export type ReportTableDensity = "compact" | "medium" | "comfortable";

export interface ReportToggleableColumn {
  id: string;
  label: string;
}

export interface ReportExportAction {
  id: string;
  label: string;
  icon?: React.ReactNode;
  onClick: () => void;
  disabled?: boolean;
}

export interface GlobalAdminReportHeaderProps {
  title: string;
  subtitle: string;
  icon?: React.ReactNode;
  brandPrimary?: string;
  brandSecondary?: string;
  lastUpdatedTime?: string;
  contextBadge?: React.ReactNode;
  headerActions?: React.ReactNode;
  summaryCards?: React.ReactNode;

  // Section A: Date Range
  datePreset: ReportDatePresetKey;
  fromDate: string;
  toDate: string;
  customFrom: string;
  customTo: string;
  onCustomFromChange: (value: string) => void;
  onCustomToChange: (value: string) => void;
  onDatePresetSelect: (preset: ReportDatePresetKey) => void;
  onApplyCustomDates: () => void;
  dateRangeRecordCount: number;
  recordNounSingular?: string;
  recordNounPlural?: string;

  // Section B: Filters
  filterControls: React.ReactNode;
  filterExtraRight?: React.ReactNode;
  moreFiltersOpen?: boolean;
  onToggleMoreFilters?: () => void;
  moreFiltersLabel?: string;
  onResetFilters?: () => void;
  showResetButton?: boolean;
  advancedFilters?: React.ReactNode;

  // Section C: Search & Action Toolbar
  searchValue: string;
  searchPlaceholder?: string;
  onSearchChange: (value: string) => void;
  onSearchClear?: () => void;
  onApplyFilters: () => void;
  applyDisabled?: boolean;
  density?: ReportTableDensity;
  onDensityChange?: (density: ReportTableDensity) => void;
  columns?: ReportToggleableColumn[];
  hiddenColumns?: Set<string>;
  onToggleColumn?: (colId: string) => void;
  exportActions?: ReportExportAction[];
  exportDisabled?: boolean;
  onRefresh?: () => void;
  refreshing?: boolean;
  isFullscreen?: boolean;
  onToggleFullscreen?: () => void;
  totalRecords: number;
}

export function formatToIstYmd(dateObj: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(dateObj);
}

export function computePresetDateRange(preset: ReportDatePresetKey): {
  from: string;
  to: string;
} {
  const today = formatToIstYmd();
  if (preset === "TODAY") {
    return { from: today, to: today };
  }
  if (preset === "YESTERDAY") {
    const y = new Date();
    y.setDate(y.getDate() - 1);
    const yStr = formatToIstYmd(y);
    return { from: yStr, to: yStr };
  }
  if (preset === "THIS_MONTH") {
    return { from: `${today.slice(0, 7)}-01`, to: today };
  }
  if (preset === "7_DAYS") {
    const d = new Date();
    d.setDate(d.getDate() - 7);
    return { from: formatToIstYmd(d), to: today };
  }
  if (preset === "30_DAYS") {
    const d = new Date();
    d.setDate(d.getDate() - 30);
    return { from: formatToIstYmd(d), to: today };
  }
  return { from: "", to: "" };
}

export function formatDisplayDateRange(
  from: string,
  to: string,
  preset: string
): string {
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
      const d = new Date(
        Number(parts[0]),
        Number(parts[1]) - 1,
        Number(parts[2])
      );
      return d.toLocaleDateString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      });
    }
    return s;
  };
  if (from === to && from) return formatStr(from);
  return `${formatStr(from) || "Start"} – ${formatStr(to) || "Today"}`;
}

const DATE_PRESETS: Array<{ key: ReportDatePresetKey; label: string }> = [
  { key: "ALL", label: "All" },
  { key: "TODAY", label: "Today" },
  { key: "YESTERDAY", label: "Yesterday" },
  { key: "7_DAYS", label: "7 Days" },
  { key: "30_DAYS", label: "30 Days" },
  { key: "THIS_MONTH", label: "This Month" },
  { key: "CUSTOM", label: "Custom Range" },
];

export const GlobalAdminReportHeader: React.FC<GlobalAdminReportHeaderProps> = ({
  title,
  subtitle,
  icon,
  brandPrimary = "#A20A3A",
  brandSecondary = "#EA580C",
  lastUpdatedTime,
  contextBadge,
  headerActions,
  summaryCards,

  datePreset,
  fromDate,
  toDate,
  customFrom,
  customTo,
  onCustomFromChange,
  onCustomToChange,
  onDatePresetSelect,
  onApplyCustomDates,
  dateRangeRecordCount,
  recordNounSingular = "transaction",
  recordNounPlural = "transactions",

  filterControls,
  filterExtraRight,
  moreFiltersOpen,
  onToggleMoreFilters,
  moreFiltersLabel,
  onResetFilters,
  showResetButton = true,
  advancedFilters,

  searchValue,
  searchPlaceholder = "Search transactions...",
  onSearchChange,
  onSearchClear,
  onApplyFilters,
  applyDisabled = false,
  density = "medium",
  onDensityChange,
  columns,
  hiddenColumns,
  onToggleColumn,
  exportActions,
  exportDisabled = false,
  onRefresh,
  refreshing = false,
  isFullscreen = false,
  onToggleFullscreen,
  totalRecords,
}) => {
  const [customDateOpen, setCustomDateOpen] = useState(false);
  const [densityAnchorEl, setDensityAnchorEl] = useState<HTMLElement | null>(null);
  const [columnsAnchorEl, setColumnsAnchorEl] = useState<HTMLElement | null>(null);
  const [exportAnchorEl, setExportAnchorEl] = useState<HTMLElement | null>(null);

  return (
    <>
      {/* ── 1. PAGE TITLE & BRAND HEADER ── */}
      <Box sx={{ mb: 2.5 }}>
        <Stack
          direction={{ xs: "column", sm: "row" }}
          alignItems={{ xs: "flex-start", sm: "center" }}
          justifyContent="space-between"
          spacing={2}
        >
          <Box>
            <Stack direction="row" alignItems="center" spacing={1.5}>
              {icon && (
                <Box
                  sx={{
                    width: 40,
                    height: 40,
                    borderRadius: "12px",
                    background:
                      "linear-gradient(135deg, rgba(162, 10, 58, 0.12) 0%, rgba(234, 88, 12, 0.16) 100%)",
                    border: "1px solid rgba(162, 10, 58, 0.25)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    color: brandPrimary,
                    flexShrink: 0,
                  }}
                >
                  {icon}
                </Box>
              )}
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

          <Stack direction="row" alignItems="center" spacing={1.2} flexWrap="wrap">
            {contextBadge}
            {lastUpdatedTime && (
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
            )}
            {headerActions}
          </Stack>
        </Stack>
      </Box>

      {/* ── 2. OPTIONAL KPI SUMMARY CARDS SLOT ── */}
      {summaryCards}

      {/* ── 3A. DATE RANGE SECTION ── */}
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

            {DATE_PRESETS.map((preset) => {
              const isSelected = datePreset === preset.key;
              return (
                <Box
                  key={preset.key}
                  role="button"
                  tabIndex={0}
                  onClick={() => {
                    if (preset.key === "CUSTOM") {
                      setCustomDateOpen(true);
                    } else {
                      onDatePresetSelect(preset.key);
                    }
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      if (preset.key === "CUSTOM") setCustomDateOpen(true);
                      else onDatePresetSelect(preset.key);
                    }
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
              onChange={(e) => onCustomFromChange(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") onApplyCustomDates();
              }}
              InputLabelProps={{
                shrink: true,
                sx: { color: "#475569", fontSize: "11px", fontWeight: 700 },
              }}
              inputProps={{
                sx: { color: "#0F172A", fontSize: "12px", py: 0.5, px: 1, height: "18px" },
              }}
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
              onChange={(e) => onCustomToChange(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") onApplyCustomDates();
              }}
              InputLabelProps={{
                shrink: true,
                sx: { color: "#475569", fontSize: "11px", fontWeight: 700 },
              }}
              inputProps={{
                sx: { color: "#0F172A", fontSize: "12px", py: 0.5, px: 1, height: "18px" },
              }}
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
              onClick={onApplyCustomDates}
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
        <Stack
          direction="row"
          alignItems="center"
          justifyContent="space-between"
          sx={{ flexWrap: "wrap", gap: 1 }}
        >
          <Typography sx={{ fontSize: "12px", color: "#64748B", fontWeight: 500 }}>
            Showing records for{" "}
            <strong style={{ color: "#0F172A" }}>
              {formatDisplayDateRange(fromDate, toDate, datePreset)}
            </strong>
          </Typography>
          <Typography sx={{ fontSize: "11.5px", color: brandPrimary, fontWeight: 700 }}>
            {dateRangeRecordCount.toLocaleString("en-IN")}{" "}
            {dateRangeRecordCount === 1 ? recordNounSingular : recordNounPlural} found
          </Typography>
        </Stack>
      </Paper>

      {/* ── 3B. FILTER SECTION ── */}
      <Paper
        elevation={0}
        sx={{
          mb: 2,
          p: 1.5,
          px: { xs: 1.5, sm: 2 },
          borderRadius: "14px",
          bgcolor: "#FFFFFF",
          border: "1px solid #E5E7EB",
          boxShadow: "0 2px 8px rgba(0,0,0,0.03)",
        }}
      >
        <Box
          sx={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 1.2,
          }}
        >
          <Box
            sx={{
              display: "flex",
              alignItems: "center",
              flexWrap: "wrap",
              gap: 1,
              flex: 1,
              minWidth: 0,
            }}
          >
            {filterControls}

            {onToggleMoreFilters && (
              <Button
                size="small"
                variant="outlined"
                startIcon={<FilterListIcon sx={{ fontSize: 16 }} />}
                onClick={onToggleMoreFilters}
                sx={{
                  borderRadius: "20px",
                  height: 36,
                  px: 1.8,
                  color: moreFiltersOpen ? brandPrimary : "#374151",
                  borderColor: moreFiltersOpen ? brandPrimary : "#D1D5DB",
                  bgcolor: moreFiltersOpen ? `${brandPrimary}10` : "#FFFFFF",
                  textTransform: "none",
                  fontWeight: 700,
                  fontSize: "12px",
                  whiteSpace: "nowrap",
                }}
              >
                {moreFiltersLabel || (moreFiltersOpen ? "Hide Filters" : "More Filters")}
              </Button>
            )}

            {showResetButton && onResetFilters && (
              <Button
                size="small"
                variant="outlined"
                onClick={onResetFilters}
                sx={{
                  borderRadius: "20px",
                  height: 36,
                  px: 2,
                  fontSize: "12.5px",
                  fontWeight: 700,
                  textTransform: "none",
                  color: "#4B5563",
                  borderColor: "#D1D5DB",
                  bgcolor: "#FFFFFF",
                  whiteSpace: "nowrap",
                  "&:hover": {
                    borderColor: brandPrimary,
                    color: brandPrimary,
                    bgcolor: `${brandPrimary}08`,
                  },
                }}
              >
                Reset
              </Button>
            )}
          </Box>

          {filterExtraRight}
        </Box>

        {advancedFilters && (
          <Collapse in={Boolean(moreFiltersOpen)}>
            <Divider sx={{ my: 1.5, borderColor: "#E2E8F0" }} />
            {advancedFilters}
          </Collapse>
        )}
      </Paper>

      {/* ── 3C. SEARCH AND ACTION TOOLBAR ── */}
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
        <Box sx={{ flex: 1, minWidth: { xs: "100%", lg: "300px" }, maxWidth: { lg: "460px" } }}>
          <TextField
            fullWidth
            size="small"
            placeholder={searchPlaceholder}
            value={searchValue}
            onChange={(e) => onSearchChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") onApplyFilters();
            }}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon sx={{ color: brandPrimary, fontSize: 18 }} />
                </InputAdornment>
              ),
              endAdornment: searchValue ? (
                <InputAdornment position="end">
                  <IconButton
                    size="small"
                    onClick={() => {
                      if (onSearchClear) onSearchClear();
                      else onSearchChange("");
                    }}
                    sx={{ color: "#6B7280" }}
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
                color: "#111827",
              },
            }}
          />
        </Box>

        <Stack
          direction="row"
          alignItems="center"
          spacing={1}
          sx={{ flexWrap: "wrap", justifyContent: { xs: "flex-start", lg: "flex-end" }, rowGap: 1 }}
        >
          <Button
            size="small"
            variant="contained"
            onClick={onApplyFilters}
            disabled={applyDisabled}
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

          {onDensityChange && (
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
                bgcolor: "#FFFFFF",
              }}
            >
              {density === "compact"
                ? "Compact"
                : density === "comfortable"
                ? "Comfortable"
                : "Medium"}
            </Button>
          )}

          {columns && columns.length > 0 && onToggleColumn && (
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
                bgcolor: "#FFFFFF",
              }}
            >
              Columns
            </Button>
          )}

          {exportActions && exportActions.length > 0 && (
            <Button
              size="small"
              variant="outlined"
              disabled={exportDisabled}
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
                bgcolor: "#FFFFFF",
              }}
            >
              Export
            </Button>
          )}

          {onRefresh && (
            <Tooltip title="Refresh Data">
              <IconButton
                size="small"
                onClick={onRefresh}
                disabled={refreshing}
                sx={{
                  width: 38,
                  height: 38,
                  borderRadius: "8px",
                  border: "1px solid #D1D5DB",
                  color: "#059669",
                  bgcolor: "#FFFFFF",
                }}
              >
                <RefreshIcon
                  sx={{
                    fontSize: 18,
                    animation: refreshing ? "spin 0.8s linear infinite" : "none",
                  }}
                />
              </IconButton>
            </Tooltip>
          )}

          {onToggleFullscreen && (
            <Tooltip title={isFullscreen ? "Exit Fullscreen" : "Fullscreen"}>
              <IconButton
                size="small"
                onClick={onToggleFullscreen}
                sx={{
                  width: 38,
                  height: 38,
                  borderRadius: "8px",
                  border: "1px solid #D1D5DB",
                  color: "#6B7280",
                  bgcolor: "#FFFFFF",
                }}
              >
                {isFullscreen ? (
                  <FullscreenExitIcon sx={{ fontSize: 18 }} />
                ) : (
                  <FullscreenIcon sx={{ fontSize: 18 }} />
                )}
              </IconButton>
            </Tooltip>
          )}

          <Typography
            sx={{ fontSize: "12px", color: "#6B7280", fontWeight: 700, pl: 1, whiteSpace: "nowrap" }}
          >
            Showing <strong style={{ color: "#111827" }}>{totalRecords.toLocaleString("en-IN")}</strong>{" "}
            records
          </Typography>
        </Stack>
      </Paper>

      {/* ── CUSTOM DATE RANGE DIALOG ── */}
      <Dialog
        open={customDateOpen}
        onClose={() => setCustomDateOpen(false)}
        maxWidth="xs"
        fullWidth
        PaperProps={{ sx: { borderRadius: "16px", p: 0.5 } }}
      >
        <DialogTitle sx={{ fontWeight: 800, fontSize: "16px", color: "#111827" }}>
          Select Custom Date Range
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <TextField
              type="date"
              size="small"
              label="From Date"
              value={customFrom}
              onChange={(e) => onCustomFromChange(e.target.value)}
              InputLabelProps={{ shrink: true }}
              fullWidth
            />
            <TextField
              type="date"
              size="small"
              label="To Date"
              value={customTo}
              onChange={(e) => onCustomToChange(e.target.value)}
              InputLabelProps={{ shrink: true }}
              fullWidth
            />
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2 }}>
          <Button onClick={() => setCustomDateOpen(false)} sx={{ textTransform: "none", fontWeight: 700 }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            onClick={() => {
              onApplyCustomDates();
              setCustomDateOpen(false);
            }}
            sx={{
              bgcolor: brandPrimary,
              "&:hover": { bgcolor: brandSecondary },
              textTransform: "none",
              fontWeight: 700,
              borderRadius: "8px",
            }}
          >
            Apply Range
          </Button>
        </DialogActions>
      </Dialog>

      {/* ── DENSITY MENU ── */}
      {onDensityChange && (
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
                onDensityChange(d);
                setDensityAnchorEl(null);
              }}
              sx={{
                fontSize: "12px",
                fontWeight: density === d ? 800 : 500,
                textTransform: "capitalize",
              }}
            >
              {d}
            </MenuItem>
          ))}
        </Menu>
      )}

      {/* ── COLUMNS MENU ── */}
      {columns && columns.length > 0 && onToggleColumn && (
        <Menu
          anchorEl={columnsAnchorEl}
          open={Boolean(columnsAnchorEl)}
          onClose={() => setColumnsAnchorEl(null)}
          slotProps={{ paper: { sx: { borderRadius: "10px", width: 230, p: 1, maxHeight: 380 } } }}
        >
          <Typography
            sx={{
              fontSize: "11px",
              fontWeight: 800,
              color: "#059669",
              textTransform: "uppercase",
              px: 1,
              mb: 0.5,
            }}
          >
            Toggle Columns
          </Typography>
          <Divider sx={{ my: 0.5 }} />
          {columns.map((col) => {
            const visible = !hiddenColumns?.has(col.id);
            return (
              <MenuItem
                key={col.id}
                onClick={() => onToggleColumn(col.id)}
                sx={{ fontSize: "12px", py: 0.5, px: 1, display: "flex", alignItems: "center", gap: 1 }}
              >
                <Checkbox
                  size="small"
                  checked={visible}
                  sx={{ p: 0.2, "&.Mui-checked": { color: "#059669" } }}
                />
                <Typography sx={{ fontSize: "12px", fontWeight: visible ? 700 : 400 }}>
                  {col.label}
                </Typography>
              </MenuItem>
            );
          })}
        </Menu>
      )}

      {/* ── EXPORT MENU ── */}
      {exportActions && exportActions.length > 0 && (
        <Menu
          anchorEl={exportAnchorEl}
          open={Boolean(exportAnchorEl)}
          onClose={() => setExportAnchorEl(null)}
          slotProps={{ paper: { sx: { borderRadius: "10px", width: 210 } } }}
        >
          {exportActions.map((act) => (
            <MenuItem
              key={act.id}
              disabled={act.disabled}
              onClick={() => {
                setExportAnchorEl(null);
                act.onClick();
              }}
              sx={{ fontSize: "12.5px", gap: 1.5, py: 1 }}
            >
              {act.icon}
              {act.label}
            </MenuItem>
          ))}
        </Menu>
      )}
    </>
  );
};
