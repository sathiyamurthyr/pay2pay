"use client";

import React, { useCallback, useEffect, useState } from "react";
import apiClient from "@/lib/api";
import { useAuditPortal } from "@/components/audit/AuditPortalShell";
import { downloadAuditExport, formatInr, statusBadgeClass, statusLabel } from "@/lib/audit-api";

export default function OtherTaxesPage() {
  const { user } = useAuditPortal();
  const [data, setData] = useState<any>(null);
  const [fy, setFy] = useState("");
  const [taxCategory, setTaxCategory] = useState("PROFESSIONAL_TAX");
  const [taxType, setTaxType] = useState("Maharashtra / State Professional Tax");
  const [applicability, setApplicability] = useState("APPLICABLE");
  const [taxPeriod, setTaxPeriod] = useState(new Date().toISOString().slice(0, 7));
  const [base, setBase] = useState("0");
  const [rate, setRate] = useState("0");
  const [amount, setAmount] = useState("2500");
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    const res = await apiClient.get("/api/v1/audit-portal/other-taxes", {
      params: fy ? { financial_year: fy } : undefined,
    });
    setData(res.data);
  }, [fy]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiClient.post("/api/v1/audit-portal/other-taxes", {
        tax_category: taxCategory,
        tax_type: taxType,
        applicability_status: applicability,
        financial_year: data?.financial_year || "FY 2026-27",
        tax_period: taxPeriod,
        taxable_base: parseFloat(base || "0"),
        tax_rate_percent: parseFloat(rate || "0"),
        tax_amount: parseFloat(amount || "0"),
      });
      setMsg("Other statutory tax obligation saved.");
      load();
    } catch (err: any) {
      setMsg(err?.response?.data?.detail || "Failed to save tax obligation.");
    }
  };

  const sm = data?.summary || {};
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Other Statutory Taxes (Strictly Separated from GST &amp; TDS)</h2>
          <p className="text-xs text-slate-500">Professional Tax, Stamp Duty, Cesses &amp; applicable statutory levies ({data?.financial_year || "-"}).</p>
        </div>
        <div className="flex gap-2">
          <input type="text" placeholder="FY filter" value={fy} onChange={(e) => setFy(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <button
            type="button"
            onClick={() => downloadAuditExport({ report_type: "OTHER_TAXES", export_format: "XLSX", financial_year: fy || undefined })}
            className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700"
          >
            Export XLSX
          </button>
          <button
            type="button"
            onClick={() => downloadAuditExport({ report_type: "OTHER_TAXES", export_format: "PDF", financial_year: fy || undefined })}
            className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700"
          >
            Export PDF
          </button>
        </div>
      </div>

      {msg && <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">{msg}</div>}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Total Obligations</p>
          <p className="mt-1 text-base font-bold">{sm.total_obligations ?? 0}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Total Tax Liability</p>
          <p className="mt-1 text-base font-bold tabular-nums">{formatInr(sm.total_tax_liability)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Total Paid</p>
          <p className="mt-1 text-base font-bold tabular-nums">{formatInr(sm.total_tax_paid)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Outstanding Liability</p>
          <p className="mt-1 text-base font-bold text-amber-700 tabular-nums">{formatInr(sm.outstanding_liability)}</p>
        </div>
      </div>

      {user?.is_admin && !user?.is_audit_user && (
        <form onSubmit={handleSave} className="grid grid-cols-2 gap-2.5 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-4">
          <div className="col-span-full text-xs font-bold text-slate-900">Configure / Record Statutory Obligation (Admin Only)</div>
          <select value={taxCategory} onChange={(e) => setTaxCategory(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
            <option value="PROFESSIONAL_TAX">PROFESSIONAL_TAX</option>
            <option value="STAMP_DUTY">STAMP_DUTY</option>
            <option value="STATUTORY_CESS">STATUTORY_CESS</option>
            <option value="OTHER_STATUTORY">OTHER_STATUTORY</option>
          </select>
          <input required type="text" value={taxType} onChange={(e) => setTaxType(e.target.value)} placeholder="Tax Type" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <select value={applicability} onChange={(e) => setApplicability(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
            <option value="APPLICABLE">APPLICABLE</option>
            <option value="EXEMPT">EXEMPT</option>
            <option value="NOT_APPLICABLE">NOT_APPLICABLE</option>
          </select>
          <input required type="text" value={taxPeriod} onChange={(e) => setTaxPeriod(e.target.value)} placeholder="YYYY-MM" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="number" step="0.01" value={base} onChange={(e) => setBase(e.target.value)} placeholder="Taxable Base" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="number" step="0.01" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="Rate %" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="number" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="Tax Amount (INR)" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <button type="submit" className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white">Save Obligation</button>
        </form>
      )}

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
              <tr>
                <th className="px-3 py-2.5">Category / Type</th>
                <th className="px-3 py-2.5">Applicability</th>
                <th className="px-3 py-2.5">Period</th>
                <th className="px-3 py-2.5 text-right">Taxable Base</th>
                <th className="px-3 py-2.5 text-right">Rate</th>
                <th className="px-3 py-2.5 text-right">Amount</th>
                <th className="px-3 py-2.5 text-right">Paid</th>
                <th className="px-3 py-2.5">Payment / Filing</th>
                <th className="px-3 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(data?.items || []).length === 0 ? (
                <tr><td colSpan={9} className="px-4 py-6 text-center text-slate-500">No statutory obligations recorded for this period.</td></tr>
              ) : (
                (data?.items || []).map((it: any) => (
                  <tr key={it.obligation_ref_id} className="hover:bg-slate-50">
                    <td className="px-3 py-2.5">
                      <div className="font-semibold text-slate-900">{it.tax_type}</div>
                      <div className="text-[10px] text-slate-500">{it.tax_category} · State {it.state_code}</div>
                    </td>
                    <td className="px-3 py-2.5">{statusLabel(it.applicability_status)}</td>
                    <td className="px-3 py-2.5 font-mono">{it.tax_period}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(it.taxable_base)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{it.tax_rate_percent}%</td>
                    <td className="px-3 py-2.5 text-right font-semibold tabular-nums">{formatInr(it.tax_amount)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(it.paid_amount)}</td>
                    <td className="px-3 py-2.5 text-[11px]">{statusLabel(it.payment_status)} / {statusLabel(it.filing_status)}</td>
                    <td className="px-3 py-2.5">
                      <span className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadgeClass(it.reconciliation_status)}`}>
                        {statusLabel(it.reconciliation_status)}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
