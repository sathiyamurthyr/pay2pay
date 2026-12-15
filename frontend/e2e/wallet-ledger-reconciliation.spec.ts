import { test, expect } from "@playwright/test";

function makeJwt(role: "RETAILER" | "ADMIN") {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: role === "ADMIN" ? "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa" : "11111111-1111-1111-1111-111111111111",
      role,
      user_type: role,
      user_type_ref_id: role === "ADMIN" ? 1 : 2,
      company_ref_id: 1,
      retailer_ref_id: role === "RETAILER" ? 1 : undefined,
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  ).toString("base64url");
  return `${header}.${payload}.sig`;
}

const SAMPLE_RECONCILIATION = {
  main_wallet: {
    wallet_type: "MAIN",
    db_balance: 9644.3,
    has_db_wallet: true,
    ledger_opening_balance: 10000.0,
    period_opening_balance: 10000.0,
    total_credit: 801.0,
    total_debit: 1156.7,
    period_credit: 801.0,
    period_debit: 1156.7,
    expected_closing_balance: 9644.3,
    latest_ledger_closing_balance: 9644.3,
    variance: 0.0,
    is_reconciled: true,
    entry_count: 11,
    latest_txn_id: "LIVE-MR-1",
    latest_created_at: "2026-12-13T10:15:00+05:30",
  },
  test_wallet: {
    wallet_type: "TEST_WALLET",
    db_balance: 98058.71,
    has_db_wallet: true,
    ledger_opening_balance: 100000.0,
    period_opening_balance: 100000.0,
    total_credit: 1.0,
    total_debit: 1942.29,
    period_credit: 1.0,
    period_debit: 1942.29,
    expected_closing_balance: 98058.71,
    latest_ledger_closing_balance: 98058.71,
    variance: 0.0,
    is_reconciled: true,
    entry_count: 4,
    latest_txn_id: "MOCK-GST-666",
    latest_created_at: "2026-12-13T10:25:00+05:30",
  },
  has_mixed_wallets: true,
  mixed_wallet_difference: 88414.41,
  recommended_wallet_filter: "MAIN",
  message:
    "Main Wallet is reconciled at ₹9,644.30 (11 ledger entries). Separate Isolated Test Wallet holds ₹98,058.71 across 4 sandbox entries (₹88,414.41 difference from Main Wallet).",
};

