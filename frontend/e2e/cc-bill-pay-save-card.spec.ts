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

async function setupMocks(page: any, context: any) {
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

test.describe("Near4You BBPS Save Card & Card Management Integration", () => {
  test("Save Card checkbox defaults to checked, can be unchecked, and saved card fetches latest bill", async ({
    page,
    context,
  }) => {
    await setupMocks(page, context);

    await page.route("**/api/v1/bbps/cc/fetch-bill", async (route: any) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          code: 200,
          success: true,
          bill: {
            order_id: "N4YCC_SAVE_001",
            biller_id: "ICIC00000NATSI",
            biller_name: "ICICI Bank Credit Card",
            masked_card_number: "4XXXXXXXXXXX2008",
            customer_name: "R SATHIYA MURTHY R",
            bill_number: "BILL-2008",
            due_date: "2026-12-05",
            outstanding_amount: 35569.62,
            min_amount_due: 1890,
            bill_amount: 35569.62,
            service_charge: 0,
            gst_amount: 0,
            total_debit: 35569.62,
            supports_min_due: false,
            available_wallet_balance: 50000,
            balance_after_debit: 14430.38,
          },
          saved_card: { action: "CREATED", ref_id: 99, masked_card_no: "4XXXXXXXXXXX2008" },
        }),
      });
    });

    await page.route("**/retailer/cards/99/fetch-latest-bill", async (route: any) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          code: 200,
          success: true,
          card: { ref_id: 99, masked_card_no: "4XXXXXXXXXXX2008" },
          bill: {
            order_id: "N4YCC_SAVED_002",
            biller_id: "ICIC00000NATSI",
            biller_name: "ICICI Bank Credit Card",
            masked_card_number: "4XXXXXXXXXXX2008",
            customer_name: "R SATHIYA MURTHY R",
            bill_number: "BILL-2008-LATEST",
            due_date: "2026-12-05",
            outstanding_amount: 12000,
            min_amount_due: 1000,
            bill_amount: 12000,
            service_charge: 0,
            gst_amount: 0,
            total_debit: 12000,
            supports_min_due: false,
            available_wallet_balance: 50000,
            balance_after_debit: 38000,
          },
        }),
      });
    });

    await page.goto("/retailer/cc-bill-pay", { waitUntil: "networkidle" });

    // 1. Checkbox defaults to checked
    const checkbox = page.getByLabel("Save this card in Card Management");
    await expect(checkbox).toBeChecked();
    await expect(page.getByText("Save card details for faster future bill payments.")).toBeVisible();

    // 2. Can uncheck and re-check
    await checkbox.uncheck();
    await expect(checkbox).not.toBeChecked();
    await checkbox.check();
    await expect(checkbox).toBeChecked();

    // 3. Submit Fetch Bill with Save Card checked
    await page.getByPlaceholder("Enter credit card number").fill("4035621286492008");
    await page.getByPlaceholder("98765 43210").fill("9176669426");
    await page.getByRole("button", { name: "Fetch Bill" }).click();
    await expect(page.getByText("Bill Fetched Successfully")).toBeVisible();

    // 4. Launch CC Bill Pay via saved_card_ref_id=99 -> automatically fetches latest bill
    await page.goto("/retailer/cc-bill-pay?saved_card_ref_id=99", { waitUntil: "networkidle" });
    await expect(page.getByText("BILL-2008-LATEST")).toBeVisible();
    await expect(page.getByText("4XXXXXXXXXXX2008")).toBeVisible();
  });
});
