import { test, expect } from "@playwright/test";
import path from "path";

const ARTIFACT_DIR =
  "C:/Users/Sathyamoorthy/.gemini/antigravity/brain/d3958ae0-a04e-4ced-849a-54e13558b1be/scratch";
const PREFIX = process.env.CAPTURE_PREFIX || "after";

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
    branch_name: "CHENNAI MAIN",
    verification_status: "VERIFIED",
    is_verified: true,
    is_favourite: false,
    transfer_count: 3,
    status: "ACTIVE",
    daily_remaining: 50000,
    monthly_limit: 200000,
    monthly_remaining: 200000,
  },
  {
    public_id: "b3333333-3333-3333-3333-333333333333",
    beneficiary_number: "BEN-003",
    full_name: "ARAVIND KRISHNAN",
    account_holder_name: "ARAVIND KRISHNAN",
    relationship: "Brother",
    account_number: "50100123456789",
    account_number_masked: "XXXX-XXXX-6789",
    ifsc: "HDFC0000240",
    bank_code: "HDFC",
    bank_name: "HDFC Bank",
    branch_name: "ADYAR, CHENNAI",
    verification_status: "PENDING",
    is_verified: false,
    is_favourite: false,
    transfer_count: 1,
    status: "ACTIVE",
    daily_remaining: 50000,
    monthly_limit: 200000,
    monthly_remaining: 150000,
  },
  {
    public_id: "b4444444-4444-4444-4444-444444444444",
    beneficiary_number: "BEN-004",
    full_name: "LAKSHMI NARAYANAN",
    account_holder_name: "LAKSHMI NARAYANAN",
    relationship: "Mother",
    account_number: "0009012345671122",
    account_number_masked: "XXXX-XXXX-1122",
    ifsc: "ICIC0000009",
    bank_code: "ICIC",
    bank_name: "ICICI Bank",
    branch_name: "T NAGAR",
    verification_status: "FAILED",
    is_verified: false,
    is_favourite: false,
    transfer_count: 0,
    status: "ACTIVE",
    daily_remaining: 50000,
    monthly_limit: 200000,
    monthly_remaining: 200000,
  },
  {
    public_id: "b5555555-5555-5555-5555-555555555555",
    beneficiary_number: "BEN-005",
    full_name: "KARTHIK SUBRAMANIAN",
    account_holder_name: "KARTHIK SUBRAMANIAN",
    relationship: "Friend",
    account_number: "9180100123455566",
    account_number_masked: "XXXX-XXXX-5566",
    ifsc: "UTIB0000006",
    bank_code: "UTIB",
    bank_name: "Axis Bank",
    branch_name: "ANNA NAGAR",
    verification_status: "VERIFIED",
    is_verified: true,
    is_favourite: false,
    transfer_count: 2,
    status: "ACTIVE",
    daily_remaining: 50000,
    monthly_limit: 200000,
    monthly_remaining: 195000,
  },
  {
    public_id: "b6666666-6666-6666-6666-666666666666",
    beneficiary_number: "BEN-006",
    full_name: "RAMASAMY VENKAT",
    account_holder_name: "RAMASAMY VENKAT",
    relationship: "Other",
    account_number: "8800112233447788",
    account_number_masked: "XXXX-XXXX-7788",
    ifsc: "ZZZB0000001",
    bank_code: "ZZZB",
    bank_name: "Regional Gramin Bank",
    branch_name: "MAIN BRANCH",
    verification_status: "VERIFIED",
    is_verified: true,
    is_favourite: false,
    transfer_count: 0,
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

async function setupDmtMocks(page: any, context: any, baseUrl: string) {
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
      body: JSON.stringify({ success: true, data: { main_balance: 25400.0, balance: 25400.0 } }),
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
  });
}

