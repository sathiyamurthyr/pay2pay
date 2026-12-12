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
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import EditRoundedIcon from "@mui/icons-material/EditRounded";
import VisibilityRoundedIcon from "@mui/icons-material/VisibilityRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import apiClient from "@/lib/api";
import { AlertBanner } from "@/components/common/AlertBanner";
import { amountToIndianWords } from "@/utils/inr-words";
import { BankDepositSlip, EnabledBankOption } from "@/components/bank-deposit/BankDepositSlip";
import { BankDepositSlipRecord, DepositSlipPrintModal } from "@/components/bank-deposit/DepositSlipPrintModal";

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
  const [banks, setBanks] = useState<EnabledBankOption[]>([]);
  const [profileCtx, setProfileCtx] = useState<RetailerContext | null>(null);
  const [recentSlips, setRecentSlips] = useState<BankDepositSlipRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [editable, setEditable] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const [form, setForm] = useState({
    company_deposit_bank_ref_id: "",
    txn_amount: "50000",
    source_bank_name: "State Bank of India (SBI)",
    custom_source_bank: "",
    depositor_name: "",
    deposit_mode: "CASH",
    cheque_or_utr_no: "",
    deposit_date: new Date().toISOString().slice(0, 10),
    retailer_remarks: "",
  });

  const [denoms, setDenoms] = useState<Record<string, string>>({
    "500": "100",
    "200": "",
    "100": "",
    "50": "",
    "20": "",
    "10": "",
    coins: "",
  });

  const [savedSlipRefNo, setSavedSlipRefNo] = useState<string | null>(null);
  const [historyModalSlip, setHistoryModalSlip] = useState<BankDepositSlipRecord | null>(null);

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
      const bankList: EnabledBankOption[] = bankRes.data?.banks || [];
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

  const currentSlipData = useMemo(() => {
    const amt = Number(form.txn_amount) || 0;
    return {
      deposit_ref_no: savedSlipRefNo || "DRAFT-SLIP",
      company_name: profileCtx?.company_name || "Company",
      company_details: profileCtx?.company_details || "",
      retailer_code: profileCtx?.retailer_code || "RET",
      retailer_business_name: profileCtx?.retailer_name || "Retailer",
      dest_bank_name: selectedBank?.bank_name || "Select Bank",
      dest_account_holder: selectedBank?.account_holder_name || "—",
      dest_account_number: selectedBank?.account_number || "",
      dest_ifsc_code: selectedBank?.ifsc_code || "—",
      dest_branch_name: selectedBank?.branch_name || "Main Branch",
      dest_account_type: selectedBank?.account_type || "CURRENT",
      source_bank_name: effectiveSourceBank || form.source_bank_name,
      depositor_name: form.depositor_name || profileCtx?.owner_name || "",
      depositor_mobile: profileCtx?.registered_mobile || "",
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
      deposit_date: form.deposit_date,
      retailer_remarks: form.retailer_remarks || null,
      txn_status: savedSlipRefNo ? "SLIP_GENERATED" : "DRAFT",
    };
  }, [savedSlipRefNo, profileCtx, selectedBank, effectiveSourceBank, form, denoms, cashTotal, amountWords]);

  const handleFieldChange = (field: string, value: string) => {
    setSavedSlipRefNo(null);
    setForm((prev) => ({ ...prev, [field]: value }));
  };

  const handleDenomChange = (key: string, value: string) => {
    setSavedSlipRefNo(null);
    setDenoms((prev) => ({ ...prev, [key]: value }));
  };

  const triggerUnifiedPrint = () => {
    setEditable(false);
    setTimeout(() => {
      window.print();
    }, 80);
  };

  const handleSubmitSlip = async () => {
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
      setError(`Cash denomination total (${fmtINR(cashTotal)}) must equal Deposit Amount (${fmtINR(amt)}).`);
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
      setSavedSlipRefNo(slip.deposit_ref_no);
      setEditable(false);
      setAckSlipId(String(slip.slip_ref_id));
      setAckUtr(slip.utr_number || slip.cheque_or_utr_no || "");
      setSuccess(`Deposit Slip ${slip.deposit_ref_no} submitted! You can Print or Download PDF above, and upload the bank-stamped receipt below.`);
      await loadData();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to submit deposit slip.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleUploadProof = async () => {
    if (!ackSlipId || !ackFile) {
      setError("Please select a deposit slip reference and attach the bank-stamped receipt (PDF/JPG/PNG).");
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

  return (
    <Box sx={{ p: { xs: 1.5, md: 2.5 }, maxWidth: 1180, mx: "auto" }}>
      {/* Top Toolbar (Hidden on Print) */}
      <Stack
        className="no-print"
        direction={{ xs: "column", md: "row" }}
        justifyContent="space-between"
        alignItems={{ md: "center" }}
        spacing={1.5}
        sx={{ mb: 2 }}
      >
        <Stack direction="row" spacing={1.25} alignItems="center">
          <AccountBalanceRoundedIcon sx={{ fontSize: 30, color: "#1E3A8A" }} />
          <Box>
            <Typography variant="h5" fontWeight={800} color="#0F172A">
              Bank Account Deposit Slip
            </Typography>
            <Typography variant="caption" color="text.secondary">
              Traditional Bank Pay-In Slip • Same layout on screen and A4 print
            </Typography>
          </Box>
        </Stack>

        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          <Button
            variant={editable ? "contained" : "outlined"}
            size="small"
            startIcon={editable ? <VisibilityRoundedIcon /> : <EditRoundedIcon />}
            onClick={() => setEditable((prev) => !prev)}
            sx={{ fontWeight: 700 }}
          >
            {editable ? "Preview" : "Edit Details"}
          </Button>
          <Button variant="outlined" size="small" startIcon={<PrintRoundedIcon />} onClick={triggerUnifiedPrint} sx={{ fontWeight: 700 }}>
            Print
          </Button>
          <Button variant="outlined" size="small" startIcon={<DownloadRoundedIcon />} onClick={triggerUnifiedPrint} sx={{ fontWeight: 700 }}>
            Download PDF
          </Button>
          <Button
            variant="contained"
            size="small"
            color="primary"
            startIcon={<CheckCircleRoundedIcon />}
            onClick={handleSubmitSlip}
            disabled={submitting || cashMismatch || banks.length === 0}
            sx={{ fontWeight: 700, bgcolor: "#1E3A8A" }}
          >
            {submitting ? "Submitting..." : "Submit Deposit Slip"}
          </Button>
          <Button component={Link} href="/retailer/bank-deposit/history" variant="text" size="small" startIcon={<HistoryRoundedIcon />} sx={{ fontWeight: 700 }}>
            History
          </Button>
        </Stack>
      </Stack>

      {error && <AlertBanner className="no-print" severity="error" message={error} onClose={() => setError(null)} sx={{ mb: 2 }} />}
      {success && <AlertBanner className="no-print" severity="success" message={success} onClose={() => setSuccess(null)} sx={{ mb: 2 }} />}
      {cashMismatch && (
        <AlertBanner
          className="no-print"
          severity="warning"
          title="Cash Denomination Mismatch"
          message={`Cash denomination total (${fmtINR(cashTotal)}) must equal Deposit Amount (${fmtINR(Number(form.txn_amount) || 0)}).`}
          sx={{ mb: 2 }}
        />
      )}

      {/* ═══ UNIFIED BANK DEPOSIT SLIP (EXACT SAME COMPONENT FOR SCREEN & PRINT) ═══ */}
      {loading ? (
        <Box sx={{ py: 6, textAlign: "center" }}><CircularProgress /></Box>
      ) : banks.length === 0 ? (
        <AlertBanner severity="info" title="No Bank Accounts" message="No enabled company bank accounts are configured. Please contact Admin." />
      ) : (
        <Box sx={{ overflowX: "auto", pb: 1 }}>
          <BankDepositSlip
            slip={currentSlipData}
            mode="slip"
            editable={editable}
            banks={banks}
            selectedBankId={form.company_deposit_bank_ref_id}
            onSelectBank={(id) => handleFieldChange("company_deposit_bank_ref_id", id)}
            sourceBankOptions={SOURCE_BANKS}
            customSourceBank={form.custom_source_bank}
            onChangeField={handleFieldChange}
            denoms={denoms}
            onChangeDenom={handleDenomChange}
            cashTotal={cashTotal}
            cashMismatch={cashMismatch}
          />
        </Box>
      )}

      {/* ═══ SEPARATE BANK-STAMPED RECEIPT PROOF & HISTORY (HIDDEN ON PRINT) ═══ */}
      <Box
        className="no-print"
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "1fr", lg: "1fr 1.35fr" },
          gap: 2.5,
          mt: 3,
        }}
      >
        <Box sx={{ border: "1px solid #CBD5E1", borderRadius: 2.5, p: 2, bgcolor: "#FFFFFF" }}>
          <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
            <CloudUploadRoundedIcon color="secondary" />
            <Typography variant="h6" fontWeight={800}>Upload Bank-Stamped Receipt (Proof)</Typography>
          </Stack>
          <Stack spacing={1.5}>
            <TextField
              select
              label="Select Submitted Deposit Slip"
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
                  {ackFile ? ackFile.name : "Choose Bank-Stamped Receipt (PDF, JPG, PNG)"}
                </Button>
              </label>
            </Box>
            <TextField label="Submission Remarks" size="small" fullWidth value={ackRemarks} onChange={(e) => setAckRemarks(e.target.value)} />
            <Button variant="contained" color="secondary" onClick={handleUploadProof} disabled={uploadingAck || !ackSlipId} sx={{ fontWeight: 700 }}>
              {uploadingAck ? "Uploading..." : "Submit Proof of Deposit"}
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
                        <Button size="small" onClick={() => setHistoryModalSlip(row)} startIcon={<PrintRoundedIcon />}>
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

      <DepositSlipPrintModal open={Boolean(historyModalSlip)} onClose={() => setHistoryModalSlip(null)} slip={historyModalSlip} mode="slip" />
    </Box>
  );
}
