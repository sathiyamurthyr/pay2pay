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

const SAMPLE_QR_DATA_URI =
  "data:image/svg+xml;utf8," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="#fff"/><rect x="10" y="10" width="25" height="25" fill="#111"/><rect x="65" y="10" width="25" height="25" fill="#111"/><rect x="10" y="65" width="25" height="25" fill="#111"/><rect x="45" y="45" width="20" height="20" fill="#111"/></svg>'
  );

const SAMPLE_TXN = {
  mobile_recharge_txn_ref_id: 501,
  order_id: "N4YPR20261213103000ABC123",
  wallet_debit_txn_id: "TID-9988776655",
  user_ref_id: 101,
  retailer_name: "Ramesh Kumar",
  retailer_code: "N4U-R101",
  service_mode: "PREPAID",
  operator_code: "JIO",
  operator_name: "Reliance Jio",
  circle_name: "Tamil Nadu",
  mobile_number: "9840000001",
  masked_mobile: "9840000001",
  recharge_amount: 199,
  service_fee: 0,
  gst_amount: 0.18,
  commission_amount: 1,
  commission_gst_amount: 0.18,
  total_debit_entries: 199.18,
  total_credit_entries: 1,
  net_wallet_debit: 198.18,
  total_debit_amount: 198.18,
  status: "SUCCESS",
  operator_ref: "OPREF20261213001",
  customer_message: "Your mobile recharge has been completed successfully.",
  created_at: "2026-12-13T05:00:00Z",
  completed_at: "2026-12-13T05:00:05Z",
  is_mock: false,
};

const SAMPLE_RECEIPT_PAYLOAD = {
  brand: {
    display_name: "Near4You",
    logo_url: "/branding/logo_transparent.png",
    tagline: "Fast & Secure Digital Payments",
    primary_colour: "#A20A3A",
    secondary_colour: "#F97316",
    support_phone: "+91 98400 12345",
    support_email: "support@near4you.store",
    website: "https://near4you.store",
  },
  transaction: {
    tid: "TID-9988776655",
    order_id: "N4YPR20261213103000ABC123",
    service_mode: "PREPAID",
    service_type_label: "Prepaid Recharge",
    operator_code: "JIO",
    operator_name: "Reliance Jio",
    mobile_number: "9840000001",
    circle_name: "Tamil Nadu",
    operator_ref: "OPREF20261213001",
    recharge_amount: 199,
    status: "SUCCESS",
    status_message: "Your mobile recharge has been completed successfully.",
    transaction_date: "13 Dec 2026",
    transaction_time: "10:30 AM",
    date_time: "13 Dec 2026, 10:30 AM",
    retailer_name: "Ramesh Kumar",
    retailer_id: "N4U-R101",
    is_mock: false,
  },
  verification: {
    verify_url: "https://login.near4you.store/r/opaque-verify-token-123",
    qr_data_uri: SAMPLE_QR_DATA_URI,
  },
  pdf_filename: "Near4You_Recharge_Receipt_TID-9988776655.pdf",
};

