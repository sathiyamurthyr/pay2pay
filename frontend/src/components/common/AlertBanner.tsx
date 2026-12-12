"use client";

import React from "react";
import { Box, IconButton, Stack, Typography } from "@mui/material";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import CancelRoundedIcon from "@mui/icons-material/CancelRounded";
import WarningAmberRoundedIcon from "@mui/icons-material/WarningAmberRounded";
import InfoRoundedIcon from "@mui/icons-material/InfoRounded";
import CloseRoundedIcon from "@mui/icons-material/CloseRounded";

export type AlertBannerSeverity = "success" | "error" | "warning" | "info";

export interface AlertBannerProps {
  severity: AlertBannerSeverity;
  title?: string;
  message: React.ReactNode;
  reference?: string;
  onClose?: () => void;
  className?: string;
  sx?: Record<string, any>;
  "data-testid"?: string;
}

const SEVERITY_CONFIG: Record<
  AlertBannerSeverity,
  {
    defaultTitle: string;
    bg: string;
    border: string;
    accent: string;
    iconBg: string;
    iconColor: string;
    titleColor: string;
    textColor: string;
    role: "alert" | "status";
    Icon: React.ElementType;
  }
> = {
  success: {
    defaultTitle: "Success",
    bg: "#DCFCE7",
    border: "#4ADE80",
    accent: "#16A34A",
    iconBg: "#BBF7D0",
    iconColor: "#15803D",
    titleColor: "#14532D",
    textColor: "#166534",
    role: "status",
    Icon: CheckCircleRoundedIcon,
  },
  error: {
    defaultTitle: "Action Failed",
    bg: "#FEE2E2",
    border: "#F87171",
    accent: "#DC2626",
    iconBg: "#FECACA",
    iconColor: "#B91C1C",
    titleColor: "#7F1D1D",
    textColor: "#991B1B",
    role: "alert",
    Icon: CancelRoundedIcon,
  },
  warning: {
    defaultTitle: "Pending / Attention Required",
    bg: "#FEF3C7",
    border: "#FBBF24",
    accent: "#D97706",
    iconBg: "#FDE68A",
    iconColor: "#B45309",
    titleColor: "#78350F",
    textColor: "#92400E",
    role: "alert",
    Icon: WarningAmberRoundedIcon,
  },
  info: {
    defaultTitle: "Information",
    bg: "#DBEAFE",
    border: "#60A5FA",
    accent: "#2563EB",
    iconBg: "#BFDBFE",
    iconColor: "#1D4ED8",
    titleColor: "#1E3A8A",
    textColor: "#1E40AF",
    role: "status",
    Icon: InfoRoundedIcon,
  },
};

export function AlertBanner({
  severity,
  title,
  message,
  reference,
  onClose,
  className,
  sx,
  "data-testid": testId,
}: AlertBannerProps) {
  const cfg = SEVERITY_CONFIG[severity] || SEVERITY_CONFIG.info;
  const Icon = cfg.Icon;

  return (
    <Box
      role={cfg.role}
      aria-live={cfg.role === "alert" ? "assertive" : "polite"}
      data-testid={testId || `alert-banner-${severity}`}
      className={className}
      sx={{
        display: "flex",
        alignItems: "flex-start",
        gap: { xs: 1.5, sm: 1.75 },
        px: { xs: 1.75, sm: 2.25 },
        py: { xs: 1.5, sm: 1.75 },
        borderRadius: 2.5,
        bgcolor: cfg.bg,
        border: `1.5px solid ${cfg.border}`,
        borderLeft: `5px solid ${cfg.accent}`,
        boxShadow: "0 2px 8px rgba(15, 23, 42, 0.06)",
        ...sx,
      }}
    >
      <Box
        sx={{
          width: 36,
          height: 36,
          borderRadius: 2,
          bgcolor: cfg.iconBg,
          color: cfg.iconColor,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          flexShrink: 0,
          mt: 0.15,
        }}
      >
        <Icon sx={{ fontSize: 24 }} />
      </Box>

      <Stack spacing={0.35} sx={{ flex: 1, minWidth: 0 }}>
        <Typography
          variant="subtitle2"
          sx={{
            color: cfg.titleColor,
            fontWeight: 700,
            fontSize: { xs: "0.9rem", sm: "0.95rem" },
            lineHeight: 1.3,
          }}
        >
          {title || cfg.defaultTitle}
        </Typography>

        <Typography
          variant="body2"
          sx={{
            color: cfg.textColor,
            fontWeight: 600,
            fontSize: { xs: "0.84rem", sm: "0.875rem" },
            lineHeight: 1.45,
            wordBreak: "break-word",
          }}
        >
          {message}
        </Typography>

        {reference && (
          <Typography
            variant="caption"
            sx={{
              color: cfg.titleColor,
              fontWeight: 700,
              fontFamily: "monospace",
              fontSize: "0.78rem",
              mt: 0.25,
            }}
          >
            {reference}
          </Typography>
        )}
      </Stack>

      {onClose && (
        <IconButton
          size="small"
          aria-label="Dismiss notification"
          onClick={onClose}
          sx={{
            color: cfg.titleColor,
            opacity: 0.8,
            flexShrink: 0,
            mt: -0.25,
            mr: -0.5,
            "&:hover": {
              opacity: 1,
              bgcolor: cfg.iconBg,
            },
          }}
        >
          <CloseRoundedIcon fontSize="small" />
        </IconButton>
      )}
    </Box>
  );
}
