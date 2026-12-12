"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { ShieldCheck, AlertTriangle, CheckCircle2, UserCheck, Building2 } from "lucide-react";

interface PublicCardPayload {
  qr_token: string;
  customer_name: string;
  customer_number: string;
  masked_mobile: string;
  registration_status: string;
  verification_status: string;
  verification_method: string;
  registration_date: string;
  company: {
    company_name: string;
    display_name: string;
    primary_colour: string;
    secondary_colour: string;
    logo_url: string;
    website?: string;
  };
}

export default function VerifyCustomerPublicPage() {
  const params = useParams();
  const token = (params?.token as string) || "";
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [card, setCard] = useState<PublicCardPayload | null>(null);

  useEffect(() => {
    if (!token) {
      setError("Missing verification token.");
      setLoading(false);
      return;
    }
    let active = true;
    fetch(`/api/v1/payout-workflow/customer-card/verify/${encodeURIComponent(token)}`, {
      cache: "no-store",
    })
      .then(async (res) => {
        const json = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(json?.detail || "Unable to verify customer token.");
        }
        return json?.data;
      })
      .then((data) => {
        if (active) {
          setCard(data);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err?.message || "Verification failed.");
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [token]);

  const primary = card?.company?.primary_colour || "#A20A3A";
  const secondary = card?.company?.secondary_colour || "#EDC11E";
  const brandName = card?.company?.display_name || card?.company?.company_name || "Near4You";

  return (
    <div className="min-h-screen bg-[#FAF8F9] flex flex-col items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl border border-[#E8E2E5] shadow-lg overflow-hidden">
        <div className="h-2 w-full" style={{ backgroundColor: secondary }} />
        <div className="px-6 py-5 text-white flex items-center gap-3" style={{ backgroundColor: primary }}>
          <div className="w-10 h-10 rounded-xl bg-white p-1.5 flex items-center justify-center shrink-0">
            {card?.company?.logo_url ? (
              <img src={card.company.logo_url} alt={brandName} className="max-w-full max-h-full object-contain" />
            ) : (
              <Building2 className="w-5 h-5" style={{ color: primary }} />
            )}
          </div>
          <div>
            <h1 className="text-base font-extrabold">{brandName}</h1>
            <p className="text-[11px] opacity-90">Official Customer Identity Verification</p>
          </div>
        </div>

        <div className="p-6">
          {loading ? (
            <div className="py-10 text-center space-y-2">
              <div className="w-8 h-8 border-2 border-slate-300 border-t-slate-800 rounded-full animate-spin mx-auto" />
              <p className="text-xs font-semibold text-slate-500">Validating secure QR token...</p>
            </div>
          ) : error ? (
            <div className="py-6 text-center space-y-3">
              <div className="w-12 h-12 rounded-full bg-red-50 text-red-600 flex items-center justify-center mx-auto">
                <AlertTriangle className="w-6 h-6" />
              </div>
              <h2 className="text-base font-extrabold text-slate-900">Verification Unavailable</h2>
              <p className="text-xs text-slate-600">{error}</p>
            </div>
          ) : card ? (
            <div className="space-y-4">
              <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800">
                <ShieldCheck className="w-5 h-5 shrink-0 text-emerald-600" />
                <div className="text-xs font-bold">
                  Verified Customer Profile ({card.verification_method} {card.verification_status})
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 divide-y divide-slate-100 text-xs">
                <div className="px-4 py-3 flex justify-between gap-2">
                  <span className="text-slate-500 font-semibold">Customer Name</span>
                  <span className="font-extrabold text-slate-900 text-right">{card.customer_name}</span>
                </div>
                <div className="px-4 py-3 flex justify-between gap-2">
                  <span className="text-slate-500 font-semibold">Customer ID</span>
                  <span className="font-mono font-bold text-slate-900">{card.customer_number}</span>
                </div>
                <div className="px-4 py-3 flex justify-between gap-2">
                  <span className="text-slate-500 font-semibold">Mobile (Masked)</span>
                  <span className="font-mono font-bold text-slate-900">{card.masked_mobile}</span>
                </div>
                <div className="px-4 py-3 flex justify-between gap-2">
                  <span className="text-slate-500 font-semibold">Registration Status</span>
                  <span className="inline-flex items-center gap-1 font-bold text-emerald-700">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    {card.registration_status}
                  </span>
                </div>
                <div className="px-4 py-3 flex justify-between gap-2">
                  <span className="text-slate-500 font-semibold">Registered On</span>
                  <span className="font-semibold text-slate-800">{card.registration_date}</span>
                </div>
              </div>

              <div className="flex items-center justify-center gap-1.5 text-[11px] text-slate-500 pt-1">
                <UserCheck className="w-3.5 h-3.5" />
                <span>Verified by {card.company.company_name}</span>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
