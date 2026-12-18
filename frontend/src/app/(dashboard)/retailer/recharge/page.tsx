"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { AuthEngine } from "@/modules/transaction-framework/services/AuthEngineAdapter";
import {
  clearFinancialTransactionInFlight,
  markFinancialTransactionInFlight,
} from "@/lib/recovery-manager";
import { ConfirmRechargeModal } from "@/components/recharge/ConfirmRechargeModal";
import { MobileRechargeReceiptModal } from "@/components/recharge/MobileRechargeReceiptModal";
import { RechargeStatusModal } from "@/components/recharge/RechargeStatusModal";
import {
  extractApiError,
  mobileRechargeApi,
  type MobileRechargeCircle,
  type MobileRechargeMpinConfig,
  type MobileRechargeOperator,
  type MobileRechargePlan,
  type MobileRechargeQuote,
  type MobileRechargeRule,
  type MobileRechargeTransaction,
  type MockScenarioOption,
  type PostpaidBillFetchData,
} from "@/services/mobile-recharge-api";
import notificationUI from "@/services/notification-ui-service";
import { OperatorLogo, OperatorSelect } from "@/components/recharge/OperatorLogo";
import {
  isValidIndianMobile,
  MobileNumberField,
} from "@/components/recharge/MobileNumberField";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  FileText,
  Info,
  Lock,
  Receipt,
  RefreshCw,
  Search,
  ShieldCheck,
  Smartphone,
  Sparkles,
  X,
  Zap,
} from "lucide-react";

