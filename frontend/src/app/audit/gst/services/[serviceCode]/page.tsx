"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Eye, RefreshCw, X } from "lucide-react";
import apiClient from "@/lib/api";
import { downloadAuditExport, formatInr, statusBadgeClass, statusLabel } from "@/lib/audit-api";

export default function ServiceWiseGstReportPage() {
  const params = useParams<{ serviceCode: string }>();
  const serviceCode = decodeURIComponent(String(params?.serviceCode || "DMT"));

  const [fy, setFy] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [vendor, setVendor] = useState("");
  const [gstin, setGstin] = useState("");
  const [invoiceNo, setInvoiceNo] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [gstRate, setGstRate] = useState("");
  const [placeOfSupply, setPlaceOfSupply] = useState("");

  const [report, setReport] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [drill, setDrill] = useState<any>(null);
  const [loadingDrill, setLoadingDrill] = useState(false);

  const loadReport = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const q: Record<string, string> = {};
      if (fy.trim()) q.financial_year = fy.trim();
      if (dateFrom) q.date_from = dateFrom;
      if (dateTo) q.date_to = dateTo;
      if (vendor.trim()) q.vendor = vendor.trim();
      if (gstin.trim()) q.gstin = gstin.trim();
      if (invoiceNo.trim()) q.invoice_number = invoiceNo.trim();
      if (statusFilter !== "ALL") q.status = statusFilter;
      if (gstRate.trim()) q.gst_rate = gstRate.trim();
      if (placeOfSupply.trim()) q.place_of_supply = placeOfSupply.trim();

      const res = await apiClient.get(`/api/v1/audit-portal/gst/service/${encodeURIComponent(serviceCode)}`, { params: q });
      setReport(res.data);
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to load service GST report.");
    } finally {
      setLoading(false);
    }
  }, [serviceCode, fy, dateFrom, dateTo, vendor, gstin, invoiceNo, statusFilter, gstRate, placeOfSupply]);

  useEffect(() => {
    loadReport();
  }, [loadReport]);

  const openDrillDown = async (txnRef: string) => {
    try {
      setLoadingDrill(true);
      const res = await apiClient.get(
        `/api/v1/audit-portal/gst/transaction/${encodeURIComponent(serviceCode)}/${encodeURIComponent(txnRef)}`
      );
      setDrill(res.data);
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to load transaction traceability.");
    } finally {
      setLoadingDrill(false);
    }
  };

  const s = report?.summary || {};
  const items = report?.items || [];

  const triggerExport = (fmt: "XLSX" | "CSV" | "PDF") =>
    downloadAuditExport({
      report_type: "GST_SERVICE",
      export_format: fmt,
      service_code: serviceCode,
      financial_year: fy || undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
      vendor: vendor || undefined,
      gstin: gstin || undefined,
    });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
        <div>
          <h2 className="text-lg font-bold text-slate-900">
            {report?.service?.service_name || serviceCode} — Independent GST Audit
          </h2>
          <p className="text-xs text-slate-500">
            SAC: <span className="font-mono">{report?.service?.sac_code || "997159"}</span>
            {" · "}FY: <span className="font-semibold text-slate-700">{report?.financial_year || "-"}</span>
            {" · "}Source Tables: <span className="font-mono">{(report?.source_tables || []).join(", ") || "DB"}</span>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => triggerExport("XLSX")}
            className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700 hover:bg-emerald-100"
          >
            Excel (.xlsx)
          </button>
          <button
            type="button"
            onClick={() => triggerExport("CSV")}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            CSV
          </button>
          <button
            type="button"
            onClick={() => triggerExport("PDF")}
            className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
          >
            PDF
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="grid grid-cols-2 gap-2.5 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs md:grid-cols-5">
        <input type="text" placeholder="FY (e.g. FY 2026-27)" value={fy} onChange={(e) => setFy(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input type="text" placeholder="Vendor" value={vendor} onChange={(e) => setVendor(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input type="text" placeholder="GSTIN" value={gstin} onChange={(e) => setGstin(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input type="text" placeholder="Invoice / Txn Ref" value={invoiceNo} onChange={(e) => setInvoiceNo(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
          <option value="ALL">All Txn Statuses</option>
          <option value="SUCCESS">SUCCESS</option>
          <option value="SETTLED">SETTLED</option>
          <option value="REVERSED">REVERSED</option>
          <option value="FAILED">FAILED</option>
          <option value="PENDING">PENDING</option>
        </select>
        <input type="number" step="0.01" placeholder="GST Rate %" value={gstRate} onChange={(e) => setGstRate(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input type="text" placeholder="Place of Supply (33)" value={placeOfSupply} onChange={(e) => setPlaceOfSupply(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <button type="button" onClick={loadReport} className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800">
          <RefreshCw className="h-3.5 w-3.5" /> Apply Filters
        </button>
      </div>

      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-800">{error}</div>}

      {/* Summary KPIs */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          { label: "Gross Value", val: formatInr(s.gross_transaction_value) },
          { label: "Taxable Value", val: formatInr(s.taxable_value) },
          { label: "Exempt Value", val: formatInr(s.exempt_value) },
          { label: "CGST / SGST / IGST", val: `${formatInr(s.cgst)} / ${formatInr(s.sgst)} / ${formatInr(s.igst)}`, small: true },
          { label: "Total GST (+Cess)", val: `${formatInr(s.total_gst)} (${formatInr(s.cess)})` },
          { label: "Invoices (OK / Rev)", val: `${s.invoice_count ?? 0} (${s.successful_transactions ?? 0}/${s.reversed_transactions ?? 0})` },
        ].map((k) => (
          <div key={k.label} className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-2xs">
            <p className="text-[11px] font-medium text-slate-500">{k.label}</p>
            <p className={`mt-1 font-bold text-slate-900 tabular-nums ${k.small ? "text-xs" : "text-sm"}`}>{loading ? "..." : k.val}</p>
          </div>
        ))}
      </div>

      {/* Transaction Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5">
          <span className="text-xs font-semibold text-slate-700">Transaction-Level GST Register ({items.length})</span>
          <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${statusBadgeClass(s.reconciliation_status)}`}>
            Overall: {statusLabel(s.reconciliation_status)}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
              <tr>
                <th className="px-3 py-2">Invoice / Ref</th>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Vendor / POS</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2 text-right">Gross</th>
                <th className="px-3 py-2 text-right">Taxable</th>
                <th className="px-3 py-2 text-right">Exempt</th>
                <th className="px-3 py-2 text-right">CGST</th>
                <th className="px-3 py-2 text-right">SGST</th>
                <th className="px-3 py-2 text-right">IGST</th>
                <th className="px-3 py-2 text-right">Total GST</th>
                <th className="px-3 py-2">Recon</th>
                <th className="px-3 py-2 text-right">Drill</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.length === 0 ? (
                <tr>
                  <td colSpan={13} className="px-4 py-8 text-center text-slate-500">
                    No records found for {serviceCode} under active filters.
                  </td>
                </tr>
              ) : (
                items.map((r: any) => (
                  <tr key={`${r.source_table}:${r.txn_ref}`} className="hover:bg-slate-50">
                    <td className="px-3 py-2 font-mono text-[11px]">
                      <div className="font-semibold text-slate-900">{r.invoice_number}</div>
                      <div className="text-[10px] text-slate-500">{r.txn_ref}</div>
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap text-[11px] text-slate-600">
                      {r.txn_date ? new Date(r.txn_date).toLocaleDateString("en-IN") : "-"}
                    </td>
                    <td className="px-3 py-2 text-[11px]">
                      <div className="font-medium text-slate-800">{r.vendor_name}</div>
                      <div className="text-[10px] text-slate-500">{r.gstin} · {r.place_of_supply}</div>
                    </td>
                    <td className="px-3 py-2 text-[11px] font-semibold">{r.status}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(r.gross_amount)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(r.taxable_value)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(r.exempt_value)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(r.cgst)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(r.sgst)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(r.igst)}</td>
                    <td className="px-3 py-2 text-right font-semibold tabular-nums">{formatInr(r.total_gst)}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadgeClass(r.reconciliation_status)}`}>
                        {statusLabel(r.reconciliation_status)}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right">
                      <button
                        type="button"
                        onClick={() => openDrillDown(r.txn_ref)}
                        className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                      >
                        <Eye className="h-3 w-3" /> Trace
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Traceability Modal */}
      {(drill || loadingDrill) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-5 shadow-2xl">
            <div className="mb-3 flex items-center justify-between border-b border-slate-200 pb-2">
              <h3 className="text-sm font-bold text-slate-900">End-to-End Audit Traceability</h3>
              <button type="button" onClick={() => setDrill(null)} className="rounded p-1 hover:bg-slate-100">
                <X className="h-4 w-4" />
              </button>
            </div>
            {loadingDrill ? (
              <p className="py-8 text-center text-xs text-slate-500">Loading traceability chain...</p>
            ) : (
              <div className="space-y-4 text-xs">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="font-bold text-slate-900">1. Source Transaction ({drill.transaction?.source_table})</p>
                  <p className="mt-1 font-mono text-[11px]">
                    Ref: {drill.transaction?.txn_ref} · Status: {drill.transaction?.status} · Gross: {formatInr(drill.transaction?.gross_amount)}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="font-bold text-slate-900">2. Invoice &amp; Tax Calculation</p>
                  <p className="mt-1">
                    Invoice: {drill.invoice?.invoice_number} · Taxable: {formatInr(drill.invoice?.taxable_value)} · Total GST: {formatInr(drill.invoice?.total_gst)}
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="font-bold text-slate-900">3. Return Filings &amp; Audit Observations</p>
                  <p className="mt-1 text-slate-600">
                    Filings matched: {(drill.return_filings || []).length} · Observations linked: {(drill.observations || []).length}
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
