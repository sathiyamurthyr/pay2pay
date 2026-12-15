import React, { useState, useEffect, useMemo, useRef } from "react";
import { useRouter } from "next/navigation";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { useTransactionMemoryStore } from "@/stores/use-transaction-memory-store";
import {
  Box,
  Typography,
  Stack,
  Paper,
  TextField,
  InputAdornment,
  Chip,
  Button,
  Avatar,
  Divider,
  MenuItem,
  Menu,
  ListItemIcon,
  ListItemText,
  Select,
  Tooltip,
  IconButton,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Collapse,
  Skeleton,
  CircularProgress,
  LinearProgress,
} from "@mui/material";
import { retailerApi } from "@/services/retailer-api";
import { notificationUI } from "@/services/notification-ui-service";

import SearchIcon from "@mui/icons-material/Search";
import StarIcon from "@mui/icons-material/Star";
import StarBorderIcon from "@mui/icons-material/StarBorder";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import ArrowForwardIcon from "@mui/icons-material/ArrowForward";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import PersonAddIcon from "@mui/icons-material/PersonAdd";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import VisibilityIcon from "@mui/icons-material/Visibility";
import VisibilityOffIcon from "@mui/icons-material/VisibilityOff";
import DeleteIcon from "@mui/icons-material/Delete";
import VerifiedUserIcon from "@mui/icons-material/VerifiedUser";
import WarningAmberIcon from "@mui/icons-material/WarningAmber";
import GppBadIcon from "@mui/icons-material/GppBad";
import CancelIcon from "@mui/icons-material/Cancel";
import HourglassTopIcon from "@mui/icons-material/HourglassTop";
import FilterListIcon from "@mui/icons-material/FilterList";
import SwapVertIcon from "@mui/icons-material/SwapVert";
import KeyboardArrowDownIcon from "@mui/icons-material/KeyboardArrowDown";
import KeyboardArrowUpIcon from "@mui/icons-material/KeyboardArrowUp";
import CloseIcon from "@mui/icons-material/Close";
import PersonIcon from "@mui/icons-material/Person";
import CreditCardIcon from "@mui/icons-material/CreditCard";
import CodeIcon from "@mui/icons-material/Code";
import GroupIcon from "@mui/icons-material/Group";
import AccountBalanceWalletIcon from "@mui/icons-material/AccountBalanceWallet";
import CheckIcon from "@mui/icons-material/Check";
import RadioButtonUncheckedIcon from "@mui/icons-material/RadioButtonUnchecked";
import NavigateBeforeIcon from "@mui/icons-material/NavigateBefore";
import NavigateNextIcon from "@mui/icons-material/NavigateNext";
import FirstPageIcon from "@mui/icons-material/FirstPage";
import LastPageIcon from "@mui/icons-material/LastPage";
import UnfoldMoreIcon from "@mui/icons-material/UnfoldMore";
import FormatListNumberedIcon from "@mui/icons-material/FormatListNumbered";
import { DEFAULT_BANK_LOGO, resolveBankLogoPath } from "@/lib/bank-logos";

import { CustomerData } from "../../hooks/useCustomer";
import { BeneficiaryData, deduplicateBeneficiaries } from "../../hooks/useBeneficiary";
import { AmountInWords } from "../Amount/AmountInWords";
import { TransferAmountInput } from "../Amount/TransferAmountInput";
import { EnterpriseStatusStrip } from "../Amount/EnterpriseStatusStrip";
import { SmartAutoCorrectionBar } from "../Amount/SmartAutoCorrectionBar";
import {
  PricingEvaluationResult,
  RuleEngineService,
  TransactionModeRecord,
} from "../../services/RuleEngineAdapter";
import { CustomerSummaryHeader } from "@/components/customers/customer-summary-header";
import { CustomerDetailsDrawer } from "@/components/customers/customer-details-drawer";
import { TooltipIconButton, TooltipStatusIcon } from "@/components/ui/icon-tooltip-button";
import apiClient from "@/lib/api";
import type { PayoutTestModeState } from "../../hooks/useTransaction";

export interface WorkstationStep2Props {
  customer: CustomerData | null;
  beneficiaries: BeneficiaryData[];
  selectedBeneficiary: BeneficiaryData | null;
  onSelectBeneficiary: (b: BeneficiaryData) => void;
  onToggleBeneficiaryFavorite?: (beneficiaryId: string) => Promise<any>;
  amount: number;
  onAmountChange: (val: number) => void;
  pricingResult: PricingEvaluationResult;
  onBack: () => void;
  onContinue: () => void;
  selectedMode?: "IMPS" | "NEFT" | "RTGS" | "UPI";
  onModeChange?: (mode: "IMPS" | "NEFT" | "RTGS" | "UPI") => void;
  onAddBeneficiary?: (b: BeneficiaryData) => void;
  payoutTestMode?: PayoutTestModeState;
  isLoading?: boolean;
}

function formatMaskedLast4(accountNumber?: string, maskedAccountNumber?: string): string {
  const source = String(maskedAccountNumber || accountNumber || "").replace(/\s+/g, "");
  if (!source) return "••••";
  const last4 = source.slice(-4);
  return `•••• ${last4}`;
}

function resolveBeneficiaryVerificationStatus(b: BeneficiaryData): "VERIFIED" | "FAILED" | "PENDING" {
  const raw = String(b.verificationStatus || "").trim().toUpperCase();
  if (raw === "FAILED" || raw === "REJECTED") return "FAILED";
  if (raw === "PENDING" || raw === "PROCESSING") return "PENDING";
  if (raw === "VERIFIED") return "VERIFIED";
  return b.isVerified === false ? "PENDING" : "VERIFIED";
}

const BeneficiaryBankLogo: React.FC<{
  beneficiary: BeneficiaryData;
  size?: number;
  testId?: string;
}> = ({ beneficiary, size = 44, testId }) => {
  const [imgError, setImgError] = useState(false);
  const logoSrc = resolveBankLogoPath({
    ifsc_prefix: beneficiary.ifscPrefix,
    ifsc_code: beneficiary.ifsc,
    bank_code: beneficiary.bankCode,
    short_name: beneficiary.bankShortName,
  });

  useEffect(() => {
    setImgError(false);
  }, [logoSrc]);

  return (
    <Box
      sx={{
        width: size,
        height: size,
        borderRadius: size >= 40 ? "10px" : "7px",
        bgcolor: "#FFFFFF",
        border: "1px solid #E2E8F0",
        p: size >= 40 ? "5px" : "3px",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        flexShrink: 0,
        overflow: "hidden",
        boxShadow: "0 1px 3px rgba(15, 23, 42, 0.05)",
      }}
    >
      {imgError ? (
        <AccountBalanceIcon
          data-testid={testId}
          sx={{ fontSize: Math.round(size * 0.52), color: "#64748B" }}
        />
      ) : (
        <Box
          component="img"
          data-testid={testId}
          src={logoSrc || DEFAULT_BANK_LOGO}
          alt={beneficiary.bankName || "Bank"}
          onError={() => setImgError(true)}
          sx={{
            width: "100%",
            height: "100%",
            objectFit: "contain",
            display: "block",
          }}
        />
      )}
    </Box>
  );
};

const VerificationStatusIcon: React.FC<{ beneficiary: BeneficiaryData }> = ({ beneficiary }) => {
  const state = resolveBeneficiaryVerificationStatus(beneficiary);
  const meta =
    state === "VERIFIED"
      ? {
        title: "Verified beneficiary",
        tooltip: "Bank Account Verified",
        bgcolor: "#DCFCE7",
        border: "#86EFAC",
        icon: <VerifiedUserIcon sx={{ fontSize: 16, color: "#16A34A" }} />,
      }
      : state === "FAILED"
        ? {
          title: "Verification failed",
          tooltip: "Verification Failed — Review Bank Details",
          bgcolor: "#FEE2E2",
          border: "#FECACA",
          icon: <GppBadIcon sx={{ fontSize: 16, color: "#DC2626" }} />,
        }
        : {
          title: "Verification pending",
          tooltip: "Verification Pending",
          bgcolor: "#FEF3C7",
          border: "#FDE68A",
          icon: <WarningAmberIcon sx={{ fontSize: 15, color: "#B45309" }} />,
        };

  return (
    <TooltipStatusIcon
      tooltip={meta.tooltip}
      ariaLabel={meta.title}
      sx={{
        width: 28,
        height: 28,
        bgcolor: meta.bgcolor,
        border: `1px solid ${meta.border}`,
      }}
    >
      {meta.icon}
    </TooltipStatusIcon>
  );
};