test("verify DMT beneficiary selection UI redesign", async ({ page, context }, testInfo) => {
  test.setTimeout(90000);
  const baseUrl = (testInfo.project.use.baseURL as string) || "https://login.near4you.store";
  await setupDmtMocks(page, context, baseUrl);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });

  const continueBtn = page.getByRole("button", { name: /Continue to Beneficiary Selection/i });
  await expect(continueBtn).toBeVisible({ timeout: 20000 });
  await continueBtn.click();

  await expect(page.getByText("Beneficiary Selection")).toBeVisible({ timeout: 15000 });
  if (PREFIX !== "before") {
    await expect(page.getByTestId("desktop-bene-logo-b1111111-1111-1111-1111-111111111111")).toBeVisible({ timeout: 15000 });
  } else {
    await expect(page.getByText("SATHIYA MURTHY RAGHU RAMAN").first()).toBeVisible();
  }
  await page.waitForTimeout(400);

  await page.screenshot({ path: path.join(ARTIFACT_DIR, `dmt_${PREFIX}_desktop.png`), fullPage: false });

  if (PREFIX !== "before") {
    // 0. Customer Header icon-only controls & status icons
    await expect(page.getByRole("button", { name: "View Profile" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Change Customer" })).toBeVisible();
    await expect(page.getByRole("img", { name: /KYC Status:/i }).first()).toBeVisible();
    await expect(page.getByText("KYC: VERIFIED")).toHaveCount(0);

    // 1. Official bank logos replace initials on desktop
    for (const [id, expectedLogo, unexpectedInitials] of [
      ["b1111111-1111-1111-1111-111111111111", "/bank-logos/IBKL.svg", "SA"],
      ["b2222222-2222-2222-2222-222222222222", "/bank-logos/SBIN.svg", "ME"],
      ["b3333333-3333-3333-3333-333333333333", "/bank-logos/HDFC.svg", "AR"],
      ["b4444444-4444-4444-4444-444444444444", "/bank-logos/ICIC.svg", "LA"],
      ["b5555555-5555-5555-5555-555555555555", "/bank-logos/UTIB.svg", "KA"],
    ]) {
      const logo = page.getByTestId(`desktop-bene-logo-${id}`);
      await expect(logo).toBeVisible();
      expect(await logo.getAttribute("src")).toContain(expectedLogo);
      expect(await logo.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(0);
      await expect(page.locator("table").getByText(unexpectedInitials, { exact: true })).toHaveCount(0);
    }

    // Check masked account numbers NEVER show full 16 digits
    await expect(page.getByText("1234567890126974")).toHaveCount(0);

    // Verify Failed status icon exists for b444... and Verified icon exists
    await expect(page.getByRole("img", { name: "Verification failed" }).first()).toBeVisible();
    await expect(page.getByRole("img", { name: "Verification pending" }).first()).toBeVisible();
    await expect(page.getByRole("img", { name: "Verified beneficiary" }).first()).toBeVisible();

    // Toggle View Details on second row
    const viewDetailsBtn = page.getByTestId("desktop-view-details-b2222222-2222-2222-2222-222222222222");
    await viewDetailsBtn.click();
    await expect(page.getByTestId("desktop-expanded-b2222222-2222-2222-2222-222222222222")).toBeVisible();
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(ARTIFACT_DIR, `dmt_${PREFIX}_desktop_expanded.png`), fullPage: false });
    await viewDetailsBtn.click();

    // Check Pagination page 2 -> Regional Gramin Bank uses DEFAULT.svg fallback (never initials)
    await page.getByRole("button", { name: "2", exact: true }).click();
    const fallbackLogo = page.getByTestId("desktop-bene-logo-b6666666-6666-6666-6666-666666666666");
    await expect(fallbackLogo).toBeVisible();
    expect(await fallbackLogo.getAttribute("src")).toContain("/bank-logos/DEFAULT.svg");
    await page.getByRole("button", { name: "1", exact: true }).click();

    // Test Status Filter & Search
    const searchInput = page.getByPlaceholder(/Search beneficiary/i);
    await searchInput.fill("SBIN");
    const beneTable = page.getByRole("table", { name: "beneficiary table" });
    await expect(beneTable.getByText("MEENAKSHI VISWANATHAN")).toBeVisible();
    await expect(beneTable.getByText("ARAVIND KRISHNAN")).toHaveCount(0);
    await searchInput.fill("");

    // Select second row and verify selected state flips
    const selectRow2 = page.getByTestId("desktop-select-bene-b2222222-2222-2222-2222-222222222222");
    await selectRow2.click();
    await expect(selectRow2).toHaveAttribute("aria-label", "Selected");

    // Check zero horizontal overflow on Desktop
    const overflowDesktop = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(overflowDesktop).toBe(false);

    // Mobile viewport check
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    await expect(page.getByTestId("mobile-bene-logo-b1111111-1111-1111-1111-111111111111")).toBeVisible();
    const overflowMobile = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth
    );
    expect(overflowMobile).toBe(false);
    await page.screenshot({ path: path.join(ARTIFACT_DIR, `dmt_${PREFIX}_mobile.png`), fullPage: false });
  } else {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(ARTIFACT_DIR, `dmt_before_mobile.png`), fullPage: false });
  }
});
