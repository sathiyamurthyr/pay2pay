export type BillerLogoAssetSource =
  | "existing_bank_svg"
  | "existing_operator_svg"
  | "official_biller_website"
  | "wikimedia_commons"
  | "missing_placeholder";

export interface BillerLogoEntry {
  logoPath: string;
  brand: string;
  source: string;
  sourceType: BillerLogoAssetSource;
}

export interface BillerLogoResolution {
  billerId: string;
  billerName: string;
  logoPath: string | null;
  brand: string;
  source: string;
  sourceType: BillerLogoAssetSource;
  isVerified: boolean;
  initials: string;
}

/**
 * Verified local official logo assets mapped deterministically by provider biller_id.
 * Priority 1: Existing local bank/operator SVGs (/bank-logos/*.svg, /operator-logos/*.svg)
 * Priority 2 & 3: Verified local provider/brand assets (/biller-logos/*)
 * Unverified or unavailable logos intentionally remain absent and fall back to
 * the neutral Sathus Technology branded placeholder (never a wrong company logo).
 */
export const VERIFIED_BILLER_LOGOS_BY_ID: Record<string, BillerLogoEntry> = {
  // ELECTRICITY
  "2": { logoPath: "/biller-logos/bescom.png", brand: "BESCOM", source: "Wikimedia Commons (BESCOM Official)", sourceType: "wikimedia_commons" },
  "5": { logoPath: "/biller-logos/best.png", brand: "BEST Mumbai", source: "Official BEST Undertaking Portal", sourceType: "official_biller_website" },
  "6": { logoPath: "/biller-logos/bses.png", brand: "BSES Rajdhani Power", source: "Official BSES Delhi Portal", sourceType: "official_biller_website" },
  "7": { logoPath: "/biller-logos/bses.png", brand: "BSES Yamuna Power", source: "Official BSES Delhi Portal", sourceType: "official_biller_website" },
  "8": { logoPath: "/biller-logos/cesc.png", brand: "CESC Limited", source: "Wikimedia Commons (CESC Official)", sourceType: "wikimedia_commons" },
  "12": { logoPath: "/biller-logos/dhbvn.png", brand: "DHBVN Haryana", source: "Official DHBVN Portal", sourceType: "official_biller_website" },
  "14": { logoPath: "/biller-logos/apepdcl.png", brand: "APEPDCL Andhra Pradesh", source: "Official APEPDCL Portal", sourceType: "official_biller_website" },
  "17": { logoPath: "/biller-logos/ipcl.png", brand: "India Power (IPCL)", source: "Official India Power Portal", sourceType: "official_biller_website" },
  "18": { logoPath: "/biller-logos/ipcl.png", brand: "India Power (IPCL)", source: "Official India Power Portal", sourceType: "official_biller_website" },
  "21": { logoPath: "/biller-logos/jbvnl.png", brand: "JBVNL Jharkhand", source: "Official JBVNL Portal", sourceType: "official_biller_website" },
  "24": { logoPath: "/biller-logos/mgvcl.png", brand: "MGVCL Gujarat", source: "Official MGVCL Portal", sourceType: "official_biller_website" },
  "25": { logoPath: "/biller-logos/msedcl.png", brand: "MSEDCL Mahavitaran", source: "Official MSEDCL Portal", sourceType: "official_biller_website" },
  "26": { logoPath: "/biller-logos/mepdcl.png", brand: "MePDCL / MeECL Meghalaya", source: "Official MeECL Portal", sourceType: "official_biller_website" },
  "28": { logoPath: "/biller-logos/nbpdcl.jpg", brand: "NBPDCL North Bihar", source: "Official NBPDCL Portal", sourceType: "official_biller_website" },
  "29": { logoPath: "/biller-logos/tpnodl.png", brand: "TPNODL Northern Odisha", source: "Official TPNODL Portal", sourceType: "official_biller_website" },
  "30": { logoPath: "/biller-logos/npcl.png", brand: "Noida Power (NPCL)", source: "Official RPSG Group NPCL Asset", sourceType: "official_biller_website" },
  "31": { logoPath: "/biller-logos/pgvcl.png", brand: "PGVCL Gujarat", source: "Official PGVCL Portal", sourceType: "official_biller_website" },
  "32": { logoPath: "/biller-logos/pspcl.png", brand: "PSPCL Punjab", source: "Official PSPCL Portal", sourceType: "official_biller_website" },
  "33": { logoPath: "/biller-logos/adani-electricity.svg", brand: "Reliance Energy / Adani Electricity Mumbai", source: "Official Adani Electricity Mumbai SVG", sourceType: "official_biller_website" },
  "34": { logoPath: "/biller-logos/sbpdcl.jpg", brand: "SBPDCL South Bihar", source: "Official SBPDCL Portal", sourceType: "official_biller_website" },
  "36": { logoPath: "/biller-logos/tpsodl.png", brand: "TPSODL Southern Odisha", source: "Official TPSODL Portal", sourceType: "official_biller_website" },
  "37": { logoPath: "/biller-logos/apspdcl.png", brand: "APSPDCL Andhra Pradesh", source: "Official APSPDCL Portal", sourceType: "official_biller_website" },
  "38": { logoPath: "/biller-logos/tneb.png", brand: "TNEB / TANGEDCO", source: "Wikimedia Commons (TANGEDCO Official)", sourceType: "wikimedia_commons" },
  "39": { logoPath: "/biller-logos/tpddl.png", brand: "Tata Power - DDL", source: "Official Tata Power-DDL Portal", sourceType: "official_biller_website" },
  "40": { logoPath: "/biller-logos/tata-power.svg", brand: "Tata Power - Mumbai", source: "Wikimedia Commons (Tata Power SVG)", sourceType: "wikimedia_commons" },
  "41": { logoPath: "/biller-logos/torrent-power.svg", brand: "Torrent Power", source: "Wikimedia Commons (Torrent Group SVG)", sourceType: "wikimedia_commons" },
  "42": { logoPath: "/biller-logos/torrent-power.svg", brand: "Torrent Power", source: "Wikimedia Commons (Torrent Group SVG)", sourceType: "wikimedia_commons" },
  "43": { logoPath: "/biller-logos/torrent-power.svg", brand: "Torrent Power", source: "Wikimedia Commons (Torrent Group SVG)", sourceType: "wikimedia_commons" },
  "44": { logoPath: "/biller-logos/torrent-power.svg", brand: "Torrent Power", source: "Wikimedia Commons (Torrent Group SVG)", sourceType: "wikimedia_commons" },
  "45": { logoPath: "/biller-logos/tpadl.png", brand: "TPADL Ajmer", source: "Official TPADL Portal", sourceType: "official_biller_website" },
  "46": { logoPath: "/biller-logos/tsecl.png", brand: "TSECL Tripura", source: "Official TSECL Portal", sourceType: "official_biller_website" },
  "47": { logoPath: "/biller-logos/ugvcl.png", brand: "UGVCL Gujarat", source: "Official UGVCL Portal", sourceType: "official_biller_website" },
  "48": { logoPath: "/biller-logos/uppcl.png", brand: "UPPCL Uttar Pradesh", source: "Official UPPCL Portal", sourceType: "official_biller_website" },
  "49": { logoPath: "/biller-logos/uppcl.png", brand: "UPPCL Uttar Pradesh", source: "Official UPPCL Portal", sourceType: "official_biller_website" },
  "50": { logoPath: "/biller-logos/cescom.png", brand: "CESCOM Mysore", source: "Wikimedia Commons (CESC Mysore Official)", sourceType: "wikimedia_commons" },
  "51": { logoPath: "/biller-logos/mpmkvvcl.png", brand: "MPMKVVCL Bhopal", source: "Official MPMKVVCL Portal", sourceType: "official_biller_website" },
  "52": { logoPath: "/biller-logos/mpmkvvcl.png", brand: "MPMKVVCL Bhopal", source: "Official MPMKVVCL Portal", sourceType: "official_biller_website" },
  "53": { logoPath: "/biller-logos/mppkvvcl-jabalpur.png", brand: "MPPKVVCL Jabalpur", source: "Official MPPKVVCL Jabalpur Portal", sourceType: "official_biller_website" },
  "54": { logoPath: "/biller-logos/mppkvvcl-indore.png", brand: "MPPKVVCL Indore", source: "Official MPPKVVCL Indore Portal", sourceType: "official_biller_website" },
  "55": { logoPath: "/biller-logos/mppkvvcl-jabalpur.png", brand: "MPPKVVCL Jabalpur", source: "Official MPPKVVCL Jabalpur Portal", sourceType: "official_biller_website" },
  "58": { logoPath: "/biller-logos/best.png", brand: "B.E.S.T Mumbai", source: "Official BEST Undertaking Portal", sourceType: "official_biller_website" },
  "60": { logoPath: "/biller-logos/cescom.png", brand: "CESCOM Mysore", source: "Wikimedia Commons (CESC Mysore Official)", sourceType: "wikimedia_commons" },
  "61": { logoPath: "/biller-logos/tpcodl.png", brand: "CESU / TPCODL Odisha", source: "Official TPCODL Portal", sourceType: "official_biller_website" },
  "64": { logoPath: "/biller-logos/hpseb.png", brand: "HPSEBL Himachal Pradesh", source: "Official HPSEBL Portal", sourceType: "official_biller_website" },
  "65": { logoPath: "/biller-logos/hpseb.png", brand: "HPSEBL Himachal Pradesh", source: "Official HPSEBL Portal", sourceType: "official_biller_website" },
  "67": { logoPath: "/biller-logos/kesco.png", brand: "KESCO Kanpur", source: "Official KESCO Portal", sourceType: "official_biller_website" },
  "68": { logoPath: "/biller-logos/ksebl.png", brand: "KSEBL Kerala", source: "Official KSEBL Portal", sourceType: "official_biller_website" },
  "69": { logoPath: "/biller-logos/msedcl.png", brand: "MSEDCL Mahavitaran", source: "Official MSEDCL Portal", sourceType: "official_biller_website" },
  "71": { logoPath: "/biller-logos/ndmc.png", brand: "NDMC New Delhi", source: "Official NDMC Portal", sourceType: "official_biller_website" },
  "73": { logoPath: "/biller-logos/sikkim-power.png", brand: "Sikkim Power Department", source: "Official Sikkim Power Portal", sourceType: "official_biller_website" },
  "74": { logoPath: "/biller-logos/sikkim-power.png", brand: "Sikkim Power Department", source: "Official Sikkim Power Portal", sourceType: "official_biller_website" },
  "75": { logoPath: "/biller-logos/tpadl.png", brand: "TPADL Ajmer", source: "Official TPADL Portal", sourceType: "official_biller_website" },
  "76": { logoPath: "/biller-logos/uhbvn.png", brand: "UHBVN Haryana", source: "Official UHBVN Portal", sourceType: "official_biller_website" },
  "79": { logoPath: "/biller-logos/dhbvn.png", brand: "DHBVNL Haryana", source: "Official DHBVN Portal", sourceType: "official_biller_website" },
  "81": { logoPath: "/biller-logos/tsspdcl.ico", brand: "TSSPDCL Telangana", source: "Official TGSPDCL / TSSPDCL Portal", sourceType: "official_biller_website" },
  "82": { logoPath: "/biller-logos/tsnpdcl.png", brand: "TSNPDCL Telangana", source: "Official TGNPDCL / TSNPDCL Portal", sourceType: "official_biller_website" },
  "83": { logoPath: "/biller-logos/apcpdcl.png", brand: "APCPDCL Andhra Pradesh", source: "Official APCPDCL Portal", sourceType: "official_biller_website" },
  "84": { logoPath: "/biller-logos/upcl.png", brand: "UPCL Uttarakhand", source: "Official UPCL Portal", sourceType: "official_biller_website" },
  "85": { logoPath: "/biller-logos/tpcodl.png", brand: "TPCODL Central Odisha", source: "Official TPCODL Portal", sourceType: "official_biller_website" },
  "86": { logoPath: "/biller-logos/lakshadweep-power.png", brand: "Lakshadweep Electricity", source: "Official Lakshadweep Govt Portal", sourceType: "official_biller_website" },
  "87": { logoPath: "/biller-logos/pvvnl.png", brand: "PVVNL Pashchimanchal", source: "Official PVVNL Portal", sourceType: "official_biller_website" },
  "89": { logoPath: "/biller-logos/dvvnl.png", brand: "DVVNL Dakshinanchal", source: "Official DVVNL Portal", sourceType: "official_biller_website" },
  "90": { logoPath: "/biller-logos/mvvnl.png", brand: "MVVNL Madhyanchal", source: "Official MVVNL Portal", sourceType: "official_biller_website" },
  "91": { logoPath: "/biller-logos/chandigarh-power.png", brand: "Electricity Dept Chandigarh", source: "Official Chandigarh Administration Portal", sourceType: "official_biller_website" },
  "92": { logoPath: "/biller-logos/puducherry-power.png", brand: "Electricity Dept Puducherry", source: "Official Puducherry Electricity Portal", sourceType: "official_biller_website" },
  "145": { logoPath: "/biller-logos/adani-power.svg", brand: "Adani Power", source: "Wikimedia Commons (Adani Official SVG)", sourceType: "wikimedia_commons" },
  "146": { logoPath: "/biller-logos/arunachal-power.png", brand: "Arunachal Pradesh Power Dept", source: "Official Arunachal Power Portal", sourceType: "official_biller_website" },
  "147": { logoPath: "/biller-logos/gift-power.png", brand: "GIFT Power Company", source: "Official GIFT City Portal", sourceType: "official_biller_website" },
  "148": { logoPath: "/biller-logos/ipcl.png", brand: "India Power Corporation (IPCL)", source: "Official India Power Portal", sourceType: "official_biller_website" },
  "151": { logoPath: "/biller-logos/kdhp.jpg", brand: "Kanan Devan Hills Plantations", source: "Official KDHP Portal", sourceType: "official_biller_website" },
  "152": { logoPath: "/biller-logos/tced.jpg", brand: "Thrissur Corp Electricity Dept", source: "Official TCED Portal", sourceType: "official_biller_website" },
  "153": { logoPath: "/biller-logos/tata-power.svg", brand: "TP Renewables Microgrid", source: "Wikimedia Commons (Tata Power SVG)", sourceType: "wikimedia_commons" },
  "154": { logoPath: "/biller-logos/tpwodl.png", brand: "TPWODL Western Odisha", source: "Official TPWODL Portal", sourceType: "official_biller_website" },
  "155": { logoPath: "/biller-logos/torrent-power.svg", brand: "Torrent Power", source: "Wikimedia Commons (Torrent Group SVG)", sourceType: "wikimedia_commons" },
  "229": { logoPath: "/biller-logos/uppcl.png", brand: "UPPCL Smart Meter", source: "Official UPPCL Portal", sourceType: "official_biller_website" },

  // GAS
  "101": { logoPath: "/biller-logos/adani-gas.svg", brand: "Adani Total Gas", source: "Official Adani Total Gas SVG", sourceType: "official_biller_website" },
  "102": { logoPath: "/biller-logos/avantika-gas.png", brand: "Avantika Gas", source: "Official Avantika Gas Portal", sourceType: "official_biller_website" },
  "103": { logoPath: "/biller-logos/cugl.png", brand: "Central UP Gas (CUGL)", source: "Official CUGL Portal", sourceType: "official_biller_website" },
  "104": { logoPath: "/biller-logos/charotar-gas.png", brand: "Charotar Gas", source: "Official Charotar Gas Portal", sourceType: "official_biller_website" },
  "105": { logoPath: "/biller-logos/gujarat-gas.png", brand: "Gujarat Gas", source: "Wikimedia Commons (Gujarat Gas Official)", sourceType: "wikimedia_commons" },
  "106": { logoPath: "/biller-logos/haryana-city-gas.png", brand: "Haryana City Gas", source: "Official HCG Portal", sourceType: "official_biller_website" },
  "107": { logoPath: "/biller-logos/indianoil.svg", brand: "Indian Oil Gas", source: "Wikimedia Commons (Indian Oil Official SVG)", sourceType: "wikimedia_commons" },
  "108": { logoPath: "/biller-logos/igl.png", brand: "Indraprastha Gas (IGL)", source: "Wikimedia Commons (IGL Official)", sourceType: "wikimedia_commons" },
  "109": { logoPath: "/biller-logos/mgl.png", brand: "Mahanagar Gas (MGL)", source: "Official Mahanagar Gas Portal", sourceType: "official_biller_website" },
  "110": { logoPath: "/biller-logos/mngl.png", brand: "Maharashtra Natural Gas (MNGL)", source: "Official MNGL Portal", sourceType: "official_biller_website" },
  "111": { logoPath: "/biller-logos/sabarmati-gas.png", brand: "Sabarmati Gas", source: "Official Sabarmati Gas Portal", sourceType: "official_biller_website" },
  "115": { logoPath: "/biller-logos/vadodara-gas.svg", brand: "Vadodara Gas", source: "Official Vadodara Gas SVG", sourceType: "official_biller_website" },
  "227": { logoPath: "/biller-logos/gail-gas.png", brand: "GAIL Gas Limited", source: "Official GAIL Gas Portal", sourceType: "official_biller_website" },
  "228": { logoPath: "/biller-logos/gail-india.svg", brand: "GAIL India", source: "Wikimedia Commons (GAIL Official SVG)", sourceType: "wikimedia_commons" },

  // LPG
  "116": { logoPath: "/biller-logos/hpgas.svg", brand: "HPgas (HPCL)", source: "Wikimedia Commons (HPCL Official SVG)", sourceType: "wikimedia_commons" },
  "117": { logoPath: "/biller-logos/indianoil.svg", brand: "Indane Gas (IndianOil)", source: "Wikimedia Commons (Indian Oil Official SVG)", sourceType: "wikimedia_commons" },
  "118": { logoPath: "/biller-logos/bharatgas.svg", brand: "Bharatgas (BPCL)", source: "Wikimedia Commons (Bharat Petroleum Official SVG)", sourceType: "wikimedia_commons" },

  // LIFE INSURANCE
  "119": { logoPath: "/biller-logos/lic.png", brand: "LIC of India", source: "Official LIC India Portal", sourceType: "official_biller_website" },
  "120": { logoPath: "/biller-logos/aditya-birla-sun-life.webp", brand: "Aditya Birla Sun Life", source: "Official Aditya Birla Sun Life Portal", sourceType: "official_biller_website" },
  "121": { logoPath: "/biller-logos/aviva-life.png", brand: "Aviva Life India", source: "Official Aviva India Portal", sourceType: "official_biller_website" },
  "122": { logoPath: "/biller-logos/bajaj-allianz-life.svg", brand: "Bajaj Allianz Life", source: "Wikimedia Commons (Bajaj Allianz SVG)", sourceType: "wikimedia_commons" },
  "123": { logoPath: "/biller-logos/bharti-axa-life.svg", brand: "Bharti AXA Life", source: "Official Bharti AXA Life SVG", sourceType: "official_biller_website" },
  "124": { logoPath: "/biller-logos/canara-hsbc-life.svg", brand: "Canara HSBC Life", source: "Official Canara HSBC Life SVG", sourceType: "official_biller_website" },
  "125": { logoPath: "/biller-logos/edelweiss-life.webp", brand: "Edelweiss Life", source: "Official Edelweiss Life Portal", sourceType: "official_biller_website" },
  "126": { logoPath: "/biller-logos/exide-life.png", brand: "Exide Life", source: "Wikimedia Commons (Exide Life Official)", sourceType: "wikimedia_commons" },
  "128": { logoPath: "/biller-logos/hdfc-life.png", brand: "HDFC Life", source: "Official HDFC Life Portal", sourceType: "official_biller_website" },
  "130": { logoPath: "/biller-logos/ageas-federal-life.svg", brand: "IDBI Federal / Ageas Federal Life", source: "Official Ageas Federal Life SVG", sourceType: "official_biller_website" },
  "131": { logoPath: "/biller-logos/indiafirst-life.webp", brand: "IndiaFirst Life", source: "Official IndiaFirst Life Portal", sourceType: "official_biller_website" },
  "132": { logoPath: "/biller-logos/max-life.svg", brand: "Max Life / Axis Max Life", source: "Official Axis Max Life SVG", sourceType: "official_biller_website" },
  "133": { logoPath: "/biller-logos/pnb-metlife.svg", brand: "PNB MetLife", source: "Official PNB MetLife SVG", sourceType: "official_biller_website" },
  "134": { logoPath: "/biller-logos/pramerica-life.svg", brand: "Pramerica Life", source: "Official Pramerica Life SVG", sourceType: "official_biller_website" },
  "135": { logoPath: "/biller-logos/reliance-nippon-life.png", brand: "Reliance Nippon Life", source: "Wikimedia Commons (Reliance Nippon Official)", sourceType: "wikimedia_commons" },
  "136": { logoPath: "/biller-logos/sbi-life.svg", brand: "SBI Life", source: "Wikimedia Commons (SBI Life Official SVG)", sourceType: "wikimedia_commons" },
  "137": { logoPath: "/biller-logos/shriram-life.svg", brand: "Shriram Life", source: "Official Shriram Life SVG", sourceType: "official_biller_website" },
  "139": { logoPath: "/biller-logos/tata-aia-life.svg", brand: "Tata AIA Life", source: "Official Tata AIA Life SVG", sourceType: "official_biller_website" },
  "140": { logoPath: "/biller-logos/lic.png", brand: "LIC of India", source: "Official LIC India Portal", sourceType: "official_biller_website" },

  // POSTPAID MOBILE
  "157": { logoPath: "/operator-logos/airtel.svg", brand: "Airtel Postpaid", source: "Existing verified local operator SVG", sourceType: "existing_operator_svg" },
  "158": { logoPath: "/operator-logos/bsnl.svg", brand: "BSNL Postpaid", source: "Existing verified local operator SVG", sourceType: "existing_operator_svg" },
  "159": { logoPath: "/operator-logos/jio.svg", brand: "Jio Postpaid", source: "Existing verified local operator SVG", sourceType: "existing_operator_svg" },
  "160": { logoPath: "/operator-logos/vi.svg", brand: "Vodafone Idea (Vi)", source: "Existing verified local operator SVG", sourceType: "existing_operator_svg" },

  // DTH RECHARGE
  "186": { logoPath: "/biller-logos/dishtv.svg", brand: "Dish TV", source: "Wikimedia Commons (DishTV Official SVG)", sourceType: "wikimedia_commons" },
  "187": { logoPath: "/biller-logos/tataplay.svg", brand: "Tata Play", source: "Wikimedia Commons (Tata Play Official SVG)", sourceType: "wikimedia_commons" },
  "188": { logoPath: "/biller-logos/d2h.png", brand: "Videocon D2H", source: "Official d2h Portal", sourceType: "official_biller_website" },
  "189": { logoPath: "/biller-logos/sundirect.png", brand: "Sun Direct", source: "Official Sun Direct Portal", sourceType: "official_biller_website" },
  "190": { logoPath: "/biller-logos/airtel-digital-tv.png", brand: "Airtel Digital TV", source: "Wikimedia Commons (Airtel Digital TV Official)", sourceType: "wikimedia_commons" },

  // FASTAG
  "195": { logoPath: "/biller-logos/ihmcl-fastag.jpg", brand: "IHMCL FASTag", source: "Official IHMCL Portal", sourceType: "official_biller_website" },
  "196": { logoPath: "/bank-logos/INDB.svg", brand: "IndusInd Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "197": { logoPath: "/bank-logos/BARB.svg", brand: "Bank of Baroda", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "198": { logoPath: "/bank-logos/ICIC.svg", brand: "ICICI Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "199": { logoPath: "/bank-logos/HDFC.svg", brand: "HDFC Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "200": { logoPath: "/bank-logos/AIRP.svg", brand: "Airtel Payments Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "201": { logoPath: "/bank-logos/IDFB.svg", brand: "IDFC FIRST Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "202": { logoPath: "/bank-logos/UTIB.svg", brand: "Axis Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "203": { logoPath: "/bank-logos/KKBK.svg", brand: "Kotak Mahindra Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "204": { logoPath: "/bank-logos/ESFB.svg", brand: "Equitas Small Finance Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "205": { logoPath: "/biller-logos/paul-merchants.jpg", brand: "Paul Merchants", source: "Official Paul Merchants Portal", sourceType: "official_biller_website" },
  "206": { logoPath: "/bank-logos/JAKA.svg", brand: "Jammu & Kashmir Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "207": { logoPath: "/bank-logos/FDRL.svg", brand: "Federal Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "208": { logoPath: "/bank-logos/IBKL.svg", brand: "IDBI Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "209": { logoPath: "/bank-logos/UCBA.svg", brand: "UCO Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "211": { logoPath: "/bank-logos/IOBA.svg", brand: "Indian Overseas Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "212": { logoPath: "/bank-logos/SBIN.svg", brand: "State Bank of India", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "213": { logoPath: "/biller-logos/transcorp.png", brand: "Transcorp International", source: "Official Transcorp Portal", sourceType: "official_biller_website" },
  "214": { logoPath: "/bank-logos/KARB.svg", brand: "Karnataka Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "215": { logoPath: "/bank-logos/MAHB.svg", brand: "Bank of Maharashtra", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "216": { logoPath: "/bank-logos/SIBL.svg", brand: "South Indian Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "217": { logoPath: "/biller-logos/saraswat-bank.png", brand: "Saraswat Bank", source: "Official Saraswat Bank Portal", sourceType: "official_biller_website" },
  "218": { logoPath: "/bank-logos/IDIB.svg", brand: "Indian Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "220": { logoPath: "/bank-logos/UBIN.svg", brand: "Union Bank of India", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "221": { logoPath: "/bank-logos/CNRB.svg", brand: "Canara Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "222": { logoPath: "/bank-logos/AUBL.svg", brand: "AU Small Finance Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "223": { logoPath: "/bank-logos/BDBL.svg", brand: "Bandhan Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
  "224": { logoPath: "/biller-logos/bajaj-finance.svg", brand: "Bajaj Finance / Bajaj Finserv", source: "Wikimedia Commons (Bajaj Finserv Official SVG)", sourceType: "wikimedia_commons" },
  "225": { logoPath: "/bank-logos/YESB.svg", brand: "Yes Bank", source: "Existing verified local bank SVG", sourceType: "existing_bank_svg" },
};

/**
 * Internal audit registry for billers whose standalone official brand logo asset
 * could not be verified or retrieved cleanly (e.g., unreachable portal, no public emblem,
 * or shared state-govt emblem removed to avoid wrong duplication).
 * These display the neutral Sathus Technology branded placeholder with the biller name.
 */
export const MISSING_BILLER_LOGO_REASONS: Record<string, string> = {
  "1": "APDCL portal unreachable for verified asset extraction",
  "3": "Only low-res generic portal icon found",
  "4": "BkESL domain DNS unresolved",
  "9": "CSPDCL portal provides no standalone logo asset",
  "10": "Daman & Diu portal DNS unresolved",
  "11": "DGVCL homepage had campaign banner only (no clean emblem)",
  "13": "DNHPDCL domain DNS unresolved",
  "15": "Shared Karnataka Govt emblem excluded to avoid brand duplication",
  "16": "Shared Karnataka Govt emblem excluded to avoid brand duplication",
  "19": "JUSCO / Tata Steel UISL portal DNS unresolved",
  "20": "Rajasthan Energy portal shared state icon only",
  "22": "Rajasthan Energy portal shared state icon only",
  "23": "KEDL domain DNS unresolved",
  "27": "Muzaffarpur Vidyut Vitran standalone logo unavailable",
  "35": "SNDL Nagpur ceased operations; no active brand asset",
  "56": "APDCL portal unreachable for verified asset extraction",
  "57": "Only low-res generic portal icon found",
  "59": "BkESL domain DNS unresolved",
  "62": "Nagaland Power portal returned HTTP 500 on logo asset",
  "63": "Only generic test favicon found on portal",
  "66": "KEDL domain DNS unresolved",
  "70": "Shared Karnataka Govt emblem excluded to avoid brand duplication",
  "72": "Mizoram Power portal contained event banner only",
  "77": "WBSEDCL portal returned 16px degraded favicon only",
  "78": "WBSEDCL portal returned 16px degraded favicon only",
  "80": "Rajasthan Energy portal shared state icon only",
  "88": "PuVVNL portal returned no logo image",
  "93": "Shared Karnataka Govt emblem excluded to avoid brand duplication",
  "94": "JKPDD portal timed out",
  "112": "Siti Energy portal blocked access (HTTP 403)",
  "113": "Tripura Natural Gas portal DNS unresolved",
  "114": "Unique Central Piped Gas portal unreachable",
  "127": "Future Generali / Generali Central blocked logo asset extraction",
  "129": "ICICI Prudential portal blocked asset extraction (avoided wrong bank logo)",
  "138": "Star Union Dai-ichi website yielded no clean standalone emblem",
  "161": "Wiwanet Solution domain unreachable",
  "210": "Transaction Analyst domain DNS unresolved",
  "219": "LivQuik Technology distributes no public logo asset",
};

const STOP_WORDS = new Set([
  "of",
  "and",
  "the",
  "ltd",
  "limited",
  "pvt",
  "private",
  "co",
  "corp",
  "corporation",
  "company",
  "india",
  "department",
  "dept",
  "power",
  "electricity",
  "distribution",
  "supply",
  "company",
  "board",
  "nigam",
  "vidyut",
  "vitaran",
  "vitran",
  "life",
  "insurance",
  "fastag",
  "postpaid",
  "recharge",
  "gas",
  "old",
  "rural",
  "urban",
  "non",
  "rapdr",
]);

/**
 * Generates clean 2-3 character initials for neutral branded placeholders,
 * preferring parenthesized abbreviations (e.g., "(APDCL)", "(JVVNL)") when present.
 */
export function computeBillerInitials(billerName?: string | null): string {
  const name = String(billerName || "").trim();
  if (!name) return "UB";

  const parenMatch = name.match(/\(([A-Za-z0-9]{2,6})\)/);
  if (parenMatch?.[1]) {
    return parenMatch[1].slice(0, 3).toUpperCase();
  }

  const words = name
    .replace(/[^A-Za-z0-9\s]/g, " ")
    .split(/\s+/)
    .filter(Boolean);

  if (words.length === 0) return "UB";

  if (words[0].length <= 4 && words[0] === words[0].toUpperCase() && /[A-Z]/.test(words[0])) {
    return words[0].slice(0, 3).toUpperCase();
  }

  const meaningful = words.filter((w) => !STOP_WORDS.has(w.toLowerCase()));
  const sourceWords = meaningful.length >= 2 ? meaningful : words;

  if (sourceWords.length === 1) {
    return sourceWords[0].slice(0, 2).toUpperCase();
  }
  return sourceWords
    .slice(0, 3)
    .map((w) => w[0].toUpperCase())
    .join("");
}

/**
 * Resolves normalized fallback mapping by biller name for legacy/report records
 * that might lack a populated biller_id. Never matches across unrelated brands.
 */
const NORMALIZED_NAME_TO_ID: Array<[RegExp, string]> = [
  [/life insurance corporation|lic premium/i, "119"],
  [/aditya birla sun life/i, "120"],
  [/aviva life/i, "121"],
  [/bajaj allianz/i, "122"],
  [/bharti axa/i, "123"],
  [/canara hsbc/i, "124"],
  [/edelweiss/i, "125"],
  [/exide life/i, "126"],
  [/hdfc life/i, "128"],
  [/idbi federal|ageas federal/i, "130"],
  [/indiafirst life/i, "131"],
  [/max life/i, "132"],
  [/pnb metlife/i, "133"],
  [/pramerica life/i, "134"],
  [/reliance nippon/i, "135"],
  [/sbi life/i, "136"],
  [/shriram life/i, "137"],
  [/tata aia/i, "139"],
  [/airtel postpaid/i, "157"],
  [/bsnl postpaid/i, "158"],
  [/jio postpaid/i, "159"],
  [/vodafone idea|vi postpaid/i, "160"],
  [/dish tv/i, "186"],
  [/tata play|tata sky/i, "187"],
  [/videocon d2h|\bd2h\b/i, "188"],
  [/sun direct/i, "189"],
  [/airtel digital tv/i, "190"],
  [/\bhpgas\b|\bhp gas\b/i, "116"],
  [/\bindane/i, "117"],
  [/\bbharatgas\b|\bbharat gas\b/i, "118"],
  [/adani gas|adani total/i, "101"],
  [/avantika gas/i, "102"],
  [/central up gas|\bcugl\b/i, "103"],
  [/charotar gas/i, "104"],
  [/gujarat gas/i, "105"],
  [/haryana city gas/i, "106"],
  [/indian oil gas/i, "107"],
  [/indraprastha gas|\bigl\b/i, "108"],
  [/mahanagar gas|\bmgl\b/i, "109"],
  [/maharashtra natural gas|\bmngl\b/i, "110"],
  [/sabarmati gas/i, "111"],
  [/vadodara gas/i, "115"],
  [/gail gas/i, "227"],
  [/gail india/i, "228"],
  [/ihmcl/i, "195"],
  [/indusind bank fastag/i, "196"],
  [/bank of baroda fastag/i, "197"],
  [/icici bank fastag/i, "198"],
  [/hdfc bank fastag/i, "199"],
  [/airtel payments bank.*fastag/i, "200"],
  [/idfc first.*fastag/i, "201"],
  [/axis bank fastag/i, "202"],
  [/kotak.*fastag/i, "203"],
  [/equitas fastag/i, "204"],
  [/paul merchants/i, "205"],
  [/jammu and kashmir bank fastag/i, "206"],
  [/federal bank.*fastag/i, "207"],
  [/idbi bank fastag/i, "208"],
  [/uco bank fastag/i, "209"],
  [/iob fastag/i, "211"],
  [/state bank of india fastag/i, "212"],
  [/transcorp/i, "213"],
  [/karnataka bank fastag/i, "214"],
  [/bank of maharashtra fastag/i, "215"],
  [/south indian bank fastag/i, "216"],
  [/saraswat bank/i, "217"],
  [/indian bank fastag/i, "218"],
  [/union bank of india fastag/i, "220"],
  [/canara bank fastag/i, "221"],
  [/au bank fastag/i, "222"],
  [/bandhan bank fastag/i, "223"],
  [/bajaj finance.*fastag/i, "224"],
  [/yes bank fastag/i, "225"],
  [/\bbescom\b|bangalore electricity/i, "2"],
  [/brihanmumbai|b\.e\.s\.t/i, "5"],
  [/bses rajdhani/i, "6"],
  [/bses yamuna/i, "7"],
  [/calcutta electric|\bcesc\b/i, "8"],
  [/dakshin haryana|\bdhbvn/i, "12"],
  [/eastern power|\bapepdcl\b/i, "14"],
  [/india power|\bipcl\b/i, "148"],
  [/jharkhand bijli|\bjbvnl\b/i, "21"],
  [/madhya gujarat|\bmgvcl\b/i, "24"],
  [/maharashtra state electricity|\bmsedcl\b/i, "25"],
  [/meghalaya power|\bmepdcl\b/i, "26"],
  [/north bihar|\bnbpdcl\b/i, "28"],
  [/tp northern odisha|\btpnodl\b/i, "29"],
  [/noida power|\bnpcl\b/i, "30"],
  [/paschim gujarat|\bpgvcl\b/i, "31"],
  [/punjab state power|\bpspcl\b/i, "32"],
  [/reliance energy.*mumbai/i, "33"],
  [/south bihar|\bsbpdcl\b/i, "34"],
  [/tp southern odisha|\btpsodl\b/i, "36"],
  [/southern power.*andhra|\bapspdcl\b/i, "37"],
  [/tamil nadu electricity|\btneb\b|tangedco/i, "38"],
  [/tata power.*delhi|\btpddl\b/i, "39"],
  [/tata power.*mumbai/i, "40"],
  [/tp renewables/i, "153"],
  [/torrent power|torrent \(shil/i, "41"],
  [/tp ajmer|\btpadl\b/i, "45"],
  [/tripura electricity|\btsecl\b/i, "46"],
  [/uttar gujarat|\bugvcl\b/i, "47"],
  [/uttar pradesh power|\buppcl\b/i, "48"],
  [/chamundeshwari|\bcescom\b/i, "50"],
  [/madhya kshetra vidyut/i, "51"],
  [/poorv kshetra vidyut/i, "53"],
  [/paschim kshetra vidyut/i, "54"],
  [/cesu, odisha|tp central odisha/i, "85"],
  [/himachal pradesh state electricity|\bhpseb\b/i, "65"],
  [/kanpur electricity|\bkesco\b/i, "67"],
  [/kerala state electricity|\bksebl\b/i, "68"],
  [/new delhi municipal council|\bndmc\b/i, "71"],
  [/sikkim power/i, "73"],
  [/uttar haryana|\buhbvn\b/i, "76"],
  [/telangana southern power/i, "81"],
  [/telangana northern power/i, "82"],
  [/central power.*andhra|\bapcpdcl\b/i, "83"],
  [/uttarakhand power|\bupcl\b/i, "84"],
  [/lakshadweep electricity/i, "86"],
  [/paschimanchal vidyut/i, "87"],
  [/dakshinanchal vidyut/i, "89"],
  [/madhyanchal vidyut/i, "90"],
  [/electricity department chandigarh/i, "91"],
  [/puducherry electricity/i, "92"],
  [/adani power/i, "145"],
  [/arunachal pradesh/i, "146"],
  [/gift power/i, "147"],
  [/kanan devan|\bkdhp\b/i, "151"],
  [/thrissur corporation|\btced\b/i, "152"],
  [/tp western odisha|\btpwodl\b/i, "154"],
];

export function resolveUtilityBillerLogo(input: {
  biller_id?: string | number | null;
  biller_name?: string | null;
}): BillerLogoResolution {
  const billerId = String(input.biller_id ?? "").trim();
  const billerName = String(input.biller_name ?? "").trim();

  let entry = billerId ? VERIFIED_BILLER_LOGOS_BY_ID[billerId] : undefined;

  if (!entry && billerName && !(billerId && MISSING_BILLER_LOGO_REASONS[billerId])) {
    for (const [pattern, mappedId] of NORMALIZED_NAME_TO_ID) {
      if (pattern.test(billerName)) {
        entry = VERIFIED_BILLER_LOGOS_BY_ID[mappedId];
        break;
      }
    }
  }

  if (entry) {
    return {
      billerId,
      billerName,
      logoPath: entry.logoPath,
      brand: entry.brand,
      source: entry.source,
      sourceType: entry.sourceType,
      isVerified: true,
      initials: computeBillerInitials(billerName || entry.brand),
    };
  }

  return {
    billerId,
    billerName,
    logoPath: null,
    brand: billerName || "Utility Biller",
    source: MISSING_BILLER_LOGO_REASONS[billerId] || "Official logo unavailable; neutral placeholder",
    sourceType: "missing_placeholder",
    isVerified: false,
    initials: computeBillerInitials(billerName),
  };
}
