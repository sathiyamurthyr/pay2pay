import { test, expect } from "@playwright/test";
import path from "path";

const ARTIFACT_DIR =
  "C:/Users/Sathyamoorthy/.gemini/antigravity/brain/d3958ae0-a04e-4ced-849a-54e13558b1be";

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

test("verify beneficiary favourite add, remove, persistence on reload, step navigation, active filter, failure rollback, rapid-click dedupe, and customer isolation", async ({
  page,
  context,
}, testInfo) => {
  test.setTimeout(120000);
  const baseUrl = (testInfo.project.use.baseURL as string) || "http://127.0.0.1:3005";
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

  // Stateful persisted backend simulation isolated per customer
  const favDb: Record<string, boolean> = {
    "b1111111-1111-1111-1111-111111111111": false, // Customer A bene 1
    "b2222222-2222-2222-2222-222222222222": false, // Customer A bene 2
    "b3333333-3333-3333-3333-333333333333": false, // Customer B bene 1
  };
  let toggleCallCount = 0;
  let forceNextToggleFailure = false;
  let toggleDelayMs = 80;

  const CUSTOMERS: Record<string, any> = {
    "9176669426": {
      public_id: "cust-aaa-1111",
      customer_number: "CUST-917666",
      full_name: "SATHIYA MURTHY RAGHU RAMAN",
      mobile_number: "9176669426",
      kyc_status: "VERIFIED",
      kyc_verification_status: "VERIFIED",
      verification_method: "PAN",
      pan_verified: true,
      monthly_limit: 200000,
      monthly_remaining: 185000,
      // Deliberately stale customer-preloaded entry (is_favourite omitted/false) to verify /beneficiaries DB wins
      beneficiaries: [
        {
          id: "b1111111-1111-1111-1111-111111111111",
          name: "SATHIYA MURTHY RAGHU RAMAN",
          accountNumber: "1234567890126974",
          ifsc: "IBKL0000001",
          bankName: "IDBI Bank Ltd",
          isVerified: true,
          is_favourite: false,
        },
      ],
    },
    "9840012345": {
      public_id: "cust-bbb-2222",
      customer_number: "CUST-984001",
      full_name: "ANITA RAJAGOPAL",
      mobile_number: "9840012345",
      kyc_status: "VERIFIED",
      kyc_verification_status: "VERIFIED",
      verification_method: "PAN",
      pan_verified: true,
      monthly_limit: 200000,
      monthly_remaining: 200000,
      beneficiaries: [],
    },
  };

  await page.route("**/api/v1/auth/**", async (route: any) => {
    if (route.request().url().includes("/me")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: {
            id: "11111111-1111-1111-1111-111111111111",
            name: "Test Retailer",
            role: "RETAILER",
            user_type: "RETAILER",
            user_type_ref_id: 2,
            company_name: "Near4You",
          },
        }),
      });
      return;
    }
    await route.continue();
  });

  await page.route("**/api/v1/security/public-key**", async (route: any) => {
    await route.fulfill({ status: 404, contentType: "application/json", body: JSON.stringify({ detail: "No key in E2E mock" }) });
  });

  await page.route("**/api/v1/companies/branding**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ company_name: "Near4You" }) });
  });

  await page.route("**/api/v1/notifications/**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true, data: [] }) });
  });

  await page.route("**/api/v1/favorites/**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ status: "SUCCESS", menus: [], favorites: [] }) });
  });

  await page.route("**/api/v1/retailer/profile**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true, data: { retailer_code: "N4U-R669426", name: "Test Retailer" } }) });
  });

  await page.route("**/api/v1/services/status**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ services: { DMT: true } }) });
  });

  await page.route("**/api/v1/payout/dashboard/retailer/header-wallet**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true, main_balance: 25000.0, balance: 25000.0 }) });
  });

  await page.route("**/api/v1/wallet/balance**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true, data: { main_balance: 25000.0, balance: 25000.0 } }) });
  });

  await page.route("**/api/v1/customers/**", async (route: any) => {
    const url = route.request().url();
    const match = url.includes("9840012345") ? CUSTOMERS["9840012345"] : CUSTOMERS["9176669426"];
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ status: "SUCCESS", data: [match] }),
    });
  });

  await page.route("**/api/v1/beneficiaries**", async (route: any) => {
    const url = route.request().url();
    if (url.includes("/toggle-favorite") || url.includes("/toggle-favourite")) {
      await route.fallback();
      return;
    }
    if (url.includes("/limits")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          data: { daily_limit: 50000, daily_remaining: 50000, monthly_limit: 200000, monthly_remaining: 185000, is_active: true, is_verified: true },
        }),
      });
      return;
    }

    const isCustB = url.includes("cust-bbb-2222") || url.includes("9840012345");
    const list = isCustB
      ? [
          {
            public_id: "b3333333-3333-3333-3333-333333333333",
            beneficiary_number: "BEN-101",
            full_name: "ANITA HDFC SAVER",
            account_number: "3333444455556666",
            account_number_masked: "XXXX-XXXX-6666",
            ifsc: "HDFC0000100",
            bank_name: "HDFC Bank",
            verification_status: "VERIFIED",
            is_favourite: favDb["b3333333-3333-3333-3333-333333333333"],
            status: "ACTIVE",
            monthly_limit: 200000,
            monthly_remaining: 200000,
          },
        ]
      : [
          {
            public_id: "b1111111-1111-1111-1111-111111111111",
            beneficiary_number: "BEN-001",
            full_name: "SATHIYA MURTHY RAGHU RAMAN",
            account_number: "1234567890126974",
            account_number_masked: "XXXX-XXXX-6974",
            ifsc: "IBKL0000001",
            bank_name: "IDBI Bank Ltd",
            verification_status: "VERIFIED",
            is_favourite: favDb["b1111111-1111-1111-1111-111111111111"],
            status: "ACTIVE",
            monthly_limit: 200000,
            monthly_remaining: 185000,
          },
          {
            public_id: "b2222222-2222-2222-2222-222222222222",
            beneficiary_number: "BEN-002",
            full_name: "MEENAKSHI VISWANATHAN",
            account_number: "2000123456784321",
            account_number_masked: "XXXX-XXXX-4321",
            ifsc: "SBIN0000800",
            bank_name: "State Bank of India",
            verification_status: "VERIFIED",
            is_favourite: favDb["b2222222-2222-2222-2222-222222222222"],
            status: "ACTIVE",
            monthly_limit: 200000,
            monthly_remaining: 200000,
          },
        ];

    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true, data: list }) });
  });

  await page.route("**/api/v1/beneficiaries/*/toggle-favorite", async (route: any) => {
    toggleCallCount += 1;
    const urlParts = route.request().url().split("/");
    const bId = urlParts[urlParts.length - 2];

    if (toggleDelayMs > 0) {
      await new Promise((r) => setTimeout(r, toggleDelayMs));
    }

    if (forceNextToggleFailure) {
      forceNextToggleFailure = false;
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ detail: "Database transaction error updating favourite" }),
      });
      return;
    }

    favDb[bId] = !favDb[bId];
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        message: "Beneficiary favorite state updated successfully",
        data: {
          beneficiary_id: bId,
          is_favorite: favDb[bId],
          is_favourite: favDb[bId],
          source: "DATABASE",
        },
      }),
    });
  });

  // Step 1 -> Open Customer A in Beneficiary Selection
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/retailer/dmt?mobile=9176669426", { waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: /Continue to Beneficiary Selection/i }).click();
  await expect(page.getByText("Beneficiary Selection")).toBeVisible({ timeout: 15000 });

  const star1 = page.getByTestId("desktop-fav-bene-b1111111-1111-1111-1111-111111111111");
  const star2 = page.getByTestId("desktop-fav-bene-b2222222-2222-2222-2222-222222222222");
  await expect(star1).toHaveAttribute("aria-label", "Mark as Favorite");
  await expect(star2).toHaveAttribute("aria-label", "Mark as Favorite");

  // 1 & 8. Add beneficiary 1 to favourites + test rapid double-click fires ONLY 1 request!
  toggleCallCount = 0;
  toggleDelayMs = 250;
  await star1.dblclick();
  await expect(star1).toHaveAttribute("aria-label", "Remove from Favorites", { timeout: 5000 });
  await page.waitForTimeout(300);
  expect(toggleCallCount).toBe(1);
  expect(favDb["b1111111-1111-1111-1111-111111111111"]).toBe(true);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "fav_after_desktop.png"), fullPage: false });

  // 4. Navigate to Step 3 (PIN Authorization) and back -> star must remain active!
  await page.getByRole("button", { name: "NEFT", exact: true }).click();
  await page.getByPlaceholder("0").first().fill("500");
  await page.getByRole("button", { name: /Proceed to Authorization/i }).click();
  await expect(page.getByText("Operator PIN Authorization")).toBeVisible({ timeout: 15000 });
  await page.getByTestId("back-to-amount-btn").click();
  await expect(page.getByTestId("desktop-fav-bene-b1111111-1111-1111-1111-111111111111")).toHaveAttribute(
    "aria-label",
    "Remove from Favorites"
  );

  // 3. Reload page completely and return -> persisted favourite from DB must STILL show active despite stale customer.beneficiaries!
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: /Continue to Beneficiary Selection/i }).click();
  await expect(page.getByTestId("desktop-fav-bene-b1111111-1111-1111-1111-111111111111")).toHaveAttribute(
    "aria-label",
    "Remove from Favorites",
    { timeout: 15000 }
  );
  await expect(page.getByTestId("desktop-fav-bene-b2222222-2222-2222-2222-222222222222")).toHaveAttribute(
    "aria-label",
    "Mark as Favorite"
  );

  // 7. API failure on star toggle rolls back star state and then retry succeeds
  toggleDelayMs = 50;
  forceNextToggleFailure = true;
  await page.getByTestId("desktop-fav-bene-b2222222-2222-2222-2222-222222222222").click();
  await expect(page.getByText(/Favourite Update Failed/i)).toBeVisible({ timeout: 8000 });
  await expect(page.getByTestId("desktop-fav-bene-b2222222-2222-2222-2222-222222222222")).toHaveAttribute(
    "aria-label",
    "Mark as Favorite"
  );

  // Retry succeeds cleanly
  await page.getByTestId("desktop-fav-bene-b2222222-2222-2222-2222-222222222222").click();
  await expect(page.getByTestId("desktop-fav-bene-b2222222-2222-2222-2222-222222222222")).toHaveAttribute(
    "aria-label",
    "Remove from Favorites"
  );

  // 5 & 6. Apply Favourite filter -> displays only favourited rows; removing favourite updates filtered list immediately!
  const beneTable = page.getByRole("table", { name: "beneficiary table" });
  await page.getByTestId("filter-favorites-btn").click();
  await expect(beneTable.getByText("SATHIYA MURTHY RAGHU RAMAN")).toBeVisible();
  await expect(beneTable.getByText("MEENAKSHI VISWANATHAN")).toHaveCount(1);
  await page.screenshot({ path: path.join(ARTIFACT_DIR, "fav_filter_desktop.png"), fullPage: false });

  // Unfavourite bene 2 while filter is active -> immediately disappears from filtered table
  await page.getByTestId("desktop-fav-bene-b2222222-2222-2222-2222-222222222222").click();
  await expect(beneTable.getByText("MEENAKSHI VISWANATHAN")).toHaveCount(0);
  await expect(beneTable.getByText("SATHIYA MURTHY RAGHU RAMAN")).toBeVisible();

  // Turn off Favourite filter -> both beneficiaries visible again, with bene 1 active and bene 2 inactive
  await page.getByTestId("filter-favorites-btn").click();
  await expect(beneTable.getByText("MEENAKSHI VISWANATHAN")).toBeVisible();

  // 9. Switch to Customer B -> verify Customer B's beneficiary favourite state is isolated (unstarred)
  await page.getByTestId("header-action-switch-customer").click();
  const mobileSearch = page.getByRole("textbox", { name: /Search by Mobile/i });
  await expect(mobileSearch).toBeVisible({ timeout: 10000 });
  await mobileSearch.fill("9840012345");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("ANITA RAJAGOPAL")).toBeVisible({ timeout: 10000 });
  await page.getByRole("button", { name: /Continue to Beneficiary Selection/i }).click();
  await expect(page.getByTestId("desktop-fav-bene-b3333333-3333-3333-3333-333333333333")).toHaveAttribute(
    "aria-label",
    "Mark as Favorite",
    { timeout: 15000 }
  );
});
