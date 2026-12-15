import { test, expect } from "@playwright/test";

function makeRetailerJwt() {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: "11111111-1111-1111-1111-111111111111",
      role: "RETAILER",
      user_type: "RETAILER",
      user_type_ref_id: 2,
      company_ref_id: 1,
      retailer_ref_id: 101,
      retailer_code: "N4U-R101",
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  ).toString("base64url");
  return `${header}.${payload}.sig`;
}

const SAMPLE_QR =
  "data:image/svg+xml;utf8," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 80"><rect width="80" height="80" fill="#fff"/><rect x="10" y="10" width="20" height="20" fill="#111"/></svg>'
  );

async function setupCardPayMocks(page: any, context: any, targetOrigin: string, isBulk = false) {
  const jwt = makeRetailerJwt();
  await context.addCookies([
    { name: "p2p_retailer_token", value: jwt, url: targetOrigin },
    { name: "p2p_access_token", value: jwt, url: targetOrigin },
    { name: "p2p_user_role", value: "RETAILER", url: targetOrigin },
    { name: "p2p_user_type_ref_id", value: "2", url: targetOrigin },
    { name: "p2p_remember_session", value: "true", url: targetOrigin },
    { name: "p2p_account_access", value: "ALLOWED", url: targetOrigin },
    { name: "p2p_destination", value: "DASHBOARD", url: targetOrigin },
  ]);

  await page.addInitScript((token: string) => {
    const fakeUser = {
      id: "11111111-1111-1111-1111-111111111111",
      user_ref_id: 101,
      user_type_ref_id: 2,
      company_ref_id: 1,
      company_name: "Near4You",
      role: "RETAILER",
      user_type: "RETAILER",
      name: "Ramesh Kumar",
    };
    localStorage.setItem("p2p_retailer_token", token);
    localStorage.setItem("p2p_access_token", token);
    localStorage.setItem("p2p_user_role", "RETAILER");
    localStorage.setItem("p2p_user_type_ref_id", "2");
    localStorage.setItem("p2p_remember_session", "true");
    localStorage.setItem("p2p_retailer_user", JSON.stringify(fakeUser));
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
          user_type_ref_id: 2,
          company_ref_id: 1,
          company_name: "Near4You",
          role: "RETAILER",
          user_type: "RETAILER",
        }),
      });
      return;
    }
    await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });

  await page.route("**/api/v1/services/test-mode/status**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        company_ref_id: 1,
        can_select_scenario: true,
        services: [{ service_code: "CREDIT_CARD", service_name: "Credit Card", current_mode: "TEST", test_mode_enabled: true }],
      }),
    });
  });

  const singleItem = {
    card_ref_id: 2,
    card_name: "Ramesh HDFC",
    mobile_no: "9840000001",
    bank_name: "HDFC BANK",
    bank_short_code: "HDFC",
    masked_card_no: "XXXX XXXX XXXX 4444",
    card_type: "Visa",
    bill_generation_date: "2026-12-05",
    bill_due_date: "2026-12-22",
    bill_status: "UPCOMING",
    bill_amount: 1000,
    service_charge: 15,
    charge_pct: 1.5,
    gst_rate_pct: 18,
    gst_amount: 2.7,
    other_charges: 0,
    total_payable: 1017.7,
  };

  const bulkItems = [
    singleItem,
    {
      ...singleItem,
      card_ref_id: 3,
      card_name: "Ramesh ICICI",
      bank_name: "ICICI BANK",
      bank_short_code: "ICIC",
      masked_card_no: "XXXX XXXX XXXX 0004",
      card_type: "MasterCard",
      bill_amount: 500,
      service_charge: 7.5,
      gst_amount: 1.35,
      total_payable: 508.85,
    },
  ];

  await page.route("**/api/v1/retailer/cards/payment/quote**", async (route: any) => {
    const items = isBulk ? bulkItems : [singleItem];
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "SUCCESS",
        mode: isBulk ? "BULK" : "SINGLE",
        items,
        summary: {
          selected_cards_count: items.length,
          total_bill_amount: isBulk ? 1500 : 1000,
          total_service_charges: isBulk ? 22.5 : 15,
          total_gst: isBulk ? 4.05 : 2.7,
          total_other_charges: 0,
          grand_total: isBulk ? 1526.55 : 1017.7,
        },
      }),
    });
  });

  await page.route("**/api/v1/retailer/cards/payment/confirm**", async (route: any) => {
    const body = route.request().postDataJSON() || {};
    const scenario = String(body.mock_scenario || "SUCCESS").toUpperCase();

    if (isBulk) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          status: "PARTIAL",
          batch_status: "PARTIAL",
          order_id: "MOCKCC-BATCH-BULK01",
          batch_order_id: "MOCKCC-BATCH-BULK01",
          is_mock: true,
          execution_mode: "TEST",
          provider_configured: true,
          message: "[TEST MODE] Credit Card bulk payment completed with mixed outcomes.",
          batch_summary: {
            total_selected_cards: 2,
            success_count: 1,
            failed_count: 1,
            reversed_count: 0,
            pending_count: 0,
            total_attempted_amount: 1526.55,
            batch_status: "PARTIAL",
          },
          receipts: [
            {
              ...singleItem,
              order_id: "MOCKCC20261213001",
              tid: "TCC20261213001",
              receipt_ref: "MOCKREC-MOCKCC20261213001",
              provider_ref: "MOCKPG-001",
              status: "SUCCESS",
              status_message: "Credit card bill payment completed successfully (TEST MODE).",
              wallet_debit_status: "SUCCESS",
              reversal_status: "NONE",
              payment_mode: "BULK",
              is_mock: true,
              execution_mode: "TEST",
              confirmed_at: "2026-12-13T05:30:00Z",
              retailer_name: "Ramesh Kumar",
              retailer_code: "N4U-R101",
            },
            {
              ...bulkItems[1],
              order_id: "MOCKCC20261213002",
              tid: "TCC20261213002",
              receipt_ref: "MOCKREC-MOCKCC20261213002",
              provider_ref: "MOCKPG-002",
              status: "FAILED",
              status_message: "Issuer bank declined transaction before wallet debit.",
              wallet_debit_status: "NOT_STARTED",
              reversal_status: "NONE",
              payment_mode: "BULK",
              is_mock: true,
              execution_mode: "TEST",
              confirmed_at: "2026-12-13T05:30:00Z",
              retailer_name: "Ramesh Kumar",
              retailer_code: "N4U-R101",
            },
          ],
          quote: {
            status: "SUCCESS",
            mode: "BULK",
            items: bulkItems,
            summary: {
              selected_cards_count: 2,
              total_bill_amount: 1500,
              total_service_charges: 22.5,
              total_gst: 4.05,
              total_other_charges: 0,
              grand_total: 1526.55,
            },
          },
        }),
      });
      return;
    }

    const st = scenario === "FAILED_NO_DEBIT" ? "FAILED" : scenario;
    const isFailNoDeb = scenario === "FAILED_NO_DEBIT";
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: st,
        batch_status: st,
        order_id: "MOCKCC20261213001",
        tid: "TCC20261213001",
        is_mock: true,
        execution_mode: "TEST",
        provider_configured: true,
        message: `[TEST MODE] Credit Card single payment ${st.toLowerCase()}.`,
        batch_summary: {
          total_selected_cards: 1,
          success_count: st === "SUCCESS" ? 1 : 0,
          failed_count: st === "FAILED" ? 1 : 0,
          reversed_count: st === "REVERSED" ? 1 : 0,
          pending_count: st === "PENDING" ? 1 : 0,
          total_attempted_amount: 1017.7,
          batch_status: st,
        },
        receipts: [
          {
            ...singleItem,
            order_id: "MOCKCC20261213001",
            tid: "TCC20261213001",
            receipt_ref: "MOCKREC-MOCKCC20261213001",
            provider_ref: "MOCKPG-SINGLE01",
            status: st,
            status_message: isFailNoDeb
              ? "Issuer bank declined transaction before wallet debit."
              : "Credit card bill payment completed successfully (TEST MODE).",
            wallet_debit_status: isFailNoDeb ? "NOT_STARTED" : "SUCCESS",
            reversal_status: "NONE",
            payment_mode: "SINGLE",
            is_mock: true,
            execution_mode: "TEST",
            confirmed_at: "2026-12-13T05:30:00Z",
            retailer_name: "Ramesh Kumar",
            retailer_code: "N4U-R101",
          },
        ],
        quote: {
          status: "SUCCESS",
          mode: "SINGLE",
          items: [singleItem],
          summary: {
            selected_cards_count: 1,
            total_bill_amount: 1000,
            total_service_charges: 15,
            total_gst: 2.7,
            total_other_charges: 0,
            grand_total: 1017.7,
          },
        },
      }),
    });
  });

  await page.route("**/api/v1/retailer/cards/receipts/**", async (route: any) => {
    const url = route.request().url();
    if (url.includes("/pdf")) {
      await route.fulfill({
        status: 200,
        contentType: "application/pdf",
        headers: { "content-disposition": 'attachment; filename="Near4You_CreditCard_Receipt_TCC20261213001.pdf"' },
        body: Buffer.from("%PDF-1.4\n%CCReceipt\n"),
      });
      return;
    }
    const isCard2 = url.includes("MOCKCC20261213002");
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        receipt_title: "CREDIT CARD PAYMENT RECEIPT",
        transaction: {
          tid: isCard2 ? "TCC20261213002" : "TCC20261213001",
          order_id: isCard2 ? "MOCKCC20261213002" : "MOCKCC20261213001",
          receipt_ref: isCard2 ? "MOCKREC-MOCKCC20261213002" : "MOCKREC-MOCKCC20261213001",
          card_ref_id: isCard2 ? 3 : 2,
          card_name: isCard2 ? "Ramesh ICICI" : "Ramesh HDFC",
          masked_card_no: isCard2 ? "XXXX XXXX XXXX 0004" : "XXXX XXXX XXXX 4444",
          bank_name: isCard2 ? "ICICI BANK" : "HDFC BANK",
          card_type: isCard2 ? "MasterCard" : "Visa",
          bill_amount: isCard2 ? 500 : 1000,
          service_charge: isCard2 ? 7.5 : 15,
          gst_amount: isCard2 ? 1.35 : 2.7,
          other_charges: 0,
          total_payable: isCard2 ? 508.85 : 1017.7,
          provider_ref: isCard2 ? "MOCKPG-002" : "MOCKPG-SINGLE01",
          payment_mode: isBulk ? "BULK" : "SINGLE",
          status: isCard2 ? "FAILED" : "SUCCESS",
          failure_stage: isCard2 ? "FAILED_NO_DEBIT" : "SUCCESS",
          status_headline: isCard2 ? "Payment Failed (No Wallet Debit)" : "Payment Successful",
          status_message: isCard2
            ? "Issuer bank declined transaction before wallet debit."
            : "Credit card bill payment completed successfully (TEST MODE).",
          wallet_debit_status: isCard2 ? "NOT_STARTED" : "SUCCESS",
          reversal_status: "NONE",
          is_mock: true,
          execution_mode: "TEST",
          retailer_name: "Ramesh Kumar",
          retailer_id: "N4U-R101",
          transaction_date: "13 Dec 2026",
          transaction_time: "11:00 AM",
          date_time: "13 Dec 2026, 11:00 AM",
        },
        brand: {
          company_code: "NEAR4YOU",
          display_name: "Near4You",
          logo_url: "/branding/logo_transparent.png",
          primary_colour: "#A20A3A",
          secondary_colour: "#F97316",
          support_email: "support@near4you.store",
          website: "https://near4you.store",
        },
        verification: {
          verify_token: "opaque-cc-token",
          verify_url: "https://login.near4you.store/r/opaque-cc-token",
          qr_data_uri: SAMPLE_QR,
        },
        pdf_filename: `Near4You_CreditCard_Receipt_${isCard2 ? "TCC20261213002" : "TCC20261213001"}.pdf`,
      }),
    });
  });

  await page.route("**/api/v1/wallet/**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ balance: 15000 }) });
  });
}

