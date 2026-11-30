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
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import CreditCardRoundedIcon from "@mui/icons-material/CreditCardRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import SaveRoundedIcon from "@mui/icons-material/SaveRounded";
import ReceiptLongRoundedIcon from "@mui/icons-material/ReceiptLongRounded";
import apiClient from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCompanyBranding } from "@/hooks/useCompanyBranding";

const NEAR4YOU_COMPANY_ID = "c1111111-1111-1111-1111-111111111111";

const formatCurrency = (val?: number | null) =>
  `₹${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

export default function Near4YouAdminCcBillPayPage() {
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

  const [tab, setTab] = useState(0);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Report Filters
  const [search, setSearch] = useState("");
  const [billerFilter, setBillerFilter] = useState("");
  const [vendorFilter, setVendorFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [reports, setReports] = useState<any[]>([]);
  const [loadingReports, setLoadingReports] = useState(false);
  const [selectedReceipt, setSelectedReceipt] = useState<any | null>(null);

  // Service & MDR Config
  const [serviceEnabled, setServiceEnabled] = useState(true);
  const [activeVendorCode, setActiveVendorCode] = useState("");
  const [mdrPercent, setMdrPercent] = useState("0");
  const [fixedCharge, setFixedCharge] = useState("0");
  const [gstPercent, setGstPercent] = useState("18");
  const [calcMethod, setCalcMethod] = useState("PERCENT_PLUS_FIXED");
  const [savingConfig, setSavingConfig] = useState(false);

  // Dynamic Vendors
  const [vendors, setVendors] = useState<any[]>([]);
  const [vendorBalance, setVendorBalance] = useState<{ vendor_name: string; balance: number } | null>(null);
  const [vCode, setVCode] = useState("EARTHLYPATH");
  const [vName, setVName] = useState("EarthlyPath BBPS");
  const [vBaseUrl, setVBaseUrl] = useState("https://api.Earthlypath.com/api");
  const [vAuthKey, setVAuthKey] = useState("");
  const [vTokenKey, setVTokenKey] = useState("");
  const [vPriority, setVPriority] = useState("1");
  const [vActive, setVActive] = useState(true);
  const [savingVendor, setSavingVendor] = useState(false);

  const loadReports = useCallback(async () => {
    if (!isNear4You) return;
    try {
      setLoadingReports(true);
      const params: Record<string, string> = {};
      if (search.trim()) params.search = search.trim();
      if (billerFilter.trim()) params.biller = billerFilter.trim();
      if (vendorFilter) params.vendor_ref_id = vendorFilter;
      if (statusFilter !== "ALL") params.status = statusFilter;
      if (dateFrom) params.date_from = dateFrom;
      if (dateTo) params.date_to = dateTo;
      const res = await apiClient.get("/api/v1/bbps/cc/admin/reports", { params });
      setReports(res.data?.items || []);
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to load BBPS report." });
    } finally {
      setLoadingReports(false);
    }
  }, [isNear4You, search, billerFilter, vendorFilter, statusFilter, dateFrom, dateTo]);

  const loadConfigAndVendors = useCallback(async () => {
    if (!isNear4You) return;
    try {
      const [cfgRes, vRes] = await Promise.all([
        apiClient.get("/api/v1/bbps/cc/admin/config"),
        apiClient.get("/api/v1/bbps/cc/admin/vendors"),
      ]);
      const cfg = cfgRes.data?.config;
      if (cfg) {
        setServiceEnabled(Boolean(cfg.is_enabled));
        setActiveVendorCode(cfg.active_vendor_code || "");
        setMdrPercent(String(cfg.mdr_percent ?? 0));
        setFixedCharge(String(cfg.fixed_charge ?? 0));
        setGstPercent(String(cfg.gst_percent ?? 18));
        setCalcMethod(cfg.calc_method || "PERCENT_PLUS_FIXED");
      }
      setVendors(vRes.data?.vendors || []);
      try {
        const balRes = await apiClient.get("/api/v1/bbps/cc/admin/balance");
        setVendorBalance({ vendor_name: balRes.data?.vendor_name, balance: balRes.data?.balance });
      } catch {
        setVendorBalance(null);
      }
    } catch {
      // silent
    }
  }, [isNear4You]);

  useEffect(() => {
    loadReports();
    loadConfigAndVendors();
  }, [loadReports, loadConfigAndVendors]);

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setSavingConfig(true);
      const res = await apiClient.post("/api/v1/bbps/cc/admin/config", {
        is_enabled: serviceEnabled,
        active_vendor_code: activeVendorCode || null,
        mdr_percent: parseFloat(mdrPercent || "0"),
        fixed_charge: parseFloat(fixedCharge || "0"),
        gst_percent: parseFloat(gstPercent || "0"),
        calc_method: calcMethod,
      });
      setFeedback({ type: "success", text: res.data?.msg || "Configuration saved." });
      await loadConfigAndVendors();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to save configuration." });
    } finally {
      setSavingConfig(false);
    }
  };

  const handleSaveVendor = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setSavingVendor(true);
      const res = await apiClient.post("/api/v1/bbps/cc/admin/vendors", {
        vendor_code: vCode,
        vendor_name: vName,
        base_url: vBaseUrl,
        authorised_key: vAuthKey.trim() || undefined,
        token_key: vTokenKey.trim() || undefined,
        priority: parseInt(vPriority || "1", 10),
        is_active: vActive,
      });
      setFeedback({ type: "success", text: res.data?.msg || "Vendor saved." });
      setVAuthKey("");
      setVTokenKey("");
      await loadConfigAndVendors();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to save vendor." });
    } finally {
      setSavingVendor(false);
    }
  };

  const handleToggleVendor = async (code: string, active: boolean) => {
    try {
      await apiClient.post(`/api/v1/bbps/cc/admin/vendors/${code}/toggle`, { is_active: active });
      await loadConfigAndVendors();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to toggle vendor." });
    }
  };

  const handleExportCsv = () => {
    if (reports.length === 0) return;
    const headers = [
      "Order ID", "Retailer", "Service", "Biller", "Masked Card", "Bill Number",
      "Bill Amount", "Service Charge", "GST", "Total Debit", "BBPS Ref",
      "Payment Status", "Wallet Debit Status", "Reversal Status", "Date",
    ];
    const rows = reports.map((r) => [
      r.order_id, r.retailer_name || r.retailer_code, r.service_name, r.biller_name,
      r.masked_card_number, r.bill_number, r.bill_amount, r.service_charge, r.gst_amount,
      r.total_debit, r.bbps_operator_id || r.bbps_txn_id || "", r.bbps_status,
      r.wallet_debit_status, r.reversal_status, r.created_at || "",
    ]);
    const csv = [headers, ...rows].map((row) => row.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "near4you_bbps_cc_report.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!isNear4You) {
    return (
      <Box sx={{ p: 3, maxWidth: 820, mx: "auto" }}>
        <Alert severity="error" variant="filled">
          Access Restricted: Near4You Credit Card BBPS Management is accessible exclusively to Near4You Admins.
        </Alert>
      </Box>
    );
  }

  return (
    <Box sx={{ p: { xs: 2, md: 3 }, maxWidth: 1400, mx: "auto" }}>
      <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 3 }}>
        <Box>
          <Stack direction="row" spacing={1.2} alignItems="center">
            <CreditCardRoundedIcon color="primary" fontSize="large" />
            <Typography variant="h5" fontWeight={700}>
              Near4You Credit Card BBPS Management
            </Typography>
            <Chip label="Near4You Only" size="small" color="primary" />
          </Stack>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            Manage dynamic BBPS vendors (EarthlyPath), Credit Card service &amp; MDR configuration, and BBPS reports.
          </Typography>
        </Box>
        <Button variant="outlined" startIcon={<RefreshRoundedIcon />} onClick={() => { loadReports(); loadConfigAndVendors(); }}>
          Refresh
        </Button>
      </Stack>

      {feedback && (
        <Alert severity={feedback.type} sx={{ mb: 2.5 }} onClose={() => setFeedback(null)}>
          {feedback.text}
        </Alert>
      )}

      <Paper variant="outlined" sx={{ borderRadius: 2.5 }}>
        <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ px: 2, borderBottom: "1px solid #e2e8f0" }}>
          <Tab label="BBPS Transactions Report" />
          <Tab label="Service & MDR Configuration" />
          <Tab label="BBPS Vendors (Dynamic Routing)" />
        </Tabs>

        {/* Tab 0: BBPS Report */}
        {tab === 0 && (
          <Box sx={{ p: 3 }}>
            <Grid container spacing={1.5} sx={{ mb: 3 }}>
              <Grid size={{ xs: 12, sm: 2.5 }}>
                <TextField fullWidth size="small" label="Order ID / BBPS Ref / Retailer" value={search} onChange={(e) => setSearch(e.target.value)} />
              </Grid>
              <Grid size={{ xs: 12, sm: 2 }}>
                <TextField fullWidth size="small" label="Biller / Bank" value={billerFilter} onChange={(e) => setBillerFilter(e.target.value)} />
              </Grid>
              <Grid size={{ xs: 12, sm: 2 }}>
                <TextField select fullWidth size="small" label="Vendor" value={vendorFilter} onChange={(e) => setVendorFilter(e.target.value)}>
                  <MenuItem value="">All Vendors</MenuItem>
                  {vendors.map((v) => (
                    <MenuItem key={v.vendor_code} value={String(v.vendor_ref_id)}>{v.vendor_name}</MenuItem>
                  ))}
                </TextField>
              </Grid>
              <Grid size={{ xs: 12, sm: 1.5 }}>
                <TextField select fullWidth size="small" label="Status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                  <MenuItem value="ALL">All</MenuItem>
                  <MenuItem value="SUCCESS">Success</MenuItem>
                  <MenuItem value="PENDING">Pending</MenuItem>
                  <MenuItem value="FAILED">Failed</MenuItem>
                  <MenuItem value="REVERSED">Reversed</MenuItem>
                </TextField>
              </Grid>
              <Grid size={{ xs: 6, sm: 1.25 }}>
                <TextField fullWidth size="small" type="date" label="From" InputLabelProps={{ shrink: true }} value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
              </Grid>
              <Grid size={{ xs: 6, sm: 1.25 }}>
                <TextField fullWidth size="small" type="date" label="To" InputLabelProps={{ shrink: true }} value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
              </Grid>
              <Grid size={{ xs: 12, sm: 1.5 }}>
                <Stack direction="row" spacing={1}>
                  <Button variant="contained" onClick={loadReports} sx={{ height: 40 }}>Filter</Button>
                  <Button variant="outlined" onClick={handleExportCsv} sx={{ height: 40 }}><DownloadRoundedIcon fontSize="small" /></Button>
                </Stack>
              </Grid>
            </Grid>

            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Order ID</TableCell>
                    <TableCell>Vendor</TableCell>
                    <TableCell>Service</TableCell>
                    <TableCell>Retailer</TableCell>
                    <TableCell>Biller</TableCell>
                    <TableCell>Masked Card</TableCell>
                    <TableCell align="right">Bill</TableCell>
                    <TableCell align="right">Charge+GST</TableCell>
                    <TableCell align="right">Total Debit</TableCell>
                    <TableCell>BBPS Ref</TableCell>
                    <TableCell>Status</TableCell>
                    <TableCell>Reversal</TableCell>
                    <TableCell align="right">Receipt</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {loadingReports ? (
                    <TableRow><TableCell colSpan={11} align="center"><CircularProgress size={24} /></TableCell></TableRow>
                  ) : reports.length === 0 ? (
                    <TableRow><TableCell colSpan={11} align="center">No BBPS CC transactions found.</TableCell></TableRow>
                  ) : (
                    reports.map((r) => (
                      <TableRow key={r.order_id} hover>
                        <TableCell sx={{ fontFamily: "monospace", fontWeight: 600 }}>{r.order_id}</TableCell>
                        <TableCell>{r.vendor_code}</TableCell>
                        <TableCell>{r.service_name}</TableCell>
                        <TableCell>{r.retailer_name || r.retailer_code}</TableCell>
                        <TableCell>{r.biller_name}</TableCell>
                        <TableCell>{r.masked_card_number}</TableCell>
                        <TableCell align="right">{formatCurrency(r.bill_amount)}</TableCell>
                        <TableCell align="right">{formatCurrency(r.service_charge + r.gst_amount)}</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>{formatCurrency(r.total_debit)}</TableCell>
                        <TableCell sx={{ fontFamily: "monospace" }}>{r.bbps_operator_id || r.bbps_txn_id || "-"}</TableCell>
                        <TableCell>
                          <Chip size="small" label={r.bbps_status} color={r.bbps_status === "SUCCESS" ? "success" : r.bbps_status === "PENDING" ? "warning" : "error"} />
                        </TableCell>
                        <TableCell>{r.reversal_status}</TableCell>
                        <TableCell align="right">
                          <Button size="small" startIcon={<ReceiptLongRoundedIcon />} onClick={() => setSelectedReceipt(r)}>
                            View
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}

        {/* Tab 1: Service & MDR Configuration */}
        {tab === 1 && (
          <Box sx={{ p: 3, maxWidth: 640 }}>
            <Card variant="outlined">
              <CardContent>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                  Near4You Credit Card Bill Payment Configuration
                </Typography>
                <Box component="form" onSubmit={handleSaveConfig}>
                  <Stack spacing={2.2} sx={{ mt: 2 }}>
                    <FormControlLabel
                      control={<Switch checked={serviceEnabled} onChange={(e) => setServiceEnabled(e.target.checked)} />}
                      label="Enable Credit Card Bill Payment Service"
                    />
                    <TextField
                      select
                      fullWidth
                      label="Active BBPS Vendor"
                      value={activeVendorCode}
                      onChange={(e) => setActiveVendorCode(e.target.value)}
                    >
                      <MenuItem value="">Auto-select highest priority active vendor</MenuItem>
                      {vendors.map((v) => (
                        <MenuItem key={v.vendor_code} value={v.vendor_code}>
                          {v.vendor_name} ({v.vendor_code}) {v.is_active ? "" : "[Disabled]"}
                        </MenuItem>
                      ))}
                    </TextField>
                    <TextField
                      select
                      fullWidth
                      label="Charge Calculation Method"
                      value={calcMethod}
                      onChange={(e) => setCalcMethod(e.target.value)}
                    >
                      <MenuItem value="PERCENT_PLUS_FIXED">MDR % + Fixed Charge</MenuItem>
                      <MenuItem value="PERCENT_ONLY">MDR % Only</MenuItem>
                      <MenuItem value="FIXED_ONLY">Fixed Charge Only</MenuItem>
                    </TextField>
                    <TextField fullWidth type="number" label="MDR / Service Charge (%)" value={mdrPercent} onChange={(e) => setMdrPercent(e.target.value)} inputProps={{ min: 0, step: "0.01" }} />
                    <TextField fullWidth type="number" label="Fixed Charge (INR)" value={fixedCharge} onChange={(e) => setFixedCharge(e.target.value)} inputProps={{ min: 0, step: "0.01" }} />
                    <TextField fullWidth type="number" label="GST on Charges (%)" value={gstPercent} onChange={(e) => setGstPercent(e.target.value)} inputProps={{ min: 0, step: "0.01" }} />
                    <Button type="submit" variant="contained" disabled={savingConfig} startIcon={<SaveRoundedIcon />}>
                      {savingConfig ? "Saving..." : "Save Configuration"}
                    </Button>
                  </Stack>
                </Box>
              </CardContent>
            </Card>
          </Box>
        )}

        {/* Tab 2: Dynamic BBPS Vendors */}
        {tab === 2 && (
          <Box sx={{ p: 3 }}>
            {vendorBalance && (
              <Alert severity="info" sx={{ mb: 2.5 }}>
                Active Vendor Balance ({vendorBalance.vendor_name}): <strong>{formatCurrency(vendorBalance.balance)}</strong>
              </Alert>
            )}
            <Grid container spacing={3}>
              <Grid size={{ xs: 12, md: 7 }}>
                <TableContainer component={Paper} variant="outlined">
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Vendor Code</TableCell>
                        <TableCell>Name</TableCell>
                        <TableCell>Base URL</TableCell>
                        <TableCell>Priority</TableCell>
                        <TableCell>Status</TableCell>
                        <TableCell align="right">Toggle</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {vendors.map((v) => (
                        <TableRow key={v.vendor_code}>
                          <TableCell sx={{ fontWeight: 700 }}>{v.vendor_code}</TableCell>
                          <TableCell>{v.vendor_name}</TableCell>
                          <TableCell sx={{ fontSize: 12 }}>{v.base_url}</TableCell>
                          <TableCell>{v.priority}</TableCell>
                          <TableCell><Chip size="small" label={v.is_active ? "ACTIVE" : "DISABLED"} color={v.is_active ? "success" : "default"} /></TableCell>
                          <TableCell align="right">
                            <Switch checked={v.is_active} onChange={(e) => handleToggleVendor(v.vendor_code, e.target.checked)} />
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Grid>

              <Grid size={{ xs: 12, md: 5 }}>
                <Card variant="outlined">
                  <CardContent>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                      Add / Update BBPS Vendor
                    </Typography>
                    <Box component="form" onSubmit={handleSaveVendor}>
                      <Stack spacing={1.8} sx={{ mt: 1.5 }}>
                        <TextField fullWidth size="small" required label="Vendor Code" value={vCode} onChange={(e) => setVCode(e.target.value)} />
                        <TextField fullWidth size="small" required label="Vendor Name" value={vName} onChange={(e) => setVName(e.target.value)} />
                        <TextField fullWidth size="small" required label="API Base URL" value={vBaseUrl} onChange={(e) => setVBaseUrl(e.target.value)} />
                        <TextField fullWidth size="small" label="AuthorisedKey (leave blank to keep existing)" value={vAuthKey} onChange={(e) => setVAuthKey(e.target.value)} />
                        <TextField fullWidth size="small" label="tokenKey (leave blank to keep existing)" value={vTokenKey} onChange={(e) => setVTokenKey(e.target.value)} />
                        <TextField fullWidth size="small" type="number" label="Priority (1 = highest)" value={vPriority} onChange={(e) => setVPriority(e.target.value)} />
                        <FormControlLabel control={<Switch checked={vActive} onChange={(e) => setVActive(e.target.checked)} />} label="Vendor Active" />
                        <Button type="submit" variant="contained" disabled={savingVendor} startIcon={<SaveRoundedIcon />}>
                          {savingVendor ? "Saving..." : "Save Vendor"}
                        </Button>
                      </Stack>
                    </Box>
                  </CardContent>
                </Card>
              </Grid>
            </Grid>
          </Box>
        )}
      </Paper>

      <Dialog open={Boolean(selectedReceipt)} onClose={() => setSelectedReceipt(null)} maxWidth="sm" fullWidth>
        <DialogTitle>BBPS Transaction Details — {selectedReceipt?.order_id}</DialogTitle>
        <DialogContent dividers>
          {selectedReceipt && (
            <Stack spacing={1}>
              <Stack direction="row" justifyContent="space-between"><Typography>Retailer</Typography><Typography fontWeight={600}>{selectedReceipt.retailer_name || selectedReceipt.retailer_code}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Biller</Typography><Typography fontWeight={600}>{selectedReceipt.biller_name}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Masked Card</Typography><Typography>{selectedReceipt.masked_card_number}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Bill Amount</Typography><Typography>{formatCurrency(selectedReceipt.bill_amount)}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Service Charge + GST</Typography><Typography>{formatCurrency(selectedReceipt.service_charge + selectedReceipt.gst_amount)}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography fontWeight={700}>Total Debit</Typography><Typography fontWeight={700}>{formatCurrency(selectedReceipt.total_debit)}</Typography></Stack>
              <Divider />
              <Stack direction="row" justifyContent="space-between"><Typography>Wallet Debit</Typography><Typography>{selectedReceipt.wallet_debit_status} ({selectedReceipt.wallet_debit_txn_id || "-"})</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>BBPS Status</Typography><Typography fontWeight={700}>{selectedReceipt.bbps_status}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Reversal</Typography><Typography>{selectedReceipt.reversal_status} ({selectedReceipt.reversal_txn_id || "-"})</Typography></Stack>
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setSelectedReceipt(null)}>Close</Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
