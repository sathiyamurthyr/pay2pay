"use client";

import { create } from "zustand";
import { notificationSoundService } from "./notification-sound-service";
import type { NotificationStatusType } from "@/components/notifications/AnimatedStatusLottie";

export type NotificationDisplayMode = "toast" | "dialog";

export interface AppNotificationPayload {
  title: string;
  description: string;
  mode?: NotificationDisplayMode;
  recoveryHint?: string;
  reference?: string;
  actionLabel?: string;
  onAction?: () => void;
  retryLabel?: string;
  onRetry?: () => void;
  closeLabel?: string;
  onClose?: () => void;
  dedupeKey?: string;
  durationMs?: number;
  playSound?: boolean;
}

export interface ActiveNotificationItem extends AppNotificationPayload {
  id: string;
  type: NotificationStatusType;
  createdAt: number;
}

interface NotificationUIState {
  toasts: ActiveNotificationItem[];
  dialog: ActiveNotificationItem | null;
  pushNotification: (type: NotificationStatusType, payload: AppNotificationPayload) => string | null;
  dismissToast: (id: string) => void;
  dismissDialog: () => void;
  clearAll: () => void;
}

const RECENT_KEYS = new Map<string, number>();
const DEDUPE_WINDOW_MS = 1500;
const MAX_ACTIVE_TOASTS = 3;

function isDuplicateEvent(key: string): boolean {
  const now = Date.now();
  const prev = RECENT_KEYS.get(key) || 0;
  if (now - prev < DEDUPE_WINDOW_MS) {
    return true;
  }
  RECENT_KEYS.set(key, now);
  if (RECENT_KEYS.size > 50) {
    const first = RECENT_KEYS.keys().next().value;
    if (first !== undefined) RECENT_KEYS.delete(first);
  }
  return false;
}

export const useNotificationUIStore = create<NotificationUIState>((set, get) => ({
  toasts: [],
  dialog: null,

  pushNotification: (type, payload) => {
    const key = payload.dedupeKey || `${type}:${payload.mode || "toast"}:${payload.title}`;
    if (isDuplicateEvent(key)) {
      return null;
    }

    const id = `n4y-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    const item: ActiveNotificationItem = {
      ...payload,
      id,
      type,
      mode: payload.mode || "toast",
      createdAt: Date.now(),
    };

    if (payload.playSound !== false) {
      if (type === "success") notificationSoundService.playSuccess(key);
      else if (type === "failure") notificationSoundService.playError(key);
      else notificationSoundService.playWarning(key);
    }

    if (item.mode === "dialog") {
      set({ dialog: item });
    } else {
      set((state) => ({
        toasts: [...state.toasts.slice(-(MAX_ACTIVE_TOASTS - 1)), item],
      }));
      const duration = payload.durationMs ?? (type === "failure" ? 6000 : 4500);
      if (duration > 0 && typeof window !== "undefined") {
        setTimeout(() => {
          get().dismissToast(id);
        }, duration);
      }
    }

    return id;
  },

  dismissToast: (id) =>
    set((state) => ({
      toasts: state.toasts.filter((t) => t.id !== id),
    })),

  dismissDialog: () => {
    const current = get().dialog;
    set({ dialog: null });
    try {
      current?.onClose?.();
    } catch {}
  },

  clearAll: () => set({ toasts: [], dialog: null }),
}));

export const notificationUI = {
  success: (payload: AppNotificationPayload) =>
    useNotificationUIStore.getState().pushNotification("success", payload),
  failure: (payload: AppNotificationPayload) =>
    useNotificationUIStore.getState().pushNotification("failure", payload),
  warning: (payload: AppNotificationPayload) =>
    useNotificationUIStore.getState().pushNotification("warning", payload),
  dismissToast: (id: string) => useNotificationUIStore.getState().dismissToast(id),
  dismissDialog: () => useNotificationUIStore.getState().dismissDialog(),
  clearAll: () => useNotificationUIStore.getState().clearAll(),
};

export default notificationUI;
