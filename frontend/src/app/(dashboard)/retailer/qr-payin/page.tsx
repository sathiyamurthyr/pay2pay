"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { AlertBanner } from "@/components/common/AlertBanner";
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
  MenuItem,
  Paper,
  Stack,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import QrCode2RoundedIcon from "@mui/icons-material/QrCode2Rounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import CloudUploadRoundedIcon from "@mui/icons-material/CloudUploadRounded";
import ZoomInRoundedIcon from "@mui/icons-material/ZoomInRounded";
import ZoomOutRoundedIcon from "@mui/icons-material/ZoomOutRounded";
import RotateRightRoundedIcon from "@mui/icons-material/RotateRightRounded";
import DeleteOutlineRoundedIcon from "@mui/icons-material/DeleteOutlineRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import PendingActionsRoundedIcon from "@mui/icons-material/PendingActionsRounded";
import ErrorOutlineRoundedIcon from "@mui/icons-material/ErrorOutlineRounded";
import SendRoundedIcon from "@mui/icons-material/SendRounded";
import WarningAmberRoundedIcon from "@mui/icons-material/WarningAmberRounded";
import apiClient from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import QrReceiptOcrPanel from "@/components/near4you/QrReceiptOcrPanel";
import {
  isQrTerminalDown,
  resolveQrImageSrc,
  type UnisusQrTerminal,
} from "@/lib/unisus-qr";

type UnisusQr = UnisusQrTerminal;

interface MdrPreview {
  gross_amount: number;
  mdr_percent: number;
  mdr_fixed: number;
  mdr_amount: number;
  gst_percent: number;
  gst_amount: number;
  total_charges: number;
  net_amount: number;
  is_enabled: boolean;
}

interface PaymentRequestItem {
  id: number;
  topup_request_id: number;
  unisus_payment_request_id: number | null;
  reference_no: string;
  qr_id: number;
  amount: number;
  mdr_percent?: number;
  mdr_fixed?: number;
  mdr_amount?: number;
  gst_percent?: number;
  gst_amount?: number;
  total_charges?: number;
  net_amount?: number;
  status: string;
  admin_remark?: string | null;
  created_date?: string | null;
}

const NEAR4YOU_COMPANY_ID = "c1111111-1111-1111-1111-111111111111";

