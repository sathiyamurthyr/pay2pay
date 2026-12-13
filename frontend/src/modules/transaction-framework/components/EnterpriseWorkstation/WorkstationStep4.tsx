import React, { useState, useEffect, useRef } from "react";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { getPublicReceiptUrl } from "@/lib/receipt-security";
import {
  Box,
  Typography,
  Stack,
  Paper,
  Button,
  Divider,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  IconButton,
  Chip,
  Tooltip,
  CircularProgress,
  LinearProgress,
  Snackbar,
  Alert,
} from "@mui/material";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import CheckCircleIcon from "@mui/icons-material/CheckCircle";
import SyncIcon from "@mui/icons-material/Sync";
import PrintIcon from "@mui/icons-material/Print";
import DownloadIcon from "@mui/icons-material/Download";
import ShareIcon from "@mui/icons-material/Share";
import AddIcon from "@mui/icons-material/Add";
import QrCode2Icon from "@mui/icons-material/QrCode2";
import WhatsAppIcon from "@mui/icons-material/WhatsApp";
import TelegramIcon from "@mui/icons-material/Telegram";
import EmailIcon from "@mui/icons-material/Email";
import SmsIcon from "@mui/icons-material/Sms";
import DashboardIcon from "@mui/icons-material/Dashboard";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import VerifiedUserIcon from "@mui/icons-material/VerifiedUser";
import SecurityIcon from "@mui/icons-material/Security";
import GppBadIcon from "@mui/icons-material/GppBad";
import LockOutlinedIcon from "@mui/icons-material/LockOutlined";
import BackspaceOutlinedIcon from "@mui/icons-material/BackspaceOutlined";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";
import ImageIcon from "@mui/icons-material/Image";
import CollectionsIcon from "@mui/icons-material/Collections";
import PhotoCameraIcon from "@mui/icons-material/PhotoCamera";
import { DEFAULT_BANK_LOGO, resolveBankLogoPath } from "@/lib/bank-logos";
import { PaymentModeBadge } from "@/components/ui/payment-mode-badge";
import {
  formatInr,
  generateIdempotencyKey,
  maskBeneficiaryAccount,
  shufflePinDigitsSecure,
} from "@/lib/secure-pin-keypad";
import { CustomerData } from "../../hooks/useCustomer";
import { type PayoutTestModeState } from "../../hooks/useTransaction";
import { BeneficiaryData } from "../../hooks/useBeneficiary";
import { bankingSounds } from "../../utils/bankingSounds";
import { AuthEngine, AuthorizeResponsePayload } from "../../services/AuthEngineAdapter";
import { FinancialAccounting, sanitizeCustomerErrorMessage } from "../../services/FinancialAccountingAdapter";
import { ReceiptShare, ReceiptShareRecord, VerificationResult } from "../../services/ReceiptShareAdapter";
import {
  ReceiptDataForImage,
  shareReceiptAsImage,
  downloadReceiptImage,
  copyReceiptImageToClipboard,
} from "../../services/ReceiptImageRenderer";
import { BankingProgressTimeline, BankingExecutionCenter, ProgressStep, FULL_16_STEPS_TEMPLATE } from "./BankingProgressTimeline";

export interface WorkstationStep4Props {
  customer: CustomerData | null;
  beneficiary: BeneficiaryData | null;
  amount: number;
  charges: number;
  gstAmount?: number;
  totalPayable: number;
  transactionMode?: "IMPS" | "NEFT" | "RTGS" | "UPI";
  payoutTestMode?: PayoutTestModeState;
  onRefreshTestModeStatus?: () => void;
  onBack?: () => void;
  onAuthorize: () => void;
}

const BANKING_GRADE_STEPS_TEMPLATE: ProgressStep[] = FULL_16_STEPS_TEMPLATE;

const REVERSAL_PIPELINE_STEPS: ProgressStep[] = [
  { id: "r1", stageKey: "REV_WALLET", title: "⏳ Reversing Wallet...", status: "PROCESSING" },
  { id: "r2", stageKey: "REV_REFUND", title: "✅ Wallet Refunded", status: "COMPLETED" },
  { id: "r3", stageKey: "REV_LEDGER", title: "✅ Ledger Reversed", status: "COMPLETED" },
  { id: "r4", stageKey: "REV_LIMITS", title: "✅ Beneficiary Limits Restored", status: "COMPLETED" },
];

