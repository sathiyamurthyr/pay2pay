"use client";

import { notificationSoundService } from "./notification-sound-service";
import { notificationUI } from "./notification-ui-service";

export type NotificationCategory = "SUCCESS" | "INFO" | "WARNING" | "ERROR" | "CRITICAL";

export type TransactionEvent =
  | "OTP_RECEIVED"
  | "CUSTOMER_VERIFIED"
  | "AADHAAR_EKYC_COMPLETED"
  | "BENEFICIARY_VERIFIED"
  | "WALLET_LOW"
  | "LIMIT_EXCEEDED"
  | "BANK_BUSY"
  | "TRANSACTION_PROCESSING"
  | "TRANSACTION_SUCCESS"
  | "TRANSACTION_FAILED"
  | "FRAUD_RISK_ALERT";

export interface NotificationSettings {
  soundEnabled: boolean;
  vibrationEnabled: boolean;
  voiceEnabled: boolean;
  categories: Record<NotificationCategory, boolean>;
}

const DEFAULT_SETTINGS: NotificationSettings = {
  soundEnabled: true,
  vibrationEnabled: true,
  voiceEnabled: false, // Voice announcements disabled by default
  categories: {
    SUCCESS: true,
    INFO: true,
    WARNING: true,
    ERROR: true,
    CRITICAL: true,
  },
};

class NotificationEngine {
  private settings: NotificationSettings = DEFAULT_SETTINGS;

  constructor() {
    if (typeof window !== "undefined") {
      try {
        if ("speechSynthesis" in window) {
          window.speechSynthesis.cancel();
        }
      } catch {}
      const saved = localStorage.getItem("pay2pay_notification_settings");
      if (saved) {
        try {
          const parsed = JSON.parse(saved);
          this.settings = {
            ...DEFAULT_SETTINGS,
            ...parsed,
            soundEnabled: notificationSoundService.isEnabled(),
            voiceEnabled: false,
          };
        } catch {
          this.settings = { ...DEFAULT_SETTINGS, soundEnabled: notificationSoundService.isEnabled() };
        }
      } else {
        this.settings = { ...DEFAULT_SETTINGS, soundEnabled: notificationSoundService.isEnabled() };
      }
    }
  }

  public getSettings(): NotificationSettings {
    return {
      ...this.settings,
      soundEnabled: notificationSoundService.isEnabled(),
    };
  }

  public updateSettings(newSettings: Partial<NotificationSettings>) {
    this.settings = {
      ...this.settings,
      ...newSettings,
      categories: {
        ...this.settings.categories,
        ...(newSettings.categories || {}),
      },
    };
    if (typeof newSettings.soundEnabled === "boolean") {
      notificationSoundService.setEnabled(newSettings.soundEnabled);
    }
    if (typeof window !== "undefined") {
      localStorage.setItem("pay2pay_notification_settings", JSON.stringify(this.settings));
    }
  }

  // 1. Delegated to centralized NotificationSoundService (preloaded assets + autoplay unlock + WebAudio fallback)
  private playSound(category: NotificationCategory) {
    if (!this.settings.soundEnabled || !notificationSoundService.isEnabled() || !this.settings.categories[category]) {
      return;
    }

    if (category === "SUCCESS") {
      notificationSoundService.playSuccess(`notify-success`);
    } else if (category === "WARNING") {
      notificationSoundService.playWarning(`notify-warning`);
    } else if (category === "ERROR" || category === "CRITICAL") {
      notificationSoundService.playError(`notify-error`);
    } else if (category === "INFO") {
      notificationSoundService.playSuccess(`notify-info`);
    }
  }