const ExpandedBeneficiaryPanel: React.FC<{
  beneficiary: BeneficiaryData;
  onRemove: (b: BeneficiaryData, e: React.MouseEvent) => void;
}> = ({ beneficiary, onRemove }) => {
  const statusState = resolveBeneficiaryVerificationStatus(beneficiary);
  const maskedLast4 = formatMaskedLast4(beneficiary.accountNumber, beneficiary.maskedAccountNumber);
  const statusLabel =
    statusState === "VERIFIED" ? "Verified" : statusState === "FAILED" ? "Failed" : "Pending";

  return (
    <Box sx={{ p: { xs: 1.5, sm: 2 }, bgcolor: "#FAF8F9", borderTop: "1px dashed #CBD5E1" }}>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", lg: "repeat(4, 1fr)" },
          gap: 1.25,
          mb: 1.5,
        }}
      >
        {/* Official beneficiary name */}
        <Box sx={{ p: 1.25, borderRadius: "8px", bgcolor: "#FFFFFF", border: "1px solid #E2E8F0" }}>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", mb: 0.4 }}>
            <PersonIcon sx={{ fontSize: 14, color: "#A20A3A" }} />
            <Typography sx={{ color: "#64748B", fontSize: "10px", fontWeight: 700, textTransform: "uppercase" }}>
              Official Name
            </Typography>
          </Stack>
          <Typography sx={{ color: "#0F172A", fontWeight: 800, fontSize: "12.5px" }} noWrap>
            {beneficiary.name}
          </Typography>
        </Box>

        {/* Bank logo and bank name */}
        <Box sx={{ p: 1.25, borderRadius: "8px", bgcolor: "#FFFFFF", border: "1px solid #E2E8F0" }}>
          <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
            <BeneficiaryBankLogo beneficiary={beneficiary} size={28} />
            <Box sx={{ minWidth: 0 }}>
              <Typography sx={{ color: "#64748B", fontSize: "10px", fontWeight: 700, textTransform: "uppercase" }}>
                Bank
              </Typography>
              <Typography sx={{ color: "#0F172A", fontWeight: 800, fontSize: "12.5px" }} noWrap>
                {beneficiary.bankName}
              </Typography>
            </Box>
          </Stack>
        </Box>

        {/* Masked account number */}
        <Box sx={{ p: 1.25, borderRadius: "8px", bgcolor: "#FFFFFF", border: "1px solid #E2E8F0" }}>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", mb: 0.4 }}>
            <CreditCardIcon sx={{ fontSize: 14, color: "#A20A3A" }} />
            <Typography sx={{ color: "#64748B", fontSize: "10px", fontWeight: 700, textTransform: "uppercase" }}>
              Account Number
            </Typography>
          </Stack>
          <Typography sx={{ color: "#0F172A", fontFamily: "monospace", fontWeight: 800, fontSize: "12.5px" }}>
            {maskedLast4}
          </Typography>
        </Box>

        {/* IFSC code */}
        <Box sx={{ p: 1.25, borderRadius: "8px", bgcolor: "#FFFFFF", border: "1px solid #E2E8F0" }}>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", mb: 0.4 }}>
            <CodeIcon sx={{ fontSize: 14, color: "#A20A3A" }} />
            <Typography sx={{ color: "#64748B", fontSize: "10px", fontWeight: 700, textTransform: "uppercase" }}>
              IFSC Code
            </Typography>
          </Stack>
          <Typography sx={{ color: "#0F172A", fontFamily: "monospace", fontWeight: 800, fontSize: "12.5px" }}>
            {beneficiary.ifsc || "—"}
          </Typography>
        </Box>

        {/* Relationship */}
        <Box sx={{ p: 1.25, borderRadius: "8px", bgcolor: "#FFFFFF", border: "1px solid #E2E8F0" }}>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", mb: 0.4 }}>
            <GroupIcon sx={{ fontSize: 14, color: "#A20A3A" }} />
            <Typography sx={{ color: "#64748B", fontSize: "10px", fontWeight: 700, textTransform: "uppercase" }}>
              Relationship
            </Typography>
          </Stack>
          <Typography sx={{ color: "#0F172A", fontWeight: 800, fontSize: "12.5px" }}>
            {beneficiary.relationship || "Family"}
          </Typography>
        </Box>

        {/* Transfer limit */}
        <Box sx={{ p: 1.25, borderRadius: "8px", bgcolor: "#FFFFFF", border: "1px solid #E2E8F0" }}>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", mb: 0.4 }}>
            <AccountBalanceWalletIcon sx={{ fontSize: 14, color: "#A20A3A" }} />
            <Typography sx={{ color: "#64748B", fontSize: "10px", fontWeight: 700, textTransform: "uppercase" }}>
              Transfer Limit
            </Typography>
          </Stack>
          <Typography sx={{ color: "#0F172A", fontWeight: 800, fontSize: "12.5px" }}>
            ₹{(beneficiary.monthlyLimit ?? 200000).toLocaleString("en-IN")}{" "}
            <span style={{ color: "#15803D", fontSize: "11px" }}>
              (₹{(beneficiary.monthlyRemaining ?? 200000).toLocaleString("en-IN")} left)
            </span>
          </Typography>
        </Box>

        {/* Verification status */}
        <Box sx={{ p: 1.25, borderRadius: "8px", bgcolor: "#FFFFFF", border: "1px solid #E2E8F0" }}>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", mb: 0.4 }}>
            {statusState === "VERIFIED" ? (
              <VerifiedUserIcon sx={{ fontSize: 14, color: "#16A34A" }} />
            ) : statusState === "FAILED" ? (
              <CancelIcon sx={{ fontSize: 14, color: "#DC2626" }} />
            ) : (
              <HourglassTopIcon sx={{ fontSize: 14, color: "#B45309" }} />
            )}
            <Typography sx={{ color: "#64748B", fontSize: "10px", fontWeight: 700, textTransform: "uppercase" }}>
              Verification Status
            </Typography>
          </Stack>
          <Typography
            sx={{
              fontWeight: 800,
              fontSize: "12.5px",
              color: statusState === "VERIFIED" ? "#166534" : statusState === "FAILED" ? "#B91C1C" : "#92400E",
            }}
          >
            {statusLabel}
          </Typography>
        </Box>
      </Box>

      <Divider sx={{ borderColor: "#E2E8F0", mb: 1.25 }} />
      <Stack direction="row" sx={{ justifyContent: "flex-end", alignItems: "center" }}>
        <Button
          size="small"
          variant="outlined"
          color="error"
          startIcon={<DeleteIcon sx={{ fontSize: 14 }} />}
          onClick={(e) => onRemove(beneficiary, e)}
          sx={{
            height: 28,
            px: 1.5,
            borderRadius: "6px",
            fontWeight: 800,
            fontSize: "11px",
            textTransform: "none",
          }}
        >
          Remove Beneficiary
        </Button>
      </Stack>
    </Box>
  );
};

