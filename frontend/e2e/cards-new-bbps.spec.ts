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
}

test.describe("Near4You Simplified Add Credit Card (BBPS)", () => {
  test("validates 3 fields, handles BBPS failure, and registers card on BBPS success", async ({ page, context }) => {
    await setupMocks(page, context);

    let callCount = 0;
    await page.route("**/api/v1/retailer/cards/bbps-register", async (route: any) => {
      callCount += 1;
      if (callCount === 1) {
        await route.fulfill({
          status: 422,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Invalid combination of Customer parameters" }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "SUCCESS",
          action: "CREATED",
          message: "Credit Card Successfully Registered",
          card: {
            ref_id: 77,
            card_name: "R SATHIYA MURTHY R",
            masked_card_no: "4XXXXXXXXXXX2008",
            bank_name: "ICICI Bank Credit Card",
            bank_short_code: "ICIC",
          },
          bbps_bill: {
            order_id: "N4YCC_REG_001",
            fetch_ref_id: "CFEP_REG_001",
            biller_id: "ICIC00000NATSI",
            biller_name: "ICICI Bank Credit Card",
            masked_card_number: "4XXXXXXXXXXX2008",
            customer_name: "R SATHIYA MURTHY R",
            bill_number: "BILL-2008",
            bill_date: "2026-11-10",
            due_date: "2026-11-26",
            outstanding_amount: 35569.62,
            min_amount_due: 1890,
            bill_amount: 35569.62,
            bbps_status: "FETCHED",
          },
        }),
      });
    });

    await page.goto("/retailer/cards/new", { waitUntil: "networkidle" });

    // Removed legacy fields must NOT be present
    await expect(page.getByLabel("Cardholder Name")).toHaveCount(0);
    await expect(page.getByLabel("Card Type")).toHaveCount(0);

    // Immediate validation error on empty submit
    await page.getByRole("button", { name: "Fetch & Save Card" }).click();
    await expect(page.getByTestId("alert-banner-error")).toBeVisible();

    // Fill 3 mandatory fields
    await page.getByPlaceholder("Enter credit card number").fill("4035621286492008");
    await expect(page.getByTestId("add-card-digit-count")).toHaveText("16 / 16 digits");
    await page.getByPlaceholder("98765 43210").fill("9176669426");

    // First attempt -> BBPS failure, card NOT saved
    await page.getByRole("button", { name: "Fetch & Save Card" }).click();
    await expect(page.getByText(/Invalid combination of Customer parameters/i)).toBeVisible();
    await expect(page.getByTestId("registered-card-summary")).toHaveCount(0);

    // Retry -> BBPS success, card registered & details displayed
    await page.getByRole("button", { name: "Fetch & Save Card" }).click();
    await expect(page.getByText("Credit Card Successfully Registered")).toBeVisible();
    await expect(page.getByTestId("registered-card-summary")).toBeVisible();
    await expect(page.getByTestId("registered-card-summary")).toContainText("4XXXXXXXXXXX2008");
    await expect(page.getByTestId("registered-card-summary")).toContainText("R SATHIYA MURTHY R");
    await expect(page.getByTestId("registered-card-summary")).toContainText("35,569.62");
  });
});
