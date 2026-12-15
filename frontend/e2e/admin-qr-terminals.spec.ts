import { test, expect, Page, Route } from '@playwright/test';

const ADMIN_JWT =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhZG0xMTExMS0xMTExLTExMTEtMTExMS0xMTExMTExMTExMTEiLCJ0ZW5hbnRfaWQiOiI5MzUzOGM5OC0wYjE5LTQ5M2MtYTI0Ny00Y2RiMDJhNDZjNjgiLCJyb2xlcyI6WyJQTEFURk9STV9BRE1JTiIsIkFETUlOIl0sImNvbXBhbnlfcmVmX2lkIjoxLCJ1c2VyX3R5cGVfcmVmX2lkIjoxLCJleHAiOjk5OTk5OTk5OTl9.sig';

const RETAILER_JWT =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJyZXQxMTExMS0xMTExLTExMTEtMTExMS0xMTExMTExMTExMTEiLCJ0ZW5hbnRfaWQiOiI5MzUzOGM5OC0wYjE5LTQ5M2MtYTI0Ny00Y2RiMDJhNDZjNjgiLCJyb2xlcyI6WyJSRVRBSUxFUiJdLCJjb21wYW55X3JlZl9pZCI6MSwidXNlcl90eXBlX3JlZl9pZCI6MiwiZXhwIjo5OTk5OTk5OTk5fQ.sig';

const VALID_PNG_B64 =
  'iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAFElEQVR42mNk+M9Qz0AEYBxVSF+FAAhKDveksOjmAAAAAElFTkSuQmCC';

async function seedSession(page: Page, baseUrl: string, role: 'ADMIN' | 'RETAILER') {
  const token = role === 'ADMIN' ? ADMIN_JWT : RETAILER_JWT;
  const userTypeRef = role === 'ADMIN' ? '1' : '2';
  const urlObj = new URL(baseUrl);

  await page.context().addCookies([
    { name: 'p2p_access_token', value: token, domain: urlObj.hostname, path: '/' },
    { name: 'pay2pay_access_token', value: token, domain: urlObj.hostname, path: '/' },
    { name: 'p2p_admin_token', value: token, domain: urlObj.hostname, path: '/' },
    { name: 'p2p_retailer_token', value: token, domain: urlObj.hostname, path: '/' },
    { name: 'p2p_user_type_ref_id', value: userTypeRef, domain: urlObj.hostname, path: '/' },
    { name: 'p2p_account_access', value: 'ALLOWED', domain: urlObj.hostname, path: '/' },
    { name: 'p2p_destination', value: 'DASHBOARD', domain: urlObj.hostname, path: '/' },
    { name: 'p2p_remember_session', value: 'true', domain: urlObj.hostname, path: '/' },
  ]);

  await page.addInitScript(
    ({ tok, utype, r }) => {
      localStorage.setItem('p2p_access_token', tok);
      localStorage.setItem('pay2pay_access_token', tok);
      localStorage.setItem(r === 'ADMIN' ? 'p2p_admin_token' : 'p2p_retailer_token', tok);
      localStorage.setItem('p2p_user_type_ref_id', utype);
      localStorage.setItem('p2p_remember_session', 'true');
      localStorage.setItem(
        'user_info',
        JSON.stringify({
          public_id: r === 'ADMIN' ? 'adm11111-1111-1111-1111-111111111111' : 'ret11111-1111-1111-1111-111111111111',
          email: r === 'ADMIN' ? 'admin@near4you.store' : 'ret1@near4you.store',
          full_name: r === 'ADMIN' ? 'Near4You Admin' : 'Near4You Retailer',
          tenant_id: '93538c98-0b19-493c-a247-4cdb02a46c68',
          company_ref_id: 1,
          company_id: 'c1111111-1111-1111-1111-111111111111',
          company_code: 'NEAR4YOU',
          company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
          roles: r === 'ADMIN' ? ['PLATFORM_ADMIN', 'ADMIN'] : ['RETAILER'],
          user_type: r,
        })
      );
    },
    { tok: token, utype: userTypeRef, r: role }
  );
}

