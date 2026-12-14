import { generateDeviceFingerprint } from "./fingerprint";

export type LocationPermissionStatus =
  | "GRANTED"
  | "DENIED"
  | "UNAVAILABLE"
  | "TIMEOUT"
  | "PROMPT"
  | "NOT_REQUESTED";

export interface CapturedLocationData {
  latitude: number | null;
  longitude: number | null;
  accuracy_meters: number | null;
  captured_at: string;
  permission_status: LocationPermissionStatus;
  capture_source: "BROWSER_GPS" | "NONE";
  timezone: string;
  error_message?: string;
}

export interface TelemetryData {
  defer_notification?: boolean;
  fingerprint: {
    hash: string;
    canvas: string;
    webgl: string;
    audio: string;
    fonts: string;
  };
  network: {
    publicIp?: string;
    connectionType: string;
    isVpn: boolean;
    isProxy: boolean;
    isTor: boolean;
  };
  location: {
    country?: string | null;
    state?: string | null;
    city?: string | null;
    postal_code?: string | null;
    address?: string | null;
    latitude?: number | null;
    longitude?: number | null;
    accuracy_meters?: number | null;
    captured_at?: string | null;
    permission_status: LocationPermissionStatus;
    capture_source: "BROWSER_GPS" | "NONE";
    timezone: string;
  };
  browser: {
    name: string;
    version: string;
    userAgent: string;
    platform: string;
    language: string;
    cookiesEnabled: boolean;
    jsEnabled: boolean;
  };
  device: {
    id: string;
    type: "DESKTOP" | "LAPTOP" | "TABLET" | "MOBILE";
    manufacturer?: string;
    model: string;
    os_name: string;
    os_version: string;
    cpu_cores: number;
    ram_gb: number;
    touch_support: boolean;
    webauthn_support: boolean;
  };
  display: {
    geometry: string;
    colorDepth: number;
    pixelRatio: number;
  };
}

