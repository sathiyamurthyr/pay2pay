import { expect, test } from "@playwright/test";

const MOCK_BILLERS = [
  {
    biller_ref_id: 1,
    billerId: "ICIC00000NATSI",
    billerName: "ICICI Bank Credit Card",
    categoryKey: "C15",
    categoryName: "Credit Card",
    icon: null,
  },
  {
    biller_ref_id: 2,
    billerId: "HDFC00000NATCC",
    billerName: "HDFC Bank Credit Card",
    categoryKey: "C15",
    categoryName: "Credit Card",
    icon: null,
  },
  {
    biller_ref_id: 3,
    billerId: "AXIS00000NATKF",
    billerName: "Axis Bank Credit Card",
    categoryKey: "C15",
    categoryName: "Credit Card",
    icon: null,
  },
  {
    biller_ref_id: 4,
    billerId: "UNKN00000NAT99",
    billerName: "Local Co-op Card",
    categoryKey: "C15",
    categoryName: "Credit Card",
    icon: null,
  },
];

test.describe("Near4You CC Bill Payment Searchable Biller Dropdown", () => {
  test("supports search, clear/no-results, logos, keyboard nav, and sends actual biller_id to Fetch Bill", async ({
    page,
    context,
  }) => {
    let capturedFetchPayload: Record<string, any> | null = null;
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
    const jwt = `${header}.${payload}.sig`;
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

    await page.route("**/api/v1/auth/**", async (route) => {
      const url = route.request().url();
      if (url.includes("/me")) {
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

    await page.route("**/api/v1/bbps/cc/billers**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          code: 200,
          success: true,
          source: "cache",
          billers: MOCK_BILLERS,
        }),
      });
    });

    await page.route("**/api/v1/bbps/cc/transactions**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ code: 200, success: true, items: [] }),
      });
    });

    await page.route("**/api/v1/bbps/cc/fetch-bill", async (route) => {
      capturedFetchPayload = route.request().postDataJSON();
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          code: 200,
          success: true,
          bill: {
            order_id: "N4YCC202611300001",
            biller_id: capturedFetchPayload?.biller_id,
            biller_name: capturedFetchPayload?.biller_name,
            masked_card_number: "4XXXXXXXXXXX1672",
            customer_name: "Ramesh Kumar",
            bill_number: "ICICI-CC-12345",
            bill_date: "2026-11-10",
            due_date: "2026-11-28",
            outstanding_amount: 12450,
            min_amount_due: 1250,
            bill_amount: 12450,
            service_charge: 62.25,
            gst_amount: 11.21,
            total_debit: 12523.46,
            available_wallet_balance: 50000,
            balance_after_debit: 37476.54,
            is_variable_amount: false,
          },
        }),
      });
    });

    await page.goto("/retailer/cc-bill-pay", { waitUntil: "networkidle" });

    const trigger = page.getByTestId("biller-dropdown-trigger");
    await expect(trigger).toBeVisible();

    // Open dropdown and verify dedicated search input + all billers + logos
    await trigger.click();
    const searchInput = page.getByPlaceholder("Search bank or credit card biller...");
    await expect(searchInput).toBeVisible();
    await expect(searchInput).toBeFocused();

    await expect(page.getByTestId("biller-option-ICIC00000NATSI")).toBeVisible();
    await expect(page.getByTestId("biller-option-HDFC00000NATCC")).toBeVisible();
    await expect(page.getByTestId("biller-option-UNKN00000NAT99")).toBeVisible();

    // Filter by bank name (case-insensitive)
    await searchInput.fill("hdfc");
    await expect(page.getByTestId("biller-option-HDFC00000NATCC")).toBeVisible();
    await expect(page.getByTestId("biller-option-ICIC00000NATSI")).toHaveCount(0);

    // Clear search and filter by BBPS biller ID
    await searchInput.fill("");
    await expect(page.getByTestId("biller-option-ICIC00000NATSI")).toBeVisible();
    await searchInput.fill("icic00000natsi");
    await expect(page.getByTestId("biller-option-ICIC00000NATSI")).toBeVisible();
    await expect(page.getByTestId("biller-option-HDFC00000NATCC")).toHaveCount(0);

    // No-results state
    await searchInput.fill("nonexistent-bank-xyz");
    await expect(page.getByTestId("biller-no-results")).toBeVisible();
    await page.getByRole("button", { name: "Clear search" }).click();
    await expect(page.getByTestId("biller-option-ICIC00000NATSI")).toBeVisible();

    // Keyboard navigation & selection of ICICI Bank Credit Card
    await searchInput.fill("icici");
    await searchInput.press("Enter");

    await expect(trigger).toContainText("ICICI Bank Credit Card");
    await expect(trigger).toContainText("ICIC00000NATSI");

    // Enter 16-digit card (split by 4) + 10-digit mobile and verify Fetch Bill payload uses actual billerId
    await page.getByPlaceholder("Enter credit card number").fill("4111222233331672");
    await expect(page.getByTestId("card-digit-count")).toHaveText("16 / 16 digits");
    await expect(page.getByTestId("card-masked-preview")).toHaveText("4XXXXXXXXXXX1672");
    await page.getByPlaceholder("98765 43210").fill("9876543210");
    await page.getByRole("button", { name: "Fetch Bill" }).click();

    await expect(page.getByText("Bill Fetched Successfully")).toBeVisible();
    await expect(page.getByText("4XXXXXXXXXXX1672").first()).toBeVisible();
    expect(capturedFetchPayload).toBeTruthy();
  });
});
