"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  Grid,
  Paper,
  Stack,
  Typography,
} from "@mui/material";
import DownloadRoundedIcon from "@mui/icons-material/DownloadRounded";
import DrawRoundedIcon from "@mui/icons-material/DrawRounded";
import ClearRoundedIcon from "@mui/icons-material/ClearRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import LockRoundedIcon from "@mui/icons-material/LockRounded";
import apiClient from "@/lib/api";

const BURGUNDY = "#A20A3A";

export default function RetailerAgreementPage() {
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<any | null>(null);
  const [logoUrl, setLogoUrl] = useState<string>("");
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const [accepted, setAccepted] = useState(false);
  const [hasStroke, setHasStroke] = useState(false);
  const [previewSig, setPreviewSig] = useState<string>("");
  const [submitting, setSubmitting] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [downloadConfirmOpen, setDownloadConfirmOpen] = useState(false);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const drawingRef = useRef(false);

  const loadState = useCallback(async () => {
    try {
      setLoading(true);
      const res = await apiClient.get("/api/v1/retailer/agreement/current");
      setData(res.data);
      if (res.data?.has_company_logo) {
        apiClient
          .get("/api/v1/retailer/agreement/logo", { responseType: "blob" })
          .then((bRes) => setLogoUrl(URL.createObjectURL(bRes.data)))
          .catch(() => {});
      }
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to load Retailer Agreement." });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadState();
  }, [loadState]);

  const getPoint = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current!;
    const rect = canvas.getBoundingClientRect();
    return {
      x: ((e.clientX - rect.left) * canvas.width) / rect.width,
      y: ((e.clientY - rect.top) * canvas.height) / rect.height,
    };
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    canvas.setPointerCapture(e.pointerId);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const { x, y } = getPoint(e);
    ctx.strokeStyle = "#0F172A";
    ctx.lineWidth = 2.4;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(x, y);
    drawingRef.current = true;
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drawingRef.current || !canvasRef.current) return;
    const ctx = canvasRef.current.getContext("2d");
    if (!ctx) return;
    const { x, y } = getPoint(e);
    ctx.lineTo(x, y);
    ctx.stroke();
    setHasStroke(true);
  };

  const handlePointerUp = () => {
    if (!drawingRef.current) return;
    drawingRef.current = false;
    if (canvasRef.current && hasStroke) {
      setPreviewSig(canvasRef.current.toDataURL("image/png"));
    }
  };

  const clearCanvas = () => {
    const canvas = canvasRef.current;
    if (canvas) {
      const ctx = canvas.getContext("2d");
      ctx?.clearRect(0, 0, canvas.width, canvas.height);
    }
    setHasStroke(false);
    setPreviewSig("");
  };

  const handleSignSubmit = async () => {
    if (!canvasRef.current || !hasStroke) {
      setFeedback({ type: "error", text: "Please draw your signature in the signature pad." });
      return;
    }
    if (!accepted) {
      setFeedback({ type: "error", text: "Please accept the Agreement Terms & Self-Declaration." });
      return;
    }
    try {
      setSubmitting(true);
      const sigData = canvasRef.current.toDataURL("image/png");
      await apiClient.post("/api/v1/retailer/agreement/sign", {
        accepted: true,
        signature_base64: sigData,
      });
      setFeedback({ type: "success", text: "Agreement signed successfully! Submitted for Company countersignature." });
      clearCanvas();
      await loadState();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to submit signature." });
    } finally {
      setSubmitting(false);
    }
  };

  const safePart = (val: unknown, fallback: string) => {
    const cleaned = String(val ?? "")
      .trim()
      .replace(/[^A-Za-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "");
    return (cleaned || fallback).slice(0, 48);
  };

  const buildDownloadFilename = (agr: any, detObj: any, verObj: any) => {
    const rName = safePart(detObj?.retailer_name || detObj?.shop_name, "Retailer");
    const rId = safePart(detObj?.retailer_id, "ID");
    const aRef = safePart(agr?.agreement_reference || `v${verObj?.version_number || "1.0"}`, "Agreement");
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
        // ignore JSON parse failure
      }
    } else if (err?.response?.data?.detail) {
      return String(err.response.data.detail);
    }
    return fallback;
  };

  const handleDownloadPdf = async (agrRefId?: number, fileName?: string) => {
    try {
      setDownloading(true);
      const params = agrRefId ? { agreement_ref_id: agrRefId } : undefined;
      const res = await apiClient.get("/api/v1/retailer/agreement/download", {
        params,
        responseType: "blob",
      });
      const cd: string = res.headers?.["content-disposition"] || "";
      const match = cd.match(/filename="?([^"]+)"?/i);
      const resolvedName = match?.[1] || fileName || "Retailer_Agreement_Signed.pdf";
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = resolvedName;
      a.click();
      URL.revokeObjectURL(url);
      setDownloadConfirmOpen(false);
    } catch (err: any) {
      const msg = await extractBlobError(err, "Failed to download PDF.");
      setFeedback({ type: "error", text: msg });
    } finally {
      setDownloading(false);
    }
  };

  if (loading) {
    return (
      <Box sx={{ p: 4, textAlign: "center" }}>
        <CircularProgress sx={{ color: BURGUNDY }} />
      </Box>
    );
  }

  const ver = data?.active_version;
  const det = data?.retailer_details || {};
  const cur = data?.current_agreement;
  const missing: string[] = data?.missing_mandatory_fields || [];

  return (
    <Box sx={{ p: { xs: 1.5, md: 3 }, maxWidth: 1100, mx: "auto" }}>
      {feedback && (
        <Alert severity={feedback.type} sx={{ mb: 2 }} onClose={() => setFeedback(null)}>
          {feedback.text}
        </Alert>
      )}

      {/* Header */}
      <Paper variant="outlined" sx={{ p: 2.5, mb: 2.5, borderRadius: 2, bgcolor: "#FAF8F9" }}>
        <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={2}>
          <Stack direction="row" spacing={2} alignItems="center">
            {logoUrl && <img src={logoUrl} alt="Company Logo" style={{ height: 52, width: 52, objectFit: "contain" }} />}
            <Box>
              <Typography variant="h6" fontWeight={700}>
                {ver?.title || "Retail Partner Agreement"}
              </Typography>
              <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 0.5 }}>
                <Chip size="small" label={`Version v${ver?.version_number || "1.0"}`} />
                {ver?.effective_date && (
                  <Typography variant="caption" color="text.secondary">
                    Effective: {new Date(ver.effective_date).toLocaleDateString("en-IN")}
                  </Typography>
                )}
                {cur && (
                  <Chip
                    size="small"
                    label={cur.status}
                    color={cur.status === "FULLY_EXECUTED" ? "success" : cur.status === "REJECTED" ? "error" : "warning"}
                  />
                )}
              </Stack>
            </Box>
          </Stack>
          <Button
            variant="outlined"
            startIcon={<DownloadRoundedIcon />}
            disabled={downloading || !ver}
            onClick={() => setDownloadConfirmOpen(true)}
            sx={{ borderColor: BURGUNDY, color: BURGUNDY, textTransform: "none", fontWeight: 600 }}
          >
            {cur?.status === "FULLY_EXECUTED" ? "Download Signed PDF" : "Download Agreement PDF"}
          </Button>
        </Stack>
      </Paper>

      {/* Auto-populated Retailer Details */}
      <Card variant="outlined" sx={{ mb: 2.5 }}>
        <CardContent>
          <Typography variant="subtitle1" fontWeight={700} gutterBottom>
            Retailer &amp; Company Details (Auto-Populated)
          </Typography>
          <Grid container spacing={1.5} sx={{ mt: 0.5 }}>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">Retailer Name</Typography><Typography variant="body2" fontWeight={600}>{det.retailer_name || "-"}</Typography></Grid>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">Retailer ID</Typography><Typography variant="body2" fontWeight={600}>{det.retailer_id || "-"}</Typography></Grid>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">Company</Typography><Typography variant="body2" fontWeight={600}>{det.company_legal_name || det.company_name || "-"}</Typography></Grid>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">Business Name</Typography><Typography variant="body2">{det.business_name || "-"}</Typography></Grid>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">Mobile</Typography><Typography variant="body2">{det.mobile_number || "-"}</Typography></Grid>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">Email</Typography><Typography variant="body2">{det.email_address || "-"}</Typography></Grid>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">PAN (Masked)</Typography><Typography variant="body2">{det.pan_masked || "-"}</Typography></Grid>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">GSTIN</Typography><Typography variant="body2">{det.gstin || "-"}</Typography></Grid>
            <Grid size={{ xs: 12, sm: 4 }}><Typography variant="caption" color="text.secondary">Agreement Date (IST)</Typography><Typography variant="body2">{det.agreement_date_ist || "-"}</Typography></Grid>
            <Grid size={{ xs: 12 }}><Typography variant="caption" color="text.secondary">Retail Outlet Address</Typography><Typography variant="body2">{det.retail_outlet_address || "-"}</Typography></Grid>
          </Grid>
          {missing.length > 0 && (
            <Alert severity="warning" sx={{ mt: 2 }}>
              Mandatory profile fields missing ({missing.join(", ")}). Please update your profile before signing.
            </Alert>
          )}
        </CardContent>
      </Card>

      {/* Complete Agreement Content */}
      <Card variant="outlined" sx={{ mb: 2.5 }}>
        <CardContent>
          <Typography variant="subtitle1" fontWeight={700} gutterBottom>
            Complete Agreement, Terms &amp; Self-Declaration
          </Typography>
          <Box
            sx={{
              maxHeight: 420,
              overflowY: "auto",
              p: 2,
              bgcolor: "#FAF8F9",
              border: "1px solid #E5E5E5",
              borderRadius: 1.5,
              whiteSpace: "pre-wrap",
              fontSize: 13,
              lineHeight: 1.65,
            }}
          >
            {ver?.content_text || "No active agreement version published."}
          </Box>
        </CardContent>
      </Card>

      {/* Digital Signature Section */}
      {data?.requires_signature ? (
        <Card variant="outlined" sx={{ borderColor: BURGUNDY }}>
          <CardContent>
            <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
              <DrawRoundedIcon sx={{ color: BURGUNDY }} />
              <Typography variant="subtitle1" fontWeight={700}>
                Retailer Digital Signature
              </Typography>
            </Stack>
            <Box
              sx={{
                border: "1.5px dashed #CBD5E1",
                borderRadius: 1.5,
                bgcolor: "#FFFFFF",
                maxWidth: 520,
                touchAction: "none",
              }}
            >
              <canvas
                ref={canvasRef}
                width={520}
                height={160}
                style={{ width: "100%", height: 160, cursor: "crosshair", touchAction: "none", display: "block" }}
                onPointerDown={handlePointerDown}
                onPointerMove={handlePointerMove}
                onPointerUp={handlePointerUp}
                onPointerLeave={handlePointerUp}
              />
            </Box>
            <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mt: 1 }}>
              <Button size="small" variant="outlined" startIcon={<ClearRoundedIcon />} onClick={clearCanvas}>
                Clear &amp; Redraw
              </Button>
              {previewSig && <Typography variant="caption" color="success.main">Signature captured</Typography>}
            </Stack>

            <Divider sx={{ my: 2 }} />

            <FormControlLabel
              control={<Checkbox checked={accepted} onChange={(e) => setAccepted(e.target.checked)} sx={{ "&.Mui-checked": { color: BURGUNDY } }} />}
              label="I have read and understood the complete Retail Partner Agreement, General Retailer Terms & Conditions, Privacy & Data Security Policy, Retailer Declaration, and Self-Declaration, and consent to sign."
            />
            <Box sx={{ mt: 1.5 }}>
              <Button
                variant="contained"
                disabled={submitting || !accepted || !hasStroke || missing.length > 0}
                startIcon={<CheckCircleRoundedIcon />}
                onClick={handleSignSubmit}
                sx={{ bgcolor: BURGUNDY, "&:hover": { bgcolor: "#85072F" }, textTransform: "none", fontWeight: 600 }}
              >
                {submitting ? "Submitting Signature..." : "Accept & Sign Agreement"}
              </Button>
            </Box>
          </CardContent>
        </Card>
      ) : cur ? (
        <Alert severity={cur.status === "FULLY_EXECUTED" ? "success" : "info"}>
          {cur.status === "FULLY_EXECUTED"
            ? `Agreement ${cur.agreement_reference} is Fully Executed (Countersigned by ${cur.director_name} at ${cur.company_signed_ist}). SHA-256: ${cur.pdf_sha256}`
            : `Agreement ${cur.agreement_reference} signed on ${cur.retailer_signed_ist}. Status: ${cur.status} (Awaiting Company Countersignature).`}
        </Alert>
      ) : null}

      <Dialog open={downloadConfirmOpen} onClose={() => !downloading && setDownloadConfirmOpen(false)} maxWidth="sm" fullWidth>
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
                {buildDownloadFilename(cur, det, ver)}
              </Typography>
            </Box>
            <Stack direction="row" spacing={3}>
              <Box>
                <Typography variant="caption" color="text.secondary">
                  Agreement Reference
                </Typography>
                <Typography variant="body2" fontWeight={600}>
                  {cur?.agreement_reference || "Pending Execution"}
                </Typography>
              </Box>
              <Box>
                <Typography variant="caption" color="text.secondary">
                  Agreement Version
                </Typography>
                <Typography variant="body2" fontWeight={600}>
                  v{ver?.version_number || "1.0"}
                </Typography>
              </Box>
            </Stack>
            <Paper variant="outlined" sx={{ p: 1.5, bgcolor: "#FAF8F9", borderRadius: 1.5 }}>
              <Typography variant="subtitle2" fontWeight={700} gutterBottom>
                PDF Password Instructions
              </Typography>
              <Typography variant="body2" color="text.secondary">
                To open the downloaded PDF, enter your registered PAN number in UPPERCASE without spaces.
              </Typography>
            </Paper>
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button onClick={() => setDownloadConfirmOpen(false)} disabled={downloading} sx={{ textTransform: "none" }}>
            Cancel
          </Button>
          <Button
            variant="contained"
            startIcon={<DownloadRoundedIcon />}
            disabled={downloading}
            onClick={() => handleDownloadPdf(cur?.ref_id, buildDownloadFilename(cur, det, ver))}
            sx={{ bgcolor: BURGUNDY, "&:hover": { bgcolor: "#85072F" }, textTransform: "none", fontWeight: 600 }}
          >
            {downloading ? "Downloading..." : "Download"}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
