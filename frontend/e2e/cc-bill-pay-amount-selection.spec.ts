import { test, expect } from "@playwright/test";

const MOCK_BILLERS = [
  {
    biller_ref_id: 1,
    billerId: "ICIC00000NATSI",
    billerName: "ICICI Bank Credit Card",
    categoryKey: "C15",
    categoryName: "Credit Card",
    icon: null,
  },
];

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

async function setupCommonMocks(page: any, context: any) {
  const jwt = makeFakeJwt();
  await context.addCookies([
    { name: "p2p_retailer_token", value: jwt, url: "https://login.near4you.store" },
    { name: "p2p_access_token", value: jwt, url: "https://login.near4you.store" },
    { name: "p2p_user_role", value: "RETAILER", url: "https://login.near4you.store" },
    { name: "p2p_user_type_ref_id", value: "2", url: "https://login.near4you.store" },
    { name: "p2p_remember_session", value: "true", url: "https://login.near4you.store" },
    { name: "p2p_account_access", value: "ALLOWED", url: "https://login.near4you.store" },
    { name: "p2p_destination", value: "DASHBOARD", url: "https://login.near4you.store" },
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

  await page.route("**/api/v1/auth/**", async (route: any) => {
    if (route.request().url().includes("/me")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "11111111-1111-1111-1111-111111111111",
          user_ref_id: 101,
          company_ref_id: 1,
          company_id: "c1111111-1111-1111-1111-111111111111",
          company_name: "Near4You",
          role: "RETAILER",
          user_type: "RETAILER",
        }),
      });
      return;
    }
    await route.continue();
  });

  await page.route("**/api/v1/bbps/cc/billers**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 200, success: true, source: "cache", billers: MOCK_BILLERS }),
    });
  });

  await page.route("**/api/v1/bbps/cc/transactions**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ code: 200, success: true, items: [] }),
    });
  });
}

