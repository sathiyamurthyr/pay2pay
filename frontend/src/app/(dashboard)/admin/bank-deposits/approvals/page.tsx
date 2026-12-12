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
import FactCheckRoundedIcon from "@mui/icons-material/FactCheckRounded";
import VisibilityRoundedIcon from "@mui/icons-material/VisibilityRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import CancelRoundedIcon from "@mui/icons-material/CancelRounded";
import EditRoundedIcon from "@mui/icons-material/EditRounded";
import RateReviewRoundedIcon from "@mui/icons-material/RateReviewRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import apiClient from "@/lib/api";
import { DepositSlipPrintModal } from "@/components/bank-deposit/DepositSlipPrintModal";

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

export default function AdminDepositApprovalsPage() {
  const [items, setItems] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [selected, setSelected] = useState<any | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [printOpen, setPrintOpen] = useState(false);

  const [actionMode, setActionMode] = useState<"approve" | "reject" | "correction" | "edit" | null>(null);
  const [actionText, setActionText] = useState("");
  const [editForm, setEditForm] = useState({ txn_amount: "", utr_number: "", source_bank_name: "", depositor_name: "", admin_remarks: "" });
  const [submitting, setSubmitting] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get("/admin/bank-deposits/submissions", {
        params: {
          status: statusFilter,
          search: search || undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
          page,
          limit: 15,
        },
      });
      setItems(res.data?.items || []);
      setTotal(res.data?.total || 0);
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to load deposit submissions.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search, dateFrom, dateTo, page]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openDetail = async (row: any) => {
    try {
      const res = await apiClient.get(`/admin/bank-deposits/submissions/${row.slip_ref_id}`);
      setSelected(res.data?.deposit || row);
      setDetailOpen(true);
    } catch {
      setSelected(row);
      setDetailOpen(true);
    }
  };

  const openAction = (row: any, mode: "approve" | "reject" | "correction" | "edit") => {
    setSelected(row);
    setActionMode(mode);
    setActionText("");
    if (mode === "edit") {
      setEditForm({
        txn_amount: String(row.txn_amount),
        utr_number: row.utr_number || row.cheque_or_utr_no || "",
        source_bank_name: row.source_bank_name || "",
        depositor_name: row.depositor_name || "",
        admin_remarks: row.admin_remarks || "",
      });
    }
  };

  const executeAction = async () => {
    if (!selected || !actionMode) return;
    setSubmitting(true);
    setError(null);
    try {
      if (actionMode === "approve") {
        const res = await apiClient.post(`/admin/bank-deposits/submissions/${selected.slip_ref_id}/approve`, {
          admin_remarks: actionText || undefined,
        });
        setSuccess(res.data?.message || "Deposit approved and net amount credited.");
      } else if (actionMode === "reject") {
        if (!actionText.trim()) {
          setError("Rejection reason is mandatory.");
          setSubmitting(false);
          return;
        }
        await apiClient.post(`/admin/bank-deposits/submissions/${selected.slip_ref_id}/reject`, {
          rejection_reason: actionText.trim(),
        });
        setSuccess("Deposit rejected.");
      } else if (actionMode === "correction") {
        if (!actionText.trim()) {
          setError("Correction remarks are required.");
          setSubmitting(false);
          return;
        }
        await apiClient.post(`/admin/bank-deposits/submissions/${selected.slip_ref_id}/request-correction`, {
          remarks: actionText.trim(),
        });
        setSuccess("Correction requested from retailer.");
      } else if (actionMode === "edit") {
        await apiClient.put(`/admin/bank-deposits/submissions/${selected.slip_ref_id}`, {
          txn_amount: Number(editForm.txn_amount),
          utr_number: editForm.utr_number,
          source_bank_name: editForm.source_bank_name,
          depositor_name: editForm.depositor_name,
          admin_remarks: editForm.admin_remarks,
        });
        setSuccess("Deposit details updated.");
      }
      setActionMode(null);
      setDetailOpen(false);
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Action failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Box sx={{ p: { xs: 2, md: 3 }, maxWidth: 1440, mx: "auto" }}>
      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mb: 3 }}>
        <FactCheckRoundedIcon sx={{ fontSize: 32, color: "primary.main" }} />
        <Box>
          <Typography variant="h5" fontWeight={800}>
            Deposit Slip Verification &amp; Approval
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Verify bank acknowledgement receipts, review charge deductions, and credit net amounts to retailer wallets.
          </Typography>
        </Box>
      </Stack>

      {error && <Alert severity="error" onClose={() => setError(null)} sx={{ mb: 2 }}>{error}</Alert>}
      {success && <Alert severity="success" onClose={() => setSuccess(null)} sx={{ mb: 2 }}>{success}</Alert>}

      <Card sx={{ borderRadius: 3, mb: 2.5 }}>
        <CardContent>
          <Stack direction={{ xs: "column", md: "row" }} spacing={1.5}>
            <TextField
              label="Search Ref No, UTR, Retailer, Bank"
              size="small"
              fullWidth
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(1); }}
            />
            <TextField
              select
              label="Status"
              size="small"
              sx={{ minWidth: 200 }}
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
            >
              <MenuItem value="ALL">All Statuses</MenuItem>
              <MenuItem value="SUBMITTED">Submitted</MenuItem>
              <MenuItem value="UNDER_VERIFICATION">Under Verification</MenuItem>
              <MenuItem value="CORRECTION_REQUIRED">Correction Required</MenuItem>
              <MenuItem value="CREDITED">Credited</MenuItem>
              <MenuItem value="REJECTED">Rejected</MenuItem>
              <MenuItem value="SLIP_GENERATED">Slip Generated</MenuItem>
            </TextField>
            <TextField label="From" type="date" size="small" InputLabelProps={{ shrink: true }} value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} />
            <TextField label="To" type="date" size="small" InputLabelProps={{ shrink: true }} value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} />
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
                    <TableCell sx={{ fontWeight: 700 }}>Retailer &amp; Company</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Source → Destination Bank</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Mode &amp; UTR</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>Gross / Net Credit</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Ack Slip</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>Actions</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {items.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={8} align="center" sx={{ py: 5, color: "text.secondary" }}>
                        No deposit submissions match your filters.
                      </TableCell>
                    </TableRow>
                  ) : (
                    items.map((row) => {
                      const calc = row.charge_preview || {};
                      const isFinal = row.txn_status === "CREDITED" || row.txn_status === "APPROVED";
                      return (
                        <TableRow key={row.slip_ref_id} hover>
                          <TableCell>
                            <Typography variant="body2" fontWeight={700}>{row.deposit_ref_no}</Typography>
                            <Typography variant="caption" color="text.secondary">{row.deposit_date}</Typography>
                          </TableCell>
                          <TableCell>
                            <Typography variant="body2" fontWeight={700}>{row.retailer_business_name}</Typography>
                            <Typography variant="caption" color="text.secondary">{row.retailer_code} • {row.company_name}</Typography>
                          </TableCell>
                          <TableCell>
                            <Typography variant="body2">{row.source_bank_name} → <strong>{row.dest_bank_name}</strong></Typography>
                          </TableCell>
                          <TableCell>
                            <Typography variant="body2" fontWeight={600}>{row.deposit_mode}</Typography>
                            <Typography variant="caption" color="text.secondary">{row.utr_number || row.cheque_or_utr_no || "—"}</Typography>
                          </TableCell>
                          <TableCell align="right">
                            <Typography variant="body2" fontWeight={700}>{fmtINR(row.txn_amount)}</Typography>
                            <Typography variant="caption" color="success.main" fontWeight={700}>
                              Net: {fmtINR(calc.net_credit_amount ?? row.net_credit_amount)}
                            </Typography>
                          </TableCell>
                          <TableCell>
                            {row.ack_file_url ? (
                              <Button size="small" href={row.ack_file_url} target="_blank" rel="noopener noreferrer" startIcon={<DownloadRoundedIcon />}>
                                View Ack
                              </Button>
                            ) : (
                              <Chip label="Pending Upload" size="small" variant="outlined" />
                            )}
                          </TableCell>
                          <TableCell>
                            <Chip label={row.txn_status.replace(/_/g, " ")} size="small" color={STATUS_COLORS[row.txn_status] || "default"} />
                          </TableCell>
                          <TableCell align="right">
                            <Tooltip title="Inspect Details">
                              <IconButton size="small" onClick={() => openDetail(row)}><VisibilityRoundedIcon fontSize="small" /></IconButton>
                            </Tooltip>
                            {!isFinal && (
                              <>
                                <Tooltip title="Edit Details">
                                  <IconButton size="small" onClick={() => openAction(row, "edit")}><EditRoundedIcon fontSize="small" /></IconButton>
                                </Tooltip>
                                {row.ack_file_url && (
                                  <Tooltip title="Approve & Credit Net Amount">
                                    <IconButton size="small" color="success" onClick={() => openAction(row, "approve")}><CheckCircleRoundedIcon fontSize="small" /></IconButton>
                                  </Tooltip>
                                )}
                                <Tooltip title="Request Correction">
                                  <IconButton size="small" color="warning" onClick={() => openAction(row, "correction")}><RateReviewRoundedIcon fontSize="small" /></IconButton>
                                </Tooltip>
                                <Tooltip title="Reject Deposit">
                                  <IconButton size="small" color="error" onClick={() => openAction(row, "reject")}><CancelRoundedIcon fontSize="small" /></IconButton>
                                </Tooltip>
                              </>
                            )}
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

      {/* Detail Inspection Dialog */}
      <Dialog open={detailOpen} onClose={() => setDetailOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>Deposit Details — {selected?.deposit_ref_no}</DialogTitle>
        <DialogContent dividers>
          {selected && (
            <Stack spacing={2}>
              <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, gap: 1.5 }}>
                <Typography variant="body2"><strong>Retailer:</strong> {selected.retailer_business_name} ({selected.retailer_code})</Typography>
                <Typography variant="body2"><strong>Company:</strong> {selected.company_name}</Typography>
                <Typography variant="body2"><strong>Destination Bank:</strong> {selected.dest_bank_name} ({selected.dest_account_number})</Typography>
                <Typography variant="body2"><strong>Source Bank:</strong> {selected.source_bank_name}</Typography>
                <Typography variant="body2"><strong>Depositor:</strong> {selected.depositor_name}</Typography>
                <Typography variant="body2"><strong>Mode / UTR:</strong> {selected.deposit_mode} / {selected.utr_number || selected.cheque_or_utr_no || "—"}</Typography>
                <Typography variant="body2"><strong>Amount in Words:</strong> {selected.amount_in_words}</Typography>
                <Typography variant="body2"><strong>Status:</strong> {selected.txn_status}</Typography>
              </Box>

              <Box sx={{ p: 2, borderRadius: 2, bgcolor: "#F8FAFC", border: "1px solid #E2E8F0" }}>
                <Typography variant="subtitle2" fontWeight={800} sx={{ mb: 1 }}>Transparent Debit Charges &amp; Net Credit</Typography>
                <Stack spacing={0.5}>
                  <Stack direction="row" justifyContent="space-between"><Typography variant="body2">Deposit Amount</Typography><Typography variant="body2" fontWeight={700}>{fmtINR(selected.txn_amount)}</Typography></Stack>
                  <Stack direction="row" justifyContent="space-between"><Typography variant="body2">Processing Charge</Typography><Typography variant="body2" fontWeight={700}>{fmtINR(selected.charge_preview?.processing_charge ?? selected.processing_charge)}</Typography></Stack>
                  <Stack direction="row" justifyContent="space-between"><Typography variant="body2">GST on Charges</Typography><Typography variant="body2" fontWeight={700}>{fmtINR(selected.charge_preview?.gst_amount ?? selected.gst_amount)}</Typography></Stack>
                  <Divider sx={{ my: 0.5 }} />
                  <Stack direction="row" justifyContent="space-between"><Typography variant="body2" fontWeight={800}>Total Debit Charges</Typography><Typography variant="body2" fontWeight={800} color="error.main">{fmtINR(selected.charge_preview?.total_debit_charges ?? selected.total_debit_charges)}</Typography></Stack>
                  <Stack direction="row" justifyContent="space-between"><Typography variant="subtitle1" fontWeight={800}>Net Retailer Credit</Typography><Typography variant="subtitle1" fontWeight={800} color="success.main">{fmtINR(selected.charge_preview?.net_credit_amount ?? selected.net_credit_amount)}</Typography></Stack>
                </Stack>
              </Box>

              {Array.isArray(selected.audit_logs) && selected.audit_logs.length > 0 && (
                <Box>
                  <Typography variant="subtitle2" fontWeight={800} sx={{ mb: 1 }}>Audit Trail</Typography>
                  <Stack spacing={1}>
                    {selected.audit_logs.map((l: any) => (
                      <Box key={l.audit_ref_id} sx={{ p: 1, borderRadius: 1.5, bgcolor: "#F8FAFC", border: "1px solid #E2E8F0", fontSize: "12px" }}>
                        <strong>{l.action}</strong> ({l.actor_role}: {l.actor_email}) — {l.remarks || `${l.from_status || "NEW"} → ${l.to_status}`}
                      </Box>
                    ))}
                  </Stack>
                </Box>
              )}
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPrintOpen(true)}>View Instruction Slip</Button>
          <Button onClick={() => setDetailOpen(false)}>Close</Button>
        </DialogActions>
      </Dialog>

      {/* Action Confirmation Dialog */}
      <Dialog open={Boolean(actionMode)} onClose={() => setActionMode(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>
          {actionMode === "approve" && "Confirm Deposit Approval & Net Wallet Credit"}
          {actionMode === "reject" && "Reject Deposit Submission"}
          {actionMode === "correction" && "Request Correction / Re-upload"}
          {actionMode === "edit" && "Edit Deposit Details"}
        </DialogTitle>
        <DialogContent dividers>
          {selected && actionMode === "approve" && (
            <Box sx={{ p: 2, borderRadius: 2, bgcolor: "#F0FDF4", border: "1px solid #BBF7D0", mb: 2 }}>
              <Typography variant="body2" fontWeight={700} sx={{ mb: 1 }}>
                Final Wallet Credit Calculation for {selected.retailer_business_name}:
              </Typography>
              <Typography variant="body2">Deposit Amount: {fmtINR(selected.txn_amount)}</Typography>
              <Typography variant="body2">Processing Charge: {fmtINR(selected.charge_preview?.processing_charge ?? 0)}</Typography>
              <Typography variant="body2">GST on Charges: {fmtINR(selected.charge_preview?.gst_amount ?? 0)}</Typography>
              <Typography variant="body2" color="error.main" fontWeight={700}>
                Total Debit Charges: {fmtINR(selected.charge_preview?.total_debit_charges ?? 0)}
              </Typography>
              <Typography variant="h6" color="success.main" fontWeight={800} sx={{ mt: 1 }}>
                Net Retailer Credit: {fmtINR(selected.charge_preview?.net_credit_amount ?? selected.txn_amount)}
              </Typography>
            </Box>
          )}

          {actionMode === "edit" ? (
            <Stack spacing={2} sx={{ mt: 0.5 }}>
              <TextField label="Deposit Amount (₹)" type="number" size="small" value={editForm.txn_amount} onChange={(e) => setEditForm({ ...editForm, txn_amount: e.target.value })} />
              <TextField label="UTR / Reference No." size="small" value={editForm.utr_number} onChange={(e) => setEditForm({ ...editForm, utr_number: e.target.value })} />
              <TextField label="Source Bank" size="small" value={editForm.source_bank_name} onChange={(e) => setEditForm({ ...editForm, source_bank_name: e.target.value })} />
              <TextField label="Depositor Name" size="small" value={editForm.depositor_name} onChange={(e) => setEditForm({ ...editForm, depositor_name: e.target.value })} />
              <TextField label="Admin Remarks" size="small" multiline rows={2} value={editForm.admin_remarks} onChange={(e) => setEditForm({ ...editForm, admin_remarks: e.target.value })} />
            </Stack>
          ) : (
            <TextField
              label={actionMode === "reject" ? "Rejection Reason (Mandatory)" : actionMode === "correction" ? "Correction Instructions" : "Admin Approval Remarks (Optional)"}
              fullWidth
              multiline
              rows={3}
              value={actionText}
              onChange={(e) => setActionText(e.target.value)}
            />
          )}
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button onClick={() => setActionMode(null)} color="inherit">Cancel</Button>
          <Button
            onClick={executeAction}
            variant="contained"
            color={actionMode === "reject" ? "error" : actionMode === "approve" ? "success" : "primary"}
            disabled={submitting}
          >
            {submitting ? "Processing..." : actionMode === "approve" ? "Confirm & Credit Wallet" : "Submit"}
          </Button>
        </DialogActions>
      </Dialog>

      <DepositSlipPrintModal open={printOpen} onClose={() => setPrintOpen(false)} slip={selected} mode="slip" />
    </Box>
  );
}
