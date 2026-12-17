"use client";

import React, { useState, useEffect, useRef, useCallback, useMemo } from "react";
import { useRouter } from "next/navigation";
import {
  Dialog,
  DialogContent,
  TextField,
  InputAdornment,
  Box,
  Typography,
  Stack,
  Chip,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Divider,
} from "@mui/material";
import SearchIcon from "@mui/icons-material/Search";
import CloseIcon from "@mui/icons-material/Close";
import DashboardIcon from "@mui/icons-material/Dashboard";
import SendIcon from "@mui/icons-material/Send";
import PersonIcon from "@mui/icons-material/Person";
import ContactsIcon from "@mui/icons-material/Contacts";
import AccountBalanceWalletIcon from "@mui/icons-material/AccountBalanceWallet";
import CloudUploadIcon from "@mui/icons-material/CloudUpload";
import FingerprintIcon from "@mui/icons-material/Fingerprint";
import QrCodeIcon from "@mui/icons-material/QrCode";
import ReceiptLongIcon from "@mui/icons-material/ReceiptLong";
import ReceiptIcon from "@mui/icons-material/Receipt";
import CreditCardIcon from "@mui/icons-material/CreditCard";
import PhoneAndroidIcon from "@mui/icons-material/PhoneAndroid";
import AddCardIcon from "@mui/icons-material/AddCard";
import AssessmentIcon from "@mui/icons-material/Assessment";
import PointOfSaleIcon from "@mui/icons-material/PointOfSale";
import ShieldIcon from "@mui/icons-material/Shield";
import NotificationsActiveIcon from "@mui/icons-material/NotificationsActive";
import DescriptionIcon from "@mui/icons-material/Description";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";

export interface UniversalSearchItem {
  label: string;
  category: string;
  path: string;
  icon?: React.ElementType;
  keywords?: string[];
  badge?: string;
}

