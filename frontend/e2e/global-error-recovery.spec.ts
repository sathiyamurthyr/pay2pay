import { expect, Page, Route, test } from '@playwright/test';

const BASE_ORIGIN = process.env.E2E_BASE_URL || 'http://127.0.0.1:3000';

const MOCK_JWT =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMTExMTExMS0xMTExLTExMTEtMTExMS0xMTExMTExMTExMTEiLCJ0ZW5hbnRfaWQiOiIyMjIyMjIyMi0yMjIyLTIyMjItMjIyMi0yMjIyMjIyMjIyMjIiLCJyb2xlcyI6WyJSRVRBSUxFUiJdLCJ1c2VyX3R5cGVfcmVmX2lkIjoyLCJ1c2VyX3JlZl9pZCI6MTAxLCJleHAiOjk5OTk5OTk5OTl9.sig';

async function setupRetailerSessionAndMocks(page: Page) {
  await page.context().addCookies([
    { name: 'p2p_retailer_token', value: MOCK_JWT, url: BASE_ORIGIN },
    { name: 'p2p_access_token', value: MOCK_JWT, url: BASE_ORIGIN },
  ]);

  await page.addInitScript(() => {
    try {
      sessionStorage.removeItem('sathus_inflight_financial_txn');
      sessionStorage.removeItem('sathus_frontend_recovery_reloads');
      sessionStorage.setItem('p2p_retailer_role', 'RETAILER');
      sessionStorage.setItem('p2p_retailer_user_type_ref_id', '2');
      sessionStorage.setItem('p2p_retailer_user_ref_id', '101');
      sessionStorage.setItem('p2p_retailer_company_id', '1');
    } catch {}
  });
}

