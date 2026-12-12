"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Divider,
  Stack,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import TuneRoundedIcon from "@mui/icons-material/TuneRounded";
import SaveRoundedIcon from "@mui/icons-material/SaveRounded";
import apiClient from "@/lib/api";

const fmtINR = (v: number) =>
  `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export default function AdminDepositChargesPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [configs, setConfigs] = useState<any[]>([]);
  const [history, setHistory] = useState<any[]>([]);
  const [previewAmount, setPreviewAmount] = useState<string>("50000");

  const [form, setForm] = useState({
    config_ref_id: undefined as number | undefined,
    fixed_charge: "0",
    percent_charge: "0",
    min_charge: "0",
    max_charge: "0",
    gst_percent: "18",
    effective_date: new Date().toISOString().slice(0, 10),
    is_enabled: true,
  });

  const loadConfigs = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiClient.get("/admin/bank-deposits/charges");
      const active = res.data?.active_config;
      setConfigs(res.data?.configs || []);
      setHistory(res.data?.history || []);
      if (active) {
        setForm({
          config_ref_id: active.config_ref_id,
          fixed_charge: String(active.fixed_charge ?? 0),
          percent_charge: String(active.percent_charge ?? 0),
          min_charge: String(active.min_charge ?? 0),
          max_charge: String(active.max_charge ?? 0),
          gst_percent: String(active.gst_percent ?? 18),
          effective_date: active.effective_date || new Date().toISOString().slice(0, 10),
          is_enabled: Boolean(active.is_enabled),
        });
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to load deposit charge configuration.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadConfigs();
  }, [loadConfigs]);

  const previewCalc = useMemo(() => {
    const gross = Math.max(0, Number(previewAmount) || 0);
    if (!form.is_enabled || gross <= 0) {
      return { gross, processing: 0, gst: 0, totalDebit: 0, netCredit: gross };
    }
    const fixed = Number(form.fixed_charge) || 0;
    const pct = Number(form.percent_charge) || 0;
    const minC = Number(form.min_charge) || 0;
    const maxC = Number(form.max_charge) || 0;
    const gstPct = Number(form.gst_percent) || 0;

    let base = fixed + (gross * pct) / 100;
    if (minC > 0 && base < minC) base = minC;
    if (maxC > 0 && base > maxC) base = maxC;
    const processing = Math.round(base * 100) / 100;
    const gst = Math.round(((processing * gstPct) / 100) * 100) / 100;
    const totalDebit = Math.min(gross, Math.round((processing + gst) * 100) / 100);
    const netCredit = Math.max(0, Math.round((gross - totalDebit) * 100) / 100);
    return { gross, processing, gst, totalDebit, netCredit };
  }, [form, previewAmount]);

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      await apiClient.post("/admin/bank-deposits/charges", {
        config_ref_id: form.config_ref_id,
        fixed_charge: Number(form.fixed_charge) || 0,
        percent_charge: Number(form.percent_charge) || 0,
        min_charge: Number(form.min_charge) || 0,
        max_charge: Number(form.max_charge) || 0,
        gst_percent: Number(form.gst_percent) || 0,
        effective_date: form.effective_date,
        is_enabled: form.is_enabled,
      });
      setSuccess("Deposit debit charges configuration saved.");
      await loadConfigs();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to save charge configuration.");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleRule = async (cfg: any) => {
    try {
      await apiClient.patch(`/admin/bank-deposits/charges/${cfg.config_ref_id}/toggle`, {
        is_enabled: !cfg.is_enabled,
      });
      setSuccess("Charge rule status updated.");
      await loadConfigs();
    } catch (err: any) {
      setError(err?.response?.data?.detail || "Failed to update charge status.");
    }
  };

  return (
    <Box sx={{ p: { xs: 2, md: 3 }, maxWidth: 1280, mx: "auto" }}>
      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mb: 3 }}>
        <TuneRoundedIcon sx={{ fontSize: 32, color: "primary.main" }} />
        <Box>
          <Typography variant="h5" fontWeight={800}>
            Deposit Debit Charges Configuration
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Configure processing charges and GST deducted from retailer bank deposits upon approval.
          </Typography>
        </Box>
      </Stack>

      {error && <Alert severity="error" onClose={() => setError(null)} sx={{ mb: 2 }}>{error}</Alert>}
      {success && <Alert severity="success" onClose={() => setSuccess(null)} sx={{ mb: 2 }}>{success}</Alert>}

      {loading ? (
        <Box sx={{ py: 6, textAlign: "center" }}><CircularProgress /></Box>
      ) : (
        <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "1.35fr 1fr" }, gap: 3, mb: 3 }}>
          <Card sx={{ borderRadius: 3, boxShadow: "0 4px 20px rgba(15,23,42,0.06)" }}>
            <CardContent>
              <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
                <Typography variant="h6" fontWeight={800}>Charge Rule Settings</Typography>
                <Stack direction="row" spacing={1} alignItems="center">
                  <Typography variant="body2" fontWeight={600}>{form.is_enabled ? "Enabled" : "Disabled"}</Typography>
                  <Switch checked={form.is_enabled} onChange={(e) => setForm({ ...form, is_enabled: e.target.checked })} color="success" />
                </Stack>
              </Stack>

              <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, gap: 2 }}>
                <TextField label="Fixed Charge (₹)" type="number" size="small" value={form.fixed_charge} onChange={(e) => setForm({ ...form, fixed_charge: e.target.value })} />
                <TextField label="Percentage Charge (%)" type="number" size="small" value={form.percent_charge} onChange={(e) => setForm({ ...form, percent_charge: e.target.value })} />
                <TextField label="Minimum Charge (₹)" type="number" size="small" value={form.min_charge} onChange={(e) => setForm({ ...form, min_charge: e.target.value })} />
                <TextField label="Maximum Charge (₹)" type="number" size="small" value={form.max_charge} onChange={(e) => setForm({ ...form, max_charge: e.target.value })} />
                <TextField label="GST on Charges (%)" type="number" size="small" value={form.gst_percent} onChange={(e) => setForm({ ...form, gst_percent: e.target.value })} />
                <TextField label="Effective Date" type="date" size="small" InputLabelProps={{ shrink: true }} value={form.effective_date} onChange={(e) => setForm({ ...form, effective_date: e.target.value })} />
              </Box>

              <Stack direction="row" spacing={1.5} sx={{ mt: 3 }}>
                <Button variant="contained" startIcon={<SaveRoundedIcon />} onClick={handleSave} disabled={saving} sx={{ borderRadius: 2, fontWeight: 700 }}>
                  {saving ? "Saving..." : "Save Configuration"}
                </Button>
                <Button
                  variant="outlined"
                  onClick={() =>
                    setForm({
                      config_ref_id: undefined,
                      fixed_charge: "0",
                      percent_charge: "0",
                      min_charge: "0",
                      max_charge: "0",
                      gst_percent: "18",
                      effective_date: new Date().toISOString().slice(0, 10),
                      is_enabled: true,
                    })
                  }
                >
                  New Rule
                </Button>
              </Stack>
            </CardContent>
          </Card>

          <Card sx={{ borderRadius: 3, bgcolor: "#F8FAFC", border: "1px solid #E2E8F0" }}>
            <CardContent>
              <Typography variant="h6" fontWeight={800} sx={{ mb: 1.5 }}>
                Live Calculation Preview
              </Typography>
              <TextField
                label="Sample Deposit Amount (₹)"
                type="number"
                size="small"
                fullWidth
                value={previewAmount}
                onChange={(e) => setPreviewAmount(e.target.value)}
                sx={{ mb: 2, bgcolor: "#FFFFFF" }}
              />
              <Stack spacing={1}>
                <Stack direction="row" justifyContent="space-between">
                  <Typography variant="body2" color="text.secondary">Deposit Amount</Typography>
                  <Typography variant="body2" fontWeight={700}>{fmtINR(previewCalc.gross)}</Typography>
                </Stack>
                <Stack direction="row" justifyContent="space-between">
                  <Typography variant="body2" color="text.secondary">Processing Charge</Typography>
                  <Typography variant="body2" fontWeight={700}>{fmtINR(previewCalc.processing)}</Typography>
                </Stack>
                <Stack direction="row" justifyContent="space-between">
                  <Typography variant="body2" color="text.secondary">GST on Charges ({form.gst_percent}%)</Typography>
                  <Typography variant="body2" fontWeight={700}>{fmtINR(previewCalc.gst)}</Typography>
                </Stack>
                <Divider />
                <Stack direction="row" justifyContent="space-between">
                  <Typography variant="body2" fontWeight={700}>Total Debit Charges</Typography>
                  <Typography variant="body2" fontWeight={800} color="error.main">{fmtINR(previewCalc.totalDebit)}</Typography>
                </Stack>
                <Stack direction="row" justifyContent="space-between">
                  <Typography variant="subtitle1" fontWeight={800}>Net Retailer Credit</Typography>
                  <Typography variant="subtitle1" fontWeight={800} color="success.main">{fmtINR(previewCalc.netCredit)}</Typography>
                </Stack>
              </Stack>
            </CardContent>
          </Card>
        </Box>
      )}

      <Card sx={{ borderRadius: 3 }}>
        <CardContent>
          <Typography variant="subtitle1" fontWeight={800} sx={{ mb: 1.5 }}>Configured Rules & Audit History</Typography>
          <TableContainer>
            <Table size="small">
              <TableHead sx={{ bgcolor: "#F8FAFC" }}>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700 }}>Effective Date</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Fixed</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Percent</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Min / Max</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>GST %</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Updated By</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {configs.map((c) => (
                  <TableRow key={c.config_ref_id} hover>
                    <TableCell>{c.effective_date}</TableCell>
                    <TableCell>{fmtINR(c.fixed_charge)}</TableCell>
                    <TableCell>{c.percent_charge}%</TableCell>
                    <TableCell>{fmtINR(c.min_charge)} / {fmtINR(c.max_charge)}</TableCell>
                    <TableCell>{c.gst_percent}%</TableCell>
                    <TableCell>
                      <Switch checked={c.is_enabled} size="small" onChange={() => handleToggleRule(c)} color="success" />
                      <Chip label={c.is_enabled ? "Active" : "Disabled"} size="small" color={c.is_enabled ? "success" : "default"} />
                    </TableCell>
                    <TableCell>{c.updated_by || c.created_by || "—"}</TableCell>
                  </TableRow>
                ))}
                {configs.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={7} align="center" sx={{ py: 3, color: "text.secondary" }}>
                      No charge rules configured yet (0.00 charges apply).
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>

          {history.length > 0 && (
            <Box sx={{ mt: 2.5 }}>
              <Typography variant="caption" fontWeight={700} color="text.secondary">RECENT CHANGES</Typography>
              <Stack spacing={1} sx={{ mt: 1 }}>
                {history.slice(0, 6).map((h) => (
                  <Box key={h.history_ref_id} sx={{ p: 1, borderRadius: 1.5, bgcolor: "#F8FAFC", border: "1px solid #E2E8F0", fontSize: "12px" }}>
                    <strong>{h.action_type}</strong> by {h.actor_email} on {h.created_at ? new Date(h.created_at).toLocaleString("en-IN") : ""}
                  </Box>
                ))}
              </Stack>
            </Box>
          )}
        </CardContent>
      </Card>
    </Box>
  );
}
