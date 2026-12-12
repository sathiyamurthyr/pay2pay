import apiClient from "@/lib/api";

export interface MobileRechargeOperator {
  operator_ref_id: number;
  service_mode: "PREPAID" | "POSTPAID";
  operator_code: string;
  operator_name: string;
  earthlypath_op_code?: string | null;
  has_verified_provider_code: boolean;
  supports_plan_fetch: boolean;
  supports_bill_fetch: boolean;
  min_amount: number;
  max_amount: number;
  logo_url?: string | null;
  is_active: boolean;
}

export interface MobileRechargeCircle {
  circle_ref_id: number;
  circle_id: string;
  circle_name: string;
}

export interface MobileRechargeMpinConfig {
  mpin_enabled: boolean;
  mpin_locked: boolean;
  mpin_length: 4 | 6;
  max_attempts?: number;
  failed_attempts?: number;
}

export interface MobileRechargeRule {
  rule_ref_id: number;
  cmp_ref_id?: number;
  user_type_ref_id: number;
  service_mode: "PREPAID" | "POSTPAID";
  operator_code?: string | null;
  is_service_enabled: boolean;
  allow_custom_prepaid_amount: boolean;
  commission_type: "NONE" | "PERCENTAGE" | "FIXED";
  commission_value: number;
  vendor_commission_type?: "NONE" | "PERCENTAGE" | "FIXED";
  vendor_commission_value?: number;
  vendor_gst_applicable?: boolean;
  vendor_gst_rate?: number;
  company_commission_type?: "NONE" | "PERCENTAGE" | "FIXED";
  company_commission_value?: number;
  company_gst_applicable?: boolean;
  company_gst_rate?: number;
  fee_type: "NONE" | "PERCENTAGE" | "FIXED" | "PERCENT_PLUS_FIXED";
  fee_value: number;
  fixed_fee: number;
  gst_percent: number;
  min_amount: number;
  max_amount: number;
}

export interface MobileRechargePlan {
  plan_ref_id: number;
  category: string;
  amount: number;
  validity: string;
  description: string;
  last_update?: string | null;
}

export interface PostpaidBillFetchData {
  fetch_reference: string;
  bill_fetch_ref_id: number;
  mobile_number: string;
  masked_mobile: string;
  operator_code: string;
  operator_name: string;
  logo_url?: string | null;
  consumer_no: string;
  consumer_name?: string | null;
  bill_date?: string | null;
  due_date?: string | null;
  bill_validation_id: string;
  bill_amount: number;
  service_fee: number;
  gst_amount: number;
  commission_amount: number;
  total_debit_amount: number;
  expires_at: string;
}

export interface MockScenarioOption {
  code: string;
  label: string;
  description: string;
}

export interface RechargeStatusSummary {
  environment: string;
  execution_mode: "MOCK" | "LIVE" | "BLOCKED";
  recharge_enabled: boolean;
  is_mock: boolean;
  is_live: boolean;
  warning_message?: string | null;
  block_reason?: string | null;
}

export interface MobileRechargeTransaction {
  transaction_ref_id: number;
  public_id: string;
  order_id: string;
  cmp_ref_id: number;
  user_type_ref_id: number;
  user_ref_id: number;
  retailer_code?: string | null;
  retailer_name?: string | null;
  service_mode: "PREPAID" | "POSTPAID";
  mobile_number: string;
  masked_mobile: string;
  operator_code: string;
  operator_name: string;
  logo_url?: string | null;
  circle_id?: string | null;
  circle_name?: string | null;
  plan_category?: string | null;
  plan_validity?: string | null;
  plan_description?: string | null;
  bill_validation_id?: string | null;
  consumer_name?: string | null;
  bill_date?: string | null;
  due_date?: string | null;
  recharge_amount: number;
  service_fee: number;
  gst_amount: number;
  commission_amount: number;
  total_debit_amount: number;
  opening_balance?: number | null;
  closing_balance?: number | null;
  wallet_debit_txn_id?: string | null;
  commission_credit_txn_id?: string | null;
  commission_credit_status?: string | null;
  reversal_txn_id?: string | null;
  reversal_status?: string | null;
  reversal_amount?: number | null;
  reversal_confirmed?: boolean;
  vendor_code: string;
  vendor_txn_id?: string | null;
  operator_ref?: string | null;
  voucher_code?: string | null;
  execution_environment?: string | null;
  execution_mode?: "MOCK" | "LIVE" | string | null;
  is_mock?: boolean;
  mock_scenario?: string | null;
  status_message?: string | null;
  vendor_status_message?: string | null;
  customer_title?: string | null;
  customer_message?: string | null;
  status: "INITIATED" | "PENDING" | "SUCCESS" | "FAILED" | "REVERSED";
  is_idempotent?: boolean;
  created_at?: string | null;
  completed_at?: string | null;
}

