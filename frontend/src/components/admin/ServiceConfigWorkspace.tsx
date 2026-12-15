"use client";

import React, { useEffect, useState, useCallback } from "react";
import api from "@/lib/api";
import { AdminPageHeader } from "@/components/admin/AdminPageHeader";
import {
  Sliders,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  X,
  CreditCard,
  Smartphone,
  Send,
  Receipt,
  Fingerprint,
  Power,
  Building2,
  ShieldAlert,
  Check,
  Landmark,
  Layers,
  FlaskConical,
  History,
} from "lucide-react";

export interface ServiceTestAuditItem {
  timestamp?: string;
  actor?: string;
  previous_mode?: string;
  new_mode?: string;
  from_mode?: string;
  to_mode?: string;
  environment?: string;
  reason?: string;
  provider?: string;
}

export interface ServiceTestModeItem {
  service_code: string;
  service_name: string;
  company_ref_id: number;
  environment: string;
  current_mode: "TEST" | "LIVE";
  test_mode_enabled: boolean;
  test_mode_status: string;
  provider: string;
  adapter: string;
  test_mode_supported: boolean;
  configured_by: string;
  last_updated_at: string | null;
  scenarios: string[];
  warning?: string | null;
  audit_trail?: ServiceTestAuditItem[];
}

export type ServiceConfigSection =
  | "services"
  | "pos-modes"
  | "identity-verification"
  | "bank-verification";

interface ServiceItem {
  code: string;
  name: string;
  is_enabled: boolean;
  submenus?: string[];
}

interface PosModeItem {
  code: string;
  name: string;
  is_active: boolean;
}

interface ApiErrorShape {
  response?: { data?: { detail?: string } };
}

const getErrorMessage = (err: unknown, fallback: string): string => {
  if (typeof err === "object" && err !== null) {
    const detail = (err as ApiErrorShape).response?.data?.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
  }
  return fallback;
};

const getAudioContextConstructor = (): typeof AudioContext | undefined => {
  if (typeof window === "undefined") return undefined;
  return (
    window.AudioContext ||
    (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  );
};

const playTone = (freqs: number[], type: OscillatorType, gainVal: number, stepSec: number, durSec: number) => {
  try {
    const Ctor = getAudioContextConstructor();
    if (!Ctor) return;
    const ctx = new Ctor();
    const now = ctx.currentTime;
    freqs.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, now + idx * stepSec);
      gain.gain.setValueAtTime(gainVal, now + idx * stepSec);
      gain.gain.exponentialRampToValueAtTime(0.001, now + idx * stepSec + durSec);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * stepSec);
      osc.stop(now + idx * stepSec + durSec);
    });
  } catch (e) {
    console.error("Audio error", e);
  }
};

const COMPANIES = [
  { ref_id: 1, name: "Near4You", code: "NEAR4YOU", port: "4001", color: "#A20A3A" },
  { ref_id: 2, name: "SMSPAY", code: "SMSPAY", port: "4002", color: "#059669" },
  { ref_id: 47, name: "Pay2Pay", code: "PAY2PAY", port: "3000", color: "#2563EB" },
];

const SECTION_META: Record<
  ServiceConfigSection,
  { title: string; subtitle: string; breadcrumb: string; badge: string }
> = {
  services: {
    title: "Platform Service Availability",
    subtitle:
      "Enable or disable core retailer services per company. Disabling a parent service automatically hides its submenus and purges favourites.",
    breadcrumb: "Service Availability",
    badge: "Company Scoped",
  },
  "pos-modes": {
    title: "POS Settlement Modes",
    subtitle:
      "Independently control POS Top-Up settlement windows (Instant, T+1, T+2). Disabling a mode prohibits retailer submission immediately.",
    breadcrumb: "POS Settlement Modes",
    badge: "Independent Switches",
  },
  "identity-verification": {
    title: "Customer Identity Verification (KYC)",
    subtitle:
      "Configure company-wise customer onboarding KYC method (Cashfree PAN or Aadhaar eKYC) and per-verification billing charge.",
    breadcrumb: "Customer KYC Config",
    badge: "KYC Engine",
  },
  "bank-verification": {
    title: "Bank Account Verification Config",
    subtitle:
      "Configure beneficiary bank account verification mode (Cashfree Penny-less V2 or ₹1 Penny Drop) and verification fee per company.",
    breadcrumb: "Bank Verification Config",
    badge: "Beneficiary KYC",
  },
};

