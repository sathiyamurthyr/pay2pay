"use client";

import React from "react";
import { Box, Typography, Chip } from "@mui/material";

export interface EnabledBankOption {
  bank_ref_id: number;
  bank_name: string;
  account_holder_name: string;
  account_number: string;
  ifsc_code: string;
  branch_name?: string | null;
  account_type: string;
}

export interface BankDepositSlipData {
  deposit_ref_no: string;
  company_name: string;
  company_details?: string;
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
  processing_charge?: number;
  gst_amount?: number;
  total_debit_charges?: number;
  net_credit_amount?: number;
  deposit_date: string;
  retailer_remarks?: string | null;
  txn_status: string;
  wallet_credit_ref?: string | null;
  approved_by?: string | null;
}

export interface BankDepositSlipProps {
  slip: BankDepositSlipData;
  mode?: "slip" | "receipt";
  editable?: boolean;
  banks?: EnabledBankOption[];
  selectedBankId?: string;
  onSelectBank?: (bankRefId: string) => void;
  sourceBankOptions?: string[];
  customSourceBank?: string;
  onChangeField?: (field: string, value: string) => void;
  denoms?: Record<string, string>;
  onChangeDenom?: (key: string, value: string) => void;
  cashTotal?: number;
  cashMismatch?: boolean;
}

const DENOM_NOTES = [500, 200, 100, 50, 20, 10] as const;

