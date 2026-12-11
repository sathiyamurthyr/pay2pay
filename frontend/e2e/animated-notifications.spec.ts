import { test, expect } from "@playwright/test";
import path from "path";

const ARTIFACT_DIR =
  "C:/Users/Sathyamoorthy/.gemini/antigravity/brain/d3958ae0-a04e-4ced-849a-54e13558b1be";

const MOCK_BANKS = [
  {
    bank_id: "IBKL",
    bank_name: "IDBI Bank Ltd",
    bank_code: "IBKL",
    short_name: "IDBI",
    ifsc_prefix: "IBKL",
    ifsc_code: "IBKL0000001",
  },
  {
    bank_id: "SBIN",
    bank_name: "State Bank of India",
    bank_code: "SBIN",
    short_name: "SBI",
    ifsc_prefix: "SBIN",
    ifsc_code: "SBIN0000800",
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

async function setupRetailerMocks(page: any, context: any, baseUrl: string) {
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
      body: JSON.stringify({ success: true, data: { main_balance: 5000.0, balance: 5000.0 } }),
    });
  });

  await page.route("**/header-wallet**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        wallet_balance: 5000.0,
        available_balance: 5000.0,
        retailer_code: "P2P-R264322",
      }),
    });
  });

  await page.route("**/api/v1/beneficiaries/context**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: {
          customer: {
            public_id: "e49e51f2-5522-4ae3-9910-c57eac25f2e6",
            customer_number: "CUST-917666",
            full_name: "SATHIYA MURTHY RAGHU RAMAN",
            mobile_number: "9176669426",
          },
        },
      }),
    });
  });

  await page.route("**/api/v1/beneficiaries/bank-verification-config**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: { verification_method: "PENNY_LESS", verification_charge: 3.54, is_enabled: true },
      }),
    });
  });

  await page.route("**/api/v1/beneficiaries/directory**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: { items: [], total: 0, active_total: 0, page: 1, page_size: 5, total_pages: 1, available_banks: [] },
      }),
    });
  });

  await page.route("**/api/v1/beneficiaries/epic014/bank-master**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true, data: MOCK_BANKS }),
    });
  });

  await page.route("**/api/v1/payout-workflow/epic014/check-duplicate-account**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ is_duplicate: false }),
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
            pan_verified: true,
            monthly_limit: 200000,
            monthly_remaining: 185000,
          },
        ],
      }),
    });
  });

  await page.route("**/api/v1/beneficiaries", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: [
          {
            public_id: "b1111111-1111-1111-1111-111111111111",
            full_name: "SATHIYA MURTHY RAGHU RAMAN",
            account_number: "1234567890126974",
            account_number_masked: "XXXX-XXXX-6974",
            ifsc: "IBKL0000001",
            bank_name: "IDBI Bank Ltd",
            verification_status: "VERIFIED",
            is_verified: true,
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
      body: JSON.stringify({
        success: true,
        data: [
          {
            public_id: "b1111111-1111-1111-1111-111111111111",
            full_name: "SATHIYA MURTHY RAGHU RAMAN",
            account_number: "1234567890126974",
            account_number_masked: "XXXX-XXXX-6974",
            ifsc: "IBKL0000001",
            bank_name: "IDBI Bank Ltd",
            verification_status: "VERIFIED",
            is_verified: true,
            monthly_limit: 200000,
            monthly_remaining: 185000,
          },
        ],
      }),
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

test("verify animated Lottie notifications, static completion transition, sound pairing, reduced motion, and mobile responsiveness", async ({
  page,
  context,
  request,
}, testInfo) => {
  test.setTimeout(120000);
  const baseUrl = testInfo.project.use.baseURL || "http://127.0.0.1:3005";

  // 1. Validate Lottie JSON assets are served with HTTP 200 and expected 60fps / 72 frames (1.2s) metadata
  for (const file of [
    "notification-success.json",
    "notification-error.json",
    "notification-warning.json",
  ]) {
    const res = await request.get(`${baseUrl}/animations/${file}`);
    expect(res.status(), `${file} must return HTTP 200`).toBe(200);
    const json = await res.json();
    expect(json.fr).toBe(60);
    expect(json.op).toBe(72);
    expect(json.w).toBe(100);
    expect(json.h).toBe(100);
  }

  await setupRetailerMocks(page, context, baseUrl);

  let verifyMode: "fail" | "success" = "fail";
  await page.route("**/api/v1/beneficiaries/epic014/add-and-verify**", async (route: any) => {
    if (verifyMode === "fail") {
      await route.fulfill({
        status: 400,
        contentType: "application/json",
        body: JSON.stringify({ detail: { message: "Bank gateway timeout during verification." } }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        verification_status: "VERIFIED",
        beneficiary: {
          beneficiary_id: "ben-anim-1",
          short_ben_id: "BEN-ANIM01",
          registered_name_in_bank: "SATHIYA MURTHY R",
          name_at_bank: "SATHIYA MURTHY R",
          ifsc_code: "IBKL0000001",
          bank_name: "IDBI Bank Ltd",
          utr: "UTR-ANIM-001",
        },
      }),
    });
  });

  await page.route("**/api/v1/payout/bulkpe/initiate**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        transaction_number: "TXN-ANIM-9991",
        reference_number: "REF-ANIM-9991",
        utr: "UTR-BULKPE-ANIM1",
        wallet_balance_after: 4475.0,
      }),
    });
  });

  // 2. Navigate to beneficiary registration & verify mismatch warning toast / sound unlock
  await page.goto("/retailer/beneficiary", { waitUntil: "domcontentloaded" });
  await expect(page.getByText(/Account Details/i).first()).toBeVisible({ timeout: 15000 });
  await page.locator("body").click({ position: { x: 10, y: 10 } });

  await page.getByLabel(/Account Number/i).first().fill("1234567890126974");
  await page.getByLabel(/Confirm Account Number/i).first().fill("1234567890126974");
  await page.locator("[role='combobox']").last().click();
  await page.getByRole("option", { name: /IDBI Bank Ltd/i }).first().click();

  await expect(page.getByText("Account numbers match and are unique for this customer.")).toBeVisible();
  const submitBtn = page.getByRole("button", { name: /Verify & Add Beneficiary/i });

  // 3. Failed verification -> Centered animated failure dialog + error sound
  verifyMode = "fail";
  await submitBtn.click();
  await page.getByRole("button", { name: /Confirm & Debit/i }).click();

  const failDialog = page.getByTestId("n4y-dialog-failure");
  await expect(failDialog).toBeVisible({ timeout: 10000 });
  const failLottie = page.getByTestId("dialog-lottie-failure");
  await expect(failLottie).toBeVisible();
  const failBox = await failLottie.boundingBox();
  expect(failBox?.width).toBeGreaterThanOrEqual(64);
  expect(failBox?.width).toBeLessThanOrEqual(100);
  await expect(failDialog.getByText("Verification Failed")).toBeVisible();
  await expect(failDialog.getByText(/verify the account number and IFSC/i)).toBeVisible();
  await page.waitForTimeout(250);
  let diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("error");
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "anim_failure_dialog.png"), fullPage: false });
  await failDialog.getByRole("button", { name: /^Close$/i }).click();
  await expect(failDialog).toBeHidden();

  // 4. Successful verification -> Centered animated success dialog + SVG Lottie -> static completed badge + success sound
  verifyMode = "success";
  await submitBtn.click();
  await page.getByRole("button", { name: /Confirm & Debit/i }).click();

  const okDialog = page.getByTestId("n4y-dialog-success");
  await expect(okDialog).toBeVisible({ timeout: 10000 });
  const okLottie = page.getByTestId("dialog-lottie-success");
  await expect(okLottie).toBeVisible();
  const okBox = await okLottie.boundingBox();
  expect(okBox?.width).toBeGreaterThanOrEqual(64);
  expect(okBox?.width).toBeLessThanOrEqual(100);
  await expect(okDialog.getByText("Verification Successful")).toBeVisible();
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "anim_success_dialog.png"), fullPage: false });

  // Wait for 1.2s Lottie animation to finish and settle into static icon state ("completed")
  await expect
    .poll(async () => await okLottie.getAttribute("data-animation-state"), { timeout: 5000 })
    .toBe("completed");

  diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("success");
  await okDialog.getByRole("button", { name: /^Continue$/i }).click();
  await expect(okDialog).toBeHidden();

  // 5. DMT Warning Toast (exceeding balance) + Payment Success Receipt Lottie (dmt-receipt-success-lottie)
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });
  const continueBtn = page.getByRole("button", { name: /Continue to Beneficiary Selection/i });
  await expect(continueBtn).toBeVisible({ timeout: 15000 });
  await continueBtn.click();
  await expect(page.getByText("Beneficiary Selection")).toBeVisible();
  await expect(page.getByText(/5,000/)).toBeVisible({ timeout: 10000 });
  await page.getByRole("button", { name: "NEFT", exact: true }).click();

  const amountInput = page.getByPlaceholder("0").first();
  await amountInput.fill("10000"); // Exceeds wallet -> Warning toast + warning sound
  const warnToast = page.getByTestId("n4y-toast-warning");
  await expect(warnToast).toBeVisible({ timeout: 5000 });
  const warnLottie = page.getByTestId("toast-lottie-warning");
  await expect(warnLottie).toBeVisible();
  await page.waitForTimeout(250);
  const warnBox = await warnLottie.boundingBox();
  expect(warnBox?.width).toBeGreaterThanOrEqual(64);
  expect(warnBox?.width).toBeLessThanOrEqual(100);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "anim_warning_toast.png"), fullPage: false });

  diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("warning");

  // Dismiss toast or continue seamlessly (non-blocking) -> Execute transfer -> Completed receipt Lottie
  await amountInput.fill("500");
  await page.getByRole("button", { name: /Proceed to Authorization/i }).click();
  await expect(page.getByLabel("PIN Digit 1")).toBeVisible({ timeout: 10000 });
  await page.getByRole("button", { name: /^1$/ }).click();
  await page.getByRole("button", { name: /^2$/ }).click();
  await page.getByRole("button", { name: /^3$/ }).click();
  await page.getByRole("button", { name: /^4$/ }).click();
  await page.getByTestId("confirm-pay-btn").click();

  await expect(page.getByText(/Money Transferred Successfully/i)).toBeVisible({ timeout: 15000 });
  const receiptLottie = page.getByTestId("dmt-receipt-success-lottie");
  await expect(receiptLottie).toBeVisible();
  const receiptBox = await receiptLottie.boundingBox();
  expect(receiptBox?.width).toBeGreaterThanOrEqual(64);
  expect(receiptBox?.width).toBeLessThanOrEqual(100);

  // 6. Reduced Motion verification -> immediate static icon without motion
  await page.emulateMedia({ reducedMotion: "reduce" });
  // Trigger warning toast in UI on DMT page
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: /Continue to Beneficiary Selection/i }).click();
  await expect(page.getByText(/5,000/)).toBeVisible({ timeout: 10000 });
  await page.getByRole("button", { name: "NEFT", exact: true }).click();
  await page.getByPlaceholder("0").first().fill("10000");

  const rmWarnToast = page.getByTestId("n4y-toast-warning");
  await expect(rmWarnToast).toBeVisible({ timeout: 5000 });
  await expect(page.getByTestId("toast-lottie-warning")).toHaveAttribute(
    "data-animation-state",
    "reduced-motion"
  );

  // 7. Mobile viewport responsiveness check
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(250);
  const mobileOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth
  );
  expect(mobileOverflow).toBe(false);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "anim_mobile_toast.png"), fullPage: false });
});