const formatCurrency = (val?: number | null) =>
  `₹${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export default function Near4YouQrPayinPage() {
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

  const [mainTab, setMainTab] = useState(0);
  const [qrs, setQrs] = useState<UnisusQr[]>([]);
  const [selectedQrId, setSelectedQrId] = useState<string>("");
  const [loadingQrs, setLoadingQrs] = useState(false);
  const [partnerQrDown, setPartnerQrDown] = useState(false);
  const [brokenQrIds, setBrokenQrIds] = useState<Record<string, boolean>>({});

  const [amount, setAmount] = useState<string>("");
  const [referenceNo, setReferenceNo] = useState<string>("");
  const [upiId, setUpiId] = useState<string>("");
  const [dateTime, setDateTime] = useState<string>("");
  const [bankInfo, setBankInfo] = useState<string>("");
  const [note, setNote] = useState<string>("");
  const [receiptBase64, setReceiptBase64] = useState<string>("");
  const [receiptFileName, setReceiptFileName] = useState<string>("");
  const [receiptIsPdf, setReceiptIsPdf] = useState(false);
  const [receiptZoom, setReceiptZoom] = useState(1);
  const [receiptRotate, setReceiptRotate] = useState(0);
  const [ocrLoading, setOcrLoading] = useState(false);
  const [ocrStatusText, setOcrStatusText] = useState<string>("");

  const [mdrPreview, setMdrPreview] = useState<MdrPreview | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [requests, setRequests] = useState<PaymentRequestItem[]>([]);
  const [loadingRequests, setLoadingRequests] = useState(false);

  const loadQrs = useCallback(async () => {
    if (!isNear4You) return;
    try {
      setLoadingQrs(true);
      const res = await apiClient.get("/api/v1/unisus/qrs");
      const rawList: UnisusQr[] = res.data?.data?.qrs || [];
      const usableList = rawList.filter((q) => !isQrTerminalDown(q));
      const isDown = Boolean(res.data?.partner_qr_down ?? res.data?.data?.partner_qr_down) ||
        (rawList.length > 0 && usableList.length === 0);
      setPartnerQrDown(isDown);
      setQrs(usableList);
      setBrokenQrIds({});
      if (usableList.length > 0) {
        const def = usableList.find((q) => q.is_default_qr) || usableList[0];
        setSelectedQrId(String(def.qr_id));
      } else {
        setSelectedQrId("");
      }
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Unable to load QR codes.",
      });
    } finally {
      setLoadingQrs(false);
    }
  }, [isNear4You]);

  const loadRequests = useCallback(async () => {
    if (!isNear4You) return;
    try {
      setLoadingRequests(true);
      const params: Record<string, string> = {};
      if (statusFilter !== "ALL") {
        params.status_filter = statusFilter;
      }
      const res = await apiClient.get("/api/v1/unisus/payment-requests", { params });
      setRequests(res.data?.items || []);
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Unable to load QR payment history.",
      });
    } finally {
      setLoadingRequests(false);
    }
  }, [isNear4You, statusFilter]);

  useEffect(() => {
    loadQrs();
  }, [loadQrs]);

  useEffect(() => {
    loadRequests();
  }, [loadRequests]);

  useEffect(() => {
    if (!isNear4You) return;
    const numericAmount = parseFloat(amount);
    if (!numericAmount || numericAmount <= 0) {
      setMdrPreview(null);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        setLoadingPreview(true);
        const res = await apiClient.get("/api/v1/unisus/mdr-preview", {
          params: { amount: numericAmount },
        });
        setMdrPreview(res.data);
      } catch {
        setMdrPreview(null);
      } finally {
        setLoadingPreview(false);
      }
    }, 300);
    return () => clearTimeout(timer);
  }, [amount, isNear4You]);

  const activeQr = useMemo(
    () => qrs.find((q) => q.qr_id === selectedQrId) || qrs[0] || null,
    [qrs, selectedQrId]
  );

  const qrImageSrc = useMemo(() => {
    if (!activeQr || brokenQrIds[activeQr.qr_id]) return "";
    return resolveQrImageSrc(activeQr);
  }, [activeQr, brokenQrIds]);

  const handleDownloadQr = () => {
    if (!qrImageSrc) return;
    const a = document.createElement("a");
    a.href = qrImageSrc;
    a.download = `near4you-qr-${activeQr?.qr_id || "payin"}.png`;
    a.click();
  };

  const handleReceiptChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setReceiptFileName(file.name);
    setReceiptIsPdf(file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf"));
    setReceiptZoom(1);
    setReceiptRotate(0);
    setOcrStatusText("");
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setReceiptBase64(reader.result);
      }
    };
    reader.readAsDataURL(file);

    try {
      setOcrLoading(true);
      const form = new FormData();
      form.append("file", file);
      const res = await apiClient.post("/api/v1/unisus/receipts/ocr-extract", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      const d = res.data?.ocr_data || {};
      const tid =
        (d.utr_number && d.utr_number !== "Not Detected" ? d.utr_number : "") ||
        (d.transaction_id && d.transaction_id !== "Not Detected" ? d.transaction_id : "");
      if (tid) setReferenceNo(tid);
      if (d.amount && d.amount !== "Not Detected") setAmount(String(d.amount));
      setUpiId(d.upi_id && d.upi_id !== "Not Detected" ? d.upi_id : "Not Detected");

      const dtParts = [d.payment_date, d.payment_time].filter((x) => x && x !== "Not Detected");
      setDateTime(dtParts.length > 0 ? dtParts.join(" ") : "Not Detected");

      const bankParts = [d.bank_name, d.payment_method].filter((x) => x && x !== "Not Detected");
      setBankInfo(bankParts.length > 0 ? bankParts.join(" • ") : "Not Detected");

      const conf = res.data?.confidence_scores?.overall ?? 0;
      setOcrStatusText(`OCR extracted (${conf}% confidence). Please review fields below.`);
    } catch {
      setOcrStatusText("OCR could not auto-read this file. Please verify/enter fields manually.");
    } finally {
      setOcrLoading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFeedback(null);

    const numericAmount = parseFloat(amount);
    if (!numericAmount || numericAmount <= 0) {
      setFeedback({ type: "error", text: "Enter a valid deposit amount." });
      return;
    }
    if (!referenceNo || referenceNo.trim().length < 4) {
      setFeedback({ type: "error", text: "Enter a valid UTR / Reference Number (min 4 characters)." });
      return;
    }
    if (!selectedQrId) {
      setFeedback({ type: "error", text: "Select a QR code first." });
      return;
    }
    if (!receiptBase64) {
      setFeedback({ type: "error", text: "Please upload the payment screenshot / receipt." });
      return;
    }

    try {
      setSubmitting(true);
      const res = await apiClient.post("/api/v1/unisus/submit-payment-request", {
        amount: numericAmount,
        reference_no: referenceNo.trim(),
        qr_id: String(selectedQrId),
        receipt_image: receiptBase64,
        note: note.trim(),
      });
      setFeedback({
        type: "success",
        text: res.data?.msg || "QR payment request submitted successfully.",
      });
      setAmount("");
      setReferenceNo("");
      setUpiId("");
      setDateTime("");
      setBankInfo("");
      setNote("");
      setReceiptBase64("");
      setReceiptFileName("");
      setOcrStatusText("");
      setMdrPreview(null);
      await loadRequests();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to submit QR payment request.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  if (!isNear4You) {
    return (
      <Box sx={{ p: 3, maxWidth: 820, mx: "auto" }}>
        <AlertBanner
          severity="error"
          title="Access Restricted"
          message="QR Payin is enabled exclusively for Near4You retailers."
        />
      </Box>
    );
  }

  return (
    <Box sx={{ p: { xs: 2, md: 3 }, maxWidth: 1320, mx: "auto" }}>
      <Stack
        direction={{ xs: "column", sm: "row" }}
        justifyContent="space-between"
        alignItems={{ xs: "flex-start", sm: "center" }}
        spacing={2}
        sx={{ mb: 3 }}
      >
        <Box>
          <Stack direction="row" spacing={1.2} alignItems="center">
            <QrCode2RoundedIcon color="primary" fontSize="large" />
            <Typography variant="h5" fontWeight={700}>
              Near4You QR Payin
            </Typography>
            <Chip label="UNISUSPAY QR" size="small" color="primary" variant="outlined" />
          </Stack>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Scan the official Near4You UPI QR code, complete payment, and submit your UTR & receipt for wallet credit.
          </Typography>
        </Box>

        <Button
          variant="outlined"
          startIcon={<RefreshRoundedIcon />}
          onClick={() => {
            loadQrs();
            loadRequests();
          }}
        >
          Refresh
        </Button>
      </Stack>

      {feedback && (
        <AlertBanner
          severity={feedback.type}
          message={feedback.text}
          sx={{ mb: 2.5 }}
          onClose={() => setFeedback(null)}
        />
      )}

      <Paper variant="outlined" sx={{ mb: 3, borderRadius: 2 }}>
        <Tabs value={mainTab} onChange={(_, v) => setMainTab(v)} sx={{ px: 2 }}>
          <Tab label="QR Payin & Payment Submit" />
          <Tab label="Receipt Upload & OCR Verification" />
        </Tabs>
      </Paper>

      {mainTab === 1 ? (
        <QrReceiptOcrPanel />
      ) : (
      <Grid container spacing={3}>
        {/* Left Column: QR Display */}
        <Grid size={{ xs: 12, md: 5 }}>
          <Card variant="outlined" sx={{ height: "100%", borderRadius: 2.5 }}>
            <CardContent sx={{ p: 3 }}>
              <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                1. Scan &amp; Pay via UPI QR
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
                Scan using any UPI app (PhonePe, Google Pay, Paytm, BHIM) and note down your 12-digit UTR number.
              </Typography>

              {qrs.length > 1 && (
                <TextField
                  select
                  fullWidth
                  size="small"
                  label="Select QR Terminal"
                  value={selectedQrId}
                  onChange={(e) => setSelectedQrId(String(e.target.value))}
                  sx={{ mb: 2 }}
                >
                  {qrs.map((q) => (
                    <MenuItem key={q.qr_id} value={q.qr_id}>
                      {q.title || `QR #${q.qr_id}`}
                    </MenuItem>
                  ))}
                </TextField>
              )}

              <Paper
                variant="outlined"
                sx={{
                  p: 3,
                  borderRadius: 2,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  justifyContent: "center",
                  minHeight: 290,
                  bgcolor: "#f8fafc",
                }}
              >
                {loadingQrs ? (
                  <CircularProgress />
                ) : qrImageSrc ? (
                  <>
                    <Box
                      component="img"
                      src={qrImageSrc}
                      alt={activeQr?.title || "Near4You Payment QR"}
                      onError={() => {
                        if (activeQr?.qr_id) {
                          setBrokenQrIds((prev) => ({ ...prev, [activeQr.qr_id]: true }));
                        }
                      }}
                      sx={{
                        width: 220,
                        height: 220,
                        objectFit: "contain",
                        borderRadius: 1.5,
                        border: "1px solid #e2e8f0",
                        bgcolor: "#fff",
                        p: 1,
                      }}
                    />
                    <Typography variant="subtitle2" fontWeight={700} sx={{ mt: 1.5 }}>
                      {activeQr?.title || `QR Terminal #${activeQr?.qr_id}`}
                    </Typography>
                    <Button
                      size="small"
                      variant="outlined"
                      startIcon={<DownloadRoundedIcon />}
                      onClick={handleDownloadQr}
                      sx={{ mt: 1.5 }}
                    >
                      Download QR
                    </Button>
                  </>
                ) : partnerQrDown ? (
                  <Stack spacing={1} alignItems="center" sx={{ textAlign: "center", px: 2 }}>
                    <WarningAmberRoundedIcon color="warning" sx={{ fontSize: 40 }} />
                    <Typography variant="subtitle2" fontWeight={700} color="warning.dark">
                      Partner QR Gateway Temporarily Down
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      UnisusPay reported QR terminal status as QR DOWN. Please wait a few minutes or contact Near4You Admin.
                    </Typography>
                  </Stack>
                ) : (
                  <Typography variant="body2" color="text.secondary">
                    No active QR terminal available. Contact Near4You Admin.
                  </Typography>
                )}
              </Paper>
            </CardContent>
          </Card>
        </Grid>

        {/* Right Column: Submit Payment Request + MDR Preview */}
        <Grid size={{ xs: 12, md: 7 }}>
          <Card variant="outlined" sx={{ height: "100%", borderRadius: 2.5 }}>
            <CardContent sx={{ p: 3 }}>
              <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                2. Submit Payment Proof &amp; UTR
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>
                1) Upload your payment slip to auto-read details via OCR, then verify TID/UTR, Amount, UPI ID, Date/Time, and Bank Info.
              </Typography>

              <Box component="form" onSubmit={handleSubmit}>
                <Grid container spacing={2}>
                  {/* 1. Upload Slip + OCR */}
                  <Grid size={{ xs: 12 }}>
                    <Button
                      component="label"
                      variant="outlined"
                      fullWidth
                      disabled={ocrLoading}
                      startIcon={ocrLoading ? <CircularProgress size={18} /> : <CloudUploadRoundedIcon />}
                      sx={{ py: 1.5, justifyContent: "flex-start" }}
                    >
                      {ocrLoading
                        ? "Reading slip with OCR..."
                        : receiptFileName
                        ? `Uploaded Slip: ${receiptFileName}`
                        : "1. Upload Payment Slip / Screenshot (Auto OCR) *"}
                      <input
                        type="file"
                        hidden
                        accept=".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf"
                        onChange={handleReceiptChange}
                      />
                    </Button>
                    {ocrStatusText && (
                      <Typography variant="caption" color="primary" sx={{ display: "block", mt: 0.75 }}>
                        {ocrStatusText}
                      </Typography>
                    )}

                    {receiptBase64 && (
                      <Paper
                        variant="outlined"
                        sx={{ mt: 1.5, p: 1.5, borderRadius: 2, bgcolor: "#f8fafc" }}
                      >
                        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
                          <Typography variant="caption" fontWeight={700} color="text.secondary">
                            Uploaded Slip Preview
                          </Typography>
                          <Stack direction="row" spacing={0.5}>
                            {!receiptIsPdf && (
                              <>
                                <Button
                                  size="small"
                                  onClick={() => setReceiptZoom((z) => Math.max(0.5, z - 0.25))}
                                  sx={{ minWidth: 32, px: 0.5 }}
                                >
                                  <ZoomOutRoundedIcon fontSize="small" />
                                </Button>
                                <Button
                                  size="small"
                                  onClick={() => setReceiptZoom((z) => Math.min(2.5, z + 0.25))}
                                  sx={{ minWidth: 32, px: 0.5 }}
                                >
                                  <ZoomInRoundedIcon fontSize="small" />
                                </Button>
                                <Button
                                  size="small"
                                  onClick={() => setReceiptRotate((r) => (r + 90) % 360)}
                                  sx={{ minWidth: 32, px: 0.5 }}
                                >
                                  <RotateRightRoundedIcon fontSize="small" />
                                </Button>
                              </>
                            )}
                            <Button
                              size="small"
                              color="error"
                              onClick={() => {
                                setReceiptBase64("");
                                setReceiptFileName("");
                                setOcrStatusText("");
                              }}
                              sx={{ minWidth: 32, px: 0.5 }}
                            >
                              <DeleteOutlineRoundedIcon fontSize="small" />
                            </Button>
                          </Stack>
                        </Stack>
                        <Box
                          sx={{
                            maxHeight: 260,
                            overflow: "auto",
                            display: "flex",
                            justifyContent: "center",
                            alignItems: "center",
                            bgcolor: "#fff",
                            border: "1px solid #e2e8f0",
                            borderRadius: 1.5,
                            p: 1,
                          }}
                        >
                          {receiptIsPdf ? (
                            <Box
                              component="iframe"
                              src={receiptBase64}
                              title="Slip PDF Preview"
                              sx={{ width: "100%", height: 240, border: "none" }}
                            />
                          ) : (
                            <Box
                              component="img"
                              src={receiptBase64}
                              alt="Uploaded Payment Slip"
                              sx={{
                                maxWidth: "100%",
                                maxHeight: 240,
                                objectFit: "contain",
                                transform: `scale(${receiptZoom}) rotate(${receiptRotate}deg)`,
                                transition: "transform 0.2s ease",
                              }}
                            />
                          )}
                        </Box>
                      </Paper>
                    )}
                  </Grid>

                  {/* 1b. Show TID / UTR */}
                  <Grid size={{ xs: 12, sm: 6 }}>
                    <TextField
                      fullWidth
                      required
                      label="TID / UTR / Reference No"
                      value={referenceNo}
                      onChange={(e) => setReferenceNo(e.target.value)}
                      placeholder="e.g. 432198765432"
                    />
                  </Grid>

                  {/* 2. Amount */}
                  <Grid size={{ xs: 12, sm: 6 }}>
                    <TextField
                      fullWidth
                      required
                      type="number"
                      label="2. Amount (INR)"
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                      inputProps={{ min: 1, step: "0.01" }}
                    />
                  </Grid>

                  {/* 3. UPI ID */}
                  <Grid size={{ xs: 12, sm: 6 }}>
                    <TextField
                      fullWidth
                      label="3. UPI ID"
                      value={upiId}
                      onChange={(e) => setUpiId(e.target.value)}
                      placeholder="Auto-detected or Not Detected"
                    />
                  </Grid>

                  {/* 4. Date & Time */}
                  <Grid size={{ xs: 12, sm: 6 }}>
                    <TextField
                      fullWidth
                      label="4. Date & Time"
                      value={dateTime}
                      onChange={(e) => setDateTime(e.target.value)}
                      placeholder="Auto-detected or Not Detected"
                    />
                  </Grid>

                  {/* 5. Bank Info */}
                  <Grid size={{ xs: 12 }}>
                    <TextField
                      fullWidth
                      label="5. Bank Info"
                      value={bankInfo}
                      onChange={(e) => setBankInfo(e.target.value)}
                      placeholder="Source bank / payment method"
                    />
                  </Grid>

                  {/* Live MDR Preview */}
                  {(loadingPreview || mdrPreview) && (
                    <Grid size={{ xs: 12 }}>
                      <Paper
                        variant="outlined"
                        sx={{ p: 2, borderRadius: 2, bgcolor: "#f0f9ff", borderColor: "#bae6fd" }}
                      >
                        {loadingPreview ? (
                          <Stack direction="row" spacing={1} alignItems="center">
                            <CircularProgress size={16} />
                            <Typography variant="caption">Calculating MDR &amp; Net Credit...</Typography>
                          </Stack>
                        ) : mdrPreview ? (
                          <Grid container spacing={1.5}>
                            <Grid size={{ xs: 6, sm: 3 }}>
                              <Typography variant="caption" color="text.secondary">
                                Gross Amount
                              </Typography>
                              <Typography variant="body2" fontWeight={700}>
                                {formatCurrency(mdrPreview.gross_amount)}
                              </Typography>
                            </Grid>
                            <Grid size={{ xs: 6, sm: 3 }}>
                              <Typography variant="caption" color="text.secondary">
                                MDR ({mdrPreview.mdr_percent}%{mdrPreview.mdr_fixed > 0 ? ` + ₹${mdrPreview.mdr_fixed}` : ""})
                              </Typography>
                              <Typography variant="body2" fontWeight={600}>
                                {formatCurrency(mdrPreview.mdr_amount)}
                              </Typography>
                            </Grid>
                            <Grid size={{ xs: 6, sm: 3 }}>
                              <Typography variant="caption" color="text.secondary">
                                GST ({mdrPreview.gst_percent}%)
                              </Typography>
                              <Typography variant="body2" fontWeight={600}>
                                {formatCurrency(mdrPreview.gst_amount)}
                              </Typography>
                            </Grid>
                            <Grid size={{ xs: 6, sm: 3 }}>
                              <Typography variant="caption" color="text.secondary">
                                Net Wallet Credit
                              </Typography>
                              <Typography variant="body2" fontWeight={800} color="success.main">
                                {formatCurrency(mdrPreview.net_amount)}
                              </Typography>
                            </Grid>
                          </Grid>
                        ) : null}
                      </Paper>
                    </Grid>
                  )}

                  <Grid size={{ xs: 12 }}>
                    <TextField
                      fullWidth
                      label="Note / Remarks (Optional)"
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder="Optional note for settlement team"
                    />
                  </Grid>

                  <Grid size={{ xs: 12 }}>
                    <Button
                      type="submit"
                      variant="contained"
                      size="large"
                      fullWidth
                      disabled={submitting || !selectedQrId}
                      startIcon={submitting ? <CircularProgress size={18} color="inherit" /> : <SendRoundedIcon />}
                    >
                      {submitting ? "Submitting Request..." : "Submit QR Payment Request"}
                    </Button>
                  </Grid>
                </Grid>
              </Box>
            </CardContent>
          </Card>
        </Grid>

        {/* Bottom Section: Transaction History */}
        <Grid size={{ xs: 12 }}>
          <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
            <CardContent sx={{ p: 3 }}>
              <Stack
                direction={{ xs: "column", sm: "row" }}
                justifyContent="space-between"
                alignItems={{ xs: "flex-start", sm: "center" }}
                spacing={2}
                sx={{ mb: 2 }}
              >
                <Typography variant="subtitle1" fontWeight={700}>
                  QR Payin Transaction History
                </Typography>

                <Tabs
                  value={statusFilter}
                  onChange={(_, v) => setStatusFilter(v)}
                  variant="scrollable"
                  scrollButtons="auto"
                >
                  <Tab value="ALL" label="All" />
                  <Tab value="PENDING" label="Pending" />
                  <Tab value="SUCCESS" label="Success" />
                  <Tab value="FAIL" label="Failed" />
                </Tabs>
              </Stack>

              <Divider sx={{ mb: 2 }} />

              <TableContainer>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Date</TableCell>
                      <TableCell>UTR / Reference No</TableCell>
                      <TableCell>Partner Req ID</TableCell>
                      <TableCell align="right">Gross Amount</TableCell>
                      <TableCell align="right">MDR + GST</TableCell>
                      <TableCell align="right">Net Credit</TableCell>
                      <TableCell>Status</TableCell>
                      <TableCell>Remarks</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {loadingRequests ? (
                      <TableRow>
                        <TableCell colSpan={8} align="center" sx={{ py: 4 }}>
                          <CircularProgress size={24} />
                        </TableCell>
                      </TableRow>
                    ) : requests.length === 0 ? (
                      <TableRow>
                        <TableCell colSpan={8} align="center" sx={{ py: 4 }}>
                          <Typography variant="body2" color="text.secondary">
                            No QR Payin transactions found.
                          </Typography>
                        </TableCell>
                      </TableRow>
                    ) : (
                      requests.map((tx) => {
                        const statusUpper = String(tx.status || "PENDING").toUpperCase();
                        const chipColor =
                          statusUpper === "SUCCESS"
                            ? "success"
                            : statusUpper === "FAIL" || statusUpper === "REJECTED"
                            ? "error"
                            : "warning";
                        const StatusIcon =
                          statusUpper === "SUCCESS"
                            ? CheckCircleRoundedIcon
                            : statusUpper === "FAIL" || statusUpper === "REJECTED"
                            ? ErrorOutlineRoundedIcon
                            : PendingActionsRoundedIcon;

                        return (
                          <TableRow key={tx.id} hover>
                            <TableCell>
                              {tx.created_date
                                ? new Date(tx.created_date).toLocaleString("en-IN")
                                : "-"}
                            </TableCell>
                            <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>
                              {tx.reference_no}
                            </TableCell>
                            <TableCell>{tx.unisus_payment_request_id || "-"}</TableCell>
                            <TableCell align="right">{formatCurrency(tx.amount)}</TableCell>
                            <TableCell align="right">
                              {formatCurrency(
                                tx.total_charges ?? Number(tx.mdr_amount || 0) + Number(tx.gst_amount || 0)
                              )}
                            </TableCell>
                            <TableCell align="right" sx={{ fontWeight: 700 }}>
                              {formatCurrency(tx.net_amount ?? tx.amount)}
                            </TableCell>
                            <TableCell>
                              <Chip
                                size="small"
                                color={chipColor}
                                icon={<StatusIcon fontSize="small" />}
                                label={statusUpper}
                              />
                            </TableCell>
                            <TableCell>{tx.admin_remark || "-"}</TableCell>
                          </TableRow>
                        );
                      })
                    )}
                  </TableBody>
                </Table>
              </TableContainer>
            </CardContent>
          </Card>
        </Grid>
      </Grid>
      )}
    </Box>
  );
}
