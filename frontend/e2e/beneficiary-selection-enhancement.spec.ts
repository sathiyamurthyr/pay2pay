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
            email: "sathiya@near4you.store",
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

  await page.route("**/api/v1/beneficiaries/*/favourite**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true }),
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

test("verify icon-first customer header, hover & keyboard tooltips, collapsed-by-default rows, expand chevron, filters, and desktop/tablet/mobile layouts", async ({
  page,
  context,
}, testInfo) => {
  test.setTimeout(120000);
  const baseUrl = (testInfo.project.use.baseURL as string) || "http://127.0.0.1:3005";
  await setupDmtMocks(page, context, baseUrl);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });

  const continueBtn = page.getByRole("button", { name: /Continue to Beneficiary Selection/i });
  await expect(continueBtn).toBeVisible({ timeout: 20000 });
  await continueBtn.click();

  await expect(page.getByText("Beneficiary Selection")).toBeVisible({ timeout: 15000 });
  const header = page.getByTestId("customer-summary-header");
  await expect(header).toBeVisible();

  // 1. Customer Header displays visible customer name, mobile number, and customer ID alongside icons
  await expect(page.getByTestId("header-customer-name")).toHaveText(/SATHIYA MURTHY RAGHU RAMAN/i);
  await expect(page.getByTestId("header-customer-mobile")).toHaveText(/\+91 9176669426/i);
  await expect(page.getByTestId("header-customer-id")).toHaveText(/CUST-917666/i);

  const headerTestIds = [
    "header-icon-customer-details",
    "header-customer-name",
    "header-icon-kyc",
    "header-icon-bank-status",
    "header-icon-mobile",
    "header-customer-mobile",
    "header-icon-customer-id",
    "header-customer-id",
    "header-action-edit-customer",
    "header-action-switch-customer",
  ];
  const boxes: any[] = [];
  for (const tid of headerTestIds) {
    const el = page.getByTestId(tid);
    await expect(el, `Missing header item: ${tid}`).toBeVisible();
    const box = await el.boundingBox();
    expect(box).not.toBeNull();
    boxes.push(box);
  }
  // Ensure header elements do not overlap
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      const overlap = !(a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y);
      expect(overlap, `Header elements ${headerTestIds[i]} and ${headerTestIds[j]} overlap`).toBe(false);
    }
  }

  // 1b. Verify all 7 Beneficiary Selection table headings remain readable TEXT
  const beneTableHeadings = page.getByRole("table", { name: "beneficiary table" }).locator("thead th");
  await expect(beneTableHeadings).toHaveCount(7);
  await expect(beneTableHeadings.nth(0)).toHaveText("#");
  await expect(beneTableHeadings.nth(1)).toHaveText("Beneficiary");
  await expect(beneTableHeadings.nth(2)).toHaveText("Bank & Account");
  await expect(beneTableHeadings.nth(3)).toHaveText("Limit");
  await expect(beneTableHeadings.nth(4)).toHaveText("Status");
  await expect(beneTableHeadings.nth(5)).toHaveText("Details");
  await expect(beneTableHeadings.nth(6)).toHaveText("Select");

  // 2. All beneficiary rows collapsed by default (0 expanded panels on initial load)
  await expect(page.locator("[data-testid^='desktop-expanded-']")).toHaveCount(0);
  await expect(page.locator("[data-testid^='mobile-expanded-']")).toHaveCount(0);
  // Official bank logos render with naturalWidth > 0
  const idbiLogo = page.getByTestId("desktop-bene-logo-b1111111-1111-1111-1111-111111111111");
  await expect(idbiLogo).toBeVisible();
  expect(await idbiLogo.evaluate((el: HTMLImageElement) => el.naturalWidth)).toBeGreaterThan(0);

  await page.screenshot({ path: path.join(ARTIFACT_DIR, "hdr_after_desktop.png"), fullPage: false });

  // 2b. Add Beneficiary button is icon-only with accessible label & tooltip on hover + focus
  const addBeneBtn = page.getByTestId("add-beneficiary-btn");
  await expect(addBeneBtn).toBeVisible();
  expect((await addBeneBtn.innerText()).trim()).toBe("");
  await expect(addBeneBtn).toHaveAttribute("aria-label", "Add Beneficiary");

  // Hover shows "Add Beneficiary" tooltip
  await addBeneBtn.hover();
  await expect(page.getByRole("tooltip")).toContainText("Add Beneficiary", { timeout: 5000 });
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "hdr_after_add_tooltip.png"), fullPage: false });
  await page.mouse.move(10, 10);
  await expect(page.getByRole("tooltip")).toHaveCount(0);

  // Keyboard focus shows "Add Beneficiary" tooltip
  await addBeneBtn.focus();
  await expect(page.getByRole("tooltip", { name: "Add Beneficiary" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("tooltip")).toHaveCount(0);

  // 3. Hover over each header icon shows corresponding actual information tooltip
  const hoverChecks: Array<[string, RegExp]> = [
    ["header-icon-customer-details", /SATHIYA MURTHY RAGHU RAMAN/i],
    ["header-icon-kyc", /KYC Verified.*PAN/i],
    ["header-icon-bank-status", /Bank Accounts:\s*4 of 6 verified/i],
    ["header-icon-mobile", /\+91 9176669426/i],
    ["header-icon-customer-id", /CUST-917666/i],
    ["header-action-edit-customer", /Edit Customer.*SATHIYA MURTHY/i],
    ["header-action-switch-customer", /Switch Customer.*CUST-917666/i],
  ];

  for (const [tid, regex] of hoverChecks) {
    await page.getByTestId(tid).hover();
    await expect(page.getByRole("tooltip")).toContainText(regex, { timeout: 5000 });
    if (tid === "header-icon-mobile") {
      await page.screenshot({ path: path.join(ARTIFACT_DIR, "bene_sel_tooltip.png"), fullPage: false });
    }
    await page.mouse.move(10, 10);
    await expect(page.getByRole("tooltip")).toHaveCount(0);
  }

  // 4. Keyboard focus also displays accessible tooltips (Tab through focusable header icons)
  await page.getByTestId("header-icon-customer-details").focus();
  await expect(page.getByRole("tooltip", { name: /SATHIYA MURTHY/i })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("tooltip", { name: /KYC Verified/i })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("tooltip", { name: /Bank Accounts:/i })).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("tooltip", { name: /\+91 9176669426/i })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("tooltip")).toHaveCount(0);

  // 5. Expand / Collapse chevron on single row expands ONLY that row, then collapses cleanly
  const expandBtn2 = page.getByTestId("desktop-expand-bene-b2222222-2222-2222-2222-222222222222");
  await expect(expandBtn2).toHaveAttribute("aria-expanded", "false");
  await expandBtn2.click();
  await expect(expandBtn2).toHaveAttribute("aria-expanded", "true");
  await expect(page.locator("[data-testid^='desktop-expanded-']")).toHaveCount(1);
  await expect(page.getByTestId("desktop-expanded-b2222222-2222-2222-2222-222222222222")).toBeVisible();
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "bene_sel_expanded.png"), fullPage: false });

  // Clicking chevron again collapses it
  await expandBtn2.click();
  await expect(expandBtn2).toHaveAttribute("aria-expanded", "false");
  await expect(page.locator("[data-testid^='desktop-expanded-']")).toHaveCount(0);

  // 6. Icon-only Search, Status Filter menu, Sort menu, Favorite toggle & Pagination
  const filterBtn = page.getByTestId("filter-status-btn");
  await filterBtn.click();
  await page.getByRole("menuitem", { name: "Pending" }).click();
  const beneTable = page.getByRole("table", { name: "beneficiary table" });
  await expect(beneTable.getByText("ARAVIND KRISHNAN")).toBeVisible();
  await expect(beneTable.getByText("MEENAKSHI VISWANATHAN")).toHaveCount(0);

  await filterBtn.click();
  await page.getByRole("menuitem", { name: "All Status" }).click();
  await expect(beneTable.getByText("MEENAKSHI VISWANATHAN")).toBeVisible();

  await page.getByTestId("sort-bene-btn").click();
  await page.getByRole("menuitem", { name: "Sort: A–Z" }).click();
  await expect(beneTable.getByText("ARAVIND KRISHNAN")).toBeVisible();
  await page.getByTestId("sort-bene-btn").click();
  await page.getByRole("menuitem", { name: "Sort: Recent" }).click();

  // Select beneficiary preserves single-select radio/check behaviour & never exposes raw 16 digits
  await expect(page.getByText("1234567890126974")).toHaveCount(0);
  const selectRow2 = page.getByTestId("desktop-select-bene-b2222222-2222-2222-2222-222222222222");
  await selectRow2.click();
  await expect(selectRow2).toHaveAttribute("aria-label", "Selected");

  // 7. Tablet layout (768x1024) zero overflow
  await page.setViewportSize({ width: 768, height: 1024 });
  await page.waitForTimeout(250);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  ).toBe(false);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "hdr_after_tablet.png"), fullPage: false });

  // 8. Mobile layout (390x844) zero overflow + collapsed by default + expand toggle
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(250);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)
  ).toBe(false);
  await expect(page.locator("[data-testid^='mobile-expanded-']")).toHaveCount(0);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "hdr_after_mobile.png"), fullPage: false });

  await page.getByTestId("mobile-expand-bene-b2222222-2222-2222-2222-222222222222").click();
  await expect(page.locator("[data-testid^='mobile-expanded-']")).toHaveCount(1);
  await page.getByTestId("mobile-expand-bene-b2222222-2222-2222-2222-222222222222").click();
  await expect(page.locator("[data-testid^='mobile-expanded-']")).toHaveCount(0);
});
