/**
 * Admin Transaction Report API Service
 * Authoritative single-source-of-truth service querying /api/v1/admin/reports/transactions
 */
import { apiClient } from "@/lib/api";
import { getApiBaseUrl } from "@/lib/api-config";

export interface AdminTransactionItem {
  id: string;
  txn_id: string;
  ref_id: string;
  date: string;
  time: string;
  date_time: string;
  created_at: string;
  company_id: string;
  company_name: string;
  company_code: string;
  user_id: string;
  user_name: string;
  user_code: string;
  user_mobile: string;
  user_type: string;
  user_type_ref_id?: number | null;
  user_type_name?: string | null;
  vendor_name: string;
  service_name: string;
  transaction_source: string;
  transaction_type: "CREDIT" | "DEBIT";
  entry_type: "CREDIT" | "DEBIT";
  cr: number;
  dr: number;
  amount: number;
  opening_balance: number;
  closing_balance: number;
  status: "SUCCESS" | "PENDING" | "FAILED" | "REVERSED" | "INITIATED" | "PROCESSING" | "SETTLED" | "CANCELLED" | string;
  service_reference: string;
  vendor_reference: string;
  narration: string;
  wallet_type: string;
  is_mock?: boolean;
  created_by: string;
}

export interface WalletLedgerReconciliationItem {
  wallet_type: "MAIN" | "TEST_WALLET" | string;
  db_balance: number;
  has_db_wallet?: boolean;
  ledger_opening_balance: number;
  period_opening_balance?: number;
  total_credit: number;
  total_debit: number;
  expected_closing_balance: number;
  latest_ledger_closing_balance: number;
  variance: number;
  is_reconciled: boolean;
  entry_count: number;
}

export interface WalletLedgerReconciliationSummary {
  main_wallet: WalletLedgerReconciliationItem;
  test_wallet: WalletLedgerReconciliationItem;
  has_mixed_wallets: boolean;
  mixed_wallet_difference: number;
  is_main_reconciled: boolean;
  is_test_reconciled: boolean;
}

export interface AdminTransactionSummary {
  total_credit: number;
  total_debit: number;
  net_movement: number;
  total_count: number;
  total_amount: number;
  successful_count: number;
  pending_count: number;
  failed_count: number;
  reversed_count: number;
  reconciliation?: WalletLedgerReconciliationSummary | null;
}

export interface AdminTransactionFiltersResponse {
  companies: Array<{ id: string; name: string; code: string }>;
  user_types: Array<{ user_type_ref_id: number; code: string; name: string }>;
  services: string[];
  vendors: string[];
  sources: Array<{ code: string; name: string }>;
  statuses: string[];
}

export interface AdminTransactionUserSearchItem {
  id: string;
  code: string;
  name: string;
  mobile: string;
  user_type: string;
  display_label: string;
}

export interface TransactionAuditStep {
  step: number;
  action: string;
  status: string;
  description: string;
  timestamp: string;
  actor: string;
}

export interface AdminTransactionDetail extends AdminTransactionItem {
  audit_trail: TransactionAuditStep[];
}

export interface AdminTransactionQueryParams {
  company_id?: string;
  user_type?: string;
  user_type_ref_id?: string | number;
  user_id?: string;
  vendor_name?: string;
  service_name?: string;
  transaction_source?: string;
  transaction_type?: string;
  wallet_type?: string;
  status?: string;
  from_date?: string;
  to_date?: string;
  min_amount?: number;
  max_amount?: number;
  search?: string;
  sort_by?: string;
  sort_order?: "asc" | "desc";
  page?: number;
  limit?: number;
}

export interface AdminTransactionRequestOptions {
  signal?: AbortSignal;
  cacheBust?: boolean;
}

const NO_CACHE_HEADERS = {
  "Cache-Control": "no-cache, no-store, must-revalidate",
  Pragma: "no-cache",
};

