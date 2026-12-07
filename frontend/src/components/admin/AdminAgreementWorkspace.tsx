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
  TablePagination,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import UploadFileRoundedIcon from "@mui/icons-material/UploadFileRounded";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import CancelRoundedIcon from "@mui/icons-material/CancelRounded";
import HistoryRoundedIcon from "@mui/icons-material/HistoryRounded";
import VisibilityRoundedIcon from "@mui/icons-material/VisibilityRounded";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import LockRoundedIcon from "@mui/icons-material/LockRounded";
import apiClient from "@/lib/api";

export type AdminAgreementTab = "signed" | "template" | "logo" | "director-signature" | "versions";

const TAB_INDEX: Record<AdminAgreementTab, number> = {
  signed: 0,
  template: 1,
  logo: 2,
  "director-signature": 3,
  versions: 4,
};

const BURGUNDY = "#A20A3A";

function AuthImage({ url, alt, height = 64 }: { url: string; alt: string; height?: number }) {
  const [src, setSrc] = useState<string>("");
  useEffect(() => {
    let active = true;
    let objUrl = "";
    apiClient
      .get(url, { responseType: "blob" })
      .then((res) => {
        if (!active) return;
        objUrl = URL.createObjectURL(res.data);
        setSrc(objUrl);
      })
      .catch(() => {});
    return () => {
      active = false;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [url]);
  if (!src) return <Typography variant="caption" color="text.secondary">No preview</Typography>;
  return <img src={src} alt={alt} style={{ maxHeight: height, maxWidth: "100%", objectFit: "contain" }} />;
}

export default function AdminAgreementWorkspace({ initialTab = "signed" }: { initialTab?: AdminAgreementTab }) {
  const [tab, setTab] = useState<number>(TAB_INDEX[initialTab] ?? 0);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [loading, setLoading] = useState(false);

  // Data
  const [agreements, setAgreements] = useState<any[]>([]);
  const [assets, setAssets] = useState<any[]>([]);
  const [versions, setVersions] = useState<any[]>([]);

  // Filters & Pagination for Signed Agreements
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(10);

  // Modals
  const [viewAgr, setViewAgr] = useState<any | null>(null);
  const [auditLogs, setAuditLogs] = useState<any[] | null>(null);
  const [rejectTarget, setRejectTarget] = useState<any | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [downloadTarget, setDownloadTarget] = useState<any | null>(null);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [viewVersion, setViewVersion] = useState<any | null>(null);

  // Logo Upload State
  const [logoFile, setLogoFile] = useState<File | null>(null);
  const [uploadingLogo, setUploadingLogo] = useState(false);

  // Director Signature State
  const [dirName, setDirName] = useState("");
  const [dirDesig, setDirDesig] = useState("Director");
  const [dirEffFrom, setDirEffFrom] = useState("");
  const [dirEffTo, setDirEffTo] = useState("");
  const [dirFile, setDirFile] = useState<File | null>(null);
  const [uploadingDir, setUploadingDir] = useState(false);

  // New Template Version State
  const [verNum, setVerNum] = useState("");
  const [verTitle, setVerTitle] = useState("Retail Partner Agreement");
  const [verContent, setVerContent] = useState("");
  const [verEffDate, setVerEffDate] = useState("");
  const [verFile, setVerFile] = useState<File | null>(null);
  const [verPublish, setVerPublish] = useState(true);
  const [savingVer, setSavingVer] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      setLoading(true);
      const params: Record<string, string> = {};
      if (search.trim()) params.search = search.trim();
      if (statusFilter !== "ALL") params.status = statusFilter;
      if (dateFrom) params.date_from = dateFrom;
      if (dateTo) params.date_to = dateTo;

      const [agrRes, assetRes, verRes] = await Promise.all([
        apiClient.get("/api/v1/admin/agreements/list", { params }),
        apiClient.get("/api/v1/admin/agreements/assets"),
        apiClient.get("/api/v1/admin/agreements/versions"),
      ]);
      setAgreements(agrRes.data?.items || []);
      setAssets(assetRes.data?.items || []);
      setVersions(verRes.data?.items || []);
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to load agreements." });
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, dateFrom, dateTo]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const logos = useMemo(() => assets.filter((a) => a.asset_type === "LOGO"), [assets]);
  const dirSigs = useMemo(() => assets.filter((a) => a.asset_type === "DIRECTOR_SIGNATURE"), [assets]);

  const handleUploadLogo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!logoFile) return;
    try {
      setUploadingLogo(true);
      const fd = new FormData();
      fd.append("file", logoFile);
      await apiClient.post("/api/v1/admin/agreements/assets/logo", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setFeedback({ type: "success", text: "Company logo uploaded and activated." });
      setLogoFile(null);
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Logo upload failed." });
    } finally {
      setUploadingLogo(false);
    }
  };

  const handleUploadDirectorSig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dirFile || !dirName.trim() || !dirDesig.trim()) return;
    try {
      setUploadingDir(true);
      const fd = new FormData();
      fd.append("file", dirFile);
      fd.append("director_name", dirName.trim());
      fd.append("director_designation", dirDesig.trim());
      if (dirEffFrom) fd.append("effective_from", dirEffFrom);
      if (dirEffTo) fd.append("effective_to", dirEffTo);
      await apiClient.post("/api/v1/admin/agreements/assets/director-signature", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setFeedback({ type: "success", text: "Authorized director signature uploaded and activated." });
      setDirFile(null);
      setDirName("");
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Director signature upload failed." });
    } finally {
      setUploadingDir(false);
    }
  };

  const handleToggleAsset = async (assetRefId: number, active: boolean) => {
    try {
      await apiClient.patch(`/api/v1/admin/agreements/assets/${assetRefId}/toggle`, { is_active: active });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Toggle failed." });
    }
  };

  const handleToggleVersion = async (versionRefId: number, active: boolean) => {
    try {
      await apiClient.patch(`/api/v1/admin/agreements/versions/${versionRefId}/toggle`, { is_active: active });
      setFeedback({ type: "success", text: `Agreement version ${active ? "activated" : "deactivated"}.` });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Version toggle failed." });
    }
  };

  const handleCreateVersion = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setSavingVer(true);
      const fd = new FormData();
      fd.append("version_number", verNum.trim());
      fd.append("title", verTitle.trim());
      if (verContent.trim()) fd.append("content_text", verContent.trim());
      if (verEffDate) fd.append("effective_date", verEffDate);
      fd.append("publish_now", String(verPublish));
      if (verFile) fd.append("file", verFile);
      await apiClient.post("/api/v1/admin/agreements/versions", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setFeedback({ type: "success", text: `Agreement version v${verNum} saved.` });
      setVerNum("");
      setVerContent("");
      setVerFile(null);
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to create agreement version." });
    } finally {
      setSavingVer(false);
    }
  };

  const handlePublishVersion = async (verRefId: number) => {
    try {
      await apiClient.post(`/api/v1/admin/agreements/versions/${verRefId}/publish`);
      setFeedback({ type: "success", text: "Agreement version published." });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Publish failed." });
    }
  };

  const handleApprove = async (agr: any) => {
    try {
      await apiClient.post(`/api/v1/admin/agreements/${agr.ref_id}/approve`);
      setFeedback({ type: "success", text: `Agreement ${agr.agreement_reference} approved, countersigned, and PDF finalized.` });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Approval failed." });
    }
  };

  const handleReject = async () => {
    if (!rejectTarget || !rejectReason.trim()) return;
    try {
      await apiClient.post(`/api/v1/admin/agreements/${rejectTarget.ref_id}/reject`, { reason: rejectReason.trim() });
      setFeedback({ type: "success", text: `Agreement ${rejectTarget.agreement_reference} rejected.` });
      setRejectTarget(null);
      setRejectReason("");
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Rejection failed." });
    }
  };

  const safePart = (val: unknown, fallback: string) => {
    const cleaned = String(val ?? "")
      .trim()
      .replace(/[^A-Za-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
    return (cleaned || fallback).slice(0, 48);
  };

  const buildAdminDownloadFilename = (agr: any) => {
    const rName = safePart(agr?.retailer_name || agr?.shop_name, "Retailer");
    const rId = safePart(agr?.retailer_id, "ID");
    const aRef = safePart(agr?.agreement_reference, "Agreement");
    return `Retailer_Agreement_${rName}_${rId}_${aRef}_Signed.pdf`;
  };

  const extractBlobError = async (err: any, fallback: string): Promise<string> => {
    const dataBlob = err?.response?.data;
    if (dataBlob instanceof Blob) {
      try {
        const txt = await dataBlob.text();
        const parsed = JSON.parse(txt);
        if (parsed?.detail) return String(parsed.detail);
      } catch {
        // ignore parse error
      }
    } else if (err?.response?.data?.detail) {
      return String(err.response.data.detail);
    }
    return fallback;
  };

  const handleDownloadPdf = async (agr: any) => {
    try {
      setDownloadingPdf(true);
      const res = await apiClient.get(`/api/v1/admin/agreements/${agr.ref_id}/download`, { responseType: "blob" });
      const cd: string = res.headers?.["content-disposition"] || "";
      const match = cd.match(/filename="?([^"]+)"?/i);
      const resolvedName = match?.[1] || buildAdminDownloadFilename(agr);
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = resolvedName;
      a.click();
      URL.revokeObjectURL(url);
      setDownloadTarget(null);
    } catch (err: any) {
      const msg = await extractBlobError(err, "PDF download failed.");
      setFeedback({ type: "error", text: msg });
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleViewDetail = async (agr: any) => {
    try {
      const res = await apiClient.get(`/api/v1/admin/agreements/${agr.ref_id}`);
      setViewAgr(res.data?.item || agr);
    } catch {
      setViewAgr(agr);
    }
  };

  const handleViewAudit = async (agr: any) => {
    try {
      const res = await apiClient.get(`/api/v1/admin/agreements/${agr.ref_id}/audit`);
      setAuditLogs(res.data?.items || []);
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to load audit logs." });
    }
  };

  const pagedAgreements = useMemo(
    () => agreements.slice(page * rowsPerPage, page * rowsPerPage + rowsPerPage),
    [agreements, page, rowsPerPage]
  );

  return (
    <Box sx={{ p: { xs: 1.5, md: 2.5 }, maxWidth: 1400, mx: "auto" }}>
      <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 2 }}>
        <Box>
          <Typography variant="h6" fontWeight={700}>
            Company Agreement Management
          </Typography>
          <Typography variant="caption" color="text.secondary">
            Manage agreement templates, company logo, director countersignature, versions, and executed retailer PDFs.
          </Typography>
        </Box>
        <Button size="small" variant="outlined" startIcon={<RefreshRoundedIcon />} onClick={loadAll} sx={{ borderColor: BURGUNDY, color: BURGUNDY }}>
          Refresh
        </Button>
      </Stack>

      {feedback && (
        <Alert severity={feedback.type} sx={{ mb: 2 }} onClose={() => setFeedback(null)}>
          {feedback.text}
        </Alert>
      )}

      <Paper variant="outlined" sx={{ borderRadius: 2 }}>
        <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto" sx={{ px: 2, borderBottom: "1px solid #e2e8f0" }}>
          <Tab label="Signed Agreements" />
          <Tab label="Agreement Template" />
          <Tab label="Company Logo" />
          <Tab label="Director Signature" />
          <Tab label="Agreement Versions" />
        </Tabs>

        {/* Tab 0: Signed Agreements Dashboard */}
        {tab === 0 && (
          <Box sx={{ p: 2 }}>
            <Grid container spacing={1.5} sx={{ mb: 2 }}>
              <Grid size={{ xs: 12, sm: 3 }}>
                <TextField fullWidth size="small" label="Search Retailer ID / Agreement Ref" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} />
              </Grid>
              <Grid size={{ xs: 12, sm: 3 }}>
                <TextField select fullWidth size="small" label="Status" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(0); }}>
                  <MenuItem value="ALL">All Statuses</MenuItem>
                  <MenuItem value="DRAFT">Draft</MenuItem>
                  <MenuItem value="PENDING_RETAILER_SIGNATURE">Pending Retailer Signature</MenuItem>
                  <MenuItem value="RETAILER_SIGNED">Retailer Signed</MenuItem>
                  <MenuItem value="PENDING_COMPANY_APPROVAL">Pending Company Approval</MenuItem>
                  <MenuItem value="COMPANY_APPROVED">Company Approved</MenuItem>
                  <MenuItem value="FULLY_EXECUTED">Fully Executed</MenuItem>
                  <MenuItem value="REJECTED">Rejected</MenuItem>
                  <MenuItem value="SUPERSEDED">Superseded</MenuItem>
                </TextField>
              </Grid>
              <Grid size={{ xs: 6, sm: 2.5 }}>
                <TextField fullWidth size="small" type="date" label="From" InputLabelProps={{ shrink: true }} value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
              </Grid>
              <Grid size={{ xs: 6, sm: 2.5 }}>
                <TextField fullWidth size="small" type="date" label="To" InputLabelProps={{ shrink: true }} value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
              </Grid>
            </Grid>

            <TableContainer sx={{ overflowX: "auto" }}>
              <Table size="small" sx={{ minWidth: 960 }}>
                <TableHead>
                  <TableRow sx={{ bgcolor: "#FAF8F9" }}>
                    <TableCell sx={{ fontWeight: 700 }}>Retailer</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Company</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Agreement Version</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Retailer Signed</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Company Signed</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
                    <TableCell sx={{ fontWeight: 700 }} align="right">Actions</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {loading ? (
                    <TableRow><TableCell colSpan={7} align="center" sx={{ py: 3 }}><CircularProgress size={22} /></TableCell></TableRow>
                  ) : pagedAgreements.length === 0 ? (
                    <TableRow><TableCell colSpan={7} align="center" sx={{ py: 3 }}>No retailer agreements found.</TableCell></TableRow>
                  ) : (
                    pagedAgreements.map((a) => (
                      <TableRow key={a.ref_id} hover>
                        <TableCell>
                          <Typography variant="body2" fontWeight={600}>{a.retailer_snapshot?.retailer_name || "-"}</Typography>
                          <Typography variant="caption" color="text.secondary">{a.retailer_snapshot?.retailer_id} · {a.agreement_reference}</Typography>
                        </TableCell>
                        <TableCell>{a.retailer_snapshot?.company_name || `Company #${a.cmp_ref_id}`}</TableCell>
                        <TableCell>v{a.version_number}</TableCell>
                        <TableCell>{a.retailer_signed_ist || "-"}</TableCell>
                        <TableCell>{a.company_signed_ist || "-"}</TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={a.status}
                            color={a.status === "FULLY_EXECUTED" ? "success" : a.status === "REJECTED" ? "error" : "warning"}
                          />
                        </TableCell>
                        <TableCell align="right">
                          <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                            <Button size="small" onClick={() => handleViewDetail(a)} startIcon={<VisibilityRoundedIcon fontSize="small" />}>View</Button>
                            <Button size="small" onClick={() => setDownloadTarget(a)} startIcon={<DownloadRoundedIcon fontSize="small" />}>PDF</Button>
                            {a.status === "PENDING_COMPANY_APPROVAL" && (
                              <>
                                <Button size="small" color="success" variant="contained" onClick={() => handleApprove(a)} startIcon={<CheckCircleRoundedIcon fontSize="small" />}>Approve</Button>
                                <Button size="small" color="error" variant="outlined" onClick={() => setRejectTarget(a)} startIcon={<CancelRoundedIcon fontSize="small" />}>Reject</Button>
                              </>
                            )}
                            <Button size="small" onClick={() => handleViewAudit(a)} startIcon={<HistoryRoundedIcon fontSize="small" />}>Audit</Button>
                          </Stack>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TableContainer>
            <TablePagination
              component="div"
              count={agreements.length}
              page={page}
              onPageChange={(_, p) => setPage(p)}
              rowsPerPage={rowsPerPage}
              onRowsPerPageChange={(e) => { setRowsPerPage(parseInt(e.target.value, 10)); setPage(0); }}
            />
          </Box>
        )}

        {/* Tab 1: Agreement Template */}
        {tab === 1 && (
          <Box sx={{ p: 2.5 }}>
            <Alert severity="warning" sx={{ mb: 2 }}>
              <strong>Legal Review Gate (Required Before Publishing):</strong> YES Bank and BC Agent sections have been removed while preserving applicable Retail Partner clauses verbatim. Please have authorized legal personnel review: (1) outdated date (<code>April 14 2017</code>), (2) conflicting company PIN codes (<code>600 228</code> vs <code>600 258</code>) and Mumbai jurisdiction vs Chennai office, (3) the IT Act 2000 electronic-record statement (&ldquo;does not require any physical or digital signatures&rdquo;) vs the digital signing workflow, and (4) legal approval of uploaded signature images &amp; PAN-based PDF password protection.
            </Alert>
            <Card variant="outlined">
              <CardContent>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                  Upload / Create New Agreement Template Version
                </Typography>
                <Box component="form" onSubmit={handleCreateVersion}>
                  <Grid container spacing={2} sx={{ mt: 0.5 }}>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField fullWidth size="small" required label="Version Number (e.g. 2.0)" value={verNum} onChange={(e) => setVerNum(e.target.value)} />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 5 }}>
                      <TextField fullWidth size="small" required label="Agreement Title" value={verTitle} onChange={(e) => setVerTitle(e.target.value)} />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <TextField fullWidth size="small" type="date" label="Effective Date" InputLabelProps={{ shrink: true }} value={verEffDate} onChange={(e) => setVerEffDate(e.target.value)} />
                    </Grid>
                    <Grid size={{ xs: 12 }}>
                      <Button component="label" variant="outlined" startIcon={<UploadFileRoundedIcon />}>
                        {verFile ? verFile.name : "Upload DOCX / PDF / TXT (optional)"}
                        <input type="file" hidden accept=".txt,.docx,.pdf" onChange={(e) => setVerFile(e.target.files?.[0] || null)} />
                      </Button>
                    </Grid>
                    <Grid size={{ xs: 12 }}>
                      <TextField
                        fullWidth
                        multiline
                        minRows={8}
                        label="Agreement Content Text (leave blank if uploading .txt or .docx)"
                        value={verContent}
                        onChange={(e) => setVerContent(e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12 }}>
                      <Stack direction="row" justifyContent="space-between" alignItems="center">
                        <FormControlLabel control={<Switch checked={verPublish} onChange={(e) => setVerPublish(e.target.checked)} />} label="Publish immediately as active version" />
                        <Button type="submit" variant="contained" disabled={savingVer} sx={{ bgcolor: BURGUNDY }}>
                          {savingVer ? "Saving..." : "Save Agreement Version"}
                        </Button>
                      </Stack>
                    </Grid>
                  </Grid>
                </Box>
              </CardContent>
            </Card>
          </Box>
        )}

        {/* Tab 2: Company Logo */}
        {tab === 2 && (
          <Box sx={{ p: 2.5 }}>
            <Grid container spacing={2.5}>
              <Grid size={{ xs: 12, md: 5 }}>
                <Card variant="outlined">
                  <CardContent>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                      Upload / Replace Company Logo
                    </Typography>
                    <Box component="form" onSubmit={handleUploadLogo}>
                      <Stack spacing={2} sx={{ mt: 1 }}>
                        <Button component="label" variant="outlined" startIcon={<UploadFileRoundedIcon />}>
                          {logoFile ? logoFile.name : "Select Logo (PNG / JPG / WEBP, max 2MB)"}
                          <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => setLogoFile(e.target.files?.[0] || null)} />
                        </Button>
                        <Button type="submit" variant="contained" disabled={!logoFile || uploadingLogo} sx={{ bgcolor: BURGUNDY }}>
                          {uploadingLogo ? "Uploading..." : "Upload & Activate Logo"}
                        </Button>
                      </Stack>
                    </Box>
                  </CardContent>
                </Card>
              </Grid>
              <Grid size={{ xs: 12, md: 7 }}>
                <TableContainer component={Paper} variant="outlined">
                  <Table size="small">
                    <TableHead>
                      <TableRow sx={{ bgcolor: "#FAF8F9" }}>
                        <TableCell>Preview</TableCell>
                        <TableCell>File Name</TableCell>
                        <TableCell>Status</TableCell>
                        <TableCell align="right">Active</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {logos.map((l) => (
                        <TableRow key={l.ref_id}>
                          <TableCell><AuthImage url={`/api/v1/admin/agreements/assets/${l.ref_id}/preview`} alt={l.file_name} height={42} /></TableCell>
                          <TableCell>{l.file_name}</TableCell>
                          <TableCell><Chip size="small" label={l.status} color={l.is_active ? "success" : "default"} /></TableCell>
                          <TableCell align="right"><Switch checked={l.is_active} onChange={(e) => handleToggleAsset(l.ref_id, e.target.checked)} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Grid>
            </Grid>
          </Box>
        )}

        {/* Tab 3: Director Signature */}
        {tab === 3 && (
          <Box sx={{ p: 2.5 }}>
            <Grid container spacing={2.5}>
              <Grid size={{ xs: 12, md: 5 }}>
                <Card variant="outlined">
                  <CardContent>
                    <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                      Upload Authorized Director Signature
                    </Typography>
                    <Box component="form" onSubmit={handleUploadDirectorSig}>
                      <Stack spacing={1.5} sx={{ mt: 1 }}>
                        <TextField fullWidth size="small" required label="Director Name" value={dirName} onChange={(e) => setDirName(e.target.value)} />
                        <TextField fullWidth size="small" required label="Director Designation" value={dirDesig} onChange={(e) => setDirDesig(e.target.value)} />
                        <TextField fullWidth size="small" type="date" label="Effective From" InputLabelProps={{ shrink: true }} value={dirEffFrom} onChange={(e) => setDirEffFrom(e.target.value)} />
                        <TextField fullWidth size="small" type="date" label="Effective To" InputLabelProps={{ shrink: true }} value={dirEffTo} onChange={(e) => setDirEffTo(e.target.value)} />
                        <Button component="label" variant="outlined" startIcon={<UploadFileRoundedIcon />}>
                          {dirFile ? dirFile.name : "Select Signature Image (PNG / JPG)"}
                          <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => setDirFile(e.target.files?.[0] || null)} />
                        </Button>
                        <Button type="submit" variant="contained" disabled={!dirFile || uploadingDir} sx={{ bgcolor: BURGUNDY }}>
                          {uploadingDir ? "Uploading..." : "Save Director Signature"}
                        </Button>
                      </Stack>
                    </Box>
                  </CardContent>
                </Card>
              </Grid>
              <Grid size={{ xs: 12, md: 7 }}>
                <TableContainer component={Paper} variant="outlined">
                  <Table size="small">
                    <TableHead>
                      <TableRow sx={{ bgcolor: "#FAF8F9" }}>
                        <TableCell>Signature</TableCell>
                        <TableCell>Director</TableCell>
                        <TableCell>Designation</TableCell>
                        <TableCell>Status</TableCell>
                        <TableCell align="right">Active</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {dirSigs.map((s) => (
                        <TableRow key={s.ref_id}>
                          <TableCell><AuthImage url={`/api/v1/admin/agreements/assets/${s.ref_id}/preview`} alt={s.director_name || "Signature"} height={42} /></TableCell>
                          <TableCell sx={{ fontWeight: 600 }}>{s.director_name}</TableCell>
                          <TableCell>{s.director_designation}</TableCell>
                          <TableCell><Chip size="small" label={s.status} color={s.is_active ? "success" : "default"} /></TableCell>
                          <TableCell align="right"><Switch checked={s.is_active} onChange={(e) => handleToggleAsset(s.ref_id, e.target.checked)} /></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Grid>
            </Grid>
          </Box>
        )}

        {/* Tab 4: Agreement Versions */}
        {tab === 4 && (
          <Box sx={{ p: 2.5 }}>
            <TableContainer component={Paper} variant="outlined">
              <Table size="small">
                <TableHead>
                  <TableRow sx={{ bgcolor: "#FAF8F9" }}>
                    <TableCell>Version</TableCell>
                    <TableCell>Title</TableCell>
                    <TableCell>Source</TableCell>
                    <TableCell>Published</TableCell>
                    <TableCell>Active</TableCell>
                    <TableCell align="right">Actions</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {versions.map((v) => (
                    <TableRow key={v.ref_id}>
                      <TableCell sx={{ fontWeight: 700 }}>v{v.version_number}</TableCell>
                      <TableCell>{v.title}</TableCell>
                      <TableCell>{v.source_file_type}</TableCell>
                      <TableCell><Chip size="small" label={v.is_published ? "PUBLISHED" : "DRAFT"} color={v.is_published ? "success" : "default"} /></TableCell>
                      <TableCell>
                        <Stack direction="row" spacing={1} alignItems="center">
                          <Switch size="small" checked={Boolean(v.is_active)} onChange={(e) => handleToggleVersion(v.ref_id, e.target.checked)} />
                          <Chip size="small" label={v.is_active ? "ACTIVE" : "INACTIVE"} color={v.is_active ? "primary" : "default"} />
                        </Stack>
                      </TableCell>
                      <TableCell align="right">
                        <Stack direction="row" spacing={1} justifyContent="flex-end">
                          <Button size="small" onClick={() => setViewVersion(v)} startIcon={<VisibilityRoundedIcon fontSize="small" />}>
                            Preview
                          </Button>
                          {!v.is_active && (
                            <Button size="small" variant="contained" onClick={() => handlePublishVersion(v.ref_id)} sx={{ bgcolor: BURGUNDY }}>
                              Publish &amp; Activate
                            </Button>
                          )}
                        </Stack>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}
      </Paper>

      {/* View Agreement Modal */}
      <Dialog open={Boolean(viewAgr)} onClose={() => setViewAgr(null)} maxWidth="md" fullWidth>
        <DialogTitle>Agreement {viewAgr?.agreement_reference} (v{viewAgr?.version_number})</DialogTitle>
        <DialogContent dividers>
          {viewAgr && (
            <Stack spacing={2}>
              <Grid container spacing={2}>
                <Grid size={{ xs: 6 }}>
                  <Typography variant="subtitle2" fontWeight={700}>Retailer Signature</Typography>
                  <Typography variant="body2">{viewAgr.retailer_snapshot?.retailer_name} ({viewAgr.retailer_snapshot?.retailer_id})</Typography>
                  <Typography variant="caption" display="block">Signed: {viewAgr.retailer_signed_ist || "Pending"}</Typography>
                  <Box sx={{ mt: 1, p: 1, border: "1px solid #e2e8f0", borderRadius: 1 }}>
                    <AuthImage url={`/api/v1/admin/agreements/${viewAgr.ref_id}/signature/retailer`} alt="Retailer Signature" height={60} />
                  </Box>
                </Grid>
                <Grid size={{ xs: 6 }}>
                  <Typography variant="subtitle2" fontWeight={700}>Company Countersignature</Typography>
                  <Typography variant="body2">{viewAgr.director_name || "Pending Approval"} ({viewAgr.director_designation || "-"})</Typography>
                  <Typography variant="caption" display="block">Signed: {viewAgr.company_signed_ist || "Pending"}</Typography>
                  <Box sx={{ mt: 1, p: 1, border: "1px solid #e2e8f0", borderRadius: 1 }}>
                    {viewAgr.status === "FULLY_EXECUTED" ? (
                      <AuthImage url={`/api/v1/admin/agreements/${viewAgr.ref_id}/signature/company`} alt="Director Signature" height={60} />
                    ) : (
                      <Typography variant="caption" color="text.secondary">Awaiting Admin Approval</Typography>
                    )}
                  </Box>
                </Grid>
              </Grid>
              <Divider />
              <Box sx={{ maxHeight: 300, overflowY: "auto", whiteSpace: "pre-wrap", fontSize: 12, p: 1.5, bgcolor: "#FAF8F9", borderRadius: 1 }}>
                {viewAgr.agreement_content_snapshot}
              </Box>
            </Stack>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setViewAgr(null)}>Close</Button>
        </DialogActions>
      </Dialog>

      {/* Reject Modal */}
      <Dialog open={Boolean(rejectTarget)} onClose={() => setRejectTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Reject Agreement {rejectTarget?.agreement_reference}</DialogTitle>
        <DialogContent>
          <TextField fullWidth multiline minRows={3} sx={{ mt: 1 }} label="Rejection Reason" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRejectTarget(null)}>Cancel</Button>
          <Button color="error" variant="contained" onClick={handleReject}>Reject</Button>
        </DialogActions>
      </Dialog>

      {/* Audit History Modal */}
      <Dialog open={Boolean(auditLogs)} onClose={() => setAuditLogs(null)} maxWidth="md" fullWidth>
        <DialogTitle>Agreement Audit History</DialogTitle>
        <DialogContent dividers>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Action</TableCell>
                <TableCell>Actor</TableCell>
                <TableCell>Role</TableCell>
                <TableCell>IP</TableCell>
                <TableCell>Timestamp</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(auditLogs || []).map((l) => (
                <TableRow key={l.ref_id}>
                  <TableCell><Chip size="small" label={l.action} /></TableCell>
                  <TableCell>{l.actor_email}</TableCell>
                  <TableCell>{l.actor_role}</TableCell>
                  <TableCell>{l.ip_address || "-"}</TableCell>
                  <TableCell>{l.created_at ? new Date(l.created_at).toLocaleString() : "-"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </DialogContent>
        <DialogActions><Button onClick={() => setAuditLogs(null)}>Close</Button></DialogActions>
      </Dialog>

      {/* Preview Template Version Modal */}
      <Dialog open={Boolean(viewVersion)} onClose={() => setViewVersion(null)} maxWidth="md" fullWidth>
        <DialogTitle>
          {viewVersion?.title || "Agreement Template"} (v{viewVersion?.version_number})
        </DialogTitle>
        <DialogContent dividers>
          <Box sx={{ maxHeight: 460, overflowY: "auto", whiteSpace: "pre-wrap", fontSize: 13, lineHeight: 1.6, p: 1.5, bgcolor: "#FAF8F9", borderRadius: 1 }}>
            {viewVersion?.content_text || "No content available."}
          </Box>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setViewVersion(null)}>Close</Button>
        </DialogActions>
      </Dialog>

      {/* Download Confirmation Dialog */}
      <Dialog open={Boolean(downloadTarget)} onClose={() => !downloadingPdf && setDownloadTarget(null)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ display: "flex", alignItems: "center", gap: 1, fontWeight: 700 }}>
          <LockRoundedIcon sx={{ color: BURGUNDY }} />
          Download Your Signed Agreement
        </DialogTitle>
        <DialogContent dividers>
          <Alert severity="info" sx={{ mb: 2 }}>
            Your signed retailer agreement is password protected for security.
          </Alert>
          <Stack spacing={1.25}>
            <Box>
              <Typography variant="caption" color="text.secondary">
                Agreement Filename
              </Typography>
              <Typography variant="body2" fontWeight={600} sx={{ wordBreak: "break-all" }}>
                {downloadTarget ? buildAdminDownloadFilename(downloadTarget) : ""}
              </Typography>
            </Box>
            <Stack direction="row" spacing={3}>
              <Box>
                <Typography variant="caption" color="text.secondary">
                  Agreement Reference
                </Typography>
                <Typography variant="body2" fontWeight={600}>
                  {downloadTarget?.agreement_reference || "-"}
                </Typography>
              </Box>
              <Box>
                <Typography variant="caption" color="text.secondary">
                  Agreement Version
                </Typography>
                <Typography variant="body2" fontWeight={600}>
                  v{downloadTarget?.version_number || "1.0"}
                </Typography>
              </Box>
            </Stack>
            <Paper variant="outlined" sx={{ p: 1.5, bgcolor: "#FAF8F9", borderRadius: 1.5 }}>
              <Typography variant="subtitle2" fontWeight={700} gutterBottom>
                PDF Password Instructions
              </Typography>
              <Typography variant="body2" color="text.secondary">
                To open the downloaded PDF, enter the retailer&apos;s registered PAN number in UPPERCASE without spaces.
              </Typography>
            </Paper>
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button onClick={() => setDownloadTarget(null)} disabled={downloadingPdf} sx={{ textTransform: "none" }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            startIcon={<DownloadRoundedIcon />}
            disabled={downloadingPdf || !downloadTarget}
            onClick={() => downloadTarget && handleDownloadPdf(downloadTarget)}
            sx={{ bgcolor: BURGUNDY, "&:hover": { bgcolor: "#85072F" }, textTransform: "none", fontWeight: 600 }}
          >
            {downloadingPdf ? "Downloading..." : "Download"}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
