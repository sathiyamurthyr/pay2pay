const ONES = [
  "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
  "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
  "Seventeen", "Eighteen", "Nineteen",
];
const TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];

function twoDigits(n: number): string {
  if (n < 20) return ONES[n] || "";
  return `${TENS[Math.floor(n / 10)]} ${ONES[n % 10]}`.trim();
}

function threeDigits(n: number): string {
  if (n < 100) return twoDigits(n);
  const rem = n % 100;
  const prefix = `${ONES[Math.floor(n / 100)]} Hundred`;
  return rem ? `${prefix} ${twoDigits(rem)}`.trim() : prefix;
}

function intToWords(n: number): string {
  if (n < 100) return twoDigits(n);
  if (n < 1000) return threeDigits(n);
  const parts: string[] = [];
  if (n >= 100_000) {
    parts.push(`${twoDigits(Math.floor(n / 100_000))} Lakh`);
    n %= 100_000;
  }
  if (n >= 1000) {
    parts.push(`${twoDigits(Math.floor(n / 1000))} Thousand`);
    n %= 1000;
  }
  if (n > 0) parts.push(threeDigits(n));
  return parts.filter(Boolean).join(" ").trim();
}

export function amountToIndianWords(amount: number | string): string {
  const num = Number(amount);
  if (!Number.isFinite(num) || num <= 0) return "Rupees Zero Only";
  const rounded = Math.round(num * 100) / 100;
  let rupees = Math.floor(rounded);
  const paise = Math.round((rounded - rupees) * 100);

  const parts: string[] = [];
  if (rupees >= 10_000_000) {
    parts.push(`${intToWords(Math.floor(rupees / 10_000_000))} Crore`);
    rupees %= 10_000_000;
  }
  if (rupees >= 100_000) {
    parts.push(`${twoDigits(Math.floor(rupees / 100_000))} Lakh`);
    rupees %= 100_000;
  }
  if (rupees >= 1000) {
    parts.push(`${twoDigits(Math.floor(rupees / 1000))} Thousand`);
    rupees %= 1000;
  }
  if (rupees > 0) parts.push(threeDigits(rupees));

  const rupeeStr = parts.filter(Boolean).join(" ").trim() || "Zero";
  if (paise > 0) {
    return `Rupees ${rupeeStr} and ${twoDigits(paise)} Paise Only`;
  }
  return `Rupees ${rupeeStr} Only`;
}
