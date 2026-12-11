"use client";

export const dynamic = "force-dynamic";

import React, { useState, useEffect, useRef, useCallback, useMemo, Suspense } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRetailerStore } from "@/stores/use-retailer-store";
import {
  Box,
  Typography,
  IconButton,
  Stack,
  Chip,
  Button,
  Alert,
  CircularProgress,
  Divider,
  Paper,
  Avatar,
  LinearProgress,
  Grid,
  TextField,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Table,
  TableHead,
  TableBody,
  TableCell,
  TableRow,
  TableContainer,
  MenuItem,
  Select,
  FormControl,
  InputLabel,
  Tooltip,
  InputAdornment,
  ListSubheader,
} from "@mui/material";
import TableChartIcon from "@mui/icons-material/TableChart";
import CloseIcon from "@mui/icons-material/Close";
import SearchIcon from "@mui/icons-material/Search";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import LockIcon from "@mui/icons-material/Lock";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import VerifiedIcon from "@mui/icons-material/Verified";
import SaveIcon from "@mui/icons-material/Save";
import AccountBalanceWalletIcon from "@mui/icons-material/AccountBalanceWallet";
import ShieldIcon from "@mui/icons-material/Shield";
import BusinessIcon from "@mui/icons-material/Business";
import PersonIcon from "@mui/icons-material/Person";
import SwapHorizIcon from "@mui/icons-material/SwapHoriz";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import PersonAddIcon from "@mui/icons-material/PersonAdd";
import DeleteIcon from "@mui/icons-material/Delete";
import ListIcon from "@mui/icons-material/List";
import { motion, AnimatePresence } from "framer-motion";
import {
  Sparkles,
  ArrowLeft,
  ShieldCheck,
  CheckCircle2,
  Wallet,
  Save,
  Menu,
  RotateCw,
  Bell,
  Check,
  ArrowRight,
  HelpCircle,
  TrendingUp,
  Zap,
  Info,
  CreditCard,
  Code2,
  ChevronDown,
  ChevronUp,
} from "lucide-react";

import { M3TextField } from "@/components/ui/form-components";
import { M3Button } from "@/components/ui/m3-components";
import { retailerApi } from "@/services/retailer-api";
import { notificationEngine } from "@/services/notification-engine";
import { notificationUI } from "@/services/notification-ui-service";
import { useTransactionMemoryStore } from "@/stores/use-transaction-memory-store";
import { formatShortCustomerId } from "@/lib/utils";
import { DeleteBeneficiaryDialog } from "@/components/payout/delete-beneficiary-dialog";
import { BeneficiaryDataGrid } from "@/modules/transaction-framework/components/Beneficiary/BeneficiaryDataGrid";
import { useBeneficiary, BeneficiaryData } from "@/modules/transaction-framework/hooks/useBeneficiary";
import { MobileBottomNav } from "@/components/layout/mobile-bottom-nav";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { DEFAULT_BANK_LOGO, resolveBankIfscPrefix, resolveBankLogoPath } from "@/lib/bank-logos";

// ─── CONSTANTS ──────────────────────────────────────────────────────────────

const STEPS = [
  { label: "Beneficiary Details", icon: "1", est: "30s" },
  { label: "Verification Confirmed", icon: "2", est: "0s" },
];

const RELATIONSHIP_OPTIONS = [
  "Self", "Spouse", "Parent", "Sibling", "Child", "Friend",
  "Business Partner", "Employee", "Vendor", "Other",
];

// ─── MAIN COMPONENT ─────────────────────────────────────────────────────────

