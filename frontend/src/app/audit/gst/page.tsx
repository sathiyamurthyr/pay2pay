"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, FileSpreadsheet } from "lucide-react";
import apiClient from "@/lib/api";
import { useAuditPortal } from "@/components/audit/AuditPortalShell";
import { formatInr, statusBadgeClass, statusLabel } from "@/lib/audit-api";

export default function AuditGstHubPage() {
  const { services } = useAuditPortal();
  const [dash, setDash] = useState<any>(null);

  useEffect(() => {
    apiClient
      .get("/api/v1/audit-portal/dashboard")
      .then((res) => setDash(res.data))
      .catch(() => {});
  }, []);

  const byCode: Record<string, any> = {};
  for (const row of dash?.service_wise_comparison || []) {
    byCode[row.service_code] = row;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Service-Wise GST Audit Hub</h2>
          <p className="text-xs text-slate-500">
            Every configured service maintains its own independent GST audit page (no undifferentiated combined report).
          </p>
        </div>
        <Link
          href="/audit/gst/reconciliation"
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800"
        >
          Open GST Reconciliation &amp; Filings <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      {/* Output GST vs Eligible ITC vs Net Payable Summary */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Output GST Collected", val: formatInr(dash?.kpis?.total_gst_collected) },
          { label: "Eligible Input Tax Credit (ITC)", val: formatInr(dash?.kpis?.total_eligible_itc) },
          { label: "Net GST Payable (Books)", val: formatInr(dash?.kpis?.net_gst_payable) },
          { label: "CGST / SGST / IGST", val: `${formatInr(dash?.kpis?.cgst)} / ${formatInr(dash?.kpis?.sgst)} / ${formatInr(dash?.kpis?.igst)}` },
        ].map((c) => (
          <div key={c.label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
            <p className="text-xs font-medium text-slate-500">{c.label}</p>
            <p className="mt-1 text-base font-bold text-slate-900 tabular-nums">{c.val}</p>
          </div>
        ))}
      </div>

      {/* Individual Service Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {services.map((svc) => {
          const stats = byCode[svc.service_code] || {};
          return (
            <div key={svc.service_code} className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <FileSpreadsheet className="h-4 w-4 text-amber-600" />
                    <h3 className="text-sm font-bold text-slate-900">{svc.service_name}</h3>
                  </div>
                  <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadgeClass(stats.reconciliation_status)}`}>
                    {statusLabel(stats.reconciliation_status || "PENDING")}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  Code: <span className="font-mono">{svc.service_code}</span> · SAC {svc.sac_code}
                </p>

                <dl className="mt-3 grid grid-cols-2 gap-2 border-t border-slate-100 pt-3 text-xs">
                  <div>
                    <dt className="text-slate-500">Taxable Value</dt>
                    <dd className="font-semibold tabular-nums">{formatInr(stats.taxable_value)}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Total GST</dt>
                    <dd className="font-semibold tabular-nums">{formatInr(stats.total_gst)}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Exempt Value</dt>
                    <dd className="tabular-nums">{formatInr(stats.exempt_value)}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Txns / Reversed</dt>
                    <dd className="tabular-nums">
                      {stats.successful_transactions ?? 0} / {stats.reversed_transactions ?? 0}
                    </dd>
                  </div>
                </dl>
              </div>

              <Link
                href={`/audit/gst/services/${encodeURIComponent(svc.service_code)}`}
                className="mt-4 inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Open Independent {svc.service_code} Report <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          );
        })}
      </div>
    </div>
  );
}
