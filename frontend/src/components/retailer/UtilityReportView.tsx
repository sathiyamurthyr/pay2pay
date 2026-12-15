"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  extractUtilityError,
  utilityBbpsApi,
  type UtilityBiller,
  type UtilityCategory,
  type UtilityReportSummary,
  type UtilityTransactionRecord,
} from "@/services/utility-bbps-api";
import { UtilityBillerLogo } from "@/components/retailer/UtilityBillerLogo";
import {
  CheckCircle2,
  Clock,
  Download,
  ExternalLink,
  Eye,
  FileSpreadsheet,
  Printer,
  RefreshCw,
  RotateCcw,
  Search,
  X,
  XCircle,
} from "lucide-react";

const inr = (v?: number | null) =>
  `₹${Number(v || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

function statusBadge(txn: UtilityTransactionRecord) {
  const st = txn.reversal_status === "REVERSED" ? "REVERSED" : (txn.bbps_status || "PENDING").toUpperCase();
  if (st === "SUCCESS") return { label: "SUCCESS", cls: "bg-emerald-50 text-emerald-700 border-emerald-200" };
  if (st === "PENDING" || st === "INITIATED") return { label: "PENDING", cls: "bg-amber-50 text-amber-800 border-amber-200" };
  if (st === "REVERSED") return { label: "REVERSED", cls: "bg-[#FFF4E8] text-[#B85C00] border-[#FF9933]/40" };
  return { label: st || "FAILED", cls: "bg-rose-50 text-rose-700 border-rose-200" };
}

export interface UtilityReportViewProps {
  categories: UtilityCategory[];
  billers: UtilityBiller[];
  refreshTrigger?: number;
  onWalletUpdated?: () => void;
  onPrintReceipt: (txn: UtilityTransactionRecord) => void;
}

export function UtilityReportView({
  categories,
  billers,
  refreshTrigger = 0,
  onWalletUpdated,
  onPrintReceipt,
}: UtilityReportViewProps) {
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [categoryCode, setCategoryCode] = useState("ALL");
  const [billerId, setBillerId] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [items, setItems] = useState<UtilityTransactionRecord[]>([]);
  const [summary, setSummary] = useState<UtilityReportSummary>({
    total_transactions: 0,
    successful: 0,
    failed: 0,
    pending: 0,
    reversed: 0,
    total_bill_amount: 0,
    total_charges: 0,
    total_wallet_debit: 0,
  });

  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [exportingFmt, setExportingFmt] = useState<string | null>(null);
  const [detailTxn, setDetailTxn] = useState<UtilityTransactionRecord | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const filteredBillers = useMemo(
    () =>
      categoryCode === "ALL"
        ? billers
        : billers.filter((b) => b.category_code === categoryCode),
    [billers, categoryCode]
  );

  const loadReport = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await utilityBbpsApi.listTransactions({
        category_code: categoryCode !== "ALL" ? categoryCode : undefined,
        biller_id: billerId !== "ALL" ? billerId : undefined,
        status: statusFilter !== "ALL" ? statusFilter : undefined,
        search: search.trim() || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      setItems(data.items || []);
      setSummary(data.summary);
    } catch (err) {
      setErrorMsg(extractUtilityError(err, "Failed to load Utility Transaction Report."));
    } finally {
      setLoading(false);
    }
  }, [billerId, categoryCode, dateFrom, dateTo, search, statusFilter]);

  useEffect(() => {
    loadReport();
  }, [loadReport, refreshTrigger]);

  const handleSyncStatus = async (orderId: string) => {
    setSyncingId(orderId);
    try {
      await utilityBbpsApi.checkStatus(orderId);
      await loadReport();
      onWalletUpdated?.();
    } catch (err) {
      setErrorMsg(extractUtilityError(err, "Unable to sync transaction status."));
    } finally {
      setSyncingId(null);
    }
  };

  const handleOpenDetail = async (row: UtilityTransactionRecord) => {
    setDetailTxn(row);
    setLoadingDetail(true);
    try {
      const res = await utilityBbpsApi.getTransactionDetail(row.order_id);
      if (res.transaction) setDetailTxn(res.transaction);
    } catch {
      // keep initial row snapshot
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleExport = async (fmt: "csv" | "xlsx") => {
    setExportingFmt(fmt);
    try {
      await utilityBbpsApi.downloadReport(fmt, {
        category_code: categoryCode !== "ALL" ? categoryCode : undefined,
        biller_id: billerId !== "ALL" ? billerId : undefined,
        status: statusFilter !== "ALL" ? statusFilter : undefined,
        search: search.trim() || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
    } catch (err) {
      setErrorMsg(extractUtilityError(err, `Failed to export ${fmt.toUpperCase()} report.`));
    } finally {
      setExportingFmt(null);
    }
  };

  const resetFilters = () => {
    setDateFrom("");
    setDateTo("");
    setCategoryCode("ALL");
    setBillerId("ALL");
    setStatusFilter("ALL");
    setSearch("");
  };

  return (
    <div className="space-y-5">
      {/* Summary KPI Grid (mirrors Recharge / Ledger Report structure) */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
        {[
          { label: "Total Txns", value: summary.total_transactions, cls: "bg-white border-slate-200 text-slate-900" },
          { label: "Successful", value: summary.successful, cls: "bg-emerald-50/70 border-emerald-200 text-emerald-800" },
          { label: "Pending", value: summary.pending, cls: "bg-amber-50/70 border-amber-200 text-amber-800" },
          { label: "Failed", value: summary.failed, cls: "bg-rose-50/70 border-rose-200 text-rose-800" },
          { label: "Reversed", value: summary.reversed, cls: "bg-[#FFF4E8] border-[#FF9933]/40 text-[#9A4D00]" },
          { label: "Total Bill Amt", value: inr(summary.total_bill_amount), cls: "bg-white border-[#E6E1E4] text-[#1E1B1C]" },
          { label: "Total Charges", value: inr(summary.total_charges), cls: "bg-white border-[#E6E1E4] text-[#1E1B1C]" },
          { label: "Total Wallet Debit", value: inr(summary.total_wallet_debit), cls: "bg-[#FAF8F9] border-[#A20A3A]/30 text-[#A20A3A]" },
        ].map((k) => (
          <div key={k.label} className={`rounded-xl border px-3.5 py-2.5 ${k.cls}`}>
            <p className="text-[11px] font-semibold opacity-75">{k.label}</p>
            <p className="text-base font-bold mt-0.5 tabular-nums">{k.value}</p>
          </div>
        ))}
      </div>

      {/* Filters & Export Toolbar */}
      <div className="ent-card p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-900">Utility Bill Payment Report</h2>
            <p className="text-xs text-slate-500">
              Scoped automatically to your authenticated company and retailer account.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/retailer/reports/transactions?service=BBPS"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <ExternalLink className="w-3.5 h-3.5" /> Full Ledger Report
            </Link>
            <button
              type="button"
              disabled={exportingFmt !== null}
              onClick={() => handleExport("csv")}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              {exportingFmt === "csv" ? "Exporting..." : "CSV"}
            </button>
            <button
              type="button"
              disabled={exportingFmt !== null}
              onClick={() => handleExport("xlsx")}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#A20A3A] text-white text-xs font-semibold hover:bg-[#880830] disabled:opacity-50"
            >
              <FileSpreadsheet className="w-3.5 h-3.5" />
              {exportingFmt === "xlsx" ? "Exporting..." : "Excel (.xlsx)"}
            </button>
            <button
              type="button"
              onClick={loadReport}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
          <input
            type="date"
            aria-label="From Date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            className="ent-input text-xs"
          />
          <input
            type="date"
            aria-label="To Date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="ent-input text-xs"
          />
          <select
            aria-label="Service Category Filter"
            value={categoryCode}
            onChange={(e) => {
              setCategoryCode(e.target.value);
              setBillerId("ALL");
            }}
            className="ent-input text-xs"
          >
            <option value="ALL">All Utility Categories</option>
            {categories.map((c) => (
              <option key={c.category_code} value={c.category_code}>
                {c.category_name}
              </option>
            ))}
          </select>
          <select
            aria-label="Biller Filter"
            value={billerId}
            onChange={(e) => setBillerId(e.target.value)}
            className="ent-input text-xs"
          >
            <option value="ALL">All Billers</option>
            {filteredBillers.map((b) => (
              <option key={`${b.category_code}-${b.biller_id}`} value={b.biller_id}>
                {b.biller_name}
              </option>
            ))}
          </select>
          <select
            aria-label="Status Filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="ent-input text-xs"
          >
            <option value="ALL">All Statuses</option>
            <option value="SUCCESS">Success</option>
            <option value="PENDING">Pending</option>
            <option value="FAILED">Failed</option>
            <option value="REVERSED">Reversed</option>
          </select>
          <div className="flex gap-1.5">
            <div className="relative flex-1">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
              <input
                type="text"
                placeholder="Order ID / Ref / Bill No"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="ent-input text-xs pl-8"
              />
            </div>
            <button
              type="button"
              onClick={resetFilters}
              title="Reset Filters"
              className="px-2.5 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {errorMsg && (
        <div className="p-3 rounded-xl border border-rose-200 bg-rose-50 text-xs text-rose-800">
          {errorMsg}
        </div>
      )}

      {/* Report Table */}
      <div className="ent-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left whitespace-nowrap">
            <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200">
              <tr>
                <th className="px-3 py-2.5">Date</th>
                <th className="px-3 py-2.5">Transaction ID</th>
                <th className="px-3 py-2.5">Company</th>
                <th className="px-3 py-2.5">Retailer</th>
                <th className="px-3 py-2.5">Category</th>
                <th className="px-3 py-2.5">Biller</th>
                <th className="px-3 py-2.5">Customer Ref</th>
                <th className="px-3 py-2.5">Bill No</th>
                <th className="px-3 py-2.5 text-right">Bill Amt</th>
                <th className="px-3 py-2.5 text-right">Charges</th>
                <th className="px-3 py-2.5 text-right">Tax</th>
                <th className="px-3 py-2.5 text-right">Total</th>
                <th className="px-3 py-2.5 text-right">Commission</th>
                <th className="px-3 py-2.5 text-right">Retailer Debit</th>
                <th className="px-3 py-2.5">Provider Ref</th>
                <th className="px-3 py-2.5">Txn Status</th>
                <th className="px-3 py-2.5">Payment Status</th>
                <th className="px-3 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={18} className="px-4 py-8 text-center text-slate-500">
                    Loading utility transaction report...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={18} className="px-4 py-8 text-center text-slate-500">
                    No utility transactions match the selected filters.
                  </td>
                </tr>
              ) : (
                items.map((r) => {
                  const b = statusBadge(r);
                  const createdStr = r.created_at
                    ? new Date(r.created_at).toLocaleString("en-IN", {
                        timeZone: "Asia/Kolkata",
                        day: "2-digit",
                        month: "short",
                        year: "2-digit",
                        hour: "2-digit",
                        minute: "2-digit",
                      })
                    : "-";
                  return (
                    <tr key={r.order_id} className="hover:bg-slate-50/70">
                      <td className="px-3 py-2 text-slate-600">{createdStr}</td>
                      <td className="px-3 py-2 font-mono font-semibold text-slate-900">{r.order_id}</td>
                      <td className="px-3 py-2 text-slate-700">{r.company_name || `Company #${r.company_ref_id}`}</td>
                      <td className="px-3 py-2 text-slate-700">{r.retailer_name || r.retailer_code || `User #${r.user_ref_id}`}</td>
                      <td className="px-3 py-2 font-medium text-slate-800">{r.category_name}</td>
                      <td className="px-3 py-2 max-w-[220px]">
                        <div className="flex items-center gap-2 min-w-0">
                          <UtilityBillerLogo
                            billerId={r.biller_id}
                            billerName={r.biller_name}
                            size="xs"
                          />
                          <span className="truncate font-medium text-[#1E1B1C]" title={r.biller_name}>
                            {r.biller_name}
                          </span>
                        </div>
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-700">{r.masked_identifier}</td>
                      <td className="px-3 py-2 font-mono text-slate-600">{r.bill_number || "-"}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{inr(r.bill_amount)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{inr(r.service_charge)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{inr(r.gst_amount)}</td>
                      <td className="px-3 py-2 text-right font-semibold tabular-nums">{inr(r.total_debit)}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-emerald-700">{inr(r.commission_amount)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {r.wallet_debit_status === "SUCCESS" ? inr(r.total_debit) : inr(0)}
                      </td>
                      <td className="px-3 py-2 font-mono text-slate-600">{r.bbps_operator_id || r.bbps_txn_id || "-"}</td>
                      <td className="px-3 py-2">
                        <span className={`inline-flex px-2 py-0.5 rounded-full border text-[11px] font-semibold ${b.cls}`}>
                          {b.label}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-slate-700">{r.wallet_debit_status}</td>
                      <td className="px-3 py-2 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          {r.bbps_status === "PENDING" && (
                            <button
                              type="button"
                              onClick={() => handleSyncStatus(r.order_id)}
                              disabled={syncingId === r.order_id}
                              className="px-2 py-1 rounded bg-amber-100 text-amber-900 font-semibold hover:bg-amber-200 disabled:opacity-50"
                            >
                              {syncingId === r.order_id ? "Syncing..." : "Check Status"}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleOpenDetail(r)}
                            className="p-1.5 rounded hover:bg-slate-200/70 text-slate-700"
                            title="View Details"
                          >
                            <Eye className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            disabled={r.bbps_status === "PENDING"}
                            onClick={() => onPrintReceipt(r)}
                            className="p-1.5 rounded hover:bg-slate-200/70 text-slate-700 disabled:opacity-40 disabled:cursor-not-allowed"
                            title={
                              r.bbps_status === "PENDING"
                                ? "Verify final status before opening receipt"
                                : "Open Receipt"
                            }
                          >
                            <Printer className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Transaction Detail Modal / Drawer */}
      {detailTxn && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 max-w-2xl w-full max-h-[85vh] overflow-y-auto shadow-xl p-6 space-y-4">
            <div className="flex items-start justify-between">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  Transaction Details & Lifecycle
                </h3>
                <p className="text-xs font-mono text-slate-500 mt-0.5">{detailTxn.order_id}</p>
              </div>
              <button
                type="button"
                onClick={() => setDetailTxn(null)}
                className="p-1.5 rounded-lg hover:bg-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {loadingDetail && (
              <p className="text-xs text-slate-500">Loading provider & audit logs...</p>
            )}

            <div className="grid grid-cols-2 gap-3 text-xs bg-slate-50 p-4 rounded-xl border border-slate-200">
              <div className="col-span-2 flex items-center gap-2.5 pb-2 border-b border-[#E6E1E4]">
                <UtilityBillerLogo
                  billerId={detailTxn.biller_id}
                  billerName={detailTxn.biller_name}
                  size="sm"
                />
                <div className="min-w-0">
                  <span className="text-slate-500 block">Biller</span>
                  <strong className="text-slate-900 truncate block">{detailTxn.biller_name}</strong>
                </div>
              </div>
              <div><span className="text-slate-500">Category:</span> <strong className="text-slate-900">{detailTxn.category_name}</strong></div>
              <div><span className="text-slate-500">Customer Ref:</span> <strong className="font-mono">{detailTxn.masked_identifier}</strong></div>
              <div><span className="text-slate-500">Customer Name:</span> <strong>{detailTxn.customer_name || "-"}</strong></div>
              <div><span className="text-slate-500">Bill Number:</span> <strong className="font-mono">{detailTxn.bill_number || "-"}</strong></div>
              <div><span className="text-slate-500">Bill Date:</span> <strong>{detailTxn.bill_date || "-"}</strong></div>
              <div><span className="text-slate-500">Provider Ref:</span> <strong className="font-mono">{detailTxn.bbps_operator_id || detailTxn.bbps_txn_id || "-"}</strong></div>
              <div><span className="text-slate-500">Bill Amount:</span> <strong>{inr(detailTxn.bill_amount)}</strong></div>
              <div><span className="text-slate-500">Convenience + GST:</span> <strong>{inr(detailTxn.service_charge + detailTxn.gst_amount)}</strong></div>
              <div><span className="text-slate-500">Total Debit:</span> <strong className="text-[#A20A3A]">{inr(detailTxn.total_debit)}</strong></div>
              <div><span className="text-slate-500">Status:</span> <strong>{statusBadge(detailTxn).label}</strong></div>
              {(typeof detailTxn.wallet_balance_before === "number" ||
                typeof (detailTxn.wallet_balance_after ?? detailTxn.balance_after_debit) === "number") && (
                <div className="col-span-2">
                  <span className="text-slate-500">Wallet Balance:</span>{" "}
                  <strong>
                    {typeof detailTxn.wallet_balance_before === "number"
                      ? inr(detailTxn.wallet_balance_before)
                      : "-"}{" "}
                    →{" "}
                    {typeof (detailTxn.wallet_balance_after ?? detailTxn.balance_after_debit) === "number"
                      ? inr(detailTxn.wallet_balance_after ?? detailTxn.balance_after_debit)
                      : "-"}
                  </strong>
                </div>
              )}
              {detailTxn.reversal_txn_id && (
                <div className="col-span-2 text-[#7C3A00] bg-[#FFF4E8] border border-[#FF9933]/40 rounded-lg p-2">
                  Wallet Reversal Credited: <strong className="font-mono">{detailTxn.reversal_txn_id}</strong> ({inr(detailTxn.reversal_amount)})
                </div>
              )}
              {detailTxn.status_message && (
                <div className="col-span-2 text-slate-700">
                  <span className="text-slate-500">Gateway Message:</span> {detailTxn.status_message}
                </div>
              )}
            </div>

            <div className="flex justify-end gap-2">
              {detailTxn.bbps_status === "PENDING" ? (
                <button
                  type="button"
                  onClick={() => handleSyncStatus(detailTxn.order_id)}
                  className="px-3.5 py-2 rounded-xl bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700"
                >
                  Verify Final Status
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    onPrintReceipt(detailTxn);
                    setDetailTxn(null);
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#A20A3A] text-white text-xs font-semibold hover:bg-[#880830]"
                >
                  <Printer className="w-3.5 h-3.5" /> Open Receipt
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
