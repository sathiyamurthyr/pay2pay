export const DEFAULT_BANK_LOGO = "/bank-logos/DEFAULT.svg";

/**
 * Deterministic IFSC 4-character prefix -> local official SVG logo asset.
 * Preserves each bank's original brand colours without recolouring.
 */
export const BANK_LOGO_BY_IFSC_PREFIX: Record<string, string> = {
  HDFC: "/bank-logos/HDFC.svg",
  SBIN: "/bank-logos/SBIN.svg",
  ICIC: "/bank-logos/ICIC.svg",
  UTIB: "/bank-logos/UTIB.svg",
  KKBK: "/bank-logos/KKBK.svg",
  PUNB: "/bank-logos/PUNB.svg",
  IBKL: "/bank-logos/IBKL.svg",
  YESB: "/bank-logos/YESB.svg",
  BARB: "/bank-logos/BARB.svg",
  CNRB: "/bank-logos/CNRB.svg",
  INDB: "/bank-logos/INDB.svg",
  IDFB: "/bank-logos/IDFB.svg",
  FDRL: "/bank-logos/FDRL.svg",
  UBIN: "/bank-logos/UBIN.svg",
  BKID: "/bank-logos/BKID.svg",
  IDIB: "/bank-logos/IDIB.svg",
  AIRP: "/bank-logos/AIRP.svg",
  PYTM: "/bank-logos/PYTM.svg",
  CBIN: "/bank-logos/CBIN.svg",
  IOBA: "/bank-logos/IOBA.svg",
  UCBA: "/bank-logos/UCBA.svg",
  AUBL: "/bank-logos/AUBL.svg",
  BDBL: "/bank-logos/BDBL.svg",
  CIUB: "/bank-logos/CIUB.svg",
  CSBK: "/bank-logos/CSBK.svg",
  DCBL: "/bank-logos/DCBL.svg",
  DBSS: "/bank-logos/DBSS.svg",
  ESFB: "/bank-logos/ESFB.svg",
  FINO: "/bank-logos/FINO.svg",
  HSBC: "/bank-logos/HSBC.svg",
  JAKA: "/bank-logos/JAKA.svg",
  JIOP: "/bank-logos/JIOP.svg",
  KARB: "/bank-logos/KARB.svg",
  KVBL: "/bank-logos/KVBL.svg",
  MAHB: "/bank-logos/MAHB.svg",
  PSIB: "/bank-logos/PSIB.svg",
  RATN: "/bank-logos/RATN.svg",
  SCBL: "/bank-logos/SCBL.svg",
  SIBL: "/bank-logos/SIBL.svg",
  TMBL: "/bank-logos/TMBL.svg",
  CITI: "/bank-logos/CITI.svg",
};

const BANK_CODE_ALIASES: Record<string, string> = {
  HDFC: "HDFC",
  SBI: "SBIN",
  ICICI: "ICIC",
  AXIS: "UTIB",
  KOTAK: "KKBK",
  PNB: "PUNB",
  IDBI: "IBKL",
  YES: "YESB",
  BOB: "BARB",
  CANARA: "CNRB",
  INDUSIND: "INDB",
  IDFC: "IDFB",
  FEDERAL: "FDRL",
  UBI: "UBIN",
  BOI: "BKID",
  INDIAN: "IDIB",
  AIRTEL: "AIRP",
  PAYTM: "PYTM",
  CENTRAL: "CBIN",
  IOB: "IOBA",
  UCO: "UCBA",
  AU: "AUBL",
  BANDHAN: "BDBL",
  CUB: "CIUB",
  CSB: "CSBK",
  DCB: "DCBL",
  DBS: "DBSS",
  EQUITAS: "ESFB",
  FINO: "FINO",
  HSBC: "HSBC",
  JK: "JAKA",
  JIO: "JIOP",
  KARNATAKA: "KARB",
  KVB: "KVBL",
  BOM: "MAHB",
  PSB: "PSIB",
  RBL: "RATN",
  SCB: "SCBL",
  SIB: "SIBL",
  TMB: "TMBL",
  CITI: "CITI",
};

export interface BankLogoSource {
  ifsc_prefix?: string;
  ifsc_code?: string;
  ifsc?: string;
  bank_code?: string;
  short_name?: string;
  bank_id?: string | number;
}

export function resolveBankIfscPrefix(bank?: BankLogoSource | null): string {
  if (!bank) return "";
  const candidates = [
    bank.ifsc_prefix,
    bank.ifsc_code ? String(bank.ifsc_code).slice(0, 4) : "",
    bank.ifsc ? String(bank.ifsc).slice(0, 4) : "",
    bank.bank_code,
    bank.short_name,
    typeof bank.bank_id === "string" ? bank.bank_id : "",
  ];
  for (const raw of candidates) {
    const code = String(raw || "").trim().toUpperCase();
    if (!code) continue;
    if (BANK_LOGO_BY_IFSC_PREFIX[code]) return code;
    if (BANK_CODE_ALIASES[code]) return BANK_CODE_ALIASES[code];
    const prefix4 = code.slice(0, 4);
    if (BANK_LOGO_BY_IFSC_PREFIX[prefix4]) return prefix4;
  }
  return "";
}

export function resolveBankLogoPath(bank?: BankLogoSource | null): string {
  const prefix = resolveBankIfscPrefix(bank);
  return prefix && BANK_LOGO_BY_IFSC_PREFIX[prefix]
    ? BANK_LOGO_BY_IFSC_PREFIX[prefix]
    : DEFAULT_BANK_LOGO;
}
