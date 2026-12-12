"use client";

export type NotificationSoundType = "success" | "error" | "warning";

export const SOUND_ASSET_PATHS: Record<NotificationSoundType, string> = {
  success: "/sounds/notification-success.wav",
  error: "/sounds/notification-error.wav",
  warning: "/sounds/notification-warning.wav",
};

const STORAGE_ENABLED_KEY = "near4you_sound_enabled";
const STORAGE_VOLUME_KEY = "near4you_sound_volume";
const LEGACY_SETTINGS_KEY = "pay2pay_notification_settings";
const DEDUPE_COOLDOWN_MS = 400;
const OVERLAP_COOLDOWN_MS = 160;
const PENDING_REPLAY_TTL_MS = 2500;

export interface NotificationSoundAssetStatus {
  src: string;
  loaded: boolean;
  error: boolean;
  readyState: number;
}

export interface NotificationSoundDiagnostics {
  enabled: boolean;
  volume: number;
  unlocked: boolean;
  listenersAttached: number;
  playCount: number;
  blockedCount: number;
  lastPlayedType: NotificationSoundType | null;
  lastPlayedAt: number;
  assets: Record<NotificationSoundType, NotificationSoundAssetStatus>;
}

declare global {
  interface Window {
    __near4youSoundListenersRegistered?: boolean;
    __near4youSoundInstance?: NotificationSoundService;
  }
}

class NotificationSoundService {
  private enabled: boolean = true;
  private volume: number = 0.7;
  private unlocked: boolean = false;
  private audioCtx: AudioContext | null = null;
  private audioMap: Partial<Record<NotificationSoundType, HTMLAudioElement>> = {};
  private assetError: Record<NotificationSoundType, boolean> = {
    success: false,
    error: false,
    warning: false,
  };
  private assetLoaded: Record<NotificationSoundType, boolean> = {
    success: false,
    error: false,
    warning: false,
  };
  private lastPlayedAt: number = 0;
  private lastPlayedType: NotificationSoundType | null = null;
  private lastKeyTimestamps: Map<string, number> = new Map();
  private playCount: number = 0;
  private blockedCount: number = 0;
  private pendingReplay: { type: NotificationSoundType; queuedAt: number } | null = null;
  private listenersAttached: number = 0;

  constructor() {
    if (typeof window === "undefined") return;
    this.loadSavedPreferences();
    this.preloadAssets();
    this.attachGestureUnlockListeners();
  }

  private loadSavedPreferences(): void {
    try {
      const savedEnabled = localStorage.getItem(STORAGE_ENABLED_KEY);
      if (savedEnabled === "false" || savedEnabled === "true") {
        this.enabled = savedEnabled === "true";
      } else {
        const legacyRaw = localStorage.getItem(LEGACY_SETTINGS_KEY);
        if (legacyRaw) {
          const parsed = JSON.parse(legacyRaw);
          if (typeof parsed?.soundEnabled === "boolean") {
            this.enabled = parsed.soundEnabled;
          }
        }
      }

      const savedVol = localStorage.getItem(STORAGE_VOLUME_KEY);
      if (savedVol !== null) {
        const parsedVol = Number(savedVol);
        if (!Number.isNaN(parsedVol)) {
          this.volume = this.normalizeVolume(parsedVol);
        }
      }
    } catch {
      // Safe fallback when storage is unavailable
    }
  }

  private normalizeVolume(val: number): number {
    if (!Number.isFinite(val)) return 0.7;
    const normalized = val > 1 ? val / 100 : val;
    return Math.min(1, Math.max(0, Number(normalized.toFixed(2))));
  }

  private preloadAssets(): void {
    if (typeof window === "undefined" || typeof Audio === "undefined") return;
    (["success", "error", "warning"] as NotificationSoundType[]).forEach((type) => {
      if (this.audioMap[type]) return;
      try {
        const audio = new Audio(SOUND_ASSET_PATHS[type]);
        audio.preload = "auto";
        audio.volume = this.volume;
        audio.addEventListener(
          "canplaythrough",
          () => {
            this.assetLoaded[type] = true;
            this.assetError[type] = false;
          },
          { passive: true }
        );
        audio.addEventListener(
          "loadeddata",
          () => {
            this.assetLoaded[type] = true;
          },
          { passive: true }
        );
        audio.addEventListener(
          "error",
          () => {
            this.assetError[type] = true;
          },
          { passive: true }
        );
        audio.load();
        this.audioMap[type] = audio;
      } catch {
        this.assetError[type] = true;
      }
    });
  }

