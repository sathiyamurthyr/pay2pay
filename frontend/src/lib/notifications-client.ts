"use client";

import apiClient from "@/lib/api";

export type NotificationCategory = "FINANCIAL" | "SECURITY" | "SYSTEM";
export type NotificationFilterTab = "ALL" | "UNREAD" | "READ" | "FINANCIAL" | "SECURITY" | "SYSTEM";

export interface NotificationCounts {
  all: number;
  unread: number;
  read: number;
  financial: number;
  security: number;
  system: number;
}

export interface NotificationRecord {
  id: string;
  type: string;
  service_type?: string | null;
  event_type?: string | null;
  event_status?: string | null;
  category: NotificationCategory;
  title: string;
  message: string;
  amount?: number | null;
  currency?: string | null;
  reference?: string | null;
  reference_type?: string | null;
  transaction_id?: string | null;
  transaction_type?: string | null;
  status: string;
  status_badge?: string | null;
  is_read: boolean;
  read_at?: string | null;
  created_at: string;
  metadata?: Record<string, unknown>;
  target_url?: string | null;
}

export interface NotificationListResponse {
  data: NotificationRecord[];
  total: number;
  page: number;
  limit: number;
  total_pages: number;
  unread_count: number;
  counts: NotificationCounts;
}

export const EMPTY_NOTIFICATION_COUNTS: NotificationCounts = {
  all: 0,
  unread: 0,
  read: 0,
  financial: 0,
  security: 0,
  system: 0,
};

export function maskSensitiveText(text?: string | null): string {
  if (!text) return "";
  return String(text).replace(/(?<!\d)(\d{10,18})(?!\d)/g, (digits) => {
    return `${"*".repeat(Math.max(4, digits.length - 4))}${digits.slice(-4)}`;
  });
}

