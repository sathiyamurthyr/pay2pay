import apiClient from "@/lib/api";

export interface DynamicInputOption {
  value: string;
  label: string;
}

export interface DynamicInputField {
  name: string;
  label: string;
  type: "text" | "uppercase_text" | "numeric" | "mobile" | "email" | "date" | "select";
  required?: boolean;
  default?: string;
  min_length?: number;
  max_length?: number;
  min_value?: number;
  max_value?: number;
  pattern?: string;
  placeholder?: string;
  options?: DynamicInputOption[];
  depends_on?: { field: string; equals: string };
  api_param?: string;
  pay_param?: string;
  stage?: "FETCH" | "PAY" | "BOTH" | "DIRECT" | "MODE" | "PLAN";
  mask_in_logs?: boolean;
}

export interface UtilityBillerSchema {
  category_code: string;
  operator_code: string;
  operator_name: string;
  supports_bill_fetch: boolean;
  supports_direct_pay: boolean;
  supports_plan_fetch: boolean;
  fetch_endpoint: string;
  pay_endpoint: string;
  direct_pay_endpoint: string;
  default_mode: string;
  fields: DynamicInputField[];
  fields_deferred?: boolean;
}

export interface UtilityCategory {
  category_ref_id: number;
  service_ref_id: number;
  category_code: string;
  category_name: string;
  service_code: string;
  service_name: string;
  description: string;
  supports_bill_fetch: boolean;
  supports_direct_pay: boolean;
  supports_plan_fetch: boolean;
  fetch_endpoint: string;
  pay_endpoint: string;
  direct_pay_endpoint: string;
  default_mode: string;
  icon_key: string;
  is_enabled: boolean;
}

export interface UtilityBiller {
  biller_ref_id: number;
  category_code: string;
  service_ref_id: number;
  biller_id: string;
  biller_name: string;
  input_schema: UtilityBillerSchema;
}

export interface UnsupportedCategoryInfo {
  category_code: string;
  category_name: string;
  reason: string;
}

export interface UtilityMpinConfig {
  mpin_enabled: boolean;
  mpin_locked: boolean;
  mpin_length: 4 | 6;
}

export interface UtilityCatalogResponse {
  company_ref_id: number;
  user_ref_id: number;
  vendor_code: string;
  credentials_configured: boolean;
  wallet_balance: number | null;
  wallet_included?: boolean;
  mpin_config: UtilityMpinConfig | null;
  categories: UtilityCategory[];
  billers: UtilityBiller[];
  total_billers?: number;
  schemas_included?: boolean;
  cache_status?: string;
  stale?: boolean;
  db_ms?: number;
  elapsed_ms?: number;
  unsupported_categories: UnsupportedCategoryInfo[];
  circles: Array<{ circle_id: string; circle_name: string }>;
}

export interface UtilityCatalogQuery {
  category_code?: string;
  biller_id?: string;
  include_schemas?: boolean;
  include_billers?: boolean;
  include_wallet?: boolean;
  include_mpin?: boolean;
  search?: string;
  page?: number;
  page_size?: number;
  force_refresh?: boolean;
}

export interface UtilityDthPlan {
  plan_ref_id?: number;
  category: string;
  amount: number;
  validity: string;
  description: string;
}

