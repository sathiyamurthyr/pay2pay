// Delegated wrapper around the centralized NotificationSoundService.
// Ensures unified mute state, preloaded audio assets, and browser autoplay handling.

import { notificationSoundService } from "@/services/notification-sound-service";

class BankingSoundEffects {
  public setMuted(muted: boolean) {
    notificationSoundService.setEnabled(!muted);
  }

  public playSuccess(key?: string) {
    notificationSoundService.playSuccess(key);
  }

  public playWarning(key?: string) {
    notificationSoundService.playWarning(key);
  }

  public playError(key?: string) {
    notificationSoundService.playError(key);
  }
}

export const bankingSounds = new BankingSoundEffects();
