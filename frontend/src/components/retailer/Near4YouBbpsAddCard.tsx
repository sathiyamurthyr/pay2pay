"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Divider,
  Grid,
  IconButton,
  InputAdornment,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import ArrowBackRoundedIcon from "@mui/icons-material/ArrowBackRounded";
import CreditCardRoundedIcon from "@mui/icons-material/CreditCardRounded";
import PhoneRoundedIcon from "@mui/icons-material/PhoneRounded";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import SearchRoundedIcon from "@mui/icons-material/SearchRounded";
import RestartAltRoundedIcon from "@mui/icons-material/RestartAltRounded";
import apiClient from "@/lib/api";
import { BbpsBillerDropdown, type BbpsBillerOption } from "@/components/retailer/BbpsBillerDropdown";
import { BankLogoBadge } from "@/components/retailer/BankBrandBadge";
import { AlertBanner, type AlertBannerSeverity } from "@/components/common/AlertBanner";
import {
  retailerCardsApi,
  type BbpsRegisterCardResponse,
} from "@/services/retailer-cards-api";

const formatCurrency = (val?: number | null) =>
  `₹ ${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export function Near4YouBbpsAddCard() {
  const [billers, setBillers] = useState<BbpsBillerOption[]>([]);
  const [loadingBillers, setLoadingBillers] = useState(false);
  const [selectedBiller, setSelectedBiller] = useState<BbpsBillerOption | null>(null);

  const [cardNumber, setCardNumber] = useState("");
  const [mobileNo, setMobileNo] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const [feedback, setFeedback] = useState<{
    type: AlertBannerSeverity;
    title?: string;
    text: string;
    reference?: string;
  } | null>(null);

  const [result, setResult] = useState<BbpsRegisterCardResponse | null>(null);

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
    setResult(null);
    setFeedback(null);
  };

  const handleFetchAndSave = async (e: React.FormEvent) => {
    e.preventDefault();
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
      const res = await retailerCardsApi.registerViaBbps({
        biller_id: selectedBiller.billerId,
        biller_name: selectedBiller.billerName,
        card_number: cardDigits,
        mobile_no: mobileNo,
      });
      setResult(res);
      setFeedback({
        type: "success",
        title: "Credit Card Successfully Registered",
        text:
          res.action === "UPDATED"
            ? `Existing card (${res.bbps_bill.masked_card_number}) updated with latest BBPS bill details.`
            : `Card (${res.bbps_bill.masked_card_number}) verified via BBPS and saved to your account.`,
        reference: res.bbps_bill.fetch_ref_id ? `BBPS Fetch Ref: ${res.bbps_bill.fetch_ref_id}` : undefined,
      });
    } catch (err: any) {
      const detail = String(err?.response?.data?.detail || "").trim();
      setFeedback({
        type: "error",
        title: "Unable to Verify & Register Card",
        text: detail
          ? `BBPS provider reported: ${detail}`
          : "BBPS bill fetch failed. No card was saved. Please verify your details and try again.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Box sx={{ maxWidth: 1120, mx: "auto", p: { xs: 1.5, md: 2 } }}>
      {/* Header */}
      <Box
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 1.5,
          mb: 1.75,
        }}
      >
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5 }}>
          <Button
            component={Link}
            href="/retailer/cards"
            size="small"
            startIcon={<ArrowBackRoundedIcon fontSize="small" />}
            sx={{
              textTransform: "none",
              fontWeight: 700,
              color: "#A20A3A",
              border: "1px solid rgba(162, 10, 58, 0.25)",
              borderRadius: 2,
              px: 1.5,
              "&:hover": { bgcolor: "#FDF2F5" },
            }}
          >
            Back to Cards
          </Button>
          <Box>
            <Typography variant="h6" fontWeight={700} sx={{ color: "#0F172A", lineHeight: 1.2 }}>
              Add New Credit Card
            </Typography>
            <Typography variant="caption" sx={{ color: "#64748B", display: "block", mt: 0.2 }}>
              Verify via BBPS and register your credit card in one step.
            </Typography>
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
            fontWeight: 600,
            borderRadius: 2,
            borderColor: "rgba(162, 10, 58, 0.35)",
            color: "#A20A3A",
            "&:hover": { bgcolor: "#FDF2F5", borderColor: "#A20A3A" },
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

      <Grid container spacing={2.5} alignItems="stretch">
        {/* Left: Simplified 3-Field Form */}
        <Grid size={{ xs: 12, md: 5 }}>
          <Paper
            variant="outlined"
            sx={{
              p: 2.5,
              borderRadius: 2.5,
              borderColor: "#E2E8F0",
              bgcolor: "#FFFFFF",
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
                }}
              >
                <CreditCardRoundedIcon fontSize="small" />
              </Box>
              <Box>
                <Typography variant="subtitle1" fontWeight={700} sx={{ color: "#0F172A", lineHeight: 1.2 }}>
                  Card &amp; Biller Details
                </Typography>
                <Typography variant="caption" sx={{ color: "#64748B" }}>
                  Enter bank biller, card number and registered mobile.
                </Typography>
              </Box>
            </Stack>

            <Box component="form" noValidate onSubmit={handleFetchAndSave}>
              <Stack spacing={1.75}>
                {/* 1. Bank Name / Credit Card Biller */}
                <Box>
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 0.75 }}>
                    <Typography variant="body2" fontWeight={600} sx={{ color: "#0F172A" }}>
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
                      setResult(null);
                    }}
                  />
                </Box>

                {/* 2. Credit Card Number */}
                <Box>
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 0.75 }}>
                    <Typography variant="body2" fontWeight={600} sx={{ color: "#0F172A" }}>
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
                      sx: { fontWeight: 700, letterSpacing: 1.25, fontFamily: "monospace" },
                    }}
                  />
                  <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mt: 0.5 }}>
                    <Stack direction="row" spacing={0.5} alignItems="center">
                      <InfoOutlinedIcon sx={{ fontSize: 14, color: "#64748B" }} />
                      <Typography variant="caption" sx={{ color: "#64748B" }}>
                        15–16 numeric digits only.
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
                  <Typography variant="body2" fontWeight={600} sx={{ color: "#0F172A", mb: 0.75 }}>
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
                      sx: { fontWeight: 600 },
                    }}
                  />
                </Box>

                <Button
                  type="submit"
                  fullWidth
                  variant="contained"
                  size="large"
                  disabled={submitting}
                  startIcon={!submitting ? <SearchRoundedIcon /> : undefined}
                  sx={{
                    mt: 0.5,
                    py: 1.15,
                    borderRadius: 2.5,
                    fontWeight: 700,
                    textTransform: "none",
                    bgcolor: "#A20A3A",
                    color: "#FFFFFF",
                    "&:hover": { bgcolor: "#880831" },
                  }}
                >
                  {submitting ? (
                    <Stack direction="row" spacing={1} alignItems="center">
                      <CircularProgress size={18} color="inherit" />
                      <span>Fetching &amp; Saving Card...</span>
                    </Stack>
                  ) : (
                    "Fetch & Save Card"
                  )}
                </Button>
              </Stack>
            </Box>
          </Paper>
        </Grid>

        {/* Right: Fetched Bill & Registered Card Details */}
        <Grid size={{ xs: 12, md: 7 }}>
          {!result ? (
            <Paper
              variant="outlined"
              sx={{
                p: 3,
                borderRadius: 2.5,
                borderColor: "#E2E8F0",
                borderStyle: "dashed",
                bgcolor: "#FAFAFA",
                height: "100%",
                minHeight: 340,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                textAlign: "center",
              }}
            >
              <Box
                sx={{
                  width: 56,
                  height: 56,
                  borderRadius: "50%",
                  bgcolor: "#FDF2F5",
                  color: "#A20A3A",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  mb: 1.5,
                }}
              >
                <CreditCardRoundedIcon sx={{ fontSize: 28 }} />
              </Box>
              <Typography variant="subtitle1" fontWeight={700} sx={{ color: "#0F172A", mb: 0.5 }}>
                BBPS Card Verification &amp; Bill Preview
              </Typography>
              <Typography variant="body2" sx={{ color: "#64748B", maxWidth: 380 }}>
                Select your Credit Card Biller, enter the card number and registered mobile number, then click{" "}
                <strong>Fetch &amp; Save Card</strong>. The card will be registered only after BBPS verification succeeds.
              </Typography>
            </Paper>
          ) : (
            <Card
              variant="outlined"
              data-testid="registered-card-summary"
              sx={{
                height: "100%",
                borderRadius: 2.5,
                borderColor: "#E2E8F0",
                bgcolor: "#FFFFFF",
              }}
            >
              <CardContent sx={{ p: 2.5 }}>
                <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
                  <Stack direction="row" spacing={1.25} alignItems="center">
                    <BankLogoBadge
                      bankName={result.bbps_bill.biller_name}
                      shortCode={result.card.bank_short_code || undefined}
                      size="md"
                    />
                    <Box>
                      <Typography variant="subtitle1" fontWeight={800} sx={{ color: "#0F172A", lineHeight: 1.2 }}>
                        {result.bbps_bill.biller_name}
                      </Typography>
                      <Typography variant="caption" sx={{ color: "#64748B" }}>
                        {result.bbps_bill.biller_id}
                      </Typography>
                    </Box>
                  </Stack>
                  <Chip
                    icon={<CheckCircleRoundedIcon sx={{ fontSize: 16 }} />}
                    label={result.action === "UPDATED" ? "Updated" : "Registered"}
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
                      {result.bbps_bill.masked_card_number}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Cardholder Name</Typography>
                    <Typography fontWeight={700}>{result.bbps_bill.customer_name || result.card.card_name}</Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Bill Number</Typography>
                    <Typography fontWeight={600}>{result.bbps_bill.bill_number || "-"}</Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Fetch Status</Typography>
                    <Typography fontWeight={700} sx={{ color: "#15803D" }}>
                      {result.bbps_bill.bbps_status || "FETCHED"}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Bill Date</Typography>
                    <Typography fontWeight={600}>{result.bbps_bill.bill_date || "-"}</Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Due Date</Typography>
                    <Typography fontWeight={700} sx={{ color: "#B91C1C" }}>
                      {result.bbps_bill.due_date || "-"}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Outstanding Amount</Typography>
                    <Typography variant="subtitle1" fontWeight={800} sx={{ color: "#A20A3A" }}>
                      {formatCurrency(result.bbps_bill.outstanding_amount)}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6 }}>
                    <Typography variant="caption" color="text.secondary">Minimum Due Amount</Typography>
                    <Typography variant="subtitle1" fontWeight={700}>
                      {formatCurrency(result.bbps_bill.min_amount_due)}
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
                      borderRadius: 2,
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
                      borderRadius: 2,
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
