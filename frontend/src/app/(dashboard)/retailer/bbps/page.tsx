"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { getDomainScope, useRetailerStore } from "@/stores/use-retailer-store";
import { UtilityReportView } from "@/components/retailer/UtilityReportView";
import { ConfirmRechargeModal } from "@/components/recharge/ConfirmRechargeModal";
import { RechargeStatusModal } from "@/components/recharge/RechargeStatusModal";
import { MobileRechargeReceiptModal } from "@/components/recharge/MobileRechargeReceiptModal";
import {
  extractUtilityError,
  utilityBbpsApi,
  type DynamicInputField,
  type UtilityBiller,
  type UtilityCategory,
  type UtilityDthPlan,
  type UtilityMpinConfig,
  type UtilityTransactionRecord,
} from "@/services/utility-bbps-api";
import { UtilityBillerLogo } from "@/components/retailer/UtilityBillerLogo";
import {
  AlertCircle,
  Car,
  CheckCircle2,
  Clock,
  Flame,
  Info,
  Printer,
  Receipt,
  RefreshCw,
  Search,
  Shield,
  Smartphone,
  Tv,
  Wallet,
  X,
  Zap,
} from "lucide-react";

const inr = (v?: number | null) =>
  `₹${Number(v || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

const INPUT_CLS =
  "ent-input !rounded-lg !border-[#D7D0D4] !bg-white !text-[#1E1B1C] focus:!border-[#A20A3A] focus:!shadow-[0_0_0_3px_rgba(162,10,58,0.12)]";

const SENSITIVE_INFO_KEY_RE = /(token|secret|password|key|hash|otp|auth|signature|raw|pin)/i;

function getFieldDescription(field: DynamicInputField): string | null {
  const hints: string[] = [];
  if (field.type === "numeric" && (field.min_value !== undefined || field.max_value !== undefined)) {
    const minTxt = field.min_value !== undefined ? `Min ${inr(field.min_value)}` : "";
    const maxTxt = field.max_value !== undefined ? `Max ${inr(field.max_value)}` : "";
    hints.push([minTxt, maxTxt].filter(Boolean).join(" • "));
  } else if (field.min_length && field.max_length && field.min_length === field.max_length) {
    hints.push(`Exactly ${field.min_length} characters`);
  } else if (field.min_length || field.max_length) {
    const minL = field.min_length ? `Min ${field.min_length}` : "";
    const maxL = field.max_length ? `Max ${field.max_length}` : "";
    hints.push(`${[minL, maxL].filter(Boolean).join("–")} characters`);
  }
  if (field.placeholder && !hints.includes(field.placeholder)) {
    hints.unshift(field.placeholder);
  }
  return hints.length > 0 ? hints.join(" · ") : null;
}

function isBillExpired(validTill?: string | null): boolean {
  if (!validTill) return false;
  const ts = Date.parse(validTill);
  return !Number.isNaN(ts) && ts < Date.now();
}

function CategoryIcon({ iconKey, className = "w-4 h-4" }: { iconKey?: string; className?: string }) {
  switch (iconKey) {
    case "zap":
      return <Zap className={className} />;
    case "car":
      return <Car className={className} />;
    case "shield":
      return <Shield className={className} />;
    case "flame":
      return <Flame className={className} />;
    case "smartphone":
      return <Smartphone className={className} />;
    case "tv":
      return <Tv className={className} />;
    default:
      return <Receipt className={className} />;
  }
}

const BBPS_DIR_CACHE_TTL_MS = 20 * 60 * 1000; // 20 minutes directory cache (never stores wallet/txns)
const INITIAL_VISIBLE_BILLERS = 60;

function getScopedBbpsCacheKey(): string | null {
  if (typeof window === "undefined") return null;
  const domainScope = getDomainScope();
  try {
    const uStr =
      localStorage.getItem("p2p_retailer_user") ||
      localStorage.getItem("user_info") ||
      localStorage.getItem("user");
    const u = uStr ? JSON.parse(uStr) : null;
    const userKey =
      (u?.public_id || u?.id || u?.retailer_ref_id || u?.retailer_code || localStorage.getItem("p2p_active_retailer_code") || "anon")
        .toString()
        .trim();
    return `sathus_bbps_dir_v2:${domainScope}:${userKey}`;
  } catch {
    return `sathus_bbps_dir_v2:${domainScope}:anon`;
  }
}

function readScopedBbpsDirectoryCache(): {
  categories: UtilityCategory[];
  billers: UtilityBiller[];
  credentialsConfigured: boolean;
  mpinConfig: UtilityMpinConfig | null;
  stale: boolean;
} | null {
  const key = getScopedBbpsCacheKey();
  if (!key || typeof sessionStorage === "undefined") return null;
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || !Array.isArray(parsed.categories) || !Array.isArray(parsed.billers)) return null;
    const ageMs = Date.now() - Number(parsed.savedAt || 0);
    // Discard completely if > 4 hours old
    if (ageMs > 4 * 60 * 60 * 1000) {
      sessionStorage.removeItem(key);
      return null;
    }
    return {
      categories: parsed.categories,
      billers: parsed.billers,
      credentialsConfigured: parsed.credentialsConfigured !== false,
      mpinConfig: parsed.mpinConfig || null,
      stale: ageMs > BBPS_DIR_CACHE_TTL_MS,
    };
  } catch {
    return null;
  }
}

function writeScopedBbpsDirectoryCache(data: {
  categories: UtilityCategory[];
  billers: UtilityBiller[];
  credentialsConfigured: boolean;
  mpinConfig: UtilityMpinConfig | null;
}): void {
  const key = getScopedBbpsCacheKey();
  if (!key || typeof sessionStorage === "undefined") return;
  try {
    // Strip heavy fields[] before storing in sessionStorage to keep storage tiny & fast
    const slimBillers = (data.billers || []).map((b) => ({
      ...b,
      input_schema: {
        ...b.input_schema,
        fields: [],
        fields_deferred: true,
      },
    }));
    sessionStorage.setItem(
      key,
      JSON.stringify({
        savedAt: Date.now(),
        categories: data.categories,
        billers: slimBillers,
        credentialsConfigured: data.credentialsConfigured,
        mpinConfig: data.mpinConfig,
      })
    );
  } catch {
    // Ignore storage quota issues safely
  }
}

export default function UtilityBillPaymentsPage() {
  const branding = useCompanyBranding();
  const storeWallet = useRetailerStore((s) => s.wallet);
  const { setWalletBalance, syncBalance } = useRetailerStore();

  const [activeTab, setActiveTab] = useState<"PAY" | "REPORT">("PAY");
  const [loadingCategories, setLoadingCategories] = useState(true);
  const [loadingBillers, setLoadingBillers] = useState(true);
  const [refreshingDirectory, setRefreshingDirectory] = useState(false);
  const [staleDirectoryNotice, setStaleDirectoryNotice] = useState<string | null>(null);
  const [loadingBillerDetail, setLoadingBillerDetail] = useState(false);
  const [categories, setCategories] = useState<UtilityCategory[]>([]);
  const [billers, setBillers] = useState<UtilityBiller[]>([]);
  const walletBalance = storeWallet.availableBalance || storeWallet.mainBalance || 0;
  const [mpinConfig, setMpinConfig] = useState<UtilityMpinConfig | null>(null);
  const [credentialsConfigured, setCredentialsConfigured] = useState<boolean>(true);

  // Step 1 & 2: Category + Debounced Searchable Biller
  const [selectedCategory, setSelectedCategory] = useState<string>("");
  const [billerSearch, setBillerSearch] = useState<string>("");
  const [debouncedBillerSearch, setDebouncedBillerSearch] = useState<string>("");
  const [billerDropdownOpen, setBillerDropdownOpen] = useState<boolean>(false);
  const [visibleBillerLimit, setVisibleBillerLimit] = useState<number>(INITIAL_VISIBLE_BILLERS);
  const [selectedBillerId, setSelectedBillerId] = useState<string>("");

  const billerSchemaCacheRef = useRef<Map<string, UtilityBiller>>(new Map());
  const billerAbortRef = useRef<AbortController | null>(null);

  // Step 3 & 4: Dynamic Input Form
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [validationError, setValidationError] = useState<string | null>(null);

  // DTH Plan Browse
  const [plansOpen, setPlansOpen] = useState(false);
  const [loadingPlans, setLoadingPlans] = useState(false);
  const [dthPlans, setDthPlans] = useState<UtilityDthPlan[]>([]);
  const [planSearch, setPlanSearch] = useState("");

  // Step 5 & 6: Fetch Bill & Details
  const [fetchingBill, setFetchingBill] = useState(false);
  const [fetchedBill, setFetchedBill] = useState<UtilityTransactionRecord | null>(null);

  // Step 7 & 8: Mandatory Confirmation & Automatic MPIN Payment
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmedAmountInput, setConfirmedAmountInput] = useState<string>("");
  const [paying, setPaying] = useState(false);
  const [confirmStage, setConfirmStage] = useState<"INPUT" | "PROCESSING" | "VERIFYING_TIMEOUT" | "ERROR">("INPUT");
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [mpinLockedOut, setMpinLockedOut] = useState(false);
  const payLockRef = useRef(false);
  const idempotencyKeyRef = useRef<string>("");

  const requiredMpinLength = mpinConfig?.mpin_length === 6 ? 6 : 4;

  // Step 9: Result & Receipt
  const [txnResult, setTxnResult] = useState<UtilityTransactionRecord | null>(null);
  const [statusModalTxn, setStatusModalTxn] = useState<UtilityTransactionRecord | null>(null);
  const [receiptTxn, setReceiptTxn] = useState<UtilityTransactionRecord | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [syncingStatus, setSyncingStatus] = useState(false);
  const [reportRefreshTick, setReportRefreshTick] = useState(0);

  // Debounce biller search input (<300ms target responsiveness without thrashing)
  useEffect(() => {
    const t = setTimeout(() => {
      setDebouncedBillerSearch(billerSearch);
      setVisibleBillerLimit(INITIAL_VISIBLE_BILLERS);
    }, 150);
    return () => clearTimeout(t);
  }, [billerSearch]);

  const loadCatalog = useCallback(async (opts?: { forceRefresh?: boolean }) => {
    const force = Boolean(opts?.forceRefresh);
    const cached = !force ? readScopedBbpsDirectoryCache() : null;
    if (cached) {
      setCategories(cached.categories);
      setBillers(cached.billers);
      setCredentialsConfigured(cached.credentialsConfigured);
      if (cached.mpinConfig) setMpinConfig(cached.mpinConfig);
      const firstCachedCat = cached.categories.find((c) => c.is_enabled);
      if (firstCachedCat) {
        setSelectedCategory((prev) => prev || firstCachedCat.category_code);
      }
      setLoadingCategories(false);
      setLoadingBillers(false);
      setRefreshingDirectory(true);
      if (cached.stale) {
        setStaleDirectoryNotice("Refreshing cached biller directory...");
      }
    } else {
      setLoadingCategories(true);
      setLoadingBillers(true);
      setStaleDirectoryNotice(null);
    }

    try {
      // Independent parallel calls: lightweight categories (~1.5KB) + slim biller directory (~18KB, no bulky schemas/wallet block)
      const catsPromise = utilityBbpsApi.getCatalog({
        include_billers: false,
        include_schemas: false,
        include_wallet: false,
        include_mpin: false,
        force_refresh: force,
      });
      const dirPromise = utilityBbpsApi.getCatalog({
        include_billers: true,
        include_schemas: false,
        include_wallet: false,
        include_mpin: false,
        force_refresh: force,
      });

      const catMeta = await catsPromise;
      if (Array.isArray(catMeta.categories) && catMeta.categories.length > 0) {
        setCategories(catMeta.categories);
        setCredentialsConfigured(catMeta.credentials_configured);
        const firstCat = catMeta.categories.find((c) => c.is_enabled);
        if (firstCat) {
          setSelectedCategory((prev) => prev || firstCat.category_code);
        }
        setLoadingCategories(false);
      }

      const dir = await dirPromise;
      const resolvedCats = (dir.categories && dir.categories.length > 0) ? dir.categories : (catMeta.categories || []);
      setCategories(resolvedCats);
      setBillers((prev) => {
        // Preserve already-fetched detailed biller schemas in memory if present
        const hydrated = billerSchemaCacheRef.current;
        return (dir.billers || []).map((b) => hydrated.get(`${b.category_code}:${b.biller_id}`) || b);
      });
      setCredentialsConfigured(dir.credentials_configured);
      if (dir.mpin_config) setMpinConfig(dir.mpin_config);
      if (dir.wallet_balance !== null && dir.wallet_balance !== undefined) {
        setWalletBalance(dir.wallet_balance);
      }
      const firstCat = resolvedCats.find((c) => c.is_enabled);
      if (firstCat) {
        setSelectedCategory((prev) => prev || firstCat.category_code);
      }

      if (dir.stale) {
        setStaleDirectoryNotice("Showing cached provider directory while upstream directory refresh recovers.");
      } else {
        setStaleDirectoryNotice(null);
        writeScopedBbpsDirectoryCache({
          categories: resolvedCats,
          billers: dir.billers || [],
          credentialsConfigured: dir.credentials_configured,
          mpinConfig: dir.mpin_config || mpinConfig,
        });
      }
    } catch (err) {
      if (cached) {
        setStaleDirectoryNotice("Showing cached biller directory; live refresh failed.");
      } else {
        setErrorBanner(extractUtilityError(err, "Unable to load utility services catalog."));
      }
    } finally {
      setLoadingCategories(false);
      setLoadingBillers(false);
      setRefreshingDirectory(false);
    }
  }, [setWalletBalance]);

  useEffect(() => {
    void loadCatalog();
    // Wallet balance loads independently (coalesced with RetailerLayout syncBalance)
    syncBalance?.();
  }, [loadCatalog, syncBalance]);

  const activeCategoryObj = useMemo(
    () => categories.find((c) => c.category_code === selectedCategory) || null,
    [categories, selectedCategory]
  );

  const categoryBillers = useMemo(() => {
    const q = debouncedBillerSearch.trim().toLowerCase();
    return billers.filter(
      (b) =>
        b.category_code === selectedCategory &&
        (!q || b.biller_name.toLowerCase().includes(q) || b.biller_id.toLowerCase().includes(q))
    );
  }, [billers, debouncedBillerSearch, selectedCategory]);

  const activeBiller = useMemo(
    () => billers.find((b) => b.category_code === selectedCategory && b.biller_id === selectedBillerId) || null,
    [billers, selectedBillerId, selectedCategory]
  );

  const resetWorkflowState = useCallback(() => {
    setFormValues({});
    setValidationError(null);
    setErrorBanner(null);
    setFetchedBill(null);
    setConfirmOpen(false);
    setConfirmedAmountInput("");
    setConfirmError(null);
    setMpinLockedOut(false);
    setConfirmStage("INPUT");
    setTxnResult(null);
    setStatusModalTxn(null);
    setDthPlans([]);
  }, []);

  const handleSelectCategory = (catCode: string) => {
    billerAbortRef.current?.abort();
    setLoadingBillerDetail(false);
    setSelectedCategory(catCode);
    setBillerSearch("");
    setDebouncedBillerSearch("");
    setVisibleBillerLimit(INITIAL_VISIBLE_BILLERS);
    setBillerDropdownOpen(false);
    setSelectedBillerId("");
    resetWorkflowState();
  };

  const applyBillerDefaults = useCallback((target: UtilityBiller) => {
    if (target?.input_schema?.fields) {
      const defaults: Record<string, string> = {};
      for (const f of target.input_schema.fields) {
        if (f.default) defaults[f.name] = f.default;
      }
      setFormValues(defaults);
    }
  }, []);

  const handleSelectBiller = (bId: string) => {
    setSelectedBillerId(bId);
    setBillerDropdownOpen(false);
    resetWorkflowState();
    billerAbortRef.current?.abort();

    if (!bId) {
      setLoadingBillerDetail(false);
      return;
    }

    const cacheKey = `${selectedCategory}:${bId}`;
    const cachedDetailed = billerSchemaCacheRef.current.get(cacheKey);
    const current = cachedDetailed || billers.find((b) => b.category_code === selectedCategory && b.biller_id === bId);
    const hasFieldsLoaded =
      Boolean(current?.input_schema?.fields?.length) && !current?.input_schema?.fields_deferred;

    if (current && hasFieldsLoaded) {
      if (cachedDetailed) {
        setBillers((prev) => prev.map((b) => (b.category_code === selectedCategory && b.biller_id === bId ? cachedDetailed : b)));
      }
      applyBillerDefaults(current);
      setLoadingBillerDetail(false);
      return;
    }

    // Load detailed biller parameters on demand ONLY after selection (with obsolete-request cancellation)
    const ctrl = new AbortController();
    billerAbortRef.current = ctrl;
    setLoadingBillerDetail(true);

    utilityBbpsApi
      .getCatalog(
        {
          category_code: selectedCategory,
          biller_id: bId,
          include_schemas: true,
          include_wallet: false,
          include_mpin: true,
        },
        { signal: ctrl.signal }
      )
      .then((res) => {
        if (ctrl.signal.aborted) return;
        if (res.mpin_config) setMpinConfig(res.mpin_config);
        const detailed = (res.billers || []).find((b) => b.biller_id === bId);
        if (detailed) {
          billerSchemaCacheRef.current.set(cacheKey, detailed);
          setBillers((prev) =>
            prev.map((b) => (b.category_code === selectedCategory && b.biller_id === bId ? detailed : b))
          );
          applyBillerDefaults(detailed);
        }
      })
      .catch((err) => {
        if (ctrl.signal.aborted || err?.name === "CanceledError" || err?.code === "ERR_CANCELED") return;
        setErrorBanner(extractUtilityError(err, "Unable to load selected biller parameters."));
      })
      .finally(() => {
        if (!ctrl.signal.aborted) {
          setLoadingBillerDetail(false);
        }
      });
  };

  const visibleFields: DynamicInputField[] = useMemo(() => {
    if (!activeBiller?.input_schema?.fields) return [];
    const flowMode = (formValues.paymentFlowMode || activeBiller.input_schema.default_mode || "FETCH_AND_PAY").toUpperCase();
    return activeBiller.input_schema.fields.filter((f) => {
      if (f.depends_on) {
        const cur = (formValues[f.depends_on.field] || flowMode).toUpperCase();
        return cur === String(f.depends_on.equals).toUpperCase();
      }
      return true;
    });
  }, [activeBiller, formValues]);

  const validateDynamicForm = (): boolean => {
    if (!activeCategoryObj || !activeBiller) {
      setValidationError("Please select a utility service category and biller.");
      return false;
    }
    const flowMode = (formValues.paymentFlowMode || activeBiller.input_schema.default_mode || "FETCH_AND_PAY").toUpperCase();
    for (const f of visibleFields) {
      if (f.stage === "PLAN") continue;
      const raw = (formValues[f.name] || "").trim();
      const val = f.type === "uppercase_text" ? raw.toUpperCase().replace(/\s+/g, "") : raw;
      const isReq =
        Boolean(f.required) ||
        (f.name === "directAmount" && (flowMode === "DIRECT_PAY" || flowMode === "DIRECT_RECHARGE"));
      if (isReq && !val) {
        setValidationError(`${f.label} is required.`);
        return false;
      }
      if (val) {
        if (f.type === "numeric") {
          const num = Number(val);
          if (Number.isNaN(num) || num <= 0) {
            setValidationError(`${f.label} must be a positive number.`);
            return false;
          }
          if (f.min_value !== undefined && num < f.min_value) {
            setValidationError(`${f.label} must be at least ₹${f.min_value}.`);
            return false;
          }
          if (f.max_value !== undefined && num > f.max_value) {
            setValidationError(`${f.label} cannot exceed ₹${f.max_value}.`);
            return false;
          }
        } else {
          if (f.min_length && val.length < f.min_length) {
            setValidationError(`${f.label} must be at least ${f.min_length} characters.`);
            return false;
          }
          if (f.max_length && val.length > f.max_length) {
            setValidationError(`${f.label} must not exceed ${f.max_length} characters.`);
            return false;
          }
          if (f.pattern && !new RegExp(f.pattern).test(val)) {
            setValidationError(`Invalid format for ${f.label}.`);
            return false;
          }
        }
      }
    }
    setValidationError(null);
    return true;
  };

  const handleFetchOrPrepare = async (e: React.FormEvent) => {
    e.preventDefault();
    if (fetchingBill || !validateDynamicForm() || !activeBiller) return;
    setFetchingBill(true);
    setErrorBanner(null);
    setFetchedBill(null);
    setTxnResult(null);

    try {
      const payloadInputs: Record<string, string> = {};
      for (const f of visibleFields) {
        const val = formValues[f.name];
        if (val !== undefined && String(val).trim() !== "") {
          payloadInputs[f.name] = f.type === "uppercase_text" ? String(val).trim().toUpperCase() : String(val).trim();
        }
      }
      const res = await utilityBbpsApi.fetchBill({
        category_code: selectedCategory,
        biller_id: activeBiller.biller_id,
        inputs: payloadInputs,
      });
      setFetchedBill(res.bill);
      setConfirmedAmountInput(String(res.bill.bill_amount));
      if (res.bill.available_wallet_balance !== undefined) {
        setWalletBalance(res.bill.available_wallet_balance);
      }
    } catch (err) {
      setErrorBanner(extractUtilityError(err, "Unable to fetch bill details from the biller."));
    } finally {
      setFetchingBill(false);
    }
  };

  const handleOpenDthPlans = async () => {
    if (!activeBiller) return;
    setPlansOpen(true);
    setLoadingPlans(true);
    setErrorBanner(null);
    try {
      const res = await utilityBbpsApi.fetchDthPlans({
        biller_id: activeBiller.biller_id,
        circle_id: formValues.circleId || "20",
      });
      setDthPlans(res.plans || []);
    } catch (err) {
      setErrorBanner(extractUtilityError(err, "Could not fetch DTH plans. You can still enter an amount manually."));
      setPlansOpen(false);
    } finally {
      setLoadingPlans(false);
    }
  };

  const openConfirmationModal = () => {
    if (!fetchedBill) return;
    idempotencyKeyRef.current = `UTL-${fetchedBill.order_id}-${Date.now()}`;
    setConfirmedAmountInput(String(fetchedBill.bill_amount));
    setConfirmError(null);
    setMpinLockedOut(false);
    setConfirmStage("INPUT");
    setErrorBanner(null);
    setConfirmOpen(true);
  };

  const buildPendingVerificationFallback = (bill: UtilityTransactionRecord, message: string): UtilityTransactionRecord => ({
    ...bill,
    bbps_status: "PENDING",
    wallet_debit_status: "UNKNOWN",
    status_message: message,
  });

  const submitConfirmPayment = async (authorizedPin: string): Promise<boolean> => {
    if (!fetchedBill || payLockRef.current) return false;

    const cleanPin = authorizedPin.replace(/\D/g, "").slice(0, requiredMpinLength);
    if (cleanPin.length !== requiredMpinLength) return false;

    if (fetchedBill.is_variable_amount) {
      const amtNum = Number(confirmedAmountInput);
      const minP = Number(fetchedBill.min_permissible_amount || 0);
      const maxP = Number(fetchedBill.max_permissible_amount || 0);
      if (!Number.isFinite(amtNum) || amtNum <= 0 || (maxP > minP && (amtNum < minP || amtNum > maxP))) {
        setConfirmStage("ERROR");
        setConfirmError("Enter a valid payable bill amount within permissible bounds before entering MPIN.");
        return false;
      }
    }

    const totalNeeded = confirmTotalDebit;
    if (effectiveWalletBalance < totalNeeded) {
      setConfirmStage("ERROR");
      setConfirmError("Insufficient wallet balance for this utility payment.");
      return false;
    }

    // Lock synchronously to prevent duplicate API calls during fast typing
    payLockRef.current = true;
    setPaying(true);
    setConfirmError(null);
    setConfirmStage("PROCESSING");
    setErrorBanner(null);

    try {
      const amtNum = fetchedBill.is_variable_amount ? Number(confirmedAmountInput) : undefined;
      const res = await utilityBbpsApi.payBill({
        order_id: fetchedBill.order_id,
        confirmed_amount: amtNum,
        consumer_mobile_no: formValues.consumerMobileNo,
        idempotency_key: idempotencyKeyRef.current,
        mpin: cleanPin,
      });
      setConfirmOpen(false);
      setConfirmStage("INPUT");
      setTxnResult(res.transaction);
      setStatusModalTxn(res.transaction);
      setReportRefreshTick((n) => n + 1);
      syncBalance?.(true);
      return true;
    } catch (err) {
      const e = err as { code?: string; response?: { status?: number } };
      const httpStatus = e?.response?.status;
      const isTimeoutOrUnknown =
        e?.code === "ECONNABORTED" ||
        !e?.response ||
        (typeof httpStatus === "number" && httpStatus >= 500);

      if (isTimeoutOrUnknown) {
        // Never resubmit payment automatically when final outcome is unknown; verify transaction status instead
        setConfirmStage("VERIFYING_TIMEOUT");
        try {
          const statusRes = await utilityBbpsApi.checkStatus(fetchedBill.order_id);
          setConfirmOpen(false);
          setConfirmStage("INPUT");
          setTxnResult(statusRes.transaction);
          setStatusModalTxn(statusRes.transaction);
          setReportRefreshTick((n) => n + 1);
          syncBalance?.(true);
        } catch {
          const pendingFallback = buildPendingVerificationFallback(
            fetchedBill,
            "Pending Verification: Network timeout occurred while awaiting payment confirmation. Do not retry payment; click Verify Status to check settlement."
          );
          setConfirmOpen(false);
          setConfirmStage("INPUT");
          setTxnResult(pendingFallback);
          setStatusModalTxn(pendingFallback);
          setReportRefreshTick((n) => n + 1);
        }
        return true;
      } else {
        const safeErrMsg = extractUtilityError(err, "MPIN authorization or payment validation failed.");
        setConfirmStage("ERROR");
        setConfirmError(safeErrMsg);
        if (httpStatus === 423 || /locked/i.test(safeErrMsg)) {
          setMpinLockedOut(true);
        }
        return false;
      }
    } finally {
      payLockRef.current = false;
      setPaying(false);
    }
  };

  const handleSyncTxnStatus = async (overrideOrderId?: string) => {
    const targetOrderId = overrideOrderId || statusModalTxn?.order_id || txnResult?.order_id;
    if (!targetOrderId) return;
    setSyncingStatus(true);
    setErrorBanner(null);
    try {
      const res = await utilityBbpsApi.checkStatus(targetOrderId);
      setTxnResult((prev) => (prev?.order_id === targetOrderId ? res.transaction : prev));
      setStatusModalTxn((prev) => (prev?.order_id === targetOrderId ? res.transaction : prev));
      setReceiptTxn((prev) => (prev?.order_id === targetOrderId ? res.transaction : prev));
      setReportRefreshTick((n) => n + 1);
      syncBalance?.(true);
    } catch (err) {
      setErrorBanner(extractUtilityError(err, "Failed to verify status with provider."));
    } finally {
      setSyncingStatus(false);
    }
  };

  const isDirectMode =
    !activeBiller?.input_schema?.supports_bill_fetch ||
    (formValues.paymentFlowMode || "").toUpperCase() === "DIRECT_PAY";

  const billExpired = useMemo(() => isBillExpired(fetchedBill?.valid_till), [fetchedBill?.valid_till]);
  const billStatusUpper = (fetchedBill?.bbps_status || "").toUpperCase();
  const billStatusMeta = useMemo(() => {
    if (!fetchedBill) return null;
    if (billExpired) {
      return {
        primaryLabel: "Expired",
        primaryCls: "bg-rose-50 text-rose-800 border border-rose-200",
        secondaryLabel: "Re-fetch Required",
      };
    }
    if (billStatusUpper === "PENDING") {
      return {
        primaryLabel: "Payment Pending",
        primaryCls: "bg-[#FFF4E8] text-[#B85C00] border border-[#FF9933]/40",
        secondaryLabel: "Review Required",
      };
    }
    return {
      primaryLabel: fetchedBill.bill_fetched_from_provider ? "Bill Fetched" : "Quote Ready",
      primaryCls: "bg-emerald-50 text-emerald-800 border border-emerald-200",
      secondaryLabel: "Review Required",
    };
  }, [fetchedBill, billExpired, billStatusUpper]);

  const effectiveWalletBalance = fetchedBill?.available_wallet_balance ?? walletBalance;
  const parsedConfirmedAmt = Number(confirmedAmountInput);
  const confirmBillAmt =
    fetchedBill?.is_variable_amount && !Number.isNaN(parsedConfirmedAmt) && parsedConfirmedAmt > 0
      ? parsedConfirmedAmt
      : fetchedBill?.bill_amount || 0;
  const confirmTotalDebit = fetchedBill
    ? fetchedBill.is_variable_amount
      ? confirmBillAmt + (fetchedBill.late_charges || 0) + (fetchedBill.service_charge || 0) + (fetchedBill.gst_amount || 0)
      : fetchedBill.total_debit
    : 0;
  const confirmEstimatedAfter = Math.max(0, effectiveWalletBalance - confirmTotalDebit);
  const insufficientBalance = Boolean(fetchedBill && effectiveWalletBalance < confirmTotalDebit);

  const safeAdditionalInfo = useMemo(() => {
    if (!fetchedBill?.additional_info) return [];
    return Object.entries(fetchedBill.additional_info).filter(
      ([k, v]) => !SENSITIVE_INFO_KEY_RE.test(k) && v !== null && v !== undefined && String(v).trim() !== ""
    );
  }, [fetchedBill?.additional_info]);

  return (
    <div className="min-h-screen bg-[#FFFFFF] text-[#1E1B1C]">
      <div className="max-w-7xl mx-auto p-4 sm:p-6 space-y-5">
        {/* Enterprise Header */}
        <div className="bg-white rounded-2xl border border-[#E6E1E4] p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 shadow-2xs">
          <div className="flex items-center gap-3.5">
            <div className="w-11 h-11 rounded-xl flex items-center justify-center bg-[#A20A3A]/10 text-[#A20A3A] border border-[#A20A3A]/20 shrink-0">
              <Receipt className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h1 className="ent-page-title !text-[#1E1B1C]">Utility Bill Payments</h1>
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-[#FFF4E8] text-[#B85C00] border border-[#FF9933]/40">
                  BBPS Verified
                </span>
              </div>
              <p className="text-xs text-[#5C5559] mt-0.5">
                Unified BBPS & Utility Desk • {branding.display_name || branding.company_name || "Sathus Technology"}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="px-3.5 py-2 rounded-xl border border-[#E6E1E4] bg-[#FAF8F9] flex items-center gap-2 text-xs">
              <Wallet className="w-4 h-4 text-[#A20A3A]" />
              <span className="text-[#5C5559] font-medium">Available Wallet:</span>
              <strong className="text-[#1E1B1C] tabular-nums font-bold">{inr(walletBalance)}</strong>
            </div>
            <div className="inline-flex rounded-xl border border-[#E6E1E4] bg-[#FAF8F9] p-1 text-xs font-semibold">
              {(
                [
                  { id: "PAY", label: "Pay Utility Bill" },
                  { id: "REPORT", label: "Utility Transaction Report" },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-3.5 py-1.5 rounded-lg transition-colors ${
                    activeTab === tab.id
                      ? "bg-[#A20A3A] text-white shadow-2xs"
                      : "text-[#5C5559] hover:text-[#1E1B1C] hover:bg-white/70"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {!credentialsConfigured && (
          <div className="p-3.5 rounded-xl border border-[#FF9933]/40 bg-[#FFF4E8] text-[#7C3A00] text-xs flex items-center gap-2.5">
            <AlertCircle className="w-4 h-4 text-[#FF9933] shrink-0" />
            <span>
              Provider API credentials are not yet configured for your company. Ask your Company Admin to configure credentials before fetching live bills.
            </span>
          </div>
        )}

        {staleDirectoryNotice && (
          <div className="p-3 rounded-xl border border-[#FF9933]/40 bg-[#FFF4E8] text-[#7C3A00] text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Clock className="w-4 h-4 text-[#FF9933] shrink-0" />
              <span>{staleDirectoryNotice}</span>
            </div>
            <button
              type="button"
              onClick={() => void loadCatalog({ forceRefresh: true })}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white border border-[#FF9933]/40 text-[11px] font-bold text-[#A20A3A] hover:bg-[#FAF8F9] shrink-0"
            >
              <RefreshCw className={`w-3 h-3 ${refreshingDirectory ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        )}

        {errorBanner && (
          <div className="p-3.5 rounded-xl border border-rose-200 bg-rose-50 text-rose-800 text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
              <span>{errorBanner}</span>
            </div>
            <button
              type="button"
              aria-label="Dismiss error"
              onClick={() => setErrorBanner(null)}
              className="text-rose-700 hover:text-rose-950 p-0.5 rounded"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        )}

        {activeTab === "PAY" && (
          <div className="space-y-5">
            {/* Step 1: Compact Utility Category Selection */}
            <div className="bg-white rounded-2xl border border-[#E6E1E4] p-4 sm:p-5 space-y-3 shadow-2xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="w-5 h-5 rounded-full bg-[#A20A3A] text-white text-[11px] font-bold flex items-center justify-center">
                    1
                  </span>
                  <h2 className="text-sm font-bold text-[#1E1B1C]">Select Utility Service Category</h2>
                </div>
                <div className="flex items-center gap-2">
                  {refreshingDirectory && (
                    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#A20A3A] bg-[#FAF8F9] border border-[#E6E1E4] px-2.5 py-0.5 rounded-full">
                      <RefreshCw className="w-3 h-3 animate-spin" />
                      Refreshing directory...
                    </span>
                  )}
                  <span className="text-[11px] font-medium text-[#5C5559] bg-[#FAF8F9] border border-[#E6E1E4] px-2.5 py-0.5 rounded-full">
                    Verified provider categories
                  </span>
                </div>
              </div>

              {loadingCategories ? (
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-7 gap-2.5">
                  {Array.from({ length: 7 }).map((_, idx) => (
                    <div
                      key={idx}
                      className="p-3 rounded-xl border border-[#E6E1E4] bg-[#FAF8F9] animate-pulse space-y-2"
                    >
                      <div className="w-8 h-8 rounded-lg bg-[#E6E1E4]" />
                      <div className="h-3.5 w-3/4 rounded bg-[#E6E1E4]" />
                      <div className="h-2.5 w-full rounded bg-[#E6E1E4]" />
                    </div>
                  ))}
                </div>
              ) : (
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-7 gap-2.5">
                  {categories.map((cat) => {
                    const active = cat.category_code === selectedCategory;
                    return (
                      <button
                        key={cat.category_code}
                        type="button"
                        disabled={!cat.is_enabled}
                        onClick={() => handleSelectCategory(cat.category_code)}
                        className={`relative p-3 rounded-xl border text-left transition-all flex flex-col justify-between min-h-[104px] ${
                          active
                            ? "border-[#A20A3A] bg-[#FAF8F9] ring-2 ring-[#A20A3A]/15 shadow-2xs"
                            : "border-[#E6E1E4] bg-white hover:border-[#A20A3A]/45 hover:bg-[#FAF8F9]"
                        } disabled:opacity-40 disabled:cursor-not-allowed`}
                      >
                        <div className="flex items-start justify-between gap-2 w-full">
                          <div
                            className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 border ${
                              active
                                ? "bg-[#A20A3A] text-white border-[#A20A3A]"
                                : "bg-[#FAF8F9] text-[#A20A3A] border-[#E6E1E4]"
                            }`}
                          >
                            <CategoryIcon iconKey={cat.icon_key} />
                          </div>
                          {active && (
                            <span
                              className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[9px] font-bold bg-[#FFF4E8] text-[#B85C00] border border-[#FF9933]/50"
                            >
                              <span className="w-1.5 h-1.5 rounded-full bg-[#FF9933]" />
                              Active
                            </span>
                          )}
                        </div>
                        <div className="mt-2.5">
                          <p className="text-xs font-bold text-[#1E1B1C] truncate">{cat.category_name}</p>
                          <p className="text-[10px] text-[#5C5559] line-clamp-1 mt-0.5" title={cat.description}>
                            {cat.supports_bill_fetch ? "Bill Fetch + Pay" : "Plans + Direct"}
                          </p>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Steps 2 - 9 Workspace: Left Input + Right Sticky Bill Summary */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
              {/* Left Section: Biller Search, Dropdown & Dynamic API-Driven Customer Fields */}
              <div className="lg:col-span-6 bg-white rounded-2xl border border-[#E6E1E4] p-5 space-y-4 shadow-2xs">
                <div className="flex items-center justify-between gap-2 border-b border-[#E6E1E4] pb-3">
                  <div className="flex items-center gap-2">
                    <span className="w-5 h-5 rounded-full bg-[#A20A3A] text-white text-[11px] font-bold flex items-center justify-center">
                      2
                    </span>
                    <h2 className="text-sm font-bold text-[#1E1B1C]">
                      Select Biller & Customer Details
                    </h2>
                  </div>
                  {activeCategoryObj && (
                    <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-full bg-[#FFF4E8] text-[#B85C00] border border-[#FF9933]/40">
                      {activeCategoryObj.category_name}
                    </span>
                  )}
                </div>

                {/* Search & Biller Select with Official Brand Logos */}
                <div className="space-y-2.5">
                  <label className="ent-label !text-[#1E1B1C] flex items-center justify-between gap-2" htmlFor="biller-search-input">
                    <span>Search &amp; Select Biller / Provider ({categoryBillers.length})</span>
                    {loadingBillers && (
                      <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-[#A20A3A]">
                        <RefreshCw className="w-3 h-3 animate-spin" />
                        Loading billers...
                      </span>
                    )}
                  </label>
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-[#5C5559] absolute left-3 top-3" />
                    <input
                      id="biller-search-input"
                      type="text"
                      placeholder={`Search ${activeCategoryObj?.category_name || "utility"} provider...`}
                      value={billerSearch}
                      onFocus={() => setBillerDropdownOpen(true)}
                      onChange={(e) => {
                        setBillerSearch(e.target.value);
                        setBillerDropdownOpen(true);
                      }}
                      className={`${INPUT_CLS} text-xs !pl-8 !pr-8`}
                    />
                    {billerSearch && (
                      <button
                        type="button"
                        aria-label="Clear biller search"
                        onClick={() => {
                          setBillerSearch("");
                          setBillerDropdownOpen(true);
                        }}
                        className="absolute right-2.5 top-2.5 text-[#5C5559] hover:text-[#1E1B1C]"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>

                  {/* Synchronized Native Select (Accessible / E2E Selectable) */}
                  <select
                    aria-label="Select Utility Biller"
                    tabIndex={-1}
                    value={selectedBillerId}
                    onChange={(e) => handleSelectBiller(e.target.value)}
                    className="sr-only"
                  >
                    <option value="">-- Choose Biller / Operator --</option>
                    {categoryBillers.map((b) => (
                      <option key={b.biller_id} value={b.biller_id}>
                        {b.biller_name} (Code: {b.biller_id})
                      </option>
                    ))}
                  </select>

                  {/* Rich Visual Logo Biller Dropdown & Search Results */}
                  <div className="relative">
                    <button
                      type="button"
                      aria-expanded={billerDropdownOpen}
                      aria-haspopup="listbox"
                      onClick={() => setBillerDropdownOpen((prev) => !prev)}
                      className={`w-full flex items-center justify-between gap-2.5 px-3 py-2 rounded-xl border bg-white text-left transition-colors ${
                        billerDropdownOpen
                          ? "border-[#A20A3A] ring-2 ring-[#A20A3A]/15"
                          : "border-[#E6E1E4] hover:border-[#A20A3A]/50"
                      }`}
                    >
                      {activeBiller ? (
                        <div className="flex items-center gap-2.5 min-w-0">
                          <UtilityBillerLogo
                            billerId={activeBiller.biller_id}
                            billerName={activeBiller.biller_name}
                            size="sm"
                          />
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-[#1E1B1C] truncate">
                              {activeBiller.biller_name}
                            </p>
                            <p className="text-[10px] font-mono text-[#5C5559]">
                              Code: {activeBiller.biller_id}
                            </p>
                          </div>
                        </div>
                      ) : (
                        <span className="text-sm text-[#5C5559]">-- Choose Biller / Operator --</span>
                      )}
                      <span className="text-[11px] font-semibold text-[#A20A3A] shrink-0">
                        {billerDropdownOpen ? "Hide" : "Browse"}
                      </span>
                    </button>

                    {billerDropdownOpen && (
                      <div
                        role="listbox"
                        aria-label="Utility biller search results and dropdown"
                        className="mt-1.5 rounded-xl border border-[#E6E1E4] bg-white shadow-lg overflow-hidden"
                      >
                        <div className="flex items-center justify-between px-3 py-2 bg-[#FAF8F9] border-b border-[#E6E1E4]">
                          <span className="text-[11px] font-bold uppercase tracking-wider text-[#5C5559]">
                            {billerSearch.trim()
                              ? `Search Results (${categoryBillers.length})`
                              : `Available Providers (${categoryBillers.length})`}
                          </span>
                          <button
                            type="button"
                            onClick={() => setBillerDropdownOpen(false)}
                            className="text-[11px] font-semibold text-[#A20A3A] hover:underline"
                          >
                            Close
                          </button>
                        </div>
                        {loadingBillers && categoryBillers.length === 0 ? (
                          <div className="p-4 text-xs text-center text-[#5C5559] flex items-center justify-center gap-2">
                            <RefreshCw className="w-3.5 h-3.5 animate-spin text-[#A20A3A]" />
                            <span>Loading billers...</span>
                          </div>
                        ) : categoryBillers.length === 0 ? (
                          <p className="px-3 py-4 text-xs text-center text-[#5C5559]">
                            No billers match &ldquo;{billerSearch}&rdquo; in {activeCategoryObj?.category_name || "this category"}.
                          </p>
                        ) : (
                          <div className="max-h-64 overflow-y-auto divide-y divide-[#E6E1E4]">
                            {categoryBillers.slice(0, visibleBillerLimit).map((b) => {
                              const isSelected = b.biller_id === selectedBillerId;
                              return (
                                <button
                                  key={b.biller_id}
                                  type="button"
                                  role="option"
                                  aria-selected={isSelected}
                                  onClick={() => handleSelectBiller(b.biller_id)}
                                  className={`w-full flex items-center justify-between gap-2.5 px-3 py-2 text-left transition-colors ${
                                    isSelected
                                      ? "bg-[#FAF8F9] border-l-4 border-l-[#A20A3A]"
                                      : "bg-white hover:bg-[#FAF8F9]"
                                  }`}
                                >
                                  <div className="flex items-center gap-2.5 min-w-0">
                                    <UtilityBillerLogo
                                      billerId={b.biller_id}
                                      billerName={b.biller_name}
                                      size="sm"
                                    />
                                    <div className="min-w-0">
                                      <p className="text-xs font-semibold text-[#1E1B1C] truncate">
                                        {b.biller_name}
                                      </p>
                                      <p className="text-[10px] font-mono text-[#5C5559]">
                                        Code: {b.biller_id}
                                      </p>
                                    </div>
                                  </div>
                                  {isSelected && (
                                    <CheckCircle2 className="w-4 h-4 text-[#A20A3A] shrink-0" />
                                  )}
                                </button>
                              );
                            })}
                            {categoryBillers.length > visibleBillerLimit && (
                              <div className="p-2 text-center bg-[#FAF8F9]">
                                <button
                                  type="button"
                                  onClick={() => setVisibleBillerLimit((v) => v + 60)}
                                  className="text-[11px] font-bold text-[#A20A3A] hover:underline"
                                >
                                  Show more providers ({categoryBillers.length - visibleBillerLimit} remaining)
                                </button>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>

                {/* Dynamic Input Form rendered strictly from API metadata */}
                {activeBiller && (
                  <form onSubmit={handleFetchOrPrepare} className="space-y-3.5 pt-3 border-t border-[#E6E1E4]">
                    {/* Selected Biller Card with Official Logo */}
                    <div className="flex items-center justify-between gap-3 bg-[#FAF8F9] px-3.5 py-2.5 rounded-xl border border-[#E6E1E4]">
                      <div className="flex items-center gap-3 min-w-0">
                        <UtilityBillerLogo
                          billerId={activeBiller.biller_id}
                          billerName={activeBiller.biller_name}
                          size="lg"
                        />
                        <div className="min-w-0">
                          <p className="text-xs font-bold text-[#1E1B1C] truncate">
                            {activeBiller.biller_name}
                          </p>
                          <p className="text-[11px] text-[#5C5559] mt-0.5">
                            Workflow:{" "}
                            <strong className="text-[#1E1B1C]">
                              {isDirectMode ? "Direct Payment / Recharge" : "Bill Fetch & Confirmation"}
                            </strong>
                          </p>
                        </div>
                      </div>
                      {activeBiller.input_schema.supports_plan_fetch && (
                        <button
                          type="button"
                          onClick={handleOpenDthPlans}
                          className="text-xs text-[#A20A3A] font-bold hover:underline shrink-0"
                        >
                          Browse DTH Plans
                        </button>
                      )}
                    </div>

                    {loadingBillerDetail && (
                      <div className="p-3 rounded-xl border border-[#E6E1E4] bg-[#FAF8F9] space-y-2.5 animate-pulse">
                        <div className="flex items-center gap-2 text-xs font-semibold text-[#A20A3A]">
                          <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                          <span>Loading selected biller details...</span>
                        </div>
                        <div className="h-9 rounded-lg bg-[#E6E1E4]" />
                        <div className="h-9 rounded-lg bg-[#E6E1E4]" />
                      </div>
                    )}

                    {!loadingBillerDetail && !activeBiller.input_schema.supports_bill_fetch && (
                      <div className="p-2.5 rounded-lg bg-[#FFF4E8] border border-[#FF9933]/40 text-[11px] text-[#7C3A00] flex items-center gap-2">
                        <Info className="w-4 h-4 text-[#FF9933] shrink-0" />
                        <span>
                          {activeBiller.biller_name} uses documented Direct Recharge / Fixed-Amount workflow (bill fetch is not supported by provider for this category).
                        </span>
                      </div>
                    )}

                    {validationError && (
                      <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2">
                        <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
                        <span>{validationError}</span>
                      </div>
                    )}

                    <div className="space-y-3">
                      {visibleFields.map((field) => {
                        const fieldDesc = getFieldDescription(field);
                        return (
                          <div key={field.name} className="space-y-1">
                            <label className="ent-label !text-[#1E1B1C] !mb-1 flex items-center justify-between" htmlFor={`dyn-${field.name}`}>
                              <span>
                                {field.label}
                                {field.required ? (
                                  <span className="text-[#A20A3A] ml-0.5 font-bold" aria-hidden="true">*</span>
                                ) : (
                                  <span className="text-[11px] font-normal text-[#5C5559] ml-1">(Optional)</span>
                                )}
                              </span>
                            </label>

                            {field.type === "select" ? (
                              <select
                                id={`dyn-${field.name}`}
                                className={`${INPUT_CLS} text-sm`}
                                value={formValues[field.name] ?? field.default ?? ""}
                                onChange={(e) => {
                                  setFormValues((prev) => ({ ...prev, [field.name]: e.target.value }));
                                  setFetchedBill(null);
                                }}
                              >
                                <option value="">{field.placeholder || `Select ${field.label}`}</option>
                                {(field.options || []).map((opt) => (
                                  <option key={`${field.name}-${opt.value}-${opt.label}`} value={opt.value}>
                                    {opt.label}
                                  </option>
                                ))}
                              </select>
                            ) : (
                              <input
                                id={`dyn-${field.name}`}
                                className={`${INPUT_CLS} text-sm`}
                                type={
                                  field.type === "date"
                                    ? "date"
                                    : field.type === "email"
                                    ? "email"
                                    : field.type === "numeric"
                                    ? "number"
                                    : "text"
                                }
                                step={field.type === "numeric" ? "0.01" : undefined}
                                placeholder={field.placeholder || ""}
                                value={formValues[field.name] ?? ""}
                                onChange={(e) => {
                                  const v =
                                    field.type === "uppercase_text"
                                      ? e.target.value.toUpperCase()
                                      : e.target.value;
                                  setFormValues((prev) => ({ ...prev, [field.name]: v }));
                                  setFetchedBill(null);
                                }}
                              />
                            )}
                            {fieldDesc && (
                              <p className="text-[11px] text-[#5C5559]">{fieldDesc}</p>
                            )}
                          </div>
                        );
                      })}
                    </div>

                    <button
                      type="submit"
                      disabled={fetchingBill}
                      className="w-full py-2.5 px-4 rounded-xl bg-[#A20A3A] hover:bg-[#880830] text-white text-sm font-bold flex items-center justify-center gap-2 transition-colors disabled:opacity-60 disabled:cursor-not-allowed shadow-2xs"
                    >
                      {fetchingBill ? (
                        <>
                          <RefreshCw className="w-4 h-4 animate-spin" />
                          {isDirectMode ? "Preparing Quote..." : "Fetching Bill Details..."}
                        </>
                      ) : (
                        <span>{isDirectMode ? "Review & Proceed" : "Fetch Bill"}</span>
                      )}
                    </button>
                  </form>
                )}
              </div>

              {/* Right Section: Sticky Bill Summary, Loading Skeleton & Result */}
              <div className="lg:col-span-6 lg:sticky lg:top-20 space-y-4">
                {fetchingBill && !txnResult && (
                  <div className="bg-white rounded-2xl border border-[#E6E1E4] p-5 space-y-4 animate-pulse shadow-2xs">
                    <div className="flex items-center justify-between border-b border-[#E6E1E4] pb-3">
                      <div className="space-y-1.5">
                        <div className="h-3 w-28 rounded bg-[#FAF8F9]" />
                        <div className="h-5 w-52 rounded bg-[#E6E1E4]" />
                      </div>
                      <div className="h-6 w-24 rounded-full bg-[#FFF4E8]" />
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      {Array.from({ length: 6 }).map((_, idx) => (
                        <div key={idx} className="space-y-1">
                          <div className="h-2.5 w-20 rounded bg-[#FAF8F9]" />
                          <div className="h-4 w-32 rounded bg-[#E6E1E4]" />
                        </div>
                      ))}
                    </div>
                    <div className="h-20 rounded-xl bg-[#FAF8F9] border border-[#E6E1E4]" />
                    <div className="h-10 rounded-xl bg-[#E6E1E4]" />
                  </div>
                )}

                {!fetchingBill && !fetchedBill && !txnResult && (
                  <div className="bg-white rounded-2xl border border-[#E6E1E4] p-6 text-center space-y-3 shadow-2xs">
                    <div className="w-12 h-12 rounded-2xl bg-[#FAF8F9] border border-[#E6E1E4] flex items-center justify-center mx-auto text-[#A20A3A]">
                      <Receipt className="w-6 h-6" />
                    </div>
                    <div className="space-y-1">
                      <p className="text-sm font-bold text-[#1E1B1C]">Bill Summary & Payment Review</p>
                      <p className="text-xs text-[#5C5559] max-w-md mx-auto leading-relaxed">
                        Select a utility category and biller, fill in customer details, and click{" "}
                        <strong className="text-[#1E1B1C]">Fetch Bill</strong> to inspect charges and wallet impact. Your wallet is never debited on bill fetch.
                      </p>
                    </div>
                    <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[#FAF8F9] border border-[#E6E1E4] text-xs text-[#5C5559]">
                      <Wallet className="w-3.5 h-3.5 text-[#A20A3A]" />
                      <span>Wallet Ready:</span>
                      <strong className="text-[#1E1B1C] tabular-nums">{inr(walletBalance)}</strong>
                    </div>
                  </div>
                )}

                {/* Step 6: Fetched Bill Details */}
                {!fetchingBill && fetchedBill && !txnResult && (
                  <div className="bg-white rounded-2xl border border-[#A20A3A]/30 shadow-2xs overflow-hidden">
                    <div className="bg-[#FAF8F9] px-5 py-3.5 border-b border-[#E6E1E4] flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-3 min-w-0">
                        <UtilityBillerLogo
                          billerId={fetchedBill.biller_id}
                          billerName={fetchedBill.biller_name}
                          size="lg"
                        />
                        <div className="min-w-0">
                          <span className="text-[11px] font-bold uppercase tracking-wider text-[#A20A3A]">
                            {fetchedBill.bill_fetched_from_provider ? "Live Bill Summary" : "Direct Payment Summary"}
                          </span>
                          <h3 className="text-base font-bold text-[#1E1B1C] truncate">{fetchedBill.biller_name}</h3>
                        </div>
                      </div>
                      {billStatusMeta && (
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${billStatusMeta.primaryCls}`}>
                            {billStatusMeta.primaryLabel}
                          </span>
                          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-[#FFF4E8] text-[#B85C00] border border-[#FF9933]/40">
                            {billStatusMeta.secondaryLabel}
                          </span>
                        </div>
                      )}
                    </div>

                    <div className="p-5 space-y-4">
                      {/* Group 1: Customer & Bill Reference */}
                      <div className="space-y-2">
                        <p className="text-[11px] font-bold uppercase tracking-wider text-[#5C5559]">
                          Customer & Bill Reference
                        </p>
                        <div className="grid grid-cols-2 gap-3 text-xs bg-[#FAF8F9] p-3.5 rounded-xl border border-[#E6E1E4]">
                          <div>
                            <span className="text-[#5C5559] block">Customer Name</span>
                            <strong className="text-[#1E1B1C]">{fetchedBill.customer_name || "-"}</strong>
                          </div>
                          <div>
                            <span className="text-[#5C5559] block">Customer Reference</span>
                            <strong className="font-mono text-[#1E1B1C]">{fetchedBill.masked_identifier}</strong>
                          </div>
                          <div>
                            <span className="text-[#5C5559] block">Bill Reference</span>
                            <strong className="font-mono text-[#1E1B1C]">
                              {fetchedBill.bill_number || fetchedBill.fetch_ref_id || fetchedBill.order_id}
                            </strong>
                          </div>
                          <div>
                            <span className="text-[#5C5559] block">Bill Date</span>
                            <strong className="text-[#1E1B1C]">{fetchedBill.bill_date || "-"}</strong>
                          </div>
                          <div>
                            <span className="text-[#5C5559] block">Due Date</span>
                            <strong className="text-[#1E1B1C]">{fetchedBill.due_date || "-"}</strong>
                          </div>
                          {safeAdditionalInfo.map(([k, v]) => (
                            <div key={k}>
                              <span className="text-[#5C5559] block">{k}</span>
                              <strong className="text-[#1E1B1C]">{String(v)}</strong>
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Group 2: Charges Breakdown */}
                      <div className="space-y-2">
                        <p className="text-[11px] font-bold uppercase tracking-wider text-[#5C5559]">
                          Charges Breakdown
                        </p>
                        <div className="rounded-xl border border-[#E6E1E4] divide-y divide-[#E6E1E4] text-xs">
                          <div className="flex justify-between px-3.5 py-2">
                            <span className="text-[#5C5559]">Bill Amount</span>
                            <strong className="text-[#1E1B1C] tabular-nums">{inr(fetchedBill.bill_amount)}</strong>
                          </div>
                          {fetchedBill.late_charges > 0 && (
                            <div className="flex justify-between px-3.5 py-2">
                              <span className="text-[#5C5559]">Late Payment Charges</span>
                              <strong className="text-[#1E1B1C] tabular-nums">{inr(fetchedBill.late_charges)}</strong>
                            </div>
                          )}
                          <div className="flex justify-between px-3.5 py-2">
                            <span className="text-[#5C5559]">Convenience Fee</span>
                            <strong className="text-[#1E1B1C] tabular-nums">{inr(fetchedBill.service_charge)}</strong>
                          </div>
                          <div className="flex justify-between px-3.5 py-2">
                            <span className="text-[#5C5559]">Applicable GST</span>
                            <strong className="text-[#1E1B1C] tabular-nums">{inr(fetchedBill.gst_amount)}</strong>
                          </div>
                        </div>
                      </div>

                      {/* Group 3: Prominent Payable & Wallet Impact */}
                      <div className="rounded-xl bg-[#FAF8F9] border border-[#A20A3A]/25 border-l-4 border-l-[#A20A3A] p-4 space-y-2.5">
                        <div className="flex items-baseline justify-between gap-2">
                          <span className="text-xs font-bold uppercase tracking-wide text-[#5C5559]">
                            Total Wallet Debit
                          </span>
                          <span className="text-xl font-extrabold text-[#A20A3A] tabular-nums">
                            {inr(fetchedBill.total_debit)}
                          </span>
                        </div>
                        <div className="grid grid-cols-2 gap-3 pt-2 border-t border-[#E6E1E4] text-xs">
                          <div>
                            <span className="text-[#5C5559] block">Wallet Balance</span>
                            <strong className="text-[#1E1B1C] tabular-nums">
                              {inr(fetchedBill.available_wallet_balance ?? walletBalance)}
                            </strong>
                          </div>
                          <div className="text-right">
                            <span className="text-[#5C5559] block">Est. Balance After Payment</span>
                            <strong
                              className={`tabular-nums ${
                                insufficientBalance ? "text-rose-700" : "text-[#1E1B1C]"
                              }`}
                            >
                              {inr(fetchedBill.balance_after_debit)}
                            </strong>
                          </div>
                        </div>
                      </div>

                      {billExpired && (
                        <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800">
                          This bill quote has expired. Please re-fetch the bill before confirming payment.
                        </div>
                      )}

                      {insufficientBalance && (
                        <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800">
                          Insufficient wallet balance to cover this payment. Please top up your wallet first.
                        </div>
                      )}

                      <div className="flex items-center gap-2.5 pt-1">
                        <button
                          type="button"
                          disabled={billExpired || insufficientBalance}
                          onClick={openConfirmationModal}
                          className="flex-1 py-2.5 px-4 rounded-xl bg-[#A20A3A] hover:bg-[#880830] text-white text-sm font-bold transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          Proceed to Confirm & Pay
                        </button>
                        <button
                          type="button"
                          onClick={resetWorkflowState}
                          className="px-4 py-2.5 rounded-xl bg-white border border-[#D7D0D4] text-sm font-semibold text-[#1E1B1C] hover:bg-[#FAF8F9] transition-colors"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  </div>
                )}

                {/* Step 9: Live Transaction Result */}
                {txnResult && (
                  <div className="bg-white rounded-2xl border border-[#E6E1E4] p-5 space-y-4 shadow-2xs">
                    <div className="flex items-start justify-between border-b border-[#E6E1E4] pb-3.5">
                      <div className="flex items-center gap-2.5">
                        {txnResult.bbps_status === "SUCCESS" ? (
                          <CheckCircle2 className="w-7 h-7 text-emerald-600 shrink-0" />
                        ) : txnResult.bbps_status === "PENDING" ? (
                          <Clock className="w-7 h-7 text-[#FF9933] shrink-0" />
                        ) : (
                          <AlertCircle className="w-7 h-7 text-rose-600 shrink-0" />
                        )}
                        <div>
                          <h3 className="text-base font-bold text-[#1E1B1C]">
                            {txnResult.bbps_status === "SUCCESS"
                              ? "Utility Payment Successful"
                              : txnResult.bbps_status === "PENDING"
                              ? "Pending Verification — Operator Confirmation Awaited"
                              : txnResult.reversal_status === "REVERSED"
                              ? "Payment Failed — Wallet Reversed"
                              : "Payment Failed"}
                          </h3>
                          <p className="text-xs font-mono text-[#5C5559]">Order: {txnResult.order_id}</p>
                        </div>
                      </div>
                      <span className="text-lg font-extrabold text-[#A20A3A] tabular-nums">
                        {inr(txnResult.total_debit)}
                      </span>
                    </div>

                    {txnResult.status_message && (
                      <p className="text-xs text-[#1E1B1C] bg-[#FAF8F9] p-2.5 rounded-lg border border-[#E6E1E4]">
                        {txnResult.status_message}
                      </p>
                    )}

                    {txnResult.reversal_status === "REVERSED" && txnResult.reversal_txn_id && (
                      <div className="p-3 rounded-xl bg-[#FFF4E8] border border-[#FF9933]/40 text-xs text-[#7C3A00]">
                        Exact Wallet Reversal Credited: <strong className="font-mono">{txnResult.reversal_txn_id}</strong> ({inr(txnResult.reversal_amount)})
                      </div>
                    )}

                    <div className="grid grid-cols-2 gap-2.5 text-xs bg-[#FAF8F9] p-3.5 rounded-xl border border-[#E6E1E4]">
                      <div className="col-span-2 flex items-center gap-2.5 pb-2 border-b border-[#E6E1E4]">
                        <UtilityBillerLogo
                          billerId={txnResult.biller_id}
                          billerName={txnResult.biller_name}
                          size="sm"
                        />
                        <div className="min-w-0">
                          <span className="text-[#5C5559] block">Biller</span>
                          <strong className="text-[#1E1B1C] truncate block">{txnResult.biller_name}</strong>
                        </div>
                      </div>
                      <div><span className="text-[#5C5559] block">Consumer Ref</span> <strong className="font-mono text-[#1E1B1C]">{txnResult.masked_identifier}</strong></div>
                      <div><span className="text-[#5C5559] block">Operator Ref</span> <strong className="font-mono text-[#1E1B1C]">{txnResult.bbps_operator_id || "-"}</strong></div>
                      <div><span className="text-[#5C5559] block">Wallet Debit</span> <strong className="text-[#1E1B1C]">{txnResult.wallet_debit_status}</strong></div>
                    </div>

                    <div className="flex flex-wrap gap-2 pt-1">
                      {txnResult.bbps_status === "PENDING" ? (
                        <button
                          type="button"
                          disabled={syncingStatus}
                          onClick={() => void handleSyncTxnStatus(txnResult.order_id)}
                          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#FF9933] text-[#1E1B1C] text-xs font-bold hover:bg-[#E68523] disabled:opacity-50"
                        >
                          <RefreshCw className={`w-3.5 h-3.5 ${syncingStatus ? "animate-spin" : ""}`} />
                          Check Final Status
                        </button>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setReceiptTxn(txnResult)}
                          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#A20A3A] text-white text-xs font-bold hover:bg-[#880830]"
                        >
                          <Printer className="w-3.5 h-3.5" /> View Receipt
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={resetWorkflowState}
                        className="px-4 py-2 rounded-xl bg-white border border-[#D7D0D4] text-xs font-semibold text-[#1E1B1C] hover:bg-[#FAF8F9]"
                      >
                        New Utility Payment
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {activeTab === "REPORT" && (
          <UtilityReportView
            categories={categories}
            billers={billers}
            refreshTrigger={reportRefreshTick}
            onWalletUpdated={() => {
              syncBalance?.();
              loadCatalog();
            }}
            onPrintReceipt={(txn) => setReceiptTxn(txn)}
          />
        )}

        {/* Shared Recharge Confirmation & Auto-MPIN Authorization Modal */}
        {confirmOpen && fetchedBill && (
          <ConfirmRechargeModal
            serviceMode="UTILITY"
            mobileNumber={fetchedBill.masked_identifier}
            operatorCode={fetchedBill.biller_id}
            operatorName={fetchedBill.biller_name}
            customOperatorLogo={
              <UtilityBillerLogo
                billerId={fetchedBill.biller_id}
                billerName={fetchedBill.biller_name}
                size="sm"
              />
            }
            modalTitle="Confirm Utility Payment"
            processingText={
              confirmStage === "VERIFYING_TIMEOUT"
                ? "Timeout detected — Verifying Transaction Status..."
                : "Verifying MPIN & Processing Payment..."
            }
            utilityDetails={{
              categoryName: fetchedBill.category_name,
              customerReference: fetchedBill.masked_identifier,
              customerName: fetchedBill.customer_name,
              billReference: fetchedBill.bill_number || fetchedBill.order_id,
              billDate: fetchedBill.bill_date,
              dueDate: fetchedBill.due_date,
              convenienceFee: fetchedBill.service_charge,
              gstAmount: fetchedBill.gst_amount,
              lateCharges: fetchedBill.late_charges,
              isVariableAmount: fetchedBill.is_variable_amount,
              minAmount: fetchedBill.min_permissible_amount,
              maxAmount: fetchedBill.max_permissible_amount,
              editableAmount: confirmedAmountInput,
              onEditableAmountChange: setConfirmedAmountInput,
              billExpired,
            }}
            principalAmount={confirmBillAmt}
            walletDebitTotal={confirmTotalDebit}
            walletBalance={effectiveWalletBalance}
            pinLength={requiredMpinLength === 6 ? 6 : 4}
            mpinLocked={mpinLockedOut}
            submitting={paying}
            errorMessage={
              confirmError ||
              (insufficientBalance
                ? "Insufficient wallet balance. Top up wallet before authorizing payment."
                : null)
            }
            companyLogoUrl={branding?.logo_url}
            companyName={branding?.display_name || branding?.company_name}
            onClearError={() => {
              if (confirmError) setConfirmError(null);
              if (confirmStage === "ERROR") setConfirmStage("INPUT");
            }}
            onClose={() => {
              if (!paying && !payLockRef.current) {
                setConfirmError(null);
                setConfirmOpen(false);
              }
            }}
            onAutoSubmit={submitConfirmPayment}
          />
        )}

        {/* Shared Recharge Result / Status Modal (Success / Pending / Timeout / Failure & Reversal) */}
        {statusModalTxn && (
          <RechargeStatusModal
            mode="UTILITY"
            utilityTransaction={statusModalTxn}
            billerLogo={
              <UtilityBillerLogo
                billerId={statusModalTxn.biller_id}
                billerName={statusModalTxn.biller_name}
                size="sm"
              />
            }
            companyLogoUrl={branding?.logo_url}
            companyName={branding?.display_name || branding?.company_name}
            checkingStatus={syncingStatus}
            onCheckStatus={() => void handleSyncTxnStatus(statusModalTxn.order_id)}
            onViewReceipt={
              statusModalTxn.bbps_status !== "PENDING" && statusModalTxn.bbps_status !== "INITIATED"
                ? () => {
                    const target = statusModalTxn;
                    setStatusModalTxn(null);
                    setReceiptTxn(target);
                  }
                : undefined
            }
            onClose={() => setStatusModalTxn(null)}
          />
        )}

        {/* DTH Plans Browse Modal */}
        {plansOpen && (
          <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl border border-[#E6E1E4] max-w-2xl w-full max-h-[80vh] flex flex-col shadow-xl overflow-hidden">
              <div className="p-4 bg-[#FAF8F9] border-b border-[#E6E1E4] flex items-center justify-between">
                <h3 className="text-sm font-bold text-[#1E1B1C]">Select DTH Recharge Plan</h3>
                <button type="button" onClick={() => setPlansOpen(false)} className="p-1 rounded text-[#5C5559] hover:bg-white">
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="p-3 border-b border-[#E6E1E4]">
                <input
                  type="text"
                  placeholder="Search plan by amount or description..."
                  value={planSearch}
                  onChange={(e) => setPlanSearch(e.target.value)}
                  className={`${INPUT_CLS} text-xs`}
                />
              </div>
              <div className="overflow-y-auto p-4 space-y-2 flex-1">
                {loadingPlans ? (
                  <p className="text-xs text-[#5C5559] text-center py-6">Fetching DTH plans...</p>
                ) : (
                  dthPlans
                    .filter(
                      (p) =>
                        !planSearch.trim() ||
                        p.description.toLowerCase().includes(planSearch.toLowerCase()) ||
                        String(p.amount).includes(planSearch.trim())
                    )
                    .map((p, idx) => (
                      <button
                        key={`${p.category}-${p.amount}-${idx}`}
                        type="button"
                        onClick={() => {
                          setFormValues((prev) => ({ ...prev, directAmount: String(p.amount) }));
                          setPlansOpen(false);
                        }}
                        className="w-full text-left p-3 rounded-xl border border-[#E6E1E4] hover:border-[#A20A3A] hover:bg-[#FAF8F9] flex items-center justify-between gap-3 transition-colors"
                      >
                        <div>
                          <span className="text-[11px] font-bold text-[#A20A3A]">{p.category} {p.validity ? `• ${p.validity}` : ""}</span>
                          <p className="text-xs text-[#5C5559] mt-0.5">{p.description}</p>
                        </div>
                        <span className="text-sm font-extrabold text-[#A20A3A] shrink-0 tabular-nums">{inr(p.amount)}</span>
                      </button>
                    ))
                )}
              </div>
            </div>
          </div>
        )}

        {/* Shared Official Receipt Modal (Print / PDF Download / Share) */}
        <MobileRechargeReceiptModal
          open={Boolean(receiptTxn)}
          utilityTransaction={receiptTxn}
          onClose={() => setReceiptTxn(null)}
          onSyncPending={(oid) => void handleSyncTxnStatus(oid)}
          syncingPending={syncingStatus}
        />
      </div>
    </div>
  );
}