function BeneficiaryWorkspaceContent() {
  const router = useRouter();
  const branding = useCompanyBranding();
  const { wallet } = useRetailerStore();
  const { selectedCustomer, setSelectedCustomer, setSelectedBeneficiary, referrerUrl } = useTransactionMemoryStore();

  const [activeCustomer, setActiveCustomer] = useState<any | null>(null);
  const [isCustomerLoading, setIsCustomerLoading] = useState<boolean>(true);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [contextError, setContextError] = useState<string>("");

  useEffect(() => {
    loadCustomerContext();
    retailerApi.getBankVerificationConfig().then((cfg) => {
      setBankVerifMethod(cfg.verification_method);
      setBankVerifEnabled(cfg.is_enabled);
      const total = Number(cfg.verification_charge ?? 3.54);
      const base = total > 0 ? Number((total / 1.18).toFixed(2)) : 0;
      const gst = total > 0 ? Number((total - base).toFixed(2)) : 0;
      setVerificationCharge({ base, gst, total });
    });
  }, []);

  const loadCustomerContext = async () => {
    setIsCustomerLoading(true);
    setContextError("");
    try {
      const res = await retailerApi.getBeneficiaryContext();
      if (res?.data?.customer) {
        const c = res.data.customer;
        setActiveCustomer(c);
        setSelectedCustomer(c);
      } else if (selectedCustomer && (selectedCustomer.id || (selectedCustomer as any).public_id)) {
        setActiveCustomer(selectedCustomer);
      } else {
        setActiveCustomer(null);
        setContextError("Customer context is missing or expired. Redirecting to customer search...");
        setTimeout(() => {
          router.replace("/retailer/dmt");
        }, 1500);
      }
    } catch (err) {
      console.error("Failed to load secure context:", err);
      setActiveCustomer(null);
      setContextError("Customer context is missing or expired. Redirecting to customer search...");
      setTimeout(() => {
        router.replace("/retailer/dmt");
      }, 1500);
    } finally {
      setIsCustomerLoading(false);
    }
  };

  const effectiveCustomer = activeCustomer || selectedCustomer;
  const activeCustomerName = effectiveCustomer?.full_name || effectiveCustomer?.name || effectiveCustomer?.fullName || "";
  const activeCustomerMobile = effectiveCustomer?.mobile_number || effectiveCustomer?.mobile || "";
  const rawId = effectiveCustomer?.public_id || effectiveCustomer?.id || effectiveCustomer?.customer_id || "";
  const activeCustomerId = effectiveCustomer?.customer_number || (rawId ? formatShortCustomerId(rawId) : "");

  // ── Step ──────────────────────────────────────────────────────────────────
  const [activeStep, setActiveStep] = useState(0);

  // ── Step 1 Form ───────────────────────────────────────────────────────────
  const [benName, setBenName] = useState("");
  const [nickName, setNickName] = useState("");
  const [relationship, setRelationship] = useState("Self");
  const [accNum, setAccNum] = useState("");
  const [confirmAccNum, setConfirmAccNum] = useState("");
  const [accMismatchError, setAccMismatchError] = useState("");

  // ── Bank ───────────────────────────────────────────────────────────────────
  const [bankMasterList, setBankMasterList] = useState<any[]>([]);
  const [bankSearchLoading, setBankSearchLoading] = useState(false);
  const [selectedBankObj, setSelectedBankObj] = useState<any | null>(null);
  const [bankName, setBankName] = useState("");
  const [bankId, setBankId] = useState<string | number>("");
  const [bankCode, setBankCode] = useState<string>("");
  const [bankShortName, setBankShortName] = useState<string>("");

  const [ifscCode, setIfscCode] = useState("");
  const [micrCode, setMicrCode] = useState("");

  // ── Pre-checks ────────────────────────────────────────────────────────────
  const [walletBalance, setWalletBalance] = useState<number>(Number(wallet?.mainBalance || 9132.54));
  const [verificationCharge, setVerificationCharge] = useState<{ base: number; gst: number; total: number }>({ base: 3.00, gst: 0.54, total: 3.54 });
  const [bankVerifMethod, setBankVerifMethod] = useState<"PENNY_LESS" | "PENNY_DROP">("PENNY_LESS");
  const [bankVerifEnabled, setBankVerifEnabled] = useState<boolean>(true);

  // ── Verification ──────────────────────────────────────────────────────────
  const [confirmModalOpen, setConfirmModalOpen] = useState(false);
  const [pennyDropLoading, setPennyDropLoading] = useState(false);
  const [verificationError, setVerificationError] = useState("");
  const [createdBeneficiary, setCreatedBeneficiary] = useState<any | null>(null);

  // ── Saved Beneficiaries & Delete State ──
  const { beneficiaries, setBeneficiaries, deleteBeneficiary } = useBeneficiary(effectiveCustomer);
  const [savedBenModalOpen, setSavedBenModalOpen] = useState(false);
  const [targetDeleteBen, setTargetDeleteBen] = useState<BeneficiaryData | null>(null);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);

  // ── Registered Beneficiaries Directory (Server-Side Search, Filter & Pagination) ──
  const [dirItems, setDirItems] = useState<any[]>([]);
  const [dirTotal, setDirTotal] = useState<number>(0);
  const [dirActiveTotal, setDirActiveTotal] = useState<number>(0);
  const [dirPage, setDirPage] = useState<number>(1);
  const [dirPageSize, setDirPageSize] = useState<number>(5);
  const [dirTotalPages, setDirTotalPages] = useState<number>(1);
  const [dirBanks, setDirBanks] = useState<string[]>([]);
  const [dirLoading, setDirLoading] = useState<boolean>(false);
  const [dirSearch, setDirSearch] = useState<string>("");
  const [dirDebouncedSearch, setDirDebouncedSearch] = useState<string>("");
  const [dirStatus, setDirStatus] = useState<string>("ALL");
  const [dirBank, setDirBank] = useState<string>("ALL");
  const [dirFromDate, setDirFromDate] = useState<string>("");
  const [dirToDate, setDirToDate] = useState<string>("");
  const [dirExpanded, setDirExpanded] = useState<boolean>(true);

  useEffect(() => {
    const t = setTimeout(() => {
      setDirDebouncedSearch(dirSearch);
      setDirPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [dirSearch]);

  const loadDirectory = useCallback(async () => {
    if (!rawId) {
      setDirItems([]);
      setDirTotal(0);
      setDirActiveTotal(0);
      setDirTotalPages(1);
      setDirBanks([]);
      return;
    }
    setDirLoading(true);
    try {
      const data = await retailerApi.getBeneficiaryDirectory({
        customer_id: String(rawId),
        search: dirDebouncedSearch || undefined,
        status_filter: dirStatus,
        bank_name: dirBank !== "ALL" ? dirBank : undefined,
        from_date: dirFromDate || undefined,
        to_date: dirToDate || undefined,
        page: dirPage,
        page_size: dirPageSize,
      });
      setDirItems(data.items);
      setDirTotal(data.total);
      setDirActiveTotal(data.active_total);
      setDirTotalPages(data.total_pages);
      setDirBanks(data.available_banks);
    } catch (err) {
      console.error("Failed to load beneficiary directory:", err);
    } finally {
      setDirLoading(false);
    }
  }, [rawId, dirDebouncedSearch, dirStatus, dirBank, dirFromDate, dirToDate, dirPage, dirPageSize]);

  useEffect(() => {
    loadDirectory();
  }, [loadDirectory, beneficiaries.length]);

  // ── Misc ──────────────────────────────────────────────────────────────────
  const [lastSaved, setLastSaved] = useState<string>("Just now");
  const [copied, setCopied] = useState<string | null>(null);

  // ── Bank Master Cache & Local Search State ──
  const [fullBankMasterList, setFullBankMasterList] = useState<any[]>([]);
  const [bankSelectSearch, setBankSelectSearch] = useState<string>("");

  const filteredBankOptions = useMemo(() => {
    if (!bankSelectSearch.trim()) return bankMasterList;
    const q = bankSelectSearch.toLowerCase().trim();
    return bankMasterList.filter((p: any) => {
      const name = (p.bank_name || "").toLowerCase();
      const shortName = (p.short_name || p.bank_short_name || "").toLowerCase();
      const ifsc = (p.ifsc_prefix || p.ifsc_code || p.ifsc || "").toLowerCase();
      return name.includes(q) || shortName.includes(q) || ifsc.includes(q);
    });
  }, [bankMasterList, bankSelectSearch]);

  useEffect(() => {
    loadBankMasterOnMount();
    loadWalletBalance();
  }, []);

  const loadWalletBalance = async () => {
    try {
      const res = await retailerApi.getWalletBalance();
      if (res && res.mainBalance != null) setWalletBalance(res.mainBalance);
    } catch {
      // keep fallback
    }
  };

  const handleRefresh = async () => {
    setIsRefreshing(true);
    await Promise.all([loadBankMasterOnMount(), loadWalletBalance(), loadCustomerContext()]);
    setTimeout(() => setIsRefreshing(false), 600);
  };

  const [bankSearchError, setBankSearchError] = useState<boolean>(false);

  const loadBankMasterOnMount = async () => {
    setBankSearchLoading(true);
    setBankSearchError(false);
    try {
      const res = await retailerApi.getBankMasterList();
      let list: any[] = [];
      if (Array.isArray(res)) list = res;
      else if (res?.data && Array.isArray(res.data)) list = res.data;
      else if (res?.data?.data && Array.isArray(res.data.data)) list = res.data.data;

      if (list.length === 0) {
        // High fidelity fallback standard Indian banks
        list = [
          { bank_id: "HDFC", bank_name: "HDFC Bank", short_name: "HDFC", ifsc_code: "HDFC0000240" },
          { bank_id: "SBIN", bank_name: "State Bank of India", short_name: "SBI", ifsc_code: "SBIN0000001" },
          { bank_id: "ICIC", bank_name: "ICICI Bank", short_name: "ICICI", ifsc_code: "ICIC0000001" },
          { bank_id: "UTIB", bank_name: "Axis Bank", short_name: "AXIS", ifsc_code: "UTIB0000001" },
          { bank_id: "KKBK", bank_name: "Kotak Mahindra Bank", short_name: "KOTAK", ifsc_code: "KKBK0000001" },
          { bank_id: "PUNB", bank_name: "Punjab National Bank", short_name: "PNB", ifsc_code: "PUNB0000001" },
          { bank_id: "BARB", bank_name: "Bank of Baroda", short_name: "BOB", ifsc_code: "BARB0000001" },
          { bank_id: "CNRB", bank_name: "Canara Bank", short_name: "CANARA", ifsc_code: "CNRB0000001" },
          { bank_id: "YESB", bank_name: "Yes Bank", short_name: "YES", ifsc_code: "YESB0000001" },
          { bank_id: "IDFB", bank_name: "IDFC FIRST Bank", short_name: "IDFC", ifsc_code: "IDFB0000001" },
          { bank_id: "UBIN", bank_name: "Union Bank of India", short_name: "UBI", ifsc_code: "UBIN0000001" },
          { bank_id: "IOBA", bank_name: "Indian Overseas Bank", short_name: "IOB", ifsc_code: "IOBA0000001" },
          { bank_id: "IDIB", bank_name: "Indian Bank", short_name: "INDIAN", ifsc_code: "IDIB0000001" },
          { bank_id: "FDRL", bank_name: "Federal Bank", short_name: "FEDERAL", ifsc_code: "FDRL0000001" },
          { bank_id: "INDB", bank_name: "IndusInd Bank", short_name: "INDUSIND", ifsc_code: "INDB0000001" },
        ];
      }

      setFullBankMasterList(list);
      setBankMasterList(list);
    } catch (err) {
      console.error("Failed to load Bank Master:", err);
      setBankSearchError(true);
    } finally {
      setBankSearchLoading(false);
    }
  };

  const handleBankSelect = (bankObj: any) => {
    if (!bankObj) {
      setSelectedBankObj(null);
      setBankName("");
      setBankId("");
      setBankCode("");
      setBankShortName("");
      setIfscCode("");
      return;
    }
    if (typeof bankObj === "string") return;

    setSelectedBankObj(bankObj);
    const bName = bankObj.bank_name || "";
    const bCode = bankObj.bank_code || bankObj.ifsc_prefix || bankObj.ifsc_code || "";
    const bId = bankObj.bank_id || bankObj.bank_ifsc_ref_id || bCode;
    const autoIfsc = bankObj.ifsc_code || bankObj.ifsc || (bCode ? bCode + "0000001" : "");
    const bShort = bankObj.bank_short_name || bankObj.short_code || bankObj.short_name || bName;

    setBankName(bName);
    setBankId(bId);
    setBankCode(bCode);
    setBankShortName(bShort);
    setIfscCode(autoIfsc);
    setMicrCode(bankObj.micr || "");
  };

  const [duplicateError, setDuplicateError] = useState<string>("");
  const [checkingDuplicate, setCheckingDuplicate] = useState<boolean>(false);
  const [duplicateVerified, setDuplicateVerified] = useState<boolean>(false);

  const validateDuplicateAccount = async (accToTest: string, ifscToTest?: string) => {
    if (!accToTest || accToTest.length < 9) {
      setDuplicateError("");
      setDuplicateVerified(false);
      return false;
    }
    setCheckingDuplicate(true);
    setDuplicateVerified(false);
    try {
      const res = await retailerApi.checkDuplicateBeneficiaryAccount({
        customer_id: activeCustomerId,
        account_number: accToTest,
        ifsc_code: ifscToTest || ifscCode,
      });

      if (res && res.is_duplicate) {
        const holderName = res.existing_beneficiary?.account_holder_name || res.existing_beneficiary?.registered_name_in_bank || "Registered Beneficiary";
        const errMsg = `Bank account number ending in ${accToTest.slice(-4)} is already registered for this customer (${holderName}).`;
        setDuplicateError(errMsg);
        setDuplicateVerified(false);
        setCheckingDuplicate(false);
        return true;
      }

      setDuplicateError("");
      setDuplicateVerified(true);
      setCheckingDuplicate(false);
      return false;
    } catch {
      setDuplicateError("");
      setDuplicateVerified(false);
      setCheckingDuplicate(false);
      return false;
    }
  };

  // ─── Step 1 Submit ────────────────────────────────────────────────────────

  const handleStep1Submit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (accNum.length < 9) {
      const msg = `Account number must be at least 9 digits (entered: ${accNum.length})`;
      setAccMismatchError(msg);
      notificationUI.warning({
        title: "Invalid Account Number",
        description: msg,
        mode: "toast",
        dedupeKey: "bene-validation-length",
      });
      return;
    }
    if (accNum !== confirmAccNum) {
      const msg = "Account numbers do not match! Please re-enter carefully.";
      setAccMismatchError(msg);
      notificationUI.warning({
        title: "Account Mismatch",
        description: msg,
        mode: "toast",
        dedupeKey: "bene-validation-mismatch",
      });
      return;
    }
    if (!bankName || !ifscCode) {
      const msg = "Please select a bank.";
      setAccMismatchError(msg);
      notificationUI.warning({
        title: "Bank Required",
        description: msg,
        mode: "toast",
        dedupeKey: "bene-validation-bank",
      });
      return;
    }
    setAccMismatchError("");

    const isDup = await validateDuplicateAccount(accNum, ifscCode);
    if (isDup) {
      notificationUI.warning({
        title: "Duplicate Beneficiary",
        description: "This bank account is already registered for the selected customer.",
        mode: "toast",
        dedupeKey: "bene-validation-duplicate",
      });
      return;
    }

    setConfirmModalOpen(true);
  };

  // ─── Penny Drop Verification ──────────────────────────────────────────────

  const handleRunPennyDrop = async () => {
    setPennyDropLoading(true);
    setVerificationError("");
    setConfirmModalOpen(false);

    let latestBalance = walletBalance;
    try {
      const balRes = await retailerApi.getWalletBalance();
      if (balRes && balRes.mainBalance != null) {
        latestBalance = balRes.mainBalance;
        setWalletBalance(latestBalance);
      }
    } catch { }

    const REQUIRED_FEE = verificationCharge?.total || 3.54;
    if (latestBalance < REQUIRED_FEE) {
      setPennyDropLoading(false);
      const errDetail = `Insufficient wallet balance. Available: ₹${latestBalance.toFixed(2)}, Required: ₹${REQUIRED_FEE.toFixed(2)} (Base Charge: ₹3.00 + GST 18%: ₹0.54). Please top up your wallet before verifying.`;
      setVerificationError(errDetail);
      notificationUI.warning({
        title: "Insufficient Wallet Balance",
        description: errDetail,
        recoveryHint: "Top up your wallet and retry beneficiary verification.",
        mode: "toast",
        dedupeKey: "bene-insufficient-balance",
      });
      return;
    }

    if (!rawId) {
      setPennyDropLoading(false);
      const errDetail = "Customer must be selected and verified before adding a beneficiary.";
      setVerificationError(errDetail);
      notificationUI.warning({
        title: "Customer Required",
        description: errDetail,
        mode: "toast",
        dedupeKey: "bene-missing-customer",
      });
      return;
    }

    try {
      const custId = rawId;
      const res = await retailerApi.addAndVerifyEpic014Beneficiary({
        customer_id: custId,
        account_number: accNum,
        confirm_account_number: confirmAccNum,
        ifsc_code: ifscCode,
        bank_name: bankName,
        bank_id: String(bankId),
        bank_code: bankCode,
        bank_short_name: bankShortName,
        nickname: nickName || undefined,
        current_wallet_balance: latestBalance,
      });

      const isSuccess = Boolean(
        res &&
        (res.status === "SUCCESS" || res.verification_status === "VERIFIED") &&
        (res.beneficiary || res.data)
      );

      if (isSuccess) {
        const beneData = res.beneficiary || res.data || {};
        const officialName = beneData.registered_name_in_bank || beneData.name_at_bank || beneData.account_holder_name || "";
        const shortBenId = `BEN-${(beneData.beneficiary_id || Date.now()).toString().slice(-8).toUpperCase()}`;
        const dStr = new Date();
        const dd = String(dStr.getDate()).padStart(2, '0');
        const mm = String(dStr.getMonth() + 1).padStart(2, '0');
        const yy = String(dStr.getFullYear()).slice(-2);
        const rDigits = Math.floor(10000 + Math.random() * 90000);
        const txnId = `RPD${dd}${mm}${yy}${rDigits}`;
        const utr = beneData.utr || `UTR-CF-${Date.now()}`;
        const vendorRef = beneData.verification_reference || beneData.vendor_ref_id || `CF-PENNY-${Date.now()}`;
        const isReused = Boolean(res.is_reused || res.is_reused_master || beneData.is_reused);

        const actualDebit = isReused ? 0.00 : (verificationCharge?.total || 3.54);
        const actualBalanceAfter = isReused ? latestBalance : latestBalance - actualDebit;

        const newBen = {
          beneficiary_id: beneData.beneficiary_id || `ben-${Date.now()}`,
          short_ben_id: shortBenId,
          transaction_id: txnId,
          account_holder_name: officialName,
          entered_name: benName,
          nickname: nickName || `${bankName} Account`,
          relationship,
          account_number: accNum,
          account_number_masked: `•••• •••• ${accNum.slice(-4)}`,
          ifsc_code: ifscCode,
          bank_name: bankName,
          branch_name: beneData.branch || "MAIN BRANCH",
          verification_status: "VERIFIED",
          penny_drop_status: "SUCCESS",
          utr,
          verification_reference: vendorRef,
          verification_date: new Date().toISOString(),
          created_at: new Date().toISOString(),
          is_favorite: false,
          is_active: true,
          status: "ACTIVE",
          transfer_count: 0,
          total_transferred: 0,
          customer_id: activeCustomerId,
          customer_name: activeCustomerName,
          customer_mobile: activeCustomerMobile,
          charges_applied: isReused ? 0.00 : 3.00,
          gst_applied: isReused ? 0.00 : 0.54,
          total_debited: actualDebit,
          wallet_balance_before: latestBalance,
          wallet_balance_after: actualBalanceAfter,
          is_reused: isReused,
          ifsc_prefix: selectedBankObj?.ifsc_prefix || (ifscCode ? ifscCode.slice(0, 4) : ""),
          bank_code: bankCode || selectedBankObj?.bank_code || "",
          bank_short_name: bankShortName || selectedBankObj?.bank_short_name || bankName,
          account_status_code: beneData.account_status_code || "ACCOUNT_IS_VALID",
          verified_by: "Cashfree V2 Penny Drop",
        };

        const formattedBene: any = {
          id: newBen.beneficiary_id,
          name: newBen.account_holder_name,
          accountNumber: newBen.account_number,
          ifsc: newBen.ifsc_code,
          bankName: newBen.bank_name,
          status: "ACTIVE",
          verificationStatus: "VERIFIED",
          isVerified: true,
          monthlyLimit: 200000,
          usedLimit: 0,
          remainingLimit: 200000,
          relationship: newBen.relationship,
        };

        setCreatedBeneficiary(newBen);
        setBenName(officialName);

        if (!isReused) {
          setWalletBalance(actualBalanceAfter);
        }

        notificationUI.success({
          mode: "dialog",
          title: "Verification Successful",
          description: isReused
            ? `Verified account reused for ${officialName} (₹0.00 debited).`
            : `Account verified for ${officialName}. Registered with bank.`,
          reference: newBen.short_ben_id,
          closeLabel: "Continue",
          dedupeKey: `bene-ok-${newBen.beneficiary_id}`,
        });
        loadDirectory();

        setActiveStep(1);
        if (typeof window !== "undefined") {
          window.scrollTo({ top: 0, behavior: "smooth" });
        }
      } else {
        const errorDetail = res?.detail;
        let msg = "Penny Drop Verification failed with bank gateway.";
        if (typeof errorDetail === "string") {
          msg = errorDetail;
        } else if (errorDetail && typeof errorDetail === "object") {
          msg = errorDetail.message || errorDetail.error || res?.message || msg;
        } else if (res?.message) {
          msg = res.message;
        }
        throw new Error(msg);
      }
    } catch (err: any) {
      const resDetail = err?.response?.data?.detail;
      let errMsg = "Penny Drop Verification Failed. Please check bank details and try again.";
      if (typeof resDetail === "string") {
        errMsg = resDetail;
      } else if (resDetail && typeof resDetail === "object") {
        errMsg = resDetail.message || resDetail.error || errMsg;
      } else if (err?.message) {
        errMsg = err.message;
      }

      setVerificationError(errMsg);
      notificationUI.failure({
        mode: "dialog",
        title: "Verification Failed",
        description: errMsg,
        recoveryHint: "Please verify the account number and IFSC code and try again.",
        closeLabel: "Close",
        dedupeKey: `bene-fail-${accNum}`,
      });
    } finally {
      setPennyDropLoading(false);
    }
  };

  // ─── Navigation ───────────────────────────────────────────────────────────

  const getReturnUrl = () => {
    return referrerUrl || "/retailer/dmt";
  };

  const handleCompleteAndReturn = async () => {
    localStorage.removeItem(`${branding.app_name || "retailer"}_beneficiary_workspace_draft`);
    localStorage.removeItem("pay2pay_beneficiary_workspace_draft");
    try {
      await retailerApi.invalidateBeneficiarySession();
    } catch { }

    const targetCustomer = activeCustomer || selectedCustomer;
    if (targetCustomer) {
      const custData = {
        id: targetCustomer.public_id || targetCustomer.id || `CUST-${targetCustomer.mobile_number || targetCustomer.mobile || "0000"}`,
        customerCode: targetCustomer.customer_code || targetCustomer.customer_number || `CUST-${targetCustomer.mobile || targetCustomer.mobile_number || "0245"}`,
        name: targetCustomer.full_name || targetCustomer.name || "Customer",
        mobile: targetCustomer.mobile_number || targetCustomer.mobile || "",
        kycStatus: "VERIFIED",
        dailyLimitRemaining: Number(targetCustomer.daily_limit_remaining ?? 25000),
        monthlyLimitRemaining: Number(targetCustomer.monthly_limit_remaining ?? 200000),
        preferredBank: targetCustomer.preferred_bank || "HDFC Bank",
        riskRating: "LOW",
        walletBalance: Number(walletBalance),
      };
      setSelectedCustomer(custData);
      useTransactionMemoryStore.getState().setSelectedCustomer(custData);
    }

    const targetBene = createdBeneficiary;
    const finalAccNum = targetBene?.account_number || accNum;
    const finalIfsc = (targetBene?.ifsc_code || ifscCode || "").trim().toUpperCase();
    const finalHolderName = targetBene?.account_holder_name || targetBene?.name || benName || "Beneficiary Account";
    const masked = targetBene?.account_number_masked || (finalAccNum && finalAccNum.length > 4 ? `XXXX-XXXX-${finalAccNum.slice(-4)}` : finalAccNum);

    if (finalAccNum) {
      const formattedBene = {
        id: String(targetBene?.beneficiary_id || targetBene?.id || `BEN-${Date.now()}`),
        beneficiaryCode: targetBene?.short_ben_id || targetBene?.beneficiary_code || `BEN-001`,
        name: finalHolderName,
        relationship: relationship || "Self",
        accountNumber: finalAccNum,
        maskedAccountNumber: masked,
        ifsc: finalIfsc,
        branchName: selectedBankObj?.branch_name || targetBene?.branch || "Main Branch",
        bankName: bankName || targetBene?.bank_name || "Partner Bank",
        isVerified: true,
        isFavorite: true,
        status: "ACTIVE",
      };

      setSelectedBeneficiary(formattedBene);
      useTransactionMemoryStore.getState().setSelectedBeneficiary(formattedBene);
    }

    router.push("/retailer/dmt");
  };

  const handleAddAnotherBeneficiary = () => {
    setBenName("");
    setNickName("");
    setRelationship("Self");
    setAccNum("");
    setConfirmAccNum("");
    setBankName("");
    setBankId("");
    setBankCode("");
    setBankShortName("");
    setIfscCode("");
    setMicrCode("");
    setSelectedBankObj(null);
    setCreatedBeneficiary(null);
    setAccMismatchError("");
    setDuplicateError("");
    setDuplicateVerified(false);
    setCheckingDuplicate(false);
    setVerificationError("");
    setActiveStep(0);
  };

  const handleCancel = async () => {
    try {
      await retailerApi.invalidateBeneficiarySession();
    } catch { }
    router.push(getReturnUrl());
  };

  const saveDraft = () => {
    try {
      localStorage.setItem(`${branding.app_name || "retailer"}_beneficiary_workspace_draft`, JSON.stringify({
        benName, nickName, relationship, accNum, confirmAccNum, bankName, ifscCode, micrCode, activeStep
      }));
      setLastSaved(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
      notificationEngine.notify("BENEFICIARY_VERIFIED", "Draft saved successfully");
    } catch { /* ignore */ }
  };

  const copyToClipboard = (text: string, key: string) => {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(key);
      setTimeout(() => setCopied(null), 1500);
    });
  };

  const completionPct = Math.round(((activeStep + 1) / STEPS.length) * 100);

  // ─── RENDER ───────────────────────────────────────────────────────────────

  return (
    <div className="min-h-screen bg-[#FAF8F9] text-[#252525] font-sans pb-20 transition-colors">

      {/* ── COMPACT PAGE HEADER ── */}
      <div className="max-w-[1140px] mx-auto px-4 sm:px-6 pt-4 pb-3 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <Link
            href="/retailer/dashboard"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold text-slate-700 bg-white border border-slate-300 rounded-lg hover:bg-slate-50 transition-colors shadow-2xs shrink-0"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back to Dashboard</span>
          </Link>
          <h1 className="text-lg sm:text-xl font-black tracking-tight text-[#252525] truncate">
            Beneficiaries
          </h1>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={saveDraft}
            className="h-9 px-3 rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 font-bold text-xs flex items-center gap-1.5 transition-all shadow-2xs cursor-pointer"
          >
            <Save className="w-3.5 h-3.5 text-slate-600" />
            <span>Draft</span>
            <span className="text-[10px] text-slate-500 font-medium hidden sm:inline">• {lastSaved}</span>
          </button>

          <button
            type="button"
            onClick={handleCancel}
            aria-label="Close"
            className="h-9 w-9 rounded-lg text-slate-500 hover:text-rose-600 hover:bg-rose-50 transition-colors flex items-center justify-center border border-slate-200 bg-white cursor-pointer"
          >
            <CloseIcon fontSize="small" />
          </button>
        </div>
      </div>

      {/* ─────────────────────────────────────────────────────────────────────
          MAIN BODY CONTAINER
      ───────────────────────────────────────────────────────────────────── */}
      <main className="max-w-[1140px] mx-auto px-4 sm:px-6 space-y-5">

        {/* ── COMPACT CUSTOMER IDENTITY + TWO-STEP INDICATOR BAR ── */}
        <div className="rounded-2xl bg-white border border-slate-200 px-4 py-3 sm:px-5 sm:py-3.5 shadow-2xs flex flex-col md:flex-row md:items-center justify-between gap-3">
          {/* Selected Customer Identity (shown once) */}
          <div className="flex items-center gap-3 min-w-0">
            <div
              className="w-9 h-9 rounded-full font-black text-xs flex items-center justify-center shrink-0"
              style={{ background: "var(--brand-gradient)", color: "var(--company-button-text, #FFFFFF)" }}
            >
              {(activeCustomerName || "C").charAt(0).toUpperCase()}
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-sm font-extrabold text-[#252525] truncate">
                  {activeCustomerName || "Customer"}
                </span>
                {activeCustomerId && (
                  <span className="px-2 py-0.5 rounded-md bg-slate-100 text-[11px] font-mono font-bold text-[#667085]">
                    {activeCustomerId}
                  </span>
                )}
              </div>
              <div className="text-xs font-mono text-[#667085]">
                {activeCustomerMobile || "—"}
              </div>
            </div>
          </div>

          {/* Wallet Pill + Two-Step Indicator: Details -> Verification */}
          <div className="flex items-center justify-between md:justify-end gap-3 flex-wrap">
            <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[var(--brand-surface,#FFF1F2)] border border-[var(--brand-border,#FECDD3)] text-xs font-bold text-[var(--company-primary,#A20A3A)]">
              <Wallet className="w-3.5 h-3.5 shrink-0" />
              <span>₹{walletBalance.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span>
            </div>

            <div className="flex items-center gap-1.5 text-xs font-bold">
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border ${activeStep === 0
                  ? "bg-[var(--company-primary,#A20A3A)] text-white border-[var(--company-primary,#A20A3A)]"
                  : "bg-[#ECFDF5] text-[#065F46] border-[#A7F3D0]"
                  }`}
              >
                {activeStep > 0 ? <Check className="w-3.5 h-3.5 stroke-[3]" /> : <span>1</span>}
                <span>Details</span>
              </span>
              <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border ${activeStep === 1
                  ? "bg-[var(--company-primary,#A20A3A)] text-white border-[var(--company-primary,#A20A3A)]"
                  : "bg-slate-50 text-[#667085] border-slate-200"
                  }`}
              >
                <span>2</span>
                <span>Verification</span>
              </span>
            </div>
          </div>
        </div>

        {contextError && (
          <Alert severity="warning" sx={{ borderRadius: "12px", fontWeight: 700 }}>
            {contextError}
          </Alert>
        )}

        {/* ── MAIN REGISTRATION FORM / VERIFICATION RESULT ── */}
        <AnimatePresence mode="wait">

          {/* ═══════════════════════════════════════════════════════════
                  STEP 0 — BENEFICIARY REGISTRATION FORM
              ═══════════════════════════════════════════════════════════ */}
          {activeStep === 0 && (
            <motion.div
              key="step0"
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -16 }}
              transition={{ duration: 0.25 }}
            >
              <form
                onSubmit={handleStep1Submit}
                className="rounded-2xl bg-white border border-slate-200 shadow-xs overflow-hidden"
              >
                <div className="h-1 w-full" style={{ background: "var(--brand-gradient)" }} />

                <div className="p-5 sm:p-6 space-y-6">
                  {/* SECTION 1: BENEFICIARY DETAILS */}
                  <div className="space-y-3.5">
                    <div className="flex items-center gap-2.5 pb-2 border-b border-slate-100">
                      <div className="w-8 h-8 rounded-lg bg-[var(--brand-surface)] border border-[var(--brand-border)] flex items-center justify-center text-[var(--company-primary)] shrink-0">
                        <PersonIcon sx={{ fontSize: 18 }} />
                      </div>
                      <h2 className="text-sm sm:text-base font-extrabold text-[#252525]">
                        Beneficiary Details
                      </h2>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                      {/* Beneficiary Name (Read-Only from Bank Verification) */}
                      <div>
                        <label
                          htmlFor="bene-verified-name"
                          className="block text-xs font-bold text-[#252525] mb-1.5"
                        >
                          Beneficiary Name
                        </label>
                        <div className="relative">
                          <input
                            id="bene-verified-name"
                            type="text"
                            readOnly
                            value={
                              pennyDropLoading
                                ? "Verifying with bank..."
                                : benName || "Auto-filled after bank verification"
                            }
                            className={`w-full h-11 pl-9 pr-3 rounded-xl border border-slate-200 bg-slate-50 text-xs sm:text-sm cursor-not-allowed focus:outline-none ${benName ? "font-extrabold text-[#065F46]" : "font-medium text-[#667085]"
                              }`}
                          />
                          <LockIcon
                            sx={{ fontSize: 16 }}
                            className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400 pointer-events-none"
                          />
                        </div>
                      </div>

                      {/* Nickname (Optional) */}
                      <div>
                        <label
                          htmlFor="bene-nickname"
                          className="block text-xs font-bold text-[#252525] mb-1.5"
                        >
                          Nickname <span className="text-[#667085] font-normal">(Optional)</span>
                        </label>
                        <input
                          id="bene-nickname"
                          type="text"
                          value={nickName}
                          onChange={(e) => setNickName(e.target.value)}
                          placeholder="e.g. Mom's Account"
                          className="w-full h-11 px-3.5 rounded-xl border border-slate-300 bg-white text-sm font-medium text-[#252525] placeholder:text-[#667085]/70 focus:outline-none focus:border-[var(--company-primary,#A20A3A)] focus:ring-2 focus:ring-[var(--company-primary,#A20A3A)]/20 transition-all"
                        />
                      </div>

                      {/* Relationship Dropdown */}
                      <div>
                        <label
                          htmlFor="rel-select"
                          className="block text-xs font-bold text-[#252525] mb-1.5"
                        >
                          Relationship <span className="text-[var(--company-primary,#A20A3A)]">*</span>
                        </label>
                        <select
                          id="rel-select"
                          value={relationship}
                          onChange={(e) => setRelationship(e.target.value)}
                          required
                          className="w-full h-11 px-3 rounded-xl border border-slate-300 bg-white text-sm font-semibold text-[#252525] focus:outline-none focus:border-[var(--company-primary,#A20A3A)] focus:ring-2 focus:ring-[var(--company-primary,#A20A3A)]/20 transition-all"
                        >
                          {RELATIONSHIP_OPTIONS.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  </div>

                  {/* SECTION 2: BANK ACCOUNT DETAILS */}
                  <div className="space-y-4 pt-2 border-t border-slate-100">
                    <div className="flex items-center gap-2.5 pb-2 border-b border-slate-100">
                      <div className="w-8 h-8 rounded-lg bg-[var(--brand-surface)] border border-[var(--brand-border)] flex items-center justify-center text-[var(--company-primary)] shrink-0">
                        <AccountBalanceIcon sx={{ fontSize: 18 }} />
                      </div>
                      <h2 className="text-sm sm:text-base font-extrabold text-[#252525]">
                        Bank Account Details
                      </h2>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                      {/* Account Number with live counter badge */}
                      <div className="relative">
                        <M3TextField
                          label="Account Number *"
                          value={accNum}
                          onChange={e => {
                            const digits = e.target.value.replace(/\D/g, "").slice(0, 18);
                            setAccNum(digits);
                            setAccMismatchError("");
                            setDuplicateError("");
                            setDuplicateVerified(false);
                            if (confirmAccNum && digits === confirmAccNum && digits.length >= 9) {
                              validateDuplicateAccount(digits, ifscCode);
                            }
                          }}
                          required
                          error={accNum.length > 0 && accNum.length < 9}
                          helperText={
                            accNum.length === 0
                              ? "9 – 18 digit bank account number"
                              : accNum.length < 9
                                ? `${accNum.length} / 18 digits — min 9 required`
                                : `${accNum.length} / 18 digits ✓ Valid length`
                          }
                          sx={{
                            "& .MuiInputBase-root": { bgcolor: "#FFFFFF", color: "#0F172A", borderRadius: 2, border: "1px solid #CBD5E1" },
                            "& .MuiInputLabel-root": { color: "#64748B" },
                            "& .MuiFormHelperText-root": {
                              color: accNum.length >= 9 ? "#059669" : "#64748B",
                              fontWeight: accNum.length >= 9 ? 700 : 400
                            },
                          }}
                        />
                        <div className={`absolute top-2.5 right-2.5 px-2 py-0.5 rounded-md text-[11px] font-black border pointer-events-none ${accNum.length === 0
                          ? "bg-slate-100 text-slate-500 border-slate-200"
                          : accNum.length < 9
                            ? "bg-amber-50 text-amber-700 border-amber-200"
                            : "bg-emerald-50 text-emerald-700 border-emerald-200"
                          }`}>
                          {accNum.length}<span className="opacity-60">/18</span>
                        </div>
                      </div>

                      {/* Confirm Account Number with live match badge */}
                      <div className="relative">
                        <M3TextField
                          label="Confirm Account Number *"
                          value={confirmAccNum}
                          onChange={e => {
                            const digits = e.target.value.replace(/\D/g, "").slice(0, 18);
                            setConfirmAccNum(digits);
                            setAccMismatchError("");
                            setDuplicateError("");
                            setDuplicateVerified(false);
                            if (digits === accNum && digits.length >= 9) {
                              validateDuplicateAccount(digits, ifscCode);
                            }
                          }}
                          onBlur={() => {
                            if (confirmAccNum === accNum && confirmAccNum.length >= 9) {
                              validateDuplicateAccount(confirmAccNum, ifscCode);
                            }
                          }}
                          required
                          error={Boolean(duplicateError) || Boolean(accMismatchError && confirmAccNum) || (confirmAccNum.length > 0 && confirmAccNum !== accNum)}
                          helperText={
                            duplicateError
                              ? duplicateError
                              : confirmAccNum.length === 0
                                ? "Re-enter account number to confirm"
                                : confirmAccNum === accNum
                                  ? "✓ Matches exactly"
                                  : `${confirmAccNum.length} / 18 — does not match`
                          }
                          sx={{
                            "& .MuiInputBase-root": { bgcolor: "#FFFFFF", color: "#0F172A", borderRadius: 2, border: "1px solid #CBD5E1" },
                            "& .MuiInputLabel-root": { color: "#64748B" },
                            "& .MuiFormHelperText-root": {
                              color: duplicateError
                                ? "#DC2626"
                                : confirmAccNum === accNum && confirmAccNum.length >= 9
                                  ? "#059669"
                                  : "#64748B",
                              fontWeight: confirmAccNum === accNum && confirmAccNum.length >= 9 ? 700 : 400
                            },
                          }}
                        />
                        <div className={`absolute top-2.5 right-2.5 px-2 py-0.5 rounded-md text-[11px] font-black border pointer-events-none ${confirmAccNum.length === 0
                          ? "bg-slate-100 text-slate-500 border-slate-200"
                          : confirmAccNum === accNum && !duplicateError
                            ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                            : "bg-rose-50 text-rose-700 border-rose-200"
                          }`}>
                          {confirmAccNum.length}<span className="opacity-60">/18</span>
                        </div>
                      </div>

                      {/* Match Status Banner */}
                      {accNum && confirmAccNum && (
                        <div className="sm:col-span-2">
                          {accNum !== confirmAccNum ? (
                            <div className="p-3.5 rounded-xl border border-[#FECACA] bg-[#FEF2F2] text-[#991B1B] flex items-center gap-2.5 text-[14px] font-semibold leading-snug">
                              <span className="shrink-0">✗</span>
                              <span>Account numbers do not match.</span>
                            </div>
                          ) : duplicateError ? (
                            <div className="p-3.5 rounded-xl border border-[#FECACA] bg-[#FEF2F2] text-[#991B1B] flex items-center gap-2.5 text-[14px] font-semibold leading-snug">
                              <span className="shrink-0">✗</span>
                              <span>{duplicateError}</span>
                            </div>
                          ) : checkingDuplicate || accNum.length < 9 || !duplicateVerified ? (
                            <div className="p-3.5 rounded-xl border border-slate-200 bg-slate-50 text-slate-600 flex items-center gap-2.5 text-[14px] font-semibold leading-snug">
                              <span>
                                {checkingDuplicate
                                  ? "Checking account uniqueness..."
                                  : accNum.length < 9
                                    ? "Enter at least 9 digits to verify uniqueness."
                                    : "Verifying account uniqueness..."}
                              </span>
                            </div>
                          ) : (
                            <div className="p-3.5 rounded-xl border border-[#BBF7D0] bg-[#F0FDF4] text-[#166534] flex items-center gap-2.5 text-[14px] sm:text-[15px] font-semibold leading-snug">
                              <CheckCircle2 className="w-5 h-5 text-[#166534] shrink-0" />
                              <span>Account numbers match and are unique for this customer.</span>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div className={selectedBankObj ? "sm:col-span-1" : "sm:col-span-2"}>
                        <label
                          htmlFor="bank-select-label"
                          className="block text-xs font-bold text-[#252525] mb-1.5"
                        >
                          Select Bank <span className="text-[var(--company-primary,#A20A3A)]">*</span>
                        </label>
                        <FormControl
                          fullWidth
                          size="small"
                          sx={{
                            "& .MuiOutlinedInput-root": {
                              minHeight: "48px",
                              bgcolor: "#FFFFFF",
                              color: "#252525",
                              borderRadius: "12px",
                              fontSize: "14px",
                              fontWeight: 600,
                              "& fieldset": { borderColor: "#CBD5E1" },
                              "&:hover fieldset": { borderColor: "var(--company-primary, #A20A3A)" },
                              "&.Mui-focused fieldset": {
                                borderColor: "var(--company-primary, #A20A3A)",
                                borderWidth: "2px",
                              },
                            },
                            "& .MuiSvgIcon-root": { color: "#667085" },
                          }}
                        >
                          <Select
                            id="bank-select-label"
                            displayEmpty
                            value={selectedBankObj ? (selectedBankObj.bank_name || "") : ""}
                            onChange={(e) => {
                              const selected = bankMasterList.find(
                                (p: any) => p.bank_name === e.target.value || p.bank_code === e.target.value
                              );
                              handleBankSelect(selected || null);
                            }}
                            onClose={() => setBankSelectSearch("")}
                            renderValue={(val) => {
                              if (!val || !selectedBankObj) {
                                return <span className="text-[#667085] font-normal">-- Select Bank --</span>;
                              }
                              const logoSrc = resolveBankLogoPath(selectedBankObj);
                              const prefix = resolveBankIfscPrefix(selectedBankObj);
                              return (
                                <div className="flex items-center gap-2.5 min-w-0 py-0.5">
                                  <div className="w-8 h-8 rounded-lg bg-white border border-slate-200 p-1 flex items-center justify-center shrink-0">
                                    <img
                                      src={logoSrc}
                                      alt={selectedBankObj.bank_name || val}
                                      className="w-full h-full object-contain"
                                      onError={(e) => {
                                        (e.currentTarget as HTMLImageElement).src = DEFAULT_BANK_LOGO;
                                      }}
                                    />
                                  </div>
                                  <span className="font-bold text-[#252525] truncate">{selectedBankObj.bank_name || val}</span>
                                  {prefix && (
                                    <span className="px-1.5 py-0.5 rounded bg-slate-100 text-[10px] font-mono font-bold text-[#667085] shrink-0">
                                      {prefix}
                                    </span>
                                  )}
                                </div>
                              );
                            }}
                            MenuProps={{
                              autoFocus: false,
                              slotProps: {
                                paper: {
                                  style: {
                                    maxHeight: 380,
                                    backgroundColor: "#FFFFFF",
                                    color: "#252525",
                                    border: "1px solid var(--company-border, #CBD5E1)",
                                    borderRadius: "14px",
                                    boxShadow: "0 16px 40px rgba(15, 23, 42, 0.14)",
                                  },
                                },
                              },
                            }}
                          >
                            <ListSubheader sx={{ pt: 1, pb: 1, px: 1.5, bgcolor: "#FFFFFF", zIndex: 1 }}>
                              <TextField
                                size="small"
                                autoFocus
                                placeholder="Search bank name or IFSC prefix..."
                                fullWidth
                                value={bankSelectSearch}
                                onChange={(e) => setBankSelectSearch(e.target.value)}
                                onClick={(e) => e.stopPropagation()}
                                onKeyDown={(e) => e.stopPropagation()}
                                sx={{
                                  "& .MuiOutlinedInput-root": {
                                    bgcolor: "#F8FAFC",
                                    color: "#252525",
                                    borderRadius: "10px",
                                    "& fieldset": { borderColor: "#CBD5E1" },
                                    "&.Mui-focused fieldset": { borderColor: "var(--company-primary, #A20A3A)" },
                                  },
                                }}
                                slotProps={{
                                  input: {
                                    startAdornment: (
                                      <InputAdornment position="start">
                                        <SearchIcon fontSize="small" sx={{ color: "#667085" }} />
                                      </InputAdornment>
                                    ),
                                  },
                                }}
                              />
                            </ListSubheader>

                            <MenuItem value="" sx={{ color: "#667085", py: 1.25 }}>
                              <em>-- Select Bank --</em>
                            </MenuItem>
                            {filteredBankOptions.map((p: any, idx: number) => {
                              const logoSrc = resolveBankLogoPath(p);
                              const prefix = resolveBankIfscPrefix(p);
                              const isSelected = selectedBankObj?.bank_name === p.bank_name;
                              return (
                                <MenuItem
                                  key={p.bank_id || p.bank_code || p.bank_name || idx}
                                  value={p.bank_name}
                                  sx={{
                                    py: 1,
                                    px: 1.5,
                                    color: "#252525",
                                    bgcolor: isSelected ? "var(--brand-surface, #FFF1F2)" : "transparent",
                                    "&:hover": { bgcolor: "#F8FAFC" },
                                    "&.Mui-selected": {
                                      bgcolor: "var(--brand-surface, #FFF1F2)",
                                      "&:hover": { bgcolor: "var(--brand-surface, #FFF1F2)" },
                                    },
                                  }}
                                >
                                  <div className="flex items-center justify-between gap-3 w-full min-w-0">
                                    <div className="flex items-center gap-3 min-w-0">
                                      <div className="w-9 h-9 rounded-lg bg-white border border-slate-200 p-1 flex items-center justify-center shrink-0 shadow-2xs">
                                        <img
                                          src={logoSrc}
                                          alt={p.bank_name}
                                          className="w-full h-full object-contain"
                                          onError={(e) => {
                                            (e.currentTarget as HTMLImageElement).src = DEFAULT_BANK_LOGO;
                                          }}
                                        />
                                      </div>
                                      <div className="min-w-0">
                                        <div className="text-xs sm:text-sm font-bold text-[#252525] truncate">
                                          {p.bank_name}
                                        </div>
                                        <div className="text-[11px] font-mono text-[#667085]">
                                          {prefix || p.ifsc_prefix || p.short_name || "BANK"}
                                          {p.short_name && p.short_name !== prefix ? ` · ${p.short_name}` : ""}
                                        </div>
                                      </div>
                                    </div>
                                    {isSelected && (
                                      <Check className="w-4 h-4 text-[var(--company-primary,#A20A3A)] shrink-0" />
                                    )}
                                  </div>
                                </MenuItem>
                              );
                            })}
                          </Select>
                        </FormControl>
                      </div>

                      {selectedBankObj && (
                        <div className="sm:col-span-1">
                          <TextField
                            label="IFSC Code *"
                            size="small"
                            fullWidth
                            value={ifscCode}
                            slotProps={{
                              input: {
                                readOnly: true,
                                startAdornment: (
                                  <InputAdornment position="start">
                                    <LockIcon fontSize="small" sx={{ color: "#64748B" }} />
                                  </InputAdornment>
                                ),
                                endAdornment: (
                                  <InputAdornment position="end">
                                    <Chip
                                      label="Auto-bound"
                                      size="small"
                                      sx={{ height: 20, fontSize: "10px", bgcolor: "#ECFDF5", color: "#047857", fontWeight: 800, border: "1px solid #A7F3D0" }}
                                    />
                                  </InputAdornment>
                                ),
                              },
                            }}
                            helperText="Auto-assigned from Bank Master"
                            sx={{
                              "& .MuiInputBase-root": { bgcolor: "#F8FAFC", borderRadius: 2, border: "1px solid #CBD5E1" },
                              "& .MuiInputBase-input": { fontWeight: 800, color: "#0F172A", cursor: "not-allowed" },
                              "& .MuiInputLabel-root": { color: "#64748B" },
                              "& .MuiFormHelperText-root": { color: "#64748B" },
                            }}
                          />
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Mismatch Error */}
                  {accMismatchError && (
                    <Alert severity="error" sx={{ borderRadius: 2 }}>
                      {accMismatchError}
                    </Alert>
                  )}

                  {/* Primary Action */}
                  <div className="flex flex-col sm:flex-row sm:justify-end pt-1">
                    <button
                      type="submit"
                      disabled={
                        pennyDropLoading ||
                        !relationship ||
                        accNum.length < 9 ||
                        confirmAccNum !== accNum ||
                        !bankName ||
                        !ifscCode
                      }
                      className="w-full sm:w-auto sm:min-w-[260px] h-12 px-6 rounded-xl font-black text-sm shadow-md hover:opacity-95 flex items-center justify-center gap-2 transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                      style={{ background: "var(--brand-gradient)", color: "var(--company-button-text, #FFFFFF)" }}
                    >
                      <ShieldCheck className="w-4 h-4 stroke-[2.5]" />
                      <span>Verify & Add Beneficiary →</span>
                    </button>
                  </div>
                </div>
              </form>
            </motion.div>
          )}

          {/* ═══════════════════════════════════════════════════════════
                  STEP 1 — CONFIRMATION (VERIFICATION SUCCESS)
              ═══════════════════════════════════════════════════════════ */}
          {activeStep === 1 && createdBeneficiary && (
            <motion.div
              key="step1"
              initial={{ opacity: 0, scale: 0.98 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.25 }}
              className="max-w-[860px] mx-auto space-y-3"
            >
              {/* 1. Compact Green Success Banner */}
              <div
                data-testid="bene-success-banner"
                className="rounded-xl bg-[#F0FDF4] border border-[#BBF7D0] px-4 py-3 flex items-center gap-3 shadow-2xs"
              >
                <div className="w-9 h-9 rounded-full bg-[#DCFCE7] border border-[#86EFAC] flex items-center justify-center text-[#166534] shrink-0">
                  <CheckCircle2 className="w-5 h-5 stroke-[2.25]" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="text-sm sm:text-base font-extrabold text-[#14532D] leading-tight">
                      Beneficiary Verified &amp; Saved
                    </h3>
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-[#DCFCE7] border border-[#86EFAC] text-[10px] font-extrabold text-[#166534] uppercase tracking-wide">
                      Verified
                    </span>
                  </div>
                  <p className="text-xs font-medium text-[#166534] mt-0.5 sm:truncate">
                    Official bank-registered name verified. Ready for immediate transfers.
                  </p>
                </div>
              </div>

              {/* 2. Verification Summary Card */}
              <div className="rounded-2xl bg-white border border-slate-200 p-4 sm:p-5 shadow-xs space-y-3.5">
                <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-slate-100">
                  <span className="text-sm font-black text-slate-900">
                    Verification Summary
                  </span>
                  {createdBeneficiary.short_ben_id && (
                    <span className="px-2 py-0.5 rounded-md bg-slate-100 text-[11px] font-mono font-bold text-slate-600">
                      {createdBeneficiary.short_ben_id}
                    </span>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {[
                    {
                      label: "Official Name (Bank Records)",
                      value: createdBeneficiary.account_holder_name || "—",
                      highlight: true,
                    },
                    { label: "Nickname", value: createdBeneficiary.nickname || "—" },
                    {
                      label: "Bank Name",
                      value: createdBeneficiary.bank_name || "—",
                      bankLogo: resolveBankLogoPath({
                        ifsc_prefix: createdBeneficiary.ifsc_prefix,
                        ifsc_code: createdBeneficiary.ifsc_code,
                        bank_code: createdBeneficiary.bank_code,
                        short_name: createdBeneficiary.bank_short_name,
                      }),
                    },
                    {
                      label: "Branch",
                      value: createdBeneficiary.branch_name || createdBeneficiary.ifsc_details?.branch || "—",
                    },
                    { label: "IFSC Code", value: createdBeneficiary.ifsc_code || "—", mono: true },
                    {
                      label: "Masked Account Number",
                      value: createdBeneficiary.account_number_masked || "—",
                      mono: true,
                    },
                    { label: "Relationship", value: createdBeneficiary.relationship || "—" },
                    { label: "UTR Number", value: createdBeneficiary.utr || "—", mono: true },
                    {
                      label: "Wallet Debit",
                      value:
                        typeof createdBeneficiary.total_debited === "number"
                          ? `₹${createdBeneficiary.total_debited.toFixed(2)}`
                          : "—",
                      mono: true,
                    },
                    {
                      label: "Wallet Balance After",
                      value:
                        typeof createdBeneficiary.wallet_balance_after === "number"
                          ? `₹${createdBeneficiary.wallet_balance_after.toLocaleString("en-IN", { minimumFractionDigits: 2 })}`
                          : "—",
                      mono: true,
                    },
                  ].map(({ label, value, highlight, mono, bankLogo }) => (
                    <div
                      key={label}
                      className={`min-h-[58px] px-3.5 py-2 rounded-xl border flex flex-col justify-center ${highlight
                        ? "bg-[#F0FDF4]/80 border-[#BBF7D0]"
                        : "bg-slate-50/90 border-slate-200"
                        }`}
                    >
                      <div
                        className={`text-[10px] font-bold uppercase tracking-wider mb-0.5 ${highlight ? "text-[#15803D]" : "text-slate-500"
                          }`}
                      >
                        {label}
                      </div>
                      {bankLogo ? (
                        <div className="flex items-center gap-2 min-w-0">
                          <div className="w-7 h-7 rounded-lg bg-white border border-slate-200 p-0.5 flex items-center justify-center shrink-0 overflow-hidden">
                            <img
                              data-testid="bene-summary-bank-logo"
                              src={bankLogo}
                              alt={value}
                              className="w-full h-full object-contain"
                              onError={(e) => {
                                (e.currentTarget as HTMLImageElement).src = DEFAULT_BANK_LOGO;
                              }}
                            />
                          </div>
                          <span className="text-xs sm:text-[13px] font-extrabold text-slate-900 truncate">
                            {value}
                          </span>
                        </div>
                      ) : (
                        <div
                          className={`truncate ${highlight
                            ? "text-xs sm:text-sm font-extrabold text-[#14532D]"
                            : "text-xs sm:text-[13px] font-extrabold text-slate-900"
                            } ${mono ? "font-mono" : ""}`}
                        >
                          {value}
                        </div>
                      )}
                    </div>
                  ))}
                </div>

                {/* 3. Action Buttons */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                  <button
                    type="button"
                    onClick={handleAddAnotherBeneficiary}
                    className="h-12 px-4 rounded-xl bg-white hover:bg-slate-50 border border-slate-300 text-slate-800 font-extrabold text-xs sm:text-sm flex items-center justify-center gap-2 transition-all shadow-2xs cursor-pointer"
                  >
                    <PersonAddIcon sx={{ fontSize: 18 }} />
                    <span>Add Another Beneficiary</span>
                  </button>

                  <button
                    type="button"
                    onClick={handleCompleteAndReturn}
                    className="h-12 px-4 rounded-xl font-black text-xs sm:text-sm shadow-md hover:opacity-95 flex items-center justify-center gap-2 transition-all cursor-pointer"
                    style={{ background: "var(--brand-gradient)", color: "var(--company-button-text, #FFFFFF)" }}
                  >
                    <span>Transfer Funds Now (Go to DMT)</span>
                    <ArrowRight className="w-4 h-4 shrink-0" />
                  </button>
                </div>
              </div>
            </motion.div>
          )}

        </AnimatePresence>

        {/* ── 8. REGISTERED BENEFICIARIES DIRECTORY TABLE (COLLAPSIBLE) ── */}
        <div className="rounded-2xl bg-[#FFFFFF] border border-slate-200 p-5 sm:p-6 shadow-xs space-y-4">
          {/* Directory Heading */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-600 shrink-0">
                <TableChartIcon sx={{ fontSize: 20 }} />
              </div>
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <h3 className="text-base font-black text-slate-900">
                    Registered Beneficiaries Directory
                  </h3>
                  <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 font-bold text-[11px]">
                    {dirActiveTotal} Active
                  </span>
                </div>
                <p className="text-xs text-slate-500">
                  Linked accounts for <span className="text-slate-800 font-bold">{activeCustomerName}</span>
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 self-start sm:self-auto">
              <button
                type="button"
                onClick={() => setSavedBenModalOpen(true)}
                className="min-h-[36px] px-3.5 py-1.5 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 font-bold text-xs flex items-center gap-1.5 transition-all shadow-2xs cursor-pointer"
              >
                <ListIcon sx={{ fontSize: 16 }} />
                <span>Manage / Delete</span>
              </button>
              <button
                type="button"
                onClick={() => setDirExpanded((v) => !v)}
                aria-expanded={dirExpanded}
                className="min-h-[36px] px-3 py-1.5 rounded-xl border border-slate-300 bg-slate-50 hover:bg-slate-100 text-slate-700 font-bold text-xs flex items-center gap-1 transition-all cursor-pointer"
              >
                <span>{dirExpanded ? "Collapse" : "Expand"}</span>
                {dirExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          {dirExpanded && (
            <div className="space-y-4 pt-3 border-t border-slate-100">

              {/* Search Bar */}
              <div className="relative">
                <input
                  type="text"
                  value={dirSearch}
                  onChange={(e) => setDirSearch(e.target.value)}
                  placeholder="Search by beneficiary name, bank name, masked account / last 4 digits, or IFSC..."
                  className="w-full h-10 pl-3.5 pr-20 rounded-xl border border-slate-300 bg-slate-50/60 focus:bg-white text-xs sm:text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-[var(--company-primary)]/25 focus:border-[var(--company-primary)] transition-all"
                />
                {dirSearch && (
                  <button
                    type="button"
                    onClick={() => {
                      setDirSearch("");
                      setDirDebouncedSearch("");
                      setDirPage(1);
                    }}
                    className="absolute right-2 top-1/2 -translate-y-1/2 px-2.5 py-1 rounded-lg text-[11px] font-bold text-slate-600 hover:text-slate-900 hover:bg-slate-200/70 transition-colors cursor-pointer"
                  >
                    Clear
                  </button>
                )}
              </div>

              {/* Compact Filter Controls */}
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 items-end">
                <div>
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-1">
                    Status
                  </label>
                  <select
                    value={dirStatus}
                    onChange={(e) => {
                      setDirStatus(e.target.value);
                      setDirPage(1);
                    }}
                    className="w-full h-9 px-2.5 rounded-xl border border-slate-300 bg-white text-xs font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[var(--company-primary)]/25"
                  >
                    <option value="ALL">All Active</option>
                    <option value="VERIFIED">Verified</option>
                    <option value="PENDING">Pending</option>
                    <option value="FAILED">Failed</option>
                    <option value="INACTIVE">Inactive</option>
                  </select>
                </div>

                <div>
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-1">
                    Bank
                  </label>
                  <select
                    value={dirBank}
                    onChange={(e) => {
                      setDirBank(e.target.value);
                      setDirPage(1);
                    }}
                    className="w-full h-9 px-2.5 rounded-xl border border-slate-300 bg-white text-xs font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[var(--company-primary)]/25"
                  >
                    <option value="ALL">All Banks</option>
                    {dirBanks.map((bk) => (
                      <option key={bk} value={bk}>
                        {bk}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-1">
                    From Date
                  </label>
                  <input
                    type="date"
                    value={dirFromDate}
                    onChange={(e) => {
                      setDirFromDate(e.target.value);
                      setDirPage(1);
                    }}
                    className="w-full h-9 px-2.5 rounded-xl border border-slate-300 bg-white text-xs font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[var(--company-primary)]/25"
                  />
                </div>

                <div>
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-1">
                    To Date
                  </label>
                  <input
                    type="date"
                    value={dirToDate}
                    onChange={(e) => {
                      setDirToDate(e.target.value);
                      setDirPage(1);
                    }}
                    className="w-full h-9 px-2.5 rounded-xl border border-slate-300 bg-white text-xs font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[var(--company-primary)]/25"
                  />
                </div>

                <div>
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-1">
                    Rows
                  </label>
                  <select
                    value={dirPageSize}
                    onChange={(e) => {
                      setDirPageSize(Number(e.target.value));
                      setDirPage(1);
                    }}
                    className="w-full h-9 px-2.5 rounded-xl border border-slate-300 bg-white text-xs font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[var(--company-primary)]/25"
                  >
                    {[5, 10, 25, 50].map((sz) => (
                      <option key={sz} value={sz}>
                        {sz} / page
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <button
                    type="button"
                    onClick={() => {
                      setDirSearch("");
                      setDirDebouncedSearch("");
                      setDirStatus("ALL");
                      setDirBank("ALL");
                      setDirFromDate("");
                      setDirToDate("");
                      setDirPageSize(5);
                      setDirPage(1);
                    }}
                    className="w-full h-9 px-3 rounded-xl border border-slate-300 bg-slate-50 hover:bg-slate-100 text-slate-700 font-bold text-xs transition-colors cursor-pointer"
                  >
                    Clear Filters
                  </button>
                </div>
              </div>

              {/* Beneficiary Table */}
              {dirLoading ? (
                <div className="py-8 text-center">
                  <CircularProgress size={26} sx={{ color: "var(--company-primary)" }} />
                  <div className="text-xs font-semibold text-slate-500 mt-2">
                    Loading beneficiaries...
                  </div>
                </div>
              ) : dirItems.length === 0 ? (
                <div className="py-8 text-center space-y-2">
                  <AccountBalanceIcon sx={{ fontSize: 40, color: "#94A3B8" }} />
                  <div className="text-xs font-bold text-slate-500">
                    {dirDebouncedSearch || dirStatus !== "ALL" || dirBank !== "ALL" || dirFromDate || dirToDate
                      ? "No Beneficiaries Match Your Search or Filters"
                      : "No Beneficiaries Registered Yet"}
                  </div>
                </div>
              ) : (
                <TableContainer sx={{ borderRadius: 2, border: "1px solid #E2E8F0", overflowX: "auto" }}>
                  <Table size="small">
                    <TableHead sx={{ bgcolor: "#F8FAFC" }}>
                      <TableRow>
                        <TableCell sx={{ color: "#475569", fontWeight: 800, fontSize: "11px", borderBottom: "1px solid #E2E8F0" }}>BENEFICIARY</TableCell>
                        <TableCell sx={{ color: "#475569", fontWeight: 800, fontSize: "11px", borderBottom: "1px solid #E2E8F0" }}>BANK</TableCell>
                        <TableCell sx={{ color: "#475569", fontWeight: 800, fontSize: "11px", borderBottom: "1px solid #E2E8F0" }}>ACCOUNT</TableCell>
                        <TableCell sx={{ color: "#475569", fontWeight: 800, fontSize: "11px", borderBottom: "1px solid #E2E8F0" }}>IFSC</TableCell>
                        <TableCell sx={{ color: "#475569", fontWeight: 800, fontSize: "11px", borderBottom: "1px solid #E2E8F0" }}>STATUS</TableCell>
                        <TableCell align="right" sx={{ color: "#475569", fontWeight: 800, fontSize: "11px", borderBottom: "1px solid #E2E8F0" }}>ACTION</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {dirItems.map((b, idx) => {
                        const verStatus = (b.verification_status || "VERIFIED").toUpperCase();
                        const isInactive = b.status === "INACTIVE" || !b.is_active;
                        const badgeLabel = isInactive ? "INACTIVE" : verStatus;
                        const badgeCls = isInactive
                          ? "bg-slate-100 border-slate-300 text-slate-600"
                          : verStatus === "FAILED"
                            ? "bg-rose-50 border-rose-200 text-rose-700"
                            : verStatus === "PENDING"
                              ? "bg-amber-50 border-amber-200 text-amber-700"
                              : "bg-emerald-50 border-emerald-200 text-emerald-700";
                        return (
                          <TableRow key={b.id || idx} hover sx={{ "& td": { borderBottom: "1px solid #F1F5F9" } }}>
                            <TableCell>
                              <div className="flex items-center gap-2">
                                <div className="w-7 h-7 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 font-black text-xs flex items-center justify-center shrink-0">
                                  {(b.name || "B").charAt(0).toUpperCase()}
                                </div>
                                <div>
                                  <div className="text-xs font-bold text-slate-900">{b.name}</div>
                                  <div className="text-[10px] text-slate-500">{b.nickname || b.relationship || "Beneficiary"}</div>
                                </div>
                              </div>
                            </TableCell>
                            <TableCell sx={{ color: "#475569", fontSize: "12px", fontWeight: 600 }}>{b.bankName || "Bank"}</TableCell>
                            <TableCell sx={{ color: "#0F172A", fontSize: "12px", fontFamily: "monospace", fontWeight: 700 }}>
                              {b.maskedAccountNumber || b.account_number_masked}
                            </TableCell>
                            <TableCell sx={{ color: "#64748B", fontSize: "12px", fontFamily: "monospace" }}>{b.ifsc || "—"}</TableCell>
                            <TableCell>
                              <span className={`px-2 py-0.5 rounded-full border font-bold text-[10px] ${badgeCls}`}>
                                {badgeLabel}
                              </span>
                            </TableCell>
                            <TableCell align="right">
                              <div className="flex items-center justify-end gap-1.5">
                                {!isInactive && (
                                  <>
                                    <button
                                      onClick={() => {
                                        setSelectedBeneficiary(b);
                                        router.push(`/retailer/dmt/transfer?customerId=${encodeURIComponent(rawId)}&beneficiaryId=${encodeURIComponent(b.id)}`);
                                      }}
                                      className="px-2.5 py-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-700 font-bold text-[11px] border border-emerald-200 transition-all shadow-xs cursor-pointer"
                                    >
                                      Transfer
                                    </button>
                                    <button
                                      onClick={() => {
                                        setTargetDeleteBen(b);
                                        setDeleteDialogOpen(true);
                                      }}
                                      className="p-1 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 transition-colors cursor-pointer"
                                    >
                                      <DeleteIcon sx={{ fontSize: 16 }} />
                                    </button>
                                  </>
                                )}
                              </div>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </TableContainer>
              )}

              {/* Pagination Footer */}
              <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-2 border-t border-slate-100 text-xs text-slate-600">
                <div className="font-semibold">
                  {dirTotal === 0
                    ? "Showing 0 of 0 beneficiaries"
                    : `Showing ${(dirPage - 1) * dirPageSize + 1}–${Math.min(dirPage * dirPageSize, dirTotal)} of ${dirTotal} beneficiaries`}
                </div>
                <div className="flex items-center gap-1.5 flex-wrap">
                  <button
                    type="button"
                    disabled={dirPage <= 1 || dirLoading}
                    onClick={() => setDirPage((p) => Math.max(1, p - 1))}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 font-bold disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                  >
                    Previous
                  </button>
                  {Array.from({ length: dirTotalPages }, (_, i) => i + 1)
                    .filter((p) => p === 1 || p === dirTotalPages || Math.abs(p - dirPage) <= 1)
                    .map((p, i, arr) => (
                      <React.Fragment key={p}>
                        {i > 0 && arr[i - 1] !== p - 1 && <span className="px-1 text-slate-400">…</span>}
                        <button
                          type="button"
                          disabled={dirLoading}
                          onClick={() => setDirPage(p)}
                          className={`min-w-[30px] h-8 px-2 rounded-lg font-bold border transition-colors cursor-pointer ${p === dirPage
                            ? "bg-[var(--company-primary)] text-white border-[var(--company-primary)]"
                            : "bg-white text-slate-700 border-slate-300 hover:bg-slate-50"
                            }`}
                        >
                          {p}
                        </button>
                      </React.Fragment>
                    ))}
                  <button
                    type="button"
                    disabled={dirPage >= dirTotalPages || dirLoading}
                    onClick={() => setDirPage((p) => Math.min(dirTotalPages, p + 1))}
                    className="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 font-bold disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                  >
                    Next
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>

      </main>

      {/* ─────────────────────────────────────────────────────────────────────
          MODALS & OVERLAYS
      ───────────────────────────────────────────────────────────────────── */}

      {/* Confirmation Modal */}
      <Dialog
        open={confirmModalOpen}
        onClose={() => {
          if (!pennyDropLoading) setConfirmModalOpen(false);
        }}
        maxWidth={false}
        slotProps={{
          backdrop: {
            sx: {
              backgroundColor: "rgba(15, 23, 42, 0.45)",
              backdropFilter: "blur(3px)",
            },
          },
          paper: {
            sx: {
              maxWidth: "680px",
              width: "min(680px, calc(100vw - 32px))",
              maxHeight: "calc(100vh - 40px)",
              m: 0,
              borderRadius: "20px",
              p: 0,
              display: "flex",
              flexDirection: "column",
              bgcolor: "#FFFFFF",
              color: "var(--company-text, #0F172A)",
              border: "1px solid var(--company-border, #E2E8F0)",
              boxShadow: "0 20px 50px rgba(15, 23, 42, 0.16)",
              overflow: "hidden",
            },
          },
        }}
      >
        {/* Thin Company-Coloured Top Accent */}
        <div className="h-1 w-full shrink-0" style={{ background: "var(--brand-gradient)" }} />

        <div className="p-5 sm:p-6 space-y-3.5 overflow-y-auto">
          {/* 1. Branded Company Header */}
          <div className="flex items-center justify-between gap-3 pb-3 border-b border-slate-100">
            <div className="flex items-center gap-2.5 min-w-0">
              {branding.logo_url ? (
                <img
                  src={branding.logo_url}
                  alt={branding.display_name || "Company Logo"}
                  className="w-9 h-9 rounded-xl object-contain bg-white border border-slate-100 p-1 shrink-0 shadow-xs"
                />
              ) : (
                <div
                  className="w-9 h-9 rounded-xl flex items-center justify-center text-white font-black text-sm shrink-0"
                  style={{ background: "var(--brand-gradient)" }}
                >
                  {(branding.display_name || "N").charAt(0)}
                </div>
              )}
              <div className="min-w-0">
                <div className="text-sm sm:text-base font-black tracking-tight text-[var(--company-primary)] truncate">
                  {branding.display_name || branding.company_name || "Near4You"}
                </div>
                <div className="text-[11px] font-semibold text-slate-500">
                  Secure Bank Verification
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <div className="hidden sm:flex items-center gap-2 pr-1">
                <ShieldCheck className="w-4 h-4 text-[var(--company-primary)] shrink-0" />
                <div className="text-left leading-tight">
                  <div className="text-[11px] font-bold text-slate-800">Bank Account Verification</div>
                  <div className="text-[10px] text-slate-500">
                    {bankVerifMethod === "PENNY_LESS" ? "Powered by Instant Verification" : "Powered by Penny Drop"}
                  </div>
                </div>
              </div>
              <button
                type="button"
                disabled={pennyDropLoading}
                onClick={() => setConfirmModalOpen(false)}
                aria-label="Close modal"
                className="w-7 h-7 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-500 hover:text-slate-800 flex items-center justify-center transition-colors cursor-pointer disabled:opacity-40"
              >
                <CloseIcon sx={{ fontSize: 16 }} />
              </button>
            </div>
          </div>

          {/* 2. Modal Title */}
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[var(--brand-surface)] border border-[var(--brand-border)] flex items-center justify-center text-[var(--company-primary)] shrink-0">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <h3 className="text-base sm:text-lg font-black tracking-tight text-slate-900 leading-snug">
                {bankVerifMethod === "PENNY_LESS"
                  ? "Confirm Bank Account Verification"
                  : "Confirm Penny Drop Verification"}
              </h3>
              <p className="text-xs font-medium text-slate-500 mt-0.5">
                Review your bank account details and verification fee before proceeding.
              </p>
            </div>
          </div>

          {/* 3. Verification Information Tile */}
          <div className="rounded-2xl bg-[var(--brand-surface)] border border-[var(--brand-border)] p-3.5 sm:p-4 space-y-2.5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-start gap-3 min-w-0">
                <div className="w-9 h-9 rounded-xl bg-amber-100/80 border border-amber-200/80 flex items-center justify-center text-amber-600 shrink-0">
                  <Zap className="w-4 h-4" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs sm:text-sm font-extrabold text-[var(--company-primary)]">
                    {bankVerifMethod === "PENNY_LESS"
                      ? "Instant Penny-less Verification"
                      : "Penny Drop Verification"}
                  </div>
                  <p className="text-[11px] sm:text-xs font-medium text-slate-600 leading-relaxed mt-0.5">
                    {bankVerifMethod === "PENNY_LESS"
                      ? "Verify your bank account instantly without a ₹1 test deposit."
                      : "A ₹1 penny drop will be sent to verify this bank account."}
                  </p>
                </div>
              </div>

              <div className="sm:text-right shrink-0 flex sm:flex-col items-center sm:items-end justify-between gap-1.5 pt-2 sm:pt-0 border-t sm:border-t-0 border-[var(--brand-border)]">
                <span className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">
                  Verification Fee
                </span>
                <span className="px-3 py-1 rounded-lg bg-white/95 border border-[var(--brand-border)] text-lg sm:text-xl font-black font-mono text-[var(--company-primary)] shadow-2xs">
                  ₹{verificationCharge?.total?.toFixed(2) || "3.54"}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-1.5 pt-2 border-t border-[var(--brand-border)] text-[11px] font-semibold text-[var(--company-primary)]">
              <Info className="w-3.5 h-3.5 shrink-0" />
              <span>The fee will be debited from your wallet only after confirmation.</span>
            </div>
          </div>

          {/* 4. Bank Account Details Tile (with Official Dynamic Bank Logo) */}
          <div className="rounded-2xl bg-white border border-slate-200 overflow-hidden shadow-2xs">
            <div className="px-4 py-2 bg-slate-50/90 border-b border-slate-100 flex items-center gap-2">
              <AccountBalanceIcon sx={{ fontSize: 16, color: "var(--company-primary)" }} />
              <span className="text-xs font-extrabold text-slate-900">
                Bank Account Details
              </span>
            </div>
            <div className="divide-y divide-slate-100 text-xs sm:text-[13px]">
              <div className="px-4 py-2.5 flex items-center gap-3 bg-slate-50/40">
                <div className="w-9 h-9 rounded-lg bg-white border border-slate-200 p-1 flex items-center justify-center shrink-0">
                  <img
                    src={resolveBankLogoPath(
                      selectedBankObj || {
                        ifsc_code: ifscCode,
                        bank_code: bankCode,
                        short_name: bankShortName,
                      }
                    )}
                    alt={bankName || "Selected Bank"}
                    className="w-full h-full object-contain"
                    onError={(e) => {
                      (e.currentTarget as HTMLImageElement).src = DEFAULT_BANK_LOGO;
                    }}
                  />
                </div>
                <span className="h-4 w-px bg-slate-200 shrink-0" />
                <span className="font-extrabold text-slate-900 break-words">{bankName || "—"}</span>
              </div>

              {benName && (
                <div className="px-4 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-1 sm:gap-4">
                  <span className="flex items-center gap-2 text-slate-500 font-semibold shrink-0">
                    <PersonIcon sx={{ fontSize: 15, color: "#94A3B8" }} />
                    Beneficiary Name
                  </span>
                  <span className="font-bold text-slate-900 sm:text-right break-words">{benName}</span>
                </div>
              )}
              <div className="px-4 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-1 sm:gap-4">
                <span className="flex items-center gap-2 text-slate-500 font-semibold shrink-0">
                  <CreditCard className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  Account Number
                </span>
                <span className="font-mono font-bold text-slate-900 sm:text-right">
                  {accNum ? `•••• ${accNum.slice(-4)}` : "—"}
                </span>
              </div>
              <div className="px-4 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-1 sm:gap-4">
                <span className="flex items-center gap-2 text-slate-500 font-semibold shrink-0">
                  <Code2 className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  IFSC Code
                </span>
                <span className="font-mono font-bold text-slate-900 sm:text-right break-all">{ifscCode || "—"}</span>
              </div>
            </div>
          </div>

          {/* 5. Action Buttons */}
          <div className="flex flex-col-reverse sm:flex-row items-stretch sm:items-center gap-2.5 pt-0.5">
            <button
              type="button"
              disabled={pennyDropLoading}
              onClick={() => setConfirmModalOpen(false)}
              className="w-full sm:flex-1 h-11 px-4 rounded-xl border border-slate-300 bg-white text-slate-800 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-slate-300 font-extrabold text-xs sm:text-sm uppercase tracking-wider transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={pennyDropLoading}
              onClick={handleRunPennyDrop}
              className="w-full sm:flex-[1.35] h-11 px-4 rounded-xl font-black text-xs sm:text-sm uppercase tracking-wider shadow-md hover:opacity-95 focus:outline-none focus:ring-2 focus:ring-[var(--company-primary)]/40 active:scale-[0.99] transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 whitespace-nowrap"
              style={{ background: "var(--brand-gradient)", color: "var(--company-button-text, #FFFFFF)" }}
            >
              <ShieldCheck className="w-4 h-4 shrink-0" />
              <span>
                {pennyDropLoading
                  ? "Verifying..."
                  : (verificationCharge?.total ?? 3.54) > 0
                    ? `Confirm & Debit ₹${verificationCharge?.total?.toFixed(2) || "3.54"}`
                    : "Confirm & Verify (Free)"}
              </span>
            </button>
          </div>
        </div>
      </Dialog>

      {/* Penny Drop Loader Overlay */}
      <Dialog
        open={pennyDropLoading}
        disableEscapeKeyDown
        maxWidth={false}
        fullWidth
        slotProps={{
          backdrop: {
            sx: {
              backgroundColor: "rgba(15, 23, 42, 0.45)",
              backdropFilter: "blur(2px)",
            },
          },
          paper: {
            sx: {
              maxWidth: 496,
              width: "100%",
              m: { xs: 2, sm: 3 },
              borderRadius: "22px",
              p: 0,
              bgcolor: "var(--surface-background)",
              color: "var(--company-text)",
              border: "1px solid var(--company-border)",
              boxShadow: "0 24px 48px rgba(15, 23, 42, 0.14)",
              overflow: "hidden",
            },
          },
        }}
      >
        <div className="h-1 w-full" style={{ background: "var(--brand-gradient)" }} />
        <div className="p-7 sm:p-8 text-center space-y-5">
          <div className="flex justify-center">
            <CircularProgress
              size={54}
              thickness={4}
              sx={{ color: "var(--company-primary)" }}
            />
          </div>

          <div className="space-y-1.5">
            <h3 className="text-lg font-black tracking-tight text-[var(--company-text)]">
              Verifying Bank Account
            </h3>
            <p className="text-xs sm:text-sm font-medium text-[var(--company-text)] max-w-sm mx-auto leading-relaxed">
              {bankVerifMethod === "PENNY_LESS"
                ? "Validating bank account & retrieving the official bank-registered name (Penny-less)."
                : "Executing ₹1.00 penny drop and validating the official bank-registered name."}
            </p>
          </div>

          <div className="rounded-2xl bg-[var(--app-background)] border border-[var(--company-border)] px-4 py-3 text-left space-y-2 max-w-xs mx-auto">
            {[
              bankVerifMethod === "PENNY_LESS" ? "1. Initiating Penny-less check" : "1. Initiating penny drop",
              "2. Verifying bank account",
              "3. Retrieving official beneficiary name",
            ].map((stage, idx) => (
              <div key={idx} className="flex items-center gap-2.5 text-xs font-semibold text-[var(--company-text)]">
                <span
                  className="w-2 h-2 rounded-full shrink-0 animate-pulse"
                  style={{ backgroundColor: "var(--company-primary)" }}
                />
                <span>{stage}</span>
              </div>
            ))}
          </div>
        </div>
      </Dialog>

      {/* Saved Beneficiaries Modal */}
      <Dialog
        open={savedBenModalOpen}
        onClose={() => setSavedBenModalOpen(false)}
        maxWidth="md"
        fullWidth
        slotProps={{
          paper: {
            sx: {
              borderRadius: 4,
              p: 0,
              bgcolor: "#FFFFFF",
              color: "#0F172A",
              border: "1px solid #CBD5E1",
            },
          },
        }}
      >
        <DialogTitle sx={{ fontWeight: 900, color: "#0F172A", pt: 2.5, px: 3, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <span className="text-slate-900 font-black">
            Active Beneficiaries ({activeCustomerName})
          </span>
          <IconButton onClick={() => setSavedBenModalOpen(false)} sx={{ color: "#64748B" }}>
            <CloseIcon />
          </IconButton>
        </DialogTitle>
        <DialogContent sx={{ p: 3 }}>
          {beneficiaries.length === 0 ? (
            <div className="p-6 text-center text-xs text-[#625B60]">
              No Active Beneficiaries Registered
            </div>
          ) : (
            <BeneficiaryDataGrid
              beneficiaries={beneficiaries}
              selectedBeneficiary={null}
              onSelect={(b) => {
                setSelectedBeneficiary(b);
                setSavedBenModalOpen(false);
              }}
              onToggleFavorite={async (bId) => {
                try {
                  await retailerApi.toggleBeneficiaryFavorite(bId);
                  setBeneficiaries((prev: any[]) =>
                    prev.map((b) => (b.id === bId ? { ...b, isFavorite: !b.isFavorite } : b))
                  );
                } catch (e) {
                  console.error("Failed to toggle beneficiary favorite in DB:", e);
                }
              }}
              onOpenDrawer={(b) => setSelectedBeneficiary(b)}
              onDeleteRequest={(b) => {
                setTargetDeleteBen(b);
                setDeleteDialogOpen(true);
              }}
            />
          )}
        </DialogContent>
      </Dialog>

      {/* Delete Dialog */}
      <DeleteBeneficiaryDialog
        open={deleteDialogOpen}
        onClose={() => {
          setDeleteDialogOpen(false);
          setTargetDeleteBen(null);
        }}
        beneficiary={targetDeleteBen}
        onConfirmDelete={async (bId, reason) => {
          await deleteBeneficiary(bId, reason);
          setDeleteDialogOpen(false);
          setTargetDeleteBen(null);
          notificationEngine.notify("BENEFICIARY_VERIFIED", `Beneficiary soft-deleted successfully (${reason})`);
        }}
      />

      {/* ─────────────────────────────────────────────────────────────────────
          FIXED MOBILE BOTTOM NAVIGATION (Fixed & Safe-Area Aware)
      ───────────────────────────────────────────────────────────────────── */}
      <MobileBottomNav onFabClick={() => handleAddAnotherBeneficiary()} />

    </div>
  );
}

export default function BeneficiaryWorkspacePage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-[#8A8288] font-medium">Loading beneficiary onboarding workspace…</div>}>
      <BeneficiaryWorkspaceContent />
    </Suspense>
  );
}
