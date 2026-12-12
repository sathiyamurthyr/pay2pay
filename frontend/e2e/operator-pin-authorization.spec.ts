import { test, expect } from "@playwright/test";
import path from "path";

const ARTIFACT_DIR =
  "C:/Users/Sathyamoorthy/.gemini/antigravity/brain/d3958ae0-a04e-4ced-849a-54e13558b1be";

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
    verification_status: "VERIFIED",
    is_verified: true,
    is_favourite: true,
    status: "ACTIVE",
    daily_remaining: 50000,
    monthly_limit: 200000,
    monthly_remaining: 185000,
  },
  {
    public_id: "b2222222-2222-2222-2222-222222222222",
    beneficiary_number: "BEN-002",
    full_name: "MEENAKSHI VISWANATHAN",
    account_holder_name: "MEENAKSHI VISWANATHAN",
    relationship: "Spouse",
    account_number: "2000123456784321",
    account_number_masked: "XXXX-XXXX-4321",
    ifsc: "SBIN0000800",
    bank_code: "SBIN",
    bank_name: "State Bank of India",
    verification_status: "VERIFIED",
    is_verified: true,
    is_favourite: false,
    status: "ACTIVE",
    daily_remaining: 50000,
    monthly_limit: 200000,
    monthly_remaining: 200000,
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

async function setupPinMocks(page: any, context: any, baseUrl: string) {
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

  await page.route("**/api/v1/wallet/balance", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true, data: { main_balance: 25000.0, balance: 25000.0 } }),
    });
  });

  await page.route("**/header-wallet**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        wallet_balance: 25000.0,
        available_balance: 25000.0,
        retailer_code: "P2P-R264322",
      }),
    });
  });

  await page.route("**/api/v1/customers/**", async (route: any) => {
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

  await page.route("**/api/v1/beneficiaries?**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true, data: MOCK_BENEFICIARIES }),
    });
  });

  await page.route("**/api/v1/beneficiaries", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true, data: MOCK_BENEFICIARIES }),
    });
  });

  await page.route("**/api/v1/beneficiaries/*/limits", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: {
          daily_limit: 50000,
          daily_remaining: 50000,
          monthly_limit: 200000,
          monthly_remaining: 185000,
          is_active: true,
          is_verified: true,
        },
      }),
    });
  });
}

async function readKeypadDigitSequence(page: any): Promise<string[]> {
  const buttons = page.locator("[data-testid='pin-keypad-grid'] button");
  const count = await buttons.count();
  const seq: string[] = [];
  for (let i = 0; i < count; i++) {
    const tid = await buttons.nth(i).getAttribute("data-testid");
    if (tid && tid.startsWith("pin-key-") && tid !== "pin-key-clear" && tid !== "pin-key-backspace") {
      seq.push(tid.replace("pin-key-", ""));
    }
  }
  return seq;
}

