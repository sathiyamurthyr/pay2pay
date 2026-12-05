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
  IconButton,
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
  Tooltip,
  Typography,
} from "@mui/material";
import AddRoundedIcon from "@mui/icons-material/AddRounded";
import EditRoundedIcon from "@mui/icons-material/EditRounded";
import HistoryRoundedIcon from "@mui/icons-material/HistoryRounded";
import VisibilityRoundedIcon from "@mui/icons-material/VisibilityRounded";
import SaveRoundedIcon from "@mui/icons-material/SaveRounded";
import CalculateRoundedIcon from "@mui/icons-material/CalculateRounded";
import apiClient from "@/lib/api";

type MdrScope = "VENDOR" | "COMPANY" | "N4Y";

interface Props {
  serviceEnabled: boolean;
  setServiceEnabled: (v: boolean) => void;
  activeVendorCode: string;
  setActiveVendorCode: (v: string) => void;
  calcMethod: string;
  setCalcMethod: (v: string) => void;
  mdrPercent: string;
  setMdrPercent: (v: string) => void;
  fixedCharge: string;
  setFixedCharge: (v: string) => void;
  gstPercent: string;
  setGstPercent: (v: string) => void;
  savingConfig: boolean;
  onSaveServiceConfig: () => Promise<void>;
  vendors: any[];
  onFeedback: (fb: { type: "success" | "error"; text: string }) => void;
  refreshTrigger?: number;
}

