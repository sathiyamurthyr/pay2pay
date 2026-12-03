"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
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
  IconButton,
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
import AddRoundedIcon from "@mui/icons-material/AddRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import EditRoundedIcon from "@mui/icons-material/EditRounded";
import HistoryRoundedIcon from "@mui/icons-material/HistoryRounded";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import CalculateRoundedIcon from "@mui/icons-material/CalculateRounded";
import apiClient from "@/lib/api";
import { AlertBanner, type AlertBannerSeverity } from "@/components/common/AlertBanner";

export type CommercialTab = "config" | "vendor" | "n4y" | "gst" | "audit" | "profitability";

const fmtINR = (val?: number | null) =>
  `₹ ${Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;

const TAB_ROUTES: { key: CommercialTab; label: string; href: string }[] = [
  { key: "config", label: "Commercial Configuration", href: "/admin/commercial" },
  { key: "vendor", label: "Vendor Commercial Charges", href: "/admin/commercial/vendor-charges" },
  { key: "n4y", label: "Near4You Commercial Charges", href: "/admin/commercial/n4y-charges" },
  { key: "gst", label: "GST Configuration", href: "/admin/commercial/gst" },
  { key: "audit", label: "Commercial Audit", href: "/admin/commercial/audit" },
  { key: "profitability", label: "Profitability Report", href: "/admin/commercial/profitability" },
];

export function CommercialManagementWorkspace({ activeTab }: { activeTab: CommercialTab }) {
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState<{ type: AlertBannerSeverity; title?: string; text: string } | null>(null);

  const [companies, setCompanies] = useState<any[]>([]);
  const [vendors, setVendors] = useState<any[]>([]);
  const [services, setServices] = useState<any[]>([]);

  const [vendorCharges, setVendorCharges] = useState<any[]>([]);
  const [n4yCharges, setN4yCharges] = useState<any[]>([]);
  const [historyItems, setHistoryItems] = useState<any[]>([]);
  const [auditItems, setAuditItems] = useState<any[]>([]);
  const [profitability, setProfitability] = useState<any | null>(null);

  // Filters
  const [filterCmp, setFilterCmp] = useState<string>("");
  const [filterVendor, setFilterVendor] = useState<string>("");
  const [filterService, setFilterService] = useState<string>("");
  const [filterStatus, setFilterStatus] = useState<string>("ALL");
  const [filterTxnRef, setFilterTxnRef] = useState<string>("");
  const [dateFrom, setDateFrom] = useState<string>("");
  const [dateTo, setDateTo] = useState<string>("");

  // Simulator
  const [simCmp, setSimCmp] = useState<string>("");
  const [simVendor, setSimVendor] = useState<string>("");
  const [simService, setSimService] = useState<string>("");
  const [simAmount, setSimAmount] = useState<string>("10000");
  const [simResult, setSimResult] = useState<any | null>(null);

  // Add/Edit Dialog
  const [dialogOpen, setDialogOpen] = useState(false);
  const [dialogScope, setDialogScope] = useState<"VENDOR" | "N4Y">("N4Y");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formState, setFormState] = useState({
    cmp_ref_id: "",
    vendor_ref_id: "",
    service_ref_id: "",
    charge_type: "FIXED",
    charge_value: "5",
    min_charge: "",
    max_charge: "",
    gst_applicable: true,
    gst_rate: "18",
    tax_calc_basis: "ON_N4Y_CHARGE",
    effective_from: "",
    effective_to: "",
    is_enabled: true,
    notes: "",
  });

  const companyNameMap = useMemo(
    () => Object.fromEntries(companies.map((c) => [c.cmp_ref_id, c.company_name])),
    [companies]
  );
  const vendorNameMap = useMemo(
    () => Object.fromEntries(vendors.map((v) => [v.vendor_ref_id, `${v.vendor_name} (${v.vendor_code})`])),
    [vendors]
  );
  const serviceNameMap = useMemo(
    () => Object.fromEntries(services.map((s) => [s.service_ref_id, s.service_name])),
    [services]
  );

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const [metaRes, vRes, nRes, hRes] = await Promise.all([
        apiClient.get("/api/v1/admin/commercial/metadata"),
        apiClient.get("/api/v1/admin/commercial/vendor-charges", {
          params: {
            cmp_ref_id: filterCmp || undefined,
            vendor_ref_id: filterVendor || undefined,
            service_ref_id: filterService || undefined,
          },
        }),
        apiClient.get("/api/v1/admin/commercial/n4y-charges", {
          params: {
            cmp_ref_id: filterCmp || undefined,
            vendor_ref_id: filterVendor || undefined,
            service_ref_id: filterService || undefined,
          },
        }),
        apiClient.get("/api/v1/admin/commercial/history", { params: { limit: 50 } }),
      ]);
      const cmps = metaRes.data?.companies || [];
      const vends = metaRes.data?.vendors || [];
      const svcs = metaRes.data?.services || [];
      setCompanies(cmps);
      setVendors(vends);
      setServices(svcs);
      setVendorCharges(vRes.data?.items || []);
      setN4yCharges(nRes.data?.items || []);
      setHistoryItems(hRes.data?.items || []);

      if (!simCmp && cmps.length) setSimCmp(String(cmps[0].cmp_ref_id));
      if (!simVendor && vends.length) setSimVendor(String(vends[0].vendor_ref_id));
      if (!simService && svcs.length) setSimService(String(svcs[0].service_ref_id));

      if (activeTab === "audit") {
        const aRes = await apiClient.get("/api/v1/admin/commercial/audit", {
          params: {
            cmp_ref_id: filterCmp || undefined,
            vendor_ref_id: filterVendor || undefined,
            service_ref_id: filterService || undefined,
            txn_reference: filterTxnRef || undefined,
            txn_status: filterStatus !== "ALL" ? filterStatus : undefined,
            date_from: dateFrom || undefined,
            date_to: dateTo || undefined,
          },
        });
        setAuditItems(aRes.data?.items || []);
      }

      if (activeTab === "profitability") {
        const pRes = await apiClient.get("/api/v1/admin/commercial/profitability", {
          params: {
            cmp_ref_id: filterCmp || undefined,
            date_from: dateFrom || undefined,
            date_to: dateTo || undefined,
          },
        });
        setProfitability(pRes.data || null);
      }
    } catch (err: any) {
      setFeedback({
        type: "error",
        title: "Failed to Load Commercial Data",
        text: err?.response?.data?.detail || "Unable to fetch commercial charges configuration.",
      });
    } finally {
      setLoading(false);
    }
  }, [activeTab, filterCmp, filterVendor, filterService, filterStatus, filterTxnRef, dateFrom, dateTo, simCmp, simVendor, simService]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const openCreateDialog = (scope: "VENDOR" | "N4Y") => {
    setDialogScope(scope);
    setEditingId(null);
    setFormState({
      cmp_ref_id: filterCmp || (companies[0]?.cmp_ref_id ? String(companies[0].cmp_ref_id) : ""),
      vendor_ref_id: filterVendor || (vendors[0]?.vendor_ref_id ? String(vendors[0].vendor_ref_id) : ""),
      service_ref_id: filterService || (services[0]?.service_ref_id ? String(services[0].service_ref_id) : ""),
      charge_type: "FIXED",
      charge_value: scope === "N4Y" ? "5" : "2",
      min_charge: "",
      max_charge: "",
      gst_applicable: scope === "N4Y",
      gst_rate: scope === "N4Y" ? "18" : "0",
      tax_calc_basis: "ON_N4Y_CHARGE",
      effective_from: "",
      effective_to: "",
      is_enabled: true,
      notes: "",
    });
    setDialogOpen(true);
  };

  const openEditDialog = (scope: "VENDOR" | "N4Y", row: any) => {
    setDialogScope(scope);
    setEditingId(row.ref_id);
    setFormState({
      cmp_ref_id: String(row.cmp_ref_id),
      vendor_ref_id: String(row.vendor_ref_id),
      service_ref_id: String(row.service_ref_id),
      charge_type: row.charge_type || "FIXED",
      charge_value: String(row.charge_value ?? 0),
      min_charge: row.min_charge != null ? String(row.min_charge) : "",
      max_charge: row.max_charge != null ? String(row.max_charge) : "",
      gst_applicable: Boolean(row.gst_applicable),
      gst_rate: String(row.gst_rate ?? 0),
      tax_calc_basis: row.tax_calc_basis || "ON_N4Y_CHARGE",
      effective_from: row.effective_from ? row.effective_from.slice(0, 16) : "",
      effective_to: row.effective_to ? row.effective_to.slice(0, 16) : "",
      is_enabled: Boolean(row.is_enabled),
      notes: row.notes || "",
    });
    setDialogOpen(true);
  };

  const handleSaveConfig = async () => {
    try {
      setFeedback(null);
      const endpoint =
        dialogScope === "VENDOR" ? "/api/v1/admin/commercial/vendor-charges" : "/api/v1/admin/commercial/n4y-charges";
      const payload = {
        cmp_ref_id: Number(formState.cmp_ref_id),
        vendor_ref_id: Number(formState.vendor_ref_id),
        service_ref_id: Number(formState.service_ref_id),
        charge_type: formState.charge_type,
        charge_value: Number(formState.charge_value || 0),
        min_charge: formState.min_charge ? Number(formState.min_charge) : null,
        max_charge: formState.max_charge ? Number(formState.max_charge) : null,
        gst_applicable: formState.gst_applicable,
        gst_rate: Number(formState.gst_rate || 0),
        tax_calc_basis: formState.tax_calc_basis,
        effective_from: formState.effective_from ? new Date(formState.effective_from).toISOString() : null,
        effective_to: formState.effective_to ? new Date(formState.effective_to).toISOString() : null,
        is_enabled: formState.is_enabled,
        notes: formState.notes || null,
      };
      if (editingId) {
        await apiClient.put(`${endpoint}/${editingId}`, payload);
      } else {
        await apiClient.post(endpoint, payload);
      }
      setDialogOpen(false);
      setFeedback({
        type: "success",
        title: "Configuration Saved",
        text: `${dialogScope === "VENDOR" ? "Vendor Commercial Charge" : "Near4You Commercial Charge"} saved successfully.`,
      });
      await loadData();
    } catch (err: any) {
      setFeedback({
        type: "error",
        title: "Save Failed",
        text: err?.response?.data?.detail || "Unable to save commercial configuration.",
      });
    }
  };

  const handleToggle = async (scope: "VENDOR" | "N4Y", row: any) => {
    try {
      const endpoint =
        scope === "VENDOR"
          ? `/api/v1/admin/commercial/vendor-charges/${row.ref_id}/toggle`
          : `/api/v1/admin/commercial/n4y-charges/${row.ref_id}/toggle`;
      await apiClient.patch(endpoint, { is_enabled: !row.is_enabled });
      await loadData();
    } catch (err: any) {
      setFeedback({
        type: "error",
        title: "Toggle Failed",
        text: err?.response?.data?.detail || "Unable to update configuration status.",
      });
    }
  };

  const handleSimulate = async () => {
    try {
      setFeedback(null);
      const res = await apiClient.post("/api/v1/admin/commercial/simulate", {
        cmp_ref_id: Number(simCmp),
        vendor_ref_id: Number(simVendor),
        service_ref_id: Number(simService),
        txn_amount: Number(simAmount || 10000),
      });
      setSimResult(res.data?.calculation || null);
    } catch (err: any) {
      setFeedback({
        type: "error",
        title: "Simulation Failed",
        text: err?.response?.data?.detail || "Unable to simulate commercial calculation.",
      });
    }
  };

  const handleExportAudit = () => {
    const params = new URLSearchParams();
    if (filterCmp) params.set("cmp_ref_id", filterCmp);
    if (filterVendor) params.set("vendor_ref_id", filterVendor);
    if (filterService) params.set("service_ref_id", filterService);
    if (filterStatus !== "ALL") params.set("txn_status", filterStatus);
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);
    window.open(`/api/v1/admin/commercial/audit/export?${params.toString()}`, "_blank");
  };

  const renderChargesTable = (scope: "VENDOR" | "N4Y", rows: any[]) => (
    <TableContainer>
      <Table size="small">
        <TableHead>
          <TableRow sx={{ bgcolor: "#F8FAFC" }}>
            <TableCell sx={{ fontWeight: 700 }}>Company</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Vendor</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Service</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Type</TableCell>
            <TableCell align="right" sx={{ fontWeight: 700 }}>Value</TableCell>
            <TableCell align="right" sx={{ fontWeight: 700 }}>Min / Max</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>GST</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
            <TableCell align="right" sx={{ fontWeight: 700 }}>Actions</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {rows.length === 0 ? (
            <TableRow>
              <TableCell colSpan={9} align="center" sx={{ py: 4, color: "text.secondary" }}>
                No configurations found for the selected filters.
              </TableCell>
            </TableRow>
          ) : (
            rows.map((r) => (
              <TableRow key={`${scope}-${r.ref_id}`} hover>
                <TableCell>{companyNameMap[r.cmp_ref_id] || `Company #${r.cmp_ref_id}`}</TableCell>
                <TableCell>{vendorNameMap[r.vendor_ref_id] || `Vendor #${r.vendor_ref_id}`}</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>{serviceNameMap[r.service_ref_id] || `Service #${r.service_ref_id}`}</TableCell>
                <TableCell>
                  <Chip size="small" label={r.charge_type} variant="outlined" />
                </TableCell>
                <TableCell align="right" sx={{ fontWeight: 700 }}>
                  {r.charge_type === "PERCENTAGE" ? `${r.charge_value}%` : fmtINR(r.charge_value)}
                </TableCell>
                <TableCell align="right" sx={{ fontSize: "0.78rem", color: "text.secondary" }}>
                  {r.min_charge != null ? fmtINR(r.min_charge) : "-"} / {r.max_charge != null ? fmtINR(r.max_charge) : "-"}
                </TableCell>
                <TableCell>
                  {r.gst_applicable ? (
                    <Chip size="small" color="info" label={`Plus ${r.gst_rate}% GST`} />
                  ) : (
                    <Chip size="small" label="No GST" variant="outlined" />
                  )}
                </TableCell>
                <TableCell>
                  <Switch
                    size="small"
                    checked={Boolean(r.is_enabled)}
                    onChange={() => handleToggle(scope, r)}
                    color="success"
                  />
                </TableCell>
                <TableCell align="right">
                  <IconButton size="small" onClick={() => openEditDialog(scope, r)} aria-label="Edit configuration">
                    <EditRoundedIcon fontSize="small" />
                  </IconButton>
                </TableCell>
              </TableRow>
            ))
          )}
        </TableBody>
      </Table>
    </TableContainer>
  );

  return (
    <Box sx={{ maxWidth: 1360, mx: "auto", p: { xs: 1.5, md: 2.5 } }}>
      {/* Header */}
      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1.5} sx={{ mb: 2 }}>
        <Box>
          <Typography variant="h5" fontWeight={800} sx={{ color: "#0F172A" }}>
            MDR &amp; Commercial Charges Management
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Strictly separates internal Vendor Commercial Cost from retailer-facing Near4You Commercial Charges &amp; GST.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1}>
          <Button variant="outlined" size="small" startIcon={<RefreshRoundedIcon />} onClick={loadData}>
            Refresh
          </Button>
          {(activeTab === "config" || activeTab === "vendor") && (
            <Button variant="outlined" size="small" startIcon={<AddRoundedIcon />} onClick={() => openCreateDialog("VENDOR")}>
              Add Vendor Charge
            </Button>
          )}
          {(activeTab === "config" || activeTab === "n4y" || activeTab === "gst") && (
            <Button
              variant="contained"
              size="small"
              startIcon={<AddRoundedIcon />}
              onClick={() => openCreateDialog("N4Y")}
              sx={{ bgcolor: "#A20A3A", "&:hover": { bgcolor: "#880831" } }}
            >
              Add Near4You Charge
            </Button>
          )}
        </Stack>
      </Stack>

      {/* Navigation Tabs */}
      <Paper variant="outlined" sx={{ mb: 2, borderRadius: 2 }}>
        <Tabs value={activeTab} variant="scrollable" scrollButtons="auto" sx={{ px: 1 }}>
          {TAB_ROUTES.map((t) => (
            <Tab key={t.key} value={t.key} label={t.label} component={Link} href={t.href} sx={{ textTransform: "none", fontWeight: 700 }} />
          ))}
        </Tabs>
      </Paper>

      {feedback && (
        <Box sx={{ mb: 2 }}>
          <AlertBanner severity={feedback.type} title={feedback.title} message={feedback.text} onClose={() => setFeedback(null)} />
        </Box>
      )}

      {/* Business Rule Banner */}
      <Box sx={{ mb: 2 }}>
        <AlertBanner
          severity="info"
          title="Retailer Wallet Debit Rule"
          message="Retailer Wallet Debit = Transaction Amount + Near4You Commercial Charge + Near4You GST. Vendor Commercial Charges are internal cost records only and are NEVER debited from retailers."
        />
      </Box>

      {/* Filters */}
      <Paper variant="outlined" sx={{ p: 2, mb: 2, borderRadius: 2 }}>
        <Grid container spacing={1.5} alignItems="center">
          <Grid size={{ xs: 12, sm: 3 }}>
            <TextField select fullWidth size="small" label="Company" value={filterCmp} onChange={(e) => setFilterCmp(e.target.value)}>
              <MenuItem value="">All Companies</MenuItem>
              {companies.map((c) => (
                <MenuItem key={c.cmp_ref_id} value={String(c.cmp_ref_id)}>{c.company_name}</MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 3 }}>
            <TextField select fullWidth size="small" label="Vendor" value={filterVendor} onChange={(e) => setFilterVendor(e.target.value)}>
              <MenuItem value="">All Vendors</MenuItem>
              {vendors.map((v) => (
                <MenuItem key={v.vendor_ref_id} value={String(v.vendor_ref_id)}>{v.vendor_name} ({v.vendor_code})</MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 3 }}>
            <TextField select fullWidth size="small" label="Service" value={filterService} onChange={(e) => setFilterService(e.target.value)}>
              <MenuItem value="">All Services</MenuItem>
              {services.map((s) => (
                <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>{s.service_name}</MenuItem>
              ))}
            </TextField>
          </Grid>
          {activeTab === "audit" && (
            <>
              <Grid size={{ xs: 6, sm: 1.5 }}>
                <TextField size="small" fullWidth label="Order / Txn Ref" value={filterTxnRef} onChange={(e) => setFilterTxnRef(e.target.value)} />
              </Grid>
              <Grid size={{ xs: 6, sm: 1.5 }}>
                <TextField select size="small" fullWidth label="Status" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
                  <MenuItem value="ALL">All</MenuItem>
                  <MenuItem value="SUCCESS">SUCCESS</MenuItem>
                  <MenuItem value="PENDING">PENDING</MenuItem>
                  <MenuItem value="FAILED">FAILED</MenuItem>
                  <MenuItem value="REVERSED">REVERSED</MenuItem>
                </TextField>
              </Grid>
            </>
          )}
        </Grid>
      </Paper>

      {loading ? (
        <Box sx={{ py: 6, textAlign: "center" }}><CircularProgress /></Box>
      ) : (
        <Stack spacing={2.5}>
          {/* Simulator (on Commercial Configuration) */}
          {activeTab === "config" && (
            <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
              <CardContent>
                <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
                  <CalculateRoundedIcon sx={{ color: "#A20A3A" }} />
                  <Typography variant="subtitle1" fontWeight={700}>Dynamic Commercial Calculation Simulator</Typography>
                </Stack>
                <Grid container spacing={1.5} alignItems="center">
                  <Grid size={{ xs: 12, sm: 3 }}>
                    <TextField select fullWidth size="small" label="Company" value={simCmp} onChange={(e) => setSimCmp(e.target.value)}>
                      {companies.map((c) => <MenuItem key={c.cmp_ref_id} value={String(c.cmp_ref_id)}>{c.company_name}</MenuItem>)}
                    </TextField>
                  </Grid>
                  <Grid size={{ xs: 12, sm: 3 }}>
                    <TextField select fullWidth size="small" label="Vendor" value={simVendor} onChange={(e) => setSimVendor(e.target.value)}>
                      {vendors.map((v) => <MenuItem key={v.vendor_ref_id} value={String(v.vendor_ref_id)}>{v.vendor_name}</MenuItem>)}
                    </TextField>
                  </Grid>
                  <Grid size={{ xs: 12, sm: 3 }}>
                    <TextField select fullWidth size="small" label="Service" value={simService} onChange={(e) => setSimService(e.target.value)}>
                      {services.map((s) => <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>{s.service_name}</MenuItem>)}
                    </TextField>
                  </Grid>
                  <Grid size={{ xs: 8, sm: 2 }}>
                    <TextField fullWidth size="small" type="number" label="Txn Amount (₹)" value={simAmount} onChange={(e) => setSimAmount(e.target.value)} />
                  </Grid>
                  <Grid size={{ xs: 4, sm: 1 }}>
                    <Button fullWidth variant="contained" onClick={handleSimulate} sx={{ bgcolor: "#A20A3A", textTransform: "none", fontWeight: 700 }}>
                      Calc
                    </Button>
                  </Grid>
                </Grid>
                {simResult && (
                  <Grid container spacing={1.5} sx={{ mt: 1.5 }}>
                    {[
                      { label: "Transaction Amount", val: fmtINR(simResult.txn_amount) },
                      { label: "Vendor Cost (Internal)", val: fmtINR(simResult.vendor_commercial_charge), color: "#B45309" },
                      { label: "Near4You Charge", val: fmtINR(simResult.n4y_commercial_charge), color: "#A20A3A" },
                      { label: "Near4You GST", val: fmtINR(simResult.n4y_gst_amount) },
                      { label: "Retailer Wallet Debit", val: fmtINR(simResult.retailer_debit_amount), color: "#15803D", bold: true },
                      { label: "Gross Commercial Margin", val: fmtINR(simResult.gross_commercial_margin), color: "#0369A1", bold: true },
                    ].map((box) => (
                      <Grid key={box.label} size={{ xs: 6, sm: 2 }}>
                        <Paper variant="outlined" sx={{ p: 1.25, borderRadius: 2, bgcolor: "#FAFAFA" }}>
                          <Typography variant="caption" color="text.secondary">{box.label}</Typography>
                          <Typography variant="subtitle2" fontWeight={box.bold ? 800 : 700} sx={{ color: box.color || "#0F172A" }}>
                            {box.val}
                          </Typography>
                        </Paper>
                      </Grid>
                    ))}
                  </Grid>
                )}
              </CardContent>
            </Card>
          )}

          {/* Vendor Commercial Charges */}
          {(activeTab === "config" || activeTab === "vendor") && (
            <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
              <CardContent>
                <Typography variant="subtitle1" fontWeight={800} sx={{ mb: 1 }}>
                  Vendor Commercial Charges (Internal Cost &amp; Profitability Only)
                </Typography>
                {renderChargesTable("VENDOR", vendorCharges)}
              </CardContent>
            </Card>
          )}

          {/* Near4You Commercial Charges / GST Configuration */}
          {(activeTab === "config" || activeTab === "n4y" || activeTab === "gst") && (
            <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
              <CardContent>
                <Typography variant="subtitle1" fontWeight={800} sx={{ mb: 1 }}>
                  {activeTab === "gst"
                    ? "GST Configuration (Applied Only on Near4You Commercial Charges)"
                    : "Near4You Commercial Charges (Retailer-Facing Debit + GST)"}
                </Typography>
                {renderChargesTable("N4Y", n4yCharges)}
              </CardContent>
            </Card>
          )}

          {/* Configuration History */}
          {(activeTab === "config" || activeTab === "vendor" || activeTab === "n4y") && (
            <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
              <CardContent>
                <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
                  <HistoryRoundedIcon fontSize="small" />
                  <Typography variant="subtitle1" fontWeight={700}>Configuration Change History</Typography>
                </Stack>
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow sx={{ bgcolor: "#F8FAFC" }}>
                        <TableCell>Scope</TableCell>
                        <TableCell>Action</TableCell>
                        <TableCell>Service</TableCell>
                        <TableCell>Actor</TableCell>
                        <TableCell>Timestamp</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {historyItems.slice(0, 15).map((h) => (
                        <TableRow key={h.ref_id}>
                          <TableCell><Chip size="small" label={h.charge_scope} /></TableCell>
                          <TableCell>{h.action}</TableCell>
                          <TableCell>{serviceNameMap[h.service_ref_id] || `Service #${h.service_ref_id}`}</TableCell>
                          <TableCell>{h.actor_email || "-"}</TableCell>
                          <TableCell>{h.created_at ? new Date(h.created_at).toLocaleString("en-IN") : "-"}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </CardContent>
            </Card>
          )}

          {/* Commercial Audit Report */}
          {activeTab === "audit" && (
            <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
              <CardContent>
                <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
                  <Typography variant="subtitle1" fontWeight={800}>Commercial Audit Report</Typography>
                  <Button variant="outlined" size="small" startIcon={<DownloadRoundedIcon />} onClick={handleExportAudit}>
                    Export CSV
                  </Button>
                </Stack>
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow sx={{ bgcolor: "#F8FAFC" }}>
                        <TableCell>Txn Ref</TableCell>
                        <TableCell>Company</TableCell>
                        <TableCell>Vendor</TableCell>
                        <TableCell>Service</TableCell>
                        <TableCell align="right">Txn Amount</TableCell>
                        <TableCell align="right">Vendor Cost</TableCell>
                        <TableCell align="right">N4Y Charge</TableCell>
                        <TableCell align="right">GST</TableCell>
                        <TableCell align="right">Retailer Debit</TableCell>
                        <TableCell align="right">Gross Margin</TableCell>
                        <TableCell>Status</TableCell>
                        <TableCell>Date</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {auditItems.map((a) => (
                        <TableRow key={a.ref_id} hover>
                          <TableCell sx={{ fontFamily: "monospace", fontWeight: 700 }}>{a.txn_reference}</TableCell>
                          <TableCell>{companyNameMap[a.cmp_ref_id] || a.cmp_ref_id}</TableCell>
                          <TableCell>{vendorNameMap[a.vendor_ref_id] || a.vendor_ref_id}</TableCell>
                          <TableCell>{serviceNameMap[a.service_ref_id] || a.service_ref_id}</TableCell>
                          <TableCell align="right">{fmtINR(a.txn_amount)}</TableCell>
                          <TableCell align="right" sx={{ color: "#B45309" }}>{fmtINR(a.vendor_commercial_charge)}</TableCell>
                          <TableCell align="right" sx={{ color: "#A20A3A", fontWeight: 700 }}>{fmtINR(a.n4y_commercial_charge)}</TableCell>
                          <TableCell align="right">{fmtINR(a.n4y_gst_amount)}</TableCell>
                          <TableCell align="right" sx={{ fontWeight: 800 }}>{fmtINR(a.retailer_debit_amount)}</TableCell>
                          <TableCell align="right" sx={{ color: "#15803D", fontWeight: 700 }}>{fmtINR(a.gross_commercial_margin)}</TableCell>
                          <TableCell><Chip size="small" label={a.txn_status} /></TableCell>
                          <TableCell>{a.created_at ? new Date(a.created_at).toLocaleString("en-IN") : "-"}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </CardContent>
            </Card>
          )}

          {/* Profitability Report */}
          {activeTab === "profitability" && profitability && (
            <Stack spacing={2}>
              <Grid container spacing={1.5}>
                {[
                  { label: "Total Volume", val: profitability.summary?.total_volume ?? 0 },
                  { label: "Total Txn Amount", val: fmtINR(profitability.summary?.total_txn_amount) },
                  { label: "Near4You Revenue", val: fmtINR(profitability.summary?.total_n4y_revenue), color: "#A20A3A" },
                  { label: "Vendor Cost", val: fmtINR(profitability.summary?.total_vendor_cost), color: "#B45309" },
                  { label: "Total GST", val: fmtINR(profitability.summary?.total_gst) },
                  { label: "Gross Commercial Margin", val: fmtINR(profitability.summary?.total_gross_margin), color: "#15803D" },
                ].map((k) => (
                  <Grid key={k.label} size={{ xs: 6, sm: 4, md: 2 }}>
                    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 2 }}>
                      <Typography variant="caption" color="text.secondary">{k.label}</Typography>
                      <Typography variant="h6" fontWeight={800} sx={{ color: k.color || "#0F172A" }}>{k.val}</Typography>
                    </Paper>
                  </Grid>
                ))}
              </Grid>

              <Card variant="outlined" sx={{ borderRadius: 2.5 }}>
                <CardContent>
                  <Typography variant="subtitle1" fontWeight={800} sx={{ mb: 1 }}>Service-Wise Profitability</Typography>
                  <TableContainer>
                    <Table size="small">
                      <TableHead>
                        <TableRow sx={{ bgcolor: "#F8FAFC" }}>
                          <TableCell>Service</TableCell>
                          <TableCell align="right">Volume</TableCell>
                          <TableCell align="right">Txn Amount</TableCell>
                          <TableCell align="right">N4Y Revenue</TableCell>
                          <TableCell align="right">Vendor Cost</TableCell>
                          <TableCell align="right">GST</TableCell>
                          <TableCell align="right">Gross Margin</TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {(profitability.by_service || []).map((r: any) => (
                          <TableRow key={r.service_ref_id}>
                            <TableCell sx={{ fontWeight: 700 }}>{serviceNameMap[r.service_ref_id] || `Service #${r.service_ref_id}`}</TableCell>
                            <TableCell align="right">{r.volume}</TableCell>
                            <TableCell align="right">{fmtINR(r.txn_amount)}</TableCell>
                            <TableCell align="right">{fmtINR(r.n4y_revenue)}</TableCell>
                            <TableCell align="right">{fmtINR(r.vendor_cost)}</TableCell>
                            <TableCell align="right">{fmtINR(r.gst)}</TableCell>
                            <TableCell align="right" sx={{ fontWeight: 800, color: "#15803D" }}>{fmtINR(r.gross_margin)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableContainer>
                </CardContent>
              </Card>
            </Stack>
          )}
        </Stack>
      )}

      {/* Add/Edit Dialog */}
      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle fontWeight={800}>
          {editingId ? "Edit" : "Add"} {dialogScope === "VENDOR" ? "Vendor Commercial Charge (Internal)" : "Near4You Commercial Charge (Retailer)"}
        </DialogTitle>
        <DialogContent dividers>
          <Stack spacing={1.5} sx={{ mt: 0.5 }}>
            <TextField select fullWidth size="small" label="Company" value={formState.cmp_ref_id} onChange={(e) => setFormState({ ...formState, cmp_ref_id: e.target.value })} disabled={Boolean(editingId)}>
              {companies.map((c) => <MenuItem key={c.cmp_ref_id} value={String(c.cmp_ref_id)}>{c.company_name}</MenuItem>)}
            </TextField>
            <TextField select fullWidth size="small" label="Vendor" value={formState.vendor_ref_id} onChange={(e) => setFormState({ ...formState, vendor_ref_id: e.target.value })} disabled={Boolean(editingId)}>
              {vendors.map((v) => <MenuItem key={v.vendor_ref_id} value={String(v.vendor_ref_id)}>{v.vendor_name} ({v.vendor_code})</MenuItem>)}
            </TextField>
            <TextField select fullWidth size="small" label="Service" value={formState.service_ref_id} onChange={(e) => setFormState({ ...formState, service_ref_id: e.target.value })} disabled={Boolean(editingId)}>
              {services.map((s) => <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>{s.service_name}</MenuItem>)}
            </TextField>
            <Grid container spacing={1.5}>
              <Grid size={{ xs: 6 }}>
                <TextField select fullWidth size="small" label="Charge Type" value={formState.charge_type} onChange={(e) => setFormState({ ...formState, charge_type: e.target.value })}>
                  <MenuItem value="FIXED">FIXED (₹)</MenuItem>
                  <MenuItem value="PERCENTAGE">PERCENTAGE (%)</MenuItem>
                </TextField>
              </Grid>
              <Grid size={{ xs: 6 }}>
                <TextField fullWidth size="small" type="number" label="Charge Value" value={formState.charge_value} onChange={(e) => setFormState({ ...formState, charge_value: e.target.value })} />
              </Grid>
              <Grid size={{ xs: 6 }}>
                <TextField fullWidth size="small" type="number" label="Min Charge (Optional)" value={formState.min_charge} onChange={(e) => setFormState({ ...formState, min_charge: e.target.value })} />
              </Grid>
              <Grid size={{ xs: 6 }}>
                <TextField fullWidth size="small" type="number" label="Max Charge (Optional)" value={formState.max_charge} onChange={(e) => setFormState({ ...formState, max_charge: e.target.value })} />
              </Grid>
            </Grid>
            <Divider />
            <Grid container spacing={1.5} alignItems="center">
              <Grid size={{ xs: 6 }}>
                <FormControlLabel
                  control={<Switch checked={formState.gst_applicable} onChange={(e) => setFormState({ ...formState, gst_applicable: e.target.checked })} />}
                  label="GST Applicable"
                />
              </Grid>
              <Grid size={{ xs: 6 }}>
                <TextField fullWidth size="small" type="number" label="GST Rate (%)" value={formState.gst_rate} onChange={(e) => setFormState({ ...formState, gst_rate: e.target.value })} disabled={!formState.gst_applicable} />
              </Grid>
            </Grid>
            <FormControlLabel
              control={<Switch checked={formState.is_enabled} onChange={(e) => setFormState({ ...formState, is_enabled: e.target.checked })} />}
              label="Enable Configuration"
            />
            <TextField fullWidth size="small" label="Notes" value={formState.notes} onChange={(e) => setFormState({ ...formState, notes: e.target.value })} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDialogOpen(false)}>Cancel</Button>
          <Button variant="contained" onClick={handleSaveConfig} sx={{ bgcolor: "#A20A3A" }}>Save</Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
