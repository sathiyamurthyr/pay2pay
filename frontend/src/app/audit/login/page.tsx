"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Lock, ShieldCheck } from "lucide-react";
import apiClient from "@/lib/api";
import { persistAuditSession } from "@/lib/audit-api";

export default function AuditLoginPage() {
  const router = useRouter();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!identifier.trim() || !password) {
      setError("Please enter your Audit Portal email/username and password.");
      return;
    }

    try {
      setSubmitting(true);
      const res = await apiClient.post("/api/v1/audit-portal/auth/login", {
        identifier: identifier.trim(),
        password,
        remember_me: rememberMe,
      });
      const token = res.data?.access_token;
      const user = res.data?.user;
      if (!token || !user) {
        setError("Audit Portal authentication response was incomplete.");
        return;
      }
      persistAuditSession(token, user);
      router.replace("/audit/dashboard");
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Invalid Audit Portal credentials or unauthorized role.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-950 px-4 py-12">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-8 shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-amber-500/15 text-amber-400">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white">Enterprise Audit Portal</h1>
            <p className="text-xs text-slate-400">Independent GST, TDS &amp; Tax Compliance Sign-In</p>
          </div>
        </div>

        <div className="mb-5 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
          Dedicated to authorized <span className="font-semibold">AUDIT_USER</span> &amp; Compliance Officers. Source operational ledgers are strictly read-only.
        </div>

        {error && (
          <div className="mb-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Audit Email or Username</label>
            <input
              type="text"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="auditor@company.in"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-white placeholder-slate-500 focus:border-amber-400 focus:outline-none"
              autoComplete="username"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-sm text-white placeholder-slate-500 focus:border-amber-400 focus:outline-none"
              autoComplete="current-password"
            />
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={rememberMe}
              onChange={(e) => setRememberMe(e.target.checked)}
              className="rounded border-slate-700 bg-slate-950"
            />
            Keep Audit session active for 7 days
          </label>

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-amber-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-amber-400 disabled:opacity-60"
          >
            <Lock className="h-4 w-4" />
            {submitting ? "Authenticating..." : "Sign In to Audit Portal"}
          </button>
        </form>
      </div>
    </div>
  );
}
