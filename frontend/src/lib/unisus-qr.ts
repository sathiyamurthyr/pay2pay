export interface UnisusQrTerminal {
  qr_id: string;
  title: string;
  qr_image_base64: string;
  qr_data_url?: string;
  mime_type?: string | null;
  is_default_qr?: boolean;
  is_available?: boolean;
  status?: string;
  status_reason?: string | null;
  updated_date?: string | null;
}

const PLACEHOLDER_VALUES = new Set([
  "",
  "null",
  "none",
  "undefined",
  "n/a",
  "na",
  "qr down",
  "down",
  "unavailable",
  "disabled",
  "error",
]);

const DOWN_TITLE_REGEX = /\bqr\s*down\b|^down$|\bservice\s*down\b|\bunavailable\b|\bmaintenance\b|\bdisabled\b/i;

function detectBase64ImageMime(cleanedB64: string): string {
  if (cleanedB64.startsWith("/9j/")) return "image/jpeg";
  if (cleanedB64.startsWith("R0lGOD")) return "image/gif";
  if (cleanedB64.startsWith("UklGR")) return "image/webp";
  if (cleanedB64.startsWith("PHN2Zy") || cleanedB64.startsWith("PD94bWw")) return "image/svg+xml";
  return "image/png";
}

function isPlausibleBase64(val: string): boolean {
  const cleaned = val.replace(/\s+/g, "");
  if (cleaned.length < 4 || cleaned.length % 4 === 1) return false;
  return /^[A-Za-z0-9+/=]+$/.test(cleaned);
}

/**
 * Resolves a safe, browser-renderable <img> src from a Unisus QR terminal payload.
 * Returns "" when the terminal is marked DOWN or the payload contains no valid image.
 */
export function resolveQrImageSrc(qr?: Partial<UnisusQrTerminal> | null): string {
  if (!qr) return "";
  if (qr.is_available === false || String(qr.status || "").toUpperCase() === "DOWN") {
    return "";
  }
  if (DOWN_TITLE_REGEX.test(String(qr.title || "").trim())) {
    return "";
  }

  const candidates = [qr.qr_data_url, qr.qr_image_base64];
  for (const candidate of candidates) {
    const raw = String(candidate || "").trim();
    const lower = raw.toLowerCase();
    if (!raw || PLACEHOLDER_VALUES.has(lower)) continue;

    if (lower.startsWith("http://") || lower.startsWith("https://") || (raw.startsWith("/") && !raw.startsWith("//"))) {
      return raw;
    }

    if (lower.startsWith("data:image/")) {
      const commaIdx = raw.indexOf(",");
      if (commaIdx === -1) continue;
      const payload = raw.slice(commaIdx + 1).trim();
      if (!payload || PLACEHOLDER_VALUES.has(payload.toLowerCase())) continue;
      return raw;
    }

    if (lower.startsWith("<svg") || (lower.startsWith("<?xml") && lower.includes("<svg"))) {
      return `data:image/svg+xml;utf8,${encodeURIComponent(raw)}`;
    }

    if (isPlausibleBase64(raw)) {
      const cleaned = raw.replace(/\s+/g, "");
      const mime = detectBase64ImageMime(cleaned);
      return `data:${mime};base64,${cleaned}`;
    }
  }

  return "";
}

export function isQrTerminalDown(qr?: Partial<UnisusQrTerminal> | null, imageBroken = false): boolean {
  if (!qr) return true;
  if (imageBroken) return true;
  if (qr.is_available === false) return true;
  if (String(qr.status || "").toUpperCase() === "DOWN") return true;
  if (DOWN_TITLE_REGEX.test(String(qr.title || "").trim())) return true;
  return !resolveQrImageSrc(qr);
}
