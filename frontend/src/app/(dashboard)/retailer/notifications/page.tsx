"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Badge,
  Box,
  Button,
  Chip,
  CircularProgress,
  FormControlLabel,
  IconButton,
  InputAdornment,
  Paper,
  Slider,
  Stack,
  Switch,
  Tab,
  Tabs,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import VolumeUpIcon from "@mui/icons-material/VolumeUp";
import VolumeOffIcon from "@mui/icons-material/VolumeOff";
import NotificationsActiveIcon from "@mui/icons-material/NotificationsActive";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import GraphicEqIcon from "@mui/icons-material/GraphicEq";
import RefreshIcon from "@mui/icons-material/Refresh";
import SearchIcon from "@mui/icons-material/Search";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import DoneIcon from "@mui/icons-material/Done";
import DoneAllIcon from "@mui/icons-material/DoneAll";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import AccountBalanceWalletOutlinedIcon from "@mui/icons-material/AccountBalanceWalletOutlined";
import VerifiedUserOutlinedIcon from "@mui/icons-material/VerifiedUserOutlined";
import SmartphoneOutlinedIcon from "@mui/icons-material/SmartphoneOutlined";
import ReceiptLongOutlinedIcon from "@mui/icons-material/ReceiptLongOutlined";
import DeleteOutlinedIcon from "@mui/icons-material/DeleteOutlined";
import MarkEmailReadIcon from "@mui/icons-material/MarkEmailRead";
import ChevronLeftIcon from "@mui/icons-material/ChevronLeft";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";

import { useRetailerStore } from "@/stores/use-retailer-store";
import { soundSystem } from "@/lib/audio-engine";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { notificationSoundService } from "@/services/notification-sound-service";
import { NotificationDetailsModal } from "@/components/notifications/NotificationDetailsModal";
import {
  archiveNotificationApi,
  EMPTY_NOTIFICATION_COUNTS,
  fetchPersistedNotifications,
  formatInrAmount,
  formatNotificationFullDateTime,
  formatNotificationRelativeTime,
  markAllNotificationsReadApi,
  markSingleNotificationReadApi,
  NotificationCounts,
  NotificationFilterTab,
  NotificationRecord,
} from "@/lib/notifications-client";

function NotificationsPageContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { branding } = useCompanyBranding();
  const { soundboxEnabled, toggleSoundbox } = useRetailerStore();

  // Tab State: 0 = Notifications History, 1 = Soundbox Settings
  const [activeTab, setActiveTab] = useState<number>(() =>
    searchParams?.get("tab")?.toLowerCase() === "soundbox" ? 1 : 0
  );

  // Persisted Server-Paginated Notifications State
  const [notifications, setNotifications] = useState<NotificationRecord[]>([]);
  const [counts, setCounts] = useState<NotificationCounts>(EMPTY_NOTIFICATION_COUNTS);
  const [totalFiltered, setTotalFiltered] = useState<number>(0);
  const [page, setPage] = useState<number>(1);
  const [totalPages, setTotalPages] = useState<number>(1);
  const [loadingNotifs, setLoadingNotifs] = useState<boolean>(true);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [errorNotifs, setErrorNotifs] = useState<string | null>(null);

  const [selectedFilter, setSelectedFilter] = useState<NotificationFilterTab>("ALL");
  const [searchInput, setSearchInput] = useState<string>("");
  const [debouncedSearch, setDebouncedSearch] = useState<string>("");
  const [dateFrom, setDateFrom] = useState<string>("");
  const [dateTo, setDateTo] = useState<string>("");
  const [copiedRef, setCopiedRef] = useState<string | null>(null);
  const [selectedDetails, setSelectedDetails] = useState<NotificationRecord | null>(null);

  // Soundbox State
  const [selectedLang, setSelectedLang] = useState<"hi" | "en" | "ta" | "te">("hi");
  const [volume, setVolume] = useState<number>(() => Math.round(notificationSoundService.getVolume() * 100));
  const [speechRate, setSpeechRate] = useState<number>(1.0);
  const [isPlayingTest, setIsPlayingTest] = useState<string | null>(null);
  const [alertDmt, setAlertDmt] = useState<boolean>(true);
  const [alertUpi, setAlertUpi] = useState<boolean>(true);
  const [alertWallet, setAlertWallet] = useState<boolean>(true);
  const [alertLowBal, setAlertLowBal] = useState<boolean>(false);

  const inFlightRef = useRef<boolean>(false);

  useEffect(() => {
    const tabParam = searchParams?.get("tab")?.toLowerCase();
    if (tabParam === "soundbox") setActiveTab(1);
    else if (tabParam === "alerts" || tabParam === "history") setActiveTab(0);
  }, [searchParams]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const loadHistory = useCallback(
    async (isManual = false) => {
      if (inFlightRef.current && !isManual) return;
      inFlightRef.current = true;
      if (isManual) setIsRefreshing(true);
      else setLoadingNotifs(true);
      setErrorNotifs(null);

      try {
        const res = await fetchPersistedNotifications({
          limit: 15,
          page,
          category: selectedFilter,
          search: debouncedSearch || undefined,
          dateFrom: dateFrom || undefined,
          dateTo: dateTo || undefined,
        });
        setNotifications(res.data);
        setCounts(res.counts);
        setTotalFiltered(res.total);
        setTotalPages(res.total_pages);
      } catch {
        setErrorNotifs("Unable to load notification history. Please try again.");
      } finally {
        inFlightRef.current = false;
        setLoadingNotifs(false);
        setIsRefreshing(false);
      }
    },
    [page, selectedFilter, debouncedSearch, dateFrom, dateTo]
  );

  useEffect(() => {
    void loadHistory(false);
  }, [loadHistory]);

  // Keep synchronized with Bell / Dropdown / SSE events
  useEffect(() => {
    const handleSync = (ev: Event) => {
      const detail = (ev as CustomEvent)?.detail;
      if (detail?.counts && detail?.source !== "history") {
        setCounts(detail.counts);
        if (detail.source === "mark_all") {
          setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
        }
      }
    };
    const handleRefresh = () => void loadHistory(true);
    window.addEventListener("pay2pay:notifications_synced", handleSync);
    window.addEventListener("pay2pay:notification_refresh", handleRefresh);
    return () => {
      window.removeEventListener("pay2pay:notifications_synced", handleSync);
      window.removeEventListener("pay2pay:notification_refresh", handleRefresh);
    };
  }, [loadHistory]);

  const handleMarkAllRead = async () => {
    try {
      const updated = await markAllNotificationsReadApi();
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      if (updated) setCounts(updated);
      if (selectedFilter === "UNREAD") {
        setNotifications([]);
        setTotalFiltered(0);
      }
    } catch { }
  };

  const handleMarkSingleRead = async (id: string) => {
    try {
      const updated = await markSingleNotificationReadApi(id);
      setNotifications((prev) =>
        selectedFilter === "UNREAD"
          ? prev.filter((n) => n.id !== id)
          : prev.map((n) => (n.id === id ? { ...n, is_read: true } : n))
      );
      setSelectedDetails((prev) => (prev && prev.id === id ? { ...prev, is_read: true } : prev));
      if (updated) setCounts(updated);
    } catch { }
  };

  const handleArchiveItem = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    try {
      const updated = await archiveNotificationApi(id);
      setNotifications((prev) => prev.filter((n) => n.id !== id));
      setTotalFiltered((t) => Math.max(0, t - 1));
      if (updated) setCounts(updated);
    } catch { }
  };

  const handleCopy = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedRef(text);
    setTimeout(() => setCopiedRef(null), 2000);
  };

  const handleBack = () => {
    if (window.history.length > 1) router.back();
    else router.push("/retailer/dashboard");
  };

  const playTestVoice = (lang: "hi" | "en" | "ta" | "te", amount: number = 500) => {
    setIsPlayingTest(lang);
    soundSystem.playSuccessSound(volume);
    const voiceBrand = branding?.display_name || branding?.company_name || "Sathus Technology";
    const phrases: Record<"hi" | "en" | "ta" | "te", string> = {
      hi: `${voiceBrand} par ${amount} rupaye praapt hue. Transaction safal raha.`,
      ta: `${voiceBrand}-il ${amount} roobai pera-pattathu. Vetrikaramaaga mudinthathu.`,
      te: `${voiceBrand} lo ${amount} roopayalu andindhi. Transaction vijayavanthamaindhi.`,
      en: `Received ${amount} Rupees on ${voiceBrand}. Transaction Successful.`,
    };
    soundSystem.speakVoice(phrases[lang], lang, speechRate);
    setTimeout(() => setIsPlayingTest(null), 2800);
  };

  const getCategoryIcon = (item: NotificationRecord) => {
    const joined = `${item.service_type || ""} ${item.type || ""} ${item.title || ""}`.toUpperCase();
    const color = item.is_read ? "#625B60" : "#A20A3A";
    if (item.category === "SECURITY") return <VerifiedUserOutlinedIcon sx={{ fontSize: 20, color }} />;
    if (joined.includes("RECHARGE")) return <SmartphoneOutlinedIcon sx={{ fontSize: 20, color }} />;
    if (joined.includes("UTILITY") || joined.includes("BBPS")) return <ReceiptLongOutlinedIcon sx={{ fontSize: 20, color }} />;
    if (item.category === "FINANCIAL") return <AccountBalanceWalletOutlinedIcon sx={{ fontSize: 20, color }} />;
    return <InfoOutlinedIcon sx={{ fontSize: 20, color }} />;
  };

  const getStatusChipStyle = (item: NotificationRecord) => {
    const badge = item.status_badge || item.status || "Info";
    const up = badge.toUpperCase();
    if (up === "SUCCESS" || up === "CREDIT") {
      return { label: badge, bg: "#ECFDF5", color: "#047857", border: "1px solid #A7F3D0" };
    }
    if (up === "FAILED" || up === "DEBIT") {
      return { label: badge, bg: "#FEF2F2", color: "#B91C1C", border: "1px solid #FECACA" };
    }
    if (up === "PENDING" || up === "REVERSED" || item.category === "SECURITY") {
      return { label: badge, bg: "#FFF5EB", color: "#9A4D00", border: "1px solid #FF9933" };
    }
    return { label: badge, bg: "#FAF8F9", color: "#625B60", border: "1px solid #E8E2E5" };
  };

  const filterChips: Array<{ key: NotificationFilterTab; label: string }> = [
    { key: "ALL", label: `All (${counts.all})` },
    { key: "UNREAD", label: `Unread (${counts.unread})` },
    { key: "READ", label: `Read (${counts.read})` },
    { key: "FINANCIAL", label: `Financial (${counts.financial})` },
    { key: "SECURITY", label: `Security (${counts.security})` },
    { key: "SYSTEM", label: `System (${counts.system})` },
  ];

  return (
    <Box
      sx={{
        width: "100%",
        maxWidth: 1080,
        mx: "auto",
        p: { xs: 2, sm: 3, md: 4 },
        color: "#292329",
      }}
    >
      {/* ── TOP HEADER ── */}
      <Paper
        elevation={0}
        sx={{
          p: { xs: 2, sm: 2.5 },
          mb: 2.5,
          borderRadius: "16px",
          bgcolor: "#FFFFFF",
          border: "1px solid #E8E2E5",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: 2,
        }}
      >
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
          <Button
            variant="outlined"
            size="small"
            startIcon={<ArrowBackIcon sx={{ fontSize: 16 }} />}
            onClick={handleBack}
            sx={{
              borderColor: "#E8E2E5",
              color: "#292329",
              bgcolor: "#FFFFFF",
              fontWeight: 700,
              fontSize: "12px",
              textTransform: "none",
              borderRadius: "10px",
              px: 1.5,
              "&:hover": { borderColor: "#A20A3A", bgcolor: "#FAF8F9" },
            }}
          >
            Back
          </Button>

          <Box>
            <Typography sx={{ fontWeight: 800, fontSize: { xs: "18px", sm: "21px" }, color: "#292329", lineHeight: 1.2 }}>
              Notification Center &amp; Soundbox
            </Typography>
            <Typography sx={{ color: "#625B60", fontSize: "12.5px", mt: 0.25 }}>
              Persisted transaction alerts, security activity, system announcements, and voice settings
            </Typography>
          </Box>
        </Box>

        <Stack direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap" }}>
          <Chip
            label={`${counts.unread} Unread`}
            size="small"
            sx={{
              height: 28,
              fontWeight: 700,
              fontSize: "12px",
              bgcolor: counts.unread > 0 ? "#FFF0F4" : "#FAF8F9",
              color: counts.unread > 0 ? "#A20A3A" : "#625B60",
              border: counts.unread > 0 ? "1px solid #F6C2D2" : "1px solid #E8E2E5",
            }}
          />

          {counts.unread > 0 && activeTab === 0 && (
            <Button
              variant="outlined"
              size="small"
              startIcon={<MarkEmailReadIcon sx={{ fontSize: 16 }} />}
              onClick={() => void handleMarkAllRead()}
              sx={{
                borderColor: "#A20A3A",
                color: "#A20A3A",
                bgcolor: "#FFFFFF",
                fontWeight: 700,
                fontSize: "12px",
                textTransform: "none",
                borderRadius: "10px",
                px: 1.6,
                "&:hover": { bgcolor: "#FFF0F4", borderColor: "#A20A3A" },
              }}
            >
              Mark All as Read
            </Button>
          )}

          {activeTab === 0 && (
            <Button
              variant="contained"
              size="small"
              startIcon={
                <RefreshIcon
                  sx={{
                    fontSize: 16,
                    animation: isRefreshing ? "spin 0.9s linear infinite" : "none",
                    "@keyframes spin": { "0%": { transform: "rotate(0deg)" }, "100%": { transform: "rotate(360deg)" } },
                  }}
                />
              }
              onClick={() => void loadHistory(true)}
              disabled={isRefreshing}
              sx={{
                bgcolor: "#A20A3A",
                color: "#FFFFFF",
                fontWeight: 700,
                fontSize: "12px",
                textTransform: "none",
                borderRadius: "10px",
                px: 1.8,
                boxShadow: "none",
                "&:hover": { bgcolor: "#86072F", boxShadow: "none" },
              }}
            >
              {isRefreshing ? "Refreshing..." : "Refresh"}
            </Button>
          )}
        </Stack>
      </Paper>

      {/* ── MAIN TABS (Notifications History vs Voice Soundbox Settings) ── */}
      <Box sx={{ mb: 2.5, borderBottom: "1px solid #E8E2E5" }}>
        <Tabs
          value={activeTab}
          onChange={(_, v) => setActiveTab(v)}
          sx={{
            minHeight: 44,
            "& .MuiTab-root": {
              color: "#625B60",
              fontWeight: 700,
              fontSize: "13px",
              textTransform: "none",
              minHeight: 44,
              px: 2.5,
              "&.Mui-selected": { color: "#A20A3A", fontWeight: 800 },
            },
            "& .MuiTabs-indicator": {
              bgcolor: "#A20A3A",
              height: 3,
              borderRadius: "3px 3px 0 0",
            },
          }}
        >
          <Tab
            icon={
              <Badge
                badgeContent={counts.unread > 0 ? counts.unread : 0}
                invisible={counts.unread <= 0}
                sx={{
                  mr: 1,
                  "& .MuiBadge-badge": { bgcolor: "#A20A3A", color: "#FFFFFF", fontSize: "10px", fontWeight: 800 },
                }}
              >
                <NotificationsActiveIcon sx={{ fontSize: 18 }} />
              </Badge>
            }
            iconPosition="start"
            label={`All Notifications (${counts.all})`}
          />
          <Tab
            icon={<GraphicEqIcon sx={{ fontSize: 18 }} />}
            iconPosition="start"
            label="Soundbox Settings"
          />
        </Tabs>
      </Box>

      {/* ════════════════════════════════════════════════════════════════
          TAB 0: PERSISTED NOTIFICATION HISTORY FEED
      ════════════════════════════════════════════════════════════════ */}
      {activeTab === 0 && (
        <Box>
          <Paper
            elevation={0}
            sx={{
              p: 2,
              mb: 2.5,
              borderRadius: "16px",
              bgcolor: "#FFFFFF",
              border: "1px solid #E8E2E5",
              display: "flex",
              flexDirection: "column",
              gap: 1.75,
            }}
          >
            {/* Search & Date Range */}
            <Box
              sx={{
                display: "grid",
                gridTemplateColumns: { xs: "1fr", md: "2fr 1fr 1fr" },
                gap: 1.5,
                alignItems: "center",
              }}
            >
              <TextField
                size="small"
                placeholder="Search title, message, or Txn ID..."
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                InputProps={{
                  startAdornment: (
                    <InputAdornment position="start">
                      <SearchIcon sx={{ color: "#625B60", fontSize: 18 }} />
                    </InputAdornment>
                  ),
                }}
                sx={{
                  "& .MuiOutlinedInput-root": {
                    borderRadius: "10px",
                    bgcolor: "#FAF8F9",
                    fontSize: "13px",
                    color: "#292329",
                  },
                }}
              />

              <TextField
                size="small"
                type="date"
                label="From Date"
                InputLabelProps={{ shrink: true }}
                value={dateFrom}
                onChange={(e) => {
                  setDateFrom(e.target.value);
                  setPage(1);
                }}
                sx={{
                  "& .MuiOutlinedInput-root": { borderRadius: "10px", bgcolor: "#FAF8F9", fontSize: "12.5px" },
                }}
              />

              <TextField
                size="small"
                type="date"
                label="To Date"
                InputLabelProps={{ shrink: true }}
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setPage(1);
                }}
                sx={{
                  "& .MuiOutlinedInput-root": { borderRadius: "10px", bgcolor: "#FAF8F9", fontSize: "12.5px" },
                }}
              />
            </Box>

            {/* Category Pills */}
            <Stack direction="row" spacing={1} sx={{ overflowX: "auto", pb: 0.25, flexWrap: "wrap", gap: 0.75 }}>
              {filterChips.map((f) => {
                const selected = selectedFilter === f.key;
                return (
                  <Chip
                    key={f.key}
                    label={f.label}
                    clickable
                    onClick={() => {
                      setSelectedFilter(f.key);
                      setPage(1);
                    }}
                    sx={{
                      fontWeight: 700,
                      fontSize: "12px",
                      borderRadius: "9px",
                      bgcolor: selected ? "#A20A3A" : "#FFFFFF",
                      color: selected ? "#FFFFFF" : "#292329",
                      border: selected ? "1px solid #A20A3A" : "1px solid #E8E2E5",
                      "&:hover": {
                        bgcolor: selected ? "#86072F" : "#FAF8F9",
                        borderColor: "#A20A3A",
                      },
                    }}
                  />
                );
              })}
            </Stack>
          </Paper>

          {loadingNotifs && notifications.length === 0 ? (
            <Paper elevation={0} sx={{ py: 7, textAlign: "center", borderRadius: "16px", bgcolor: "#FFFFFF", border: "1px solid #E8E2E5" }}>
              <CircularProgress size={32} sx={{ color: "#A20A3A", mb: 1.5 }} />
              <Typography sx={{ fontSize: "13px", color: "#625B60", fontWeight: 600 }}>
                Loading persisted notifications…
              </Typography>
            </Paper>
          ) : errorNotifs ? (
            <Paper elevation={0} sx={{ p: 4, textAlign: "center", borderRadius: "16px", bgcolor: "#FEF2F2", border: "1px solid #FECACA" }}>
              <InfoOutlinedIcon sx={{ color: "#B91C1C", fontSize: 32, mb: 1 }} />
              <Typography sx={{ fontWeight: 700, color: "#991B1B" }}>{errorNotifs}</Typography>
              <Button
                variant="outlined"
                size="small"
                onClick={() => void loadHistory(true)}
                sx={{ mt: 2, color: "#A20A3A", borderColor: "#A20A3A", textTransform: "none", fontWeight: 700 }}
              >
                Try Again
              </Button>
            </Paper>
          ) : notifications.length === 0 ? (
            <Paper elevation={0} sx={{ p: 6, textAlign: "center", borderRadius: "16px", bgcolor: "#FAF8F9", border: "1px solid #E8E2E5" }}>
              <NotificationsActiveIcon sx={{ color: "#A20A3A", opacity: 0.7, fontSize: 42, mb: 1.25 }} />
              <Typography sx={{ fontWeight: 800, fontSize: "15px", color: "#292329" }}>
                No Notifications Found
              </Typography>
              <Typography sx={{ fontSize: "13px", color: "#625B60", mt: 0.5 }}>
                {debouncedSearch || dateFrom || dateTo
                  ? "No notifications match your active filters."
                  : "Live transaction updates, security alerts, and system notices will appear here."}
              </Typography>
            </Paper>
          ) : (
            <>
              <Stack spacing={1.25}>
                {notifications.map((item) => {
                  const badge = getStatusChipStyle(item);
                  return (
                    <Paper
                      key={item.id}
                      elevation={0}
                      onClick={() => {
                        setSelectedDetails(item);
                        if (!item.is_read) void handleMarkSingleRead(item.id);
                      }}
                      sx={{
                        p: 2,
                        borderRadius: "14px",
                        cursor: "pointer",
                        bgcolor: item.is_read ? "#FFFFFF" : "#FFF6F8",
                        border: item.is_read ? "1px solid #E8E2E5" : "1px solid #F6C2D2",
                        borderLeft: item.is_read ? "3px solid #E8E2E5" : "4px solid #A20A3A",
                        transition: "all 0.15s ease",
                        "&:hover": {
                          bgcolor: "#FAF8F9",
                          borderColor: "#A20A3A",
                        },
                      }}
                    >
                      <Box sx={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 1.5, flexWrap: "wrap" }}>
                        <Box sx={{ display: "flex", gap: 1.5, flex: 1, minWidth: 240 }}>
                          <Box
                            sx={{
                              width: 40,
                              height: 40,
                              borderRadius: "11px",
                              bgcolor: item.is_read ? "#FAF8F9" : "#FFFFFF",
                              border: "1px solid #E8E2E5",
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              flexShrink: 0,
                            }}
                          >
                            {getCategoryIcon(item)}
                          </Box>

                          <Box sx={{ flex: 1, minWidth: 0 }}>
                            <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
                              <Typography sx={{ fontWeight: item.is_read ? 700 : 800, fontSize: "14px", color: "#292329" }}>
                                {item.title}
                              </Typography>
                              <Chip
                                label={item.category}
                                size="small"
                                sx={{ height: 18, fontSize: "10px", fontWeight: 700, bgcolor: "#FAF8F9", color: "#625B60", border: "1px solid #E8E2E5" }}
                              />
                              {!item.is_read && (
                                <Chip
                                  label="UNREAD"
                                  size="small"
                                  sx={{ height: 18, fontSize: "9.5px", fontWeight: 800, bgcolor: "#A20A3A", color: "#FFFFFF" }}
                                />
                              )}
                            </Box>

                            <Typography sx={{ color: "#625B60", fontSize: "13px", mt: 0.4, lineHeight: 1.5 }}>
                              {item.message}
                            </Typography>

                            <Stack direction="row" spacing={1} sx={{ mt: 1, alignItems: "center", flexWrap: "wrap", gap: 0.75 }}>
                              {item.amount !== null && item.amount !== undefined && (
                                <Chip
                                  label={formatInrAmount(item.amount)}
                                  size="small"
                                  sx={{
                                    height: 22,
                                    bgcolor: "#FAF8F9",
                                    color: "#A20A3A",
                                    fontWeight: 800,
                                    fontSize: "11.5px",
                                    border: "1px solid #E8E2E5",
                                  }}
                                />
                              )}
                              {item.reference && (
                                <Tooltip title={copiedRef === item.reference ? "Copied!" : "Copy Reference"}>
                                  <Chip
                                    label={`Ref: ${item.reference}`}
                                    size="small"
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      handleCopy(item.reference!);
                                    }}
                                    icon={
                                      copiedRef === item.reference ? (
                                        <DoneIcon sx={{ fontSize: 13, color: "#047857" }} />
                                      ) : (
                                        <ContentCopyIcon sx={{ fontSize: 12, color: "#625B60" }} />
                                      )
                                    }
                                    sx={{
                                      height: 22,
                                      bgcolor: "#FAF8F9",
                                      color: "#292329",
                                      fontFamily: "monospace",
                                      fontSize: "11px",
                                      border: "1px solid #E8E2E5",
                                    }}
                                  />
                                </Tooltip>
                              )}
                              <Typography sx={{ color: "#625B60", fontSize: "11.5px" }}>
                                {formatNotificationFullDateTime(item.created_at)} ({formatNotificationRelativeTime(item.created_at)})
                              </Typography>
                            </Stack>
                          </Box>
                        </Box>

                        <Box sx={{ display: "flex", alignItems: "center", gap: 0.75 }}>
                          <Chip
                            label={badge.label}
                            size="small"
                            sx={{ height: 22, fontSize: "11px", fontWeight: 700, bgcolor: badge.bg, color: badge.color, border: badge.border }}
                          />
                          {!item.is_read && (
                            <Tooltip title="Mark as read">
                              <IconButton
                                size="small"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void handleMarkSingleRead(item.id);
                                }}
                                sx={{ color: "#A20A3A" }}
                              >
                                <DoneAllIcon sx={{ fontSize: 18 }} />
                              </IconButton>
                            </Tooltip>
                          )}
                          <Tooltip title="Archive notification">
                            <IconButton
                              size="small"
                              onClick={(e) => void handleArchiveItem(e, item.id)}
                              sx={{ color: "#625B60", "&:hover": { color: "#B91C1C" } }}
                            >
                              <DeleteOutlinedIcon sx={{ fontSize: 18 }} />
                            </IconButton>
                          </Tooltip>
                        </Box>
                      </Box>
                    </Paper>
                  );
                })}
              </Stack>

              {/* Pagination Controls */}
              <Paper
                elevation={0}
                sx={{
                  mt: 2.5,
                  px: 2.25,
                  py: 1.4,
                  borderRadius: "14px",
                  bgcolor: "#FFFFFF",
                  border: "1px solid #E8E2E5",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  flexWrap: "wrap",
                  gap: 1.5,
                }}
              >
                <Typography sx={{ fontSize: "12.5px", color: "#625B60", fontWeight: 600 }}>
                  Showing page {page} of {totalPages} ({totalFiltered} matching alerts)
                </Typography>

                <Stack direction="row" spacing={1}>
                  <Button
                    size="small"
                    variant="outlined"
                    startIcon={<ChevronLeftIcon sx={{ fontSize: 16 }} />}
                    disabled={page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    sx={{ borderColor: "#E8E2E5", color: "#292329", textTransform: "none", fontWeight: 700, borderRadius: "9px" }}
                  >
                    Previous
                  </Button>
                  <Button
                    size="small"
                    variant="outlined"
                    endIcon={<ChevronRightIcon sx={{ fontSize: 16 }} />}
                    disabled={page >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    sx={{ borderColor: "#E8E2E5", color: "#292329", textTransform: "none", fontWeight: 700, borderRadius: "9px" }}
                  >
                    Next
                  </Button>
                </Stack>
              </Paper>
            </>
          )}
        </Box>
      )}

      {/* ════════════════════════════════════════════════════════════════
          TAB 1: VOICE SOUNDBOX SETTINGS (Sathus Clean White Branding)
      ════════════════════════════════════════════════════════════════ */}
      {activeTab === 1 && (
        <Stack spacing={2.5}>
          <Paper
            elevation={0}
            sx={{
              p: 3,
              borderRadius: "18px",
              bgcolor: "#FFFFFF",
              border: soundboxEnabled ? "1.5px solid #A20A3A" : "1px solid #E8E2E5",
            }}
          >
            <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 2 }}>
              <Box sx={{ display: "flex", alignItems: "center", gap: 2 }}>
                <Box
                  sx={{
                    width: 48,
                    height: 48,
                    borderRadius: "14px",
                    bgcolor: soundboxEnabled ? "#FFF0F4" : "#FAF8F9",
                    border: soundboxEnabled ? "1px solid #F6C2D2" : "1px solid #E8E2E5",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    color: soundboxEnabled ? "#A20A3A" : "#625B60",
                  }}
                >
                  {soundboxEnabled ? <VolumeUpIcon sx={{ fontSize: 26 }} /> : <VolumeOffIcon sx={{ fontSize: 26 }} />}
                </Box>
                <Box>
                  <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                    <Typography sx={{ fontWeight: 800, fontSize: "16px", color: "#292329" }}>
                      Soundbox Voice Alerts
                    </Typography>
                    <Chip
                      label={soundboxEnabled ? "ACTIVE" : "MUTED"}
                      size="small"
                      sx={{
                        height: 20,
                        fontSize: "10px",
                        fontWeight: 800,
                        bgcolor: soundboxEnabled ? "#ECFDF5" : "#FAF8F9",
                        color: soundboxEnabled ? "#047857" : "#625B60",
                        border: soundboxEnabled ? "1px solid #A7F3D0" : "1px solid #E8E2E5",
                      }}
                    />
                  </Box>
                  <Typography sx={{ color: "#625B60", fontSize: "12.5px", mt: 0.3 }}>
                    Speaks aloud incoming settlement &amp; payment notifications automatically
                  </Typography>
                </Box>
              </Box>

              <FormControlLabel
                control={
                  <Switch
                    checked={soundboxEnabled}
                    onChange={toggleSoundbox}
                    sx={{
                      "& .MuiSwitch-switchBase.Mui-checked": { color: "#A20A3A" },
                      "& .MuiSwitch-switchBase.Mui-checked + .MuiSwitch-track": { backgroundColor: "#A20A3A" },
                    }}
                  />
                }
                label={
                  <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#292329" }}>
                    {soundboxEnabled ? "Enabled" : "Disabled"}
                  </Typography>
                }
              />
            </Box>
          </Paper>

          <Paper elevation={0} sx={{ p: 3, borderRadius: "18px", bgcolor: "#FFFFFF", border: "1px solid #E8E2E5" }}>
            <Typography sx={{ fontWeight: 800, fontSize: "15px", color: "#292329", mb: 2 }}>
              Select Notification Language
            </Typography>
            <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr 1fr", sm: "repeat(4, 1fr)" }, gap: 2 }}>
              {[
                { code: "hi", label: "Hindi (हिंदी)", script: "रुपये प्राप्त हुए" },
                { code: "en", label: "English", script: "Rupees Received" },
                { code: "ta", label: "Tamil (தமிழ்)", script: "ரூபாய் பெறப்பட்டது" },
                { code: "te", label: "Telugu (తెలుగు)", script: "రూపాయలు అందినవి" },
              ].map((lang) => {
                const isSel = selectedLang === lang.code;
                return (
                  <Paper
                    key={lang.code}
                    elevation={0}
                    onClick={() => setSelectedLang(lang.code as "hi" | "en" | "ta" | "te")}
                    sx={{
                      p: 2,
                      borderRadius: "14px",
                      cursor: "pointer",
                      bgcolor: isSel ? "#FFF6F8" : "#FAF8F9",
                      border: isSel ? "1.5px solid #A20A3A" : "1px solid #E8E2E5",
                    }}
                  >
                    <Box sx={{ display: "flex", justifyContent: "space-between", mb: 0.75 }}>
                      <Typography sx={{ fontWeight: 800, fontSize: "13px", color: "#292329" }}>{lang.label}</Typography>
                      {isSel && <CheckCircleIcon sx={{ fontSize: 16, color: "#A20A3A" }} />}
                    </Box>
                    <Typography sx={{ fontSize: "11.5px", color: "#625B60" }}>{lang.script}</Typography>
                    <Button
                      size="small"
                      variant="outlined"
                      startIcon={<PlayArrowIcon sx={{ fontSize: 14 }} />}
                      onClick={(e) => {
                        e.stopPropagation();
                        playTestVoice(lang.code as "hi" | "en" | "ta" | "te", 500);
                      }}
                      disabled={isPlayingTest === lang.code}
                      sx={{
                        mt: 1.5,
                        width: "100%",
                        fontSize: "11px",
                        fontWeight: 700,
                        borderColor: "#A20A3A",
                        color: "#A20A3A",
                        bgcolor: "#FFFFFF",
                        textTransform: "none",
                        borderRadius: "8px",
                      }}
                    >
                      {isPlayingTest === lang.code ? "Playing..." : "Test ₹500"}
                    </Button>
                  </Paper>
                );
              })}
            </Box>
          </Paper>

          <Paper elevation={0} sx={{ p: 3, borderRadius: "18px", bgcolor: "#FFFFFF", border: "1px solid #E8E2E5" }}>
            <Typography sx={{ fontWeight: 800, fontSize: "15px", color: "#292329", mb: 2 }}>
              Audio Engine Settings
            </Typography>
            <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, gap: 4 }}>
              <Box>
                <Box sx={{ display: "flex", justifyContent: "space-between", mb: 1 }}>
                  <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#292329" }}>Soundbox Volume</Typography>
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#A20A3A" }}>{volume}%</Typography>
                </Box>
                <Slider
                  value={volume}
                  onChange={(_, val) => {
                    const num = val as number;
                    setVolume(num);
                    notificationSoundService.setVolume(num);
                  }}
                  min={10}
                  max={100}
                  sx={{ color: "#A20A3A" }}
                />
              </Box>
              <Box>
                <Box sx={{ display: "flex", justifyContent: "space-between", mb: 1 }}>
                  <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#292329" }}>Voice Speech Speed</Typography>
                  <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#A20A3A" }}>{speechRate}x</Typography>
                </Box>
                <Slider
                  value={speechRate}
                  onChange={(_, val) => setSpeechRate(val as number)}
                  min={0.7}
                  max={1.5}
                  step={0.1}
                  sx={{ color: "#FF9933" }}
                />
              </Box>
            </Box>
          </Paper>

          <Paper elevation={0} sx={{ p: 3, borderRadius: "18px", bgcolor: "#FFFFFF", border: "1px solid #E8E2E5" }}>
            <Typography sx={{ fontWeight: 800, fontSize: "15px", color: "#292329", mb: 2 }}>
              Notification Event Triggers
            </Typography>
            <Stack spacing={1.25}>
              {[
                { title: "DMT Money Transfer Success", desc: "Trigger voice alert for instant IMPS/NEFT settlements", state: alertDmt, setter: setAlertDmt },
                { title: "UPI Dynamic QR Received", desc: "Speak aloud customer QR payment confirmations", state: alertUpi, setter: setAlertUpi },
                { title: "Wallet Top-up & Approvals", desc: "Play confirmation chime when distributor credits wallet", state: alertWallet, setter: setAlertWallet },
                { title: "Low Balance Warning (< ₹1,000)", desc: "Alert before attempting high-value payments", state: alertLowBal, setter: setAlertLowBal },
              ].map((ev, i) => (
                <Box
                  key={i}
                  sx={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    py: 1.25,
                    px: 2,
                    borderRadius: "12px",
                    bgcolor: "#FAF8F9",
                    border: "1px solid #E8E2E5",
                  }}
                >
                  <Box>
                    <Typography sx={{ fontSize: "13.5px", fontWeight: 700, color: "#292329" }}>{ev.title}</Typography>
                    <Typography sx={{ fontSize: "12px", color: "#625B60" }}>{ev.desc}</Typography>
                  </Box>
                  <Switch
                    checked={ev.state}
                    onChange={(e) => ev.setter(e.target.checked)}
                    sx={{
                      "& .MuiSwitch-switchBase.Mui-checked": { color: "#A20A3A" },
                      "& .MuiSwitch-switchBase.Mui-checked + .MuiSwitch-track": { backgroundColor: "#A20A3A" },
                    }}
                  />
                </Box>
              ))}
            </Stack>
          </Paper>
        </Stack>
      )}

      <NotificationDetailsModal
        open={Boolean(selectedDetails)}
        notification={selectedDetails}
        onClose={() => setSelectedDetails(null)}
        onMarkRead={(id) => void handleMarkSingleRead(id)}
      />
    </Box>
  );
}

export default function NotificationsPage() {
  return (
    <Suspense
      fallback={
        <Box sx={{ py: 8, textAlign: "center" }}>
          <CircularProgress size={32} sx={{ color: "#A20A3A" }} />
        </Box>
      }
    >
      <NotificationsPageContent />
    </Suspense>
  );
}
