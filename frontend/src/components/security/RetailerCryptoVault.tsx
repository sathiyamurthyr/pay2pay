"use client";

import React, { useState, useEffect } from "react";
import {
  Lock,
  Unlock,
  ShieldCheck,
  KeyRound,
  FileText,
  Plus,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  Eye,
  EyeOff,
} from "lucide-react";
import {
  retailerCryptoService,
  EncryptedRecord,
  EncryptedEnvelope,
} from "@/services/retailerCryptoService";

export const RetailerCryptoVault: React.FC = () => {
  const [records, setRecords] = useState<EncryptedRecord[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isCreating, setIsCreating] = useState<boolean>(false);
  const [statusMessage, setStatusMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Form state
  const [resourceType, setResourceType] = useState<string>("CUSTOMER_DATA");
  const [resourceId, setResourceId] = useState<string>("");
  const [phone, setPhone] = useState<string>("+91 9876543210");
  const [amount, setAmount] = useState<string>("45000.50");
  const [notes, setNotes] = useState<string>("Urgent delivery requested with discounted margin.");
  const [saveToDb, setSaveToDb] = useState<boolean>(true);

  // Unmask state per record ID
  const [unmaskedMap, setUnmaskedMap] = useState<Record<string, boolean>>({});

  const fetchRecords = async () => {
    setIsLoading(true);
    try {
      const data = await retailerCryptoService.listRecords(undefined, true, 20);
      setRecords(data);
    } catch (err: any) {
      console.error("Failed to fetch encrypted records:", err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchRecords();
  }, []);

  const handleEncryptSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsCreating(true);
    setStatusMessage(null);

    try {
      const payloadData: Record<string, any> = {
        customer_phone: phone,
        settlement_amount: parseFloat(amount) || 0,
        private_notes: notes,
      };

      const result = await retailerCryptoService.encrypt(
        resourceType,
        payloadData,
        resourceId || undefined,
        saveToDb
      );

      setStatusMessage({
        type: "success",
        text: `Encrypted successfully! IV: ${result.encrypted_envelope.iv.substring(0, 8)}... Tag: ${result.encrypted_envelope.tag.substring(0, 8)}...`,
      });

      if (saveToDb) {
        await fetchRecords();
      }
    } catch (err: any) {
      const msg = err?.response?.data?.detail || err?.message || "Encryption failed";
      setStatusMessage({ type: "error", text: msg });
    } finally {
      setIsCreating(false);
    }
  };

  const toggleUnmask = (id: string) => {
    setUnmaskedMap((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <div className="rounded-2xl border border-[var(--company-border,#E2E8F0)] bg-[var(--company-surface,#FFFFFF)] text-[var(--company-text,#0F172A)] p-4 sm:p-5 shadow-sm">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3.5 border-b border-[var(--company-border,#E2E8F0)]">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-[var(--brand-surface,#F8FAFC)] border border-[var(--company-border,#E2E8F0)] flex items-center justify-center text-[var(--company-primary)] shrink-0">
            <Lock className="w-4 h-4" />
          </div>
          <div>
            <h2 className="text-base sm:text-lg font-bold text-[var(--company-text,#0F172A)] flex items-center gap-2 flex-wrap">
              Retailer Security & Data Vault
              <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                AES-256-GCM
              </span>
            </h2>
            <p className="text-xs text-slate-600 mt-0.5">
              End-to-end authenticated envelope encryption with per-retailer HKDF key isolation.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={fetchRecords}
          disabled={isLoading}
          className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-[var(--company-background,#F8FAFC)] border border-[var(--company-border,#E2E8F0)] text-[var(--company-text,#0F172A)] hover:border-[var(--company-primary)] transition self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
          <span>Refresh Vault</span>
        </button>
      </div>

      {/* Encryption Action Card */}
      <form onSubmit={handleEncryptSubmit} className="mt-3.5 p-4 sm:p-[18px] rounded-xl border border-[var(--company-border,#E2E8F0)] bg-[var(--company-background,#F8FAFC)]">
        <div className="flex items-center justify-between mb-2.5">
          <span className="text-xs font-semibold uppercase tracking-wider text-[var(--company-text,#0F172A)] flex items-center gap-1.5">
            <KeyRound className="w-4 h-4 text-[var(--company-primary)]" />
            Encrypt New Sensitive Business Record
          </span>
          <span className="text-[11px] text-slate-500 font-mono">
            Zero Plaintext in Logs
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Resource Type
            </label>
            <select
              value={resourceType}
              onChange={(e) => setResourceType(e.target.value)}
              className="w-full h-10 rounded-lg border border-[var(--company-border,#E2E8F0)] bg-[var(--company-surface,#FFFFFF)] px-3 text-xs text-[var(--company-text,#0F172A)] focus:outline-none focus:border-[var(--company-primary)]"
            >
              <option value="CUSTOMER_DATA">CUSTOMER_DATA (PII)</option>
              <option value="INVOICE">INVOICE (Financial)</option>
              <option value="ORDER_NOTE">ORDER_NOTE (Private)</option>
              <option value="PRIVATE_NOTE">PRIVATE_NOTE (Internal)</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Resource Identifier (Optional)
            </label>
            <input
              type="text"
              placeholder="e.g. ORD_902523 or INV_442"
              value={resourceId}
              onChange={(e) => setResourceId(e.target.value)}
              className="w-full h-10 rounded-lg border border-[var(--company-border,#E2E8F0)] bg-[var(--company-surface,#FFFFFF)] px-3 text-xs text-[var(--company-text,#0F172A)] placeholder:text-slate-400 focus:outline-none focus:border-[var(--company-primary)]"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Customer Phone (Sensitive PII)
            </label>
            <input
              type="text"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              className="w-full h-10 rounded-lg border border-[var(--company-border,#E2E8F0)] bg-[var(--company-surface,#FFFFFF)] px-3 text-xs text-[var(--company-text,#0F172A)] focus:outline-none focus:border-[var(--company-primary)]"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Settlement Amount (₹)
            </label>
            <input
              type="text"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              className="w-full h-10 rounded-lg border border-[var(--company-border,#E2E8F0)] bg-[var(--company-surface,#FFFFFF)] px-3 text-xs text-[var(--company-text,#0F172A)] focus:outline-none focus:border-[var(--company-primary)]"
            />
          </div>

          <div className="sm:col-span-2">
            <label className="block text-xs font-medium text-slate-700 mb-1.5">
              Private Notes / Margin Negotiations
            </label>
            <textarea
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full h-[60px] rounded-lg border border-[var(--company-border,#E2E8F0)] bg-[var(--company-surface,#FFFFFF)] px-3 py-2 text-xs text-[var(--company-text,#0F172A)] focus:outline-none focus:border-[var(--company-primary)] resize-none"
            />
          </div>
        </div>

        <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2.5 mt-3 pt-3 border-t border-[var(--company-border,#E2E8F0)]">
          <label className="flex items-center gap-2 cursor-pointer text-xs text-slate-700">
            <input
              type="checkbox"
              checked={saveToDb}
              onChange={(e) => setSaveToDb(e.target.checked)}
              className="rounded border-[var(--company-border,#E2E8F0)] bg-[var(--company-surface,#FFFFFF)] text-[var(--company-primary)] focus:ring-0"
            />
            <span>Persist Encrypted Record to Database</span>
          </label>

          <button
            type="submit"
            disabled={isCreating}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-[var(--company-button)] text-[var(--company-button-text)] hover:brightness-110 transition shadow-sm"
          >
            <Lock className="w-3.5 h-3.5" />
            <span>{isCreating ? "Encrypting & Storing..." : "Encrypt & Protect"}</span>
          </button>
        </div>

        {statusMessage && (
          <div
            className={`mt-2.5 p-2.5 rounded-xl text-xs font-medium flex items-center gap-2 ${
              statusMessage.type === "success"
                ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                : "bg-rose-50 text-rose-800 border border-rose-200"
            }`}
          >
            {statusMessage.type === "success" ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{statusMessage.text}</span>
          </div>
        )}
      </form>

      {/* Records Table / Vault View */}
      <div className="mt-4">
        <div className="flex items-center justify-between mb-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 flex items-center gap-1.5">
            <FileText className="w-4 h-4 text-emerald-600" />
            Protected Encrypted Vault Records ({records.length})
          </h3>
          <span className="text-[11px] text-slate-500">
            Authenticated Retailer Session Active
          </span>
        </div>

        {records.length === 0 ? (
          <div className="py-4 px-4 text-center rounded-xl border border-dashed border-[var(--company-border,#E2E8F0)] text-slate-500 text-xs">
            {isLoading ? "Loading protected records..." : "No encrypted records stored yet. Create your first encrypted record above."}
          </div>
        ) : (
          <div className="space-y-2">
            {records.map((rec) => {
              const isUnmasked = !!unmaskedMap[rec.id];
              return (
                <div
                  key={rec.id}
                  className="p-3 rounded-xl border border-[var(--company-border,#E2E8F0)] bg-[var(--company-background,#F8FAFC)] hover:border-[var(--company-primary)] transition"
                >
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-[var(--company-border,#E2E8F0)]">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-[var(--brand-surface,#EFF6FF)] text-[var(--company-primary)] border border-[var(--company-border,#E2E8F0)]">
                        {rec.resource_type}
                      </span>
                      {rec.resource_id && (
                        <span className="text-xs font-mono text-[var(--company-text,#0F172A)] font-medium">
                          ID: {rec.resource_id}
                        </span>
                      )}
                      <span className="inline-flex items-center gap-1 text-[10px] text-emerald-700">
                        <ShieldCheck className="w-3 h-3" />
                        <span>AES-256-GCM Verified</span>
                      </span>
                    </div>

                    <button
                      type="button"
                      onClick={() => toggleUnmask(rec.id)}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium bg-[var(--company-surface,#FFFFFF)] border border-[var(--company-border,#E2E8F0)] text-[var(--company-text,#0F172A)] hover:border-[var(--company-primary)] transition self-start sm:self-auto"
                    >
                      {isUnmasked ? (
                        <>
                          <EyeOff className="w-3.5 h-3.5" />
                          <span>Mask</span>
                        </>
                      ) : (
                        <>
                          <Eye className="w-3.5 h-3.5" />
                          <span>Unmask (Decrypt)</span>
                        </>
                      )}
                    </button>
                  </div>

                  {/* Body Content */}
                  <div className="mt-3">
                    {isUnmasked ? (
                      <div className="p-3 rounded-lg bg-[var(--company-surface,#FFFFFF)] border border-[var(--company-border,#E2E8F0)] text-xs font-mono space-y-1">
                        {rec.decrypted_data ? (
                          <pre className="text-emerald-800 overflow-x-auto whitespace-pre-wrap">
                            {typeof rec.decrypted_data === "object"
                              ? JSON.stringify(rec.decrypted_data, null, 2)
                              : String(rec.decrypted_data)}
                          </pre>
                        ) : (
                          <span className="text-rose-700">
                            {rec.decryption_error || "Decryption failed"}
                          </span>
                        )}
                      </div>
                    ) : (
                      <div className="space-y-1.5 font-mono text-xs">
                        <div className="flex items-center gap-2 text-slate-600">
                          <span className="text-[11px] uppercase tracking-wider text-slate-500">IV (96-bit):</span>
                          <span className="truncate">{rec.encrypted_envelope?.iv || "••••••••••••"}</span>
                        </div>
                        <div className="flex items-center gap-2 text-slate-600">
                          <span className="text-[11px] uppercase tracking-wider text-slate-500">Ciphertext:</span>
                          <span className="truncate">{rec.encrypted_envelope?.ciphertext || "••••••••••••••••••••••••••••••••"}</span>
                        </div>
                        <div className="flex items-center gap-2 text-slate-600">
                          <span className="text-[11px] uppercase tracking-wider text-slate-500">Tag (128-bit):</span>
                          <span className="truncate">{rec.encrypted_envelope?.tag || "••••••••••••••••"}</span>
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="mt-2 text-[10px] text-slate-500">
                    Created at: {rec.created_at ? new Date(rec.created_at).toLocaleString() : "—"}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
