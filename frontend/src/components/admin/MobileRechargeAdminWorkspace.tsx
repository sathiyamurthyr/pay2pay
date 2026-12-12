"use client";

import React, { useCallback, useEffect, useState } from "react";
import apiClient from "@/lib/api";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { AdminPageHeader } from "@/components/admin/AdminPageHeader";
import {
  extractApiError,
  mobileRechargeApi,
  type MobileRechargeOperator,
  type MobileRechargeRule,
  type MobileRechargeTransaction,
  type RechargeStatusSummary,
} from "@/services/mobile-recharge-api";
import notificationUI from "@/services/notification-ui-service";
import { OperatorLogo, OperatorSelect } from "@/components/recharge/OperatorLogo";
import {
  CheckCircle2,
  Download,
  KeyRound,
  ReceiptText,
  RefreshCw,
  Save,
  Settings,
  ShieldAlert,
  Sliders,
  Smartphone,
  Wallet,
} from "lucide-react";

export type MobileRechargeAdminSection = "provider" | "operators" | "commissions" | "transactions";

const formatInr = (val?: number | null) =>
  `₹${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

const SECTION_META: Record<
  MobileRechargeAdminSection,
  { title: string; subtitle: string; breadcrumb: string; badge: string }
> = {
  provider: {
    title: "EarthlyPath Provider & Balance",
    subtitle: "Configure company-scoped EarthlyPath API keys, timeouts, webhook secret, and check live provider float.",
    breadcrumb: "Provider & Balance",
    badge: "EarthlyPath Gateway",
  },
  operators: {
    title: "Recharge Operator Code Mapping",
    subtitle: "Map verified EarthlyPath OpCode identifiers for Prepaid and Postpaid mobile operators.",
    breadcrumb: "Operator Mapping",
    badge: "Operator Master",
  },
  commissions: {
    title: "Recharge Commissions & Fees",
    subtitle: "Configure editable Vendor (EarthlyPath), Company, and Retailer commission rates, GST, and limits.",
    breadcrumb: "Commissions & Fees",
    badge: "Commercial Rules",
  },
  transactions: {
    title: "Mobile Recharge Transactions",
    subtitle: "Monitor Prepaid and Postpaid recharge orders, commissions, status sync, and CSV exports.",
    breadcrumb: "Transactions",
    badge: "Live Ledger",
  },
};

export function MobileRechargeAdminWorkspace({ section }: { section: MobileRechargeAdminSection }) {
  const branding = useCompanyBranding();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  // Overview state
  const [cmpRefId, setCmpRefId] = useState<number | undefined>(undefined);
  const [vendorBaseUrl, setVendorBaseUrl] = useState("https://api.Earthlypath.com/api");
  const [authKeyMasked, setAuthKeyMasked] = useState("");
  const [tokenKeyMasked, setTokenKeyMasked] = useState("");
  const [usingSharedBbps, setUsingSharedBbps] = useState(false);
  const [authorisedKey, setAuthorisedKey] = useState("");
  const [tokenKey, setTokenKey] = useState("");
  const [callbackSecret, setCallbackSecret] = useState("");
  const [timeoutSeconds, setTimeoutSeconds] = useState("30");
  const [vendorActive, setVendorActive] = useState(true);
  const [providerBalance, setProviderBalance] = useState<number | null>(null);
  const [checkingBalance, setCheckingBalance] = useState(false);
  const [rechargeStatus, setRechargeStatus] = useState<RechargeStatusSummary | null>(null);

  const [operators, setOperators] = useState<MobileRechargeOperator[]>([]);
  const [editingOp, setEditingOp] = useState<Record<string, { epCode: string; active: boolean; verified: boolean }>>({});
  const [rules, setRules] = useState<MobileRechargeRule[]>([]);

  // Rule editor state
  const [ruleMode, setRuleMode] = useState<"PREPAID" | "POSTPAID">("PREPAID");
  const [ruleOperatorCode, setRuleOperatorCode] = useState<string>("");
  const [ruleEnabled, setRuleEnabled] = useState(true);
  const [allowCustomPrepaid, setAllowCustomPrepaid] = useState(false);
  const [commType, setCommType] = useState<"NONE" | "PERCENTAGE" | "FIXED">("PERCENTAGE");
  const [commVal, setCommVal] = useState("0");
  const [vendorCommType, setVendorCommType] = useState<"NONE" | "PERCENTAGE" | "FIXED">("PERCENTAGE");
  const [vendorCommVal, setVendorCommVal] = useState("0");
  const [vendorGstApp, setVendorGstApp] = useState(true);
  const [vendorGstRate, setVendorGstRate] = useState("18");
  const [companyCommType, setCompanyCommType] = useState<"NONE" | "PERCENTAGE" | "FIXED">("PERCENTAGE");
  const [companyCommVal, setCompanyCommVal] = useState("0");
  const [companyGstApp, setCompanyGstApp] = useState(true);
  const [companyGstRate, setCompanyGstRate] = useState("18");
  const [feeType, setFeeType] = useState<"NONE" | "PERCENTAGE" | "FIXED" | "PERCENT_PLUS_FIXED">("NONE");
  const [feeVal, setFeeVal] = useState("0");
  const [fixedFee, setFixedFee] = useState("0");
  const [gstPct, setGstPct] = useState("18");
  const [minAmt, setMinAmt] = useState("10");
  const [maxAmt, setMaxAmt] = useState("50000");

  // Transactions Report State
  const [txns, setTxns] = useState<MobileRechargeTransaction[]>([]);
  const [txnModeFilter, setTxnModeFilter] = useState("ALL");
  const [txnStatusFilter, setTxnStatusFilter] = useState("ALL");
  const [txnExecModeFilter, setTxnExecModeFilter] = useState("ALL");
  const [txnSearch, setTxnSearch] = useState("");
  const [syncingId, setSyncingId] = useState<string | null>(null);

  const syncRuleFormFromList = useCallback(
    (list: MobileRechargeRule[], mode: "PREPAID" | "POSTPAID", opCode: string = "") => {
      const targetOp = opCode.trim().toUpperCase();
      const exact = targetOp
        ? list.find((item) => item.service_mode === mode && (item.operator_code || "") === targetOp)
        : list.find((item) => item.service_mode === mode && !item.operator_code);
      const r = exact || list.find((item) => item.service_mode === mode && !item.operator_code);
      if (r) {
        setRuleEnabled(r.is_service_enabled);
        setAllowCustomPrepaid(r.allow_custom_prepaid_amount);
        setCommType(r.commission_type);
        setCommVal(String(r.commission_value));
        setVendorCommType(r.vendor_commission_type || "PERCENTAGE");
        setVendorCommVal(String(r.vendor_commission_value ?? (mode === "POSTPAID" ? 0.3 : 0)));
        setVendorGstApp(r.vendor_gst_applicable ?? true);
        setVendorGstRate(String(r.vendor_gst_rate ?? 18));
        setCompanyCommType(r.company_commission_type || "PERCENTAGE");
        setCompanyCommVal(String(r.company_commission_value ?? 0));
        setCompanyGstApp(r.company_gst_applicable ?? true);
        setCompanyGstRate(String(r.company_gst_rate ?? 18));
        setFeeType(r.fee_type);
        setFeeVal(String(r.fee_value));
        setFixedFee(String(r.fixed_fee));
        setGstPct(String(r.gst_percent));
        setMinAmt(String(r.min_amount));
        setMaxAmt(String(r.max_amount));
      }
    },
    []
  );

  const loadOverview = useCallback(async () => {
    try {
      const res = await mobileRechargeApi.getAdminOverview();
      setCmpRefId(res.cmp_ref_id);
      setRechargeStatus(res.recharge_status || null);
      setVendorBaseUrl(res.vendor.base_url);
      setAuthKeyMasked(res.vendor.authorised_key_masked);
      setTokenKeyMasked(res.vendor.token_key_masked);
      setUsingSharedBbps(res.vendor.using_shared_bbps_credentials);
      setTimeoutSeconds(String(res.vendor.timeout_seconds || 30));
      setVendorActive(res.vendor.is_active);
      setOperators(res.operators || []);
      const opEdits: Record<string, { epCode: string; active: boolean; verified: boolean }> = {};
      for (const o of res.operators || []) {
        opEdits[`${o.service_mode}:${o.operator_code}`] = {
          epCode: o.earthlypath_op_code || "",
          active: o.is_active,
          verified: o.has_verified_provider_code,
        };
      }
      setEditingOp(opEdits);
      setRules(res.rules || []);
      syncRuleFormFromList(res.rules || [], ruleMode, ruleOperatorCode);
    } catch (err) {
      notificationUI.failure({
        title: "Failed to Load Recharge Config",
        description: extractApiError(err, "Unable to fetch admin mobile recharge configuration."),
        mode: "toast",
      });
    } finally {
      setLoading(false);
    }
  }, [ruleMode, ruleOperatorCode, syncRuleFormFromList]);

  const loadTransactions = useCallback(async () => {
    try {
      const res = await mobileRechargeApi.listAdminTransactions({
        service_mode: txnModeFilter,
        status: txnStatusFilter,
        execution_mode: txnExecModeFilter,
        search: txnSearch.trim() || undefined,
        limit: 100,
      });
      setTxns(res.items || []);
    } catch {
      // ignore transient
    }
  }, [txnModeFilter, txnStatusFilter, txnExecModeFilter, txnSearch]);

  useEffect(() => {
    void Promise.resolve().then(() => loadOverview());
  }, [loadOverview]);

  useEffect(() => {
    if (section === "transactions") {
      void Promise.resolve().then(() => loadTransactions());
    }
  }, [section, loadTransactions]);

  const handleSaveVendor = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await mobileRechargeApi.updateVendorConfig({
        cmp_ref_id: cmpRefId,
        base_url: vendorBaseUrl,
        authorised_key: authorisedKey.trim() || undefined,
        token_key: tokenKey.trim() || undefined,
        callback_secret: callbackSecret.trim() || undefined,
        timeout_seconds: Number(timeoutSeconds || 30),
        is_active: vendorActive,
      });
      setAuthorisedKey("");
      setTokenKey("");
      setCallbackSecret("");
      await loadOverview();
      notificationUI.success({
        title: "EarthlyPath Config Saved",
        description: "Provider settings updated for this company.",
        mode: "toast",
      });
    } catch (err) {
      notificationUI.failure({
        title: "Save Failed",
        description: extractApiError(err, "Could not update provider settings."),
        mode: "toast",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleCheckProviderBalance = async () => {
    setCheckingBalance(true);
    try {
      const res = await mobileRechargeApi.getProviderBalance(cmpRefId);
      setProviderBalance(res.balance);
      notificationUI.success({
        title: "EarthlyPath Balance Retrieved",
        description: `Available Provider Float: ${formatInr(res.balance)}`,
        mode: "toast",
      });
    } catch (err) {
      notificationUI.failure({
        title: "Balance Check Failed",
        description: extractApiError(err, "Unable to query EarthlyPath balance."),
        mode: "toast",
      });
    } finally {
      setCheckingBalance(false);
    }
  };

  const handleSaveOperator = async (op: MobileRechargeOperator, overrideActive?: boolean) => {
    const key = `${op.service_mode}:${op.operator_code}`;
    const draft = editingOp[key];
    if (!draft) return;
    const nextActive = overrideActive !== undefined ? overrideActive : draft.active;
    setSaving(true);
    try {
      await mobileRechargeApi.upsertOperator({
        cmp_ref_id: cmpRefId,
        service_mode: op.service_mode,
        operator_code: op.operator_code,
        operator_name: op.operator_name,
        earthlypath_op_code: draft.epCode.trim() || null,
        is_verified_code: Boolean(draft.epCode.trim() && draft.verified),
        is_active: nextActive,
        min_amount: op.min_amount,
        max_amount: op.max_amount,
        logo_url: op.logo_url ?? undefined,
      });
      await loadOverview();
      notificationUI.success({
        title: "Operator Updated",
        description: `${op.operator_name} (${op.service_mode}) ${nextActive ? "enabled" : "disabled"}.`,
        mode: "toast",
      });
    } catch (err) {
      notificationUI.failure({
        title: "Operator Update Failed",
        description: extractApiError(err, "Could not save operator mapping."),
        mode: "toast",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleSaveRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await mobileRechargeApi.upsertRule({
        cmp_ref_id: cmpRefId,
        user_type_ref_id: 2,
        service_mode: ruleMode,
        operator_code: ruleOperatorCode.trim() || null,
        is_service_enabled: ruleEnabled,
        allow_custom_prepaid_amount: allowCustomPrepaid,
        commission_type: commType,
        commission_value: Number(commVal || 0),
        vendor_commission_type: vendorCommType,
        vendor_commission_value: Number(vendorCommVal || 0),
        vendor_gst_applicable: vendorGstApp,
        vendor_gst_rate: Number(vendorGstRate || 0),
        company_commission_type: companyCommType,
        company_commission_value: Number(companyCommVal || 0),
        company_gst_applicable: companyGstApp,
        company_gst_rate: Number(companyGstRate || 0),
        fee_type: feeType,
        fee_value: Number(feeVal || 0),
        fixed_fee: Number(fixedFee || 0),
        gst_percent: Number(gstPct || 0),
        min_amount: Number(minAmt || 10),
        max_amount: Number(maxAmt || 50000),
      });
      await loadOverview();
      notificationUI.success({
        title: "Vendor, Company & Retailer Commissions Saved",
        description: `Mobile ${ruleMode} (${ruleOperatorCode || "ALL"}) commercial & commission rules updated.`,
        mode: "toast",
      });
    } catch (err) {
      notificationUI.failure({
        title: "Rule Save Failed",
        description: extractApiError(err, "Unable to save rule configuration."),
        mode: "toast",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleSyncTxnStatus = async (orderId: string) => {
    setSyncingId(orderId);
    try {
      const res = await mobileRechargeApi.syncAdminStatus(orderId, cmpRefId);
      setTxns((prev) => prev.map((t) => (t.order_id === orderId ? res.transaction : t)));
      notificationUI.success({
        title: "Status Synced",
        description: `Order ${orderId} status is ${res.transaction.status}.`,
        mode: "toast",
      });
    } catch (err) {
      notificationUI.failure({
        title: "Sync Error",
        description: extractApiError(err, "Failed to sync transaction status."),
        mode: "toast",
      });
    } finally {
      setSyncingId(null);
    }
  };

  if (!branding) return null;

  const meta = SECTION_META[section];
  const headerIcon =
    section === "provider" ? (
      <KeyRound className="w-5 h-5" />
    ) : section === "operators" ? (
      <Smartphone className="w-5 h-5" />
    ) : section === "commissions" ? (
      <Sliders className="w-5 h-5" />
    ) : (
      <ReceiptText className="w-5 h-5" />
    );

  return (
    <div className="max-w-7xl mx-auto space-y-6 pb-10">
      <AdminPageHeader
        title={meta.title}
        subtitle={`Company #${cmpRefId || "—"} • ${meta.subtitle}`}
        icon={headerIcon}
        badge={meta.badge}
        breadcrumbs={[
          { label: "Mobile Recharge", href: "/admin/mobile-recharge/operators" },
          { label: meta.breadcrumb },
        ]}
        actions={
          <button
            type="button"
            onClick={() => {
              setLoading(true);
              void loadOverview();
              if (section === "transactions") void loadTransactions();
            }}
            className="px-3.5 py-2 rounded-lg text-xs font-semibold border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        }
      />

      {rechargeStatus && (
        <div
          className={`p-3.5 rounded-xl border text-xs flex flex-wrap items-center justify-between gap-2 ${
            !rechargeStatus.recharge_enabled
              ? "bg-rose-50 border-rose-200 text-rose-900"
              : rechargeStatus.is_mock
                ? "bg-amber-50 border-amber-200 text-amber-950"
                : "bg-emerald-50 border-emerald-200 text-emerald-950"
          }`}
        >
          <div className="flex items-center gap-2 font-semibold">
            <span className="px-2 py-0.5 rounded-full text-[11px] font-extrabold border bg-white/80">
              {rechargeStatus.environment} • {rechargeStatus.execution_mode}
            </span>
            <span>
              {rechargeStatus.block_reason ||
                rechargeStatus.warning_message ||
                (rechargeStatus.is_mock
                  ? "Mock simulation active — zero real vendor API calls or real wallet debits."
                  : "Live vendor API execution active.")}
            </span>
          </div>
        </div>
      )}

      {loading ? (
        <div className="ent-card p-10 text-center text-sm text-slate-500">Loading configuration...</div>
      ) : section === "provider" ? (
        <form onSubmit={handleSaveVendor} className="ent-card p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <KeyRound className="w-4 h-4 text-[var(--company-primary,#A20A3A)]" />
                EarthlyPath API Credentials (Company Scoped)
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                {usingSharedBbps
                  ? "Currently inheriting active company EarthlyPath BBPS keys. Save keys below to override specifically for Mobile Recharge."
                  : "Keys are masked after saving and stored encrypted/isolated per company."}
              </p>
            </div>
            <div className="flex items-center gap-3">
              {providerBalance !== null && (
                <span className="px-3 py-1.5 rounded-lg bg-emerald-50 border border-emerald-200 text-xs font-bold text-emerald-800">
                  Float: {formatInr(providerBalance)}
                </span>
              )}
              <button
                type="button"
                onClick={handleCheckProviderBalance}
                disabled={checkingBalance}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 bg-white text-slate-800 hover:bg-slate-50 flex items-center gap-1.5"
              >
                <Wallet className="w-3.5 h-3.5" />
                {checkingBalance ? "Checking..." : "Check Provider Balance"}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label className="ent-label text-slate-800">Base API URL</label>
              <input
                type="url"
                value={vendorBaseUrl}
                onChange={(e) => setVendorBaseUrl(e.target.value)}
                className="ent-input text-xs bg-white border-slate-300"
                required
              />
            </div>
            <div>
              <label className="ent-label text-slate-800">
                AuthorisedKey {authKeyMasked ? `(Saved: ${authKeyMasked})` : ""}
              </label>
              <input
                type="password"
                value={authorisedKey}
                onChange={(e) => setAuthorisedKey(e.target.value)}
                placeholder="Enter new AuthorisedKey to update"
                className="ent-input text-xs bg-white border-slate-300"
              />
            </div>
            <div>
              <label className="ent-label text-slate-800">
                tokenKey {tokenKeyMasked ? `(Saved: ${tokenKeyMasked})` : ""}
              </label>
              <input
                type="password"
                value={tokenKey}
                onChange={(e) => setTokenKey(e.target.value)}
                placeholder="Enter new tokenKey to update"
                className="ent-input text-xs bg-white border-slate-300"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
            <div>
              <label className="ent-label text-slate-800">Callback Verification Secret (Optional)</label>
              <input
                type="password"
                value={callbackSecret}
                onChange={(e) => setCallbackSecret(e.target.value)}
                placeholder="Shared secret for webhook validation"
                className="ent-input text-xs bg-white border-slate-300"
              />
            </div>
            <div>
              <label className="ent-label text-slate-800">HTTP Timeout (Seconds)</label>
              <input
                type="number"
                min={5}
                max={90}
                value={timeoutSeconds}
                onChange={(e) => setTimeoutSeconds(e.target.value)}
                className="ent-input text-xs bg-white border-slate-300"
              />
            </div>
            <div className="flex items-center justify-between gap-3">
              <label className="flex items-center gap-2 text-xs font-semibold text-slate-800">
                <input
                  type="checkbox"
                  checked={vendorActive}
                  onChange={(e) => setVendorActive(e.target.checked)}
                />
                Provider Active
              </label>
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-2 rounded-xl text-xs font-bold text-white flex items-center gap-1.5"
                style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
              >
                <Save className="w-3.5 h-3.5" />
                Save Provider
              </button>
            </div>
          </div>
        </form>
      ) : section === "operators" ? (
        <div className="ent-card overflow-hidden">
          <div className="p-4 border-b border-slate-100 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-bold text-slate-900">Prepaid &amp; Postpaid Operator Code Mapping</h2>
              <p className="text-xs text-slate-500">
                All standard Prepaid &amp; Postpaid operators are enabled by default. Disable any operator anytime or configure its EarthlyPath OpCode for live execution.
              </p>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-100 text-slate-600">
                <tr>
                  <th className="px-4 py-3">Mode</th>
                  <th className="px-4 py-3">Operator</th>
                  <th className="px-4 py-3">EarthlyPath OpCode</th>
                  <th className="px-4 py-3">Code Verified</th>
                  <th className="px-4 py-3">Active</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {operators.map((op) => {
                  const key = `${op.service_mode}:${op.operator_code}`;
                  const draft = editingOp[key] || {
                    epCode: op.earthlypath_op_code || "",
                    active: op.is_active,
                    verified: op.has_verified_provider_code,
                  };
                  return (
                    <tr key={key}>
                      <td className="px-4 py-3 font-semibold">{op.service_mode}</td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2.5">
                          <OperatorLogo
                            operatorCode={op.operator_code}
                            providerOpCode={op.earthlypath_op_code}
                            operatorName={op.operator_name}
                            logoUrl={op.logo_url}
                            size="md"
                          />
                          <div className="min-w-0">
                            <p className="font-bold text-slate-900 truncate">{op.operator_name}</p>
                            <p className="text-[11px] text-slate-500">{op.operator_code}</p>
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <input
                          type="text"
                          value={draft.epCode}
                          onChange={(e) =>
                            setEditingOp((prev) => ({
                              ...prev,
                              [key]: { ...draft, epCode: e.target.value },
                            }))
                          }
                          placeholder="Unconfigured"
                          className="ent-input text-xs py-1.5 max-w-[140px] bg-white border-slate-300"
                        />
                      </td>
                      <td className="px-4 py-3">
                        <label className="inline-flex items-center gap-1.5">
                          <input
                            type="checkbox"
                            checked={draft.verified}
                            onChange={(e) =>
                              setEditingOp((prev) => ({
                                ...prev,
                                [key]: { ...draft, verified: e.target.checked },
                              }))
                            }
                          />
                          {draft.verified ? (
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                          ) : (
                            <ShieldAlert className="w-3.5 h-3.5 text-amber-600" />
                          )}
                        </label>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                            draft.active
                              ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                              : "bg-red-50 text-red-700 border border-red-200"
                          }`}
                        >
                          {draft.active ? "Enabled" : "Disabled"}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right space-x-2 whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => handleSaveOperator(op, !draft.active)}
                          disabled={saving}
                          className={`px-3 py-1.5 rounded-lg text-xs font-semibold border ${
                            draft.active
                              ? "border-red-200 bg-red-50 text-red-700 hover:bg-red-100"
                              : "border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                          }`}
                        >
                          {draft.active ? "Disable" : "Enable"}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleSaveOperator(op)}
                          disabled={saving}
                          className="px-3 py-1.5 rounded-lg text-xs font-semibold text-white"
                          style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
                        >
                          Save
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : section === "commissions" ? (
        <form onSubmit={handleSaveRule} className="ent-card p-6 space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-slate-900 flex items-center gap-2">
                <Settings className="w-4 h-4 text-[var(--company-primary,#A20A3A)]" />
                Vendor, Company &amp; Retailer Recharge Commissions
              </h2>
              <p className="text-xs text-slate-500">
                Edit Vendor (EarthlyPath), Company, and Retailer commission/fee rates per mode &amp; operator.
                Default rules automatically sync with Commercial Charges Management.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {(["PREPAID", "POSTPAID"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => {
                    setRuleMode(m);
                    setRuleOperatorCode("");
                    syncRuleFormFromList(rules, m, "");
                  }}
                  className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold border ${
                    ruleMode === m ? "text-white border-transparent" : "bg-white text-slate-700 border-slate-200"
                  }`}
                  style={ruleMode === m ? { backgroundColor: "var(--company-primary, #A20A3A)" } : undefined}
                >
                  {m}
                </button>
              ))}
              <OperatorSelect
                ariaLabel="Operator Scope"
                compact
                showProviderCode
                className="min-w-[240px]"
                operators={operators.filter((o) => o.service_mode === ruleMode)}
                value={ruleOperatorCode}
                includeAllOption={{
                  value: "",
                  label: `All ${ruleMode} Operators (Default)`,
                  subLabel: "Default rule when no operator override exists",
                }}
                onChange={(nextOp) => {
                  setRuleOperatorCode(nextOp);
                  syncRuleFormFromList(rules, ruleMode, nextOp);
                }}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <label className="flex items-center gap-2 text-xs font-semibold text-slate-800 p-3 rounded-xl border border-slate-200">
              <input
                type="checkbox"
                checked={ruleEnabled}
                onChange={(e) => setRuleEnabled(e.target.checked)}
              />
              Enable Mobile {ruleMode} {ruleOperatorCode ? `(${ruleOperatorCode})` : "Service"}
            </label>
            {ruleMode === "PREPAID" && (
              <label className="flex items-center gap-2 text-xs font-semibold text-slate-800 p-3 rounded-xl border border-slate-200">
                <input
                  type="checkbox"
                  checked={allowCustomPrepaid}
                  onChange={(e) => setAllowCustomPrepaid(e.target.checked)}
                />
                Allow Custom Prepaid Amount (Unchecked = Plans Only)
              </label>
            )}
          </div>

          {/* 1. Vendor Commission / Commercial */}
          <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
                1. Vendor Commercial / Commission (EarthlyPath Cost)
              </h3>
              <span className="text-[11px] font-medium text-slate-500">e.g. Postpaid 0.30% + 18% GST</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
              <div>
                <label className="ent-label text-slate-800">Vendor Type</label>
                <select
                  value={vendorCommType}
                  onChange={(e) => setVendorCommType(e.target.value as "NONE" | "PERCENTAGE" | "FIXED")}
                  className="ent-input text-xs bg-white border-slate-300"
                >
                  <option value="NONE">Nil / None</option>
                  <option value="PERCENTAGE">Percentage (%)</option>
                  <option value="FIXED">Fixed (₹)</option>
                </select>
              </div>
              <div>
                <label className="ent-label text-slate-800">
                  Vendor Rate ({vendorCommType === "FIXED" ? "₹" : "%"})
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={vendorCommVal}
                  onChange={(e) => setVendorCommVal(e.target.value)}
                  className="ent-input text-xs bg-white border-slate-300"
                />
              </div>
              <label className="flex items-center gap-2 text-xs font-semibold text-slate-800 h-[38px] px-3 rounded-xl border border-slate-200 bg-white">
                <input
                  type="checkbox"
                  checked={vendorGstApp}
                  onChange={(e) => setVendorGstApp(e.target.checked)}
                />
                Plus GST Applicable
              </label>
              <div>
                <label className="ent-label text-slate-800">Vendor GST %</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max="100"
                  disabled={!vendorGstApp}
                  value={vendorGstRate}
                  onChange={(e) => setVendorGstRate(e.target.value)}
                  className="ent-input text-xs bg-white border-slate-300 disabled:bg-slate-100"
                />
              </div>
            </div>
          </div>

          {/* 2. Company Commission / Commercial */}
          <div className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
                2. Company Commercial / Commission (Company #{cmpRefId || "—"})
              </h3>
              <span className="text-[11px] font-medium text-slate-500">Editable per company &amp; operator</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
              <div>
                <label className="ent-label text-slate-800">Company Type</label>
                <select
                  value={companyCommType}
                  onChange={(e) => setCompanyCommType(e.target.value as "NONE" | "PERCENTAGE" | "FIXED")}
                  className="ent-input text-xs bg-white border-slate-300"
                >
                  <option value="NONE">Nil / None</option>
                  <option value="PERCENTAGE">Percentage (%)</option>
                  <option value="FIXED">Fixed (₹)</option>
                </select>
              </div>
              <div>
                <label className="ent-label text-slate-800">
                  Company Rate ({companyCommType === "FIXED" ? "₹" : "%"})
                </label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={companyCommVal}
                  onChange={(e) => setCompanyCommVal(e.target.value)}
                  className="ent-input text-xs bg-white border-slate-300"
                />
              </div>
              <label className="flex items-center gap-2 text-xs font-semibold text-slate-800 h-[38px] px-3 rounded-xl border border-slate-200 bg-white">
                <input
                  type="checkbox"
                  checked={companyGstApp}
                  onChange={(e) => setCompanyGstApp(e.target.checked)}
                />
                Plus GST Applicable
              </label>
              <div>
                <label className="ent-label text-slate-800">Company GST %</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max="100"
                  disabled={!companyGstApp}
                  value={companyGstRate}
                  onChange={(e) => setCompanyGstRate(e.target.value)}
                  className="ent-input text-xs bg-white border-slate-300 disabled:bg-slate-100"
                />
              </div>
            </div>
          </div>

          {/* 3. Retailer Commission, Fees & Limits */}
          <div className="p-4 rounded-xl border border-slate-200 bg-white space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wide text-slate-800">
              3. Retailer Channel Commission, Convenience Fee &amp; Limits
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <label className="ent-label text-slate-800">Retailer Commission Type</label>
                <select
                  value={commType}
                  onChange={(e) => setCommType(e.target.value as "NONE" | "PERCENTAGE" | "FIXED")}
                  className="ent-input text-xs bg-white border-slate-300"
                >
                  <option value="NONE">None</option>
                  <option value="PERCENTAGE">Percentage (%)</option>
                  <option value="FIXED">Fixed (₹)</option>
                </select>
              </div>
              <div>
                <label className="ent-label text-slate-800">Retailer Commission Value</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={commVal}
                  onChange={(e) => setCommVal(e.target.value)}
                  className="ent-input text-xs bg-white border-slate-300"
                />
              </div>
              <div>
                <label className="ent-label text-slate-800">Fee Type (Convenience Charge)</label>
                <select
                  value={feeType}
                  onChange={(e) =>
                    setFeeType(e.target.value as "NONE" | "PERCENTAGE" | "FIXED" | "PERCENT_PLUS_FIXED")
                  }
                  className="ent-input text-xs bg-white border-slate-300"
                >
                  <option value="NONE">None</option>
                  <option value="PERCENTAGE">Percentage (%)</option>
                  <option value="FIXED">Fixed (₹)</option>
                  <option value="PERCENT_PLUS_FIXED">Percentage + Fixed</option>
                </select>
              </div>
              <div>
                <label className="ent-label text-slate-800">Fee Value (% or ₹)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  value={feeVal}
                  onChange={(e) => setFeeVal(e.target.value)}
                  className="ent-input text-xs bg-white border-slate-300"
                />
              </div>
              <div>
                <label className="ent-label text-slate-800">GST % (Applied on Service Fee)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max="100"
                  value={gstPct}
                  onChange={(e) => setGstPct(e.target.value)}
                  className="ent-input text-xs bg-white border-slate-300"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="ent-label text-slate-800">Min (₹)</label>
                  <input
                    type="number"
                    min="1"
                    value={minAmt}
                    onChange={(e) => setMinAmt(e.target.value)}
                    className="ent-input text-xs bg-white border-slate-300"
                  />
                </div>
                <div>
                  <label className="ent-label text-slate-800">Max (₹)</label>
                  <input
                    type="number"
                    min="1"
                    value={maxAmt}
                    onChange={(e) => setMaxAmt(e.target.value)}
                    className="ent-input text-xs bg-white border-slate-300"
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={saving}
              className="px-5 py-2.5 rounded-xl text-xs font-bold text-white flex items-center gap-1.5"
              style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
            >
              <Save className="w-3.5 h-3.5" />
              Save {ruleMode} {ruleOperatorCode ? `(${ruleOperatorCode})` : ""} Rules
            </button>
          </div>

          {rules.length > 0 && (
            <div className="pt-4 border-t border-slate-200 space-y-2">
              <h3 className="text-xs font-bold text-slate-900">
                Configured Prepaid &amp; Postpaid Commercial Rules
              </h3>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                    <tr>
                      <th className="px-3 py-2.5">Mode / Operator</th>
                      <th className="px-3 py-2.5">Vendor Commission</th>
                      <th className="px-3 py-2.5">Company Commission</th>
                      <th className="px-3 py-2.5">Retailer Commission</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5 text-right">Edit</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {rules.map((r) => {
                      const matchedOp = r.operator_code
                        ? operators.find(
                            (o) => o.service_mode === r.service_mode && o.operator_code === r.operator_code
                          )
                        : null;
                      return (
                      <tr key={r.rule_ref_id} className="hover:bg-slate-50/70">
                        <td className="px-3 py-2.5 font-bold text-slate-900">
                          <div className="flex items-center gap-2">
                            {r.operator_code ? (
                              <OperatorLogo
                                operatorCode={r.operator_code}
                                providerOpCode={matchedOp?.earthlypath_op_code}
                                operatorName={matchedOp?.operator_name || r.operator_code}
                                logoUrl={matchedOp?.logo_url}
                                size="xs"
                              />
                            ) : null}
                            <span>
                              {r.service_mode} • {matchedOp ? `${matchedOp.operator_name} (${r.operator_code})` : r.operator_code || "ALL (Default)"}
                            </span>
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-slate-800">
                          {r.vendor_commission_type === "NONE"
                            ? "Nil"
                            : r.vendor_commission_type === "FIXED"
                              ? `₹${Number(r.vendor_commission_value || 0).toFixed(2)}`
                              : `${Number(r.vendor_commission_value || 0).toFixed(2)}%`}
                          {r.vendor_gst_applicable && r.vendor_commission_type !== "NONE"
                            ? ` + ${Number(r.vendor_gst_rate ?? 18)}% GST`
                            : ""}
                        </td>
                        <td className="px-3 py-2.5 text-slate-800">
                          {r.company_commission_type === "NONE"
                            ? "Nil"
                            : r.company_commission_type === "FIXED"
                              ? `₹${Number(r.company_commission_value || 0).toFixed(2)}`
                              : `${Number(r.company_commission_value || 0).toFixed(2)}%`}
                          {r.company_gst_applicable && r.company_commission_type !== "NONE"
                            ? ` + ${Number(r.company_gst_rate ?? 18)}% GST`
                            : ""}
                        </td>
                        <td className="px-3 py-2.5 font-semibold text-emerald-700">
                          {r.commission_type === "NONE"
                            ? "Nil"
                            : r.commission_type === "FIXED"
                              ? `₹${Number(r.commission_value || 0).toFixed(2)}`
                              : `${Number(r.commission_value || 0).toFixed(2)}%`}
                        </td>
                        <td className="px-3 py-2.5">
                          <span
                            className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${
                              r.is_service_enabled
                                ? "bg-emerald-50 text-emerald-700"
                                : "bg-slate-100 text-slate-600"
                            }`}
                          >
                            {r.is_service_enabled ? "Enabled" : "Disabled"}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          <button
                            type="button"
                            onClick={() => {
                              const nextOp = r.operator_code || "";
                              setRuleMode(r.service_mode);
                              setRuleOperatorCode(nextOp);
                              syncRuleFormFromList(rules, r.service_mode, nextOp);
                            }}
                            className="text-[var(--company-primary,#A20A3A)] hover:underline font-semibold"
                          >
                            Edit
                          </button>
                        </td>
                      </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </form>
      ) : (
        <div className="ent-card overflow-hidden">
          <div className="p-4 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={txnModeFilter}
                onChange={(e) => setTxnModeFilter(e.target.value)}
                className="ent-input text-xs py-1.5 bg-white border-slate-300"
              >
                <option value="ALL">All Modes</option>
                <option value="PREPAID">Prepaid</option>
                <option value="POSTPAID">Postpaid</option>
              </select>
              <select
                value={txnStatusFilter}
                onChange={(e) => setTxnStatusFilter(e.target.value)}
                className="ent-input text-xs py-1.5 bg-white border-slate-300"
              >
                <option value="ALL">All Status</option>
                <option value="SUCCESS">Success</option>
                <option value="PENDING">Pending</option>
                <option value="REVERSED">Reversed</option>
                <option value="FAILED">Failed</option>
              </select>
              <select
                value={txnExecModeFilter}
                onChange={(e) => setTxnExecModeFilter(e.target.value)}
                className="ent-input text-xs py-1.5 bg-white border-slate-300"
              >
                <option value="ALL">All Exec Modes</option>
                <option value="LIVE">LIVE</option>
                <option value="MOCK">MOCK</option>
              </select>
              <input
                type="text"
                value={txnSearch}
                onChange={(e) => setTxnSearch(e.target.value)}
                placeholder="Search order ID, mobile, retailer..."
                className="ent-input text-xs py-1.5 bg-white border-slate-300 min-w-[220px]"
              />
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={loadTransactions}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 text-slate-700 hover:bg-slate-50 flex items-center gap-1"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh
              </button>
              <button
                type="button"
                onClick={async () => {
                  try {
                    const res = await apiClient.get("/mobile-recharge/admin/reports/export", {
                      params: {
                        cmp_ref_id: cmpRefId,
                        service_mode: txnModeFilter,
                        status: txnStatusFilter,
                        execution_mode: txnExecModeFilter,
                      },
                      responseType: "blob",
                    });
                    const url = window.URL.createObjectURL(new Blob([res.data]));
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = "mobile_recharge_report.csv";
                    document.body.appendChild(a);
                    a.click();
                    a.remove();
                    window.URL.revokeObjectURL(url);
                  } catch (err) {
                    notificationUI.failure({
                      title: "Export Failed",
                      description: extractApiError(err, "Unable to export report."),
                      mode: "toast",
                    });
                  }
                }}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold text-white flex items-center gap-1"
                style={{ backgroundColor: "var(--company-primary, #A20A3A)" }}
              >
                <Download className="w-3.5 h-3.5" />
                Export CSV
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-100 text-slate-600">
                <tr>
                  <th className="px-4 py-3">Order ID</th>
                  <th className="px-4 py-3">Env / Mode</th>
                  <th className="px-4 py-3">Retailer</th>
                  <th className="px-4 py-3">Mode</th>
                  <th className="px-4 py-3">Operator / Mobile</th>
                  <th className="px-4 py-3 text-right">Amount</th>
                  <th className="px-4 py-3 text-right">Commission</th>
                  <th className="px-4 py-3">Status &amp; Vendor Response</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {txns.length === 0 ? (
                  <tr>
                    <td colSpan={9} className="px-4 py-8 text-center text-slate-500">
                      No mobile recharge transactions found.
                    </td>
                  </tr>
                ) : (
                  txns.map((t) => (
                    <tr key={t.order_id}>
                      <td className="px-4 py-3 font-semibold text-slate-900">{t.order_id}</td>
                      <td className="px-4 py-3">
                        <div className="flex flex-col gap-0.5">
                          <span
                            className={`inline-block w-fit px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                              t.is_mock
                                ? "bg-amber-50 text-amber-900 border-amber-300"
                                : "bg-emerald-50 text-emerald-800 border-emerald-200"
                            }`}
                          >
                            {t.execution_environment || "PROD"} • {t.execution_mode || "LIVE"}
                          </span>
                          {t.mock_scenario && (
                            <span className="text-[10px] text-amber-800 font-medium">
                              {t.mock_scenario}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <p className="font-semibold text-slate-800">{t.retailer_name || t.retailer_code}</p>
                        <p className="text-[11px] text-slate-500">
                          U#{t.user_ref_id} • UT#{t.user_type_ref_id}
                        </p>
                      </td>
                      <td className="px-4 py-3">{t.service_mode}</td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2.5">
                          <OperatorLogo
                            operatorCode={t.operator_code}
                            operatorName={t.operator_name}
                            logoUrl={t.logo_url}
                            size="sm"
                          />
                          <div className="min-w-0">
                            <p className="font-semibold text-slate-900 truncate">{t.operator_name}</p>
                            <p className="text-[11px] text-slate-500">{t.mobile_number || t.masked_mobile}</p>
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right font-bold">{formatInr(t.recharge_amount)}</td>
                      <td className="px-4 py-3 text-right text-emerald-700 font-semibold">
                        +{formatInr(t.commission_amount)}
                      </td>
                      <td className="px-4 py-3 max-w-[240px]">
                        <span className="font-semibold text-slate-900">{t.status}</span>
                        {(t.vendor_status_message || t.status_message) && (
                          <p
                            className="text-[11px] text-slate-600 mt-0.5 break-words"
                            title={t.vendor_status_message || t.status_message || ""}
                          >
                            {t.vendor_status_message || t.status_message}
                          </p>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {t.status === "PENDING" ? (
                          <button
                            type="button"
                            onClick={() => handleSyncTxnStatus(t.order_id)}
                            disabled={syncingId === t.order_id}
                            className="text-amber-700 hover:text-amber-900 font-semibold"
                          >
                            {syncingId === t.order_id ? "Syncing..." : "Sync Status"}
                          </button>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
