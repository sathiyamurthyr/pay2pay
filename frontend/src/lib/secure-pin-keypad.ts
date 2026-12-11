/**
 * Cryptographically secure utilities for PIN keypad randomization,
 * idempotency key generation, account masking, and INR formatting.
 *
 * Uses Web Crypto CSPRNG exclusively (never Math.random()).
 */

function nextSecureUint32(): number {
  const cryptoObj = globalThis.crypto;
  if (!cryptoObj || typeof cryptoObj.getRandomValues !== "function") {
    throw new Error("Cryptographically secure random generator (Web Crypto) is unavailable.");
  }
  const buf = new Uint32Array(1);
  cryptoObj.getRandomValues(buf);
  return buf[0];
}

/**
 * Generates an unbiased random integer in [0, upperExclusive) using rejection sampling.
 */
function nextSecureIndex(upperExclusive: number): number {
  if (upperExclusive <= 1) return 0;
  const maxUnbiased = Math.floor(0x100000000 / upperExclusive) * upperExclusive;
  let value = nextSecureUint32();
  while (value >= maxUnbiased) {
    value = nextSecureUint32();
  }
  return value % upperExclusive;
}

/**
 * Shuffles digits "0"-"9" using Fisher-Yates backed by crypto.getRandomValues.
 * Guarantees each digit appears exactly once.
 */
export function shufflePinDigitsSecure(): string[] {
  const digits = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"];
  for (let i = digits.length - 1; i > 0; i--) {
    const j = nextSecureIndex(i + 1);
    const tmp = digits[i];
    digits[i] = digits[j];
    digits[j] = tmp;
  }
  return digits;
}

/**
 * Generates a unique idempotency key per authorization attempt without Math.random().
 */
export function generateIdempotencyKey(prefix = "N4Y-AUTH"): string {
  const cryptoObj = globalThis.crypto;
  if (cryptoObj && typeof cryptoObj.randomUUID === "function") {
    return `${prefix}-${cryptoObj.randomUUID()}`;
  }
  if (cryptoObj && typeof cryptoObj.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    cryptoObj.getRandomValues(bytes);
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    return `${prefix}-${hex}`;
  }
  return `${prefix}-${Date.now()}`;
}

/**
 * Returns strictly masked account number (only last 4 digits exposed).
 */
export function maskBeneficiaryAccount(
  accountNumber?: string | null,
  maskedAccountNumber?: string | null
): string {
  const source = String(maskedAccountNumber || accountNumber || "").replace(/\s+/g, "");
  if (!source) return "XXXX-XXXX-XXXX";
  const last4 = source.slice(-4);
  return `XXXX-XXXX-${last4}`;
}

/**
 * Formats an amount in INR with exactly two decimal places (e.g., ₹5,000.00).
 */
export function formatInr(value: number | string | null | undefined): string {
  const num = Number(value ?? 0);
  const safeNum = Number.isFinite(num) ? num : 0;
  return `₹${safeNum.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}