export function ServiceConfigWorkspace({ section }: { section: ServiceConfigSection }) {
  const [selectedCompanyRef, setSelectedCompanyRef] = useState<number>(() => {
    if (typeof window !== "undefined") {
      const host = window.location.hostname.toLowerCase();
      const port = window.location.port;
      if (host.includes("smspay") || port === "4002") return 2;
      if (host.includes("near4you") || port === "4001") return 1;
      if (host.includes("pay2pay") || port === "3000" || port === "4003") return 47;
    }
    return 47;
  });

  const [servicesList, setServicesList] = useState<ServiceItem[]>([]);
  const [posModesList, setPosModesList] = useState<PosModeItem[]>([]);
  const [testModesList, setTestModesList] = useState<ServiceTestModeItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [togglingServiceCode, setTogglingServiceCode] = useState<string | null>(null);
  const [togglingPosModeCode, setTogglingPosModeCode] = useState<string | null>(null);
  const [togglingTestModeCode, setTogglingTestModeCode] = useState<string | null>(null);
  const [confirmLiveTarget, setConfirmLiveTarget] = useState<ServiceTestModeItem | null>(null);
  const [confirmLiveReason, setConfirmLiveReason] = useState<string>("");
  const [selectedAuditServiceCode, setSelectedAuditServiceCode] = useState<string | null>(null);

  const [verifConfig, setVerifConfig] = useState<{
    verification_method: "PAN" | "AADHAAR";
    verification_charge: string;
    is_enabled: boolean;
  }>({
    verification_method: "PAN",
    verification_charge: "4.00",
    is_enabled: true,
  });
  const [savingVerifConfig, setSavingVerifConfig] = useState(false);

  const [bankVerifConfig, setBankVerifConfig] = useState<{
    verification_method: "PENNY_LESS" | "PENNY_DROP";
    verification_charge: string;
    is_enabled: boolean;
  }>({
    verification_method: "PENNY_LESS",
    verification_charge: "3.54",
    is_enabled: true,
  });
  const [savingBankVerifConfig, setSavingBankVerifConfig] = useState(false);

  const [alertState, setAlertState] = useState<{ type: "success" | "error" | null; message: string }>({
    type: null,
    message: "",
  });

  const selectedCompany = COMPANIES.find((c) => c.ref_id === selectedCompanyRef) || COMPANIES[2];
  const meta = SECTION_META[section];

  const loadSectionData = useCallback(
    async (compRef: number) => {
      try {
        if (section === "services" || section === "pos-modes") {
          const res = await api.get(`/api/v1/admin/services/status?company_ref_id=${compRef}`);
          if (res.data) {
            setServicesList(res.data.services || []);
            setPosModesList(res.data.pos_modes || []);
          }
          if (section === "services") {
            try {
              const tmRes = await api.get(`/api/v1/admin/services/test-mode?company_ref_id=${compRef}`);
              if (tmRes.data?.services) {
                setTestModesList(tmRes.data.services);
              }
            } catch {
              setTestModesList([]);
            }
          }
        }
        if (section === "identity-verification") {
          const vRes = await api.get(`/api/v1/admin/customer-verification-config?company_ref_id=${compRef}`);
          const vData = vRes.data?.data;
          if (vData) {
            setVerifConfig({
              verification_method: vData.verification_method === "AADHAAR" ? "AADHAAR" : "PAN",
              verification_charge: Number(vData.verification_charge ?? 4.0).toFixed(2),
              is_enabled: vData.is_enabled !== false,
            });
          }
        }
        if (section === "bank-verification") {
          const bRes = await api.get(`/api/v1/admin/bank-verification-config?company_ref_id=${compRef}`);
          const bData = bRes.data?.data;
          if (bData) {
            setBankVerifConfig({
              verification_method: bData.verification_method === "PENNY_DROP" ? "PENNY_DROP" : "PENNY_LESS",
              verification_charge: Number(bData.verification_charge ?? 3.54).toFixed(2),
              is_enabled: bData.is_enabled !== false,
            });
          }
        }
      } catch (err: unknown) {
        setAlertState({
          type: "error",
          message: getErrorMessage(err, "Failed to load configuration from live database."),
        });
      } finally {
        setLoading(false);
      }
    },
    [section]
  );

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!cancelled) {
        await loadSectionData(selectedCompanyRef);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedCompanyRef, loadSectionData]);

  const handleRefresh = async () => {
    setLoading(true);
    await loadSectionData(selectedCompanyRef);
  };

  const handleCompanyChange = (newRef: number) => {
    setLoading(true);
    setSelectedCompanyRef(newRef);
    setAlertState({
      type: "success",
      message: `Loaded live configuration for ${COMPANIES.find((c) => c.ref_id === newRef)?.name || "selected company"}.`,
    });
  };

  const handleToggleService = async (serviceCode: string, currentEnabled: boolean) => {
    const nextState = !currentEnabled;
    setServicesList((prev) =>
      prev.map((s) => (s.code === serviceCode ? { ...s, is_enabled: nextState } : s))
    );
    setTogglingServiceCode(serviceCode);
    try {
      const res = await api.patch(
        `/api/v1/admin/services/${serviceCode}/toggle?company_ref_id=${selectedCompanyRef}`,
        { is_enabled: nextState, company_ref_id: selectedCompanyRef }
      );
      playTone([523.25, 659.25, 783.99], "sine", 0.15, 0.1, 0.3);
      setAlertState({
        type: "success",
        message: `Service '${serviceCode}' for ${selectedCompany.name} updated to ${nextState ? "ENABLED" : "DISABLED"} in database.`,
      });
      if (res.data?.service) {
        setServicesList((prev) =>
          prev.map((s) => (s.code === serviceCode ? { ...s, is_enabled: res.data.service.is_enabled } : s))
        );
      }
    } catch (err: unknown) {
      setServicesList((prev) =>
        prev.map((s) => (s.code === serviceCode ? { ...s, is_enabled: currentEnabled } : s))
      );
      playTone([440, 349.23], "triangle", 0.2, 0.15, 0.35);
      setAlertState({
        type: "error",
        message: getErrorMessage(err, `Failed to update service '${serviceCode}'.`),
      });
    } finally {
      setTogglingServiceCode(null);
    }
  };

  const handleTogglePosMode = async (modeCode: string, currentActive: boolean) => {
    const nextState = !currentActive;
    setPosModesList((prev) =>
      prev.map((m) => (m.code === modeCode ? { ...m, is_active: nextState } : m))
    );
    setTogglingPosModeCode(modeCode);
    try {
      const res = await api.patch(`/api/v1/admin/services/pos-modes/${encodeURIComponent(modeCode)}/toggle`, {
        is_active: nextState,
      });
      playTone([523.25, 659.25, 783.99], "sine", 0.15, 0.1, 0.3);
      setAlertState({
        type: "success",
        message: `POS Settlement Mode '${modeCode}' updated to ${nextState ? "ENABLED" : "DISABLED"}.`,
      });
      if (res.data?.mode) {
        setPosModesList((prev) =>
          prev.map((m) => (m.code === modeCode ? { ...m, is_active: res.data.mode.is_active } : m))
        );
      }
    } catch (err: unknown) {
      setPosModesList((prev) =>
        prev.map((m) => (m.code === modeCode ? { ...m, is_active: currentActive } : m))
      );
      playTone([440, 349.23], "triangle", 0.2, 0.15, 0.35);
      setAlertState({
        type: "error",
        message: getErrorMessage(err, `Failed to update POS mode '${modeCode}'.`),
      });
    } finally {
      setTogglingPosModeCode(null);
    }
  };

  const handleRequestTestModeSwitch = async (
    svc: ServiceTestModeItem,
    targetMode: "TEST" | "LIVE",
    confirmLiveSwitch = false,
    reason?: string
  ) => {
    if (svc.current_mode === "TEST" && targetMode === "LIVE" && !confirmLiveSwitch) {
      setConfirmLiveReason("");
      setConfirmLiveTarget(svc);
      return;
    }

    setTogglingTestModeCode(svc.service_code);
    try {
      const res = await api.patch(
        `/api/v1/admin/services/test-mode/${encodeURIComponent(svc.service_code)}?company_ref_id=${selectedCompanyRef}`,
        {
          mode: targetMode,
          confirm_live_switch: confirmLiveSwitch,
          company_ref_id: selectedCompanyRef,
          reason: reason?.trim() || undefined,
        }
      );
      if (res.data?.service) {
        setTestModesList((prev) =>
          prev.map((item) => (item.service_code === svc.service_code ? res.data.service : item))
        );
      } else {
        await loadSectionData(selectedCompanyRef);
      }
      playTone([523.25, 659.25, 783.99], "sine", 0.15, 0.1, 0.3);
      setAlertState({
        type: "success",
        message:
          res.data?.message ||
          `${svc.service_name} switched to ${targetMode} mode for ${selectedCompany.name}.`,
      });
      setConfirmLiveTarget(null);
      setConfirmLiveReason("");
    } catch (err: unknown) {
      playTone([440, 349.23], "triangle", 0.2, 0.15, 0.35);
      setAlertState({
        type: "error",
        message: getErrorMessage(err, `Failed to update Test Mode for ${svc.service_name}.`),
      });
    } finally {
      setTogglingTestModeCode(null);
    }
  };

  const headerIcon =
    section === "services" ? (
      <Sliders className="w-5 h-5" />
    ) : section === "pos-modes" ? (
      <Layers className="w-5 h-5" />
    ) : section === "identity-verification" ? (
      <ShieldAlert className="w-5 h-5" />
    ) : (
      <Landmark className="w-5 h-5" />
    );

  return (
    <div className="space-y-6">
      <AdminPageHeader
        title={meta.title}
        subtitle={meta.subtitle}
        icon={headerIcon}
        badge={meta.badge}
        breadcrumbs={[
          { label: "Platform Configuration", href: "/configuration/services" },
          { label: meta.breadcrumb },
        ]}
        actions={
          <button
            type="button"
            onClick={handleRefresh}
            disabled={loading}
            className="flex items-center gap-2 px-4 py-2 rounded-lg bg-[#2563EB] text-xs font-extrabold text-white hover:bg-[#1D4ED8] shadow-xs transition-all cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} /> Sync Live DB
          </button>
        }
      />

      {alertState.type && (
        <div
          className={`p-4 rounded-xl border flex items-center justify-between text-xs font-bold ${
            alertState.type === "success"
              ? "bg-[#F0FDF4] border-[#BBF7D0] text-[#166534]"
              : "bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]"
          }`}
        >
          <div className="flex items-center gap-2">
            {alertState.type === "success" ? (
              <CheckCircle2 className="h-5 w-5 text-[#16A34A] shrink-0" />
            ) : (
              <AlertTriangle className="h-5 w-5 text-[#DC2626] shrink-0" />
            )}
            <span>{alertState.message}</span>
          </div>
          <button
            type="button"
            onClick={() => setAlertState({ type: null, message: "" })}
            className="p-1 hover:opacity-75 cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {section !== "pos-modes" && (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Building2 className="w-5 h-5 text-[#2563EB]" />
              <div>
                <h2 className="text-sm font-extrabold text-slate-900">Target Company Scope</h2>
                <p className="text-xs text-[#64748B]">
                  Changes only apply to the selected company. Other companies remain completely isolated.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 bg-slate-100 p-1.5 rounded-xl border border-slate-200">
              {COMPANIES.map((comp) => {
                const isSelected = selectedCompanyRef === comp.ref_id;
                return (
                  <button
                    key={comp.ref_id}
                    type="button"
                    onClick={() => handleCompanyChange(comp.ref_id)}
                    className={`px-4 py-2 rounded-lg text-xs font-black transition-all flex items-center gap-2 cursor-pointer ${
                      isSelected
                        ? "bg-white text-slate-900 shadow-sm border border-slate-200/80"
                        : "text-[#64748B] hover:text-slate-900"
                    }`}
                  >
                    <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: comp.color }} />
                    <span>{comp.name}</span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-[#475569] font-mono">
                      ID: {comp.ref_id}
                    </span>
                    {isSelected && <Check className="w-3.5 h-3.5 text-[#2563EB]" />}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="pt-2 border-t border-slate-100 flex items-center gap-2 text-xs text-[#64748B]">
            <span className="font-bold text-slate-700">Currently Editing:</span>
            <span className="font-extrabold text-[#2563EB]">
              {selectedCompany.name} (Ref ID: {selectedCompany.ref_id})
            </span>
            <span>•</span>
            <span>
              Code: <code className="font-mono bg-slate-100 px-1 py-0.5 rounded text-[11px]">{selectedCompany.code}</code>
            </span>
          </div>
        </div>
      )}

      {section === "services" && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
          <div className="border-b border-slate-100 pb-4">
            <div className="flex items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-full bg-[#6C63FF] text-white text-[11px] font-black uppercase tracking-wider">
                Stored Procedure Engine
              </span>
              <h2 className="text-base font-extrabold text-slate-900">
                Platform Services &amp; Menu Governed Roles ({selectedCompany.name})
              </h2>
            </div>
            <p className="text-xs text-[#64748B] mt-1">
              Toggle availability of each platform service for <strong>{selectedCompany.name}</strong>.
            </p>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/75 text-[11px] font-black text-[#64748B] uppercase tracking-wider">
                  <th className="py-3 px-4">Service &amp; Submenus</th>
                  <th className="py-3 px-4">Service Code</th>
                  <th className="py-3 px-4">Governed Routes &amp; Submenus</th>
                  <th className="py-3 px-4">Current Status</th>
                  <th className="py-3 px-4 text-right">Admin Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {servicesList.map((svc) => {
                  const isEnabled = svc.is_enabled;
                  const isToggling = togglingServiceCode === svc.code;
                  const submenus = svc.submenus || [];

                  return (
                    <tr key={svc.code} className="hover:bg-slate-50/60 transition-colors">
                      <td className="py-3.5 px-4 font-bold text-slate-900">
                        <div className="flex items-center gap-2.5">
                          {svc.code === "RECHARGE" ? (
                            <Smartphone className="w-4 h-4 text-[#2563EB]" />
                          ) : svc.code === "DMT" ? (
                            <Send className="w-4 h-4 text-[#16A34A]" />
                          ) : svc.code === "BBPS" ? (
                            <Receipt className="w-4 h-4 text-[#D97706]" />
                          ) : svc.code === "AEPS" ? (
                            <Fingerprint className="w-4 h-4 text-[#9333EA]" />
                          ) : svc.code === "PAYIN" ? (
                            <CreditCard className="w-4 h-4 text-[#0284C7]" />
                          ) : (
                            <CreditCard className="w-4 h-4 text-[#2563EB]" />
                          )}
                          <div>
                            <div className="text-slate-900 font-extrabold">{svc.name}</div>
                            <div className="text-[11px] text-[#64748B] font-normal">
                              Company: {selectedCompany.name} (Ref ID: {selectedCompany.ref_id})
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="py-3.5 px-4">
                        <span className="font-mono px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-[#334155] font-bold text-[11px]">
                          {svc.code}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-[#64748B]">
                        {submenus.length > 0 ? (
                          <div className="flex flex-wrap gap-1 max-w-md">
                            {submenus.map((p) => (
                              <span
                                key={p}
                                className={`font-mono text-[10px] px-1.5 py-0.5 rounded border ${
                                  isEnabled
                                    ? "bg-slate-50 text-slate-700 border-slate-200"
                                    : "bg-red-50 text-red-600 border-red-200 line-through opacity-75"
                                }`}
                              >
                                {p}
                              </span>
                            ))}
                          </div>
                        ) : (
                          <span>Standard service route</span>
                        )}
                      </td>
                      <td className="py-3.5 px-4">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-black uppercase ${
                            isEnabled
                              ? "bg-[#DCFCE7] text-[#166534] border border-[#BBF7D0]"
                              : "bg-[#FEF2F2] text-[#991B1B] border border-[#FCA5A5]"
                          }`}
                        >
                          {isEnabled ? <CheckCircle2 className="w-3 h-3" /> : <X className="w-3 h-3" />}
                          {isEnabled ? "ENABLED" : "DISABLED"}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                          type="button"
                          onClick={() => handleToggleService(svc.code, isEnabled)}
                          disabled={isToggling}
                          className={`px-3.5 py-1.5 rounded-xl text-xs font-bold transition-all inline-flex items-center gap-1.5 cursor-pointer shadow-2xs disabled:opacity-50 ${
                            isEnabled
                              ? "bg-[#FEF2F2] text-[#DC2626] border border-[#FCA5A5] hover:bg-[#FEE2E2]"
                              : "bg-[#F0FDF4] text-[#16A34A] border border-[#BBF7D0] hover:bg-[#DCFCE7]"
                          }`}
                        >
                          {isToggling ? (
                            <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                          ) : isEnabled ? (
                            <Power className="w-3.5 h-3.5" />
                          ) : (
                            <CheckCircle2 className="w-3.5 h-3.5" />
                          )}
                          {isEnabled ? `Disable for ${selectedCompany.name}` : `Enable for ${selectedCompany.name}`}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Multi-Service Independent Test Mode Configuration */}
          <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-4">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-amber-50 text-amber-700 flex items-center justify-center border border-amber-200">
                  <FlaskConical className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-base font-extrabold text-[#1E293B]">
                    Multi-Service Test Mode & Environment Isolation ({selectedCompany.name})
                  </h3>
                  <p className="text-xs text-[#64748B]">
                    Independently toggle TEST (isolated mock/sandbox wallet, 0 live vendor calls) vs LIVE mode per service. Switching TEST → LIVE requires confirmation.
                  </p>
                </div>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-[11px] font-bold text-slate-700">
                Env: {testModesList[0]?.environment || "DETECTING"}
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] font-black uppercase tracking-wider text-slate-500">
                    <th className="py-2.5 px-3">Service Name</th>
                    <th className="py-2.5 px-3">Current Mode</th>
                    <th className="py-2.5 px-3">Provider</th>
                    <th className="py-2.5 px-3">Test Mode Status</th>
                    <th className="py-2.5 px-3">Last Update</th>
                    <th className="py-2.5 px-3">Configured By</th>
                    <th className="py-2.5 px-3 text-right">Enable / Disable Test Mode</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs">
                  {testModesList.map((tm) => {
                    const isTest = tm.current_mode === "TEST";
                    const isUpdating = togglingTestModeCode === tm.service_code;
                    const showAudit = selectedAuditServiceCode === tm.service_code;
                    return (
                      <React.Fragment key={tm.service_code}>
                        <tr className="hover:bg-slate-50/70 transition-colors">
                          <td className="py-3 px-3">
                            <div className="font-bold text-slate-900">{tm.service_name}</div>
                            <div className="text-[11px] font-mono text-slate-500">{tm.service_code}</div>
                          </td>
                          <td className="py-3 px-3">
                            <span
                              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-black uppercase tracking-wider border ${
                                isTest
                                  ? "bg-amber-50 text-amber-800 border-amber-300"
                                  : "bg-[#DCFCE7] text-[#166534] border-[#BBF7D0]"
                              }`}
                            >
                              {isTest ? "TEST / MOCK" : "LIVE"}
                            </span>
                          </td>
                          <td className="py-3 px-3">
                            <div className="font-semibold text-slate-800">{tm.provider}</div>
                            <div className="text-[11px] text-slate-500">{tm.adapter}</div>
                          </td>
                          <td className="py-3 px-3">
                            <span className="font-semibold text-slate-700">{tm.test_mode_status}</span>
                          </td>
                          <td className="py-3 px-3 text-slate-600 font-mono text-[11px]">
                            {tm.last_updated_at
                              ? new Date(tm.last_updated_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })
                              : "Default Policy"}
                          </td>
                          <td className="py-3 px-3 text-slate-700 font-medium">{tm.configured_by}</td>
                          <td className="py-3 px-3 text-right">
                            <div className="inline-flex items-center gap-2 justify-end">
                              <button
                                type="button"
                                onClick={() =>
                                  handleRequestTestModeSwitch(tm, isTest ? "LIVE" : "TEST", false)
                                }
                                disabled={isUpdating}
                                className={`px-3 py-1.5 rounded-lg text-[11px] font-extrabold transition-all flex items-center gap-1.5 cursor-pointer disabled:opacity-50 ${
                                  isTest
                                    ? "bg-[#A20A3A] hover:bg-[#880830] text-white"
                                    : "bg-amber-500 hover:bg-amber-600 text-white"
                                }`}
                              >
                                {isUpdating ? (
                                  <RefreshCw className="w-3 h-3 animate-spin" />
                                ) : (
                                  <FlaskConical className="w-3 h-3" />
                                )}
                                {isTest ? "Switch to LIVE" : "Enable Test Mode"}
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  setSelectedAuditServiceCode(showAudit ? null : tm.service_code)
                                }
                                className="p-1.5 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 cursor-pointer"
                                title="View mode change audit log"
                              >
                                <History className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>
                        </tr>
                        {showAudit && (
                          <tr>
                            <td colSpan={7} className="bg-slate-50 px-4 py-3 border-t border-slate-100">
                              <div className="text-[11px] font-bold text-slate-700 mb-1.5">
                                Mode Change Audit Trail — {tm.service_name}
                              </div>
                              {tm.audit_trail && tm.audit_trail.length > 0 ? (
                                <div className="space-y-1">
                                  {tm.audit_trail.slice(0, 5).map((entry, idx) => (
                                    <div key={idx} className="text-[11px] text-slate-600 flex flex-wrap gap-3">
                                      <span className="font-mono">
                                        {entry.timestamp
                                          ? new Date(entry.timestamp).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })
                                          : "-"}
                                      </span>
                                      <span className="font-bold">{entry.previous_mode ?? entry.from_mode} → {entry.new_mode ?? entry.to_mode}</span>
                                      <span>By: {entry.actor || "-"}</span>
                                      <span>Env: {entry.environment || "-"}</span>
                                      {entry.reason && <span className="italic">({entry.reason})</span>}
                                    </div>
                                  ))}
                                </div>
                              ) : (
                                <div className="text-[11px] text-slate-500">No mode changes recorded yet.</div>
                              )}
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Explicit Confirmation Dialog before Switching TEST -> LIVE */}
          {confirmLiveTarget && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
              <div className="w-full max-w-md rounded-2xl bg-white border border-slate-200 shadow-2xl p-6 space-y-4">
                <div className="flex items-start gap-3">
                  <div className="w-10 h-10 rounded-xl bg-red-50 text-red-600 flex items-center justify-center border border-red-200 shrink-0">
                    <AlertTriangle className="w-5 h-5" />
                  </div>
                  <div>
                    <h4 className="text-base font-extrabold text-slate-900">
                      Confirm Switch to LIVE Mode
                    </h4>
                    <p className="text-xs text-slate-600 mt-1">
                      You are about to switch <strong>{confirmLiveTarget.service_name}</strong> for{" "}
                      <strong>{selectedCompany.name}</strong> from <strong>TEST</strong> to{" "}
                      <strong>LIVE ({confirmLiveTarget.provider})</strong>. Subsequent requests will invoke real provider APIs and debit/credit real wallets.
                    </p>
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Audit Reason (Optional)
                  </label>
                  <input
                    type="text"
                    value={confirmLiveReason}
                    onChange={(e) => setConfirmLiveReason(e.target.value)}
                    placeholder="e.g. Approved UAT sign-off for production rollout"
                    className="w-full h-9 px-3 rounded-xl border border-slate-300 text-xs focus:outline-none focus:ring-2 focus:ring-[#A20A3A]/30"
                  />
                </div>
                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    type="button"
                    onClick={() => {
                      setConfirmLiveTarget(null);
                      setConfirmLiveReason("");
                    }}
                    className="px-4 py-2 rounded-xl border border-slate-300 text-xs font-bold text-slate-700 hover:bg-slate-50 cursor-pointer"
                  >
                    Cancel (Stay in TEST)
                  </button>
                  <button
                    type="button"
                    disabled={togglingTestModeCode === confirmLiveTarget.service_code}
                    onClick={() =>
                      handleRequestTestModeSwitch(confirmLiveTarget, "LIVE", true, confirmLiveReason)
                    }
                    className="px-4 py-2 rounded-xl bg-[#A20A3A] hover:bg-[#880830] text-white text-xs font-extrabold cursor-pointer disabled:opacity-50"
                  >
                    {togglingTestModeCode === confirmLiveTarget.service_code ? "Switching..." : "Confirm Switch to LIVE"}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {section === "pos-modes" && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {posModesList.map((mode) => {
              const isActive = mode.is_active;
              const isToggling = togglingPosModeCode === mode.code;
              return (
                <div
                  key={mode.code}
                  className={`rounded-2xl border p-5 transition-all flex flex-col justify-between space-y-4 ${
                    isActive
                      ? "bg-gradient-to-br from-[#F0FDF4] to-white border-[#BBF7D0] shadow-sm"
                      : "bg-gradient-to-br from-[#FEF2F2] to-[#FFF5F5] border-[#FCA5A5] shadow-sm"
                  }`}
                >
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-base font-extrabold text-slate-900">{mode.name}</span>
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-black uppercase tracking-wider ${
                          isActive
                            ? "bg-[#DCFCE7] text-[#166534] border border-[#BBF7D0]"
                            : "bg-[#FEF2F2] text-[#991B1B] border border-[#FCA5A5]"
                        }`}
                      >
                        {isActive ? "ENABLED" : "DISABLED"}
                      </span>
                    </div>

                    <p className="text-xs text-[#64748B]">
                      {mode.code === "POS - Instant"
                        ? "Instant wallet credit upon payment receipt approval. Configured Rate: 1.70% MDR (0% GST)."
                        : mode.code === "POS+T1"
                        ? "Next business day settlement (T+1). Configured Rate: 1.60% MDR (0% GST)."
                        : "Second business day settlement (T+2). Independent settlement toggle."}
                    </p>
                  </div>

                  <div className="pt-2 border-t border-slate-200/60 flex items-center justify-between">
                    <span className="text-[11px] font-semibold text-[#64748B]">Retailer Access:</span>
                    <button
                      type="button"
                      onClick={() => handleTogglePosMode(mode.code, isActive)}
                      disabled={isToggling}
                      className={`px-4 py-2 rounded-xl text-xs font-extrabold transition-all flex items-center gap-2 cursor-pointer shadow-xs disabled:opacity-50 ${
                        isActive ? "bg-[#16A34A] hover:bg-[#15803D] text-white" : "bg-[#DC2626] hover:bg-[#B91C1C] text-white"
                      }`}
                    >
                      {isToggling ? (
                        <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      ) : isActive ? (
                        <CheckCircle2 className="w-3.5 h-3.5" />
                      ) : (
                        <X className="w-3.5 h-3.5" />
                      )}
                      {isActive ? "Click to Disable" : "Click to Enable"}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {section === "identity-verification" && (
        <div className="ent-card p-6 space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-[#A20A3A]/10 text-[#A20A3A] flex items-center justify-center border border-[#A20A3A]/20">
                <ShieldAlert className="w-5 h-5" />
              </div>
              <div>
                <h2 className="text-base font-extrabold text-[#1E293B]">
                  Customer Identity Verification ({selectedCompany.name})
                </h2>
                <p className="text-xs text-[#64748B]">
                  Select the company-wide customer KYC method (PAN via Cashfree or Aadhaar eKYC) and verification charge.
                </p>
              </div>
            </div>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-black uppercase tracking-wider ${
                verifConfig.is_enabled
                  ? "bg-[#DCFCE7] text-[#166534] border border-[#BBF7D0]"
                  : "bg-[#FEF2F2] text-[#991B1B] border border-[#FCA5A5]"
              }`}
            >
              {verifConfig.is_enabled ? "ENABLED" : "DISABLED"}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 items-end">
            <div>
              <label className="block text-xs font-bold text-[#334155] mb-1.5">Verification Method</label>
              <select
                value={verifConfig.verification_method}
                onChange={(e) =>
                  setVerifConfig((prev) => ({
                    ...prev,
                    verification_method: e.target.value === "AADHAAR" ? "AADHAAR" : "PAN",
                  }))
                }
                className="w-full h-10 px-3 rounded-xl border border-slate-300 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#A20A3A]/30"
              >
                <option value="PAN">PAN Card Verification (Cashfree)</option>
                <option value="AADHAAR">Aadhaar Card Verification</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold text-[#334155] mb-1.5">Verification Charge (INR)</label>
              <input
                type="number"
                min="0"
                step="0.01"
                value={verifConfig.verification_charge}
                onChange={(e) => setVerifConfig((prev) => ({ ...prev, verification_charge: e.target.value }))}
                className="w-full h-10 px-3 rounded-xl border border-slate-300 bg-white text-sm font-mono font-bold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#A20A3A]/30"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-[#334155] mb-1.5">Status</label>
              <select
                value={verifConfig.is_enabled ? "ENABLED" : "DISABLED"}
                onChange={(e) => setVerifConfig((prev) => ({ ...prev, is_enabled: e.target.value === "ENABLED" }))}
                className="w-full h-10 px-3 rounded-xl border border-slate-300 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#A20A3A]/30"
              >
                <option value="ENABLED">Enabled</option>
                <option value="DISABLED">Disabled</option>
              </select>
            </div>

            <div>
              <button
                type="button"
                disabled={savingVerifConfig}
                onClick={async () => {
                  setSavingVerifConfig(true);
                  try {
                    const res = await api.put(
                      `/api/v1/admin/customer-verification-config?company_ref_id=${selectedCompanyRef}`,
                      {
                        verification_method: verifConfig.verification_method,
                        verification_charge: parseFloat(verifConfig.verification_charge || "4.00"),
                        is_enabled: verifConfig.is_enabled,
                        company_ref_id: selectedCompanyRef,
                      }
                    );
                    playTone([523.25, 659.25, 783.99], "sine", 0.15, 0.1, 0.3);
                    const saved = res.data?.data;
                    if (saved) {
                      setVerifConfig({
                        verification_method: saved.verification_method === "AADHAAR" ? "AADHAAR" : "PAN",
                        verification_charge: Number(saved.verification_charge ?? 4.0).toFixed(2),
                        is_enabled: saved.is_enabled !== false,
                      });
                    }
                    setAlertState({
                      type: "success",
                      message:
                        res.data?.message || `Customer identity verification updated for ${selectedCompany.name}.`,
                    });
                  } catch (err: unknown) {
                    playTone([440, 349.23], "triangle", 0.2, 0.15, 0.35);
                    setAlertState({
                      type: "error",
                      message: getErrorMessage(err, "Failed to save customer identity verification configuration."),
                    });
                  } finally {
                    setSavingVerifConfig(false);
                  }
                }}
                className="w-full h-10 px-4 rounded-xl bg-[#A20A3A] hover:bg-[#880830] text-white text-xs font-extrabold flex items-center justify-center gap-2 transition-all cursor-pointer disabled:opacity-50"
              >
                {savingVerifConfig ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                Save Verification Config
              </button>
            </div>
          </div>
        </div>
      )}

      {section === "bank-verification" && (
        <div className="ent-card p-6 space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-[#A20A3A]/10 text-[#A20A3A] flex items-center justify-center border border-[#A20A3A]/20">
                <Landmark className="w-5 h-5" />
              </div>
              <div>
                <h2 className="text-base font-extrabold text-[#1E293B]">
                  Bank Account Verification ({selectedCompany.name})
                </h2>
                <p className="text-xs text-[#64748B]">
                  Select the company-wide beneficiary bank verification mode (Cashfree Penny-less V2 or ₹1 Penny Drop) and fee.
                </p>
              </div>
            </div>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-black uppercase tracking-wider ${
                bankVerifConfig.is_enabled
                  ? "bg-[#DCFCE7] text-[#166534] border border-[#BBF7D0]"
                  : "bg-[#FEF2F2] text-[#991B1B] border border-[#FCA5A5]"
              }`}
            >
              {bankVerifConfig.is_enabled ? "ENABLED" : "DISABLED"}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-4 gap-4 items-end">
            <div>
              <label className="block text-xs font-bold text-[#334155] mb-1.5">Bank Verification Method</label>
              <select
                value={bankVerifConfig.verification_method}
                onChange={(e) =>
                  setBankVerifConfig((prev) => ({
                    ...prev,
                    verification_method: e.target.value === "PENNY_DROP" ? "PENNY_DROP" : "PENNY_LESS",
                  }))
                }
                className="w-full h-10 px-3 rounded-xl border border-slate-300 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#A20A3A]/30"
              >
                <option value="PENNY_LESS">Penny-less Verification (Cashfree Secure ID V2)</option>
                <option value="PENNY_DROP">Penny Drop Verification (₹1 Test Deposit)</option>
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold text-[#334155] mb-1.5">Verification Charge (INR)</label>
              <input
                type="number"
                min="0"
                step="0.01"
                value={bankVerifConfig.verification_charge}
                onChange={(e) => setBankVerifConfig((prev) => ({ ...prev, verification_charge: e.target.value }))}
                className="w-full h-10 px-3 rounded-xl border border-slate-300 bg-white text-sm font-mono font-bold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#A20A3A]/30"
              />
            </div>

            <div>
              <label className="block text-xs font-bold text-[#334155] mb-1.5">Status</label>
              <select
                value={bankVerifConfig.is_enabled ? "ENABLED" : "DISABLED"}
                onChange={(e) => setBankVerifConfig((prev) => ({ ...prev, is_enabled: e.target.value === "ENABLED" }))}
                className="w-full h-10 px-3 rounded-xl border border-slate-300 bg-white text-sm font-semibold text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#A20A3A]/30"
              >
                <option value="ENABLED">Enabled</option>
                <option value="DISABLED">Disabled</option>
              </select>
            </div>

            <div>
              <button
                type="button"
                disabled={savingBankVerifConfig}
                onClick={async () => {
                  setSavingBankVerifConfig(true);
                  try {
                    const res = await api.put(
                      `/api/v1/admin/bank-verification-config?company_ref_id=${selectedCompanyRef}`,
                      {
                        verification_method: bankVerifConfig.verification_method,
                        verification_charge: parseFloat(bankVerifConfig.verification_charge || "3.54"),
                        is_enabled: bankVerifConfig.is_enabled,
                        company_ref_id: selectedCompanyRef,
                      }
                    );
                    playTone([523.25, 659.25, 783.99], "sine", 0.15, 0.1, 0.3);
                    const saved = res.data?.data;
                    if (saved) {
                      setBankVerifConfig({
                        verification_method: saved.verification_method === "PENNY_DROP" ? "PENNY_DROP" : "PENNY_LESS",
                        verification_charge: Number(saved.verification_charge ?? 3.54).toFixed(2),
                        is_enabled: saved.is_enabled !== false,
                      });
                    }
                    setAlertState({
                      type: "success",
                      message: res.data?.message || `Bank verification updated for ${selectedCompany.name}.`,
                    });
                  } catch (err: unknown) {
                    playTone([440, 349.23], "triangle", 0.2, 0.15, 0.35);
                    setAlertState({
                      type: "error",
                      message: getErrorMessage(err, "Failed to save bank account verification configuration."),
                    });
                  } finally {
                    setSavingBankVerifConfig(false);
                  }
                }}
                className="w-full h-10 px-4 rounded-xl bg-[#A20A3A] hover:bg-[#880830] text-white text-xs font-extrabold flex items-center justify-center gap-2 transition-all cursor-pointer disabled:opacity-50"
              >
                {savingBankVerifConfig ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                Save Bank Config
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
