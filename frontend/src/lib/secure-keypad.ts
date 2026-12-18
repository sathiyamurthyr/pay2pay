/**
 * Cryptographically secure Fisher-Yates shuffle for randomized PIN keypads.
 * Never uses predictable Math.random(). Uses Web Crypto CSPRNG with rejection sampling
 * to eliminate modulo bias across all 10 digits ("0"-"9").
 */

const BASE_KEYPAD_DIGITS = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"] as const;
const UINT32_RANGE = 0x100000000;

function getSecureRandomInt(maxExclusive: number, cryptoObj?: Crypto): number {
  if (!Number.isInteger(maxExclusive) || maxExclusive <= 0 || maxExclusive > 0xffffffff) {
    throw new RangeError("maxExclusive must be a positive 32-bit integer.");
  }
  const source = cryptoObj ?? globalThis.crypto;
  if (!source || typeof source.getRandomValues !== "function") {
    throw new Error("Cryptographically secure random generator (crypto.getRandomValues) is unavailable.");
  }

  const limit = Math.floor(UINT32_RANGE / maxExclusive) * maxExclusive;
  const buf = new Uint32Array(1);
  while (true) {
    source.getRandomValues(buf);
    if (buf[0] < limit) {
      return buf[0] % maxExclusive;
    }
  }
}

/**
 * Generates a freshly randomized arrangement of digits "0"-"9" using Fisher-Yates shuffle
 * backed strictly by crypto.getRandomValues. Every digit appears exactly once.
 */
export function generateRandomizedKeypadDigits(cryptoObj?: Crypto): string[] {
  const digits = [...BASE_KEYPAD_DIGITS];
  for (let i = digits.length - 1; i > 0; i--) {
    const j = getSecureRandomInt(i + 1, cryptoObj);
    const tmp = digits[i];
    digits[i] = digits[j];
    digits[j] = tmp;
  }
  return digits;
}