function buildParams(params: AdminTransactionQueryParams, cacheBust = false): URLSearchParams {
  const q = new URLSearchParams();
  if (params.company_id && params.company_id !== "ALL") q.append("company_id", params.company_id);
  if (params.user_type_ref_id !== undefined && params.user_type_ref_id !== null && String(params.user_type_ref_id) !== "ALL") {
    const val = String(params.user_type_ref_id).trim();
    if (/^\d+$/.test(val)) {
      q.append("user_type_ref_id", val);
    } else if (val) {
      q.append("user_type", val);
    }
  } else if (params.user_type && params.user_type !== "ALL") {
    q.append("user_type", params.user_type);
  }
  if (params.user_id && params.user_id !== "ALL") q.append("user_id", params.user_id);
  if (params.vendor_name && params.vendor_name !== "ALL") q.append("vendor_name", params.vendor_name);
  if (params.service_name && params.service_name !== "ALL") q.append("service_name", params.service_name);
  if (params.transaction_source && params.transaction_source !== "ALL") q.append("transaction_source", params.transaction_source);
  if (params.transaction_type && params.transaction_type !== "ALL") q.append("transaction_type", params.transaction_type);
  if (params.wallet_type && params.wallet_type !== "ALL") q.append("wallet_type", params.wallet_type);
  if (params.status && params.status !== "ALL") q.append("status", params.status);
  if (params.from_date) q.append("from_date", params.from_date);
  if (params.to_date) q.append("to_date", params.to_date);
  if (params.min_amount !== undefined && params.min_amount !== null) q.append("min_amount", String(params.min_amount));
  if (params.max_amount !== undefined && params.max_amount !== null) q.append("max_amount", String(params.max_amount));
  if (params.search && params.search.trim()) q.append("search", params.search.trim());
  if (params.sort_by) q.append("sort_by", params.sort_by);
  if (params.sort_order) q.append("sort_order", params.sort_order);
  if (params.page) q.append("page", String(params.page));
  if (params.limit) q.append("limit", String(params.limit));
  if (cacheBust) q.append("_t", String(Date.now()));
  return q;
}

export const AdminTransactionReportAPI = {
  getTransactions: async (params: AdminTransactionQueryParams = {}, options: AdminTransactionRequestOptions = {}) => {
    const cacheBust = options.cacheBust ?? true;
    const q = buildParams(params, cacheBust);
    const res = await apiClient.get(`/admin/reports/transactions?${q.toString()}`, {
      signal: options.signal,
      headers: cacheBust ? NO_CACHE_HEADERS : undefined,
    });
    return res.data;
  },

  getSummary: async (params: AdminTransactionQueryParams = {}, options: AdminTransactionRequestOptions = {}) => {
    const cacheBust = options.cacheBust ?? true;
    const q = buildParams(params, cacheBust);
    const res = await apiClient.get(`/admin/reports/transactions/summary?${q.toString()}`, {
      signal: options.signal,
      headers: cacheBust ? NO_CACHE_HEADERS : undefined,
    });
    return res.data;
  },

  getFilterOptions: async (
    options: AdminTransactionRequestOptions = {}
  ): Promise<{ success: boolean; data: AdminTransactionFiltersResponse }> => {
    const cacheBust = options.cacheBust ?? true;
    const suffix = cacheBust ? `?_t=${Date.now()}` : "";
    const res = await apiClient.get(`/admin/reports/transactions/filters${suffix}`, {
      signal: options.signal,
      headers: cacheBust ? NO_CACHE_HEADERS : undefined,
    });
    return res.data;
  },

  searchUsers: async (query: string, options: AdminTransactionRequestOptions = {}) => {
    const res = await apiClient.get(`/admin/reports/transactions/users?q=${encodeURIComponent(query)}`, {
      signal: options.signal,
    });
    return res.data;
  },

  getTransactionDetail: async (txnId: string, options: AdminTransactionRequestOptions = {}) => {
    const res = await apiClient.get(`/admin/reports/transactions/${encodeURIComponent(txnId)}`, {
      signal: options.signal,
      headers: NO_CACHE_HEADERS,
    });
    return res.data;
  },

  exportCsvBlob: async (params: AdminTransactionQueryParams = {}, options: AdminTransactionRequestOptions = {}): Promise<Blob> => {
    const q = buildParams(params, true);
    const res = await apiClient.get(`/admin/reports/transactions/export?${q.toString()}`, {
      signal: options.signal,
      responseType: "blob",
      headers: NO_CACHE_HEADERS,
    });
    return res.data;
  },

  getExportUrl: (params: AdminTransactionQueryParams = {}) => {
    const q = buildParams(params);
    return `${getApiBaseUrl()}/admin/reports/transactions/export?${q.toString()}`;
  },
};