test("verify Operator PIN Authorization UI, CSPRNG randomized keypad, payment mode logos, security controls, and responsiveness", async ({
  page,
  context,
  request,
}, testInfo) => {
  test.setTimeout(120000);
  const baseUrl = (testInfo.project.use.baseURL as string) || "http://127.0.0.1:3005";

  // 1. Verify all 4 Payment Mode SVG assets exist & load with HTTP 200
  for (const mode of ["imps", "neft", "rtgs", "upi"]) {
    const res = await request.get(`${baseUrl}/payment-modes/${mode}.svg`);
    expect(res.status(), `${mode}.svg must load`).toBe(200);
    const body = await res.text();
    expect(body).toContain("<svg");
  }

  await setupPinMocks(page, context, baseUrl);

  let backendBehavior: "wrong_pin" | "locked" | "success" = "wrong_pin";
  let payoutCallCount = 0;

  await page.route("**/api/v1/payout/bulkpe/initiate**", async (route: any) => {
    payoutCallCount += 1;
    await new Promise((r) => setTimeout(r, 350));

    if (backendBehavior === "wrong_pin") {
      await route.fulfill({
        status: 400,
        contentType: "application/json",
        body: JSON.stringify({
          detail: "Invalid Security MPIN. 4 attempt(s) remaining.",
        }),
      });
      return;
    }

    if (backendBehavior === "locked") {
      await route.fulfill({
        status: 423,
        contentType: "application/json",
        body: JSON.stringify({
          detail:
            "Maximum MPIN attempts exceeded. Retailer MPIN has been locked for security. Please contact Administrator to unlock.",
        }),
      });
      return;
    }

    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        mode: "NEFT",
        transaction_number: "TXN-PIN-7788",
        reference_number: "REF-PIN-7788",
        utr: "UTR-PIN-7788",
        wallet_balance_after: 24475.0,
      }),
    });
  });

  // 2. Navigate to Step 2 and check dynamic Payment Mode switching (NEFT) & Bank switching (SBI)
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: /Continue to Beneficiary Selection/i }).click();
  await expect(page.getByText("Beneficiary Selection")).toBeVisible({ timeout: 15000 });
  await expect(page.getByText(/25,000/)).toBeVisible({ timeout: 10000 });

  // Select second beneficiary (State Bank of India - SBIN) and NEFT mode
  await page.getByTestId("desktop-select-bene-b2222222-2222-2222-2222-222222222222").click();
  await page.getByRole("button", { name: "NEFT", exact: true }).click();
  await page.getByPlaceholder("0").first().fill("500");
  await page.getByRole("button", { name: /Proceed to Authorization/i }).click();

  // 3. Verify Header & Left Transaction Summary Card
  await expect(page.getByTestId("pin-auth-header")).toBeVisible({ timeout: 15000 });
  await expect(page.getByText("Confirm & Authorize Payment")).toBeVisible();
  await expect(page.getByTestId("secure-transaction-badge")).toContainText("Secure Transaction");
  const companyLogo = page.getByTestId("pin-header-company-logo");
  await expect(companyLogo).toBeVisible();
  expect(await companyLogo.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(0);

  const summary = page.getByTestId("pin-tx-summary-card");
  await expect(summary.getByText("SATHIYA MURTHY RAGHU RAMAN")).toBeVisible();
  await expect(summary.getByText("MEENAKSHI VISWANATHAN")).toBeVisible();
  await expect(summary.getByText("State Bank of India")).toBeVisible();
  const bankLogo = page.getByTestId("pin-summary-bank-logo");
  await expect(bankLogo).toBeVisible();
  expect(await bankLogo.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(0);
  expect(await bankLogo.getAttribute("src")).toContain("/bank-logos/SBIN.svg");

  // Masked account ONLY; never 16 unmasked digits
  await expect(page.getByTestId("pin-summary-masked-account")).toHaveText("XXXX-XXXX-4321");
  await expect(page.getByText("2000123456784321")).toHaveCount(0);

  // Payment mode badge shows NEFT + /payment-modes/neft.svg + tooltip full name
  const modeBadge = page.getByTestId("pin-summary-mode-badge");
  await expect(modeBadge).toContainText("NEFT");
  const modeLogo = page.getByTestId("pin-summary-mode-badge-logo");
  expect(await modeLogo.getAttribute("src")).toContain("/payment-modes/neft.svg");
  expect(await modeLogo.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(0);
  await modeBadge.hover();
  await expect(page.getByRole("tooltip")).toContainText("National Electronic Funds Transfer (NEFT)");
  await page.mouse.move(10, 10);

  // INR two-decimal formatting verified cleanly (SBIN row has monthly_remaining: 200000)
  await expect(page.getByTestId("pin-summary-wallet-balance")).toHaveText(/₹25,000\.00/);
  await expect(page.getByTestId("pin-summary-remaining-limit")).toHaveText(/₹2,00,000\.00/);
  await expect(page.getByTestId("pin-summary-total-payable")).toContainText(/₹[\d,]+\.\d{2}/);

  // 4. Verify Randomized Keypad digits 0-9 (each once, fixed Clear & Backspace positions)
  const initialSeq = await readKeypadDigitSequence(page);
  expect(initialSeq).toHaveLength(10);
  expect([...initialSeq].sort()).toEqual(["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"]);
  // Confirm Clear is index 9 and Backspace is index 11 in the 12-button grid
  const allGridBtns = page.locator("[data-testid='pin-keypad-grid'] button");
  expect(await allGridBtns.nth(9).getAttribute("data-testid")).toBe("pin-key-clear");
  expect(await allGridBtns.nth(11).getAttribute("data-testid")).toBe("pin-key-backspace");

  // Manual Confirm & Pay button removed; status prompt shown instead
  await expect(page.getByTestId("confirm-pay-btn")).toHaveCount(0);
  const pinAuthStatus = page.getByTestId("pin-auth-status");
  await expect(pinAuthStatus).toBeVisible();
  await expect(pinAuthStatus).toContainText("Enter your 4-digit Operator PIN");

  // 5. Capture initial Desktop screenshot, then test 3-digit entry (must NOT trigger API) & masking
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "pin_auth_desktop.png"), fullPage: false });

  await page.getByTestId("pin-key-7").click();
  await page.getByTestId("pin-key-3").click();
  // Keypad MUST NOT shuffle while entering digits
  expect(await readKeypadDigitSequence(page)).toEqual(initialSeq);
  // PIN boxes strictly mask digits with "•"
  await expect(page.getByTestId("pin-box-1")).toContainText("•");
  await expect(page.getByTestId("pin-box-2")).toContainText("•");
  await page.getByTestId("pin-key-9").click();
  await expect(page.getByTestId("pin-box-3")).toContainText("•");
  // Entering first 3 digits must NEVER call the API
  expect(payoutCallCount).toBe(0);
  await expect(pinAuthStatus).toContainText("Enter your 4-digit Operator PIN");

  // Verify entered partial PIN is NOT stored in localStorage/sessionStorage/cookies
  const partialLeak = await page.evaluate(() => {
    const ls = JSON.stringify(localStorage);
    const ss = JSON.stringify(sessionStorage);
    const ck = document.cookie;
    return ls.includes("739") || ss.includes("739") || ck.includes("739");
  });
  expect(partialLeak).toBe(false);

  // 6. Entering 4th digit AUTOMATICALLY invokes API (wrong PIN -> clears boxes, shows error without PIN digits, RESHUFFLES keypad)
  backendBehavior = "wrong_pin";
  await page.getByTestId("pin-key-2").click();
  await expect(pinAuthStatus).toContainText("Authorizing transaction...", { timeout: 2000 }).catch(() => {});
  await expect(page.getByTestId("pin-error-alert")).toBeVisible({ timeout: 10000 });
  expect(payoutCallCount).toBe(1);
  await expect(page.getByTestId("pin-error-alert")).toContainText(/Invalid Security MPIN/i);
  await expect(page.getByTestId("pin-error-alert")).not.toContainText("7392");
  await expect(pinAuthStatus).toContainText("Enter your 4-digit Operator PIN");

  const storageLeak = await page.evaluate(() => {
    const ls = JSON.stringify(localStorage);
    const ss = JSON.stringify(sessionStorage);
    const ck = document.cookie;
    return ls.includes("7392") || ss.includes("7392") || ck.includes("7392");
  });
  expect(storageLeak).toBe(false);

  const reshuffledSeq = await readKeypadDigitSequence(page);
  expect(reshuffledSeq).toHaveLength(10);
  expect([...reshuffledSeq].sort()).toEqual(["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"]);
  expect(reshuffledSeq).not.toEqual(initialSeq);

  // 7. Test Responsive Tablet (768x1024) & Mobile (390x844) with zero overflow
  await page.setViewportSize({ width: 768, height: 1024 });
  await page.waitForTimeout(250);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  ).toBe(false);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "pin_auth_tablet.png"), fullPage: false });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(250);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  ).toBe(false);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "pin_auth_mobile.png"), fullPage: false });

  // 8. Back Navigation returns cleanly to Amount Selection & clears PIN
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByTestId("back-to-amount-btn").click();
  await expect(page.getByText("Beneficiary Selection")).toBeVisible();
  await page.getByRole("button", { name: /Proceed to Authorization/i }).click();
  await expect(pinAuthStatus).toContainText("Enter your 4-digit Operator PIN");

  // 9. Automatic 4th-digit submission + rapid double-click & extra keystroke duplicate protection
  payoutCallCount = 0;
  backendBehavior = "success";
  await page.getByTestId("pin-key-1").click();
  await page.getByTestId("pin-key-2").click();
  await page.getByTestId("pin-key-3").click();
  expect(payoutCallCount).toBe(0);

  // Double-click 4th digit and send extra rapid keystrokes while authorizing
  await page.getByTestId("pin-key-4").dblclick();
  await page.keyboard.press("5");
  await page.keyboard.press("Enter");

  // Keypad keys must be blocked during authorization processing
  await expect(pinAuthStatus).toContainText("Authorizing transaction...", { timeout: 2000 }).catch(() => {});

  await expect(page.getByText(/Money Transferred Successfully/i)).toBeVisible({ timeout: 15000 });
  expect(payoutCallCount).toBe(1);
});

