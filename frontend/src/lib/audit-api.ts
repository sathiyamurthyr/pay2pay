import apiClient from "@/lib/api";

export type ReconStatus = "RECONCILED" | "PENDING" | "MISMATCH";

export interface AuditUserSession {
  public_id: string;
  email: string;
  full_name: string;
  role: string;
  is_audit_user: boolean;
  is_admin: boolean;
  company_ref_id: number;
  company_name: string;
  gstin?: string;
  domain_scope?: string | null;
  reporting_scope?: string;
  service_scope?: string[] | null;
  permission_scope?: {
    can_export?: boolean;
    can_create_observations?: boolean;
    can_upload_evidence?: boolean;
    can_verify_reconciliation?: boolean;
  };
}

export interface AuditedServiceMeta {
  service_code: string;
  service_name: string;
  sac_code: string;
  gst_rate: number;
  is_enabled?: boolean;
}

export function formatInr(amount?: number | null): string {
  const num = Number(amount || 0);
  return `₹${num.toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function statusBadgeClass(status?: string | null): string {
  const up = String(status || "PENDING").toUpperCase();
  if (up === "RECONCILED" || up === "VERIFIED" || up === "RESOLVED" || up === "CLOSED" || up === "FILED" || up === "PAID") {
    return "bg-emerald-50 text-emerald-700 border-emerald-200";
  }
  if (up === "MISMATCH" || up === "CRITICAL" || up === "HIGH" || up === "REJECTED") {
    return "bg-rose-50 text-rose-700 border-rose-200";
  }
  return "bg-amber-50 text-amber-700 border-amber-200";
}

export function statusLabel(status?: string | null): string {
  const up = String(status || "PENDING").toUpperCase();
  if (up === "NOT_AVAILABLE") return "Not Available / Pending";
  return up.replace(/_/g, " ");
}

export function persistAuditSession(accessToken: string, user: any) {
  if (typeof window === "undefined") return;
  localStorage.setItem("p2p_audit_token", accessToken);
  localStorage.setItem("p2p_audit_user", JSON.stringify(user));
  localStorage.setItem("p2p_user_role", user?.role || "AUDIT_USER");
  localStorage.setItem("p2p_user_type_ref_id", String(user?.user_type_ref_id || 5));
  const maxAge = 7 * 24 * 3600;
  document.cookie = `p2p_audit_token=${accessToken}; path=/; max-age=${maxAge}; SameSite=Lax`;
  document.cookie = `p2p_user_role=${user?.role || "AUDIT_USER"}; path=/; max-age=${maxAge}; SameSite=Lax`;
  document.cookie = `p2p_user_type_ref_id=${String(user?.user_type_ref_id || 5)}; path=/; max-age=${maxAge}; SameSite=Lax`;
  document.cookie = `p2p_destination=AUDIT_DASHBOARD; path=/; max-age=${maxAge}; SameSite=Lax`;
}

export function clearAuditSession() {
  if (typeof window === "undefined") return;
  localStorage.removeItem("p2p_audit_token");
  localStorage.removeItem("p2p_audit_user");
  document.cookie = "p2p_audit_token=; path=/; max-age=0; SameSite=Lax";
}

export async function downloadAuditExport(params: {
  report_type:
    | "DASHBOARD"
    | "GST_SERVICE"
    | "GST_RECONCILIATION"
    | "TDS_SUMMARY"
    | "OTHER_TAXES"
    | "RECONCILIATION_DISCREPANCIES"
    | "OBSERVATIONS";
  export_format: "XLSX" | "CSV" | "PDF";
  service_code?: string;
  financial_year?: string;
  quarter?: string;
  date_from?: string;
  date_to?: string;
  vendor?: string;
  gstin?: string;
}) {
  const res = await apiClient.post("/api/v1/audit-portal/exports/generate", params, {
    responseType: "blob",
  });
  const cd = res.headers?.["content-disposition"] || "";
  const match = cd.match(/filename="?([^"]+)"?/i);
  const ext = params.export_format.toLowerCase();
  const filename = match ? match[1] : `audit_${params.report_type.toLowerCase()}.${ext}`;
  const blobUrl = URL.createObjectURL(res.data);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(blobUrl);
}