export function detectDeviceAndBrowser(
  uaInput?: string,
  screenWidth?: number,
  maxTouchPoints?: number,
  userAgentDataMobile?: boolean
): {
  deviceType: "DESKTOP" | "MOBILE" | "TABLET";
  osName: string;
  osVersion: string;
  browserName: string;
  browserVersion: string;
  deviceModel: string;
} {
  const ua = uaInput ?? (typeof navigator !== "undefined" ? navigator.userAgent : "");
  const uaLower = ua.toLowerCase();
  const touchPts = maxTouchPoints ?? (typeof navigator !== "undefined" ? navigator.maxTouchPoints || 0 : 0);
  const width = screenWidth ?? (typeof window !== "undefined" ? window.innerWidth : 1920);
  const uadMobile =
    userAgentDataMobile ??
    (typeof navigator !== "undefined" ? (navigator as any).userAgentData?.mobile : undefined);

  // 1. Operating System & Version
  let osName = "Unknown";
  let osVersion = "Unknown";
  if (uaLower.includes("ipad") || (uaLower.includes("macintosh") && touchPts > 1)) {
    osName = "iPadOS";
    const m = ua.match(/CPU OS (\d+[_\.\d]*)/i) || ua.match(/OS (\d+[_\.\d]*)/i);
    if (m) osVersion = m[1].replace(/_/g, ".");
  } else if (uaLower.includes("iphone") || uaLower.includes("ipod")) {
    osName = "iOS";
    const m = ua.match(/OS (\d+[_\.\d]*)/i);
    if (m) osVersion = m[1].replace(/_/g, ".");
  } else if (uaLower.includes("android")) {
    osName = "Android";
    const m = ua.match(/Android\s+([0-9]+(?:\.[0-9]+)*)/i);
    if (m) osVersion = m[1];
  } else if (uaLower.includes("windows nt")) {
    osName = "Windows";
    const m = ua.match(/Windows NT\s+([0-9.]+)/i);
    const winMap: Record<string, string> = {
      "10.0": "10/11",
      "6.3": "8.1",
      "6.2": "8",
      "6.1": "7",
      "6.0": "Vista",
    };
    if (m) osVersion = winMap[m[1]] || m[1];
  } else if (uaLower.includes("macintosh") || uaLower.includes("mac os x")) {
    osName = "macOS";
    const m = ua.match(/Mac OS X\s+(\d+[_\.\d]*)/i);
    if (m) osVersion = m[1].replace(/_/g, ".");
  } else if (uaLower.includes("cros")) {
    osName = "ChromeOS";
  } else if (uaLower.includes("linux")) {
    osName = "Linux";
  }

  // 2. Browser Name & Version (specific tokens before Chrome/Safari)
  let browserName = "Unknown";
  let browserVersion = "Unknown";
  const patterns: Array<[string, RegExp]> = [
    ["Edge", /Edg(?:e|A|iOS)?\/([0-9]+(?:\.[0-9]+)*)/i],
    ["Opera", /(?:OPR|Opera)\/([0-9]+(?:\.[0-9]+)*)/i],
    ["Samsung Internet", /SamsungBrowser\/([0-9]+(?:\.[0-9]+)*)/i],
    ["Chrome", /CriOS\/([0-9]+(?:\.[0-9]+)*)/i],
    ["Firefox", /(?:FxiOS|Firefox)\/([0-9]+(?:\.[0-9]+)*)/i],
    ["Chrome", /Chrome\/([0-9]+(?:\.[0-9]+)*)/i],
    ["Safari", /Version\/([0-9]+(?:\.[0-9]+)*).*Safari\//i],
  ];
  for (const [name, regex] of patterns) {
    const match = ua.match(regex);
    if (match) {
      browserName = name;
      browserVersion = match[1];
      break;
    }
  }
  if (browserName === "Unknown" && uaLower.includes("safari/") && !uaLower.includes("chrome/")) {
    browserName = "Safari";
  }

  // 3. Device Type (Desktop / Mobile / Tablet)
  let deviceType: "DESKTOP" | "MOBILE" | "TABLET" = "DESKTOP";
  if (
    uaLower.includes("ipad") ||
    uaLower.includes("tablet") ||
    uaLower.includes("playbook") ||
    uaLower.includes("silk/") ||
    (uaLower.includes("macintosh") && touchPts > 1) ||
    (uaLower.includes("android") && !uaLower.includes("mobile"))
  ) {
    deviceType = "TABLET";
  } else if (
    uaLower.includes("iphone") ||
    uaLower.includes("ipod") ||
    uaLower.includes("mobi") ||
    uaLower.includes("blackberry") ||
    uaLower.includes("opera mini") ||
    uaLower.includes("iemobile") ||
    uadMobile === true
  ) {
    deviceType = "MOBILE";
  } else if (width >= 600 && width <= 1024 && touchPts > 1) {
    deviceType = "TABLET";
  }

  // 4. Device Model (only when reliably exposed)
  let deviceModel = "Unknown";
  if (uaLower.includes("iphone")) {
    deviceModel = "iPhone";
  } else if (uaLower.includes("ipad") || (uaLower.includes("macintosh") && touchPts > 1)) {
    deviceModel = "iPad";
  } else if (uaLower.includes("android")) {
    const mModel = ua.match(/Android[^;)]*;\s*([^;)]+?)\s*(?:Build\/|[)])/i);
    if (mModel && mModel[1]) {
      const cand = mModel[1].trim();
      if (cand && !["k", "wv", "mobile", "linux"].includes(cand.toLowerCase())) {
        deviceModel = cand.slice(0, 120);
      }
    }
  }

  return { deviceType, osName, osVersion, browserName, browserVersion, deviceModel };
}

export async function collectSilentTelemetry(
  options?: { deferNotification?: boolean }
): Promise<TelemetryData> {
  const tz =
    typeof Intl !== "undefined"
      ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata"
      : "Asia/Kolkata";

  if (typeof window === "undefined") {
    return {
      defer_notification: options?.deferNotification,
      fingerprint: { hash: "FP-SSR", canvas: "", webgl: "", audio: "", fonts: "" },
      network: { connectionType: "Unknown", isVpn: false, isProxy: false, isTor: false },
      location: {
        permission_status: "NOT_REQUESTED",
        capture_source: "NONE",
        timezone: tz,
      },
      browser: {
        name: "Unknown",
        version: "Unknown",
        userAgent: "",
        platform: "",
        language: "en-US",
        cookiesEnabled: true,
        jsEnabled: true,
      },
      device: {
        id: "DEV-SSR",
        type: "DESKTOP",
        model: "Unknown",
        os_name: "Unknown",
        os_version: "Unknown",
        cpu_cores: 0,
        ram_gb: 0,
        touch_support: false,
        webauthn_support: false,
      },
      display: { geometry: "0x0", colorDepth: 24, pixelRatio: 1 },
    };
  }

  const fingerprint = await generateDeviceFingerprint();
  const detected = detectDeviceAndBrowser();

  let highEntropyModel = detected.deviceModel;
  try {
    const uad = (navigator as any).userAgentData;
    if (highEntropyModel === "Unknown" && uad?.getHighEntropyValues) {
      const hints = await Promise.race([
        uad.getHighEntropyValues(["model"]),
        new Promise<null>((resolve) => setTimeout(() => resolve(null), 150)),
      ]);
      if (hints && typeof hints.model === "string" && hints.model.trim()) {
        highEntropyModel = hints.model.trim();
      }
    }
  } catch {}

  return {
    defer_notification: options?.deferNotification,
    fingerprint,
    network: {
      connectionType: (navigator as any).connection?.effectiveType || "Unknown",
      isVpn: false,
      isProxy: false,
      isTor: false,
    },
    location: {
      permission_status: "NOT_REQUESTED",
      capture_source: "NONE",
      timezone: tz,
    },
    browser: {
      name: detected.browserName,
      version: detected.browserVersion,
      userAgent: navigator.userAgent,
      platform: navigator.platform || "",
      language: navigator.language || "en-US",
      cookiesEnabled: navigator.cookieEnabled,
      jsEnabled: true,
    },
    device: {
      id: `DEV-${fingerprint.hash.slice(3, 15)}`,
      type: detected.deviceType,
      model: highEntropyModel,
      os_name: detected.osName,
      os_version: detected.osVersion,
      cpu_cores: navigator.hardwareConcurrency || 0,
      ram_gb: (navigator as any).deviceMemory || 0,
      touch_support: "ontouchstart" in window || navigator.maxTouchPoints > 0,
      webauthn_support: Boolean(window.PublicKeyCredential),
    },
    display: {
      geometry: `${window.screen.width}x${window.screen.height}`,
      colorDepth: window.screen.colorDepth,
      pixelRatio: window.devicePixelRatio || 1,
    },
  };
}

