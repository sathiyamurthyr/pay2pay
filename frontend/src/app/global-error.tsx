"use client";

import React, { useEffect, useState } from "react";
import { classifyRecoveryError, getInFlightFinancialTransactions } from "@/lib/recovery-manager";

interface GlobalErrorProps {
  error: Error & { digest?: string };
  reset: () => void;
}

export default function GlobalError({ error, reset }: GlobalErrorProps) {
  const [descriptor] = useState(() =>
    classifyRecoveryError({
      message: error?.message || "Critical application initialization failure",
      source: "RENDER",
      module: typeof window !== "undefined" ? window.location.pathname : "root",
    })
  );
  const [inFlightCount, setInFlightCount] = useState(0);
  const [checking, setChecking] = useState(false);

  useEffect(() => {
    setInFlightCount(getInFlightFinancialTransactions().length);
  }, []);

  const handleRetry = async () => {
    setChecking(true);
    try {
      const res = await fetch("/api/v1/health/status", {
        method: "GET",
        cache: "no-store",
        headers: { "X-Sathus-Recovery-Probe": "1" },
      });
      if (res.ok) {
        reset();
        return;
      }
    } catch {
      // keep showing recovery screen safely
    } finally {
      setChecking(false);
    }
  };

  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          backgroundColor: "#FFFFFF",
          color: "#1F2937",
          fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "24px",
        }}
      >
        <div
          style={{
            width: "100%",
            maxWidth: "560px",
            backgroundColor: "#FFFFFF",
            border: "1px solid #E5E7EB",
            borderRadius: "20px",
            boxShadow: "0 16px 40px -12px rgba(162, 10, 58, 0.12)",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              height: "5px",
              background: "linear-gradient(90deg, #A20A3A 0%, #FF9933 100%)",
            }}
          />
          <div style={{ padding: "28px" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "12px", marginBottom: "20px" }}>
              <img
                src="/branding/logo.svg"
                alt="Sathus Technology"
                style={{ width: "44px", height: "44px", objectFit: "contain" }}
              />
              <div>
                <div style={{ fontSize: "13px", fontWeight: 800, color: "#A20A3A", letterSpacing: "0.04em" }}>
                  SATHUS TECHNOLOGY PRIVATE LIMITED
                </div>
                <div style={{ fontSize: "12px", color: "#6B7280" }}>Application Recovery</div>
              </div>
            </div>

            <h1 style={{ margin: "0 0 8px", fontSize: "24px", fontWeight: 800, color: "#111827" }}>
              We&apos;re reconnecting you
            </h1>
            <p style={{ margin: "0 0 18px", fontSize: "14px", color: "#4B5563", lineHeight: 1.5 }}>
              Our services are temporarily unavailable. Please wait while we restore your connection.
            </p>

            {inFlightCount > 0 && (
              <div
                style={{
                  marginBottom: "16px",
                  padding: "12px 14px",
                  backgroundColor: "#FFF5EB",
                  border: "1px solid #FF9933",
                  borderRadius: "10px",
                  fontSize: "13px",
                  color: "#7C2D12",
                }}
              >
                <strong>Transaction Safety Active:</strong> An in-flight financial transaction will not be
                automatically resubmitted. Verify its final status in Transaction Reports after reconnection.
              </div>
            )}

            <div
              style={{
                backgroundColor: "#FAF8F9",
                border: "1px solid #E5E7EB",
                borderRadius: "12px",
                padding: "14px 16px",
                fontSize: "13px",
                marginBottom: "20px",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "6px" }}>
                <span style={{ color: "#6B7280" }}>Error Category</span>
                <strong style={{ color: "#A20A3A" }}>{descriptor.category}</strong>
              </div>
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span style={{ color: "#6B7280" }}>Error Reference ID</span>
                <code style={{ color: "#111827", fontWeight: 700 }}>{descriptor.referenceId}</code>
              </div>
            </div>

            <div style={{ display: "flex", gap: "10px", flexWrap: "wrap" }}>
              <button
                type="button"
                onClick={handleRetry}
                disabled={checking}
                style={{
                  flex: 1,
                  minWidth: "160px",
                  backgroundColor: "#A20A3A",
                  color: "#FFFFFF",
                  border: "none",
                  borderRadius: "10px",
                  padding: "12px 18px",
                  fontSize: "14px",
                  fontWeight: 700,
                  cursor: checking ? "wait" : "pointer",
                }}
              >
                {checking ? "Checking Connection..." : "Retry Connection"}
              </button>
              <button
                type="button"
                onClick={() => window.location.reload()}
                style={{
                  backgroundColor: "#FFFFFF",
                  color: "#374151",
                  border: "1px solid #D1D5DB",
                  borderRadius: "10px",
                  padding: "12px 18px",
                  fontSize: "14px",
                  fontWeight: 600,
                  cursor: "pointer",
                }}
              >
                Reload Portal
              </button>
            </div>
          </div>
        </div>
      </body>
    </html>
  );
}
