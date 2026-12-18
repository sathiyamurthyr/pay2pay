"use client";

import React, { useState } from "react";
import { Box, Button, Chip, Typography } from "@mui/material";
import TabUnselectedOutlinedIcon from "@mui/icons-material/TabUnselectedOutlined";
import RefreshIcon from "@mui/icons-material/Refresh";
import LockOutlinedIcon from "@mui/icons-material/LockOutlined";
import ShieldOutlinedIcon from "@mui/icons-material/ShieldOutlined";

export interface SingleTabBlockedScreenProps {
  portalLabel: string;
  companyName?: string;
  logoUrl?: string | null;
  checking?: boolean;
  hasInFlightTx?: boolean;
  onRetryCheck: () => void;
}

export const SingleTabBlockedScreen: React.FC<SingleTabBlockedScreenProps> = ({
  portalLabel,
  companyName = "SATHUS TECHNOLOGY PRIVATE LIMITED",
  logoUrl = "/branding/logo.svg",
  checking = false,
  hasInFlightTx = false,
  onRetryCheck,
}) => {
  const [imgFailed, setImgFailed] = useState(false);

  return (
    <Box
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="sathus-single-tab-title"
      data-testid="single-tab-blocked-screen"
      sx={{
        position: "fixed",
        inset: 0,
        zIndex: 1380,
        bgcolor: "#FFFFFF",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        p: { xs: 2, sm: 4 },
        overflowY: "auto",
      }}
    >
      <Box
        sx={{
          width: "100%",
          maxWidth: 540,
          bgcolor: "#FFFFFF",
          borderRadius: "20px",
          border: "1px solid #E8E2E5",
          boxShadow: "0 24px 56px -14px rgba(162, 10, 58, 0.14)",
          overflow: "hidden",
        }}
      >
        {/* Top Sathus Accent Bar */}
        <Box sx={{ height: 4, background: "linear-gradient(90deg, #A20A3A 0%, #FF9933 100%)" }} />

        {/* Header */}
        <Box
          sx={{
            px: 3,
            py: 2.25,
            borderBottom: "1px solid #E8E2E5",
            bgcolor: "#FAF8F9",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 1.5,
            flexWrap: "wrap",
          }}
        >
          <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, minWidth: 0 }}>
            <Box
              sx={{
                width: 42,
                height: 42,
                borderRadius: "12px",
                bgcolor: "#FFFFFF",
                border: "1px solid #E8E2E5",
                p: 0.75,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                flexShrink: 0,
              }}
            >
              {!imgFailed && logoUrl ? (
                <img
                  src={logoUrl}
                  alt={companyName}
                  onError={() => setImgFailed(true)}
                  style={{ width: "100%", height: "100%", objectFit: "contain" }}
                />
              ) : (
                <Typography sx={{ fontSize: "13px", fontWeight: 900, color: "#A20A3A" }}>ST</Typography>
              )}
            </Box>
            <Box sx={{ minWidth: 0 }}>
              <Typography sx={{ fontSize: "12.5px", fontWeight: 800, color: "#292329", letterSpacing: "0.03em" }}>
                {companyName}
              </Typography>
              <Typography sx={{ fontSize: "11.5px", color: "#625B60", fontWeight: 600 }}>
                {portalLabel}
              </Typography>
            </Box>
          </Box>

          <Chip
            icon={<LockOutlinedIcon sx={{ fontSize: "14px !important", color: "#A20A3A !important" }} />}
            label="Single Tab Policy"
            size="small"
            sx={{
              height: 24,
              fontSize: "11px",
              fontWeight: 700,
              bgcolor: "#FFF0F4",
              color: "#A20A3A",
              border: "1px solid #F6C2D2",
            }}
          />
        </Box>

        {/* Body */}
        <Box sx={{ p: { xs: 2.5, sm: 3.5 }, textAlign: "center" }}>
          <Box
            sx={{
              width: 60,
              height: 60,
              borderRadius: "18px",
              bgcolor: "#FFF5EB",
              border: "1px solid #FF9933",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              mx: "auto",
              mb: 2,
              color: "#A20A3A",
            }}
          >
            <TabUnselectedOutlinedIcon sx={{ fontSize: 30 }} />
          </Box>

          <Typography
            id="sathus-single-tab-title"
            component="h1"
            sx={{ fontSize: { xs: "18px", sm: "21px" }, fontWeight: 800, color: "#292329", lineHeight: 1.3 }}
          >
            Your account is already open in another browser tab.
          </Typography>

          <Typography sx={{ fontSize: "13.5px", color: "#625B60", mt: 1.25, lineHeight: 1.6 }}>
            Please continue working in your existing tab. Close the other tab before opening a new session.
          </Typography>

          {hasInFlightTx && (
            <Box
              sx={{
                mt: 2.25,
                p: 1.5,
                borderRadius: "12px",
                bgcolor: "#FFF5EB",
                border: "1px solid #FF9933",
                textAlign: "left",
                fontSize: "12px",
                color: "#7C2D12",
              }}
            >
              <strong>Financial Transaction Safety Active:</strong> An active payment workflow in your primary tab is
              protected and will not be interrupted or resubmitted from this window.
            </Box>
          )}

          <Box
            sx={{
              mt: 2.5,
              p: 1.75,
              borderRadius: "12px",
              bgcolor: "#FAF8F9",
              border: "1px solid #E8E2E5",
              display: "flex",
              alignItems: "center",
              gap: 1.25,
              textAlign: "left",
            }}
          >
            <ShieldOutlinedIcon sx={{ fontSize: 20, color: "#A20A3A", flexShrink: 0 }} />
            <Typography sx={{ fontSize: "12px", color: "#625B60", lineHeight: 1.5 }}>
              To protect wallet balances, MPIN authorization, and financial integrity, only one active session tab is
              permitted at a time. Your existing tab remains active and unaffected.
            </Typography>
          </Box>

          <Box sx={{ mt: 3, display: "flex", justifyContent: "center", gap: 1.25, flexWrap: "wrap" }}>
            <Button
              variant="contained"
              onClick={onRetryCheck}
              disabled={checking}
              startIcon={
                <RefreshIcon
                  sx={{
                    fontSize: 17,
                    animation: checking ? "spin 0.8s linear infinite" : "none",
                    "@keyframes spin": { "0%": { transform: "rotate(0deg)" }, "100%": { transform: "rotate(360deg)" } },
                  }}
                />
              }
              sx={{
                bgcolor: "#A20A3A",
                color: "#FFFFFF",
                fontWeight: 700,
                fontSize: "13px",
                textTransform: "none",
                borderRadius: "10px",
                px: 2.75,
                py: 1.05,
                boxShadow: "none",
                "&:hover": { bgcolor: "#86072F", boxShadow: "none" },
              }}
            >
              {checking ? "Checking Active Tab..." : "I Closed the Other Tab — Continue Here"}
            </Button>
          </Box>
        </Box>
      </Box>
    </Box>
  );
};

export default SingleTabBlockedScreen;