export const WorkstationStep2: React.FC<WorkstationStep2Props> = ({
  customer,
  beneficiaries,
  selectedBeneficiary,
  onSelectBeneficiary,
  onToggleBeneficiaryFavorite,
  amount,
  onAmountChange,
  pricingResult: initialPricingResult,
  onBack,
  onContinue,
  selectedMode: propsSelectedMode,
  onModeChange,
  onAddBeneficiary,
  payoutTestMode,
  isLoading = false,
}) => {
  const router = useRouter();
  const [searchTerm, setSearchTerm] = useState("");
  const [filterType, setFilterType] = useState<"all" | "favorite">("all");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "VERIFIED" | "PENDING" | "FAILED">("ALL");
  const [sortBy, setSortBy] = useState<"recent" | "used" | "alphabetical">("recent");
  const [statusMenuAnchor, setStatusMenuAnchor] = useState<null | HTMLElement>(null);
  const [sortMenuAnchor, setSortMenuAnchor] = useState<null | HTMLElement>(null);
  const [customerDrawerOpen, setCustomerDrawerOpen] = useState(false);

  // Track which row/card is expanded for inline details (always collapsed on initial load)
  const [expandedBeneficiaryId, setExpandedBeneficiaryId] = useState<string | null>(null);

  const toggleExpandRow = (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    setExpandedBeneficiaryId((prev) => (prev === id ? null : id));
  };

  // Load Transaction Modes from Database
  const dbTransactionModes: TransactionModeRecord[] = RuleEngineService.getTransactionModes();
  const [selectedMode, setSelectedMode] = useState<"IMPS" | "NEFT" | "RTGS" | "UPI">(
    propsSelectedMode || "IMPS"
  );

  // Beneficiary limit state (fetched fresh on selection)
  const [beneficiaryLimitLoaded, setBeneficiaryLimitLoaded] = useState(false);
  const [beneficiaryLimitFailed, setBeneficiaryLimitFailed] = useState(false);
  const [beneficiaryDailyRem, setBeneficiaryDailyRem] = useState<number>(-1);
  const [beneficiaryMonthlyRem, setBeneficiaryMonthlyRem] = useState<number>(-1);
  const [beneficiaryIsActive, setBeneficiaryIsActive] = useState<boolean>(true);

  // Fetch fresh limits from backend when a beneficiary is selected
  useEffect(() => {
    if (!selectedBeneficiary?.id) {
      setBeneficiaryLimitLoaded(false);
      setBeneficiaryLimitFailed(false);
      setBeneficiaryDailyRem(-1);
      setBeneficiaryMonthlyRem(-1);
      setBeneficiaryIsActive(true);
      return;
    }

    let isMounted = true;
    const benId = selectedBeneficiary.id;
    setBeneficiaryLimitLoaded(false);
    setBeneficiaryLimitFailed(false);

    apiClient
      .get(`/beneficiaries/${benId}/limits`)
      .then((res) => {
        const data = res.data?.data || res.data;
        if (!isMounted || !data) return;

        const freshDailyRem = Number(data.daily_remaining ?? selectedBeneficiary.dailyRemaining ?? 50000);
        const freshMonthlyRem = Number(data.monthly_remaining ?? selectedBeneficiary.monthlyRemaining ?? 200000);
        const isActive = Boolean(data.is_active ?? selectedBeneficiary.status !== "INACTIVE");

        setBeneficiaryDailyRem(freshDailyRem);
        setBeneficiaryMonthlyRem(freshMonthlyRem);
        setBeneficiaryIsActive(isActive);
        setBeneficiaryLimitLoaded(true);
        setBeneficiaryLimitFailed(false);
      })
      .catch(() => {
        if (!isMounted) return;
        setBeneficiaryDailyRem(selectedBeneficiary.dailyRemaining ?? 50000);
        setBeneficiaryMonthlyRem(selectedBeneficiary.monthlyRemaining ?? 200000);
        setBeneficiaryIsActive(selectedBeneficiary.status !== "INACTIVE");
        setBeneficiaryLimitLoaded(true);
        setBeneficiaryLimitFailed(true);
      });

    return () => {
      isMounted = false;
    };
  }, [selectedBeneficiary?.id]);

  // Navigate to dedicated Add Beneficiary page via server-side authenticated session
  const handleNavigateToAddBeneficiary = async () => {
    useTransactionMemoryStore.getState().setSelectedCustomer(customer);
    useTransactionMemoryStore.getState().setReferrerUrl("/retailer/dmt");
    await retailerApi.createBeneficiarySession({
      customer_id: customer?.public_id || customer?.id,
      referrer: "/retailer/dmt",
    });
    router.push("/retailer/beneficiaries/add");
  };

  // Navigate to dedicated Remove Beneficiary page
  const handleNavigateToRemoveBeneficiary = (b: BeneficiaryData, e: React.MouseEvent) => {
    e.stopPropagation();
    if (typeof window !== "undefined") {
      sessionStorage.setItem("selected_bene_for_remove", JSON.stringify(b));
    }
    router.push(`/retailer/beneficiaries/remove?id=${b.id}`);
  };

  // Handle transaction mode changes
  const handleModeSelect = (mode: "IMPS" | "NEFT" | "RTGS" | "UPI") => {
    setSelectedMode(mode);
    if (onModeChange) {
      onModeChange(mode);
    }
  };

  // Dynamic pricing calculations
  const modeInfo = dbTransactionModes.find((m) => m.mode_code === selectedMode) || dbTransactionModes[0];
  const isModeDisabled = !modeInfo?.enabled;

  const retailerWallet = useRetailerStore((state) => state.wallet);
  const currentWalletBalance =
    payoutTestMode?.isTestMode && payoutTestMode.testWalletBalance !== null
      ? payoutTestMode.testWalletBalance
      : retailerWallet?.mainBalance ?? initialPricingResult.walletBalance ?? 235750.0;

  const livePricingResult = useMemo(() => {
    return RuleEngineService.evaluatePricing({
      service: "DMT",
      amount,
      transactionMode: selectedMode,
      walletBalance: currentWalletBalance,
      dailyRemaining: initialPricingResult.dailyLimitRemaining,
      monthlyRemaining: initialPricingResult.monthlyLimitRemaining,
      beneficiaryBankName: selectedBeneficiary?.bankName || "Partner Bank",
      beneficiaryDailyRemaining:
        beneficiaryLimitLoaded && beneficiaryDailyRem >= 0
          ? beneficiaryDailyRem
          : initialPricingResult.dailyLimitRemaining,
      beneficiaryMonthlyRemaining:
        beneficiaryLimitLoaded && beneficiaryMonthlyRem >= 0
          ? beneficiaryMonthlyRem
          : initialPricingResult.monthlyLimitRemaining,
      beneficiaryStatus: selectedBeneficiary?.status || "ACTIVE",
      isBeneficiaryActive: beneficiaryIsActive,
      limitLoadFailed: beneficiaryLimitFailed,
    });
  }, [
    amount,
    selectedMode,
    initialPricingResult,
    selectedBeneficiary,
    beneficiaryLimitLoaded,
    beneficiaryDailyRem,
    beneficiaryMonthlyRem,
    beneficiaryIsActive,
    beneficiaryLimitFailed,
    currentWalletBalance,
  ]);

  const pricingResult = {
    ...livePricingResult,
    dailyLimitRemaining:
      beneficiaryLimitLoaded && beneficiaryDailyRem >= 0
        ? beneficiaryDailyRem
        : initialPricingResult.dailyLimitRemaining,
    monthlyLimitRemaining:
      beneficiaryLimitLoaded && beneficiaryMonthlyRem >= 0
        ? beneficiaryMonthlyRem
        : initialPricingResult.monthlyLimitRemaining,
    isBeneficiaryLimitLoaded: beneficiaryLimitLoaded,
    isBeneficiaryLimitFailed: beneficiaryLimitFailed,
  };

  const fee = Number(pricingResult?.convenienceFee ?? 0);
  const gst = Number(pricingResult?.gstAmount ?? 0);
  const totalDebit =
    amount > 0 ? Number(pricingResult?.totalPayable ?? amount + fee + gst) : 0;
  const hasLimitBreach =
    amount > 0 &&
    (amount > (pricingResult?.dailyLimitRemaining ?? 0) || amount > (pricingResult?.monthlyLimitRemaining ?? 0));
  const hasInsufficientWallet = amount > 0 && totalDebit > (pricingResult?.walletBalance ?? 0);

  const [localBeneficiaries, setLocalBeneficiaries] = useState<BeneficiaryData[]>(beneficiaries);
  const togglingFavIdsRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    setLocalBeneficiaries(beneficiaries);
  }, [beneficiaries]);

  const handleToggleBeneficiaryFavorite = async (bId: string, e?: React.MouseEvent) => {
    if (e) {
      e.stopPropagation();
      e.preventDefault();
    }
    if (!bId || togglingFavIdsRef.current.has(bId)) return;

    const currentItem = localBeneficiaries.find((b) => b.id === bId || b.beneficiaryCode === bId);
    const previousFav = Boolean(currentItem?.isFavorite);
    togglingFavIdsRef.current.add(bId);

    setLocalBeneficiaries((prev) =>
      prev.map((b) => (b.id === bId || b.beneficiaryCode === bId ? { ...b, isFavorite: !previousFav } : b))
    );
    try {
      const res = onToggleBeneficiaryFavorite
        ? await onToggleBeneficiaryFavorite(bId)
        : await retailerApi.toggleBeneficiaryFavorite(bId);

      if (res?.status === "ERROR" || res?.success === false) {
        throw new Error(res?.message || "Failed to update beneficiary favorite state");
      }

      const rawFav = res?.data?.is_favourite ?? res?.data?.is_favorite;
      const finalFav = typeof rawFav === "boolean" ? rawFav : !previousFav;
      setLocalBeneficiaries((prev) =>
        prev.map((b) => (b.id === bId || b.beneficiaryCode === bId ? { ...b, isFavorite: finalFav } : b))
      );
    } catch (err: any) {
      console.error("Failed to toggle beneficiary favorite in DB:", err);
      setLocalBeneficiaries((prev) =>
        prev.map((b) => (b.id === bId || b.beneficiaryCode === bId ? { ...b, isFavorite: previousFav } : b))
      );
      notificationUI.failure({
        title: "Favourite Update Failed",
        description: err?.response?.data?.detail || err?.message || "Unable to update favourite status. Please try again.",
        mode: "toast",
        dedupeKey: `fav-err-${bId}`,
      });
    } finally {
      togglingFavIdsRef.current.delete(bId);
    }
  };

  const cleanBeneficiaries = useMemo(() => deduplicateBeneficiaries(localBeneficiaries), [localBeneficiaries]);

  // Filter and Sort Beneficiaries
  const filteredBeneficiaries = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return cleanBeneficiaries.filter((b) => {
      const matchesSearch =
        !q ||
        (b.name || "").toLowerCase().includes(q) ||
        (b.accountNumber || "").toLowerCase().includes(q) ||
        (b.maskedAccountNumber || "").toLowerCase().includes(q) ||
        (b.bankName || "").toLowerCase().includes(q) ||
        (b.ifsc || "").toLowerCase().includes(q);

      const matchesFavorite = filterType === "favorite" ? b.isFavorite : true;
      const bStatus = resolveBeneficiaryVerificationStatus(b);
      const matchesStatus = statusFilter === "ALL" ? true : bStatus === statusFilter;
      return matchesSearch && matchesFavorite && matchesStatus;
    });
  }, [cleanBeneficiaries, searchTerm, filterType, statusFilter]);

  const sortedBeneficiaries = useMemo(() => {
    return [...filteredBeneficiaries].sort((a, b) => {
      if (sortBy === "used") {
        return (b.transferCount || 0) - (a.transferCount || 0);
      }
      if (sortBy === "alphabetical") {
        return a.name.localeCompare(b.name);
      }
      return 0;
    });
  }, [filteredBeneficiaries, sortBy]);

  // ── PAGINATION & SCROLL VIEW MODE STATE ──
  const [page, setPage] = useState<number>(1);
  const [rowsPerPage, setRowsPerPage] = useState<number | "all">(5);
  const [viewMode, setViewMode] = useState<"paginated" | "scroll">("paginated");

  // Reset page to 1 whenever search, filter, or sort changes
  useEffect(() => {
    setPage(1);
  }, [searchTerm, filterType, statusFilter, sortBy]);

  const totalBeneficiariesCount = sortedBeneficiaries.length;
  const effectivePageSize = typeof rowsPerPage === "number" ? rowsPerPage : 10;
  const totalPages =
    viewMode === "scroll" || rowsPerPage === "all"
      ? 1
      : Math.max(1, Math.ceil(totalBeneficiariesCount / effectivePageSize));

  useEffect(() => {
    if (page > totalPages && totalPages > 0) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  const displayedBeneficiaries = useMemo(() => {
    if (viewMode === "scroll" || rowsPerPage === "all") {
      return sortedBeneficiaries;
    }
    const startIndex = (page - 1) * effectivePageSize;
    return sortedBeneficiaries.slice(startIndex, startIndex + effectivePageSize);
  }, [sortedBeneficiaries, viewMode, rowsPerPage, page, effectivePageSize]);

  const startRecordIndex =
    totalBeneficiariesCount === 0
      ? 0
      : viewMode === "scroll" || rowsPerPage === "all"
        ? 1
        : (page - 1) * effectivePageSize + 1;
  const endRecordIndex =
    viewMode === "scroll" || rowsPerPage === "all"
      ? totalBeneficiariesCount
      : Math.min(page * effectivePageSize, totalBeneficiariesCount);

  const handleRowClick = (b: BeneficiaryData) => {
    onSelectBeneficiary(b);
    setTimeout(() => {
      const el = document.querySelector('input[inputmode="numeric"]') as HTMLInputElement;
      if (el) {
        el.focus();
        el.select();
      }
    }, 50);
  };

  return (
    <Box
      sx={{
        display: "grid",
        gridTemplateColumns: { xs: "100%", lg: "1.45fr 1fr" },
        gap: { xs: 2, lg: 2.5 },
        alignItems: "start",
        width: "100%",
        maxWidth: "100%",
        boxSizing: "border-box",
        overflowX: "hidden",
      }}
    >
      {/* ── LEFT PANEL: BENEFICIARY CONSOLE ── */}
      <Paper
        elevation={0}
        sx={{
          p: { xs: 1.5, sm: 2.5 },
          borderRadius: { xs: "18px", sm: "22px" },
          bgcolor: "var(--surface, #FFFFFF)",
          border: "1px solid var(--brand-border, #E2E8F0)",
          boxShadow: "0 12px 32px rgba(15, 23, 42, 0.06)",
          display: "flex",
          flexDirection: "column",
          width: "100%",
          maxWidth: "100%",
          boxSizing: "border-box",
          overflowX: "hidden",
          position: "relative",
        }}
      >
        {/* Dynamic Brand Accent Top Bar */}
        <Box
          sx={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: "3px",
            background: "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))",
          }}
        />

        {/* Icon-Only Customer Header Component */}
        <CustomerSummaryHeader
          customer={customer}
          beneficiaries={localBeneficiaries}
          onChangeCustomer={() => {
            if (onBack) onBack();
          }}
          onViewCustomerProfile={() => {
            setCustomerDrawerOpen(true);
          }}
          onEditCustomer={() => {
            if (onBack) onBack();
          }}
        />

        {/* ── CONSOLE HEADER: TITLE, ICON VIEW TOGGLE & + ADD BENEFICIARY BUTTON ── */}
        <Stack
          direction="row"
          sx={{
            justifyContent: "space-between",
            alignItems: "center",
            mb: 1.25,
            flexWrap: { xs: "wrap", sm: "nowrap" },
            gap: 1,
            width: "100%",
          }}
        >
          <Stack direction="row" spacing={1} sx={{ alignItems: "center", minWidth: 0 }}>
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: { xs: "15px", sm: "17px" },
                letterSpacing: "-0.2px",
                color: "var(--brand-primary, #A20A3A)",
                whiteSpace: "nowrap",
              }}
            >
              Beneficiary Selection
            </Typography>
            <Chip
              label={`${filteredBeneficiaries.length}${filteredBeneficiaries.length !== cleanBeneficiaries.length ? ` / ${cleanBeneficiaries.length}` : ""
                }`}
              size="small"
              sx={{
                height: 22,
                px: 0.5,
                fontSize: "11px",
                fontWeight: 800,
                bgcolor: "var(--brand-surface, #FAF8F9)",
                color: "var(--brand-primary, #A20A3A)",
                border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.25))",
              }}
            />
          </Stack>

          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", flexShrink: 0 }}>
            {/* Compact Icon View Mode Toggle: Paginated vs Scroll */}
            <Box
              sx={{
                display: "inline-flex",
                alignItems: "center",
                bgcolor: "var(--background-secondary, #FAF8F9)",
                border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.2))",
                borderRadius: "8px",
                p: 0.25,
                gap: 0.25,
              }}
            >
              <TooltipIconButton
                tooltip="Paginated View"
                ariaLabel="Paginated View"
                testId="view-mode-paginated"
                onClick={() => {
                  setViewMode("paginated");
                  if (rowsPerPage === "all") setRowsPerPage(5);
                  setPage(1);
                }}
                sx={{
                  width: 28,
                  height: 28,
                  borderRadius: "6px",
                  bgcolor: viewMode === "paginated" ? "#FFFFFF" : "transparent",
                  color: viewMode === "paginated" ? "var(--brand-primary, #A20A3A)" : "#64748B",
                  border: viewMode === "paginated" ? "1px solid var(--brand-border, rgba(162, 10, 58, 0.28))" : "1px solid transparent",
                  "&:hover": { bgcolor: "#FFFFFF", color: "var(--brand-primary, #A20A3A)" },
                }}
              >
                <FormatListNumberedIcon sx={{ fontSize: 15 }} />
              </TooltipIconButton>

              <TooltipIconButton
                tooltip="Scroll All View"
                ariaLabel="Scroll All View"
                testId="view-mode-scroll"
                onClick={() => {
                  setViewMode("scroll");
                  setRowsPerPage("all");
                }}
                sx={{
                  width: 28,
                  height: 28,
                  borderRadius: "6px",
                  bgcolor: viewMode === "scroll" ? "#FFFFFF" : "transparent",
                  color: viewMode === "scroll" ? "var(--brand-primary, #A20A3A)" : "#64748B",
                  border: viewMode === "scroll" ? "1px solid var(--brand-border, rgba(162, 10, 58, 0.28))" : "1px solid transparent",
                  "&:hover": { bgcolor: "#FFFFFF", color: "var(--brand-primary, #A20A3A)" },
                }}
              >
                <UnfoldMoreIcon sx={{ fontSize: 16 }} />
              </TooltipIconButton>
            </Box>

            <TooltipIconButton
              tooltip="Add Beneficiary"
              ariaLabel="Add Beneficiary"
              testId="add-beneficiary-btn"
              onClick={handleNavigateToAddBeneficiary}
              sx={{
                width: 34,
                height: 34,
                borderRadius: "10px",
                background: "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))",
                color: "#FFFFFF",
                boxShadow: "0 4px 12px rgba(162, 10, 58, 0.18)",
                transition: "all 0.2s ease-in-out",
                "&:hover": {
                  filter: "brightness(1.06)",
                  boxShadow: "0 6px 16px rgba(162, 10, 58, 0.26)",
                  transform: "translateY(-1px)",
                },
              }}
            >
              <PersonAddIcon sx={{ fontSize: 18, color: "#FFFFFF" }} />
            </TooltipIconButton>
          </Stack>
        </Stack>

        {/* ── SEARCH & ICON-ONLY FILTER / SORT CONTROLS ── */}
        <Stack direction="row" spacing={0.75} sx={{ mb: 1.5, width: "100%", alignItems: "center" }}>
          <TextField
            fullWidth
            size="small"
            suppressHydrationWarning
            autoComplete="off"
            placeholder="Search beneficiary / account / bank / IFSC..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            slotProps={{
              htmlInput: {
                suppressHydrationWarning: true,
                autoComplete: "off",
                name: "disable_autofill_bene_search",
                "data-lpignore": "true",
                "data-1p-ignore": "true",
                "data-bwignore": "true",
              },
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon sx={{ color: "var(--brand-primary, #A20A3A)", fontSize: 18 }} />
                  </InputAdornment>
                ),
                endAdornment: searchTerm ? (
                  <InputAdornment position="end">
                    <TooltipIconButton
                      tooltip="Clear search"
                      ariaLabel="Clear search"
                      onClick={() => setSearchTerm("")}
                      sx={{ p: 0.4, color: "#64748B" }}
                    >
                      <CloseIcon sx={{ fontSize: 15 }} />
                    </TooltipIconButton>
                  </InputAdornment>
                ) : null,
                sx: {
                  height: 36,
                  borderRadius: "9px",
                  bgcolor: "#FFFFFF",
                  color: "var(--text-primary, #0F172A)",
                  fontSize: "12.5px",
                  "& input": { color: "var(--text-primary, #0F172A)" },
                  "& input::placeholder": { color: "#64748B", opacity: 1 },
                },
              },
            }}
          />

          <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", flexShrink: 0 }}>
            <TooltipIconButton
              tooltip={filterType === "favorite" ? "Showing Favorites Only (Click for All)" : "Filter Favorites Only"}
              ariaLabel="Filter favorites"
              testId="filter-favorites-btn"
              onClick={() => setFilterType((prev) => (prev === "favorite" ? "all" : "favorite"))}
              sx={{
                width: 36,
                height: 36,
                borderRadius: "9px",
                border: "1px solid",
                borderColor: filterType === "favorite" ? "#F59E0B" : "#CBD5E1",
                bgcolor: filterType === "favorite" ? "#FFFBEB" : "#FFFFFF",
                color: filterType === "favorite" ? "#D97706" : "#64748B",
                "&:hover": { borderColor: "#F59E0B", bgcolor: "#FFFBEB" },
              }}
            >
              {filterType === "favorite" ? <StarIcon sx={{ fontSize: 18 }} /> : <StarBorderIcon sx={{ fontSize: 18 }} />}
            </TooltipIconButton>

            <TooltipIconButton
              tooltip={`Filter Status: ${statusFilter === "ALL" ? "All Status" : statusFilter}`}
              ariaLabel="Status filter"
              testId="filter-status-btn"
              ariaHaspopup="menu"
              ariaExpanded={Boolean(statusMenuAnchor)}
              onClick={(e) => setStatusMenuAnchor(e.currentTarget)}
              sx={{
                width: 36,
                height: 36,
                borderRadius: "9px",
                border: "1px solid",
                borderColor: statusFilter !== "ALL" ? "var(--brand-primary, #A20A3A)" : "#CBD5E1",
                bgcolor: statusFilter !== "ALL" ? "#FAF8F9" : "#FFFFFF",
                color: statusFilter !== "ALL" ? "var(--brand-primary, #A20A3A)" : "#475569",
                "&:hover": { borderColor: "var(--brand-primary, #A20A3A)", bgcolor: "#FAF8F9" },
              }}
            >
              <FilterListIcon sx={{ fontSize: 18 }} />
            </TooltipIconButton>

            <Menu
              anchorEl={statusMenuAnchor}
              open={Boolean(statusMenuAnchor)}
              onClose={() => setStatusMenuAnchor(null)}
              anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
              transformOrigin={{ vertical: "top", horizontal: "right" }}
            >
              {[
                { val: "ALL", label: "All Status" },
                { val: "VERIFIED", label: "Verified" },
                { val: "PENDING", label: "Pending" },
                { val: "FAILED", label: "Failed" },
              ].map((opt) => (
                <MenuItem
                  key={opt.val}
                  selected={statusFilter === opt.val}
                  onClick={() => {
                    setStatusFilter(opt.val as any);
                    setStatusMenuAnchor(null);
                  }}
                  sx={{ fontSize: "12.5px", fontWeight: statusFilter === opt.val ? 800 : 600 }}
                >
                  <ListItemIcon sx={{ minWidth: 26 }}>
                    {statusFilter === opt.val && <CheckIcon sx={{ fontSize: 15, color: "#A20A3A" }} />}
                  </ListItemIcon>
                  <ListItemText primary={opt.label} />
                </MenuItem>
              ))}
            </Menu>

            <TooltipIconButton
              tooltip={`Sort By: ${sortBy === "used" ? "Most Used" : sortBy === "alphabetical" ? "A–Z" : "Recent"}`}
              ariaLabel="Sort beneficiaries"
              testId="sort-bene-btn"
              ariaHaspopup="menu"
              ariaExpanded={Boolean(sortMenuAnchor)}
              onClick={(e) => setSortMenuAnchor(e.currentTarget)}
              sx={{
                width: 36,
                height: 36,
                borderRadius: "9px",
                border: "1px solid",
                borderColor: sortBy !== "recent" ? "var(--brand-primary, #A20A3A)" : "#CBD5E1",
                bgcolor: sortBy !== "recent" ? "#FAF8F9" : "#FFFFFF",
                color: sortBy !== "recent" ? "var(--brand-primary, #A20A3A)" : "#475569",
                "&:hover": { borderColor: "var(--brand-primary, #A20A3A)", bgcolor: "#FAF8F9" },
              }}
            >
              <SwapVertIcon sx={{ fontSize: 18 }} />
            </TooltipIconButton>

            <Menu
              anchorEl={sortMenuAnchor}
              open={Boolean(sortMenuAnchor)}
              onClose={() => setSortMenuAnchor(null)}
              anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
              transformOrigin={{ vertical: "top", horizontal: "right" }}
            >
              {[
                { val: "recent", label: "Sort: Recent" },
                { val: "used", label: "Sort: Most Used" },
                { val: "alphabetical", label: "Sort: A–Z" },
              ].map((opt) => (
                <MenuItem
                  key={opt.val}
                  selected={sortBy === opt.val}
                  onClick={() => {
                    setSortBy(opt.val as any);
                    setSortMenuAnchor(null);
                  }}
                  sx={{ fontSize: "12.5px", fontWeight: sortBy === opt.val ? 800 : 600 }}
                >
                  <ListItemIcon sx={{ minWidth: 26 }}>
                    {sortBy === opt.val && <CheckIcon sx={{ fontSize: 15, color: "#A20A3A" }} />}
                  </ListItemIcon>
                  <ListItemText primary={opt.label} />
                </MenuItem>
              ))}
            </Menu>
          </Stack>
        </Stack>

        {/* ── BENEFICIARY LIST CONTAINER (RESPONSIVE: CARDS ON MOBILE, TABLE ON DESKTOP) ── */}
        <Box
          sx={{
            flex: 1,
            width: "100%",
            maxWidth: "100%",
            overflowX: "hidden",
            minHeight: "260px",
            maxHeight: viewMode === "scroll" || rowsPerPage === "all" ? { xs: "520px", md: "560px", lg: "calc(100vh - 280px)" } : "none",
            overflowY: viewMode === "scroll" || rowsPerPage === "all" ? "auto" : "visible",
            pr: { xs: 0, sm: 0.5 },
            pb: 1,
            position: "relative",
            boxSizing: "border-box",
            scrollbarWidth: viewMode === "scroll" ? "thin" : "none",
            scrollbarColor: viewMode === "scroll" ? "var(--brand-primary) #F1F5F9" : "transparent transparent",
            msOverflowStyle: "none",
            "&::-webkit-scrollbar": {
              display: viewMode === "scroll" ? "block" : "none",
              width: "5px",
            },
            "&::-webkit-scrollbar-track": {
              background: "#F1F5F9",
              borderRadius: "8px",
            },
            "&::-webkit-scrollbar-thumb": {
              background: "var(--brand-border, #CBD5E1)",
              borderRadius: "8px",
              "&:hover": {
                background: "var(--brand-primary, #0F3B7D)",
              },
            },
          }}
        >
          {isLoading ? (
            <Box sx={{ p: 3, textAlign: "center" }}>
              <CircularProgress size={28} sx={{ color: "var(--brand-primary, #0F3B7D)", mb: 1.5 }} />
              <Typography sx={{ color: "var(--brand-primary, #0F3B7D)", fontWeight: 800, fontSize: "13px" }}>
                Loading verified beneficiaries from core banking...
              </Typography>
            </Box>
          ) : filteredBeneficiaries.length === 0 ? (
            <Paper
              elevation={0}
              onClick={handleNavigateToAddBeneficiary}
              sx={{
                p: { xs: 3, sm: 4 },
                textAlign: "center",
                bgcolor: "var(--brand-surface, #EFF6FF)",
                borderRadius: "14px",
                border: "2px dashed var(--brand-border, rgba(15, 59, 125, 0.35))",
                width: "100%",
                boxSizing: "border-box",
                cursor: "pointer",
                transition: "all 0.2s ease-in-out",
                "&:hover": {
                  borderColor: "var(--brand-primary, #0F3B7D)",
                },
              }}
            >
              <AccountBalanceIcon sx={{ fontSize: 44, color: "var(--brand-primary, #0F3B7D)", mb: 1 }} />
              <Typography sx={{ fontWeight: 800, color: "var(--text-primary, #0F172A)", fontSize: "16px", mb: 0.5 }}>
                {searchTerm ? "No matching beneficiaries found." : "No beneficiaries found"}
              </Typography>
              <Typography
                sx={{ color: "var(--text-muted, #64748B)", fontSize: "13px", mb: 2.5, maxWidth: 400, mx: "auto" }}
              >
                {searchTerm
                  ? "Try searching with a different name, bank or account number."
                  : "Add a beneficiary to make a payout."}
              </Typography>
              <Button
                variant="contained"
                startIcon={<PersonAddIcon />}
                onClick={(e) => {
                  e.stopPropagation();
                  handleNavigateToAddBeneficiary();
                }}
                sx={{
                  height: 38,
                  px: 3,
                  borderRadius: "8px",
                  fontWeight: 800,
                  fontSize: "13px",
                  background: "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))",
                  color: "#FFFFFF",
                  textTransform: "none",
                }}
              >
                + Add Beneficiary
              </Button>
            </Paper>
          ) : (
            <>
              {/* ── 1. MOBILE BENEFICIARY CARD VIEW (xs / sm only) ── */}
              <Box sx={{ display: { xs: "flex", md: "none" }, flexDirection: "column", gap: 1.25, width: "100%" }}>
                {displayedBeneficiaries.map((b, idx) => {
                  const isSelected =
                    selectedBeneficiary?.id === b.id ||
                    (selectedBeneficiary?.accountNumber &&
                      b.accountNumber &&
                      selectedBeneficiary.accountNumber === b.accountNumber);
                  const isExpanded = expandedBeneficiaryId === b.id;
                  const maskedLast4 = formatMaskedLast4(b.accountNumber, b.maskedAccountNumber);
                  const serialNo =
                    viewMode === "scroll" || rowsPerPage === "all"
                      ? idx + 1
                      : (page - 1) * effectivePageSize + idx + 1;

                  return (
                    <Paper
                      key={b.id}
                      elevation={0}
                      onClick={() => handleRowClick(b)}
                      sx={{
                        p: 1.5,
                        borderRadius: "14px",
                        bgcolor: isSelected ? "#F0FDF4" : "#FFFFFF",
                        border: isSelected ? "1.5px solid #16A34A" : "1px solid #E2E8F0",
                        boxShadow: isSelected ? "0 4px 12px rgba(22, 163, 74, 0.1)" : "none",
                        cursor: "pointer",
                        transition: "all 0.15s ease",
                      }}
                    >
                      {/* Top Row: Bank Logo + Name + Favourite + Status + Actions */}
                      <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 1, mb: 1 }}>
                        <Box sx={{ display: "flex", alignItems: "center", gap: 1.25, minWidth: 0, flex: 1 }}>
                          <BeneficiaryBankLogo
                            beneficiary={b}
                            size={42}
                            testId={`mobile-bene-logo-${b.id}`}
                          />
                          <Box sx={{ minWidth: 0, flex: 1 }}>
                            <Box sx={{ display: "flex", alignItems: "center", gap: 0.4 }}>
                              <Typography
                                sx={{
                                  fontSize: "10.5px",
                                  fontFamily: "monospace",
                                  fontWeight: 700,
                                  color: "#64748B",
                                  flexShrink: 0,
                                }}
                              >
                                #{serialNo}
                              </Typography>
                              <Typography
                                sx={{
                                  fontWeight: 900,
                                  color: isSelected ? "#166534" : "#0F172A",
                                  fontSize: "13.5px",
                                  whiteSpace: "nowrap",
                                  overflow: "hidden",
                                  textOverflow: "ellipsis",
                                }}
                              >
                                {b.name}
                              </Typography>
                              <TooltipIconButton
                                tooltip={b.isFavorite ? "Remove from Favorites" : "Mark as Favorite"}
                                ariaLabel={b.isFavorite ? "Remove from Favorites" : "Mark as Favorite"}
                                testId={`mobile-fav-bene-${b.id}`}
                                onClick={(e) => handleToggleBeneficiaryFavorite(b.id, e)}
                                sx={{ p: 0.25, "&:hover": { transform: "scale(1.12)" } }}
                              >
                                {b.isFavorite ? (
                                  <StarIcon sx={{ color: "#F59E0B", fontSize: 16 }} />
                                ) : (
                                  <StarBorderIcon sx={{ color: "#94A3B8", fontSize: 16, "&:hover": { color: "#A20A3A" } }} />
                                )}
                              </TooltipIconButton>
                            </Box>
                            <Typography sx={{ color: "#475569", fontSize: "11.5px", fontWeight: 700 }} noWrap>
                              {b.bankName} · <span style={{ fontFamily: "monospace" }}>{maskedLast4}</span>
                            </Typography>
                          </Box>
                        </Box>

                        <VerificationStatusIcon beneficiary={b} />
                      </Box>

                      {/* Middle Row: Limits + Icon Actions (Masked Account stays compact above; IFSC/additional details hidden until expanded) */}
                      <Box
                        sx={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          p: 0.85,
                          px: 1,
                          borderRadius: "8px",
                          bgcolor: "#FAF8F9",
                          border: "1px solid #E2E8F0",
                          gap: 1,
                        }}
                      >
                        <Box sx={{ minWidth: 0 }}>
                          <Typography sx={{ color: "#0F172A", fontSize: "11.5px", fontWeight: 800 }}>
                            ₹{(b.monthlyLimit ?? 200000).toLocaleString("en-IN")}
                          </Typography>
                          <Typography sx={{ color: "#15803D", fontSize: "11px", fontWeight: 700 }}>
                            ₹{(b.monthlyRemaining ?? 200000).toLocaleString("en-IN")} left
                          </Typography>
                        </Box>

                        <Stack direction="row" spacing={0.5} sx={{ alignItems: "center", flexShrink: 0 }}>
                          <TooltipIconButton
                            tooltip={isExpanded ? "Hide beneficiary details" : "View beneficiary details"}
                            ariaLabel="View beneficiary details"
                            testId={`mobile-view-details-${b.id}`}
                            onClick={(e) => toggleExpandRow(b.id, e)}
                            sx={{
                              width: 30,
                              height: 30,
                              borderRadius: "8px",
                              border: "1px solid",
                              borderColor: isExpanded ? "#A20A3A" : "#CBD5E1",
                              bgcolor: isExpanded ? "#FAF5F6" : "#FFFFFF",
                              color: isExpanded ? "#A20A3A" : "#475569",
                            }}
                          >
                            {isExpanded ? <VisibilityOffIcon sx={{ fontSize: 16 }} /> : <VisibilityIcon sx={{ fontSize: 16 }} />}
                          </TooltipIconButton>

                          <TooltipIconButton
                            tooltip={isExpanded ? "Collapse details" : "Expand details"}
                            ariaLabel={isExpanded ? "Collapse beneficiary details" : "Expand beneficiary details"}
                            ariaExpanded={isExpanded}
                            testId={`mobile-expand-bene-${b.id}`}
                            onClick={(e) => toggleExpandRow(b.id, e)}
                            sx={{
                              width: 30,
                              height: 30,
                              borderRadius: "8px",
                              border: "1px solid",
                              borderColor: isExpanded ? "#A20A3A" : "#CBD5E1",
                              bgcolor: isExpanded ? "#FAF5F6" : "#FFFFFF",
                              color: isExpanded ? "#A20A3A" : "#475569",
                            }}
                          >
                            {isExpanded ? <KeyboardArrowUpIcon sx={{ fontSize: 17 }} /> : <KeyboardArrowDownIcon sx={{ fontSize: 17 }} />}
                          </TooltipIconButton>

                          <TooltipIconButton
                            tooltip={isSelected ? "Selected beneficiary" : "Select beneficiary"}
                            ariaLabel={isSelected ? "Selected" : "Select beneficiary"}
                            testId={`mobile-select-bene-${b.id}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              handleRowClick(b);
                            }}
                            sx={{
                              width: 30,
                              height: 30,
                              borderRadius: "999px",
                              bgcolor: isSelected ? "#16A34A" : "#FFFFFF",
                              border: isSelected ? "1.5px solid #16A34A" : "1.5px solid #A20A3A",
                              color: isSelected ? "#FFFFFF" : "#A20A3A",
                              "&:hover": {
                                bgcolor: isSelected ? "#15803D" : "#FAF5F6",
                              },
                            }}
                          >
                            {isSelected ? (
                              <CheckIcon sx={{ fontSize: 16, color: "#FFFFFF" }} />
                            ) : (
                              <RadioButtonUncheckedIcon sx={{ fontSize: 16, color: "#A20A3A" }} />
                            )}
                          </TooltipIconButton>
                        </Stack>
                      </Box>

                      {/* Collapsible Mobile Details */}
                      <Collapse in={isExpanded} timeout="auto" unmountOnExit>
                        <Box data-testid={`mobile-expanded-${b.id}`} sx={{ mt: 1 }}>
                          <ExpandedBeneficiaryPanel
                            beneficiary={b}
                            onRemove={handleNavigateToRemoveBeneficiary}
                          />
                        </Box>
                      </Collapse>
                    </Paper>
                  );
                })}
              </Box>

              {/* ── 2. DESKTOP BENEFICIARY TABLE (md+ only) ── */}
              <Box sx={{ display: { xs: "none", md: "block" } }}>
                <TableContainer
                  component={Paper}
                  elevation={0}
                  sx={{
                    bgcolor: "#FFFFFF",
                    borderRadius: "10px",
                    border: "1px solid #E2E8F0",
                    overflowX: "auto",
                  }}
                >
                  <Table
                    size="small"
                    aria-label="beneficiary table"
                    stickyHeader
                    sx={{
                      width: "100%",
                      "& th, & td": {
                        px: { md: 0.75, xl: 1 },
                        verticalAlign: "middle",
                      },
                    }}
                  >
                    <TableHead>
                      <TableRow sx={{ "& th": { bgcolor: "var(--brand-surface, #FAF5F6)", borderBottom: "1px solid var(--brand-border, rgba(162, 10, 58, 0.2))", py: 1, whiteSpace: "nowrap" } }}>
                        <TableCell sx={{ color: "var(--brand-primary, #A20A3A)", fontSize: "11px", fontWeight: 800, pl: "12px !important", width: 34 }}>
                          #
                        </TableCell>
                        <TableCell sx={{ color: "var(--brand-primary, #A20A3A)", fontSize: "11px", fontWeight: 800 }}>
                          Beneficiary
                        </TableCell>
                        <TableCell sx={{ color: "var(--brand-primary, #A20A3A)", fontSize: "11px", fontWeight: 800 }}>
                          Bank &amp; Account
                        </TableCell>
                        <TableCell sx={{ color: "var(--brand-primary, #A20A3A)", fontSize: "11px", fontWeight: 800 }}>
                          Limit
                        </TableCell>
                        <TableCell sx={{ color: "var(--brand-primary, #A20A3A)", fontSize: "11px", fontWeight: 800, textAlign: "center", width: 52 }}>
                          Status
                        </TableCell>
                        <TableCell sx={{ color: "var(--brand-primary, #A20A3A)", fontSize: "11px", fontWeight: 800, textAlign: "center", width: 72 }}>
                          Details
                        </TableCell>
                        <TableCell sx={{ color: "var(--brand-primary, #A20A3A)", fontSize: "11px", fontWeight: 800, pr: "12px !important", textAlign: "center", width: 56 }}>
                          Select
                        </TableCell>
                      </TableRow>
                    </TableHead>

                    <TableBody>
                      {displayedBeneficiaries.map((b, idx) => {
                        const isSelected =
                          selectedBeneficiary?.id === b.id ||
                          (selectedBeneficiary?.accountNumber &&
                            b.accountNumber &&
                            selectedBeneficiary.accountNumber === b.accountNumber);
                        const isExpanded = expandedBeneficiaryId === b.id;
                        const maskedLast4 = formatMaskedLast4(b.accountNumber, b.maskedAccountNumber);
                        const serialNo =
                          viewMode === "scroll" || rowsPerPage === "all"
                            ? idx + 1
                            : (page - 1) * effectivePageSize + idx + 1;

                        return (
                          <React.Fragment key={b.id}>
                            <TableRow
                              onClick={() => handleRowClick(b)}
                              sx={{
                                cursor: "pointer",
                                transition: "all 120ms ease",
                                bgcolor: isSelected
                                  ? "#F0FDF4"
                                  : isExpanded
                                    ? "#F8FAFC"
                                    : "#FFFFFF",
                                borderLeft: isSelected ? "4px solid #16A34A" : "4px solid transparent",
                                "&:hover": {
                                  bgcolor: isSelected ? "#DCFCE7" : "#FAF8F9",
                                },
                              }}
                            >
                              {/* 1. Serial Number */}
                              <TableCell sx={{ py: 1, pl: "12px !important", borderBottom: "1px solid #F1F5F9" }}>
                                <Typography sx={{ fontSize: "12px", fontFamily: "monospace", fontWeight: 700, color: "#64748B" }}>
                                  {serialNo}
                                </Typography>
                              </TableCell>

                              {/* 2. Bank Logo + Beneficiary Name + Favourite Icon */}
                              <TableCell sx={{ py: 1, borderBottom: "1px solid #F1F5F9" }}>
                                <Stack direction="row" spacing={1} sx={{ alignItems: "center", minWidth: 0 }}>
                                  <BeneficiaryBankLogo
                                    beneficiary={b}
                                    size={40}
                                    testId={`desktop-bene-logo-${b.id}`}
                                  />
                                  <Box sx={{ display: "flex", alignItems: "center", gap: 0.25, minWidth: 0 }}>
                                    <Tooltip title={b.name} arrow>
                                      <Typography
                                        sx={{
                                          fontWeight: 800,
                                          color: isSelected ? "#166534" : "#0F172A",
                                          fontSize: "12.5px",
                                          lineHeight: 1.25,
                                          whiteSpace: "nowrap",
                                          overflow: "hidden",
                                          textOverflow: "ellipsis",
                                          maxWidth: { md: 135, xl: 175 },
                                        }}
                                      >
                                        {b.name}
                                      </Typography>
                                    </Tooltip>
                                    <TooltipIconButton
                                      tooltip={b.isFavorite ? "Remove from Favorites" : "Mark as Favorite"}
                                      ariaLabel={b.isFavorite ? "Remove from Favorites" : "Mark as Favorite"}
                                      testId={`desktop-fav-bene-${b.id}`}
                                      onClick={(e) => handleToggleBeneficiaryFavorite(b.id, e)}
                                      sx={{ p: 0.25, flexShrink: 0, "&:hover": { transform: "scale(1.12)" } }}
                                    >
                                      {b.isFavorite ? (
                                        <StarIcon sx={{ color: "#F59E0B", fontSize: 15 }} />
                                      ) : (
                                        <StarBorderIcon sx={{ color: "#94A3B8", fontSize: 15, "&:hover": { color: "#A20A3A" } }} />
                                      )}
                                    </TooltipIconButton>
                                  </Box>
                                </Stack>
                              </TableCell>

                              {/* 3. Bank Name + Masked Account Number (IFSC kept inside expanded details) */}
                              <TableCell sx={{ py: 0.9, borderBottom: "1px solid #F1F5F9" }}>
                                <Typography sx={{ color: "#0F172A", fontSize: "12px", fontWeight: 800, lineHeight: 1.25, maxWidth: { md: 140, xl: 180 } }} noWrap>
                                  {b.bankName}
                                </Typography>
                                <Typography sx={{ color: "#475569", fontFamily: "monospace", fontSize: "11px", fontWeight: 700, whiteSpace: "nowrap" }}>
                                  {maskedLast4}
                                </Typography>
                              </TableCell>

                              {/* 4. Transfer Limit + Remaining Limit */}
                              <TableCell sx={{ py: 0.9, borderBottom: "1px solid #F1F5F9", whiteSpace: "nowrap" }}>
                                <Typography sx={{ color: "#0F172A", fontWeight: 800, fontSize: "12px", lineHeight: 1.25 }}>
                                  ₹{(b.monthlyLimit ?? 200000).toLocaleString("en-IN")}
                                </Typography>
                                <Typography sx={{ color: "#15803D", fontSize: "10.5px", fontWeight: 700 }}>
                                  ₹{(b.monthlyRemaining ?? 200000).toLocaleString("en-IN")} left
                                </Typography>
                              </TableCell>

                              {/* 5. Verification Status — Icons Only */}
                              <TableCell sx={{ py: 0.9, textAlign: "center", borderBottom: "1px solid #F1F5F9" }}>
                                <VerificationStatusIcon beneficiary={b} />
                              </TableCell>

                              {/* 6. View Details (Eye) + Expand/Collapse Chevron — Icons Only */}
                              <TableCell sx={{ py: 0.9, textAlign: "center", borderBottom: "1px solid #F1F5F9" }}>
                                <Stack direction="row" spacing={0.5} sx={{ justifyContent: "center", alignItems: "center" }}>
                                  <TooltipIconButton
                                    tooltip={isExpanded ? "Hide beneficiary details" : "View beneficiary details"}
                                    ariaLabel="View beneficiary details"
                                    testId={`desktop-view-details-${b.id}`}
                                    onClick={(e) => toggleExpandRow(b.id, e)}
                                    sx={{
                                      width: 28,
                                      height: 28,
                                      borderRadius: "7px",
                                      border: "1px solid",
                                      borderColor: isExpanded ? "#A20A3A" : "#E2E8F0",
                                      bgcolor: isExpanded ? "#FAF5F6" : "#FFFFFF",
                                      color: isExpanded ? "#A20A3A" : "#475569",
                                      "&:hover": {
                                        borderColor: "#A20A3A",
                                        color: "#A20A3A",
                                      },
                                    }}
                                  >
                                    {isExpanded ? <VisibilityOffIcon sx={{ fontSize: 15 }} /> : <VisibilityIcon sx={{ fontSize: 15 }} />}
                                  </TooltipIconButton>

                                  <TooltipIconButton
                                    tooltip={isExpanded ? "Collapse details" : "Expand details"}
                                    ariaLabel={isExpanded ? "Collapse beneficiary details" : "Expand beneficiary details"}
                                    ariaExpanded={isExpanded}
                                    testId={`desktop-expand-bene-${b.id}`}
                                    onClick={(e) => toggleExpandRow(b.id, e)}
                                    sx={{
                                      width: 28,
                                      height: 28,
                                      borderRadius: "7px",
                                      border: "1px solid",
                                      borderColor: isExpanded ? "#A20A3A" : "#E2E8F0",
                                      bgcolor: isExpanded ? "#FAF5F6" : "#FFFFFF",
                                      color: isExpanded ? "#A20A3A" : "#475569",
                                      "&:hover": {
                                        borderColor: "#A20A3A",
                                        color: "#A20A3A",
                                      },
                                    }}
                                  >
                                    {isExpanded ? <KeyboardArrowUpIcon sx={{ fontSize: 17 }} /> : <KeyboardArrowDownIcon sx={{ fontSize: 17 }} />}
                                  </TooltipIconButton>
                                </Stack>
                              </TableCell>

                              {/* 7. Selection Action — Radio / Check Icon */}
                              <TableCell sx={{ py: 0.9, pr: "12px !important", textAlign: "center", borderBottom: "1px solid #F1F5F9" }}>
                                <TooltipIconButton
                                  tooltip={isSelected ? "Selected beneficiary" : "Select beneficiary"}
                                  ariaLabel={isSelected ? "Selected" : "Select beneficiary"}
                                  testId={`desktop-select-bene-${b.id}`}
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    handleRowClick(b);
                                  }}
                                  sx={{
                                    width: 30,
                                    height: 30,
                                    borderRadius: "999px",
                                    bgcolor: isSelected ? "#16A34A" : "#FFFFFF",
                                    border: isSelected ? "1.5px solid #16A34A" : "1.5px solid #A20A3A",
                                    color: isSelected ? "#FFFFFF" : "#A20A3A",
                                    boxShadow: isSelected ? "0 2px 6px rgba(22, 163, 74, 0.25)" : "none",
                                    "&:hover": {
                                      bgcolor: isSelected ? "#15803D" : "#FAF5F6",
                                    },
                                  }}
                                >
                                  {isSelected ? (
                                    <CheckIcon sx={{ fontSize: 16, color: "#FFFFFF" }} />
                                  ) : (
                                    <RadioButtonUncheckedIcon sx={{ fontSize: 16, color: "#A20A3A" }} />
                                  )}
                                </TooltipIconButton>
                              </TableCell>
                            </TableRow>

                            <TableRow>
                              <TableCell colSpan={7} sx={{ p: 0, borderBottom: isExpanded ? "1px solid #E2E8F0" : "none" }}>
                                <Collapse in={isExpanded} timeout="auto" unmountOnExit>
                                  <Box data-testid={`desktop-expanded-${b.id}`}>
                                    <ExpandedBeneficiaryPanel
                                      beneficiary={b}
                                      onRemove={handleNavigateToRemoveBeneficiary}
                                    />
                                  </Box>
                                </Collapse>
                              </TableCell>
                            </TableRow>
                          </React.Fragment>
                        );
                      })}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Box>
            </>
          )}
        </Box>

        {/* ── FOOTER SUMMARY & PAGINATION TOOLBAR ── */}
        <Box
          sx={{
            mt: 1.5,
            pt: 1.25,
            borderTop: "1px solid var(--border, #E2E8F0)",
            display: "flex",
            flexDirection: { xs: "column", sm: "row" },
            justifyContent: "space-between",
            alignItems: { xs: "stretch", sm: "center" },
            gap: 1.5,
            width: "100%",
          }}
        >
          {/* Left: Showing Details & Rows Selector */}
          <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", flexWrap: "wrap", justifyContent: { xs: "space-between", sm: "flex-start" } }}>
            <Typography sx={{ color: "var(--text-secondary, #334155)", fontSize: "12px", fontWeight: 700 }}>
              Showing{" "}
              <strong style={{ color: "var(--brand-primary, #0F3B7D)" }}>
                {totalBeneficiariesCount === 0
                  ? 0
                  : viewMode === "scroll" || rowsPerPage === "all"
                    ? `1–${totalBeneficiariesCount}`
                    : `${startRecordIndex}–${endRecordIndex}`}
              </strong>{" "}
              of <strong style={{ color: "var(--text-primary, #0F172A)" }}>{totalBeneficiariesCount}</strong> beneficiaries
            </Typography>

            {/* Rows Per Page Selector */}
            <Box sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
              <Typography sx={{ color: "var(--text-muted, #64748B)", fontSize: "11px", fontWeight: 700 }}>
                Rows:
              </Typography>
              <Select
                size="small"
                value={rowsPerPage}
                onChange={(e) => {
                  const val = e.target.value;
                  if (val === "all") {
                    setRowsPerPage("all");
                    setViewMode("scroll");
                  } else {
                    setRowsPerPage(Number(val));
                    setViewMode("paginated");
                  }
                  setPage(1);
                }}
                sx={{
                  height: 28,
                  fontSize: "11px",
                  fontWeight: 800,
                  color: "var(--brand-primary, #0F3B7D)",
                  bgcolor: "var(--brand-surface, #EFF6FF)",
                  borderRadius: "6px",
                  "& .MuiSelect-select": { py: 0.25, px: 1, pr: "24px !important" },
                  "& .MuiSelect-icon": { color: "var(--brand-primary, #0F3B7D)", fontSize: 16 },
                }}
              >
                <MenuItem value={5}>5 / page</MenuItem>
                <MenuItem value={10}>10 / page</MenuItem>
                <MenuItem value={20}>20 / page</MenuItem>
                <MenuItem value="all">All (Scroll)</MenuItem>
              </Select>
            </Box>
          </Stack>

          {/* Right: Pagination Controls */}
          {viewMode === "paginated" && totalPages > 1 && (
            <Stack
              direction="row"
              spacing={0.5}
              sx={{
                alignItems: "center",
                justifyContent: { xs: "center", sm: "flex-end" },
              }}
            >
              <IconButton
                size="small"
                disabled={page <= 1}
                onClick={() => setPage(1)}
                sx={{
                  color: page <= 1 ? "#CBD5E1" : "var(--text-secondary, #334155)",
                  p: 0.5,
                  display: { xs: "none", sm: "inline-flex" },
                }}
                title="First Page"
              >
                <FirstPageIcon sx={{ fontSize: 18 }} />
              </IconButton>

              <Button
                size="small"
                variant="outlined"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                startIcon={<NavigateBeforeIcon sx={{ fontSize: 16 }} />}
                sx={{
                  height: 28,
                  px: 1,
                  minWidth: "auto",
                  fontSize: "11px",
                  fontWeight: 800,
                  textTransform: "none",
                  borderRadius: "6px",
                  color: page <= 1 ? "#CBD5E1" : "var(--text-secondary, #334155)",
                  borderColor: "#CBD5E1",
                }}
              >
                Prev
              </Button>

              {/* Page Numbers */}
              {Array.from({ length: totalPages }, (_, i) => i + 1)
                .filter((p) => {
                  if (totalPages <= 5) return true;
                  return Math.abs(p - page) <= 1 || p === 1 || p === totalPages;
                })
                .map((p, idx, arr) => {
                  const showEllipsis = idx > 0 && p - arr[idx - 1] > 1;
                  return (
                    <React.Fragment key={p}>
                      {showEllipsis && (
                        <Typography sx={{ color: "#94A3B8", fontSize: "11px", px: 0.25 }}>
                          …
                        </Typography>
                      )}
                      <Button
                        size="small"
                        onClick={() => setPage(p)}
                        sx={{
                          height: 28,
                          minWidth: 28,
                          p: 0,
                          fontSize: "11px",
                          fontWeight: page === p ? 900 : 700,
                          borderRadius: "6px",
                          bgcolor: page === p ? "var(--brand-surface, #EFF6FF)" : "transparent",
                          color: page === p ? "var(--brand-primary, #0F3B7D)" : "var(--text-secondary, #334155)",
                          border: page === p ? "1px solid var(--brand-primary, #0F3B7D)" : "1px solid transparent",
                          "&:hover": {
                            bgcolor: "var(--brand-surface, #EFF6FF)",
                          },
                        }}
                      >
                        {p}
                      </Button>
                    </React.Fragment>
                  );
                })}

              <Button
                size="small"
                variant="outlined"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                endIcon={<NavigateNextIcon sx={{ fontSize: 16 }} />}
                sx={{
                  height: 28,
                  px: 1,
                  minWidth: "auto",
                  fontSize: "11px",
                  fontWeight: 800,
                  textTransform: "none",
                  borderRadius: "6px",
                  color: page >= totalPages ? "#CBD5E1" : "var(--text-secondary, #334155)",
                  borderColor: "#CBD5E1",
                }}
              >
                Next
              </Button>

              <IconButton
                size="small"
                disabled={page >= totalPages}
                onClick={() => setPage(totalPages)}
                sx={{
                  color: page >= totalPages ? "#CBD5E1" : "var(--text-secondary, #334155)",
                  p: 0.5,
                  display: { xs: "none", sm: "inline-flex" },
                }}
                title="Last Page"
              >
                <LastPageIcon sx={{ fontSize: 18 }} />
              </IconButton>
            </Stack>
          )}

          {/* When in Scroll Mode: Quick toggle back to Pages */}
          {viewMode === "scroll" && (
            <Button
              size="small"
              variant="text"
              onClick={() => {
                setViewMode("paginated");
                if (rowsPerPage === "all") setRowsPerPage(5);
                setPage(1);
              }}
              startIcon={<FormatListNumberedIcon sx={{ fontSize: 14 }} />}
              sx={{
                height: 28,
                fontSize: "11px",
                fontWeight: 800,
                color: "var(--brand-primary, #0F3B7D)",
                textTransform: "none",
                alignSelf: { xs: "center", sm: "flex-end" },
              }}
            >
              Switch to Paginated View
            </Button>
          )}
        </Box>
      </Paper>

      {/* ── RIGHT PANEL (TRANSACTION MODE & TRANSFER AMOUNT) ── */}
      <Paper
        elevation={0}
        sx={{
          p: { xs: 2, sm: 2.75 },
          borderRadius: { xs: "18px", sm: "22px" },
          bgcolor: "var(--surface, #FFFFFF)",
          border: "1px solid var(--brand-border, #E2E8F0)",
          boxShadow: "0 12px 32px rgba(15, 23, 42, 0.06)",
          display: "flex",
          flexDirection: "column",
          width: "100%",
          maxWidth: "100%",
          boxSizing: "border-box",
          overflowX: "hidden",
          position: "relative",
        }}
      >
        {/* Dynamic Brand Accent Top Bar */}
        <Box
          sx={{
            position: "absolute",
            top: 0,
            left: 0,
            right: 0,
            height: "3px",
            background: "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))",
          }}
        />

        <Box>
          {/* ── TRANSACTION MODE SEGMENTED CONTROL ── */}
          <Box sx={{ mb: 2 }}>
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: "11px",
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                color: "var(--brand-primary, #0F3B7D)",
                mb: 1,
              }}
            >
              TRANSACTION MODE
            </Typography>

            <Box
              sx={{
                display: "grid",
                gridTemplateColumns: "repeat(4, 1fr)",
                gap: 0.75,
                bgcolor: "var(--background-secondary, #F8FAFC)",
                p: 0.6,
                borderRadius: "12px",
                border: "1px solid var(--brand-border, #E2E8F0)",
              }}
            >
              {dbTransactionModes.map((m) => {
                const isSelected = selectedMode === m.mode_code;
                return (
                  <Button
                    key={m.mode_id}
                    disabled={!m.enabled}
                    onClick={() => handleModeSelect(m.mode_code)}
                    sx={{
                      height: 36,
                      borderRadius: "9px",
                      fontWeight: 900,
                      fontSize: { xs: "10.5px", sm: "11.5px" },
                      p: 0.5,
                      color: isSelected ? "#FFFFFF" : "var(--text-secondary, #334155)",
                      background: isSelected
                        ? "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))"
                        : "transparent",
                      boxShadow: isSelected ? "0 3px 10px rgba(15, 23, 42, 0.14)" : "none",
                      textTransform: "none",
                      transition: "all 0.15s ease",
                      "&:hover": {
                        background: isSelected
                          ? "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))"
                          : "var(--brand-surface, #FAF8F9)",
                        color: isSelected ? "#FFFFFF" : "var(--brand-primary, #A20A3A)",
                      },
                    }}
                  >
                    {m.mode_name}
                  </Button>
                );
              })}
            </Box>

            {isModeDisabled && (
              <Typography sx={{ color: "#DC2626", fontSize: "11px", fontWeight: 700, mt: 0.5 }}>
                This transaction mode is currently unavailable.
              </Typography>
            )}
          </Box>

          {/* Transfer Amount Input Component */}
          <TransferAmountInput
            amount={amount}
            onAmountChange={onAmountChange}
            minLimit={pricingResult.minLimit}
            maxLimit={pricingResult.maxLimit}
            remainingDaily={pricingResult.dailyLimitRemaining}
            walletBalance={pricingResult.walletBalance}
          />

          <AmountInWords amount={amount} />

          {/* Compact 40px Beneficiary Monthly Limit Strip */}
          <EnterpriseStatusStrip validationResult={pricingResult} onAutoFixAmount={onAmountChange} />

          {/* One-Click Enterprise Auto Correction Bar */}
          <SmartAutoCorrectionBar validationResult={pricingResult} onAutoFixAmount={onAmountChange} />

          <Divider sx={{ borderColor: "var(--border, #E2E8F0)", my: 2 }} />

          {/* Financial Summary Table */}
          <Stack spacing={1.25}>
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: "11px",
                textTransform: "uppercase",
                letterSpacing: "0.08em",
                color: "var(--brand-primary, #0F3B7D)",
              }}
            >
              FINANCIAL SUMMARY ({selectedMode})
            </Typography>

            <Stack direction="row" sx={{ justifyContent: "space-between" }}>
              <Typography sx={{ color: "var(--text-secondary, #334155)", fontSize: "12.5px" }}>Transfer Amount</Typography>
              <Typography sx={{ fontWeight: 800, color: "var(--text-primary, #0F172A)", fontSize: "13.5px" }}>
                ₹{Number(amount || 0).toLocaleString()}
              </Typography>
            </Stack>

            <Stack direction="row" sx={{ justifyContent: "space-between" }}>
              <Typography sx={{ color: "#15803D", fontWeight: 700, fontSize: "12.5px" }}>Beneficiary Receives</Typography>
              <Typography sx={{ fontWeight: 900, color: "#15803D", fontSize: "13.5px" }}>
                ₹{Number(amount || 0).toLocaleString()}
              </Typography>
            </Stack>

            <Stack direction="row" sx={{ justifyContent: "space-between" }}>
              <Typography sx={{ color: "var(--text-secondary, #334155)", fontSize: "12.5px" }}>Convenience Fee</Typography>
              <Typography sx={{ fontWeight: 800, color: "var(--brand-primary, #0F3B7D)", fontSize: "12.5px" }}>
                + ₹
                {Number(fee || 0).toLocaleString(undefined, {
                  minimumFractionDigits: (fee || 0) % 1 !== 0 ? 2 : 0,
                  maximumFractionDigits: 2,
                })}
              </Typography>
            </Stack>

            <Stack direction="row" sx={{ justifyContent: "space-between" }}>
              <Typography sx={{ color: "var(--text-secondary, #334155)", fontSize: "12.5px" }}>
                GST ({pricingResult?.gstPercentage ?? 0}%)
              </Typography>
              <Typography sx={{ fontWeight: 800, color: "var(--text-secondary, #334155)", fontSize: "12.5px" }}>
                + ₹
                {Number(gst || 0).toLocaleString(undefined, {
                  minimumFractionDigits: (gst || 0) % 1 !== 0 ? 2 : 0,
                  maximumFractionDigits: 2,
                })}
              </Typography>
            </Stack>

            <Stack direction="row" sx={{ justifyContent: "space-between", pt: 0.75, borderTop: "1px solid var(--border, #E2E8F0)" }}>
              <Typography sx={{ color: "var(--text-primary, #0F172A)", fontWeight: 700, fontSize: "13px" }}>Total Debit from Wallet</Typography>
              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: "16px",
                  color: "var(--brand-primary, #0F3B7D)",
                }}
              >
                ₹
                {Number(totalDebit || 0).toLocaleString(undefined, {
                  minimumFractionDigits: (totalDebit || 0) % 1 !== 0 ? 2 : 0,
                  maximumFractionDigits: 2,
                })}
              </Typography>
            </Stack>
          </Stack>
        </Box>

        {/* ── BOTTOM ACTIONS ── */}
        <Stack spacing={1.5} sx={{ mt: 3, width: "100%" }}>
          <Button
            fullWidth
            variant="contained"
            disabled={!selectedBeneficiary || amount <= 0 || hasLimitBreach || hasInsufficientWallet || isModeDisabled}
            onClick={onContinue}
            endIcon={<ArrowForwardIcon />}
            sx={{
              height: 48,
              borderRadius: "12px",
              fontWeight: 900,
              fontSize: "14.5px",
              background: "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))",
              color: "#FFFFFF",
              textTransform: "none",
              letterSpacing: "-0.2px",
              boxShadow: "0 6px 20px rgba(15, 23, 42, 0.14)",
              transition: "all 0.2s ease-in-out",
              "&:hover": {
                filter: "brightness(1.06)",
                boxShadow: "0 8px 24px rgba(15, 23, 42, 0.2)",
                transform: "translateY(-1px)",
              },
              "&.Mui-disabled": {
                background: "#E2E8F0",
                color: "#94A3B8",
                boxShadow: "none",
                cursor: "not-allowed",
              },
            }}
          >
            Proceed to Authorization →
          </Button>

          <Button
            fullWidth
            variant="outlined"
            onClick={onBack}
            startIcon={<ArrowBackIcon />}
            sx={{
              height: 42,
              borderRadius: "10px",
              fontWeight: 700,
              fontSize: "13px",
              color: "var(--brand-primary, #A20A3A)",
              borderColor: "var(--brand-border, #CBD5E1)",
              bgcolor: "var(--brand-surface, #FAF8F9)",
              textTransform: "none",
              "&:hover": {
                borderColor: "var(--brand-primary, #A20A3A)",
                bgcolor: "#FFFFFF",
              },
            }}
          >
            Back to Customer
          </Button>
        </Stack>
      </Paper>

      <CustomerDetailsDrawer
        isOpen={customerDrawerOpen}
        onClose={() => setCustomerDrawerOpen(false)}
        customer={
          customer
            ? {
                id: String(customer.public_id || customer.id || ""),
                name: customer.name,
                fullName: customer.fullName,
                mobile: customer.mobile || customer.mobile_number || "",
                email: customer.email,
                kycStatus: customer.kycStatus,
                riskLevel: customer.riskRating,
                monthlyLimit: customer.monthlyLimitRemaining,
                beneficiaries: localBeneficiaries,
              }
            : null
        }
        onEditCustomer={() => {
          setCustomerDrawerOpen(false);
          if (onBack) onBack();
        }}
      />
    </Box>
  );
};

export default WorkstationStep2;