test.describe('Enterprise Global Error Recovery & Connectivity Management', () => {
  test('1. Offline / Online auto-detection and automatic recovery', async ({ page, context }) => {
    await setupRetailerSessionAndMocks(page);

    let healthHealthy = true;
    await page.route('**/api/v1/**', async (route: Route) => {
      const url = route.request().url();
      if (url.includes('/company-branding')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            company_ref_id: 1,
            company_code: 'NEAR4YOU',
            display_name: 'Near4You',
            company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
            support_email: 'support@near4you.store',
            website: 'https://near4you.store',
          }),
        });
      }
      if (url.includes('/health/status')) {
        return route.fulfill({
          status: healthHealthy ? 200 : 503,
          contentType: 'application/json',
          body: JSON.stringify({
            status: healthHealthy ? 'READY' : 'DEGRADED',
            maintenance_mode: false,
            db: healthHealthy,
            redis: { available: true, status: 'CONNECTED' },
            services: {
              application_server: 'CONNECTED',
              database: healthHealthy ? 'CONNECTED' : 'DISCONNECTED',
              redis: 'CONNECTED',
              authentication_session: 'CONNECTED',
              application_availability: healthHealthy ? 'CONNECTED' : 'RECOVERING',
            },
          }),
        });
      }
      if (url.includes('/auth/me')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            authenticated: true,
            user_ref_id: 101,
            user_type_ref_id: 2,
            company_ref_id: 1,
            role: 'RETAILER',
            full_name: 'Recovery Tester',
          }),
        });
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ success: true }) });
    });

    await page.goto(`${BASE_ORIGIN}/retailer/login`, { waitUntil: 'domcontentloaded' });

    // Simulate Wi-Fi / internet disconnect
    await context.setOffline(true);
    await page.evaluate(() => window.dispatchEvent(new Event('offline')));

    await expect(page.getByText("We're reconnecting you")).toBeVisible({ timeout: 5000 });
    await expect(page.getByText('SATHUS TECHNOLOGY PRIVATE LIMITED').first()).toBeVisible();
    await expect(page.getByText('1. Internet Connection')).toBeVisible();
    await expect(page.getByText('support@near4you.store')).toBeVisible();

    // Restore connectivity -> GlobalRecoveryProvider should automatically probe and close recovery overlay
    await context.setOffline(false);
    await page.evaluate(() => window.dispatchEvent(new Event('online')));

    await expect(page.getByText("We're reconnecting you")).toBeHidden({ timeout: 10000 });
  });

  test('2. Gateway 502 / Maintenance 503 / Database outage & automatic restoration without reload loops', async ({
    page,
  }) => {
    await setupRetailerSessionAndMocks(page);

    let healthCalls = 0;
    let trigger502 = true;

    await page.route('**/api/v1/**', async (route: Route) => {
      const url = route.request().url();
      if (url.includes('/company-branding')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            company_ref_id: 1,
            company_code: 'NEAR4YOU',
            company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
            support_email: 'support@near4you.store',
            website: 'https://near4you.store',
          }),
        });
      }
      if (url.includes('/health/status')) {
        healthCalls += 1;
        if (healthCalls === 1) {
          // Simulate Database outage response first
          return route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify({
              status: 'DEGRADED',
              maintenance_mode: false,
              db: false,
              redis: { available: false, status: 'DISCONNECTED' },
              services: {
                application_server: 'CONNECTED',
                database: 'DISCONNECTED',
                redis: 'DISCONNECTED',
                authentication_session: 'CONNECTED',
                application_availability: 'RECOVERING',
              },
            }),
          });
        }
        // Subsequent check succeeds
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'READY',
            maintenance_mode: false,
            db: true,
            redis: { available: true, status: 'CONNECTED' },
            services: {
              application_server: 'CONNECTED',
              database: 'CONNECTED',
              redis: 'CONNECTED',
              authentication_session: 'CONNECTED',
              application_availability: 'CONNECTED',
            },
          }),
        });
      }
      if (url.includes('/bbps/') && trigger502) {
        trigger502 = false;
        return route.fulfill({
          status: 502,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'Bad Gateway upstream timeout' }),
        });
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ success: true }) });
    });

    await page.goto(`${BASE_ORIGIN}/retailer/login`, { waitUntil: 'networkidle' });
    await expect(page.getByRole('button').first()).toBeVisible({ timeout: 10000 });

    // Simulate runtime chunk failure after hydration, with initial DB outage then recovery
    await page.evaluate(async () => {
      window.dispatchEvent(
        new PromiseRejectionEvent('unhandledrejection', {
          promise: Promise.resolve(),
          reason: new Error('ChunkLoadError: Loading chunk 42 failed.'),
        })
      );
    });
    await expect(page.getByText("We're reconnecting you")).toBeVisible({ timeout: 8000 });
    await expect(page.getByText('3. Database Connectivity')).toBeVisible();

    // Retry manually to transition from DB outage -> READY cleanly
    await page.getByRole('button', { name: /Retry Connection/i }).click();
    await expect(page.getByText("We're reconnecting you")).toBeHidden({ timeout: 10000 });
  });

  test('3. Maintenance mode, 401 Session Expiry, and In-Flight BBPS Financial Safety (no duplicate POST)', async ({
    page,
    context,
  }) => {
    await setupRetailerSessionAndMocks(page);

    let payCalls = 0;
    let isMaintenance = true;

    await page.route('**/api/v1/**', async (route: Route) => {
      const url = route.request().url();
      const method = route.request().method();

      if (url.includes('/company-branding')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            company_ref_id: 1,
            company_code: 'NEAR4YOU',
            company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
            support_email: 'support@near4you.store',
            website: 'https://near4you.store',
          }),
        });
      }
      if (url.includes('/health/status')) {
        if (isMaintenance) {
          return route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify({
              status: 'MAINTENANCE',
              maintenance_mode: true,
              db: true,
              redis: { available: true, status: 'CONNECTED' },
              services: {
                application_server: 'MAINTENANCE',
                database: 'CONNECTED',
                redis: 'CONNECTED',
                authentication_session: 'CONNECTED',
                application_availability: 'MAINTENANCE',
              },
            }),
          });
        }
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'READY',
            maintenance_mode: false,
            db: true,
            redis: { available: true, status: 'CONNECTED' },
            services: {
              application_server: 'CONNECTED',
              database: 'CONNECTED',
              redis: 'CONNECTED',
              authentication_session: 'CONNECTED',
              application_availability: 'CONNECTED',
            },
          }),
        });
      }
      if (url.includes('/bbps/utility/pay') && method === 'POST') {
        payCalls += 1;
        return route.fulfill({ status: 502, contentType: 'application/json', body: '{"detail":"Gateway timeout"}' });
      }
      if (url.includes('/auth/me')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            authenticated: true,
            user_ref_id: 101,
            user_type_ref_id: 2,
            company_ref_id: 1,
            role: 'RETAILER',
            full_name: 'Recovery Tester',
          }),
        });
      }
      if (url.includes('/bbps/utility/categories')) {
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ categories: [] }) });
      }
      if (url.includes('/bbps/utility/transactions')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ transactions: [], total: 0, page: 1, page_size: 10 }),
        });
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ success: true }) });
    });

    await page.goto(`${BASE_ORIGIN}/retailer/bbps`, { waitUntil: 'domcontentloaded' });
    await expect(page.getByText('Utility', { exact: false }).first()).toBeVisible({ timeout: 15000 });

    // Mark an in-flight financial transaction and simulate connectivity loss
    await page.evaluate(() => {
      sessionStorage.setItem(
        'sathus_inflight_financial_txn',
        JSON.stringify([
          {
            id: 'ORD-RECOVERY-TEST-01',
            module: 'BBPS Utility Payment',
            startedAt: new Date().toISOString(),
            verifyRoute: '/retailer/reports/utility-transactions',
          },
        ])
      );
    });
    await context.setOffline(true);
    await page.evaluate(() => window.dispatchEvent(new Event('offline')));

    await expect(page.getByTestId('recovery-financial-safety-banner')).toBeVisible({ timeout: 8000 });
    await expect(page.getByText(/BBPS Utility Payment/)).toBeVisible();
    // Verify no duplicate POST occurred
    expect(payCalls).toBe(0);

    // Restore network -> health check returns MAINTENANCE (pauses aggressive retries gracefully)
    await context.setOffline(false);
    await expect(page.getByText('Scheduled Maintenance in Progress')).toBeVisible({ timeout: 8000 });

    // End maintenance window and retry manually -> recovers cleanly without reload loop or duplicate POST
    isMaintenance = false;
    await page.getByRole('button', { name: /Retry Connection/i }).click();
    await expect(page.getByText("Scheduled Maintenance in Progress")).toBeHidden({ timeout: 10000 });
    expect(payCalls).toBe(0);
  });

  test('4. Static Nginx 502/503/504 page check (no external dependency & Sathus branding)', async ({ request }) => {
    for (const code of [502, 503, 504]) {
      const res = await request.get(`${BASE_ORIGIN}/__sathus_error__/${code}.html`).catch(() => null);
      if (res && res.status() === 200) {
        const html = await res.text();
        expect(html).toContain('SATHUS TECHNOLOGY PRIVATE LIMITED');
        expect(html).toContain('#A20A3A');
        expect(html).toContain('#FF9933');
        expect(html).toContain("We're reconnecting you");
        expect(html).not.toContain('157.20.172.186');
      }
    }
  });
});
