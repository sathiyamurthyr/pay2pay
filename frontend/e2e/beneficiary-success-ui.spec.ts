import { test, expect } from "@playwright/test";
import path from "path";

const ARTIFACT_DIR =
  "C:/Users/Sathyamoorthy/.gemini/antigravity/brain/d3958ae0-a04e-4ced-849a-54e13558b1be/scratch";
const PREFIX = process.env.CAPTURE_PREFIX || "verify";

const MOCK_BANKS = [
  { bank_id: "IBKL", bank_name: "IDBI Bank Ltd", bank_code: "IBKL", short_name: "IDBI", ifsc_prefix: "IBKL", ifsc_code: "IBKL0000001" },
  { bank_id: "SBIN", bank_name: "State Bank of India", bank_code: "SBIN", short_name: "SBI", ifsc_prefix: "SBIN", ifsc_code: "SBIN0000001" },
  { bank_id: "HDFC", bank_name: "HDFC Bank", bank_code: "HDFC", short_name: "HDFC", ifsc_prefix: "HDFC", ifsc_code: "HDFC0000240" },
  { bank_id: "ZZZB", bank_name: "Gramin Cooperative Bank", bank_code: "ZZZB", short_name: "GCB", ifsc_prefix: "ZZZB", ifsc_code: "ZZZB0000001" },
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

async function setupRetailerBeneficiaryMocks(page: any, context: any, baseUrl: string) {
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
      body: JSON.stringify({
        success: true,
        data: { main_balance: 9662.92, balance: 9662.92 },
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

  await page.route("**/api/v1/beneficiaries/epic014/add-and-verify**", async (route: any) => {
    const body = JSON.parse(route.request().postData() || "{}");
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        verification_status: "VERIFIED",
        is_reused: false,
        beneficiary: {
          beneficiary_id: "ben-mock-001",
          registered_name_in_bank: "SATHIYA MURTHY R",
          name_at_bank: "SATHIYA MURTHY R",
          account_holder_name: "SATHIYA MURTHY R",
          ifsc_code: body.ifsc_code || "IBKL0000001",
          bank_name: body.bank_name || "IDBI Bank Ltd",
          branch: "NUNGAMBAKKAM, CHENNAI",
          utr: "UTR-CF-1796999001",
          verification_reference: "1485941679",
          account_status_code: "ACCOUNT_IS_VALID",
        },
      }),
    });
  });
}

async function completeBeneficiaryFlow(
  page: any,
  bankOptionText: string,
  accountNumber: string,
  nickname: string,
  navigate = true
) {
  if (navigate) {
    await page.goto("/retailer/beneficiaries/add", { waitUntil: "domcontentloaded" });
  }
  await expect(page.getByText("Beneficiary Details")).toBeVisible();

  await page.locator("#bene-nickname").fill(nickname);

  await page.getByLabel(/Account Number/i).first().fill(accountNumber);
  await page.getByLabel(/Confirm Account Number/i).first().fill(accountNumber);

  // Open MUI Select for bank selection
  const selectTrigger = page.locator("[role='combobox']").last();
  await selectTrigger.click();
  await page.getByRole("option", { name: new RegExp(bankOptionText, "i") }).first().click();

  await expect(page.getByText("Account numbers match and are unique for this customer.")).toBeVisible();
  const submitBtn = page.getByRole("button", { name: /Verify & Add Beneficiary/i });
  await expect(submitBtn).toBeEnabled();
  await submitBtn.click();

  // Confirm in modal
  const confirmBtn = page.getByRole("button", { name: /Confirm & Debit/i });
  await expect(confirmBtn).toBeVisible();
  await confirmBtn.click();

  // Dismiss Result Modal popup if shown
  const continueBtn = page.getByRole("button", { name: /^Continue$/i });
  await continueBtn.waitFor({ state: "visible", timeout: 8000 }).catch(() => {});
  if (await continueBtn.isVisible()) {
    await continueBtn.click();
  }

  await expect(page.getByText("Beneficiary Verified & Saved")).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, 0));
}

