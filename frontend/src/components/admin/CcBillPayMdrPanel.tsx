"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Collapse,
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
  TablePagination,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import AddRoundedIcon from "@mui/icons-material/AddRounded";
import SaveRoundedIcon from "@mui/icons-material/SaveRounded";
import HistoryRoundedIcon from "@mui/icons-material/HistoryRounded";
import apiClient from "@/lib/api";

const BURGUNDY = "#A20A3A";
const LIGHT_BG = "#FAF8F9";
const BORDER = "#E5E5E5";

const compactBtnSx = {
  height: 36,
  px: 1.75,
  borderRadius: 1.5,
  textTransform: "none" as const,
  fontWeight: 600,
  fontSize: 13,
  whiteSpace: "nowrap" as const,
};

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
  onVendorSaved?: () => Promise<void>;
  onFeedback: (fb: { type: "success" | "error"; text: string }) => void;
  refreshTrigger?: number;
}

const fmtCurrency = (v?: number | null) =>
  `₹${Number(v || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

const round2 = (n: number) => Math.round((n + Number.EPSILON) * 100) / 100;

export default function CcBillPayMdrPanel({
  serviceEnabled,
  setServiceEnabled,
  activeVendorCode,
  setActiveVendorCode,
  calcMethod,
  setCalcMethod,
  savingConfig,
  onSaveServiceConfig,
  vendors,
  onVendorSaved,
  onFeedback,
  refreshTrigger = 0,
}: Props) {
  const [loading, setLoading] = useState(false);
  const [rows, setRows] = useState<any[]>([]);
  const [services, setServices] = useState<any[]>([]);
  const [metaVendors, setMetaVendors] = useState<any[]>([]);
  const [historyItems, setHistoryItems] = useState<any[]>([]);
  const [showHistory, setShowHistory] = useState(false);

  // Add / Edit Vendor Inline Panel
  const [showVendorForm, setShowVendorForm] = useState(false);
  const [editingVendorMode, setEditingVendorMode] = useState(false);
  const [vName, setVName] = useState("");
  const [vCode, setVCode] = useState("");
  const [vBaseUrl, setVBaseUrl] = useState("");
  const [vAuthKey, setVAuthKey] = useState("");
  const [vTokenKey, setVTokenKey] = useState("");
  const [vPriority, setVPriority] = useState("1");
  const [vEnabled, setVEnabled] = useState(true);
  const [savingVendor, setSavingVendor] = useState(false);

  // Filters & Pagination
  const [search, setSearch] = useState("");
  const [vendorFilter, setVendorFilter] = useState("");
  const [serviceFilter, setServiceFilter] = useState("");
  const [sampleAmount, setSampleAmount] = useState("10000");
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(10);

  // Single-row inline edit state
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [draft, setDraft] = useState<{
    charge_type: "FIXED" | "PERCENTAGE";
    rate: string;
    vgst_rate: string;
    cmp_mdr: string;
    cgst_rate: string;
    is_enabled: boolean;
  } | null>(null);
  const [savingRow, setSavingRow] = useState(false);

  const loadMatrix = useCallback(async () => {
    try {
      setLoading(true);
      const amt = Math.max(1, parseFloat(sampleAmount || "10000") || 10000);
      const params: Record<string, string> = { sample_amount: String(amt) };
      if (vendorFilter) params.vendor_ref_id = vendorFilter;
      if (serviceFilter) params.service_ref_id = serviceFilter;
      if (search.trim()) params.search = search.trim();

      const [metaRes, matRes, histRes] = await Promise.all([
        apiClient.get("/api/v1/admin/commercial/metadata"),
        apiClient.get("/api/v1/admin/commercial/mdr-matrix", { params }),
        apiClient.get("/api/v1/admin/commercial/history?limit=50"),
      ]);
      setServices(metaRes.data?.services || []);
      setMetaVendors(metaRes.data?.vendors || []);
      setRows(matRes.data?.items || []);
      setHistoryItems(histRes.data?.items || []);
    } catch (err: any) {
      onFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to load MDR table." });
    } finally {
      setLoading(false);
    }
  }, [sampleAmount, vendorFilter, serviceFilter, search, onFeedback]);

  useEffect(() => {
    loadMatrix();
  }, [loadMatrix, refreshTrigger]);

  const dynamicVendors = useMemo(() => {
    const map = new Map<number, any>();
    metaVendors.forEach((v) => map.set(Number(v.vendor_ref_id), v));
    vendors.forEach((v) => {
      const id = Number(v.vendor_ref_id || v.bbps_vendors_ref_id);
      if (id) map.set(id, { ...map.get(id), ...v, vendor_ref_id: id });
    });
    return Array.from(map.values());
  }, [metaVendors, vendors]);

  const handleActiveVendorChange = (code: string) => {
    setActiveVendorCode(code);
    const matched = dynamicVendors.find((v) => v.vendor_code === code);
    setVendorFilter(matched ? String(matched.vendor_ref_id) : "");
    setPage(0);
  };

  const openAddVendor = () => {
    setEditingVendorMode(false);
    setVName("");
    setVCode("");
    setVBaseUrl("");
    setVAuthKey("");
    setVTokenKey("");
    setVPriority(String(dynamicVendors.length + 1));
    setVEnabled(true);
    setShowVendorForm(true);
  };

  const handleSaveNewVendor = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanCode = vCode.trim().toUpperCase();
    const cleanName = vName.trim();
    const cleanUrl = vBaseUrl.trim();
    if (!cleanCode || !cleanName || !cleanUrl) {
      onFeedback({ type: "error", text: "Vendor Name, Vendor Code, and API Base URL are required." });
      return;
    }
    if (!editingVendorMode && dynamicVendors.some((v) => String(v.vendor_code).toUpperCase() === cleanCode)) {
      onFeedback({ type: "error", text: `Vendor code "${cleanCode}" already exists.` });
      return;
    }
    try {
      setSavingVendor(true);
      const res = await apiClient.post("/api/v1/bbps/cc/admin/vendors", {
        vendor_code: cleanCode,
        vendor_name: cleanName,
        base_url: cleanUrl,
        authorised_key: vAuthKey.trim() || undefined,
        token_key: vTokenKey.trim() || undefined,
        priority: parseInt(vPriority || "1", 10),
        is_active: vEnabled,
      });
      onFeedback({ type: "success", text: res.data?.msg || `Vendor ${cleanName} saved.` });
      setShowVendorForm(false);
      if (onVendorSaved) await onVendorSaved();
      await loadMatrix();
    } catch (err: any) {
      onFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to save vendor." });
    } finally {
      setSavingVendor(false);
    }
  };

  const startEdit = (row: any) => {
    setEditingKey(row.row_key);
    setDraft({
      charge_type: row.charge_type === "PERCENTAGE" ? "PERCENTAGE" : "FIXED",
      rate: String(row.rate ?? 0),
      vgst_rate: String(row.vgst_rate ?? 0),
      cmp_mdr: String(row.cmp_mdr ?? 0),
      cgst_rate: String(row.cgst_rate ?? 0),
      is_enabled: Boolean(row.is_enabled),
    });
  };

  const cancelEdit = () => {
    setEditingKey(null);
    setDraft(null);
  };

  const handleInlineUpdate = async (row: any) => {
    if (!draft) return;
    const rate = parseFloat(draft.rate);
    const vgstRate = parseFloat(draft.vgst_rate);
    const cmpMdr = parseFloat(draft.cmp_mdr);
    const cgstRate = parseFloat(draft.cgst_rate);

    if ([rate, vgstRate, cmpMdr, cgstRate].some((n) => Number.isNaN(n) || n < 0)) {
      onFeedback({ type: "error", text: "All MDR and GST rates must be non-negative numbers." });
      return;
    }
    if (vgstRate > 100 || cgstRate > 100) {
      onFeedback({ type: "error", text: "GST rates must be between 0% and 100%." });
      return;
    }

    try {
      setSavingRow(true);
      const amt = Math.max(1, parseFloat(sampleAmount || "10000") || 10000);
      const res = await apiClient.put("/api/v1/admin/commercial/mdr-matrix/inline", {
        cmp_ref_id: Number(row.cmp_ref_id),
        vendor_ref_id: Number(row.vendor_ref_id),
        service_ref_id: Number(row.service_ref_id),
        charge_type: draft.charge_type,
        rate,
        vgst_rate: vgstRate,
        cmp_mdr: cmpMdr,
        cgst_rate: cgstRate,
        is_enabled: draft.is_enabled,
        sample_amount: amt,
      });
      const updated = res.data?.item;
      if (updated) {
        setRows((prev) => prev.map((r) => (r.row_key === row.row_key ? updated : r)));
      }
      setEditingKey(null);
      setDraft(null);
      onFeedback({ type: "success", text: `Updated ${row.vendor_name} (${row.service_name}).` });
      await loadMatrix();
    } catch (err: any) {
      onFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to update MDR." });
    } finally {
      setSavingRow(false);
    }
  };

  const liveCalc = useMemo(() => {
    if (!draft) return null;
    const amt = Math.max(1, parseFloat(sampleAmount || "10000") || 10000);
    const r = Math.max(0, parseFloat(draft.rate || "0") || 0);
    const vg = Math.max(0, parseFloat(draft.vgst_rate || "0") || 0);
    const cm = Math.max(0, parseFloat(draft.cmp_mdr || "0") || 0);
    const cg = Math.max(0, parseFloat(draft.cgst_rate || "0") || 0);

    const vBase = draft.charge_type === "PERCENTAGE" ? round2((amt * r) / 100) : round2(r);
    const vgst = round2((vBase * vg) / 100);
    const vtotal = round2(vBase + vgst);

    const cBase = draft.charge_type === "PERCENTAGE" ? round2((amt * cm) / 100) : round2(cm);
    const cgst = round2((cBase * cg) / 100);
    const ctotal = round2(cBase + cgst);

    return { vgst, vtotal, cgst, ctotal };
  }, [draft, sampleAmount]);

  const pagedRows = useMemo(
    () => rows.slice(page * rowsPerPage, page * rowsPerPage + rowsPerPage),
    [rows, page, rowsPerPage]
  );

  return (
    <Box sx={{ p: 2 }}>
      {/* Service Configuration Toolbar */}
      <Paper
        variant="outlined"
        sx={{
          p: 1.5,
          mb: 1.5,
          borderRadius: 1.5,
          bgcolor: LIGHT_BG,
          borderColor: BORDER,
        }}
      >
        <Stack direction={{ xs: "column", md: "row" }} spacing={1.5} alignItems={{ md: "center" }}>
          <FormControlLabel
            sx={{ mr: 0, whiteSpace: "nowrap" }}
            control={
              <Switch
                size="small"
                checked={serviceEnabled}
                onChange={(e) => setServiceEnabled(e.target.checked)}
                sx={{ "& .MuiSwitch-switchBase.Mui-checked": { color: BURGUNDY }, "& .MuiSwitch-switchBase.Mui-checked + .MuiSwitch-track": { bgcolor: BURGUNDY } }}
              />
            }
            label={<Typography variant="body2" fontWeight={600}>Enable CC Bill Pay</Typography>}
          />
          <TextField
            select
            size="small"
            label="Active BBPS Vendor"
            value={activeVendorCode}
            onChange={(e) => handleActiveVendorChange(e.target.value)}
            sx={{ minWidth: 220, bgcolor: "#FFFFFF", flex: 1 }}
          >
            <MenuItem value="">Auto-select active vendor</MenuItem>
            {dynamicVendors.map((v) => (
              <MenuItem key={v.vendor_code} value={v.vendor_code}>
                {v.vendor_name} ({v.vendor_code}) {v.is_active ? "" : "[Disabled]"}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            select
            size="small"
            label="Calc Method"
            value={calcMethod}
            onChange={(e) => setCalcMethod(e.target.value)}
            sx={{ minWidth: 185, bgcolor: "#FFFFFF" }}
          >
            <MenuItem value="PERCENT_PLUS_FIXED">MDR % + Fixed</MenuItem>
            <MenuItem value="PERCENT_ONLY">MDR % Only</MenuItem>
            <MenuItem value="FIXED_ONLY">Fixed Only</MenuItem>
          </TextField>
          <Button
            variant="contained"
            disabled={savingConfig}
            startIcon={<SaveRoundedIcon fontSize="small" />}
            onClick={onSaveServiceConfig}
            sx={{ ...compactBtnSx, bgcolor: BURGUNDY, "&:hover": { bgcolor: "#85072F" } }}
          >
            {savingConfig ? "Saving..." : "Save Service"}
          </Button>
        </Stack>
      </Paper>

      {/* Search & Filter Row + Add New Vendor */}
      <Stack
        direction="row"
        flexWrap="wrap"
        gap={1.25}
        alignItems="center"
        sx={{ mb: 1.5 }}
      >
        <TextField
          size="small"
          label="Search Vendor / Service"
          value={search}
          onChange={(e) => { setSearch(e.target.value); setPage(0); }}
          sx={{ minWidth: 180, flex: "1 1 180px" }}
        />
        <TextField
          select
          size="small"
          label="Vendor"
          value={vendorFilter}
          onChange={(e) => { setVendorFilter(e.target.value); setPage(0); }}
          sx={{ minWidth: 165, flex: "1 1 165px" }}
        >
          <MenuItem value="">All Vendors</MenuItem>
          {dynamicVendors.map((v) => (
            <MenuItem key={v.vendor_ref_id} value={String(v.vendor_ref_id)}>
              {v.vendor_name} ({v.vendor_code})
            </MenuItem>
          ))}
        </TextField>
        <TextField
          select
          size="small"
          label="Service"
          value={serviceFilter}
          onChange={(e) => { setServiceFilter(e.target.value); setPage(0); }}
          sx={{ minWidth: 155, flex: "1 1 155px" }}
        >
          <MenuItem value="">CC-Bill-Pay</MenuItem>
          {services.map((s) => (
            <MenuItem key={s.service_ref_id} value={String(s.service_ref_id)}>
              {s.service_code === "CC_BILL_PAY" ? "CC-Bill-Pay" : s.service_name}
            </MenuItem>
          ))}
        </TextField>
        <TextField
          size="small"
          type="number"
          label="Txn Amt (₹)"
          value={sampleAmount}
          onChange={(e) => setSampleAmount(e.target.value)}
          inputProps={{ min: 1, step: "100" }}
          sx={{ width: 115 }}
        />
        <Tooltip title="Toggle configuration audit log">
          <Button
            variant="outlined"
            startIcon={<HistoryRoundedIcon fontSize="small" />}
            onClick={() => setShowHistory((p) => !p)}
            sx={{ ...compactBtnSx, borderColor: BORDER, color: "#0F172A" }}
          >
            {showHistory ? "Hide History" : "History"}
          </Button>
        </Tooltip>
        <Button
          variant="contained"
          startIcon={<AddRoundedIcon fontSize="small" />}
          onClick={openAddVendor}
          sx={{ ...compactBtnSx, bgcolor: BURGUNDY, "&:hover": { bgcolor: "#85072F" } }}
        >
          Add New Vendor
        </Button>
      </Stack>

      {/* Compact Inline Vendor Registration Form */}
      <Collapse in={showVendorForm}>
        <Paper
          variant="outlined"
          component="form"
          onSubmit={handleSaveNewVendor}
          sx={{ p: 1.5, mb: 1.5, borderRadius: 1.5, bgcolor: LIGHT_BG, borderColor: BURGUNDY }}
        >
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
            <Typography variant="subtitle2" fontWeight={700} color={BURGUNDY}>
              {editingVendorMode ? "Edit BBPS Vendor" : "Register New BBPS Vendor"}
            </Typography>
          </Stack>
          <Grid container spacing={1.25} alignItems="center">
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField fullWidth size="small" required label="Vendor Name" value={vName} onChange={(e) => setVName(e.target.value)} sx={{ bgcolor: "#FFFFFF" }} />
            </Grid>
            <Grid size={{ xs: 12, sm: 2 }}>
              <TextField fullWidth size="small" required label="Vendor Code" value={vCode} onChange={(e) => setVCode(e.target.value.toUpperCase())} disabled={editingVendorMode} sx={{ bgcolor: "#FFFFFF" }} />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField fullWidth size="small" required label="API / Integration URL" value={vBaseUrl} onChange={(e) => setVBaseUrl(e.target.value)} sx={{ bgcolor: "#FFFFFF" }} />
            </Grid>
            <Grid size={{ xs: 6, sm: 2 }}>
              <TextField fullWidth size="small" label="AuthorisedKey" value={vAuthKey} onChange={(e) => setVAuthKey(e.target.value)} sx={{ bgcolor: "#FFFFFF" }} />
            </Grid>
            <Grid size={{ xs: 6, sm: 2 }}>
              <TextField fullWidth size="small" label="tokenKey" value={vTokenKey} onChange={(e) => setVTokenKey(e.target.value)} sx={{ bgcolor: "#FFFFFF" }} />
            </Grid>
            <Grid size={{ xs: 6, sm: 2 }}>
              <TextField fullWidth size="small" type="number" label="Priority" value={vPriority} onChange={(e) => setVPriority(e.target.value)} inputProps={{ min: 1 }} sx={{ bgcolor: "#FFFFFF" }} />
            </Grid>
            <Grid size={{ xs: 6, sm: 2 }}>
              <TextField select fullWidth size="small" label="Status" value={vEnabled ? "ENABLED" : "DISABLED"} onChange={(e) => setVEnabled(e.target.value === "ENABLED")} sx={{ bgcolor: "#FFFFFF" }}>
                <MenuItem value="ENABLED">Enabled</MenuItem>
                <MenuItem value="DISABLED">Disabled</MenuItem>
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 8 }}>
              <Stack direction="row" spacing={1} justifyContent="flex-end">
                <Button type="button" variant="outlined" color="inherit" onClick={() => setShowVendorForm(false)} sx={compactBtnSx}>
                  Cancel
                </Button>
                <Button type="submit" variant="contained" disabled={savingVendor} sx={{ ...compactBtnSx, bgcolor: BURGUNDY, "&:hover": { bgcolor: "#85072F" } }}>
                  {savingVendor ? "Saving..." : "Save Vendor"}
                </Button>
              </Stack>
            </Grid>
          </Grid>
        </Paper>
      </Collapse>

      {/* Mandatory Single Table Format */}
      <TableContainer component={Paper} variant="outlined" sx={{ overflowX: "auto", borderColor: BORDER }}>
        <Table size="small" sx={{ minWidth: 1020, "& .MuiTableCell-root": { py: 0.75, px: 1.25 } }}>
          <TableHead>
            <TableRow sx={{ bgcolor: LIGHT_BG }}>
              <TableCell sx={{ fontWeight: 700 }}>Vendor</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Service</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Type</TableCell>
              <TableCell sx={{ fontWeight: 700 }} align="right">Rate</TableCell>
              <TableCell sx={{ fontWeight: 700 }} align="right">VGST</TableCell>
              <TableCell sx={{ fontWeight: 700 }} align="right">Vtotal</TableCell>
              <TableCell sx={{ fontWeight: 700 }} align="right">CMP MDR</TableCell>
              <TableCell sx={{ fontWeight: 700 }} align="right">CGST</TableCell>
              <TableCell sx={{ fontWeight: 700 }} align="right">Ctotal</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
              <TableCell sx={{ fontWeight: 700 }} align="right">Actions</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {loading ? (
              <TableRow>
                <TableCell colSpan={11} align="center" sx={{ py: 3 }}>
                  <CircularProgress size={22} sx={{ color: BURGUNDY }} />
                </TableCell>
              </TableRow>
            ) : pagedRows.length === 0 ? (
              <TableRow>
                <TableCell colSpan={11} align="center" sx={{ py: 3 }}>
                  No MDR configurations found.
                </TableCell>
              </TableRow>
            ) : (
              pagedRows.map((row) => {
                const isEditing = editingKey === row.row_key && draft !== null;
                return (
                  <TableRow key={row.row_key} hover selected={isEditing}>
                    <TableCell sx={{ fontWeight: 600 }}>
                      {row.vendor_name}
                      <Typography variant="caption" display="block" color="text.secondary">
                        {row.vendor_code}
                      </Typography>
                    </TableCell>
                    <TableCell>{row.service_name}</TableCell>
                    <TableCell>
                      {isEditing ? (
                        <TextField
                          select
                          size="small"
                          value={draft.charge_type}
                          onChange={(e) => setDraft({ ...draft, charge_type: e.target.value as "FIXED" | "PERCENTAGE" })}
                          sx={{ minWidth: 105 }}
                        >
                          <MenuItem value="FIXED">Fixed</MenuItem>
                          <MenuItem value="PERCENTAGE">Percentage</MenuItem>
                        </TextField>
                      ) : row.charge_type === "PERCENTAGE" ? "Percentage" : "Fixed"}
                    </TableCell>
                    <TableCell align="right">
                      {isEditing ? (
                        <TextField
                          size="small"
                          type="number"
                          value={draft.rate}
                          onChange={(e) => setDraft({ ...draft, rate: e.target.value })}
                          inputProps={{ min: 0, step: "0.01" }}
                          sx={{ width: 82 }}
                        />
                      ) : row.charge_type === "PERCENTAGE" ? `${Number(row.rate || 0).toFixed(2)}%` : fmtCurrency(row.rate)}
                    </TableCell>
                    <TableCell align="right">
                      {isEditing ? (
                        <Stack spacing={0.25} alignItems="flex-end">
                          <TextField
                            size="small"
                            type="number"
                            value={draft.vgst_rate}
                            onChange={(e) => setDraft({ ...draft, vgst_rate: e.target.value })}
                            inputProps={{ min: 0, max: 100, step: "0.01" }}
                            sx={{ width: 72 }}
                          />
                          <Typography variant="caption" color="text.secondary">{fmtCurrency(liveCalc?.vgst)}</Typography>
                        </Stack>
                      ) : (
                        <>
                          {fmtCurrency(row.vgst)}
                          <Typography variant="caption" display="block" color="text.secondary">
                            ({Number(row.vgst_rate || 0).toFixed(2)}%)
                          </Typography>
                        </>
                      )}
                    </TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>
                      {isEditing ? fmtCurrency(liveCalc?.vtotal) : fmtCurrency(row.vtotal)}
                    </TableCell>
                    <TableCell align="right">
                      {isEditing ? (
                        <TextField
                          size="small"
                          type="number"
                          value={draft.cmp_mdr}
                          onChange={(e) => setDraft({ ...draft, cmp_mdr: e.target.value })}
                          inputProps={{ min: 0, step: "0.01" }}
                          sx={{ width: 82 }}
                        />
                      ) : row.charge_type === "PERCENTAGE" ? `${Number(row.cmp_mdr || 0).toFixed(2)}%` : fmtCurrency(row.cmp_mdr)}
                    </TableCell>
                    <TableCell align="right">
                      {isEditing ? (
                        <Stack spacing={0.25} alignItems="flex-end">
                          <TextField
                            size="small"
                            type="number"
                            value={draft.cgst_rate}
                            onChange={(e) => setDraft({ ...draft, cgst_rate: e.target.value })}
                            inputProps={{ min: 0, max: 100, step: "0.01" }}
                            sx={{ width: 72 }}
                          />
                          <Typography variant="caption" color="text.secondary">{fmtCurrency(liveCalc?.cgst)}</Typography>
                        </Stack>
                      ) : (
                        <>
                          {fmtCurrency(row.cgst)}
                          <Typography variant="caption" display="block" color="text.secondary">
                            ({Number(row.cgst_rate || 0).toFixed(2)}%)
                          </Typography>
                        </>
                      )}
                    </TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>
                      {isEditing ? fmtCurrency(liveCalc?.ctotal) : fmtCurrency(row.ctotal)}
                    </TableCell>
                    <TableCell>
                      {isEditing ? (
                        <TextField
                          select
                          size="small"
                          value={draft.is_enabled ? "ENABLED" : "DISABLED"}
                          onChange={(e) => setDraft({ ...draft, is_enabled: e.target.value === "ENABLED" })}
                          sx={{ minWidth: 98 }}
                        >
                          <MenuItem value="ENABLED">Enabled</MenuItem>
                          <MenuItem value="DISABLED">Disabled</MenuItem>
                        </TextField>
                      ) : (
                        <Chip size="small" label={row.is_enabled ? "Enabled" : "Disabled"} color={row.is_enabled ? "success" : "default"} />
                      )}
                    </TableCell>
                    <TableCell align="right">
                      {isEditing ? (
                        <Stack direction="row" spacing={0.75} justifyContent="flex-end">
                          <Button
                            size="small"
                            variant="contained"
                            disabled={savingRow}
                            onClick={() => handleInlineUpdate(row)}
                            sx={{ height: 32, px: 1.25, textTransform: "none", bgcolor: BURGUNDY, "&:hover": { bgcolor: "#85072F" } }}
                          >
                            {savingRow ? "..." : "Update"}
                          </Button>
                          <Button
                            size="small"
                            variant="outlined"
                            color="inherit"
                            disabled={savingRow}
                            onClick={cancelEdit}
                            sx={{ height: 32, px: 1.25, textTransform: "none" }}
                          >
                            Cancel
                          </Button>
                        </Stack>
                      ) : (
                        <Button
                          size="small"
                          variant="outlined"
                          disabled={editingKey !== null}
                          onClick={() => startEdit(row)}
                          sx={{ height: 32, px: 1.5, textTransform: "none", borderColor: BURGUNDY, color: BURGUNDY }}
                        >
                          Edit
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </TableContainer>

      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} sx={{ mt: 1 }}>
        <Typography variant="caption" color="text.secondary">
          Retailer debit = Transaction Amount + Near4You Charge + Applicable GST. Vendor and Company MDR are internal accounting values.
        </Typography>
        <TablePagination
          component="div"
          count={rows.length}
          page={page}
          onPageChange={(_, p) => setPage(p)}
          rowsPerPage={rowsPerPage}
          onRowsPerPageChange={(e) => { setRowsPerPage(parseInt(e.target.value, 10)); setPage(0); }}
          rowsPerPageOptions={[5, 10, 25]}
        />
      </Stack>

      <Collapse in={showHistory}>
        <Paper variant="outlined" sx={{ mt: 1.5, p: 1.5, borderColor: BORDER }}>
          <Typography variant="subtitle2" fontWeight={700} gutterBottom>
            MDR Audit History
          </Typography>
          <TableContainer sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead>
                <TableRow sx={{ bgcolor: LIGHT_BG }}>
                  <TableCell>Scope</TableCell>
                  <TableCell>Action</TableCell>
                  <TableCell>Actor</TableCell>
                  <TableCell>Previous</TableCell>
                  <TableCell>Updated</TableCell>
                  <TableCell>Timestamp</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {historyItems.length === 0 ? (
                  <TableRow><TableCell colSpan={6} align="center">No history recorded.</TableCell></TableRow>
                ) : (
                  historyItems.map((h) => (
                    <TableRow key={h.ref_id}>
                      <TableCell><Chip size="small" label={h.charge_scope} /></TableCell>
                      <TableCell>{h.action}</TableCell>
                      <TableCell>{h.actor_email || "-"}</TableCell>
                      <TableCell sx={{ fontSize: 12 }}>
                        {h.previous_snapshot ? `${h.previous_snapshot.charge_type} ${h.previous_snapshot.charge_value} (${h.previous_snapshot.gst_rate}%)` : "-"}
                      </TableCell>
                      <TableCell sx={{ fontSize: 12 }}>
                        {h.new_snapshot ? `${h.new_snapshot.charge_type} ${h.new_snapshot.charge_value} (${h.new_snapshot.gst_rate}%)` : "-"}
                      </TableCell>
                      <TableCell sx={{ fontSize: 12 }}>{h.created_at ? new Date(h.created_at).toLocaleString() : "-"}</TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </Paper>
      </Collapse>
    </Box>
  );
}