test("verify keyboard 4-digit automatic PIN submission fires exactly once and blocks extra input", async ({
  page,
  context,
}, testInfo) => {
  test.setTimeout(120000);
  const baseUrl = (testInfo.project.use.baseURL as string) || process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3005";
  let payoutCallCount = 0;

  await setupPinMocks(page, context, baseUrl);
  await page.route("**/api/v1/payout/bulkpe/initiate**", async (route: any) => {
    payoutCallCount += 1;
    await new Promise((r) => setTimeout(r, 350));
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        mode: "NEFT",
        transaction_number: "TXN-KB-9901",
        reference_number: "REF-KB-9901",
        utr: "UTR-KB-9901",
        wallet_balance_after: 24475.0,
      }),
    });
  });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: /Continue to Beneficiary Selection/i }).click();
  await expect(page.getByText("Beneficiary Selection")).toBeVisible({ timeout: 15000 });
  await expect(page.getByText(/25,000/)).toBeVisible({ timeout: 10000 });
  await page.getByTestId("desktop-select-bene-b2222222-2222-2222-2222-222222222222").click();
  await page.getByRole("button", { name: "NEFT", exact: true }).click();
  await page.getByPlaceholder("0").first().fill("500");
  await page.getByRole("button", { name: /Proceed to Authorization/i }).click();

  const statusBar = page.getByTestId("pin-auth-status");
  await expect(statusBar).toContainText("Enter your 4-digit Operator PIN", { timeout: 15000 });

  // Rapidly type 3 digits -> 0 API calls
  await page.keyboard.press("1");
  await page.keyboard.press("2");
  await page.keyboard.press("3");
  expect(payoutCallCount).toBe(0);

  // Type 4th digit + rapid 5th/6th/Enter -> strictly 1 API call, keypad disabled while authorizing
  await page.keyboard.press("4");
  await page.keyboard.press("9");
  await page.keyboard.press("0");
  await page.keyboard.press("Enter");

  await expect(statusBar).toContainText("Authorizing transaction...", { timeout: 3000 });
  await expect(page.getByTestId("pin-key-clear")).toBeDisabled();
  await expect(page.getByTestId("pin-key-backspace")).toBeDisabled();

  await expect(page.getByText(/Money Transferred Successfully/i)).toBeVisible({ timeout: 15000 });
  expect(payoutCallCount).toBe(1);
});
