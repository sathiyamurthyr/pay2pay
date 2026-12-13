import { test, expect } from "@playwright/test";

function makeAdminJwt() {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      role: "ADMIN",
      user_type: "ADMIN",
      user_type_ref_id: 1,
      company_ref_id: 1,
      email: "admin@near4you.store",
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  ).toString("base64url");
  return `${header}.${payload}.sig`;
}

function getTodayIstYmd(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

test.describe("Admin Ledger Transactions Report (/admin/reports/transactions)", () => {
  test("loads Today IST by default, hides Grid Density/Company/Service, uses DB User Types & Statuses, and refreshes newest CR/DR without duplicates", async ({
    page,
    context,
  }) => {
    const baseUrl = process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3100";
    const todayIst = getTodayIstYmd();
    const jwt = makeAdminJwt();

    await context.addCookies([
      { name: "p2p_admin_token", value: jwt, url: baseUrl },
      { name: "p2p_access_token", value: jwt, url: baseUrl },
      { name: "p2p_user_role", value: "ADMIN", url: baseUrl },
      { name: "p2p_user_type_ref_id", value: "1", url: baseUrl },
      { name: "p2p_remember_session", value: "true", url: baseUrl },
      { name: "p2p_account_access", value: "ALLOWED", url: baseUrl },
      { name: "p2p_destination", value: "DASHBOARD", url: baseUrl },
    ]);

    await page.addInitScript((token: string) => {
      const fakeAdmin = {
        id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        user_ref_id: 1,
        user_type_ref_id: 1,
        company_ref_id: 1,
        company_name: "Near4You",
        role: "ADMIN",
        user_type: "ADMIN",
        full_name: "Near4You Admin",
        email: "admin@near4you.store",
      };
      localStorage.setItem("p2p_admin_token", token);
      localStorage.setItem("p2p_access_token", token);
      localStorage.setItem("p2p_user_role", "ADMIN");
      localStorage.setItem("p2p_user_type_ref_id", "1");
      localStorage.setItem("p2p_remember_session", "true");
      localStorage.setItem("p2p_admin_user", JSON.stringify(fakeAdmin));
      localStorage.setItem("token", token);
      localStorage.setItem("user", JSON.stringify(fakeAdmin));
    }, jwt);

    // Dynamic backend ledger store so Refresh picks up newly committed entries
    const ledgerRows: any[] = [
      {
        id: "row-1",
        txn_id: "TXN-TODAY-DR-001",
        ref_id: "REF-001",
        vendor_ref: "OP-1001",
        service_ref: "SVC-001",
        user_id: "u-101",
        user_name: "Ramesh Telecom",
        user_code: "N4U-R101",
        user_mobile: "9876543210",
        user_type: "RETAILER",
        user_type_ref_id: 2,
        user_type_name: "Retailer Partner",
        vendor_name: "CYRUS",
        service_name: "MOBILE_RECHARGE",
        transaction_source: "WALLET_USAGE",
        entry_type: "DEBIT",
        amount: 199,
        cr: 0,
        dr: 199,
        balance_before: 1000,
        balance_after: 801,
        status: "SUCCESS",
        narration: "Prepaid Recharge",
        company_name: "Near4You",
        company_code: "N4Y",
        date: todayIst,
        time: "10:15:00 AM",
        created_at: `${todayIst}T10:15:00+05:30`,
      },
      {
        id: "row-2",
        txn_id: "TXN-TODAY-CR-002",
        ref_id: "REF-002",
        vendor_ref: "OP-1002",
        service_ref: "SVC-002",
        user_id: "u-102",
        user_name: "Distributor Hub",
        user_code: "N4U-D102",
        user_mobile: "9123456789",
        user_type: "DISTRIBUTOR",
        user_type_ref_id: 3,
        user_type_name: "Area Distributor",
        vendor_name: "PAYU",
        service_name: "PAYIN",
        transaction_source: "SERVICE",
        entry_type: "CREDIT",
        amount: 500,
        cr: 500,
        dr: 0,
        balance_before: 2000,
        balance_after: 2500,
        status: "REVERSED",
        narration: "PayIn Reversal Credit",
        company_name: "Near4You",
        company_code: "N4Y",
        date: todayIst,
        time: "09:45:00 AM",
        created_at: `${todayIst}T09:45:00+05:30`,
      },
    ];

    const recordedQueries: Array<{
      url: string;
      fromDate: string | null;
      toDate: string | null;
      userTypeRefId: string | null;
      status: string | null;
      page: string | null;
      hasAuth: boolean;
      cacheBust: string | null;
    }> = [];

    await page.route("**/api/v1/auth/**", async (route) => {
      if (route.request().url().includes("/me")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            user_ref_id: 1,
            user_type_ref_id: 1,
            company_ref_id: 1,
            role: "ADMIN",
            user_type: "ADMIN",
          }),
        });
        return;
      }
      await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
    });

    await page.route("**/api/v1/company/branding**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: {
            company_code: "NEAR4YOU",
            company_name: "Near4You",
            primary_colour: "#A20A3A",
            secondary_colour: "#EA580C",
          },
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
            companies: [{ id: "1", name: "Near4You", code: "N4Y" }],
            user_types: [
              { user_type_ref_id: 2, code: "RETAILER", name: "Retailer" },
              { user_type_ref_id: 3, code: "DISTRIBUTOR", name: "Distributor" },
              { user_type_ref_id: 4, code: "SD", name: "Super Distributor" },
            ],
            services: ["MOBILE_RECHARGE", "PAYIN", "PAYOUT", "CREDIT_CARD", "QR_CODE"],
            vendors: ["CYRUS", "PAYU"],
            sources: [
              { code: "SERVICE", name: "Service Transaction" },
              { code: "WALLET_USAGE", name: "Service Wallet Usage" },
            ],
            statuses: ["SUCCESS", "PENDING", "REVERSED"],
          },
        }),
      });
    });

    await page.route("**/api/v1/admin/reports/transactions/summary**", async (route) => {
      const url = new URL(route.request().url());
      const utRef = url.searchParams.get("user_type_ref_id");
      const st = url.searchParams.get("status");
      const filtered = ledgerRows.filter((r) => {
        if (utRef && String(r.user_type_ref_id) !== utRef) return false;
        if (st && r.status !== st) return false;
        return true;
      });
      const totalCr = filtered.reduce((acc, r) => acc + (r.cr || 0), 0);
      const totalDr = filtered.reduce((acc, r) => acc + (r.dr || 0), 0);
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: {
            total_count: filtered.length,
            total_amount: totalCr + totalDr,
            total_credit: totalCr,
            total_debit: totalDr,
            net_movement: totalCr - totalDr,
            successful_count: filtered.filter((r) => r.status === "SUCCESS").length,
            failed_count: 0,
            pending_count: filtered.filter((r) => r.status === "PENDING").length,
            reversed_count: filtered.filter((r) => r.status === "REVERSED").length,
          },
        }),
      });
    });

    await page.route("**/api/v1/admin/reports/transactions?*", async (route) => {
      const url = new URL(route.request().url());
      const utRef = url.searchParams.get("user_type_ref_id");
      const st = url.searchParams.get("status");
      const authHeader = route.request().headers()["authorization"] || "";

      recordedQueries.push({
        url: route.request().url(),
        fromDate: url.searchParams.get("from_date"),
        toDate: url.searchParams.get("to_date"),
        userTypeRefId: utRef,
        status: st,
        page: url.searchParams.get("page"),
        hasAuth: authHeader.startsWith("Bearer "),
        cacheBust: url.searchParams.get("_t"),
      });

      const filtered = ledgerRows.filter((r) => {
        if (utRef && String(r.user_type_ref_id) !== utRef) return false;
        if (st && r.status !== st) return false;
        return true;
      });

      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: {
            items: filtered,
            pagination: {
              page: Number(url.searchParams.get("page") || 1),
              limit: Number(url.searchParams.get("limit") || 25),
              total: filtered.length,
              total_pages: 1,
            },
          },
        }),
      });
    });

    await page.goto(`${baseUrl}/admin/reports/transactions`, { waitUntil: "networkidle" });

    // 1. Verify Today's rows loaded automatically with Today IST dates & Authorization header
    await expect(page.getByText("TXN-TODAY-DR-001")).toBeVisible();
    await expect(page.getByText("TXN-TODAY-CR-002")).toBeVisible();
    expect(recordedQueries.length).toBeGreaterThan(0);
    expect(recordedQueries[0].fromDate).toBe(todayIst);
    expect(recordedQueries[0].toDate).toBe(todayIst);
    expect(recordedQueries[0].hasAuth).toBe(true);
    expect(recordedQueries[0].cacheBust).toBeTruthy();

    // 2. Verify Grid Density, Company dropdown/column/selector, and Service dropdown are removed from this page
    await expect(page.getByRole("button", { name: /density|grid view/i })).toHaveCount(0);
    await expect(page.getByRole("combobox", { name: /^Company$/i })).toHaveCount(0);
    await expect(page.getByRole("combobox", { name: /^Service$/i })).toHaveCount(0);
    await expect(page.getByText("All Companies")).toHaveCount(0);
    await expect(page.getByText("All Services")).toHaveCount(0);
    await expect(page.locator("th", { hasText: /^Company$/i })).toHaveCount(0);
    await expect(page.locator("table").getByText("Near4You")).toHaveCount(0);
    await expect(page.getByPlaceholder("Search by Txn ID, Ref ID, Narration or User Name...")).toBeVisible();

    // Verify Columns menu does not include Company
    await page.getByRole("button", { name: /columns/i }).click();
    await expect(page.getByRole("menuitem", { name: /^Company$/i })).toHaveCount(0);
    await page.keyboard.press("Escape");

    // 3. Verify User Type dropdown shows ONLY the 3 approved DB roles & sends user_type_ref_id
    await page.getByRole("combobox").filter({ hasText: "All User Types" }).click();
    await expect(page.getByRole("option")).toHaveCount(4); // All User Types + 3 approved options
    await expect(page.getByRole("option", { name: "Retailer", exact: true })).toBeVisible();
    await expect(page.getByRole("option", { name: "Distributor", exact: true })).toBeVisible();
    await expect(page.getByRole("option", { name: "Super Distributor", exact: true })).toBeVisible();
    await page.getByRole("option", { name: "Retailer", exact: true }).click();

    await expect(page.getByText("TXN-TODAY-DR-001")).toBeVisible();
    await expect(page.getByText("TXN-TODAY-CR-002")).toHaveCount(0);
    expect(recordedQueries.some((q) => q.userTypeRefId === "2")).toBe(true);

    // Reset User Type to All User Types and test Status dropdown from DB
    await page.getByRole("combobox").filter({ hasText: /^Retailer$/ }).click();
    await page.getByRole("option", { name: "All User Types" }).click();
    await page.getByRole("combobox").filter({ hasText: "All Statuses" }).click();
    await expect(page.getByRole("option", { name: "REVERSED" })).toBeVisible();
    await page.getByRole("option", { name: "REVERSED" }).click();
    await expect(page.getByText("TXN-TODAY-CR-002")).toBeVisible();
    await expect(page.getByText("TXN-TODAY-DR-001")).toHaveCount(0);
    expect(recordedQueries.some((q) => q.status === "REVERSED")).toBe(true);

    // Reset Status back to All Statuses
    await page.getByRole("combobox").filter({ hasText: "REVERSED" }).click();
    await page.getByRole("option", { name: "All Statuses" }).click();
    await expect(page.getByText("TXN-TODAY-DR-001")).toBeVisible();

    // 4. Commit a new CR transaction and click Refresh -> appears at top with page=1 and zero duplicates
    ledgerRows.unshift({
      id: "row-3",
      txn_id: "TXN-BRAND-NEW-CR-999",
      ref_id: "REF-999",
      vendor_ref: "OP-9999",
      service_ref: "SVC-999",
      user_id: "u-101",
      user_name: "Ramesh Telecom",
      user_code: "N4U-R101",
      user_mobile: "9876543210",
      user_type: "RETAILER",
      user_type_ref_id: 2,
      user_type_name: "Retailer Partner",
      vendor_name: "CYRUS",
      service_name: "MOBILE_RECHARGE",
      transaction_source: "COMMISSION",
      entry_type: "CREDIT",
      amount: 1,
      cr: 1,
      dr: 0,
      balance_before: 801,
      balance_after: 802,
      status: "SUCCESS",
      narration: "Retailer Commission Credit",
      company_name: "Near4You",
      company_code: "N4Y",
      date: todayIst,
      time: "11:59:59 PM",
      created_at: `${todayIst}T23:59:59+05:30`,
    });

    await page.getByRole("button", { name: /refresh/i }).click();
    await expect(page.getByText("TXN-BRAND-NEW-CR-999")).toBeVisible();
    await expect(page.getByText("TXN-BRAND-NEW-CR-999")).toHaveCount(1);

    // 5. Verify no report/transaction records stored in localStorage or sessionStorage
    const storageDump = await page.evaluate(() => ({
      ls: JSON.stringify(localStorage),
      ss: JSON.stringify(sessionStorage),
    }));
    expect(storageDump.ls).not.toContain("TXN-BRAND-NEW-CR-999");
    expect(storageDump.ls).not.toContain("TXN-TODAY-DR-001");
    expect(storageDump.ss).not.toContain("TXN-BRAND-NEW-CR-999");
    expect(storageDump.ss).not.toContain("TXN-TODAY-DR-001");
  });
});
