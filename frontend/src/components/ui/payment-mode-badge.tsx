"use client";

import React, { useEffect, useState } from "react";
import { Box, Tooltip, Typography } from "@mui/material";
import AccountBalanceIcon from "@mui/icons-material/AccountBalance";

export type SupportedPaymentMode = "IMPS" | "NEFT" | "RTGS" | "UPI";

interface PaymentModeMeta {
  code: string;
  fullName: string;
  logoPath: string;
  bgColor: string;
  borderColor: string;
  textColor: string;
}

const PAYMENT_MODE_META: Record<string, PaymentModeMeta> = {
  IMPS: {
    code: "IMPS",
    fullName: "Immediate Payment Service (IMPS)",
    logoPath: "/payment-modes/imps.svg",
    bgColor: "#FFF7ED",
    borderColor: "#FED7AA",
    textColor: "#C2410C",
  },
  NEFT: {
    code: "NEFT",
    fullName: "National Electronic Funds Transfer (NEFT)",
    logoPath: "/payment-modes/neft.svg",
    bgColor: "#EFF6FF",
    borderColor: "#BFDBFE",
    textColor: "#1D4ED8",
  },
  RTGS: {
    code: "RTGS",
    fullName: "Real Time Gross Settlement (RTGS)",
    logoPath: "/payment-modes/rtgs.svg",
    bgColor: "#F0F9FF",
    borderColor: "#BAE6FD",
    textColor: "#0369A1",
  },
  UPI: {
    code: "UPI",
    fullName: "Unified Payments Interface (UPI)",
    logoPath: "/payment-modes/upi.svg",
    bgColor: "#F0FDF4",
    borderColor: "#BBF7D0",
    textColor: "#15803D",
  },
};

export interface PaymentModeBadgeProps {
  mode?: string | null;
  testId?: string;
}

export const PaymentModeBadge: React.FC<PaymentModeBadgeProps> = ({
  mode,
  testId = "payment-mode-badge",
}) => {
  const normalized = String(mode || "").trim().toUpperCase();
  const meta: PaymentModeMeta = PAYMENT_MODE_META[normalized] || {
    code: normalized || "TRANSFER",
    fullName: normalized ? `${normalized} Payment Mode` : "Electronic Payment Transfer",
    logoPath: "",
    bgColor: "#FAF8F9",
    borderColor: "#E2E8F0",
    textColor: "#334155",
  };

  const [imgError, setImgError] = useState(false);
  useEffect(() => {
    setImgError(false);
  }, [meta.logoPath]);

  return (
    <Tooltip title={meta.fullName} arrow enterDelay={100} enterTouchDelay={0}>
      <Box
        component="span"
        tabIndex={0}
        role="img"
        aria-label={meta.fullName}
        data-testid={testId}
        data-payment-mode={meta.code}
        sx={{
          display: "inline-flex",
          alignItems: "center",
          gap: 0.75,
          px: 1.15,
          py: 0.35,
          borderRadius: "999px",
          bgcolor: meta.bgColor,
          border: `1px solid ${meta.borderColor}`,
          cursor: "default",
          "&:focus-visible": {
            outline: "2px solid var(--brand-primary, #A20A3A)",
            outlineOffset: "2px",
          },
        }}
      >
        {meta.logoPath && !imgError ? (
          <Box
            component="img"
            src={meta.logoPath}
            alt={meta.code}
            onError={() => setImgError(true)}
            data-testid={`${testId}-logo`}
            sx={{
              width: 20,
              height: 20,
              objectFit: "contain",
              borderRadius: "4px",
              display: "block",
              flexShrink: 0,
            }}
          />
        ) : (
          <AccountBalanceIcon
            data-testid={`${testId}-fallback`}
            sx={{ fontSize: 16, color: meta.textColor, flexShrink: 0 }}
          />
        )}
        <Typography
          component="span"
          sx={{
            fontSize: "11.5px",
            fontWeight: 900,
            letterSpacing: "0.04em",
            color: meta.textColor,
            lineHeight: 1,
          }}
        >
          {meta.code}
        </Typography>
      </Box>
    </Tooltip>
  );
};