const fmtCurrency = (v?: number | null) =>
  `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const fmtDateInput = (iso?: string | null) => (iso ? iso.slice(0, 10) : "");

export default function CcBillPayMdrPanel({
  serviceEnabled,
  setServiceEnabled,
  activeVendorCode,
  setActiveVendorCode,
  calcMethod,
  setCalcMethod,
  mdrPercent,
  setMdrPercent,
  fixedCharge,
  setFixedCharge,
  gstPercent,
  setGstPercent,
  savingConfig,
  onSaveServiceConfig,
  vendors,
  onFeedback,
  refreshTrigger = 0,
}: Props) {
  const [loading, setLoading] = useState(false);
  const [companies, setCompanies] = useState<any[]>([]);
  const [metaVendors, setMetaVendors] = useState<any[]>([]);
  const [services, setServices] = useState<any[]>([]);

  const [vendorCharges, setVendorCharges] = useState<any[]>([]);
  const [companyCharges, setCompanyCharges] = useState<any[]>([]);
  const [n4yCharges, setN4yCharges] = useState<any[]>([]);
  const [historyItems, setHistoryItems] = useState<any[]>([]);

  // Section Filters
  const [vSearch, setVSearch] = useState("");
  const [vVendorFilter, setVVendorFilter] = useState("");
  const [vServiceFilter, setVServiceFilter] = useState("");
  const [cCompanyFilter, setCCompanyFilter] = useState("");
  const [cServiceFilter, setCServiceFilter] = useState("");
  const [nSearch, setNSearch] = useState("");
  const [nVendorFilter, setNVendorFilter] = useState("");
  const [nServiceFilter, setNServiceFilter] = useState("");

  // Editor Modal State
  const [editOpen, setEditOpen] = useState(false);
  const [editScope, setEditScope] = useState<MdrScope>("VENDOR");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formCmp, setFormCmp] = useState<string>("1");
  const [formVendor, setFormVendor] = useState<string>("");
  const [formService, setFormService] = useState<string>("");
  const [formType, setFormType] = useState<string>("FIXED");
  const [formValue, setFormValue] = useState<string>("0");
  const [formFixed, setFormFixed] = useState<string>("0");
  const [formMin, setFormMin] = useState<string>("");
  const [formMax, setFormMax] = useState<string>("");
  const [formGstApp, setFormGstApp] = useState<boolean>(false);
  const [formGstRate, setFormGstRate] = useState<string>("18");
  const [formEffFrom, setFormEffFrom] = useState<string>("");
  const [formEffTo, setFormEffTo] = useState<string>("");
  const [formEnabled, setFormEnabled] = useState<boolean>(true);
  const [formNotes, setFormNotes] = useState<string>("");
  const [submitting, setSubmitting] = useState(false);

  // Details, History & Confirmation Dialogs
  const [viewItem, setViewItem] = useState<{ scope: MdrScope; row: any } | null>(null);
  const [historyScope, setHistoryScope] = useState<MdrScope | null>(null);
  const [confirmState, setConfirmState] = useState<{
    title: string;
    message: string;
    action: () => Promise<void>;
  } | null>(null);

  // Simulator State
  const [simCmp, setSimCmp] = useState<string>("1");
  const [simVendor, setSimVendor] = useState<string>("");
  const [simService, setSimService] = useState<string>("");
  const [simAmount, setSimAmount] = useState<string>("10000");
  const [simResult, setSimResult] = useState<any | null>(null);
  const [simLoading, setSimLoading] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      setLoading(true);
      const [metaRes, vRes, cRes, nRes, hRes] = await Promise.all([
        apiClient.get("/api/v1/admin/commercial/metadata"),
        apiClient.get("/api/v1/admin/commercial/vendor-charges"),
        apiClient.get("/api/v1/admin/commercial/company-charges"),
        apiClient.get("/api/v1/admin/commercial/n4y-charges"),
        apiClient.get("/api/v1/admin/commercial/history?limit=150"),
      ]);
      const cmps = metaRes.data?.companies || [];
      const vnds = metaRes.data?.vendors || [];
      const svcs = metaRes.data?.services || [];
      setCompanies(cmps);
      setMetaVendors(vnds);
      setServices(svcs);
      setVendorCharges(vRes.data?.items || []);
      setCompanyCharges(cRes.data?.items || []);
      setN4yCharges(nRes.data?.items || []);
      setHistoryItems(hRes.data?.items || []);

      if (cmps.length > 0 && !simCmp) setSimCmp(String(cmps[0].cmp_ref_id));
      if (vnds.length > 0 && !simVendor) setSimVendor(String(vnds[0].vendor_ref_id));
      const ccSvc = svcs.find((s: any) => s.service_code === "CC_BILL_PAY") || svcs[0];
      if (ccSvc && !simService) setSimService(String(ccSvc.service_ref_id));
    } catch (err: any) {
      onFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to load MDR configurations." });
    } finally {
      setLoading(false);
    }
  }, [onFeedback, simCmp, simVendor, simService]);

  useEffect(() => {
    loadAll();
  }, [loadAll, refreshTrigger]);

  // Combined dynamic vendor list from BBPS vendor master & commercial metadata
  const dynamicVendors = useMemo(() => {
    const map = new Map<number, any>();
    metaVendors.forEach((v) => map.set(Number(v.vendor_ref_id), v));
    vendors.forEach((v) => {
      const id = Number(v.vendor_ref_id || v.bbps_vendors_ref_id);
      if (id) map.set(id, { ...map.get(id), ...v, vendor_ref_id: id });
    });
    return Array.from(map.values());
  }, [metaVendors, vendors]);

  const companyName = useCallback(
    (id: number) => companies.find((c) => Number(c.cmp_ref_id) === Number(id))?.company_name || `Company #${id}`,
    [companies]
  );
  const vendorLabel = useCallback(
    (id?: number | null) => {
      if (!id) return "-";
      const v = dynamicVendors.find((x) => Number(x.vendor_ref_id) === Number(id));
      return v ? `${v.vendor_name} (${v.vendor_code})` : `Vendor #${id}`;
    },
    [dynamicVendors]
  );
  const serviceLabel = useCallback(
    (id: number) => {
      const s = services.find((x) => Number(x.service_ref_id) === Number(id));
      return s ? `${s.service_name} (${s.service_code})` : `Service #${id}`;
    },
    [services]
  );

  // When Admin switches Active BBPS Vendor in Section A, sync filters & simulator to that vendor
  const handleActiveVendorChange = (code: string) => {
    setActiveVendorCode(code);
    const matched = dynamicVendors.find((v) => v.vendor_code === code);
    if (matched) {
      const vid = String(matched.vendor_ref_id);
      setVVendorFilter(vid);
      setNVendorFilter(vid);
      setSimVendor(vid);
    } else {
      setVVendorFilter("");
      setNVendorFilter("");
    }
  };

  const openAddModal = (scope: MdrScope) => {
    setEditScope(scope);
    setEditingId(null);
    const defaultCmp = companies[0]?.cmp_ref_id ? String(companies[0].cmp_ref_id) : "1";
    const activeV = dynamicVendors.find((v) => v.vendor_code === activeVendorCode) || dynamicVendors[0];
    const ccSvc = services.find((s) => s.service_code === "CC_BILL_PAY") || services[0];
    setFormCmp(defaultCmp);
    setFormVendor(activeV ? String(activeV.vendor_ref_id) : "");
    setFormService(ccSvc ? String(ccSvc.service_ref_id) : "");
    setFormType("FIXED");
    setFormValue("0");
    setFormFixed("0");
    setFormMin("");
    setFormMax("");
    setFormGstApp(scope === "N4Y");
    setFormGstRate(scope === "N4Y" ? "18" : "0");
    setFormEffFrom("");
    setFormEffTo("");
    setFormEnabled(true);
    setFormNotes("");
    setEditOpen(true);
  };

  const openEditModal = (scope: MdrScope, row: any) => {
    setEditScope(scope);
    setEditingId(Number(row.ref_id));
    setFormCmp(String(row.cmp_ref_id));
    setFormVendor(row.vendor_ref_id ? String(row.vendor_ref_id) : "");
    setFormService(String(row.service_ref_id));
    setFormType(row.charge_type || "FIXED");
    setFormValue(String(row.charge_value ?? 0));
    setFormFixed(String(row.fixed_charge ?? 0));
    setFormMin(row.min_charge !== null && row.min_charge !== undefined ? String(row.min_charge) : "");
    setFormMax(row.max_charge !== null && row.max_charge !== undefined ? String(row.max_charge) : "");
    setFormGstApp(Boolean(row.gst_applicable));
    setFormGstRate(String(row.gst_rate ?? 0));
    setFormEffFrom(fmtDateInput(row.effective_from));
    setFormEffTo(fmtDateInput(row.effective_to));
    setFormEnabled(Boolean(row.is_enabled));
    setFormNotes(row.notes || "");
    setEditOpen(true);
  };

  const endpointForScope = (scope: MdrScope) =>
    scope === "VENDOR"
      ? "/api/v1/admin/commercial/vendor-charges"
      : scope === "COMPANY"
      ? "/api/v1/admin/commercial/company-charges"
      : "/api/v1/admin/commercial/n4y-charges";

  const executeSaveMdr = async () => {
    try {
      setSubmitting(true);
      const payload: Record<string, any> = {
        cmp_ref_id: Number(formCmp),
        service_ref_id: Number(formService),
        charge_type: formType,
        charge_value: parseFloat(formValue || "0"),
        fixed_charge: parseFloat(formFixed || "0"),
        min_charge: formMin !== "" ? parseFloat(formMin) : null,
        max_charge: formMax !== "" ? parseFloat(formMax) : null,
        gst_applicable: formGstApp,
        gst_rate: parseFloat(formGstRate || "0"),
        effective_from: formEffFrom ? `${formEffFrom}T00:00:00Z` : null,
        effective_to: formEffTo ? `${formEffTo}T23:59:59Z` : null,
        is_enabled: formEnabled,
        notes: formNotes.trim() || null,
      };
      if (editScope !== "COMPANY") {
        payload.vendor_ref_id = Number(formVendor);
      }
      if (editScope === "N4Y") {
        payload.tax_calc_basis = "ON_N4Y_CHARGE";
      }

      const base = endpointForScope(editScope);
      if (editingId) {
        await apiClient.put(`${base}/${editingId}`, payload);
        onFeedback({ type: "success", text: `${editScope} MDR configuration #${editingId} updated.` });
      } else {
        await apiClient.post(base, payload);
        onFeedback({ type: "success", text: `${editScope} MDR configuration created.` });
      }
      setEditOpen(false);
      await loadAll();
    } catch (err: any) {
      onFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to save MDR configuration." });
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveMdrClick = (e: React.FormEvent) => {
    e.preventDefault();
    setConfirmState({
      title: editingId ? `Confirm ${editScope} MDR Update` : `Confirm New ${editScope} MDR`,
      message:
        editScope === "N4Y"
          ? "This Near4You Commercial MDR will be used for live retailer wallet debits. Proceed?"
          : `This ${editScope} MDR is for internal accounting/reporting and will NEVER be debited from retailers. Proceed?`,
      action: executeSaveMdr,
    });
  };

  const requestToggle = (scope: MdrScope, row: any, nextState: boolean) => {
    setConfirmState({
      title: `${nextState ? "Enable" : "Disable"} ${scope} MDR #${row.ref_id}`,
      message: `Are you sure you want to ${nextState ? "enable" : "disable"} this ${scope} MDR configuration?`,
      action: async () => {
        try {
          await apiClient.patch(`${endpointForScope(scope)}/${row.ref_id}/toggle`, { is_enabled: nextState });
          onFeedback({ type: "success", text: `${scope} MDR #${row.ref_id} ${nextState ? "enabled" : "disabled"}.` });
          await loadAll();
        } catch (err: any) {
          onFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to toggle MDR status." });
        }
      },
    });
  };

  const handleSimulate = async () => {
    if (!simCmp || !simVendor || !simService) return;
    try {
      setSimLoading(true);
      const res = await apiClient.post("/api/v1/admin/commercial/simulate", {
        cmp_ref_id: Number(simCmp),
        vendor_ref_id: Number(simVendor),
        service_ref_id: Number(simService),
        txn_amount: parseFloat(simAmount || "10000"),
      });
      setSimResult(res.data?.calculation || null);
    } catch (err: any) {
      onFeedback({ type: "error", text: err?.response?.data?.detail || "Simulation failed." });
    } finally {
      setSimLoading(false);
    }
  };

  const filteredVendorCharges = useMemo(
    () =>
      vendorCharges.filter((r) => {
        if (vVendorFilter && String(r.vendor_ref_id) !== vVendorFilter) return false;
        if (vServiceFilter && String(r.service_ref_id) !== vServiceFilter) return false;
        if (vSearch.trim()) {
          const q = vSearch.toLowerCase();
          const txt = `${companyName(r.cmp_ref_id)} ${vendorLabel(r.vendor_ref_id)} ${serviceLabel(r.service_ref_id)} ${r.charge_type}`.toLowerCase();
          if (!txt.includes(q)) return false;
        }
        return true;
      }),
    [vendorCharges, vVendorFilter, vServiceFilter, vSearch, companyName, vendorLabel, serviceLabel]
  );

  const filteredCompanyCharges = useMemo(
    () =>
      companyCharges.filter((r) => {
        if (cCompanyFilter && String(r.cmp_ref_id) !== cCompanyFilter) return false;
        if (cServiceFilter && String(r.service_ref_id) !== cServiceFilter) return false;
        return true;
      }),
    [companyCharges, cCompanyFilter, cServiceFilter]
  );

  const filteredN4yCharges = useMemo(
    () =>
      n4yCharges.filter((r) => {
        if (nVendorFilter && String(r.vendor_ref_id) !== nVendorFilter) return false;
        if (nServiceFilter && String(r.service_ref_id) !== nServiceFilter) return false;
        if (nSearch.trim()) {
          const q = nSearch.toLowerCase();
          const txt = `${companyName(r.cmp_ref_id)} ${vendorLabel(r.vendor_ref_id)} ${serviceLabel(r.service_ref_id)} ${r.charge_type}`.toLowerCase();
          if (!txt.includes(q)) return false;
        }
        return true;
      }),
    [n4yCharges, nVendorFilter, nServiceFilter, nSearch, companyName, vendorLabel, serviceLabel]
  );

  const renderRate = (r: any) => {
    if (r.charge_type === "PERCENT_PLUS_FIXED") {
      return `${Number(r.charge_value || 0).toFixed(2)}% + ${fmtCurrency(r.fixed_charge)}`;
    }
    if (r.charge_type === "PERCENTAGE" || r.charge_type === "PERCENT_ONLY") {
      return `${Number(r.charge_value || 0).toFixed(2)}%`;
    }
    return fmtCurrency(r.charge_value || r.fixed_charge);
  };

  return (
    <Stack spacing={3} sx={{ p: 3 }}>
      {/* SECTION A: Credit Card Service Configuration */}
      <Card variant="outlined">
        <CardContent>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
            <Box>
              <Typography variant="subtitle1" fontWeight={700}>
                A. Credit Card Service Configuration
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Dynamic vendor routing and Credit Card Bill Payment service status.
              </Typography>
            </Box>
            <Chip
              size="small"
              label={serviceEnabled ? "SERVICE ACTIVE" : "SERVICE DISABLED"}
              color={serviceEnabled ? "success" : "default"}
            />
          </Stack>

          <Grid container spacing={2} alignItems="center">
            <Grid size={{ xs: 12, md: 3 }}>
              <FormControlLabel
                control={<Switch checked={serviceEnabled} onChange={(e) => setServiceEnabled(e.target.checked)} />}
                label="Enable Credit Card Bill Payment"
              />
            </Grid>
            <Grid size={{ xs: 12, md: 4 }}>
              <TextField
                select
                fullWidth
                size="small"
                label="Active BBPS Vendor"
                value={activeVendorCode}
                onChange={(e) => handleActiveVendorChange(e.target.value)}
              >
                <MenuItem value="">Auto-select highest priority active vendor</MenuItem>
                {dynamicVendors.map((v) => (
                  <MenuItem key={v.vendor_code} value={v.vendor_code}>
                    {v.vendor_name} ({v.vendor_code}) {v.is_active ? "" : "[Disabled]"}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, md: 3 }}>
              <TextField
                select
                fullWidth
                size="small"
                label="Charge Calculation Method"
                value={calcMethod}
                onChange={(e) => setCalcMethod(e.target.value)}
              >
                <MenuItem value="PERCENT_PLUS_FIXED">MDR % + Fixed Charge</MenuItem>
                <MenuItem value="PERCENT_ONLY">MDR % Only</MenuItem>
                <MenuItem value="FIXED_ONLY">Fixed Charge Only</MenuItem>
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, md: 2 }}>
              <Button
                fullWidth
                variant="contained"
                disabled={savingConfig}
                startIcon={<SaveRoundedIcon />}
                onClick={() =>
                  setConfirmState({
                    title: "Confirm Service Configuration",
                    message: "Save Credit Card Bill Payment service & active BBPS vendor routing changes?",
                    action: onSaveServiceConfig,
                  })
                }
              >
                {savingConfig ? "Saving..." : "Save"}
              </Button>
            </Grid>
          </Grid>
        </CardContent>
      </Card>

      {/* SECTION B: Vendor MDR Configuration */}
      <Card variant="outlined">
        <CardContent>
          <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1.5} sx={{ mb: 2 }}>
            <Box>
              <Typography variant="subtitle1" fontWeight={700}>
                B. Vendor MDR Configuration (Internal Vendor Cost Only)
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Exclusive to vendor cost, reconciliation, audit, and profitability. NEVER debited from retailers.
              </Typography>
            </Box>
            <Stack direction="row" spacing={1}>
              <Button size="small" variant="outlined" startIcon={<HistoryRoundedIcon />} onClick={() => setHistoryScope("VENDOR")}>
                History
              </Button>
              <Button size="small" variant="contained" startIcon={<AddRoundedIcon />} onClick={() => openAddModal("VENDOR")}>
                Add Vendor MDR
              </Button>
            </Stack>
          </Stack>

          <Grid container spacing={1.5} sx={{ mb: 2 }}>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField fullWidth size="small" label="Search Vendor / Company / Service" value={vSearch} onChange={(e) => setVSearch(e.target.value)} />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Filter by Vendor" value={vVendorFilter} onChange={(e) => setVVendorFilter(e.target.value)}>
                <MenuItem value="">All Vendors</MenuItem>
                {dynamicVendors.map((v) => (
                  <MenuItem key={v.vendor_ref_id} value={String(v.vendor_ref_id)}>
                    {v.vendor_name} ({v.vendor_code})
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Filter by Service" value={vServiceFilter} onChange={(e) => setVServiceFilter(e.target.value)}>
                <MenuItem value="">All Services</MenuItem>
                {services.map((s) => (
                  <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>
                    {s.service_name}
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
          </Grid>

          <TableContainer component={Paper} variant="outlined">
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Company</TableCell>
                  <TableCell>Vendor</TableCell>
                  <TableCell>Service</TableCell>
                  <TableCell>Type</TableCell>
                  <TableCell align="right">Rate / Fixed</TableCell>
                  <TableCell>GST</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {loading ? (
                  <TableRow><TableCell colSpan={8} align="center"><CircularProgress size={20} /></TableCell></TableRow>
                ) : filteredVendorCharges.length === 0 ? (
                  <TableRow><TableCell colSpan={8} align="center">No Vendor MDR configurations found.</TableCell></TableRow>
                ) : (
                  filteredVendorCharges.map((r) => (
                    <TableRow key={r.ref_id} hover>
                      <TableCell>{companyName(r.cmp_ref_id)}</TableCell>
                      <TableCell sx={{ fontWeight: 600 }}>{vendorLabel(r.vendor_ref_id)}</TableCell>
                      <TableCell>{serviceLabel(r.service_ref_id)}</TableCell>
                      <TableCell>{r.charge_type}</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 600 }}>{renderRate(r)}</TableCell>
                      <TableCell>{r.gst_applicable ? `${r.gst_rate}%` : "No"}</TableCell>
                      <TableCell>
                        <Switch size="small" checked={Boolean(r.is_enabled)} onChange={(e) => requestToggle("VENDOR", r, e.target.checked)} />
                      </TableCell>
                      <TableCell align="right">
                        <Tooltip title="View Details">
                          <IconButton size="small" onClick={() => setViewItem({ scope: "VENDOR", row: r })}><VisibilityRoundedIcon fontSize="small" /></IconButton>
                        </Tooltip>
                        <Tooltip title="Edit">
                          <IconButton size="small" onClick={() => openEditModal("VENDOR", r)}><EditRoundedIcon fontSize="small" /></IconButton>
                        </Tooltip>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </CardContent>
      </Card>

      {/* SECTION C: Company MDR Configuration */}
      <Card variant="outlined">
        <CardContent>
          <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1.5} sx={{ mb: 2 }}>
            <Box>
              <Typography variant="subtitle1" fontWeight={700}>
                C. Company MDR Configuration (Company-Level Reporting)
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Independent company &amp; service commercial configuration. NEVER added to retailer wallet debit.
              </Typography>
            </Box>
            <Stack direction="row" spacing={1}>
              <Button size="small" variant="outlined" startIcon={<HistoryRoundedIcon />} onClick={() => setHistoryScope("COMPANY")}>
                History
              </Button>
              <Button size="small" variant="contained" startIcon={<AddRoundedIcon />} onClick={() => openAddModal("COMPANY")}>
                Add Company MDR
              </Button>
            </Stack>
          </Stack>

          <Grid container spacing={1.5} sx={{ mb: 2 }}>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField select fullWidth size="small" label="Filter by Company" value={cCompanyFilter} onChange={(e) => setCCompanyFilter(e.target.value)}>
                <MenuItem value="">All Companies</MenuItem>
                {companies.map((c) => (
                  <MenuItem key={c.cmp_ref_id} value={String(c.cmp_ref_id)}>{c.company_name}</MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField select fullWidth size="small" label="Filter by Service" value={cServiceFilter} onChange={(e) => setCServiceFilter(e.target.value)}>
                <MenuItem value="">All Services</MenuItem>
                {services.map((s) => (
                  <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>{s.service_name}</MenuItem>
                ))}
              </TextField>
            </Grid>
          </Grid>

          <TableContainer component={Paper} variant="outlined">
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Company</TableCell>
                  <TableCell>Service</TableCell>
                  <TableCell>Type</TableCell>
                  <TableCell align="right">Rate / Fixed</TableCell>
                  <TableCell>GST</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {filteredCompanyCharges.length === 0 ? (
                  <TableRow><TableCell colSpan={7} align="center">No Company MDR configurations found.</TableCell></TableRow>
                ) : (
                  filteredCompanyCharges.map((r) => (
                    <TableRow key={r.ref_id} hover>
                      <TableCell sx={{ fontWeight: 600 }}>{companyName(r.cmp_ref_id)}</TableCell>
                      <TableCell>{serviceLabel(r.service_ref_id)}</TableCell>
                      <TableCell>{r.charge_type}</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 600 }}>{renderRate(r)}</TableCell>
                      <TableCell>{r.gst_applicable ? `${r.gst_rate}%` : "No"}</TableCell>
                      <TableCell>
                        <Switch size="small" checked={Boolean(r.is_enabled)} onChange={(e) => requestToggle("COMPANY", r, e.target.checked)} />
                      </TableCell>
                      <TableCell align="right">
                        <Tooltip title="View Details">
                          <IconButton size="small" onClick={() => setViewItem({ scope: "COMPANY", row: r })}><VisibilityRoundedIcon fontSize="small" /></IconButton>
                        </Tooltip>
                        <Tooltip title="Edit">
                          <IconButton size="small" onClick={() => openEditModal("COMPANY", r)}><EditRoundedIcon fontSize="small" /></IconButton>
                        </Tooltip>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </CardContent>
      </Card>

      {/* SECTION D: Near4You Commercial MDR Configuration */}
      <Card variant="outlined" sx={{ borderColor: "primary.main" }}>
        <CardContent>
          <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1.5} sx={{ mb: 2 }}>
            <Box>
              <Stack direction="row" spacing={1} alignItems="center">
                <Typography variant="subtitle1" fontWeight={700}>
                  D. Near4You Commercial MDR Configuration
                </Typography>
                <Chip size="small" color="primary" label="Retailer Wallet Debit Source" />
              </Stack>
              <Typography variant="caption" color="text.secondary">
                ONLY commercial charge collected from the retailer (Retailer Debit = Txn Amount + Near4You MDR + GST).
              </Typography>
            </Box>
            <Stack direction="row" spacing={1}>
              <Button size="small" variant="outlined" startIcon={<HistoryRoundedIcon />} onClick={() => setHistoryScope("N4Y")}>
                History
              </Button>
              <Button size="small" variant="contained" startIcon={<AddRoundedIcon />} onClick={() => openAddModal("N4Y")}>
                Add Near4You MDR
              </Button>
            </Stack>
          </Stack>

          <Grid container spacing={1.5} sx={{ mb: 2 }}>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField fullWidth size="small" label="Search Vendor / Company / Service" value={nSearch} onChange={(e) => setNSearch(e.target.value)} />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Filter by Vendor" value={nVendorFilter} onChange={(e) => setNVendorFilter(e.target.value)}>
                <MenuItem value="">All Vendors</MenuItem>
                {dynamicVendors.map((v) => (
                  <MenuItem key={v.vendor_ref_id} value={String(v.vendor_ref_id)}>
                    {v.vendor_name} ({v.vendor_code})
                  </MenuItem>
                ))}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Filter by Service" value={nServiceFilter} onChange={(e) => setNServiceFilter(e.target.value)}>
                <MenuItem value="">All Services</MenuItem>
                {services.map((s) => (
                  <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>{s.service_name}</MenuItem>
                ))}
              </TextField>
            </Grid>
          </Grid>

          <TableContainer component={Paper} variant="outlined">
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Company</TableCell>
                  <TableCell>Vendor</TableCell>
                  <TableCell>Service</TableCell>
                  <TableCell>Type</TableCell>
                  <TableCell align="right">Rate / Fixed</TableCell>
                  <TableCell>GST</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {filteredN4yCharges.length === 0 ? (
                  <TableRow><TableCell colSpan={8} align="center">No Near4You Commercial MDR configurations found.</TableCell></TableRow>
                ) : (
                  filteredN4yCharges.map((r) => (
                    <TableRow key={r.ref_id} hover>
                      <TableCell>{companyName(r.cmp_ref_id)}</TableCell>
                      <TableCell sx={{ fontWeight: 600 }}>{vendorLabel(r.vendor_ref_id)}</TableCell>
                      <TableCell>{serviceLabel(r.service_ref_id)}</TableCell>
                      <TableCell>{r.charge_type}</TableCell>
                      <TableCell align="right" sx={{ fontWeight: 700, color: "primary.main" }}>{renderRate(r)}</TableCell>
                      <TableCell>{r.gst_applicable ? `${r.gst_rate}%` : "No"}</TableCell>
                      <TableCell>
                        <Switch size="small" checked={Boolean(r.is_enabled)} onChange={(e) => requestToggle("N4Y", r, e.target.checked)} />
                      </TableCell>
                      <TableCell align="right">
                        <Tooltip title="View Details">
                          <IconButton size="small" onClick={() => setViewItem({ scope: "N4Y", row: r })}><VisibilityRoundedIcon fontSize="small" /></IconButton>
                        </Tooltip>
                        <Tooltip title="Edit">
                          <IconButton size="small" onClick={() => openEditModal("N4Y", r)}><EditRoundedIcon fontSize="small" /></IconButton>
                        </Tooltip>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </CardContent>
      </Card>

      {/* Live 3-Level MDR & Retailer Debit Simulator */}
      <Card variant="outlined">
        <CardContent>
          <Typography variant="subtitle1" fontWeight={700} gutterBottom>
            Live 3-Level MDR &amp; Retailer Debit Simulator
          </Typography>
          <Grid container spacing={1.5} alignItems="center">
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField select fullWidth size="small" label="Company" value={simCmp} onChange={(e) => setSimCmp(e.target.value)}>
                {companies.map((c) => <MenuItem key={c.cmp_ref_id} value={String(c.cmp_ref_id)}>{c.company_name}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField select fullWidth size="small" label="Vendor" value={simVendor} onChange={(e) => setSimVendor(e.target.value)}>
                {dynamicVendors.map((v) => <MenuItem key={v.vendor_ref_id} value={String(v.vendor_ref_id)}>{v.vendor_name}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 2.5 }}>
              <TextField select fullWidth size="small" label="Service" value={simService} onChange={(e) => setSimService(e.target.value)}>
                {services.map((s) => <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>{s.service_name}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 2 }}>
              <TextField fullWidth size="small" type="number" label="Txn Amount" value={simAmount} onChange={(e) => setSimAmount(e.target.value)} />
            </Grid>
            <Grid size={{ xs: 12, sm: 1.5 }}>
              <Button fullWidth variant="contained" onClick={handleSimulate} disabled={simLoading} startIcon={<CalculateRoundedIcon />}>
                Calc
              </Button>
            </Grid>
          </Grid>

          {simResult && (
            <Grid container spacing={1.5} sx={{ mt: 2 }}>
              <Grid size={{ xs: 6, sm: 2 }}><Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="caption">Txn Amount</Typography><Typography fontWeight={700}>{fmtCurrency(simResult.txn_amount)}</Typography></Paper></Grid>
              <Grid size={{ xs: 6, sm: 2 }}><Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="caption">Vendor MDR (Internal)</Typography><Typography fontWeight={700}>{fmtCurrency(simResult.vendor_mdr_amount)}</Typography></Paper></Grid>
              <Grid size={{ xs: 6, sm: 2 }}><Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="caption">Company MDR (Internal)</Typography><Typography fontWeight={700}>{fmtCurrency(simResult.company_mdr_amount)}</Typography></Paper></Grid>
              <Grid size={{ xs: 6, sm: 2 }}><Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="caption">Near4You MDR</Typography><Typography fontWeight={700} color="primary.main">{fmtCurrency(simResult.n4y_mdr_amount)}</Typography></Paper></Grid>
              <Grid size={{ xs: 6, sm: 2 }}><Paper variant="outlined" sx={{ p: 1.5 }}><Typography variant="caption">Near4You GST</Typography><Typography fontWeight={700}>{fmtCurrency(simResult.n4y_gst_amount)}</Typography></Paper></Grid>
              <Grid size={{ xs: 6, sm: 2 }}><Paper variant="outlined" sx={{ p: 1.5, bgcolor: "rgba(162,10,58,0.06)" }}><Typography variant="caption">Final Retailer Debit</Typography><Typography fontWeight={800} color="primary.main">{fmtCurrency(simResult.retailer_debit_amount)}</Typography></Paper></Grid>
            </Grid>
          )}
        </CardContent>
      </Card>

      {/* Add / Edit MDR Modal */}
      <Dialog open={editOpen} onClose={() => setEditOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>{editingId ? `Edit ${editScope} MDR #${editingId}` : `Add ${editScope} MDR Configuration`}</DialogTitle>
        <Box component="form" onSubmit={handleSaveMdrClick}>
          <DialogContent dividers>
            <Stack spacing={2}>
              <TextField select fullWidth size="small" required label="Company" value={formCmp} onChange={(e) => setFormCmp(e.target.value)} disabled={Boolean(editingId)}>
                {companies.map((c) => <MenuItem key={c.cmp_ref_id} value={String(c.cmp_ref_id)}>{c.company_name}</MenuItem>)}
              </TextField>
              {editScope !== "COMPANY" && (
                <TextField select fullWidth size="small" required label="BBPS Vendor" value={formVendor} onChange={(e) => setFormVendor(e.target.value)} disabled={Boolean(editingId)}>
                  {dynamicVendors.map((v) => <MenuItem key={v.vendor_ref_id} value={String(v.vendor_ref_id)}>{v.vendor_name} ({v.vendor_code})</MenuItem>)}
                </TextField>
              )}
              <TextField select fullWidth size="small" required label="Service" value={formService} onChange={(e) => setFormService(e.target.value)} disabled={Boolean(editingId)}>
                {services.map((s) => <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>{s.service_name} ({s.service_code})</MenuItem>)}
              </TextField>
              <TextField select fullWidth size="small" label="Charge Calculation Method" value={formType} onChange={(e) => setFormType(e.target.value)}>
                <MenuItem value="FIXED">Fixed Charge Only</MenuItem>
                <MenuItem value="PERCENTAGE">MDR Percentage Only</MenuItem>
                <MenuItem value="PERCENT_PLUS_FIXED">MDR Percentage + Fixed Charge</MenuItem>
              </TextField>
              <Grid container spacing={1.5}>
                <Grid size={{ xs: 6 }}>
                  <TextField fullWidth size="small" type="number" label={formType === "FIXED" ? "Fixed Charge Value (INR)" : "MDR Percentage (%)"} value={formValue} onChange={(e) => setFormValue(e.target.value)} inputProps={{ min: 0, step: "0.01" }} />
                </Grid>
                <Grid size={{ xs: 6 }}>
                  <TextField fullWidth size="small" type="number" label="Fixed Charge (INR)" value={formFixed} onChange={(e) => setFormFixed(e.target.value)} inputProps={{ min: 0, step: "0.01" }} disabled={formType === "FIXED" || formType === "PERCENTAGE"} />
                </Grid>
                <Grid size={{ xs: 6 }}>
                  <TextField fullWidth size="small" type="number" label="Minimum Charge (optional)" value={formMin} onChange={(e) => setFormMin(e.target.value)} inputProps={{ min: 0, step: "0.01" }} />
                </Grid>
                <Grid size={{ xs: 6 }}>
                  <TextField fullWidth size="small" type="number" label="Maximum Charge (optional)" value={formMax} onChange={(e) => setFormMax(e.target.value)} inputProps={{ min: 0, step: "0.01" }} />
                </Grid>
                <Grid size={{ xs: 6 }}>
                  <FormControlLabel control={<Switch checked={formGstApp} onChange={(e) => setFormGstApp(e.target.checked)} />} label="GST Applicable" />
                </Grid>
                <Grid size={{ xs: 6 }}>
                  <TextField fullWidth size="small" type="number" label="GST Rate (%)" value={formGstRate} onChange={(e) => setFormGstRate(e.target.value)} inputProps={{ min: 0, max: 100, step: "0.01" }} disabled={!formGstApp} />
                </Grid>
                <Grid size={{ xs: 6 }}>
                  <TextField fullWidth size="small" type="date" label="Effective From" InputLabelProps={{ shrink: true }} value={formEffFrom} onChange={(e) => setFormEffFrom(e.target.value)} />
                </Grid>
                <Grid size={{ xs: 6 }}>
                  <TextField fullWidth size="small" type="date" label="Effective To" InputLabelProps={{ shrink: true }} value={formEffTo} onChange={(e) => setFormEffTo(e.target.value)} />
                </Grid>
              </Grid>
              <FormControlLabel control={<Switch checked={formEnabled} onChange={(e) => setFormEnabled(e.target.checked)} />} label="Configuration Enabled" />
              <TextField fullWidth size="small" label="Notes" value={formNotes} onChange={(e) => setFormNotes(e.target.value)} />
            </Stack>
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setEditOpen(false)}>Cancel</Button>
            <Button type="submit" variant="contained" disabled={submitting}>{submitting ? "Saving..." : editingId ? "Update" : "Save"}</Button>
          </DialogActions>
        </Box>
      </Dialog>

      {/* View Details Modal */}
      <Dialog open={Boolean(viewItem)} onClose={() => setViewItem(null)} maxWidth="sm" fullWidth>
        <DialogTitle>{viewItem?.scope} MDR Configuration #{viewItem?.row?.ref_id}</DialogTitle>
        <DialogContent dividers>
          {viewItem && (
            <Stack spacing={1}>
              <Stack direction="row" justifyContent="space-between"><Typography>Company</Typography><Typography fontWeight={600}>{companyName(viewItem.row.cmp_ref_id)}</Typography></Stack>
              {viewItem.row.vendor_ref_id && <Stack direction="row" justifyContent="space-between"><Typography>Vendor</Typography><Typography fontWeight={600}>{vendorLabel(viewItem.row.vendor_ref_id)}</Typography></Stack>}
              <Stack direction="row" justifyContent="space-between"><Typography>Service</Typography><Typography fontWeight={600}>{serviceLabel(viewItem.row.service_ref_id)}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Calculation Method</Typography><Typography>{viewItem.row.charge_type}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Rate / Value</Typography><Typography fontWeight={700}>{renderRate(viewItem.row)}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Min / Max</Typography><Typography>{viewItem.row.min_charge ?? "-"} / {viewItem.row.max_charge ?? "-"}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>GST</Typography><Typography>{viewItem.row.gst_applicable ? `${viewItem.row.gst_rate}%` : "Not Applicable"}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Effective</Typography><Typography>{fmtDateInput(viewItem.row.effective_from) || "Immediate"} → {fmtDateInput(viewItem.row.effective_to) || "Open"}</Typography></Stack>
              <Divider />
              <Stack direction="row" justifyContent="space-between"><Typography>Updated By</Typography><Typography>{viewItem.row.updated_by || viewItem.row.created_by || "-"}</Typography></Stack>
              <Stack direction="row" justifyContent="space-between"><Typography>Notes</Typography><Typography>{viewItem.row.notes || "-"}</Typography></Stack>
            </Stack>
          )}
        </DialogContent>
        <DialogActions><Button onClick={() => setViewItem(null)}>Close</Button></DialogActions>
      </Dialog>

      {/* Configuration History Modal */}
      <Dialog open={Boolean(historyScope)} onClose={() => setHistoryScope(null)} maxWidth="md" fullWidth>
        <DialogTitle>{historyScope} MDR Configuration History</DialogTitle>
        <DialogContent dividers>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Action</TableCell>
                <TableCell>Config #</TableCell>
                <TableCell>Actor</TableCell>
                <TableCell>Timestamp</TableCell>
                <TableCell>New Values</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {historyItems
                .filter((h) => !historyScope || h.charge_scope === historyScope)
                .map((h) => (
                  <TableRow key={h.ref_id}>
                    <TableCell><Chip size="small" label={h.action} /></TableCell>
                    <TableCell>#{h.config_ref_id}</TableCell>
                    <TableCell>{h.actor_email || "-"}</TableCell>
                    <TableCell sx={{ fontSize: 12 }}>{h.created_at ? new Date(h.created_at).toLocaleString() : "-"}</TableCell>
                    <TableCell sx={{ fontSize: 12 }}>
                      {h.new_snapshot ? `${h.new_snapshot.charge_type} (${h.new_snapshot.charge_value}${h.new_snapshot.fixed_charge ? ` + ₹${h.new_snapshot.fixed_charge}` : ""}) | Enabled: ${h.new_snapshot.is_enabled}` : "-"}
                    </TableCell>
                  </TableRow>
                ))}
            </TableBody>
          </Table>
        </DialogContent>
        <DialogActions><Button onClick={() => setHistoryScope(null)}>Close</Button></DialogActions>
      </Dialog>

      {/* Confirmation Dialog */}
      <Dialog open={Boolean(confirmState)} onClose={() => setConfirmState(null)} maxWidth="xs" fullWidth>
        <DialogTitle>{confirmState?.title}</DialogTitle>
        <DialogContent>
          <Alert severity="warning" sx={{ mt: 1 }}>{confirmState?.message}</Alert>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmState(null)}>Cancel</Button>
          <Button
            variant="contained"
            onClick={async () => {
              const fn = confirmState?.action;
              setConfirmState(null);
              if (fn) await fn();
            }}
          >
            Confirm
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
