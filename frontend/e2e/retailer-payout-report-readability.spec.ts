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

test("Retailer Payout Report uses company colors and all text is readable on light surfaces", async ({ page, context }, testInfo) => {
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

  await page.route("**/api/v1/payout/reports/summary**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        todays_transactions: 1,
        todays_transfer_amount: 500.0,
        todays_wallet_debit: 525.0,
        todays_commission: 0,
        todays_gst: 3.0,
        todays_tds: 0,
        pending_transactions: 0,
        successful_transactions: 1,
        failed_transactions: 0,
        reversed_transactions: 0,
        successful_amount: 500.0,
      }),
    });
  });

  await page.route("**/api/v1/payout/reports/grid**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        pagination: { total_records: 1 },
        items: [
          {
            s_no: 1,
            txn_id: "TEST-PAY-9001",
            reference_id: "REF-9001",
            amount: 500.0,
            charge: 22.0,
            gst: 3.0,
            debit: 525.0,
            beneficiary_name: "Suresh Kumar",
            account_number: "XXXX1234",
            bank_name: "HDFC Bank",
            ifsc_code: "HDFC0000123",
            mode: "IMPS",
            utr: "UTR9001",
            retailer: "Ramesh Store",
            status: "SUCCESS",
            date_time: "2026-12-13T10:30:00+05:30",
            wallet: "TEST_WALLET",
            is_mock: true,
          },
        ],
      }),
    });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/reports/payout-transactions", { waitUntil: "domcontentloaded" });

  await expect(page.getByRole("heading", { name: "Payout Report" })).toBeVisible({ timeout: 20000 });
  await expect(page.getByText("TEST-PAY-9001").first()).toBeVisible({ timeout: 15000 });
  await expect(page.getByText("TEST", { exact: true }).first()).toBeVisible();

  // Assert readable colors (no white text on white cards, no dark charcoal on dark background)
  const checks = await page.evaluate(() => {
    const title = Array.from(document.querySelectorAll("h5")).find((el) => el.textContent?.includes("Payout Report"));
    const subtitle = Array.from(document.querySelectorAll("p")).find((el) => el.textContent?.includes("Monitor, track and verify"));
    const searchInput = document.querySelector('input[placeholder*="Search Serial Number"]') as HTMLInputElement | null;
    const todayBtn = Array.from(document.querySelectorAll("button")).find((el) => el.textContent?.trim() === "Today");
    const txCell = Array.from(document.querySelectorAll("td p, td")).find((el) => el.textContent?.includes("TEST-PAY-9001"));

    return {
      titleColor: title ? getComputedStyle(title).color : null,
      titleFill: title ? (getComputedStyle(title) as any).webkitTextFillColor : null,
      subtitleColor: subtitle ? getComputedStyle(subtitle).color : null,
      searchColor: searchInput ? getComputedStyle(searchInput).color : null,
      searchBg: searchInput?.closest(".MuiOutlinedInput-root")
        ? getComputedStyle(searchInput.closest(".MuiOutlinedInput-root")!).backgroundColor
        : null,
      todayBg: todayBtn ? getComputedStyle(todayBtn).backgroundColor : null,
      todayColor: todayBtn ? getComputedStyle(todayBtn).color : null,
      txColor: txCell ? getComputedStyle(txCell).color : null,
    };
  });

  expect(checks.titleColor).toBe("rgb(15, 23, 42)");
  expect(checks.titleFill).not.toBe("rgba(0, 0, 0, 0)");
  expect(checks.subtitleColor).toBe("rgb(100, 116, 139)");
  expect(checks.searchColor).toBe("rgb(15, 23, 42)");
  expect(checks.searchBg).toBe("rgb(248, 250, 252)");
  expect(checks.todayColor).toBe("rgb(255, 255, 255)");
  expect(checks.todayBg).not.toBe("rgba(0, 0, 0, 0)");
  expect(checks.txColor).not.toBe("rgb(255, 255, 255)");

  // Open detail drawer and verify readable text & contrast
  await page.getByText("TEST-PAY-9001").first().click();
  await expect(page.getByText("Payout Transaction Details")).toBeVisible({ timeout: 10000 });
  await expect(page.getByText("Suresh Kumar").last()).toBeVisible();
});
