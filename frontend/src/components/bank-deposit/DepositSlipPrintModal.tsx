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
  cash_denominations?: Record<string, any> | null;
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

const splitRupeesPaise = (v: number) => {
  const fixed = Number(v || 0).toFixed(2);
  const [rs, ps] = fixed.split(".");
  return { rs: Number(rs).toLocaleString("en-IN"), ps };
};

export const DepositSlipPrintModal: React.FC<DepositSlipPrintModalProps> = ({
  open,
  onClose,
  slip,
  mode = "slip",
}) => {
  if (!slip) return null;

  const isReceipt = mode === "receipt" && (slip.txn_status === "CREDITED" || slip.txn_status === "APPROVED");
  const { rs, ps } = splitRupeesPaise(slip.txn_amount);
  const acctDigits = (slip.dest_account_number || "").split("");
  const accTypes = ["CURRENT", "SAVINGS", "OD", "CC"];

  const handlePrint = () => {
    const digitCells = acctDigits
      .map((d) => `<span class="digit-box">${d}</span>`)
      .join("");
    const acctChecks = accTypes
      .map((t) => `<span class="chk">${slip.dest_account_type === t ? "☑" : "☐"} ${t}</span>`)
      .join(" ");

    const slipHtml = `
      <!DOCTYPE html>
      <html>
      <head>
        <title>${isReceipt ? "Approval Receipt" : "Bank Deposit Slip"} - ${slip.deposit_ref_no}</title>
        <style>
          @page { size: A4 landscape; margin: 10mm; }
          * { box-sizing: border-box; }
          body { font-family: 'Segoe UI', Arial, sans-serif; color: #0f172a; margin: 0; padding: 10px; font-size: 11px; }
          .notice { background: #fef3c7; border: 1px solid #d97706; padding: 6px 10px; border-radius: 4px; font-size: 10.5px; color: #92400e; margin-bottom: 8px; font-weight: 600; text-align: center; }
          .slip-wrap { display: flex; border: 2px solid #1e3a8a; background: #fff; min-height: 490px; }
          .left-pane { width: 35%; padding: 12px; border-right: 2px dashed #64748b; display: flex; flex-direction: column; justify-content: space-between; }
          .right-pane { width: 65%; padding: 12px 14px; display: flex; flex-direction: column; justify-content: space-between; }
          .bank-hdr { background: #1e3a8a; color: #fff; padding: 7px 10px; display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
          .bank-name { font-size: 14px; font-weight: 800; letter-spacing: 0.4px; }
          .copy-tag { font-size: 9.5px; font-weight: 700; background: rgba(255,255,255,0.2); padding: 2px 6px; border-radius: 3px; }
          .row { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; gap: 8px; }
          .lbl { font-size: 9.5px; color: #475569; font-weight: 700; text-transform: uppercase; }
          .val { font-size: 11px; font-weight: 700; color: #0f172a; }
          .line-field { border-bottom: 1px solid #94a3b8; padding: 3px 0; margin-bottom: 6px; }
          .digits-row { display: flex; flex-wrap: wrap; gap: 2px; margin: 4px 0 6px; }
          .digit-box { display: inline-flex; width: 17px; height: 20px; border: 1px solid #334155; align-items: center; justify-content: center; font-weight: 800; font-family: monospace; font-size: 11px; background: #f8fafc; }
          .chk { font-size: 9.5px; font-weight: 700; margin-right: 6px; }
          table { width: 100%; border-collapse: collapse; margin: 6px 0; }
          th, td { border: 1px solid #475569; padding: 4px 6px; font-size: 10px; }
          th { background: #e2e8f0; font-weight: 800; text-transform: uppercase; }
          .num { text-align: right; font-family: monospace; font-weight: 700; }
          .words-box { border: 1px solid #64748b; padding: 5px 8px; background: #f8fafc; margin: 6px 0; min-height: 34px; }
          .sig-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px; margin-top: 14px; }
          .sig-cell { border-top: 1px solid #475569; padding-top: 4px; text-align: center; font-size: 9.5px; font-weight: 700; color: #334155; margin-top: 26px; }
          .stamp-box { border: 1px dashed #64748b; height: 48px; display: flex; align-items: flex-end; justify-content: center; padding-bottom: 3px; font-size: 9px; color: #64748b; font-weight: 700; }
          @media print { body { padding: 0; } }
        </style>
      </head>
      <body>
        ${
          !isReceipt
            ? `<div class="notice">DEPOSIT INSTRUCTION SLIP — Prepared via ${slip.company_name} (${slip.retailer_code}). This is NOT a bank-issued acknowledgement. Upload the official bank receipt after deposit.</div>`
            : `<div class="notice" style="background:#dcfce7;border-color:#16a34a;color:#166534;">APPROVED &amp; CREDITED RECEIPT — Wallet Credit Ref: ${slip.wallet_credit_ref || "N/A"} | Net Credited: ${fmtINR(slip.net_credit_amount)}</div>`
        }
        <div class="slip-wrap">
          <!-- LEFT PANE: CUSTOMER COPY / COUNTERFOIL -->
          <div class="left-pane">
            <div>
              <div class="bank-hdr">
                <div>
                  <div class="bank-name">${slip.dest_bank_name}</div>
                  <div style="font-size:9px;opacity:0.9;">Branch: ${slip.dest_branch_name || "Main Branch"}</div>
                </div>
                <span class="copy-tag">CUSTOMER COPY</span>
              </div>
              <div class="row">
                <div><span class="lbl">Date:</span> <span class="val">${slip.deposit_date}</span></div>
                <div><span class="lbl">Ref:</span> <span class="val">${slip.deposit_ref_no}</span></div>
              </div>
              <div style="margin-bottom:4px;">${acctChecks}</div>
              <div class="lbl">Account Number</div>
              <div class="digits-row">${digitCells}</div>
              <div class="line-field"><span class="lbl">Name:</span> <span class="val">${slip.dest_account_holder}</span></div>
              <div class="line-field"><span class="lbl">IFSC:</span> <span class="val">${slip.dest_ifsc_code}</span> &nbsp; <span class="lbl">Mode:</span> <span class="val">${slip.deposit_mode}</span></div>
              <div class="line-field"><span class="lbl">Source Bank:</span> <span class="val">${slip.source_bank_name}</span></div>
              <div class="line-field"><span class="lbl">UTR / Cheque No:</span> <span class="val">${slip.utr_number || slip.cheque_or_utr_no || "—"}</span></div>

              <table>
                <thead><tr><th>Particulars</th><th class="num">Rupees</th><th class="num">Ps.</th></tr></thead>
                <tbody>
                  <tr><td>${slip.deposit_mode} Deposit</td><td class="num">${rs}</td><td class="num">${ps}</td></tr>
                  <tr><td style="font-weight:800;">TOTAL</td><td class="num">${rs}</td><td class="num">${ps}</td></tr>
                </tbody>
              </table>

              <div class="words-box">
                <div class="lbl">Amount in Words</div>
                <div class="val" style="font-size:10px;">${slip.amount_in_words}</div>
              </div>
            </div>

            <div>
              <div class="line-field"><span class="lbl">Depositor:</span> <span class="val">${slip.depositor_name}</span></div>
              <div class="stamp-box">Receiving Officer / Bank Stamp</div>
            </div>
          </div>

          <!-- RIGHT PANE: BANK COPY -->
          <div class="right-pane">
            <div>
              <div class="bank-hdr">
                <div>
                  <div class="bank-name">${slip.dest_bank_name} — PAY-IN SLIP</div>
                  <div style="font-size:9.5px;opacity:0.9;">Branch: ${slip.dest_branch_name || "Main Branch"} | Company: ${slip.company_name}</div>
                </div>
                <span class="copy-tag">BANK COPY</span>
              </div>

              <div class="row">
                <div><span class="lbl">Retailer:</span> <span class="val">${slip.retailer_business_name} (${slip.retailer_code})</span></div>
                <div><span class="lbl">Deposit Date:</span> <span class="val">${slip.deposit_date}</span></div>
                <div><span class="lbl">Ref No:</span> <span class="val">${slip.deposit_ref_no}</span></div>
              </div>

              <div class="row">
                <div>${acctChecks}</div>
                <div><span class="lbl">IFSC Code:</span> <span class="val">${slip.dest_ifsc_code}</span></div>
              </div>

              <div class="lbl">Paid into the Credit of Account Number</div>
              <div class="digits-row">${digitCells}</div>
              <div class="line-field"><span class="lbl">Account Holder Name:</span> <span class="val">${slip.dest_account_holder}</span></div>

              <div style="display:grid;grid-template-columns:1fr 1.5fr;gap:8px;">
                <table>
                  <thead><tr><th>Cash Notes</th><th class="num">Pcs</th><th class="num">Amount</th></tr></thead>
                  <tbody>
                    ${[500, 200, 100, 50, 20, 10]
                      .map((v) => {
                        const qty = Number(slip.cash_denominations?.[String(v)] || 0);
                        const rowAmt = qty * v;
                        return `<tr><td>₹ ${v} ×</td><td class="num">${qty || ""}</td><td class="num">${rowAmt ? rowAmt.toLocaleString("en-IN") : ""}</td></tr>`;
                      })
                      .join("")}
                    <tr><td>Coins</td><td>—</td><td class="num">${Number(slip.cash_denominations?.coins || 0) ? Number(slip.cash_denominations?.coins).toLocaleString("en-IN") : ""}</td></tr>
                    <tr><td style="font-weight:800;">Cash Total</td><td></td><td class="num">${slip.deposit_mode === "CASH" ? rs : ""}</td></tr>
                  </tbody>
                </table>

                <table>
                  <thead><tr><th>Cheque / Transfer Details (${slip.deposit_mode})</th><th>UTR / Chq No.</th><th class="num">Rupees</th><th class="num">Ps.</th></tr></thead>
                  <tbody>
                    <tr>
                      <td>From: ${slip.source_bank_name}</td>
                      <td>${slip.utr_number || slip.cheque_or_utr_no || "—"}</td>
                      <td class="num">${rs}</td>
                      <td class="num">${ps}</td>
                    </tr>
                    <tr><td>&nbsp;</td><td></td><td></td><td></td></tr>
                    <tr><td>&nbsp;</td><td></td><td></td><td></td></tr>
                    ${
                      isReceipt
                        ? `<tr><td colspan="2">Less: Processing (${fmtINR(slip.processing_charge)}) + GST (${fmtINR(slip.gst_amount)})</td><td class="num" colspan="2">-${fmtINR(slip.total_debit_charges)}</td></tr>
                           <tr><td colspan="2" style="font-weight:800;color:#15803d;">NET CREDITED TO WALLET</td><td class="num" colspan="2" style="color:#15803d;">${fmtINR(slip.net_credit_amount)}</td></tr>`
                        : `<tr><td colspan="2" style="font-weight:800;">GRAND TOTAL</td><td class="num">${rs}</td><td class="num">${ps}</td></tr>`
                    }
                  </tbody>
                </table>
              </div>

              <div class="words-box">
                <div class="lbl">Total Amount in Words</div>
                <div class="val">${slip.amount_in_words}</div>
              </div>
              <div class="line-field"><span class="lbl">Depositor Name &amp; Mobile:</span> <span class="val">${slip.depositor_name} ${slip.depositor_mobile ? `(${slip.depositor_mobile})` : ""}</span> &nbsp;|&nbsp; <span class="lbl">Remarks:</span> <span class="val">${slip.retailer_remarks || "—"}</span></div>
            </div>

            <div class="sig-grid">
              <div class="sig-cell">Signature of Depositor</div>
              <div class="sig-cell">Cashier / Verifying Officer</div>
              <div class="stamp-box">Bank Seal / Stamp</div>
            </div>
          </div>
        </div>
        <script>window.onload = function() { window.print(); };</script>
      </body>
      </html>
    `;
    const win = window.open("", "_blank", "width=1100,height=720");
    if (win) {
      win.document.open();
      win.document.write(slipHtml);
      win.document.close();
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontWeight: 800 }}>
        <span>{isReceipt ? "Approval & Wallet Credit Receipt" : "Bank Pay-In / Deposit Instruction Slip"}</span>
        <Chip label={slip.txn_status.replace(/_/g, " ")} color={isReceipt ? "success" : "primary"} size="small" />
      </DialogTitle>
      <DialogContent dividers>
        {!isReceipt ? (
          <Alert severity="warning" sx={{ mb: 2, fontSize: "12px" }}>
            <strong>Deposit Instruction Slip:</strong> For bank deposit preparation only. This is <strong>not</strong> a bank-issued acknowledgement. Upload the official bank receipt after depositing.
          </Alert>
        ) : (
          <Alert severity="success" sx={{ mb: 2, fontSize: "12px" }}>
            Approved by <strong>{slip.approved_by || "Admin"}</strong> • Wallet Credit Ref: <strong>{slip.wallet_credit_ref}</strong> • Net Credited: <strong>{fmtINR(slip.net_credit_amount)}</strong>
          </Alert>
        )}

        {/* Dual-Pane Classic Bank Pay-In Slip Preview */}
        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: { xs: "1fr", md: "1fr 1.85fr" },
            border: "2px solid #1E3A8A",
            borderRadius: 1,
            bgcolor: "#FFFFFF",
            overflow: "hidden",
          }}
        >
          {/* Left Counterfoil */}
          <Box sx={{ p: 2, borderRight: { md: "2px dashed #64748B" }, borderBottom: { xs: "2px dashed #64748B", md: "none" }, display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
            <Box>
              <Box sx={{ bgcolor: "#1E3A8A", color: "#FFF", px: 1.25, py: 0.75, mb: 1.25, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <Box>
                  <Typography variant="subtitle2" fontWeight={800} lineHeight={1.1}>{slip.dest_bank_name}</Typography>
                  <Typography variant="caption" sx={{ opacity: 0.85, fontSize: "10px" }}>{slip.dest_branch_name || "Main Branch"}</Typography>
                </Box>
                <Chip label="CUSTOMER COPY" size="small" sx={{ bgcolor: "rgba(255,255,255,0.2)", color: "#FFF", fontSize: "9px", height: 20 }} />
              </Box>

              <Typography variant="caption" display="block"><strong>Date:</strong> {slip.deposit_date} | <strong>Ref:</strong> {slip.deposit_ref_no}</Typography>
              <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 0.75, fontWeight: 700 }}>A/C NUMBER ({slip.dest_account_type})</Typography>
              <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.3, my: 0.5 }}>
                {acctDigits.map((d, idx) => (
                  <Box key={idx} sx={{ width: 18, height: 22, border: "1px solid #334155", display: "flex", alignItems: "center", justifyContent: "center", fontFamily: "monospace", fontWeight: 800, fontSize: "11px", bgcolor: "#F8FAFC" }}>
                    {d}
                  </Box>
                ))}
              </Box>
              <Typography variant="caption" display="block" sx={{ mt: 0.75 }}><strong>Name:</strong> {slip.dest_account_holder}</Typography>
              <Typography variant="caption" display="block"><strong>IFSC:</strong> {slip.dest_ifsc_code}</Typography>
              <Typography variant="caption" display="block"><strong>Mode:</strong> {slip.deposit_mode} ({slip.utr_number || slip.cheque_or_utr_no || "—"})</Typography>

              <Box sx={{ mt: 1, border: "1px solid #475569", p: 0.75, bgcolor: "#F8FAFC" }}>
                <Box sx={{ display: "flex", justifyContent: "space-between" }}>
                  <Typography variant="caption" fontWeight={700}>TOTAL</Typography>
                  <Typography variant="caption" fontWeight={800} fontFamily="monospace">{fmtINR(slip.txn_amount)}</Typography>
                </Box>
                <Typography variant="caption" color="text.secondary" sx={{ fontSize: "10px", display: "block", mt: 0.4 }}>
                  {slip.amount_in_words}
                </Typography>
              </Box>
            </Box>

            <Box sx={{ mt: 2, border: "1px dashed #94A3B8", py: 1.5, textAlign: "center" }}>
              <Typography variant="caption" color="text.secondary">Depositor: {slip.depositor_name} • Stamp</Typography>
            </Box>
          </Box>

          {/* Right Bank Copy */}
          <Box sx={{ p: 2, display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
            <Box>
              <Box sx={{ bgcolor: "#1E3A8A", color: "#FFF", px: 1.5, py: 0.75, mb: 1.25, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <Box>
                  <Typography variant="subtitle2" fontWeight={800} lineHeight={1.1}>{slip.dest_bank_name} — PAY-IN SLIP</Typography>
                  <Typography variant="caption" sx={{ opacity: 0.85, fontSize: "10px" }}>
                    Branch: {slip.dest_branch_name || "Main Branch"} | {slip.company_name}
                  </Typography>
                </Box>
                <Chip label="BANK COPY" size="small" sx={{ bgcolor: "rgba(255,255,255,0.2)", color: "#FFF", fontSize: "9px", height: 20 }} />
              </Box>

              <Box sx={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 1, mb: 1 }}>
                <Typography variant="caption"><strong>Retailer:</strong> {slip.retailer_business_name} ({slip.retailer_code})</Typography>
                <Typography variant="caption"><strong>Date:</strong> {slip.deposit_date}</Typography>
                <Typography variant="caption"><strong>Ref:</strong> {slip.deposit_ref_no}</Typography>
              </Box>

              <Typography variant="caption" color="text.secondary" fontWeight={700}>PAID INTO THE CREDIT OF A/C NUMBER</Typography>
              <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.35, my: 0.5 }}>
                {acctDigits.map((d, idx) => (
                  <Box key={idx} sx={{ width: 20, height: 24, border: "1px solid #334155", display: "flex", alignItems: "center", justifyContent: "center", fontFamily: "monospace", fontWeight: 800, fontSize: "12px", bgcolor: "#F8FAFC" }}>
                    {d}
                  </Box>
                ))}
              </Box>
              <Typography variant="caption" display="block" sx={{ mb: 1 }}>
                <strong>Account Holder:</strong> {slip.dest_account_holder} &nbsp;|&nbsp; <strong>IFSC:</strong> {slip.dest_ifsc_code} &nbsp;|&nbsp; <strong>Type:</strong> {slip.dest_account_type}
              </Typography>

              <Box sx={{ border: "1px solid #475569", borderRadius: 0.5, overflow: "hidden", mb: 1 }}>
                <Box sx={{ display: "grid", gridTemplateColumns: "1.4fr 1fr 0.8fr", bgcolor: "#E2E8F0", px: 1, py: 0.5, fontWeight: 800, fontSize: "11px" }}>
                  <span>Particulars ({slip.deposit_mode})</span>
                  <span>Cheque / UTR No.</span>
                  <span style={{ textAlign: "right" }}>Amount (₹)</span>
                </Box>
                <Box sx={{ display: "grid", gridTemplateColumns: "1.4fr 1fr 0.8fr", px: 1, py: 0.75, fontSize: "12px", borderTop: "1px solid #CBD5E1" }}>
                  <span>Source Bank: {slip.source_bank_name}</span>
                  <span>{slip.utr_number || slip.cheque_or_utr_no || "—"}</span>
                  <span style={{ textAlign: "right", fontFamily: "monospace", fontWeight: 700 }}>{rs}.{ps}</span>
                </Box>
                {isReceipt && (
                  <Box sx={{ display: "flex", justifyContent: "space-between", px: 1, py: 0.75, bgcolor: "#F0FDF4", borderTop: "1px solid #BBF7D0", fontSize: "12px" }}>
                    <span>Charges: {fmtINR(slip.processing_charge)} + GST: {fmtINR(slip.gst_amount)}</span>
                    <strong style={{ color: "#15803D" }}>Net Credited: {fmtINR(slip.net_credit_amount)}</strong>
                  </Box>
                )}
              </Box>

              <Box sx={{ border: "1px solid #64748B", p: 0.75, bgcolor: "#F8FAFC", mb: 1 }}>
                <Typography variant="caption" color="text.secondary" fontWeight={700}>AMOUNT IN WORDS: </Typography>
                <Typography variant="caption" fontWeight={800}>{slip.amount_in_words}</Typography>
              </Box>
              <Typography variant="caption" display="block">
                <strong>Depositor:</strong> {slip.depositor_name} {slip.depositor_mobile ? `(${slip.depositor_mobile})` : ""} &nbsp;|&nbsp; <strong>Remarks:</strong> {slip.retailer_remarks || "—"}
              </Typography>
            </Box>

            <Box sx={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 1.5, mt: 2 }}>
              <Box sx={{ borderTop: "1px solid #475569", pt: 0.5, mt: 3, textAlign: "center", fontSize: "10px", fontWeight: 700 }}>Depositor Signature</Box>
              <Box sx={{ borderTop: "1px solid #475569", pt: 0.5, mt: 3, textAlign: "center", fontSize: "10px", fontWeight: 700 }}>Cashier / Officer</Box>
              <Box sx={{ border: "1px dashed #64748B", height: 42, display: "flex", alignItems: "flex-end", justifyContent: "center", pb: 0.25, fontSize: "10px", color: "text.secondary" }}>Bank Stamp / Seal</Box>
            </Box>
          </Box>
        </Box>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button onClick={onClose} startIcon={<CloseRoundedIcon />} color="inherit">Close</Button>
        <Button onClick={handlePrint} variant="outlined" startIcon={<PrintRoundedIcon />}>Print Slip</Button>
        <Button onClick={handlePrint} variant="contained" startIcon={<DownloadRoundedIcon />}>Download PDF</Button>
      </DialogActions>
    </Dialog>
  );
};