  private attachGestureUnlockListeners(): void {
    if (typeof window === "undefined") return;
    if (window.__near4youSoundListenersRegistered) {
      this.listenersAttached = 1;
      return;
    }

    const handleGesture = () => {
      this.initOnUserGesture();
    };

    (["pointerdown", "keydown", "touchstart", "click"] as const).forEach((evt) => {
      window.addEventListener(evt, handleGesture, { passive: true, capture: true });
    });

    window.__near4youSoundListenersRegistered = true;
    this.listenersAttached = 1;
  }

  private getOrCreateAudioContext(): AudioContext | null {
    if (typeof window === "undefined") return null;
    try {
      if (!this.audioCtx) {
        const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
        if (AudioCtx) {
          this.audioCtx = new AudioCtx();
        }
      }
      return this.audioCtx;
    } catch {
      return null;
    }
  }

  public initOnUserGesture(): void {
    if (typeof window === "undefined") return;
    try {
      const ctx = this.getOrCreateAudioContext();
      if (ctx && ctx.state === "suspended") {
        ctx.resume().catch(() => {});
      }

      if (!this.unlocked) {
        this.unlocked = true;
        // Prime singletons cleanly only once if not yet ready
        (["success", "error", "warning"] as NotificationSoundType[]).forEach((type) => {
          const el = this.audioMap[type];
          if (el && el.readyState === 0) {
            try {
              el.load();
            } catch {}
          }
        });
      }

      if (this.pendingReplay && this.enabled) {
        const { type, queuedAt } = this.pendingReplay;
        this.pendingReplay = null;
        if (Date.now() - queuedAt <= PENDING_REPLAY_TTL_MS) {
          this.playByType(type);
        }
      }
    } catch {
      // Never propagate audio init failures
    }
  }

  public setEnabled(enabled: boolean): void {
    this.enabled = Boolean(enabled);
    if (!this.enabled) {
      this.pendingReplay = null;
      this.stopAllAudio();
    }
    if (typeof window !== "undefined") {
      try {
        localStorage.setItem(STORAGE_ENABLED_KEY, String(this.enabled));
      } catch {}
    }
  }

  public isEnabled(): boolean {
    return this.enabled;
  }

  public setVolume(volume: number): void {
    this.volume = this.normalizeVolume(volume);
    (["success", "error", "warning"] as NotificationSoundType[]).forEach((type) => {
      const el = this.audioMap[type];
      if (el) el.volume = this.volume;
    });
    if (typeof window !== "undefined") {
      try {
        localStorage.setItem(STORAGE_VOLUME_KEY, String(this.volume));
      } catch {}
    }
  }

  public getVolume(): number {
    return this.volume;
  }

  public isUnlocked(): boolean {
    return this.unlocked;
  }

  private stopAllAudio(): void {
    (["success", "error", "warning"] as NotificationSoundType[]).forEach((type) => {
      const el = this.audioMap[type];
      if (el) {
        try {
          el.pause();
          el.currentTime = 0;
        } catch {}
      }
    });
  }

  private shouldThrottle(type: NotificationSoundType, dedupeKey?: string): boolean {
    const now = Date.now();
    if (this.lastPlayedType === type && now - this.lastPlayedAt < OVERLAP_COOLDOWN_MS) {
      return true;
    }
    if (dedupeKey) {
      const prev = this.lastKeyTimestamps.get(dedupeKey) || 0;
      if (now - prev < DEDUPE_COOLDOWN_MS) {
        return true;
      }
      this.lastKeyTimestamps.set(dedupeKey, now);
      if (this.lastKeyTimestamps.size > 40) {
        const firstKey = this.lastKeyTimestamps.keys().next().value;
        if (firstKey !== undefined) this.lastKeyTimestamps.delete(firstKey);
      }
    }
    return false;
  }

