"use client";

import React, { useEffect } from "react";
import {
  Box,
  Button,
  Dialog,
  IconButton,
  Paper,
  Stack,
  Typography,
} from "@mui/material";
import CloseIcon from "@mui/icons-material/Close";
import ReplayIcon from "@mui/icons-material/Replay";
import ArrowForwardIcon from "@mui/icons-material/ArrowForward";
import { AnimatePresence, motion } from "framer-motion";
import {
  AnimatedStatusLottie,
  NotificationStatusType,
  preloadNotificationAnimations,
} from "./AnimatedStatusLottie";
import { useNotificationUIStore } from "@/services/notification-ui-service";

const VARIANT_THEME: Record<
  NotificationStatusType,
  { accent: string; softBg: string; softBorder: string; titleColor: string }
> = {
  success: {
    accent: "#16A34A",
    softBg: "#F0FDF4",
    softBorder: "#BBF7D0",
    titleColor: "#14532D",
  },
  failure: {
    accent: "#DC2626",
    softBg: "#FEF2F2",
    softBorder: "#FECACA",
    titleColor: "#7F1D1D",
  },
  warning: {
    accent: "#D97706",
    softBg: "#FFFBEB",
    softBorder: "#FDE68A",
    titleColor: "#78350F",
  },
};

export const GlobalNotificationHost: React.FC = () => {
  const { toasts, dialog, dismissToast, dismissDialog } = useNotificationUIStore();

  useEffect(() => {
    preloadNotificationAnimations();
  }, []);

  const dialogTheme = dialog ? VARIANT_THEME[dialog.type] : VARIANT_THEME.success;

  return (
    <>
      {/* ── 1. COMPACT NON-BLOCKING ANIMATED TOAST STACK ── */}
      <Box
        aria-live="polite"
        sx={{
          position: "fixed",
          bottom: { xs: 78, sm: 20 },
          right: { xs: 12, sm: 20 },
          left: { xs: 12, sm: "auto" },
          zIndex: 1450,
          display: "flex",
          flexDirection: "column",
          gap: 1.25,
          maxWidth: { xs: "100%", sm: 410 },
          pointerEvents: "none",
        }}
      >
        <AnimatePresence>
          {toasts.map((t) => {
            const theme = VARIANT_THEME[t.type];
            return (
              <motion.div
                key={t.id}
                initial={{ opacity: 0, y: 16, scale: 0.97 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: 10, scale: 0.97 }}
                transition={{ duration: 0.2 }}
                style={{ pointerEvents: "auto" }}
              >
                <Paper
                  role={t.type === "failure" ? "alert" : "status"}
                  aria-live={t.type === "failure" ? "assertive" : "polite"}
                  data-testid={`n4y-toast-${t.type}`}
                  elevation={0}
                  sx={{
                    p: 1.5,
                    borderRadius: "14px",
                    bgcolor: "#FFFFFF",
                    border: `1px solid ${theme.softBorder}`,
                    borderLeft: `4px solid ${theme.accent}`,
                    boxShadow: "0 14px 36px rgba(15, 23, 42, 0.14)",
                    display: "flex",
                    alignItems: "center",
                    gap: 1.25,
                  }}
                >
                  <AnimatedStatusLottie
                    type={t.type}
                    size={68}
                    testId={`toast-lottie-${t.type}`}
                  />

                  <Box sx={{ minWidth: 0, flex: 1 }}>
                    <Typography
                      sx={{
                        fontWeight: 900,
                        fontSize: "13px",
                        color: theme.titleColor,
                        lineHeight: 1.25,
                      }}
                    >
                      {t.title}
                    </Typography>
                    <Typography
                      sx={{
                        fontSize: "12px",
                        color: "#475569",
                        mt: 0.35,
                        lineHeight: 1.35,
                        wordBreak: "break-word",
                      }}
                    >
                      {t.description}
                    </Typography>

                    {t.recoveryHint && (
                      <Typography
                        sx={{
                          fontSize: "11px",
                          fontWeight: 700,
                          color: theme.accent,
                          mt: 0.4,
                        }}
                      >
                        {t.recoveryHint}
                      </Typography>
                    )}

                    {(t.onRetry || t.onAction) && (
                      <Stack direction="row" spacing={1} sx={{ mt: 0.75 }}>
                        {t.onRetry && (
                          <Button
                            size="small"
                            variant="outlined"
                            startIcon={<ReplayIcon sx={{ fontSize: 13 }} />}
                            onClick={() => {
                              dismissToast(t.id);
                              t.onRetry?.();
                            }}
                            sx={{
                              height: 26,
                              px: 1.25,
                              fontSize: "11px",
                              fontWeight: 800,
                              textTransform: "none",
                              borderColor: theme.accent,
                              color: theme.accent,
                              borderRadius: "6px",
                            }}
                          >
                            {t.retryLabel || "Retry"}
                          </Button>
                        )}
                        {t.onAction && t.actionLabel && (
                          <Button
                            size="small"
                            variant="contained"
                            onClick={() => {
                              dismissToast(t.id);
                              t.onAction?.();
                            }}
                            sx={{
                              height: 26,
                              px: 1.25,
                              fontSize: "11px",
                              fontWeight: 800,
                              textTransform: "none",
                              bgcolor: theme.accent,
                              color: "#FFFFFF",
                              borderRadius: "6px",
                            }}
                          >
                            {t.actionLabel}
                          </Button>
                        )}
                      </Stack>
                    )}
                  </Box>

                  <IconButton
                    size="small"
                    aria-label="Close notification"
                    onClick={() => dismissToast(t.id)}
                    sx={{
                      alignSelf: "flex-start",
                      color: "#64748B",
                      p: 0.35,
                      "&:hover": { color: "#0F172A", bgcolor: "#F1F5F9" },
                    }}
                  >
                    <CloseIcon sx={{ fontSize: 16 }} />
                  </IconButton>
                </Paper>
              </motion.div>
            );
          })}
        </AnimatePresence>
      </Box>

      {/* ── 2. CENTERED COMPACT CONFIRMATION DIALOG (MAJOR OPERATIONS) ── */}
      <Dialog
        open={Boolean(dialog)}
        onClose={dismissDialog}
        maxWidth={false}
        slotProps={{
          backdrop: {
            sx: {
              backgroundColor: "rgba(15, 23, 42, 0.45)",
              backdropFilter: "blur(2px)",
            },
          },
          paper: {
            "data-testid": dialog ? `n4y-dialog-${dialog.type}` : undefined,
            sx: {
              width: "min(420px, calc(100vw - 32px))",
              borderRadius: "20px",
              p: 0,
              bgcolor: "#FFFFFF",
              color: "#0F172A",
              border: `1px solid ${dialogTheme.softBorder}`,
              boxShadow: "0 24px 48px rgba(15, 23, 42, 0.18)",
              overflow: "hidden",
            },
          },
        }}
      >
        {dialog && (
          <>
            {/* Top Near4You / Status Accent Stripe */}
            <Box
              sx={{
                height: 4,
                width: "100%",
                background:
                  dialog.type === "success"
                    ? "var(--brand-gradient, linear-gradient(90deg, #A20A3A 0%, #FF9933 100%))"
                    : dialogTheme.accent,
              }}
            />

            <Box sx={{ p: { xs: 2.5, sm: 3 }, textAlign: "center", position: "relative" }}>
              <IconButton
                size="small"
                aria-label="Dismiss dialog"
                onClick={dismissDialog}
                sx={{
                  position: "absolute",
                  top: 10,
                  right: 10,
                  color: "#64748B",
                  "&:hover": { bgcolor: "#F1F5F9", color: "#0F172A" },
                }}
              >
                <CloseIcon sx={{ fontSize: 18 }} />
              </IconButton>

              <Box sx={{ display: "flex", justifyContent: "center", mb: 1.5 }}>
                <AnimatedStatusLottie
                  type={dialog.type}
                  size={84}
                  testId={`dialog-lottie-${dialog.type}`}
                />
              </Box>

              <Typography
                sx={{
                  fontWeight: 900,
                  fontSize: "17px",
                  color: dialogTheme.titleColor,
                  lineHeight: 1.3,
                }}
              >
                {dialog.title}
              </Typography>

              <Typography
                sx={{
                  fontSize: "13px",
                  color: "#475569",
                  mt: 0.75,
                  lineHeight: 1.45,
                }}
              >
                {dialog.description}
              </Typography>

              {dialog.reference && (
                <Box
                  sx={{
                    mt: 1.25,
                    px: 1.5,
                    py: 0.6,
                    display: "inline-block",
                    borderRadius: "8px",
                    bgcolor: dialogTheme.softBg,
                    border: `1px solid ${dialogTheme.softBorder}`,
                    fontFamily: "monospace",
                    fontSize: "11.5px",
                    fontWeight: 800,
                    color: dialogTheme.titleColor,
                  }}
                >
                  {dialog.reference}
                </Box>
              )}

              {dialog.recoveryHint && (
                <Box
                  sx={{
                    mt: 1.25,
                    p: 1.25,
                    borderRadius: "10px",
                    bgcolor: dialogTheme.softBg,
                    border: `1px solid ${dialogTheme.softBorder}`,
                    textAlign: "left",
                  }}
                >
                  <Typography
                    sx={{
                      fontSize: "11.5px",
                      fontWeight: 700,
                      color: dialogTheme.titleColor,
                    }}
                  >
                    {dialog.recoveryHint}
                  </Typography>
                </Box>
              )}

              <Stack
                direction={{ xs: "column", sm: "row" }}
                spacing={1.25}
                sx={{ mt: 2.25 }}
              >
                {dialog.onRetry && (
                  <Button
                    fullWidth
                    variant="outlined"
                    startIcon={<ReplayIcon sx={{ fontSize: 16 }} />}
                    onClick={() => {
                      const fn = dialog.onRetry;
                      useNotificationUIStore.setState({ dialog: null });
                      fn?.();
                    }}
                    sx={{
                      height: 44,
                      borderRadius: "10px",
                      fontWeight: 800,
                      textTransform: "none",
                      borderColor: dialogTheme.accent,
                      color: dialogTheme.accent,
                    }}
                  >
                    {dialog.retryLabel || "Retry"}
                  </Button>
                )}

                {dialog.onAction ? (
                  <Button
                    fullWidth
                    variant="contained"
                    endIcon={<ArrowForwardIcon sx={{ fontSize: 16 }} />}
                    onClick={() => {
                      const fn = dialog.onAction;
                      useNotificationUIStore.setState({ dialog: null });
                      fn?.();
                    }}
                    sx={{
                      height: 44,
                      borderRadius: "10px",
                      fontWeight: 900,
                      textTransform: "none",
                      background:
                        dialog.type === "success"
                          ? "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))"
                          : dialogTheme.accent,
                      color: "#FFFFFF",
                    }}
                  >
                    {dialog.actionLabel || "Continue"}
                  </Button>
                ) : (
                  <Button
                    fullWidth
                    variant="contained"
                    onClick={dismissDialog}
                    sx={{
                      height: 44,
                      borderRadius: "10px",
                      fontWeight: 900,
                      textTransform: "none",
                      background:
                        dialog.type === "success"
                          ? "var(--brand-gradient, linear-gradient(135deg, #A20A3A 0%, #FF9933 100%))"
                          : "#1E293B",
                      color: "#FFFFFF",
                    }}
                  >
                    {dialog.closeLabel || (dialog.type === "success" ? "Continue" : "Close")}
                  </Button>
                )}
              </Stack>
            </Box>
          </>
        )}
      </Dialog>
    </>
  );
};

export default GlobalNotificationHost;
