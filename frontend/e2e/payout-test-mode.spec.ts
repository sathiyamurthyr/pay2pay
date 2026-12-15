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

const MOCK_BENEFICIARIES = [
  {
    public_id: "b1111111-1111-1111-1111-111111111111",
    beneficiary_number: "BEN-001",
    full_name: "SATHIYA MURTHY RAGHU RAMAN",
    account_holder_name: "SATHIYA MURTHY RAGHU RAMAN",
    relationship: "Self",
    account_number: "1234567890126974",
    account_number_masked: "XXXX-XXXX-6974",
    ifsc: "IBKL0000001",
    bank_code: "IBKL",
    bank_name: "IDBI Bank Ltd",
    branch_name: "NUNGAMBAKKAM, CHENNAI",
    verification_status: "VERIFIED",
    is_verified: true,
    is_favourite: true,
    transfer_count: 5,
    status: "ACTIVE",
    daily_remaining: 50000,
    monthly_limit: 200000,
    monthly_remaining: 185000,
  },
];

test("Payout DMT Test Mode bypasses zero real wallet and displays TEST banner & receipt", async ({ page, context }, testInfo) => {
  test.setTimeout(90000);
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

  await page.route("**/api/v1/auth/**", async (route) => {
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

  // Real production wallet is 0 — Test Mode must use isolated test_wallet_balance instead
  await page.route("**/api/v1/wallet/balance", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true, data: { main_balance: 0.0, balance: 0.0 } }),
    });
  });

  let testBalance = 100000.0;
  await page.route("**/api/v1/services/test-mode/status**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        environment: "development",
        test_wallet_balance: testBalance,
        can_select_scenario: true,
        services: [
          {
            service_code: "PAYOUT",
            service_name: "Payout / DMT",
            current_mode: "TEST",
            test_mode_enabled: true,
            scenarios: ["SUCCESS", "FAILED", "PENDING", "TIMEOUT", "INSUFFICIENT_BALANCE", "REVERSAL"],
          },
        ],
      }),
    });
  });

  await page.route("**/api/v1/customers/**", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        data: [
          {
            public_id: "e49e51f2-5522-4ae3-9910-c57eac25f2e6",
            customer_number: "CUST-917666",
            full_name: "SATHIYA MURTHY RAGHU RAMAN",
            mobile_number: "9176669426",
            kyc_status: "VERIFIED",
            kyc_verification_status: "VERIFIED",
            verification_method: "PAN",
            pan_verified: true,
            monthly_limit: 200000,
            monthly_remaining: 185000,
          },
        ],
      }),
    });
  });

  await page.route("**/api/v1/beneficiaries**", async (route) => {
    const url = route.request().url();
    if (url.includes("/limits")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: {
            daily_limit: 50000,
            daily_used: 0,
            daily_remaining: 50000,
            monthly_limit: 200000,
            monthly_used: 15000,
            monthly_remaining: 185000,
            is_active: true,
            is_verified: true,
          },
        }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true, data: MOCK_BENEFICIARIES }),
    });
  });

  let initiatedPayload: Record<string, any> | null = null;
  await page.route("**/api/v1/payout/bulkpe/initiate", async (route) => {
    initiatedPayload = JSON.parse(route.request().postData() || "{}");
    testBalance = 99475.0;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        message: "Test Payout Simulated: SUCCESS",
        transaction_number: "TEST-PAY-000123",
        utr: "TESTUTR000123",
        vendor_ref_id: "TEST-PAY-000123",
        amount: 500,
        charges: 22,
        gst: 3,
        total_deducted: 525,
        wallet_balance_before: 100000,
        wallet_balance_after: 99475,
        provider_used: "SIMULATED_PAYOUT",
        is_mock: true,
        execution_mode: "TEST",
      }),
    });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });

  // Step 1 -> Step 2
  const continueBtn = page.getByRole("button", { name: /Continue to Beneficiary Selection/i });
  await expect(continueBtn).toBeVisible({ timeout: 20000 });
  await continueBtn.click();

  // Step 2: select beneficiary & enter amount 500
  await expect(page.getByText("Beneficiary Selection")).toBeVisible({ timeout: 15000 });
  await page.getByText("SATHIYA MURTHY RAGHU RAMAN").first().click();

  const amountInput = page.getByPlaceholder("0");
  await amountInput.fill("500");

  const proceedStep2Btn = page.getByRole("button", { name: /Proceed to Authorization/i });
  await expect(proceedStep2Btn).toBeEnabled({ timeout: 10000 });
  await proceedStep2Btn.click();

  // Step 4: verify Test Mode banner & balance shown even though real balance = 0
  const testBanner = page.getByTestId("payout-test-mode-banner");
  await expect(testBanner).toBeVisible({ timeout: 10000 });
  await expect(testBanner).toContainText("TEST MODE · SANDBOX PAYOUT");
  await expect(testBanner).toContainText("1,00,000.00");

  // Enter 4-digit MPIN via randomized keypad buttons
  await page.getByTestId("pin-key-2").click();
  await page.getByTestId("pin-key-4").click();
  await page.getByTestId("pin-key-6").click();
  await page.getByTestId("pin-key-8").click();

  // Expect receipt with Test transaction ID & UTR
  await expect(page.getByText("TEST-PAY-000123").first()).toBeVisible({ timeout: 15000 });
  expect(initiatedPayload).not.toBeNull();
  expect(initiatedPayload?.amount).toBe(500);
  expect(initiatedPayload?.mpin).toBe("2468");
});
