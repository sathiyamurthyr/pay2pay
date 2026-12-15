"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Camera, RefreshCw } from "lucide-react";
import apiClient from "@/lib/api";
import { downloadAuditExport, formatInr, statusBadgeClass, statusLabel } from "@/lib/audit-api";

export default function AuditDashboardPage() {
  const [fy, setFy] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);
  const [snapBusy, setSnapBusy] = useState(false);

  const loadDashboard = useCallback(async () => {
    try {
      setLoading(true);
      const params: Record<string, string> = {};
      if (fy.trim()) params.financial_year = fy.trim();
      if (dateFrom) params.date_from = dateFrom;
      if (dateTo) params.date_to = dateTo;
      const res = await apiClient.get("/api/v1/audit-portal/dashboard", { params });
      setData(res.data);
    } catch (err: any) {
      setMsg({ type: "err", text: err?.response?.data?.detail || "Failed to load audit dashboard." });
    } finally {
      setLoading(false);
    }
  }, [fy, dateFrom, dateTo]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const handleCreateSnapshot = async () => {
    try {
      setSnapBusy(true);
      const res = await apiClient.post("/api/v1/audit-portal/snapshots", {
        snapshot_type: "DASHBOARD",
        financial_year: data?.financial_year || undefined,
      });
      setMsg({
        type: "ok",
        text: `Frozen historical snapshot ${res.data?.snapshot_code} (SHA-256: ${String(res.data?.data_hash || "").slice(0, 12)}...).`,
      });
    } catch (err: any) {
      setMsg({ type: "err", text: err?.response?.data?.detail || "Failed to capture snapshot." });
    } finally {
      setSnapBusy(false);
    }
  };

  const kpis = data?.kpis || {};
  const indicators = data?.status_indicators || {};
  const services = data?.service_wise_comparison || [];

  return (
    <div className="space-y-6">
      {/* Header & Filters */}
      <div className="flex flex-col justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs md:flex-row md:items-end">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Audit Executive Dashboard</h2>
          <p className="text-xs text-slate-500">
            Period: <span className="font-semibold text-slate-700">{data?.reporting_period || "Current FY"}</span>
            {" · "}FY: <span className="font-semibold text-slate-700">{data?.financial_year || "-"}</span>
            {" · "}Freshness:{" "}
            <span className="font-mono text-slate-700">
              {data?.data_freshness ? new Date(data.data_freshness).toLocaleString("en-IN") : "-"}
            </span>
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <div>
            <label className="block text-[11px] font-medium text-slate-500">Financial Year</label>
            <input
              type="text"
              value={fy}
              onChange={(e) => setFy(e.target.value)}
              placeholder="e.g. FY 2026-27"
              className="w-32 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="block text-[11px] font-medium text-slate-500">From</label>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            />
          </div>
          <div>
            <label className="block text-[11px] font-medium text-slate-500">To</label>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            />
          </div>
          <button
            type="button"
            onClick={loadDashboard}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
          <button
            type="button"
            onClick={handleCreateSnapshot}
            disabled={snapBusy || loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Camera className="h-3.5 w-3.5" /> Freeze Snapshot
          </button>
          <button
            type="button"
            onClick={() => downloadAuditExport({ report_type: "DASHBOARD", export_format: "XLSX", financial_year: fy || undefined })}
            className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100"
          >
            Export XLSX
          </button>
        </div>
      </div>

      {msg && (
        <div
          className={`rounded-lg border px-4 py-2.5 text-xs ${
            msg.type === "ok"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-800"
          }`}
        >
          {msg.text}
        </div>
      )}

      {/* Three Distinct Obligation Status Indicators */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        {[
          { label: "GST Compliance Status", status: indicators.gst, href: "/audit/gst/reconciliation" },
          { label: "TDS Compliance Status", status: indicators.tds, href: "/audit/tds" },
          { label: "Other Statutory Taxes Status", status: indicators.other_taxes, href: "/audit/other-taxes" },
        ].map((card) => (
          <Link
            key={card.label}
            href={card.href}
            className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-2xs transition hover:border-slate-300"
          >
            <div>
              <p className="text-xs font-medium text-slate-500">{card.label}</p>
              <span className={`mt-1 inline-block rounded-full border px-2.5 py-0.5 text-xs font-semibold ${statusBadgeClass(card.status)}`}>
                {statusLabel(card.status)}
              </span>
            </div>
            <ArrowRight className="h-4 w-4 text-slate-400" />
          </Link>
        ))}
      </div>

      {/* Summary KPI Grid */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Total Taxable Turnover", val: formatInr(kpis.total_taxable_turnover) },
          { label: "Total Exempt Turnover", val: formatInr(kpis.total_exempt_turnover) },
          { label: "Total GST Collected", val: formatInr(kpis.total_gst_collected) },
          {
            label: "CGST / SGST / IGST",
            val: `${formatInr(kpis.cgst)} / ${formatInr(kpis.sgst)} / ${formatInr(kpis.igst)}`,
            small: true,
          },
          { label: "Total Eligible ITC", val: formatInr(kpis.total_eligible_itc) },
          { label: "TDS Deducted vs Deposited", val: `${formatInr(kpis.tds_deducted)} / ${formatInr(kpis.tds_deposited)}`, small: true },
          { label: "Outstanding Tax Liabilities", val: formatInr(kpis.outstanding_tax_liabilities), highlight: (kpis.outstanding_tax_liabilities || 0) > 0 },
          {
            label: "Unreconciled / Discrepancies",
            val: `${kpis.unreconciled_transactions ?? 0} Unreconciled · ${kpis.audit_discrepancies ?? 0} Mismatches`,
            highlight: (kpis.audit_discrepancies || 0) > 0,
            small: true,
          },
        ].map((k) => (
          <div key={k.label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
            <p className="text-xs font-medium text-slate-500">{k.label}</p>
            <p
              className={`mt-1.5 font-bold tabular-nums ${k.small ? "text-sm" : "text-lg"} ${
                k.highlight ? "text-amber-700" : "text-slate-900"
              }`}
            >
              {loading ? "..." : k.val}
            </p>
          </div>
        ))}
      </div>

      {/* Service-Wise Tax Comparison */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900">Service-Wise Tax &amp; Reconciliation Comparison</h3>
            <p className="text-xs text-slate-500">Click any service to open its dedicated GST audit report.</p>
          </div>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
              <tr>
                <th className="px-4 py-2.5">Service</th>
                <th className="px-3 py-2.5 text-right">Txns</th>
                <th className="px-3 py-2.5 text-right">Gross Volume</th>
                <th className="px-3 py-2.5 text-right">Taxable Value</th>
                <th className="px-3 py-2.5 text-right">CGST</th>
                <th className="px-3 py-2.5 text-right">SGST</th>
                <th className="px-3 py-2.5 text-right">IGST</th>
                <th className="px-3 py-2.5 text-right">Total GST</th>
                <th className="px-3 py-2.5 text-right">TDS</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-4 py-2.5 text-right">Report</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {services.map((s: any) => (
                <tr key={s.service_code} className="hover:bg-slate-50">
                  <td className="px-4 py-2.5 font-semibold text-slate-900">
                    {s.service_name}
                    <div className="text-[10px] font-normal text-slate-500">
                      {s.service_code} · SAC {s.sac_code}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{s.total_transactions}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(s.gross_transaction_value)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(s.taxable_value)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(s.cgst)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(s.sgst)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(s.igst)}</td>
                  <td className="px-3 py-2.5 text-right font-semibold tabular-nums">{formatInr(s.total_gst)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{formatInr(s.tds_amount)}</td>
                  <td className="px-3 py-2.5">
                    <span className={`inline-block rounded-full border px-2 py-0.5 text-[11px] font-semibold ${statusBadgeClass(s.reconciliation_status)}`}>
                      {statusLabel(s.reconciliation_status)}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <Link
                      href={`/audit/gst/services/${encodeURIComponent(s.service_code)}`}
                      className="font-semibold text-amber-700 hover:underline"
                    >
                      Open Report
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
