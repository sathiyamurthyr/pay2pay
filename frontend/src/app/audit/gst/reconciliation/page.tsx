"use client";

import React, { useCallback, useEffect, useState } from "react";
import apiClient from "@/lib/api";
import { useAuditPortal } from "@/components/audit/AuditPortalShell";
import { downloadAuditExport, formatInr, statusBadgeClass, statusLabel } from "@/lib/audit-api";

export default function GstReconciliationPage() {
  const { user } = useAuditPortal();
  const [fy, setFy] = useState("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);

  // Admin filing entry state
  const [taxPeriod, setTaxPeriod] = useState(new Date().toISOString().slice(0, 7));
  const [serviceCode, setServiceCode] = useState("ALL");
  const [returnType, setReturnType] = useState("GSTR3B");
  const [booksOut, setBooksOut] = useState("0");
  const [booksItc, setBooksItc] = useState("0");
  const [retOut, setRetOut] = useState("0");
  const [paidCash, setPaidCash] = useState("0");
  const [paidItc, setPaidItc] = useState("0");
  const [arn, setArn] = useState("");

  const load = useCallback(async () => {
    try {
      setLoading(true);
      const res = await apiClient.get("/api/v1/audit-portal/gst/reconciliation", {
        params: fy ? { financial_year: fy } : undefined,
      });
      setData(res.data);
    } finally {
      setLoading(false);
    }
  }, [fy]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSaveFiling = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiClient.post("/api/v1/audit-portal/gst/filings", {
        financial_year: data?.financial_year || "FY 2026-27",
        tax_period: taxPeriod,
        service_code: serviceCode,
        return_type: returnType,
        books_output_gst: parseFloat(booksOut || "0"),
        books_itc_eligible: parseFloat(booksItc || "0"),
        return_output_gst: parseFloat(retOut || "0"),
        tax_paid_cash: parseFloat(paidCash || "0"),
        tax_paid_itc: parseFloat(paidItc || "0"),
        filing_status: "FILED",
        arn_reference: arn || undefined,
      });
      setMsg("GST return filing recorded and reconciliation recalculated.");
      load();
    } catch (err: any) {
      setMsg(err?.response?.data?.detail || "Failed to save GST filing record.");
    }
  };

  const sm = data?.summary || {};
  const items = data?.items || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
        <div>
          <h2 className="text-lg font-bold text-slate-900">GST Reconciliation (Books vs Returns vs Tax Payments)</h2>
          <p className="text-xs text-slate-500">
            Net Payable accounts for Output GST, Reversals, Eligible ITC, and Adjustments. Unfiled periods show Pending Verification.
          </p>
        </div>
        <div className="flex gap-2">
          <input
            type="text"
            placeholder="FY filter (optional)"
            value={fy}
            onChange={(e) => setFy(e.target.value)}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
          />
          <button
            type="button"
            onClick={() => downloadAuditExport({ report_type: "GST_RECONCILIATION", export_format: "XLSX", financial_year: fy || undefined })}
            className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700"
          >
            Export XLSX
          </button>
          <button
            type="button"
            onClick={() => downloadAuditExport({ report_type: "GST_RECONCILIATION", export_format: "PDF", financial_year: fy || undefined })}
            className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700"
          >
            Export PDF
          </button>
        </div>
      </div>

      {msg && <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">{msg}</div>}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Books Output GST</p>
          <p className="mt-1 text-base font-bold tabular-nums">{formatInr(sm.books_output_gst)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Eligible Input ITC</p>
          <p className="mt-1 text-base font-bold tabular-nums">{formatInr(sm.eligible_itc)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Net GST Payable</p>
          <p className="mt-1 text-base font-bold tabular-nums">{formatInr(sm.net_gst_payable)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Reconciled / Pending / Mismatch</p>
          <p className="mt-1 text-sm font-bold text-slate-900">
            {sm.reconciled ?? 0} / {sm.pending ?? 0} / {sm.mismatch ?? 0}
          </p>
        </div>
      </div>

      {user?.is_admin && !user?.is_audit_user && (
        <form onSubmit={handleSaveFiling} className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs md:grid-cols-5">
          <div className="col-span-full text-xs font-bold text-slate-900">Record GST Return Filing / Tax Paid (Admin Only)</div>
          <input type="text" value={taxPeriod} onChange={(e) => setTaxPeriod(e.target.value)} placeholder="YYYY-MM" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="text" value={serviceCode} onChange={(e) => setServiceCode(e.target.value)} placeholder="Service or ALL" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <select value={returnType} onChange={(e) => setReturnType(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
            <option value="GSTR3B">GSTR-3B</option>
            <option value="GSTR1">GSTR-1</option>
            <option value="GSTR2B">GSTR-2B (ITC)</option>
            <option value="PMT06">PMT-06</option>
          </select>
          <input type="number" step="0.01" value={booksOut} onChange={(e) => setBooksOut(e.target.value)} placeholder="Books Output GST" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="number" step="0.01" value={booksItc} onChange={(e) => setBooksItc(e.target.value)} placeholder="Books Eligible ITC" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="number" step="0.01" value={retOut} onChange={(e) => setRetOut(e.target.value)} placeholder="Return Output GST" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="number" step="0.01" value={paidCash} onChange={(e) => setPaidCash(e.target.value)} placeholder="Tax Paid Cash" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="number" step="0.01" value={paidItc} onChange={(e) => setPaidItc(e.target.value)} placeholder="Tax Paid ITC" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input type="text" value={arn} onChange={(e) => setArn(e.target.value)} placeholder="ARN Reference" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <button type="submit" className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800">
            Save Filing Record
          </button>
        </form>
      )}

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
              <tr>
                <th className="px-3 py-2.5">Period</th>
                <th className="px-3 py-2.5">Service / Return</th>
                <th className="px-3 py-2.5 text-right">Books GST</th>
                <th className="px-3 py-2.5 text-right">Eligible ITC</th>
                <th className="px-3 py-2.5 text-right">Net Payable</th>
                <th className="px-3 py-2.5 text-right">Return GST</th>
                <th className="px-3 py-2.5 text-right">Total Paid</th>
                <th className="px-3 py-2.5 text-right">Variance</th>
                <th className="px-3 py-2.5">Filing</th>
                <th className="px-3 py-2.5">Recon Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr><td colSpan={10} className="px-4 py-6 text-center text-slate-500">Loading GST reconciliation...</td></tr>
              ) : items.length === 0 ? (
                <tr><td colSpan={10} className="px-4 py-6 text-center text-slate-500">No periods found.</td></tr>
              ) : (
                items.map((r: any, idx: number) => (
                  <tr key={`${r.tax_period}-${r.service_code}-${idx}`} className="hover:bg-slate-50">
                    <td className="px-3 py-2.5 font-mono font-semibold">{r.tax_period}</td>
                    <td className="px-3 py-2.5">{r.service_code} · {r.return_type}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(r.books_output_gst)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(r.books_itc_eligible)}</td>
                    <td className="px-3 py-2.5 text-right font-semibold tabular-nums">{formatInr(r.net_gst_payable_books)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">
                      {r.return_output_gst === null ? <span className="text-slate-400">Not Available</span> : formatInr(r.return_output_gst)}
                    </td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(r.total_tax_paid)}</td>
                    <td className="px-3 py-2.5 text-right font-semibold tabular-nums">{formatInr(r.variance_amount)}</td>
                    <td className="px-3 py-2.5">{statusLabel(r.filing_status)}</td>
                    <td className="px-3 py-2.5">
                      <span className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadgeClass(r.reconciliation_status)}`}>
                        {statusLabel(r.reconciliation_status)}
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
