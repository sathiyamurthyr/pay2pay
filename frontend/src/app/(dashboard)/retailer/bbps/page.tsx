"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { useRetailerStore } from "@/stores/use-retailer-store";
import { UtilityReportView } from "@/components/retailer/UtilityReportView";
import {
  extractUtilityError,
  utilityBbpsApi,
  type DynamicInputField,
  type UtilityBiller,
  type UtilityCategory,
  type UtilityDthPlan,
  type UtilityMpinConfig,
  type UtilityTransactionRecord,
  type UnsupportedCategoryInfo,
} from "@/services/utility-bbps-api";
import {
  AlertCircle,
  Car,
  CheckCircle2,
  Clock,
  Flame,
  Info,
  Lock,
  Printer,
  Receipt,
  RefreshCw,
  Search,
  Shield,
  ShieldCheck,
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

export default function UtilityBillPaymentsPage() {
  const branding = useCompanyBranding();
  const { setWalletBalance, syncBalance } = useRetailerStore();

  const [activeTab, setActiveTab] = useState<"PAY" | "REPORT" | "COVERAGE">("PAY");
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [categories, setCategories] = useState<UtilityCategory[]>([]);
  const [billers, setBillers] = useState<UtilityBiller[]>([]);
  const [unsupportedCategories, setUnsupportedCategories] = useState<UnsupportedCategoryInfo[]>([]);
  const [walletBalance, setLocalWalletBalance] = useState<number>(0);
  const [mpinConfig, setMpinConfig] = useState<UtilityMpinConfig | null>(null);
  const [credentialsConfigured, setCredentialsConfigured] = useState<boolean>(true);

  // Step 1 & 2: Category + Searchable Biller
  const [selectedCategory, setSelectedCategory] = useState<string>("");
  const [billerSearch, setBillerSearch] = useState<string>("");
  const [selectedBillerId, setSelectedBillerId] = useState<string>("");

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

  // Step 7 & 8: Mandatory Confirmation & Payment
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmedAmountInput, setConfirmedAmountInput] = useState<string>("");
  const [mpinInput, setMpinInput] = useState("");
  const [paying, setPaying] = useState(false);
  const payLockRef = useRef(false);
  const idempotencyKeyRef = useRef<string>("");

  // Step 9: Result & Receipt
  const [txnResult, setTxnResult] = useState<UtilityTransactionRecord | null>(null);
  const [receiptTxn, setReceiptTxn] = useState<UtilityTransactionRecord | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [syncingStatus, setSyncingStatus] = useState(false);
  const [reportRefreshTick, setReportRefreshTick] = useState(0);

  const loadCatalog = useCallback(async () => {
    setLoadingCatalog(true);
    try {
      const cat = await utilityBbpsApi.getCatalog();
      setCategories(cat.categories || []);
      setBillers(cat.billers || []);
      setUnsupportedCategories(cat.unsupported_categories || []);
      setLocalWalletBalance(cat.wallet_balance || 0);
      setMpinConfig(cat.mpin_config || null);
      setCredentialsConfigured(cat.credentials_configured);
      setWalletBalance(cat.wallet_balance || 0);

      const firstCat = (cat.categories || []).find((c) => c.is_enabled);
      if (firstCat) {
        setSelectedCategory((prev) => prev || firstCat.category_code);
      }
    } catch (err) {
      setErrorBanner(extractUtilityError(err, "Unable to load utility services catalog."));
    } finally {
      setLoadingCatalog(false);
    }
  }, [setWalletBalance]);

  useEffect(() => {
    loadCatalog();
  }, [loadCatalog]);

  const activeCategoryObj = useMemo(
    () => categories.find((c) => c.category_code === selectedCategory) || null,
    [categories, selectedCategory]
  );

  const categoryBillers = useMemo(() => {
    const q = billerSearch.trim().toLowerCase();
    return billers.filter(
      (b) =>
        b.category_code === selectedCategory &&
        (!q || b.biller_name.toLowerCase().includes(q) || b.biller_id.toLowerCase().includes(q))
    );
  }, [billers, billerSearch, selectedCategory]);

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
    setMpinInput("");
    setTxnResult(null);
    setDthPlans([]);
  }, []);

  const handleSelectCategory = (catCode: string) => {
    setSelectedCategory(catCode);
    setBillerSearch("");
    setSelectedBillerId("");
    resetWorkflowState();
  };

  const handleSelectBiller = (bId: string) => {
    setSelectedBillerId(bId);
    resetWorkflowState();
    const target = billers.find((b) => b.category_code === selectedCategory && b.biller_id === bId);
    if (target?.input_schema?.fields) {
      const defaults: Record<string, string> = {};
      for (const f of target.input_schema.fields) {
        if (f.default) defaults[f.name] = f.default;
      }
      setFormValues(defaults);
    }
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
    if (!validateDynamicForm() || !activeBiller) return;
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
        setLocalWalletBalance(res.bill.available_wallet_balance);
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
    setMpinInput("");
    setErrorBanner(null);
    setConfirmOpen(true);
  };

  const handleConfirmAndPay = async () => {
    if (!fetchedBill || payLockRef.current || paying) return;
    if (mpinConfig?.mpin_enabled && !mpinInput.trim()) {
      setErrorBanner(`Please enter your ${mpinConfig.mpin_length}-digit Retailer MPIN to authorize.`);
      return;
    }

    payLockRef.current = true;
    setPaying(true);
    setErrorBanner(null);

    try {
      const amtNum = fetchedBill.is_variable_amount ? Number(confirmedAmountInput) : undefined;
      const res = await utilityBbpsApi.payBill({
        order_id: fetchedBill.order_id,
        confirmed_amount: amtNum,
        consumer_mobile_no: formValues.consumerMobileNo,
        idempotency_key: idempotencyKeyRef.current,
        mpin: mpinInput.trim() || undefined,
      });
      setConfirmOpen(false);
      setTxnResult(res.transaction);
      setReportRefreshTick((n) => n + 1);
      syncBalance?.();
      loadCatalog();
    } catch (err) {
      setErrorBanner(extractUtilityError(err, "Utility bill payment could not be completed."));
    } finally {
      payLockRef.current = false;
      setPaying(false);
    }
  };

  const handleSyncTxnStatus = async () => {
    if (!txnResult) return;
    setSyncingStatus(true);
    setErrorBanner(null);
    try {
      const res = await utilityBbpsApi.checkStatus(txnResult.order_id);
      setTxnResult(res.transaction);
      setReportRefreshTick((n) => n + 1);
      syncBalance?.();
      loadCatalog();
    } catch (err) {
      setErrorBanner(extractUtilityError(err, "Failed to verify status with provider."));
    } finally {
      setSyncingStatus(false);
    }
  };

  const isDirectMode =
    !activeBiller?.input_schema?.supports_bill_fetch ||
    (formValues.paymentFlowMode || "").toUpperCase() === "DIRECT_PAY";

  return (
    <div className="max-w-7xl mx-auto p-4 sm:p-6 space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="flex items-center gap-3">
          <div
            className="w-11 h-11 rounded-2xl flex items-center justify-center shadow-xs"
            style={{
              backgroundColor: branding.primary_colour ? `${branding.primary_colour}18` : "#EFF6FF",
              color: branding.primary_colour || "#2563EB",
            }}
          >
            <Receipt className="w-5 h-5" />
          </div>
          <div>
            <h1 className="ent-page-title">Utility Bill Payments</h1>
            <p className="ent-caption mt-0.5">
              Unified BBPS & Utility Desk • {branding.display_name || branding.company_name}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="px-3.5 py-2 rounded-xl border border-slate-200 bg-white flex items-center gap-2 text-xs">
            <Wallet className="w-4 h-4 text-blue-600" />
            <span className="text-slate-500">Wallet:</span>
            <strong className="text-slate-900 tabular-nums">{inr(walletBalance)}</strong>
          </div>
          <div className="inline-flex rounded-xl border border-slate-200 bg-slate-100 p-1 text-xs font-semibold">
            {(
              [
                { id: "PAY", label: "Pay Utility Bill" },
                { id: "REPORT", label: "Utility Transaction Report" },
                { id: "COVERAGE", label: "Service Coverage" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`px-3 py-1.5 rounded-lg transition-colors ${
                  activeTab === tab.id
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {!credentialsConfigured && (
        <div className="p-3.5 rounded-xl border border-amber-200 bg-amber-50 text-amber-900 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>
            EarthlyPath API credentials (`AuthorisedKey` & `tokenKey`) are not yet configured for your company. Ask your Company Admin to configure provider credentials before fetching live bills.
          </span>
        </div>
      )}

      {errorBanner && (
        <div className="p-3.5 rounded-xl border border-rose-200 bg-rose-50 text-rose-800 text-xs flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorBanner}</span>
          </div>
          <button type="button" onClick={() => setErrorBanner(null)} className="text-rose-700 hover:text-rose-950">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {activeTab === "PAY" && (
        <div className="space-y-6">
          {/* Step 1: Select Service Category */}
          <div className="ent-card p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-900">1. Select Utility Service Category</h2>
              <span className="text-[11px] text-slate-500">
                Only verified & provider-supported categories are active
              </span>
            </div>

            {loadingCatalog ? (
              <div className="text-xs text-slate-500 py-4">Loading dynamic utility categories & billers...</div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
                {categories.map((cat) => {
                  const active = cat.category_code === selectedCategory;
                  return (
                    <button
                      key={cat.category_code}
                      type="button"
                      disabled={!cat.is_enabled}
                      onClick={() => handleSelectCategory(cat.category_code)}
                      className={`p-3 rounded-xl border text-left transition-all ${
                        active
                          ? "border-blue-600 bg-blue-50/70 ring-2 ring-blue-500/20"
                          : "border-slate-200 bg-white hover:border-slate-300"
                      } disabled:opacity-40`}
                    >
                      <div className={`w-8 h-8 rounded-lg flex items-center justify-center mb-2 ${
                        active ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-700"
                      }`}>
                        <CategoryIcon iconKey={cat.icon_key} />
                      </div>
                      <p className="text-xs font-bold text-slate-900 truncate">{cat.category_name}</p>
                      <p className="text-[10px] text-slate-500 truncate mt-0.5">
                        {cat.supports_bill_fetch ? "Bill Fetch + Pay" : "Plans + Direct"}
                      </p>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Steps 2 - 9 Workspace */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Left: Biller Selection + Dynamic Parameters */}
            <div className="lg:col-span-6 ent-card p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-slate-900">
                  2. Select Biller & Customer Details
                </h2>
                {activeCategoryObj && (
                  <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                    {activeCategoryObj.category_name}
                  </span>
                )}
              </div>

              {/* Search & Biller Select */}
              <div className="space-y-2">
                <label className="ent-label">Search & Select Biller / Provider ({categoryBillers.length})</label>
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-3" />
                  <input
                    type="text"
                    placeholder={`Search ${activeCategoryObj?.category_name || "utility"} provider...`}
                    value={billerSearch}
                    onChange={(e) => setBillerSearch(e.target.value)}
                    className="ent-input text-xs pl-8"
                  />
                </div>
                <select
                  aria-label="Select Utility Biller"
                  value={selectedBillerId}
                  onChange={(e) => handleSelectBiller(e.target.value)}
                  className="ent-input text-sm"
                >
                  <option value="">-- Choose Biller / Operator --</option>
                  {categoryBillers.map((b) => (
                    <option key={b.biller_id} value={b.biller_id}>
                      {b.biller_name} (Code: {b.biller_id})
                    </option>
                  ))}
                </select>
              </div>

              {/* Dynamic Input Form rendered from API metadata */}
              {activeBiller && (
                <form onSubmit={handleFetchOrPrepare} className="space-y-3.5 pt-2 border-t border-slate-100">
                  <div className="flex items-center justify-between text-xs bg-slate-50 px-3 py-2 rounded-lg border border-slate-200">
                    <span className="text-slate-600">
                      Flow:{" "}
                      <strong className="text-slate-900">
                        {isDirectMode ? "Direct Payment / Recharge" : "Bill Fetch & Confirmation"}
                      </strong>
                    </span>
                    {activeBiller.input_schema.supports_plan_fetch && (
                      <button
                        type="button"
                        onClick={handleOpenDthPlans}
                        className="text-blue-600 font-semibold hover:underline"
                      >
                        Browse DTH Plans
                      </button>
                    )}
                  </div>

                  {!activeBiller.input_schema.supports_bill_fetch && (
                    <div className="p-2.5 rounded-lg bg-blue-50 border border-blue-200 text-[11px] text-blue-800 flex items-center gap-2">
                      <Info className="w-4 h-4 shrink-0" />
                      <span>
                        {activeBiller.biller_name} uses documented Direct Recharge / Fixed-Amount workflow (bill fetch is not supported by provider for this category).
                      </span>
                    </div>
                  )}

                  {validationError && (
                    <div className="p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">
                      {validationError}
                    </div>
                  )}

                  {visibleFields.map((field) => (
                    <div key={field.name} className="space-y-1">
                      <label className="ent-label flex items-center justify-between" htmlFor={`dyn-${field.name}`}>
                        <span>
                          {field.label}
                          {field.required ? <span className="text-rose-500 ml-0.5">*</span> : " (Optional)"}
                        </span>
                      </label>

                      {field.type === "select" ? (
                        <select
                          id={`dyn-${field.name}`}
                          className="ent-input text-sm"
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
                          className="ent-input text-sm"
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
                    </div>
                  ))}

                  <button
                    type="submit"
                    disabled={fetchingBill}
                    className="w-full py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold flex items-center justify-center gap-2 disabled:opacity-60"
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

            {/* Right: Bill Details Panel OR Result / Receipt */}
            <div className="lg:col-span-6 space-y-4">
              {!fetchedBill && !txnResult && (
                <div className="ent-card p-6 text-center text-slate-500 space-y-2">
                  <Receipt className="w-9 h-9 mx-auto text-slate-300" />
                  <p className="text-sm font-semibold text-slate-700">Bill Details & Confirmation Panel</p>
                  <p className="text-xs">
                    Select a utility service category and biller, enter customer parameters, and fetch the bill to view live charges and confirmation details. Your wallet is never debited on fetch.
                  </p>
                </div>
              )}

              {/* Step 6: Fetched Bill Details */}
              {fetchedBill && !txnResult && (
                <div className="ent-card p-5 space-y-4 border-blue-200">
                  <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                    <div>
                      <span className="text-[11px] font-semibold uppercase tracking-wide text-blue-600">
                        {fetchedBill.bill_fetched_from_provider ? "Live Bill Fetched" : "Direct Payment Quote"}
                      </span>
                      <h3 className="text-base font-bold text-slate-900">{fetchedBill.biller_name}</h3>
                    </div>
                    <span className="px-2.5 py-1 rounded-full bg-blue-50 text-blue-700 text-xs font-semibold">
                      Review Required
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-3 text-xs">
                    {fetchedBill.customer_name && (
                      <div>
                        <span className="text-slate-500 block">Customer Name</span>
                        <strong className="text-slate-900">{fetchedBill.customer_name}</strong>
                      </div>
                    )}
                    <div>
                      <span className="text-slate-500 block">Consumer / Account Ref</span>
                      <strong className="font-mono text-slate-900">{fetchedBill.masked_identifier}</strong>
                    </div>
                    {fetchedBill.bill_number && (
                      <div>
                        <span className="text-slate-500 block">Bill / Validation Ref</span>
                        <strong className="font-mono text-slate-900">{fetchedBill.bill_number}</strong>
                      </div>
                    )}
                    {fetchedBill.bill_date && (
                      <div>
                        <span className="text-slate-500 block">Bill Date</span>
                        <strong>{fetchedBill.bill_date}</strong>
                      </div>
                    )}
                    {fetchedBill.due_date && (
                      <div>
                        <span className="text-slate-500 block">Due Date</span>
                        <strong>{fetchedBill.due_date}</strong>
                      </div>
                    )}
                    <div>
                      <span className="text-slate-500 block">Bill Amount</span>
                      <strong className="tabular-nums">{inr(fetchedBill.bill_amount)}</strong>
                    </div>
                    {fetchedBill.late_charges > 0 && (
                      <div>
                        <span className="text-slate-500 block">Late Payment Charges</span>
                        <strong className="tabular-nums">{inr(fetchedBill.late_charges)}</strong>
                      </div>
                    )}
                    <div>
                      <span className="text-slate-500 block">Convenience Fee + GST</span>
                      <strong className="tabular-nums">{inr(fetchedBill.service_charge + fetchedBill.gst_amount)}</strong>
                    </div>
                    {Object.entries(fetchedBill.additional_info || {}).map(([k, v]) => (
                      <div key={k}>
                        <span className="text-slate-500 block">{k}</span>
                        <strong>{String(v)}</strong>
                      </div>
                    ))}
                  </div>

                  <div className="p-3.5 rounded-xl bg-slate-900 text-white flex items-center justify-between">
                    <div>
                      <span className="text-[11px] text-slate-300 block">Total Wallet Debit</span>
                      <span className="text-lg font-bold tabular-nums">{inr(fetchedBill.total_debit)}</span>
                    </div>
                    <div className="text-right text-[11px] text-slate-300">
                      <div>Wallet Balance: {inr(fetchedBill.available_wallet_balance ?? walletBalance)}</div>
                      <div>Est. After Debit: {inr(fetchedBill.balance_after_debit)}</div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2.5">
                    <button
                      type="button"
                      onClick={openConfirmationModal}
                      className="flex-1 py-2.5 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold"
                    >
                      Proceed to Confirm & Pay
                    </button>
                    <button
                      type="button"
                      onClick={resetWorkflowState}
                      className="px-4 py-2.5 rounded-xl border border-slate-200 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              {/* Step 9: Live Transaction Result */}
              {txnResult && (
                <div className="ent-card p-5 space-y-4">
                  <div className="flex items-start justify-between border-b border-slate-100 pb-3">
                    <div className="flex items-center gap-2.5">
                      {txnResult.bbps_status === "SUCCESS" ? (
                        <CheckCircle2 className="w-7 h-7 text-emerald-600" />
                      ) : txnResult.bbps_status === "PENDING" ? (
                        <Clock className="w-7 h-7 text-amber-600" />
                      ) : (
                        <AlertCircle className="w-7 h-7 text-rose-600" />
                      )}
                      <div>
                        <h3 className="text-base font-bold text-slate-900">
                          {txnResult.bbps_status === "SUCCESS"
                            ? "Utility Payment Successful"
                            : txnResult.bbps_status === "PENDING"
                            ? "Payment Pending Operator Confirmation"
                            : txnResult.reversal_status === "REVERSED"
                            ? "Payment Failed — Wallet Reversed"
                            : "Payment Failed"}
                        </h3>
                        <p className="text-xs font-mono text-slate-500">Order: {txnResult.order_id}</p>
                      </div>
                    </div>
                    <span className="text-lg font-bold text-slate-900 tabular-nums">{inr(txnResult.total_debit)}</span>
                  </div>

                  {txnResult.status_message && (
                    <p className="text-xs text-slate-700 bg-slate-50 p-2.5 rounded-lg border border-slate-200">
                      {txnResult.status_message}
                    </p>
                  )}

                  {txnResult.reversal_status === "REVERSED" && txnResult.reversal_txn_id && (
                    <div className="p-3 rounded-xl bg-violet-50 border border-violet-200 text-xs text-violet-900">
                      Exact Wallet Reversal Credited: <strong className="font-mono">{txnResult.reversal_txn_id}</strong> ({inr(txnResult.reversal_amount)})
                    </div>
                  )}

                  <div className="grid grid-cols-2 gap-2.5 text-xs">
                    <div><span className="text-slate-500">Biller:</span> <strong>{txnResult.biller_name}</strong></div>
                    <div><span className="text-slate-500">Consumer Ref:</span> <strong className="font-mono">{txnResult.masked_identifier}</strong></div>
                    <div><span className="text-slate-500">Operator Ref:</span> <strong className="font-mono">{txnResult.bbps_operator_id || "-"}</strong></div>
                    <div><span className="text-slate-500">Wallet Debit:</span> <strong>{txnResult.wallet_debit_status}</strong></div>
                  </div>

                  <div className="flex flex-wrap gap-2 pt-2">
                    {txnResult.bbps_status === "PENDING" && (
                      <button
                        type="button"
                        disabled={syncingStatus}
                        onClick={handleSyncTxnStatus}
                        className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700 disabled:opacity-50"
                      >
                        <RefreshCw className={`w-3.5 h-3.5 ${syncingStatus ? "animate-spin" : ""}`} />
                        Check Final Status
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setReceiptTxn(txnResult)}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800"
                    >
                      <Printer className="w-3.5 h-3.5" /> View Receipt
                    </button>
                    <button
                      type="button"
                      onClick={resetWorkflowState}
                      className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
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

      {activeTab === "COVERAGE" && (
        <div className="ent-card p-5 space-y-4">
          <div>
            <h2 className="text-sm font-bold text-slate-900">Provider API Documentation Coverage Matrix</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Grounded strictly in EarthlyPath API v1.0 documentation. Categories without documented endpoints or operator codes are disabled rather than mocked.
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase text-emerald-700">Supported Categories ({categories.length})</h3>
              {categories.map((c) => (
                <div key={c.category_code} className="p-3 rounded-xl border border-emerald-200 bg-emerald-50/40 text-xs">
                  <div className="flex justify-between font-bold text-slate-900">
                    <span>{c.category_name}</span>
                    <span className="font-mono text-[11px] text-emerald-700">{c.fetch_endpoint} → {c.pay_endpoint}</span>
                  </div>
                  <p className="text-slate-600 mt-0.5">{c.description}</p>
                </div>
              ))}
            </div>
            <div className="space-y-2">
              <h3 className="text-xs font-bold uppercase text-slate-600">Not Documented in Provider API ({unsupportedCategories.length})</h3>
              {unsupportedCategories.map((u) => (
                <div key={u.category_code} className="p-3 rounded-xl border border-slate-200 bg-slate-50 text-xs">
                  <div className="font-bold text-slate-800">{u.category_name}</div>
                  <p className="text-slate-500 mt-0.5">{u.reason}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Mandatory Payment Confirmation Modal */}
      {confirmOpen && fetchedBill && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-md w-full shadow-2xl p-6 space-y-4">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-emerald-600" />
                <div>
                  <h3 className="text-base font-bold text-slate-900">Confirm Utility Payment</h3>
                  <p className="text-xs text-slate-500">{fetchedBill.category_name} • {fetchedBill.biller_name}</p>
                </div>
              </div>
              <button
                type="button"
                disabled={paying}
                onClick={() => setConfirmOpen(false)}
                className="p-1 rounded-lg hover:bg-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="bg-slate-50 rounded-xl border border-slate-200 p-3.5 space-y-1.5 text-xs">
              <div className="flex justify-between"><span className="text-slate-500">Customer Ref:</span> <strong className="font-mono">{fetchedBill.masked_identifier}</strong></div>
              {fetchedBill.customer_name && (
                <div className="flex justify-between"><span className="text-slate-500">Customer Name:</span> <strong>{fetchedBill.customer_name}</strong></div>
              )}
              <div className="flex justify-between"><span className="text-slate-500">Bill Reference:</span> <strong className="font-mono">{fetchedBill.bill_number || fetchedBill.order_id}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Original Bill Amount:</span> <strong>{inr(fetchedBill.bill_amount)}</strong></div>
              {fetchedBill.late_charges > 0 && (
                <div className="flex justify-between"><span className="text-slate-500">Late Charges:</span> <strong>{inr(fetchedBill.late_charges)}</strong></div>
              )}
              <div className="flex justify-between"><span className="text-slate-500">Convenience Fee:</span> <strong>{inr(fetchedBill.service_charge)}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Applicable Tax (GST):</span> <strong>{inr(fetchedBill.gst_amount)}</strong></div>
              <div className="flex justify-between border-t border-slate-200 pt-1.5 text-sm font-bold text-slate-900">
                <span>Wallet Debit Total:</span>
                <span>{inr(fetchedBill.total_debit)}</span>
              </div>
            </div>

            {fetchedBill.is_variable_amount && (
              <div>
                <label className="ent-label">Payable Amount (Range: ₹{fetchedBill.min_permissible_amount} – ₹{fetchedBill.max_permissible_amount})</label>
                <input
                  type="number"
                  step="0.01"
                  value={confirmedAmountInput}
                  onChange={(e) => setConfirmedAmountInput(e.target.value)}
                  className="ent-input text-sm font-semibold"
                />
              </div>
            )}

            {mpinConfig?.mpin_enabled && (
              <div>
                <label className="ent-label flex items-center gap-1.5">
                  <Lock className="w-3.5 h-3.5" /> Enter {mpinConfig.mpin_length}-Digit Retailer MPIN
                </label>
                <input
                  type="password"
                  inputMode="numeric"
                  maxLength={mpinConfig.mpin_length}
                  value={mpinInput}
                  onChange={(e) => setMpinInput(e.target.value.replace(/\D/g, ""))}
                  placeholder={`Enter ${mpinConfig.mpin_length}-digit MPIN`}
                  className="ent-input text-sm tracking-widest font-mono"
                />
              </div>
            )}

            <div className="flex items-center gap-2 pt-1">
              <button
                type="button"
                disabled={paying}
                onClick={() => setConfirmOpen(false)}
                className="flex-1 py-2.5 px-4 rounded-xl border border-slate-200 text-sm font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                CANCEL
              </button>
              <button
                type="button"
                disabled={paying}
                onClick={handleConfirmAndPay}
                className="flex-1 py-2.5 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold disabled:opacity-60"
              >
                {paying ? "Processing..." : "CONFIRM & PAY"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* DTH Plans Browse Modal */}
      {plansOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-2xl w-full max-h-[80vh] flex flex-col shadow-xl">
            <div className="p-4 border-b border-slate-200 flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-900">Select DTH Recharge Plan</h3>
              <button type="button" onClick={() => setPlansOpen(false)} className="p-1 rounded hover:bg-slate-100">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-3 border-b border-slate-100">
              <input
                type="text"
                placeholder="Search plan by amount or description..."
                value={planSearch}
                onChange={(e) => setPlanSearch(e.target.value)}
                className="ent-input text-xs"
              />
            </div>
            <div className="overflow-y-auto p-4 space-y-2 flex-1">
              {loadingPlans ? (
                <p className="text-xs text-slate-500 text-center py-6">Fetching DTH plans from EarthlyPath...</p>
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
                      className="w-full text-left p-3 rounded-xl border border-slate-200 hover:border-blue-400 hover:bg-blue-50/40 flex items-center justify-between gap-3"
                    >
                      <div>
                        <span className="text-[11px] font-semibold text-blue-600">{p.category} {p.validity ? `• ${p.validity}` : ""}</span>
                        <p className="text-xs text-slate-700 mt-0.5">{p.description}</p>
                      </div>
                      <span className="text-sm font-bold text-slate-900 shrink-0">{inr(p.amount)}</span>
                    </button>
                  ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Printable Receipt Modal */}
      {receiptTxn && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-md w-full shadow-2xl p-6 space-y-4 print:shadow-none">
            <div className="flex items-start justify-between border-b border-slate-200 pb-3">
              <div>
                <p className="text-xs font-bold uppercase text-blue-600">{branding.display_name || "Utility"} Payment Receipt</p>
                <h3 className="text-base font-bold text-slate-900">{receiptTxn.biller_name}</h3>
              </div>
              <button type="button" onClick={() => setReceiptTxn(null)} className="p-1 rounded hover:bg-slate-100 print:hidden">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="text-xs space-y-1.5">
              <div className="flex justify-between"><span className="text-slate-500">Order ID:</span> <strong className="font-mono">{receiptTxn.order_id}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Date:</span> <strong>{receiptTxn.created_at ? new Date(receiptTxn.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) : "-"}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Category:</span> <strong>{receiptTxn.category_name}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Customer Ref:</span> <strong className="font-mono">{receiptTxn.masked_identifier}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Bill Number:</span> <strong className="font-mono">{receiptTxn.bill_number || "-"}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Operator Ref:</span> <strong className="font-mono">{receiptTxn.bbps_operator_id || receiptTxn.bbps_txn_id || "-"}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Status:</span> <strong>{receiptTxn.reversal_status === "REVERSED" ? "REVERSED" : receiptTxn.bbps_status}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Bill Amount:</span> <strong>{inr(receiptTxn.bill_amount)}</strong></div>
              <div className="flex justify-between"><span className="text-slate-500">Charges + GST:</span> <strong>{inr(receiptTxn.service_charge + receiptTxn.gst_amount)}</strong></div>
              <div className="flex justify-between border-t border-slate-200 pt-2 text-sm font-bold text-slate-900">
                <span>Total Paid:</span>
                <span>{inr(receiptTxn.total_debit)}</span>
              </div>
            </div>
            <div className="flex justify-end gap-2 print:hidden">
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800"
              >
                <Printer className="w-3.5 h-3.5" /> Print Receipt
              </button>
              <button
                type="button"
                onClick={() => setReceiptTxn(null)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
