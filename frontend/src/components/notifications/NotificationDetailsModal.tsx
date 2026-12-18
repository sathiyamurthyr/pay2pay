"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import {
  Box,
  Button,
  Chip,
  Dialog,
  DialogContent,
  DialogTitle,
  Divider,
  IconButton,
  Stack,
  Typography,
} from "@mui/material";
import CloseIcon from "@mui/icons-material/Close";
import ContentCopyIcon from "@mui/icons-material/ContentCopy";
import DoneIcon from "@mui/icons-material/Done";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import CheckCircleOutlinedIcon from "@mui/icons-material/CheckCircleOutlined";
import AccountBalanceWalletOutlinedIcon from "@mui/icons-material/AccountBalanceWalletOutlined";
import VerifiedUserOutlinedIcon from "@mui/icons-material/VerifiedUserOutlined";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import {
  formatInrAmount,
  formatNotificationFullDateTime,
  NotificationRecord,
} from "@/lib/notifications-client";

interface NotificationDetailsModalProps {
  open: boolean;
  notification: NotificationRecord | null;
  onClose: () => void;
  onMarkRead?: (id: string) => void;
}

export const NotificationDetailsModal: React.FC<NotificationDetailsModalProps> = ({
  open,
  notification,
  onClose,
  onMarkRead,
}) => {
  const router = useRouter();
  const [copied, setCopied] = useState(false);

  if (!notification) return null;

  const badgeLabel = notification.status_badge || notification.status || "Info";
  const isSuccess = /SUCCESS|CREDIT/i.test(badgeLabel);
  const isDanger = /FAILED|REJECTED/i.test(badgeLabel);
  const isSecurity = notification.category === "SECURITY";

  const handleCopyRef = async () => {
    if (!notification.reference) return;
    try {
      await navigator.clipboard.writeText(notification.reference);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {}
  };

  const handleNavigateTarget = () => {
    if (!notification.target_url) return;
    onClose();
    router.push(notification.target_url);
  };

  const CategoryIcon = isSecurity
    ? VerifiedUserOutlinedIcon
    : notification.category === "FINANCIAL"
    ? AccountBalanceWalletOutlinedIcon
    : InfoOutlinedIcon;

  const metaEntries = Object.entries(notification.metadata || {}).filter(
    ([, val]) => val !== null && val !== undefined && String(val).trim() !== ""
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      maxWidth="sm"
      fullWidth
      PaperProps={{
        sx: {
          borderRadius: "18px",
          bgcolor: "#FFFFFF",
          border: "1px solid #E8E2E5",
          boxShadow: "0 24px 48px -12px rgba(41, 35, 41, 0.18)",
          overflow: "hidden",
        },
      }}
    >
      <Box sx={{ height: 4, bgcolor: "#A20A3A" }} />
      <DialogTitle
        sx={{
          px: 3,
          pt: 2.25,
          pb: 1.75,
          bgcolor: "#FFFFFF",
          borderBottom: "1px solid #E8E2E5",
          display: "flex",
          alignItems: "flex-start",
          justifyContent: "space-between",
          gap: 1.5,
        }}
      >
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, minWidth: 0 }}>
          <Box
            sx={{
              width: 40,
              height: 40,
              borderRadius: "12px",
              bgcolor: "#FAF8F9",
              border: "1px solid #E8E2E5",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              color: "#A20A3A",
              flexShrink: 0,
            }}
          >
            <CategoryIcon sx={{ fontSize: 21 }} />
          </Box>
          <Box sx={{ minWidth: 0 }}>
            <Typography sx={{ fontSize: "16px", fontWeight: 800, color: "#292329", lineHeight: 1.3 }}>
              {notification.title}
            </Typography>
            <Stack direction="row" spacing={1} sx={{ mt: 0.6, alignItems: "center", flexWrap: "wrap", gap: 0.75 }}>
              <Chip
                label={notification.category}
                size="small"
                sx={{
                  height: 20,
                  fontSize: "10px",
                  fontWeight: 800,
                  bgcolor: "#FAF8F9",
                  color: "#625B60",
                  border: "1px solid #E8E2E5",
                }}
              />
              <Chip
                label={badgeLabel}
                size="small"
                sx={{
                  height: 20,
                  fontSize: "10px",
                  fontWeight: 800,
                  bgcolor: isSuccess ? "#ECFDF5" : isDanger ? "#FEF2F2" : isSecurity ? "#FFF5EB" : "#FAF8F9",
                  color: isSuccess ? "#047857" : isDanger ? "#B91C1C" : isSecurity ? "#9A4D00" : "#625B60",
                  border: isSuccess
                    ? "1px solid #A7F3D0"
                    : isDanger
                    ? "1px solid #FECACA"
                    : isSecurity
                    ? "1px solid #FF9933"
                    : "1px solid #E8E2E5",
                }}
              />
              <Chip
                label={notification.is_read ? "Read" : "Unread"}
                size="small"
                sx={{
                  height: 20,
                  fontSize: "10px",
                  fontWeight: 700,
                  bgcolor: notification.is_read ? "#FFFFFF" : "#FFF0F4",
                  color: notification.is_read ? "#625B60" : "#A20A3A",
                  border: notification.is_read ? "1px solid #E8E2E5" : "1px solid #F6C2D2",
                }}
              />
            </Stack>
          </Box>
        </Box>

        <IconButton size="small" onClick={onClose} aria-label="Close notification details" sx={{ color: "#625B60" }}>
          <CloseIcon sx={{ fontSize: 18 }} />
        </IconButton>
      </DialogTitle>

      <DialogContent sx={{ p: 3, bgcolor: "#FFFFFF" }}>
        <Typography sx={{ fontSize: "13.5px", color: "#292329", lineHeight: 1.6, mb: 2.25 }}>
          {notification.message}
        </Typography>

        <Box
          sx={{
            p: 2,
            borderRadius: "12px",
            bgcolor: "#FAF8F9",
            border: "1px solid #E8E2E5",
            display: "grid",
            gap: 1.25,
          }}
        >
          {notification.amount !== null && notification.amount !== undefined && (
            <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <Typography sx={{ fontSize: "12px", color: "#625B60", fontWeight: 600 }}>Amount</Typography>
              <Typography sx={{ fontSize: "15px", color: "#A20A3A", fontWeight: 800, fontVariantNumeric: "tabular-nums" }}>
                {formatInrAmount(notification.amount)}
              </Typography>
            </Box>
          )}

          {notification.reference && (
            <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 1 }}>
              <Typography sx={{ fontSize: "12px", color: "#625B60", fontWeight: 600 }}>Reference ID</Typography>
              <Box sx={{ display: "flex", alignItems: "center", gap: 0.75 }}>
                <Typography sx={{ fontSize: "12px", fontWeight: 700, color: "#292329", fontFamily: "monospace" }}>
                  {notification.reference}
                </Typography>
                <IconButton size="small" onClick={handleCopyRef} title="Copy reference" sx={{ color: "#A20A3A", p: 0.35 }}>
                  {copied ? <DoneIcon sx={{ fontSize: 14 }} /> : <ContentCopyIcon sx={{ fontSize: 14 }} />}
                </IconButton>
              </Box>
            </Box>
          )}

          <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 1 }}>
            <Typography sx={{ fontSize: "12px", color: "#625B60", fontWeight: 600 }}>Created At</Typography>
            <Typography sx={{ fontSize: "12px", color: "#292329", fontWeight: 600 }}>
              {formatNotificationFullDateTime(notification.created_at)}
            </Typography>
          </Box>

          {metaEntries.map(([k, v]) => (
            <Box key={k} sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 1 }}>
              <Typography sx={{ fontSize: "12px", color: "#625B60", fontWeight: 600, textTransform: "capitalize" }}>
                {k.replace(/_/g, " ")}
              </Typography>
              <Typography sx={{ fontSize: "12px", color: "#292329", fontWeight: 600, textAlign: "right" }}>
                {String(v)}
              </Typography>
            </Box>
          ))}
        </Box>

        <Divider sx={{ my: 2.25, borderColor: "#E8E2E5" }} />

        <Box sx={{ display: "flex", justifyContent: "flex-end", gap: 1.25, flexWrap: "wrap" }}>
          <Button
            variant="outlined"
            size="small"
            onClick={onClose}
            sx={{
              borderColor: "#E8E2E5",
              color: "#292329",
              bgcolor: "#FFFFFF",
              fontWeight: 700,
              textTransform: "none",
              borderRadius: "10px",
              px: 2,
              "&:hover": { borderColor: "#A20A3A", bgcolor: "#FAF8F9" },
            }}
          >
            Close
          </Button>

          {!notification.is_read && onMarkRead && (
            <Button
              variant="outlined"
              size="small"
              startIcon={<CheckCircleOutlinedIcon sx={{ fontSize: 16 }} />}
              onClick={() => onMarkRead(notification.id)}
              sx={{
                borderColor: "#A20A3A",
                color: "#A20A3A",
                bgcolor: "#FFFFFF",
                fontWeight: 700,
                textTransform: "none",
                borderRadius: "10px",
                px: 2,
                "&:hover": { bgcolor: "#FFF0F4", borderColor: "#A20A3A" },
              }}
            >
              Mark as Read
            </Button>
          )}

          {notification.target_url && notification.target_url !== "/retailer/notifications" && (
            <Button
              variant="contained"
              size="small"
              endIcon={<OpenInNewIcon sx={{ fontSize: 15 }} />}
              onClick={handleNavigateTarget}
              sx={{
                bgcolor: "#A20A3A",
                color: "#FFFFFF",
                fontWeight: 700,
                textTransform: "none",
                borderRadius: "10px",
                px: 2.25,
                boxShadow: "none",
                "&:hover": { bgcolor: "#86072F", boxShadow: "none" },
              }}
            >
              View Transaction
            </Button>
          )}
        </Box>
      </DialogContent>
    </Dialog>
  );
};

export default NotificationDetailsModal;