async function setupCommonMocks(
  page: Page,
  role: 'ADMIN' | 'RETAILER',
  handlers: {
    onBalance: (route: Route) => Promise<void>;
    onQrs: (route: Route) => Promise<void>;
    onSyncQrs?: (route: Route) => Promise<void>;
  }
) {
  await page.route('**/api/v1/**', async (route: Route) => {
    const url = route.request().url();
    const method = route.request().method();

    if (url.includes('/company-branding')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          company_ref_id: 1,
          company_id: 'c1111111-1111-1111-1111-111111111111',
          company_code: 'NEAR4YOU',
          display_name: 'Near4You',
          company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
          primary_colour: '#A20A3A',
          secondary_colour: '#EDC11E',
        }),
      });
    }

    if (url.includes('/auth/me')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          public_id: role === 'ADMIN' ? 'adm11111-1111-1111-1111-111111111111' : 'ret11111-1111-1111-1111-111111111111',
          email: role === 'ADMIN' ? 'admin@near4you.store' : 'ret1@near4you.store',
          full_name: role === 'ADMIN' ? 'Near4You Admin' : 'Near4You Retailer',
          tenant_id: '93538c98-0b19-493c-a247-4cdb02a46c68',
          company_ref_id: 1,
          company_id: 'c1111111-1111-1111-1111-111111111111',
          roles: role === 'ADMIN' ? ['PLATFORM_ADMIN', 'ADMIN'] : ['RETAILER'],
          user_type: role,
          approval_status: 'APPROVED',
          status: 'ACTIVE',
          is_approved: true,
        }),
      });
    }

    if (url.includes('/auth/security/status') || url.includes('/auth/security/settings')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'SUCCESS',
          is_locked: false,
          pin_enabled: false,
          auto_lock_enabled: false,
        }),
      });
    }

    if (url.includes('/unisus/balance')) {
      return handlers.onBalance(route);
    }
    if (url.includes('/unisus/qrs')) {
      return handlers.onQrs(route);
    }
    if (url.includes('/unisus/sync-qrs') && handlers.onSyncQrs) {
      return handlers.onSyncQrs(route);
    }
    if (url.includes('/unisus/admin/qr-sync-status')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          code: 200,
          success: true,
          sync_status: {
            sync_date: '2026-12-15',
            used_today: 0,
            daily_limit: 3,
            remaining_today: 3,
          },
        }),
      });
    }
    if (url.includes('/unisus/admin/mdr-config')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          code: 200,
          success: true,
          config: { mdr_percent: 0, fixed_charge: 0, gst_percent: 18, is_enabled: false },
        }),
      });
    }

    if (method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ status: 'SUCCESS', items: [], menus: [], favorites: [], data: {} }),
      });
    }

    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ status: 'SUCCESS' }),
    });
  });
}

test.describe('Admin & Retailer QR Partner Terminals Diagnostics', () => {
  test('Admin terminals page renders QR DOWN cleanly without broken img even when balance API fails', async ({ page, baseURL }) => {
    const resolvedBase = baseURL || 'http://127.0.0.1:4001';
    await seedSession(page, resolvedBase, 'ADMIN');

    let synced = false;
    await setupCommonMocks(page, 'ADMIN', {
      onBalance: async (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 200,
            success: true,
            balance: 1200,
            currency: 'INR',
            is_cached: true,
            partner_available: false,
            partner_error: 'Balance check failed (403): User Not Whitelisted.',
          }),
        }),
      onQrs: async (route) => {
        if (!synced) {
          return route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify({
              code: 200,
              success: true,
              partner_qr_down: true,
              data: {
                partner_qr_down: true,
                qrs: [
                  {
                    qr_id: '6abd00ba95dc2b4e7e01b04c',
                    title: 'QR DOWN',
                    qr_image_base64: '',
                    qr_data_url: '',
                    is_default_qr: false,
                    is_available: false,
                    status: 'DOWN',
                    status_reason: "Partner reported 'QR DOWN' with no active QR image.",
                  },
                ],
              },
            }),
          });
        }
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 200,
            success: true,
            partner_qr_down: false,
            data: {
              partner_qr_down: false,
              qrs: [
                {
                  qr_id: '6abd00ba95dc2b4e7e01b04c',
                  title: 'Near4You Primary QR',
                  qr_image_base64: VALID_PNG_B64,
                  qr_data_url: `data:image/png;base64,${VALID_PNG_B64}`,
                  is_default_qr: true,
                  is_available: true,
                  status: 'ACTIVE',
                },
              ],
            },
          }),
        });
      },
      onSyncQrs: async (route) => {
        synced = true;
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 200,
            success: true,
            count: 1,
            active_count: 1,
            down_count: 0,
            partner_qr_down: false,
            sync_status: { used_today: 1, daily_limit: 3, remaining_today: 2 },
            msg: 'QR codes synchronized and updated successfully.',
          }),
        });
      },
    });

    await page.goto('/admin/qr-payin/terminals?company=near4you', { waitUntil: 'domcontentloaded' });

    await expect(page.getByText('QR ID: 6abd00ba95dc2b4e7e01b04c')).toBeVisible();
    await expect(page.getByText('QR Terminal Unavailable')).toBeVisible();
    await expect(page.getByText(/User Not Whitelisted/i)).toBeVisible();
    // Ensure NO broken <img> tag exists for the QR DOWN card
    expect(await page.locator('img[alt="QR DOWN"]').count()).toBe(0);

    // Clicking Sync recovers live QR image cleanly
    await page.getByRole('button', { name: /Generate \/ Sync QR from UnisusPay/i }).click();
    await expect(page.getByText('Near4You Primary QR')).toBeVisible();
    const img = page.locator('img[alt="Near4You Primary QR"]');
    await expect(img).toBeVisible();
    expect(await img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth > 0)).toBe(true);
  });

  test('Retailer QR Payin displays friendly partner down notice instead of broken image', async ({ page, baseURL }) => {
    const resolvedBase = baseURL || 'http://127.0.0.1:4001';
    await seedSession(page, resolvedBase, 'RETAILER');

    await setupCommonMocks(page, 'RETAILER', {
      onBalance: async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
      onQrs: async (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 200,
            success: true,
            partner_qr_down: true,
            data: { qrs: [], partner_qr_down: true },
          }),
        }),
    });

    await page.goto('/retailer/qr-payin?company=near4you', { waitUntil: 'domcontentloaded' });
    await expect(page.getByText('Partner QR Gateway Temporarily Down')).toBeVisible();
  });
});