const DEFAULT_SEARCH_ITEMS: UniversalSearchItem[] = [
  {
    label: "Dashboard",
    category: "MAIN",
    path: "/retailer/dashboard",
    icon: DashboardIcon,
    keywords: ["home", "overview", "retailer dashboard"],
  },
  {
    label: "DMT (Money Transfer)",
    category: "PAYMENTS",
    path: "/retailer/dmt",
    icon: SendIcon,
    keywords: ["dmt", "money transfer", "payout", "remittance"],
  },
  {
    label: "Card to Cash",
    category: "PAYMENTS",
    path: "/retailer/card-to-cash",
    icon: CreditCardIcon,
    keywords: ["pos", "card to cash", "swipe"],
  },
  {
    label: "Credit Card Management",
    category: "PAYMENTS",
    path: "/retailer/cards",
    icon: CreditCardIcon,
    keywords: ["cards", "credit card"],
  },
  {
    label: "AEPS Cash Out",
    category: "PAYMENTS",
    path: "/retailer/aeps",
    icon: FingerprintIcon,
    keywords: ["aeps", "aadhaar", "biometric", "cash withdrawal"],
  },
  {
    label: "UPI Services",
    category: "PAYMENTS",
    path: "/retailer/upi",
    icon: QrCodeIcon,
    keywords: ["upi", "vpa", "qr"],
  },
  {
    label: "BBPS & Utility Bill Payments",
    category: "PAYMENTS",
    path: "/retailer/bbps",
    icon: ReceiptIcon,
    keywords: ["bbps", "utility", "bill pay", "electricity", "water", "gas", "fastag", "insurance", "lpg"],
  },
  {
    label: "PayIn (Add Money)",
    category: "PAYMENTS",
    path: "/retailer/payin",
    icon: AddCardIcon,
    keywords: ["payin", "add money", "collection", "payment gateway"],
  },
  {
    label: "Mobile & DTH Recharge",
    category: "PAYMENTS",
    path: "/retailer/recharge",
    icon: PhoneAndroidIcon,
    keywords: ["recharge", "mobile", "prepaid", "postpaid", "dth"],
  },
  {
    label: "Wallet & Balances",
    category: "WALLET",
    path: "/retailer/wallet",
    icon: AccountBalanceWalletIcon,
    keywords: ["wallet", "balance", "funds"],
  },
  {
    label: "Wallet Top-up",
    category: "WALLET",
    path: "/retailer/wallet-topup",
    icon: AddCardIcon,
    keywords: ["topup", "wallet topup", "load wallet"],
  },
  {
    label: "Topup Request (Proof Upload)",
    category: "WALLET",
    path: "/retailer/topup-request",
    icon: CloudUploadIcon,
    keywords: ["topup request", "bank slip", "fund request"],
  },
  {
    label: "Bank Account Deposit",
    category: "WALLET",
    path: "/retailer/bank-deposit",
    icon: AccountBalanceWalletIcon,
    keywords: ["bank deposit", "cash deposit"],
  },
  {
    label: "Deposit History",
    category: "WALLET",
    path: "/retailer/bank-deposit/history",
    icon: ReceiptLongIcon,
    keywords: ["deposit history", "bank deposit"],
  },
  {
    label: "Wallet Ledger",
    category: "WALLET",
    path: "/retailer/wallet-ledger",
    icon: ReceiptLongIcon,
    keywords: ["wallet ledger", "passbook", "wallet statement"],
  },
  {
    label: "Customer Directory",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/customers",
    icon: PersonIcon,
    keywords: ["customers", "customer directory", "kyc"],
  },
  {
    label: "Add New Customer",
    category: "ACTION",
    path: "/retailer/customers/new",
    icon: PersonIcon,
    keywords: ["new customer", "register customer", "add customer"],
  },
  {
    label: "Beneficiary Directory",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/beneficiary",
    icon: ContactsIcon,
    keywords: ["beneficiary", "beneficiaries", "recipient"],
  },
  {
    label: "Add New Beneficiary",
    category: "ACTION",
    path: "/retailer/beneficiary/new",
    icon: ContactsIcon,
    keywords: ["new beneficiary", "add beneficiary"],
  },
  {
    label: "PayIn Report",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/payin-transactions",
    icon: AssessmentIcon,
    keywords: ["payin report", "payin transactions", "collection report"],
  },
  {
    label: "Payout Report",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/payout-transactions",
    icon: ReceiptLongIcon,
    keywords: ["payout report", "dmt report", "payout transactions"],
  },
  {
    label: "Recharge Report",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/recharge-transactions",
    icon: PhoneAndroidIcon,
    keywords: ["recharge report", "recharge transactions", "mobile recharge history"],
  },
  {
    label: "Utility / BBPS Transaction Report",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/utility-transactions",
    icon: ReceiptLongIcon,
    keywords: ["bbps report", "utility report", "utility transactions", "bill payment report"],
  },
  {
    label: "Transactions Report",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/transactions",
    icon: AssessmentIcon,
    keywords: ["transactions", "all transactions", "transaction report"],
  },
  {
    label: "Transaction Ledger",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/transaction-ledger",
    icon: ReceiptLongIcon,
    keywords: ["transaction ledger", "ledger", "statement"],
  },
  {
    label: "GST Report",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/gst",
    icon: ReceiptIcon,
    keywords: ["gst", "tax", "invoice"],
  },
  {
    label: "Daily Open/Close Report",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/daily-open-close",
    icon: AssessmentIcon,
    keywords: ["daily open close", "opening closing", "reconciliation"],
  },
  {
    label: "Settlement Report",
    category: "CUSTOMERS & REPORTS",
    path: "/retailer/reports/settlement",
    icon: PointOfSaleIcon,
    keywords: ["settlement", "pos settlement"],
  },
  {
    label: "Profile",
    category: "ACCOUNT",
    path: "/retailer/profile",
    icon: PersonIcon,
    keywords: ["profile", "my account", "outlet"],
  },
  {
    label: "Retailer Agreement",
    category: "ACCOUNT",
    path: "/retailer/agreement",
    icon: DescriptionIcon,
    keywords: ["agreement", "contract", "signed agreement"],
  },
  {
    label: "Settings & Security",
    category: "ACCOUNT",
    path: "/retailer/security",
    icon: ShieldIcon,
    keywords: ["settings", "security", "mpin", "password", "pin"],
  },
  {
    label: "Notifications & Soundbox",
    category: "ACCOUNT",
    path: "/retailer/notifications",
    icon: NotificationsActiveIcon,
    keywords: ["notifications", "alerts", "soundbox"],
  },
];

