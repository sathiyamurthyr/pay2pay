"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Grid,
  IconButton,
  MenuItem,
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
import VisibilityRoundedIcon from "@mui/icons-material/VisibilityRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import CancelRoundedIcon from "@mui/icons-material/CancelRounded";
import ZoomInRoundedIcon from "@mui/icons-material/ZoomInRounded";
import ZoomOutRoundedIcon from "@mui/icons-material/ZoomOutRounded";
import RotateRightRoundedIcon from "@mui/icons-material/RotateRightRounded";
import apiClient from "@/lib/api";

const COMPARISON_FIELDS: { key: string; label: string }[] = [
  { key: "transaction_id", label: "Transaction ID" },
  { key: "utr_number", label: "UTR Number" },
  { key: "amount", label: "Amount (INR)" },
  { key: "upi_id", label: "UPI ID" },
  { key: "payer_name", label: "Payer Name" },
  { key: "payee_name", label: "Payee Name" },
  { key: "payment_date", label: "Payment Date" },
  { key: "payment_time", label: "Payment Time" },
  { key: "payment_status", label: "Payment Status" },
  { key: "bank_name", label: "Bank Name" },
  { key: "payment_method", label: "Payment Method" },
  { key: "remarks", label: "Remarks" },
];

export default function AdminQrReceiptReviewPanel() {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [minAmount, setMinAmount] = useState("");
  const [maxAmount, setMaxAmount] = useState("");

  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const [selected, setSelected] = useState<any | null>(null);
  const [receiptUrl, setReceiptUrl] = useState("");
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [adminRemarks, setAdminRemarks] = useState("");
  const [linkRef, setLinkRef] = useState("");
  const [acting, setActing] = useState(false);

  const loadReceipts = useCallback(async () => {
    try {
      setLoading(true);
      const params: Record<string, string> = {};
      if (search.trim()) params.search = search.trim();
      if (statusFilter !== "ALL") params.status = statusFilter;
      if (dateFrom) params.date_from = dateFrom;
      if (dateTo) params.date_to = dateTo;
      if (minAmount) params.min_amount = minAmount;
      if (maxAmount) params.max_amount = maxAmount;
      const res = await apiClient.get("/api/v1/unisus/admin/receipts", { params });
      setItems(res.data?.items || []);
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to load receipt submissions.",
      });
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, dateFrom, dateTo, minAmount, maxAmount]);

  useEffect(() => {
    loadReceipts();
  }, [loadReceipts]);

  const openReview = async (row: any) => {
    setSelected(row);
    setAdminRemarks(row.admin_remarks || "");
    setLinkRef(row.confirmed_utr_number || row.confirmed_transaction_id || "");
    setZoom(1);
    setRotation(0);
    if (receiptUrl) URL.revokeObjectURL(receiptUrl);
    setReceiptUrl("");
    try {
      const res = await apiClient.get(`/api/v1/unisus/receipts/${row.submission_ref}/file`, {
        responseType: "blob",
      });
      setReceiptUrl(URL.createObjectURL(res.data));
    } catch {
      setReceiptUrl("");
    }
  };

  const closeReview = () => {
    if (receiptUrl) URL.revokeObjectURL(receiptUrl);
    setReceiptUrl("");
    setSelected(null);
  };

  const handleVerifyAction = async (action: "VERIFIED" | "REJECTED") => {
    if (!selected) return;
    if (action === "REJECTED" && !adminRemarks.trim()) {
      setFeedback({ type: "error", text: "Please enter rejection remarks before rejecting." });
      return;
    }
    try {
      setActing(true);
      const res = await apiClient.post(`/api/v1/unisus/admin/receipts/${selected.submission_ref}/verify`, {
        action,
        admin_remarks: adminRemarks.trim() || undefined,
        link_unisus_reference_no: linkRef.trim() || undefined,
      });
      setFeedback({ type: "success", text: res.data?.msg || `Submission ${action}.` });
      closeReview();
      await loadReceipts();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to update verification status.",
      });
    } finally {
      setActing(false);
    }
  };

  return (
    <Box sx={{ p: 3 }}>
      {feedback && (
        <Alert severity={feedback.type} sx={{ mb: 2 }} onClose={() => setFeedback(null)}>
          {feedback.text}
        </Alert>
      )}

      {/* Search & Filters */}
      <Grid container spacing={1.5} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, sm: 3 }}>
          <TextField
            fullWidth
            size="small"
            label="Search UTR / Txn ID / Retailer"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 2 }}>
          <TextField
            select
            fullWidth
            size="small"
            label="Verification Status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <MenuItem value="ALL">All</MenuItem>
            <MenuItem value="PENDING_VERIFICATION">Pending Verification</MenuItem>
            <MenuItem value="VERIFIED">Verified</MenuItem>
            <MenuItem value="REJECTED">Rejected</MenuItem>
          </TextField>
        </Grid>
        <Grid size={{ xs: 6, sm: 1.75 }}>
          <TextField
            fullWidth
            size="small"
            type="date"
            label="From"
            InputLabelProps={{ shrink: true }}
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
          />
        </Grid>
        <Grid size={{ xs: 6, sm: 1.75 }}>
          <TextField
            fullWidth
            size="small"
            type="date"
            label="To"
            InputLabelProps={{ shrink: true }}
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
          />
        </Grid>
        <Grid size={{ xs: 6, sm: 1.25 }}>
          <TextField
            fullWidth
            size="small"
            type="number"
            label="Min ₹"
            value={minAmount}
            onChange={(e) => setMinAmount(e.target.value)}
          />
        </Grid>
        <Grid size={{ xs: 6, sm: 1.25 }}>
          <TextField
            fullWidth
            size="small"
            type="number"
            label="Max ₹"
            value={maxAmount}
            onChange={(e) => setMaxAmount(e.target.value)}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 1 }}>
          <Button fullWidth variant="contained" onClick={loadReceipts} sx={{ height: 40 }}>
            Filter
          </Button>
        </Grid>
      </Grid>

      <TableContainer>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Submission Ref</TableCell>
              <TableCell>Retailer</TableCell>
              <TableCell>UTR Number</TableCell>
              <TableCell>Transaction ID</TableCell>
              <TableCell align="right">Confirmed Amount</TableCell>
              <TableCell>OCR Confidence</TableCell>
              <TableCell>Status</TableCell>
              <TableCell align="right">Review</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={8} align="center" sx={{ py: 4 }}>
                  <CircularProgress size={24} />
                </TableCell>
              </TableRow>
            ) : items.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} align="center" sx={{ py: 4 }}>
                  <Typography variant="body2" color="text.secondary">
                    No receipt submissions found.
                  </Typography>
                </TableCell>
              </TableRow>
            ) : (
              items.map((row) => {
                const st = row.verification_status;
                const color = st === "VERIFIED" ? "success" : st === "REJECTED" ? "error" : "warning";
                return (
                  <TableRow key={row.submission_ref} hover>
                    <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>{row.submission_ref}</TableCell>
                    <TableCell>
                      <Typography variant="body2" fontWeight={600}>{row.retailer_name}</Typography>
                      <Typography variant="caption" color="text.secondary">{row.retailer_code}</Typography>
                    </TableCell>
                    <TableCell sx={{ fontFamily: "monospace" }}>{row.confirmed_utr_number || "Not Detected"}</TableCell>
                    <TableCell sx={{ fontFamily: "monospace" }}>{row.confirmed_transaction_id || "Not Detected"}</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>
                      ₹{Number(row.confirmed_amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                    </TableCell>
                    <TableCell>{row.ocr_confidence_scores?.overall ?? 0}%</TableCell>
                    <TableCell>
                      <Chip size="small" label={st.replace("_", " ")} color={color} />
                    </TableCell>
                    <TableCell align="right">
                      <Button size="small" variant="outlined" startIcon={<VisibilityRoundedIcon />} onClick={() => openReview(row)}>
                        Review
                      </Button>
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </TableContainer>

      {/* Review & OCR Comparison Modal */}
      <Dialog open={Boolean(selected)} onClose={closeReview} maxWidth="lg" fullWidth>
        <DialogTitle>
          Review Receipt Submission — {selected?.submission_ref}
        </DialogTitle>
        <DialogContent dividers>
          <Grid container spacing={3}>
            {/* Left: Original Receipt */}
            <Grid size={{ xs: 12, md: 5 }}>
              <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
                <Typography variant="subtitle2" fontWeight={700}>Original Uploaded Receipt</Typography>
                {!selected?.receipt_mime_type?.includes("pdf") && (
                  <Stack direction="row" spacing={0.5}>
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
                    <Tooltip title="Rotate">
                      <IconButton size="small" onClick={() => setRotation((r) => (r + 90) % 360)}>
                        <RotateRightRoundedIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  </Stack>
                )}
              </Stack>
              <Paper
                variant="outlined"
                sx={{
                  height: 440,
                  overflow: "auto",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  bgcolor: "#f8fafc",
                }}
              >
                {!receiptUrl ? (
                  <Typography variant="body2" color="text.secondary">Loading receipt...</Typography>
                ) : selected?.receipt_mime_type?.includes("pdf") ? (
                  <Box component="iframe" src={receiptUrl} sx={{ width: "100%", height: "100%", border: "none" }} />
                ) : (
                  <Box
                    component="img"
                    src={receiptUrl}
                    alt="Receipt"
                    sx={{
                      maxWidth: "100%",
                      maxHeight: "100%",
                      transform: `scale(${zoom}) rotate(${rotation}deg)`,
                      objectFit: "contain",
                    }}
                  />
                )}
              </Paper>
            </Grid>

            {/* Right: OCR vs Retailer Confirmed Comparison */}
            <Grid size={{ xs: 12, md: 7 }}>
              <Typography variant="subtitle2" fontWeight={700} gutterBottom>
                OCR Extracted vs Retailer Confirmed Comparison
              </Typography>
              <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 310, mb: 2 }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>Field</TableCell>
                      <TableCell>OCR Extracted (Conf)</TableCell>
                      <TableCell>Retailer Confirmed</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {COMPARISON_FIELDS.map(({ key, label }) => {
                      const ocrVal = String(selected?.ocr_extracted_data?.[key] ?? "Not Detected");
                      const confVal = String(selected?.retailer_confirmed_data?.[key] ?? "Not Detected");
                      const score = selected?.ocr_confidence_scores?.[key] ?? 0;
                      const edited = ocrVal !== confVal;
                      return (
                        <TableRow key={key} sx={edited ? { bgcolor: "#fffbeb" } : undefined}>
                          <TableCell sx={{ fontWeight: 600 }}>{label}</TableCell>
                          <TableCell>
                            {ocrVal}{" "}
                            <Typography component="span" variant="caption" color="text.secondary">
                              ({score}%)
                            </Typography>
                          </TableCell>
                          <TableCell sx={{ fontWeight: edited ? 700 : 400 }}>
                            {confVal}
                            {edited && <Chip size="small" label="Edited" color="warning" sx={{ ml: 1 }} />}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </TableContainer>

              {selected?.api_verified_data && (
                <Alert severity="success" sx={{ mb: 2 }}>
                  Matched UnisusPay Record: {selected.api_verified_data.reference_no} — Partner Status:{" "}
                  <strong>{selected.api_verified_data.partner_status}</strong>
                </Alert>
              )}

              <Grid container spacing={1.5}>
                <Grid size={{ xs: 12, sm: 5 }}>
                  <TextField
                    fullWidth
                    size="small"
                    label="UnisusPay / Bank Reference (Optional)"
                    value={linkRef}
                    onChange={(e) => setLinkRef(e.target.value)}
                  />
                </Grid>
                <Grid size={{ xs: 12, sm: 7 }}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Admin Verification / Rejection Remarks"
                    value={adminRemarks}
                    onChange={(e) => setAdminRemarks(e.target.value)}
                  />
                </Grid>
              </Grid>
            </Grid>
          </Grid>
        </DialogContent>
        <DialogActions>
          <Button onClick={closeReview} color="inherit">Close</Button>
          <Button
            variant="outlined"
            color="error"
            startIcon={<CancelRoundedIcon />}
            disabled={acting}
            onClick={() => handleVerifyAction("REJECTED")}
          >
            Reject
          </Button>
          <Button
            variant="contained"
            color="success"
            startIcon={<CheckCircleRoundedIcon />}
            disabled={acting}
            onClick={() => handleVerifyAction("VERIFIED")}
          >
            Verify Submission
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
