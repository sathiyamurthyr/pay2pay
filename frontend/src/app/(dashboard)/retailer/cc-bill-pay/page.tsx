"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Alert,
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
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import ArrowBackRoundedIcon from "@mui/icons-material/ArrowBackRounded";
import AddRoundedIcon from "@mui/icons-material/AddRounded";
import CreditCardRoundedIcon from "@mui/icons-material/CreditCardRounded";
import PhoneRoundedIcon from "@mui/icons-material/PhoneRounded";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import PrintRoundedIcon from "@mui/icons-material/PrintRounded";
import ShareRoundedIcon from "@mui/icons-material/ShareRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import PendingActionsRoundedIcon from "@mui/icons-material/PendingActionsRounded";
import ErrorOutlineRoundedIcon from "@mui/icons-material/ErrorOutlineRounded";
import AccountBalanceRoundedIcon from "@mui/icons-material/AccountBalanceRounded";
import ReceiptLongRoundedIcon from "@mui/icons-material/ReceiptLongRounded";
import SearchRoundedIcon from "@mui/icons-material/SearchRounded";
import apiClient from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { BbpsBillerDropdown } from "@/components/retailer/BbpsBillerDropdown";
import { AlertBanner, type AlertBannerSeverity } from "@/components/common/AlertBanner";

const NEAR4YOU_COMPANY_ID = "c1111111-1111-1111-1111-111111111111";

const VISUAL_STEPS = [
  { num: 1, label: "Fetch Bill" },
  { num: 2, label: "Confirm & Pay" },
  { num: 3, label: "Receipt" },
];