test.describe("Near4You BBPS CC Payment Amount Selection", () => {
  test("Full vs Minimum Due selection, dynamic calculation, interest warning, and receipt", async ({ page, context }) => {
    await setupCommonMocks(page, context);
    let capturedPayPayload: Record<string, any> | null = null;

    await page.route("**/api/v1/bbps/cc/fetch-bill", async (route: any) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          code: 200,
          success: true,
          bill: {
            order_id: "N4YCC_MIN_001",
            biller_id: "ICIC00000NATSI",
            biller_name: "ICICI Bank Credit Card",
            masked_card_number: "4XXXXXXXXXXX2008",
            customer_name: "R SATHIYA MURTHY R",
            bill_number: "BILL-2008",
            due_date: "2026-12-05",
            outstanding_amount: 10000,
            original_outstanding_amount: 10000,
            min_amount_due: 1500,
            min_permissible_amount: 1500,
            max_permissible_amount: 10000,
            bill_amount: 10000,
            service_charge: 110,
            gst_amount: 19.8,
            total_debit: 10129.8,
            supports_min_due: true,
            full_charges: {
              bill_amount: 10000,
              service_charge: 110,
              gst_amount: 19.8,
              total_debit: 10129.8,
              balance_after_debit: 9870.2,
            },
            min_due_charges: {
              bill_amount: 1500,
              service_charge: 25,
              gst_amount: 4.5,
              total_debit: 1529.5,
              balance_after_debit: 18470.5,
            },
            available_wallet_balance: 20000,
            balance_after_debit: 9870.2,
          },
        }),
      });
    });

    await page.route("**/api/v1/bbps/cc/pay", async (route: any) => {
      capturedPayPayload = JSON.parse(route.request().postData() || "{}");
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          code: 200,
          success: true,
          transaction: {
            order_id: "N4YCC_MIN_001",
            biller_name: "ICICI Bank Credit Card",
            masked_card_number: "4XXXXXXXXXXX2008",
            customer_name: "R SATHIYA MURTHY R",
            bill_number: "BILL-2008",
            payment_mode: "MINIMUM",
            original_outstanding_amount: 10000,
            outstanding_amount: 10000,
            bill_amount: 1500,
            service_charge: 25,
            gst_amount: 4.5,
            total_debit: 1529.5,
            bbps_operator_id: "BBPS_OP_9988",
            bbps_status: "SUCCESS",
            status_message: "Transaction Successful",
            created_at: "2026-11-30T17:00:00Z",
          },
        }),
      });
    });

    await page.goto("/retailer/cc-bill-pay", { waitUntil: "networkidle" });
    await page.getByPlaceholder("Enter credit card number").fill("4035621286492008");
    await page.getByPlaceholder("98765 43210").fill("9176669426");
    await page.getByRole("button", { name: "Fetch Bill" }).click();

    await expect(page.getByTestId("payment-option-full")).toBeVisible();
    await expect(page.getByTestId("summary-total-debit")).toContainText("10,129.80");

    // Switch to Minimum Payment
    await page.getByTestId("payment-option-minimum").click();
    await expect(page.getByTestId("min-due-interest-warning")).toBeVisible();
    await expect(page.getByTestId("summary-bill-amount")).toContainText("1,500.00");
    await expect(page.getByTestId("summary-total-debit")).toContainText("1,529.50");

    await page.getByRole("button", { name: "Confirm & Pay" }).click();
    await expect(page.getByText("Payment Receipt")).toBeVisible();
    expect(capturedPayPayload).toBeTruthy();
    await expect(page.getByText("Minimum Payment").first()).toBeVisible();
    await expect(page.getByText("BBPS_OP_9988", { exact: true })).toBeVisible();
  });

  test("Unsupported partial payment disables Minimum Due and insufficient balance blocks Pay", async ({ page, context }) => {
    await setupCommonMocks(page, context);
    let payCalled = false;

    await page.route("**/api/v1/bbps/cc/fetch-bill", async (route: any) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          code: 200,
          success: true,
          bill: {
            order_id: "N4YCC_UNSUP_002",
            biller_id: "ICIC00000NATSI",
            biller_name: "ICICI Bank Credit Card",
            masked_card_number: "4XXXXXXXXXXX2008",
            customer_name: "R SATHIYA MURTHY R",
            bill_number: "BILL-2008",
            due_date: "2026-12-05",
            outstanding_amount: 35569.62,
            min_amount_due: 1890,
            bill_amount: 35569.62,
            service_charge: 100,
            gst_amount: 18,
            total_debit: 35687.62,
            supports_min_due: false,
            min_due_unsupported_reason: "This BBPS biller does not permit partial or minimum due payment. Only full payment is available.",
            full_charges: {
              bill_amount: 35569.62,
              service_charge: 100,
              gst_amount: 18,
              total_debit: 35687.62,
              balance_after_debit: -30687.62,
            },
            available_wallet_balance: 5000,
            balance_after_debit: -30687.62,
          },
        }),
      });
    });

    await page.route("**/api/v1/bbps/cc/pay", async (route: any) => {
      payCalled = true;
      await route.abort();
    });

    await page.goto("/retailer/cc-bill-pay", { waitUntil: "networkidle" });
    await page.getByPlaceholder("Enter credit card number").fill("4035621286492008");
    await page.getByPlaceholder("98765 43210").fill("9176669426");
    await page.getByRole("button", { name: "Fetch Bill" }).click();

    await expect(page.getByTestId("payment-option-minimum")).toHaveAttribute("aria-disabled", "true");
    await expect(page.getByTestId("min-due-unsupported-note")).toBeVisible();
    await expect(page.getByTestId("insufficient-balance-alert")).toBeVisible();
    await expect(page.getByRole("button", { name: "Insufficient Wallet Balance" })).toBeDisabled();
    expect(payCalled).toBe(false);
  });
});
