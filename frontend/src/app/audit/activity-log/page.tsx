"use client";

import React, { useEffect, useState } from "react";
import apiClient from "@/lib/api";

export default function AuditActivityLogPage() {
  const [items, setItems] = useState<any[]>([]);
  const [actionFilter, setActionFilter] = useState("ALL");

  useEffect(() => {
    apiClient
      .get("/api/v1/audit-portal/activity-logs", {
        params: actionFilter !== "ALL" ? { action: actionFilter } : undefined,
      })
      .then((res) => setItems(res.data?.items || []))
      .catch(() => {});
  }, [actionFilter]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
        <div>
          <h2 className="text-lg font-bold text-slate-900">Audit Portal Activity Log</h2>
          <p className="text-xs text-slate-500">Immutable record of logins, verifications, observations, evidence uploads, and exports.</p>
        </div>
        <select value={actionFilter} onChange={(e) => setActionFilter(e.target.value)} className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs">
          <option value="ALL">All Actions</option>
          <option value="AUDIT_PORTAL_LOGIN">AUDIT_PORTAL_LOGIN</option>
          <option value="OBSERVATION_CREATED">OBSERVATION_CREATED</option>
          <option value="EVIDENCE_UPLOADED">EVIDENCE_UPLOADED</option>
          <option value="TRANSACTION_VERIFIED">TRANSACTION_VERIFIED</option>
          <option value="REPORT_EXPORTED">REPORT_EXPORTED</option>
          <option value="AUDIT_USER_CREATED">AUDIT_USER_CREATED</option>
        </select>
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
              <tr>
                <th className="px-3 py-2">Timestamp</th>
                <th className="px-3 py-2">Actor</th>
                <th className="px-3 py-2">Action</th>
                <th className="px-3 py-2">Resource</th>
                <th className="px-3 py-2">IP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((a) => (
                <tr key={a.activity_ref_id}>
                  <td className="px-3 py-2 whitespace-nowrap text-[11px]">{a.created_at ? new Date(a.created_at).toLocaleString("en-IN") : "-"}</td>
                  <td className="px-3 py-2">{a.actor_email} <span className="text-[10px] text-slate-500">({a.actor_role})</span></td>
                  <td className="px-3 py-2 font-mono font-semibold">{a.action}</td>
                  <td className="px-3 py-2 font-mono text-[11px]">{a.resource_type} {a.resource_ref || ""}</td>
                  <td className="px-3 py-2 font-mono text-[11px]">{a.ip_address || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
