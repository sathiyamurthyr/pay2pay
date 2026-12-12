"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  Grid,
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
import SecurityRoundedIcon from "@mui/icons-material/SecurityRounded";
import BlockRoundedIcon from "@mui/icons-material/BlockRounded";
import CheckCircleRoundedIcon from "@mui/icons-material/CheckCircleRounded";
import CancelRoundedIcon from "@mui/icons-material/CancelRounded";
import RefreshRoundedIcon from "@mui/icons-material/RefreshRounded";
import apiClient from "@/lib/api";

const CHANNELS = ["DMT", "PAYOUT", "BBPS", "WALLET"];

export default function EmergencySecurityPanel() {
  const [tab, setTab] = useState(0);
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const [policy, setPolicy] = useState<any | null>(null);
  const [freezeReason, setFreezeReason] = useState("Emergency security precaution");
  const [auths, setAuths] = useState<any[]>([]);
  const [incidents, setIncidents] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);

  // Entity block state
  const [entityType, setEntityType] = useState<"USER" | "BENEFICIARY" | "API_KEY">("BENEFICIARY");
  const [entityRef, setEntityRef] = useState("");
  const [entityReason, setEntityReason] = useState("");

  // Maker-checker approval modal
  const [approveTarget, setApproveTarget] = useState<string | null>(null);
  const [adminPin, setAdminPin] = useState("");

  const loadAll = useCallback(async () => {
    try {
      setLoading(true);
      const [pRes, aRes, iRes, lRes] = await Promise.all([
        apiClient.get("/api/v1/security/enterprise/policy"),
        apiClient.get("/api/v1/security/enterprise/authorizations"),
        apiClient.get("/api/v1/security/enterprise/incidents"),
        apiClient.get("/api/v1/security/enterprise/audit-logs"),
      ]);
      setPolicy(pRes.data?.item || null);
      setAuths(aRes.data?.items || []);
      setIncidents(iRes.data?.items || []);
      setAuditLogs(lRes.data?.items || []);
    } catch {
      // Unauthenticated or non-admin visitors on /global-security skip live controls silently
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  if (!policy) {
    return null;
  }

  const handleToggleFreeze = async (nextFreezeAll: boolean, nextChannels?: string[], nextEnhanced?: boolean) => {
    try {
      await apiClient.post("/api/v1/security/enterprise/emergency/freeze", {
        freeze_all_transfers: nextFreezeAll,
        frozen_channels: nextChannels ?? policy.frozen_channels ?? [],
        enhanced_verification_enabled: nextEnhanced ?? policy.enhanced_verification_enabled,
        reason: freezeReason.trim() || "Security administrator action",
      });
      setFeedback({ type: "success", text: nextFreezeAll ? "Emergency company-wide transfer freeze ACTIVATED." : "Emergency freeze policy updated." });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to update emergency freeze." });
    }
  };

  const handleToggleChannel = (ch: string) => {
    const cur: string[] = policy.frozen_channels || [];
    const next = cur.includes(ch) ? cur.filter((c) => c !== ch) : [...cur, ch];
    handleToggleFreeze(Boolean(policy.freeze_all_transfers), next);
  };

  const handleSavePolicy = async () => {
    try {
      await apiClient.put("/api/v1/security/enterprise/policy", {
        require_tx_pin_for_transfers: Boolean(policy.require_tx_pin_for_transfers),
        enhanced_verification_enabled: Boolean(policy.enhanced_verification_enabled),
        maker_checker_threshold: Number(policy.maker_checker_threshold),
        required_approvals: Number(policy.required_approvals),
        per_tx_limit: Number(policy.per_tx_limit),
        daily_limit: Number(policy.daily_limit),
        new_beneficiary_cooling_mins: Number(policy.new_beneficiary_cooling_mins),
        new_beneficiary_limit: Number(policy.new_beneficiary_limit),
        block_new_beneficiaries: Boolean(policy.block_new_beneficiaries),
      });
      setFeedback({ type: "success", text: "Company transaction security policy saved." });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to save policy." });
    }
  };

  const handleRevokeCompanySessions = async () => {
    try {
      const res = await apiClient.post("/api/v1/security/enterprise/emergency/revoke-sessions", {});
      setFeedback({ type: "success", text: `Revoked ${res.data?.revoked_count ?? 0} active sessions for this company.` });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Session revocation failed." });
    }
  };

  const handleEntityBlock = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!entityRef.trim() || !entityReason.trim()) return;
    try {
      await apiClient.post("/api/v1/security/enterprise/emergency/entity-control", {
        entity_type: entityType,
        entity_ref: entityRef.trim(),
        is_blocked: true,
        reason: entityReason.trim(),
      });
      setFeedback({ type: "success", text: `${entityType} ${entityRef.trim()} blocked.` });
      setEntityRef("");
      setEntityReason("");
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to block entity." });
    }
  };

  const handleApproveAuth = async () => {
    if (!approveTarget || !adminPin.trim()) return;
    try {
      await apiClient.post(`/api/v1/security/enterprise/authorizations/${approveTarget}/approve`, { tx_pin: adminPin.trim() });
      setFeedback({ type: "success", text: `Authorization ${approveTarget} approved.` });
      setApproveTarget(null);
      setAdminPin("");
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Approval failed." });
    }
  };

  const handleRejectAuth = async (ref: string) => {
    try {
      await apiClient.post(`/api/v1/security/enterprise/authorizations/${ref}/reject`, { reason: "Rejected by Security Admin" });
      setFeedback({ type: "success", text: `Authorization ${ref} rejected.` });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Rejection failed." });
    }
  };

  const handleResolveIncident = async (refId: number) => {
    try {
      await apiClient.post(`/api/v1/security/enterprise/incidents/${refId}/resolve`);
      setFeedback({ type: "success", text: "Security incident resolved." });
      await loadAll();
    } catch (err: any) {
      setFeedback({ type: "error", text: err?.response?.data?.detail || "Failed to resolve incident." });
    }
  };

  return (
    <Paper variant="outlined" sx={{ p: 3, borderRadius: 3, bgcolor: "var(--company-surface, #FFFFFF)", borderColor: "var(--company-border, #E2E8F0)" }}>
      <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1.5} sx={{ mb: 2 }}>
        <Stack direction="row" spacing={1.5} alignItems="center">
          <SecurityRoundedIcon sx={{ color: "var(--company-primary, #334155)" }} />
          <Box>
            <Typography variant="h6" fontWeight={700}>
              Emergency Security &amp; Fraud Control Center
            </Typography>
            <Typography variant="caption" color="text.secondary">
              Company-isolated transaction authorization gateway, maker-checker approvals, and emergency freeze controls.
            </Typography>
          </Box>
        </Stack>
        <Button size="small" variant="outlined" startIcon={<RefreshRoundedIcon />} onClick={loadAll} disabled={loading}>
          Refresh
        </Button>
      </Stack>

      {feedback && (
        <Alert severity={feedback.type} sx={{ mb: 2 }} onClose={() => setFeedback(null)}>
          {feedback.text}
        </Alert>
      )}

      {policy.freeze_all_transfers && (
        <Alert severity="error" sx={{ mb: 2 }}>
          <strong>EMERGENCY FREEZE ACTIVE:</strong> All outbound financial transfers for this company are currently halted. Reason: {policy.freeze_reason || "-"}
        </Alert>
      )}

      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto" sx={{ borderBottom: 1, borderColor: "divider", mb: 2 }}>
        <Tab label="Emergency Controls & Policy" />
        <Tab label={`Maker-Checker Queue (${auths.filter((a) => a.status === "PENDING_MAKER_CHECKER").length})`} />
        <Tab label={`Security Incidents (${incidents.filter((i) => i.status === "OPEN").length})`} />
        <Tab label="Audit Trail" />
      </Tabs>

      {tab === 0 && (
        <Grid container spacing={2.5}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Card variant="outlined">
              <CardContent>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                  Emergency Company Controls
                </Typography>
                <Stack spacing={1.5}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Freeze / Action Reason"
                    value={freezeReason}
                    onChange={(e) => setFreezeReason(e.target.value)}
                  />
                  <Stack direction="row" spacing={1} flexWrap="wrap">
                    <Button
                      variant="contained"
                      color={policy.freeze_all_transfers ? "success" : "error"}
                      startIcon={<BlockRoundedIcon />}
                      onClick={() => handleToggleFreeze(!policy.freeze_all_transfers)}
                    >
                      {policy.freeze_all_transfers ? "Lift Company Transfer Freeze" : "Freeze All Transfers"}
                    </Button>
                    <Button variant="outlined" color="warning" onClick={handleRevokeCompanySessions}>
                      Revoke All Company Sessions
                    </Button>
                  </Stack>
                  <Divider />
                  <Typography variant="caption" fontWeight={700}>Channel-Specific Freeze</Typography>
                  <Stack direction="row" spacing={1} flexWrap="wrap">
                    {CHANNELS.map((ch) => {
                      const isFrozen = (policy.frozen_channels || []).includes(ch);
                      return (
                        <Chip
                          key={ch}
                          label={isFrozen ? `${ch} (FROZEN)` : ch}
                          color={isFrozen ? "error" : "default"}
                          onClick={() => handleToggleChannel(ch)}
                        />
                      );
                    })}
                  </Stack>
                </Stack>
              </CardContent>
            </Card>

            <Card variant="outlined" sx={{ mt: 2 }}>
              <CardContent>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                  Suspend User / Block Beneficiary / Disable API Key
                </Typography>
                <Box component="form" onSubmit={handleEntityBlock}>
                  <Stack spacing={1.25}>
                    <Stack direction="row" spacing={1}>
                      {(["BENEFICIARY", "USER", "API_KEY"] as const).map((t) => (
                        <Chip key={t} label={t} color={entityType === t ? "primary" : "default"} onClick={() => setEntityType(t)} />
                      ))}
                    </Stack>
                    <TextField fullWidth size="small" required label="Entity Reference / ID" value={entityRef} onChange={(e) => setEntityRef(e.target.value)} />
                    <TextField fullWidth size="small" required label="Reason" value={entityReason} onChange={(e) => setEntityReason(e.target.value)} />
                    <Button type="submit" variant="outlined" color="error">Block Entity</Button>
                  </Stack>
                </Box>
              </CardContent>
            </Card>
          </Grid>

          <Grid size={{ xs: 12, md: 6 }}>
            <Card variant="outlined">
              <CardContent>
                <Typography variant="subtitle1" fontWeight={700} gutterBottom>
                  Company Transaction &amp; Fraud Policy
                </Typography>
                <Stack spacing={1.5}>
                  <FormControlLabel
                    control={<Switch checked={Boolean(policy.require_tx_pin_for_transfers)} onChange={(e) => setPolicy({ ...policy, require_tx_pin_for_transfers: e.target.checked })} />}
                    label="Require Fresh Transaction PIN/MPIN on Every Transfer"
                  />
                  <FormControlLabel
                    control={<Switch checked={Boolean(policy.enhanced_verification_enabled)} onChange={(e) => setPolicy({ ...policy, enhanced_verification_enabled: e.target.checked })} />}
                    label="Company-Wide Enhanced Verification"
                  />
                  <FormControlLabel
                    control={<Switch checked={Boolean(policy.block_new_beneficiaries)} onChange={(e) => setPolicy({ ...policy, block_new_beneficiaries: e.target.checked })} />}
                    label="Temporarily Disable Transfers to New Beneficiaries"
                  />
                  <Grid container spacing={1.5}>
                    <Grid size={{ xs: 6 }}>
                      <TextField fullWidth size="small" type="number" label="Maker-Checker Threshold (INR)" value={policy.maker_checker_threshold} onChange={(e) => setPolicy({ ...policy, maker_checker_threshold: e.target.value })} />
                    </Grid>
                    <Grid size={{ xs: 6 }}>
                      <TextField fullWidth size="small" type="number" label="Required Approvals" value={policy.required_approvals} onChange={(e) => setPolicy({ ...policy, required_approvals: e.target.value })} />
                    </Grid>
                    <Grid size={{ xs: 6 }}>
                      <TextField fullWidth size="small" type="number" label="Per-Transaction Limit (INR)" value={policy.per_tx_limit} onChange={(e) => setPolicy({ ...policy, per_tx_limit: e.target.value })} />
                    </Grid>
                    <Grid size={{ xs: 6 }}>
                      <TextField fullWidth size="small" type="number" label="Daily Limit (INR)" value={policy.daily_limit} onChange={(e) => setPolicy({ ...policy, daily_limit: e.target.value })} />
                    </Grid>
                    <Grid size={{ xs: 6 }}>
                      <TextField fullWidth size="small" type="number" label="New Beneficiary Cooling (Mins)" value={policy.new_beneficiary_cooling_mins} onChange={(e) => setPolicy({ ...policy, new_beneficiary_cooling_mins: e.target.value })} />
                    </Grid>
                    <Grid size={{ xs: 6 }}>
                      <TextField fullWidth size="small" type="number" label="New Beneficiary Limit (INR)" value={policy.new_beneficiary_limit} onChange={(e) => setPolicy({ ...policy, new_beneficiary_limit: e.target.value })} />
                    </Grid>
                  </Grid>
                  <Button variant="contained" onClick={handleSavePolicy} sx={{ bgcolor: "var(--company-button, #334155)", color: "var(--company-button-text, #FFFFFF)" }}>
                    Save Company Security Policy
                  </Button>
                </Stack>
              </CardContent>
            </Card>
          </Grid>
        </Grid>
      )}

      {tab === 1 && (
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Reference</TableCell>
                <TableCell>Channel</TableCell>
                <TableCell>Amount</TableCell>
                <TableCell>Actor</TableCell>
                <TableCell>Risk</TableCell>
                <TableCell>Status</TableCell>
                <TableCell align="right">Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {auths.map((a) => (
                <TableRow key={a.auth_reference}>
                  <TableCell sx={{ fontFamily: "monospace", fontSize: 12 }}>{a.auth_reference}</TableCell>
                  <TableCell>{a.channel}</TableCell>
                  <TableCell>₹{Number(a.tx_amount).toLocaleString("en-IN")}</TableCell>
                  <TableCell>{a.actor_email}</TableCell>
                  <TableCell>
                    <Chip size="small" label={`${a.risk_level} (${a.risk_score})`} color={a.risk_level === "CRITICAL" ? "error" : a.risk_level === "HIGH" ? "warning" : "default"} />
                  </TableCell>
                  <TableCell><Chip size="small" label={a.status} /></TableCell>
                  <TableCell align="right">
                    {a.status === "PENDING_MAKER_CHECKER" && (
                      <Stack direction="row" spacing={0.5} justifyContent="flex-end">
                        <Button size="small" color="success" variant="contained" startIcon={<CheckCircleRoundedIcon fontSize="small" />} onClick={() => setApproveTarget(a.auth_reference)}>
                          Approve
                        </Button>
                        <Button size="small" color="error" variant="outlined" startIcon={<CancelRoundedIcon fontSize="small" />} onClick={() => handleRejectAuth(a.auth_reference)}>
                          Reject
                        </Button>
                      </Stack>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      {tab === 2 && (
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Severity</TableCell>
                <TableCell>Category</TableCell>
                <TableCell>Title</TableCell>
                <TableCell>Status</TableCell>
                <TableCell align="right">Action</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {incidents.map((i) => (
                <TableRow key={i.ref_id}>
                  <TableCell><Chip size="small" label={i.severity} color={i.severity === "CRITICAL" || i.severity === "HIGH" ? "error" : "default"} /></TableCell>
                  <TableCell>{i.category}</TableCell>
                  <TableCell>{i.title}</TableCell>
                  <TableCell><Chip size="small" label={i.status} color={i.status === "OPEN" ? "warning" : "success"} /></TableCell>
                  <TableCell align="right">
                    {i.status === "OPEN" && (
                      <Button size="small" onClick={() => handleResolveIncident(i.ref_id)}>Resolve</Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      {tab === 3 && (
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Action</TableCell>
                <TableCell>Actor</TableCell>
                <TableCell>Resource</TableCell>
                <TableCell>Hash</TableCell>
                <TableCell>Time</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {auditLogs.map((l) => (
                <TableRow key={l.ref_id}>
                  <TableCell><Chip size="small" label={l.action} /></TableCell>
                  <TableCell>{l.actor_email}</TableCell>
                  <TableCell>{l.resource_type}: {l.resource_ref}</TableCell>
                  <TableCell sx={{ fontFamily: "monospace", fontSize: 11 }}>{String(l.event_hash || "").slice(0, 14)}...</TableCell>
                  <TableCell>{l.created_at ? new Date(l.created_at).toLocaleString() : "-"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      <Dialog open={Boolean(approveTarget)} onClose={() => setApproveTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Fresh Authentication for Maker-Checker Approval</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
            Confirm your Admin credential to independently approve <strong>{approveTarget}</strong>.
          </Typography>
          <TextField fullWidth size="small" type="password" label="Admin Password / PIN" value={adminPin} onChange={(e) => setAdminPin(e.target.value)} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setApproveTarget(null)}>Cancel</Button>
          <Button variant="contained" color="success" onClick={handleApproveAuth} disabled={!adminPin.trim()}>
            Confirm Approval
          </Button>
        </DialogActions>
      </Dialog>
    </Paper>
  );
}