  private playSynthFallback(type: NotificationSoundType): boolean {
    const ctx = this.getOrCreateAudioContext();
    if (!ctx) return false;
    try {
      if (ctx.state === "suspended") {
        ctx.resume().catch(() => {});
        if (ctx.state === "suspended") {
          this.pendingReplay = { type, queuedAt: Date.now() };
          this.blockedCount += 1;
          return false;
        }
      }
      const now = ctx.currentTime;
      const gain = ctx.createGain();
      const peak = Math.max(0.02, this.volume * 0.2);
      gain.connect(ctx.destination);

      const osc = ctx.createOscillator();
      if (type === "success") {
        osc.type = "sine";
        osc.frequency.setValueAtTime(880, now);
        osc.frequency.exponentialRampToValueAtTime(1318.51, now + 0.14);
        gain.gain.setValueAtTime(peak, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.32);
        osc.connect(gain);
        osc.start(now);
        osc.stop(now + 0.32);
      } else if (type === "error") {
        osc.type = "triangle";
        osc.frequency.setValueAtTime(311.13, now);
        osc.frequency.linearRampToValueAtTime(220, now + 0.22);
        gain.gain.setValueAtTime(peak, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.3);
        osc.connect(gain);
        osc.start(now);
        osc.stop(now + 0.3);
      } else {
        osc.type = "sine";
        osc.frequency.setValueAtTime(587.33, now);
        gain.gain.setValueAtTime(peak * 0.85, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.25);
        osc.connect(gain);
        osc.start(now);
        osc.stop(now + 0.25);
      }
      this.unlocked = true;
      return true;
    } catch {
      return false;
    }
  }

  private playByType(type: NotificationSoundType, dedupeKey?: string): boolean {
    if (typeof window === "undefined" || !this.enabled || this.volume <= 0) {
      return false;
    }
    if (this.shouldThrottle(type, dedupeKey)) {
      return false;
    }

    const now = Date.now();
    this.lastPlayedAt = now;
    this.lastPlayedType = type;

    // Prevent overlapping tones
    this.stopAllAudio();

    const audio = this.audioMap[type];
    if (audio && !this.assetError[type]) {
      try {
        audio.volume = this.volume;
        audio.currentTime = 0;
        const playPromise = audio.play();
        if (playPromise && typeof playPromise.then === "function") {
          playPromise
            .then(() => {
              this.unlocked = true;
              this.playCount += 1;
            })
            .catch((err: any) => {
              if (err?.name === "NotAllowedError") {
                this.blockedCount += 1;
                this.pendingReplay = { type, queuedAt: Date.now() };
                return;
              }
              if (this.playSynthFallback(type)) {
                this.playCount += 1;
              }
            });
          return true;
        }
        this.unlocked = true;
        this.playCount += 1;
        return true;
      } catch {
        // Fall through to WebAudio fallback
      }
    }

    const playedFallback = this.playSynthFallback(type);
    if (playedFallback) {
      this.playCount += 1;
    }
    return playedFallback;
  }

  public playSuccess(dedupeKey?: string): boolean {
    return this.playByType("success", dedupeKey);
  }

  public playError(dedupeKey?: string): boolean {
    return this.playByType("error", dedupeKey);
  }

  public playWarning(dedupeKey?: string): boolean {
    return this.playByType("warning", dedupeKey);
  }

  public getDiagnostics(): NotificationSoundDiagnostics {
    return {
      enabled: this.enabled,
      volume: this.volume,
      unlocked: this.unlocked,
      listenersAttached: this.listenersAttached,
      playCount: this.playCount,
      blockedCount: this.blockedCount,
      lastPlayedType: this.lastPlayedType,
      lastPlayedAt: this.lastPlayedAt,
      assets: {
        success: {
          src: SOUND_ASSET_PATHS.success,
          loaded: this.assetLoaded.success || (this.audioMap.success?.readyState ?? 0) >= 2,
          error: this.assetError.success,
          readyState: this.audioMap.success?.readyState ?? 0,
        },
        error: {
          src: SOUND_ASSET_PATHS.error,
          loaded: this.assetLoaded.error || (this.audioMap.error?.readyState ?? 0) >= 2,
          error: this.assetError.error,
          readyState: this.audioMap.error?.readyState ?? 0,
        },
        warning: {
          src: SOUND_ASSET_PATHS.warning,
          loaded: this.assetLoaded.warning || (this.audioMap.warning?.readyState ?? 0) >= 2,
          error: this.assetError.warning,
          readyState: this.audioMap.warning?.readyState ?? 0,
        },
      },
    };
  }
}

function getSingletonSoundService(): NotificationSoundService {
  if (typeof window !== "undefined") {
    if (!window.__near4youSoundInstance) {
      window.__near4youSoundInstance = new NotificationSoundService();
    }
    return window.__near4youSoundInstance;
  }
  return new NotificationSoundService();
}

export const notificationSoundService = getSingletonSoundService();
export default notificationSoundService;