export const UniversalSearchDialog: React.FC<{
  open: boolean;
  onClose: () => void;
  items?: UniversalSearchItem[];
  placeholder?: string;
  onSelectPath?: (path: string, item: UniversalSearchItem) => void;
}> = ({ open, onClose, items, placeholder, onSelectPath }) => {
  const router = useRouter();
  const { branding } = useCompanyBranding();
  const brandPrimary = branding?.primary_colour || "#A20A3A";

  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const itemRefs = useRef<(HTMLDivElement | null)[]>([]);

  const normalizedItems = useMemo(() => {
    const source = items && items.length > 0 ? items : DEFAULT_SEARCH_ITEMS;
    const byPath = new Map<string, UniversalSearchItem>();
    for (const raw of source) {
      if (!raw?.path || raw.path === "/logout") continue;
      const existing = byPath.get(raw.path);
      if (!existing) {
        byPath.set(raw.path, {
          ...raw,
          icon: raw.icon || DashboardIcon,
          keywords: raw.keywords ? [...raw.keywords] : [],
        });
      } else {
        const mergedKw = new Set([
          ...(existing.keywords || []),
          ...(raw.keywords || []),
          raw.label,
          raw.category,
        ]);
        existing.keywords = Array.from(mergedKw);
      }
    }
    return Array.from(byPath.values());
  }, [items]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return normalizedItems;
    const tokens = q.split(/\s+/).filter(Boolean);
    return normalizedItems.filter((item) => {
      const haystack = [
        item.label,
        item.category,
        item.path,
        item.badge || "",
        ...(item.keywords || []),
      ]
        .join(" ")
        .toLowerCase();
      return tokens.every((tok) => haystack.includes(tok));
    });
  }, [normalizedItems, query]);

  // Reset query and selected index on open
  useEffect(() => {
    if (open) {
      setQuery("");
      setSelectedIndex(0);
    }
  }, [open]);

  // Reset selected index when query changes
  useEffect(() => {
    setSelectedIndex(0);
  }, [query, normalizedItems.length]);

  // Ensure active keyboard-selected item is scrolled into view
  useEffect(() => {
    if (itemRefs.current[selectedIndex]) {
      itemRefs.current[selectedIndex]?.scrollIntoView({
        block: "nearest",
        behavior: "smooth",
      });
    }
  }, [selectedIndex]);

  const handleSelect = useCallback(
    (item: UniversalSearchItem) => {
      onClose();
      if (onSelectPath) {
        onSelectPath(item.path, item);
      } else {
        router.push(item.path);
      }
    },
    [onClose, onSelectPath, router]
  );

  // Global keyboard shortcuts (Escape to close when open)
  useEffect(() => {
    const handleGlobalKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && open) {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handleGlobalKeyDown);
    return () => window.removeEventListener("keydown", handleGlobalKeyDown);
  }, [open, onClose]);

  // Keyboard navigation inside the search dialog
  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (filtered.length > 0) {
        setSelectedIndex((prev) => (prev + 1) % filtered.length);
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (filtered.length > 0) {
        setSelectedIndex((prev) => (prev - 1 + filtered.length) % filtered.length);
      }
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (filtered.length > 0 && filtered[selectedIndex]) {
        handleSelect(filtered[selectedIndex]);
      }
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      fullWidth
      maxWidth="sm"
      data-testid="universal-search-dialog"
      slotProps={{
        backdrop: {
          sx: {
            backgroundColor: "rgba(15, 23, 42, 0.45)",
            backdropFilter: "blur(4px)",
          },
        },
        paper: {
          elevation: 12,
          sx: {
            borderRadius: "16px",
            overflow: "hidden",
            bgcolor: "#FFFFFF",
            border: "1px solid #E2E8F0",
            boxShadow: "0 25px 50px -12px rgba(0, 0, 0, 0.15)",
            m: { xs: 2, sm: "auto" },
            width: { xs: "calc(100% - 32px)", sm: "560px" },
          },
        },
      }}
    >
      {/* ── Search Input Container ────────────────────────────────── */}
      <Box sx={{ p: 2, pb: 1.5, bgcolor: "#FFFFFF" }}>
        <TextField
          autoFocus
          fullWidth
          placeholder={placeholder || "Universal Search across Menus, Reports, Services..."}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={handleInputKeyDown}
          slotProps={{
            htmlInput: { "data-testid": "universal-search-input" },
            input: {
              startAdornment: (
                <InputAdornment position="start" sx={{ mr: 1 }}>
                  <SearchIcon sx={{ color: brandPrimary, fontSize: 22 }} />
                </InputAdornment>
              ),
              endAdornment: (
                <InputAdornment position="end">
                  {query ? (
                    <Box
                      component="button"
                      type="button"
                      onClick={() => setQuery("")}
                      sx={{
                        mr: 1,
                        p: 0.5,
                        border: "none",
                        bgcolor: "transparent",
                        cursor: "pointer",
                        color: "#94A3B8",
                        display: "flex",
                        alignItems: "center",
                        borderRadius: "4px",
                        "&:hover": { color: "#64748B", bgcolor: "#F1F5F9" },
                      }}
                      aria-label="Clear search"
                    >
                      <CloseIcon sx={{ fontSize: 16 }} />
                    </Box>
                  ) : null}
                  <Box
                    onClick={onClose}
                    sx={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 0.6,
                      px: 0.85,
                      py: 0.35,
                      bgcolor: "#F8FAFC",
                      border: "1px solid #CBD5E1",
                      borderRadius: "6px",
                      cursor: "pointer",
                      transition: "all 0.15s ease",
                      "&:hover": {
                        bgcolor: "#F1F5F9",
                        borderColor: "#94A3B8",
                      },
                    }}
                    title="Press Escape to close"
                  >
                    <Typography
                      component="span"
                      sx={{
                        fontSize: "0.68rem",
                        fontWeight: 700,
                        fontFamily: "monospace",
                        color: "#334155",
                        letterSpacing: "0.02em",
                      }}
                    >
                      ESC
                    </Typography>
                    <Typography
                      component="span"
                      sx={{
                        fontSize: "0.65rem",
                        fontWeight: 500,
                        color: "#64748B",
                        display: { xs: "none", sm: "inline" },
                      }}
                    >
                      to close
                    </Typography>
                  </Box>
                </InputAdornment>
              ),
            },
          }}
          sx={{
            "& .MuiOutlinedInput-root": {
              borderRadius: "12px",
              bgcolor: "#F8FAFC",
              transition: "all 0.2s ease-in-out",
              "& fieldset": {
                borderColor: "#E2E8F0",
                borderWidth: "1px",
              },
              "&:hover fieldset": {
                borderColor: "#CBD5E1",
              },
              "&.Mui-focused": {
                bgcolor: "#FFFFFF",
                "& fieldset": {
                  borderColor: brandPrimary,
                  borderWidth: "1.5px",
                  boxShadow: `0 0 0 3px ${brandPrimary}1F`,
                },
              },
              "& input": {
                py: 1.25,
                fontSize: "0.925rem",
                fontWeight: 500,
                color: "#0F172A",
                "&::placeholder": {
                  color: "#94A3B8",
                  opacity: 1,
                  fontSize: "0.875rem",
                },
              },
            },
          }}
        />
      </Box>

      <Divider sx={{ borderColor: "#F1F5F9" }} />

      {/* ── Search Results List ───────────────────────────────────── */}
      <DialogContent
        sx={{
          p: 1.5,
          pb: 1.5,
          maxHeight: { xs: 320, sm: 380 },
          scrollPaddingBottom: "8px",
          "&::-webkit-scrollbar": {
            width: "6px",
          },
          "&::-webkit-scrollbar-track": {
            background: "transparent",
          },
          "&::-webkit-scrollbar-thumb": {
            background: "#E2E8F0",
            borderRadius: "4px",
          },
          "&::-webkit-scrollbar-thumb:hover": {
            background: "#CBD5E1",
          },
        }}
      >
        {filtered.length === 0 ? (
          <Box sx={{ py: 5, px: 3, textAlign: "center" }}>
            <SearchIcon sx={{ fontSize: 36, color: "#CBD5E1", mb: 1 }} />
            <Typography variant="body2" sx={{ fontWeight: 600, color: "#475569" }}>
              No matching results found
            </Typography>
            <Typography variant="caption" sx={{ color: "#94A3B8", mt: 0.5, display: "block" }}>
              No navigation modules or actions match &ldquo;{query}&rdquo;.
            </Typography>
          </Box>
        ) : (
          <List disablePadding sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
            {filtered.map((item, idx) => {
              const IconComp = item.icon || DashboardIcon;
              const isSelected = idx === selectedIndex;
              return (
                <ListItemButton
                  key={item.path}
                  data-testid="universal-search-item"
                  data-path={item.path}
                  ref={(el) => {
                    itemRefs.current[idx] = el;
                  }}
                  onClick={() => handleSelect(item)}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  sx={{
                    borderRadius: "10px",
                    py: 0.85,
                    px: 1.5,
                    transition: "all 0.15s ease",
                    bgcolor: isSelected ? `${brandPrimary}12` : "transparent",
                    border: isSelected ? `1px solid ${brandPrimary}4D` : "1px solid transparent",
                    "&:hover": {
                      bgcolor: isSelected ? `${brandPrimary}1A` : "rgba(241, 245, 249, 0.8)",
                    },
                  }}
                >
                  <ListItemIcon sx={{ minWidth: 38 }}>
                    <Box
                      sx={{
                        width: 32,
                        height: 32,
                        borderRadius: "8px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        bgcolor: isSelected ? `${brandPrimary}1F` : "#F1F5F9",
                        transition: "all 0.15s ease",
                      }}
                    >
                      <IconComp
                        style={{
                          width: 18,
                          height: 18,
                          fontSize: 18,
                          color: isSelected ? brandPrimary : "#64748B",
                          transition: "color 0.15s ease",
                        }}
                      />
                    </Box>
                  </ListItemIcon>
                  <ListItemText
                    sx={{ my: 0 }}
                    primary={
                      <Stack direction="row" spacing={0.75} sx={{ alignItems: "center" }}>
                        <Typography
                          variant="body2"
                          sx={{
                            fontWeight: 600,
                            fontSize: "0.875rem",
                            color: isSelected ? "#0F172A" : "#1E293B",
                            lineHeight: 1.3,
                          }}
                        >
                          {item.label}
                        </Typography>
                        {item.badge ? (
                          <Chip
                            label={item.badge}
                            size="small"
                            sx={{
                              height: 17,
                              fontSize: "0.62rem",
                              fontWeight: 700,
                              bgcolor: `${brandPrimary}14`,
                              color: brandPrimary,
                              "& .MuiChip-label": { px: 0.6 },
                            }}
                          />
                        ) : null}
                      </Stack>
                    }
                    secondary={
                      <Typography
                        variant="caption"
                        sx={{
                          fontSize: "0.725rem",
                          fontWeight: 500,
                          color: isSelected ? brandPrimary : "#64748B",
                          lineHeight: 1.2,
                        }}
                      >
                        {item.category} &bull; {item.path}
                      </Typography>
                    }
                  />
                  <Chip
                    label={
                      <Stack direction="row" spacing={0.5} sx={{ alignItems: "center" }}>
                        <span>Jump</span>
                        <span style={{ fontSize: "0.8rem", lineHeight: 1 }}>→</span>
                      </Stack>
                    }
                    size="small"
                    sx={{
                      height: 24,
                      fontSize: "0.7rem",
                      fontWeight: 700,
                      bgcolor: isSelected ? brandPrimary : "#F8FAFC",
                      color: isSelected ? "#FFFFFF" : "#64748B",
                      border: isSelected ? `1px solid ${brandPrimary}` : "1px solid #E2E8F0",
                      borderRadius: "6px",
                      cursor: "pointer",
                      transition: "all 0.15s ease",
                      "& .MuiChip-label": {
                        px: 1,
                      },
                    }}
                  />
                </ListItemButton>
              );
            })}
          </List>
        )}
      </DialogContent>

      <Divider sx={{ borderColor: "#F1F5F9" }} />

      {/* ── Command Palette Footer ────────────────────────────────── */}
      <Box
        sx={{
          px: 2,
          py: 1,
          bgcolor: "#F8FAFC",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <Stack direction="row" spacing={2} sx={{ alignItems: "center" }}>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center" }}>
            <Box
              sx={{
                px: 0.6,
                py: 0.15,
                bgcolor: "#FFFFFF",
                border: "1px solid #CBD5E1",
                borderRadius: "4px",
                fontSize: "0.65rem",
                fontWeight: 700,
                color: "#475569",
              }}
            >
              ↑↓
            </Box>
            <Typography variant="caption" sx={{ color: "#64748B", fontSize: "0.7rem", fontWeight: 500 }}>
              Navigate
            </Typography>
          </Stack>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center" }}>
            <Box
              sx={{
                px: 0.6,
                py: 0.15,
                bgcolor: "#FFFFFF",
                border: "1px solid #CBD5E1",
                borderRadius: "4px",
                fontSize: "0.65rem",
                fontWeight: 700,
                color: "#475569",
              }}
            >
              ↵
            </Box>
            <Typography variant="caption" sx={{ color: "#64748B", fontSize: "0.7rem", fontWeight: 500 }}>
              Open
            </Typography>
          </Stack>
        </Stack>
        <Typography variant="caption" sx={{ color: "#94A3B8", fontSize: "0.7rem", fontWeight: 500 }}>
          {filtered.length} {filtered.length === 1 ? "item" : "items"}
        </Typography>
      </Box>
    </Dialog>
  );
};
