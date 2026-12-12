"use client";

export const dynamic = "force-dynamic";

import React, { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Alert, CircularProgress } from "@mui/material";
import { ArrowLeft, ShieldAlert, Trash2, CheckCircle2 } from "lucide-react";
import { retailerApi } from "@/services/retailer-api";
import { useTransactionMemoryStore } from "@/stores/use-transaction-memory-store";

interface BeneSummary {
  id: string;
  name?: string;
  account_holder_name?: string;
  bankName?: string;
  bank_name?: string;
  maskedAccountNumber?: string;
  account_number_masked?: string;
  accountNumber?: string;
  ifsc?: string;
  ifsc_code?: string;
}

function RemoveBeneficiaryContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { selectedBeneficiary, setSelectedBeneficiary } = useTransactionMemoryStore();

  const urlId = searchParams?.get("id") || "";
  const [bene, setBene] = useState<BeneSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [removed, setRemoved] = useState(false);

  useEffect(() => {
    let found: BeneSummary | null = null;
    if (selectedBeneficiary && (!urlId || selectedBeneficiary.id === urlId)) {
      found = selectedBeneficiary as BeneSummary;
    } else if (typeof window !== "undefined") {
      try {
        const raw = sessionStorage.getItem("selected_bene_for_remove");
        if (raw) {
          const parsed = JSON.parse(raw);
          if (!urlId || parsed?.id === urlId) {
            found = parsed;
          }
        }
      } catch {
        /* ignore */
      }
    }

    if (!found && urlId) {
      found = { id: urlId };
    }
    setBene(found);
    setLoading(false);
  }, [urlId, selectedBeneficiary]);

  const handleConfirmRemove = async () => {
    const targetId = bene?.id || urlId;
    if (!targetId) {
      setError("Beneficiary identifier is missing.");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      await retailerApi.removeBeneficiary(targetId);
      if (typeof window !== "undefined") {
        sessionStorage.removeItem("selected_bene_for_remove");
      }
      if (selectedBeneficiary?.id === targetId) {
        setSelectedBeneficiary(null);
      }
      setRemoved(true);
      setTimeout(() => {
        router.replace("/retailer/dmt");
      }, 1200);
    } catch (err: any) {
      setError(
        err?.response?.data?.detail ||
          err?.message ||
          "Failed to remove beneficiary. Please try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const displayName = bene?.name || bene?.account_holder_name || "Beneficiary";
  const displayBank = bene?.bankName || bene?.bank_name || "Bank Account";
  const rawAcc = bene?.maskedAccountNumber || bene?.account_number_masked || bene?.accountNumber || "";
  const displayAccount = rawAcc
    ? rawAcc.includes("X") || rawAcc.includes("•")
      ? rawAcc
      : `•••• •••• ${rawAcc.slice(-4)}`
    : "—";
  const displayIfsc = bene?.ifsc || bene?.ifsc_code || "—";

  return (
    <div className="min-h-screen bg-[var(--app-background)] text-[var(--company-text)] px-4 py-8 sm:py-12">
      <div className="max-w-[540px] mx-auto space-y-4">
        <button
          type="button"
          onClick={() => router.back()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--company-border)] bg-[var(--surface-background)] text-[var(--company-text)] hover:bg-[var(--app-background)] text-xs font-bold cursor-pointer"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          Back
        </button>

        <div className="rounded-[22px] bg-[var(--surface-background)] border border-[var(--company-border)] shadow-md overflow-hidden">
          <div className="h-1 w-full" style={{ background: "var(--brand-gradient)" }} />

          <div className="p-6 sm:p-7 space-y-5">
            {loading ? (
              <div className="py-10 flex flex-col items-center justify-center gap-3">
                <CircularProgress size={36} sx={{ color: "var(--company-primary)" }} />
                <p className="text-xs font-semibold text-[var(--text-muted)]">Loading beneficiary details...</p>
              </div>
            ) : removed ? (
              <div className="py-6 text-center space-y-3">
                <div className="w-12 h-12 rounded-full bg-[#DCFCE7] border border-[#86EFAC] text-[#166534] flex items-center justify-center mx-auto">
                  <CheckCircle2 className="w-6 h-6" />
                </div>
                <h2 className="text-lg font-black text-[#166534]">Beneficiary Removed</h2>
                <p className="text-xs text-[var(--text-muted)]">
                  The beneficiary has been deactivated. Redirecting back to DMT...
                </p>
              </div>
            ) : !bene?.id ? (
              <div className="space-y-4 text-center py-4">
                <Alert severity="warning" sx={{ borderRadius: "12px", fontWeight: 700, textAlign: "left" }}>
                  No beneficiary selected for removal.
                </Alert>
                <button
                  type="button"
                  onClick={() => router.replace("/retailer/dmt")}
                  className="h-11 px-5 rounded-xl font-bold text-xs uppercase tracking-wide cursor-pointer"
                  style={{ background: "var(--brand-gradient)", color: "var(--company-button-text)" }}
                >
                  Return to DMT
                </button>
              </div>
            ) : (
              <>
                <div className="flex items-center gap-3.5">
                  <div className="w-11 h-11 rounded-2xl bg-[#FEF2F2] border border-[#FECACA] text-[#DC2626] flex items-center justify-center shrink-0">
                    <ShieldAlert className="w-5 h-5" />
                  </div>
                  <div>
                    <h1 className="text-base sm:text-lg font-black text-[var(--company-text)]">
                      Remove Beneficiary
                    </h1>
                    <p className="text-xs font-medium text-[var(--text-muted)] mt-0.5">
                      Confirm deactivation of this bank account from the customer profile
                    </p>
                  </div>
                </div>

                <div className="rounded-2xl bg-[var(--app-background)] border border-[var(--company-border)] p-4 space-y-2.5 text-xs">
                  <div className="flex items-start justify-between gap-3">
                    <span className="text-[var(--text-muted)] font-semibold shrink-0">Beneficiary Name</span>
                    <span className="font-bold text-[var(--company-text)] text-right break-words">{displayName}</span>
                  </div>
                  <div className="flex items-start justify-between gap-3">
                    <span className="text-[var(--text-muted)] font-semibold shrink-0">Bank Name</span>
                    <span className="font-bold text-[var(--company-text)] text-right break-words">{displayBank}</span>
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[var(--text-muted)] font-semibold shrink-0">Account Number</span>
                    <span className="font-mono font-bold text-[var(--company-text)]">{displayAccount}</span>
                  </div>
                  <div className="flex items-start justify-between gap-3">
                    <span className="text-[var(--text-muted)] font-semibold shrink-0">IFSC Code</span>
                    <span className="font-mono font-bold text-[var(--company-text)] text-right break-all">{displayIfsc}</span>
                  </div>
                </div>

                {error && (
                  <Alert severity="error" sx={{ borderRadius: "12px", fontWeight: 700 }}>
                    {error}
                  </Alert>
                )}

                <div className="flex flex-col-reverse sm:flex-row items-stretch sm:items-center gap-3 pt-1">
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => router.back()}
                    className="w-full sm:flex-1 h-11 px-4 rounded-xl border border-[var(--company-border)] bg-[var(--surface-background)] text-[var(--company-text)] hover:bg-[var(--app-background)] font-bold text-xs sm:text-sm uppercase tracking-wide transition-colors cursor-pointer disabled:opacity-50"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={handleConfirmRemove}
                    className="w-full sm:flex-[1.3] h-11 px-4 rounded-xl bg-[#DC2626] hover:bg-[#B91C1C] text-white font-black text-xs sm:text-sm uppercase tracking-wide shadow-md transition-all cursor-pointer disabled:opacity-50 flex items-center justify-center gap-2"
                  >
                    <Trash2 className="w-4 h-4" />
                    {submitting ? "Removing..." : "Confirm Remove"}
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function RemoveBeneficiaryPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center bg-[var(--app-background)]">
          <CircularProgress size={36} sx={{ color: "var(--company-primary)" }} />
        </div>
      }
    >
      <RemoveBeneficiaryContent />
    </Suspense>
  );
}