async function setupReceiptMocks(page: any, context: any, targetOrigin: string) {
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
      company_id: "c1111111-1111-1111-1111-111111111111",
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

  await page.route("**/api/v1/mobile-recharge/catalog**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        prepaid_enabled: true,
        postpaid_enabled: true,
        is_mock_mode: false,
        recharge_enabled: true,
        mode_label: "LIVE",
        mpin_config: { mpin_enabled: true, mpin_locked: false, mpin_length: 4 },
        operators: [
          {
            operator_ref_id: 1,
            service_mode: "PREPAID",
            operator_code: "JIO",
            operator_name: "Reliance Jio",
            has_verified_provider_code: true,
            supports_plan_fetch: true,
            supports_bill_fetch: false,
            min_amount: 10,
            max_amount: 5000,
            is_active: true,
          },
        ],
        circles: [{ circle_ref_id: 1, circle_id: "20", circle_name: "Tamil Nadu" }],
        rules: [
          {
            rule_ref_id: 1,
            user_type_ref_id: 2,
            service_mode: "PREPAID",
            operator_code: null,
            is_service_enabled: true,
            allow_custom_prepaid_amount: true,
            commission_type: "FIXED",
            commission_value: 1,
            fee_type: "NONE",
            fee_value: 0,
            fixed_fee: 0,
            gst_percent: 18,
            min_amount: 10,
            max_amount: 5000,
          },
        ],
      }),
    });
  });

  await page.route("**/api/v1/mobile-recharge/transactions**", async (route: any) => {
    const url = route.request().url();
    if (url.includes("/receipt-pdf")) {
      await route.fulfill({
        status: 200,
        contentType: "application/pdf",
        headers: {
          "content-disposition": 'attachment; filename="Near4You_Recharge_Receipt_TID-9988776655.pdf"',
        },
        body: Buffer.from("%PDF-1.4\n%MockReceipt\n"),
      });
      return;
    }
    if (url.includes("/receipt-data")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ success: true, ...SAMPLE_RECEIPT_PAYLOAD }),
      });
      return;
    }
    if (/\/transactions\/[^/?]+/.test(url)) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ success: true, transaction: SAMPLE_TXN }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        count: 1,
        items: [SAMPLE_TXN],
        has_more: false,
        next_cursor: null,
        limit: 5,
      }),
    });
  });

  await page.route("**/api/v1/services/**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true, services: [] }) });
  });
  await page.route("**/api/v1/wallet/**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ balance: 15000, available_balance: 15000 }) });
  });
  await page.route("**/api/v1/retailer/**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true }) });
  });
}

const VIEWPORTS = [
  { name: "Desktop Full HD (1920x1080)", width: 1920, height: 1080, expectNoScroll: true },
  { name: "Laptop (1366x768)", width: 1366, height: 768, expectNoScroll: true },
  { name: "Compact Laptop (1280x720)", width: 1280, height: 720, expectNoScroll: true },
  { name: "Small Laptop / Tablet Landscape (1024x768)", width: 1024, height: 768, expectNoScroll: true },
  { name: "Tablet Portrait (768x1024)", width: 768, height: 1024, expectNoScroll: true },
  { name: "Mobile (390x844)", width: 390, height: 844, expectNoScroll: false },
];

