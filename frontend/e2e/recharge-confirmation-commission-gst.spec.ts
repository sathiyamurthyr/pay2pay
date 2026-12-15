import { test, expect } from "@playwright/test";

function makeRetailerJwt() {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: "11111111-1111-1111-1111-111111111111",
      role: "RETAILER",
      user_type: "RETAILER",
      user_type_ref_id: 2,
      company_ref_id: 1,
      retailer_ref_id: 101,
      retailer_code: "N4U-R101",
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  ).toString("base64url");
  return `${header}.${payload}.sig`;
}

async function setupRechargeMocks(
  page: any,
  context: any,
  targetOrigin: string,
  opts: { commissionValue: number; gstPercent: number }
) {
  const jwt = makeRetailerJwt();
  await context.addCookies([
    { name: "p2p_retailer_token", value: jwt, url: targetOrigin },
    { name: "p2p_access_token", value: jwt, url: targetOrigin },
    { name: "p2p_user_role", value: "RETAILER", url: targetOrigin },
    { name: "p2p_user_type_ref_id", value: "2", url: targetOrigin },
    { name: "p2p_remember_session", value: "true", url: targetOrigin },
    { name: "p2p_account_access", value: "ALLOWED", url: targetOrigin },
    { name: "p2p_destination", value: "DASHBOARD", url: targetOrigin },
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
      name: "Ramesh Kumar",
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

  await page.route("**/api/v1/auth/**", async (route: any) => {
    if (route.request().url().includes("/me")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "11111111-1111-1111-1111-111111111111",
          user_ref_id: 101,
          user_type_ref_id: 2,
          company_ref_id: 1,
          company_id: "c1111111-1111-1111-1111-111111111111",
          company_name: "Near4You",
          role: "RETAILER",
          user_type: "RETAILER",
        }),
      });
      return;
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });

  await page.route("**/api/v1/mobile-recharge/catalog**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        prepaid_enabled: true,
        postpaid_enabled: true,
        is_mock_mode: false,
        recharge_enabled: true,
        mode_label: "LIVE",
        mpin_config: { mpin_enabled: true, mpin_locked: false, mpin_length: 4 },
        operators: [
          {
            operator_ref_id: 1,
            service_mode: "PREPAID",
            operator_code: "JIO",
            operator_name: "Reliance Jio",
            has_verified_provider_code: true,
            supports_plan_fetch: true,
            supports_bill_fetch: false,
            min_amount: 10,
            max_amount: 5000,
            is_active: true,
          },
          {
            operator_ref_id: 2,
            service_mode: "POSTPAID",
            operator_code: "JIO_POSTPAID",
            operator_name: "Jio Postpaid",
            has_verified_provider_code: true,
            supports_plan_fetch: false,
            supports_bill_fetch: true,
            min_amount: 10,
            max_amount: 50000,
            is_active: true,
          },
        ],
        circles: [{ circle_ref_id: 1, circle_id: "20", circle_name: "Tamil Nadu" }],
        rules: [
          {
            rule_ref_id: 1,
            user_type_ref_id: 2,
            service_mode: "PREPAID",
            operator_code: null,
            is_service_enabled: true,
            allow_custom_prepaid_amount: true,
            commission_type: "FIXED",
            commission_value: opts.commissionValue,
            fee_type: "NONE",
            fee_value: 0,
            fixed_fee: 0,
            gst_percent: opts.gstPercent,
            min_amount: 10,
            max_amount: 5000,
          },
          {
            rule_ref_id: 2,
            user_type_ref_id: 2,
            service_mode: "POSTPAID",
            operator_code: null,
            is_service_enabled: true,
            allow_custom_prepaid_amount: false,
            commission_type: "FIXED",
            commission_value: opts.commissionValue,
            fee_type: "NONE",
            fee_value: 0,
            fixed_fee: 0,
            gst_percent: opts.gstPercent,
            min_amount: 10,
            max_amount: 50000,
          },
        ],
      }),
    });
  });

  await page.route("**/api/v1/mobile-recharge/transactions**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ count: 0, items: [], has_more: false, next_cursor: null, limit: 5 }),
    });
  });

  await page.route("**/api/v1/mobile-recharge/quote", async (route: any) => {
    const body = route.request().postDataJSON() || {};
    const amt = Number(body.amount || 0);
    const comm = Number(opts.commissionValue.toFixed(2));
    const commGst = Number(((comm * opts.gstPercent) / 100).toFixed(2));
    const totalDr = Number((amt + commGst).toFixed(2));
    const netDebit = Number((totalDr - comm).toFixed(2));
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        quote: {
          service_mode: body.service_mode || "PREPAID",
          operator_code: body.operator_code || "JIO",
          principal_amount: amt,
          service_fee: 0,
          fee_gst_amount: 0,
          commission_amount: comm,
          commission_gst_amount: commGst,
          gst_percent: opts.gstPercent,
          gst_amount: commGst,
          initial_debit_amount: amt,
          total_debit_entries: totalDr,
          total_credit_entries: comm,
          total_debit_amount: netDebit,
          net_debit_amount: netDebit,
        },
      }),
    });
  });

  await page.route("**/api/v1/mobile-recharge/postpaid/fetch-bill", async (route: any) => {
    const comm = Number(opts.commissionValue.toFixed(2));
    const commGst = Number(((comm * opts.gstPercent) / 100).toFixed(2));
    const totalDr = Number((200 + commGst).toFixed(2));
    const netDebit = Number((totalDr - comm).toFixed(2));
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        bill: {
          fetch_reference: "N4YPF20261213001",
          bill_fetch_ref_id: 1,
          mobile_number: "9840000001",
          masked_mobile: "9840000001",
          operator_code: "JIO_POSTPAID",
          operator_name: "Jio Postpaid",
          consumer_no: "9840000001",
          consumer_name: "Ramesh Customer",
          bill_date: "2026-12-01",
          due_date: "2026-12-20",
          bill_validation_id: "BVID200",
          bill_amount: 200,
          service_fee: 0,
          fee_gst_amount: 0,
          commission_gst_amount: commGst,
          gst_percent: opts.gstPercent,
          gst_amount: commGst,
          commission_amount: comm,
          initial_debit_amount: 200,
          total_debit_entries: totalDr,
          total_credit_entries: comm,
          total_debit_amount: netDebit,
          net_debit_amount: netDebit,
          expires_at: "2026-12-13T12:00:00Z",
        },
      }),
    });
  });
}