  // 2. Mobile Haptic Vibration API (Android & iOS Web API)
  private triggerVibration(category: NotificationCategory) {
    if (!this.settings.vibrationEnabled || !this.settings.categories[category]) return;
    if (typeof window === "undefined" || !("vibrate" in navigator)) return;

    try {
      if (category === "SUCCESS") {
        navigator.vibrate([40, 60, 80]); // Light double tap
      } else if (category === "INFO") {
        navigator.vibrate([30]); // Subtle 30ms tap
      } else if (category === "WARNING") {
        navigator.vibrate([100, 50, 100]); // Medium double buzz
      } else if (category === "ERROR") {
        navigator.vibrate([200, 100, 200]); // Heavy double pulse
      } else if (category === "CRITICAL") {
        navigator.vibrate([300, 100, 300, 100, 500]); // Strong urgent pattern
      }
    } catch (e) {
      console.warn("Vibration failed:", e);
    }
  }

  // 3. Web SpeechSynthesis API (Voice Announcements)
  private speakVoice(text: string, category: NotificationCategory) {
    if (!this.settings.voiceEnabled || !this.settings.categories[category]) return;
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;

    try {
      window.speechSynthesis.cancel(); // Clear queued utterances
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.rate = 1.0;
      utterance.pitch = category === "SUCCESS" ? 1.1 : category === "CRITICAL" ? 0.9 : 1.0;
      utterance.volume = 0.8;
      window.speechSynthesis.speak(utterance);
    } catch (e) {
      console.warn("Speech synthesis failed:", e);
    }
  }

  // Public Method: Trigger Event Notification across Sound, Haptics & Voice
  public notify(event: TransactionEvent, customMessage?: string) {
    let category: NotificationCategory = "INFO";
    let voiceText = "";

    switch (event) {
      case "OTP_RECEIVED":
        category = "INFO";
        voiceText = "OTP Code Received";
        break;
      case "CUSTOMER_VERIFIED":
        category = "SUCCESS";
        voiceText = "Customer Verified Successfully";
        break;
      case "AADHAAR_EKYC_COMPLETED":
        category = "SUCCESS";
        voiceText = "Aadhaar eKYC Verification Completed";
        break;
      case "BENEFICIARY_VERIFIED":
        category = "SUCCESS";
        voiceText = "Beneficiary Penny Drop Verified";
        break;
      case "WALLET_LOW":
        category = "WARNING";
        voiceText = "Warning: Wallet Balance is Low";
        break;
      case "LIMIT_EXCEEDED":
        category = "ERROR";
        voiceText = "Transaction Exceeds Limit";
        break;
      case "BANK_BUSY":
        category = "WARNING";
        voiceText = "Destination Bank Server Busy";
        break;
      case "TRANSACTION_PROCESSING":
        category = "INFO";
        voiceText = "Payout Transaction Processing";
        break;
      case "TRANSACTION_SUCCESS":
        category = "SUCCESS";
        voiceText = "Payout Transaction Successful";
        break;
      case "TRANSACTION_FAILED":
        category = "ERROR";
        voiceText = "Payout Transaction Failed";
        break;
      case "FRAUD_RISK_ALERT":
        category = "CRITICAL";
        voiceText = "Critical Security Alert: Potential Risk Detected";
        break;
    }

    const finalMsg = customMessage || voiceText;

    // Execute 3 Channels
    this.playSound(category);
    this.triggerVibration(category);
    this.speakVoice(finalMsg, category);

    // Emit non-blocking compact visual toast for user-facing outcomes
    if (category === "SUCCESS") {
      notificationUI.success({
        title: voiceText || "Operation Successful",
        description: finalMsg,
        mode: "toast",
        playSound: false,
        dedupeKey: `ne-${event}`,
      });
    } else if (category === "ERROR" || category === "CRITICAL") {
      notificationUI.failure({
        title: category === "CRITICAL" ? "Security Alert" : "Operation Failed",
        description: finalMsg,
        mode: "toast",
        playSound: false,
        dedupeKey: `ne-${event}`,
      });
    } else if (category === "WARNING") {
      notificationUI.warning({
        title: voiceText || "Attention Required",
        description: finalMsg,
        mode: "toast",
        playSound: false,
        dedupeKey: `ne-${event}`,
      });
    }

    return { category, message: finalMsg };
  }
}

export const notificationEngine = new NotificationEngine();
