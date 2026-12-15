"use client";

import React, { useCallback, useEffect, useState } from "react";
import apiClient from "@/lib/api";
import { useAuditPortal } from "@/components/audit/AuditPortalShell";
import { downloadAuditExport, formatInr, statusBadgeClass, statusLabel } from "@/lib/audit-api";

export default function TdsAuditPage() {
  const { user } = useAuditPortal();
  const [fy, setFy] = useState("");
  const [quarter, setQuarter] = useState("ALL");
  const [tab, setTab] = useState<"service" | "vendor" | "section" | "deductions" | "deposits">("deductions");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);

  const [challanNo, setChallanNo] = useState("");
  const [challanSec, setChallanSec] = useState("194H");
  const [challanQ, setChallanQ] = useState("Q3");
  const [challanAmt, setChallanAmt] = useState("");
  const [challanDate, setChallanDate] = useState(new Date().toISOString().slice(0, 10));

  const load = useCallback(async () => {
    try {
      setLoading(true);
      const params: Record<string, string> = {};
      if (fy.trim()) params.financial_year = fy.trim();
      if (quarter !== "ALL") params.quarter = quarter;
      const res = await apiClient.get("/api/v1/audit-portal/tds/summary", { params });
      setData(res.data);
    } finally {
      setLoading(false);
    }
  }, [fy, quarter]);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreateChallan = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiClient.post("/api/v1/audit-portal/tds/challans", {
        challan_no: challanNo,
        deposit_date: challanDate,
        section_code: challanSec,
        financial_year: data?.financial_year || "FY 2026-27",
        quarter: challanQ,
        total_tds_amount: parseFloat(challanAmt || "0"),
        return_form: "26Q",
        return_status: "FILED",
      });
      setMsg("TDS Challan 281 deposit recorded.");
      setChallanNo("");
      setChallanAmt("");
      load();
    } catch (err: any) {
      setMsg(err?.response?.data?.detail || "Failed to record TDS challan.");
    }
  };

  const sm = data?.summary || {};

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Independent TDS Audit &amp; Registers</h2>
          <p className="text-xs text-slate-500">
            Service-wise, vendor-wise, and section-wise TDS deductions vs Challan 281 deposits ({data?.financial_year || "-"}).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input type="text" placeholder="FY (e.g. FY 2026-27)" value={fy} onChange={(e) => setFy(e.target.value)} className="w-36 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <select value={quarter} onChange={(e) => setQuarter(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
            <option value="ALL">All Quarters</option>
            <option value="Q1">Q1 (Apr-Jun)</option>
            <option value="Q2">Q2 (Jul-Sep)</option>
            <option value="Q3">Q3 (Oct-Dec)</option>
            <option value="Q4">Q4 (Jan-Mar)</option>
          </select>
          <button
            type="button"
            onClick={() => downloadAuditExport({ report_type: "TDS_SUMMARY", export_format: "XLSX", financial_year: fy || undefined, quarter: quarter !== "ALL" ? quarter : undefined })}
            className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700"
          >
            Export XLSX
          </button>
          <button
            type="button"
            onClick={() => downloadAuditExport({ report_type: "TDS_SUMMARY", export_format: "PDF", financial_year: fy || undefined, quarter: quarter !== "ALL" ? quarter : undefined })}
            className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700"
          >
            Export PDF
          </button>
        </div>
      </div>

      {msg && <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">{msg}</div>}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Total TDS Deducted</p>
          <p className="mt-1 text-base font-bold tabular-nums">{formatInr(sm.tds_deducted)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Total TDS Deposited</p>
          <p className="mt-1 text-base font-bold tabular-nums">{formatInr(sm.tds_deposited)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Outstanding TDS Payable</p>
          <p className="mt-1 text-base font-bold text-amber-700 tabular-nums">{formatInr(sm.outstanding_tds)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs text-slate-500">Reconciliation Status</p>
          <span className={`mt-1.5 inline-block rounded-full border px-2.5 py-0.5 text-xs font-semibold ${statusBadgeClass(sm.reconciliation_status)}`}>
            {statusLabel(sm.reconciliation_status)}
          </span>
        </div>
      </div>

      {user?.is_admin && !user?.is_audit_user && (
        <form onSubmit={handleCreateChallan} className="grid grid-cols-2 gap-2.5 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-6">
          <div className="col-span-full text-xs font-bold text-slate-900">Record TDS Challan Deposit (Challan 281 — Admin Only)</div>
          <input required type="text" value={challanNo} onChange={(e) => setChallanNo(e.target.value)} placeholder="Challan No" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input required type="text" value={challanSec} onChange={(e) => setChallanSec(e.target.value)} placeholder="Section (194H)" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <select value={challanQ} onChange={(e) => setChallanQ(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
            <option value="Q1">Q1</option>
            <option value="Q2">Q2</option>
            <option value="Q3">Q3</option>
            <option value="Q4">Q4</option>
          </select>
          <input required type="number" step="0.01" value={challanAmt} onChange={(e) => setChallanAmt(e.target.value)} placeholder="TDS Amount" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <input required type="date" value={challanDate} onChange={(e) => setChallanDate(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
          <button type="submit" className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white">Add Challan</button>
        </form>
      )}

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2 text-xs font-semibold">
        {[
          { id: "deductions", label: "Deduction Register" },
          { id: "deposits", label: "Deposit Register & 26Q Return" },
          { id: "service", label: "Service-Wise TDS" },
          { id: "vendor", label: "Vendor-Wise TDS" },
          { id: "section", label: "Section-Wise TDS" },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as any)}
            className={`rounded-lg px-3 py-1.5 ${
              tab === t.id ? "bg-slate-900 text-white" : "bg-white text-slate-600 hover:bg-slate-100"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="overflow-x-auto">
          {tab === "deductions" && (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
                <tr>
                  <th className="px-3 py-2">Ref / Date</th>
                  <th className="px-3 py-2">Service</th>
                  <th className="px-3 py-2">Vendor / PAN</th>
                  <th className="px-3 py-2">Section</th>
                  <th className="px-3 py-2 text-right">Gross</th>
                  <th className="px-3 py-2 text-right">Rate</th>
                  <th className="px-3 py-2 text-right">Deducted</th>
                  <th className="px-3 py-2 text-right">Deposited</th>
                  <th className="px-3 py-2 text-right">Outstanding</th>
                  <th className="px-3 py-2">Challan / 26Q</th>
                  <th className="px-3 py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loading ? (
                  <tr><td colSpan={11} className="px-4 py-6 text-center text-slate-500">Loading TDS register...</td></tr>
                ) : (data?.deduction_register || []).length === 0 ? (
                  <tr><td colSpan={11} className="px-4 py-6 text-center text-slate-500">No TDS deductions found.</td></tr>
                ) : (
                  (data?.deduction_register || []).map((r: any, i: number) => (
                    <tr key={`${r.source_txn_ref}-${i}`} className="hover:bg-slate-50">
                      <td className="px-3 py-2 font-mono text-[11px]">
                        <div>{r.source_txn_ref}</div>
                        <div className="text-[10px] text-slate-500">{r.deduction_date}</div>
                      </td>
                      <td className="px-3 py-2">{r.service_code}</td>
                      <td className="px-3 py-2">
                        <div className="font-medium">{r.vendor_name}</div>
                        <div className="text-[10px] text-slate-500">{r.vendor_pan}</div>
                      </td>
                      <td className="px-3 py-2 font-mono">{r.section_code}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{formatInr(r.gross_payment_amount)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{r.tds_rate_percent}%</td>
                      <td className="px-3 py-2 text-right font-semibold tabular-nums">{formatInr(r.tds_deducted)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{formatInr(r.tds_deposited)}</td>
                      <td className="px-3 py-2 text-right font-semibold text-amber-700 tabular-nums">{formatInr(r.outstanding_tds)}</td>
                      <td className="px-3 py-2 text-[11px]">{r.challan_reference || "Pending"} · {statusLabel(r.quarterly_return_status)}</td>
                      <td className="px-3 py-2">
                        <span className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadgeClass(r.reconciliation_status)}`}>
                          {statusLabel(r.reconciliation_status)}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          )}

          {tab === "deposits" && (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
                <tr>
                  <th className="px-3 py-2">Challan No</th>
                  <th className="px-3 py-2">Deposit Date</th>
                  <th className="px-3 py-2">Section / Qtr</th>
                  <th className="px-3 py-2 text-right">TDS Deposited</th>
                  <th className="px-3 py-2 text-right">Interest / Penalty</th>
                  <th className="px-3 py-2">Return Form</th>
                  <th className="px-3 py-2">Return Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data?.deposit_register || []).map((c: any) => (
                  <tr key={c.challan_ref_id} className="hover:bg-slate-50">
                    <td className="px-3 py-2 font-mono font-semibold">{c.challan_no}</td>
                    <td className="px-3 py-2">{c.deposit_date}</td>
                    <td className="px-3 py-2">{c.section_code} · {c.quarter}</td>
                    <td className="px-3 py-2 text-right font-semibold tabular-nums">{formatInr(c.total_tds_amount)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr((c.interest_amount || 0) + (c.penalty_amount || 0))}</td>
                    <td className="px-3 py-2">{c.return_form}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadgeClass(c.return_status)}`}>
                        {statusLabel(c.return_status)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {(tab === "service" || tab === "vendor" || tab === "section") && (
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
                <tr>
                  <th className="px-4 py-2">{tab === "service" ? "Service" : tab === "vendor" ? "Vendor" : "TDS Section"}</th>
                  <th className="px-3 py-2 text-right">Count</th>
                  <th className="px-3 py-2 text-right">Gross Payment</th>
                  <th className="px-3 py-2 text-right">TDS Deducted</th>
                  <th className="px-3 py-2 text-right">TDS Deposited</th>
                  <th className="px-4 py-2 text-right">Outstanding</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data?.[tab === "service" ? "service_wise" : tab === "vendor" ? "vendor_wise" : "section_wise"] || []).map((row: any) => (
                  <tr key={row.key} className="hover:bg-slate-50">
                    <td className="px-4 py-2 font-semibold">{row.key}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{row.count}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(row.gross_payment_amount)}</td>
                    <td className="px-3 py-2 text-right font-semibold tabular-nums">{formatInr(row.tds_deducted)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(row.tds_deposited)}</td>
                    <td className="px-4 py-2 text-right font-semibold text-amber-700 tabular-nums">{formatInr(row.outstanding_tds)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