const fmtINR = (v: number) =>
  `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const splitRupeesPaise = (v: number) => {
  const fixed = Number(v || 0).toFixed(2);
  const [rs, ps] = fixed.split(".");
  return { rs: Number(rs).toLocaleString("en-IN"), ps };
};

const inlineInputStyle: React.CSSProperties = {
  width: "100%",
  border: "1px solid #93C5FD",
  borderRadius: "3px",
  padding: "3px 6px",
  fontSize: "11.5px",
  fontWeight: 700,
  color: "#0F172A",
  backgroundColor: "#FFFFFF",
  outline: "none",
};

export const BankDepositSlip: React.FC<BankDepositSlipProps> = ({
  slip,
  mode = "slip",
  editable = false,
  banks = [],
  selectedBankId,
  onSelectBank,
  sourceBankOptions = [],
  customSourceBank = "",
  onChangeField,
  denoms,
  onChangeDenom,
  cashTotal = 0,
  cashMismatch = false,
}) => {
  const isReceipt = mode === "receipt" && (slip.txn_status === "CREDITED" || slip.txn_status === "APPROVED");
  const { rs, ps } = splitRupeesPaise(slip.txn_amount);
  const acctDigits = (slip.dest_account_number || "").split("");
  const accTypes = ["CURRENT", "SAVINGS", "OD", "CC"];

  return (
    <Box
      id="bank-deposit-slip-printable"
      sx={{
        width: "100%",
        maxWidth: 1080,
        mx: "auto",
        bgcolor: "#EFF6FF",
        border: "2px solid #1E3A8A",
        borderRadius: "4px",
        boxShadow: "0 10px 30px rgba(30, 58, 138, 0.14)",
        overflow: "hidden",
        color: "#0F172A",
        "@media print": {
          boxShadow: "none",
          maxWidth: "100%",
          borderRadius: 0,
          WebkitPrintColorAdjust: "exact",
          printColorAdjust: "exact",
        },
      }}
    >
      {/* Top Declaration Banner */}
      <Box
        sx={{
          bgcolor: isReceipt ? "#DCFCE7" : "#FEF3C7",
          borderBottom: isReceipt ? "1px solid #16A34A" : "1px solid #D97706",
          px: 2,
          py: 0.65,
          textAlign: "center",
        }}
      >
        <Typography
          variant="caption"
          sx={{
            fontWeight: 700,
            fontSize: "11px",
            color: isReceipt ? "#166534" : "#92400E",
          }}
        >
          {isReceipt
            ? `APPROVED & CREDITED RECEIPT — Wallet Credit Ref: ${slip.wallet_credit_ref || "N/A"} | Approved By: ${slip.approved_by || "Admin"} | Net Credited: ${fmtINR(slip.net_credit_amount || 0)}`
            : `RETAILER DEPOSIT DECLARATION SLIP (${slip.company_name} • ${slip.retailer_code}) — NOT a bank-issued receipt. Upload the bank-stamped receipt separately as proof of deposit.`}
        </Typography>
      </Box>

      {/* Two-Part Classic Perforated Pay-In Slip */}
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "1fr", md: "35% 65%" },
          minWidth: { md: 820 },
          "@media print": {
            gridTemplateColumns: "35% 65%",
          },
        }}
      >
        {/* ═══ LEFT PANE: CUSTOMER COPY / COUNTERFOIL ═══ */}
        <Box
          sx={{
            p: 1.75,
            borderRight: { md: "2px dashed #1E3A8A" },
            borderBottom: { xs: "2px dashed #1E3A8A", md: "none" },
            bgcolor: "#F8FBFF",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            "@media print": {
              borderRight: "2px dashed #1E3A8A",
              borderBottom: "none",
            },
          }}
        >
          <Box>
            {/* Dark-Blue Bank Header */}
            <Box
              sx={{
                bgcolor: "#1E3A8A",
                color: "#FFFFFF",
                px: 1.25,
                py: 0.85,
                mb: 1.25,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
              }}
            >
              <Box>
                <Typography sx={{ fontWeight: 800, fontSize: "13px", lineHeight: 1.15 }}>
                  {slip.dest_bank_name || "SELECT BANK"}
                </Typography>
                <Typography sx={{ fontSize: "9.5px", opacity: 0.9 }}>
                  Branch: {slip.dest_branch_name || "Main Branch"}
                </Typography>
              </Box>
              <Chip
                label="CUSTOMER COPY"
                size="small"
                sx={{ bgcolor: "rgba(255,255,255,0.2)", color: "#FFF", fontSize: "9px", fontWeight: 800, height: 20 }}
              />
            </Box>

            <Box sx={{ display: "flex", justifyContent: "space-between", mb: 0.75, fontSize: "11px" }}>
              <span><strong>Date:</strong> {slip.deposit_date}</span>
              <span><strong>Ref:</strong> {slip.deposit_ref_no}</span>
            </Box>

            <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75, mb: 0.75, fontSize: "10px", fontWeight: 700 }}>
              {accTypes.map((t) => (
                <span key={t}>{slip.dest_account_type === t ? "☑" : "☐"} {t}</span>
              ))}
            </Box>

            <Typography sx={{ fontSize: "9.5px", fontWeight: 800, color: "#475569", textTransform: "uppercase" }}>
              Account Number
            </Typography>
            <Box sx={{ display: "flex", flexWrap: "wrap", gap: "2px", my: 0.5 }}>
              {acctDigits.map((d, i) => (
                <Box
                  key={i}
                  sx={{
                    width: 17,
                    height: 21,
                    border: "1px solid #1E3A8A",
                    bgcolor: "#FFFFFF",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontFamily: "monospace",
                    fontWeight: 800,
                    fontSize: "11px",
                  }}
                >
                  {d}
                </Box>
              ))}
            </Box>

            <Box sx={{ borderBottom: "1px solid #94A3B8", py: 0.4, fontSize: "11px" }}>
              <strong>Name:</strong> {slip.dest_account_holder}
            </Box>
            <Box sx={{ borderBottom: "1px solid #94A3B8", py: 0.4, fontSize: "11px" }}>
              <strong>IFSC:</strong> {slip.dest_ifsc_code} &nbsp;|&nbsp; <strong>Mode:</strong> {slip.deposit_mode}
            </Box>
            <Box sx={{ borderBottom: "1px solid #94A3B8", py: 0.4, fontSize: "11px" }}>
              <strong>Source Bank:</strong> {slip.source_bank_name || "—"}
            </Box>
            <Box sx={{ borderBottom: "1px solid #94A3B8", py: 0.4, fontSize: "11px", mb: 1 }}>
              <strong>Chq/DD/Ref:</strong> {slip.utr_number || slip.cheque_or_utr_no || "—"}
            </Box>

            {/* Counterfoil Particulars Table */}
            <Box component="table" sx={{ width: "100%", borderCollapse: "collapse", mb: 1 }}>
              <thead>
                <tr>
                  <th style={{ border: "1px solid #1E3A8A", background: "#DBEAFE", padding: "3px 5px", fontSize: "10px", textAlign: "left" }}>Particulars</th>
                  <th style={{ border: "1px solid #1E3A8A", background: "#DBEAFE", padding: "3px 5px", fontSize: "10px", textAlign: "right" }}>Rupees</th>
                  <th style={{ border: "1px solid #1E3A8A", background: "#DBEAFE", padding: "3px 5px", fontSize: "10px", textAlign: "right" }}>Ps.</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td style={{ border: "1px solid #64748B", padding: "4px 5px", fontSize: "10.5px", background: "#FFF" }}>{slip.deposit_mode} Deposit</td>
                  <td style={{ border: "1px solid #64748B", padding: "4px 5px", fontSize: "10.5px", textAlign: "right", fontFamily: "monospace", fontWeight: 700, background: "#FFF" }}>{rs}</td>
                  <td style={{ border: "1px solid #64748B", padding: "4px 5px", fontSize: "10.5px", textAlign: "right", fontFamily: "monospace", fontWeight: 700, background: "#FFF" }}>{ps}</td>
                </tr>
                <tr>
                  <td style={{ border: "1px solid #64748B", padding: "4px 5px", fontSize: "10.5px", fontWeight: 800, background: "#DBEAFE" }}>TOTAL</td>
                  <td style={{ border: "1px solid #64748B", padding: "4px 5px", fontSize: "10.5px", textAlign: "right", fontFamily: "monospace", fontWeight: 800, background: "#DBEAFE" }}>{rs}</td>
                  <td style={{ border: "1px solid #64748B", padding: "4px 5px", fontSize: "10.5px", textAlign: "right", fontFamily: "monospace", fontWeight: 800, background: "#DBEAFE" }}>{ps}</td>
                </tr>
              </tbody>
            </Box>

            <Box sx={{ border: "1px solid #64748B", bgcolor: "#FFFFFF", p: 0.75, mb: 1 }}>
              <Typography sx={{ fontSize: "9.5px", fontWeight: 800, color: "#475569" }}>AMOUNT IN WORDS</Typography>
              <Typography sx={{ fontSize: "10.5px", fontWeight: 700 }}>{slip.amount_in_words}</Typography>
            </Box>
          </Box>

          <Box>
            <Typography sx={{ fontSize: "10.5px", mb: 0.75 }}>
              <strong>Depositor:</strong> {slip.depositor_name}
            </Typography>
            <Box sx={{ border: "1px dashed #64748B", height: 48, display: "flex", alignItems: "flex-end", justifyContent: "center", pb: 0.5, bgcolor: "#FFFFFF" }}>
              <Typography sx={{ fontSize: "9.5px", fontWeight: 700, color: "#64748B" }}>Receiving Officer / Bank Stamp</Typography>
            </Box>
          </Box>
        </Box>

        {/* ═══ RIGHT PANE: BANK COPY (INTERACTIVE ON SCREEN / CLEAN ON PRINT) ═══ */}
        <Box sx={{ p: 2, display: "flex", flexDirection: "column", justifyContent: "space-between", bgcolor: "#EFF6FF" }}>
          <Box>
            {/* Dark-Blue Bank Header */}
            <Box
              sx={{
                bgcolor: "#1E3A8A",
                color: "#FFFFFF",
                px: 1.5,
                py: 0.9,
                mb: 1.25,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 1,
              }}
            >
              <Box sx={{ flex: 1 }}>
                {editable && banks.length > 0 && onSelectBank ? (
                  <Box className="no-print" sx={{ mb: 0.35 }}>
                    <select
                      aria-label="Select Enabled Company Bank"
                      value={selectedBankId}
                      onChange={(e) => onSelectBank(e.target.value)}
                      style={{ ...inlineInputStyle, maxWidth: 360, fontSize: "12px" }}
                    >
                      {banks.map((b) => (
                        <option key={b.bank_ref_id} value={String(b.bank_ref_id)}>
                          {b.bank_name} — {b.branch_name || "Main"} — {b.account_number}
                        </option>
                      ))}
                    </select>
                  </Box>
                ) : null}
                <Typography sx={{ fontWeight: 800, fontSize: "14px", lineHeight: 1.2 }}>
                  {slip.dest_bank_name} — PAY-IN / DEPOSIT SLIP
                </Typography>
                <Typography sx={{ fontSize: "10px", opacity: 0.9 }}>
                  Branch: {slip.dest_branch_name || "Main Branch"} | Company: {slip.company_name}
                </Typography>
              </Box>
              <Chip
                label="BANK COPY"
                size="small"
                sx={{ bgcolor: "rgba(255,255,255,0.2)", color: "#FFF", fontSize: "9.5px", fontWeight: 800, height: 22 }}
              />
            </Box>

            {/* Auto-Populated Retailer & Date Strip */}
            <Box
              sx={{
                display: "grid",
                gridTemplateColumns: { xs: "1fr", sm: "1.4fr 1fr 0.9fr" },
                gap: 1,
                border: "1px solid #93C5FD",
                bgcolor: "#DBEAFE",
                p: 1,
                mb: 1.25,
                fontSize: "11px",
              }}
            >
              <Box>
                <strong>Retailer:</strong> {slip.retailer_business_name} ({slip.retailer_code})
                <br />
                <strong>Mobile:</strong> {slip.depositor_mobile || "—"} | <strong>Company:</strong> {slip.company_name}
              </Box>
              <Box>
                <strong>Deposit Date:</strong>{" "}
                {editable && onChangeField ? (
                  <input
                    type="date"
                    value={slip.deposit_date}
                    onChange={(e) => onChangeField("deposit_date", e.target.value)}
                    style={{ ...inlineInputStyle, width: "auto", padding: "1px 4px" }}
                  />
                ) : (
                  <span>{slip.deposit_date}</span>
                )}
              </Box>
              <Box>
                <strong>Ref No:</strong> {slip.deposit_ref_no}
              </Box>
            </Box>

            {/* Credit Account Boxes */}
            <Box sx={{ border: "1px solid #64748B", bgcolor: "#FFFFFF", p: 1, mb: 1.25 }}>
              <Box sx={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 1, mb: 0.5 }}>
                <Typography sx={{ fontSize: "10px", fontWeight: 800, color: "#475569" }}>
                  PAID INTO THE CREDIT OF ACCOUNT NUMBER ({slip.dest_account_type})
                </Typography>
                <Typography sx={{ fontSize: "10.5px", fontWeight: 700 }}>IFSC: {slip.dest_ifsc_code}</Typography>
              </Box>
              <Box sx={{ display: "flex", flexWrap: "wrap", gap: "3px", mb: 0.5 }}>
                {acctDigits.map((d, i) => (
                  <Box
                    key={i}
                    sx={{
                      width: 19,
                      height: 23,
                      border: "1px solid #1E3A8A",
                      bgcolor: "#EFF6FF",
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontFamily: "monospace",
                      fontWeight: 800,
                      fontSize: "11.5px",
                    }}
                  >
                    {d}
                  </Box>
                ))}
              </Box>
              <Typography sx={{ fontSize: "11px" }}>
                <strong>Account Holder:</strong> {slip.dest_account_holder}
              </Typography>
            </Box>

            {/* Cash Denomination Table & Transfer/Deposit Particulars Side-by-Side */}
            <Box
              sx={{
                display: "grid",
                gridTemplateColumns: { xs: "1fr", sm: "1fr 1.35fr" },
                gap: 1.25,
                mb: 1.25,
                "@media print": { gridTemplateColumns: "1fr 1.35fr" },
              }}
            >
              {/* Cash Denomination Table */}
              <Box component="table" sx={{ width: "100%", borderCollapse: "collapse", bgcolor: "#FFFFFF" }}>
                <thead>
                  <tr>
                    <th style={{ border: "1px solid #1E3A8A", background: "#DBEAFE", padding: "3px 5px", fontSize: "10px", textAlign: "left" }}>Cash Note</th>
                    <th style={{ border: "1px solid #1E3A8A", background: "#DBEAFE", padding: "3px 5px", fontSize: "10px", textAlign: "center" }}>Qty</th>
                    <th style={{ border: "1px solid #1E3A8A", background: "#DBEAFE", padding: "3px 5px", fontSize: "10px", textAlign: "right" }}>Amount (₹)</th>
                  </tr>
                </thead>
                <tbody>
                  {DENOM_NOTES.map((note) => {
                    const key = String(note);
                    const qty = editable && denoms ? Number(denoms[key] || 0) : Number(slip.cash_denominations?.[key] || 0);
                    const rowAmt = qty * note;
                    return (
                      <tr key={note}>
                        <td style={{ border: "1px solid #64748B", padding: "3px 5px", fontSize: "10.5px", fontWeight: 700 }}>₹ {note} ×</td>
                        <td style={{ border: "1px solid #64748B", padding: "2px 4px", textAlign: "center", width: 58 }}>
                          {editable && slip.deposit_mode === "CASH" && denoms && onChangeDenom ? (
                            <input
                              type="number"
                              min={0}
                              value={denoms[key]}
                              onChange={(e) => onChangeDenom(key, e.target.value)}
                              style={{ ...inlineInputStyle, textAlign: "center", padding: "2px 3px" }}
                            />
                          ) : (
                            <span style={{ fontSize: "10.5px", fontFamily: "monospace" }}>{qty || "—"}</span>
                          )}
                        </td>
                        <td style={{ border: "1px solid #64748B", padding: "3px 5px", fontSize: "10.5px", textAlign: "right", fontFamily: "monospace", fontWeight: 700 }}>
                          {rowAmt ? rowAmt.toLocaleString("en-IN") : "—"}
                        </td>
                      </tr>
                    );
                  })}
                  <tr>
                    <td style={{ border: "1px solid #64748B", padding: "3px 5px", fontSize: "10.5px", fontWeight: 700 }}>Coins</td>
                    <td style={{ border: "1px solid #64748B", padding: "3px 5px", textAlign: "center", fontSize: "10px" }}>—</td>
                    <td style={{ border: "1px solid #64748B", padding: "2px 4px", textAlign: "right", width: 76 }}>
                      {editable && slip.deposit_mode === "CASH" && denoms && onChangeDenom ? (
                        <input
                          type="number"
                          min={0}
                          value={denoms.coins}
                          onChange={(e) => onChangeDenom("coins", e.target.value)}
                          style={{ ...inlineInputStyle, textAlign: "right", padding: "2px 4px" }}
                        />
                      ) : (
                        <span style={{ fontSize: "10.5px", fontFamily: "monospace", fontWeight: 700 }}>
                          {Number(slip.cash_denominations?.coins || 0) ? Number(slip.cash_denominations?.coins).toLocaleString("en-IN") : "—"}
                        </span>
                      )}
                    </td>
                  </tr>
                  <tr>
                    <td colSpan={2} style={{ border: "1px solid #1E3A8A", background: cashMismatch ? "#FEE2E2" : "#DBEAFE", padding: "4px 5px", fontSize: "10px", fontWeight: 800 }}>
                      CASH TOTAL
                    </td>
                    <td style={{ border: "1px solid #1E3A8A", background: cashMismatch ? "#FEE2E2" : "#DBEAFE", padding: "4px 5px", fontSize: "10.5px", textAlign: "right", fontFamily: "monospace", fontWeight: 800 }}>
                      {slip.deposit_mode === "CASH" ? fmtINR(editable ? cashTotal : slip.txn_amount) : "—"}
                    </td>
                  </tr>
                </tbody>
              </Box>

              {/* Deposit Mode, Source Bank, Cheque/DD/Ref & Amount */}
              <Box component="table" sx={{ width: "100%", borderCollapse: "collapse", bgcolor: "#FFFFFF" }}>
                <thead>
                  <tr>
                    <th style={{ border: "1px solid #1E3A8A", background: "#DBEAFE", padding: "3px 6px", fontSize: "10px", textAlign: "left" }} colSpan={2}>
                      Deposit Particulars
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td style={{ border: "1px solid #64748B", padding: "4px 6px", fontSize: "10.5px", fontWeight: 700, width: "42%" }}>Deposit Type</td>
                    <td style={{ border: "1px solid #64748B", padding: "3px 6px", fontSize: "11px", fontWeight: 700 }}>
                      {editable && onChangeField ? (
                        <select
                          value={slip.deposit_mode}
                          onChange={(e) => onChangeField("deposit_mode", e.target.value)}
                          style={inlineInputStyle}
                        >
                          <option value="CASH">Cash</option>
                          <option value="CHEQUE">Cheque</option>
                          <option value="DD">DD (Demand Draft)</option>
                          <option value="NEFT">NEFT</option>
                          <option value="RTGS">RTGS</option>
                          <option value="IMPS">IMPS</option>
                        </select>
                      ) : (
                        slip.deposit_mode
                      )}
                    </td>
                  </tr>
                  <tr>
                    <td style={{ border: "1px solid #64748B", padding: "4px 6px", fontSize: "10.5px", fontWeight: 700 }}>Source Bank</td>
                    <td style={{ border: "1px solid #64748B", padding: "3px 6px", fontSize: "11px", fontWeight: 700 }}>
                      {editable && onChangeField ? (
                        <>
                          <select
                            value={sourceBankOptions.includes(slip.source_bank_name) ? slip.source_bank_name : "Other Bank"}
                            onChange={(e) => onChangeField("source_bank_name", e.target.value)}
                            style={inlineInputStyle}
                          >
                            {sourceBankOptions.map((sb) => (
                              <option key={sb} value={sb}>{sb}</option>
                            ))}
                          </select>
                          {(!sourceBankOptions.includes(slip.source_bank_name) || slip.source_bank_name === "Other Bank") && (
                            <input
                              type="text"
                              placeholder="Enter source bank"
                              value={customSourceBank}
                              onChange={(e) => onChangeField("custom_source_bank", e.target.value)}
                              style={{ ...inlineInputStyle, marginTop: 4 }}
                            />
                          )}
                        </>
                      ) : (
                        slip.source_bank_name || "—"
                      )}
                    </td>
                  </tr>
                  <tr>
                    <td style={{ border: "1px solid #64748B", padding: "4px 6px", fontSize: "10.5px", fontWeight: 700 }}>
                      {slip.deposit_mode === "CHEQUE" ? "Cheque No." : slip.deposit_mode === "DD" ? "DD No." : "Ref / UTR No."}
                    </td>
                    <td style={{ border: "1px solid #64748B", padding: "3px 6px", fontSize: "11px", fontWeight: 700 }}>
                      {editable && onChangeField ? (
                        <input
                          type="text"
                          placeholder="Optional for Cash"
                          value={slip.cheque_or_utr_no || ""}
                          onChange={(e) => onChangeField("cheque_or_utr_no", e.target.value)}
                          style={inlineInputStyle}
                        />
                      ) : (
                        slip.utr_number || slip.cheque_or_utr_no || "—"
                      )}
                    </td>
                  </tr>
                  <tr>
                    <td style={{ border: "1px solid #64748B", padding: "4px 6px", fontSize: "10.5px", fontWeight: 700 }}>Deposit Amount (₹)</td>
                    <td style={{ border: "1px solid #64748B", padding: "3px 6px", fontSize: "13px", fontWeight: 800, color: "#1E3A8A" }}>
                      {editable && onChangeField ? (
                        <input
                          type="number"
                          min={1}
                          placeholder="Enter amount in INR"
                          value={slip.txn_amount ? String(slip.txn_amount) : ""}
                          onChange={(e) => onChangeField("txn_amount", e.target.value)}
                          style={{ ...inlineInputStyle, fontSize: "13px", color: "#1E3A8A" }}
                        />
                      ) : (
                        fmtINR(slip.txn_amount)
                      )}
                    </td>
                  </tr>
                  {isReceipt && (
                    <tr>
                      <td style={{ border: "1px solid #16A34A", background: "#F0FDF4", padding: "4px 6px", fontSize: "10.5px", fontWeight: 800, color: "#15803D" }}>Net Wallet Credit</td>
                      <td style={{ border: "1px solid #16A34A", background: "#F0FDF4", padding: "4px 6px", fontSize: "12px", fontWeight: 800, color: "#15803D" }}>
                        {fmtINR(slip.net_credit_amount || 0)}
                      </td>
                    </tr>
                  )}
                </tbody>
              </Box>
            </Box>

            {/* Amount in Words + Depositor & Remarks */}
            <Box sx={{ border: "1px solid #64748B", bgcolor: "#FFFFFF", p: 0.9, mb: 1 }}>
              <Typography sx={{ fontSize: "9.5px", fontWeight: 800, color: "#475569" }}>TOTAL AMOUNT IN WORDS</Typography>
              <Typography sx={{ fontSize: "11.5px", fontWeight: 800, color: "#1E3A8A" }}>{slip.amount_in_words}</Typography>
            </Box>

            <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, gap: 1, fontSize: "11px" }}>
              <Box sx={{ borderBottom: "1px solid #64748B", py: 0.4 }}>
                <strong>Depositor Name:</strong>{" "}
                {editable && onChangeField ? (
                  <input
                    type="text"
                    value={slip.depositor_name}
                    onChange={(e) => onChangeField("depositor_name", e.target.value)}
                    style={{ ...inlineInputStyle, width: "65%" }}
                  />
                ) : (
                  slip.depositor_name
                )}
              </Box>
              <Box sx={{ borderBottom: "1px solid #64748B", py: 0.4 }}>
                <strong>Remarks:</strong>{" "}
                {editable && onChangeField ? (
                  <input
                    type="text"
                    placeholder="Optional remarks"
                    value={slip.retailer_remarks || ""}
                    onChange={(e) => onChangeField("retailer_remarks", e.target.value)}
                    style={{ ...inlineInputStyle, width: "72%" }}
                  />
                ) : (
                  slip.retailer_remarks || "—"
                )}
              </Box>
            </Box>
          </Box>

          {/* Signature & Bank Stamp Row */}
          <Box
            sx={{
              display: "grid",
              gridTemplateColumns: "1fr 1fr 1fr",
              gap: 1.5,
              mt: 2,
            }}
          >
            <Box sx={{ borderTop: "1px solid #334155", pt: 0.5, mt: 3, textAlign: "center", fontSize: "10px", fontWeight: 700 }}>
              Depositor Signature
            </Box>
            <Box sx={{ borderTop: "1px solid #334155", pt: 0.5, mt: 3, textAlign: "center", fontSize: "10px", fontWeight: 700 }}>
              Cashier / Officer
            </Box>
            <Box sx={{ border: "1px dashed #64748B", height: 42, display: "flex", alignItems: "flex-end", justifyContent: "center", pb: 0.3, bgcolor: "#FFFFFF", fontSize: "9.5px", fontWeight: 700, color: "#64748B" }}>
              Bank Seal / Stamp
            </Box>
          </Box>
        </Box>
      </Box>
    </Box>
  );
};
