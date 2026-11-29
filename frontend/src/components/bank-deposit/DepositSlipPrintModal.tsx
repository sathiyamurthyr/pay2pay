"use client";

import React from "react";
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Box,
  Typography,
  Divider,
  Chip,
  Alert,
} from "@mui/material";
import PrintRoundedIcon from "@mui/icons-material/PrintRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import CloseRoundedIcon from "@mui/icons-material/CloseRounded";

export interface BankDepositSlipRecord {
  slip_ref_id: number;
  deposit_ref_no: string;
  company_name: string;
  retailer_code: string;
  retailer_business_name: string;
  dest_bank_name: string;
  dest_account_holder: string;
  dest_account_number: string;
  dest_ifsc_code: string;
  dest_branch_name?: string | null;
  dest_account_type: string;
  source_bank_name: string;
  depositor_name: string;
  depositor_mobile?: string | null;
  deposit_mode: string;
  cheque_or_utr_no?: string | null;
  utr_number?: string | null;
  txn_amount: number;
  amount_in_words: string;
  processing_charge: number;
  gst_amount: number;
  total_debit_charges: number;
  net_credit_amount: number;
  deposit_date: string;
  retailer_remarks?: string | null;
  admin_remarks?: string | null;
  rejection_reason?: string | null;
  ack_file_url?: string | null;
  ack_file_name?: string | null;
  txn_status: string;
  wallet_credit_ref?: string | null;
  wallet_txn_id?: string | null;
  credited_at?: string | null;
  approved_by?: string | null;
  approved_at?: string | null;
  created_at?: string | null;
}

interface DepositSlipPrintModalProps {
  open: boolean;
  onClose: () => void;
  slip: BankDepositSlipRecord | null;
  mode?: "slip" | "receipt";
}

