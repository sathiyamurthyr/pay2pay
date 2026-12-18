"use client";

import React, { useEffect, useState } from "react";
import { Shield, Lock, CheckCircle2, AlertCircle, KeyRound, Database, MapPin, Monitor, Clock, RefreshCw, ExternalLink } from "lucide-react";
import apiClient from "@/lib/api";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { RetailerCryptoVault } from "@/components/security/RetailerCryptoVault";

export default function RetailerSecurityPage() {
  const branding = useCompanyBranding();
  const [activeTab, setActiveTab] = useState<"pin" | "vault" | "activity">("vault");
  const [pin, setPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");
  const [message, setMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [loginHistory, setLoginHistory] = useState<any[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const loadLoginHistory = async () => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const res = await apiClient.get("/auth/enterprise/login-history?limit=15");
      setLoginHistory(Array.isArray(res.data?.items) ? res.data.items : []);
    } catch (err: any) {
      setHistoryError(err?.response?.data?.detail || "Unable to load recent login activity.");
    } finally {
      setHistoryLoading(false);
    }
  };

  useEffect(() => {
    if (activeTab === "activity") {
      loadLoginHistory();
    }
  }, [activeTab]);

  const handleUpdatePin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!/^\d{4}$/.test(pin)) {
      setMessage({ type: "error", text: "Security PIN must be exactly 4 numeric digits" });
      return;
    }
    if (pin !== confirmPin) {
      setMessage({ type: "error", text: "PIN confirmation does not match" });
      return;
    }

    setLoading(true);
    setMessage(null);
    try {
      const res = await apiClient.post("/auth/security/pin", {
        pin: pin.trim(),
        confirm_pin: confirmPin.trim(),
      });
      if (res.data && res.data.success !== false) {
        setMessage({ type: "success", text: "Security PIN updated successfully!" });
        setPin("");
        setConfirmPin("");
      } else {
        throw new Error(res.data?.message || "PIN update failed");
      }
    } catch (err: any) {
      const detail = err?.response?.data?.detail || err?.message || "Failed to update Security PIN. Please try again.";
      setMessage({ type: "error", text: String(detail) });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto px-3 py-3 sm:px-4 sm:py-4 ent-animate-in space-y-3">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <div className="flex items-center gap-3">
          <div
            className="w-10 h-10 rounded-xl flex items-center justify-center shadow-xs"
            style={{
              backgroundColor: branding.primary_colour ? `${branding.primary_colour}15` : "#EFF6FF",
              color: branding.primary_colour || "#2563EB",
            }}
          >
            <Shield className="w-5 h-5" />
          </div>
          <div>
            <h1 className="ent-page-title">Retailer Security & Data Vault</h1>
            <p className="ent-caption mt-0.5">
              {branding.display_name} Cryptographic Security & Privacy Management
            </p>
          </div>
        </div>

        {/* Tab Switcher */}
        <div className="flex items-center gap-1 p-1 rounded-xl bg-[var(--company-background,#F8FAFC)] border border-[var(--company-border,#E2E8F0)] self-start sm:self-auto">
          <button
            type="button"
            onClick={() => setActiveTab("vault")}
            className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              activeTab === "vault"
                ? "bg-[var(--company-button)] text-[var(--company-button-text)] shadow-sm"
                : "text-slate-600 hover:text-[var(--company-text,#0F172A)]"
            }`}
          >
            <Database className="w-3.5 h-3.5" />
            <span>Data Encryption Vault</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("pin")}
            className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              activeTab === "pin"
                ? "bg-[var(--company-button)] text-[var(--company-button-text)] shadow-sm"
                : "text-slate-600 hover:text-[var(--company-text,#0F172A)]"
            }`}
          >
            <KeyRound className="w-3.5 h-3.5" />
            <span>Security PIN</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("activity")}
            className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition ${
              activeTab === "activity"
                ? "bg-[var(--company-button)] text-[var(--company-button-text)] shadow-sm"
                : "text-slate-600 hover:text-[var(--company-text,#0F172A)]"
            }`}
          >
            <MapPin className="w-3.5 h-3.5" />
            <span>Recent Login Activity</span>
          </button>
        </div>
      </div>

      {/* Vault Tab */}
      {activeTab === "vault" && (
        <div className="ent-animate-in">
          <RetailerCryptoVault />
        </div>
      )}

      {/* PIN Security Tab */}
      {activeTab === "pin" && (
        <div className="ent-card p-6 sm:p-8 space-y-6 ent-animate-in max-w-xl mx-auto">
          <div>
            <h2 className="ent-card-title flex items-center gap-2">
              <Lock className="w-4 h-4 text-slate-500" />
              Transaction Security PIN
            </h2>
            <p className="ent-body text-xs mt-1 text-slate-500">
              Your 4-digit security PIN authorizes high-value transfers, wallet operations, and unlocks screen lock sessions across {branding.display_name}.
            </p>
          </div>

          {/* Feedback Alert */}
          {message && (
            <div
              className={`p-3.5 rounded-xl border flex items-center gap-2.5 text-xs font-medium ent-animate-in ${
                message.type === "success"
                  ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                  : "bg-rose-50 border-rose-200 text-rose-800"
              }`}
            >
              {message.type === "success" ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
              ) : (
                <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
              )}
              <span>{message.text}</span>
            </div>
          )}

          <form onSubmit={handleUpdatePin} className="space-y-4">
            <div>
              <label className="ent-label" htmlFor="new-pin">
                New 4-Digit Security PIN
              </label>
              <input
                id="new-pin"
                className="ent-input tracking-widest text-center text-lg font-bold"
                type="password"
                inputMode="numeric"
                maxLength={4}
                placeholder="••••"
                value={pin}
                onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 4))}
                required
              />
            </div>

            <div>
              <label className="ent-label" htmlFor="confirm-pin">
                Confirm New 4-Digit Security PIN
              </label>
              <input
                id="confirm-pin"
                className="ent-input tracking-widest text-center text-lg font-bold"
                type="password"
                inputMode="numeric"
                maxLength={4}
                placeholder="••••"
                value={confirmPin}
                onChange={(e) => setConfirmPin(e.target.value.replace(/\D/g, "").slice(0, 4))}
                required
              />
            </div>

            <button
              type="submit"
              disabled={loading || pin.length !== 4 || pin !== confirmPin}
              className="ent-btn ent-btn-primary w-full py-3 text-sm font-semibold rounded-xl flex items-center justify-center gap-2"
              style={{
                backgroundColor: branding.primary_colour || undefined,
              }}
            >
              <Lock className="w-4 h-4" />
              {loading ? "Updating PIN..." : "Update Security PIN"}
            </button>
          </form>

          <div className="ent-card-alt p-4 space-y-1.5 text-xs text-slate-500">
            <p className="font-semibold text-slate-700">Security Guidelines:</p>
            <ul className="list-disc pl-4 space-y-1">
              <li>Never share your security PIN with anyone, including customer support.</li>
              <li>Avoid using consecutive digits (e.g. 1234) or your birth year.</li>
              <li>All PIN changes are cryptographically hashed and audited under your account.</li>
            </ul>
          </div>
        </div>
      )}

      {/* Recent Login Activity Tab */}
      {activeTab === "activity" && (
        <div className="ent-card p-5 sm:p-6 space-y-4 ent-animate-in">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="ent-card-title flex items-center gap-2">
                <Clock className="w-4 h-4 text-slate-500" />
                Recent Login Activity
              </h2>
              <p className="ent-caption mt-0.5 text-slate-500">
                Verified sessions, device details, and browser-permitted login locations for your account.
              </p>
            </div>
            <button
              type="button"
              onClick={loadLoginHistory}
              disabled={historyLoading}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${historyLoading ? "animate-spin" : ""}`} />
              <span>Refresh</span>
            </button>
          </div>

          {historyError && (
            <div className="p-3 rounded-xl border bg-rose-50 border-rose-200 text-rose-800 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{historyError}</span>
            </div>
          )}

          {historyLoading ? (
            <div className="py-8 text-center text-xs text-slate-500">Loading login activity...</div>
          ) : loginHistory.length === 0 ? (
            <div className="py-8 text-center text-xs text-slate-500">No login activity recorded yet.</div>
          ) : (
            <div className="space-y-3">
              {loginHistory.map((item) => {
                const hasGeo =
                  String(item.location_permission_status || "").toUpperCase() === "GRANTED" &&
                  item.latitude != null &&
                  item.longitude != null;
                const latNum = hasGeo ? Number(item.latitude) : null;
                const lngNum = hasGeo ? Number(item.longitude) : null;
                const latStr = latNum !== null && Number.isFinite(latNum) ? latNum.toFixed(6) : null;
                const lngStr = lngNum !== null && Number.isFinite(lngNum) ? lngNum.toFixed(6) : null;
                const mapsUrl =
                  hasGeo && latStr && lngStr
                    ? `https://www.google.com/maps?q=${latStr},${lngStr}`
                    : null;

                const cleanCity = (item.city || "").trim();
                const cleanDistrict = (item.district || "").trim();
                const cleanState = (item.state || "").trim();
                const cleanCountry = (item.country || "").trim();
                const districtState =
                  cleanDistrict && cleanState
                    ? cleanDistrict.toLowerCase() === cleanState.toLowerCase() ||
                      (cleanCity && cleanDistrict.toLowerCase() === cleanCity.toLowerCase())
                      ? cleanState
                      : `${cleanDistrict}, ${cleanState}`
                    : cleanState || cleanDistrict;

                const placeParts = [cleanCity, districtState, cleanCountry].filter(
                  (part, idx, arr) =>
                    Boolean(part) &&
                    arr.findIndex((p) => p.toLowerCase() === part.toLowerCase()) === idx
                );
                const placeSummary = placeParts.join(", ");
                const hasApproxLoc = !hasGeo && Boolean(placeSummary || item.address);

                const formattedDateTime = (() => {
                  if (!item.logged_in_at) return "--";
                  const tz = item.login_timezone || "Asia/Kolkata";
                  try {
                    return new Intl.DateTimeFormat("en-IN", {
                      timeZone: tz,
                      dateStyle: "medium",
                      timeStyle: "medium",
                      timeZoneName: "short",
                    }).format(new Date(item.logged_in_at));
                  } catch {
                    return new Date(item.logged_in_at).toLocaleString();
                  }
                })();

                return (
                  <div
                    key={item.login_event_id || item.session_id}
                    data-testid="login-activity-card"
                    className="p-4 rounded-xl border border-[#E8E2E5] bg-white space-y-3"
                  >
                    <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                      <div className="space-y-1.5 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#292329]">
                            <Monitor className="w-3.5 h-3.5 text-[#A20A3A]" />
                            {item.device_type} &bull; {item.os_name}{" "}
                            {item.os_version && item.os_version !== "Unknown" ? item.os_version : ""} &bull;{" "}
                            {item.browser}{" "}
                            {item.browser_version && item.browser_version !== "Unknown" ? item.browser_version : ""}
                          </span>
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#FAF8F9] border border-[#E8E2E5] text-[#292329]">
                            {item.login_method}
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                              hasGeo
                                ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                                : hasApproxLoc
                                ? "bg-[#FFF4E8] text-[#9A4D00] border border-[#FF9933]"
                                : "bg-amber-50 text-amber-800 border border-amber-200"
                            }`}
                          >
                            {hasGeo
                              ? "GPS-Verified"
                              : hasApproxLoc
                              ? "Approximate (IP-Based)"
                              : "Location unavailable"}{" "}
                            &bull; Location: {item.location_permission_status}
                          </span>
                        </div>
                      </div>
                      <div className="text-left sm:text-right text-[11px] text-[#625B60] space-y-0.5 shrink-0">
                        <div className="font-mono font-semibold text-[#292329]">IP: {item.ip_address || "--"}</div>
                        <div className="font-medium text-[#292329]">{formattedDateTime}</div>
                        <div className="text-[10px] text-[#625B60]">{item.login_timezone || "Asia/Kolkata"}</div>
                      </div>
                    </div>

                    {hasGeo && mapsUrl ? (
                      <div className="rounded-xl border border-[#A20A3A]/30 border-t-4 border-t-[#A20A3A] bg-white p-3.5 space-y-2.5">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                          <a
                            href={mapsUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            data-testid="login-location-map-link"
                            className="group block space-y-1 min-w-0 flex-1"
                          >
                            <div className="text-[10px] font-extrabold uppercase tracking-wider text-[#A20A3A] flex items-center gap-1.5">
                              <MapPin className="w-3.5 h-3.5 text-[#A20A3A] shrink-0" />
                              <span>Verified Login Location</span>
                            </div>
                            <div className="text-sm font-extrabold text-[#292329] group-hover:text-[#A20A3A] transition-colors">
                              {placeSummary || item.address || "Verified Location"}
                            </div>
                            {item.address && item.address !== placeSummary && (
                              <div className="text-xs text-[#625B60] break-words">{item.address}</div>
                            )}
                          </a>

                          <a
                            href={mapsUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            data-testid="view-location-google-maps-btn"
                            className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-bold text-white shrink-0 transition-opacity hover:opacity-95"
                            style={{
                              backgroundColor: "#A20A3A",
                              borderBottom: "2px solid #FF9933",
                            }}
                          >
                            <MapPin className="w-3.5 h-3.5" />
                            <span>View Location on Google Maps</span>
                            <ExternalLink className="w-3 h-3" />
                          </a>
                        </div>

                        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 pt-2 border-t border-[#E8E2E5] text-[11px] bg-[#FAF8F9] p-2.5 rounded-lg">
                          <div>
                            <span className="text-[#625B60] block text-[10px] font-semibold">City</span>
                            <span className="font-bold text-[#292329]">{cleanCity || "--"}</span>
                          </div>
                          <div>
                            <span className="text-[#625B60] block text-[10px] font-semibold">District / State</span>
                            <span className="font-bold text-[#292329]">{districtState || "--"}</span>
                          </div>
                          <div>
                            <span className="text-[#625B60] block text-[10px] font-semibold">Country</span>
                            <span className="font-bold text-[#292329]">{cleanCountry || "--"}</span>
                          </div>
                          <div>
                            <span className="text-[#625B60] block text-[10px] font-semibold">Latitude</span>
                            <span className="font-mono font-bold text-[#292329]">{latStr}</span>
                          </div>
                          <div>
                            <span className="text-[#625B60] block text-[10px] font-semibold">Longitude</span>
                            <span className="font-mono font-bold text-[#292329]">
                              {lngStr}
                              {item.accuracy_meters != null ? ` (±${Number(item.accuracy_meters).toFixed(1)} m)` : ""}
                            </span>
                          </div>
                        </div>
                      </div>
                    ) : hasApproxLoc ? (
                      <div className="rounded-xl border border-[#FF9933] bg-[#FAF8F9] p-3 space-y-1">
                        <div className="text-[10px] font-extrabold uppercase tracking-wider text-[#9A4D00] flex items-center gap-1.5">
                          <MapPin className="w-3.5 h-3.5 text-[#FF9933]" />
                          <span>Approximate Login Location (IP-Based)</span>
                        </div>
                        <div className="text-xs font-bold text-[#292329]">
                          {placeSummary || item.address}
                        </div>
                        <div className="text-[11px] text-[#625B60]">
                          Browser GPS permission was not shared; approximate region derived from login IP.
                        </div>
                      </div>
                    ) : (
                      <div className="rounded-xl border border-[#E8E2E5] bg-[#FAF8F9] p-3 flex items-start gap-2 text-xs text-[#625B60]">
                        <MapPin className="w-3.5 h-3.5 text-[#FF9933] shrink-0 mt-0.5" />
                        <div>
                          <span className="font-bold text-[#292329]">Location unavailable</span>
                          <span className="block text-[11px]">
                            Current device location was not shared or could not be determined.
                          </span>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