const formatInr = (val?: number | null) =>
  `₹${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

function statusBadgeClass(status: string): string {
  switch (status) {
    case "SUCCESS":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "PENDING":
    case "INITIATED":
      return "bg-amber-50 text-amber-800 border-amber-200";
    case "REVERSED":
    case "FAILED":
      return "bg-rose-50 text-rose-700 border-rose-200";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

export default function MobileRechargePage() {
  const branding = useCompanyBranding();
  const { wallet, setWalletBalance, syncBalance } = useRetailerStore();

  const [activeTab, setActiveTab] = useState<"PREPAID" | "POSTPAID">("PREPAID");
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [prepaidEnabled, setPrepaidEnabled] = useState(true);
  const [postpaidEnabled, setPostpaidEnabled] = useState(true);
  const [operators, setOperators] = useState<MobileRechargeOperator[]>([]);
  const [circles, setCircles] = useState<MobileRechargeCircle[]>([]);
  const [rules, setRules] = useState<MobileRechargeRule[]>([]);
  const [mpinConfig, setMpinConfig] = useState<MobileRechargeMpinConfig | null>(null);
  const [isMockMode, setIsMockMode] = useState(false);
  const [canSelectMockScenario, setCanSelectMockScenario] = useState(false);
  const [mockScenarios, setMockScenarios] = useState<MockScenarioOption[]>([]);
  const [selectedMockScenario, setSelectedMockScenario] = useState<string>("SUCCESS");
  const [mockWalletBalance, setMockWalletBalance] = useState<number | null>(null);

  // Prepaid State
  const [prepaidMobile, setPrepaidMobile] = useState("");
  const [prepaidSubmitErrorTick, setPrepaidSubmitErrorTick] = useState(0);
  const prepaidMobileRef = useRef<HTMLInputElement | null>(null);
  const [prepaidOp, setPrepaidOp] = useState("");
  const [prepaidCircle, setPrepaidCircle] = useState("20");
  const [plans, setPlans] = useState<MobileRechargePlan[]>([]);
  const [planCategories, setPlanCategories] = useState<string[]>([]);
  const [activePlanCategory, setActivePlanCategory] = useState<string>("ALL");
  const [planSearch, setPlanSearch] = useState("");
  const [loadingPlans, setLoadingPlans] = useState(false);
  const [plansModalOpen, setPlansModalOpen] = useState(false);
  const [selectedPlan, setSelectedPlan] = useState<MobileRechargePlan | null>(null);
  const [customAmount, setCustomAmount] = useState("");
  const [prepaidQuote, setPrepaidQuote] = useState<MobileRechargeQuote | null>(null);
  const quoteAbortRef = useRef<AbortController | null>(null);

  // Postpaid State
  const [postpaidMobile, setPostpaidMobile] = useState("");
  const [postpaidSubmitErrorTick, setPostpaidSubmitErrorTick] = useState(0);
  const postpaidMobileRef = useRef<HTMLInputElement | null>(null);
  const [postpaidOp, setPostpaidOp] = useState("");
  const [fetchingBill, setFetchingBill] = useState(false);
  const [fetchedBill, setFetchedBill] = useState<PostpaidBillFetchData | null>(null);

  // Confirm & Auto-MPIN Modal State
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const submitLockRef = useRef(false);
  const [currentIdempotencyKey, setCurrentIdempotencyKey] = useState("");

  // Feedback, Receipt & History (component memory only — never persisted in browser storage)
  const INITIAL_REPORT_LIMIT = 5;
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [transactions, setTransactions] = useState<MobileRechargeTransaction[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [loadingReceiptOrderId, setLoadingReceiptOrderId] = useState<string | null>(null);
  const [syncingOrderId, setSyncingOrderId] = useState<string | null>(null);
  const [activeReceipt, setActiveReceipt] = useState<MobileRechargeTransaction | null>(null);
  const [receiptModalOpen, setReceiptModalOpen] = useState(false);
  const [statusModalTxn, setStatusModalTxn] = useState<MobileRechargeTransaction | null>(null);
  const catalogAbortRef = useRef<AbortController | null>(null);
  const historyAbortRef = useRef<AbortController | null>(null);
  const receiptAbortRef = useRef<AbortController | null>(null);
  const loadMoreLockRef = useRef(false);

  const prepaidOperators = useMemo(
    () => operators.filter((o) => o.service_mode === "PREPAID" && o.is_active),
    [operators]
  );
  const postpaidOperators = useMemo(
    () => operators.filter((o) => o.service_mode === "POSTPAID" && o.is_active),
    [operators]
  );

  const selectedPrepaidOperator = useMemo(
    () => prepaidOperators.find((o) => o.operator_code === prepaidOp) || null,
    [prepaidOperators, prepaidOp]
  );

  const selectedPostpaidOperator = useMemo(
    () => postpaidOperators.find((o) => o.operator_code === postpaidOp) || null,
    [postpaidOperators, postpaidOp]
  );

  const activePrepaidRule = useMemo(() => {
    const exact = rules.find(
      (r) => r.service_mode === "PREPAID" && r.operator_code === prepaidOp
    );
    return (
      exact ||
      rules.find((r) => r.service_mode === "PREPAID" && !r.operator_code) ||
      null
    );
  }, [rules, prepaidOp]);

  const activePostpaidRule = useMemo(() => {
    const exact = rules.find(
      (r) => r.service_mode === "POSTPAID" && r.operator_code === postpaidOp
    );
    return (
      exact ||
      rules.find((r) => r.service_mode === "POSTPAID" && !r.operator_code) ||
      null
    );
  }, [rules, postpaidOp]);

  const refreshHistory = useCallback(async () => {
    historyAbortRef.current?.abort();
    const controller = new AbortController();
    historyAbortRef.current = controller;
    setLoadingHistory(true);
    setHistoryError(null);
    try {
      const res = await mobileRechargeApi.listTransactions(
        { limit: INITIAL_REPORT_LIMIT },
        controller.signal
      );
      if (controller.signal.aborted) return;
      setTransactions(res.items || []);
      setNextCursor(res.next_cursor ?? null);
      setHasMore(Boolean(res.has_more));
    } catch (err) {
      if (
        (err as { name?: string; code?: string })?.name === "CanceledError" ||
        (err as { code?: string })?.code === "ERR_CANCELED"
      ) {
        return;
      }
      setHistoryError(extractApiError(err, "Unable to load recent recharge transactions."));
    } finally {
      if (!controller.signal.aborted) {
        setLoadingHistory(false);
      }
    }
  }, []);

  const loadMoreHistory = useCallback(async () => {
    if (!hasMore || !nextCursor || loadingMore || loadMoreLockRef.current) return;
    loadMoreLockRef.current = true;
    const controller = new AbortController();
    historyAbortRef.current = controller;
    setLoadingMore(true);
    setHistoryError(null);
    try {
      const res = await mobileRechargeApi.listTransactions(
        { limit: INITIAL_REPORT_LIMIT, cursor: nextCursor },
        controller.signal
      );
      if (controller.signal.aborted) return;
      const incoming = res.items || [];
      setTransactions((prev) => {
        const seen = new Set(prev.map((item) => item.order_id));
        const deduped = incoming.filter((item) => !seen.has(item.order_id));
        return [...prev, ...deduped];
      });
      setNextCursor(res.next_cursor ?? null);
      setHasMore(Boolean(res.has_more));
    } catch (err) {
      if (
        (err as { name?: string; code?: string })?.name === "CanceledError" ||
        (err as { code?: string })?.code === "ERR_CANCELED"
      ) {
        return;
      }
      setHistoryError(extractApiError(err, "Unable to load older transactions."));
    } finally {
      loadMoreLockRef.current = false;
      if (!controller.signal.aborted) {
        setLoadingMore(false);
      }
    }
  }, [hasMore, nextCursor, loadingMore]);

  const handleOpenReceipt = useCallback(async (txn: MobileRechargeTransaction) => {
    receiptAbortRef.current?.abort();
    const controller = new AbortController();
    receiptAbortRef.current = controller;
    setLoadingReceiptOrderId(txn.order_id);
    try {
      const res = await mobileRechargeApi.getTransaction(txn.order_id, controller.signal);
      if (controller.signal.aborted) return;
      setActiveReceipt(res.transaction);
      setReceiptModalOpen(true);
    } catch (err) {
      if (
        (err as { name?: string; code?: string })?.name === "CanceledError" ||
        (err as { code?: string })?.code === "ERR_CANCELED"
      ) {
        return;
      }
      notificationUI.failure({
        title: "Receipt Unavailable",
        description: extractApiError(err, "Unable to fetch full transaction receipt."),
        mode: "toast",
      });
    } finally {
      if (!controller.signal.aborted) {
        setLoadingReceiptOrderId(null);
      }
    }
  }, []);

  const loadCatalog = useCallback(async () => {
    catalogAbortRef.current?.abort();
    const controller = new AbortController();
    catalogAbortRef.current = controller;
    setLoadingCatalog(true);
    try {
      const cat = await mobileRechargeApi.getCatalog(undefined, controller.signal);
      if (controller.signal.aborted) return;
      setPrepaidEnabled(cat.prepaid_enabled);
      setPostpaidEnabled(cat.postpaid_enabled);
      setOperators(cat.operators || []);
      setCircles(cat.circles || []);
      setRules(cat.rules || []);
      setMpinConfig(cat.mpin_config || null);
      setIsMockMode(Boolean(cat.is_mock_mode));
      setCanSelectMockScenario(Boolean(cat.can_select_mock_scenario));
      setMockScenarios(cat.mock_scenarios || []);
      setMockWalletBalance(
        typeof cat.mock_wallet_balance === "number" ? cat.mock_wallet_balance : null
      );

      const firstPrepaid = (cat.operators || []).find(
        (o) => o.service_mode === "PREPAID" && o.is_active
      );
      if (firstPrepaid) {
        setPrepaidOp((prev) => prev || firstPrepaid.operator_code);
      }
      const firstPostpaid = (cat.operators || []).find(
        (o) => o.service_mode === "POSTPAID" && o.is_active
      );
      if (firstPostpaid) {
        setPostpaidOp((prev) => prev || firstPostpaid.operator_code);
      }
      if ((cat.circles || []).length > 0) {
        setPrepaidCircle((prev) =>
          cat.circles.some((c) => c.circle_id === prev) ? prev : cat.circles[0].circle_id
        );
      }
      if (!cat.prepaid_enabled && cat.postpaid_enabled) {
        setActiveTab("POSTPAID");
      }
    } catch (err) {
      if (
        (err as { name?: string; code?: string })?.name === "CanceledError" ||
        (err as { code?: string })?.code === "ERR_CANCELED"
      ) {
        return;
      }
      setErrorBanner(extractApiError(err, "Unable to load Mobile Recharge service configuration."));
    } finally {
      if (!controller.signal.aborted) {
        setLoadingCatalog(false);
      }
    }
  }, []);

  useEffect(() => {
    void Promise.resolve().then(() => {
      void loadCatalog();
      void refreshHistory();
    });
    return () => {
      catalogAbortRef.current?.abort();
      historyAbortRef.current?.abort();
      receiptAbortRef.current?.abort();
      quoteAbortRef.current?.abort();
    };
  }, [loadCatalog, refreshHistory]);

  const selectedPrepaidAmount = selectedPlan
    ? Number(selectedPlan.amount || 0)
    : activePrepaidRule?.allow_custom_prepaid_amount
      ? Number(customAmount || 0)
      : 0;

  // Authoritative backend breakdown quote for Prepaid confirmation & breakdown card
  useEffect(() => {
    quoteAbortRef.current?.abort();
    const minAmt = Number(activePrepaidRule?.min_amount ?? 1);
    if (
      activeTab !== "PREPAID" ||
      !prepaidOp ||
      !Number.isFinite(selectedPrepaidAmount) ||
      selectedPrepaidAmount < minAmt
    ) {
      setPrepaidQuote(null);
      return;
    }
    const controller = new AbortController();
    quoteAbortRef.current = controller;
    const timer = window.setTimeout(async () => {
      try {
        const res = await mobileRechargeApi.getQuote(
          {
            service_mode: "PREPAID",
            operator_code: prepaidOp,
            amount: selectedPrepaidAmount,
          },
          controller.signal
        );
        if (!controller.signal.aborted && res?.quote) {
          setPrepaidQuote(res.quote);
        }
      } catch {
        // Catalog rule calculation remains active if quote preview fails or is aborted
      }
    }, 120);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [activeTab, prepaidOp, selectedPrepaidAmount, activePrepaidRule?.min_amount]);

  const round2 = (v: number) => Math.round((v + Number.EPSILON) * 100) / 100;

  // Derived financial preview for Prepaid (prefers authoritative backend quote)
  const prepaidPreview = useMemo(() => {
    const amt = selectedPrepaidAmount;
    if (!amt || amt <= 0) {
      return {
        amount: 0,
        fee: 0,
        feeGst: 0,
        commission: 0,
        commissionGst: 0,
        gstPercent: Number(activePrepaidRule?.gst_percent ?? 18),
        gst: 0,
        totalDebitEntries: 0,
        totalCreditEntries: 0,
        totalDebit: 0,
      };
    }
    if (
      prepaidQuote &&
      prepaidQuote.operator_code === prepaidOp &&
      Math.abs(Number(prepaidQuote.principal_amount) - amt) < 0.005
    ) {
      const qPrincipal = Number(prepaidQuote.principal_amount);
      const qFee = Number(prepaidQuote.service_fee || 0);
      const qFeeGst = Number(prepaidQuote.fee_gst_amount || 0);
      const qComm = Number(prepaidQuote.commission_amount || 0);
      const qCommGst = Number(prepaidQuote.commission_gst_amount || 0);
      const qTotalDr = Number(
        prepaidQuote.total_debit_entries ?? round2(qPrincipal + qFee + qFeeGst + qCommGst)
      );
      const qTotalCr = Number(prepaidQuote.total_credit_entries ?? qComm);
      return {
        amount: qPrincipal,
        fee: qFee,
        feeGst: qFeeGst,
        commission: qComm,
        commissionGst: qCommGst,
        gstPercent: Number(prepaidQuote.gst_percent ?? activePrepaidRule?.gst_percent ?? 18),
        gst: Number(prepaidQuote.gst_amount || 0),
        totalDebitEntries: qTotalDr,
        totalCreditEntries: qTotalCr,
        totalDebit: Number(prepaidQuote.net_debit_amount ?? prepaidQuote.total_debit_amount ?? 0),
      };
    }
    let commission = 0;
    let fee = 0;
    if (activePrepaidRule) {
      if (activePrepaidRule.commission_type === "PERCENTAGE") {
        commission = (amt * Number(activePrepaidRule.commission_value || 0)) / 100;
      } else if (activePrepaidRule.commission_type === "FIXED") {
        commission = Number(activePrepaidRule.commission_value || 0);
      }
      if (activePrepaidRule.fee_type === "PERCENTAGE") {
        fee = (amt * Number(activePrepaidRule.fee_value || 0)) / 100;
      } else if (activePrepaidRule.fee_type === "FIXED") {
        fee = Number(activePrepaidRule.fee_value || activePrepaidRule.fixed_fee || 0);
      } else if (activePrepaidRule.fee_type === "PERCENT_PLUS_FIXED") {
        fee =
          (amt * Number(activePrepaidRule.fee_value || 0)) / 100 +
          Number(activePrepaidRule.fixed_fee || 0);
      }
    }
    const gstPercent = Number(activePrepaidRule?.gst_percent ?? 18);
    const commRounded = round2(commission);
    const feeRounded = round2(fee);
    const feeGst = feeRounded > 0 ? round2((feeRounded * gstPercent) / 100) : 0;
    const commissionGst = commRounded > 0 ? round2((commRounded * gstPercent) / 100) : 0;
    const totalGst = round2(feeGst + commissionGst);
    const totalDebitEntries = round2(amt + feeRounded + feeGst + commissionGst);
    const totalCreditEntries = commRounded;
    const netDebit = round2(totalDebitEntries - totalCreditEntries);
    return {
      amount: round2(amt),
      fee: feeRounded,
      feeGst,
      commission: commRounded,
      commissionGst,
      gstPercent,
      gst: totalGst,
      totalDebitEntries,
      totalCreditEntries,
      totalDebit: netDebit,
    };
  }, [selectedPrepaidAmount, activePrepaidRule, prepaidQuote, prepaidOp]);

  // Derived financial preview for Postpaid from authoritative backend fetch-bill response
  const postpaidPreview = useMemo(() => {
    const gstPercent = Number(
      fetchedBill?.gst_percent ?? activePostpaidRule?.gst_percent ?? 18
    );
    if (!fetchedBill) {
      return {
        amount: 0,
        fee: 0,
        feeGst: 0,
        commission: 0,
        commissionGst: 0,
        gstPercent,
        totalDebitEntries: 0,
        totalCreditEntries: 0,
        totalDebit: 0,
      };
    }
    const amt = round2(Number(fetchedBill.bill_amount || 0));
    const fee = round2(Number(fetchedBill.service_fee || 0));
    const comm = round2(Number(fetchedBill.commission_amount || 0));
    const feeGst =
      fetchedBill.fee_gst_amount !== undefined
        ? round2(Number(fetchedBill.fee_gst_amount))
        : fee > 0
          ? round2((fee * gstPercent) / 100)
          : 0;
    const commissionGst =
      fetchedBill.commission_gst_amount !== undefined
        ? round2(Number(fetchedBill.commission_gst_amount))
        : comm > 0
          ? round2((comm * gstPercent) / 100)
          : 0;
    const totalDebitEntries = round2(
      Number(fetchedBill.total_debit_entries ?? amt + fee + feeGst + commissionGst)
    );
    const totalCreditEntries = round2(Number(fetchedBill.total_credit_entries ?? comm));
    const totalDebit = round2(
      Number(
        fetchedBill.net_debit_amount ??
          fetchedBill.total_debit_amount ??
          totalDebitEntries - totalCreditEntries
      )
    );
    return {
      amount: amt,
      fee,
      feeGst,
      commission: comm,
      commissionGst,
      gstPercent,
      totalDebitEntries,
      totalCreditEntries,
      totalDebit,
    };
  }, [fetchedBill, activePostpaidRule]);

  const filteredPlans = useMemo(() => {
    const q = planSearch.trim().toLowerCase();
    return plans.filter((p) => {
      if (activePlanCategory !== "ALL" && p.category !== activePlanCategory) return false;
      if (!q) return true;
      return (
        String(p.amount).includes(q) ||
        p.description.toLowerCase().includes(q) ||
        p.validity.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q)
      );
    });
  }, [plans, activePlanCategory, planSearch]);

  const handleBrowsePlans = async (forceRefresh = false) => {
    if (!prepaidOp || !prepaidCircle) {
      setErrorBanner("Please select both a Prepaid Operator and Telecom Circle.");
      return;
    }
    setErrorBanner(null);
    setLoadingPlans(true);
    try {
      const data = await mobileRechargeApi.fetchPrepaidPlans({
        operator_code: prepaidOp,
        circle_id: prepaidCircle,
        force_refresh: forceRefresh,
      });
      setPlans(data.plans || []);
      setPlanCategories(data.categories || []);
      setActivePlanCategory("ALL");
      setPlanSearch("");
      setPlansModalOpen(true);
    } catch (err) {
      const msg = extractApiError(err, "Failed to fetch live plans from provider.");
      setErrorBanner(msg);
      notificationUI.warning({
        title: "Plans Unavailable",
        description: msg,
        mode: "toast",
      });
    } finally {
      setLoadingPlans(false);
    }
  };

  const handleFetchPostpaidBill = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanPostpaidMob = postpaidMobile.trim();
    if (!isValidIndianMobile(cleanPostpaidMob)) {
      setPostpaidSubmitErrorTick((n) => n + 1);
      postpaidMobileRef.current?.focus();
      setErrorBanner(
        cleanPostpaidMob.length === 0
          ? "Enter mobile number"
          : cleanPostpaidMob.length < 10
            ? "Enter all 10 digits"
            : "Please enter a valid 10-digit mobile number"
      );
      return;
    }
    if (!postpaidOp) {
      setErrorBanner("Select an active Postpaid operator.");
      return;
    }
    setErrorBanner(null);
    setFetchingBill(true);
    setFetchedBill(null);
    try {
      const res = await mobileRechargeApi.fetchPostpaidBill({
        mobile_number: postpaidMobile.trim(),
        operator_code: postpaidOp,
      });
      setFetchedBill(res.bill);
      notificationUI.success({
        title: "Postpaid Bill Fetched",
        description: `Verified bill of ${formatInr(res.bill.bill_amount)} for ${res.bill.mobile_number || res.bill.masked_mobile}.`,
        mode: "toast",
      });
    } catch (err) {
      const msg = extractApiError(err, "Unable to fetch postpaid mobile bill.");
      setErrorBanner(msg);
      notificationUI.failure({
        title: "Bill Fetch Failed",
        description: msg,
        mode: "toast",
      });
    } finally {
      setFetchingBill(false);
    }
  };

  const openConfirmModal = async () => {
    setErrorBanner(null);
    if (activeTab === "PREPAID") {
      const cleanPrepaidMob = prepaidMobile.trim();
      if (!isValidIndianMobile(cleanPrepaidMob)) {
        setPrepaidSubmitErrorTick((n) => n + 1);
        prepaidMobileRef.current?.focus();
        setErrorBanner(
          cleanPrepaidMob.length === 0
            ? "Enter mobile number"
            : cleanPrepaidMob.length < 10
              ? "Enter all 10 digits"
              : "Please enter a valid 10-digit mobile number"
        );
        return;
      }
      if (!prepaidOp || !prepaidCircle) {
        setErrorBanner("Select both prepaid operator and telecom circle.");
        return;
      }
      if (!selectedPlan && !activePrepaidRule?.allow_custom_prepaid_amount) {
        setErrorBanner("Please browse and select a valid operator plan before proceeding.");
        return;
      }
      if (prepaidPreview.amount <= 0) {
        setErrorBanner("Select a valid recharge plan.");
        return;
      }
      if (
        !prepaidQuote ||
        prepaidQuote.operator_code !== prepaidOp ||
        Math.abs(Number(prepaidQuote.principal_amount) - selectedPrepaidAmount) >= 0.005
      ) {
        try {
          const qRes = await mobileRechargeApi.getQuote({
            service_mode: "PREPAID",
            operator_code: prepaidOp,
            amount: selectedPrepaidAmount,
          });
          if (qRes?.quote) {
            setPrepaidQuote(qRes.quote);
          }
        } catch {
          // Rule-based fallback calculation remains aligned if quote endpoint is briefly unavailable
        }
      }
    } else if (!fetchedBill) {
      setErrorBanner("Fetch the postpaid bill first before initiating payment.");
      return;
    }

    setConfirmError(null);
    setCurrentIdempotencyKey(`mr-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
    setConfirmOpen(true);
  };

  const configuredPinLength: 4 | 6 = useMemo(() => {
    if (mpinConfig?.mpin_length === 6) return 6;
    if (mpinConfig?.mpin_length === 4) return 4;
    return AuthEngine.getConfig().pinLength === 6 ? 6 : 4;
  }, [mpinConfig]);

  const handleConfirmExecute = async (submittedMpin: string): Promise<boolean> => {
    if (submitLockRef.current || submitting) return false;
    const cleanPin = submittedMpin.replace(/\D/g, "").slice(0, configuredPinLength);
    if (cleanPin.length !== configuredPinLength) {
      return false;
    }

    const inFlightId = currentIdempotencyKey || fetchedBill?.fetch_reference || `recharge-${Date.now()}`;
    submitLockRef.current = true;
    markFinancialTransactionInFlight({
      id: inFlightId,
      module: activeTab === "PREPAID" ? "Mobile Recharge" : "Postpaid Bill Payment",
      verifyRoute: "/retailer/reports/recharge",
    });
    setSubmitting(true);
    setErrorBanner(null);
    setConfirmError(null);

    let keepInFlightGuard = false;
    try {
      let txn: MobileRechargeTransaction;
      const scenarioParam = isMockMode && canSelectMockScenario ? selectedMockScenario : undefined;
      if (activeTab === "PREPAID") {
        const res = await mobileRechargeApi.submitPrepaidRecharge({
          mobile_number: prepaidMobile.trim(),
          operator_code: prepaidOp,
          circle_id: prepaidCircle,
          plan_ref_id: selectedPlan?.plan_ref_id,
          amount: prepaidPreview.amount,
          idempotency_key: currentIdempotencyKey,
          mpin: cleanPin,
          mock_scenario: scenarioParam,
        });
        txn = res.transaction;
      } else {
        if (!fetchedBill) throw new Error("Postpaid bill session expired.");
        const res = await mobileRechargeApi.payPostpaidBill({
          fetch_reference: fetchedBill.fetch_reference,
          confirmed_amount: fetchedBill.bill_amount,
          idempotency_key: currentIdempotencyKey,
          mpin: cleanPin,
          mock_scenario: scenarioParam,
        });
        txn = res.transaction;
        setFetchedBill(null);
      }

      setConfirmOpen(false);
      setActiveReceipt(txn);
      if (txn.is_mock) {
        if (typeof txn.closing_balance === "number") {
          setMockWalletBalance(txn.closing_balance);
        }
      } else {
        if (typeof txn.closing_balance === "number") {
          setWalletBalance(txn.closing_balance);
        }
        void syncBalance(true);
      }
      await refreshHistory();

      if (txn.status === "SUCCESS") {
        setReceiptModalOpen(true);
        notificationUI.success({
          title: activeTab === "PREPAID" ? "Mobile Recharge Successful" : "Postpaid Bill Paid",
          description: `${txn.operator_name} • ${txn.mobile_number || txn.masked_mobile} • ${formatInr(txn.recharge_amount)}`,
          reference: txn.order_id,
          mode: "toast",
          dedupeKey: `mr-res-${txn.order_id}`,
        });
      } else if (txn.status === "PENDING") {
        notificationUI.warning({
          title: "Transaction Pending",
          description:
            txn.status_message ||
            "Awaiting telecom operator confirmation. Use Status Check or wait for callback.",
          reference: txn.order_id,
          mode: "toast",
          dedupeKey: `mr-pend-${txn.order_id}`,
        });
      } else {
        setStatusModalTxn(txn);
      }
      return true;
    } catch (err) {
      const msg = extractApiError(err, "Unable to complete mobile recharge.");
      const eObj = err as { code?: string; response?: { status?: number } };
      const statusCode = eObj?.response?.status;
      if (!eObj?.response || eObj?.code === "ECONNABORTED" || (typeof statusCode === "number" && statusCode >= 500)) {
        keepInFlightGuard = true;
      }
      if (statusCode === 423 || /locked/i.test(msg)) {
        setMpinConfig((prev) =>
          prev ? { ...prev, mpin_locked: true } : { mpin_enabled: true, mpin_locked: true, mpin_length: configuredPinLength }
        );
      }
      setConfirmError(msg);
      setErrorBanner(msg);
      notificationUI.failure({
        title: "Recharge Authorization Failed",
        description: msg,
        mode: "toast",
      });
      return false;
    } finally {
      if (!keepInFlightGuard) {
        clearFinancialTransactionInFlight(inFlightId);
      }
      setSubmitting(false);
      submitLockRef.current = false;
    }
  };

  const handleSyncStatus = async (orderId: string) => {
    setSyncingOrderId(orderId);
    try {
      const res = await mobileRechargeApi.syncStatus(orderId);
      const updated = res.transaction;
      setTransactions((prev) => prev.map((t) => (t.order_id === orderId ? updated : t)));
      if (activeReceipt?.order_id === orderId) {
        setActiveReceipt(updated);
      }
      if (updated.status === "SUCCESS") {
        notificationUI.success({
          title: "Recharge Confirmed",
          description: `Order ${orderId} is now SUCCESS.`,
          mode: "toast",
        });
      } else if (updated.status === "REVERSED" || updated.status === "FAILED") {
        setStatusModalTxn(updated);
      } else {
        notificationUI.warning({
          title: "Still Pending",
          description:
            updated.customer_message ||
            updated.status_message ||
            "Operator confirmation still in progress.",
          mode: "toast",
        });
      }
    } catch (err) {
      notificationUI.failure({
        title: "Status Check Error",
        description: extractApiError(err, "Failed to sync provider status."),
        mode: "toast",
      });
    } finally {
      setSyncingOrderId(null);
    }
  };

  if (!branding) {
    return null;
  }

  return (
    <div className="max-w-7xl mx-auto space-y-6 pb-10">
      {/* Header Banner */}
      <div className="ent-card p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-l-4 border-[var(--company-primary,#A20A3A)]">
        <div className="flex items-center gap-3.5">
          <div
            className="w-11 h-11 rounded-xl flex items-center justify-center text-white shadow-sm shrink-0"
            style={{
              background:
                "linear-gradient(135deg, var(--company-primary, #A20A3A), var(--company-secondary, #FF9933))",
            }}
          >
            <Smartphone className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-slate-900">
              Mobile Prepaid &amp; Postpaid Recharge
            </h1>
            <p className="text-xs text-slate-600 mt-0.5">
              Plan-verified Prepaid top-ups and Bill-Fetch Postpaid payments powered by{" "}
              <span className="font-semibold text-slate-800">{branding.display_name}</span>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setActiveTab("PREPAID");
              setErrorBanner(null);
            }}
            disabled={!prepaidEnabled}
            className={`px-4 py-2 rounded-xl text-xs font-semibold border transition-all ${activeTab === "PREPAID"
              ? "text-white border-transparent shadow-sm"
              : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
              } disabled:opacity-50`}
            style={
              activeTab === "PREPAID"
                ? { backgroundColor: "var(--company-primary, #A20A3A)" }
                : undefined
            }
          >
            Prepaid Recharge
          </button>
          <button
            type="button"
            onClick={() => {
              setActiveTab("POSTPAID");
              setErrorBanner(null);
            }}
            disabled={!postpaidEnabled}
            className={`px-4 py-2 rounded-xl text-xs font-semibold border transition-all ${activeTab === "POSTPAID"
              ? "text-white border-transparent shadow-sm"
              : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
              } disabled:opacity-50`}
            style={
              activeTab === "POSTPAID"
                ? { backgroundColor: "var(--company-primary, #A20A3A)" }
                : undefined
            }
          >
            Postpaid Bill Payment
          </button>
        </div>
      </div>

      {isMockMode && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-300 text-amber-950 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <span className="px-2.5 py-0.5 rounded-full text-[11px] font-extrabold bg-amber-200 text-amber-950 border border-amber-400">
                DEV / MOCK MODE
              </span>
              <p className="text-xs font-semibold">
                Simulated execution active — zero live vendor API calls and zero real wallet balance changes.
              </p>
            </div>
            {mockWalletBalance !== null && (
              <span className="px-3 py-1 rounded-lg bg-white border border-amber-300 text-xs font-bold text-amber-950">
                Mock Test Wallet: {formatInr(mockWalletBalance)}
              </span>
            )}
          </div>
          {canSelectMockScenario && mockScenarios.length > 0 && (
            <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-amber-200">
              <label
                htmlFor="mock-scenario-select"
                className="text-xs font-bold text-amber-950 shrink-0"
              >
                Mock Testing Scenario (Authorized):
              </label>
              <select
                id="mock-scenario-select"
                value={selectedMockScenario}
                onChange={(e) => setSelectedMockScenario(e.target.value)}
                className="ent-input text-xs py-1.5 bg-white border-amber-300 max-w-xs"
              >
                {mockScenarios.map((sc) => (
                  <option key={sc.code} value={sc.code}>
                    {sc.label} ({sc.code})
                  </option>
                ))}
              </select>
              <span className="text-[11px] text-amber-800">
                {mockScenarios.find((s) => s.code === selectedMockScenario)?.description}
              </span>
            </div>
          )}
        </div>
      )}

      {errorBanner && (
        <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 font-medium">
            <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
            <span>{errorBanner}</span>
          </div>
          <button
            type="button"
            onClick={() => setErrorBanner(null)}
            className="text-rose-500 hover:text-rose-700"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Main Content Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Form Panel */}
        <div className="lg:col-span-7 ent-card p-6 space-y-5">
          {loadingCatalog ? (
            <div className="py-12 text-center text-sm text-slate-500 flex items-center justify-center gap-2">
              <RefreshCw className="w-4 h-4 animate-spin" />
              Loading telecom operators &amp; company rules...
            </div>
          ) : activeTab === "PREPAID" ? (
            !prepaidEnabled ? (
              <div className="p-6 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-sm">
                Mobile Prepaid Recharge is currently disabled for your company by the administrator.
              </div>
            ) : (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                    <Zap className="w-4 h-4 text-[var(--company-primary,#A20A3A)]" />
                    Prepaid Mobile Details
                  </h2>
                  <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700">
                    Plan Verification Enforced
                  </span>
                </div>

                <MobileNumberField
                  ref={prepaidMobileRef}
                  id="prepaid-mobile"
                  label="10-Digit Mobile Number"
                  value={prepaidMobile}
                  onChange={setPrepaidMobile}
                  submitErrorTick={prepaidSubmitErrorTick}
                  placeholder="Enter 10-digit mobile number"
                />

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label className="ent-label text-slate-800" htmlFor="prepaid-operator">
                      Telecom Operator
                    </label>
                    <OperatorSelect
                      id="prepaid-operator"
                      ariaLabel="Telecom Operator"
                      operators={prepaidOperators}
                      value={prepaidOp}
                      placeholder="No configured prepaid operators"
                      onChange={(nextOp) => {
                        setPrepaidOp(nextOp);
                        setSelectedPlan(null);
                        setPlans([]);
                      }}
                    />
                  </div>

                  <div>
                    <label className="ent-label text-slate-800" htmlFor="prepaid-circle">
                      Telecom Circle
                    </label>
                    <select
                      id="prepaid-circle"
                      value={prepaidCircle}
                      onChange={(e) => {
                        setPrepaidCircle(e.target.value);
                        setSelectedPlan(null);
                        setPlans([]);
                      }}
                      className="ent-input text-sm text-slate-900 bg-white border-slate-300"
                    >
                      {circles.map((c) => (
                        <option key={c.circle_id} value={c.circle_id}>
                          {c.circle_name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Plan Selection Card */}
                <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-bold text-slate-800">Selected Recharge Plan</p>
                      <p className="text-[11px] text-slate-500">
                        Plans are fetched live from EarthlyPath for the selected operator &amp; circle.
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleBrowsePlans(false)}
                      disabled={loadingPlans || !prepaidOp || !prepaidCircle}
                      className="px-3.5 py-2 rounded-xl text-xs font-semibold text-white flex items-center gap-1.5 shadow-sm disabled:opacity-50"
                      style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
                    >
                      {loadingPlans ? (
                        <>
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                          Fetching Plans...
                        </>
                      ) : (
                        <>
                          <Sparkles className="w-3.5 h-3.5" />
                          Browse Plans
                        </>
                      )}
                    </button>
                  </div>

                  {selectedPlan ? (
                    <div className="p-3.5 rounded-xl bg-white border border-emerald-200 flex items-start justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="text-base font-extrabold text-slate-900">
                            {formatInr(selectedPlan.amount)}
                          </span>
                          <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                            {selectedPlan.category}
                          </span>
                          {selectedPlan.validity && (
                            <span className="text-[11px] font-medium text-slate-600">
                              • Validity: {selectedPlan.validity}
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-slate-600 leading-relaxed">
                          {selectedPlan.description}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setSelectedPlan(null)}
                        className="text-slate-400 hover:text-slate-700 p-1"
                        title="Clear selected plan"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                  ) : activePrepaidRule?.allow_custom_prepaid_amount ? (
                    <div>
                      <label className="ent-label text-slate-700" htmlFor="custom-amt">
                        Plan Amount (Custom Authorized)
                      </label>
                      <input
                        id="custom-amt"
                        type="number"
                        min={activePrepaidRule.min_amount}
                        max={activePrepaidRule.max_amount}
                        value={customAmount}
                        onChange={(e) => setCustomAmount(e.target.value)}
                        placeholder="Enter authorized amount or browse plans"
                        className="ent-input text-sm bg-white border-slate-300"
                      />
                    </div>
                  ) : (
                    <div className="p-3 rounded-lg bg-white border border-dashed border-slate-300 text-xs text-slate-600 flex items-center gap-2">
                      <Lock className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      Click <strong>Browse Plans</strong> above to select an approved operator plan.
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={openConfirmModal}
                  disabled={prepaidPreview.amount <= 0 || prepaidMobile.length !== 10}
                  className="ent-btn w-full py-3 rounded-xl text-sm font-bold text-white flex items-center justify-center gap-2 shadow-sm disabled:opacity-50"
                  style={{
                    background:
                      "linear-gradient(135deg, var(--company-primary, #A20A3A), var(--company-secondary, #FF9933))",
                  }}
                >
                  <ShieldCheck className="w-4 h-4" />
                  Proceed to Recharge {prepaidPreview.totalDebit > 0 ? formatInr(prepaidPreview.totalDebit) : ""}
                </button>
              </div>
            )
          ) : !postpaidEnabled ? (
            <div className="p-6 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-sm">
              Mobile Postpaid Bill Payment is currently disabled for your company by the administrator.
            </div>
          ) : (
            <form onSubmit={handleFetchPostpaidBill} className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                  <Receipt className="w-4 h-4 text-[var(--company-primary,#A20A3A)]" />
                  Postpaid Bill Fetch &amp; Payment
                </h2>
                <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700">
                  Live Bill Fetch Mandatory
                </span>
              </div>

              {postpaidOperators.length === 0 ? (
                <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-start gap-2.5">
                  <Info className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-bold">Postpaid Operator Codes Pending Configuration</p>
                    <p className="mt-1">
                      Configure &amp; verify official EarthlyPath Postpaid operator codes in Admin &rarr;
                      Mobile Recharge Config before fetching postpaid bills.
                    </p>
                  </div>
                </div>
              ) : null}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="ent-label text-slate-800" htmlFor="postpaid-operator">
                    Postpaid Operator
                  </label>
                  <OperatorSelect
                    id="postpaid-operator"
                    ariaLabel="Postpaid Operator"
                    operators={postpaidOperators}
                    value={postpaidOp}
                    placeholder="No configured postpaid operators"
                    onChange={(nextOp) => {
                      setPostpaidOp(nextOp);
                      setFetchedBill(null);
                    }}
                  />
                </div>

                <MobileNumberField
                  ref={postpaidMobileRef}
                  id="postpaid-mobile"
                  label="10-Digit Postpaid Number"
                  value={postpaidMobile}
                  onChange={(val) => {
                    setPostpaidMobile(val);
                    setFetchedBill(null);
                  }}
                  submitErrorTick={postpaidSubmitErrorTick}
                  placeholder="Enter 10-digit postpaid number"
                />
              </div>

              <button
                type="submit"
                disabled={fetchingBill || !postpaidOp || postpaidMobile.length !== 10}
                className="ent-btn w-full py-2.5 rounded-xl text-xs font-bold text-white flex items-center justify-center gap-2 disabled:opacity-50"
                style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
              >
                {fetchingBill ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    Fetching Postpaid Bill...
                  </>
                ) : (
                  <>
                    <Search className="w-4 h-4" />
                    Fetch Postpaid Bill
                  </>
                )}
              </button>

              {fetchedBill && (
                <div className="p-4 rounded-xl border border-emerald-200 bg-emerald-50/40 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <OperatorLogo
                        operatorCode={fetchedBill.operator_code}
                        operatorName={fetchedBill.operator_name}
                        logoUrl={fetchedBill.logo_url ?? selectedPostpaidOperator?.logo_url}
                        size="sm"
                      />
                      <div>
                        <span className="text-xs font-bold text-emerald-900 flex items-center gap-1.5">
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                          Bill Verified &amp; Locked
                        </span>
                        <p className="text-[11px] font-semibold text-slate-700">
                          {fetchedBill.operator_name} • {fetchedBill.mobile_number || fetchedBill.masked_mobile}
                        </p>
                      </div>
                    </div>
                    <span className="text-[11px] text-slate-600">
                      Validation ID: <strong className="text-slate-900">{fetchedBill.bill_validation_id}</strong>
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                    <div>
                      <p className="text-slate-500">Customer Name</p>
                      <p className="font-semibold text-slate-900">{fetchedBill.consumer_name || "Subscriber"}</p>
                    </div>
                    <div>
                      <p className="text-slate-500">Bill Date</p>
                      <p className="font-semibold text-slate-900">{fetchedBill.bill_date || "—"}</p>
                    </div>
                    <div>
                      <p className="text-slate-500">Due Date</p>
                      <p className="font-semibold text-slate-900">{fetchedBill.due_date || "—"}</p>
                    </div>
                    <div>
                      <p className="text-slate-500">Official Bill Amount</p>
                      <p className="font-extrabold text-slate-900 text-sm">
                        {formatInr(fetchedBill.bill_amount)}
                      </p>
                    </div>
                    <div>
                      <p className="text-slate-500">Service Fee &amp; GST</p>
                      <p className="font-semibold text-slate-900">
                        {formatInr(postpaidPreview.fee + postpaidPreview.feeGst)}
                      </p>
                    </div>
                    <div>
                      <p className="text-slate-500">Retailer Commission (on Success)</p>
                      <p className="font-bold text-emerald-700">
                        +{formatInr(postpaidPreview.commission)}
                      </p>
                    </div>
                    <div>
                      <p className="text-slate-500">
                        GST on Commission ({postpaidPreview.gstPercent}%)
                      </p>
                      <p className="font-semibold text-rose-700">
                        {formatInr(postpaidPreview.commissionGst)}
                      </p>
                    </div>
                    <div>
                      <p className="text-slate-500">Total Debit Entries (DR)</p>
                      <p className="font-bold text-slate-900 text-sm">
                        {formatInr(postpaidPreview.totalDebitEntries)}
                      </p>
                    </div>
                    <div>
                      <p className="text-slate-500">Total Credit Entries (CR)</p>
                      <p className="font-bold text-emerald-700 text-sm">
                        {formatInr(postpaidPreview.totalCreditEntries)}
                      </p>
                    </div>
                    <div>
                      <p className="text-slate-500">Net Wallet Debit</p>
                      <p className="font-extrabold text-[var(--company-primary,#A20A3A)] text-sm">
                        {formatInr(postpaidPreview.totalDebit)}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={openConfirmModal}
                    className="ent-btn w-full py-3 rounded-xl text-sm font-bold text-white flex items-center justify-center gap-2 shadow-sm"
                    style={{
                      background:
                        "linear-gradient(135deg, var(--company-primary, #A20A3A), var(--company-secondary, #FF9933))",
                    }}
                  >
                    <ShieldCheck className="w-4 h-4" />
                    Pay Postpaid Bill {formatInr(postpaidPreview.totalDebit)}
                  </button>
                </div>
              )}
            </form>
          )}
        </div>

        {/* Right Summary & Receipt Panel */}
        <div className="lg:col-span-5 space-y-5">
          <div className="ent-card p-5 space-y-3">
            <h3 className="text-sm font-bold text-slate-900 flex items-center gap-2">
              <FileText className="w-4 h-4 text-[var(--company-primary,#A20A3A)]" />
              Transaction Breakdown
            </h3>
            <div className="space-y-2.5 text-xs">
              <div className="flex justify-between py-1.5 border-b border-slate-100">
                <span className="text-slate-600">Service Mode</span>
                <span className="font-semibold text-slate-900">
                  Mobile {activeTab === "PREPAID" ? "Prepaid Recharge" : "Postpaid Bill"}
                </span>
              </div>
              <div className="flex items-center justify-between py-1.5 border-b border-slate-100 gap-2">
                <span className="text-slate-600">Operator</span>
                {(activeTab === "PREPAID" ? selectedPrepaidOperator : selectedPostpaidOperator) ? (
                  <span className="inline-flex items-center gap-2 font-semibold text-slate-900 min-w-0">
                    <OperatorLogo
                      operatorCode={
                        activeTab === "PREPAID"
                          ? selectedPrepaidOperator?.operator_code
                          : fetchedBill?.operator_code || selectedPostpaidOperator?.operator_code
                      }
                      providerOpCode={
                        activeTab === "PREPAID"
                          ? selectedPrepaidOperator?.earthlypath_op_code
                          : selectedPostpaidOperator?.earthlypath_op_code
                      }
                      operatorName={
                        activeTab === "PREPAID"
                          ? selectedPrepaidOperator?.operator_name
                          : fetchedBill?.operator_name || selectedPostpaidOperator?.operator_name
                      }
                      logoUrl={
                        activeTab === "PREPAID"
                          ? selectedPrepaidOperator?.logo_url
                          : fetchedBill?.logo_url ?? selectedPostpaidOperator?.logo_url
                      }
                      size="xs"
                    />
                    <span className="truncate">
                      {activeTab === "PREPAID"
                        ? selectedPrepaidOperator?.operator_name
                        : fetchedBill?.operator_name || selectedPostpaidOperator?.operator_name}
                    </span>
                  </span>
                ) : (
                  <span className="text-slate-400">Not selected</span>
                )}
              </div>
              <div className="flex justify-between py-1.5 border-b border-slate-100">
                <span className="text-slate-600 flex items-center gap-1.5">
                  <span>Principal Amount</span>
                  <span className="px-1 py-0.5 rounded text-[9px] font-bold bg-rose-50 text-rose-700 border border-rose-200">
                    DR
                  </span>
                </span>
                <span className="font-bold text-slate-900">
                  {formatInr(
                    activeTab === "PREPAID" ? prepaidPreview.amount : postpaidPreview.amount
                  )}
                </span>
              </div>
              {(activeTab === "PREPAID"
                ? prepaidPreview.fee + prepaidPreview.feeGst
                : postpaidPreview.fee + postpaidPreview.feeGst) > 0 && (
                <div className="flex justify-between py-1.5 border-b border-slate-100">
                  <span className="text-slate-600 flex items-center gap-1.5">
                    <span>Service Fee &amp; GST</span>
                    <span className="px-1 py-0.5 rounded text-[9px] font-bold bg-rose-50 text-rose-700 border border-rose-200">
                      DR
                    </span>
                  </span>
                  <span className="font-semibold text-rose-700">
                    {formatInr(
                      activeTab === "PREPAID"
                        ? prepaidPreview.fee + prepaidPreview.feeGst
                        : postpaidPreview.fee + postpaidPreview.feeGst
                    )}
                  </span>
                </div>
              )}
              <div className="flex justify-between py-1.5 border-b border-slate-100">
                <span className="text-slate-600 flex items-center gap-1.5">
                  <span>Retailer Commission (on Success)</span>
                  <span className="px-1 py-0.5 rounded text-[9px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
                    CR
                  </span>
                </span>
                <span className="font-bold text-emerald-700">
                  +{formatInr(
                    activeTab === "PREPAID"
                      ? prepaidPreview.commission
                      : postpaidPreview.commission
                  )}
                </span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-slate-100">
                <span className="text-slate-600 flex items-center gap-1.5">
                  <span>
                    GST on Commission (
                    {activeTab === "PREPAID"
                      ? prepaidPreview.gstPercent
                      : postpaidPreview.gstPercent}
                    %)
                  </span>
                  <span className="px-1 py-0.5 rounded text-[9px] font-bold bg-rose-50 text-rose-700 border border-rose-200">
                    DR
                  </span>
                </span>
                <span className="font-semibold text-rose-700">
                  {formatInr(
                    activeTab === "PREPAID"
                      ? prepaidPreview.commissionGst
                      : postpaidPreview.commissionGst
                  )}
                </span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-slate-100 bg-slate-50/70 -mx-2 px-2 rounded">
                <span className="font-semibold text-slate-800 flex items-center gap-1.5">
                  <span>Total Debit Entries</span>
                  <span className="px-1 py-0.5 rounded text-[9px] font-bold bg-rose-50 text-rose-700 border border-rose-200">
                    DR
                  </span>
                </span>
                <span className="font-bold text-slate-900">
                  {formatInr(
                    activeTab === "PREPAID"
                      ? prepaidPreview.totalDebitEntries
                      : postpaidPreview.totalDebitEntries
                  )}
                </span>
              </div>
              <div className="flex justify-between py-1.5 border-b border-slate-100 bg-slate-50/70 -mx-2 px-2 rounded">
                <span className="font-semibold text-slate-800 flex items-center gap-1.5">
                  <span>Total Credit Entries</span>
                  <span className="px-1 py-0.5 rounded text-[9px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200">
                    CR
                  </span>
                </span>
                <span className="font-bold text-emerald-700">
                  {formatInr(
                    activeTab === "PREPAID"
                      ? prepaidPreview.totalCreditEntries
                      : postpaidPreview.totalCreditEntries
                  )}
                </span>
              </div>
              <div className="flex justify-between pt-1.5">
                <span className="font-bold text-slate-900">Net Wallet Debit</span>
                <span className="text-sm font-extrabold text-[var(--company-primary,#A20A3A)]">
                  {formatInr(
                    activeTab === "PREPAID"
                      ? prepaidPreview.totalDebit
                      : postpaidPreview.totalDebit
                  )}
                </span>
              </div>
            </div>
          </div>

          {activeReceipt && (
            <div className="ent-card p-5 space-y-3 border-t-4 border-[var(--company-primary,#A20A3A)]">
              <div className="flex items-center justify-between">
                <div>
                  <div className="flex items-center gap-2">
                    <p className="text-xs font-bold text-slate-900">Latest Transaction Receipt</p>
                    {activeReceipt.is_mock && (
                      <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">
                        DEV MOCK{activeReceipt.mock_scenario ? ` • ${activeReceipt.mock_scenario}` : ""}
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-500">Order: {activeReceipt.order_id}</p>
                </div>
                <span
                  className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${statusBadgeClass(
                    activeReceipt.status
                  )}`}
                >
                  {activeReceipt.status}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div>
                  <span className="text-slate-500">Operator / Number</span>
                  <div className="flex items-center gap-2 mt-0.5">
                    <OperatorLogo
                      operatorCode={activeReceipt.operator_code}
                      operatorName={activeReceipt.operator_name}
                      logoUrl={activeReceipt.logo_url}
                      size="sm"
                    />
                    <p className="font-semibold text-slate-900 leading-tight font-mono">
                      {activeReceipt.operator_name} • {activeReceipt.mobile_number || activeReceipt.masked_mobile}
                    </p>
                  </div>
                </div>
                <div>
                  <span className="text-slate-500">Operator Ref</span>
                  <p className="font-semibold text-slate-900 font-mono">{activeReceipt.operator_ref || "—"}</p>
                </div>
                <div>
                  <span className="text-slate-500">Recharge Amount</span>
                  <p className="font-bold text-slate-900">
                    {formatInr(activeReceipt.recharge_amount)}
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Service Type</span>
                  <p className="font-semibold text-slate-900">
                    {activeReceipt.service_mode === "POSTPAID" ? "Postpaid Payment" : "Prepaid Recharge"}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 pt-1">
                {activeReceipt.status === "PENDING" && (
                  <button
                    type="button"
                    onClick={() => handleSyncStatus(activeReceipt.order_id)}
                    disabled={syncingOrderId === activeReceipt.order_id}
                    className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100 flex items-center gap-1"
                  >
                    <RefreshCw
                      className={`w-3.5 h-3.5 ${syncingOrderId === activeReceipt.order_id ? "animate-spin" : ""
                        }`}
                    />
                    Check Live Status
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setReceiptModalOpen(true)}
                  className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-white flex items-center gap-1.5 shadow-sm"
                  style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
                >
                  <Receipt className="w-3.5 h-3.5" />
                  View Receipt / Download PDF
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Recent Transactions Table (Latest 5 + On-Demand Load More) */}
      <div className="ent-card overflow-hidden">
        <div className="p-4 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900">Recent Mobile Recharge Transactions</h3>
            <p className="text-[11px] text-slate-500">
              Showing latest {INITIAL_REPORT_LIMIT} transactions first • Scoped strictly to your account &amp; company
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/retailer/reports/recharge-transactions"
              className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 bg-white text-[var(--company-primary,#A20A3A)] hover:bg-slate-50 flex items-center gap-1.5"
            >
              <FileText className="w-3.5 h-3.5" />
              View All Report
            </Link>
            <button
              type="button"
              onClick={() => void refreshHistory()}
              disabled={loadingHistory}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 flex items-center gap-1.5 disabled:opacity-60"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingHistory ? "animate-spin" : ""}`} />
              {loadingHistory ? "Refreshing..." : "Refresh"}
            </button>
          </div>
        </div>

        {historyError && (
          <div className="px-4 py-3 bg-rose-50 border-b border-rose-200 text-rose-800 text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 font-medium">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
              <span>{historyError}</span>
            </div>
            <button
              type="button"
              onClick={() => void refreshHistory()}
              className="px-2.5 py-1 rounded-md bg-white border border-rose-300 text-rose-800 font-semibold hover:bg-rose-100 shrink-0"
            >
              Retry
            </button>
          </div>
        )}

        <div className="overflow-x-auto">
          <table className="w-full min-w-[840px] table-fixed text-left text-xs">
            <thead className="bg-slate-50 text-slate-600 border-b border-slate-100">
              <tr>
                <th className="px-4 py-3 font-semibold w-[185px]">Order ID</th>
                <th className="px-3 py-3 font-semibold w-[96px]">Type</th>
                <th className="px-4 py-3 font-semibold w-[220px]">Operator / Mobile</th>
                <th className="px-4 py-3 font-semibold text-right w-[108px]">Amount</th>
                <th className="px-4 py-3 font-semibold text-right w-[108px]">Commission</th>
                <th className="px-4 py-3 font-semibold w-[150px]">Operator Ref</th>
                <th className="px-3 py-3 font-semibold w-[112px]">Status</th>
                <th className="px-4 py-3 font-semibold text-right w-[135px]">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loadingHistory && transactions.length === 0 ? (
                Array.from({ length: INITIAL_REPORT_LIMIT }).map((_, idx) => (
                  <tr key={`skel-${idx}`} className="animate-pulse">
                    <td className="px-4 py-3.5"><div className="h-3.5 w-32 bg-slate-200 rounded" /></td>
                    <td className="px-3 py-3.5"><div className="h-5 w-16 bg-slate-200 rounded" /></td>
                    <td className="px-4 py-3.5">
                      <div className="flex items-center gap-2.5">
                        <div className="w-7 h-7 rounded-full bg-slate-200 shrink-0" />
                        <div className="space-y-1.5 flex-1">
                          <div className="h-3 w-24 bg-slate-200 rounded" />
                          <div className="h-2.5 w-20 bg-slate-100 rounded" />
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3.5"><div className="h-3.5 w-14 bg-slate-200 rounded ml-auto" /></td>
                    <td className="px-4 py-3.5"><div className="h-3.5 w-12 bg-slate-200 rounded ml-auto" /></td>
                    <td className="px-4 py-3.5"><div className="h-3 w-20 bg-slate-200 rounded" /></td>
                    <td className="px-3 py-3.5"><div className="h-5 w-16 bg-slate-200 rounded-full" /></td>
                    <td className="px-4 py-3.5"><div className="h-3.5 w-12 bg-slate-200 rounded ml-auto" /></td>
                  </tr>
                ))
              ) : transactions.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-500">
                    No mobile recharge transactions found yet.
                  </td>
                </tr>
              ) : (
                transactions.map((txn) => (
                  <tr key={txn.order_id} className="hover:bg-slate-50/70 align-middle">
                    <td className="px-4 py-3 font-semibold text-slate-900">
                      <div className="flex flex-col gap-0.5 min-w-0">
                        <span className="truncate block" title={txn.order_id}>
                          {txn.order_id}
                        </span>
                        {txn.is_mock && (
                          <span className="inline-block w-fit px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900 border border-amber-300">
                            MOCK{txn.mock_scenario ? ` • ${txn.mock_scenario}` : ""}
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-3">
                      <span className="inline-block px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-medium text-[11px]">
                        {txn.service_mode}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <OperatorLogo
                          operatorCode={txn.operator_code}
                          operatorName={txn.operator_name}
                          logoUrl={txn.logo_url}
                          size="sm"
                        />
                        <div className="min-w-0">
                          <p className="font-semibold text-slate-900 truncate" title={txn.operator_name}>
                            {txn.operator_name}
                          </p>
                          <p className="text-[11px] text-slate-500 truncate">
                            {txn.mobile_number || txn.masked_mobile}
                            {txn.circle_name ? ` • ${txn.circle_name}` : ""}
                          </p>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right font-bold text-slate-900 tabular-nums whitespace-nowrap">
                      {formatInr(txn.recharge_amount)}
                    </td>
                    <td
                      className={`px-4 py-3 text-right font-semibold tabular-nums whitespace-nowrap ${
                        Number(txn.commission_amount || 0) > 0 ? "text-emerald-700" : "text-slate-400"
                      }`}
                    >
                      +{formatInr(txn.commission_amount)}
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      <span className="truncate block" title={txn.operator_ref || "—"}>
                        {txn.operator_ref || "—"}
                      </span>
                    </td>
                    <td className="px-3 py-3">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold border whitespace-nowrap ${statusBadgeClass(
                          txn.status
                        )}`}
                      >
                        {txn.status === "PENDING" && <Clock className="w-3 h-3" />}
                        {txn.status}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap space-x-2">
                      {txn.status === "PENDING" && (
                        <button
                          type="button"
                          onClick={() => handleSyncStatus(txn.order_id)}
                          disabled={syncingOrderId === txn.order_id}
                          className="text-amber-700 hover:text-amber-900 font-semibold disabled:opacity-60"
                        >
                          {syncingOrderId === txn.order_id ? "Checking..." : "Check Status"}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void handleOpenReceipt(txn)}
                        disabled={loadingReceiptOrderId === txn.order_id}
                        className="text-[var(--company-primary,#A20A3A)] hover:underline font-semibold disabled:opacity-60"
                      >
                        {loadingReceiptOrderId === txn.order_id ? "Loading..." : "Receipt"}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {transactions.length > 0 && (
          <div className="px-4 py-3 border-t border-slate-100 bg-slate-50/50 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-slate-500">
              Showing {transactions.length} recent transaction{transactions.length === 1 ? "" : "s"}
            </span>
            {hasMore ? (
              <button
                type="button"
                onClick={() => void loadMoreHistory()}
                disabled={loadingMore}
                className="px-3.5 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 bg-white text-slate-700 hover:bg-slate-100 flex items-center gap-1.5 disabled:opacity-60"
              >
                {loadingMore && <RefreshCw className="w-3.5 h-3.5 animate-spin" />}
                {loadingMore ? "Loading older..." : "Load More"}
              </button>
            ) : (
              <span className="text-[11px] text-slate-400">No more older transactions</span>
            )}
          </div>
        )}
      </div>

      {/* Browse Prepaid Plans Modal */}
      {plansModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-3xl max-h-[85vh] flex flex-col overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
              <div className="flex items-center gap-3 min-w-0">
                <OperatorLogo
                  operatorCode={selectedPrepaidOperator?.operator_code || prepaidOp}
                  providerOpCode={selectedPrepaidOperator?.earthlypath_op_code}
                  operatorName={selectedPrepaidOperator?.operator_name}
                  logoUrl={selectedPrepaidOperator?.logo_url}
                  size="md"
                />
                <div className="min-w-0">
                  <h3 className="text-sm font-bold text-slate-900 truncate">
                    Select Prepaid Plan • {selectedPrepaidOperator?.operator_name}
                  </h3>
                  <p className="text-[11px] text-slate-500">
                    Circle: {circles.find((c) => c.circle_id === prepaidCircle)?.circle_name}
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleBrowsePlans(true)}
                  disabled={loadingPlans}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 text-slate-700 hover:bg-slate-50 flex items-center gap-1"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${loadingPlans ? "animate-spin" : ""}`} />
                  Refresh Live
                </button>
                <button
                  type="button"
                  onClick={() => setPlansModalOpen(false)}
                  className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="p-4 border-b border-slate-100 space-y-3">
              <div className="relative">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={planSearch}
                  onChange={(e) => setPlanSearch(e.target.value)}
                  placeholder="Search by ₹ amount, validity, GB, or benefits..."
                  className="ent-input pl-9 text-xs bg-white border-slate-300"
                />
              </div>

              <div className="flex gap-1.5 overflow-x-auto pb-1">
                <button
                  type="button"
                  onClick={() => setActivePlanCategory("ALL")}
                  className={`px-3 py-1 rounded-full text-xs font-semibold shrink-0 border ${activePlanCategory === "ALL"
                    ? "text-white border-transparent"
                    : "bg-slate-50 text-slate-700 border-slate-200"
                    }`}
                  style={
                    activePlanCategory === "ALL"
                      ? { backgroundColor: "var(--company-primary, #A20A3A)" }
                      : undefined
                  }
                >
                  All ({plans.length})
                </button>
                {planCategories.map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setActivePlanCategory(cat)}
                    className={`px-3 py-1 rounded-full text-xs font-semibold shrink-0 border ${activePlanCategory === cat
                      ? "text-white border-transparent"
                      : "bg-slate-50 text-slate-700 border-slate-200"
                      }`}
                    style={
                      activePlanCategory === cat
                        ? { backgroundColor: "var(--company-primary, #A20A3A)" }
                        : undefined
                    }
                  >
                    {cat}
                  </button>
                ))}
              </div>
            </div>

            <div className="p-4 overflow-y-auto space-y-2.5 flex-1">
              {filteredPlans.length === 0 ? (
                <div className="py-10 text-center text-xs text-slate-500">
                  No plans match your search criteria.
                </div>
              ) : (
                filteredPlans.map((plan) => (
                  <button
                    key={plan.plan_ref_id}
                    type="button"
                    onClick={() => {
                      setSelectedPlan(plan);
                      setPlansModalOpen(false);
                    }}
                    className="w-full text-left p-3.5 rounded-xl border border-slate-200 hover:border-[var(--company-primary,#A20A3A)] hover:bg-slate-50/80 transition-all flex items-start justify-between gap-4"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                          {plan.category}
                        </span>
                        {plan.validity && (
                          <span className="text-xs font-semibold text-slate-700">
                            Validity: {plan.validity}
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-slate-600 leading-relaxed">{plan.description}</p>
                    </div>
                    <div className="shrink-0 text-right">
                      <span className="inline-block px-3 py-1.5 rounded-xl text-sm font-extrabold text-white bg-[var(--company-primary,#A20A3A)]">
                        {formatInr(plan.amount)}
                      </span>
                    </div>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Glassmorphism Confirmation & Auto-MPIN Authorization Modal */}
      {confirmOpen && (
        <ConfirmRechargeModal
          serviceMode={activeTab}
          mobileNumber={
            activeTab === "PREPAID"
              ? prepaidMobile.trim()
              : fetchedBill?.mobile_number || postpaidMobile.trim()
          }
          operatorCode={
            activeTab === "PREPAID"
              ? selectedPrepaidOperator?.operator_code || prepaidOp
              : fetchedBill?.operator_code || selectedPostpaidOperator?.operator_code || postpaidOp
          }
          providerOpCode={
            activeTab === "PREPAID"
              ? selectedPrepaidOperator?.earthlypath_op_code
              : selectedPostpaidOperator?.earthlypath_op_code
          }
          operatorName={
            activeTab === "PREPAID"
              ? selectedPrepaidOperator?.operator_name || prepaidOp
              : fetchedBill?.operator_name || selectedPostpaidOperator?.operator_name || postpaidOp
          }
          operatorLogoUrl={
            activeTab === "PREPAID"
              ? selectedPrepaidOperator?.logo_url
              : fetchedBill?.logo_url ?? selectedPostpaidOperator?.logo_url
          }
          principalAmount={
            activeTab === "PREPAID" ? prepaidPreview.amount : postpaidPreview.amount
          }
          serviceFeeAndGst={
            activeTab === "PREPAID"
              ? prepaidPreview.fee + prepaidPreview.feeGst
              : postpaidPreview.fee + postpaidPreview.feeGst
          }
          commissionAmount={
            activeTab === "PREPAID" ? prepaidPreview.commission : postpaidPreview.commission
          }
          commissionGstAmount={
            activeTab === "PREPAID" ? prepaidPreview.commissionGst : postpaidPreview.commissionGst
          }
          gstPercent={
            activeTab === "PREPAID" ? prepaidPreview.gstPercent : postpaidPreview.gstPercent
          }
          totalDebitEntries={
            activeTab === "PREPAID"
              ? prepaidPreview.totalDebitEntries
              : postpaidPreview.totalDebitEntries
          }
          totalCreditEntries={
            activeTab === "PREPAID"
              ? prepaidPreview.totalCreditEntries
              : postpaidPreview.totalCreditEntries
          }
          walletDebitTotal={
            activeTab === "PREPAID"
              ? prepaidPreview.totalDebit
              : postpaidPreview.totalDebit
          }
          walletBalance={
            isMockMode
              ? mockWalletBalance
              : Number.isFinite(wallet?.availableBalance)
                ? wallet.availableBalance
                : Number.isFinite(wallet?.mainBalance)
                  ? wallet.mainBalance
                  : null
          }
          pinLength={configuredPinLength}
          mpinLocked={Boolean(mpinConfig?.mpin_locked)}
          submitting={submitting}
          errorMessage={confirmError}
          companyLogoUrl={branding?.logo_url}
          companyName={branding?.display_name}
          onClose={() => {
            if (!submitting && !submitLockRef.current) {
              setConfirmOpen(false);
              setConfirmError(null);
            }
          }}
          onAutoSubmit={handleConfirmExecute}
        />
      )}

      {/* Glassmorphism Recharge Status Modal (Failure / Reversal Separation) */}
      {statusModalTxn && (
        <RechargeStatusModal
          transaction={statusModalTxn}
          companyLogoUrl={branding?.logo_url}
          companyName={branding?.display_name}
          onClose={() => setStatusModalTxn(null)}
        />
      )}

      {/* Official Near4You Mobile Recharge Receipt Modal (Share / Download PDF / QR Verification) */}
      <MobileRechargeReceiptModal
        open={receiptModalOpen}
        transaction={activeReceipt}
        onClose={() => setReceiptModalOpen(false)}
        onSyncPending={(oid) => void handleSyncStatus(oid)}
        syncingPending={Boolean(activeReceipt && syncingOrderId === activeReceipt.order_id)}
      />
    </div>
  );
}