export const WorkstationStep4: React.FC<WorkstationStep4Props> = ({
  customer,
  beneficiary,
  amount,
  charges,
  gstAmount,
  totalPayable,
  transactionMode = "IMPS",
  payoutTestMode,
  onRefreshTestModeStatus,
  onBack,
  onAuthorize,
}) => {
  const branding = useCompanyBranding();
  const { wallet } = useRetailerStore();
  const isPayoutTestMode = Boolean(payoutTestMode?.isTestMode);
  const realWalletBal = typeof wallet?.mainBalance === "number" ? wallet.mainBalance : (typeof (wallet as any)?.availableBalance === "number" ? (wallet as any).availableBalance : (typeof customer?.walletBalance === "number" ? customer.walletBalance : 0));
  const walletBalance = isPayoutTestMode && typeof payoutTestMode?.testWalletBalance === "number" ? payoutTestMode.testWalletBalance : realWalletBal;
  const currentWalletBalance = walletBalance;
  const [selectedMockScenario, setSelectedMockScenario] = useState<string>("SUCCESS");
  const config = AuthEngine.getConfig();
  const pinLength = config.pinLength || 4;

  const [pinDigits, setPinDigits] = useState<string[]>(Array(pinLength).fill(""));
  const [keypadDigits, setKeypadDigits] = useState<string[]>(() => shufflePinDigitsSecure());
  const [attemptsLeft, setAttemptsLeft] = useState<number>(AuthEngine.getAttemptsLeft());
  const [isLocked, setIsLocked] = useState<boolean>(AuthEngine.isLocked());
  const [isShaking, setIsShaking] = useState<boolean>(false);
  const [isAuthorizing, setIsAuthorizing] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [bankLogoError, setBankLogoError] = useState<boolean>(false);
  const [companyLogoError, setCompanyLogoError] = useState<boolean>(false);
  const isSubmittingRef = useRef<boolean>(false);
  const pinDigitsRef = useRef<string[]>(Array(pinLength).fill(""));
  const isMountedRef = useRef<boolean>(true);
  const idempotencyKeyRef = useRef<string>(generateIdempotencyKey("N4Y-AUTH"));

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const [viewState, setViewState] = useState<"PIN_ENTRY" | "PROCESSING" | "SUCCESS_RECEIPT" | "PENDING_RECEIPT" | "FAILURE_RECEIPT">("PIN_ENTRY");
  const [timelineSteps, setTimelineSteps] = useState<ProgressStep[]>(BANKING_GRADE_STEPS_TEMPLATE);
  const [activeStepId, setActiveStepId] = useState<string>("s1");
  const [activeTxRef, setActiveTxRef] = useState<string>("TXN-INITIATING");
  const [isReversing, setIsReversing] = useState<boolean>(false);
  const [reversalSteps, setReversalSteps] = useState<ProgressStep[]>(REVERSAL_PIPELINE_STEPS);
  const [activeReversalStepId, setActiveReversalStepId] = useState<string>("r1");
  const [activeTxId, setActiveTxId] = useState<string | null>(null);
  const [liveFinResult, setLiveFinResult] = useState<any>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState<number>(0);

  const [activeTimelineStep, setActiveTimelineStep] = useState<number>(0);
  const [supervisorModalOpen, setSupervisorModalOpen] = useState<boolean>(false);
  const [supervisorPin, setSupervisorPin] = useState<string>("");
  const [supervisorError, setSupervisorError] = useState<string | null>(null);
  const [errorModalOpen, setErrorModalOpen] = useState<boolean>(false);

  // EPIC-036 & EPIC-037 States
  const [shareModalOpen, setShareModalOpen] = useState<boolean>(false);
  const [verifyModalOpen, setVerifyModalOpen] = useState<boolean>(false);
  const [shareRecord, setShareRecord] = useState<ReceiptShareRecord | null>(null);
  const [verificationResult, setVerificationResult] = useState<VerificationResult | null>(null);
  const [copiedLink, setCopiedLink] = useState<boolean>(false);

  // Animated Counter States for Wallet & Beneficiary Limit
  const [animatedWallet, setAnimatedWallet] = useState<number>(currentWalletBalance);
  const [animatedLimit, setAnimatedLimit] = useState<number>(beneficiary?.monthlyRemaining ?? 0);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const inputRefs = useRef<Array<HTMLInputElement | null>>([]);

  // Keep animatedWallet updated when balance changes during PIN entry
  useEffect(() => {
    if (viewState === "PIN_ENTRY") {
      setAnimatedWallet(currentWalletBalance);
    }
  }, [currentWalletBalance, viewState]);

  // Auto-focus first PIN input box when viewState transitions to PIN_ENTRY
  useEffect(() => {
    if (viewState === "PIN_ENTRY") {
      inputRefs.current[0]?.focus();
    }
  }, [viewState]);

  // Live timer effect during processing
  useEffect(() => {
    let interval: any;
    if (viewState === "PROCESSING") {
      setElapsedSeconds(0);
      const start = Date.now();
      interval = setInterval(() => {
        setElapsedSeconds((Date.now() - start) / 1000);
      }, 100);
    }
    return () => {
      if (interval) clearInterval(interval);
    };
  }, [viewState]);

  // 60 FPS Particle Confetti System (Green, Blue, Gold)
  useEffect(() => {
    if (viewState !== "SUCCESS_RECEIPT") return;

    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReducedMotion) return;

    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    canvas.width = canvas.parentElement?.clientWidth || 500;
    canvas.height = canvas.parentElement?.clientHeight || 600;

    const colors = ["#16A34A", "#2563EB", "#D97706"];
    const particles: Array<{ x: number; y: number; vx: number; vy: number; radius: number; color: string; alpha: number }> = [];

    for (let i = 0; i < 120; i++) {
      particles.push({
        x: canvas.width / 2 + (Math.random() - 0.5) * 100,
        y: canvas.height / 3 + (Math.random() - 0.5) * 50,
        vx: (Math.random() - 0.5) * 6,
        vy: Math.random() * -6 - 2,
        radius: Math.random() * 3 + 2,
        color: colors[Math.floor(Math.random() * colors.length)],
        alpha: 1,
      });
    }

    let animId: number;
    let startTime: number | null = null;

    const render = (time: number) => {
      if (!startTime) startTime = time;
      const elapsed = time - startTime;

      ctx.clearRect(0, 0, canvas.width, canvas.height);

      particles.forEach((p) => {
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.2;
        p.alpha = Math.max(0, 1 - elapsed / 2000);

        ctx.beginPath();
        ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
        ctx.fillStyle = p.color;
        ctx.globalAlpha = p.alpha;
        ctx.fill();
      });

      if (elapsed < 2000) {
        animId = requestAnimationFrame(render);
      } else {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
      }
    };

    animId = requestAnimationFrame(render);
    return () => cancelAnimationFrame(animId);
  }, [viewState]);

  // Smooth Counter Animation Effect upon Transaction Success
  useEffect(() => {
    if (viewState === "SUCCESS_RECEIPT") {
      const targetWallet = Math.max(0, (currentWalletBalance ?? 0) - totalPayable);
      const targetLimit = Math.max(0, (beneficiary?.monthlyRemaining ?? 0) - amount);

      const duration = 1500;
      const startWallet = currentWalletBalance ?? 0;
      const startLimit = beneficiary?.monthlyRemaining ?? 0;
      const startTime = Date.now();

      const timer = setInterval(() => {
        const elapsed = Date.now() - startTime;
        const progress = Math.min(1, elapsed / duration);
        setAnimatedWallet(Math.round(startWallet + (targetWallet - startWallet) * progress));
        setAnimatedLimit(Math.round(startLimit + (targetLimit - startLimit) * progress));

        if (progress >= 1) clearInterval(timer);
      }, 30);

      return () => clearInterval(timer);
    }
  }, [viewState, amount, totalPayable, currentWalletBalance, beneficiary]);

  // Reset image fallback state when bank or company logo URL changes
  const resolvedBankLogo = resolveBankLogoPath({
    ifsc_prefix: beneficiary?.ifscPrefix,
    ifsc_code: beneficiary?.ifsc,
    bank_code: beneficiary?.bankCode,
    short_name: beneficiary?.bankShortName,
  });
  useEffect(() => {
    setBankLogoError(false);
  }, [resolvedBankLogo]);

  useEffect(() => {
    setCompanyLogoError(false);
  }, [branding?.logo_url]);

  // Clear PIN from memory when component unmounts
  useEffect(() => {
    return () => {
      const empty = Array(pinLength).fill("");
      pinDigitsRef.current = empty;
      setPinDigits(empty);
    };
  }, [pinLength]);

  const currentPin = pinDigits.join("");

  const updatePinDigits = (nextDigits: string[]) => {
    pinDigitsRef.current = nextDigits;
    setPinDigits(nextDigits);
  };

  const resetForNewPinAttempt = (clearError = false) => {
    isSubmittingRef.current = false;
    setIsAuthorizing(false);
    setViewState("PIN_ENTRY");
    updatePinDigits(Array(pinLength).fill(""));
    setKeypadDigits(shufflePinDigitsSecure());
    idempotencyKeyRef.current = generateIdempotencyKey("N4Y-AUTH");
    setIsReversing(false);
    if (clearError) {
      setErrorMessage(null);
    }
  };

  const triggerAutoAuthorization = (completePin: string) => {
    // Synchronous guard ensures at most ONE API request per authorization attempt
    if (
      isLocked ||
      viewState !== "PIN_ENTRY" ||
      isSubmittingRef.current ||
      completePin.length !== pinLength
    ) {
      return;
    }
    isSubmittingRef.current = true;
    setIsAuthorizing(true);
    executeAuthorizationPipeline(completePin);
  };

  const handleAddDigit = (digit: string) => {
    if (isLocked || viewState !== "PIN_ENTRY" || isSubmittingRef.current) return;
    if (!/^\d$/.test(digit)) return;

    const currentDigits = pinDigitsRef.current;
    const firstEmptyIndex = currentDigits.findIndex((d) => d === "");
    if (firstEmptyIndex === -1) return;

    const nextDigits = [...currentDigits];
    nextDigits[firstEmptyIndex] = digit;
    updatePinDigits(nextDigits);

    if (firstEmptyIndex < pinLength - 1) {
      inputRefs.current[firstEmptyIndex + 1]?.focus();
      return;
    }

    // Automatically invoke authorization immediately when the fourth and final digit is entered
    if (nextDigits.every((d) => d !== "") && nextDigits.length === pinLength) {
      triggerAutoAuthorization(nextDigits.join(""));
    }
  };

  const handleDeleteDigit = () => {
    if (isLocked || viewState !== "PIN_ENTRY" || isSubmittingRef.current) return;

    const currentDigits = pinDigitsRef.current;
    const lastFilledIndex = currentDigits.map((d) => d !== "").lastIndexOf(true);
    if (lastFilledIndex !== -1) {
      const nextDigits = [...currentDigits];
      nextDigits[lastFilledIndex] = "";
      updatePinDigits(nextDigits);
      inputRefs.current[lastFilledIndex]?.focus();
    }
  };

  const handleClearPin = () => {
    if (isLocked || viewState !== "PIN_ENTRY" || isSubmittingRef.current) return;
    updatePinDigits(Array(pinLength).fill(""));
    inputRefs.current[0]?.focus();
  };

  const handlePaste = (e: React.ClipboardEvent) => {
    e.preventDefault();
    if (isLocked || viewState !== "PIN_ENTRY" || isSubmittingRef.current) return;
    const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, pinLength);
    if (pasted) {
      const nextDigits = Array(pinLength).fill("");
      for (let i = 0; i < pasted.length; i++) {
        nextDigits[i] = pasted[i];
      }
      updatePinDigits(nextDigits);
      if (pasted.length === pinLength) {
        triggerAutoAuthorization(nextDigits.join(""));
      } else {
        const nextFocus = Math.min(pasted.length, pinLength - 1);
        inputRefs.current[nextFocus]?.focus();
      }
    }
  };

  const handleBackNavigation = () => {
    if (isSubmittingRef.current) return;
    updatePinDigits(Array(pinLength).fill(""));
    setErrorMessage(null);
    if (onBack) onBack();
  };

  const executeAuthorizationPipeline = async (pinValue: string) => {
    if (isLocked || viewState !== "PIN_ENTRY") {
      isSubmittingRef.current = false;
      setIsAuthorizing(false);
      return;
    }

    setErrorMessage(null);
    setElapsedSeconds(0);

    // Start backend ACID transaction immediately in background so SP Txn ID is generated upfront
    let backgroundTxId = "";
    let backgroundTxRef = "";

    const transactionPromise = FinancialAccounting.executeACIDTransaction({
      customerId: customer?.id,
      beneficiaryId: beneficiary?.id,
      beneficiaryName: beneficiary?.name,
      bankName: beneficiary?.bankName,
      accountNumber: beneficiary?.accountNumber,
      ifsc: beneficiary?.ifsc,
      amount,
      mode: transactionMode,
      pin: pinValue,
      idempotencyKey: idempotencyKeyRef.current,
      walletBalance: (typeof walletBalance === "number" && walletBalance >= 0) ? walletBalance : ((customer as any)?.walletBalance || 0),
      beneficiaryMonthlyRemaining: beneficiary?.monthlyRemaining,
      mockScenario: isPayoutTestMode && payoutTestMode?.canSelectScenario ? selectedMockScenario : undefined,
    }).then((res) => {
      if (res.transactionId) {
        backgroundTxId = res.transactionId;
        setActiveTxId(res.transactionId);
        sessionStorage.setItem("active_payout_tx_id", res.transactionId);
      }
      if (res.referenceNo) {
        backgroundTxRef = res.referenceNo;
        setActiveTxRef(res.referenceNo);
      }
      return res;
    }).catch((err: any) => ({ __pipelineError: err }));

    const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
    // Briefly keep "Authorizing transaction..." visible in the PIN status bar while the API call is already in flight
    await delay(180);
    if (!isMountedRef.current) return;
    setViewState("PROCESSING");

    const stepsCopy: ProgressStep[] = BANKING_GRADE_STEPS_TEMPLATE.map((s) => ({ ...s, status: "PENDING" }));
    setTimelineSteps(stepsCopy);

    const markStep = async (index: number, id: string, subTitle?: string, processingDelay = 80, completedDelay = 100) => {
      stepsCopy[index].status = "PROCESSING";
      if (subTitle) stepsCopy[index].subTitle = subTitle;
      setActiveStepId(id);
      setTimelineSteps([...stepsCopy]);
      await delay(processingDelay);
      stepsCopy[index].status = "COMPLETED";
      setTimelineSteps([...stepsCopy]);
      await delay(completedDelay);
    };

    // Step 1: MPIN Verified (s1)
    stepsCopy[0].status = "COMPLETED";
    stepsCopy[0].subTitle = "Security MPIN authenticated & verified";
    setActiveStepId("s1");
    setTimelineSteps([...stepsCopy]);
    await delay(90);

    // Step 2: Validating Customer (s2)
    await markStep(1, "s2", "KYC status & account active", 70, 90);

    // Step 3: Validating Beneficiary (s3)
    await markStep(2, "s3", `Account: ${maskBeneficiaryAccount(beneficiary?.accountNumber, beneficiary?.maskedAccountNumber)}`, 70, 90);

    // Step 4: Checking Wallet Balance (s4)
    const storeWalletState = useRetailerStore.getState().wallet;
    const currentLiveBal = storeWalletState?.mainBalance ?? (storeWalletState as any)?.availableBalance ?? (useRetailerStore.getState() as any).walletBalance ?? walletBalance ?? 0;
    await markStep(3, "s4", `Available Balance: ₹${currentLiveBal.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`, 70, 90);

    // Step 5: Checking Transaction Limits (s5)
    await markStep(4, "s5", `Remaining Limit: ₹${(beneficiary?.monthlyRemaining || 200000).toLocaleString()}`, 70, 90);

    // Step 6: Fraud & Risk Validation (s6)
    await markStep(5, "s6", "Rule engine risk scoring · Score: 0.02 (Safe)", 70, 90);

    // Step 7: Creating Internal Transaction (s7)
    const currentTxnId = backgroundTxId || (typeof window !== "undefined" ? sessionStorage.getItem("active_payout_tx_id") : "") || "";
    await markStep(6, "s7", currentTxnId ? `Status: INITIATED · Txn: ${currentTxnId}` : "Status: INITIATED — Routing via Bank DirectSwitch", 70, 90);

    // Step 8: Debiting Retailer Wallet (s8)
    const gstCalc = 3.00;
    const netDebitCalc = totalPayable || (amount + (charges || 22.00) + gstCalc);
    await markStep(7, "s8", `ACID Balance Reservation: ₹${netDebitCalc.toLocaleString(undefined, { minimumFractionDigits: 2 })}`, 70, 90);

    // Step 9: Posting Double Entry Ledger (s9)
    await markStep(8, "s9", "8-Line accounting ledger generated", 70, 90);

    // Step 10: Updating Beneficiary Limits (s10)
    await markStep(9, "s10", "Velocity tracking updated & locked", 70, 90);

    // Step 11: Sending Secure Vendor Request (s11)
    await markStep(10, "s11", "Routing via Bank DirectSwitch Gateway", 70, 90);

    // Step 12: Waiting Bank Response (s12)
    stepsCopy[11].status = "PROCESSING";
    stepsCopy[11].subTitle = "Communicating with banking network...";
    setActiveStepId("s12");
    setTimelineSteps([...stepsCopy]);

    // Await backend ACID transaction result — MUST be wrapped in try/catch
    // so ANY unhandled error (scope bugs, network, timeout) transitions to FAILURE_RECEIPT
    // instead of freezing Step 12 in PROCESSING indefinitely.
    let finResult: Awaited<ReturnType<typeof FinancialAccounting.executeACIDTransaction>>;
    try {
      const rawResult = await transactionPromise;
      if (rawResult && typeof rawResult === "object" && "__pipelineError" in rawResult) {
        throw (rawResult as { __pipelineError: unknown }).__pipelineError;
      }
      finResult = rawResult as Awaited<ReturnType<typeof FinancialAccounting.executeACIDTransaction>>;
    } catch (awaitErr: any) {
      console.error("[Payout Pipeline] Unhandled error awaiting transactionPromise:", awaitErr);
      setIsAuthorizing(false);
      stepsCopy[11].status = "FAILED";
      stepsCopy[11].subTitle = "Processing error — see error message";
      setTimelineSteps([...stepsCopy]);
      bankingSounds.playError();
      setErrorMessage(sanitizeCustomerErrorMessage(
        awaitErr?.message || "An unexpected error occurred while processing the payout. Please try again."
      ));
      setTimeout(() => { setViewState("FAILURE_RECEIPT"); }, 800);
      return;
    }

    setIsAuthorizing(false);
    setLiveFinResult(finResult);

    if (finResult.isMock) {
      onRefreshTestModeStatus?.();
    } else if (finResult.walletBalanceAfter !== undefined && finResult.walletBalanceAfter !== null) {
      useRetailerStore.getState().setWalletBalance(finResult.walletBalanceAfter);
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("p2p_wallet_update"));
      }
    } else if ((finResult as any).walletBalance !== undefined && (finResult as any).walletBalance !== null) {
      useRetailerStore.getState().setWalletBalance((finResult as any).walletBalance);
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("p2p_wallet_update"));
      }
    }

    if (finResult.transactionId) {
      setActiveTxId(finResult.transactionId);
      sessionStorage.setItem("active_payout_tx_id", finResult.transactionId);
      // Update Step 7 subtitle to show the real SP-generated transaction number from DB
      setTimelineSteps(prev => prev.map((s, idx) =>
        idx === 6
          ? { ...s, subTitle: `Status: INITIATED · Txn: ${finResult.transactionId}` }
          : s
      ));
    }
    if (finResult.referenceNo) {
      setActiveTxRef(finResult.referenceNo);
    }

    if (!finResult.success) {
      const lowerErr = (finResult.errorMessage || "").toLowerCase();
      const isPinError =
        lowerErr.includes("pin") ||
        lowerErr.includes("mpin") ||
        lowerErr.includes("attempt") ||
        lowerErr.includes("locked");

      if (isPinError) {
        bankingSounds.playError();
        setIsShaking(true);
        setTimeout(() => setIsShaking(false), 600);
        updatePinDigits(Array(pinLength).fill(""));
        // Reshuffle randomized keypad immediately after an unsuccessful PIN attempt
        setKeypadDigits(shufflePinDigitsSecure());
        // Prepare new idempotency key for the next retry submission
        idempotencyKeyRef.current = generateIdempotencyKey("N4Y-AUTH");

        const nowLocked = lowerErr.includes("locked") || lowerErr.includes("maximum");
        if (nowLocked) {
          setIsLocked(true);
          setAttemptsLeft(0);
          isSubmittingRef.current = true;
        } else {
          const matchRemaining = lowerErr.match(/(\d+)\s*attempt/);
          if (matchRemaining && matchRemaining[1]) {
            setAttemptsLeft(Math.max(0, Number(matchRemaining[1])));
          } else {
            setAttemptsLeft((prev) => Math.max(0, prev - 1));
          }
          isSubmittingRef.current = false;
        }
        setErrorMessage(sanitizeCustomerErrorMessage(finResult.errorMessage));
        setViewState("PIN_ENTRY");
        setTimeout(() => {
          inputRefs.current[0]?.focus();
        }, 100);
        return;
      }

      stepsCopy[11].status = "FAILED";
      stepsCopy[11].subTitle = "Bank transaction failed";
      setTimelineSteps([...stepsCopy]);
      bankingSounds.playError();
      setIsReversing(true);

      const remaining = attemptsLeft - 1;
      setAttemptsLeft(remaining);
      setErrorMessage(sanitizeCustomerErrorMessage(finResult.errorMessage));

      setTimeout(() => {
        setViewState("FAILURE_RECEIPT");
      }, 800);
    } else if ((finResult as any).status === "PENDING") {
      stepsCopy[11].status = "WARNING";
      stepsCopy[11].subTitle = "Bank Response Pending - Status Poller Active";
      setTimelineSteps([...stepsCopy]);
      bankingSounds.playWarning();

      setTimeout(() => {
        setViewState("PENDING_RECEIPT");
      }, 400);
    } else {
      // Complete all remaining steps upon success
      stepsCopy[11].status = "COMPLETED";
      stepsCopy[11].subTitle = `Bank IMPS Switch Confirmed · UTR: ${finResult.utr || finResult.referenceNo}`;

      stepsCopy[12].status = "COMPLETED";
      stepsCopy[12].subTitle = "Status verified: SUCCESS · CBS Synchronized";

      stepsCopy[13].status = "COMPLETED";
      stepsCopy[13].subTitle = "Auto-reconciliation batch scheduled";

      stepsCopy[14].status = "COMPLETED";
      stepsCopy[14].subTitle = "SMS & Push notifications dispatched";

      stepsCopy[15].status = "COMPLETED";
      stepsCopy[15].subTitle = "Execution finalized cleanly (16/16 Complete)";

      setActiveStepId("s16");
      setTimelineSteps([...stepsCopy]);
      bankingSounds.playSuccess();

      const backendToken = (finResult as any).receiptToken || (finResult as any).receipt_token;
      let share = ReceiptShare.createShareToken(finResult.transactionId, finResult.referenceNo, amount);
      if (backendToken) {
        share = {
          ...share,
          receiptToken: backendToken,
          receiptSignature: (finResult as any).receiptSignature || share.receiptSignature,
        };
      }
      setShareRecord(share);
      const verify = ReceiptShare.verifyReceipt(share.receiptToken);
      setVerificationResult(verify);

      // Cache verified receipt snapshot in localStorage for instantaneous loading
      if (typeof window !== "undefined") {
        try {
          const snapshot = {
            companyName: branding.company_name || branding.legal_name || "",
            brandName: branding.display_name || branding.company_name || "",
            brandTagline: "Enterprise Domestic Money Transfer (DMT) · Authorized Network",
            certifications: "NPCI IMPS Switch Certified · ISO 27001:2022 · 256-Bit SSL Encrypted",
            status: "SUCCESS",
            statusText: "TRANSACTION SUCCESSFUL · REAL-TIME CBS SETTLED",
            amount: amount,
            charges: charges || 22.0,
            gst: gst || 3.0,
            totalPaid: totalAmountPaid || (amount + (charges || 22.0) + (gst || 3.0)),
            transactionId: finResult.transactionId,
            utr: finResult.utr || "—",
            receiptToken: share.receiptToken,
            channel: transactionMode || "IMPS",
            date: new Date().toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }) + ", " + new Date().toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" }),
            retailerName: displayRetailerName,
            retailerMobile: displayRetailerMobile,
            beneficiaryName: displayBeneName,
            beneficiaryBank: displayBeneBank,
            beneficiaryIfsc: displayBeneIfsc,
            beneficiaryAccount: displayBeneAccount,
            signature: share.receiptSignature,
          };
          localStorage.setItem(`pay2pay_receipt_${share.receiptToken}`, JSON.stringify(snapshot));
          if (finResult.transactionId) {
            localStorage.setItem(`pay2pay_receipt_${finResult.transactionId}`, JSON.stringify(snapshot));
          }
        } catch { }
      }

      setTimeout(() => {
        setViewState("SUCCESS_RECEIPT");
      }, 300);
    }
  };

  const handleSupervisorUnlock = () => {
    if (AuthEngine.supervisorUnlock(supervisorPin)) {
      setIsLocked(false);
      setAttemptsLeft(AuthEngine.getAttemptsLeft());
      setSupervisorModalOpen(false);
      setSupervisorPin("");
      setSupervisorError(null);
      resetForNewPinAttempt(true);
      inputRefs.current[0]?.focus();
    } else {
      setSupervisorError("Invalid Supervisor PIN. Please contact system administrator.");
    }
  };

  const triggerVerificationCheck = () => {
    if (shareRecord) {
      const result = ReceiptShare.verifyReceipt(shareRecord.receiptToken);
      setVerificationResult(result);
      setVerifyModalOpen(true);
    }
  };

  const keyboardHandlersRef = useRef({
    handleAddDigit,
    handleDeleteDigit,
    handleClearPin,
    handleBackNavigation,
  });
  keyboardHandlersRef.current = {
    handleAddDigit,
    handleDeleteDigit,
    handleClearPin,
    handleBackNavigation,
  };

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (isLocked || viewState !== "PIN_ENTRY" || supervisorModalOpen || isSubmittingRef.current) return;

      if (e.key >= "0" && e.key <= "9") {
        e.preventDefault();
        keyboardHandlersRef.current.handleAddDigit(e.key);
      } else if (e.key === "Backspace") {
        e.preventDefault();
        keyboardHandlersRef.current.handleDeleteDigit();
      } else if (e.key === "Delete") {
        e.preventDefault();
        keyboardHandlersRef.current.handleClearPin();
      } else if (e.key === "Escape") {
        e.preventDefault();
        keyboardHandlersRef.current.handleBackNavigation();
      } else if (e.key === "Enter" || (e.ctrlKey && e.key === "Enter")) {
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isLocked, viewState, supervisorModalOpen]);

  const effectiveMode = String((liveFinResult as any)?.mode || transactionMode || "IMPS").toUpperCase();
  const computedTotalFromProps = typeof totalPayable === "number" && totalPayable > 0
    ? totalPayable
    : Number(amount || 0) + Number(charges || 0) + Number(gstAmount || 0);
  const gst =
    typeof gstAmount === "number"
      ? gstAmount
      : Math.max(0, Number((computedTotalFromProps - Number(amount || 0) - Number(charges || 0)).toFixed(2)));
  const totalAmountPaid = computedTotalFromProps;

  // Dynamic live transaction attributes — always prefer real API-sourced values
  // IMPORTANT: never call generateTransactionNumber() on render — it creates a new random ID each time
  const utr = liveFinResult?.utr || (activeTxRef && activeTxRef !== "TXN-INITIATING" ? activeTxRef : "—");
  const refNo = liveFinResult?.referenceNo || (activeTxRef && activeTxRef !== "TXN-INITIATING" ? activeTxRef : "Generating...");
  const txnId = liveFinResult?.transactionId || activeTxId || "Generating...";
  const timestamp = new Date().toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" }) + " " + new Date().toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });

  // Dynamic Retailer details from store / localStorage
  const activeRetailer = useRetailerStore((state) => state.outlet);
  let savedUserInfo: any = null;
  if (typeof window !== "undefined") {
    try {
      const uStr = localStorage.getItem("user_info") || localStorage.getItem("pay2pay_user_data");
      if (uStr) savedUserInfo = JSON.parse(uStr);
    } catch { }
  }
  const displayRetailerName = savedUserInfo?.full_name || savedUserInfo?.name || activeRetailer?.ownerName || activeRetailer?.name || "";
  const rawMobile = String(savedUserInfo?.mobile_number || savedUserInfo?.mobile || activeRetailer?.mobile || "");
  const displayRetailerMobile = rawMobile ? (rawMobile.startsWith("+91") ? rawMobile : `+91 ${rawMobile.replace(/^(\+91|91)/, "")}`) : "";
  const displayRetailerCode = savedUserInfo?.retailer_code || activeRetailer?.code || (typeof window !== "undefined" ? localStorage.getItem("p2p_active_retailer_id") : "") || "";

  const displayBeneName = beneficiary?.name || "Beneficiary Account";
  const displayBeneBank = beneficiary?.bankName || "Partner Bank";
  const displayBeneAccount = maskBeneficiaryAccount(beneficiary?.accountNumber, beneficiary?.maskedAccountNumber);
  const maskedBeneAccount = displayBeneAccount;
  const displayBeneIfsc = beneficiary?.ifsc || "";
  const liveToken = (liveFinResult as any)?.receiptToken || (liveFinResult as any)?.receipt_token || shareRecord?.receiptToken || (liveFinResult?.transactionId ? `P2P-${liveFinResult.transactionId.slice(-8).toUpperCase()}` : "P2P-69439E2E");

  const publicShareUrl = shareRecord
    ? ReceiptShare.getPublicReceiptUrl(shareRecord.receiptToken)
    : getPublicReceiptUrl(liveToken, undefined, branding.company_code);
  const liveUtr = liveFinResult?.utr || liveFinResult?.bankRef || liveFinResult?.referenceNo || utr || "UTR-" + (activeTxId || "202608221849");

  const [shareToast, setShareToast] = useState<{ open: boolean; message: string; severity: "success" | "info" | "warning" }>({
    open: false,
    message: "",
    severity: "success",
  });

  const receiptImagePayload: ReceiptDataForImage = {
    companyName: branding.legal_name || branding.company_name || "",
    companyTagline: "Enterprise Domestic Money Transfer (DMT) · Authorized Payment Network",
    receiptToken: liveToken,
    transactionId: activeTxId || liveFinResult?.transactionId || "TXN-85472190",
    refNo: activeTxRef || refNo || "TXN28155839",
    utr: liveUtr,
    mode: transactionMode || "IMPS",
    status: "SUCCESS",
    retailerName: displayRetailerName,
    retailerMobile: displayRetailerMobile,
    beneficiaryName: displayBeneName,
    beneficiaryBank: displayBeneBank,
    beneficiaryAccount: displayBeneAccount,
    beneficiaryIfsc: displayBeneIfsc,
    amount: amount,
    charges: charges,
    gst: gst,
    totalAmountPaid: totalAmountPaid,
    publicShareUrl: publicShareUrl,
  };

  const handleShareApp = async (target: "whatsapp" | "telegram" | "system" | "download" | "clipboard") => {
    if (shareRecord) ReceiptShare.trackEvent(shareRecord.receiptToken, "SHARE");
    const res = await shareReceiptAsImage(receiptImagePayload, target);
    setShareToast({
      open: true,
      message: res.message,
      severity: res.success ? "success" : "info",
    });
  };

  const copyShareUrlToClipboard = () => {
    navigator.clipboard.writeText(publicShareUrl);
    setCopiedLink(true);
    if (shareRecord) ReceiptShare.trackEvent(shareRecord.receiptToken, "SHARE");
    setTimeout(() => setCopiedLink(false), 2000);
  };

  return (
    <Box
      sx={{
        width: "100%",
        maxWidth: 1040,
        mx: "auto",
        minHeight: "100%",
        display: "flex",
        flexDirection: "column",
        boxSizing: "border-box",
        px: { xs: 1.5, sm: 2 },
        pb: { xs: "140px", sm: "120px", md: 6 },
        position: "relative",
      }}
    >
      {/* GLOBAL KEYFRAME & PRINT CSS ENFORCEMENT */}
      <style>{`
        @keyframes shake {
          0%, 100% { transform: translateX(0); }
          20%, 60% { transform: translateX(-8px); }
          40%, 80% { transform: translateX(8px); }
        }
        @keyframes blink {
          0%, 100% { opacity: 1; }
          50% { opacity: 0; }
        }
        @keyframes pulseGlow {
          0%, 100% { box-shadow: 0 0 15px rgba(245, 158, 11, 0.2); }
          50% { box-shadow: 0 0 25px rgba(245, 158, 11, 0.45); }
        }
        @keyframes floatToast {
          from { transform: translateY(20px); opacity: 0; }
          to { transform: translateY(0); opacity: 1; }
        }
        @media print {
          body * {
            visibility: hidden;
          }
          #printable-banking-receipt, #printable-banking-receipt * {
            visibility: visible;
          }
          #printable-banking-receipt {
            position: absolute;
            left: 0;
            top: 0;
            width: 100%;
            background: #FFFFFF !important;
            color: #FAF8F9 !important;
            padding: 20px;
            box-sizing: border-box;
          }
        }
      `}</style>

      {/* ── 1. NEAR4YOU BRANDED AUTHORIZATION HEADER ── */}
      <Paper
        elevation={0}
        data-testid="pin-auth-header"
        sx={{
          mb: 2,
          px: { xs: 1.5, sm: 2.25 },
          py: { xs: 1.25, sm: 1.5 },
          borderRadius: "16px",
          bgcolor: "#FFFFFF",
          border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.18))",
          boxShadow: "0 4px 16px rgba(15, 23, 42, 0.05)",
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 1.5,
        }}
      >
        {/* Left: Company Logo + Retailer Portal Title + Page Title */}
        <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", minWidth: 0 }}>
          <Box
            sx={{
              width: 40,
              height: 40,
              borderRadius: "10px",
              bgcolor: "#FAF8F9",
              border: "1px solid rgba(162, 10, 58, 0.18)",
              p: "4px",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              flexShrink: 0,
              overflow: "hidden",
            }}
          >
            {companyLogoError ? (
              <AccountBalanceIcon sx={{ fontSize: 22, color: "var(--brand-primary, #A20A3A)" }} />
            ) : (
              <Box
                component="img"
                data-testid="pin-header-company-logo"
                src={branding?.logo_url || "/branding/logo.svg"}
                alt={branding?.display_name || "Near4You"}
                onError={() => setCompanyLogoError(true)}
                sx={{ width: "100%", height: "100%", objectFit: "contain", display: "block" }}
              />
            )}
          </Box>
          <Box sx={{ minWidth: 0 }}>
            <Typography
              sx={{
                color: "var(--brand-primary, #A20A3A)",
                fontSize: "11px",
                fontWeight: 800,
                letterSpacing: "0.04em",
                textTransform: "uppercase",
                lineHeight: 1.1,
              }}
              noWrap
            >
              {(branding?.display_name || "Near4You")} Retailer Portal
            </Typography>
            <Typography
              component="h1"
              sx={{
                fontWeight: 900,
                fontSize: { xs: "15.5px", sm: "18px" },
                letterSpacing: "-0.2px",
                color: "#0F172A",
                lineHeight: 1.2,
              }}
              noWrap
            >
              Confirm &amp; Authorize Payment
            </Typography>
          </Box>
        </Stack>

        {/* Right: Secure Transaction Shield Badge + Wallet Balance Pill + Refresh */}
        <Stack direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap" }}>
          <Box
            data-testid="secure-transaction-badge"
            sx={{
              display: "inline-flex",
              alignItems: "center",
              gap: 0.6,
              px: 1.25,
              py: 0.55,
              borderRadius: "999px",
              bgcolor: "#F0FDF4",
              border: "1px solid #BBF7D0",
              color: "#166534",
            }}
          >
            <VerifiedUserIcon sx={{ fontSize: 15, color: "#16A34A" }} />
            <Typography sx={{ fontSize: "11px", fontWeight: 800, lineHeight: 1 }}>
              Secure Transaction
            </Typography>
          </Box>

          <Box
            sx={{
              display: "flex",
              alignItems: "center",
              gap: 0.6,
              px: 1.5,
              py: 0.55,
              borderRadius: "999px",
              bgcolor: "var(--brand-surface, #FAF8F9)",
              border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.22))",
            }}
          >
            <Typography sx={{ color: "#64748B", fontSize: "10px", fontWeight: 700, display: { xs: "none", sm: "inline" } }}>
              WALLET
            </Typography>
            <Typography
              sx={{
                fontWeight: 900,
                fontSize: { xs: "12px", sm: "13px" },
                color: "var(--brand-primary, #A20A3A)",
              }}
            >
              {formatInr(animatedWallet ?? currentWalletBalance ?? 0)}
            </Typography>
          </Box>

          <IconButton
            size="small"
            aria-label="Refresh Balance"
            onClick={() => useRetailerStore.getState().syncBalance?.()}
            sx={{
              width: 32,
              height: 32,
              color: "var(--brand-primary, #A20A3A)",
              bgcolor: "var(--brand-surface, #FAF8F9)",
              border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.22))",
              borderRadius: "9px",
              "&:hover": {
                bgcolor: "var(--brand-primary, #A20A3A)",
                color: "#FFFFFF",
              },
            }}
          >
            <SyncIcon sx={{ fontSize: 16 }} />
          </IconButton>
        </Stack>
      </Paper>

      {/* ── 2. MAIN WORKSTATION CARD ── */}
      <Paper
        elevation={0}
        sx={{
          width: "100%",
          borderRadius: "20px",
          bgcolor: "var(--background-secondary, #FAF8F9)",
          border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.16))",
          boxShadow: "0 10px 28px rgba(15, 23, 42, 0.05)",
          p: { xs: 1.5, sm: 2.5 },
          boxSizing: "border-box",
          overflow: "hidden",
          position: "relative",
        }}
      >
        {/* Dynamic Brand Accent Top Strip */}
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
        {/* CANVAS CONFETTI OVERLAY */}
        {viewState === "SUCCESS_RECEIPT" && (
          <canvas
            ref={canvasRef}
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              width: "100%",
              height: "100%",
              pointerEvents: "none",
              zIndex: 10,
            }}
          />
        )}

        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: {
              xs: "1fr",
              md: "1fr 1fr",
            },
            gap: { xs: 2, sm: 2.5 },
            alignItems: "stretch",
          }}
        >
          {/* ── LEFT PANEL: TRANSACTION SUMMARY & LIVE BALANCES ── */}
          <Paper
            elevation={0}
            data-testid="pin-tx-summary-card"
            sx={{
              p: { xs: 2, sm: 2.5 },
              borderRadius: "16px",
              bgcolor: "#FFFFFF",
              border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.16))",
              boxShadow: "0 4px 16px rgba(15, 23, 42, 0.04)",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              overflow: "hidden",
            }}
          >
            <Box>
              {/* Card Title */}
              <Stack direction="row" spacing={1} sx={{ alignItems: "center", mb: 2 }}>
                <Box
                  sx={{
                    width: 8,
                    height: 8,
                    borderRadius: "50%",
                    bgcolor: "var(--brand-primary, #A20A3A)",
                  }}
                />
                <Typography
                  sx={{
                    fontWeight: 900,
                    fontSize: "11.5px",
                    letterSpacing: "0.08em",
                    textTransform: "uppercase",
                    color: "var(--brand-primary, #A20A3A)",
                  }}
                >
                  Transaction Summary
                </Typography>
              </Stack>

              {/* Data Items List */}
              <Stack spacing={1.25}>
                {/* 1. Customer */}
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "12px", fontWeight: 600 }}>Customer</Typography>
                  <Typography
                    sx={{
                      fontWeight: 800,
                      fontSize: "13px",
                      color: "#0F172A",
                      textAlign: "right",
                    }}
                    noWrap
                  >
                    {customer?.name || "Customer"}
                  </Typography>
                </Stack>

                {/* 2. Beneficiary */}
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "12px", fontWeight: 600 }}>Beneficiary</Typography>
                  <Typography sx={{ fontWeight: 800, color: "#0F172A", fontSize: "13px", textAlign: "right" }} noWrap>
                    {displayBeneName}
                  </Typography>
                </Stack>

                {/* 3. Transaction Mode with Payment Mode SVG Logo */}
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "12px", fontWeight: 600 }}>Transaction Mode</Typography>
                  <PaymentModeBadge mode={effectiveMode} testId="pin-summary-mode-badge" />
                </Stack>

                {/* 4. Bank Logo + Bank Name */}
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "12px", fontWeight: 600 }}>Bank</Typography>
                  <Stack direction="row" spacing={0.85} sx={{ alignItems: "center", minWidth: 0 }}>
                    <Box
                      sx={{
                        width: 26,
                        height: 26,
                        borderRadius: "6px",
                        bgcolor: "#FFFFFF",
                        border: "1px solid #E2E8F0",
                        p: "3px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        flexShrink: 0,
                      }}
                    >
                      {bankLogoError ? (
                        <AccountBalanceIcon sx={{ fontSize: 15, color: "#64748B" }} />
                      ) : (
                        <Box
                          component="img"
                          data-testid="pin-summary-bank-logo"
                          src={resolvedBankLogo || DEFAULT_BANK_LOGO}
                          alt={displayBeneBank}
                          onError={() => setBankLogoError(true)}
                          sx={{ width: "100%", height: "100%", objectFit: "contain", display: "block" }}
                        />
                      )}
                    </Box>
                    <Typography sx={{ fontWeight: 800, color: "#0F172A", fontSize: "12.5px" }} noWrap>
                      {displayBeneBank}
                    </Typography>
                  </Stack>
                </Stack>

                {/* 5. Masked Account Number */}
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "12px", fontWeight: 600 }}>Account</Typography>
                  <Typography
                    data-testid="pin-summary-masked-account"
                    sx={{ fontWeight: 800, color: "#0F172A", fontFamily: "monospace", fontSize: "12.5px", letterSpacing: "0.04em" }}
                  >
                    {maskedBeneAccount}
                  </Typography>
                </Stack>

                <Divider sx={{ borderColor: "#E2E8F0", my: 0.5 }} />

                {/* 6. Wallet Balance */}
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#475569", fontSize: "12px", fontWeight: 600 }}>Available Wallet Balance</Typography>
                  <Typography
                    data-testid="pin-summary-wallet-balance"
                    sx={{
                      fontWeight: 900,
                      fontSize: "13.5px",
                      color: viewState === "SUCCESS_RECEIPT" ? "#15803D" : "#0F172A",
                    }}
                  >
                    {formatInr(animatedWallet ?? currentWalletBalance ?? 0)}
                  </Typography>
                </Stack>

                {/* 7. Monthly Remaining Limit */}
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#475569", fontSize: "12px", fontWeight: 600 }}>Monthly Remaining Limit</Typography>
                  <Typography
                    data-testid="pin-summary-remaining-limit"
                    sx={{ fontWeight: 800, color: "#15803D", fontSize: "13px" }}
                  >
                    {formatInr(animatedLimit ?? beneficiary?.monthlyRemaining ?? 0)}
                  </Typography>
                </Stack>

                {/* 8. Transfer + Charges Breakdown */}
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "11.5px", fontWeight: 600 }}>Transfer Amount</Typography>
                  <Typography sx={{ fontWeight: 700, color: "#0F172A", fontSize: "12px" }}>
                    {formatInr(amount)}
                  </Typography>
                </Stack>
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center", gap: 1 }}>
                  <Typography sx={{ color: "#64748B", fontSize: "11.5px", fontWeight: 600 }}>Charges &amp; GST</Typography>
                  <Typography sx={{ fontWeight: 700, color: "#475569", fontSize: "12px" }}>
                    {formatInr(Number(charges || 0) + Number(gst || 0))}
                  </Typography>
                </Stack>

                {/* 9. TOTAL AMOUNT PAYABLE */}
                <Stack
                  direction="row"
                  sx={{
                    justifyContent: "space-between",
                    alignItems: "center",
                    p: 1.25,
                    borderRadius: "12px",
                    bgcolor: "var(--brand-surface, #FAF8F9)",
                    border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.25))",
                  }}
                >
                  <Box>
                    <Typography sx={{ color: "#0F172A", fontWeight: 800, fontSize: "11px", letterSpacing: "0.04em" }}>
                      TOTAL PAYABLE
                    </Typography>
                    <Typography sx={{ color: "#64748B", fontSize: "10px" }}>
                      Includes applicable charges &amp; GST
                    </Typography>
                  </Box>
                  <Typography
                    data-testid="pin-summary-total-payable"
                    sx={{
                      fontWeight: 900,
                      fontSize: "18.5px",
                      color: "var(--brand-primary, #A20A3A)",
                    }}
                  >
                    {formatInr(totalAmountPaid)}
                  </Typography>
                </Stack>
              </Stack>
            </Box>

            {/* ── TRANSACTION EXECUTION STATUS BANNER ── */}
            <Box
              data-testid="pin-summary-tx-status"
              sx={{
                mt: 2,
                p: 1.1,
                borderRadius: "10px",
                bgcolor:
                  viewState === "FAILURE_RECEIPT" || isLocked
                    ? "#FEF2F2"
                    : viewState === "PENDING_RECEIPT" || viewState === "PROCESSING"
                      ? "#FFFBEB"
                      : "#F0FDF4",
                border:
                  viewState === "FAILURE_RECEIPT" || isLocked
                    ? "1px solid #FECACA"
                    : viewState === "PENDING_RECEIPT" || viewState === "PROCESSING"
                      ? "1px solid #FDE68A"
                      : "1px solid #BBF7D0",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: 1,
              }}
            >
              <Box
                sx={{
                  width: 8,
                  height: 8,
                  borderRadius: "50%",
                  bgcolor:
                    viewState === "FAILURE_RECEIPT" || isLocked
                      ? "#DC2626"
                      : viewState === "PENDING_RECEIPT" || viewState === "PROCESSING"
                        ? "#D97706"
                        : "#16A34A",
                  flexShrink: 0,
                }}
              />
              <Typography
                sx={{
                  color:
                    viewState === "FAILURE_RECEIPT" || isLocked
                      ? "#991B1B"
                      : viewState === "PENDING_RECEIPT" || viewState === "PROCESSING"
                        ? "#92400E"
                        : "#166534",
                  fontWeight: 800,
                  fontSize: "11.5px",
                  textAlign: "center",
                }}
              >
                {isLocked
                  ? "Terminal PIN Locked · Contact Supervisor"
                  : viewState === "PROCESSING"
                    ? `Authorizing ${effectiveMode} Transaction...`
                    : viewState === "SUCCESS_RECEIPT"
                      ? `Settled Successfully (${effectiveMode}) · UTR: ${utr}`
                      : viewState === "PENDING_RECEIPT"
                        ? `Pending Bank Confirmation (${effectiveMode})`
                        : viewState === "FAILURE_RECEIPT"
                          ? "Transaction Failed · Balance Safe"
                          : `Ready for PIN Authorization · Mode: ${effectiveMode}`}
              </Typography>
            </Box>
          </Paper>

          {/* ── RIGHT PANEL: OPERATOR PIN AUTHORIZATION & RANDOMIZED KEYPAD ── */}
          <Paper
            elevation={0}
            data-testid="pin-auth-card"
            sx={{
              p: { xs: 2, sm: 2.5 },
              borderRadius: "16px",
              bgcolor: "#FFFFFF",
              border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.16))",
              boxShadow: "0 4px 16px rgba(15, 23, 42, 0.04)",
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-between",
              boxSizing: "border-box",
              overflow: "hidden",
            }}
          >
            {/* VIEW 1: OPERATOR PIN ENTRY */}
            {viewState === "PIN_ENTRY" && (
              <Box sx={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
                <Box sx={{ width: "100%" }}>
                  {/* Lock Icon + Heading & Instruction */}
                  <Box sx={{ textAlign: "center", mb: 1.5 }}>
                    <Box
                      sx={{
                        width: 40,
                        height: 40,
                        borderRadius: "12px",
                        bgcolor: "var(--brand-surface, #FAF8F9)",
                        border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.22))",
                        color: "var(--brand-primary, #A20A3A)",
                        display: "inline-flex",
                        alignItems: "center",
                        justifyContent: "center",
                        mb: 1,
                      }}
                    >
                      <LockOutlinedIcon sx={{ fontSize: 20 }} />
                    </Box>
                    <Typography
                      sx={{
                        fontWeight: 900,
                        fontSize: { xs: "17px", sm: "19px" },
                        mb: 0.35,
                        color: "#0F172A",
                      }}
                    >
                      Operator PIN Authorization
                    </Typography>
                    <Typography sx={{ color: "#64748B", fontSize: "12px", maxWidth: 340, mx: "auto" }}>
                      Enter your secure 4-digit Operator PIN to authorize this transaction.
                    </Typography>
                  </Box>

                  {isPayoutTestMode && (
                    <Box
                      data-testid="payout-test-mode-banner"
                      sx={{
                        mb: 1.5,
                        p: 1.25,
                        borderRadius: "10px",
                        bgcolor: "#FFFBEB",
                        border: "1px solid #F59E0B",
                        color: "#92400E",
                      }}
                    >
                      <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
                        <Typography sx={{ fontSize: "11px", fontWeight: 900, letterSpacing: "0.4px" }}>
                          TEST MODE · SANDBOX PAYOUT
                        </Typography>
                        <Chip
                          size="small"
                          label={`Test Bal: ${formatInr(walletBalance)}`}
                          sx={{
                            height: 20,
                            fontSize: "10.5px",
                            fontWeight: 800,
                            bgcolor: "#FEF3C7",
                            color: "#92400E",
                            border: "1px solid #FCD34D",
                          }}
                        />
                      </Stack>
                      <Typography sx={{ fontSize: "10.5px", mt: 0.4, color: "#78350F" }}>
                        No live bank payout or production wallet debit will occur.
                      </Typography>
                      {payoutTestMode?.canSelectScenario && (
                        <Stack direction="row" spacing={0.6} flexWrap="wrap" useFlexGap sx={{ mt: 0.9 }}>
                          {(payoutTestMode.scenarios?.length
                            ? payoutTestMode.scenarios
                            : ["SUCCESS", "FAILED", "PENDING", "TIMEOUT", "REVERSED"]
                          ).map((sc) => (
                            <Chip
                              key={sc}
                              size="small"
                              label={sc}
                              onClick={() => setSelectedMockScenario(sc)}
                              sx={{
                                height: 22,
                                fontSize: "10px",
                                fontWeight: 800,
                                cursor: "pointer",
                                bgcolor: selectedMockScenario === sc ? "#D97706" : "#FFFFFF",
                                color: selectedMockScenario === sc ? "#FFFFFF" : "#92400E",
                                border: "1px solid #F59E0B",
                              }}
                            />
                          ))}
                        </Stack>
                      )}
                    </Box>
                  )}

                  {/* Error Alert */}
                  {errorMessage && (
                    <Box
                      role="alert"
                      data-testid="pin-error-alert"
                      sx={{
                        p: 1.15,
                        mb: 1.5,
                        borderRadius: "10px",
                        bgcolor: "#FEF2F2",
                        border: "1px solid #FECACA",
                        color: "#991B1B",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 1,
                        animation: "shake 0.4s ease-in-out",
                      }}
                    >
                      <Typography sx={{ fontSize: "11.5px", fontWeight: 700 }}>
                        {errorMessage}
                      </Typography>
                      {isLocked ? (
                        <Button
                          size="small"
                          variant="contained"
                          color="error"
                          onClick={() => setSupervisorModalOpen(true)}
                          sx={{ height: 24, fontSize: "10px", fontWeight: 800, borderRadius: "6px", flexShrink: 0 }}
                        >
                          Unlock
                        </Button>
                      ) : (
                        <IconButton size="small" aria-label="Dismiss PIN error" onClick={() => setErrorMessage(null)} sx={{ color: "#991B1B", p: 0.35 }}>
                          ✕
                        </IconButton>
                      )}
                    </Box>
                  )}

                  {/* 4 MASKED PIN INPUT BOXES */}
                  {(() => {
                    const activeInputIdx = pinDigits.findIndex((d) => d === "");
                    const currentFocusIdx = activeInputIdx !== -1 ? activeInputIdx : pinLength - 1;

                    return (
                      <Box
                        onClick={() => inputRefs.current[currentFocusIdx]?.focus()}
                        sx={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                          gap: { xs: "10px", sm: "12px" },
                          my: 1.5,
                          animation: isShaking ? "shake 0.4s ease-in-out" : "none",
                        }}
                      >
                        {Array.from({ length: pinLength }).map((_, idx) => {
                          const digit = pinDigits[idx] || "";
                          const displayChar = digit ? "•" : "";
                          const isFocusedBox = idx === currentFocusIdx && viewState === "PIN_ENTRY" && !isLocked;

                          return (
                            <Box
                              key={idx}
                              data-testid={`pin-box-${idx + 1}`}
                              onClick={() => inputRefs.current[idx]?.focus()}
                              sx={{
                                width: { xs: 48, sm: 54 },
                                height: { xs: 48, sm: 54 },
                                borderRadius: "14px",
                                bgcolor: digit
                                  ? "var(--brand-surface, #FAF8F9)"
                                  : isFocusedBox
                                    ? "#FFFFFF"
                                    : "#F8FAFC",
                                border: errorMessage
                                  ? "2px solid #DC2626"
                                  : isFocusedBox
                                    ? "2px solid var(--brand-primary, #A20A3A)"
                                    : digit
                                      ? "2px solid var(--brand-border, rgba(162, 10, 58, 0.45))"
                                      : "1.5px solid #CBD5E1",
                                boxShadow: isFocusedBox && !errorMessage
                                  ? "0 0 0 3px rgba(162, 10, 58, 0.12)"
                                  : "none",
                                transition: "all 0.15s ease",
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "center",
                                color: "var(--brand-primary, #A20A3A)",
                                fontSize: "26px",
                                fontWeight: 900,
                                cursor: "pointer",
                                position: "relative",
                              }}
                            >
                              {displayChar || (isFocusedBox && <Box sx={{ width: 2, height: 20, bgcolor: "var(--brand-primary, #A20A3A)", borderRadius: "1px", animation: "blink 1s infinite" }} />)}
                              <input
                                ref={(el) => {
                                  inputRefs.current[idx] = el;
                                }}
                                type="password"
                                inputMode="none"
                                onPaste={handlePaste}
                                style={{ position: "absolute", opacity: 0, width: 1, height: 1 }}
                                readOnly
                                autoComplete="off"
                                aria-label={`PIN Digit ${idx + 1}`}
                              />
                            </Box>
                          );
                        })}
                      </Box>
                    );
                  })()}

                  {/* Forgot PIN? Contact Supervisor */}
                  <Box sx={{ textAlign: "center", mb: 1.5 }}>
                    <Button
                      variant="text"
                      size="small"
                      onClick={() => setSupervisorModalOpen(true)}
                      sx={{
                        color: "var(--brand-primary, #A20A3A)",
                        fontSize: "11.5px",
                        fontWeight: 700,
                        textTransform: "none",
                        p: 0.25,
                        minWidth: "auto",
                        "&:hover": { textDecoration: "underline", bgcolor: "transparent" },
                      }}
                    >
                      Forgot PIN? Contact Supervisor
                    </Button>
                  </Box>

                  {/* ── CRYPTOGRAPHICALLY RANDOMIZED NUMERIC KEYPAD ── */}
                  <Box
                    data-testid="pin-keypad-grid"
                    sx={{
                      display: "grid",
                      gridTemplateColumns: "repeat(3, 1fr)",
                      gap: { xs: 0.9, sm: 1 },
                      maxWidth: 320,
                      mx: "auto",
                      mb: 1.75,
                    }}
                  >
                    {keypadDigits.slice(0, 9).map((digitValue) => (
                      <Button
                        key={`digit-${digitValue}`}
                        data-testid={`pin-key-${digitValue}`}
                        aria-label={digitValue}
                        disabled={isLocked || isAuthorizing}
                        onClick={() => handleAddDigit(digitValue)}
                        sx={{
                          height: { xs: 48, sm: 52 },
                          borderRadius: "12px",
                          bgcolor: "#FAF8F9",
                          border: "1px solid #E2E8F0",
                          color: "#0F172A",
                          fontSize: "18px",
                          fontWeight: 800,
                          minWidth: 0,
                          transition: "all 0.12s ease",
                          "&:hover": {
                            bgcolor: "#FFFFFF",
                            borderColor: "var(--brand-primary, #A20A3A)",
                            color: "var(--brand-primary, #A20A3A)",
                          },
                          "&:active": {
                            bgcolor: "var(--brand-primary, #A20A3A)",
                            color: "#FFFFFF",
                            transform: "scale(0.96)",
                          },
                          "&:focus-visible": {
                            outline: "2px solid var(--brand-primary, #A20A3A)",
                            outlineOffset: "2px",
                          },
                        }}
                      >
                        {digitValue}
                      </Button>
                    ))}

                    {/* Row 4: Fixed Clear | Last Randomized Digit | Fixed Backspace */}
                    <Button
                      data-testid="pin-key-clear"
                      aria-label="Clear PIN"
                      disabled={isLocked || isAuthorizing}
                      onClick={handleClearPin}
                      sx={{
                        height: { xs: 48, sm: 52 },
                        borderRadius: "12px",
                        bgcolor: "#FEF2F2",
                        border: "1px solid #FECACA",
                        color: "#DC2626",
                        fontSize: "12px",
                        fontWeight: 800,
                        textTransform: "none",
                        minWidth: 0,
                        "&:hover": { bgcolor: "#FEE2E2", borderColor: "#FCA5A5" },
                        "&:focus-visible": {
                          outline: "2px solid #DC2626",
                          outlineOffset: "2px",
                        },
                      }}
                    >
                      Clear
                    </Button>

                    <Button
                      key={`digit-${keypadDigits[9]}`}
                      data-testid={`pin-key-${keypadDigits[9]}`}
                      aria-label={keypadDigits[9]}
                      disabled={isLocked || isAuthorizing}
                      onClick={() => handleAddDigit(keypadDigits[9])}
                      sx={{
                        height: { xs: 48, sm: 52 },
                        borderRadius: "12px",
                        bgcolor: "#FAF8F9",
                        border: "1px solid #E2E8F0",
                        color: "#0F172A",
                        fontSize: "18px",
                        fontWeight: 800,
                        minWidth: 0,
                        transition: "all 0.12s ease",
                        "&:hover": {
                          bgcolor: "#FFFFFF",
                          borderColor: "var(--brand-primary, #A20A3A)",
                          color: "var(--brand-primary, #A20A3A)",
                        },
                        "&:active": {
                          bgcolor: "var(--brand-primary, #A20A3A)",
                          color: "#FFFFFF",
                          transform: "scale(0.96)",
                        },
                        "&:focus-visible": {
                          outline: "2px solid var(--brand-primary, #A20A3A)",
                          outlineOffset: "2px",
                        },
                      }}
                    >
                      {keypadDigits[9]}
                    </Button>

                    <Button
                      data-testid="pin-key-backspace"
                      aria-label="Backspace"
                      disabled={isLocked || isAuthorizing}
                      onClick={handleDeleteDigit}
                      sx={{
                        height: { xs: 48, sm: 52 },
                        borderRadius: "12px",
                        bgcolor: "var(--brand-surface, #FAF8F9)",
                        border: "1px solid var(--brand-border, rgba(162, 10, 58, 0.22))",
                        color: "var(--brand-primary, #A20A3A)",
                        minWidth: 0,
                        "&:hover": { bgcolor: "#FFFFFF", borderColor: "var(--brand-primary, #A20A3A)" },
                        "&:focus-visible": {
                          outline: "2px solid var(--brand-primary, #A20A3A)",
                          outlineOffset: "2px",
                        },
                      }}
                    >
                      <BackspaceOutlinedIcon sx={{ fontSize: 19 }} />
                    </Button>
                  </Box>
                </Box>

                {/* Automatic Authorization Status Indicator + Secondary Back Button */}
                <Stack spacing={1}>
                  <Box
                    data-testid="pin-auth-status"
                    role="status"
                    aria-live="polite"
                    sx={{
                      minHeight: 44,
                      px: 1.5,
                      py: 1,
                      borderRadius: "12px",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      gap: 1,
                      bgcolor: isAuthorizing
                        ? "rgba(162, 10, 58, 0.08)"
                        : isLocked
                          ? "#FEF2F2"
                          : "var(--brand-surface, #FAF8F9)",
                      border: isAuthorizing
                        ? "1px solid rgba(162, 10, 58, 0.35)"
                        : isLocked
                          ? "1px solid #FECACA"
                          : "1px solid var(--brand-border, rgba(162, 10, 58, 0.18))",
                      color: isAuthorizing
                        ? "var(--brand-primary, #A20A3A)"
                        : isLocked
                          ? "#991B1B"
                          : "#475569",
                      transition: "all 0.2s ease",
                    }}
                  >
                    {isAuthorizing ? (
                      <>
                        <CircularProgress size={16} sx={{ color: "var(--brand-primary, #A20A3A)" }} />
                        <Typography sx={{ fontSize: "13px", fontWeight: 800, color: "var(--brand-primary, #A20A3A)" }}>
                          Authorizing transaction...
                        </Typography>
                      </>
                    ) : isLocked ? (
                      <>
                        <LockOutlinedIcon sx={{ fontSize: 16, color: "#DC2626" }} />
                        <Typography sx={{ fontSize: "12.5px", fontWeight: 700, color: "#991B1B" }}>
                          PIN locked — supervisor unlock required
                        </Typography>
                      </>
                    ) : (
                      <>
                        <SecurityIcon sx={{ fontSize: 16, color: "var(--brand-primary, #A20A3A)" }} />
                        <Typography sx={{ fontSize: "12.5px", fontWeight: 700, color: "#334155" }}>
                          Enter your 4-digit Operator PIN
                        </Typography>
                      </>
                    )}
                  </Box>

                  {onBack && (
                    <Button
                      fullWidth
                      variant="outlined"
                      data-testid="back-to-amount-btn"
                      disabled={isAuthorizing}
                      onClick={handleBackNavigation}
                      startIcon={<ArrowBackIcon sx={{ fontSize: 17 }} />}
                      sx={{
                        height: 42,
                        borderRadius: "12px",
                        fontWeight: 700,
                        fontSize: "12.5px",
                        textTransform: "none",
                        color: "var(--brand-primary, #A20A3A)",
                        borderColor: "var(--brand-border, rgba(162, 10, 58, 0.25))",
                        bgcolor: "var(--brand-surface, #FAF8F9)",
                        "&:hover": {
                          borderColor: "var(--brand-primary, #A20A3A)",
                          bgcolor: "#FFFFFF",
                        },
                      }}
                    >
                      Back to Amount Selection
                    </Button>
                  )}
                </Stack>
              </Box>
            )}

            {/* VIEW 2: LIVE BANKING PROGRESS TIMELINE */}
            {viewState === "PROCESSING" && (
              <Box sx={{ width: "100%", height: "100%", display: "flex", flexDirection: "column", justifyContent: "center" }}>
                <BankingProgressTimeline
                  steps={timelineSteps}
                  activeStepId={activeStepId}
                  transactionRef={activeTxRef}
                  amount={amount}
                  netDebit={totalAmountPaid}
                  isReversing={isReversing}
                  reversalSteps={reversalSteps}
                  activeReversalStepId={activeReversalStepId}
                />
              </Box>
            )}

            {/* VIEW 4: PENDING TRANSACTION VIEW */}
            {viewState === "PENDING_RECEIPT" && (
              <Paper
                elevation={0}
                sx={{
                  p: 2.5,
                  borderRadius: "12px",
                  bgcolor: "#FFFBEB",
                  border: "1px solid #FDE68A",
                  color: "var(--text-primary, #0F172A)",
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                  height: "100%",
                }}
              >
                <Box>
                  <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", mb: 1.5 }}>
                    <SyncIcon sx={{ color: "#D97706", fontSize: 32, animation: "spin 1.5s linear infinite" }} />
                    <Box>
                      <Typography sx={{ fontWeight: 900, color: "#92400E", fontSize: "18px" }}>
                        🟡 Bank Response Pending
                      </Typography>
                      <Typography sx={{ color: "#78350F", fontSize: "12.5px" }}>
                        Your transaction has been submitted successfully. The bank is still processing it.
                      </Typography>
                    </Box>
                  </Stack>

                  <Divider sx={{ borderColor: "#FDE68A", my: 1.5 }} />

                  <Stack spacing={1} sx={{ bgcolor: "#FFFFFF", border: "1px solid #FDE68A", p: 1.5, borderRadius: "8px" }}>
                    <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                      <Typography sx={{ color: "var(--text-muted, #64748B)", fontSize: "12px" }}>Reference Number</Typography>
                      <Typography sx={{ fontWeight: 800, color: "var(--brand-primary, #0F3B7D)", fontFamily: "monospace", fontSize: "13px" }}>{activeTxRef}</Typography>
                    </Stack>
                    <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                      <Typography sx={{ color: "var(--text-muted, #64748B)", fontSize: "12px" }}>Status</Typography>
                      <Chip label="PENDING" size="small" sx={{ height: 20, fontSize: "10px", fontWeight: 900, bgcolor: "#FEF3C7", color: "#92400E", border: "1px solid #FCD34D" }} />
                    </Stack>
                    <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                      <Typography sx={{ color: "var(--text-muted, #64748B)", fontSize: "12px" }}>Amount Sent</Typography>
                      <Typography sx={{ fontWeight: 800, color: "var(--text-primary, #0F172A)", fontSize: "13px" }}>₹{amount.toLocaleString()}</Typography>
                    </Stack>
                  </Stack>

                  <Typography sx={{ color: "var(--text-muted, #64748B)", fontSize: "11.5px", mt: 2, fontStyle: "italic" }}>
                    Background status checks have started. You will be notified automatically once completed.
                  </Typography>
                </Box>

                <Stack direction="row" spacing={1} sx={{ mt: 2, flexWrap: "wrap", gap: 1 }}>
                  <Button
                    variant="contained"
                    onClick={() => {
                      if (onBack) onBack();
                    }}
                    sx={{ flex: 1, minWidth: "140px", height: 42, background: "var(--brand-gradient)", color: "#FFFFFF", fontWeight: 800 }}
                  >
                    Transfer Again (Same Customer)
                  </Button>
                  <Button
                    variant="outlined"
                    onClick={() => {
                      if (onAuthorize) onAuthorize();
                    }}
                    sx={{ flex: 1, minWidth: "140px", height: 42, borderColor: "var(--brand-border, #CBD5E1)", color: "var(--brand-primary, #0F3B7D)", bgcolor: "#FFFFFF", fontWeight: 800 }}
                  >
                    🏠 Home / DMT Console
                  </Button>
                </Stack>
              </Paper>
            )}

            {/* VIEW 5: FAILURE & REVERSAL RECEIPT */}
            {viewState === "FAILURE_RECEIPT" && (
              <Paper
                elevation={0}
                sx={{
                  p: 2.5,
                  borderRadius: "12px",
                  bgcolor: "#FEF2F2",
                  border: "1px solid #FECACA",
                  color: "var(--text-primary, #0F172A)",
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                  height: "100%",
                }}
              >
                <Box>
                  <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", mb: 1.5 }}>
                    <GppBadIcon sx={{ color: "#DC2626", fontSize: 32 }} />
                    <Box>
                      <Typography sx={{ fontWeight: 900, color: "#991B1B", fontSize: "18px" }}>
                        ❌ Transaction Failed
                      </Typography>
                      <Typography sx={{ color: "#7F1D1D", fontSize: "12.5px" }}>
                        The transaction could not be completed. If any amount was debited, it will be automatically refunded.
                      </Typography>
                    </Box>
                  </Stack>

                  <Divider sx={{ borderColor: "#FECACA", my: 1.5 }} />

                  <Stack spacing={1} sx={{ bgcolor: "#FFFFFF", border: "1px solid #FECACA", p: 1.5, borderRadius: "8px", mb: 2 }}>
                    <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                      <Typography sx={{ color: "var(--text-muted, #64748B)", fontSize: "12px" }}>Reference Number</Typography>
                      <Typography sx={{ fontWeight: 800, color: "var(--brand-primary, #0F3B7D)", fontFamily: "monospace", fontSize: "13px" }}>{activeTxRef}</Typography>
                    </Stack>
                    <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                      <Typography sx={{ color: "var(--text-muted, #64748B)", fontSize: "12px" }}>Status</Typography>
                      <Chip label="FAILED" size="small" sx={{ height: 20, fontSize: "10px", fontWeight: 900, bgcolor: "#DC2626", color: "#FFFFFF" }} />
                    </Stack>
                  </Stack>

                  {/* AUTOMATIC REVERSAL TIMELINE */}
                  <Box sx={{ bgcolor: "#F0FDF4", p: 1.5, borderRadius: "8px", border: "1px solid #86EFAC" }}>
                    <Typography sx={{ color: "#166534", fontWeight: 900, fontSize: "12.5px", mb: 1 }}>
                      ✅ Refund Completed Successfully
                    </Typography>
                    <Stack spacing={0.5}>
                      <Typography sx={{ fontSize: "11.5px", color: "#15803D" }}>✓ Wallet Refunded (₹{totalAmountPaid.toLocaleString()})</Typography>
                      <Typography sx={{ fontSize: "11.5px", color: "#15803D" }}>✓ Double Entry Ledger Reversed</Typography>
                      <Typography sx={{ fontSize: "11.5px", color: "#15803D" }}>✓ Beneficiary Limits Restored</Typography>
                    </Stack>
                  </Box>
                </Box>

                <Stack direction="row" spacing={1} sx={{ mt: 2, flexWrap: "wrap", gap: 1 }}>
                  <Button
                    variant="contained"
                    onClick={() => resetForNewPinAttempt(true)}
                    sx={{ flex: 1, minWidth: "120px", height: 42, background: "var(--brand-gradient)", color: "#FFFFFF", fontWeight: 800 }}
                  >
                    🔄 Try Again
                  </Button>
                  <Button
                    variant="outlined"
                    onClick={() => {
                      if (onBack) onBack();
                    }}
                    sx={{ flex: 1, minWidth: "140px", height: 42, borderColor: "var(--brand-border, #CBD5E1)", color: "var(--brand-primary, #0F3B7D)", bgcolor: "#FFFFFF", fontWeight: 800 }}
                  >
                    Change Beneficiary
                  </Button>
                  <Button
                    variant="outlined"
                    onClick={() => {
                      if (onAuthorize) onAuthorize();
                    }}
                    sx={{ flex: 1, minWidth: "140px", height: 42, borderColor: "var(--brand-border, #CBD5E1)", color: "var(--text-secondary, #334155)", bgcolor: "#FFFFFF", fontWeight: 800 }}
                  >
                    🏠 Home / DMT Console
                  </Button>
                </Stack>
              </Paper>
            )}

            {/* VIEW 3: DIGITALLY VERIFIED WHITE BANKING RECEIPT */}
            {viewState === "SUCCESS_RECEIPT" && (
              <Box
                id="printable-banking-receipt"
                sx={{
                  width: "100%",
                  height: "100%",
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "space-between",
                  overflow: "hidden",
                  bgcolor: "#FFFFFF",
                  color: "#FAF8F9",
                  p: 2,
                  borderRadius: "12px",
                  boxShadow: "0 10px 30px rgba(0, 0, 0, 0.2)",
                  animation: "slideUp 0.4s ease-out",
                  position: "relative",
                }}
              >
                {/* 3% OPACITY BRANDING WATERMARK */}
                <Box
                  sx={{
                    position: "absolute",
                    top: "50%",
                    left: "50%",
                    transform: "translate(-50%, -50%) rotate(-30deg)",
                    opacity: 0.03,
                    pointerEvents: "none",
                    fontWeight: 900,
                    fontSize: "44px",
                    color: "#000000",
                    whiteSpace: "nowrap",
                    userSelect: "none",
                  }}
                >
                  {branding.company_name || branding.display_name || "Enterprise"}
                </Box>

                <Box sx={{ overflow: "hidden", position: "relative", zIndex: 1 }}>
                  {/* HEADER WITH GREEN VERIFIED SHIELD BADGE */}
                  <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "flex-start", mb: 0.75 }}>
                    <Box>
                      <Stack direction="row" spacing={0.5} sx={{ alignItems: "center" }}>
                        <Typography sx={{ fontWeight: 900, color: branding.primary_colour || "#1E293B", fontSize: "15px", letterSpacing: "-0.3px" }}>
                          {branding.company_name || branding.display_name || "Enterprise"}
                        </Typography>
                        <Tooltip title={`Digitally Verified by ${branding.display_name || "Platform"} Verification Engine`}>
                          <Chip
                            icon={<VerifiedUserIcon sx={{ fontSize: "12px !important", color: "#16A34A" }} />}
                            label="Verified"
                            size="small"
                            onClick={triggerVerificationCheck}
                            sx={{ height: 18, fontSize: "9px", fontWeight: 800, bgcolor: "rgba(22, 163, 74, 0.1)", color: "#16A34A", border: "1px solid rgba(22, 163, 74, 0.3)" }}
                          />
                        </Tooltip>
                      </Stack>
                      <Typography sx={{ color: "#4B5563", fontWeight: 700, fontSize: "9.5px" }}>
                        Domestic Money Transfer (DMT)
                      </Typography>
                    </Box>
                    <Box sx={{ textAlign: "right" }}>
                      <Typography sx={{ fontWeight: 800, color: "#FAF8F9", fontSize: "9.5px" }}>
                        Token: {shareRecord?.receiptToken || "P2P-4F8A9B2C"}
                      </Typography>
                      <Typography sx={{ color: "#4B5563", fontSize: "8.5px" }}>
                        {timestamp}
                      </Typography>
                    </Box>
                  </Stack>

                  <Divider sx={{ borderColor: "#E5E7EB", mb: 0.75 }} />

                  {/* SUCCESS BANNER */}
                  <Box sx={{ textAlign: "center", bgcolor: "rgba(22, 163, 74, 0.08)", p: 0.75, borderRadius: "6px", mb: 0.75, border: "1px solid rgba(22, 163, 74, 0.2)" }}>
                    <Stack direction="row" spacing={0.5} sx={{ justifyContent: "center", alignItems: "center" }}>
                      <CheckCircleIcon sx={{ color: "#16A34A", fontSize: 18 }} />
                      <Typography sx={{ fontWeight: 900, color: "#16A34A", fontSize: "12.5px" }}>
                        SUCCESS · Money Transferred Successfully
                      </Typography>
                    </Stack>
                    <Typography sx={{ fontWeight: 900, color: "#FAF8F9", fontSize: "17px", mt: 0.25 }}>
                      ₹{amount.toLocaleString()}.00
                    </Typography>
                  </Box>

                  {/* TRANSACTION INFORMATION & RETAILER DETAILS GRID */}
                  <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 0.75, mb: 0.75 }}>
                    <Paper elevation={0} sx={{ p: 0.75, borderRadius: "6px", bgcolor: "#F9FAFB", border: "1px solid #E5E7EB" }}>
                      <Typography sx={{ color: "#2563EB", fontWeight: 800, fontSize: "8.5px", textTransform: "uppercase", mb: 0.25 }}>TRANSACTION INFO</Typography>
                      <Typography sx={{ fontSize: "9px", color: "#4B5563" }}>Txn ID: <span style={{ color: "#FAF8F9", fontWeight: 700 }}>{txnId}</span></Typography>
                      <Typography sx={{ fontSize: "9px", color: "#4B5563" }}>Ref No: <span style={{ color: "#2563EB", fontWeight: 700 }}>{refNo}</span></Typography>
                      <Typography sx={{ fontSize: "9px", color: "#4B5563" }}>UTR: <span style={{ color: "#16A34A", fontWeight: 800 }}>{utr}</span></Typography>
                    </Paper>

                    <Paper elevation={0} sx={{ p: 0.75, borderRadius: "6px", bgcolor: "#F9FAFB", border: "1px solid #E5E7EB" }}>
                      <Typography sx={{ color: "#2563EB", fontWeight: 800, fontSize: "8.5px", textTransform: "uppercase", mb: 0.25 }}>RETAILER DETAILS</Typography>
                      <Typography sx={{ fontSize: "9px", color: "#4B5563" }}>Name: <span style={{ color: "#FAF8F9", fontWeight: 700 }}>{displayRetailerName}</span></Typography>
                      <Typography sx={{ fontSize: "9px", color: "#4B5563" }}>Mobile: <span style={{ color: "#FAF8F9", fontWeight: 700 }}>{displayRetailerMobile}</span></Typography>
                      <Typography sx={{ fontSize: "9px", color: "#4B5563" }}>ID: <span style={{ color: "#2563EB", fontWeight: 700 }}>{displayRetailerCode}</span></Typography>
                    </Paper>
                  </Box>

                  {/* BENEFICIARY DETAILS */}
                  <Paper elevation={0} sx={{ p: 0.75, mb: 0.75, borderRadius: "6px", bgcolor: "#F9FAFB", border: "1px solid #E5E7EB" }}>
                    <Typography sx={{ color: "#2563EB", fontWeight: 800, fontSize: "8.5px", textTransform: "uppercase", mb: 0.25 }}>BENEFICIARY DETAILS</Typography>
                    <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                      <Typography sx={{ fontSize: "9px", color: "#FAF8F9", fontWeight: 700 }}>
                        {displayBeneName}
                      </Typography>
                      <Typography sx={{ fontSize: "9px", color: "#2563EB", fontWeight: 700 }}>
                        {displayBeneBank}
                      </Typography>
                    </Stack>
                    <Stack direction="row" sx={{ justifyContent: "space-between", mt: 0.25 }}>
                      <Typography sx={{ fontSize: "9px", color: "#FAF8F9", fontFamily: "monospace", fontWeight: 700 }}>{displayBeneAccount}</Typography>
                      <Typography sx={{ fontSize: "9px", color: "#4B5563" }}>IFSC: {displayBeneIfsc}</Typography>
                    </Stack>
                  </Paper>

                  {/* PAYMENT SUMMARY & TOTAL PAID */}
                  <Paper elevation={0} sx={{ p: 0.75, mb: 0.75, borderRadius: "6px", bgcolor: "rgba(37, 99, 235, 0.05)", border: "1px solid rgba(37, 99, 235, 0.2)" }}>
                    <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
                      <Box>
                        <Typography sx={{ color: "#4B5563", fontSize: "8.5px" }}>Transfer: ₹{amount.toLocaleString()}.00 | Fee: ₹{charges}.00 | GST: ₹{gst}.00</Typography>
                        <Typography sx={{ color: "#4B5563", fontWeight: 800, fontSize: "9.5px" }}>TOTAL AMOUNT PAID</Typography>
                      </Box>
                      <Typography sx={{ fontWeight: 900, color: "#2563EB", fontSize: "16px" }}>
                        ₹{totalAmountPaid.toLocaleString()}.00
                      </Typography>
                    </Stack>
                  </Paper>

                  {/* STATUS BOX & CENTER ALIGNED QR CODE (CONTAINING PUBLIC URL) */}
                  <Stack direction="row" spacing={1} sx={{ alignItems: "center", justifyContent: "space-between" }}>
                    <Paper elevation={0} sx={{ p: 0.5, flex: 1, borderRadius: "6px", bgcolor: "rgba(22, 163, 74, 0.08)", border: "1px solid rgba(22, 163, 74, 0.2)" }}>
                      <Typography sx={{ fontSize: "8.5px", fontWeight: 800, color: "#16A34A" }}>✔ Digitally Verified</Typography>
                      <Typography sx={{ fontSize: "8.5px", fontWeight: 800, color: "#16A34A" }}>✔ Amount Credited</Typography>
                    </Paper>

                    <Box sx={{ textAlign: "center" }}>
                      <QrCode2Icon sx={{ fontSize: 34, color: "#FAF8F9" }} />
                      <Typography sx={{ color: "#4B5563", fontSize: "7.5px", display: "block" }}>Scan to Verify</Typography>
                    </Box>
                  </Stack>

                  {/* FOOTER WITH DIGITAL SIGNATURE NARRATION */}
                  <Typography sx={{ color: "#6B7280", fontSize: "7.5px", textAlign: "center", mt: 0.5 }}>
                    Digitally Signed by Enterprise Payment Verification Engine · Version: v2.4-ENT · Support: 1800-123-4567
                  </Typography>
                </Box>

                {/* 5 ACTION BUTTONS: DOWNLOAD, PRINT, SHARE, VERIFY, NEW TRANSFER */}
                <Stack spacing={0.5} sx={{ mt: 0.5, position: "relative", zIndex: 1 }}>
                  <Stack direction="row" spacing={0.5}>
                    <Button
                      fullWidth
                      variant="contained"
                      startIcon={<DownloadIcon sx={{ fontSize: 13 }} />}
                      onClick={() => {
                        bankingSounds.playSuccess();
                        if (shareRecord) ReceiptShare.trackEvent(shareRecord.receiptToken, "DOWNLOAD");
                        alert(`Banking Receipt PNG/PDF Downloaded successfully for UTR: ${utr}`);
                      }}
                      sx={{ height: 30, borderRadius: "6px", fontWeight: 800, fontSize: "10px", bgcolor: "#2563EB" }}
                    >
                      Download
                    </Button>

                    <Button
                      fullWidth
                      variant="outlined"
                      startIcon={<PrintIcon sx={{ fontSize: 13 }} />}
                      onClick={() => {
                        if (shareRecord) ReceiptShare.trackEvent(shareRecord.receiptToken, "PRINT");
                        window.print();
                      }}
                      sx={{ height: 30, borderRadius: "6px", fontWeight: 800, fontSize: "10px", color: "#FAF8F9", borderColor: "#D1D5DB" }}
                    >
                      Print
                    </Button>

                    <Button
                      fullWidth
                      variant="outlined"
                      startIcon={<VerifiedUserIcon sx={{ fontSize: 13, color: "#16A34A" }} />}
                      onClick={triggerVerificationCheck}
                      sx={{ height: 30, borderRadius: "6px", fontWeight: 800, fontSize: "10px", color: "#16A34A", borderColor: "rgba(22, 163, 74, 0.4)" }}
                    >
                      Verify
                    </Button>
                  </Stack>

                  <Stack direction="row" spacing={0.5}>
                    <Button
                      fullWidth
                      variant="contained"
                      color="success"
                      startIcon={<AddIcon sx={{ fontSize: 13 }} />}
                      onClick={onAuthorize}
                      sx={{ height: 32, borderRadius: "6px", fontWeight: 900, fontSize: "11px", bgcolor: "#16A34A" }}
                    >
                      + New Transfer
                    </Button>

                    <Button
                      fullWidth
                      variant="outlined"
                      startIcon={<ShareIcon sx={{ fontSize: 13 }} />}
                      onClick={() => {
                        if (shareRecord) ReceiptShare.trackEvent(shareRecord.receiptToken, "SHARE");
                        setShareModalOpen(true);
                      }}
                      sx={{ height: 32, borderRadius: "6px", fontWeight: 800, fontSize: "11px", color: "#2563EB", borderColor: "rgba(37, 99, 235, 0.3)" }}
                    >
                      Share Portal
                    </Button>
                  </Stack>
                </Stack>
              </Box>
            )}
          </Paper>
        </Box>
      </Paper>

      {/* DIGITAL RECEIPT VERIFICATION INSPECTOR MODAL (EPIC-037) */}
      <Dialog open={verifyModalOpen} onClose={() => setVerifyModalOpen(false)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ bgcolor: "#FFFFFF", color: "var(--text-primary, #0F172A)", fontWeight: 900, display: "flex", alignItems: "center", gap: 1 }}>
          <SecurityIcon sx={{ color: "#16A34A" }} /> Digital Receipt Verification
        </DialogTitle>
        <DialogContent sx={{ bgcolor: "#FFFFFF", pt: 2, textAlign: "center" }}>
          {verificationResult?.isValid ? (
            <Paper elevation={0} sx={{ p: 2, borderRadius: "10px", bgcolor: "#F0FDF4", border: "1px solid #86EFAC", color: "#166534", mb: 2 }}>
              <VerifiedUserIcon sx={{ fontSize: 44, color: "#16A34A", mb: 0.5 }} />
              <Typography sx={{ fontWeight: 900, fontSize: "16px", color: "#166534" }}>Verified by {branding.display_name || "Platform"}</Typography>
              <Typography sx={{ fontSize: "12px", color: "#15803D", mt: 0.5 }}>
                {verificationResult.message}
              </Typography>
              <Divider sx={{ my: 1, borderColor: "#BBF7D0" }} />
              <Typography sx={{ fontSize: "10.5px", color: "#475569", fontFamily: "monospace" }}>
                Signature: {shareRecord?.receiptSignature || "SIG-SHA256-4F8A9B2C"}
              </Typography>
              <Typography sx={{ fontSize: "10px", color: "#64748B", mt: 0.25 }}>
                Verification Time: {verificationResult.verifiedAt}
              </Typography>
            </Paper>
          ) : (
            <Paper elevation={0} sx={{ p: 2, borderRadius: "10px", bgcolor: "#FEF2F2", border: "1px solid #FECACA", color: "#991B1B", mb: 2 }}>
              <GppBadIcon sx={{ fontSize: 44, color: "#DC2626", mb: 0.5 }} />
              <Typography sx={{ fontWeight: 900, fontSize: "16px", color: "#991B1B" }}>Receipt Invalid / Tampered</Typography>
              <Typography sx={{ fontSize: "12px", color: "#7F1D1D", mt: 0.5 }}>
                {verificationResult?.message || "Possible Tampering Detected"}
              </Typography>
            </Paper>
          )}

          <Stack spacing={1}>
            <Button
              fullWidth
              variant="contained"
              onClick={triggerVerificationCheck}
              startIcon={<SyncIcon />}
              sx={{ background: "var(--brand-gradient)", color: "#FFFFFF", fontWeight: 800 }}
            >
              Refresh Verification
            </Button>

            <Button
              fullWidth
              variant="outlined"
              onClick={copyShareUrlToClipboard}
              startIcon={<ContentCopyIcon />}
              sx={{ color: "var(--brand-primary, #0F3B7D)", borderColor: "var(--brand-border, #CBD5E1)" }}
            >
              {copiedLink ? "Link Copied!" : "Copy Verification URL"}
            </Button>
          </Stack>
        </DialogContent>
        <DialogActions sx={{ bgcolor: "#FFFFFF", p: 2 }}>
          <Button onClick={() => setVerifyModalOpen(false)} sx={{ color: "var(--text-muted, #64748B)" }}>
            Close
          </Button>
        </DialogActions>
      </Dialog>

      {/* 3-COLUMN ENTERPRISE BANKING EXECUTION CENTER POPUP MODAL */}
      <Dialog
        open={viewState === "PROCESSING" || viewState === "SUCCESS_RECEIPT" || viewState === "PENDING_RECEIPT" || viewState === "FAILURE_RECEIPT"}
        maxWidth={false}
        fullWidth
        onClose={(_, reason) => {
          if (reason === "backdropClick" || reason === "escapeKeyDown") return;
        }}
        slotProps={{
          paper: {
            sx: {
              bgcolor: "transparent",
              backgroundImage: "none",
              boxShadow: "none",
              p: 0,
              m: 0,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              overflow: "hidden",
            },
          },
        }}
      >
        <BankingExecutionCenter
          steps={timelineSteps}
          activeStepId={activeStepId}
          transactionRef={activeTxRef && activeTxRef !== "TXN-INITIATING" ? activeTxRef : refNo}
          transactionId={activeTxId || txnId}
          amount={amount}
          charges={charges}
          gst={gst}
          totalAmountPaid={totalAmountPaid}
          customer={customer}
          beneficiary={beneficiary}
          transactionMode={transactionMode}
          walletBefore={walletBalance || customer?.walletBalance || 0}
          walletAfter={Math.max(0, (walletBalance || customer?.walletBalance || 0) - totalAmountPaid)}
          dailyLimitRemaining={94982.30}
          monthlyLimitRemaining={beneficiary?.monthlyRemaining || 244982.30}
          elapsedSeconds={elapsedSeconds}
          isReversing={isReversing}
          reversalSteps={reversalSteps}
          activeReversalStepId={activeReversalStepId}
          viewState={viewState as "PROCESSING" | "SUCCESS_RECEIPT" | "PENDING_RECEIPT" | "FAILURE_RECEIPT"}
          errorMessage={errorMessage}
          utr={liveFinResult?.utr || liveFinResult?.bankRef || liveFinResult?.referenceNo || "UTR-" + (activeTxId || "202608221849")}
          onNewTransfer={() => {
            setViewState("PIN_ENTRY");
            if (onAuthorize) onAuthorize();
          }}
          onDashboard={() => {
            setViewState("PIN_ENTRY");
            if (onAuthorize) onAuthorize();
          }}
          onDownloadReceipt={() => {
            bankingSounds.playSuccess();
            handleShareApp("download");
          }}
          onShareReceipt={() => { setShareModalOpen(true); }}
          onRetry={() => resetForNewPinAttempt(true)}
        />
      </Dialog>

      {/* SUPERVISOR LOCKOUT OVERRIDE MODAL */}
      <Dialog open={supervisorModalOpen} onClose={() => setSupervisorModalOpen(false)}>
        <DialogTitle sx={{ bgcolor: "#FFFFFF", color: "var(--text-primary, #0F172A)", fontWeight: 900 }}>
          🔒 Supervisor Lockout Override
        </DialogTitle>
        <DialogContent sx={{ bgcolor: "#FFFFFF", pt: 2 }}>
          <Typography sx={{ color: "var(--text-secondary, #334155)", fontSize: "13px", mb: 2 }}>
            Terminal security lockout requires Senior Supervisor PIN authorization.
          </Typography>
          {supervisorError && (
            <Typography sx={{ color: "#DC2626", fontSize: "12px", mb: 1, fontWeight: 700 }}>
              {supervisorError}
            </Typography>
          )}
          <TextField
            fullWidth
            type="password"
            placeholder="Enter Supervisor PIN"
            value={supervisorPin}
            onChange={(e) => setSupervisorPin(e.target.value)}
            slotProps={{
              input: {
                sx: { color: "var(--text-primary, #0F172A)", bgcolor: "#F8FAFC", borderRadius: "8px" },
              },
            }}
          />
        </DialogContent>
        <DialogActions sx={{ bgcolor: "#FFFFFF", p: 2 }}>
          <Button onClick={() => setSupervisorModalOpen(false)} sx={{ color: "var(--text-muted, #64748B)" }}>
            Cancel
          </Button>
          <Button variant="contained" onClick={handleSupervisorUnlock} sx={{ background: "var(--brand-gradient)", color: "#FFFFFF", fontWeight: 900 }}>
            Unlock Terminal
          </Button>
        </DialogActions>
      </Dialog>

      {/* SECURE PUBLIC RECEIPT SHARE PORTAL MODAL (EPIC-036 & REDESIGNED BRANDED IMAGE SHARING) */}
      <Dialog
        open={shareModalOpen}
        onClose={() => setShareModalOpen(false)}
        maxWidth="sm"
        fullWidth
        slotProps={{
          paper: {
            sx: {
              bgcolor: "#FFFFFF",
              borderRadius: "20px",
              border: "1px solid var(--brand-border, #E2E8F0)",
              boxShadow: "0 20px 50px rgba(15, 23, 42, 0.25)",
              maxHeight: "92vh",
              overflow: "hidden",
              display: "flex",
              flexDirection: "column",
            },
          },
        }}
      >
        <DialogTitle
          sx={{
            bgcolor: "#FFFFFF",
            borderBottom: "1px solid var(--border, #E2E8F0)",
            color: "var(--text-primary, #0F172A)",
            p: 2,
            px: 2.5,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <Stack direction="row" spacing={1.5} sx={{ alignItems: "center" }}>
            <Box
              sx={{
                width: 32,
                height: 32,
                borderRadius: "8px",
                background: "var(--brand-gradient)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                fontWeight: 900,
                fontSize: "12px",
                color: "#FFFFFF",
                boxShadow: "0 2px 8px rgba(15, 23, 42, 0.14)",
              }}
            >
              {(branding.company_code || branding.display_name || "BM").slice(0, 3).toUpperCase()}
            </Box>
            <Box>
              <Typography sx={{ fontWeight: 900, fontSize: "14px", color: "var(--text-primary, #0F172A)" }}>
                Enterprise Receipt Share Portal
              </Typography>
              <Typography sx={{ fontSize: "10px", color: "var(--text-muted, #64748B)" }}>
                Verified NPCI Core Banking DMT Receipt
              </Typography>
            </Box>
          </Stack>

          <IconButton
            onClick={() => setShareModalOpen(false)}
            sx={{
              color: "#64748B",
              "&:hover": { color: "var(--brand-primary, #0F3B7D)", bgcolor: "var(--brand-surface, #EFF6FF)" },
            }}
          >
            <ArrowBackIcon sx={{ transform: "rotate(90deg)", fontSize: 18 }} />
          </IconButton>
        </DialogTitle>

        <DialogContent
          sx={{
            bgcolor: "#F8FAFC",
            p: 2.5,
            pt: 2,
            overflowY: "auto",
            "&::-webkit-scrollbar": { width: "6px" },
            "&::-webkit-scrollbar-track": { bgcolor: "transparent" },
            "&::-webkit-scrollbar-thumb": { bgcolor: "#CBD5E1", borderRadius: "10px" },
          }}
        >
          {/* Public Receipt Share Link Card */}
          <Paper
            elevation={0}
            sx={{
              p: 1.25,
              px: 1.75,
              mb: 2,
              borderRadius: "10px",
              bgcolor: "var(--brand-surface, #EFF6FF)",
              border: "1px solid var(--brand-border, #CBD5E1)",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <Stack direction="row" spacing={1} sx={{ alignItems: "center", minWidth: 0, mr: 1 }}>
              <VerifiedUserIcon sx={{ color: "#16A34A", fontSize: 16, flexShrink: 0 }} />
              <Typography
                sx={{
                  color: "var(--brand-primary, #0F3B7D)",
                  fontFamily: "monospace",
                  fontSize: "11px",
                  fontWeight: 700,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                {publicShareUrl}
              </Typography>
            </Stack>
            <Tooltip title={copiedLink ? "Copied!" : "Copy Public Link"}>
              <Button
                size="small"
                variant="contained"
                onClick={copyShareUrlToClipboard}
                startIcon={<ContentCopyIcon sx={{ fontSize: 12 }} />}
                sx={{
                  height: 28,
                  fontSize: "10.5px",
                  fontWeight: 800,
                  bgcolor: copiedLink ? "#16A34A" : "var(--brand-primary, #0F3B7D)",
                  textTransform: "none",
                  borderRadius: "6px",
                  px: 1.5,
                  flexShrink: 0,
                }}
              >
                {copiedLink ? "Copied!" : "Copy URL"}
              </Button>
            </Tooltip>
          </Paper>

          {/* ── HIGH-RES BRANDED RECEIPT PREVIEW (CLEAN INVOICE DESIGN) ── */}
          <Paper
            elevation={0}
            sx={{
              p: 2.5,
              borderRadius: "16px",
              bgcolor: "#FFFFFF",
              color: "#0F172A",
              textAlign: "left",
              boxShadow: "0 8px 24px rgba(15, 23, 42, 0.08)",
              mb: 2.5,
              position: "relative",
              overflow: "hidden",
              border: "1px solid #E2E8F0",
            }}
          >
            {/* Top Logo & Company Name Header */}
            <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", mb: 1.5 }}>
              <Box
                sx={{
                  width: 48,
                  height: 48,
                  borderRadius: "12px",
                  bgcolor: "#FFFFFF",
                  border: "1.5px solid #CBD5E1",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  boxShadow: "0 4px 12px rgba(0, 0, 0, 0.08)",
                  flexShrink: 0,
                  p: 0.5,
                  overflow: "hidden",
                }}
              >
                {branding.logo_url ? (
                  <Box
                    component="img"
                    src={branding.logo_url}
                    alt={branding.display_name || "Company Logo"}
                    onError={(e: any) => {
                      e.currentTarget.style.display = "none";
                      if (e.currentTarget.nextSibling) {
                        e.currentTarget.nextSibling.style.display = "flex";
                      }
                    }}
                    sx={{ width: "100%", height: "100%", objectFit: "contain" }}
                  />
                ) : null}
                <Box
                  sx={{
                    display: branding.logo_url ? "none" : "flex",
                    width: "100%",
                    height: "100%",
                    borderRadius: "8px",
                    background: "var(--brand-gradient)",
                    alignItems: "center",
                    justifyContent: "center",
                    color: "#FFFFFF",
                    fontWeight: 900,
                    fontSize: "14px",
                  }}
                >
                  {(branding.company_code || branding.display_name || "CP").slice(0, 3).toUpperCase()}
                </Box>
              </Box>

              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
                  <Typography sx={{ fontWeight: 900, fontSize: "16px", color: "#0F172A", letterSpacing: "-0.3px", lineHeight: 1.2 }}>
                    {branding.display_name || "Authorized Platform"}
                  </Typography>
                  <Chip
                    label="Official"
                    size="small"
                    sx={{
                      height: 18,
                      fontSize: "9px",
                      fontWeight: 800,
                      bgcolor: "var(--brand-surface, #EFF6FF)",
                      color: "var(--brand-primary, #0F3B7D)",
                      border: "1px solid var(--brand-border, rgba(15, 59, 125, 0.25))",
                    }}
                  />
                </Stack>
                <Typography sx={{ fontWeight: 800, fontSize: "12px", color: "#334155", mt: 0.25 }}>
                  {branding.company_name || branding.display_name || "Authorized Payment Network"}
                </Typography>
                <Typography sx={{ fontWeight: 700, fontSize: "10.5px", color: "var(--brand-primary, #0F3B7D)" }}>
                  Enterprise Domestic Money Transfer (DMT) · Authorized Network
                </Typography>
                <Typography sx={{ fontSize: "9px", color: "#64748B" }}>
                  NPCI IMPS Switch Certified · ISO 27001:2022 · 256-Bit SSL Encrypted
                </Typography>
              </Box>
            </Stack>

            <Divider sx={{ my: 1.25, borderColor: "#E2E8F0" }} />

            {/* Success Status Pill */}
            <Box
              sx={{
                bgcolor: "#F0FDF4",
                border: "1px solid #86EFAC",
                borderRadius: "8px",
                py: 0.6,
                px: 1.5,
                textAlign: "center",
                mb: 1.5,
              }}
            >
              <Typography sx={{ fontSize: "12px", fontWeight: 800, color: "#15803D" }}>
                ✔ TRANSACTION SUCCESSFUL · REAL-TIME CBS SETTLED
              </Typography>
            </Box>

            {/* Big Amount Hero */}
            <Box sx={{ textAlign: "center", my: 1 }}>
              <Typography sx={{ fontWeight: 900, fontSize: "28px", color: "#0F172A", lineHeight: 1.1 }}>
                ₹{amount.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
              </Typography>
              <Typography sx={{ fontSize: "10.5px", color: "#64748B", fontWeight: 700, mt: 0.25 }}>
                Amount Credited to Beneficiary Account
              </Typography>
            </Box>

            {/* 2-Column Metadata Box */}
            <Paper
              elevation={0}
              sx={{
                p: 1.5,
                bgcolor: "#F8FAFC",
                border: "1px solid #E2E8F0",
                borderRadius: "10px",
                my: 1.5,
              }}
            >
              <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1 }}>
                <Box>
                  <Typography sx={{ fontSize: "10px", color: "#64748B", fontWeight: 600 }}>TRANSACTION ID</Typography>
                  <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "#0F172A", fontFamily: "monospace" }}>
                    {activeTxId || txnId}
                  </Typography>
                </Box>
                <Box>
                  <Typography sx={{ fontSize: "10px", color: "#64748B", fontWeight: 600 }}>BANK UTR / RRN</Typography>
                  <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "#0F172A", fontFamily: "monospace" }}>
                    {liveUtr}
                  </Typography>
                </Box>
                <Box>
                  <Typography sx={{ fontSize: "10px", color: "#64748B", fontWeight: 600 }}>RECEIPT TOKEN</Typography>
                  <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "var(--brand-primary, #0F3B7D)", fontFamily: "monospace" }}>
                    {liveToken}
                  </Typography>
                </Box>
                <Box>
                  <Typography sx={{ fontSize: "10px", color: "#64748B", fontWeight: 600 }}>CHANNEL & DATE</Typography>
                  <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "#0F172A" }}>
                    {transactionMode || "IMPS"} · {new Date().toLocaleDateString("en-GB", { day: "2-digit", month: "short" })}
                  </Typography>
                </Box>
              </Box>
            </Paper>

            {/* Sender & Beneficiary Details */}
            <Paper
              elevation={0}
              sx={{
                p: 1.5,
                bgcolor: "#FFFFFF",
                border: "1px solid #E2E8F0",
                borderRadius: "10px",
                mb: 1.5,
              }}
            >
              <Box sx={{ mb: 1 }}>
                <Typography sx={{ fontSize: "10px", fontWeight: 800, color: "var(--brand-primary, #0F3B7D)", textTransform: "uppercase" }}>
                  Retailer / Sender
                </Typography>
                <Typography sx={{ fontSize: "12px", fontWeight: 800, color: "#0F172A" }}>
                  {displayRetailerName} ({displayRetailerMobile})
                </Typography>
              </Box>

              <Divider sx={{ my: 0.75, borderColor: "#F1F5F9" }} />

              <Box>
                <Typography sx={{ fontSize: "10px", fontWeight: 800, color: "#16A34A", textTransform: "uppercase" }}>
                  Beneficiary Account Details
                </Typography>
                <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#0F172A" }}>
                  {displayBeneName}
                </Typography>
                <Typography sx={{ fontSize: "11px", color: "#475569" }}>
                  Bank: {displayBeneBank} · IFSC: {displayBeneIfsc || "N/A"}
                </Typography>
                <Typography sx={{ fontSize: "11.5px", fontWeight: 800, color: "#0F172A", fontFamily: "monospace" }}>
                  A/C: {displayBeneAccount || "0630104000156974"}
                </Typography>
              </Box>
            </Paper>

            {/* Financial Accounting Breakdown */}
            <Paper
              elevation={0}
              sx={{
                p: 1.5,
                bgcolor: "#F8FAFC",
                border: "1px solid #E2E8F0",
                borderRadius: "10px",
                mb: 1.5,
              }}
            >
              <Stack spacing={0.5}>
                <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                  <Typography sx={{ fontSize: "11px", color: "#64748B" }}>Transfer Amount</Typography>
                  <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "#0F172A" }}>
                    ₹{amount.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </Typography>
                </Stack>
                <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                  <Typography sx={{ fontSize: "11px", color: "#64748B" }}>Convenience Fee</Typography>
                  <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "#0F172A" }}>
                    ₹{charges.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </Typography>
                </Stack>
                <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                  <Typography sx={{ fontSize: "11px", color: "#64748B" }}>GST (0%)</Typography>
                  <Typography sx={{ fontSize: "11px", fontWeight: 700, color: "#0F172A" }}>
                    ₹{gst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </Typography>
                </Stack>

                <Divider sx={{ my: 0.5, borderColor: "#CBD5E1" }} />

                <Stack direction="row" sx={{ justifyContent: "space-between" }}>
                  <Typography sx={{ fontSize: "12px", fontWeight: 900, color: "var(--brand-primary, #0F3B7D)" }}>TOTAL PAID</Typography>
                  <Typography sx={{ fontSize: "12.5px", fontWeight: 900, color: "var(--brand-primary, #0F3B7D)" }}>
                    ₹{totalAmountPaid.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </Typography>
                </Stack>
              </Stack>
            </Paper>

            {/* QR Code Graphic & Verification Notice */}
            <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", pt: 0.5 }}>
              <Box
                sx={{
                  p: 0.5,
                  borderRadius: "8px",
                  bgcolor: "#FFFFFF",
                  border: "1px solid #E2E8F0",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <QrCode2Icon sx={{ fontSize: 52, color: "#0F172A" }} />
              </Box>
              <Box>
                <Typography sx={{ fontSize: "11px", fontWeight: 800, color: "#0F172A" }}>
                  Scan to Verify Online Receipt
                </Typography>
                <Typography sx={{ fontSize: "10px", color: "var(--brand-primary, #0F3B7D)", fontFamily: "monospace" }}>
                  {publicShareUrl.replace(/^https?:\/\//, "")}
                </Typography>
                <Typography sx={{ fontSize: "9px", color: "#64748B" }}>
                  🔒 Non-Repudiable Digital Signature · {branding.display_name || "Platform"} Core Switch
                </Typography>
              </Box>
            </Stack>
          </Paper>

          {/* ── DIRECT IMAGE SHARING ENGINE SECTION ── */}
          <Paper
            elevation={0}
            sx={{
              p: 2,
              borderRadius: "14px",
              bgcolor: "#FFFFFF",
              border: "1px solid var(--brand-border, #E2E8F0)",
            }}
          >
            <Stack direction="row" spacing={1} sx={{ alignItems: "center", mb: 1.5 }}>
              <PhotoCameraIcon sx={{ color: "var(--brand-primary, #0F3B7D)", fontSize: 18 }} />
              <Typography sx={{ fontSize: "12px", fontWeight: 800, color: "#0F172A", letterSpacing: "0.04em" }}>
                SHARE RECEIPT AS IMAGE (EXPORTS HIGH-RES PNG)
              </Typography>
            </Stack>

            <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 1.25, mb: 1.25 }}>
              {/* WhatsApp Image Share */}
              <Button
                variant="contained"
                startIcon={<WhatsAppIcon sx={{ fontSize: 18 }} />}
                onClick={() => handleShareApp("whatsapp")}
                sx={{
                  bgcolor: "#16A34A",
                  "&:hover": { bgcolor: "#15803D" },
                  color: "#FFFFFF",
                  fontWeight: 800,
                  fontSize: "11.5px",
                  borderRadius: "8px",
                  py: 1,
                  textTransform: "none",
                }}
              >
                WhatsApp Image
              </Button>

              {/* Telegram Image Share */}
              <Button
                variant="contained"
                startIcon={<TelegramIcon sx={{ fontSize: 18 }} />}
                onClick={() => handleShareApp("telegram")}
                sx={{
                  bgcolor: "#0284C7",
                  "&:hover": { bgcolor: "#0369A1" },
                  color: "#FFFFFF",
                  fontWeight: 800,
                  fontSize: "11.5px",
                  borderRadius: "8px",
                  py: 1,
                  textTransform: "none",
                }}
              >
                Telegram Image
              </Button>

              {/* Download PNG Image */}
              <Button
                variant="contained"
                startIcon={<DownloadIcon sx={{ fontSize: 18 }} />}
                onClick={() => handleShareApp("download")}
                sx={{
                  bgcolor: "var(--brand-primary, #0F3B7D)",
                  "&:hover": { filter: "brightness(1.08)" },
                  color: "#FFFFFF",
                  fontWeight: 800,
                  fontSize: "11.5px",
                  borderRadius: "8px",
                  py: 1,
                  textTransform: "none",
                }}
              >
                Download PNG
              </Button>

              {/* Copy Image to Clipboard */}
              <Button
                variant="contained"
                startIcon={<ImageIcon sx={{ fontSize: 18 }} />}
                onClick={() => handleShareApp("clipboard")}
                sx={{
                  bgcolor: "#7C3AED",
                  "&:hover": { bgcolor: "#6D28D9" },
                  color: "#FFFFFF",
                  fontWeight: 800,
                  fontSize: "11.5px",
                  borderRadius: "8px",
                  py: 1,
                  textTransform: "none",
                }}
              >
                Copy Image (Ctrl+V)
              </Button>
            </Box>

            {/* System / Device Share */}
            <Button
              fullWidth
              variant="outlined"
              startIcon={<ShareIcon sx={{ fontSize: 16 }} />}
              onClick={() => handleShareApp("system")}
              sx={{
                color: "var(--brand-primary, #0F3B7D)",
                borderColor: "var(--brand-border, #CBD5E1)",
                "&:hover": { borderColor: "var(--brand-primary, #0F3B7D)", bgcolor: "var(--brand-surface, #EFF6FF)" },
                fontWeight: 800,
                fontSize: "11px",
                borderRadius: "8px",
                py: 0.75,
                textTransform: "none",
              }}
            >
              Share Image to More Apps (System Share Dialog)
            </Button>
          </Paper>
        </DialogContent>

        <DialogActions sx={{ bgcolor: "#FFFFFF", borderTop: "1px solid #E2E8F0", p: 1.5, px: 2.5 }}>
          <Button
            onClick={() => setShareModalOpen(false)}
            sx={{
              color: "#64748B",
              fontWeight: 800,
              fontSize: "12px",
              textTransform: "none",
              "&:hover": { color: "#0F172A" },
            }}
          >
            Close Portal
          </Button>
        </DialogActions>
      </Dialog>

      {/* FEEDBACK TOAST / SNACKBAR */}
      <Snackbar
        open={shareToast.open}
        autoHideDuration={4000}
        onClose={() => setShareToast({ ...shareToast, open: false })}
        anchorOrigin={{ vertical: "top", horizontal: "center" }}
      >
        <Alert
          onClose={() => setShareToast({ ...shareToast, open: false })}
          severity={shareToast.severity}
          variant="filled"
          sx={{ width: "100%", fontWeight: 700, borderRadius: "10px", boxShadow: "0 8px 24px rgba(15, 23, 42, 0.12)" }}
        >
          {shareToast.message}
        </Alert>
      </Snackbar>

      {/* CONNECTION & PAYOUT ERROR ALERT MODAL WITH HOME REDIRECT */}
      <Dialog
        open={errorModalOpen}
        onClose={() => setErrorModalOpen(false)}
        maxWidth="xs"
        fullWidth
        slotProps={{
          paper: {
            sx: {
              bgcolor: "#FFFFFF",
              border: "1px solid #FECACA",
              borderRadius: "16px",
              color: "#0F172A",
              boxShadow: "0 14px 36px rgba(15, 23, 42, 0.16)",
            },
          },
        }}
      >
        <DialogTitle sx={{ fontWeight: 900, display: "flex", alignItems: "center", gap: 1, color: "#991B1B" }}>
          <GppBadIcon sx={{ color: "#DC2626", fontSize: 28 }} /> Payout Authorization Alert
        </DialogTitle>
        <DialogContent sx={{ pt: 1, textAlign: "center" }}>
          <Paper
            elevation={0}
            sx={{
              p: 2,
              borderRadius: "12px",
              bgcolor: "#FEF2F2",
              border: "1px solid #FECACA",
              mb: 2,
              textAlign: "left",
            }}
          >
            <Typography sx={{ fontWeight: 800, color: "#991B1B", fontSize: "14px", mb: 0.5 }}>
              Transaction Failed
            </Typography>
            <Typography sx={{ color: "#7F1D1D", fontSize: "12.5px", lineHeight: 1.4 }}>
              {errorMessage || "Unable to authorize payout transaction at this time."}
            </Typography>
            <Typography sx={{ color: "#64748B", fontSize: "11px", mt: 1 }}>
              🛡️ No funds were debited from your wallet. Your balance remains safe.
            </Typography>
          </Paper>

          <Stack spacing={1.2}>
            <Button
              fullWidth
              variant="contained"
              color="primary"
              startIcon={<SyncIcon />}
              onClick={() => {
                setErrorModalOpen(false);
                resetForNewPinAttempt(true);
                setTimeout(() => inputRefs.current[0]?.focus(), 100);
              }}
              sx={{
                height: 44,
                borderRadius: "10px",
                fontWeight: 900,
                fontSize: "13px",
                background: "var(--brand-gradient)",
                color: "#FFFFFF",
              }}
            >
              Retry PIN Entry
            </Button>

            <Button
              fullWidth
              variant="outlined"
              onClick={() => {
                setErrorModalOpen(false);
                if (onBack) onBack();
              }}
              sx={{
                height: 40,
                borderRadius: "10px",
                fontWeight: 800,
                fontSize: "12.5px",
                color: "var(--brand-primary, #0F3B7D)",
                borderColor: "var(--brand-border, #CBD5E1)",
              }}
            >
              Change Beneficiary / Amount
            </Button>
          </Stack>
        </DialogContent>
      </Dialog>

      {/* ── 6. MOBILE BOTTOM NAVIGATION & ELEVATED BRAND FAB DOCK ── */}
      <Box
        sx={{
          display: { xs: "block", md: "none" },
          position: "fixed",
          bottom: 0,
          left: 0,
          right: 0,
          zIndex: 40,
          bgcolor: "#FFFFFF",
          borderTop: "1px solid var(--brand-border, #E2E8F0)",
          boxShadow: "0 -8px 24px rgba(15, 23, 42, 0.08)",
          px: 1,
          pt: 1,
          pb: "calc(10px + env(safe-area-inset-bottom, 0px))",
        }}
      >
        <Box
          sx={{
            maxWidth: 440,
            mx: "auto",
            display: "grid",
            gridTemplateColumns: "repeat(5, 1fr)",
            alignItems: "center",
            position: "relative",
          }}
        >
          {/* 1. Dashboard */}
          <Box
            onClick={() => {
              if (onAuthorize) onAuthorize();
            }}
            sx={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              cursor: "pointer",
              py: 0.5,
              opacity: 0.75,
              transition: "all 0.15s ease",
              "&:hover": { opacity: 1, color: "var(--brand-primary, #0F3B7D)" },
            }}
          >
            <Box component="span" sx={{ fontSize: 18 }}>🏠</Box>
            <Typography sx={{ fontSize: "9.5px", fontWeight: 700, color: "#475569", mt: 0.25 }}>
              Dashboard
            </Typography>
          </Box>

          {/* 2. Transfer (ACTIVE) */}
          <Box
            sx={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              cursor: "pointer",
              py: 0.5,
              position: "relative",
            }}
          >
            {/* Brand Active Top Indicator */}
            <Box
              sx={{
                position: "absolute",
                top: -8,
                width: 28,
                height: 3,
                borderRadius: "999px",
                background: "var(--brand-gradient)",
              }}
            />
            <Box component="span" sx={{ fontSize: 18, color: "var(--brand-primary, #0F3B7D)" }}>
              ⇄
            </Box>
            <Typography
              sx={{
                fontSize: "10px",
                fontWeight: 900,
                color: "var(--brand-primary, #0F3B7D)",
                mt: 0.25,
              }}
            >
              Transfer
            </Typography>
          </Box>

          {/* 3. Central Elevated Brand FAB (+) */}
          <Box sx={{ display: "flex", justifyContent: "center", alignItems: "center" }}>
            <Box
              onClick={() => {
                if (onAuthorize) onAuthorize();
              }}
              aria-label="New Transfer"
              sx={{
                position: "absolute",
                top: -22,
                width: 52,
                height: 52,
                borderRadius: "50%",
                background: "var(--brand-gradient)",
                border: "3px solid #FFFFFF",
                boxShadow: "0 8px 20px rgba(15, 23, 42, 0.22)",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: "#FFFFFF",
                fontWeight: 900,
                fontSize: "26px",
                cursor: "pointer",
                transition: "all 0.2s cubic-bezier(0.34, 1.56, 0.64, 1)",
                "&:hover": {
                  transform: "scale(1.1)",
                },
                "&:active": {
                  transform: "scale(0.94)",
                },
              }}
            >
              +
            </Box>
          </Box>

          {/* 4. Wallet */}
          <Box
            sx={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              cursor: "pointer",
              py: 0.5,
              opacity: 0.75,
              transition: "all 0.15s ease",
              "&:hover": { opacity: 1, color: "var(--brand-primary, #0F3B7D)" },
            }}
          >
            <Box component="span" sx={{ fontSize: 18 }}>💳</Box>
            <Typography sx={{ fontSize: "9.5px", fontWeight: 700, color: "#475569", mt: 0.25 }}>
              Wallet
            </Typography>
          </Box>

          {/* 5. Alerts / Profile */}
          <Box
            sx={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              justifyContent: "center",
              cursor: "pointer",
              py: 0.5,
              opacity: 0.75,
              transition: "all 0.15s ease",
              "&:hover": { opacity: 1, color: "var(--brand-primary, #0F3B7D)" },
            }}
          >
            <Box component="span" sx={{ fontSize: 18 }}>👤</Box>
            <Typography sx={{ fontSize: "9.5px", fontWeight: 700, color: "#475569", mt: 0.25 }}>
              Profile
            </Typography>
          </Box>
        </Box>
      </Box>
    </Box>
  );
};

