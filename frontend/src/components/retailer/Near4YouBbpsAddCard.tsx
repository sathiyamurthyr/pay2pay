"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  CircularProgress,
  Divider,
  FormControlLabel,
  Grid,
  IconButton,
  InputAdornment,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import ArrowBackRoundedIcon from "@mui/icons-material/ArrowBackRounded";
import ArrowForwardRoundedIcon from "@mui/icons-material/ArrowForwardRounded";
import CreditCardRoundedIcon from "@mui/icons-material/CreditCardRounded";
import PhoneRoundedIcon from "@mui/icons-material/PhoneRounded";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import ReceiptLongRoundedIcon from "@mui/icons-material/ReceiptLongRounded";
import VerifiedUserRoundedIcon from "@mui/icons-material/VerifiedUserRounded";
import SearchRoundedIcon from "@mui/icons-material/SearchRounded";
import RestartAltRoundedIcon from "@mui/icons-material/RestartAltRounded";
import apiClient from "@/lib/api";
import { BbpsBillerDropdown, type BbpsBillerOption } from "@/components/retailer/BbpsBillerDropdown";
import { BankLogoBadge } from "@/components/retailer/BankBrandBadge";
import { AlertBanner, type AlertBannerSeverity } from "@/components/common/AlertBanner";

const formatCurrency = (val?: number | null) =>
  `₹ ${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

interface FetchedBillPreview {
  order_id: string;
  fetch_ref_id?: string;
  biller_id: string;
  biller_name: string;
  masked_card_number: string;
  customer_name?: string | null;
  bill_number?: string | null;
  bill_date?: string | null;
  due_date?: string | null;
  outstanding_amount: number;
  min_amount_due: number;
  bill_amount: number;
  bbps_status: string;
  status_message?: string;
  saved_action?: "CREATED" | "UPDATED" | null;
}

export function Near4YouBbpsAddCard() {
  const [billers, setBillers] = useState<BbpsBillerOption[]>([]);
  const [loadingBillers, setLoadingBillers] = useState(false);
  const [selectedBiller, setSelectedBiller] = useState<BbpsBillerOption | null>(null);

  const [cardNumber, setCardNumber] = useState("");
  const [mobileNo, setMobileNo] = useState("");
  const [saveCard, setSaveCard] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const [feedback, setFeedback] = useState<{
    type: AlertBannerSeverity;
    title?: string;
    text: string;
    reference?: string;
  } | null>(null);

  const [preview, setPreview] = useState<FetchedBillPreview | null>(null);

  const cardDigits = cardNumber.replace(/\D/g, "").slice(0, 16);
  const formattedCardNumber = cardDigits.replace(/(\d{4})(?=\d)/g, "$1 ");
  const isCardValid = /^\d{15,16}$/.test(cardDigits);
  const isMobileValid = /^\d{10}$/.test(mobileNo);
  const maskedPreview =
    cardDigits.length >= 6
      ? `${cardDigits[0]}${"X".repeat(cardDigits.length - 5)}${cardDigits.slice(-4)}`
      : "";

  const loadBillers = useCallback(async (refresh = false) => {
    try {
      setLoadingBillers(true);
      const res = await apiClient.get("/api/v1/bbps/cc/billers", {
        params: refresh ? { refresh: true } : undefined,
      });
      const list = res.data?.billers || [];
      setBillers(list);
      if (list.length > 0) {
        setSelectedBiller((prev) => prev || list[0]);
      }
    } catch (err: any) {
      setFeedback({
        type: "error",
        title: "Unable to Load Billers",
        text: err?.response?.data?.detail || "Could not load Credit Card billers from BBPS.",
      });
    } finally {
      setLoadingBillers(false);
    }
  }, []);

  useEffect(() => {
    loadBillers(false);
  }, [loadBillers]);

  const handleReset = () => {
    setCardNumber("");
    setMobileNo("");
    setSaveCard(true);
    setPreview(null);
    setFeedback(null);
  };

  const handleFetchAndSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setFeedback(null);

    if (!selectedBiller) {
      setFeedback({
        type: "error",
        title: "Validation Error",
        text: "Please select a Credit Card Biller / Bank.",
      });
      return;
    }
    if (!isCardValid) {
      setFeedback({
        type: "error",
        title: "Invalid Card Number",
        text: "Please enter a valid 15 or 16-digit numeric credit card number.",
      });
      return;
    }
    if (!isMobileValid) {
      setFeedback({
        type: "error",
        title: "Invalid Mobile Number",
        text: "Please enter a valid 10-digit registered mobile number.",
      });
      return;
    }

    try {
      setSubmitting(true);
      const res = await apiClient.post("/api/v1/bbps/cc/fetch-bill", {
        biller_id: selectedBiller.billerId,
        biller_name: selectedBiller.billerName,
        card_number: cardDigits,
        mobile_no: mobileNo,
        save_card: saveCard,
      });
      const bill = res.data?.bill;
      const savedCard = res.data?.saved_card;
      const savedAction: "CREATED" | "UPDATED" | null = savedCard?.action || null;

      setPreview({
        ...bill,
        saved_action: savedAction,
      });

      if (!saveCard) {
        setFeedback({
          type: "info",
          title: "Bill Verified",
          text: "Bill fetched successfully. Card was not saved to Card Management.",
          reference: bill?.fetch_ref_id ? `BBPS Fetch Ref: ${bill.fetch_ref_id}` : undefined,
        });
      } else if (savedAction === "UPDATED") {
        setFeedback({
          type: "success",
          title: "Card Updated",
          text: "Card already registered. Existing card details have been updated.",
          reference: bill?.fetch_ref_id ? `BBPS Fetch Ref: ${bill.fetch_ref_id}` : undefined,
        });
      } else {
        setFeedback({
          type: "success",
          title: "Card Registered",
          text: "Credit card verified and saved successfully.",
          reference: bill?.fetch_ref_id ? `BBPS Fetch Ref: ${bill.fetch_ref_id}` : undefined,
        });
      }
    } catch (err: any) {
      const detail = String(err?.response?.data?.detail || "").trim();
      setFeedback({
        type: "error",
        title: "Verification Failed",
        text: detail
          ? `Unable to verify your credit card. Please check the details and try again. (${detail})`
          : "Unable to verify your credit card. Please check the details and try again.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Box sx={{ maxWidth: 1160, mx: "auto", p: { xs: 1.5, sm: 2, md: 2.5 }, overflowX: "hidden" }}>
      {/* Header */}
      <Box
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 1.5,
          mb: 2,
        }}
      >
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap" }}>
          <Button
            component={Link}
            href="/retailer/cards"
            size="small"
            startIcon={<ArrowBackRoundedIcon fontSize="small" />}
            sx={{
              textTransform: "none",
              fontWeight: 700,
              color: "#A20A3A",
              bgcolor: "#FFFFFF",
              border: "1px solid rgba(162, 10, 58, 0.22)",
              borderRadius: 999,
              px: 1.75,
              py: 0.6,
              "&:hover": { bgcolor: "#FDF2F5", borderColor: "#A20A3A" },
            }}
          >
            Back to Cards
          </Button>
          <Box sx={{ display: "flex", alignItems: "center", gap: 1.25 }}>
            <Box
              sx={{
                width: 38,
                height: 38,
                borderRadius: 2,
                bgcolor: "#A20A3A",
                color: "#FFFFFF",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                flexShrink: 0,
              }}
            >
              <CreditCardRoundedIcon fontSize="small" />
            </Box>
            <Box>
              <Typography variant="h6" fontWeight={800} sx={{ color: "#0F172A", lineHeight: 1.2 }}>
                Add New Credit Card
              </Typography>
              <Typography variant="caption" sx={{ color: "#64748B", display: "block" }}>
                Verify via BBPS and register your credit card in one step.
              </Typography>
            </Box>
          </Box>
        </Box>

        <Button
          variant="outlined"
          size="small"
          startIcon={<RestartAltRoundedIcon fontSize="small" />}
          onClick={handleReset}
          sx={{
            ml: "auto",
            textTransform: "none",
            fontWeight: 700,
            borderRadius: 999,
            px: 1.75,
            py: 0.6,
            bgcolor: "#FFFFFF",
            borderColor: "#E2E8F0",
            color: "#334155",
            "&:hover": { bgcolor: "#FDF2F5", borderColor: "#A20A3A", color: "#A20A3A" },
          }}
        >
          Reset
        </Button>
      </Box>

      {feedback && (
        <Box sx={{ mb: 2 }}>
          <AlertBanner
            severity={feedback.type}
            title={feedback.title}
            message={feedback.text}
            reference={feedback.reference}
            onClose={() => setFeedback(null)}
          />
        </Box>
      )}

      <Grid container spacing={{ xs: 2, sm: 2, md: 2.5 }} alignItems="stretch">
        {/* Left – Card & Biller Details */}
        <Grid size={{ xs: 12, md: 5 }}>
          <Paper
            elevation={0}
            sx={{
              p: { xs: 2, sm: 2.5 },
              borderRadius: 3.5,
              border: "1px solid #E2E8F0",
              bgcolor: "#FFFFFF",
              boxShadow: "0 4px 20px rgba(15, 23, 42, 0.04)",
              height: "100%",
            }}
          >
            <Stack direction="row" spacing={1.25} alignItems="center" sx={{ mb: 2 }}>
              <Box
                sx={{
                  width: 38,
                  height: 38,
                  borderRadius: "50%",
                  bgcolor: "#FDF2F5",
                  border: "1px solid rgba(162, 10, 58, 0.2)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  color: "#A20A3A",
                  flexShrink: 0,
                }}
              >
                <CreditCardRoundedIcon fontSize="small" />
              </Box>
              <Box>
                <Typography variant="subtitle1" fontWeight={800} sx={{ color: "#0F172A", lineHeight: 1.2 }}>
                  Card &amp; Biller Details
                </Typography>
                <Typography variant="caption" sx={{ color: "#64748B" }}>
                  Enter bank biller, card number and registered mobile.
                </Typography>
              </Box>
            </Stack>

            <Box component="form" noValidate onSubmit={handleFetchAndSave}>
              <Stack spacing={1.6}>
                {/* 1. Bank Name / Credit Card Biller */}
                <Box>
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 0.6 }}>
                    <Typography variant="body2" fontWeight={700} sx={{ color: "#0F172A" }}>
                      Bank Name / Credit Card Biller <Box component="span" sx={{ color: "#DC2626" }}>*</Box>
                    </Typography>
                    <IconButton
                      size="small"
                      onClick={() => loadBillers(true)}
                      disabled={loadingBillers}
                      title="Refresh Billers"
                      sx={{ p: 0.25, color: "#64748B" }}
                    >
                      <RefreshRoundedIcon sx={{ fontSize: 16 }} />
                    </IconButton>
                  </Stack>
                  <BbpsBillerDropdown
                    billers={billers}
                    loading={loadingBillers}
                    value={selectedBiller}
                    onChange={(val) => {
                      setSelectedBiller(val);
                      setPreview(null);
                    }}
                  />
                </Box>

                {/* 2. Credit Card Number */}
                <Box>
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 0.6 }}>
                    <Typography variant="body2" fontWeight={700} sx={{ color: "#0F172A" }}>
                      Credit Card Number <Box component="span" sx={{ color: "#DC2626" }}>*</Box>
                    </Typography>
                    <Typography
                      variant="caption"
                      data-testid="add-card-digit-count"
                      sx={{
                        fontWeight: 700,
                        fontFamily: "monospace",
                        px: 0.9,
                        py: 0.2,
                        borderRadius: 1,
                        bgcolor: isCardValid ? "#DCFCE7" : "#F1F5F9",
                        color: isCardValid ? "#166534" : "#475569",
                      }}
                    >
                      {cardDigits.length} / 16 digits
                    </Typography>
                  </Stack>
                  <TextField
                    fullWidth
                    required
                    size="small"
                    placeholder="Enter credit card number"
                    aria-label="Credit Card Number"
                    value={formattedCardNumber}
                    onChange={(e) => setCardNumber(e.target.value.replace(/\D/g, "").slice(0, 16))}
                    onPaste={(e) => {
                      e.preventDefault();
                      const digits = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 16);
                      setCardNumber(digits);
                    }}
                    error={cardDigits.length > 0 && !isCardValid}
                    slotProps={{
                      htmlInput: {
                        maxLength: 19,
                        inputMode: "numeric",
                        "data-testid": "add-card-number-input",
                      },
                    }}
                    InputProps={{
                      startAdornment: (
                        <InputAdornment position="start">
                          <CreditCardRoundedIcon sx={{ fontSize: 18, color: "#A20A3A" }} />
                        </InputAdornment>
                      ),
                      sx: { fontWeight: 700, letterSpacing: 1.25, fontFamily: "monospace", borderRadius: 2 },
                    }}
                  />
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mt: 0.5 }}>
                    <Stack direction="row" spacing={0.5} alignItems="center">
                      <InfoOutlinedIcon sx={{ fontSize: 14, color: "#64748B" }} />
                      <Typography variant="caption" sx={{ color: "#64748B" }}>
                        Enter 15–16 numeric digits (auto-split by 4).
                      </Typography>
                    </Stack>
                    {maskedPreview && (
                      <Typography
                        variant="caption"
                        data-testid="add-card-masked-preview"
                        sx={{ fontFamily: "monospace", fontWeight: 700, color: "#A20A3A" }}
                      >
                        {maskedPreview}
                      </Typography>
                    )}
                  </Stack>
                </Box>

                {/* 3. Registered Mobile Number */}
                <Box>
                  <Typography variant="body2" fontWeight={700} sx={{ color: "#0F172A", mb: 0.6 }}>
                    Registered Mobile Number <Box component="span" sx={{ color: "#DC2626" }}>*</Box>
                  </Typography>
                  <TextField
                    fullWidth
                    required
                    size="small"
                    placeholder="98765 43210"
                    value={mobileNo}
                    onChange={(e) => setMobileNo(e.target.value.replace(/\D/g, "").slice(0, 10))}
                    onPaste={(e) => {
                      e.preventDefault();
                      const digits = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 10);
                      setMobileNo(digits);
                    }}
                    error={mobileNo.length > 0 && !isMobileValid}
                    helperText={
                      mobileNo.length > 0 && !isMobileValid ? "Enter a valid 10-digit mobile number" : undefined
                    }
                    slotProps={{
                      htmlInput: {
                        maxLength: 10,
                        inputMode: "numeric",
                        "data-testid": "add-card-mobile-input",
                      },
                    }}
                    InputProps={{
                      startAdornment: (
                        <InputAdornment position="start">
                          <PhoneRoundedIcon sx={{ fontSize: 18, color: "#A20A3A" }} />
                        </InputAdornment>
                      ),
                      sx: { fontWeight: 600, borderRadius: 2 },
                    }}
                  />
                </Box>

                {/* 4. Save Card Information Checkbox */}
                <Box
                  sx={{
                    px: 1.5,
                    py: 1.1,
                    borderRadius: 2.5,
                    bgcolor: "#FDF2F5",
                    border: "1px solid rgba(162, 10, 58, 0.14)",
                  }}
                >
                  <FormControlLabel
                    control={
                      <Checkbox
                        checked={saveCard}
                        onChange={(e) => setSaveCard(e.target.checked)}
                        size="small"
                        inputProps={{ "aria-label": "Save this card in Card Management" }}
                        data-testid="add-card-save-checkbox"
                        sx={{
                          color: "#A20A3A",
                          "&.Mui-checked": { color: "#A20A3A" },
                          py: 0.25,
                        }}
                      />
                    }
                    label={
                      <Box>
                        <Typography variant="body2" fontWeight={700} sx={{ color: "#0F172A", lineHeight: 1.25 }}>
                          Save this card in Card Management
                        </Typography>
                        <Typography variant="caption" sx={{ color: "#64748B", display: "block" }}>
                          Save card details for faster future bill payments.
                        </Typography>
                      </Box>
                    }
                    sx={{ alignItems: "flex-start", mx: 0, width: "100%" }}
                  />
                </Box>

                {/* 5. Primary Fetch & Save Button */}
                <Button
                  type="submit"
                  fullWidth
                  variant="contained"
                  size="large"
                  disabled={submitting}
                  startIcon={!submitting ? <SearchRoundedIcon /> : undefined}
                  sx={{
                    mt: 0.25,
                    py: 1.2,
                    borderRadius: 999,
                    fontWeight: 700,
                    fontSize: "0.95rem",
                    textTransform: "none",
                    bgcolor: "#A20A3A",
                    color: "#FFFFFF",
                    border: "2px solid transparent",
                    boxShadow: "0 4px 12px rgba(162, 10, 58, 0.24)",
                    "&:hover": {
                      bgcolor: "#880831",
                      borderColor: "#F5B52E",
                      boxShadow: "0 6px 16px rgba(162, 10, 58, 0.32)",
                    },
                  }}
                >
                  {submitting ? (
                    <Stack direction="row" spacing={1} alignItems="center">
                      <CircularProgress size={18} color="inherit" />
                      <span>Verifying with BBPS...</span>
                    </Stack>
                  ) : (
                    "Fetch & Save Card"
                  )}
                </Button>
              </Stack>
            </Box>
          </Paper>
        </Grid>

        {/* Right – BBPS Verification & Bill Preview */}
        <Grid size={{ xs: 12, md: 7 }}>
          {!preview ? (
            <Paper
              elevation={0}
              sx={{
                p: { xs: 2.5, md: 3.5 },
                borderRadius: 3.5,
                border: "1px solid #E2E8F0",
                background: "linear-gradient(180deg, #FDF2F5 0%, #FAF8F9 45%, #FFFFFF 100%)",
                boxShadow: "0 4px 20px rgba(15, 23, 42, 0.04)",
                height: "100%",
                minHeight: 360,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                textAlign: "center",
              }}
            >
              {/* Stylized Card + Verified Shield Emblem */}
              <Box sx={{ position: "relative", width: 108, height: 76, mb: 2 }}>
                <Box
                  sx={{
                    position: "absolute",
                    top: 0,
                    left: 8,
                    width: 84,
                    height: 54,
                    borderRadius: 2.5,
                    background: "linear-gradient(135deg, #F8BBD0 0%, #F48FB1 100%)",
                    transform: "rotate(-6deg)",
                    opacity: 0.7,
                  }}
                />
                <Box
                  sx={{
                    position: "absolute",
                    top: 10,
                    left: 14,
                    width: 86,
                    height: 56,
                    borderRadius: 2.5,
                    background: "linear-gradient(135deg, #C2185B 0%, #A20A3A 100%)",
                    boxShadow: "0 8px 18px rgba(162, 10, 58, 0.25)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "flex-start",
                    pl: 1.5,
                  }}
                >
                  <Box
                    sx={{
                      width: 18,
                      height: 13,
                      borderRadius: 0.75,
                      bgcolor: "#F5B52E",
                    }}
                  />
                </Box>
                <Box
                  sx={{
                    position: "absolute",
                    bottom: 0,
                    right: 2,
                    width: 28,
                    height: 28,
                    borderRadius: "50%",
                    bgcolor: "#FFFFFF",
                    boxShadow: "0 2px 8px rgba(15, 23, 42, 0.12)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    color: "#F97316",
                  }}
                >
                  <VerifiedUserRoundedIcon sx={{ fontSize: 18 }} />
                </Box>
              </Box>

              <Typography variant="h6" fontWeight={800} sx={{ color: "#0F172A", mb: 0.75 }}>
                BBPS Card Verification &amp; Bill Preview
              </Typography>
              <Typography variant="body2" sx={{ color: "#475569", maxWidth: 420, mb: 3 }}>
                Validate your credit card with BBPS, fetch the latest bill details and save the card for future payments.
              </Typography>

              {/* 3-Step Visual Flow */}
              <Stack
                direction={{ xs: "column", sm: "row" }}
                spacing={1.5}
                alignItems="center"
                justifyContent="center"
                sx={{ mb: 3, width: "100%", maxWidth: 460 }}
              >
                {[
                  {
                    title: "Verify Card",
                    sub: "Validate with BBPS",
                    bg: "#FCE7F3",
                    color: "#A20A3A",
                    Icon: CreditCardRoundedIcon,
                  },
                  {
                    title: "Fetch Bill",
                    sub: "Get latest bill details",
                    bg: "#FDF2F5",
                    color: "#A20A3A",
                    Icon: ReceiptLongRoundedIcon,
                  },
                  {
                    title: "Save Card",
                    sub: "Store & manage easily",
                    bg: "#DCFCE7",
                    color: "#16A34A",
                    Icon: CheckCircleRoundedIcon,
                  },
                ].map((step, idx) => {
                  const Icon = step.Icon;
                  return (
                    <React.Fragment key={step.title}>
                      <Box sx={{ display: "flex", flexDirection: "column", alignItems: "center", minWidth: 110 }}>
                        <Box
                          sx={{
                            width: 40,
                            height: 40,
                            borderRadius: 2,
                            bgcolor: step.bg,
                            color: step.color,
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "center",
                            mb: 0.75,
                          }}
                        >
                          <Icon fontSize="small" />
                        </Box>
                        <Typography variant="caption" fontWeight={800} sx={{ color: "#0F172A" }}>
                          {step.title}
                        </Typography>
                        <Typography variant="caption" sx={{ color: "#64748B", fontSize: "0.7rem" }}>
                          {step.sub}
                        </Typography>
                      </Box>
                      {idx < 2 && (
                        <ArrowForwardRoundedIcon
                          sx={{
                            fontSize: 18,
                            color: "#94A3B8",
                            display: { xs: "none", sm: "block" },
                          }}
                        />
                      )}
                    </React.Fragment>
                  );
                })}
              </Stack>

              <Box
                sx={{
                  px: 2,
                  py: 1,
                  borderRadius: 999,
                  bgcolor: "#FDF2F5",
                  border: "1px solid rgba(162, 10, 58, 0.15)",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 0.75,
                }}
              >
                <InfoOutlinedIcon sx={{ fontSize: 16, color: "#A20A3A" }} />
                <Typography variant="caption" fontWeight={600} sx={{ color: "#475569" }}>
                  The card will be registered only after successful BBPS verification.
                </Typography>
              </Box>
            </Paper>
          ) : (
            <Card
              variant="outlined"
              data-testid="registered-card-summary"
              sx={{
                height: "100%",
                borderRadius: 3.5,
                borderColor: "#E2E8F0",
                bgcolor: "#FFFFFF",
                boxShadow: "0 4px 20px rgba(15, 23, 42, 0.04)",
              }}
            >
              <CardContent sx={{ p: { xs: 2, sm: 2.5 } }}>
                <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
                  <Stack direction="row" spacing={1.25} alignItems="center">
                    <BankLogoBadge bankName={preview.biller_name} size="md" />
                    <Box>
                      <Typography variant="subtitle1" fontWeight={800} sx={{ color: "#0F172A", lineHeight: 1.2 }}>
                        {preview.biller_name}
                      </Typography>
                      <Typography variant="caption" sx={{ color: "#64748B" }}>
                        {preview.biller_id}
                      </Typography>
                    </Box>
                  </Stack>
                  <Chip
                    icon={<CheckCircleRoundedIcon sx={{ fontSize: 16 }} />}
                    label={
                      preview.saved_action === "UPDATED"
                        ? "Updated"
                        : preview.saved_action === "CREATED"
                          ? "Registered"
                          : "Verified"
                    }
                    color="success"
                    size="small"
                    sx={{ fontWeight: 700 }}
                  />
                </Stack>

                <Divider sx={{ mb: 2 }} />

                <Grid container spacing={1.5}>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Masked Card Number</Typography>
                    <Typography fontWeight={700} sx={{ fontFamily: "monospace" }}>
                      {preview.masked_card_number}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Cardholder Name</Typography>
                    <Typography fontWeight={700}>{preview.customer_name || "-"}</Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Bill Number</Typography>
                    <Typography fontWeight={600}>{preview.bill_number || "-"}</Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">BBPS Verification Status</Typography>
                    <Typography fontWeight={700} sx={{ color: "#15803D" }}>
                      {preview.bbps_status || "FETCHED"}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Bill Date</Typography>
                    <Typography fontWeight={600}>{preview.bill_date || "-"}</Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Due Date</Typography>
                    <Typography fontWeight={700} sx={{ color: "#B91C1C" }}>
                      {preview.due_date || "-"}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Outstanding Amount</Typography>
                    <Typography variant="subtitle1" fontWeight={800} sx={{ color: "#A20A3A" }}>
                      {formatCurrency(preview.outstanding_amount)}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Minimum Amount Due</Typography>
                    <Typography variant="subtitle1" fontWeight={700}>
                      {formatCurrency(preview.min_amount_due)}
                    </Typography>
                  </Grid>
                </Grid>

                <Stack direction="row" flexWrap="wrap" spacing={1.25} sx={{ mt: 2.5 }}>
                  <Button
                    component={Link}
                    href="/retailer/cc-bill-pay"
                    variant="contained"
                    sx={{
                      textTransform: "none",
                      fontWeight: 700,
                      borderRadius: 999,
                      px: 2.5,
                      bgcolor: "#A20A3A",
                      "&:hover": { bgcolor: "#880831" },
                    }}
                  >
                    Pay Bill Now
                  </Button>
                  <Button
                    component={Link}
                    href="/retailer/cards"
                    variant="outlined"
                    sx={{
                      textTransform: "none",
                      fontWeight: 700,
                      borderRadius: 999,
                      px: 2.25,
                      borderColor: "#CBD5E1",
                      color: "#0F172A",
                    }}
                  >
                    View Saved Cards
                  </Button>
                  <Button
                    variant="text"
                    onClick={handleReset}
                    sx={{ textTransform: "none", fontWeight: 700, color: "#A20A3A" }}
                  >
                    Register Another Card
                  </Button>
                </Stack>
              </CardContent>
            </Card>
          )}
        </Grid>
      </Grid>
    </Box>
  );
}