export interface UtilityTransactionRecord {
  bbps_transactions_ref_id: number;
  s_no?: number;
  public_id: string;
  order_id: string;
  company_ref_id: number;
  company_code?: string;
  company_name?: string;
  domain_name?: string;
  user_ref_id: number;
  user_type_ref_id: number;
  retailer_code?: string | null;
  retailer_name?: string | null;
  vendor_code: string;
  category_code?: string;
  category_name: string;
  service_name: string;
  biller_id: string;
  biller_name: string;
  masked_identifier: string;
  masked_mobile: string;
  customer_name?: string | null;
  fetch_ref_id: string;
  bill_number?: string | null;
  bill_date?: string | null;
  due_date?: string | null;
  bill_period?: string | null;
  outstanding_amount: number;
  min_permissible_amount: number;
  max_permissible_amount: number;
  bill_amount: number;
  service_charge: number;
  gst_amount: number;
  total_debit: number;
  commission_amount: number;
  late_charges: number;
  payment_flow: string;
  bill_fetched_from_provider: boolean;
  is_variable_amount?: boolean;
  valid_till?: string | null;
  available_wallet_balance?: number;
  balance_after_debit?: number;
  request_params_masked?: Record<string, any>;
  additional_info?: Record<string, any>;
  wallet_debit_txn_id?: string | null;
  wallet_debit_status: string;
  wallet_balance_before?: number | null;
  wallet_balance_after?: number | null;
  reversal_txn_id?: string | null;
  reversal_status: string;
  reversal_amount?: number | null;
  bbps_operator_id?: string | null;
  bbps_txn_id?: string | null;
  bbps_status: string;
  status_message?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  date?: string;
  time?: string;
  date_time?: string;
  is_idempotent?: boolean;
  fetch_history?: any[];
  payment_history?: any[];
  status_checks?: any[];
}

export interface UtilityReportSummary {
  total_transactions: number;
  successful: number;
  failed: number;
  pending: number;
  reversed: number;
  total_bill_amount: number;
  total_convenience_fee?: number;
  total_gst?: number;
  total_charges: number;
  total_wallet_debit: number;
}

export interface UtilityReportCompanyOption {
  value: string;
  label: string;
  company_name: string;
  company_code: string;
  domains?: string[];
}

export interface UtilityReportDomainOption {
  value: string;
  label: string;
  company_ref_id: number;
}

export interface UtilityReportRetailerOption {
  value: string;
  label: string;
  retailer_name: string;
  retailer_code: string;
  company_ref_id: number;
}

export interface UtilityReportCategoryOption {
  value: string;
  label: string;
  category_code: string;
  category_name: string;
}

export interface UtilityReportBillerOption {
  value: string;
  label: string;
  biller_name: string;
  category_code: string;
}

export interface UtilityTransactionsQuery {
  category_code?: string;
  biller_id?: string;
  status?: string;
  order_id?: string;
  customer_ref?: string;
  bill_number?: string;
  provider_ref?: string;
  search?: string;
  date_from?: string;
  date_to?: string;
  from_date?: string;
  to_date?: string;
  portal?: "retailer" | "admin";
  cmp_ref_id?: number;
  domain?: string;
  retailer_ref_id?: number;
  all_companies?: boolean;
  sort_by?: string;
  sort_dir?: "asc" | "desc";
  page?: number;
  limit?: number;
}

export interface UtilityTransactionsResponse {
  count: number;
  summary: UtilityReportSummary;
  footer_totals?: UtilityReportSummary;
  pagination?: {
    page: number;
    limit: number;
    total_records: number;
    total_pages: number;
  };
  filter_options?: {
    categories: UtilityReportCategoryOption[];
    billers: UtilityReportBillerOption[];
    statuses: { value: string; label: string }[];
    companies?: UtilityReportCompanyOption[];
    domains?: UtilityReportDomainOption[];
    retailers?: UtilityReportRetailerOption[];
  };
  items: UtilityTransactionRecord[];
}

export function extractUtilityError(err: unknown, fallback: string): string {
  const e = err as { response?: { data?: { detail?: unknown; message?: unknown } }; message?: unknown };
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  const msg = e?.response?.data?.message || e?.message;
  if (typeof msg === "string" && msg.trim()) return msg;
  return fallback;
}

const inflightCatalogRequests = new Map<string, Promise<UtilityCatalogResponse>>();

