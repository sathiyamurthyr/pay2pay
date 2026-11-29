"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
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
  Divider,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import AccountBalanceRoundedIcon from "@mui/icons-material/AccountBalanceRounded";
import ReceiptLongRoundedIcon from "@mui/icons-material/ReceiptLongRounded";
import CloudUploadRoundedIcon from "@mui/icons-material/CloudUploadRounded";
import HistoryRoundedIcon from "@mui/icons-material/HistoryRounded";
import PrintRoundedIcon from "@mui/icons-material/PrintRounded";
import apiClient from "@/lib/api";
import { amountToIndianWords } from "@/utils/inr-words";
import { BankDepositSlipRecord, DepositSlipPrintModal } from "@/components/bank-deposit/DepositSlipPrintModal";

interface EnabledBank {
  bank_ref_id: number;
  bank_name: string;
  account_holder_name: string;
  account_number: string;
  ifsc_code: string;
  branch_name?: string | null;
  account_type: string;
}

const fmtINR = (v: number) =>
  `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export default function RetailerBankDepositPage() {
  const [banks, setBanks] = useState<EnabledBank[]>([]);
  const [loadingBanks, setLoadingBanks] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [form, setForm] = useState({
    company_deposit_bank_ref_id: "",
    txn_amount: "",
    source_bank_name: "",
    depositor_name: "",
    depositor_mobile: "",
    deposit_mode: "NEFT",
    cheque_or_utr_no: "",
    deposit_date: new Date().toISOString().slice(0, 10),
    retailer_remarks: "",
  });

  const [chargePreview, setChargePreview] = useState<any | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmDraft, setConfirmDraft] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [generatedSlip, setGeneratedSlip] = useState<BankDepositSlipRecord | null>(null);
  const [printOpen, setPrintOpen] = useState(false);

  // Separate Bank Acknowledgement Upload State
  const [ackSlipId, setAckSlipId] = useState<string>("");
  const [pendingSlips, setPendingSlips] = useState<BankDepositSlipRecord[]>([]);
  const [ackFile, setAckFile] = useState<File | null>(null);
  const [ackForm, setAckForm] = useState({
    utr_number: "",
    deposited_amount: "",
    deposit_date: new Date().toISOString().slice(0, 10),
    deposit_mode: "NEFT",
    remarks: "",
  });
  const [uploadingAck, setUploadingAck] = useState(false);

  const amountWords = useMemo(() => amountToIndianWords(form.txn_amount), [form.txn_amount]);
  const selectedBank = useMemo(
    () => banks.find((b) => String(b.bank_ref_id) === String(form.company_deposit_bank_ref_id)),
    [banks, form.company_deposit_bank_ref_id]
  );

  const loadInitial = useCallback(async () => {
    setLoadingBanks(true);
    try {
      const [bankRes, histRes] = await Promise.all([
        apiClient.get("/retailer/bank-deposits/banks"),
        apiClient.get("/retailer/bank-deposits", { params: { page: 1, limit: 25 } }),
      ]);
      const bankList = bankRes.data?.banks || [];
      setBanks(bankList);
      if (bankList.length > 0 && !form.company_deposit_bank_ref_id) {
        setForm((prev) => ({ ...prev, company_deposit_bank_ref_id: String(bankList[0].bank_ref_id) }));
      }
      const slips: BankDepositSlipRecord[] = histRes.data?.items || [];
      const uploadable = slips.filter((s) => s.txn_status !== "CREDITED" && s.txn_status !== "APPROVED" && s.txn_status !== "REJECTED");
      setPendingSlips(uploadable);
      if (uploadable.length > 0 && !ackSlipId) {
        const first = uploadable[0];
        setAckSlipId(String(first.slip_ref_id));
        setAckForm({
          utr_number: first.utr_number || first.cheque_or_utr_no || "",
          deposited_amount: String(first.txn_amount),
          deposit_date: first.deposit_date || new Date().toISOString().slice(0, 10),
          deposit_mode: first.deposit_mode || "NEFT",
          remarks: first.retailer_remarks || "",
        });
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to load enabled company bank accounts.");
    } finally {
      setLoadingBanks(false);
    }
  }, [ackSlipId, form.company_deposit_bank_ref_id]);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    const amt = Number(form.txn_amount);
    if (!amt || amt <= 0) {
      setChargePreview(null);
      return;
    }
    const timer = setTimeout(async () => {
      try {
        const res = await apiClient.get("/retailer/bank-deposits/charge-preview", { params: { amount: amt } });
        setChargePreview(res.data);
      } catch {
        setChargePreview(null);
      }
    }, 250);
    return () => clearTimeout(timer);
  }, [form.txn_amount]);

  const handleOpenConfirm = (asDraft: boolean) => {
    if (!form.company_deposit_bank_ref_id || !form.txn_amount || Number(form.txn_amount) <= 0 || !form.source_bank_name || !form.depositor_name) {
      setError("Please select a deposit bank and fill amount, source bank, and depositor name.");
      return;
    }
    setConfirmDraft(asDraft);
    setConfirmOpen(true);
  };

  const handleGenerateSlip = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const res = await apiClient.post("/retailer/bank-deposits", {
        company_deposit_bank_ref_id: Number(form.company_deposit_bank_ref_id),
        txn_amount: Number(form.txn_amount),
        source_bank_name: form.source_bank_name,
        depositor_name: form.depositor_name,
        depositor_mobile: form.depositor_mobile || undefined,
        deposit_mode: form.deposit_mode,
        cheque_or_utr_no: form.cheque_or_utr_no || undefined,
        deposit_date: form.deposit_date,
        retailer_remarks: form.retailer_remarks || undefined,
        is_draft: confirmDraft,
      });
      const slip: BankDepositSlipRecord = res.data?.deposit;
      setGeneratedSlip(slip);
      setAckSlipId(String(slip.slip_ref_id));
      setAckForm({
        utr_number: slip.utr_number || slip.cheque_or_utr_no || "",
        deposited_amount: String(slip.txn_amount),
        deposit_date: slip.deposit_date,
        deposit_mode: slip.deposit_mode,
        remarks: slip.retailer_remarks || "",
      });
      setConfirmOpen(false);
      setSuccess(confirmDraft ? `Draft ${slip.deposit_ref_no} saved.` : `Deposit Slip ${slip.deposit_ref_no} generated! Print it before depositing, then upload the bank acknowledgement below.`);
      if (!confirmDraft) setPrintOpen(true);
      await loadInitial();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to generate deposit slip.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleUploadAck = async () => {
    if (!ackSlipId) {
      setError("Please select a generated deposit reference number first.");
      return;
    }
    if (!ackFile) {
      setError("Please choose the bank acknowledgement receipt (PDF, JPG, or PNG).");
      return;
    }
    setUploadingAck(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", ackFile);
      if (ackForm.utr_number) fd.append("utr_number", ackForm.utr_number);
      if (ackForm.deposit_date) fd.append("deposit_date", ackForm.deposit_date);
      if (ackForm.deposit_mode) fd.append("deposit_mode", ackForm.deposit_mode);
      if (ackForm.deposited_amount) fd.append("deposited_amount", ackForm.deposited_amount);
      if (ackForm.remarks) fd.append("remarks", ackForm.remarks);

      const res = await apiClient.post(`/retailer/bank-deposits/${ackSlipId}/upload-ack`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setSuccess(`Bank acknowledgement uploaded for ${res.data?.deposit?.deposit_ref_no} and submitted for Admin verification!`);
      setAckFile(null);
      await loadInitial();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to upload bank acknowledgement.");
    } finally {
      setUploadingAck(false);
    }
  };

  return (
    <Box sx={{ p: { xs: 1.5, md: 2.5 }, maxWidth: 1320, mx: "auto" }}>
      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1.5} sx={{ mb: 2.5 }}>
        <Stack direction="row" spacing={1.5} alignItems="center">
          <AccountBalanceRoundedIcon sx={{ fontSize: 32, color: "primary.main" }} />
          <Box>
            <Typography variant="h5" fontWeight={800}>Bank Account Deposit</Typography>
            <Typography variant="body2" color="text.secondary">
              Generate a printable bank deposit instruction slip, deposit funds, and upload your bank acknowledgement receipt.
            </Typography>
          </Box>
        </Stack>
        <Button component={Link} href="/retailer/bank-deposit/history" variant="outlined" startIcon={<HistoryRoundedIcon />} sx={{ borderRadius: 2, fontWeight: 700 }}>
          Deposit History
        </Button>
      </Stack>

      {error && <Alert severity="error" onClose={() => setError(null)} sx={{ mb: 2 }}>{error}</Alert>}
      {success && <Alert severity="success" onClose={() => setSuccess(null)} sx={{ mb: 2 }}>{success}</Alert>}

      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", lg: "1.2fr 1fr" }, gap: 2.5 }}>
        {/* Left: Generate Deposit Slip */}
        <Card sx={{ borderRadius: 3, boxShadow: "0 4px 20px rgba(15,23,42,0.06)" }}>
          <CardContent>
            <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 2 }}>
              <ReceiptLongRoundedIcon color="primary" />
              <Typography variant="h6" fontWeight={800}>1. Generate Bank Deposit Slip</Typography>
            </Stack>

            {loadingBanks ? (
              <Box sx={{ py: 4, textAlign: "center" }}><CircularProgress size={28} /></Box>
            ) : banks.length === 0 ? (
              <Alert severity="info">No enabled company bank accounts are currently available. Please contact Admin.</Alert>
            ) : (
              <Stack spacing={2}>
                <TextField
                  select
                  label="Select Company Deposit Bank"
                  size="small"
                  required
                  fullWidth
                  value={form.company_deposit_bank_ref_id}
                  onChange={(e) => setForm({ ...form, company_deposit_bank_ref_id: e.target.value })}
                >
                  {banks.map((b) => (
                    <MenuItem key={b.bank_ref_id} value={String(b.bank_ref_id)}>
                      {b.bank_name} — {b.account_number} ({b.ifsc_code})
                    </MenuItem>
                  ))}
                </TextField>

                {selectedBank && (
                  <Box sx={{ p: 1.5, borderRadius: 2, bgcolor: "#F8FAFC", border: "1px solid #E2E8F0", fontSize: "12.5px" }}>
                    <Typography variant="caption" fontWeight={800} color="primary">DESTINATION ACCOUNT DETAILS</Typography>
                    <Typography variant="body2" fontWeight={700}>{selectedBank.account_holder_name}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      A/C: {selectedBank.account_number} • IFSC: {selectedBank.ifsc_code} • {selectedBank.branch_name || "Main Branch"} ({selectedBank.account_type})
                    </Typography>
                  </Box>
                )}

                <Box>
                  <TextField
                    label="Deposit Amount (₹)"
                    type="number"
                    size="small"
                    required
                    fullWidth
                    value={form.txn_amount}
                    onChange={(e) => setForm({ ...form, txn_amount: e.target.value })}
                  />
                  <Typography variant="caption" sx={{ display: "block", mt: 0.5, fontWeight: 700, color: "primary.main" }}>
                    In Words: {amountWords}
                  </Typography>
                </Box>

                {chargePreview && (
                  <Box sx={{ p: 1.5, borderRadius: 2, bgcolor: "#EFF6FF", border: "1px solid #BFDBFE" }}>
                    <Typography variant="caption" fontWeight={800} color="primary.dark">ESTIMATED CREDIT BREAKDOWN (PER ADMIN CONFIG)</Typography>
                    <Stack direction="row" justifyContent="space-between" sx={{ mt: 0.5 }}>
                      <Typography variant="caption">Processing + GST Charges</Typography>
                      <Typography variant="caption" fontWeight={700}>{fmtINR(chargePreview.total_debit_charges)}</Typography>
                    </Stack>
                    <Stack direction="row" justifyContent="space-between">
                      <Typography variant="body2" fontWeight={700}>Estimated Net Wallet Credit</Typography>
                      <Typography variant="body2" fontWeight={800} color="success.main">{fmtINR(chargePreview.net_credit_amount)}</Typography>
                    </Stack>
                  </Box>
                )}

                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                  <TextField label="Source Bank Name" required size="small" fullWidth value={form.source_bank_name} onChange={(e) => setForm({ ...form, source_bank_name: e.target.value })} />
                  <TextField label="Depositor Name" required size="small" fullWidth value={form.depositor_name} onChange={(e) => setForm({ ...form, depositor_name: e.target.value })} />
                </Stack>

                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                  <TextField select label="Deposit Mode" size="small" fullWidth value={form.deposit_mode} onChange={(e) => setForm({ ...form, deposit_mode: e.target.value })}>
                    <MenuItem value="NEFT">NEFT</MenuItem>
                    <MenuItem value="RTGS">RTGS</MenuItem>
                    <MenuItem value="IMPS">IMPS</MenuItem>
                    <MenuItem value="CASH">CASH</MenuItem>
                    <MenuItem value="CHEQUE">CHEQUE</MenuItem>
                  </TextField>
                  <TextField label="Deposit Date" type="date" size="small" fullWidth InputLabelProps={{ shrink: true }} value={form.deposit_date} onChange={(e) => setForm({ ...form, deposit_date: e.target.value })} />
                </Stack>

                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                  <TextField label="Cheque / UTR / Ref No. (Optional)" size="small" fullWidth value={form.cheque_or_utr_no} onChange={(e) => setForm({ ...form, cheque_or_utr_no: e.target.value })} />
                  <TextField label="Depositor Mobile" size="small" fullWidth value={form.depositor_mobile} onChange={(e) => setForm({ ...form, depositor_mobile: e.target.value })} />
                </Stack>

                <TextField label="Remarks" size="small" multiline rows={2} fullWidth value={form.retailer_remarks} onChange={(e) => setForm({ ...form, retailer_remarks: e.target.value })} />

                <Stack direction="row" spacing={1.5} flexWrap="wrap">
                  <Button variant="outlined" onClick={() => handleOpenConfirm(true)} sx={{ borderRadius: 2, fontWeight: 700 }}>
                    Save Draft
                  </Button>
                  <Button variant="contained" onClick={() => handleOpenConfirm(false)} startIcon={<PrintRoundedIcon />} sx={{ borderRadius: 2, fontWeight: 700 }}>
                    Generate Deposit Slip
                  </Button>
                  {generatedSlip && (
                    <Button variant="text" onClick={() => setPrintOpen(true)}>
                      Re-open Last Slip ({generatedSlip.deposit_ref_no})
                    </Button>
                  )}
                </Stack>
              </Stack>
            )}
          </CardContent>
        </Card>

        {/* Right: Separate Bank Acknowledgement Upload */}
        <Card sx={{ borderRadius: 3, boxShadow: "0 4px 20px rgba(15,23,42,0.06)" }}>
          <CardContent>
            <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
              <CloudUploadRoundedIcon color="secondary" />
              <Typography variant="h6" fontWeight={800}>2. Upload Bank Acknowledgement Slip</Typography>
            </Stack>
            <Alert severity="info" sx={{ mb: 2, fontSize: "12px" }}>
              Upload the official bank receipt/acknowledgement after completing your deposit. Wallet credit occurs only after Admin verification.
            </Alert>

            <Stack spacing={2}>
              <TextField
                select
                label="Select Deposit Reference Number"
                size="small"
                fullWidth
                value={ackSlipId}
                onChange={(e) => {
                  const id = e.target.value;
                  setAckSlipId(id);
                  const found = pendingSlips.find((s) => String(s.slip_ref_id) === id);
                  if (found) {
                    setAckForm({
                      utr_number: found.utr_number || found.cheque_or_utr_no || "",
                      deposited_amount: String(found.txn_amount),
                      deposit_date: found.deposit_date,
                      deposit_mode: found.deposit_mode,
                      remarks: found.retailer_remarks || "",
                    });
                  }
                }}
              >
                {pendingSlips.map((s) => (
                  <MenuItem key={s.slip_ref_id} value={String(s.slip_ref_id)}>
                    {s.deposit_ref_no} — {fmtINR(s.txn_amount)} ({s.txn_status.replace(/_/g, " ")})
                  </MenuItem>
                ))}
              </TextField>

              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <TextField label="Deposited Amount (₹)" type="number" size="small" fullWidth value={ackForm.deposited_amount} onChange={(e) => setAckForm({ ...ackForm, deposited_amount: e.target.value })} />
                <TextField label="Deposit Date" type="date" size="small" fullWidth InputLabelProps={{ shrink: true }} value={ackForm.deposit_date} onChange={(e) => setAckForm({ ...ackForm, deposit_date: e.target.value })} />
              </Stack>

              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <TextField select label="Payment Mode" size="small" fullWidth value={ackForm.deposit_mode} onChange={(e) => setAckForm({ ...ackForm, deposit_mode: e.target.value })}>
                  <MenuItem value="NEFT">NEFT</MenuItem>
                  <MenuItem value="RTGS">RTGS</MenuItem>
                  <MenuItem value="IMPS">IMPS</MenuItem>
                  <MenuItem value="CASH">CASH</MenuItem>
                  <MenuItem value="CHEQUE">CHEQUE</MenuItem>
                </TextField>
                <TextField label="UTR / Transaction Reference No." size="small" fullWidth value={ackForm.utr_number} onChange={(e) => setAckForm({ ...ackForm, utr_number: e.target.value })} />
              </Stack>

              <Box sx={{ border: "1.5px dashed #94A3B8", borderRadius: 2, p: 2, textAlign: "center", bgcolor: "#F8FAFC" }}>
                <input
                  id="ack-slip-file-input"
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png"
                  style={{ display: "none" }}
                  onChange={(e) => setAckFile(e.target.files?.[0] || null)}
                />
                <label htmlFor="ack-slip-file-input">
                  <Button component="span" variant="outlined" startIcon={<CloudUploadRoundedIcon />}>
                    {ackFile ? ackFile.name : "Choose Bank Receipt (PDF, JPG, PNG)"}
                  </Button>
                </label>
                {ackFile && (
                  <Box sx={{ mt: 1 }}>
                    <Chip label={`${(ackFile.size / 1024).toFixed(1)} KB`} size="small" color="primary" />
                  </Box>
                )}
              </Box>

              <TextField label="Remarks" size="small" multiline rows={2} fullWidth value={ackForm.remarks} onChange={(e) => setAckForm({ ...ackForm, remarks: e.target.value })} />

              <Button variant="contained" color="secondary" onClick={handleUploadAck} disabled={uploadingAck || !ackSlipId} sx={{ borderRadius: 2, fontWeight: 700 }}>
                {uploadingAck ? "Uploading..." : "Submit Bank Acknowledgement"}
              </Button>
            </Stack>
          </CardContent>
        </Card>
      </Box>

      {/* Confirmation Dialog */}
      <Dialog open={confirmOpen} onClose={() => setConfirmOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>{confirmDraft ? "Save Deposit Draft" : "Confirm Deposit Slip Generation"}</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={1}>
            <Typography variant="body2"><strong>Destination Bank:</strong> {selectedBank?.bank_name} ({selectedBank?.account_number})</Typography>
            <Typography variant="body2"><strong>Deposit Amount:</strong> {fmtINR(Number(form.txn_amount || 0))}</Typography>
            <Typography variant="body2"><strong>In Words:</strong> {amountWords}</Typography>
            <Typography variant="body2"><strong>Source Bank:</strong> {form.source_bank_name}</Typography>
            <Typography variant="body2"><strong>Depositor:</strong> {form.depositor_name} ({form.deposit_mode})</Typography>
            {chargePreview && (
              <>
                <Divider sx={{ my: 1 }} />
                <Typography variant="body2">Estimated Debit Charges (Incl. GST): {fmtINR(chargePreview.total_debit_charges)}</Typography>
                <Typography variant="body2" fontWeight={800} color="success.main">
                  Estimated Net Wallet Credit: {fmtINR(chargePreview.net_credit_amount)}
                </Typography>
              </>
            )}
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmOpen(false)} color="inherit">Cancel</Button>
          <Button onClick={handleGenerateSlip} variant="contained" disabled={submitting}>
            {submitting ? "Saving..." : confirmDraft ? "Confirm Save Draft" : "Confirm & Generate Slip"}
          </Button>
        </DialogActions>
      </Dialog>

      <DepositSlipPrintModal open={printOpen} onClose={() => setPrintOpen(false)} slip={generatedSlip} mode="slip" />
    </Box>
  );
}
