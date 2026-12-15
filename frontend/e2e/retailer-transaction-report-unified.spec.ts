import { test, expect } from "@playwright/test";

function makeFakeJwt() {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: "11111111-1111-1111-1111-111111111111",
      role: "RETAILER",
      user_type: "RETAILER",
      user_type_ref_id: 2,
      company_ref_id: 1,
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  ).toString("base64url");
  return `${header}.${payload}.sig`;
}

test("Retailer Unified Transaction Report renders PayIn, Payout, Credit Card, QR Code, Recharge and TEST badge", async ({
  page,
  context,
}, testInfo) => {
  test.setTimeout(60000);
  const baseUrl = (testInfo.project.use.baseURL as string) || "http://127.0.0.1:3100";
  const jwt = makeFakeJwt();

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
      user_ref_id: 101,
      user_type_ref_id: 2,
      company_ref_id: 1,
      company_id: "c1111111-1111-1111-1111-111111111111",
      company_name: "Near4You",
      role: "RETAILER",
      user_type: "RETAILER",
      name: "Test Retailer",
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

  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "11111111-1111-1111-1111-111111111111",
        user_ref_id: 101,
        company_ref_id: 1,
        company_code: "NEAR4YOU",
        company_name: "Near4You",
        role: "RETAILER",
        user_type: "RETAILER",
      }),
    });
  });

  const allItems = [
    {
      id: "t1",
      s_no: 1,
      txn_id: "PIN-LIVE-101",
      original_txn_id: "PIN-LIVE-101",
      ref_id: "PG-101",
      service: "PAYIN",
      raw_service: "PAYIN",
      service_display: "PayIn (Add Money)",
      type: "CR",
      amount: 1000.0,
      balance_before: 0,
      balance_after: 980.0,
      status: "SUCCESS",
      description: "PayIn Wallet Top-Up (Ramesh Customer / 9876543210)",
      wallet: "MAIN",
      is_mock: false,
      date_time: "2026-12-13T10:35:00+05:30",
    },
    {
      id: "t2",
      s_no: 2,
      txn_id: "TEST-PAY-111",
      original_txn_id: "TEST-PAY-111",
      ref_id: "TPAY111",
      service: "PAYOUT_TEST",
      raw_service: "PAYOUT_TEST",
      service_display: "Payout (Test Mode)",
      type: "DR",
      amount: 525.0,
      balance_before: 10000.0,
      balance_after: 9475.0,
      status: "SUCCESS",
      description: "[TEST MODE] BulkPe Payout ₹500 to Suresh",
      wallet: "TEST_WALLET",
      is_mock: true,
      date_time: "2026-12-13T10:34:00+05:30",
    },
    {
      id: "t3",
      s_no: 3,
      txn_id: "CC-LIVE-202",
      original_txn_id: "CC-LIVE-202",
      ref_id: "BBPSCC202",
      service: "CREDIT_CARD",
      raw_service: "CREDIT_CARD",
      service_display: "Credit Card",
      type: "DR",
      amount: 2515.0,
      balance_before: 5000.0,
      balance_after: 2485.0,
      status: "SUCCESS",
      description: "Credit Card Bill – HDFC Card (XXXX4321)",
      wallet: "MAIN",
      is_mock: false,
      date_time: "2026-12-13T10:33:00+05:30",
    },
    {
      id: "t4",
      s_no: 4,
      txn_id: "QR-TEST-303",
      original_txn_id: "QR-TEST-303",
      ref_id: "QR303",
      service: "QR_TEST",
      raw_service: "QR_TEST",
      service_display: "QR Code (Test Mode)",
      type: "CR",
      amount: 350.0,
      balance_before: 9475.0,
      balance_after: 9825.0,
      status: "SUCCESS",
      description: "[TEST MODE] Dynamic QR Payment",
      wallet: "TEST_WALLET",
      is_mock: true,
      date_time: "2026-12-13T10:32:00+05:30",
    },
    {
      id: "t5",
      s_no: 5,
      txn_id: "MR-TEST-404",
      original_txn_id: "MR-TEST-404",
      ref_id: "MR404",
      service: "MOBILE_PREPAID_RECHARGE",
      raw_service: "MOBILE_PREPAID_RECHARGE",
      service_display: "Prepaid Recharge",
      type: "DR",
      amount: 199.0,
      balance_before: 9825.0,
      balance_after: 9626.0,
      status: "SUCCESS",
      description: "[TEST MODE] Airtel Prepaid (9876543210)",
      wallet: "TEST_WALLET",
      is_mock: true,
      date_time: "2026-12-13T10:31:00+05:30",
    },
  ];

  await page.route("**/api/v1/transactions/report**", async (route) => {
    const url = new URL(route.request().url());
    const svc = url.searchParams.get("service") || "ALL";
    const filtered =
      svc === "ALL"
        ? allItems
        : allItems.filter((it) => it.service.toUpperCase().includes(svc.toUpperCase()));
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        summary: {
          total_transactions: filtered.length,
          total_volume: 4589.0,
          total_credit: 1350.0,
          total_debit: 3239.0,
          successful_transactions: filtered.length,
          pending_transactions: 0,
          failed_transactions: 0,
          reversed_transactions: 0,
        },
        data: filtered,
        pagination: {
          page: 1,
          limit: 20,
          total_records: filtered.length,
          total_pages: 1,
        },
      }),
    });
  });

  await page.route("**/api/v1/transactions/TEST-PAY-111", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: {
          transaction: {
            txn_id: "TEST-PAY-111",
            original_txn_id: "TEST-PAY-111",
            ref_id: "TPAY111",
            service: "Payout (Test Mode)",
            entry_type: "DR",
            status: "SUCCESS",
            created_at: "2026-12-13T10:34:00+05:30",
          },
          financial: {
            amount: 500.0,
            charge: 22.0,
            gst: 3.0,
            commission: 0,
            tds: 0,
            total_debit: 525.0,
            total_credit: 0,
          },
          wallet: {
            opening_balance: 10000.0,
            closing_balance: 9475.0,
          },
          party: {
            company: "Near4You",
            retailer: "Test Retailer (N4U-R101)",
          },
          service_details: {
            execution_mode: "TEST_MODE",
            wallet_type: "TEST_WALLET",
            mock_scenario: "SUCCESS",
          },
          processing: {
            status: "SUCCESS",
            gateway: "MOCK_SANDBOX",
            channel: "IMPS",
          },
          comments: "[TEST MODE] BulkPe Payout ₹500 to Suresh",
          ledger_entries: [
            {
              txn_id: "TEST-PAY-111",
              entry_type: "DR",
              amount: 525.0,
              balance_before: 10000.0,
              balance_after: 9475.0,
              narration: "[TEST MODE] BulkPe Payout ₹500 to Suresh",
              status: "SUCCESS",
            },
          ],
        },
      }),
    });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/reports/transactions", { waitUntil: "domcontentloaded" });

  await expect(page.getByText("PIN-LIVE-101").first()).toBeVisible({ timeout: 20000 });
  await expect(page.getByText("TEST-PAY-111").first()).toBeVisible();
  await expect(page.getByText("CC-LIVE-202").first()).toBeVisible();
  await expect(page.getByText("QR-TEST-303").first()).toBeVisible();
  await expect(page.getByText("MR-TEST-404").first()).toBeVisible();

  // Verify TEST badge chips are shown for Test Mode rows
  expect(await page.getByText("TEST", { exact: true }).count()).toBeGreaterThanOrEqual(3);

  // Open detail drawer on TEST-PAY-111
  await page.getByText("TEST-PAY-111").first().click();
  await expect(page.getByText("Transaction Details").first()).toBeVisible({ timeout: 10000 });
  await expect(page.getByText("9,475.00").first()).toBeVisible({ timeout: 10000 });
});
