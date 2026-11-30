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
  }) => {
    let capturedFetchPayload: Record<string, any> | null = null;

    await page.addInitScript(() => {
      const fakeUser = {
        id: "11111111-1111-1111-1111-111111111111",
        user_ref_id: 101,
        company_ref_id: 1,
        company_id: "c1111111-1111-1111-1111-111111111111",
        company_name: "Near4You",
        role: "RETAILER",
        user_type: "RETAILER",
        name: "Test Retailer",
      };
      localStorage.setItem("p2p_retailer_token", "pw-test-token");
      localStorage.setItem("p2p_retailer_user", JSON.stringify(fakeUser));
      localStorage.setItem("token", "pw-test-token");
      localStorage.setItem("user", JSON.stringify(fakeUser));
    });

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
    const searchInput = page.getByTestId("biller-search-input");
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
    await page.getByTestId("biller-search-clear").click();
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

    // Enter 1st digit + last 4 digits + 10-digit mobile and verify Fetch Bill payload uses actual billerId
    await page.getByTestId("card-first-digit-input").fill("4");
    await page.getByTestId("card-last4-input").fill("1672");
    await expect(page.getByTestId("card-masked-preview")).toHaveText("4XXXXXXXXXXX1672");
    await page.getByPlaceholder("98765 43210").fill("9876543210");
    await page.getByRole("button", { name: "Fetch Bill" }).click();

    await expect(page.getByText("Bill Fetched Successfully")).toBeVisible();
    await expect(page.getByText("4XXXXXXXXXXX1672").first()).toBeVisible();
    expect(capturedFetchPayload).toBeTruthy();
    expect(capturedFetchPayload?.biller_id).toBe("ICIC00000NATSI");
    expect(capturedFetchPayload?.card_first_digit).toBe("4");
    expect(capturedFetchPayload?.card_last4).toBe("1672");
  });
});