export function extractApiError(err: unknown, fallback: string): string {
  const e = err as {
    response?: { data?: { detail?: unknown; message?: unknown } };
    message?: unknown;
  };
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  const msg = e?.response?.data?.message || e?.message;
  if (typeof msg === "string" && msg.trim()) return msg;
  return fallback;
}

export const mobileRechargeApi = {
  getCatalog: async (serviceMode?: "PREPAID" | "POSTPAID", signal?: AbortSignal) => {
    const res = await apiClient.get("/mobile-recharge/catalog", {
      params: serviceMode ? { service_mode: serviceMode } : undefined,
      signal,
    });
    return res.data as {
      prepaid_enabled: boolean;
      postpaid_enabled: boolean;
      is_mock_mode?: boolean;
      recharge_enabled?: boolean;
      mode_label?: string;
      can_select_mock_scenario?: boolean;
      mock_scenarios?: MockScenarioOption[];
      mock_wallet_balance?: number | null;
      mpin_config?: MobileRechargeMpinConfig;
      operators: MobileRechargeOperator[];
      circles: MobileRechargeCircle[];
      rules: MobileRechargeRule[];
    };
  },

  fetchPrepaidPlans: async (payload: {
    operator_code: string;
    circle_id: string;
    force_refresh?: boolean;
  }) => {
    const res = await apiClient.post("/mobile-recharge/prepaid/plans", payload);
    return res.data as {
      source: string;
      operator_code: string;
      operator_name: string;
      circle_id: string;
      circle_name: string;
      categories: string[];
      plans: MobileRechargePlan[];
    };
  },

  submitPrepaidRecharge: async (payload: {
    mobile_number: string;
    operator_code: string;
    circle_id: string;
    plan_ref_id?: number;
    amount?: number;
    idempotency_key: string;
    mpin?: string;
    mock_scenario?: string;
  }) => {
    const res = await apiClient.post("/mobile-recharge/prepaid/recharge", payload);
    return res.data as { success: boolean; transaction: MobileRechargeTransaction };
  },

  fetchPostpaidBill: async (payload: {
    mobile_number: string;
    operator_code: string;
  }) => {
    const res = await apiClient.post("/mobile-recharge/postpaid/fetch-bill", payload);
    return res.data as { success: boolean; bill: PostpaidBillFetchData };
  },

  payPostpaidBill: async (payload: {
    fetch_reference: string;
    confirmed_amount: number;
    idempotency_key: string;
    mpin?: string;
    mock_scenario?: string;
  }) => {
    const res = await apiClient.post("/mobile-recharge/postpaid/pay-bill", payload);
    return res.data as { success: boolean; transaction: MobileRechargeTransaction };
  },

  syncStatus: async (orderId: string, mockScenario?: string) => {
    const res = await apiClient.post(
      `/mobile-recharge/status/${encodeURIComponent(orderId)}`,
      undefined,
      { params: mockScenario ? { mock_scenario: mockScenario } : undefined }
    );
    return res.data as { success: boolean; transaction: MobileRechargeTransaction };
  },

  listTransactions: async (
    params?: {
      service_mode?: string;
      status?: string;
      execution_mode?: string;
      search?: string;
      cursor?: string;
      limit?: number;
    },
    signal?: AbortSignal
  ) => {
    const res = await apiClient.get("/mobile-recharge/transactions", { params, signal });
    return res.data as {
      count: number;
      items: MobileRechargeTransaction[];
      has_more: boolean;
      next_cursor: string | null;
      limit: number;
    };
  },

  getTransaction: async (orderId: string, signal?: AbortSignal) => {
    const res = await apiClient.get(
      `/mobile-recharge/transactions/${encodeURIComponent(orderId)}`,
      { signal }
    );
    return res.data as { success: boolean; transaction: MobileRechargeTransaction };
  },

  // ── Admin Configuration & Monitoring ──
  getAdminOverview: async (cmpRefId?: number) => {
    const res = await apiClient.get("/mobile-recharge/admin/overview", {
      params: cmpRefId ? { cmp_ref_id: cmpRefId } : undefined,
    });
    return res.data as {
      cmp_ref_id: number;
      recharge_status?: RechargeStatusSummary;
      vendor: {
        vendor_code: string;
        vendor_name: string;
        base_url: string;
        authorised_key_masked: string;
        token_key_masked: string;
        using_shared_bbps_credentials: boolean;
        has_callback_secret: boolean;
        timeout_seconds: number;
        is_active: boolean;
      };
      prepaid_enabled: boolean;
      postpaid_enabled: boolean;
      operators: MobileRechargeOperator[];
      circles_count: number;
      rules: MobileRechargeRule[];
    };
  },

  updateVendorConfig: async (payload: {
    cmp_ref_id?: number;
    base_url: string;
    authorised_key?: string;
    token_key?: string;
    callback_secret?: string;
    timeout_seconds: number;
    is_active: boolean;
  }) => {
    const res = await apiClient.put("/mobile-recharge/admin/vendor-config", payload);
    return res.data;
  },

  upsertOperator: async (payload: {
    cmp_ref_id?: number;
    service_mode: "PREPAID" | "POSTPAID";
    operator_code: string;
    operator_name: string;
    earthlypath_op_code?: string | null;
    is_verified_code: boolean;
    is_active: boolean;
    min_amount: number;
    max_amount: number;
    logo_url?: string | null;
  }) => {
    const res = await apiClient.put("/mobile-recharge/admin/operators", payload);
    return res.data;
  },

  upsertRule: async (payload: {
    cmp_ref_id?: number;
    user_type_ref_id: number;
    service_mode: "PREPAID" | "POSTPAID";
    operator_code?: string | null;
    is_service_enabled: boolean;
    allow_custom_prepaid_amount: boolean;
    commission_type: "NONE" | "PERCENTAGE" | "FIXED";
    commission_value: number;
    vendor_commission_type?: "NONE" | "PERCENTAGE" | "FIXED";
    vendor_commission_value?: number;
    vendor_gst_applicable?: boolean;
    vendor_gst_rate?: number;
    company_commission_type?: "NONE" | "PERCENTAGE" | "FIXED";
    company_commission_value?: number;
    company_gst_applicable?: boolean;
    company_gst_rate?: number;
    fee_type: "NONE" | "PERCENTAGE" | "FIXED" | "PERCENT_PLUS_FIXED";
    fee_value: number;
    fixed_fee: number;
    gst_percent: number;
    min_amount: number;
    max_amount: number;
  }) => {
    const res = await apiClient.put("/mobile-recharge/admin/rules", payload);
    return res.data;
  },

  getProviderBalance: async (cmpRefId?: number) => {
    const res = await apiClient.get("/mobile-recharge/admin/provider-balance", {
      params: cmpRefId ? { cmp_ref_id: cmpRefId } : undefined,
    });
    return res.data as { vendor_code: string; balance: number; status_code?: string; message?: string };
  },

  listAdminTransactions: async (params?: {
    cmp_ref_id?: number;
    service_mode?: string;
    status?: string;
    execution_mode?: string;
    search?: string;
    date_from?: string;
    date_to?: string;
    limit?: number;
  }) => {
    const res = await apiClient.get("/mobile-recharge/admin/transactions", { params });
    return res.data as { count: number; items: MobileRechargeTransaction[] };
  },

  syncAdminStatus: async (orderId: string, cmpRefId?: number, mockScenario?: string) => {
    const res = await apiClient.post(
      `/mobile-recharge/admin/transactions/${encodeURIComponent(orderId)}/sync-status`,
      undefined,
      {
        params: {
          ...(cmpRefId ? { cmp_ref_id: cmpRefId } : {}),
          ...(mockScenario ? { mock_scenario: mockScenario } : {}),
        },
      }
    );
    return res.data as { success: boolean; transaction: MobileRechargeTransaction };
  },
};
