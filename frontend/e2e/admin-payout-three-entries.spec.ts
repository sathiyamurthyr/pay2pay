import { test, expect } from "@playwright/test";

function makeAdminJwt() {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: "22222222-2222-2222-2222-222222222222",
      role: "SUPER_ADMIN",
      user_type: "ADMIN",
      is_super_admin: true,
      company_ref_id: 1,
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  ).toString("base64url");
  return `${header}.${payload}.sig`;
}

test("Admin Transactions Report renders 3 separate Payout DR entries with sequential balances and TEST badge", async ({
  page,
  context,
}, testInfo) => {
  test.setTimeout(60000);
  const baseUrl = (testInfo.project.use.baseURL as string) || "http://127.0.0.1:3100";
  const jwt = makeAdminJwt();

  await context.addCookies([
    { name: "p2p_admin_token", value: jwt, url: baseUrl },
    { name: "p2p_access_token", value: jwt, url: baseUrl },
    { name: "p2p_user_role", value: "SUPER_ADMIN", url: baseUrl },
    { name: "p2p_remember_session", value: "true", url: baseUrl },
    { name: "p2p_account_access", value: "ALLOWED", url: baseUrl },
  ]);

  await page.addInitScript((token: string) => {
    const adminUser = {
      id: "22222222-2222-2222-2222-222222222222",
      role: "SUPER_ADMIN",
      user_type: "ADMIN",
      company_ref_id: 1,
      company_name: "Near4You",
      name: "Admin User",
    };
    localStorage.setItem("p2p_admin_token", token);
    localStorage.setItem("p2p_access_token", token);
    localStorage.setItem("p2p_user_role", "SUPER_ADMIN");
    localStorage.setItem("p2p_user", JSON.stringify(adminUser));
    localStorage.setItem("user_info", JSON.stringify(adminUser));
    localStorage.setItem("token", token);
  }, jwt);

  await page.route("**/api/v1/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "22222222-2222-2222-2222-222222222222",
        company_ref_id: 1,
        company_code: "NEAR4YOU",
        company_name: "Near4You",
        role: "SUPER_ADMIN",
        user_type: "ADMIN",
      }),
    });
  });

  await page.route("**/api/v1/admin/reports/transactions/filters**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: {
          companies: [{ id: "c1", name: "Near4You", code: "N4Y" }],
          user_types: [
            { user_type_ref_id: 2, code: "RETAILER", name: "Retailer" },
            { user_type_ref_id: 3, code: "DISTRIBUTOR", name: "Distributor" },
            { user_type_ref_id: 4, code: "SD", name: "Super Distributor" },
          ],
          services: ["PAYOUT", "PAYIN_TOPUP"],
          vendors: ["MOCK_SANDBOX"],
          sources: [{ code: "SERVICE", name: "Service" }],
          statuses: ["SUCCESS", "FAILED", "REVERSED"],
        },
      }),
    });
  });

  const threeEntries = [
    {
      id: "mock-103",
      txn_id: "TEST-PAY-100SPLIT",
      ref_id: "TPAY-GST-TEST-PAY-100SPLIT",
      date: "13-Dec-2026",
      time: "01:10:00 PM",
      date_time: "13-Dec-2026 01:10 PM",
      created_at: "2026-12-13T13:10:00+05:30",
      company_id: "c1",
      company_name: "Near4You",
      company_code: "N4Y",
      user_id: "ret-1",
      user_name: "Ramesh Telecom",
      user_code: "N4U-R101",
      user_mobile: "9876543210",
      user_type_ref_id: 2,
      user_type: "RETAILER",
      user_type_name: "Retailer",
      vendor_name: "MOCK_SANDBOX",
      service_name: "PAYOUT",
      transaction_source: "SERVICE",
      transaction_type: "DEBIT",
      entry_type: "DEBIT",
      cr: 0.0,
      dr: 3.0,
      amount: 3.0,
      opening_balance: 878.0,
      closing_balance: 875.0,
      status: "SUCCESS",
      service_reference: "TPAY-GST-TEST-PAY-100SPLIT",
      vendor_reference: "TPAY-GST-TEST-PAY-100SPLIT",
      narration: "[TEST MODE] GST on Payout Service Charges (TID: TEST-PAY-100SPLIT)",
      wallet_type: "TEST_WALLET",
      is_mock: true,
      created_by: "TEST_MODE_ENGINE",
    },
    {
      id: "mock-102",
      txn_id: "TEST-PAY-100SPLIT",
      ref_id: "TPAY-CHG-TEST-PAY-100SPLIT",
      date: "13-Dec-2026",
      time: "01:10:00 PM",
      date_time: "13-Dec-2026 01:10 PM",
      created_at: "2026-12-13T13:10:00+05:30",
      company_id: "c1",
      company_name: "Near4You",
      company_code: "N4Y",
      user_id: "ret-1",
      user_name: "Ramesh Telecom",
      user_code: "N4U-R101",
      user_mobile: "9876543210",
      user_type_ref_id: 2,
      user_type: "RETAILER",
      user_type_name: "Retailer",
      vendor_name: "MOCK_SANDBOX",
      service_name: "PAYOUT",
      transaction_source: "SERVICE",
      transaction_type: "DEBIT",
      entry_type: "DEBIT",
      cr: 0.0,
      dr: 22.0,
      amount: 22.0,
      opening_balance: 900.0,
      closing_balance: 878.0,
      status: "SUCCESS",
      service_reference: "TPAY-CHG-TEST-PAY-100SPLIT",
      vendor_reference: "TPAY-CHG-TEST-PAY-100SPLIT",
      narration: "[TEST MODE] Payout Service Charges (TID: TEST-PAY-100SPLIT)",
      wallet_type: "TEST_WALLET",
      is_mock: true,
      created_by: "TEST_MODE_ENGINE",
    },
    {
      id: "mock-101",
      txn_id: "TEST-PAY-100SPLIT",
      ref_id: "TPAY-PRIN-TEST-PAY-100SPLIT",
      date: "13-Dec-2026",
      time: "01:10:00 PM",
      date_time: "13-Dec-2026 01:10 PM",
      created_at: "2026-12-13T13:10:00+05:30",
      company_id: "c1",
      company_name: "Near4You",
      company_code: "N4Y",
      user_id: "ret-1",
      user_name: "Ramesh Telecom",
      user_code: "N4U-R101",
      user_mobile: "9876543210",
      user_type_ref_id: 2,
      user_type: "RETAILER",
      user_type_name: "Retailer",
      vendor_name: "MOCK_SANDBOX",
      service_name: "PAYOUT",
      transaction_source: "SERVICE",
      transaction_type: "DEBIT",
      entry_type: "DEBIT",
      cr: 0.0,
      dr: 100.0,
      amount: 100.0,
      opening_balance: 1000.0,
      closing_balance: 900.0,
      status: "SUCCESS",
      service_reference: "TPAY-PRIN-TEST-PAY-100SPLIT",
      vendor_reference: "TPAY-PRIN-TEST-PAY-100SPLIT",
      narration: "[TEST MODE] Payout Principal Amount (TID: TEST-PAY-100SPLIT)",
      wallet_type: "TEST_WALLET",
      is_mock: true,
      created_by: "TEST_MODE_ENGINE",
    },
  ];

  await page.route("**/api/v1/admin/reports/transactions/summary**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: {
          total_credit: 0,
          total_debit: 125.0,
          net_movement: -125.0,
          total_count: 3,
          total_amount: 125.0,
          successful_count: 3,
          pending_count: 0,
          failed_count: 0,
          reversed_count: 0,
        },
      }),
    });
  });

  await page.route("**/api/v1/admin/reports/transactions?*", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: {
          items: threeEntries,
          pagination: { page: 1, limit: 25, total: 3, total_pages: 1 },
        },
      }),
    });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/admin/reports/transactions", { waitUntil: "domcontentloaded" });

  await expect(page.getByText("TPAY-PRIN-TEST-PAY-100SPLIT").first()).toBeVisible({ timeout: 20000 });
  await expect(page.getByText("TPAY-CHG-TEST-PAY-100SPLIT").first()).toBeVisible();
  await expect(page.getByText("TPAY-GST-TEST-PAY-100SPLIT").first()).toBeVisible();
  await expect(page.getByText("[TEST MODE] Payout Principal Amount (TID: TEST-PAY-100SPLIT)").first()).toBeVisible();
  await expect(page.getByText("[TEST MODE] Payout Service Charges (TID: TEST-PAY-100SPLIT)").first()).toBeVisible();
  await expect(page.getByText("[TEST MODE] GST on Payout Service Charges (TID: TEST-PAY-100SPLIT)").first()).toBeVisible();
  expect(await page.getByText("TEST / MOCK", { exact: true }).count()).toBe(3);
  await expect(page.getByText("₹100.00").first()).toBeVisible();
  await expect(page.getByText("₹22.00").first()).toBeVisible();
  await expect(page.getByText("₹3.00").first()).toBeVisible();
});