test.describe("Wallet Balance vs Running Ledger Reconciliation UI", () => {
  test("Retailer Wallet Ledger displays Main vs Isolated Test Wallet reconciliation and wallet filter", async ({
    page,
    context,
  }, testInfo) => {
    test.setTimeout(60000);
    const baseUrl =
      process.env.PLAYWRIGHT_BASE_URL ||
      (testInfo.project.use.baseURL as string) ||
      "http://127.0.0.1:3105";
    const jwt = makeJwt("RETAILER");

    await context.addCookies([
      { name: "p2p_retailer_token", value: jwt, url: baseUrl },
      { name: "p2p_access_token", value: jwt, url: baseUrl },
      { name: "p2p_user_role", value: "RETAILER", url: baseUrl },
      { name: "p2p_user_type_ref_id", value: "2", url: baseUrl },
      { name: "p2p_remember_session", value: "true", url: baseUrl },
      { name: "p2p_account_access", value: "ALLOWED", url: baseUrl },
      { name: "p2p_destination", value: "DASHBOARD", url: baseUrl },
    ]);

    await page.addInitScript((token: string) => {
      const fakeUser = {
        id: "11111111-1111-1111-1111-111111111111",
        user_ref_id: 1,
        user_type_ref_id: 2,
        company_ref_id: 1,
        company_id: "c1111111-1111-1111-1111-111111111111",
        company_name: "Near4You",
        role: "RETAILER",
        user_type: "RETAILER",
        name: "Ramesh Kumar",
        retailer_code: "N4U-R669426",
      };
      localStorage.setItem("p2p_retailer_token", token);
      localStorage.setItem("p2p_access_token", token);
      localStorage.setItem("p2p_user_role", "RETAILER");
      localStorage.setItem("p2p_user_type_ref_id", "2");
      localStorage.setItem("p2p_remember_session", "true");
      localStorage.setItem("p2p_retailer_user", JSON.stringify(fakeUser));
      localStorage.setItem("user_info", JSON.stringify(fakeUser));
      localStorage.setItem("token", token);
      localStorage.setItem("user", JSON.stringify(fakeUser));
    }, jwt);

    let headerWalletCalls = 0;
    const requestedWallets: string[] = [];

    // Fallback for background layout telemetry/config APIs so tests do not stall on missing local backend
    await page.route("**/api/v1/**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ success: true, data: {} }),
      });
    });

    await page.route("**/api/v1/auth/me", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "11111111-1111-1111-1111-111111111111",
          user_ref_id: 1,
          company_ref_id: 1,
          company_code: "NEAR4YOU",
          company_name: "Near4You",
          role: "RETAILER",
          user_type: "RETAILER",
        }),
      });
    });

    await page.route("**/api/v1/payout/dashboard/retailer/header-wallet*", async (route) => {
      headerWalletCalls += 1;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          wallet_balance: 9644.3,
          main_wallet_balance: 9644.3,
          test_wallet_balance: 98058.71,
          wallet: {
            balance: 9644.3,
            main_balance: 9644.3,
            test_balance: 98058.71,
            currency: "INR",
          },
          wallet_reconciliation: SAMPLE_RECONCILIATION,
        }),
      });
    });

    const mockRows = [
      {
        id: "m-gst",
        s_no: 1,
        txn_id: "MOCK-MR-666",
        original_txn_id: "MOCK-MR-666",
        ref_id: "MOCK-GST-666",
        service: "GST",
        raw_service: "MOCK_GST",
        service_display: "GST Debit (18% on Commission)",
        type: "DR",
        entry_type: "DEBIT",
        amount: 0.18,
        opening_bal: 98058.89,
        balance_before: 98058.89,
        balance_after: 98058.71,
        closing_bal: 98058.71,
        status: "SUCCESS",
        description: "[MOCK] GST Debit (18% on Commission)",
        wallet: "TEST_WALLET",
        is_mock: true,
        date_time: "2026-12-13T10:25:00+05:30",
      },
      {
        id: "m-comm",
        s_no: 2,
        txn_id: "MOCK-MR-666",
        original_txn_id: "MOCK-MR-666",
        ref_id: "MOCK-COMM-666",
        service: "COMMISSION",
        raw_service: "MOCK_COMMISSION",
        service_display: "Commission Credit",
        type: "CR",
        entry_type: "CREDIT",
        amount: 1.0,
        opening_bal: 98057.89,
        balance_before: 98057.89,
        balance_after: 98058.89,
        closing_bal: 98058.89,
        status: "SUCCESS",
        description: "[MOCK] Commission Credit",
        wallet: "TEST_WALLET",
        is_mock: true,
        date_time: "2026-12-13T10:24:59+05:30",
      },
      {
        id: "m-mr",
        s_no: 3,
        txn_id: "MOCK-MR-666",
        original_txn_id: "MOCK-MR-666",
        ref_id: "MOCK-DR-666",
        service: "MOBILE_RECHARGE",
        raw_service: "MOBILE_PREPAID_RECHARGE",
        service_display: "Mobile Prepaid Recharge",
        type: "DR",
        entry_type: "DEBIT",
        amount: 666.0,
        opening_bal: 98723.89,
        balance_before: 98723.89,
        balance_after: 98057.89,
        closing_bal: 98057.89,
        status: "SUCCESS",
        description: "[MOCK] Mobile Prepaid Recharge",
        wallet: "TEST_WALLET",
        is_mock: true,
        date_time: "2026-12-13T10:24:58+05:30",
      },
      {
        id: "live-mr",
        s_no: 4,
        txn_id: "LIVE-MR-1",
        original_txn_id: "LIVE-MR-1",
        ref_id: "MR-1",
        service: "MOBILE_RECHARGE",
        raw_service: "MOBILE_PREPAID_RECHARGE",
        service_display: "Mobile Prepaid Recharge",
        type: "DR",
        entry_type: "DEBIT",
        amount: 331.52,
        opening_bal: 9975.0,
        balance_before: 9975.0,
        balance_after: 9644.3,
        closing_bal: 9644.3,
        status: "SUCCESS",
        description: "Mobile Prepaid Recharge (Live Main Wallet)",
        wallet: "MAIN",
        is_mock: false,
        date_time: "2026-12-13T10:15:00+05:30",
      },
    ];

    await page.route("**/api/v1/transactions/report*", async (route) => {
      const url = new URL(route.request().url());
      const w = url.searchParams.get("wallet") || "ALL";
      requestedWallets.push(w);
      const filtered = w === "ALL" ? mockRows : mockRows.filter((r) => r.wallet === w);
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: filtered,
          summary: {
            total_count: filtered.length,
            total_credit: 1.0,
            total_debit: 666.18,
            closing_balance: 9644.3,
            main_db_balance: 9644.3,
            main_ledger_closing_balance: 9644.3,
            test_db_balance: 98058.71,
            test_ledger_closing_balance: 98058.71,
            is_main_reconciled: true,
            reconciliation: SAMPLE_RECONCILIATION,
          },
          reconciliation: SAMPLE_RECONCILIATION,
          pagination: { page: 1, limit: 25, total: filtered.length, total_pages: 1 },
        }),
      });
    });

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/retailer/wallet-ledger", { waitUntil: "domcontentloaded" });

    // 1. Main Wallet Reconciliation card shows exact reconciled ₹9,644.30
    await expect(page.getByText("Main Wallet Reconciliation").first()).toBeVisible({ timeout: 20000 });
    await expect(page.getByText("RECONCILED").first()).toBeVisible();
    await expect(page.getByText("₹9,644.30").first()).toBeVisible();

    // 2. Isolated Test Wallet card shows ₹98,058.71 & variance explanation
    await expect(page.getByText("Isolated Test Wallet").first()).toBeVisible();
    await expect(page.getByText("₹98,058.71").first()).toBeVisible();

    // 3. Table shows TEST WALLET and MAIN WALLET badges cleanly on closing balance cells
    await expect(page.getByText("TEST WALLET").first()).toBeVisible();
    await expect(page.getByText("MAIN WALLET").first()).toBeVisible();

    // 4. Clicking "Filter Main Wallet Only" filters API to wallet=MAIN and hides TEST_WALLET rows
    await page.getByRole("button", { name: /Filter Main Wallet Only/i }).click();
    await expect.poll(() => requestedWallets.includes("MAIN")).toBeTruthy();
    await expect(page.getByText("LIVE-MR-1").first()).toBeVisible();
    await expect(page.getByText("MOCK-MR-666")).toHaveCount(0);

    // 5. Clicking Refresh triggers a fresh header-wallet sync (force=true)
    const callsBefore = headerWalletCalls;
    await page.getByRole("button", { name: /Refresh Ledger & Sync Wallet/i }).click();
    await expect.poll(() => headerWalletCalls).toBeGreaterThan(callsBefore);
  });
});
