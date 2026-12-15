import { test, expect } from "@playwright/test";

function makeAdminJwt() {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: "22222222-2222-2222-2222-222222222222",
      role: "ADMIN",
      user_type: "ADMIN",
      user_type_ref_id: 1,
      company_ref_id: 1,
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  ).toString("base64url");
  return `${header}.${payload}.sig`;
}

const SAMPLE_FILTERS = {
  companies: [{ id: "c1111111-1111-1111-1111-111111111111", name: "Near4You", code: "NEAR4YOU" }],
  user_types: [{ code: "RETAILER", name: "Retailer" }],
  services: ["MOBILE_PREPAID_RECHARGE", "COMMISSION", "PAYIN"],
  vendors: ["EarthlyPath", "Commercial Bank"],
  sources: [
    { code: "SERVICE", name: "Service" },
    { code: "COMMISSION", name: "Commission" },
  ],
  statuses: ["SUCCESS", "FAILED", "REVERSED"],
};

const SAMPLE_ITEMS = [
  {
    id: "1",
    txn_id: "N4YPR202612120001",
    ref_id: "N4YPR202612120001",
    date: "12 Dec 2026",
    time: "11:05 AM",
    date_time: "12 Dec 2026 11:05 AM",
    created_at: "2026-12-12T05:35:00Z",
    company_id: "c1",
    company_name: "Near4You",
    company_code: "NEAR4YOU",
    user_id: "r1",
    user_name: "Ramesh Kumar",
    user_code: "N4U-R101",
    user_mobile: "9840000001",
    user_type: "RETAILER",
    vendor_name: "EarthlyPath",
    service_name: "MOBILE_PREPAID_RECHARGE",
    transaction_source: "SERVICE",
    transaction_type: "DEBIT",
    entry_type: "DEBIT",
    cr: 0,
    dr: 199,
    amount: 199,
    opening_balance: 5000,
    closing_balance: 4801,
    status: "SUCCESS",
    service_reference: "OP19901",
    vendor_reference: "OP19901",
    narration: "Mobile Prepaid Recharge",
    wallet_type: "MAIN",
    created_by: "SYSTEM",
  },
  {
    id: "2",
    txn_id: "COMM-N4YPR202612120001",
    ref_id: "N4YPR202612120001",
    date: "12 Dec 2026",
    time: "11:05 AM",
    date_time: "12 Dec 2026 11:05 AM",
    created_at: "2026-12-12T05:35:01Z",
    company_id: "c1",
    company_name: "Near4You",
    company_code: "NEAR4YOU",
    user_id: "r1",
    user_name: "Ramesh Kumar",
    user_code: "N4U-R101",
    user_mobile: "9840000001",
    user_type: "RETAILER",
    vendor_name: "EarthlyPath",
    service_name: "COMMISSION",
    transaction_source: "COMMISSION",
    transaction_type: "CREDIT",
    entry_type: "CREDIT",
    cr: 1,
    dr: 0,
    amount: 1,
    opening_balance: 4801,
    closing_balance: 4802,
    status: "SUCCESS",
    service_reference: "N4YPR202612120001",
    vendor_reference: "N4YPR202612120001",
    narration: "Commission Credit – Mobile Prepaid Recharge",
    wallet_type: "MAIN",
    created_by: "SYSTEM",
  },
];

