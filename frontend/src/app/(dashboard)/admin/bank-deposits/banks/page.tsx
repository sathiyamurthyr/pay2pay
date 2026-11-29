"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  MenuItem,
  Stack,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
  Alert,
  CircularProgress,
} from "@mui/material";
import AddRoundedIcon from "@mui/icons-material/AddRounded";
import EditRoundedIcon from "@mui/icons-material/EditRounded";
import HistoryRoundedIcon from "@mui/icons-material/HistoryRounded";
import AccountBalanceRoundedIcon from "@mui/icons-material/AccountBalanceRounded";
import apiClient from "@/lib/api";

interface CompanyBank {
  bank_ref_id: number;
  bank_name: string;
  account_holder_name: string;
  account_number: string;
  ifsc_code: string;
  branch_name?: string | null;
  account_type: string;
  is_enabled: boolean;
  updated_by?: string | null;
  updated_at?: string | null;
}

const EMPTY_FORM = {
  bank_name: "",
  account_holder_name: "",
  account_number: "",
  ifsc_code: "",
  branch_name: "",
  account_type: "CURRENT",
  is_enabled: true,
  remarks: "",
};

export default function AdminDepositBanksPage() {
  const [banks, setBanks] = useState<CompanyBank[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [formOpen, setFormOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);

  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyRows, setHistoryRows] = useState<any[]>([]);
  const [historyBankName, setHistoryBankName] = useState("");

  const fetchBanks = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.get("/admin/bank-deposits/banks");
      setBanks(res.data?.banks || []);
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to load company bank accounts.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchBanks();
  }, [fetchBanks]);

  const openCreate = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormOpen(true);
  };

  const openEdit = (b: CompanyBank) => {
    setEditingId(b.bank_ref_id);
    setForm({
      bank_name: b.bank_name,
      account_holder_name: b.account_holder_name,
      account_number: b.account_number,
      ifsc_code: b.ifsc_code,
      branch_name: b.branch_name || "",
      account_type: b.account_type || "CURRENT",
      is_enabled: b.is_enabled,
      remarks: "",
    });
    setFormOpen(true);
  };

  const handleSave = async () => {
    if (!form.bank_name || !form.account_holder_name || !form.account_number || !form.ifsc_code) {
      setError("Bank name, account holder, account number, and IFSC code are required.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      if (editingId) {
        await apiClient.put(`/admin/bank-deposits/banks/${editingId}`, form);
        setSuccess("Bank account updated successfully.");
      } else {
        await apiClient.post("/admin/bank-deposits/banks", form);
        setSuccess("Company bank account added successfully.");
      }
      setFormOpen(false);
      await fetchBanks();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to save bank account.");
    } finally {
      setSaving(false);
    }
  };

  const handleToggle = async (b: CompanyBank) => {
    try {
      await apiClient.patch(`/admin/bank-deposits/banks/${b.bank_ref_id}/toggle`, {
        is_enabled: !b.is_enabled,
      });
      setSuccess(`${b.bank_name} (${b.account_number}) ${!b.is_enabled ? "enabled" : "disabled"}.`);
      await fetchBanks();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to toggle bank status.");
    }
  };

  const openHistory = async (b: CompanyBank) => {
    setHistoryBankName(`${b.bank_name} (${b.account_number})`);
    setHistoryOpen(true);
    try {
      const res = await apiClient.get(`/admin/bank-deposits/banks/${b.bank_ref_id}/history`);
      setHistoryRows(res.data?.history || []);
    } catch {
      setHistoryRows([]);
    }
  };

  return (
    <Box sx={{ p: { xs: 2, md: 3 }, maxWidth: 1320, mx: "auto" }}>
      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={2} sx={{ mb: 3 }}>
        <Stack direction="row" spacing={1.5} alignItems="center">
          <AccountBalanceRoundedIcon sx={{ fontSize: 32, color: "primary.main" }} />
          <Box>
            <Typography variant="h5" fontWeight={800}>
              Deposit Bank Account Management
            </Typography>
            <Typography variant="body2" color="text.secondary">
              Configure company bank accounts for retailer deposits. Only enabled accounts are visible to retailers.
            </Typography>
          </Box>
        </Stack>
        <Button variant="contained" startIcon={<AddRoundedIcon />} onClick={openCreate} sx={{ borderRadius: 2, fontWeight: 700 }}>
          Add Bank Account
        </Button>
      </Stack>

      {error && <Alert severity="error" onClose={() => setError(null)} sx={{ mb: 2 }}>{error}</Alert>}
      {success && <Alert severity="success" onClose={() => setSuccess(null)} sx={{ mb: 2 }}>{success}</Alert>}

      <Card sx={{ borderRadius: 3, boxShadow: "0 4px 20px rgba(15,23,42,0.06)" }}>
        <CardContent sx={{ p: 0 }}>
          {loading ? (
            <Box sx={{ py: 6, textAlign: "center" }}><CircularProgress size={32} /></Box>
          ) : (
            <TableContainer>
              <Table size="small">
                <TableHead sx={{ bgcolor: "#F8FAFC" }}>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 700 }}>Bank Name</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Account Holder</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Account Number</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>IFSC / Branch</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Type</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Retailer Visibility</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>Actions</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {banks.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={7} align="center" sx={{ py: 5, color: "text.secondary" }}>
                        No company bank accounts configured yet. Click &quot;Add Bank Account&quot; to get started.
                      </TableCell>
                    </TableRow>
                  ) : (
                    banks.map((b) => (
                      <TableRow key={b.bank_ref_id} hover>
                        <TableCell sx={{ fontWeight: 700 }}>{b.bank_name}</TableCell>
                        <TableCell>{b.account_holder_name}</TableCell>
                        <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>{b.account_number}</TableCell>
                        <TableCell>
                          <Typography variant="body2" fontWeight={600}>{b.ifsc_code}</Typography>
                          <Typography variant="caption" color="text.secondary">{b.branch_name || "—"}</Typography>
                        </TableCell>
                        <TableCell><Chip label={b.account_type} size="small" variant="outlined" /></TableCell>
                        <TableCell>
                          <Stack direction="row" spacing={1} alignItems="center">
                            <Switch checked={b.is_enabled} onChange={() => handleToggle(b)} size="small" color="success" />
                            <Chip
                              label={b.is_enabled ? "Enabled" : "Disabled"}
                              color={b.is_enabled ? "success" : "default"}
                              size="small"
                            />
                          </Stack>
                        </TableCell>
                        <TableCell align="right">
                          <Tooltip title="Edit Bank Account">
                            <IconButton size="small" onClick={() => openEdit(b)}><EditRoundedIcon fontSize="small" /></IconButton>
                          </Tooltip>
                          <Tooltip title="Configuration History">
                            <IconButton size="small" onClick={() => openHistory(b)}><HistoryRoundedIcon fontSize="small" /></IconButton>
                          </Tooltip>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </CardContent>
      </Card>

      {/* Add / Edit Dialog */}
      <Dialog open={formOpen} onClose={() => setFormOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>{editingId ? "Edit Bank Account" : "Add Company Bank Account"}</DialogTitle>
        <DialogContent dividers>
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            <TextField label="Bank Name" required fullWidth size="small" value={form.bank_name} onChange={(e) => setForm({ ...form, bank_name: e.target.value })} />
            <TextField label="Account Holder Name" required fullWidth size="small" value={form.account_holder_name} onChange={(e) => setForm({ ...form, account_holder_name: e.target.value })} />
            <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
              <TextField label="Account Number" required fullWidth size="small" value={form.account_number} onChange={(e) => setForm({ ...form, account_number: e.target.value })} />
              <TextField label="IFSC Code" required fullWidth size="small" value={form.ifsc_code} onChange={(e) => setForm({ ...form, ifsc_code: e.target.value.toUpperCase() })} />
            </Stack>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
              <TextField label="Branch Name" fullWidth size="small" value={form.branch_name} onChange={(e) => setForm({ ...form, branch_name: e.target.value })} />
              <TextField select label="Account Type" fullWidth size="small" value={form.account_type} onChange={(e) => setForm({ ...form, account_type: e.target.value })}>
                <MenuItem value="CURRENT">CURRENT</MenuItem>
                <MenuItem value="SAVINGS">SAVINGS</MenuItem>
                <MenuItem value="OD">OD</MenuItem>
                <MenuItem value="CC">CC</MenuItem>
              </TextField>
            </Stack>
            {editingId && (
              <TextField label="Audit Remarks" fullWidth size="small" value={form.remarks} onChange={(e) => setForm({ ...form, remarks: e.target.value })} />
            )}
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button onClick={() => setFormOpen(false)} color="inherit">Cancel</Button>
          <Button onClick={handleSave} variant="contained" disabled={saving}>
            {saving ? "Saving..." : editingId ? "Update Account" : "Save Account"}
          </Button>
        </DialogActions>
      </Dialog>

      {/* History Dialog */}
      <Dialog open={historyOpen} onClose={() => setHistoryOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ fontWeight: 800 }}>Configuration History — {historyBankName}</DialogTitle>
        <DialogContent dividers>
          {historyRows.length === 0 ? (
            <Typography variant="body2" color="text.secondary">No history entries found.</Typography>
          ) : (
            <Stack spacing={1.5}>
              {historyRows.map((h) => (
                <Box key={h.history_ref_id} sx={{ p: 1.5, borderRadius: 2, bgcolor: "#F8FAFC", border: "1px solid #E2E8F0" }}>
                  <Stack direction="row" justifyContent="space-between" sx={{ mb: 0.5 }}>
                    <Chip label={h.action_type} size="small" color="primary" variant="outlined" />
                    <Typography variant="caption" color="text.secondary">
                      {h.actor_email} • {h.created_at ? new Date(h.created_at).toLocaleString("en-IN") : ""}
                    </Typography>
                  </Stack>
                  <Typography variant="body2">{h.remarks}</Typography>
                </Box>
              ))}
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setHistoryOpen(false)}>Close</Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
