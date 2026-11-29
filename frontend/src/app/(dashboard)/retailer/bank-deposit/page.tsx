"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  MenuItem,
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
import AccountBalanceRoundedIcon from "@mui/icons-material/AccountBalanceRounded";
import CloudUploadRoundedIcon from "@mui/icons-material/CloudUploadRounded";
import HistoryRoundedIcon from "@mui/icons-material/HistoryRounded";
import PrintRoundedIcon from "@mui/icons-material/PrintRounded";
import VisibilityRoundedIcon from "@mui/icons-material/VisibilityRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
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

interface RetailerContext {
  company_name: string;
  company_details: string;
  retailer_code: string;
  retailer_name: string;
  owner_name: string;
  registered_mobile: string;
}

const SOURCE_BANKS = [
  "State Bank of India (SBI)",
  "HDFC Bank",
  "ICICI Bank",
  "Axis Bank",
  "Kotak Mahindra Bank",
  "Punjab National Bank",
  "Bank of Baroda",
  "Canara Bank",
  "Union Bank of India",
  "IndusInd Bank",
  "Yes Bank",
  "IDFC First Bank",
  "Other Bank",
];

const DENOM_NOTES = [500, 200, 100, 50, 20, 10] as const;

const fmtINR = (v: number) =>
  `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const mapDisplayStatus = (s: string) => {
  if (s === "CREDITED" || s === "APPROVED") return { label: "Approved", color: "success" as const };
  if (s === "REJECTED") return { label: "Rejected", color: "error" as const };
  return { label: "Pending", color: "warning" as const };
};

export default function RetailerBankDepositPage() {
  const [banks, setBanks] = useState<EnabledBank[]>([]);
  const [profileCtx, setProfileCtx] = useState<RetailerContext | null>(null);
  const [recentSlips, setRecentSlips] = useState<BankDepositSlipRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [form, setForm] = useState({
    company_deposit_bank_ref_id: "",
    txn_amount: "",
    source_bank_name: "State Bank of India (SBI)",
    custom_source_bank: "",
    depositor_name: "",
    deposit_mode: "CASH",
    cheque_or_utr_no: "",
    deposit_date: new Date().toISOString().slice(0, 10),
    retailer_remarks: "",
  });

  const [denoms, setDenoms] = useState<Record<string, string>>({
    "500": "",
    "200": "",
    "100": "",
    "50": "",
    "20": "",
    "10": "",
    coins: "",
  });

  const [submitting, setSubmitting] = useState(false);
  const [previewSlip, setPreviewSlip] = useState<BankDepositSlipRecord | null>(null);
  const [printOpen, setPrintOpen] = useState(false);

  // Proof of deposit upload state
  const [ackSlipId, setAckSlipId] = useState<string>("");
  const [ackFile, setAckFile] = useState<File | null>(null);
  const [ackUtr, setAckUtr] = useState("");
  const [ackRemarks, setAckRemarks] = useState("");
  const [uploadingAck, setUploadingAck] = useState(false);

  const selectedBank = useMemo(
    () => banks.find((b) => String(b.bank_ref_id) === String(form.company_deposit_bank_ref_id)) || null,
    [banks, form.company_deposit_bank_ref_id]
  );

  const amountWords = useMemo(() => amountToIndianWords(form.txn_amount), [form.txn_amount]);

  const cashTotal = useMemo(() => {
    let total = 0;
    for (const n of DENOM_NOTES) {
      total += (Number(denoms[String(n)]) || 0) * n;
    }
    total += Number(denoms.coins) || 0;
    return Math.round(total * 100) / 100;
  }, [denoms]);

  const cashMismatch = useMemo(() => {
    if (form.deposit_mode !== "CASH") return false;
    const amt = Number(form.txn_amount) || 0;
    return amt > 0 && Math.abs(cashTotal - amt) > 0.01;
  }, [form.deposit_mode, form.txn_amount, cashTotal]);

  const effectiveSourceBank =
    form.source_bank_name === "Other Bank" ? form.custom_source_bank.trim() : form.source_bank_name;

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [bankRes, ctxRes, histRes] = await Promise.all([
        apiClient.get("/retailer/bank-deposits/banks"),
        apiClient.get("/retailer/bank-deposits/profile-context"),
        apiClient.get("/retailer/bank-deposits", { params: { page: 1, limit: 10 } }),
      ]);
      const bankList: EnabledBank[] = bankRes.data?.banks || [];
      setBanks(bankList);
      if (bankList.length > 0) {
        setForm((prev) => ({
          ...prev,
          company_deposit_bank_ref_id: prev.company_deposit_bank_ref_id || String(bankList[0].bank_ref_id),
        }));
      }
      if (ctxRes.data) {
        setProfileCtx(ctxRes.data);
        setForm((prev) => ({
          ...prev,
          depositor_name: prev.depositor_name || ctxRes.data.owner_name || ctxRes.data.retailer_name || "",
        }));
      }
      const items: BankDepositSlipRecord[] = histRes.data?.items || [];
      setRecentSlips(items);
      const pendingUpload = items.filter((s) => s.txn_status !== "CREDITED" && s.txn_status !== "APPROVED" && s.txn_status !== "REJECTED");
      if (pendingUpload.length > 0 && !ackSlipId) {
        setAckSlipId(String(pendingUpload[0].slip_ref_id));
        setAckUtr(pendingUpload[0].utr_number || pendingUpload[0].cheque_or_utr_no || "");
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to load bank deposit configuration.");
    } finally {
      setLoading(false);
    }
  }, [ackSlipId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const buildPreviewSlip = (): BankDepositSlipRecord | null => {
    if (!selectedBank || !profileCtx) return null;
    const amt = Number(form.txn_amount) || 0;
    return {
      slip_ref_id: 0,
      deposit_ref_no: "PREVIEW-DRAFT",
      company_name: profileCtx.company_name,
      retailer_code: profileCtx.retailer_code,
      retailer_business_name: profileCtx.retailer_name,
      dest_bank_name: selectedBank.bank_name,
      dest_account_holder: selectedBank.account_holder_name,
      dest_account_number: selectedBank.account_number,
      dest_ifsc_code: selectedBank.ifsc_code,
      dest_branch_name: selectedBank.branch_name,
      dest_account_type: selectedBank.account_type,
      source_bank_name: effectiveSourceBank || "—",
      depositor_name: form.depositor_name || profileCtx.owner_name,
      depositor_mobile: profileCtx.registered_mobile,
      deposit_mode: form.deposit_mode,
      cheque_or_utr_no: form.cheque_or_utr_no || null,
      utr_number: form.cheque_or_utr_no || null,
      cash_denominations:
        form.deposit_mode === "CASH"
          ? {
              "500": Number(denoms["500"]) || 0,
              "200": Number(denoms["200"]) || 0,
              "100": Number(denoms["100"]) || 0,
              "50": Number(denoms["50"]) || 0,
              "20": Number(denoms["20"]) || 0,
              "10": Number(denoms["10"]) || 0,
              coins: Number(denoms.coins) || 0,
              grand_total: cashTotal,
            }
          : null,
      txn_amount: amt,
      amount_in_words: amountWords,
      processing_charge: 0,
      gst_amount: 0,
      total_debit_charges: 0,
      net_credit_amount: amt,
      deposit_date: form.deposit_date,
      retailer_remarks: form.retailer_remarks || null,
      txn_status: "PREVIEW",
    };
  };

  const handlePreview = () => {
    const p = buildPreviewSlip();
    if (!p || p.txn_amount <= 0) {
      setError("Please select a bank and enter a valid deposit amount before previewing.");
      return;
    }
    setPreviewSlip(p);
    setPrintOpen(true);
  };

  const handleGenerateSlip = async () => {
    if (!selectedBank) {
      setError("Please select an enabled company bank account.");
      return;
    }
    const amt = Number(form.txn_amount);
    if (!amt || amt <= 0) {
      setError("Please enter a valid deposit amount.");
      return;
    }
    if (form.deposit_mode === "CASH" && Math.abs(cashTotal - amt) > 0.01) {
      setError(`Cash denomination total (${fmtINR(cashTotal)}) must match Deposit Amount (${fmtINR(amt)}).`);
      return;
    }
    if (!effectiveSourceBank) {
      setError("Please select or enter the source bank.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const payload: any = {
        company_deposit_bank_ref_id: selectedBank.bank_ref_id,
        txn_amount: amt,
        source_bank_name: effectiveSourceBank,
        depositor_name: form.depositor_name || profileCtx?.owner_name,
        deposit_mode: form.deposit_mode,
        cheque_or_utr_no: form.cheque_or_utr_no || undefined,
        deposit_date: form.deposit_date,
        retailer_remarks: form.retailer_remarks || undefined,
      };
      if (form.deposit_mode === "CASH") {
        payload.cash_denominations = {
          "500": Number(denoms["500"]) || 0,
          "200": Number(denoms["200"]) || 0,
          "100": Number(denoms["100"]) || 0,
          "50": Number(denoms["50"]) || 0,
          "20": Number(denoms["20"]) || 0,
          "10": Number(denoms["10"]) || 0,
          coins: Number(denoms.coins) || 0,
        };
      }
      const res = await apiClient.post("/retailer/bank-deposits", payload);
      const slip: BankDepositSlipRecord = res.data?.deposit;
      setPreviewSlip(slip);
      setPrintOpen(true);
      setAckSlipId(String(slip.slip_ref_id));
      setAckUtr(slip.utr_number || slip.cheque_or_utr_no || "");
      setSuccess(`Deposit Slip ${slip.deposit_ref_no} generated! Print it and upload the bank-stamped receipt below after depositing.`);
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to generate deposit slip.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleUploadProof = async () => {
    if (!ackSlipId || !ackFile) {
      setError("Please select a generated deposit reference and upload the bank-stamped receipt (PDF/JPG/PNG).");
      return;
    }
    setUploadingAck(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", ackFile);
      if (ackUtr) fd.append("utr_number", ackUtr);
      if (ackRemarks) fd.append("remarks", ackRemarks);
      const res = await apiClient.post(`/retailer/bank-deposits/${ackSlipId}/upload-ack`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setSuccess(`Bank-stamped receipt uploaded for ${res.data?.deposit?.deposit_ref_no}. Status: Pending Admin Verification.`);
      setAckFile(null);
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to upload receipt.");
    } finally {
      setUploadingAck(false);
    }
  };

  const acctDigits = (selectedBank?.account_number || "").split("");

  return (
    <Box sx={{ p: { xs: 1.5, md: 2.5 }, maxWidth: 1320, mx: "auto" }}>
      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1.5} sx={{ mb: 2 }}>
        <Stack direction="row" spacing={1.25} alignItems="center">
          <AccountBalanceRoundedIcon sx={{ fontSize: 30, color: "#1E3A8A" }} />
          <Box>
            <Typography variant="h5" fontWeight={800} color="#0F172A">
              Bank Account Deposit Slip
            </Typography>
            <Typography variant="caption" color="text.secondary">
              Traditional Bank Pay-In Declaration Slip • Generate, Print/PDF, and Upload Bank-Stamped Proof of Deposit
            </Typography>
          </Box>
        </Stack>
        <Button component={Link} href="/retailer/bank-deposit/history" variant="outlined" startIcon={<HistoryRoundedIcon />} sx={{ borderRadius: 2, fontWeight: 700 }}>
          Full Deposit History
        </Button>
      </Stack>

      {error && <Alert severity="error" onClose={() => setError(null)} sx={{ mb: 2 }}>{error}</Alert>}
      {success && <Alert severity="success" onClose={() => setSuccess(null)} sx={{ mb: 2 }}>{success}</Alert>}

      {loading ? (
        <Box sx={{ py: 6, textAlign: "center" }}><CircularProgress /></Box>
      ) : banks.length === 0 ? (
        <Alert severity="info">No enabled company bank accounts are configured. Please contact Admin.</Alert>
      ) : (
        /* ── TRADITIONAL LIGHT-BLUE BANK DEPOSIT SLIP FORM ── */
        <Box
          sx={{
            border: "2px solid #1E3A8A",
            borderRadius: 1.5,
            bgcolor: "#EFF6FF",
            overflow: "hidden",
            boxShadow: "0 8px 28px rgba(30, 58, 138, 0.12)",
            mb: 3,
          }}
        >
          {/* Dark-Blue Bank Form Header */}
          <Box
            sx={{
              bgcolor: "#1E3A8A",
              color: "#FFFFFF",
              px: 2.5,
              py: 1.5,
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 1.5,
            }}
          >
            <Box>
              <Typography variant="h6" fontWeight={800} letterSpacing="0.4px">
                {selectedBank?.bank_name || "BANK DEPOSIT SLIP"} — PAY-IN / DEPOSIT DECLARATION
              </Typography>
              <Typography variant="caption" sx={{ opacity: 0.9 }}>
                Branch: {selectedBank?.branch_name || "Main Branch"} | Company: {profileCtx?.company_name} ({profileCtx?.company_details})
              </Typography>
            </Box>
            <Chip
              label="DEPOSIT DECLARATION SLIP"
              size="small"
              sx={{ bgcolor: "rgba(255,255,255,0.18)", color: "#FFF", fontWeight: 800, fontSize: "11px" }}
            />
          </Box>

          {/* Auto-Populated Read-Only Retailer & Company Strip */}
          <Box
            sx={{
              display: "grid",
              gridTemplateColumns: { xs: "1fr", sm: "repeat(4, 1fr)" },
              borderBottom: "1.5px solid #1E3A8A",
              bgcolor: "#DBEAFE",
            }}
          >
            <Box sx={{ p: 1.25, borderRight: { sm: "1px solid #93C5FD" } }}>
              <Typography variant="caption" fontWeight={800} color="#1E3A8A">RETAILER NAME (AUTO)</Typography>
              <Typography variant="body2" fontWeight={700}>{profileCtx?.retailer_name} ({profileCtx?.retailer_code})</Typography>
            </Box>
            <Box sx={{ p: 1.25, borderRight: { sm: "1px solid #93C5FD" } }}>
              <Typography variant="caption" fontWeight={800} color="#1E3A8A">COMPANY NAME (AUTO)</Typography>
              <Typography variant="body2" fontWeight={700}>{profileCtx?.company_name}</Typography>
            </Box>
            <Box sx={{ p: 1.25, borderRight: { sm: "1px solid #93C5FD" } }}>
              <Typography variant="caption" fontWeight={800} color="#1E3A8A">REGISTERED MOBILE (AUTO)</Typography>
              <Typography variant="body2" fontWeight={700}>{profileCtx?.registered_mobile || "—"}</Typography>
            </Box>
            <Box sx={{ p: 1.25 }}>
              <Typography variant="caption" fontWeight={800} color="#1E3A8A">DEPOSIT DATE</Typography>
              <TextField
                type="date"
                size="small"
                fullWidth
                value={form.deposit_date}
                onChange={(e) => setForm({ ...form, deposit_date: e.target.value })}
                sx={{ bgcolor: "#FFFFFF", mt: 0.25 }}
              />
            </Box>
          </Box>

          {/* Structured Two-Column Bank Slip Body */}
          <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", lg: "1fr 1.1fr" } }}>
            {/* Left Section: Destination Bank & Deposit Details */}
            <Box sx={{ p: 2, borderRight: { lg: "1.5px dashed #1E3A8A" }, borderBottom: { xs: "1.5px dashed #1E3A8A", lg: "none" } }}>
              <Typography variant="subtitle2" fontWeight={800} color="#1E3A8A" sx={{ mb: 1 }}>
                1. CREDIT TO COMPANY BANK ACCOUNT (ENABLED ONLY)
              </Typography>
              <TextField
                select
                label="Select Enabled Company Bank Account"
                size="small"
                fullWidth
                value={form.company_deposit_bank_ref_id}
                onChange={(e) => setForm({ ...form, company_deposit_bank_ref_id: e.target.value })}
                sx={{ bgcolor: "#FFFFFF", mb: 1.5 }}
              >
                {banks.map((b) => (
                  <MenuItem key={b.bank_ref_id} value={String(b.bank_ref_id)}>
                    {b.bank_name} — {b.branch_name || "Main"} — {b.account_number}
                  </MenuItem>
                ))}
              </TextField>

              {selectedBank && (
                <Box sx={{ border: "1px solid #64748B", bgcolor: "#FFFFFF", p: 1.25, mb: 1.75 }}>
                  <Typography variant="caption" fontWeight={800} color="#475569">ACCOUNT NUMBER ({selectedBank.account_type})</Typography>
                  <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.4, my: 0.5 }}>
                    {acctDigits.map((d, i) => (
                      <Box key={i} sx={{ width: 22, height: 26, border: "1px solid #1E3A8A", display: "flex", alignItems: "center", justifyContent: "center", fontFamily: "monospace", fontWeight: 800, bgcolor: "#EFF6FF" }}>
                        {d}
                      </Box>
                    ))}
                  </Box>
                  <Typography variant="caption" display="block"><strong>Account Holder:</strong> {selectedBank.account_holder_name}</Typography>
                  <Typography variant="caption" display="block"><strong>IFSC:</strong> {selectedBank.ifsc_code} &nbsp;|&nbsp; <strong>Branch:</strong> {selectedBank.branch_name || "Main Branch"}</Typography>
                </Box>
              )}

              <Typography variant="subtitle2" fontWeight={800} color="#1E3A8A" sx={{ mb: 1 }}>
                2. SOURCE BANK &amp; DEPOSIT PARTICULARS
              </Typography>
              <Stack spacing={1.5}>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                  <TextField
                    select
                    label="Deposit Type"
                    size="small"
                    fullWidth
                    value={form.deposit_mode}
                    onChange={(e) => setForm({ ...form, deposit_mode: e.target.value })}
                    sx={{ bgcolor: "#FFFFFF" }}
                  >
                    <MenuItem value="CASH">Cash</MenuItem>
                    <MenuItem value="CHEQUE">Cheque</MenuItem>
                    <MenuItem value="DD">DD (Demand Draft)</MenuItem>
                    <MenuItem value="NEFT">NEFT</MenuItem>
                    <MenuItem value="RTGS">RTGS</MenuItem>
                    <MenuItem value="IMPS">IMPS</MenuItem>
                  </TextField>
                  <TextField
                    select
                    label="Source Bank"
                    size="small"
                    fullWidth
                    value={form.source_bank_name}
                    onChange={(e) => setForm({ ...form, source_bank_name: e.target.value })}
                    sx={{ bgcolor: "#FFFFFF" }}
                  >
                    {SOURCE_BANKS.map((sb) => (
                      <MenuItem key={sb} value={sb}>{sb}</MenuItem>
                    ))}
                  </TextField>
                </Stack>

                {form.source_bank_name === "Other Bank" && (
                  <TextField
                    label="Enter Source Bank Name"
                    size="small"
                    fullWidth
                    value={form.custom_source_bank}
                    onChange={(e) => setForm({ ...form, custom_source_bank: e.target.value })}
                    sx={{ bgcolor: "#FFFFFF" }}
                  />
                )}

                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                  <TextField
                    label={form.deposit_mode === "CHEQUE" ? "Cheque Number" : form.deposit_mode === "DD" ? "DD Number" : "Cheque / DD / Transaction Ref"}
                    size="small"
                    fullWidth
                    value={form.cheque_or_utr_no}
                    onChange={(e) => setForm({ ...form, cheque_or_utr_no: e.target.value })}
                    sx={{ bgcolor: "#FFFFFF" }}
                  />
                  <TextField
                    label="Depositor Name"
                    size="small"
                    fullWidth
                    value={form.depositor_name}
                    onChange={(e) => setForm({ ...form, depositor_name: e.target.value })}
                    sx={{ bgcolor: "#FFFFFF" }}
                  />
                </Stack>

                <TextField
                  label="Remarks"
                  size="small"
                  fullWidth
                  value={form.retailer_remarks}
                  onChange={(e) => setForm({ ...form, retailer_remarks: e.target.value })}
                  sx={{ bgcolor: "#FFFFFF" }}
                />
              </Stack>
            </Box>

            {/* Right Section: Deposit Amount, Words, and Cash Denomination Table */}
            <Box sx={{ p: 2 }}>
              <Typography variant="subtitle2" fontWeight={800} color="#1E3A8A" sx={{ mb: 1 }}>
                3. DEPOSIT AMOUNT &amp; {form.deposit_mode === "CASH" ? "CASH DENOMINATION" : "TRANSFER SUMMARY"}
              </Typography>

              <Box sx={{ border: "1px solid #64748B", bgcolor: "#FFFFFF", p: 1.5, mb: 1.5 }}>
                <TextField
                  label="Deposit Amount (₹ INR)"
                  type="number"
                  size="small"
                  required
                  fullWidth
                  value={form.txn_amount}
                  onChange={(e) => setForm({ ...form, txn_amount: e.target.value })}
                />
                <Typography variant="caption" sx={{ display: "block", mt: 0.75, fontWeight: 800, color: "#1E3A8A" }}>
                  Amount in Words: {amountWords}
                </Typography>
              </Box>

              {form.deposit_mode === "CASH" && (
                <Box sx={{ mb: 1.5 }}>
                  <TableContainer sx={{ border: "1px solid #475569", bgcolor: "#FFFFFF" }}>
                    <Table size="small">
                      <TableHead sx={{ bgcolor: "#DBEAFE" }}>
                        <TableRow>
                          <TableCell sx={{ fontWeight: 800, py: 0.6 }}>Denomination</TableCell>
                          <TableCell sx={{ fontWeight: 800, py: 0.6 }} align="center">Quantity</TableCell>
                          <TableCell sx={{ fontWeight: 800, py: 0.6 }} align="right">Amount (₹)</TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {DENOM_NOTES.map((note) => {
                          const qty = Number(denoms[String(note)]) || 0;
                          return (
                            <TableRow key={note}>
                              <TableCell sx={{ fontWeight: 700, py: 0.4 }}>₹ {note} ×</TableCell>
                              <TableCell align="center" sx={{ py: 0.4, width: 120 }}>
                                <TextField
                                  type="number"
                                  size="small"
                                  inputProps={{ min: 0, style: { textAlign: "center", padding: "3px 6px" } }}
                                  value={denoms[String(note)]}
                                  onChange={(e) => setDenoms({ ...denoms, [String(note)]: e.target.value })}
                                />
                              </TableCell>
                              <TableCell align="right" sx={{ fontFamily: "monospace", fontWeight: 700, py: 0.4 }}>
                                {(qty * note).toLocaleString("en-IN")}
                              </TableCell>
                            </TableRow>
                          );
                        })}
                        <TableRow>
                          <TableCell sx={{ fontWeight: 700, py: 0.4 }}>Coins (₹)</TableCell>
                          <TableCell align="center" sx={{ py: 0.4 }}>—</TableCell>
                          <TableCell align="right" sx={{ py: 0.4, width: 130 }}>
                            <TextField
                              type="number"
                              size="small"
                              inputProps={{ min: 0, style: { textAlign: "right", padding: "3px 6px" } }}
                              value={denoms.coins}
                              onChange={(e) => setDenoms({ ...denoms, coins: e.target.value })}
                            />
                          </TableCell>
                        </TableRow>
                        <TableRow sx={{ bgcolor: cashMismatch ? "#FEF2F2" : "#F0FDF4" }}>
                          <TableCell colSpan={2} sx={{ fontWeight: 800 }}>CASH GRAND TOTAL</TableCell>
                          <TableCell align="right" sx={{ fontFamily: "monospace", fontWeight: 800, color: cashMismatch ? "error.main" : "success.main" }}>
                            {fmtINR(cashTotal)}
                          </TableCell>
                        </TableRow>
                      </TableBody>
                    </Table>
                  </TableContainer>
                  {cashMismatch && (
                    <Alert severity="warning" sx={{ mt: 1, py: 0.25, fontSize: "11.5px" }}>
                      Cash Grand Total ({fmtINR(cashTotal)}) must equal Deposit Amount ({fmtINR(Number(form.txn_amount) || 0)}).
                    </Alert>
                  )}
                </Box>
              )}

              <Stack direction="row" spacing={1.5} flexWrap="wrap">
                <Button variant="outlined" startIcon={<VisibilityRoundedIcon />} onClick={handlePreview} sx={{ fontWeight: 700, bgcolor: "#FFFFFF" }}>
                  Preview Deposit Slip
                </Button>
                <Button variant="contained" startIcon={<PrintRoundedIcon />} onClick={handleGenerateSlip} disabled={submitting || cashMismatch} sx={{ fontWeight: 700, bgcolor: "#1E3A8A" }}>
                  {submitting ? "Generating..." : "Generate & Print / PDF Slip"}
                </Button>
              </Stack>
            </Box>
          </Box>

          <Box sx={{ bgcolor: "#FEF3C7", borderTop: "1px solid #F59E0B", px: 2, py: 0.75 }}>
            <Typography variant="caption" color="#92400E" fontWeight={700}>
              Important: The generated slip is the retailer&apos;s deposit declaration only. It is NOT a bank-issued receipt. Upload the actual bank-stamped receipt below as proof of deposit.
            </Typography>
          </Box>
        </Box>
      )}

      {/* ── SEPARATE BANK-STAMPED RECEIPT UPLOAD & SUBMITTED HISTORY ── */}
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", lg: "1fr 1.35fr" }, gap: 2.5 }}>
        <Box sx={{ border: "1px solid #CBD5E1", borderRadius: 2.5, p: 2, bgcolor: "#FFFFFF" }}>
          <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
            <CloudUploadRoundedIcon color="secondary" />
            <Typography variant="h6" fontWeight={800}>Upload Bank-Stamped Receipt (Proof)</Typography>
          </Stack>
          <Stack spacing={1.5}>
            <TextField
              select
              label="Select Generated Deposit Slip"
              size="small"
              fullWidth
              value={ackSlipId}
              onChange={(e) => setAckSlipId(e.target.value)}
            >
              {recentSlips
                .filter((s) => s.txn_status !== "CREDITED" && s.txn_status !== "APPROVED" && s.txn_status !== "REJECTED")
                .map((s) => (
                  <MenuItem key={s.slip_ref_id} value={String(s.slip_ref_id)}>
                    {s.deposit_ref_no} — {fmtINR(s.txn_amount)} ({s.deposit_mode})
                  </MenuItem>
                ))}
            </TextField>
            <TextField label="UTR / Bank Reference No." size="small" fullWidth value={ackUtr} onChange={(e) => setAckUtr(e.target.value)} />
            <Box sx={{ border: "1.5px dashed #94A3B8", borderRadius: 2, p: 1.5, textAlign: "center", bgcolor: "#F8FAFC" }}>
              <input id="bank-proof-upload" type="file" accept=".pdf,.jpg,.jpeg,.png" style={{ display: "none" }} onChange={(e) => setAckFile(e.target.files?.[0] || null)} />
              <label htmlFor="bank-proof-upload">
                <Button component="span" variant="outlined" size="small" startIcon={<CloudUploadRoundedIcon />}>
                  {ackFile ? ackFile.name : "Select Bank-Stamped Receipt (PDF, JPG, PNG)"}
                </Button>
              </label>
            </Box>
            <TextField label="Submission Remarks" size="small" fullWidth value={ackRemarks} onChange={(e) => setAckRemarks(e.target.value)} />
            <Button variant="contained" color="secondary" onClick={handleUploadProof} disabled={uploadingAck || !ackSlipId} sx={{ fontWeight: 700 }}>
              {uploadingAck ? "Submitting..." : "Submit Proof of Deposit"}
            </Button>
          </Stack>
        </Box>

        <Box sx={{ border: "1px solid #CBD5E1", borderRadius: 2.5, p: 2, bgcolor: "#FFFFFF" }}>
          <Typography variant="h6" fontWeight={800} sx={{ mb: 1.5 }}>Submitted Deposit History</Typography>
          <TableContainer>
            <Table size="small">
              <TableHead sx={{ bgcolor: "#F8FAFC" }}>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700 }}>Ref / Date</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Bank &amp; Mode</TableCell>
                  <TableCell align="right" sx={{ fontWeight: 700 }}>Amount</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
                  <TableCell align="right" sx={{ fontWeight: 700 }}>Slip / Proof</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {recentSlips.slice(0, 6).map((row) => {
                  const st = mapDisplayStatus(row.txn_status);
                  return (
                    <TableRow key={row.slip_ref_id} hover>
                      <TableCell>
                        <Typography variant="caption" fontWeight={800} display="block">{row.deposit_ref_no}</Typography>
                        <Typography variant="caption" color="text.secondary">{row.deposit_date}</Typography>
                      </TableCell>
                      <TableCell>
                        <Typography variant="caption" fontWeight={700} display="block">{row.dest_bank_name}</Typography>
                        <Typography variant="caption" color="text.secondary">{row.deposit_mode}</Typography>
                      </TableCell>
                      <TableCell align="right" sx={{ fontWeight: 700 }}>{fmtINR(row.txn_amount)}</TableCell>
                      <TableCell><Chip label={st.label} color={st.color} size="small" /></TableCell>
                      <TableCell align="right">
                        <Button size="small" onClick={() => { setPreviewSlip(row); setPrintOpen(true); }} startIcon={<PrintRoundedIcon />}>
                          Slip
                        </Button>
                        {row.ack_file_url && (
                          <Button size="small" href={row.ack_file_url} target="_blank" rel="noopener noreferrer" startIcon={<DownloadRoundedIcon />}>
                            Proof
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
                {recentSlips.length === 0 && (
                  <TableRow><TableCell colSpan={5} align="center" sx={{ py: 3, color: "text.secondary" }}>No deposits submitted yet.</TableCell></TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </Box>
      </Box>

      <DepositSlipPrintModal open={printOpen} onClose={() => setPrintOpen(false)} slip={previewSlip} mode="slip" />
    </Box>
  );
}