test("verify beneficiary success screen UI across banks & viewports", async ({ page, context }, testInfo) => {
  test.setTimeout(120000);
  const baseUrl = (testInfo.project.use.baseURL as string) || "https://login.near4you.store";
  await setupRetailerBeneficiaryMocks(page, context, baseUrl);

  // Desktop 1440x900 - IDBI Bank
  await page.setViewportSize({ width: 1440, height: 900 });
  await completeBeneficiaryFlow(page, "IDBI Bank Ltd", "1234567890126974", "IDBI Savings", true);
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, `${PREFIX}_desktop_idbi.png`), fullPage: false });

  if (PREFIX !== "before") {
    // Check compact banner height and action button heights
    const bannerBox = await page.getByTestId("bene-success-banner").boundingBox();
    expect(bannerBox?.height).toBeLessThanOrEqual(92);

    const logoImg = page.getByTestId("bene-summary-bank-logo");
    await expect(logoImg).toBeVisible();
    expect(await logoImg.getAttribute("src")).toContain("/bank-logos/IBKL.svg");
    expect(await logoImg.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(0);

    const addAnotherBtn = page.getByRole("button", { name: /Add Another Beneficiary/i });
    const dmtBtn = page.getByRole("button", { name: /Transfer Funds Now \(Go to DMT\)/i });
    const b1 = await addAnotherBtn.boundingBox();
    const b2 = await dmtBtn.boundingBox();
    expect(b1?.height).toBeGreaterThanOrEqual(44);
    expect(b1?.height).toBeLessThanOrEqual(52);
    expect(b2?.height).toBeGreaterThanOrEqual(44);
    expect(b2?.height).toBeLessThanOrEqual(52);

    const overflowDesktop = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(overflowDesktop).toBe(false);

    // Switch to another bank: State Bank of India
    await addAnotherBtn.click();
    await completeBeneficiaryFlow(page, "State Bank of India", "200012345678", "SBI Personal", false);
    await page.waitForTimeout(300);
    const sbiLogo = page.getByTestId("bene-summary-bank-logo");
    await expect(sbiLogo).toBeVisible();
    expect(await sbiLogo.getAttribute("src")).toContain("/bank-logos/SBIN.svg");
    expect(await sbiLogo.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(0);
    await page.screenshot({ path: path.join(ARTIFACT_DIR, `${PREFIX}_desktop_sbi.png`), fullPage: false });

    // Switch to unknown bank -> fallback DEFAULT.svg
    await page.getByRole("button", { name: /Add Another Beneficiary/i }).click();
    await completeBeneficiaryFlow(page, "Gramin Cooperative Bank", "998877665544", "Coop Acc", false);
    await page.waitForTimeout(300);
    const fallbackLogo = page.getByTestId("bene-summary-bank-logo");
    await expect(fallbackLogo).toBeVisible();
    expect(await fallbackLogo.getAttribute("src")).toContain("/bank-logos/DEFAULT.svg");

    // Mobile 390x844 - HDFC Bank
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: /Add Another Beneficiary/i }).click();
    await completeBeneficiaryFlow(page, "HDFC Bank", "50100123456789", "HDFC Main", false);
    await page.waitForTimeout(300);
    const hdfcLogo = page.getByTestId("bene-summary-bank-logo");
    await expect(hdfcLogo).toBeVisible();
    expect(await hdfcLogo.getAttribute("src")).toContain("/bank-logos/HDFC.svg");
    const overflowMobile = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(overflowMobile).toBe(false);
    await page.screenshot({ path: path.join(ARTIFACT_DIR, `${PREFIX}_mobile_hdfc.png`), fullPage: false });
  } else {
    // Also capture mobile before
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(200);
    await page.screenshot({ path: path.join(ARTIFACT_DIR, `before_mobile_idbi.png`), fullPage: false });
  }
});