export async function captureCurrentDeviceLocation(timeoutMs = 10000): Promise<CapturedLocationData> {
  const timezone =
    typeof Intl !== "undefined"
      ? Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata"
      : "Asia/Kolkata";

  if (typeof window === "undefined" || typeof navigator === "undefined" || !("geolocation" in navigator)) {
    return {
      latitude: null,
      longitude: null,
      accuracy_meters: null,
      captured_at: new Date().toISOString(),
      permission_status: "UNAVAILABLE",
      capture_source: "NONE",
      timezone,
      error_message: "Browser geolocation API unavailable.",
    };
  }

  let preQueryState: string | null = null;
  try {
    if (navigator.permissions?.query) {
      const perm = await navigator.permissions.query({ name: "geolocation" as PermissionName });
      preQueryState = perm?.state || null;
      if (preQueryState === "denied") {
        return {
          latitude: null,
          longitude: null,
          accuracy_meters: null,
          captured_at: new Date().toISOString(),
          permission_status: "DENIED",
          capture_source: "NONE",
          timezone,
          error_message: "Geolocation permission denied.",
        };
      }
    }
  } catch {
    // Older Safari or restricted contexts may not support permissions.query("geolocation")
  }

  return new Promise<CapturedLocationData>((resolve) => {
    let settled = false;
    const safetyTimer = setTimeout(() => {
      if (settled) return;
      settled = true;
      resolve({
        latitude: null,
        longitude: null,
        accuracy_meters: null,
        captured_at: new Date().toISOString(),
        permission_status: "TIMEOUT",
        capture_source: "NONE",
        timezone,
        error_message: "Geolocation request timed out.",
      });
    }, timeoutMs + 500);

    try {
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          if (settled) return;
          settled = true;
          clearTimeout(safetyTimer);
          resolve({
            latitude: Number(pos.coords.latitude.toFixed(6)),
            longitude: Number(pos.coords.longitude.toFixed(6)),
            accuracy_meters:
              typeof pos.coords.accuracy === "number" && Number.isFinite(pos.coords.accuracy)
                ? Number(pos.coords.accuracy.toFixed(2))
                : null,
            captured_at: new Date(pos.timestamp || Date.now()).toISOString(),
            permission_status: "GRANTED",
            capture_source: "BROWSER_GPS",
            timezone,
          });
        },
        (err) => {
          if (settled) return;
          settled = true;
          clearTimeout(safetyTimer);
          let permission_status: LocationPermissionStatus = "UNAVAILABLE";
          if (err?.code === 1) permission_status = "DENIED";
          else if (err?.code === 2) permission_status = "UNAVAILABLE";
          else if (err?.code === 3) permission_status = "TIMEOUT";
          else if (preQueryState === "denied") permission_status = "DENIED";

          resolve({
            latitude: null,
            longitude: null,
            accuracy_meters: null,
            captured_at: new Date().toISOString(),
            permission_status,
            capture_source: "NONE",
            timezone,
            error_message: err?.message || "Unable to retrieve device location.",
          });
        },
        {
          enableHighAccuracy: true,
          timeout: timeoutMs,
          maximumAge: 0,
        }
      );
    } catch (err: any) {
      if (settled) return;
      settled = true;
      clearTimeout(safetyTimer);
      resolve({
        latitude: null,
        longitude: null,
        accuracy_meters: null,
        captured_at: new Date().toISOString(),
        permission_status: "UNAVAILABLE",
        capture_source: "NONE",
        timezone,
        error_message: err?.message || "Geolocation invocation failed.",
      });
    }
  });
}

