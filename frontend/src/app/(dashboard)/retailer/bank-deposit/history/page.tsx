"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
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
  IconButton,
  MenuItem,
  Pagination,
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
import HistoryRoundedIcon from "@mui/icons-material/HistoryRounded";
import AddRoundedIcon from "@mui/icons-material/AddRounded";
import PrintRoundedIcon from "@mui/icons-material/PrintRounded";
import ReceiptRoundedIcon from "@mui/icons-material/ReceiptRounded";
import CloudUploadRoundedIcon from "@mui/icons-material/CloudUploadRounded";
import VisibilityRoundedIcon from "@mui/icons-material/VisibilityRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import apiClient from "@/lib/api";
import { BankDepositSlipRecord, DepositSlipPrintModal } from "@/components/bank-deposit/DepositSlipPrintModal";

const fmtINR = (v: number) =>
  `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const STATUS_COLORS: Record<string, any> = {
  DRAFT: "default",
  SLIP_GENERATED: "info",
  PENDING_SUBMISSION: "warning",
  SUBMITTED: "primary",
  UNDER_VERIFICATION: "warning",
  CORRECTION_REQUIRED: "warning",
  APPROVED: "success",
  CREDITED: "success",
  REJECTED: "error",
};

export default function RetailerDepositHistoryPage() {
  const [items, setItems] = useState<BankDepositSlipRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [selected, setSelected] = useState<BankDepositSlipRecord | null>(null);
  const [printMode, setPrintMode] = useState<"slip" | "receipt">("slip");
  const [printOpen, setPrintOpen] = useState(false);

  const [uploadSlip, setUploadSlip] = useState<BankDepositSlipRecord | null>(null);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadUtr, setUploadUtr] = useState("");
  const [uploading, setUploading] = useState(false);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiClient.get("/retailer/bank-deposits", {
        params: { status: statusFilter, search: search || undefined, page, limit: 15 },
      });
      setItems(res.data?.items || []);
      setTotal(res.data?.total || 0);
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to load deposit history.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search, page]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  const handleOpenPrint = (row: BankDepositSlipRecord, mode: "slip" | "receipt") => {
    setSelected(row);
    setPrintMode(mode);
    setPrintOpen(true);
  };

  const handleReplaceAck = async () => {
    if (!uploadSlip || !uploadFile) {
      setError("Please select a file to upload.");
      return;
    }
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      if (uploadUtr) fd.append("utr_number", uploadUtr);
      await apiClient.post(`/retailer/bank-deposits/${uploadSlip.slip_ref_id}/upload-ack`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setSuccess(`Acknowledgement updated for ${uploadSlip.deposit_ref_no}.`);
      setUploadSlip(null);
      setUploadFile(null);
      await loadHistory();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to upload acknowledgement.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <Box sx={{ p: { xs: 1.5, md: 2.5 }, maxWidth: 1400, mx: "auto" }}>
      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1.5} sx={{ mb: 2.5 }}>
        <Stack direction="row" spacing={1.5} alignItems="center">
          <HistoryRoundedIcon sx={{ fontSize: 32, color: "primary.main" }} />
          <Box>
            <Typography variant="h5" fontWeight={800}>Bank Deposit History</Typography>
            <Typography variant="body2" color="text.secondary">
              Track deposit slips, acknowledgement uploads, charge deductions, and wallet credit references.
            </Typography>
          </Box>
        </Stack>
        <Button component={Link} href="/retailer/bank-deposit" variant="contained" startIcon={<AddRoundedIcon />} sx={{ borderRadius: 2, fontWeight: 700 }}>
          New Bank Deposit
        </Button>
      </Stack>

      {error && <Alert severity="error" onClose={() => setError(null)} sx={{ mb: 2 }}>{error}</Alert>}
      {success && <Alert severity="success" onClose={() => setSuccess(null)} sx={{ mb: 2 }}>{success}</Alert>}

      <Card sx={{ borderRadius: 3, mb: 2 }}>
        <CardContent>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
            <TextField label="Search Deposit Ref, UTR, Bank" size="small" fullWidth value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
            <TextField select label="Status" size="small" sx={{ minWidth: 220 }} value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}>
              <MenuItem value="ALL">All Statuses</MenuItem>
              <MenuItem value="DRAFT">Draft</MenuItem>
              <MenuItem value="SLIP_GENERATED">Slip Generated</MenuItem>
              <MenuItem value="PENDING_SUBMISSION">Pending Submission</MenuItem>
              <MenuItem value="SUBMITTED">Submitted</MenuItem>
              <MenuItem value="UNDER_VERIFICATION">Under Verification</MenuItem>
              <MenuItem value="CORRECTION_REQUIRED">Correction Required</MenuItem>
              <MenuItem value="APPROVED">Approved</MenuItem>
              <MenuItem value="CREDITED">Credited</MenuItem>
              <MenuItem value="REJECTED">Rejected</MenuItem>
            </TextField>
          </Stack>
        </CardContent>
      </Card>

      <Card sx={{ borderRadius: 3 }}>
        <CardContent sx={{ p: 0 }}>
          {loading ? (
            <Box sx={{ py: 6, textAlign: "center" }}><CircularProgress /></Box>
          ) : (
            <TableContainer>
              <Table size="small">
                <TableHead sx={{ bgcolor: "#F8FAFC" }}>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 700 }}>Deposit Ref / Date</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Destination Bank</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>Deposit Amt</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>Charges / GST</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>Net Credited</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Status &amp; Remarks</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Ack / Credit Ref</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>Actions</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {items.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={8} align="center" sx={{ py: 5, color: "text.secondary" }}>
                        No deposit records found.
                      </TableCell>
                    </TableRow>
                  ) : (
                    items.map((row) => {
                      const canUpload = row.txn_status !== "CREDITED" && row.txn_status !== "APPROVED";
                      const isCredited = row.txn_status === "CREDITED" || row.txn_status === "APPROVED";
                      return (
                        <TableRow key={row.slip_ref_id} hover>
                          <TableCell>
                            <Typography variant="body2" fontWeight={700}>{row.deposit_ref_no}</Typography>
                            <Typography variant="caption" color="text.secondary">{row.deposit_date}</Typography>
                          </TableCell>
                          <TableCell>
                            <Typography variant="body2" fontWeight={600}>{row.dest_bank_name}</Typography>
                            <Typography variant="caption" color="text.secondary">{row.deposit_mode} • {row.utr_number || row.cheque_or_utr_no || "—"}</Typography>
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 700 }}>{fmtINR(row.txn_amount)}</TableCell>
                          <TableCell align="right">
                            <Typography variant="caption" display="block">Chg: {fmtINR(row.processing_charge)}</Typography>
                            <Typography variant="caption" color="text.secondary">GST: {fmtINR(row.gst_amount)}</Typography>
                          </TableCell>
                          <TableCell align="right" sx={{ fontWeight: 800, color: isCredited ? "success.main" : "text.primary" }}>
                            {fmtINR(row.net_credit_amount)}
                          </TableCell>
                          <TableCell>
                            <Chip label={row.txn_status.replace(/_/g, " ")} size="small" color={STATUS_COLORS[row.txn_status] || "default"} />
                            {(row.admin_remarks || row.rejection_reason) && (
                              <Typography variant="caption" display="block" color="text.secondary" sx={{ mt: 0.4 }}>
                                {row.rejection_reason || row.admin_remarks}
                              </Typography>
                            )}
                          </TableCell>
                          <TableCell>
                            {row.ack_file_url && (
                              <Button size="small" href={row.ack_file_url} target="_blank" rel="noopener noreferrer" startIcon={<DownloadRoundedIcon />}>
                                Ack Slip
                              </Button>
                            )}
                            {row.wallet_credit_ref && (
                              <Typography variant="caption" display="block" fontWeight={700} color="success.main">
                                {row.wallet_credit_ref}
                              </Typography>
                            )}
                          </TableCell>
                          <TableCell align="right">
                            <Tooltip title="View / Print Deposit Slip">
                              <IconButton size="small" onClick={() => handleOpenPrint(row, "slip")}><PrintRoundedIcon fontSize="small" /></IconButton>
                            </Tooltip>
                            {isCredited && (
                              <Tooltip title="Download Approval Receipt">
                                <IconButton size="small" color="success" onClick={() => handleOpenPrint(row, "receipt")}><ReceiptRoundedIcon fontSize="small" /></IconButton>
                              </Tooltip>
                            )}
                            {canUpload && (
                              <Tooltip title="Upload / Replace Acknowledgement">
                                <IconButton size="small" color="primary" onClick={() => { setUploadSlip(row); setUploadUtr(row.utr_number || ""); }}>
                                  <CloudUploadRoundedIcon fontSize="small" />
                                </IconButton>
                              </Tooltip>
                            )}
                            <Tooltip title="View Details">
                              <IconButton size="small" onClick={() => handleOpenPrint(row, isCredited ? "receipt" : "slip")}><VisibilityRoundedIcon fontSize="small" /></IconButton>
                            </Tooltip>
                          </TableCell>
                        </TableRow>
                      );
                    })
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          )}
          {total > 15 && (
            <Box sx={{ py: 2, display: "flex", justifyContent: "center" }}>
              <Pagination count={Math.ceil(total / 15)} page={page} onChange={(_, p) => setPage(p)} color="primary" />
            </Box>
          )}
        </CardContent>
      </Card>

      {/* Replace Ack Dialog */}
      <Dialog open={Boolean(uploadSlip)} onClose={() => setUploadSlip(null)} maxWidth="xs" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>Upload Acknowledgement — {uploadSlip?.deposit_ref_no}</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2}>
            <TextField label="UTR / Reference No." size="small" fullWidth value={uploadUtr} onChange={(e) => setUploadUtr(e.target.value)} />
            <input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setUploadFile(e.target.files?.[0] || null)} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setUploadSlip(null)} color="inherit">Cancel</Button>
          <Button onClick={handleReplaceAck} variant="contained" disabled={uploading}>
            {uploading ? "Uploading..." : "Upload & Submit"}
          </Button>
        </DialogActions>
      </Dialog>

      <DepositSlipPrintModal open={printOpen} onClose={() => setPrintOpen(false)} slip={selected} mode={printMode} />
    </Box>
  );
}