export const utilityBbpsApi = {
  getCatalog: async (
    arg?: string | UtilityCatalogQuery,
    requestOptions?: { signal?: AbortSignal }
  ): Promise<UtilityCatalogResponse> => {
    const query: UtilityCatalogQuery =
      typeof arg === "string" ? (arg ? { category_code: arg } : {}) : arg || {};
    const params: Record<string, any> = {};
    if (query.category_code) params.category_code = query.category_code;
    if (query.biller_id) params.biller_id = query.biller_id;
    if (query.include_schemas !== undefined) params.include_schemas = query.include_schemas;
    if (query.include_billers !== undefined) params.include_billers = query.include_billers;
    if (query.include_wallet !== undefined) params.include_wallet = query.include_wallet;
    if (query.include_mpin !== undefined) params.include_mpin = query.include_mpin;
    if (query.search) params.search = query.search;
    if (query.page !== undefined) params.page = query.page;
    if (query.page_size !== undefined) params.page_size = query.page_size;
    if (query.force_refresh) params.force_refresh = true;

    const dedupKey = JSON.stringify(params);
    if (!requestOptions?.signal && !query.force_refresh) {
      const existing = inflightCatalogRequests.get(dedupKey);
      if (existing) return existing;
    }

    const reqPromise = apiClient
      .get("/bbps/utility/catalog", {
        params: Object.keys(params).length ? params : undefined,
        signal: requestOptions?.signal,
      })
      .then((res) => res.data as UtilityCatalogResponse)
      .finally(() => {
        inflightCatalogRequests.delete(dedupKey);
      });

    if (!requestOptions?.signal && !query.force_refresh) {
      inflightCatalogRequests.set(dedupKey, reqPromise);
    }
    return reqPromise;
  },

  fetchDthPlans: async (payload: { biller_id: string; circle_id: string; force_refresh?: boolean }) => {
    const res = await apiClient.post("/bbps/utility/dth/plans", payload);
    return res.data as { source: string; operator_name: string; plans: UtilityDthPlan[] };
  },

  fetchBill: async (payload: {
    category_code: string;
    biller_id: string;
    inputs: Record<string, any>;
  }) => {
    const res = await apiClient.post("/bbps/utility/fetch-bill", payload);
    return res.data as { success: boolean; bill: UtilityTransactionRecord };
  },

  payBill: async (payload: {
    order_id: string;
    confirmed_amount?: number;
    consumer_mobile_no?: string;
    idempotency_key: string;
    mpin?: string;
  }) => {
    const res = await apiClient.post("/bbps/utility/pay", payload);
    return res.data as { success: boolean; transaction: UtilityTransactionRecord };
  },

  checkStatus: async (orderId: string) => {
    const res = await apiClient.post(`/bbps/utility/status/${encodeURIComponent(orderId)}`);
    return res.data as { success: boolean; transaction: UtilityTransactionRecord };
  },

  listTransactions: async (
    params?: UtilityTransactionsQuery,
    requestOptions?: { signal?: AbortSignal }
  ) => {
    const res = await apiClient.get("/bbps/utility/transactions", {
      params,
      signal: requestOptions?.signal,
    });
    return res.data as UtilityTransactionsResponse;
  },

  getTransactionDetail: async (
    orderId: string,
    opts?: { portal?: "retailer" | "admin"; signal?: AbortSignal }
  ) => {
    const res = await apiClient.get(`/bbps/utility/transactions/${encodeURIComponent(orderId)}`, {
      params: opts?.portal ? { portal: opts.portal } : undefined,
      signal: opts?.signal,
    });
    return res.data as { success: boolean; transaction: UtilityTransactionRecord };
  },

  downloadReport: async (
    fmt: "csv" | "xlsx",
    params?: Omit<UtilityTransactionsQuery, "page" | "limit" | "sort_by" | "sort_dir">
  ) => {
    const res = await apiClient.get("/bbps/utility/reports/export", {
      params: { fmt, ...params },
      responseType: "blob",
    });
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", fmt === "xlsx" ? "utility_bill_report.xlsx" : "utility_bill_report.csv");
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },
};
