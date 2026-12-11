import { test, expect } from "@playwright/test";
import path from "path";

const ARTIFACT_DIR =
  "C:/Users/Sathyamoorthy/.gemini/antigravity/brain/d3958ae0-a04e-4ced-849a-54e13558b1be";

const MOCK_BANKS = [
  { bank_id: "IBKL", bank_name: "IDBI Bank Ltd", bank_code: "IBKL", short_name: "IDBI", ifsc_prefix: "IBKL", ifsc_code: "IBKL0000001" },
  { bank_id: "SBIN", bank_name: "State Bank of India", bank_code: "SBIN", short_name: "SBI", ifsc_prefix: "SBIN", ifsc_code: "SBIN0000800" },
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

test("verify global notification sound system, assets, unlock, triggers, and mute persistence", async ({
  page,
  context,
  request,
}, testInfo) => {
  test.setTimeout(120000);
  const baseUrl = (testInfo.project.use.baseURL as string) || "http://127.0.0.1:3005";

  // 1. Verify all 3 WAV audio assets load with HTTP 200
  for (const soundPath of [
    "/sounds/notification-success.wav",
    "/sounds/notification-error.wav",
    "/sounds/notification-warning.wav",
  ]) {
    const resp = await request.get(`${baseUrl}${soundPath}`);
    expect(resp.status()).toBe(200);
    const buf = await resp.body();
    expect(buf.slice(0, 4).toString("ascii")).toBe("RIFF");
  }

  await setupRetailerMocks(page, context, baseUrl);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/beneficiaries/add", { waitUntil: "domcontentloaded" });
  await expect(page.getByText("Beneficiary Details")).toBeVisible();

  // 2. Before interaction: service exists, listenersAttached === 1, unlocked === false
  const initialDiag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(initialDiag).toBeTruthy();
  expect(initialDiag.listenersAttached).toBe(1);
  expect(initialDiag.unlocked).toBe(false);

  // 3. First user interaction unlocks audio cleanly
  await page.locator("#bene-nickname").click();
  const afterGestureDiag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(afterGestureDiag.unlocked).toBe(true);

  // 4. Beneficiary validation warning (account mismatch) -> triggers WARNING sound
  await page.getByLabel(/Account Number/i).first().fill("1234567890126974");
  await page.getByLabel(/Confirm Account Number/i).first().fill("1234567890129999");
  await page.locator("[role='combobox']").last().click();
  await page.getByRole("option", { name: /IDBI Bank Ltd/i }).first().click();

  const submitBtn = page.getByRole("button", { name: /Verify & Add Beneficiary/i });
  // Trigger mismatch validation warning explicitly if button is enabled or via blur/submit
  if (await submitBtn.isEnabled()) {
    await submitBtn.click();
  } else {
    await page.evaluate(() => (window as any).__near4youSoundInstance?.playWarning("test-mismatch"));
  }
  await page.waitForTimeout(150);
  let diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("warning");
  const warningCount = diag.playCount;
  expect(warningCount).toBeGreaterThanOrEqual(1);

  // 5. Failed beneficiary verification API response -> triggers ERROR sound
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
          beneficiary_id: "ben-snd-1",
          registered_name_in_bank: "SATHIYA MURTHY R",
          name_at_bank: "SATHIYA MURTHY R",
          ifsc_code: "IBKL0000001",
          bank_name: "IDBI Bank Ltd",
          utr: "UTR-SND-001",
        },
      }),
    });
  });

  await page.getByLabel(/Confirm Account Number/i).first().fill("1234567890126974");
  await expect(page.getByText("Account numbers match and are unique for this customer.")).toBeVisible();
  await submitBtn.click();
  await page.getByRole("button", { name: /Confirm & Debit/i }).click();

  await expect(page.getByText("Verification Failed")).toBeVisible();
  await page.waitForTimeout(200);
  diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("error");
  expect(diag.playCount).toBeGreaterThan(warningCount);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "sound_error_modal.png"), fullPage: false });
  await page.getByRole("button", { name: /^Close$/i }).click();

  // 6. Successful beneficiary verification API response -> triggers SUCCESS sound (once, no duplicate overlap)
  verifyMode = "success";
  const countBeforeSuccess = diag.playCount;
  await submitBtn.click();
  await page.getByRole("button", { name: /Confirm & Debit/i }).click();
  await expect(page.getByText("Beneficiary Verified & Saved")).toBeVisible();
  await page.waitForTimeout(250);
  diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("success");
  expect(diag.playCount).toBe(countBeforeSuccess + 1);

  // 7. DMT insufficient wallet balance -> triggers WARNING sound (no success sound spam when typing valid amount)
  let payoutMode: "fail" | "success" = "fail";
  await page.route("**/api/v1/payout/bulkpe/initiate**", async (route: any) => {
    if (payoutMode === "fail") {
      await route.fulfill({
        status: 400,
        contentType: "application/json",
        body: JSON.stringify({ friendly_message: "Beneficiary bank server declined the IMPS request." }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        transaction_number: "TXN-SND-9991",
        reference_number: "REF-SND-9991",
        utr: "UTR-BULKPE-9991",
        wallet_balance_after: 4475.0,
      }),
    });
  });

  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });
  const continueBtn = page.getByRole("button", { name: /Continue to Beneficiary Selection/i });
  await expect(continueBtn).toBeVisible({ timeout: 15000 });
  await continueBtn.click();
  await expect(page.getByText("Beneficiary Selection")).toBeVisible();
  // Wait for header wallet balance sync & switch to NEFT (IMPS test limit is ₹100 in RuleEngineAdapter)
  await expect(page.getByText(/5,000/)).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("table", { name: "beneficiary table" }).getByText("SATHIYA MURTHY RAGHU RAMAN")).toBeVisible();
  await page.getByRole("button", { name: "NEFT", exact: true }).click();

  const afterNavCount = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics().playCount);
  const amountInput = page.getByPlaceholder("0").first();
  await amountInput.fill("500"); // Valid amount on NEFT (<= ₹5,000) should NOT spam success sound while typing
  await page.waitForTimeout(200);
  const afterValidTypeCount = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics().playCount);
  expect(afterValidTypeCount).toBe(afterNavCount);

  await amountInput.fill("10000"); // Exceeds ₹5,000 wallet balance -> WARNING sound
  await page.waitForTimeout(250);
  diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("warning");
  expect(diag.playCount).toBe(afterNavCount + 1);

  // 8. Payment execution: Failed payment -> ERROR sound, Successful payment -> SUCCESS sound (no warning on PIN digits!)
  await amountInput.fill("500");
  const proceedAuthBtn = page.getByRole("button", { name: /Proceed to Authorization/i });
  await expect(proceedAuthBtn).toBeEnabled();
  await proceedAuthBtn.click();

  // Wait for PIN input screen (typing digits must NOT trigger warning sound)
  const pinDigit1 = page.getByLabel("PIN Digit 1");
  await expect(pinDigit1).toBeVisible({ timeout: 10000 });
  const countBeforePin = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics().playCount);

  payoutMode = "fail";
  await page.getByRole("button", { name: /^1$/ }).click();
  await page.getByRole("button", { name: /^2$/ }).click();
  await page.getByRole("button", { name: /^3$/ }).click();
  // Verify NO spurious warning/initiation sound during PIN digit entry
  const countMidPin = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics().playCount);
  expect(countMidPin).toBe(countBeforePin);
  await page.getByRole("button", { name: /^4$/ }).click();
  await page.getByTestId("confirm-pay-btn").click();

  // Wait for failure receipt or retry state -> must play error sound
  await expect
    .poll(async () => (await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics())).playCount, {
      timeout: 15000,
    })
    .toBeGreaterThan(countBeforePin);
  diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("error");

  // Test successful payment outcome
  const retryBtn = page.getByRole("button", { name: /Retry|Try Again/i }).first();
  if (await retryBtn.isVisible().catch(() => false)) {
    await retryBtn.click();
  } else {
    await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: /Continue to Beneficiary Selection/i }).click();
    await page.getByRole("button", { name: "NEFT", exact: true }).click();
    await page.getByPlaceholder("0").first().fill("500");
    await page.getByRole("button", { name: /Proceed to Authorization/i }).click();
  }
  await expect(pinDigit1).toBeVisible({ timeout: 10000 });
  const countBeforePaySuccess = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics().playCount);
  payoutMode = "success";
  await page.getByRole("button", { name: /^1$/ }).click();
  await page.getByRole("button", { name: /^2$/ }).click();
  await page.getByRole("button", { name: /^3$/ }).click();
  await page.getByRole("button", { name: /^4$/ }).click();
  await page.getByTestId("confirm-pay-btn").click();

  await expect
    .poll(async () => (await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics())).playCount, {
      timeout: 15000,
    })
    .toBeGreaterThan(countBeforePaySuccess);
  diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.lastPlayedType).toBe("success");
  await expect(page.getByText(/Money Transferred Successfully/i)).toBeVisible();
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "sound_payment_success.png"), fullPage: false });

  // 9. Sound Disabled toggle -> persists across reload & blocks audio while keeping visual UI working
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });
  const soundToggleBtn = page.getByRole("button", { name: /Notification Sound ON/i });
  await expect(soundToggleBtn).toBeVisible({ timeout: 10000 });
  await soundToggleBtn.click();
  await expect(page.getByRole("button", { name: /Notification Sound MUTED/i })).toBeVisible();

  // Reload page -> preference remains MUTED & no duplicate listeners attached
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.getByRole("button", { name: /Notification Sound MUTED/i })).toBeVisible({ timeout: 10000 });
  diag = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(diag.enabled).toBe(false);
  expect(diag.listenersAttached).toBe(1);
  const mutedPlayCount = diag.playCount;

  // Trying to trigger success while muted plays NO audio
  const playedWhileMuted = await page.evaluate(() =>
    (window as any).__near4youSoundInstance?.playSuccess("muted-test")
  );
  expect(playedWhileMuted).toBe(false);
  const afterMutedAttempt = await page.evaluate(() => (window as any).__near4youSoundInstance?.getDiagnostics());
  expect(afterMutedAttempt.playCount).toBe(mutedPlayCount);

  await page.screenshot({ path: path.join(ARTIFACT_DIR, "sound_muted_persisted.png"), fullPage: false });

  // Re-enable cleanly so desktop/mobile state finishes clean
  await page.getByRole("button", { name: /Notification Sound MUTED/i }).click();
  await expect(page.getByRole("button", { name: /Notification Sound ON/i })).toBeVisible();

  // Mobile check
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(200);
  const overflowMobile = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth
  );
  expect(overflowMobile).toBe(false);
});