const formatCurrency = (val?: number | null) =>
  `₹ ${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

const formatSpacedCardMask = (masked?: string | null) => {
  const val = String(masked || "").trim();
  if (!val) return "XXXX XXXX XXXX XXXX";
  const compact = val.replace(/\s+/g, "");
  if (/^\d{4}$/.test(compact)) {
    return `XXXX XXXX XXXX ${compact}`;
  }
  if (/^X{12}\d{4}$/i.test(compact)) {
    return `XXXX XXXX XXXX ${compact.slice(-4)}`;
  }
  return val;
};

export default function Near4YouCcBillPayPage() {
  const router = useRouter();
  const { user } = useAuth();
  const branding = useCompanyBranding();

  const isNear4You = useMemo(() => {
    const companyRefId = Number((user as any)?.company_ref_id || (branding as any)?.company_ref_id || 0);
    const companyId = String((user as any)?.company_id || (branding as any)?.company_id || "").toLowerCase();
    const companyName = String(
      (branding as any)?.display_name || (branding as any)?.company_name || (user as any)?.company_name || ""
    ).toLowerCase();
    const domain = String((branding as any)?.domain_name || "").toLowerCase();
    return (
      companyRefId === 1 ||
      companyId === NEAR4YOU_COMPANY_ID ||
      companyName.includes("near4you") ||
      companyName.includes("sathus") ||
      domain.includes("near4you")
    );
  }, [user, branding]);

  const [feedback, setFeedback] = useState<{
    type: AlertBannerSeverity;
    title?: string;
    text: string;
    reference?: string;
  } | null>(null);
  const [reversalAlert, setReversalAlert] = useState<{
    title: string;
    text: string;
    reference?: string;
  } | null>(null);

  // Billers
  const [billers, setBillers] = useState<any[]>([]);
  const [loadingBillers, setLoadingBillers] = useState(false);
  const [selectedBiller, setSelectedBiller] = useState<any | null>(null);

  // Customer Details
  const [cardFirstDigit, setCardFirstDigit] = useState("");
  const [cardLast4, setCardLast4] = useState("");
  const [mobileNo, setMobileNo] = useState("");
  const [fetchingBill, setFetchingBill] = useState(false);

  // Fetched Bill & Confirmation
  const [fetchedBill, setFetchedBill] = useState<any | null>(null);
  const [payAmount, setPayAmount] = useState("");
  const [customerPan, setCustomerPan] = useState("");
  const [paying, setPaying] = useState(false);

  // Final Transaction
  const [finalTxn, setFinalTxn] = useState<any | null>(null);
  const [checkingStatus, setCheckingStatus] = useState(false);

  // History
  const [history, setHistory] = useState<any[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const activeVisualStep = finalTxn ? 2 : fetchedBill ? 1 : 0;

  const isFirstDigitValid = /^\d$/.test(cardFirstDigit);
  const isLast4Valid = /^\d{4}$/.test(cardLast4);
  const isCardValid = isFirstDigitValid && isLast4Valid;
  const isMobileValid = /^\d{10}$/.test(mobileNo);
  const combinedMaskedCard = `${isFirstDigitValid ? cardFirstDigit : "X"}${"X".repeat(11)}${
    cardLast4 ? cardLast4.padEnd(4, "X") : "XXXX"
  }`;

  const loadBillers = useCallback(
    async (refresh = false) => {
      if (!isNear4You) return;
      try {
        setLoadingBillers(true);
        const res = await apiClient.get("/api/v1/bbps/cc/billers", {
          params: refresh ? { refresh: true } : undefined,
        });
        const list = res.data?.billers || [];
        setBillers(list);
        if (list.length > 0) {
          setSelectedBiller((prev: any) => prev || list[0]);
        }
      } catch (err: any) {
        setFeedback({
          type: "error",
          text: err?.response?.data?.detail || "Unable to load Credit Card billers.",
        });
      } finally {
        setLoadingBillers(false);
      }
    },
    [isNear4You]
  );

  const loadHistory = useCallback(async () => {
    if (!isNear4You) return;
    try {
      setLoadingHistory(true);
      const res = await apiClient.get("/api/v1/bbps/cc/transactions");
      setHistory(res.data?.items || []);
    } catch {
      // silent
    } finally {
      setLoadingHistory(false);
    }
  }, [isNear4You]);

  useEffect(() => {
    loadBillers(false);
    loadHistory();
  }, [loadBillers, loadHistory]);

  const handleFetchBill = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);
    setReversalAlert(null);

    if (!selectedBiller) {
      setFeedback({
        type: "error",
        title: "Validation Error",
        text: "Please select a credit card biller before fetching the bill.",
      });
      return;
    }
    if (!isFirstDigitValid || !isLast4Valid) {
      setFeedback({
        type: "error",
        title: "Invalid Card Number",
        text: "Enter the 1st digit (1 numeric digit) and last 4 digits (4 numeric digits) of the credit card.",
      });
      return;
    }
    if (!isMobileValid) {
      setFeedback({
        type: "error",
        title: "Invalid Mobile Number",
        text: "Enter a valid 10-digit registered mobile number.",
      });
      return;
    }

    try {
      setFetchingBill(true);
      const res = await apiClient.post("/api/v1/bbps/cc/fetch-bill", {
        biller_id: selectedBiller.billerId,
        biller_name: selectedBiller.billerName,
        card_first_digit: cardFirstDigit,
        card_last4: cardLast4,
        mobile_no: mobileNo,
      });
      const bill = res.data?.bill;
      setFetchedBill(bill);
      setFinalTxn(null);
      setPayAmount(String(bill.bill_amount));
      if (Number(bill.balance_after_debit) < 0) {
        setFeedback({
          type: "error",
          title: "Insufficient Wallet Balance",
          text: `Your wallet balance (${formatCurrency(bill.wallet_balance)}) is lower than the total debit (${formatCurrency(bill.total_debit)}). Please top up your wallet before paying.`,
          reference: bill.order_id ? `Order: ${bill.order_id}` : undefined,
        });
      }
    } catch (err: any) {
      const providerDetail = String(err?.response?.data?.detail || "").trim();
      setFeedback({
        type: "error",
        title: "Unable to Fetch Credit Card Bill",
        text: providerDetail
          ? `BBPS provider reported: ${providerDetail}`
          : "Unable to fetch credit card bill from BBPS. Please verify the card details and try again.",
      });
    } finally {
      setFetchingBill(false);
    }
  };

  const applyTransactionAlerts = (txn: any) => {
    if (!txn) return;
    const status = String(txn.bbps_status || "").toUpperCase();
    const refText = [
      txn.order_id ? `Order: ${txn.order_id}` : null,
      txn.bbps_operator_id || txn.bbps_txn_id ? `BBPS Ref: ${txn.bbps_operator_id || txn.bbps_txn_id}` : null,
    ]
      .filter(Boolean)
      .join(" | ");

    if (status === "SUCCESS") {
      setFeedback({
        type: "success",
        title: "Payment Successful",
        text: `Credit card bill payment of ${formatCurrency(txn.bill_amount)} for ${txn.biller_name} has been confirmed by BBPS.`,
        reference: refText || undefined,
      });
    } else if (status === "PENDING") {
      setFeedback({
        type: "warning",
        title: "Payment Pending Confirmation",
        text:
          txn.status_message ||
          "Your payment is awaiting final confirmation from BBPS. Please use Check Status in a moment.",
        reference: refText || undefined,
      });
    } else {
      setFeedback({
        type: "error",
        title: status === "DEBIT_FAILED" ? "Insufficient Wallet Balance" : "Payment Failed",
        text: txn.status_message || "Credit card bill payment failed.",
        reference: refText || undefined,
      });
    }

    if (String(txn.reversal_status || "").toUpperCase() === "REVERSED") {
      setReversalAlert({
        title: "Wallet Reversal Confirmed",
        text: `${formatCurrency(txn.reversal_amount || txn.total_debit)} has been automatically credited back to your wallet.`,
        reference: txn.reversal_txn_id ? `Reversal Ref: ${txn.reversal_txn_id}` : undefined,
      });
    }
  };

  const handleConfirmAndPay = async () => {
    if (!fetchedBill) return;
    setFeedback(null);
    setReversalAlert(null);
    try {
      setPaying(true);
      const res = await apiClient.post("/api/v1/bbps/cc/pay", {
        order_id: fetchedBill.order_id,
        confirmed_amount: fetchedBill.is_variable_amount ? parseFloat(payAmount) : undefined,
        customer_pan: customerPan.trim() || undefined,
        card_first_digit: cardFirstDigit,
        card_last4: cardLast4,
      });
      const txn = res.data?.transaction;
      setFinalTxn(txn);
      applyTransactionAlerts(txn);
      await loadHistory();
    } catch (err: any) {
      const detail = String(err?.response?.data?.detail || "Payment failed.");
      const isBalanceError = /insufficient|balance|wallet/i.test(detail);
      setFeedback({
        type: "error",
        title: isBalanceError ? "Insufficient Wallet Balance" : "Payment Failed",
        text: detail,
        reference: fetchedBill?.order_id ? `Order: ${fetchedBill.order_id}` : undefined,
      });
      await loadHistory();
    } finally {
      setPaying(false);
    }
  };

  const handleCheckStatus = async (orderId: string) => {
    setFeedback(null);
    setReversalAlert(null);
    try {
      setCheckingStatus(true);
      const res = await apiClient.get(`/api/v1/bbps/cc/status/${orderId}`);
      const txn = res.data?.transaction;
      setFinalTxn(txn);
      applyTransactionAlerts(txn);
      await loadHistory();
    } catch (err: any) {
      setFeedback({
        type: "error",
        title: "Status Check Failed",
        text: err?.response?.data?.detail || "Unable to fetch latest transaction status from BBPS.",
        reference: `Order: ${orderId}`,
      });
    } finally {
      setCheckingStatus(false);
    }
  };

  const handlePrintReceipt = () => {
    if (!finalTxn) return;
    const isSuccess = finalTxn.bbps_status === "SUCCESS";
    const w = window.open("", "_blank", "width=800,height=900");
    if (!w) return;
    w.document.write(`
      <html>
        <head>
          <title>${isSuccess ? "Credit Card Bill Payment Receipt" : "Transaction Status Document"} - ${finalTxn.order_id}</title>
          <style>
            body { font-family: Arial, sans-serif; padding: 32px; color: #0f172a; }
            .box { border: 1px solid #cbd5e1; border-radius: 8px; padding: 24px; max-width: 700px; margin: 0 auto; }
            h2 { margin: 0 0 6px 0; color: ${isSuccess ? "#166534" : "#991b1b"}; }
            table { width: 100%; border-collapse: collapse; margin-top: 16px; }
            th, td { border: 1px solid #e2e8f0; padding: 10px 12px; text-align: left; font-size: 14px; }
            th { background: #f8fafc; width: 45%; }
          </style>
        </head>
        <body>
          <div class="box">
            <h2>Near4You — ${isSuccess ? "Credit Card Bill Payment Receipt" : `Payment ${finalTxn.bbps_status} Notice`}</h2>
            <table>
              <tr><th>Transaction ID</th><td>${finalTxn.order_id}</td></tr>
              <tr><th>BBPS Reference</th><td>${finalTxn.bbps_operator_id || finalTxn.bbps_txn_id || "-"}</td></tr>
              <tr><th>Biller Name</th><td>${finalTxn.biller_name}</td></tr>
              <tr><th>Masked Card</th><td>${finalTxn.masked_card_number}</td></tr>
              <tr><th>Bill Amount</th><td>${formatCurrency(finalTxn.bill_amount)}</td></tr>
              <tr><th>Service Charge</th><td>${formatCurrency(finalTxn.service_charge)}</td></tr>
              <tr><th>GST</th><td>${formatCurrency(finalTxn.gst_amount)}</td></tr>
              <tr><th>Total Debit</th><td><strong>${formatCurrency(finalTxn.total_debit)}</strong></td></tr>
              <tr><th>Payment Status</th><td>${finalTxn.bbps_status}</td></tr>
              <tr><th>Date / Time</th><td>${finalTxn.created_at || "-"}</td></tr>
              ${
                finalTxn.reversal_status === "REVERSED"
                  ? `<tr><th>Reversal Reference</th><td>${finalTxn.reversal_txn_id} (${formatCurrency(finalTxn.reversal_amount)})</td></tr>`
                  : ""
              }
            </table>
          </div>
          <script>window.onload = function() { window.print(); };</script>
        </body>
      </html>
    `);
    w.document.close();
  };

  const handleShareReceipt = async () => {
    if (!finalTxn) return;
    const text = `Near4You CC Bill Pay\nOrder: ${finalTxn.order_id}\nBiller: ${finalTxn.biller_name}\nCard: ${finalTxn.masked_card_number}\nAmount: ${formatCurrency(finalTxn.bill_amount)}\nStatus: ${finalTxn.bbps_status}`;
    if (navigator.share) {
      await navigator.share({ title: "Near4You BBPS Receipt", text });
    } else {
      await navigator.clipboard.writeText(text);
      setFeedback({ type: "info", text: "Receipt summary copied to clipboard." });
    }
  };

  const resetFlow = () => {
    setCardFirstDigit("");
    setCardLast4("");
    setMobileNo("");
    setFetchedBill(null);
    setFinalTxn(null);
    setCustomerPan("");
    setFeedback(null);
    setReversalAlert(null);
  };

  if (!isNear4You) {
    return (
      <Box sx={{ p: 3, maxWidth: 820, mx: "auto" }}>
        <AlertBanner
          severity="error"
          title="Access Restricted"
          message="Credit Card Bill Payment (BBPS) is enabled exclusively for Near4You retailers."
        />
      </Box>
    );
  }

  return (
    <Box sx={{ p: { xs: 1.5, md: 2 }, maxWidth: 1200, mx: "auto" }}>
      {/* Top Header */}
      <Box
        sx={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 1.5,
          width: "100%",
          mb: 1.75,
        }}
      >
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, minWidth: 0 }}>
          <IconButton
            onClick={() => router.back()}
            size="small"
            aria-label="Go back"
            sx={{
              width: 36,
              height: 36,
              color: "var(--text-primary, #0F172A)",
              border: "1px solid var(--border, #E2E8F0)",
              bgcolor: "var(--surface, #FFFFFF)",
              flexShrink: 0,
            }}
          >
            <ArrowBackRoundedIcon fontSize="small" />
          </IconButton>
          <Box sx={{ minWidth: 0 }}>
            <Typography variant="h6" fontWeight={700} sx={{ color: "var(--text-primary, #0F172A)", lineHeight: 1.2 }}>
              Credit Card Bill Payment
            </Typography>
            <Typography variant="caption" sx={{ color: "var(--text-muted, #64748B)", display: "block", mt: 0.25 }}>
              Pay your credit card bill instantly via BBPS.
            </Typography>
          </Box>
        </Box>

        <Button
          variant="contained"
          size="small"
          startIcon={<AddRoundedIcon sx={{ fontSize: 18, color: "#FFFFFF" }} />}
          onClick={resetFlow}
          sx={{
            ml: "auto",
            bgcolor: "#A20A3A",
            color: "#FFFFFF",
            fontWeight: 700,
            fontSize: "0.875rem",
            textTransform: "none",
            borderRadius: 2.5,
            px: 2.25,
            py: 0.85,
            minHeight: 38,
            whiteSpace: "nowrap",
            flexShrink: 0,
            boxShadow: "0 2px 6px rgba(162, 10, 58, 0.24)",
            "& .MuiButton-startIcon": {
              mr: 0.75,
              ml: 0,
            },
            "&:hover": {
              bgcolor: "#880831",
              boxShadow: "0 4px 10px rgba(162, 10, 58, 0.3)",
            },
          }}
        >
          New Payment
        </Button>
      </Box>

      {(feedback || reversalAlert) && (
        <Stack spacing={1.25} sx={{ mb: 2 }}>
          {feedback && (
            <AlertBanner
              severity={feedback.type}
              title={feedback.title}
              message={feedback.text}
              reference={feedback.reference}
              onClose={() => setFeedback(null)}
            />
          )}
          {reversalAlert && (
            <AlertBanner
              severity="success"
              title={reversalAlert.title}
              message={reversalAlert.text}
              reference={reversalAlert.reference}
              onClose={() => setReversalAlert(null)}
              data-testid="alert-banner-reversal"
            />
          )}
        </Stack>
      )}

      {/* Main Unified Container */}
      <Paper
        variant="outlined"
        sx={{
          borderRadius: 2.5,
          borderColor: "var(--border, #E2E8F0)",
          bgcolor: "var(--surface, #FFFFFF)",
          overflow: "hidden",
          mb: 2,
        }}
      >
        {/* Compact Horizontal 3-Step Bar */}
        <Box
          sx={{
            px: { xs: 2, md: 5 },
            py: 1.35,
            borderBottom: "1px solid var(--border, #E2E8F0)",
            bgcolor: "var(--surface, #FFFFFF)",
          }}
        >
          <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={1}>
            {VISUAL_STEPS.map((item, idx) => {
              const isActive = activeVisualStep === idx;
              const isCompleted = activeVisualStep > idx;
              return (
                <React.Fragment key={item.num}>
                  <Stack direction="row" alignItems="center" spacing={1} sx={{ flexShrink: 0 }}>
                    <Box
                      sx={{
                        width: 26,
                        height: 26,
                        borderRadius: "50%",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontSize: 12,
                        fontWeight: 700,
                        bgcolor:
                          isActive || isCompleted
                            ? "var(--brand-primary, #0F3B7D)"
                            : "var(--background-secondary, #F8FAFC)",
                        color: isActive || isCompleted ? "#FFFFFF" : "var(--text-muted, #64748B)",
                        border:
                          isActive || isCompleted
                            ? "1px solid var(--brand-primary, #0F3B7D)"
                            : "1px solid var(--border-strong, #CBD5E1)",
                      }}
                    >
                      {isCompleted ? "✓" : item.num}
                    </Box>
                    <Typography
                      variant="body2"
                      fontWeight={isActive || isCompleted ? 700 : 500}
                      sx={{
                        fontSize: "0.85rem",
                        color:
                          isActive || isCompleted
                            ? "var(--brand-primary, #0F3B7D)"
                            : "var(--text-muted, #64748B)",
                      }}
                    >
                      {item.label}
                    </Typography>
                  </Stack>
                  {idx < VISUAL_STEPS.length - 1 && (
                    <Box
                      sx={{
                        flex: 1,
                        height: "1px",
                        bgcolor:
                          activeVisualStep > idx
                            ? "var(--brand-primary, #0F3B7D)"
                            : "var(--border, #E2E8F0)",
                        mx: { xs: 1, sm: 2 },
                      }}
                    />
                  )}
                </React.Fragment>
              );
            })}
          </Stack>
        </Box>

        {/* Two-Column Split Content */}
        <Box sx={{ p: { xs: 1.5, md: 2 }, bgcolor: "var(--background-secondary, #F8FAFC)" }}>
          <Grid container spacing={2} alignItems="stretch">
            {/* Left Column: Fetch Bill Form */}
            <Grid size={{ xs: 12, md: 5 }}>
              <Card
                variant="outlined"
                sx={{
                  height: "100%",
                  borderRadius: 2.5,
                  borderColor: "var(--border, #E2E8F0)",
                  bgcolor: "var(--surface, #FFFFFF)",
                }}
              >
                <CardContent sx={{ p: { xs: 2, md: 2.25 }, "&:last-child": { pb: 2.25 } }}>
                  {/* Form Card Header */}
                  <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mb: 2 }}>
                    <Box
                      sx={{
                        width: 40,
                        height: 40,
                        borderRadius: "50%",
                        bgcolor: "var(--brand-surface, #EFF6FF)",
                        border: "1px solid var(--brand-border)",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        color: "var(--brand-primary, #0F3B7D)",
                        flexShrink: 0,
                      }}
                    >
                      <CreditCardRoundedIcon fontSize="small" />
                    </Box>
                    <Box>
                      <Typography variant="subtitle1" fontWeight={700} sx={{ color: "var(--text-primary, #0F172A)", lineHeight: 1.25 }}>
                        Credit Card Bill Payment
                      </Typography>
                      <Typography variant="caption" sx={{ color: "var(--text-muted, #64748B)" }}>
                        Fetch your credit card bill via BBPS.
                      </Typography>
                    </Box>
                  </Stack>

                  <Box component="form" noValidate onSubmit={handleFetchBill}>
                    <Stack spacing={1.6}>
                      {/* Select Credit Card Biller */}
                      <Box>
                        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 0.75 }}>
                          <Typography variant="body2" fontWeight={600} sx={{ color: "var(--text-primary, #0F172A)" }}>
                            Select Credit Card Biller <Box component="span" sx={{ color: "var(--danger, #DC2626)" }}>*</Box>
                          </Typography>
                          <IconButton
                            size="small"
                            onClick={() => loadBillers(true)}
                            disabled={loadingBillers}
                            title="Refresh Billers"
                            sx={{ p: 0.25, color: "var(--text-muted, #64748B)" }}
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
                            setFetchedBill(null);
                            setFinalTxn(null);
                          }}
                        />
                      </Box>

                      {/* Credit Card Number (First Digit + Masked Middle + Last 4 Digits) */}
                      <Box>
                        <Typography variant="body2" fontWeight={600} sx={{ color: "var(--text-primary, #0F172A)", mb: 0.75 }}>
                          Credit Card Number <Box component="span" sx={{ color: "var(--danger, #DC2626)" }}>*</Box>
                        </Typography>
                        <Stack direction="row" spacing={1} alignItems="center">
                          <TextField
                            required
                            size="small"
                            placeholder="4"
                            aria-label="Credit Card First Digit"
                            value={cardFirstDigit}
                            onChange={(e) => setCardFirstDigit(e.target.value.replace(/\D/g, "").slice(0, 1))}
                            onPaste={(e) => {
                              e.preventDefault();
                              const digits = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 1);
                              setCardFirstDigit(digits);
                            }}
                            error={cardFirstDigit.length > 0 && !isFirstDigitValid}
                            inputProps={{
                              maxLength: 1,
                              minLength: 1,
                              inputMode: "numeric",
                              pattern: "[0-9]{1}",
                              "data-testid": "card-first-digit-input",
                              style: { textAlign: "center", fontWeight: 700 },
                            }}
                            sx={{ width: 64, flexShrink: 0 }}
                          />
                          <Box
                            sx={{
                              flex: 1,
                              height: 40,
                              px: 1.25,
                              borderRadius: 1,
                              border: "1px dashed #CBD5E1",
                              bgcolor: "#F8FAFC",
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "center",
                              fontFamily: "monospace",
                              fontSize: 13,
                              fontWeight: 700,
                              letterSpacing: 1.5,
                              color: "#64748B",
                              userSelect: "none",
                            }}
                            aria-label="Masked middle digits"
                          >
                            XXXXXXXXXXX
                          </Box>
                          <TextField
                            required
                            size="small"
                            placeholder="1672"
                            aria-label="Credit Card Last 4 Digits"
                            value={cardLast4}
                            onChange={(e) => setCardLast4(e.target.value.replace(/\D/g, "").slice(0, 4))}
                            onPaste={(e) => {
                              e.preventDefault();
                              const digits = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 4);
                              setCardLast4(digits);
                            }}
                            error={cardLast4.length > 0 && !isLast4Valid}
                            inputProps={{
                              maxLength: 4,
                              minLength: 4,
                              inputMode: "numeric",
                              pattern: "[0-9]{4}",
                              "data-testid": "card-last4-input",
                              style: { textAlign: "center", fontWeight: 700, letterSpacing: 1.5 },
                            }}
                            sx={{ width: 112, flexShrink: 0 }}
                          />
                        </Stack>
                        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mt: 0.6 }}>
                          <Stack direction="row" spacing={0.6} alignItems="center">
                            <InfoOutlinedIcon
                              sx={{
                                fontSize: 14,
                                color:
                                  (cardFirstDigit.length > 0 && !isFirstDigitValid) ||
                                  (cardLast4.length > 0 && !isLast4Valid)
                                    ? "var(--danger, #DC2626)"
                                    : "var(--text-muted, #64748B)",
                              }}
                            />
                            <Typography
                              variant="caption"
                              sx={{
                                color:
                                  (cardFirstDigit.length > 0 && !isFirstDigitValid) ||
                                  (cardLast4.length > 0 && !isLast4Valid)
                                    ? "var(--danger, #DC2626)"
                                    : "var(--text-muted, #64748B)",
                              }}
                            >
                              Enter 1st digit &amp; last 4 digits only.
                            </Typography>
                          </Stack>
                          <Typography
                            variant="caption"
                            data-testid="card-masked-preview"
                            sx={{
                              fontFamily: "monospace",
                              fontWeight: 700,
                              color: isCardValid ? "#A20A3A" : "var(--text-muted, #64748B)",
                              letterSpacing: 0.5,
                            }}
                          >
                            {combinedMaskedCard}
                          </Typography>
                        </Stack>
                      </Box>

                      {/* Registered Mobile Number */}
                      <Box>
                        <Typography variant="body2" fontWeight={600} sx={{ color: "var(--text-primary, #0F172A)", mb: 0.75 }}>
                          Registered Mobile Number <Box component="span" sx={{ color: "var(--danger, #DC2626)" }}>*</Box>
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
                            mobileNo.length > 0 && !isMobileValid ? "Must be a valid 10-digit mobile number" : undefined
                          }
                          inputProps={{ maxLength: 10, minLength: 10, inputMode: "numeric", pattern: "[0-9]{10}" }}
                          InputProps={{
                            startAdornment: (
                              <InputAdornment position="start">
                                <Stack direction="row" spacing={0.75} alignItems="center">
                                  <Box
                                    sx={{
                                      width: 24,
                                      height: 24,
                                      borderRadius: 1,
                                      bgcolor: "var(--brand-surface, #EFF6FF)",
                                      display: "flex",
                                      alignItems: "center",
                                      justifyContent: "center",
                                      color: "var(--brand-primary, #0F3B7D)",
                                    }}
                                  >
                                    <PhoneRoundedIcon sx={{ fontSize: 15 }} />
                                  </Box>
                                  <Typography variant="body2" fontWeight={600} sx={{ color: "var(--text-primary, #0F172A)" }}>
                                    +91
                                  </Typography>
                                </Stack>
                              </InputAdornment>
                            ),
                            endAdornment: isMobileValid ? (
                              <InputAdornment position="end">
                                <CheckCircleRoundedIcon sx={{ fontSize: 20, color: "var(--success, #16A34A)" }} />
                              </InputAdornment>
                            ) : null,
                            sx: isMobileValid
                              ? {
                                  "& .MuiOutlinedInput-notchedOutline": {
                                    borderColor: "var(--success, #16A34A)",
                                  },
                                }
                              : undefined,
                          }}
                        />
                      </Box>

                      {/* Fetch Bill Submit Button */}
                      <Button
                        type="submit"
                        fullWidth
                        variant="contained"
                        size="large"
                        startIcon={!fetchingBill ? <SearchRoundedIcon /> : undefined}
                        disabled={fetchingBill}
                        sx={{
                          mt: 0.5,
                          py: 1.1,
                          borderRadius: 2.5,
                          fontWeight: 700,
                          textTransform: "none",
                          fontSize: "0.95rem",
                          boxShadow: "none",
                          bgcolor: "var(--brand-primary, primary.main)",
                          color: "#FFFFFF",
                          "&:hover": {
                            bgcolor: "var(--brand-primary, primary.dark)",
                            boxShadow: "none",
                            opacity: 0.92,
                          },
                          "&.Mui-disabled": {
                            bgcolor: "var(--brand-primary, primary.main)",
                            color: "#FFFFFF",
                            opacity: 0.45,
                          },
                        }}
                      >
                        {fetchingBill ? (
                          <Stack direction="row" spacing={1} alignItems="center">
                            <CircularProgress size={18} color="inherit" />
                            <span>Fetching Bill...</span>
                          </Stack>
                        ) : (
                          "Fetch Bill"
                        )}
                      </Button>
                    </Stack>
                  </Box>
                </CardContent>
              </Card>
            </Grid>

            {/* Right Column: Bill Summary / Confirm & Pay / Receipt */}
            <Grid size={{ xs: 12, md: 7 }}>
              {/* State 1: Empty / Waiting for Fetch */}
              {!fetchedBill && !finalTxn && (
                <Card
                  variant="outlined"
                  sx={{
                    height: "100%",
                    minHeight: { xs: 260, md: "100%" },
                    borderRadius: 2.5,
                    borderStyle: "dashed",
                    borderColor: "var(--border-strong, #CBD5E1)",
                    bgcolor: "var(--surface, #FFFFFF)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <Box sx={{ textAlign: "center", px: 2.5, py: 3, maxWidth: 360 }}>
                    <Box
                      sx={{
                        width: 48,
                        height: 48,
                        borderRadius: "50%",
                        bgcolor: "var(--brand-surface, #EFF6FF)",
                        color: "var(--brand-primary, #0F3B7D)",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        mx: "auto",
                        mb: 1.5,
                      }}
                    >
                      <ReceiptLongRoundedIcon fontSize="small" />
                    </Box>
                    <Typography variant="subtitle1" fontWeight={700} sx={{ color: "var(--text-primary, #0F172A)", mb: 0.5 }}>
                      Bill Summary &amp; Charges
                    </Typography>
                    <Typography variant="body2" sx={{ color: "var(--text-muted, #64748B)", fontSize: "0.84rem" }}>
                      Select your credit card biller, enter the first digit, last 4 digits and registered mobile number, then click{" "}
                      <strong>Fetch Bill</strong> to review the bill and charges before paying.
                    </Typography>
                  </Box>
                </Card>
              )}

              {/* State 2: Bill Fetched & Confirm & Pay */}
              {fetchedBill && !finalTxn && (
                <Card
                  variant="outlined"
                  sx={{
                    height: "100%",
                    borderRadius: 2.5,
                    borderColor: "var(--border, #E2E8F0)",
                    bgcolor: "var(--surface, #FFFFFF)",
                  }}
                >
                  <CardContent sx={{ p: { xs: 2, md: 2.25 }, "&:last-child": { pb: 2.25 } }}>
                    {/* Green Success Banner */}
                    <Box
                      sx={{
                        display: "flex",
                        alignItems: "center",
                        gap: 1,
                        px: 1.75,
                        py: 1,
                        borderRadius: 1.5,
                        bgcolor: "#ECFDF5",
                        border: "1px solid #BBF7D0",
                        color: "#15803D",
                        mb: 2,
                      }}
                    >
                      <CheckCircleRoundedIcon sx={{ fontSize: 19 }} />
                      <Typography variant="body2" fontWeight={700}>
                        Bill Fetched Successfully
                      </Typography>
                    </Box>

                    {/* Biller Header */}
                    <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mb: 2 }}>
                      <Box
                        sx={{
                          width: 40,
                          height: 40,
                          borderRadius: 1.5,
                          bgcolor: "var(--brand-surface, #EFF6FF)",
                          border: "1px solid var(--brand-border)",
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                          color: "var(--brand-primary, #0F3B7D)",
                          flexShrink: 0,
                        }}
                      >
                        <AccountBalanceRoundedIcon />
                      </Box>
                      <Box>
                        <Typography variant="subtitle1" fontWeight={700} sx={{ color: "var(--text-primary, #0F172A)", lineHeight: 1.2 }}>
                          {fetchedBill.biller_name}
                        </Typography>
                        <Typography variant="caption" sx={{ color: "var(--text-muted, #64748B)" }}>
                          {fetchedBill.biller_id || "BBPS Credit Card Biller"}
                        </Typography>
                      </Box>
                    </Stack>

                    {/* Bill Metadata Table */}
                    <Box
                      sx={{
                        border: "1px solid var(--border, #E2E8F0)",
                        borderRadius: 2,
                        overflow: "hidden",
                        mb: 2,
                      }}
                    >
                      {[
                        { label: "Card Number", value: formatSpacedCardMask(fetchedBill.masked_card_number), bold: true },
                        { label: "Customer Name", value: fetchedBill.customer_name || "-" },
                        { label: "Bill Number", value: fetchedBill.bill_number || "-" },
                        { label: "Bill Date", value: fetchedBill.bill_date || "-" },
                      ].map((row) => (
                        <Stack
                          key={row.label}
                          direction="row"
                          justifyContent="space-between"
                          alignItems="center"
                          sx={{
                            px: 1.75,
                            py: 0.9,
                            borderBottom: "1px solid var(--border, #E2E8F0)",
                          }}
                        >
                          <Typography variant="body2" sx={{ color: "var(--text-muted, #64748B)" }}>
                            {row.label}
                          </Typography>
                          <Typography
                            variant="body2"
                            fontWeight={row.bold ? 700 : 600}
                            sx={{ color: "var(--text-primary, #0F172A)" }}
                          >
                            {row.value}
                          </Typography>
                        </Stack>
                      ))}
                      <Stack
                        direction="row"
                        justifyContent="space-between"
                        alignItems="center"
                        sx={{ px: 1.75, py: 0.9 }}
                      >
                        <Typography variant="body2" sx={{ color: "var(--text-muted, #64748B)" }}>
                          Due Date
                        </Typography>
                        <Chip
                          size="small"
                          label={fetchedBill.due_date || "-"}
                          sx={{
                            height: 24,
                            fontWeight: 700,
                            fontSize: "0.75rem",
                            bgcolor: "#FEE2E2",
                            color: "#B91C1C",
                            borderRadius: 1.2,
                          }}
                        />
                      </Stack>
                    </Box>

                    {/* Highlighted Total Outstanding Box */}
                    <Box
                      sx={{
                        p: 1.75,
                        borderRadius: 2,
                        bgcolor: "var(--brand-surface, #EFF6FF)",
                        border: "1px solid var(--brand-border)",
                        mb: 2,
                      }}
                    >
                      <Stack direction="row" justifyContent="space-between" alignItems="center">
                        <Typography variant="body2" fontWeight={700} sx={{ color: "var(--text-primary, #0F172A)" }}>
                          Total Outstanding Amount
                        </Typography>
                        <Typography variant="h6" fontWeight={800} sx={{ color: "var(--brand-primary, #0F3B7D)" }}>
                          {formatCurrency(fetchedBill.outstanding_amount)}
                        </Typography>
                      </Stack>
                      <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mt: 0.5 }}>
                        <Typography variant="caption" fontWeight={500} sx={{ color: "var(--text-secondary, #334155)" }}>
                          Minimum Amount Due
                        </Typography>
                        <Typography variant="body2" fontWeight={700} sx={{ color: "var(--text-primary, #0F172A)" }}>
                          {formatCurrency(fetchedBill.min_amount_due)}
                        </Typography>
                      </Stack>
                    </Box>

                    {/* Variable Amount Input (only if BBPS allows variable amount) */}
                    {fetchedBill.is_variable_amount && (
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label={`Payment Amount (Allowed: ₹${fetchedBill.min_permissible_amount} – ₹${fetchedBill.max_permissible_amount})`}
                        value={payAmount}
                        onChange={(e) => setPayAmount(e.target.value)}
                        sx={{ mb: 2 }}
                      />
                    )}

                    {/* Charge Breakdown Box */}
                    <Box
                      sx={{
                        border: "1px solid var(--border, #E2E8F0)",
                        borderRadius: 2,
                        overflow: "hidden",
                        mb: 2,
                      }}
                    >
                      <Stack
                        direction="row"
                        justifyContent="space-between"
                        sx={{ px: 1.75, py: 0.9, borderBottom: "1px solid var(--border, #E2E8F0)" }}
                      >
                        <Typography variant="body2" sx={{ color: "var(--text-secondary, #334155)" }}>
                          Bill Amount
                        </Typography>
                        <Typography variant="body2" fontWeight={600}>
                          {formatCurrency(fetchedBill.is_variable_amount ? Number(payAmount || 0) : fetchedBill.bill_amount)}
                        </Typography>
                      </Stack>
                      <Stack
                        direction="row"
                        justifyContent="space-between"
                        sx={{ px: 1.75, py: 0.9, borderBottom: "1px solid var(--border, #E2E8F0)" }}
                      >
                        <Typography variant="body2" sx={{ color: "var(--text-secondary, #334155)" }}>
                          Service Charge / MDR
                        </Typography>
                        <Typography variant="body2" fontWeight={600}>
                          {formatCurrency(fetchedBill.service_charge)}
                        </Typography>
                      </Stack>
                      <Stack
                        direction="row"
                        justifyContent="space-between"
                        sx={{ px: 1.75, py: 0.9, borderBottom: "1px solid var(--border, #E2E8F0)" }}
                      >
                        <Typography variant="body2" sx={{ color: "var(--text-secondary, #334155)" }}>
                          GST on Service Charge
                        </Typography>
                        <Typography variant="body2" fontWeight={600}>
                          {formatCurrency(fetchedBill.gst_amount)}
                        </Typography>
                      </Stack>
                      <Stack
                        direction="row"
                        justifyContent="space-between"
                        alignItems="center"
                        sx={{ px: 1.75, py: 1.15, bgcolor: "var(--brand-surface, #EFF6FF)" }}
                      >
                        <Typography variant="body2" fontWeight={800} sx={{ color: "var(--text-primary, #0F172A)" }}>
                          Total Debit Amount
                        </Typography>
                        <Typography variant="subtitle1" fontWeight={800} sx={{ color: "var(--brand-primary, #0F3B7D)" }}>
                          {formatCurrency(fetchedBill.total_debit)}
                        </Typography>
                      </Stack>
                    </Box>

                    {/* Wallet Balance & Optional PAN */}
                    <Stack
                      direction={{ xs: "column", sm: "row" }}
                      justifyContent="space-between"
                      spacing={1}
                      sx={{ mb: 1.75, px: 0.5 }}
                    >
                      <Typography variant="caption" sx={{ color: "var(--text-muted, #64748B)" }}>
                        Wallet Balance: <strong>{formatCurrency(fetchedBill.available_wallet_balance)}</strong>
                      </Typography>
                      <Typography
                        variant="caption"
                        sx={{
                          color:
                            fetchedBill.balance_after_debit < 0
                              ? "var(--danger, #DC2626)"
                              : "var(--success, #16A34A)",
                          fontWeight: 700,
                        }}
                      >
                        Balance After Debit: {formatCurrency(fetchedBill.balance_after_debit)}
                      </Typography>
                    </Stack>

                    <TextField
                      fullWidth
                      size="small"
                      label="Customer PAN (Optional — for high-value payments)"
                      value={customerPan}
                      onChange={(e) => setCustomerPan(e.target.value.toUpperCase())}
                      sx={{ mb: 2.25 }}
                    />

                    {/* Cancel & Confirm & Pay Buttons */}
                    <Grid container spacing={1.5}>
                      <Grid size={{ xs: 5 }}>
                        <Button
                          fullWidth
                          variant="outlined"
                          size="large"
                          disabled={paying}
                          onClick={() => setFetchedBill(null)}
                          sx={{
                            py: 1.15,
                            borderRadius: 2,
                            fontWeight: 700,
                            textTransform: "none",
                            borderColor: "var(--border-strong, #CBD5E1)",
                            color: "var(--text-primary, #0F172A)",
                          }}
                        >
                          Cancel
                        </Button>
                      </Grid>
                      <Grid size={{ xs: 7 }}>
                        <Button
                          fullWidth
                          variant="contained"
                          size="large"
                          disabled={paying || fetchedBill.balance_after_debit < 0}
                          onClick={handleConfirmAndPay}
                          sx={{
                            py: 1.15,
                            borderRadius: 2,
                            fontWeight: 700,
                            textTransform: "none",
                            bgcolor: "var(--brand-primary, primary.main)",
                            "&:hover": {
                              bgcolor: "var(--brand-primary, primary.dark)",
                              opacity: 0.94,
                            },
                          }}
                        >
                          {paying ? (
                            <Stack direction="row" spacing={1} alignItems="center">
                              <CircularProgress size={18} color="inherit" />
                              <span>Processing...</span>
                            </Stack>
                          ) : fetchedBill.balance_after_debit < 0 ? (
                            "Insufficient Wallet Balance"
                          ) : (
                            "Confirm & Pay"
                          )}
                        </Button>
                      </Grid>
                    </Grid>
                  </CardContent>
                </Card>
              )}

              {/* State 3: Receipt / Status */}
              {finalTxn && (
                <Card
                  variant="outlined"
                  sx={{
                    height: "100%",
                    borderRadius: 2.5,
                    borderColor: "var(--border, #E2E8F0)",
                    bgcolor: "var(--surface, #FFFFFF)",
                  }}
                >
                  <CardContent sx={{ p: { xs: 2.5, md: 3 } }}>
                    <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
                      <Stack direction="row" spacing={1.25} alignItems="center">
                        {finalTxn.bbps_status === "SUCCESS" ? (
                          <CheckCircleRoundedIcon color="success" fontSize="large" />
                        ) : finalTxn.bbps_status === "PENDING" ? (
                          <PendingActionsRoundedIcon color="warning" fontSize="large" />
                        ) : (
                          <ErrorOutlineRoundedIcon color="error" fontSize="large" />
                        )}
                        <Box>
                          <Typography variant="h6" fontWeight={800}>
                            {finalTxn.bbps_status === "SUCCESS"
                              ? "Payment Receipt"
                              : finalTxn.bbps_status === "PENDING"
                              ? "Payment Pending Confirmation"
                              : "Payment Failed"}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {finalTxn.status_message}
                          </Typography>
                        </Box>
                      </Stack>
                      <Chip
                        label={finalTxn.bbps_status}
                        color={
                          finalTxn.bbps_status === "SUCCESS"
                            ? "success"
                            : finalTxn.bbps_status === "PENDING"
                            ? "warning"
                            : "error"
                        }
                      />
                    </Stack>

                    <Divider sx={{ mb: 2 }} />

                    <Grid container spacing={1.5}>
                      <Grid size={{ xs: 6 }}>
                        <Typography variant="caption" color="text.secondary">Order / Transaction ID</Typography>
                        <Typography fontWeight={700}>{finalTxn.order_id}</Typography>
                      </Grid>
                      <Grid size={{ xs: 6 }}>
                        <Typography variant="caption" color="text.secondary">BBPS Reference</Typography>
                        <Typography fontWeight={700}>{finalTxn.bbps_operator_id || finalTxn.bbps_txn_id || "-"}</Typography>
                      </Grid>
                      <Grid size={{ xs: 6 }}>
                        <Typography variant="caption" color="text.secondary">Biller</Typography>
                        <Typography fontWeight={600}>{finalTxn.biller_name}</Typography>
                      </Grid>
                      <Grid size={{ xs: 6 }}>
                        <Typography variant="caption" color="text.secondary">Masked Card</Typography>
                        <Typography fontWeight={600}>{formatSpacedCardMask(finalTxn.masked_card_number)}</Typography>
                      </Grid>
                      <Grid size={{ xs: 6 }}>
                        <Typography variant="caption" color="text.secondary">Bill Amount</Typography>
                        <Typography>{formatCurrency(finalTxn.bill_amount)}</Typography>
                      </Grid>
                      <Grid size={{ xs: 6 }}>
                        <Typography variant="caption" color="text.secondary">Service Charge + GST</Typography>
                        <Typography>{formatCurrency(finalTxn.service_charge + finalTxn.gst_amount)}</Typography>
                      </Grid>
                      <Grid size={{ xs: 6 }}>
                        <Typography variant="caption" color="text.secondary">Total Debited</Typography>
                        <Typography fontWeight={800} sx={{ color: "var(--brand-primary, #0F3B7D)" }}>
                          {formatCurrency(finalTxn.total_debit)}
                        </Typography>
                      </Grid>
                      <Grid size={{ xs: 6 }}>
                        <Typography variant="caption" color="text.secondary">Wallet Debit Ref</Typography>
                        <Typography>{finalTxn.wallet_debit_txn_id || "-"}</Typography>
                      </Grid>
                      {finalTxn.reversal_status === "REVERSED" && (
                        <Grid size={{ xs: 12 }}>
                          <Alert severity="info">
                            Reversal Completed: <strong>{finalTxn.reversal_txn_id}</strong> — Exact Amount Refunded:{" "}
                            <strong>{formatCurrency(finalTxn.reversal_amount)}</strong>
                          </Alert>
                        </Grid>
                      )}
                    </Grid>

                    <Stack direction="row" flexWrap="wrap" spacing={1.5} sx={{ mt: 3 }}>
                      {finalTxn.bbps_status === "PENDING" && (
                        <Button
                          variant="contained"
                          color="warning"
                          disabled={checkingStatus}
                          onClick={() => handleCheckStatus(finalTxn.order_id)}
                        >
                          {checkingStatus ? "Checking..." : "Check BBPS Status"}
                        </Button>
                      )}
                      <Button variant="outlined" startIcon={<PrintRoundedIcon />} onClick={handlePrintReceipt}>
                        {finalTxn.bbps_status === "SUCCESS" ? "Print / Download PDF" : "Print Status Document"}
                      </Button>
                      <Button variant="outlined" startIcon={<ShareRoundedIcon />} onClick={handleShareReceipt}>
                        Share
                      </Button>
                      <Button
                        variant="contained"
                        onClick={resetFlow}
                        sx={{ bgcolor: "var(--brand-primary, primary.main)" }}
                      >
                        New Payment
                      </Button>
                    </Stack>
                  </CardContent>
                </Card>
              )}
            </Grid>
          </Grid>
        </Box>
      </Paper>

      {/* Transaction History */}
      <Card
        variant="outlined"
        sx={{
          borderRadius: 2.5,
          borderColor: "var(--border, #E2E8F0)",
          bgcolor: "var(--surface, #FFFFFF)",
        }}
      >
        <CardContent sx={{ p: 3 }}>
          <Typography variant="subtitle1" fontWeight={700} gutterBottom>
            Credit Card Bill Payment History
          </Typography>
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Order ID</TableCell>
                  <TableCell>Biller</TableCell>
                  <TableCell>Masked Card</TableCell>
                  <TableCell align="right">Bill Amount</TableCell>
                  <TableCell align="right">Total Debit</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {loadingHistory ? (
                  <TableRow>
                    <TableCell colSpan={7} align="center">
                      <CircularProgress size={22} />
                    </TableCell>
                  </TableRow>
                ) : history.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} align="center">
                      No transactions yet.
                    </TableCell>
                  </TableRow>
                ) : (
                  history.map((h) => (
                    <TableRow key={h.order_id} hover>
                      <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>{h.order_id}</TableCell>
                      <TableCell>{h.biller_name}</TableCell>
                      <TableCell>{formatSpacedCardMask(h.masked_card_number)}</TableCell>
                      <TableCell align="right">{formatCurrency(h.bill_amount)}</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 700 }}>{formatCurrency(h.total_debit)}</TableCell>
                      <TableCell>
                        <Chip
                          size="small"
                          label={h.reversal_status === "REVERSED" ? "FAILED (REVERSED)" : h.bbps_status}
                          color={h.bbps_status === "SUCCESS" ? "success" : h.bbps_status === "PENDING" ? "warning" : "error"}
                        />
                      </TableCell>
                      <TableCell align="right">
                        <Stack direction="row" spacing={1} justifyContent="flex-end">
                          {h.bbps_status === "PENDING" && (
                            <Button size="small" onClick={() => handleCheckStatus(h.order_id)}>
                              Check Status
                            </Button>
                          )}
                          <Button size="small" onClick={() => setFinalTxn(h)}>
                            {h.bbps_status === "SUCCESS" ? "Receipt" : "View"}
                          </Button>
                        </Stack>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </CardContent>
      </Card>
    </Box>
  );
}
