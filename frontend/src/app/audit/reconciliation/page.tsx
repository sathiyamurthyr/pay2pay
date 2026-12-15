"use client";

import React, { useCallback, useEffect, useState } from "react";
import apiClient from "@/lib/api";
import { useAuditPortal } from "@/components/audit/AuditPortalShell";
import { formatInr, statusBadgeClass, statusLabel } from "@/lib/audit-api";

export default function AuditReconciliationWorkbenchPage() {
  const { user } = useAuditPortal();
  const [section, setSection] = useState<"verification" | "observations" | "evidences" | "governance">("observations");
  const [txns, setTxns] = useState<any[]>([]);
  const [discrepancies, setDiscrepancies] = useState<any[]>([]);
  const [observations, setObservations] = useState<any[]>([]);
  const [evidences, setEvidences] = useState<any[]>([]);
  const [locks, setLocks] = useState<any[]>([]);
  const [snapshots, setSnapshots] = useState<any[]>([]);
  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Create observation form
  const [obsSeverity, setObsSeverity] = useState("HIGH");
  const [obsCategory, setObsCategory] = useState("GST");
  const [obsService, setObsService] = useState("DMT");
  const [obsTxnRef, setObsTxnRef] = useState("");
  const [obsTitle, setObsTitle] = useState("");
  const [obsDetails, setObsDetails] = useState("");
  const [obsAction, setObsAction] = useState("");
  const [obsAmt, setObsAmt] = useState("0");

  // Upload evidence
  const [evFile, setEvFile] = useState<File | null>(null);
  const [evObsId, setEvObsId] = useState("");
  const [evDesc, setEvDesc] = useState("");

  // Period lock
  const [lockPeriod, setLockPeriod] = useState(new Date().toISOString().slice(0, 7));
  const [lockReason, setLockReason] = useState("Monthly tax audit closure");

  const loadAll = useCallback(async () => {
    const [rRes, oRes, eRes, lRes, sRes] = await Promise.allSettled([
      apiClient.get("/api/v1/audit-portal/reconciliation/transactions"),
      apiClient.get("/api/v1/audit-portal/observations"),
      apiClient.get("/api/v1/audit-portal/evidences"),
      apiClient.get("/api/v1/audit-portal/period-locks"),
      apiClient.get("/api/v1/audit-portal/snapshots"),
    ]);
    if (rRes.status === "fulfilled") {
      setTxns(rRes.value.data?.items || []);
      setDiscrepancies(rRes.value.data?.discrepancy_register || []);
    }
    if (oRes.status === "fulfilled") setObservations(oRes.value.data?.items || []);
    if (eRes.status === "fulfilled") setEvidences(eRes.value.data?.items || []);
    if (lRes.status === "fulfilled") setLocks(lRes.value.data?.items || []);
    if (sRes.status === "fulfilled") setSnapshots(sRes.value.data?.items || []);
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleCreateObservation = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      const res = await apiClient.post("/api/v1/audit-portal/observations", {
        severity: obsSeverity,
        category: obsCategory,
        service_code: obsService,
        source_txn_ref: obsTxnRef || undefined,
        title: obsTitle,
        finding_details: obsDetails,
        recommended_action: obsAction,
        discrepancy_amount: parseFloat(obsAmt || "0"),
      });
      setMsg({ type: "ok", text: `Observation ${res.data?.observation_code} created cleanly.` });
      setObsTitle("");
      setObsDetails("");
      setObsAction("");
      loadAll();
    } catch (err: any) {
      setMsg({ type: "err", text: err?.response?.data?.detail || "Failed to create observation." });
    }
  };

  const handleReviewObservation = async (refId: number, action: "IN_REVIEW" | "APPROVE" | "REJECT") => {
    setMsg(null);
    try {
      await apiClient.post(`/api/v1/audit-portal/observations/${refId}/review`, {
        action,
        review_notes: `Reviewed as ${action} via Audit Workbench`,
      });
      setMsg({ type: "ok", text: `Observation #${refId} transitioned to ${action}.` });
      loadAll();
    } catch (err: any) {
      setMsg({ type: "err", text: err?.response?.data?.detail || "Review failed (maker-checker check)." });
    }
  };

  const handleUploadEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evFile) return;
    setMsg(null);
    try {
      const form = new FormData();
      form.append("file", evFile);
      if (evObsId) form.append("observation_ref_id", evObsId);
      if (evDesc) form.append("description", evDesc);
      const res = await apiClient.post("/api/v1/audit-portal/evidences", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setMsg({ type: "ok", text: `Uploaded evidence ${res.data?.evidence_code}.` });
      setEvFile(null);
      setEvDesc("");
      loadAll();
    } catch (err: any) {
      setMsg({ type: "err", text: err?.response?.data?.detail || "Evidence upload failed." });
    }
  };

  const handleVerifyTxn = async (tx: any, statusVal: "RECONCILED" | "MISMATCH") => {
    setMsg(null);
    try {
      await apiClient.post("/api/v1/audit-portal/reconciliation/verify", {
        audit_category: "GST",
        service_code: tx.service_code,
        source_table: tx.source_table,
        source_txn_ref: tx.txn_ref,
        invoice_number: tx.invoice_number,
        expected_amount: tx.total_gst,
        recorded_amount: statusVal === "RECONCILED" ? tx.total_gst : 0,
        reconciliation_status: statusVal,
        verification_notes: `Marked ${statusVal} by ${user?.email}`,
      });
      setMsg({ type: "ok", text: `Transaction ${tx.txn_ref} marked ${statusVal}.` });
      loadAll();
    } catch (err: any) {
      setMsg({ type: "err", text: err?.response?.data?.detail || "Verification failed." });
    }
  };

  const handleLockPeriod = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiClient.post("/api/v1/audit-portal/period-locks", {
        financial_year: "FY 2026-27",
        tax_period: lockPeriod,
        module_scope: "ALL",
        is_locked: true,
        lock_reason: lockReason,
      });
      setMsg({ type: "ok", text: `Period ${lockPeriod} locked against retroactive changes.` });
      loadAll();
    } catch (err: any) {
      setMsg({ type: "err", text: err?.response?.data?.detail || "Period lock requires Admin." });
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
        <h2 className="text-lg font-bold text-slate-900">Audit &amp; Reconciliation Workbench</h2>
        <p className="text-xs text-slate-500">
          Maker-Checker Audit Observations, Evidence Vault, Transaction Verification, Discrepancy Register, Period Locks &amp; Snapshots.
        </p>
        <div className="mt-3 flex flex-wrap gap-2 text-xs font-semibold">
          {[
            { id: "observations", label: `Observations (${observations.length})` },
            { id: "verification", label: `Verification & Discrepancies (${discrepancies.length})` },
            { id: "evidences", label: `Evidence Vault (${evidences.length})` },
            { id: "governance", label: `Period Locks & Snapshots (${locks.length}/${snapshots.length})` },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setSection(t.id as any)}
              className={`rounded-lg px-3 py-1.5 ${section === t.id ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {msg && (
        <div className={`rounded-lg border px-4 py-2 text-xs ${msg.type === "ok" ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-rose-200 bg-rose-50 text-rose-800"}`}>
          {msg.text}
        </div>
      )}

      {section === "observations" && (
        <div className="space-y-5">
          <form onSubmit={handleCreateObservation} className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-4">
            <div className="col-span-full text-xs font-bold text-slate-900">Record New Audit Observation</div>
            <select value={obsSeverity} onChange={(e) => setObsSeverity(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </select>
            <select value={obsCategory} onChange={(e) => setObsCategory(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
              <option value="GST">GST</option>
              <option value="TDS">TDS</option>
              <option value="OTHER_TAX">OTHER_TAX</option>
              <option value="RECONCILIATION">RECONCILIATION</option>
              <option value="GENERAL">GENERAL</option>
            </select>
            <input type="text" value={obsService} onChange={(e) => setObsService(e.target.value)} placeholder="Service Code" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
            <input type="text" value={obsTxnRef} onChange={(e) => setObsTxnRef(e.target.value)} placeholder="Affected Txn / Report Ref" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
            <input required type="text" value={obsTitle} onChange={(e) => setObsTitle(e.target.value)} placeholder="Observation Title" className="md:col-span-2 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
            <input type="number" step="0.01" value={obsAmt} onChange={(e) => setObsAmt(e.target.value)} placeholder="Discrepancy INR" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
            <input type="text" value={obsAction} onChange={(e) => setObsAction(e.target.value)} placeholder="Corrective Action" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
            <textarea required rows={2} value={obsDetails} onChange={(e) => setObsDetails(e.target.value)} placeholder="Detailed finding & explanation" className="col-span-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
            <button type="submit" className="rounded-lg bg-slate-900 px-3 py-2 text-xs font-semibold text-white">Create Observation</button>
          </form>

          <div className="space-y-3">
            {observations.map((o) => {
              const isSelf = String(o.created_by_user_id) === String(user?.public_id);
              return (
                <div key={o.observation_ref_id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-mono text-xs font-bold text-slate-500">{o.observation_code}</span>
                      <h4 className="text-sm font-bold text-slate-900">{o.title}</h4>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${statusBadgeClass(o.severity)}`}>{o.severity}</span>
                      <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${statusBadgeClass(o.status)}`}>{statusLabel(o.status)}</span>
                    </div>
                  </div>
                  <p className="mt-2 text-xs text-slate-700">{o.finding_details}</p>
                  <p className="mt-1 text-[11px] text-slate-500">
                    Category: {o.category} · Service: {o.service_code || "-"} · Txn Ref: {o.source_txn_ref || "-"} · Discrepancy: {formatInr(o.discrepancy_amount)} · Created by {o.created_by_email}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button type="button" onClick={() => handleReviewObservation(o.observation_ref_id, "IN_REVIEW")} className="rounded border border-slate-300 px-2.5 py-1 text-[11px] font-medium hover:bg-slate-50">
                      Mark In Review
                    </button>
                    <button
                      type="button"
                      disabled={isSelf}
                      title={isSelf ? "Maker-checker: creator cannot approve own observation" : "Approve & Resolve"}
                      onClick={() => handleReviewObservation(o.observation_ref_id, "APPROVE")}
                      className="rounded border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 disabled:opacity-40"
                    >
                      Approve (Checker)
                    </button>
                    <button
                      type="button"
                      disabled={isSelf}
                      onClick={() => handleReviewObservation(o.observation_ref_id, "REJECT")}
                      className="rounded border border-rose-300 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 disabled:opacity-40"
                    >
                      Reject (Checker)
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {section === "verification" && (
        <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
                <tr>
                  <th className="px-3 py-2">Service / Ref</th>
                  <th className="px-3 py-2">Invoice</th>
                  <th className="px-3 py-2 text-right">Taxable</th>
                  <th className="px-3 py-2 text-right">Total GST</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2 text-right">Verify</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {txns.slice(0, 60).map((t) => (
                  <tr key={`${t.service_code}:${t.txn_ref}`} className="hover:bg-slate-50">
                    <td className="px-3 py-2 font-mono">{t.service_code} · {t.txn_ref}</td>
                    <td className="px-3 py-2">{t.invoice_number}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(t.taxable_value)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatInr(t.total_gst)}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-semibold ${statusBadgeClass(t.reconciliation_status)}`}>
                        {statusLabel(t.reconciliation_status)}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right space-x-1">
                      <button type="button" onClick={() => handleVerifyTxn(t, "RECONCILED")} className="rounded border border-emerald-300 px-2 py-0.5 text-[11px] text-emerald-700">Reconcile</button>
                      <button type="button" onClick={() => handleVerifyTxn(t, "MISMATCH")} className="rounded border border-rose-300 px-2 py-0.5 text-[11px] text-rose-700">Flag Mismatch</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {section === "evidences" && (
        <div className="space-y-4">
          <form onSubmit={handleUploadEvidence} className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-white p-4 md:grid-cols-4">
            <input required type="file" onChange={(e) => setEvFile(e.target.files?.[0] || null)} className="text-xs" />
            <select value={evObsId} onChange={(e) => setEvObsId(e.target.value)} className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs">
              <option value="">Optional: Link to Observation</option>
              {observations.map((o) => (
                <option key={o.observation_ref_id} value={o.observation_ref_id}>
                  {o.observation_code} — {o.title}
                </option>
              ))}
            </select>
            <input type="text" value={evDesc} onChange={(e) => setEvDesc(e.target.value)} placeholder="Document description" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
            <button type="submit" className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white">Upload Evidence</button>
          </form>

          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] uppercase text-slate-600">
                <tr>
                  <th className="px-3 py-2">Evidence Code</th>
                  <th className="px-3 py-2">File Name</th>
                  <th className="px-3 py-2">SHA-256</th>
                  <th className="px-3 py-2">Uploaded By</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {evidences.map((ev) => (
                  <tr key={ev.evidence_ref_id}>
                    <td className="px-3 py-2 font-mono font-semibold">{ev.evidence_code}</td>
                    <td className="px-3 py-2">{ev.file_name}</td>
                    <td className="px-3 py-2 font-mono text-[10px]">{String(ev.sha256_hash).slice(0, 18)}...</td>
                    <td className="px-3 py-2">{ev.uploaded_by_email}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {section === "governance" && (
        <div className="space-y-4">
          {user?.is_admin && !user?.is_audit_user && (
            <form onSubmit={handleLockPeriod} className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-4">
              <input required type="text" value={lockPeriod} onChange={(e) => setLockPeriod(e.target.value)} placeholder="YYYY-MM" className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
              <input required type="text" value={lockReason} onChange={(e) => setLockReason(e.target.value)} placeholder="Lock Reason" className="flex-1 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs" />
              <button type="submit" className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white">Lock Historical Period</button>
            </form>
          )}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <h3 className="mb-2 text-xs font-bold uppercase text-slate-600">Locked Periods</h3>
              {locks.map((l) => (
                <div key={l.lock_ref_id} className="border-t border-slate-100 py-2 text-xs">
                  <span className="font-mono font-bold">{l.tax_period}</span> ({l.financial_year}) · {l.module_scope} ·{" "}
                  <span className={l.is_locked ? "font-semibold text-rose-700" : "text-slate-500"}>{l.is_locked ? "LOCKED" : "UNLOCKED"}</span>
                </div>
              ))}
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <h3 className="mb-2 text-xs font-bold uppercase text-slate-600">Immutable Snapshots</h3>
              {snapshots.map((s) => (
                <div key={s.snapshot_ref_id} className="border-t border-slate-100 py-2 text-xs">
                  <div className="font-mono font-bold">{s.snapshot_code} ({s.snapshot_type})</div>
                  <div className="text-[11px] text-slate-500">Hash: {String(s.data_hash).slice(0, 16)}... · By {s.created_by_email}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
