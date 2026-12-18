"use client";

import React, { useState, useCallback, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import {
  IconButton,
  Badge,
  Menu,
  Box,
  Typography,
  Button,
  Chip,
  CircularProgress,
  Tooltip,
} from "@mui/material";
import NotificationsIcon from "@mui/icons-material/Notifications";
import NotificationsActiveOutlinedIcon from "@mui/icons-material/NotificationsActiveOutlined";
import RefreshIcon from "@mui/icons-material/Refresh";
import SettingsOutlinedIcon from "@mui/icons-material/SettingsOutlined";
import AccountBalanceWalletOutlinedIcon from "@mui/icons-material/AccountBalanceWalletOutlined";
import VerifiedUserOutlinedIcon from "@mui/icons-material/VerifiedUserOutlined";
import LayersOutlinedIcon from "@mui/icons-material/LayersOutlined";
import SmartphoneOutlinedIcon from "@mui/icons-material/SmartphoneOutlined";
import ReceiptLongOutlinedIcon from "@mui/icons-material/ReceiptLongOutlined";
import SyncOutlinedIcon from "@mui/icons-material/SyncOutlined";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import CheckCircleOutlinedIcon from "@mui/icons-material/CheckCircleOutlined";
import CancelOutlinedIcon from "@mui/icons-material/CancelOutlined";
import ScheduleOutlinedIcon from "@mui/icons-material/ScheduleOutlined";
import AddCircleOutlinedIcon from "@mui/icons-material/AddCircleOutlined";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import DoneAllIcon from "@mui/icons-material/DoneAll";
import VolumeUpOutlinedIcon from "@mui/icons-material/VolumeUpOutlined";
import ArrowForwardIcon from "@mui/icons-material/ArrowForward";
import ErrorOutlinedIcon from "@mui/icons-material/ErrorOutlined";
import { soundSystem } from "@/lib/audio-engine";
import { NotificationDetailsModal } from "@/components/notifications/NotificationDetailsModal";
import {
  dispatchNotificationSyncEvent,
  EMPTY_NOTIFICATION_COUNTS,
  fetchPersistedNotifications,
  formatInrAmount,
  formatNotificationRelativeTime,
  markAllNotificationsReadApi,
  markSingleNotificationReadApi,
  normalizeNotificationRecord,
  NotificationCounts,
  NotificationFilterTab,
  NotificationRecord,
} from "@/lib/notifications-client";

const POLL_FALLBACK_MS = 45000;

function getStatusPillStyle(item: NotificationRecord): {
  label: string;
  bg: string;
  color: string;
  border: string;
  icon: React.ReactNode;
} {
  const badge = item.status_badge || item.status || "Info";
  const up = badge.toUpperCase();
  if (up === "CREDIT") {
    return {
      label: "Credit",
      bg: "#ECFDF5",
      color: "#047857",
      border: "1px solid #A7F3D0",
      icon: <AddCircleOutlinedIcon sx={{ fontSize: 13, color: "#047857" }} />,
    };
  }
  if (up === "SUCCESS") {
    return {
      label: "Success",
      bg: "#ECFDF5",
      color: "#047857",
      border: "1px solid #A7F3D0",
      icon: <CheckCircleOutlinedIcon sx={{ fontSize: 13, color: "#047857" }} />,
    };
  }
  if (up === "FAILED" || up === "DEBIT") {
    return {
      label: up === "DEBIT" ? "Debit" : "Failed",
      bg: "#FEF2F2",
      color: "#B91C1C",
      border: "1px solid #FECACA",
      icon: <CancelOutlinedIcon sx={{ fontSize: 13, color: "#B91C1C" }} />,
    };
  }
  if (up === "REVERSED" || up === "PENDING") {
    return {
      label: up === "REVERSED" ? "Reversed" : "Pending",
      bg: "#FFF5EB",
      color: "#9A4D00",
      border: "1px solid #FF9933",
      icon: <ScheduleOutlinedIcon sx={{ fontSize: 13, color: "#9A4D00" }} />,
    };
  }
  if (item.category === "SECURITY" || up === "SECURITY") {
    return {
      label: "Security",
      bg: "#FFF5EB",
      color: "#9A4D00",
      border: "1px solid #FF9933",
      icon: <VerifiedUserOutlinedIcon sx={{ fontSize: 13, color: "#9A4D00" }} />,
    };
  }
  return {
    label: "System",
    bg: "#FAF8F9",
    color: "#625B60",
    border: "1px solid #E8E2E5",
    icon: <InfoOutlinedIcon sx={{ fontSize: 13, color: "#625B60" }} />,
  };
}

function renderCardTypeIcon(item: NotificationRecord): React.ReactNode {
  const joined = `${item.service_type || ""} ${item.type || ""} ${item.title || ""}`.toUpperCase();
  const iconColor = !item.is_read ? "#A20A3A" : "#625B60";
  if (item.category === "SECURITY") {
    return <VerifiedUserOutlinedIcon sx={{ fontSize: 18, color: iconColor }} />;
  }
  if (joined.includes("RECHARGE")) {
    return <SmartphoneOutlinedIcon sx={{ fontSize: 18, color: iconColor }} />;
  }
  if (joined.includes("UTILITY") || joined.includes("BBPS")) {
    return <ReceiptLongOutlinedIcon sx={{ fontSize: 18, color: iconColor }} />;
  }
  if (joined.includes("SETTLEMENT") || joined.includes("WALLET") || joined.includes("TOPUP")) {
    return joined.includes("SETTLEMENT") ? (
      <SyncOutlinedIcon sx={{ fontSize: 18, color: iconColor }} />
    ) : (
      <AccountBalanceWalletOutlinedIcon sx={{ fontSize: 18, color: iconColor }} />
    );
  }
  return item.category === "FINANCIAL" ? (
    <AccountBalanceWalletOutlinedIcon sx={{ fontSize: 18, color: iconColor }} />
  ) : (
    <InfoOutlinedIcon sx={{ fontSize: 18, color: iconColor }} />
  );
}

export const NotificationCenter: React.FC<{
  userId?: string;
  tenantId?: string;
  refreshIntervalMs?: number;
}> = () => {
  const router = useRouter();
  const [anchorEl, setAnchorEl] = useState<null | HTMLElement>(null);
  const [activeTab, setActiveTab] = useState<NotificationFilterTab>("ALL");
  const [notifications, setNotifications] = useState<NotificationRecord[]>([]);
  const [counts, setCounts] = useState<NotificationCounts>(EMPTY_NOTIFICATION_COUNTS);
  const [loading, setLoading] = useState<boolean>(false);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedDetails, setSelectedDetails] = useState<NotificationRecord | null>(null);

  const prevUnreadRef = useRef<number | null>(null);
  const seenIdsRef = useRef<Set<string>>(new Set());
  const inFlightRef = useRef<boolean>(false);
  const activeTabRef = useRef<NotificationFilterTab>("ALL");
  const mountedRef = useRef<boolean>(true);
  const sseConnectedRef = useRef<boolean>(false);

  useEffect(() => {
    activeTabRef.current = activeTab;
  }, [activeTab]);

  const loadNotifications = useCallback(
    async (opts?: { isManual?: boolean; tab?: NotificationFilterTab; playChimeIfIncreased?: boolean }) => {
      if (inFlightRef.current) return;
      inFlightRef.current = true;
      const targetTab = opts?.tab ?? activeTabRef.current;

      if (opts?.isManual) setIsRefreshing(true);
      else if (notifications.length === 0) setLoading(true);
      setError(null);

      try {
        const res = await fetchPersistedNotifications({
          limit: 8,
          page: 1,
          category: targetTab,
        });
        if (!mountedRef.current) return;

        setNotifications(res.data);
        res.data.forEach((n) => seenIdsRef.current.add(n.id));
        setCounts(res.counts);

        const prev = prevUnreadRef.current;
        if (opts?.playChimeIfIncreased && prev !== null && res.counts.unread > prev) {
          soundSystem.playNotificationSound();
        }
        prevUnreadRef.current = res.counts.unread;

        // Notify Terminal Lock & History listeners consistently
        const unreadLock = res.data.find(
          (i) =>
            !i.is_read &&
            (i.type === "TERMINAL_LOCK" || i.title.toLowerCase().includes("terminal locked"))
        );
        const unreadUnlock = res.data.find(
          (i) =>
            !i.is_read &&
            (i.type === "TERMINAL_UNLOCK" || i.title.toLowerCase().includes("terminal unlocked"))
        );
        if (unreadLock && typeof window !== "undefined") {
          window.dispatchEvent(new CustomEvent("pay2pay:terminal_lock_event", { detail: { locked: true, alert: unreadLock } }));
        } else if (unreadUnlock && typeof window !== "undefined") {
          window.dispatchEvent(new CustomEvent("pay2pay:terminal_lock_event", { detail: { locked: false, alert: unreadUnlock } }));
        }

        dispatchNotificationSyncEvent({
          unreadCount: res.counts.unread,
          counts: res.counts,
          source: "dropdown",
        });
      } catch {
        if (mountedRef.current) {
          setError("Unable to load notifications");
        }
      } finally {
        inFlightRef.current = false;
        if (mountedRef.current) {
          setLoading(false);
          setIsRefreshing(false);
        }
      }
    },
    [notifications.length]
  );

  // Initial fetch + SSE live stream with controlled backoff reconnect & visibility-aware polling fallback
  useEffect(() => {
    mountedRef.current = true;
    void loadNotifications({ playChimeIfIncreased: false });

    let es: EventSource | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pollTimer: ReturnType<typeof setInterval> | null = null;
    let sseAttempt = 0;

    const connectSse = () => {
      if (typeof window === "undefined" || typeof EventSource === "undefined") return;
      if (es) {
        es.close();
        es = null;
      }

      try {
        es = new EventSource("/api/v1/notifications/stream", { withCredentials: true });
        es.onopen = () => {
          sseConnectedRef.current = true;
          if (sseAttempt > 0) {
            // Re-sync from PostgreSQL cleanly after reconnect
            void loadNotifications({ playChimeIfIncreased: true });
          }
          sseAttempt = 0;
        };
        es.onmessage = (event) => {
          try {
            const payload = JSON.parse(event.data);
            if (!payload || payload.type === "connected" || !payload.id) return;
            const norm = normalizeNotificationRecord(payload);
            if (seenIdsRef.current.has(norm.id)) return;
            seenIdsRef.current.add(norm.id);
            soundSystem.playNotificationSound();
            void loadNotifications({ playChimeIfIncreased: false });
          } catch { }
        };
        es.onerror = () => {
          sseConnectedRef.current = false;
          if (es) {
            es.close();
            es = null;
          }
          if (!mountedRef.current) return;
          const delays = [2000, 5000, 15000, 30000];
          const delay = delays[Math.min(sseAttempt, delays.length - 1)];
          sseAttempt += 1;
          if (reconnectTimer) clearTimeout(reconnectTimer);
          reconnectTimer = setTimeout(connectSse, delay);
        };
      } catch { }
    };

    connectSse();

    pollTimer = setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (!sseConnectedRef.current) {
        void loadNotifications({ playChimeIfIncreased: true });
      }
    }, POLL_FALLBACK_MS);

    const handleManualSync = () => {
      void loadNotifications({ isManual: true, playChimeIfIncreased: false });
    };
    const handleExternalSync = (ev: Event) => {
      const detail = (ev as CustomEvent)?.detail;
      if (detail?.counts && detail?.source !== "dropdown") {
        setCounts(detail.counts);
        prevUnreadRef.current = Number(detail.counts.unread || 0);
      }
    };
    const handleOnline = () => {
      void loadNotifications({ playChimeIfIncreased: true });
      if (!sseConnectedRef.current) connectSse();
    };
    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        void loadNotifications({ playChimeIfIncreased: true });
      }
    };

    window.addEventListener("pay2pay:notification_refresh", handleManualSync);
    window.addEventListener("pay2pay:notifications_synced", handleExternalSync);
    window.addEventListener("online", handleOnline);
    document.addEventListener("visibilitychange", handleVisibility);

    return () => {
      mountedRef.current = false;
      if (es) es.close();
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (pollTimer) clearInterval(pollTimer);
      window.removeEventListener("pay2pay:notification_refresh", handleManualSync);
      window.removeEventListener("pay2pay:notifications_synced", handleExternalSync);
      window.removeEventListener("online", handleOnline);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [loadNotifications]);

  const handleOpen = (event: React.MouseEvent<HTMLElement>) => {
    setAnchorEl(event.currentTarget);
    void loadNotifications({ isManual: true, playChimeIfIncreased: false });
  };

  const handleClose = () => {
    setAnchorEl(null);
  };

  const handleTabChange = (tab: NotificationFilterTab) => {
    setActiveTab(tab);
    void loadNotifications({ tab, isManual: true, playChimeIfIncreased: false });
  };

  const handleMarkAllRead = async () => {
    try {
      const updated = await markAllNotificationsReadApi();
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      if (updated) {
        setCounts(updated);
        prevUnreadRef.current = updated.unread;
      } else {
        setCounts((c) => ({ ...c, unread: 0, read: c.all }));
        prevUnreadRef.current = 0;
      }
      if (activeTabRef.current === "UNREAD") {
        setNotifications([]);
      }
    } catch { }
  };

  const handleMarkSingleRead = async (id: string) => {
    try {
      const updated = await markSingleNotificationReadApi(id);
      setNotifications((prev) =>
        activeTabRef.current === "UNREAD"
          ? prev.filter((n) => n.id !== id)
          : prev.map((n) => (n.id === id ? { ...n, is_read: true } : n))
      );
      setSelectedDetails((prev) => (prev && prev.id === id ? { ...prev, is_read: true } : prev));
      if (updated) {
        setCounts(updated);
        prevUnreadRef.current = updated.unread;
      }
    } catch { }
  };

  const handleCardClick = (item: NotificationRecord) => {
    setSelectedDetails(item);
    handleClose();
    if (!item.is_read) {
      void handleMarkSingleRead(item.id);
    }
  };

  const filterTabs: Array<{
    key: NotificationFilterTab;
    label: string;
    count: number;
    icon?: React.ReactNode;
  }> = [
      { key: "ALL", label: "All", count: counts.all },
      { key: "UNREAD", label: "Unread", count: counts.unread },
      { key: "FINANCIAL", label: "Financial", count: counts.financial, icon: <AccountBalanceWalletOutlinedIcon sx={{ fontSize: 14 }} /> },
      { key: "SECURITY", label: "Security", count: counts.security, icon: <VerifiedUserOutlinedIcon sx={{ fontSize: 14 }} /> },
      { key: "SYSTEM", label: "System", count: counts.system, icon: <LayersOutlinedIcon sx={{ fontSize: 14 }} /> },
    ];

  return (
    <>
      {/* ── Header Bell Button (Badge renders strictly from persisted unread count > 0) ── */}
      <Tooltip title="Notification Center">
        <IconButton
          onClick={handleOpen}
          size="small"
          aria-label="Notification Center"
          data-testid="notification-bell-button"
          sx={{
            color: "#FFFFFF",
            bgcolor: "rgba(41, 35, 41, 0.24)",
            border: "1px solid rgba(255, 255, 255, 0.28)",
            p: 0.7,
            transition: "all 0.2s ease-in-out",
            "&:hover": { color: "#FFFFFF", backgroundColor: "rgba(41, 35, 41, 0.42)" },
          }}
        >
          <Badge
            badgeContent={counts.unread > 0 ? counts.unread : 0}
            invisible={counts.unread <= 0}
            max={99}
            sx={{
              "& .MuiBadge-badge": {
                backgroundColor: "#A20A3A",
                color: "#FFFFFF",
                border: "1.5px solid #FFFFFF",
                fontWeight: 800,
                fontSize: "10px",
                minWidth: 18,
                height: 18,
              },
            }}
          >
            <NotificationsIcon sx={{ fontSize: 21 }} />
          </Badge>
        </IconButton>
      </Tooltip>

      {/* ── Sathus Branded White Notification Dropdown ── */}
      <Menu
        anchorEl={anchorEl}
        open={Boolean(anchorEl)}
        onClose={handleClose}
        transitionDuration={180}
        slotProps={{
          paper: {
            elevation: 0,
            sx: {
              width: { xs: "calc(100vw - 20px)", sm: 500 },
              maxWidth: "calc(100vw - 20px)",
              maxHeight: "calc(100vh - 88px)",
              borderRadius: "18px",
              mt: 1.5,
              bgcolor: "#FFFFFF",
              color: "#292329",
              border: "1px solid #E8E2E5",
              boxShadow: "0 20px 44px -12px rgba(41, 35, 41, 0.16), 0 4px 14px rgba(162, 10, 58, 0.06)",
              overflow: "hidden",
              display: "flex",
              flexDirection: "column",
            },
          },
        }}
        MenuListProps={{ sx: { p: 0, display: "flex", flexDirection: "column", maxHeight: "calc(100vh - 88px)" } }}
        transformOrigin={{ horizontal: "right", vertical: "top" }}
        anchorOrigin={{ horizontal: "right", vertical: "bottom" }}
      >
        <Box data-testid="notification-center-dropdown" sx={{ display: "flex", flexDirection: "column", maxHeight: "calc(100vh - 88px)" }}>
          {/* Top Burgundy/Orange subtle accent bar */}
          <Box sx={{ height: 3.5, background: "linear-gradient(90deg, #A20A3A 0%, #FF9933 100%)", flexShrink: 0 }} />

          {/* ── Dropdown Header ── */}
          <Box
            sx={{
              px: 2.25,
              py: 1.75,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 1.25,
              bgcolor: "#FFFFFF",
              flexShrink: 0,
            }}
          >
            <Box sx={{ display: "flex", alignItems: "center", gap: 1.25, minWidth: 0 }}>
              <Box
                sx={{
                  width: 38,
                  height: 38,
                  borderRadius: "50%",
                  bgcolor: "#FF9933",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  color: "#FFFFFF",
                  flexShrink: 0,
                }}
              >
                <NotificationsActiveOutlinedIcon sx={{ fontSize: 20 }} />
              </Box>
              <Box sx={{ minWidth: 0 }}>
                <Typography sx={{ fontWeight: 800, fontSize: "16px", color: "#292329", lineHeight: 1.2 }}>
                  Notification Center
                </Typography>
                <Typography sx={{ fontSize: "11.5px", color: "#625B60", lineHeight: 1.35, mt: 0.2 }}>
                  Stay updated with your transactions, security alerts and system updates
                </Typography>
              </Box>
            </Box>

            <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexShrink: 0 }}>
              <Chip
                label={`${counts.unread} Unread`}
                size="small"
                data-testid="notification-unread-pill"
                sx={{
                  height: 26,
                  fontSize: "11.5px",
                  fontWeight: 700,
                  bgcolor: counts.unread > 0 ? "#FFF0F4" : "#FAF8F9",
                  color: counts.unread > 0 ? "#A20A3A" : "#625B60",
                  border: counts.unread > 0 ? "1px solid #F6C2D2" : "1px solid #E8E2E5",
                }}
              />
              <Tooltip title="Refresh notifications">
                <IconButton
                  size="small"
                  onClick={() => void loadNotifications({ isManual: true, playChimeIfIncreased: false })}
                  disabled={isRefreshing}
                  aria-label="Refresh notifications"
                  sx={{
                    width: 32,
                    height: 32,
                    borderRadius: "9px",
                    border: "1px solid #E8E2E5",
                    bgcolor: "#FFFFFF",
                    color: "#292329",
                    "&:hover": { bgcolor: "#FAF8F9", borderColor: "#A20A3A" },
                  }}
                >
                  <RefreshIcon
                    sx={{
                      fontSize: 17,
                      color: isRefreshing ? "#A20A3A" : "#292329",
                      animation: isRefreshing ? "spin 0.8s linear infinite" : "none",
                      "@keyframes spin": { "0%": { transform: "rotate(0deg)" }, "100%": { transform: "rotate(360deg)" } },
                    }}
                  />
                </IconButton>
              </Tooltip>
              <Tooltip title="Soundbox Settings">
                <IconButton
                  size="small"
                  aria-label="Soundbox Settings"
                  onClick={() => {
                    handleClose();
                    router.push("/retailer/notifications?tab=soundbox");
                  }}
                  sx={{
                    width: 32,
                    height: 32,
                    borderRadius: "9px",
                    border: "1px solid #E8E2E5",
                    bgcolor: "#FFFFFF",
                    color: "#292329",
                    "&:hover": { bgcolor: "#FAF8F9", borderColor: "#A20A3A" },
                  }}
                >
                  <SettingsOutlinedIcon sx={{ fontSize: 17 }} />
                </IconButton>
              </Tooltip>
            </Box>
          </Box>

          {/* ── Category Tabs Row ── */}
          <Box
            sx={{
              px: 2.25,
              pb: 1.5,
              pt: 0.25,
              borderBottom: "1px solid #E8E2E5",
              display: "flex",
              alignItems: "center",
              gap: 0.75,
              overflowX: "auto",
              flexShrink: 0,
              scrollbarWidth: "none",
              "&::-webkit-scrollbar": { display: "none" },
            }}
          >
            {filterTabs.map((t) => {
              const active = activeTab === t.key;
              return (
                <Button
                  key={t.key}
                  size="small"
                  onClick={() => handleTabChange(t.key)}
                  startIcon={t.icon}
                  sx={{
                    flexShrink: 0,
                    px: 1.4,
                    py: 0.55,
                    borderRadius: "9px",
                    textTransform: "none",
                    fontSize: "12px",
                    fontWeight: 700,
                    minHeight: 30,
                    bgcolor: active ? "#A20A3A" : "#FFFFFF",
                    color: active ? "#FFFFFF" : "#292329",
                    border: active ? "1px solid #A20A3A" : "1px solid #E8E2E5",
                    boxShadow: "none",
                    "& .MuiButton-startIcon": { mr: 0.5, color: active ? "#FFFFFF" : "#625B60" },
                    "&:hover": {
                      bgcolor: active ? "#86072F" : "#FAF8F9",
                      borderColor: "#A20A3A",
                    },
                  }}
                >
                  {t.label} ({t.count})
                </Button>
              );
            })}
          </Box>

          {/* ── Section Subheader + Mark All as Read ── */}
          <Box
            sx={{
              px: 2.25,
              py: 1.1,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              bgcolor: "#FFFFFF",
              flexShrink: 0,
            }}
          >
            <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "#292329" }}>
              Recent Notifications
            </Typography>

            {counts.unread > 0 && (
              <Button
                size="small"
                startIcon={<DoneAllIcon sx={{ fontSize: 15 }} />}
                onClick={() => void handleMarkAllRead()}
                sx={{
                  color: "#A20A3A",
                  fontWeight: 700,
                  fontSize: "12px",
                  textTransform: "none",
                  px: 1,
                  py: 0.25,
                  borderRadius: "8px",
                  "&:hover": { bgcolor: "#FFF0F4" },
                }}
              >
                Mark All as Read
              </Button>
            )}
          </Box>

          {/* ── Scrollable Compact Cards List ── */}
          <Box
            sx={{
              px: 2.25,
              pb: 1.75,
              overflowY: "auto",
              flexGrow: 1,
              maxHeight: { xs: "52vh", sm: 380 },
              display: "flex",
              flexDirection: "column",
              gap: 1,
              "&::-webkit-scrollbar": { width: "4px" },
              "&::-webkit-scrollbar-thumb": { bgcolor: "#D8CFD3", borderRadius: "4px" },
            }}
          >
            {loading && notifications.length === 0 ? (
              <Box sx={{ py: 5, textAlign: "center" }}>
                <CircularProgress size={26} sx={{ color: "#A20A3A" }} />
                <Typography sx={{ fontSize: "12px", color: "#625B60", mt: 1 }}>Loading notifications…</Typography>
              </Box>
            ) : error ? (
              <Box sx={{ p: 3, textAlign: "center", borderRadius: "12px", bgcolor: "#FAF8F9", border: "1px solid #E8E2E5" }}>
                <ErrorOutlinedIcon sx={{ color: "#A20A3A", fontSize: 28, mb: 0.75 }} />
                <Typography sx={{ fontSize: "13px", fontWeight: 700, color: "#292329" }}>{error}</Typography>
                <Button
                  size="small"
                  onClick={() => void loadNotifications({ isManual: true })}
                  sx={{ mt: 1.25, color: "#A20A3A", borderColor: "#A20A3A", textTransform: "none", fontWeight: 700 }}
                  variant="outlined"
                >
                  Retry
                </Button>
              </Box>
            ) : notifications.length === 0 ? (
              <Box
                data-testid="notification-empty-state"
                sx={{ py: 4.5, px: 2.5, textAlign: "center", borderRadius: "12px", bgcolor: "#FAF8F9", border: "1px solid #E8E2E5" }}
              >
                <NotificationsIcon sx={{ fontSize: 32, color: "#A20A3A", opacity: 0.7, mb: 0.75 }} />
                <Typography sx={{ fontSize: "13.5px", fontWeight: 700, color: "#292329" }}>
                  {activeTab === "UNREAD" ? "No unread notifications" : "No notifications yet"}
                </Typography>
                <Typography sx={{ fontSize: "12px", color: "#625B60", mt: 0.4 }}>
                  {activeTab === "UNREAD"
                    ? "You are completely caught up across all alerts."
                    : "Transaction updates, security alerts and system announcements appear here automatically."}
                </Typography>
              </Box>
            ) : (
              notifications.map((item) => {
                const pill = getStatusPillStyle(item);
                const deviceMeta = item.metadata?.device ? String(item.metadata.device) : null;
                const browserMeta = item.metadata?.browser ? String(item.metadata.browser) : null;
                return (
                  <Box
                    key={item.id}
                    onClick={() => handleCardClick(item)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        handleCardClick(item);
                      }
                    }}
                    sx={{
                      p: 1.35,
                      borderRadius: "12px",
                      bgcolor: item.is_read ? "#FFFFFF" : "#FFF6F8",
                      border: item.is_read ? "1px solid #E8E2E5" : "1px solid #F6C2D2",
                      cursor: "pointer",
                      display: "flex",
                      alignItems: "center",
                      gap: 1.25,
                      transition: "all 0.15s ease",
                      "&:hover": {
                        bgcolor: "#FAF8F9",
                        borderColor: "#A20A3A",
                      },
                    }}
                  >
                    {/* Unread Dot + Icon Container */}
                    <Box sx={{ position: "relative", flexShrink: 0 }}>
                      {!item.is_read && (
                        <Box
                          sx={{
                            position: "absolute",
                            top: -3,
                            left: -3,
                            width: 8,
                            height: 8,
                            borderRadius: "50%",
                            bgcolor: "#A20A3A",
                            border: "1.5px solid #FFFFFF",
                          }}
                        />
                      )}
                      <Box
                        sx={{
                          width: 36,
                          height: 36,
                          borderRadius: "10px",
                          bgcolor: item.is_read ? "#FAF8F9" : "#FFFFFF",
                          border: "1px solid #E8E2E5",
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                        }}
                      >
                        {renderCardTypeIcon(item)}
                      </Box>
                    </Box>

                    {/* Center Title, Message & Meta */}
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                      <Typography
                        sx={{
                          fontSize: "13px",
                          fontWeight: item.is_read ? 700 : 800,
                          color: "#292329",
                          lineHeight: 1.3,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {item.title}
                      </Typography>
                      <Typography
                        sx={{
                          fontSize: "11.5px",
                          color: "#625B60",
                          lineHeight: 1.35,
                          mt: 0.2,
                          display: "-webkit-box",
                          WebkitLineClamp: 2,
                          WebkitBoxOrient: "vertical",
                          overflow: "hidden",
                        }}
                      >
                        {item.message}
                      </Typography>

                      {(item.reference || item.amount !== null && item.amount !== undefined || deviceMeta) && (
                        <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexWrap: "wrap", mt: 0.45 }}>
                          {item.reference && (
                            <Typography sx={{ fontSize: "11px", color: "#625B60", fontWeight: 600 }}>
                              {item.category === "SECURITY" ? "Ref:" : "Txn ID:"} {item.reference}
                            </Typography>
                          )}
                          {item.reference && item.amount !== null && item.amount !== undefined && (
                            <Typography sx={{ fontSize: "11px", color: "#D1C7CC" }}>|</Typography>
                          )}
                          {item.amount !== null && item.amount !== undefined && (
                            <Typography sx={{ fontSize: "11px", color: "#292329", fontWeight: 700, fontVariantNumeric: "tabular-nums" }}>
                              Amount: {formatInrAmount(item.amount)}
                            </Typography>
                          )}
                          {!item.amount && deviceMeta && (
                            <Typography sx={{ fontSize: "11px", color: "#625B60", fontWeight: 600 }}>
                              Device: {deviceMeta}{browserMeta ? ` · Browser: ${browserMeta}` : ""}
                            </Typography>
                          )}
                        </Box>
                      )}
                    </Box>

                    {/* Right Status Pill + Timestamp + Chevron */}
                    <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, flexShrink: 0 }}>
                      <Box sx={{ textAlign: "right" }}>
                        <Box
                          sx={{
                            display: "inline-flex",
                            alignItems: "center",
                            gap: 0.4,
                            px: 0.9,
                            py: 0.2,
                            borderRadius: "999px",
                            bgcolor: pill.bg,
                            color: pill.color,
                            border: pill.border,
                            fontSize: "10.5px",
                            fontWeight: 700,
                          }}
                        >
                          {pill.icon}
                          <span>{pill.label}</span>
                        </Box>
                        <Typography sx={{ fontSize: "10.5px", color: "#625B60", mt: 0.35, fontWeight: 500 }}>
                          {formatNotificationRelativeTime(item.created_at)}
                        </Typography>
                      </Box>
                      <ChevronRightIcon sx={{ fontSize: 16, color: "#9C9297" }} />
                    </Box>
                  </Box>
                );
              })
            )}
          </Box>

          {/* ── Footer Buttons ── */}
          <Box
            sx={{
              px: 2.25,
              py: 1.4,
              borderTop: "1px solid #E8E2E5",
              bgcolor: "#FFFFFF",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 1.25,
              flexShrink: 0,
              flexWrap: "wrap",
            }}
          >
            <Button
              size="small"
              variant="outlined"
              startIcon={<VolumeUpOutlinedIcon sx={{ fontSize: 16 }} />}
              onClick={() => {
                handleClose();
                router.push("/retailer/notifications?tab=soundbox");
              }}
              sx={{
                borderColor: "#A20A3A",
                color: "#A20A3A",
                bgcolor: "#FFFFFF",
                fontWeight: 700,
                fontSize: "12px",
                textTransform: "none",
                borderRadius: "10px",
                px: 1.6,
                py: 0.7,
                "&:hover": { bgcolor: "#FFF0F4", borderColor: "#A20A3A" },
              }}
            >
              Soundbox Settings
            </Button>

            <Button
              size="small"
              variant="contained"
              endIcon={<ArrowForwardIcon sx={{ fontSize: 16 }} />}
              onClick={() => {
                handleClose();
                router.push("/retailer/notifications");
              }}
              sx={{
                bgcolor: "#A20A3A",
                color: "#FFFFFF",
                fontWeight: 700,
                fontSize: "12px",
                textTransform: "none",
                borderRadius: "10px",
                px: 2,
                py: 0.75,
                boxShadow: "none",
                "&:hover": { bgcolor: "#86072F", boxShadow: "none" },
              }}
            >
              View All Notifications
            </Button>
          </Box>
        </Box>
      </Menu>

      {/* ── Notification Details Modal ── */}
      <NotificationDetailsModal
        open={Boolean(selectedDetails)}
        notification={selectedDetails}
        onClose={() => setSelectedDetails(null)}
        onMarkRead={(id) => void handleMarkSingleRead(id)}
      />
    </>
  );
};

export default NotificationCenter;
