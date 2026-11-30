"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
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
  InputAdornment,
  Paper,
  Stack,
  Step,
  StepLabel,
  Stepper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import CreditCardRoundedIcon from "@mui/icons-material/CreditCardRounded";
import SearchRoundedIcon from "@mui/icons-material/SearchRounded";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import PrintRoundedIcon from "@mui/icons-material/PrintRounded";
import ShareRoundedIcon from "@mui/icons-material/ShareRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import PendingActionsRoundedIcon from "@mui/icons-material/PendingActionsRounded";
import ErrorOutlineRoundedIcon from "@mui/icons-material/ErrorOutlineRounded";
import apiClient from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";

const NEAR4YOU_COMPANY_ID = "c1111111-1111-1111-1111-111111111111";

const STEPS = [
  "Select Biller",
  "Customer Details",
  "Bill Details",
  "Confirm Payment",
  "Processing",
  "Receipt / Status",
];

const formatCurrency = (val?: number | null) =>
  `₹${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export default function Near4YouCcBillPayPage() {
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

  const [step, setStep] = useState(0);
  const [feedback, setFeedback] = useState<{ type: "success" | "error" | "info"; text: string } | null>(null);

  // Step 1: Billers
  const [billers, setBillers] = useState<any[]>([]);
  const [billerSearch, setBillerSearch] = useState("");
  const [loadingBillers, setLoadingBillers] = useState(false);
  const [selectedBiller, setSelectedBiller] = useState<any | null>(null);

  // Step 2: Customer Details
  const [cardNumber, setCardNumber] = useState("");
  const [mobileNo, setMobileNo] = useState("");
  const [fetchingBill, setFetchingBill] = useState(false);

  // Step 3 & 4: Fetched Bill & Confirmation
  const [fetchedBill, setFetchedBill] = useState<any | null>(null);
  const [payAmount, setPayAmount] = useState("");
  const [customerPan, setCustomerPan] = useState("");
  const [paying, setPaying] = useState(false);

  // Step 5 & 6: Final Transaction
  const [finalTxn, setFinalTxn] = useState<any | null>(null);
  const [checkingStatus, setCheckingStatus] = useState(false);

  // History
  const [history, setHistory] = useState<any[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const loadBillers = useCallback(
    async (refresh = false) => {
      if (!isNear4You) return;
      try {
        setLoadingBillers(true);
        const res = await apiClient.get("/api/v1/bbps/cc/billers", {
          params: refresh ? { refresh: true } : undefined,
        });
        setBillers(res.data?.billers || []);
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

  const filteredBillers = useMemo(() => {
    const q = billerSearch.trim().toLowerCase();
    if (!q) return billers;
    return billers.filter(
      (b) =>
        String(b.billerName || "").toLowerCase().includes(q) ||
        String(b.billerId || "").toLowerCase().includes(q)
    );
  }, [billers, billerSearch]);

  const handleFetchBill = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);
    if (!selectedBiller) return;
    try {
      setFetchingBill(true);
      const res = await apiClient.post("/api/v1/bbps/cc/fetch-bill", {
        biller_id: selectedBiller.billerId,
        biller_name: selectedBiller.billerName,
        card_number: cardNumber,
        mobile_no: mobileNo,
      });
      const bill = res.data?.bill;
      setFetchedBill(bill);
      setPayAmount(String(bill.bill_amount));
      setStep(2);
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to fetch credit card bill.",
      });
    } finally {
      setFetchingBill(false);
    }
  };

  const handleConfirmAndPay = async () => {
    if (!fetchedBill) return;
    setFeedback(null);
    setStep(4);
    try {
      setPaying(true);
      const res = await apiClient.post("/api/v1/bbps/cc/pay", {
        order_id: fetchedBill.order_id,
        confirmed_amount: fetchedBill.is_variable_amount ? parseFloat(payAmount) : undefined,
        customer_pan: customerPan.trim() || undefined,
        card_number: cardNumber,
      });
      const txn = res.data?.transaction;
      setFinalTxn(txn);
      setStep(5);
      await loadHistory();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Payment failed.",
      });
      setStep(3);
      await loadHistory();
    } finally {
      setPaying(false);
    }
  };

  const handleCheckStatus = async (orderId: string) => {
    try {
      setCheckingStatus(true);
      const res = await apiClient.get(`/api/v1/bbps/cc/status/${orderId}`);
      const txn = res.data?.transaction;
      setFinalTxn(txn);
      setStep(5);
      await loadHistory();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Status check failed.",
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
    setStep(0);
    setSelectedBiller(null);
    setCardNumber("");
    setMobileNo("");
    setFetchedBill(null);
    setFinalTxn(null);
    setCustomerPan("");
    setFeedback(null);
  };

  if (!isNear4You) {
    return (
      <Box sx={{ p: 3, maxWidth: 820, mx: "auto" }}>
        <Alert severity="error" variant="filled">
          Access Restricted: Credit Card Bill Payment (BBPS) is enabled exclusively for Near4You retailers.
        </Alert>
      </Box>
    );
  }

  return (
    <Box sx={{ p: { xs: 2, md: 3 }, maxWidth: 1280, mx: "auto" }}>
      <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 3 }}>
        <Box>
          <Stack direction="row" spacing={1.2} alignItems="center">
            <CreditCardRoundedIcon color="primary" fontSize="large" />
            <Typography variant="h5" fontWeight={700}>
              Credit Card Bill Payment (BBPS)
            </Typography>
            <Chip label="Near4You" size="small" color="primary" variant="outlined" />
          </Stack>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Fetch credit card bills via BBPS, review charges, confirm wallet debit, and download instant receipts.
          </Typography>
        </Box>
        <Button variant="outlined" startIcon={<RefreshRoundedIcon />} onClick={resetFlow}>
          New Payment
        </Button>
      </Stack>

      {feedback && (
        <Alert severity={feedback.type} sx={{ mb: 2.5 }} onClose={() => setFeedback(null)}>
          {feedback.text}
        </Alert>
      )}

      <Paper variant="outlined" sx={{ p: 2.5, mb: 3, borderRadius: 2.5 }}>
        <Stepper activeStep={step} alternativeLabel>
          {STEPS.map((label) => (
            <Step key={label}>
              <StepLabel>{label}</StepLabel>
            </Step>
          ))}
        </Stepper>
      </Paper>

      {/* Step 0: Select Biller */}
      {step === 0 && (
        <Card variant="outlined" sx={{ borderRadius: 2.5, mb: 4 }}>
          <CardContent sx={{ p: 3 }}>
            <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" spacing={2} sx={{ mb: 2.5 }}>
              <TextField
                size="small"
                placeholder="Search credit card bank / biller..."
                value={billerSearch}
                onChange={(e) => setBillerSearch(e.target.value)}
                sx={{ minWidth: 300 }}
                InputProps={{
                  startAdornment: (
                    <InputAdornment position="start">
                      <SearchRoundedIcon fontSize="small" />
                    </InputAdornment>
                  ),
                }}
              />
              <Button variant="outlined" size="small" startIcon={<RefreshRoundedIcon />} onClick={() => loadBillers(true)}>
                Refresh Billers
              </Button>
            </Stack>

            {loadingBillers ? (
              <Box sx={{ py: 5, textAlign: "center" }}>
                <CircularProgress />
              </Box>
            ) : filteredBillers.length === 0 ? (
              <Alert severity="info">No active Credit Card billers found. Contact Near4You Admin.</Alert>
            ) : (
              <Grid container spacing={2}>
                {filteredBillers.map((b) => (
                  <Grid key={b.billerId} size={{ xs: 12, sm: 6, md: 4 }}>
                    <Paper
                      variant="outlined"
                      onClick={() => {
                        setSelectedBiller(b);
                        setStep(1);
                      }}
                      sx={{
                        p: 2,
                        cursor: "pointer",
                        borderRadius: 2,
                        display: "flex",
                        alignItems: "center",
                        gap: 1.5,
                        "&:hover": {
                          borderColor: "var(--primary, primary.main)",
                          bgcolor: "action.hover",
                        },
                      }}
                    >
                      <CreditCardRoundedIcon color="primary" />
                      <Box>
                        <Typography variant="subtitle2" fontWeight={700}>{b.billerName}</Typography>
                        <Typography variant="caption" color="text.secondary">{b.billerId}</Typography>
                      </Box>
                    </Paper>
                  </Grid>
                ))}
              </Grid>
            )}
          </CardContent>
        </Card>
      )}

      {/* Step 1: Customer Details */}
      {step === 1 && selectedBiller && (
        <Card variant="outlined" sx={{ borderRadius: 2.5, mb: 4, maxWidth: 680, mx: "auto" }}>
          <CardContent sx={{ p: 3 }}>
            <Typography variant="subtitle1" fontWeight={700} gutterBottom>
              Enter Credit Card Details — {selectedBiller.billerName}
            </Typography>
            <Box component="form" onSubmit={handleFetchBill} sx={{ mt: 2 }}>
              <Stack spacing={2.2}>
                <TextField
                  fullWidth
                  required
                  label="Credit Card Number (Last 4 Digits)"
                  placeholder="Enter last 4 digits"
                  value={cardNumber}
                  onChange={(e) => setCardNumber(e.target.value.replace(/\D/g, "").slice(0, 4))}
                  onPaste={(e) => {
                    e.preventDefault();
                    const digits = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 4);
                    setCardNumber(digits);
                  }}
                  error={cardNumber.length > 0 && !/^\d{4}$/.test(cardNumber)}
                  helperText={
                    cardNumber.length > 0 && !/^\d{4}$/.test(cardNumber)
                      ? "Must be exactly 4 numeric digits"
                      : "Enter only the last 4 digits of the credit card"
                  }
                  inputProps={{ maxLength: 4, minLength: 4, inputMode: "numeric", pattern: "[0-9]{4}" }}
                />
                <TextField
                  fullWidth
                  required
                  label="Registered Mobile Number"
                  placeholder="Enter 10-digit mobile number"
                  value={mobileNo}
                  onChange={(e) => setMobileNo(e.target.value.replace(/\D/g, "").slice(0, 10))}
                  onPaste={(e) => {
                    e.preventDefault();
                    const digits = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, 10);
                    setMobileNo(digits);
                  }}
                  error={mobileNo.length > 0 && !/^\d{10}$/.test(mobileNo)}
                  helperText={
                    mobileNo.length > 0 && !/^\d{10}$/.test(mobileNo)
                      ? "Must be a valid 10-digit mobile number"
                      : undefined
                  }
                  inputProps={{ maxLength: 10, minLength: 10, inputMode: "numeric", pattern: "[0-9]{10}" }}
                />
                <Stack direction="row" spacing={1.5} justifyContent="flex-end">
                  <Button variant="outlined" onClick={() => setStep(0)}>Back</Button>
                  <Button
                    type="submit"
                    variant="contained"
                    disabled={fetchingBill || !/^\d{4}$/.test(cardNumber) || !/^\d{10}$/.test(mobileNo)}
                  >
                    {fetchingBill ? "Fetching Bill..." : "Fetch Bill"}
                  </Button>
                </Stack>
              </Stack>
            </Box>
          </CardContent>
        </Card>
      )}

      {/* Step 2: Bill Details */}
      {step === 2 && fetchedBill && (
        <Card variant="outlined" sx={{ borderRadius: 2.5, mb: 4, maxWidth: 740, mx: "auto" }}>
          <CardContent sx={{ p: 3 }}>
            <Typography variant="subtitle1" fontWeight={700} gutterBottom>
              Fetched Credit Card Bill Details
            </Typography>
            <Divider sx={{ my: 1.5 }} />
            <Grid container spacing={1.5}>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Biller</Typography><Typography fontWeight={700}>{fetchedBill.biller_name}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Masked Card</Typography><Typography fontWeight={700}>{fetchedBill.masked_card_number}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Customer Name</Typography><Typography>{fetchedBill.customer_name || "-"}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Bill Number</Typography><Typography>{fetchedBill.bill_number || "-"}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Bill Date</Typography><Typography>{fetchedBill.bill_date || "-"}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Due Date</Typography><Typography>{fetchedBill.due_date || "-"}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Outstanding Amount</Typography><Typography fontWeight={700}>{formatCurrency(fetchedBill.outstanding_amount)}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Minimum Amount Due</Typography><Typography fontWeight={700}>{formatCurrency(fetchedBill.min_amount_due)}</Typography></Grid>
            </Grid>
            <Stack direction="row" spacing={1.5} justifyContent="flex-end" sx={{ mt: 3 }}>
              <Button variant="outlined" onClick={() => setStep(1)}>Back</Button>
              <Button variant="contained" onClick={() => setStep(3)}>Proceed to Confirmation</Button>
            </Stack>
          </CardContent>
        </Card>
      )}

      {/* Step 3: Payment Confirmation */}
      {step === 3 && fetchedBill && (
        <Card variant="outlined" sx={{ borderRadius: 2.5, mb: 4, maxWidth: 740, mx: "auto" }}>
          <CardContent sx={{ p: 3 }}>
            <Typography variant="subtitle1" fontWeight={700} gutterBottom>
              Confirm Credit Card Bill Payment
            </Typography>
            <Divider sx={{ my: 1.5 }} />
            <Stack spacing={1.5}>
              {fetchedBill.is_variable_amount ? (
                <TextField
                  fullWidth
                  type="number"
                  label={`Bill Amount (Allowed: ₹${fetchedBill.min_permissible_amount} – ₹${fetchedBill.max_permissible_amount})`}
                  value={payAmount}
                  onChange={(e) => setPayAmount(e.target.value)}
                />
              ) : (
                <Stack direction="row" justifyContent="space-between">
                  <Typography>Bill Amount (Fixed by BBPS)</Typography>
                  <Typography fontWeight={700}>{formatCurrency(fetchedBill.bill_amount)}</Typography>
                </Stack>
              )}
              <Stack direction="row" justifyContent="space-between">
                <Typography>Service Charge / MDR</Typography>
                <Typography>{formatCurrency(fetchedBill.service_charge)}</Typography>
              </Stack>
              <Stack direction="row" justifyContent="space-between">
                <Typography>GST on Service Charge</Typography>
                <Typography>{formatCurrency(fetchedBill.gst_amount)}</Typography>
              </Stack>
              <Divider />
              <Stack direction="row" justifyContent="space-between">
                <Typography fontWeight={800}>Total Wallet Debit</Typography>
                <Typography fontWeight={800} color="primary.main">{formatCurrency(fetchedBill.total_debit)}</Typography>
              </Stack>
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2" color="text.secondary">Available Wallet Balance</Typography>
                <Typography variant="body2" fontWeight={700}>{formatCurrency(fetchedBill.available_wallet_balance)}</Typography>
              </Stack>
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2" color="text.secondary">Balance After Debit</Typography>
                <Typography variant="body2" fontWeight={700} color={fetchedBill.balance_after_debit < 0 ? "error.main" : "success.main"}>
                  {formatCurrency(fetchedBill.balance_after_debit)}
                </Typography>
              </Stack>
              <TextField
                fullWidth
                size="small"
                label="Customer PAN (Optional — for high-value payments)"
                value={customerPan}
                onChange={(e) => setCustomerPan(e.target.value.toUpperCase())}
              />
            </Stack>
            <Stack direction="row" spacing={1.5} justifyContent="flex-end" sx={{ mt: 3 }}>
              <Button variant="outlined" onClick={() => setStep(2)}>Back</Button>
              <Button
                variant="contained"
                color="primary"
                disabled={paying || fetchedBill.balance_after_debit < 0}
                onClick={handleConfirmAndPay}
              >
                {fetchedBill.balance_after_debit < 0 ? "Insufficient Wallet Balance" : "Confirm & Pay"}
              </Button>
            </Stack>
          </CardContent>
        </Card>
      )}

      {/* Step 4: Processing */}
      {step === 4 && (
        <Card variant="outlined" sx={{ borderRadius: 2.5, mb: 4, maxWidth: 600, mx: "auto", textAlign: "center", p: 4 }}>
          <CircularProgress sx={{ mb: 2 }} />
          <Typography variant="h6" fontWeight={700}>Processing Credit Card Bill Payment</Typography>
          <Typography variant="body2" color="text.secondary">
            Debiting wallet via CR/DR ledger and submitting payment to BBPS...
          </Typography>
        </Card>
      )}

      {/* Step 5: Final Receipt OR Pending/Failed Status Document */}
      {step === 5 && finalTxn && (
        <Card variant="outlined" sx={{ borderRadius: 2.5, mb: 4, maxWidth: 760, mx: "auto" }}>
          <CardContent sx={{ p: 3 }}>
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
              <Stack direction="row" spacing={1} alignItems="center">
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
                color={finalTxn.bbps_status === "SUCCESS" ? "success" : finalTxn.bbps_status === "PENDING" ? "warning" : "error"}
              />
            </Stack>

            <Divider sx={{ mb: 2 }} />

            <Grid container spacing={1.5}>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Order / Transaction ID</Typography><Typography fontWeight={700}>{finalTxn.order_id}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">BBPS Reference</Typography><Typography fontWeight={700}>{finalTxn.bbps_operator_id || finalTxn.bbps_txn_id || "-"}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Biller</Typography><Typography>{finalTxn.biller_name}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Masked Card</Typography><Typography>{finalTxn.masked_card_number}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Bill Amount</Typography><Typography>{formatCurrency(finalTxn.bill_amount)}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Service Charge + GST</Typography><Typography>{formatCurrency(finalTxn.service_charge + finalTxn.gst_amount)}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Total Debited</Typography><Typography fontWeight={800}>{formatCurrency(finalTxn.total_debit)}</Typography></Grid>
              <Grid size={{ xs: 6 }}><Typography variant="caption" color="text.secondary">Wallet Debit Ref</Typography><Typography>{finalTxn.wallet_debit_txn_id || "-"}</Typography></Grid>
              {finalTxn.reversal_status === "REVERSED" && (
                <Grid size={{ xs: 12 }}>
                  <Alert severity="info">
                    Reversal Completed: <strong>{finalTxn.reversal_txn_id}</strong> — Exact Amount Refunded:{" "}
                    <strong>{formatCurrency(finalTxn.reversal_amount)}</strong>
                  </Alert>
                </Grid>
              )}
            </Grid>

            <Stack direction="row" spacing={1.5} sx={{ mt: 3 }}>
              {finalTxn.bbps_status === "PENDING" && (
                <Button variant="contained" color="warning" disabled={checkingStatus} onClick={() => handleCheckStatus(finalTxn.order_id)}>
                  {checkingStatus ? "Checking..." : "Check BBPS Status"}
                </Button>
              )}
              <Button variant="outlined" startIcon={<PrintRoundedIcon />} onClick={handlePrintReceipt}>
                {finalTxn.bbps_status === "SUCCESS" ? "Print / Download PDF" : "Print Status Document"}
              </Button>
              <Button variant="outlined" startIcon={<ShareRoundedIcon />} onClick={handleShareReceipt}>
                Share
              </Button>
            </Stack>
          </CardContent>
        </Card>
      )}

      {/* Transaction History */}
      <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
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
                  <TableRow><TableCell colSpan={7} align="center"><CircularProgress size={22} /></TableCell></TableRow>
                ) : history.length === 0 ? (
                  <TableRow><TableCell colSpan={7} align="center">No transactions yet.</TableCell></TableRow>
                ) : (
                  history.map((h) => (
                    <TableRow key={h.order_id} hover>
                      <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>{h.order_id}</TableCell>
                      <TableCell>{h.biller_name}</TableCell>
                      <TableCell>{h.masked_card_number}</TableCell>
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
                            <Button size="small" onClick={() => handleCheckStatus(h.order_id)}>Check Status</Button>
                          )}
                          <Button size="small" onClick={() => { setFinalTxn(h); setStep(5); }}>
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