const fmtINR = (v: number) =>
  `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export const DepositSlipPrintModal: React.FC<DepositSlipPrintModalProps> = ({
  open,
  onClose,
  slip,
  mode = "slip",
}) => {
  if (!slip) return null;

  const isReceipt = mode === "receipt" && (slip.txn_status === "CREDITED" || slip.txn_status === "APPROVED");

  const handlePrint = () => {
    const html = `
      <!DOCTYPE html>
      <html>
      <head>
        <title>${isReceipt ? "Approval Receipt" : "Bank Deposit Instruction Slip"} - ${slip.deposit_ref_no}</title>
        <style>
          body { font-family: 'Segoe UI', Arial, sans-serif; color: #0f172a; margin: 24px; }
          .sheet { border: 2px solid #1e293b; border-radius: 10px; padding: 20px; max-width: 780px; margin: 0 auto; }
          .hdr { display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #cbd5e1; padding-bottom: 12px; margin-bottom: 14px; }
          .title { font-size: 20px; font-weight: 800; color: #1e3a8a; }
          .sub { font-size: 12px; color: #475569; margin-top: 2px; }
          .notice { background: #fef3c7; border: 1px solid #f59e0b; padding: 8px 12px; border-radius: 6px; font-size: 11.5px; color: #92400e; margin-bottom: 14px; font-weight: 600; }
          .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px 18px; margin-bottom: 14px; }
          .field { border-bottom: 1px dashed #cbd5e1; padding: 5px 0; }
          .lbl { font-size: 10.5px; text-transform: uppercase; color: #64748b; font-weight: 700; }
          .val { font-size: 13px; font-weight: 700; color: #0f172a; margin-top: 2px; }
          .amt-box { background: #f8fafc; border: 1.5px solid #94a3b8; border-radius: 8px; padding: 12px; margin: 12px 0; }
          .sigs { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-top: 28px; }
          .sig-box { border: 1px dashed #94a3b8; border-radius: 8px; height: 74px; padding: 10px; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; font-size: 11.5px; color: #475569; font-weight: 600; }
          @media print { body { margin: 0; } }
        </style>
      </head>
      <body>
        <div class="sheet">
          <div class="hdr">
            <div>
              <div class="title">${slip.company_name}</div>
              <div class="sub">${isReceipt ? "DEPOSIT APPROVAL & WALLET CREDIT RECEIPT" : "BANK DEPOSIT INSTRUCTION SLIP"}</div>
            </div>
            <div style="text-align:right">
              <div class="lbl">Deposit Reference No.</div>
              <div class="val">${slip.deposit_ref_no}</div>
              <div class="sub">Date: ${slip.deposit_date}</div>
            </div>
          </div>

          ${
            !isReceipt
              ? `<div class="notice">IMPORTANT: This is a system-generated deposit instruction slip for bank deposit preparation. It is NOT a bank-issued acknowledgement. Please upload the official bank acknowledgement receipt after depositing funds.</div>`
              : `<div class="notice" style="background:#dcfce7;border-color:#16a34a;color:#166534;">APPROVED &amp; CREDITED — Wallet Credit Ref: ${slip.wallet_credit_ref || "N/A"} | Approved By: ${slip.approved_by || "Admin"}</div>`
          }

          <div class="grid">
            <div class="field"><div class="lbl">Retailer Business Name</div><div class="val">${slip.retailer_business_name}</div></div>
            <div class="field"><div class="lbl">Retailer ID</div><div class="val">${slip.retailer_code}</div></div>
            <div class="field"><div class="lbl">Destination Bank Name</div><div class="val">${slip.dest_bank_name}</div></div>
            <div class="field"><div class="lbl">Destination A/C Holder</div><div class="val">${slip.dest_account_holder}</div></div>
            <div class="field"><div class="lbl">Destination A/C Number</div><div class="val">${slip.dest_account_number}</div></div>
            <div class="field"><div class="lbl">Destination IFSC &amp; Branch</div><div class="val">${slip.dest_ifsc_code} ${slip.dest_branch_name ? `(${slip.dest_branch_name})` : ""}</div></div>
            <div class="field"><div class="lbl">Source Bank Name</div><div class="val">${slip.source_bank_name}</div></div>
            <div class="field"><div class="lbl">Depositor Name</div><div class="val">${slip.depositor_name}</div></div>
            <div class="field"><div class="lbl">Payment / Deposit Mode</div><div class="val">${slip.deposit_mode}</div></div>
            <div class="field"><div class="lbl">Cheque / UTR / Ref No.</div><div class="val">${slip.utr_number || slip.cheque_or_utr_no || "—"}</div></div>
          </div>

          <div class="amt-box">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <div>
                <div class="lbl">Deposit Amount (Numbers)</div>
                <div style="font-size:22px;font-weight:800;color:#1e3a8a;">${fmtINR(slip.txn_amount)}</div>
              </div>
              <div style="text-align:right;max-width:60%;">
                <div class="lbl">Deposit Amount (In Words)</div>
                <div class="val">${slip.amount_in_words}</div>
              </div>
            </div>
            ${
              isReceipt
                ? `<hr style="border:none;border-top:1px solid #cbd5e1;margin:10px 0;" />
                   <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;font-size:12px;">
                     <div><span class="lbl">Processing Charge</span><div class="val">${fmtINR(slip.processing_charge)}</div></div>
                     <div><span class="lbl">GST on Charges</span><div class="val">${fmtINR(slip.gst_amount)}</div></div>
                     <div><span class="lbl">Total Debit Charges</span><div class="val">${fmtINR(slip.total_debit_charges)}</div></div>
                     <div><span class="lbl">Net Wallet Credit</span><div class="val" style="color:#15803d;">${fmtINR(slip.net_credit_amount)}</div></div>
                   </div>`
                : ""
            }
          </div>

          <div class="field"><div class="lbl">Remarks</div><div class="val">${slip.retailer_remarks || "—"}</div></div>

          <div class="sigs">
            <div class="sig-box">Authorized Signature (Depositor / Retailer)</div>
            <div class="sig-box">Bank Acknowledgement / Stamp Section</div>
          </div>
        </div>
        <script>window.onload = function() { window.print(); };</script>
      </body>
      </html>
    `;
    const win = window.open("", "_blank", "width=900,height=720");
    if (win) {
      win.document.open();
      win.document.write(html);
      win.document.close();
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontWeight: 800 }}>
        <span>{isReceipt ? "Approval & Wallet Credit Receipt" : "Bank Deposit Instruction Slip"}</span>
        <Chip label={slip.txn_status.replace(/_/g, " ")} color={isReceipt ? "success" : "primary"} size="small" />
      </DialogTitle>
      <DialogContent dividers>
        {!isReceipt ? (
          <Alert severity="warning" sx={{ mb: 2, fontSize: "12.5px" }}>
            This is a generated deposit instruction slip for preparing your bank deposit. It is{" "}
            <strong>not</strong> an official bank-issued acknowledgement. Upload the actual bank receipt after depositing.
          </Alert>
        ) : (
          <Alert severity="success" sx={{ mb: 2, fontSize: "12.5px" }}>
            Approved by <strong>{slip.approved_by || "Admin"}</strong> • Wallet Credit Ref:{" "}
            <strong>{slip.wallet_credit_ref}</strong>
          </Alert>
        )}

        <Box sx={{ border: "1.5px solid #CBD5E1", borderRadius: 2.5, p: 2.5, bgcolor: "#F8FAFC" }}>
          <Box sx={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 1, mb: 2 }}>
            <Box>
              <Typography variant="h6" sx={{ fontWeight: 800, color: "#1E3A8A" }}>
                {slip.company_name}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                {slip.retailer_business_name} ({slip.retailer_code})
              </Typography>
            </Box>
            <Box sx={{ textAlign: { xs: "left", sm: "right" } }}>
              <Typography variant="caption" color="text.secondary">
                Deposit Ref No.
              </Typography>
              <Typography variant="subtitle2" sx={{ fontWeight: 800 }}>
                {slip.deposit_ref_no}
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Deposit Date: {slip.deposit_date}
              </Typography>
            </Box>
          </Box>

          <Divider sx={{ mb: 2 }} />

          <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, gap: 1.5, mb: 2 }}>
            <Box>
              <Typography variant="caption" color="text.secondary">Destination Bank</Typography>
              <Typography variant="body2" fontWeight={700}>{slip.dest_bank_name}</Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary">Account Holder Name</Typography>
              <Typography variant="body2" fontWeight={700}>{slip.dest_account_holder}</Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary">Account Number</Typography>
              <Typography variant="body2" fontWeight={700}>{slip.dest_account_number}</Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary">IFSC & Branch</Typography>
              <Typography variant="body2" fontWeight={700}>
                {slip.dest_ifsc_code} {slip.dest_branch_name ? `(${slip.dest_branch_name})` : ""}
              </Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary">Source Bank</Typography>
              <Typography variant="body2" fontWeight={700}>{slip.source_bank_name}</Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary">Depositor Name</Typography>
              <Typography variant="body2" fontWeight={700}>{slip.depositor_name}</Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary">Payment / Deposit Mode</Typography>
              <Typography variant="body2" fontWeight={700}>{slip.deposit_mode}</Typography>
            </Box>
            <Box>
              <Typography variant="caption" color="text.secondary">Cheque / UTR / Reference No.</Typography>
              <Typography variant="body2" fontWeight={700}>{slip.utr_number || slip.cheque_or_utr_no || "—"}</Typography>
            </Box>
          </Box>

          <Box sx={{ p: 1.75, borderRadius: 2, bgcolor: "#FFFFFF", border: "1px solid #CBD5E1", mb: 2 }}>
            <Box sx={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 1 }}>
              <Box>
                <Typography variant="caption" color="text.secondary">Deposit Amount</Typography>
                <Typography variant="h5" sx={{ fontWeight: 800, color: "#1E3A8A" }}>
                  {fmtINR(slip.txn_amount)}
                </Typography>
              </Box>
              <Box sx={{ maxWidth: 420 }}>
                <Typography variant="caption" color="text.secondary">Amount in Words</Typography>
                <Typography variant="body2" fontWeight={700}>{slip.amount_in_words}</Typography>
              </Box>
            </Box>

            {isReceipt && (
              <>
                <Divider sx={{ my: 1.5 }} />
                <Box sx={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 1 }}>
                  <Box>
                    <Typography variant="caption" color="text.secondary">Processing Charge</Typography>
                    <Typography variant="body2" fontWeight={700}>{fmtINR(slip.processing_charge)}</Typography>
                  </Box>
                  <Box>
                    <Typography variant="caption" color="text.secondary">GST on Charges</Typography>
                    <Typography variant="body2" fontWeight={700}>{fmtINR(slip.gst_amount)}</Typography>
                  </Box>
                  <Box>
                    <Typography variant="caption" color="text.secondary">Total Debit</Typography>
                    <Typography variant="body2" fontWeight={700}>{fmtINR(slip.total_debit_charges)}</Typography>
                  </Box>
                  <Box>
                    <Typography variant="caption" color="text.secondary">Net Wallet Credit</Typography>
                    <Typography variant="body2" fontWeight={800} color="success.main">
                      {fmtINR(slip.net_credit_amount)}
                    </Typography>
                  </Box>
                </Box>
              </>
            )}
          </Box>

          <Typography variant="caption" color="text.secondary">Remarks: {slip.retailer_remarks || "—"}</Typography>

          <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 2, mt: 2.5 }}>
            <Box sx={{ border: "1px dashed #94A3B8", borderRadius: 1.5, p: 2, textAlign: "center", pt: 5 }}>
              <Typography variant="caption" fontWeight={600} color="text.secondary">
                Authorized Signature
              </Typography>
            </Box>
            <Box sx={{ border: "1px dashed #94A3B8", borderRadius: 1.5, p: 2, textAlign: "center", pt: 5 }}>
              <Typography variant="caption" fontWeight={600} color="text.secondary">
                Bank Acknowledgement / Stamp
              </Typography>
            </Box>
          </Box>
        </Box>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button onClick={onClose} startIcon={<CloseRoundedIcon />} color="inherit">
          Close
        </Button>
        <Button onClick={handlePrint} variant="outlined" startIcon={<PrintRoundedIcon />}>
          Print Slip
        </Button>
        <Button onClick={handlePrint} variant="contained" startIcon={<DownloadRoundedIcon />}>
          Save / Download PDF
        </Button>
      </DialogActions>
    </Dialog>
  );
};