const PENDING_LOCATION_KEY = "p2p_pending_login_location";
const REPORTED_SESSIONS_KEY = "p2p_reported_login_sessions";
const inFlightLoginLocationSessions = new Set<string>();

export interface PendingLoginLocation {
  session_id: string;
  login_event_id?: string | null;
  role?: string;
  created_at: number;
}

export function queuePendingLoginLocation(entry: Omit<PendingLoginLocation, "created_at">): void {
  if (typeof window === "undefined" || !entry?.session_id) return;
  try {
    sessionStorage.setItem(
      PENDING_LOCATION_KEY,
      JSON.stringify({
        session_id: entry.session_id,
        login_event_id: entry.login_event_id || null,
        role: entry.role || "RETAILER",
        created_at: Date.now(),
      })
    );
  } catch {}
}

function resolveClientAuthToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const lsKeys = [
      "p2p_retailer_token",
      "p2p_access_token",
      "pay2pay_access_token",
      "pay2pay_auth_token",
      "access_token",
      "token",
    ];
    for (const k of lsKeys) {
      const val = localStorage.getItem(k)?.trim();
      if (val && val.length > 10) return val;
    }
    const cookies = document.cookie.split("; ");
    for (const k of lsKeys) {
      const row = cookies.find((c) => c.startsWith(`${k}=`));
      const val = row?.split("=")[1]?.trim();
      if (val && val.length > 10) return val;
    }
  } catch {}
  return null;
}

function getReportedSessionIds(): string[] {
  try {
    const raw = sessionStorage.getItem(REPORTED_SESSIONS_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function markSessionReported(sessionId: string): void {
  try {
    const list = getReportedSessionIds();
    if (!list.includes(sessionId)) {
      const updated = [...list.slice(-19), sessionId];
      sessionStorage.setItem(REPORTED_SESSIONS_KEY, JSON.stringify(updated));
    }
    sessionStorage.removeItem(PENDING_LOCATION_KEY);
  } catch {}
}

export async function flushPendingLoginLocation(explicitToken?: string): Promise<void> {
  if (typeof window === "undefined") return;

  let pending: PendingLoginLocation | null = null;
  try {
    const raw = sessionStorage.getItem(PENDING_LOCATION_KEY);
    if (!raw) return;
    pending = JSON.parse(raw);
  } catch {
    return;
  }

  if (!pending?.session_id) return;
  if (Date.now() - (pending.created_at || 0) > 10 * 60 * 1000) {
    try {
      sessionStorage.removeItem(PENDING_LOCATION_KEY);
    } catch {}
    return;
  }

  const sessionId = pending.session_id;
  if (inFlightLoginLocationSessions.has(sessionId) || getReportedSessionIds().includes(sessionId)) {
    return;
  }

  inFlightLoginLocationSessions.add(sessionId);
  try {
    const [tele, loc] = await Promise.all([
      collectSilentTelemetry({ deferNotification: false }),
      captureCurrentDeviceLocation(10000),
    ]);

    const token = explicitToken || resolveClientAuthToken();
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    const bodyPayload = JSON.stringify({
      session_id: sessionId,
      login_event_id: pending.login_event_id || null,
      fingerprint: tele.fingerprint,
      network: tele.network,
      browser: tele.browser,
      device: tele.device,
      display: tele.display,
      location: {
        latitude: loc.latitude,
        longitude: loc.longitude,
        accuracy_meters: loc.accuracy_meters,
        captured_at: loc.captured_at,
        permission_status: loc.permission_status,
        capture_source: loc.capture_source,
        timezone: loc.timezone,
        error_message: loc.error_message,
      },
    });

    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        const res = await fetch("/api/v1/auth/enterprise/telemetry", {
          method: "POST",
          credentials: "include",
          headers,
          body: bodyPayload,
        });
        if (res.ok || res.status === 401 || res.status === 403 || res.status === 404) {
          markSessionReported(sessionId);
          return;
        }
      } catch {
        // Transient network error — retry once without blocking UI
      }
      if (attempt === 1) {
        await new Promise((r) => setTimeout(r, 1200));
      }
    }
  } finally {
    inFlightLoginLocationSessions.delete(sessionId);
  }
}