test.describe("Credit Card Payment Receipt Flow", () => {
  test("single payment confirmation opens Credit Card Receipt modal with TEST MODE, breakdown, QR & actions", async ({
    page,
    context,
    baseURL,
  }) => {
    const targetOrigin = baseURL || "http://127.0.0.1:3100";
    await page.setViewportSize({ width: 1366, height: 768 });
    await setupCardPayMocks(page, context, targetOrigin, false);

    await page.goto(`${targetOrigin}/retailer/cards/pay?card=2`, { waitUntil: "domcontentloaded" });
    await page.getByRole("checkbox").click();
    await page.getByRole("button", { name: /Confirm & Proceed to Payment/i }).click();

    await expect(page.getByText(/has been logged/i)).toHaveCount(0);

    const card = page.getByTestId("credit-card-receipt-card");
    await expect(card).toBeVisible();
    await expect(card.getByText("CREDIT CARD PAYMENT RECEIPT")).toBeVisible();
    await expect(card.getByTestId("cc-receipt-test-badge")).toHaveText("TEST MODE");
    await expect(card.getByText("Payment Successful")).toBeVisible();
    await expect(card.getByTestId("cc-receipt-masked-card")).toHaveText("XXXX XXXX XXXX 4444");
    await expect(card.getByTestId("cc-receipt-tid")).toHaveText("TCC20261213001");
    await expect(card.getByTestId("cc-receipt-share-btn")).toBeVisible();
    await expect(card.getByTestId("cc-receipt-print-btn")).toBeVisible();
    await expect(card.getByTestId("cc-receipt-download-pdf-btn")).toBeVisible();
  });

  test("bulk payment shows PARTIAL summary when mixed results occur and opens individual card receipts", async ({
    page,
    context,
    baseURL,
  }) => {
    const targetOrigin = baseURL || "http://127.0.0.1:3100";
    await page.setViewportSize({ width: 1366, height: 768 });
    await setupCardPayMocks(page, context, targetOrigin, true);

    await page.goto(`${targetOrigin}/retailer/cards/pay?cards=2,3`, { waitUntil: "domcontentloaded" });
    await page.getByRole("checkbox").click();
    await page.getByRole("button", { name: /Confirm & Pay All/i }).click();

    const resultPanel = page.getByTestId("cc-payment-result-panel");
    await expect(resultPanel).toBeVisible();
    await expect(resultPanel.getByText("PARTIAL").first()).toBeVisible();
    await expect(page.getByTestId("bulk-total-cards")).toHaveText("2");
    await expect(page.getByTestId("bulk-success-count")).toHaveText("1");
    await expect(page.getByTestId("bulk-failed-count")).toHaveText("1");
    await expect(page.getByTestId("bulk-pending-count")).toHaveText("0");

    // Open individual failed card receipt
    await page.getByTestId("bulk-receipt-btn-3").click();
    const card = page.getByTestId("credit-card-receipt-card");
    await expect(card).toBeVisible();
    await expect(card.getByText("Payment Failed (No Wallet Debit)")).toBeVisible();
    await expect(card.getByTestId("cc-receipt-masked-card")).toHaveText("XXXX XXXX XXXX 0004");
  });
});
