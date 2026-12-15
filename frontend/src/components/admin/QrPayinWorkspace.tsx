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
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  Grid,
  MenuItem,
  Paper,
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
import QrCode2RoundedIcon from "@mui/icons-material/QrCode2Rounded";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import ReceiptLongRoundedIcon from "@mui/icons-material/ReceiptLongRounded";
import CodeRoundedIcon from "@mui/icons-material/CodeRounded";
import PrintRoundedIcon from "@mui/icons-material/PrintRounded";
import SyncRoundedIcon from "@mui/icons-material/SyncRounded";
import SaveRoundedIcon from "@mui/icons-material/SaveRounded";
import AccountBalanceWalletRoundedIcon from "@mui/icons-material/AccountBalanceWalletRounded";
import WarningAmberRoundedIcon from "@mui/icons-material/WarningAmberRounded";
import apiClient from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";
import { AdminPageHeader } from "@/components/admin/AdminPageHeader";
import AdminQrReceiptReviewPanel from "@/components/near4you/AdminQrReceiptReviewPanel";
import {
  isQrTerminalDown,
  resolveQrImageSrc,
  type UnisusQrTerminal,
} from "@/lib/unisus-qr";

const NEAR4YOU_COMPANY_ID = "c1111111-1111-1111-1111-111111111111";