test.describe("Recharge Confirmation Page - GST on Commission", () => {
  test("displays GST on Commission (18%) and net debit for both Prepaid and Postpaid (Rs 1 -> Rs 0.18, net Rs 199.18)", async ({
    page,
    context,
    baseURL,
  }) => {
    const targetOrigin = baseURL || "http://127.0.0.1:3100";
    await setupRechargeMocks(page, context, targetOrigin, { commissionValue: 1, gstPercent: 18 });

    await page.goto(`${targetOrigin}/retailer/recharge`, { waitUntil: "domcontentloaded" });
    await page.getByPlaceholder("Enter 10-digit mobile number").fill("9840000001");
    await page.getByPlaceholder("Enter authorized amount or browse plans").fill("200");

    const breakdownCard = page.locator("div.ent-card", { hasText: "Transaction Breakdown" }).first();
    await expect(breakdownCard.getByText("₹200.00").first()).toBeVisible();
    await expect(breakdownCard.getByText("+₹1.00")).toBeVisible();
    await expect(breakdownCard.getByText("GST on Commission (18%)")).toBeVisible();
    await expect(breakdownCard.getByText("₹0.18")).toBeVisible();
    await expect(breakdownCard.getByText("₹199.18")).toBeVisible();

    await page.getByRole("button", { name: /Proceed to Recharge/i }).click();
    const confirmModal = page.getByTestId("confirm-recharge-card");
    await expect(confirmModal).toBeVisible();
    await expect(confirmModal.getByText("+₹1.00")).toBeVisible();
    await expect(confirmModal.getByText("GST on Commission (18%)")).toBeVisible();
    await expect(confirmModal.getByText("₹0.18")).toBeVisible();
    await expect(confirmModal.getByTestId("confirm-total-debit-entries")).toHaveText("₹200.18");
    await expect(confirmModal.getByTestId("confirm-total-credit-entries")).toHaveText("₹1.00");
    await expect(confirmModal.getByTestId("confirm-net-wallet-debit")).toHaveText("₹199.18");

    await confirmModal.getByRole("button", { name: "Close confirmation modal" }).click();

    // Switch to Postpaid tab and fetch bill
    await page.getByRole("button", { name: /Postpaid/i }).first().click();
    await page.getByPlaceholder("Enter 10-digit postpaid number").fill("9840000001");
    await page.getByRole("button", { name: /Fetch Postpaid Bill/i }).click();

    await expect(breakdownCard.getByText("+₹1.00")).toBeVisible();
    await expect(breakdownCard.getByText("GST on Commission (18%)")).toBeVisible();
    await expect(breakdownCard.getByText("₹0.18")).toBeVisible();
    await expect(breakdownCard.getByText("₹199.18")).toBeVisible();
  });

  test("dynamically updates GST on Commission when backend commission config is Rs 5.00 (GST Rs 0.90, net Rs 195.90)", async ({
    page,
    context,
    baseURL,
  }) => {
    const targetOrigin = baseURL || "http://127.0.0.1:3100";
    await setupRechargeMocks(page, context, targetOrigin, { commissionValue: 5, gstPercent: 18 });

    await page.goto(`${targetOrigin}/retailer/recharge`, { waitUntil: "domcontentloaded" });
    await page.getByPlaceholder("Enter 10-digit mobile number").fill("9840000001");
    await page.getByPlaceholder("Enter authorized amount or browse plans").fill("200");

    const breakdownCard = page.locator("div.ent-card", { hasText: "Transaction Breakdown" }).first();
    await expect(breakdownCard.getByText("+₹5.00")).toBeVisible();
    await expect(breakdownCard.getByText("GST on Commission (18%)")).toBeVisible();
    await expect(breakdownCard.getByText("₹0.90")).toBeVisible();
    await expect(breakdownCard.getByText("₹195.90")).toBeVisible();
  });
});