test.describe("Admin Transactions Report - Global Admin Report Header", () => {
  test("renders GlobalAdminReportHeader sections A/B/C and preserves all 5 dropdowns and 16 grid columns", async ({
    page,
    context,
    baseURL,
  }) => {
    const targetOrigin = baseURL || "http://127.0.0.1:3100";
    const jwt = makeAdminJwt();
    await context.addCookies([
      { name: "p2p_admin_token", value: jwt, url: targetOrigin },
      { name: "p2p_access_token", value: jwt, url: targetOrigin },
      { name: "p2p_user_role", value: "ADMIN", url: targetOrigin },
      { name: "p2p_user_type_ref_id", value: "1", url: targetOrigin },
      { name: "p2p_remember_session", value: "true", url: targetOrigin },
      { name: "p2p_account_access", value: "ALLOWED", url: targetOrigin },
      { name: "p2p_destination", value: "DASHBOARD", url: targetOrigin },
    ]);

    await page.addInitScript((token: string) => {
      const fakeAdmin = {
        id: "22222222-2222-2222-2222-222222222222",
        user_ref_id: 1,
        user_type_ref_id: 1,
        company_ref_id: 1,
        company_id: "c1111111-1111-1111-1111-111111111111",
        company_name: "Near4You",
        role: "ADMIN",
        user_type: "ADMIN",
        name: "Near4You Admin",
      };
      localStorage.setItem("p2p_admin_token", token);
      localStorage.setItem("p2p_access_token", token);
      localStorage.setItem("p2p_user_role", "ADMIN");
      localStorage.setItem("p2p_user_type_ref_id", "1");
      localStorage.setItem("p2p_remember_session", "true");
      localStorage.setItem("p2p_admin_user", JSON.stringify(fakeAdmin));
      localStorage.setItem("user_info", JSON.stringify(fakeAdmin));
      localStorage.setItem("token", token);
      localStorage.setItem("user", JSON.stringify(fakeAdmin));
    }, jwt);

    const capturedQueries: string[] = [];

    await page.route("**/api/v1/auth/**", async (route) => {
      if (route.request().url().includes("/me")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: "22222222-2222-2222-2222-222222222222",
            user_ref_id: 1,
            user_type_ref_id: 1,
            company_ref_id: 1,
            company_id: "c1111111-1111-1111-1111-111111111111",
            company_name: "Near4You",
            role: "ADMIN",
            user_type: "ADMIN",
          }),
        });
        return;
      }
      await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
    });

    await page.route("**/api/v1/admin/reports/transactions/filters**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ success: true, data: SAMPLE_FILTERS }),
      });
    });

    await page.route("**/api/v1/admin/reports/transactions/summary**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: {
            total_credit: 1,
            total_debit: 199,
            net_movement: -198,
            total_count: 2,
            total_amount: 200,
            successful_count: 2,
            pending_count: 0,
            failed_count: 0,
            reversed_count: 0,
          },
        }),
      });
    });

    await page.route("**/api/v1/admin/reports/transactions?*", async (route) => {
      capturedQueries.push(route.request().url());
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: {
            items: SAMPLE_ITEMS,
            pagination: { page: 1, limit: 25, total: 2, total_pages: 1 },
          },
        }),
      });
    });

    await page.route("**/api/v1/admin/reports/transactions", async (route) => {
      capturedQueries.push(route.request().url());
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: {
            items: SAMPLE_ITEMS,
            pagination: { page: 1, limit: 25, total: 2, total_pages: 1 },
          },
        }),
      });
    });

    await page.goto(`${targetOrigin}/admin/reports/transactions`, { waitUntil: "domcontentloaded" });

    // Title & subtitle
    await expect(page.getByText("Enterprise Transaction Report")).toBeVisible();

    // Section A: Date Range presets & info
    for (const label of ["All", "Today", "Yesterday", "7 Days", "30 Days", "This Month", "Custom Range"]) {
      await expect(page.getByRole("button", { name: label, exact: true })).toBeVisible();
    }
    await expect(page.getByText("2 transactions found")).toBeVisible();

    // Section B: Exact 5 preserved dropdowns in order with exact default labels
    for (const defaultOpt of ["All Companies", "All User Types", "All Services", "All Sources", "All Statuses"]) {
      await expect(page.getByText(defaultOpt, { exact: true }).first()).toBeVisible();
    }
    await expect(page.getByRole("button", { name: "Reset", exact: true })).toBeVisible();

    // Test changing Status dropdown preserves option selection & fires query
    await page.getByText("All Statuses", { exact: true }).first().click();
    await page.getByRole("option", { name: "SUCCESS", exact: true }).click();
    await expect
      .poll(() => capturedQueries.some((u) => u.includes("status=SUCCESS")))
      .toBeTruthy();

    // Section C: Search & Action Toolbar controls
    await expect(page.getByPlaceholder(/Search by Txn ID/i)).toBeVisible();
    await expect(page.getByRole("button", { name: "Apply Filters" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Medium" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Columns" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Export" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Refresh Data" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Fullscreen" })).toBeVisible();
    await expect(page.getByText("Showing 2 records")).toBeVisible();

    // Verify all 16 table headers exist and both CR & DR rows render
    const headers = [
      "Date / Time",
      "Txn ID",
      "Company",
      "User / Store",
      "User Type",
      "Vendor",
      "Txn Source",
      "Service",
      "Type",
      "CR (₹)",
      "DR (₹)",
      "Opening Bal (₹)",
      "Closing Bal (₹)",
      "Status",
      "Service Ref",
      "Action",
    ];
    for (const h of headers) {
      await expect(page.getByRole("columnheader", { name: h, exact: true })).toBeVisible();
    }
    await expect(page.getByText("N4YPR202612120001").first()).toBeVisible();
    await expect(page.getByText("COMM-N4YPR202612120001")).toBeVisible();

    // Density toggle
    await page.getByRole("button", { name: "Medium" }).click();
    await page.getByRole("menuitem", { name: "compact" }).click();
    await expect(page.getByRole("button", { name: "Compact" })).toBeVisible();

    // Columns toggle
    await page.getByRole("button", { name: "Columns" }).click();
    await page.getByRole("menuitem", { name: "Vendor" }).click();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("columnheader", { name: "Vendor", exact: true })).toHaveCount(0);

    // Date preset click triggers query with from_date/to_date
    await page.getByRole("button", { name: "Today", exact: true }).click();
    await expect
      .poll(() => capturedQueries.some((u) => u.includes("from_date=")))
      .toBeTruthy();

    // More Filters toggle opens User Typeahead, Vendor, CR / DR
    await page.getByRole("button", { name: /More Filters/i }).click();
    await expect(page.getByLabel("User Typeahead")).toBeVisible();

    // Export dropdown opens options
    await page.getByRole("button", { name: "Export" }).click();
    await expect(page.getByRole("menuitem", { name: /Export to CSV/i })).toBeVisible();
    await page.keyboard.press("Escape");
  });
});