export function formatInrAmount(amount?: number | null): string {
  if (typeof amount !== "number" || !Number.isFinite(amount)) return "";
  return `₹${amount.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatNotificationRelativeTime(isoStr: string): string {
  try {
    const dt = new Date(isoStr);
    const ms = dt.getTime();
    if (Number.isNaN(ms)) return "";
    const diffMs = Date.now() - ms;
    const diffMins = Math.floor(diffMs / 60000);
    if (diffMins < 1) return "Just now";
    if (diffMins < 60) return `${diffMins} ${diffMins === 1 ? "minute" : "minutes"} ago`;

    const now = new Date();
    const todayKey = now.toDateString();
    const yesterday = new Date(now);
    yesterday.setDate(now.getDate() - 1);
    const timeStr = dt.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: true });
    if (dt.toDateString() === todayKey) return `Today, ${timeStr}`;
    if (dt.toDateString() === yesterday.toDateString()) return `Yesterday, ${timeStr}`;
    return dt.toLocaleDateString("en-IN", { day: "2-digit", month: "short" }) + `, ${timeStr}`;
  } catch {
    return "";
  }
}

export function formatNotificationFullDateTime(isoStr: string): string {
  try {
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return isoStr;
    return (
      dt.toLocaleDateString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
      }) +
      ", " +
      dt.toLocaleTimeString("en-IN", {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: true,
      })
    );
  } catch {
    return isoStr;
  }
}

export function normalizeNotificationRecord(raw: any): NotificationRecord {
  const typeUp = String(raw?.service_type || raw?.type || "SYSTEM").toUpperCase();
  const catRaw = String(raw?.category || "").toUpperCase();
  let category: NotificationCategory = "SYSTEM";
  if (catRaw === "FINANCIAL" || catRaw === "SECURITY" || catRaw === "SYSTEM") {
    category = catRaw;
  } else if (/SECURITY|LOGIN|MPIN|PASSWORD|LOCK|AUTH/.test(typeUp)) {
    category = "SECURITY";
  } else if (/TOPUP|RECHARGE|TRANSACTION|UTILITY|BBPS|WALLET|PAYOUT|DMT|MDR|SETTLEMENT|CREDIT|DEBIT/.test(typeUp)) {
    category = "FINANCIAL";
  }

  return {
    id: String(raw?.id || raw?.public_id || ""),
    type: String(raw?.type || raw?.notification_type || typeUp),
    service_type: raw?.service_type || null,
    event_type: raw?.event_type || null,
    event_status: raw?.event_status || null,
    category,
    title: String(raw?.title || "Notification"),
    message: maskSensitiveText(raw?.message),
    amount: typeof raw?.amount === "number" ? raw.amount : raw?.amount != null ? Number(raw.amount) : null,
    currency: raw?.currency || "INR",
    reference: raw?.reference || raw?.reference_number || null,
    reference_type: raw?.reference_type || null,
    transaction_id: raw?.transaction_id || null,
    transaction_type: raw?.transaction_type || null,
    status: String(raw?.status || raw?.event_status || "INFO").toUpperCase(),
    status_badge: raw?.status_badge || null,
    is_read: Boolean(raw?.is_read),
    read_at: raw?.read_at || null,
    created_at: String(raw?.created_at || new Date().toISOString()),
    metadata: raw?.metadata && typeof raw.metadata === "object" ? raw.metadata : {},
    target_url: raw?.target_url || null,
  };
}

export function dispatchNotificationSyncEvent(detail: {
  unreadCount: number;
  counts?: NotificationCounts;
  source?: string;
}): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent("pay2pay:notifications_synced", { detail }));
}

export function triggerNotificationRefreshEvent(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent("pay2pay:notification_refresh"));
}

export async function fetchPersistedNotifications(params: {
  limit?: number;
  page?: number;
  category?: NotificationFilterTab;
  search?: string;
  dateFrom?: string;
  dateTo?: string;
  signal?: AbortSignal;
}): Promise<NotificationListResponse> {
  const query: Record<string, string | number> = {
    limit: params.limit ?? 15,
    page: params.page ?? 1,
  };
  if (params.category && params.category !== "ALL") query.category = params.category;
  if (params.search?.trim()) query.search = params.search.trim();
  if (params.dateFrom) query.date_from = params.dateFrom;
  if (params.dateTo) query.date_to = params.dateTo;

  const res = await apiClient.get("/notifications/recent", {
    params: query,
    signal: params.signal,
    _skipGlobalRecovery: true,
  } as Record<string, unknown>);
  const json = res.data || {};
  const listRaw = Array.isArray(json.data) ? json.data : [];
  const items = listRaw.map(normalizeNotificationRecord);
  const counts: NotificationCounts = json.counts
    ? {
        all: Number(json.counts.all || 0),
        unread: Number(json.counts.unread || 0),
        read: Number(json.counts.read || 0),
        financial: Number(json.counts.financial || 0),
        security: Number(json.counts.security || 0),
        system: Number(json.counts.system || 0),
      }
    : {
        ...EMPTY_NOTIFICATION_COUNTS,
        all: Number(json.total || items.length),
        unread: Number(json.unread_count ?? items.filter((i: NotificationRecord) => !i.is_read).length),
      };

  return {
    data: items,
    total: Number(json.total ?? items.length),
    page: Number(json.page ?? params.page ?? 1),
    limit: Number(json.limit ?? params.limit ?? 15),
    total_pages: Number(json.total_pages ?? 1),
    unread_count: counts.unread,
    counts,
  };
}

export async function markSingleNotificationReadApi(notificationId: string): Promise<NotificationCounts | null> {
  const res = await apiClient.patch(`/notifications/${encodeURIComponent(notificationId)}/read`);
  const counts = res.data?.counts || null;
  if (counts) {
    dispatchNotificationSyncEvent({ unreadCount: Number(counts.unread || 0), counts, source: "mark_single" });
  }
  return counts;
}

export async function markAllNotificationsReadApi(): Promise<NotificationCounts | null> {
  const res = await apiClient.patch("/notifications/mark-all-read");
  const counts = res.data?.counts || { ...EMPTY_NOTIFICATION_COUNTS, unread: 0 };
  dispatchNotificationSyncEvent({ unreadCount: Number(counts.unread || 0), counts, source: "mark_all" });
  return counts;
}

export async function archiveNotificationApi(notificationId: string): Promise<NotificationCounts | null> {
  const res = await apiClient.delete(`/notifications/${encodeURIComponent(notificationId)}`);
  const counts = res.data?.counts || null;
  if (counts) {
    dispatchNotificationSyncEvent({ unreadCount: Number(counts.unread || 0), counts, source: "delete" });
  }
  return counts;
}
