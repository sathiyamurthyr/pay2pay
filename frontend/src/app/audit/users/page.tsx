"use client";

import React, { useEffect, useState } from "react";
import apiClient from "@/lib/api";

export default function AuditUserManagementPage() {
  const [users, setUsers] = useState<any[]>([]);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [domainScope, setDomainScope] = useState("");
  const [reportingScope, setReportingScope] = useState("FULL_COMPANY");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    try {
      setErr(null);
      const res = await apiClient.get("/api/v1/audit-portal/users");
      setUsers(res.data?.items || []);
    } catch (e: any) {
      setErr(e?.response?.data?.detail || "Administrator access required for Audit User Management.");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    try {
      await apiClient.post("/api/v1/audit-portal/users", {
        full_name: fullName,
        email,
        password,
        domain_scope: domainScope || undefined,
        reporting_scope: reportingScope,
        can_export: true,
        can_create_observations: true,
        can_upload_evidence: true,
        can_verify_reconciliation: true,
      });
      setMsg("Audit User created and scoped cleanly.");
      setFullName("");
      setEmail("");
      setPassword("");
      load();
    } catch (e: any) {
      setErr(e?.response?.data?.detail || "Failed to create Audit User.");
    }
  };

  const toggleStatus = async (u: any) => {
    const next = u.status === "ACTIVE" ? "INACTIVE" : "ACTIVE";
    await apiClient.patch(`/api/v1/audit-portal/users/${u.assignment_ref_id}`, { status: next });
    load();
  };

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
        <h2 className="text-lg font-bold text-slate-900">Audit User Management (Admin Only)</h2>
        <p className="text-xs text-slate-500">Create, assign, scope, and deactivate dedicated AUDIT_USER accounts for your company &amp; domain.</p>
      </div>

      {err && <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-800">{err}</div>}
      {msg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-800">{msg}</div>}

      <form onSubmit={handleCreate} className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-5">
        <input required type="text" value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Full Name" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="auditor@company.in" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input required type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Min 8-char password" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <input type="text" value={domainScope} onChange={(e) => setDomainScope(e.target.value)} placeholder="Domain Scope (optional)" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
        <div className="flex gap-2">
          <select value={reportingScope} onChange={(e) => setReportingScope(e.target.value)} className="flex-1 rounded-lg border border-slate-300 px-2 py-1.5 text-xs">
            <option value="FULL_COMPANY">FULL_COMPANY</option>
            <option value="TAX_ONLY">TAX_ONLY</option>
            <option value="GST_ONLY">GST_ONLY</option>
          </select>
          <button type="submit" className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white">Assign</button>
        </div>
      </form>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
            <tr>
              <th className="px-3 py-2">Auditor</th>
              <th className="px-3 py-2">Domain / Scope</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {users.map((u) => (
              <tr key={u.assignment_ref_id}>
                <td className="px-3 py-2">
                  <div className="font-semibold">{u.full_name}</div>
                  <div className="text-[11px] text-slate-500">{u.email}</div>
                </td>
                <td className="px-3 py-2">{u.domain_scope || "All Company Domains"} · {u.reporting_scope}</td>
                <td className="px-3 py-2 font-semibold">{u.status}</td>
                <td className="px-3 py-2 text-right">
                  <button type="button" onClick={() => toggleStatus(u)} className="rounded border border-slate-300 px-2.5 py-1 text-[11px] font-medium hover:bg-slate-50">
                    {u.status === "ACTIVE" ? "Deactivate" : "Activate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
