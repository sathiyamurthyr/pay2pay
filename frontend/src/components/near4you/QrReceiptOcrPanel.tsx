"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  Grid,
  IconButton,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import CloudUploadRoundedIcon from "@mui/icons-material/CloudUploadRounded";
import ZoomInRoundedIcon from "@mui/icons-material/ZoomInRounded";
import ZoomOutRoundedIcon from "@mui/icons-material/ZoomOutRounded";
import RotateRightRoundedIcon from "@mui/icons-material/RotateRightRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import SwapHorizRoundedIcon from "@mui/icons-material/SwapHorizRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import VisibilityRoundedIcon from "@mui/icons-material/VisibilityRounded";
import DocumentScannerRoundedIcon from "@mui/icons-material/DocumentScannerRounded";
import apiClient from "@/lib/api";

const RECEIPT_FIELD_META: {
  key: string;
  label: string;
  highlight?: boolean;
}[] = [
  { key: "amount", label: "Amount (INR)", highlight: true },
  { key: "utr_number", label: "UTR / RRN / Reference No", highlight: true },
  { key: "transaction_id", label: "Transaction ID", highlight: true },
  { key: "upi_id", label: "UPI ID (VPA)", highlight: true },
  { key: "payment_date", label: "Payment Date", highlight: true },
  { key: "payment_time", label: "Payment Time", highlight: true },
  { key: "payer_name", label: "Payer Name", highlight: true },
  { key: "payee_name", label: "Payee Name", highlight: true },
  { key: "payment_status", label: "Payment Status" },
  { key: "bank_name", label: "Bank Name" },
  { key: "payment_method", label: "Payment Method" },
  { key: "remarks", label: "Remarks" },
];