const formatCurrency = (val?: number | null) =>
  `₹${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

interface AdminTransaction {
  id: string | number;
  topup_request_id: string | number;
  unisus_payment_request_id: string | number | null;
  reference_no: string;
  qr_id: string | number;
  retailer_ref_id?: number | null;
  retailer_name?: string | null;
  retailer_code?: string | null;
  amount: number;
  mdr_percent?: number;
  mdr_fixed?: number;
  mdr_amount?: number;
  gst_percent?: number;
  gst_amount?: number;
  total_charges?: number;
  net_amount?: number;
  status: string;
  admin_remark?: string | null;
  raw_response?: any;
  raw_callback?: any;
  created_date?: string | null;
}

interface MdrStatement {
  company_name: string;
  display_name: string;
  company_gst?: string | null;
  retailer_name: string;
  retailer_code: string;
  transaction_reference: string;
  utr_reference: string;
  partner_request_id?: number | null;
  gross_amount: number;
  mdr_percent: number;
  mdr_fixed: number;
  mdr_amount: number;
  gst_percent: number;
  gst_amount: number;
  total_charges: number;
  net_settlement_amount: number;
  status: string;
  transaction_date?: string | null;
}

export type QrPayinSection = "transactions" | "mdr" | "terminals" | "ocr-reviews";

const QR_META: Record<QrPayinSection, { title: string; subtitle: string; breadcrumb: string }> = {
  transactions: {
    title: "QR PayIn Transactions & API Logs",
    subtitle: "Monitor Near4You retailer QR PayIn transactions, status sync, and partner API/webhook logs.",
    breadcrumb: "QR Transactions",
  },
  mdr: {
    title: "QR PayIn MDR Configuration",
    subtitle: "Configure Near4You QR PayIn MDR rates, taxes, and generate printable MDR statements.",
    breadcrumb: "QR MDR Config",
  },
  terminals: {
    title: "QR Partner Balance & Terminals",
    subtitle: "Inspect live partner wallet balance and active Near4You QR collection terminals.",
    breadcrumb: "Partner Terminals",
  },
  "ocr-reviews": {
    title: "QR Receipt OCR Reviews",
    subtitle: "Review, approve, or reject OCR-extracted retailer QR payment receipts.",
    breadcrumb: "Receipt OCR Reviews",
  },
};

export function QrPayinWorkspace({ section }: { section: QrPayinSection }) {
  const { user } = useAuth();
  const branding = useCompanyBranding();

  const isNear4You = useMemo(() => {
    const companyRefId = Number((user as any)?.company_ref_id || (branding as any)?.company_ref_id || 0);
    const companyId = String((user as any)?.company_id || (branding as any)?.company_id || "").toLowerCase();
    const companyName = String(
      (branding as any)?.display_name || (branding as any)?.company_name || (user as any)?.company_name || ""
    ).toLowerCase();
    const domain = String((branding as any)?.domain_name || "").toLowerCase();

    return (
      companyRefId === 1 ||
      companyId === NEAR4YOU_COMPANY_ID ||
      companyName.includes("near4you") ||
      companyName.includes("sathus") ||
      domain.includes("near4you")
    );
  }, [user, branding]);

  const tab =
    section === "transactions" ? 0 : section === "mdr" ? 1 : section === "terminals" ? 2 : 3;
  const meta = QR_META[section];
  const [feedback, setFeedback] = useState<{ type: "success" | "warning" | "error"; text: string } | null>(null);

  // Filters & Transactions
  const [retailerFilter, setRetailerFilter] = useState("");
  const [referenceFilter, setReferenceFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [transactions, setTransactions] = useState<AdminTransaction[]>([]);
  const [loadingTx, setLoadingTx] = useState(false);

  // Dialogs
  const [selectedLogTx, setSelectedLogTx] = useState<AdminTransaction | null>(null);
  const [statement, setStatement] = useState<MdrStatement | null>(null);
  const [loadingStatement, setLoadingStatement] = useState(false);

  // MDR Config
  const [mdrPercent, setMdrPercent] = useState("0");
  const [fixedCharge, setFixedCharge] = useState("0");
  const [gstPercent, setGstPercent] = useState("18");
  const [mdrEnabled, setMdrEnabled] = useState(true);
  const [savingMdr, setSavingMdr] = useState(false);
  const [sampleAmount, setSampleAmount] = useState("10000");

  // Balance & QR Sync
  const [partnerBalance, setPartnerBalance] = useState<number | null>(null);
  const [balanceCurrency, setBalanceCurrency] = useState("INR");
  const [balancePartnerError, setBalancePartnerError] = useState<string | null>(null);
  const [balanceIsCached, setBalanceIsCached] = useState(false);
  const [qrs, setQrs] = useState<UnisusQrTerminal[]>([]);
  const [partnerQrDown, setPartnerQrDown] = useState(false);
  const [terminalError, setTerminalError] = useState<string | null>(null);
  const [brokenQrIds, setBrokenQrIds] = useState<Record<string, boolean>>({});
  const [syncing, setSyncing] = useState(false);
  const [syncStatus, setSyncStatus] = useState<{
    used_today: number;
    daily_limit: number;
    remaining_today: number;
    last_qr_sync_at?: string | null;
    active_qr_count?: number;
    down_qr_count?: number;
    partner_qr_down?: boolean;
  } | null>(null);

  const loadTransactions = useCallback(async () => {
    if (!isNear4You) return;
    try {
      setLoadingTx(true);
      const params: Record<string, string> = {};
      if (statusFilter && statusFilter !== "ALL") params.status = statusFilter;
      if (retailerFilter.trim()) params.retailer = retailerFilter.trim();
      if (referenceFilter.trim()) params.reference_no = referenceFilter.trim();
      if (dateFrom) params.date_from = dateFrom;
      if (dateTo) params.date_to = dateTo;
      const res = await apiClient.get("/api/v1/unisus/admin/transactions", { params });
      setTransactions(res.data?.items || []);
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to load Near4You QR Payin transactions.",
      });
    } finally {
      setLoadingTx(false);
    }
  }, [isNear4You, statusFilter, retailerFilter, referenceFilter, dateFrom, dateTo]);

  const loadMdrConfig = useCallback(async () => {
    if (!isNear4You) return;
    try {
      const res = await apiClient.get("/api/v1/unisus/admin/mdr-config");
      const cfg = res.data?.config;
      if (cfg) {
        setMdrPercent(String(cfg.mdr_percent ?? 0));
        setFixedCharge(String(cfg.fixed_charge ?? 0));
        setGstPercent(String(cfg.gst_percent ?? 18));
        setMdrEnabled(Boolean(cfg.is_enabled));
      }
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to load MDR configuration.",
      });
    }
  }, [isNear4You]);

  const loadBalanceAndQrs = useCallback(async () => {
    if (!isNear4You) return;
    setTerminalError(null);
    const [balResult, qrResult, syncResult] = await Promise.allSettled([
      apiClient.get("/api/v1/unisus/balance"),
      apiClient.get("/api/v1/unisus/qrs"),
      apiClient.get("/api/v1/unisus/admin/qr-sync-status"),
    ]);

    if (balResult.status === "fulfilled") {
      const bData = balResult.value.data || {};
      setPartnerBalance(bData.balance ?? null);
      setBalanceCurrency(bData.currency || "INR");
      setBalanceIsCached(Boolean(bData.is_cached));
      setBalancePartnerError(bData.partner_error || null);
    } else {
      const err: any = balResult.reason;
      setBalancePartnerError(err?.response?.data?.detail || "Unable to fetch partner wallet balance.");
    }

    if (qrResult.status === "fulfilled") {
      const qPayload = qrResult.value.data || {};
      const list: UnisusQrTerminal[] = qPayload.data?.qrs || [];
      setQrs(list);
      setBrokenQrIds({});
      const hasDown = Boolean(qPayload.partner_qr_down ?? qPayload.data?.partner_qr_down) ||
        list.some((item) => isQrTerminalDown(item));
      setPartnerQrDown(hasDown);
    } else {
      const err: any = qrResult.reason;
      setTerminalError(err?.response?.data?.detail || "Failed to load QR terminals from API.");
    }

    if (syncResult.status === "fulfilled") {
      setSyncStatus(syncResult.value.data?.sync_status || null);
    }
  }, [isNear4You]);

  useEffect(() => {
    loadTransactions();
    loadMdrConfig();
    loadBalanceAndQrs();
  }, [loadTransactions, loadMdrConfig, loadBalanceAndQrs]);

  const handleOpenStatement = async (txId: string | number) => {
    try {
      setLoadingStatement(true);
      const res = await apiClient.get(`/api/v1/unisus/admin/transactions/${txId}/statement`);
      setStatement(res.data?.statement || null);
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to generate MDR statement.",
      });
    } finally {
      setLoadingStatement(false);
    }
  };

  const handleSaveMdr = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setSavingMdr(true);
      const res = await apiClient.post("/api/v1/unisus/admin/mdr-config", {
        mdr_percent: parseFloat(mdrPercent || "0"),
        fixed_charge: parseFloat(fixedCharge || "0"),
        gst_percent: parseFloat(gstPercent || "0"),
        is_enabled: mdrEnabled,
      });
      setFeedback({
        type: "success",
        text: res.data?.msg || "MDR configuration saved.",
      });
      await loadMdrConfig();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to save MDR configuration.",
      });
    } finally {
      setSavingMdr(false);
    }
  };

  const handleSyncQrs = async () => {
    try {
      setSyncing(true);
      const res = await apiClient.post("/api/v1/unisus/sync-qrs");
      const data = res.data || {};
      const isDown = Boolean(data.partner_qr_down) || (data.active_count ?? 0) === 0;
      setFeedback({
        type: isDown ? "warning" : "success",
        text: data.msg || `Synced ${data.count ?? 0} QR terminal(s) from UnisusPay.`,
      });
      await loadBalanceAndQrs();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Failed to sync QR terminals.",
      });
    } finally {
      setSyncing(false);
    }
  };

  const handlePrintStatement = () => {
    if (!statement) return;
    const w = window.open("", "_blank", "width=800,height=900");
    if (!w) return;
    w.document.write(`
      <html>
        <head>
          <title>MDR Settlement Statement - ${statement.utr_reference}</title>
          <style>
            body { font-family: Arial, sans-serif; padding: 32px; color: #0f172a; }
            .box { border: 1px solid #cbd5e1; border-radius: 8px; padding: 24px; max-width: 720px; margin: 0 auto; }
            h2 { margin: 0 0 4px 0; color: #1e3a8a; }
            .muted { color: #64748b; font-size: 13px; margin-bottom: 20px; }
            table { width: 100%; border-collapse: collapse; margin-top: 16px; }
            th, td { border: 1px solid #e2e8f0; padding: 10px 12px; text-align: left; font-size: 14px; }
            th { background: #f8fafc; width: 45%; }
            .right { text-align: right; }
            .total { font-weight: bold; background: #f0fdf4; color: #166534; }
          </style>
        </head>
        <body>
          <div class="box">
            <h2>${statement.display_name} (${statement.company_name})</h2>
            <div class="muted">Near4You QR Payin — MDR Settlement Statement ${statement.company_gst ? `| GSTIN: ${statement.company_gst}` : ""}</div>
            <table>
              <tr><th>Retailer</th><td>${statement.retailer_name} (${statement.retailer_code})</td></tr>
              <tr><th>UTR / Reference No</th><td>${statement.utr_reference}</td></tr>
              <tr><th>Transaction Reference</th><td>${statement.transaction_reference}</td></tr>
              <tr><th>Partner Request ID</th><td>${statement.partner_request_id || "-"}</td></tr>
              <tr><th>Transaction Date</th><td>${statement.transaction_date || "-"}</td></tr>
              <tr><th>Status</th><td>${statement.status}</td></tr>
              <tr><th>Gross Payin Amount</th><td class="right">${formatCurrency(statement.gross_amount)}</td></tr>
              <tr><th>MDR (${statement.mdr_percent}% + ₹${statement.mdr_fixed})</th><td class="right">${formatCurrency(statement.mdr_amount)}</td></tr>
              <tr><th>GST (${statement.gst_percent}%)</th><td class="right">${formatCurrency(statement.gst_amount)}</td></tr>
              <tr><th>Total Charges</th><td class="right">${formatCurrency(statement.total_charges)}</td></tr>
              <tr class="total"><th>Net Settlement Amount</th><td class="right">${formatCurrency(statement.net_settlement_amount)}</td></tr>
            </table>
          </div>
          <script>window.onload = function() { window.print(); };</script>
        </body>
      </html>
    `);
    w.document.close();
  };

  const liveMdrPreview = useMemo(() => {
    const amt = parseFloat(sampleAmount) || 0;
    const pct = parseFloat(mdrPercent) || 0;
    const fix = parseFloat(fixedCharge) || 0;
    const gstPct = parseFloat(gstPercent) || 0;
    if (!mdrEnabled || amt <= 0) {
      return { mdr: 0, gst: 0, total: 0, net: amt };
    }
    const mdr = Number(((amt * pct) / 100 + fix).toFixed(2));
    const gst = Number(((mdr * gstPct) / 100).toFixed(2));
    const total = Number((mdr + gst).toFixed(2));
    const net = Number(Math.max(0, amt - total).toFixed(2));
    return { mdr, gst, total, net };
  }, [sampleAmount, mdrPercent, fixedCharge, gstPercent, mdrEnabled]);

  if (!isNear4You) {
    return (
      <Box sx={{ p: 3, maxWidth: 820, mx: "auto" }}>
        <Alert severity="error" variant="filled">
          Access Restricted: Near4You QR Payin Management is accessible exclusively to Near4You Admins.
        </Alert>
      </Box>
    );
  }

  return (
    <Box sx={{ p: { xs: 2, md: 3 }, maxWidth: 1400, mx: "auto" }}>
      <AdminPageHeader
        title={meta.title}
        subtitle={meta.subtitle}
        icon={<QrCode2RoundedIcon sx={{ color: "#A20A3A" }} />}
        badge="Near4You Only"
        breadcrumbs={[
          { label: "BBPS & QR Collections", href: "/admin/qr-payin/transactions" },
          { label: meta.breadcrumb },
        ]}
        actions={
          <Button
            variant="outlined"
            startIcon={<RefreshRoundedIcon />}
            onClick={() => {
              loadTransactions();
              loadMdrConfig();
              loadBalanceAndQrs();
            }}
          >
            Refresh All
          </Button>
        }
      />

      {feedback && (
        <Alert severity={feedback.type} sx={{ mb: 2.5 }} onClose={() => setFeedback(null)}>
          {feedback.text}
        </Alert>
      )}

      <Paper variant="outlined" sx={{ borderRadius: 2.5 }}>

        {/* Tab 0: Transactions & Logs */}
        {tab === 0 && (
          <Box sx={{ p: 3 }}>
            <Grid container spacing={2} sx={{ mb: 3 }}>
              <Grid size={{ xs: 12, sm: 3 }}>
                <TextField
                  fullWidth
                  size="small"
                  label="Retailer Name / Code"
                  value={retailerFilter}
                  onChange={(e) => setRetailerFilter(e.target.value)}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 2.5 }}>
                <TextField
                  fullWidth
                  size="small"
                  label="UTR / Reference No"
                  value={referenceFilter}
                  onChange={(e) => setReferenceFilter(e.target.value)}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 2 }}>
                <TextField
                  select
                  fullWidth
                  size="small"
                  label="Status"
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                >
                  <MenuItem value="ALL">All</MenuItem>
                  <MenuItem value="PENDING">Pending</MenuItem>
                  <MenuItem value="SUCCESS">Success</MenuItem>
                  <MenuItem value="FAIL">Fail</MenuItem>
                </TextField>
              </Grid>
              <Grid size={{ xs: 6, sm: 1.75 }}>
                <TextField
                  fullWidth
                  size="small"
                  type="date"
                  label="From"
                  InputLabelProps={{ shrink: true }}
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                />
              </Grid>
              <Grid size={{ xs: 6, sm: 1.75 }}>
                <TextField
                  fullWidth
                  size="small"
                  type="date"
                  label="To"
                  InputLabelProps={{ shrink: true }}
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                />
              </Grid>
              <Grid size={{ xs: 12, sm: 1 }}>
                <Button fullWidth variant="contained" onClick={loadTransactions} sx={{ height: 40 }}>
                  Filter
                </Button>
              </Grid>
            </Grid>

            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Date</TableCell>
                    <TableCell>Retailer</TableCell>
                    <TableCell>UTR / Reference</TableCell>
                    <TableCell align="right">Gross</TableCell>
                    <TableCell align="right">MDR + GST</TableCell>
                    <TableCell align="right">Net Settlement</TableCell>
                    <TableCell>Status</TableCell>
                    <TableCell align="right">Actions</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {loadingTx ? (
                    <TableRow>
                      <TableCell colSpan={8} align="center" sx={{ py: 4 }}>
                        <CircularProgress size={24} />
                      </TableCell>
                    </TableRow>
                  ) : transactions.length === 0 ? (
                    <TableRow>
                      <TableCell colSpan={8} align="center" sx={{ py: 4 }}>
                        <Typography variant="body2" color="text.secondary">
                          No Near4You QR Payin transactions found.
                        </Typography>
                      </TableCell>
                    </TableRow>
                  ) : (
                    transactions.map((tx) => {
                      const st = String(tx.status || "PENDING").toUpperCase();
                      const color = st === "SUCCESS" ? "success" : st === "FAIL" ? "error" : "warning";
                      return (
                        <TableRow key={tx.id} hover>
                          <TableCell>
                            {tx.created_date ? new Date(tx.created_date).toLocaleString("en-IN") : "-"}
                          </TableCell>
                          <TableCell>
                            <Typography variant="body2" fontWeight={600}>
                              {tx.retailer_name || "Retailer"}
                            </Typography>
                            <Typography variant="caption" color="text.secondary">
                              {tx.retailer_code || `ID #${tx.retailer_ref_id || "-"}`}
                            </Typography>
                          </TableCell>
                          <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>
                            {tx.reference_no}
                          </TableCell>
                          <TableCell align="right">{formatCurrency(tx.amount)}</TableCell>
                          <TableCell align="right">{formatCurrency(tx.total_charges)}</TableCell>
                          <TableCell align="right" sx={{ fontWeight: 700 }}>
                            {formatCurrency(tx.net_amount ?? tx.amount)}
                          </TableCell>
                          <TableCell>
                            <Chip size="small" label={st} color={color} />
                          </TableCell>
                          <TableCell align="right">
                            <Stack direction="row" spacing={1} justifyContent="flex-end">
                              <Button
                                size="small"
                                variant="outlined"
                                startIcon={<CodeRoundedIcon />}
                                onClick={() => setSelectedLogTx(tx)}
                              >
                                Logs
                              </Button>
                              <Button
                                size="small"
                                variant="contained"
                                startIcon={<ReceiptLongRoundedIcon />}
                                onClick={() => handleOpenStatement(tx.id)}
                              >
                                MDR Slip
                              </Button>
                            </Stack>
                          </TableCell>
                        </TableRow>
                      );
                    })
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}

        {/* Tab 1: MDR Configuration */}
        {tab === 1 && (
          <Box sx={{ p: 3 }}>
            <Grid container spacing={3}>
              <Grid size={{ xs: 12, md: 6 }}>
                <Card variant="outlined">
                  <CardContent>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                      Configure Near4You QR Payin MDR
                    </Typography>
                    <Box component="form" onSubmit={handleSaveMdr}>
                      <Stack spacing={2.2} sx={{ mt: 2 }}>
                        <FormControlLabel
                          control={
                            <Switch
                              checked={mdrEnabled}
                              onChange={(e) => setMdrEnabled(e.target.checked)}
                            />
                          }
                          label="Enable MDR Deduction on QR Payin"
                        />
                        <TextField
                          fullWidth
                          type="number"
                          label="MDR Percentage (%)"
                          value={mdrPercent}
                          onChange={(e) => setMdrPercent(e.target.value)}
                          inputProps={{ min: 0, step: "0.01" }}
                        />
                        <TextField
                          fullWidth
                          type="number"
                          label="Fixed Charge per Transaction (INR)"
                          value={fixedCharge}
                          onChange={(e) => setFixedCharge(e.target.value)}
                          inputProps={{ min: 0, step: "0.01" }}
                        />
                        <TextField
                          fullWidth
                          type="number"
                          label="GST on MDR (%)"
                          value={gstPercent}
                          onChange={(e) => setGstPercent(e.target.value)}
                          inputProps={{ min: 0, step: "0.01" }}
                        />
                        <Button
                          type="submit"
                          variant="contained"
                          disabled={savingMdr}
                          startIcon={savingMdr ? <CircularProgress size={18} color="inherit" /> : <SaveRoundedIcon />}
                        >
                          {savingMdr ? "Saving..." : "Save MDR Configuration"}
                        </Button>
                      </Stack>
                    </Box>
                  </CardContent>
                </Card>
              </Grid>

              <Grid size={{ xs: 12, md: 6 }}>
                <Card variant="outlined" sx={{ bgcolor: "#f8fafc" }}>
                  <CardContent>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                      Live MDR Settlement Simulator
                    </Typography>
                    <TextField
                      fullWidth
                      size="small"
                      type="number"
                      label="Sample Payin Amount (INR)"
                      value={sampleAmount}
                      onChange={(e) => setSampleAmount(e.target.value)}
                      sx={{ mt: 1, mb: 2.5 }}
                    />
                    <Divider sx={{ mb: 2 }} />
                    <Stack spacing={1.2}>
                      <Stack direction="row" justifyContent="space-between">
                        <Typography variant="body2" color="text.secondary">MDR Fee</Typography>
                        <Typography variant="body2" fontWeight={600}>{formatCurrency(liveMdrPreview.mdr)}</Typography>
                      </Stack>
                      <Stack direction="row" justifyContent="space-between">
                        <Typography variant="body2" color="text.secondary">GST</Typography>
                        <Typography variant="body2" fontWeight={600}>{formatCurrency(liveMdrPreview.gst)}</Typography>
                      </Stack>
                      <Stack direction="row" justifyContent="space-between">
                        <Typography variant="body2" color="text.secondary">Total Charges</Typography>
                        <Typography variant="body2" fontWeight={700}>{formatCurrency(liveMdrPreview.total)}</Typography>
                      </Stack>
                      <Divider />
                      <Stack direction="row" justifyContent="space-between">
                        <Typography variant="subtitle2" fontWeight={700}>Net Retailer Credit</Typography>
                        <Typography variant="subtitle1" fontWeight={800} color="success.main">
                          {formatCurrency(liveMdrPreview.net)}
                        </Typography>
                      </Stack>
                    </Stack>
                  </CardContent>
                </Card>
              </Grid>
            </Grid>
          </Box>
        )}

        {/* Tab 2: Balance & QR Terminals */}
        {tab === 2 && (
          <Box sx={{ p: 3 }}>
            <Stack
              direction={{ xs: "column", sm: "row" }}
              justifyContent="space-between"
              alignItems={{ xs: "flex-start", sm: "center" }}
              spacing={2}
              sx={{ mb: 3 }}
            >
              <Paper variant="outlined" sx={{ p: 2, px: 3, display: "flex", alignItems: "center", gap: 2 }}>
                <AccountBalanceWalletRoundedIcon color="primary" fontSize="large" />
                <Box>
                  <Typography variant="caption" color="text.secondary">
                    UnisusPay Partner Wallet Balance {balanceIsCached ? "(Cached)" : ""}
                  </Typography>
                  <Typography variant="h6" fontWeight={800}>
                    {partnerBalance !== null ? `${balanceCurrency} ${partnerBalance.toLocaleString("en-IN")}` : "Unavailable"}
                  </Typography>
                </Box>
              </Paper>

              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems="center">
                {syncStatus && (
                  <Chip
                    label={`Daily QR API Quota: ${syncStatus.used_today} / ${syncStatus.daily_limit} used (${syncStatus.remaining_today} left)`}
                    color={syncStatus.remaining_today > 0 ? "info" : "warning"}
                    variant="outlined"
                  />
                )}
                <Button
                  variant="outlined"
                  startIcon={<RefreshRoundedIcon />}
                  onClick={loadBalanceAndQrs}
                >
                  Refresh
                </Button>
                <Button
                  variant="contained"
                  startIcon={syncing ? <CircularProgress size={18} color="inherit" /> : <SyncRoundedIcon />}
                  disabled={syncing || (syncStatus !== null && syncStatus.remaining_today <= 0)}
                  onClick={handleSyncQrs}
                >
                  {syncing ? "Generating / Syncing..." : "Generate / Sync QR from UnisusPay"}
                </Button>
              </Stack>
            </Stack>

            {terminalError && (
              <Alert severity="error" sx={{ mb: 2 }}>
                {terminalError}
              </Alert>
            )}

            {balancePartnerError && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                Partner wallet check alert: {balancePartnerError}
              </Alert>
            )}

            {partnerQrDown && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                Partner QR gateway status is currently <strong>QR DOWN</strong> (or returned no valid QR image).
                Retailer QR collection is automatically paused for downed terminals until UnisusPay restores an active QR. Failed/down syncs do not consume your 3/day quota.
              </Alert>
            )}

            {qrs.length === 0 && !terminalError && (
              <Alert severity="info" sx={{ mb: 2 }}>
                No QR terminals stored in database yet. Click &quot;Generate / Sync QR from UnisusPay&quot; (up to 3 times per day) to fetch and store QR codes for all Near4You retailers.
              </Alert>
            )}

            <Grid container spacing={2.5}>
              {qrs.map((q) => {
                const src = resolveQrImageSrc(q);
                const isBroken = Boolean(brokenQrIds[q.qr_id]);
                const isDown = isQrTerminalDown(q, isBroken);
                return (
                  <Grid key={q.qr_id} size={{ xs: 12, sm: 6, md: 4 }}>
                    <Card
                      variant="outlined"
                      sx={{
                        borderColor: isDown ? "warning.main" : undefined,
                        bgcolor: isDown ? "#fffbeb" : undefined,
                      }}
                    >
                      <CardContent sx={{ textAlign: "center" }}>
                        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
                          <Chip
                            size="small"
                            label={isDown ? "QR DOWN" : "ACTIVE"}
                            color={isDown ? "error" : "success"}
                          />
                          {q.is_default_qr && (
                            <Chip size="small" label="Default" variant="outlined" />
                          )}
                        </Stack>

                        {!isDown && src ? (
                          <Box
                            component="img"
                            src={src}
                            alt={q.title || `QR #${q.qr_id}`}
                            onError={() =>
                              setBrokenQrIds((prev) => ({ ...prev, [q.qr_id]: true }))
                            }
                            sx={{ width: 160, height: 160, objectFit: "contain", mb: 1, mx: "auto", display: "block" }}
                          />
                        ) : (
                          <Box
                            sx={{
                              width: 160,
                              height: 160,
                              mx: "auto",
                              mb: 1,
                              borderRadius: 2,
                              border: "1px dashed",
                              borderColor: "warning.main",
                              bgcolor: "#fef3c7",
                              display: "flex",
                              flexDirection: "column",
                              alignItems: "center",
                              justifyContent: "center",
                              px: 1.5,
                              color: "#92400e",
                            }}
                          >
                            <WarningAmberRoundedIcon sx={{ fontSize: 38, mb: 0.75 }} />
                            <Typography variant="caption" fontWeight={700}>
                              QR Terminal Unavailable
                            </Typography>
                            <Typography variant="caption" sx={{ fontSize: 11, mt: 0.25 }}>
                              {isBroken ? "Invalid QR image data" : "Partner returned QR DOWN"}
                            </Typography>
                          </Box>
                        )}

                        <Typography variant="subtitle2" fontWeight={700}>
                          {q.title || `QR #${q.qr_id}`}
                        </Typography>
                        <Typography variant="caption" color="text.secondary" sx={{ display: "block", fontFamily: "monospace" }}>
                          QR ID: {q.qr_id}
                        </Typography>
                        {isDown && q.status_reason && (
                          <Typography variant="caption" color="warning.dark" sx={{ display: "block", mt: 0.5 }}>
                            {q.status_reason}
                          </Typography>
                        )}
                      </CardContent>
                    </Card>
                  </Grid>
                );
              })}
            </Grid>
          </Box>
        )}

        {/* Tab 3: Receipt OCR Reviews */}
        {tab === 3 && <AdminQrReceiptReviewPanel />}
      </Paper>

      {/* API / Callback Logs Dialog */}
      <Dialog open={Boolean(selectedLogTx)} onClose={() => setSelectedLogTx(null)} maxWidth="md" fullWidth>
        <DialogTitle>API Response &amp; Callback Logs — {selectedLogTx?.reference_no}</DialogTitle>
        <DialogContent dividers>
          <Typography variant="subtitle2" fontWeight={700} gutterBottom>
            Partner Submit API Response
          </Typography>
          <Paper variant="outlined" sx={{ p: 1.5, mb: 2, bgcolor: "#0f172a", color: "#e2e8f0", overflowX: "auto" }}>
            <pre style={{ margin: 0, fontSize: 12 }}>
              {JSON.stringify(selectedLogTx?.raw_response || {}, null, 2)}
            </pre>
          </Paper>
          <Typography variant="subtitle2" fontWeight={700} gutterBottom>
            Partner Webhook Callback Payload
          </Typography>
          <Paper variant="outlined" sx={{ p: 1.5, bgcolor: "#0f172a", color: "#e2e8f0", overflowX: "auto" }}>
            <pre style={{ margin: 0, fontSize: 12 }}>
              {JSON.stringify(selectedLogTx?.raw_callback || {}, null, 2)}
            </pre>
          </Paper>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setSelectedLogTx(null)}>Close</Button>
        </DialogActions>
      </Dialog>

      {/* MDR Settlement Statement Dialog */}
      <Dialog open={Boolean(statement) || loadingStatement} onClose={() => setStatement(null)} maxWidth="sm" fullWidth>
        <DialogTitle>MDR Settlement Statement / Slip</DialogTitle>
        <DialogContent dividers>
          {loadingStatement ? (
            <Box sx={{ py: 4, textAlign: "center" }}>
              <CircularProgress />
            </Box>
          ) : statement ? (
            <Stack spacing={1.2}>
              <Typography variant="subtitle1" fontWeight={800}>
                {statement.display_name} ({statement.company_name})
              </Typography>
              {statement.company_gst && (
                <Typography variant="caption" color="text.secondary">
                  GSTIN: {statement.company_gst}
                </Typography>
              )}
              <Divider />
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2" color="text.secondary">Retailer</Typography>
                <Typography variant="body2" fontWeight={600}>
                  {statement.retailer_name} ({statement.retailer_code})
                </Typography>
              </Stack>
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2" color="text.secondary">UTR / Reference</Typography>
                <Typography variant="body2" fontWeight={600}>{statement.utr_reference}</Typography>
              </Stack>
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2" color="text.secondary">Status</Typography>
                <Chip size="small" label={statement.status} color={statement.status === "SUCCESS" ? "success" : "warning"} />
              </Stack>
              <Divider />
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2">Gross Amount</Typography>
                <Typography variant="body2" fontWeight={700}>{formatCurrency(statement.gross_amount)}</Typography>
              </Stack>
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2">MDR ({statement.mdr_percent}% + ₹{statement.mdr_fixed})</Typography>
                <Typography variant="body2">{formatCurrency(statement.mdr_amount)}</Typography>
              </Stack>
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2">GST ({statement.gst_percent}%)</Typography>
                <Typography variant="body2">{formatCurrency(statement.gst_amount)}</Typography>
              </Stack>
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="body2">Total Charges</Typography>
                <Typography variant="body2" fontWeight={700}>{formatCurrency(statement.total_charges)}</Typography>
              </Stack>
              <Divider />
              <Stack direction="row" justifyContent="space-between">
                <Typography variant="subtitle2" fontWeight={800}>Net Settlement Amount</Typography>
                <Typography variant="subtitle1" fontWeight={800} color="success.main">
                  {formatCurrency(statement.net_settlement_amount)}
                </Typography>
              </Stack>
            </Stack>
          ) : null}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setStatement(null)}>Close</Button>
          {statement && (
            <Button variant="contained" startIcon={<PrintRoundedIcon />} onClick={handlePrintStatement}>
              Print / Download PDF
            </Button>
          )}
        </DialogActions>
      </Dialog>
    </Box>
  );
}
