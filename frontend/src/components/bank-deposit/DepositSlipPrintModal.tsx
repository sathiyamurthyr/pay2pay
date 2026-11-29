"use client";

import React from "react";
import {
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Button,
  Chip,
} from "@mui/material";
import PrintRoundedIcon from "@mui/icons-material/PrintRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import CloseRoundedIcon from "@mui/icons-material/CloseRounded";
import { BankDepositSlip, BankDepositSlipData } from "./BankDepositSlip";

export type BankDepositSlipRecord = BankDepositSlipData & {
  slip_ref_id: number;
  admin_remarks?: string | null;
  rejection_reason?: string | null;
  ack_file_url?: string | null;
  ack_file_name?: string | null;
  wallet_txn_id?: string | null;
  credited_at?: string | null;
  approved_at?: string | null;
  created_at?: string | null;
};

interface DepositSlipPrintModalProps {
  open: boolean;
  onClose: () => void;
  slip: BankDepositSlipRecord | null;
  mode?: "slip" | "receipt";
}

export const DepositSlipPrintModal: React.FC<DepositSlipPrintModalProps> = ({
  open,
  onClose,
  slip,
  mode = "slip",
}) => {
  if (!slip) return null;

  const isReceipt = mode === "receipt" && (slip.txn_status === "CREDITED" || slip.txn_status === "APPROVED");

  const handlePrint = () => {
    window.print();
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle className="no-print" sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontWeight: 800 }}>
        <span>{isReceipt ? "Approval & Wallet Credit Receipt" : "Bank Pay-In / Deposit Slip Preview"}</span>
        <Chip label={slip.txn_status.replace(/_/g, " ")} color={isReceipt ? "success" : "primary"} size="small" />
      </DialogTitle>
      <DialogContent dividers sx={{ bgcolor: "#F1F5F9", p: { xs: 1, sm: 2 } }}>
        <BankDepositSlip slip={slip} mode={mode} editable={false} />
      </DialogContent>
      <DialogActions className="no-print" sx={{ px: 3, py: 2 }}>
        <Button onClick={onClose} startIcon={<CloseRoundedIcon />} color="inherit">Close</Button>
        <Button onClick={handlePrint} variant="outlined" startIcon={<PrintRoundedIcon />}>Print</Button>
        <Button onClick={handlePrint} variant="contained" startIcon={<DownloadRoundedIcon />}>Download PDF</Button>
      </DialogActions>
    </Dialog>
  );
};