export default function QrReceiptOcrPanel() {
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [isPdf, setIsPdf] = useState(false);

  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);

  const [extracting, setExtracting] = useState(false);
  const [ocrData, setOcrData] = useState<Record<string, any> | null>(null);
  const [confidenceScores, setConfidenceScores] = useState<Record<string, number>>({});
  const [confirmedData, setConfirmedData] = useState<Record<string, string>>({});

  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const [submissions, setSubmissions] = useState<any[]>([]);
  const [loadingList, setLoadingList] = useState(false);

  const [viewerBlobUrl, setViewerBlobUrl] = useState<string>("");
  const [viewerMime, setViewerMime] = useState<string>("");
  const [viewerTitle, setViewerTitle] = useState<string>("");

  const loadSubmissions = useCallback(async () => {
    try {
      setLoadingList(true);
      const res = await apiClient.get("/api/v1/unisus/receipts");
      setSubmissions(res.data?.items || []);
    } catch {
      // silent
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    loadSubmissions();
  }, [loadSubmissions]);

  const resetWorkflow = () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(null);
    setPreviewUrl("");
    setIsPdf(false);
    setZoom(1);
    setRotation(0);
    setOcrData(null);
    setConfidenceScores({});
    setConfirmedData({});
    setConfirmOpen(false);
  };

  const processFile = async (file: File) => {
    setFeedback(null);
    const ext = file.name.split(".").pop()?.toLowerCase() || "";
    if (!["jpg", "jpeg", "png", "pdf"].includes(ext)) {
      setFeedback({ type: "error", text: "Unsupported file format. Please upload JPG, JPEG, PNG, or PDF." });
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      setFeedback({ type: "error", text: "File size exceeds 10 MB limit." });
      return;
    }

    if (previewUrl) URL.revokeObjectURL(previewUrl);
    const objUrl = URL.createObjectURL(file);
    setSelectedFile(file);
    setPreviewUrl(objUrl);
    setIsPdf(ext === "pdf" || file.type === "application/pdf");
    setZoom(1);
    setRotation(0);

    try {
      setExtracting(true);
      const form = new FormData();
      form.append("file", file);
      const res = await apiClient.post("/api/v1/unisus/receipts/ocr-extract", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      const extracted = res.data?.ocr_data || {};
      const scores = res.data?.confidence_scores || {};
      setOcrData(extracted);
      setConfidenceScores(scores);

      const initialConfirmed: Record<string, string> = {};
      RECEIPT_FIELD_META.forEach(({ key }) => {
        initialConfirmed[key] = extracted[key] || "Not Detected";
      });
      setConfirmedData(initialConfirmed);
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "OCR extraction failed. You can still enter details manually.",
      });
      const blank: Record<string, string> = {};
      RECEIPT_FIELD_META.forEach(({ key }) => {
        blank[key] = "Not Detected";
      });
      setOcrData(blank);
      setConfirmedData(blank);
    } finally {
      setExtracting(false);
    }
  };

  const handleDownloadOriginal = () => {
    if (!previewUrl || !selectedFile) return;
    const a = document.createElement("a");
    a.href = previewUrl;
    a.download = selectedFile.name;
    a.click();
  };

  const handleConfirmSubmit = async () => {
    if (!selectedFile || !ocrData) return;
    try {
      setSubmitting(true);
      setFeedback(null);
      const form = new FormData();
      form.append("file", selectedFile);
      form.append("ocr_data_json", JSON.stringify(ocrData));
      form.append("confidence_scores_json", JSON.stringify(confidenceScores));
      form.append("confirmed_data_json", JSON.stringify(confirmedData));

      const res = await apiClient.post("/api/v1/unisus/receipts/submit", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setFeedback({
        type: "success",
        text: `${res.data?.msg || "Submitted!"} Reference: ${res.data?.submission?.submission_ref}`,
      });
      resetWorkflow();
      await loadSubmissions();
    } catch (err: any) {
      setConfirmOpen(false);
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to submit receipt.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleViewSecureReceipt = async (sub: any) => {
    try {
      const res = await apiClient.get(`/api/v1/unisus/receipts/${sub.submission_ref}/file`, {
        responseType: "blob",
      });
      const url = URL.createObjectURL(res.data);
      setViewerBlobUrl(url);
      setViewerMime(sub.receipt_mime_type || "");
      setViewerTitle(`${sub.submission_ref} — ${sub.receipt_filename}`);
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Unable to load receipt preview.",
      });
    }
  };

  return (
    <Box>
      {feedback && (
        <Alert severity={feedback.type} sx={{ mb: 2.5 }} onClose={() => setFeedback(null)}>
          {feedback.text}
        </Alert>
      )}

      {/* Drag & Drop Upload Area */}
      {!selectedFile && (
        <Paper
          variant="outlined"
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragActive(false);
            const f = e.dataTransfer.files?.[0];
            if (f) processFile(f);
          }}
          sx={{
            p: 5,
            textAlign: "center",
            borderStyle: "dashed",
            borderWidth: 2,
            borderColor: dragActive ? "primary.main" : "#cbd5e1",
            bgcolor: dragActive ? "#eff6ff" : "#f8fafc",
            borderRadius: 2.5,
            mb: 3,
          }}
        >
          <DocumentScannerRoundedIcon color="primary" sx={{ fontSize: 48, mb: 1 }} />
          <Typography variant="h6" fontWeight={700} gutterBottom>
            Upload QR / UPI Payment Receipt for OCR Extraction
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>
            Drag and drop a UPI payment screenshot, bank receipt, or transaction slip (JPG, JPEG, PNG, PDF — max 10 MB).
          </Typography>
          <Button component="label" variant="contained" startIcon={<CloudUploadRoundedIcon />}>
            Choose Receipt File
            <input
              type="file"
              hidden
              accept=".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) processFile(f);
              }}
            />
          </Button>
        </Paper>
      )}

      {/* Two-Column Preview + Editable OCR Details */}
      {selectedFile && (
        <Grid container spacing={3} sx={{ mb: 4 }}>
          {/* LEFT SIDE: Receipt Preview + Controls */}
          <Grid size={{ xs: 12, md: 5 }}>
            <Card variant="outlined" sx={{ borderRadius: 2.5, height: "100%" }}>
              <CardContent>
                <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
                  <Typography variant="subtitle1" fontWeight={700}>
                    Uploaded Receipt Preview
                  </Typography>
                  <Stack direction="row" spacing={0.5}>
                    {!isPdf && (
                      <>
                        <Tooltip title="Zoom Out">
                          <IconButton size="small" onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))}>
                            <ZoomOutRoundedIcon fontSize="small" />
                          </IconButton>
                        </Tooltip>
                        <Tooltip title="Zoom In">
                          <IconButton size="small" onClick={() => setZoom((z) => Math.min(2.5, z + 0.25))}>
                            <ZoomInRoundedIcon fontSize="small" />
                          </IconButton>
                        </Tooltip>
                        <Tooltip title="Rotate 90°">
                          <IconButton size="small" onClick={() => setRotation((r) => (r + 90) % 360)}>
                            <RotateRightRoundedIcon fontSize="small" />
                          </IconButton>
                        </Tooltip>
                      </>
                    )}
                    <Tooltip title="Download Original Receipt">
                      <IconButton size="small" onClick={handleDownloadOriginal}>
                        <DownloadRoundedIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  </Stack>
                </Stack>

                <Box
                  sx={{
                    height: 460,
                    overflow: "auto",
                    border: "1px solid #e2e8f0",
                    borderRadius: 2,
                    bgcolor: "#0f172a08",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    p: 1,
                  }}
                >
                  {isPdf ? (
                    <Box
                      component="iframe"
                      src={previewUrl}
                      title="Receipt PDF Preview"
                      sx={{ width: "100%", height: "100%", border: "none" }}
                    />
                  ) : (
                    <Box
                      component="img"
                      src={previewUrl}
                      alt="Uploaded Receipt"
                      sx={{
                        maxWidth: "100%",
                        maxHeight: "100%",
                        transform: `scale(${zoom}) rotate(${rotation}deg)`,
                        transition: "transform 0.2s ease",
                        objectFit: "contain",
                      }}
                    />
                  )}
                </Box>

                <Stack direction="row" spacing={1.5} sx={{ mt: 2 }}>
                  <Button
                    component="label"
                    variant="outlined"
                    size="small"
                    startIcon={<SwapHorizRoundedIcon />}
                    fullWidth
                  >
                    Replace Receipt
                    <input
                      type="file"
                      hidden
                      accept=".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) processFile(f);
                      }}
                    />
                  </Button>
                  <Button variant="outlined" size="small" onClick={handleDownloadOriginal} startIcon={<DownloadRoundedIcon />} fullWidth>
                    Download
                  </Button>
                </Stack>
              </CardContent>
            </Card>
          </Grid>

          {/* RIGHT SIDE: OCR Extracted Editable Fields */}
          <Grid size={{ xs: 12, md: 7 }}>
            <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
              <CardContent>
                <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
                  <Box>
                    <Typography variant="subtitle1" fontWeight={700}>
                      OCR Extracted Transaction Details
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      Review and edit any field if needed. OCR does not mark a payment as verified.
                    </Typography>
                  </Box>
                  {confidenceScores.overall !== undefined && (
                    <Chip
                      size="small"
                      color={confidenceScores.overall >= 70 ? "success" : "warning"}
                      label={`Overall OCR Confidence: ${confidenceScores.overall}%`}
                    />
                  )}
                </Stack>

                {extracting ? (
                  <Box sx={{ py: 8, textAlign: "center" }}>
                    <CircularProgress />
                    <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>
                      Extracting receipt fields with OCR...
                    </Typography>
                  </Box>
                ) : (
                  <>
                    <Grid container spacing={2}>
                      {RECEIPT_FIELD_META.map(({ key, label, highlight }) => {
                        const val = confirmedData[key] ?? "Not Detected";
                        const conf = confidenceScores[key] ?? 0;
                        const detected = val && val !== "Not Detected";
                        return (
                          <Grid key={key} size={{ xs: 12, sm: 6 }}>
                            <TextField
                              fullWidth
                              size="small"
                              label={label}
                              value={val}
                              onChange={(e) =>
                                setConfirmedData((prev) => ({ ...prev, [key]: e.target.value }))
                              }
                              sx={
                                highlight
                                  ? { "& .MuiOutlinedInput-root": { bgcolor: detected ? "#f0f9ff" : "#fffbeb" } }
                                  : undefined
                              }
                              helperText={
                                detected
                                  ? `OCR Confidence: ${conf}%`
                                  : "Not Detected by OCR — verify or enter manually"
                              }
                            />
                          </Grid>
                        );
                      })}
                    </Grid>

                    <Divider sx={{ my: 2.5 }} />

                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} justifyContent="flex-end">
                      <Button variant="outlined" color="inherit" onClick={resetWorkflow}>
                        Cancel
                      </Button>
                      <Button
                        variant="contained"
                        color="primary"
                        startIcon={<CheckCircleRoundedIcon />}
                        onClick={() => setConfirmOpen(true)}
                      >
                        Review &amp; Confirm Details
                      </Button>
                    </Stack>
                  </>
                )}
              </CardContent>
            </Card>
          </Grid>
        </Grid>
      )}

      {/* Submission History */}
      <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
        <CardContent>
          <Typography variant="subtitle1" fontWeight={700} gutterBottom>
            Receipt OCR Submission History
          </Typography>
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Submission Ref</TableCell>
                  <TableCell>Date</TableCell>
                  <TableCell>UTR Number</TableCell>
                  <TableCell>Transaction ID</TableCell>
                  <TableCell align="right">Amount</TableCell>
                  <TableCell>Verification Status</TableCell>
                  <TableCell>Admin Remarks</TableCell>
                  <TableCell align="right">Receipt</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {loadingList ? (
                  <TableRow>
                    <TableCell colSpan={8} align="center" sx={{ py: 3 }}>
                      <CircularProgress size={22} />
                    </TableCell>
                  </TableRow>
                ) : submissions.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={8} align="center" sx={{ py: 3 }}>
                      <Typography variant="body2" color="text.secondary">
                        No receipt OCR submissions yet.
                      </Typography>
                    </TableCell>
                  </TableRow>
                ) : (
                  submissions.map((s) => {
                    const st = s.verification_status;
                    const color = st === "VERIFIED" ? "success" : st === "REJECTED" ? "error" : "warning";
                    return (
                      <TableRow key={s.submission_ref} hover>
                        <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>{s.submission_ref}</TableCell>
                        <TableCell>{s.created_date ? new Date(s.created_date).toLocaleString("en-IN") : "-"}</TableCell>
                        <TableCell sx={{ fontFamily: "monospace" }}>{s.confirmed_utr_number || "Not Detected"}</TableCell>
                        <TableCell sx={{ fontFamily: "monospace" }}>{s.confirmed_transaction_id || "Not Detected"}</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>
                          ₹{Number(s.confirmed_amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </TableCell>
                        <TableCell>
                          <Chip size="small" label={st.replace("_", " ")} color={color} />
                        </TableCell>
                        <TableCell>{s.admin_remarks || "-"}</TableCell>
                        <TableCell align="right">
                          <Button size="small" startIcon={<VisibilityRoundedIcon />} onClick={() => handleViewSecureReceipt(s)}>
                            View
                          </Button>
                        </TableCell>
                      </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </CardContent>
      </Card>

      {/* Final Confirmation Dialog */}
      <Dialog open={confirmOpen} onClose={() => setConfirmOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>Confirm QR Receipt Submission</DialogTitle>
        <DialogContent dividers>
          <Alert severity="info" sx={{ mb: 2 }}>
            Please verify all details below. After submission, status will be <strong>Pending Verification</strong> until verified by Near4You Admin / bank records.
          </Alert>
          <Stack spacing={1}>
            {RECEIPT_FIELD_META.filter((f) => f.highlight).map(({ key, label }) => (
              <Stack key={key} direction="row" justifyContent="space-between">
                <Typography variant="body2" color="text.secondary">{label}</Typography>
                <Typography variant="body2" fontWeight={700}>{confirmedData[key] || "Not Detected"}</Typography>
              </Stack>
            ))}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={resetWorkflow} color="inherit">Re-upload</Button>
          <Button onClick={() => setConfirmOpen(false)}>Edit Details</Button>
          <Button variant="contained" onClick={handleConfirmSubmit} disabled={submitting}>
            {submitting ? "Submitting..." : "Confirm and Submit"}
          </Button>
        </DialogActions>
      </Dialog>

      {/* Secure Receipt Viewer Dialog */}
      <Dialog
        open={Boolean(viewerBlobUrl)}
        onClose={() => {
          if (viewerBlobUrl) URL.revokeObjectURL(viewerBlobUrl);
          setViewerBlobUrl("");
        }}
        maxWidth="md"
        fullWidth
      >
        <DialogTitle>{viewerTitle}</DialogTitle>
        <DialogContent dividers sx={{ height: 520, display: "flex", justifyContent: "center", alignItems: "center" }}>
          {viewerMime.includes("pdf") ? (
            <Box component="iframe" src={viewerBlobUrl} sx={{ width: "100%", height: "100%", border: "none" }} />
          ) : (
            <Box component="img" src={viewerBlobUrl} alt={viewerTitle} sx={{ maxWidth: "100%", maxHeight: "100%", objectFit: "contain" }} />
          )}
        </DialogContent>
        <DialogActions>
          <Button
            onClick={() => {
              if (viewerBlobUrl) URL.revokeObjectURL(viewerBlobUrl);
              setViewerBlobUrl("");
            }}
          >
            Close
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