test.describe("Mobile Recharge Receipt Modal - Fit to Screen", () => {
  for (const vp of VIEWPORTS) {
    test(`fits centered and unclipped at ${vp.name}`, async ({ page, context, baseURL }) => {
      const targetOrigin = baseURL || "http://127.0.0.1:3100";
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await setupReceiptMocks(page, context, targetOrigin);

      await page.goto(`${targetOrigin}/retailer/recharge`, { waitUntil: "domcontentloaded" });

      // Open receipt from recent transactions list
      const receiptTrigger = page.getByRole("button", { name: /^Receipt$/i }).first();
      await expect(receiptTrigger).toBeVisible();
      await receiptTrigger.click();

      const dialog = page.getByTestId("mobile-recharge-receipt-dialog");
      const scrollBox = page.getByTestId("mobile-recharge-receipt-scroll");
      const card = page.getByTestId("mobile-recharge-receipt-card");

      await expect(dialog).toBeVisible();
      await expect(card.getByText("Recharge Successful")).toBeVisible();
      await expect(card.getByTestId("receipt-unmasked-mobile")).toHaveText("9840000001");
      await expect(card.getByText("TID-9988776655")).toBeVisible();
      await expect(card.getByAltText("Verification QR for N4YPR20261213103000ABC123")).toBeVisible();
      await expect(card.getByTestId("receipt-share-btn")).toBeVisible();
      await expect(card.getByTestId("receipt-download-pdf-btn")).toBeVisible();

      // Wait briefly for receipt payload & images to settle
      await page.waitForTimeout(250);

      const metrics = await page.evaluate(() => {
        const d = document.querySelector('[data-testid="mobile-recharge-receipt-dialog"]') as HTMLElement;
        const s = document.querySelector('[data-testid="mobile-recharge-receipt-scroll"]') as HTMLElement;
        const footer = document.querySelector('[data-testid="mobile-recharge-receipt-card"] footer') as HTMLElement;
        const qrImg = document.querySelector('[data-testid="mobile-recharge-receipt-card"] img[alt^="Verification QR"]') as HTMLElement;
        const shareBtn = document.querySelector('[data-testid="receipt-share-btn"]') as HTMLElement;
        const dlBtn = document.querySelector('[data-testid="receipt-download-pdf-btn"]') as HTMLElement;

        const dRect = d.getBoundingClientRect();
        const sRect = s.getBoundingClientRect();
        const fRect = footer.getBoundingClientRect();
        const qRect = qrImg.getBoundingClientRect();
        const shareRect = shareBtn.getBoundingClientRect();
        const dlRect = dlBtn.getBoundingClientRect();

        return {
          bodyOverflow: document.body.style.overflow,
          htmlOverflow: document.documentElement.style.overflow,
          docScrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
          innerHeight: window.innerHeight,
          dialogBoxSizing: getComputedStyle(d).boxSizing,
          dialogWidth: dRect.width,
          dialogHeight: dRect.height,
          dialogTop: dRect.top,
          dialogBottom: dRect.bottom,
          dialogLeft: dRect.left,
          dialogRight: dRect.right,
          scrollHeight: s.scrollHeight,
          clientHeight: s.clientHeight,
          scrollWidth: s.scrollWidth,
          clientWidth: s.clientWidth,
          scrollBoxHeight: sRect.height,
          footerBottom: fRect.bottom,
          qrWidth: qRect.width,
          qrHeight: qRect.height,
          shareBottom: shareRect.bottom,
          dlBottom: dlRect.bottom,
        };
      });

      // Background scroll lock
      expect(metrics.bodyOverflow).toBe("hidden");
      expect(metrics.htmlOverflow).toBe("hidden");

      // Modal box-sizing and width = min(960, 100vw - 32)
      expect(metrics.dialogBoxSizing).toBe("border-box");
      const expectedWidth = Math.min(960, vp.width - 32);
      expect(Math.abs(metrics.dialogWidth - expectedWidth)).toBeLessThanOrEqual(2);

      // Zero horizontal overflow
      expect(metrics.docScrollWidth).toBeLessThanOrEqual(vp.width + 1);
      expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.clientWidth + 1);

      // Modal within viewport height budget (100dvh - 80 on desktop, cleanly inside viewport on all sizes)
      if (vp.width >= 640) {
        expect(metrics.dialogHeight).toBeLessThanOrEqual(vp.height - 80 + 1);
      } else {
        expect(metrics.dialogHeight).toBeLessThanOrEqual(vp.height - 24 + 1);
      }
      expect(metrics.dialogTop).toBeGreaterThanOrEqual(0);
      expect(metrics.dialogLeft).toBeGreaterThanOrEqual(0);
      expect(metrics.dialogRight).toBeLessThanOrEqual(vp.width + 1);
      expect(metrics.dialogBottom).toBeLessThanOrEqual(vp.height + 1);

      // Horizontal & vertical centering tolerance
      const leftMargin = metrics.dialogLeft;
      const rightMargin = vp.width - metrics.dialogRight;
      expect(Math.abs(leftMargin - rightMargin)).toBeLessThanOrEqual(4);
      const topMargin = metrics.dialogTop;
      const bottomMargin = vp.height - metrics.dialogBottom;
      expect(Math.abs(topMargin - bottomMargin)).toBeLessThanOrEqual(4);

      // Readable QR image
      expect(metrics.qrWidth).toBeGreaterThanOrEqual(90);
      expect(metrics.qrHeight).toBeGreaterThanOrEqual(90);

      // Desktop, laptop & tablet must fit without internal scrolling or clipped footer/actions
      if (vp.expectNoScroll) {
        expect(metrics.scrollHeight).toBeLessThanOrEqual(metrics.clientHeight + 2);
        expect(metrics.footerBottom).toBeLessThanOrEqual(vp.height + 1);
        expect(metrics.shareBottom).toBeLessThanOrEqual(vp.height + 1);
        expect(metrics.dlBottom).toBeLessThanOrEqual(vp.height + 1);
      }

      // Close modal and confirm background scroll is restored
      await dialog.getByRole("button", { name: "Close receipt modal" }).click();
      await expect(dialog).toBeHidden();
      const restoredOverflow = await page.evaluate(() => ({
        body: document.body.style.overflow,
        html: document.documentElement.style.overflow,
      }));
      expect(restoredOverflow.body).toBe("");
      expect(restoredOverflow.html).toBe("");
    });
  }
});
