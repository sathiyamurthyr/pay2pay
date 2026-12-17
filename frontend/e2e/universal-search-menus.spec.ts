import { test, expect } from '@playwright/test';

test.describe('Universal Search – All Updated Menus & Redirects', () => {
  test('Retailer Universal Search displays all live menus, respects disabled services, and redirects cleanly', async ({ page, baseURL }) => {
    const resolvedBase = baseURL || 'https://login.near4you.store';
    const domainHost = new URL(resolvedBase).hostname;

    const fakeJwt =
      'eyJhbGciOiJIUzI1NiJ9.' +
      Buffer.from(
        JSON.stringify({
          sub: 'ret-1',
          role: 'RETAILER',
          user_type_ref_id: 2,
          company_ref_id: 1,
          exp: 4102444800,
        })
      ).toString('base64') +
      '.sig';

    await page.context().addCookies([
      { name: 'p2p_access_token', value: fakeJwt, domain: domainHost, path: '/' },
      { name: 'p2p_user_role', value: 'RETAILER', domain: domainHost, path: '/' },
      { name: 'p2p_user_type_ref_id', value: '2', domain: domainHost, path: '/' },
      { name: 'p2p_destination', value: 'DASHBOARD', domain: domainHost, path: '/' },
      { name: 'p2p_account_access', value: 'ALLOWED', domain: domainHost, path: '/' },
    ]);

    await page.route('**/api/v1/security/public-key**', async (route) => {
      await route.fulfill({ status: 404, json: { detail: 'No key in E2E mock' } });
    });
    await page.route('**/api/v1/company/branding**', async (route) => {
      await route.fulfill({
        json: { company_ref_id: 1, company_name: 'Near4You', display_name: 'Near4You' },
      });
    });
    await page.route('**/api/v1/services/status**', async (route) => {
      await route.fulfill({
        json: {
          services: { DMT: true, RECHARGE: true, AEPS: false, BBPS: true, POS_TOPUP: true, UPI: true, PAYIN: true },
          disabled_submenus: [],
        },
      });
    });
    await page.route('**/api/v1/retailer/**', async (route) => {
      const url = route.request().url();
      if (url.includes('/favorites/available-menus')) {
        await route.fulfill({
          json: {
            status: 'SUCCESS',
            menus: [
              { menu_ref_id: 1, menu_label: 'Dashboard', menu_href: '/retailer/dashboard', menu_category: 'MAIN', icon_name: 'Dashboard' },
              { menu_ref_id: 2, menu_label: 'DMT', menu_href: '/retailer/dmt', menu_category: 'PAYMENTS', service_code: 'DMT', icon_name: 'Send' },
              { menu_ref_id: 3, menu_label: 'BBPS & Utility', menu_href: '/retailer/bbps', menu_category: 'PAYMENTS', service_code: 'BBPS', icon_name: 'Receipt' },
              { menu_ref_id: 4, menu_label: 'Recharge', menu_href: '/retailer/recharge', menu_category: 'PAYMENTS', service_code: 'RECHARGE', icon_name: 'PhoneAndroid' },
              { menu_ref_id: 5, menu_label: 'PayIn (Add Money)', menu_href: '/retailer/payin', menu_category: 'PAYMENTS', service_code: 'PAYIN', icon_name: 'AddCard' },
              { menu_ref_id: 6, menu_label: 'Wallet', menu_href: '/retailer/wallet', menu_category: 'WALLET', icon_name: 'AccountBalanceWallet' },
              { menu_ref_id: 7, menu_label: 'Utility / BBPS Transaction Report', menu_href: '/retailer/reports/utility-transactions', menu_category: 'CUSTOMERS & REPORTS', parent_service_code: 'BBPS', icon_name: 'ReceiptLong' },
              { menu_ref_id: 8, menu_label: 'Recharge Report', menu_href: '/retailer/reports/recharge-transactions', menu_category: 'CUSTOMERS & REPORTS', parent_service_code: 'RECHARGE', icon_name: 'PhoneAndroid' },
              { menu_ref_id: 9, menu_label: 'Transactions', menu_href: '/retailer/reports/transactions', menu_category: 'CUSTOMERS & REPORTS', icon_name: 'Assessment' },
              { menu_ref_id: 10, menu_label: 'GST Report', menu_href: '/retailer/reports/gst', menu_category: 'CUSTOMERS & REPORTS', icon_name: 'Receipt' },
              { menu_ref_id: 11, menu_label: 'Profile', menu_href: '/retailer/profile', menu_category: 'ACCOUNT', icon_name: 'Person' },
              { menu_ref_id: 12, menu_label: 'Settings', menu_href: '/retailer/security', menu_category: 'ACCOUNT', icon_name: 'Shield' },
            ],
            favorites: [],
          },
        });
        return;
      }
      await route.fulfill({ json: { mainBalance: 25000, status: 'ACTIVE', approve_status: true, active_status: true } });
    });
    await page.route('**/api/v1/bbps/utility/transactions**', async (route) => {
      await route.fulfill({
        json: {
          code: 200,
          success: true,
          count: 0,
          summary: {},
          footer_totals: {},
          pagination: { page: 1, limit: 10, total_records: 0, total_pages: 1 },
          filter_options: { categories: [], billers: [], statuses: [] },
          items: [],
        },
      });
    });

    await page.goto(`${resolvedBase}/retailer/profile`, { waitUntil: 'domcontentloaded' });

    // Open Universal Search via header trigger
    await page.getByText('Universal Search...', { exact: true }).click();
    const dialog = page.getByTestId('universal-search-dialog');
    await expect(dialog).toBeVisible();

    // Verify stale routes are NOT shown and disabled AEPS is excluded
    await expect(dialog.locator('[data-path="/retailer-dashboard"]')).toHaveCount(0);
    await expect(dialog.locator('[data-path="/retailer/transactions"]')).toHaveCount(0);
    await expect(dialog.locator('[data-path="/retailer/aeps"]')).toHaveCount(0);

    // Verify updated menus exist
    await expect(dialog.locator('[data-path="/retailer/dashboard"]')).toBeVisible();
    await expect(dialog.locator('[data-path="/retailer/recharge"]')).toBeVisible();
    await expect(dialog.locator('[data-path="/retailer/reports/utility-transactions"]')).toBeVisible();
    await expect(dialog.locator('[data-path="/retailer/reports/recharge-transactions"]')).toBeVisible();
    await expect(dialog.locator('[data-path="/retailer/reports/transactions"]')).toBeVisible();
    await expect(dialog.locator('[data-path="/retailer/reports/transaction-ledger"]')).toBeVisible();

    // Search for Utility Report and redirect via Enter
    const searchInput = page.getByTestId('universal-search-input');
    await searchInput.fill('utility report');
    await expect(dialog.locator('[data-testid="universal-search-item"]')).toHaveCount(1);
    await expect(dialog.getByText('Utility / BBPS Transaction Report')).toBeVisible();
    await searchInput.press('Enter');

    await page.waitForURL('**/retailer/reports/utility-transactions');
    await expect(page.getByRole('heading', { name: 'Utility / BBPS Transaction Report' })).toBeVisible();
  });

  test('Admin Universal Search in Navbar opens with Admin menus and redirects to Utility Report', async ({ page, baseURL }) => {
    const resolvedBase = baseURL || 'https://login.near4you.store';
    const domainHost = new URL(resolvedBase).hostname;

    const fakeAdminJwt =
      'eyJhbGciOiJIUzI1NiJ9.' +
      Buffer.from(
        JSON.stringify({
          sub: 'admin-1',
          role: 'ADMIN',
          roles: ['ADMIN'],
          user_type_ref_id: 1,
          company_ref_id: 1,
          exp: 4102444800,
        })
      ).toString('base64') +
      '.sig';

    await page.context().addCookies([
      { name: 'p2p_access_token', value: fakeAdminJwt, domain: domainHost, path: '/' },
      { name: 'p2p_user_role', value: 'ADMIN', domain: domainHost, path: '/' },
      { name: 'p2p_user_type_ref_id', value: '1', domain: domainHost, path: '/' },
    ]);

    await page.route('**/api/v1/security/public-key**', async (route) => {
      await route.fulfill({ status: 404, json: { detail: 'No key in E2E mock' } });
    });
    await page.route('**/api/v1/company/branding**', async (route) => {
      await route.fulfill({
        json: { company_ref_id: 1, company_name: 'Near4You', display_name: 'Near4You' },
      });
    });
    await page.route('**/api/v1/admin/favorites/permitted-menus**', async (route) => {
      await route.fulfill({
        json: {
          status: 'SUCCESS',
          menus: [
            { menu_ref_id: 101, menu_code: 'ADMIN_DASHBOARD', menu_label: 'Dashboard', menu_href: '/dashboard', menu_category: 'Overview', icon_name: 'LayoutDashboard' },
            { menu_ref_id: 102, menu_code: 'ADMIN_RPT_BBPS', menu_label: 'Utility / BBPS Transaction Report', menu_href: '/admin/reports/utility-transactions', menu_category: 'Reports, Monitoring & Error Audit', icon_name: 'Receipt', badge_text: 'Live' },
            { menu_ref_id: 103, menu_code: 'ADMIN_RPT_RECHARGE', menu_label: 'Recharge Report', menu_href: '/admin/reports/recharge-transactions', menu_category: 'Reports, Monitoring & Error Audit', icon_name: 'Smartphone', badge_text: 'Live' },
          ],
          favorites: [],
        },
      });
    });
    await page.route('**/api/v1/admin/**', async (route) => {
      await route.fulfill({ json: { status: 'SUCCESS', items: [] } });
    });
    await page.route('**/api/v1/bbps/utility/admin/transactions**', async (route) => {
      await route.fulfill({
        json: {
          code: 200,
          success: true,
          count: 0,
          summary: {},
          footer_totals: {},
          pagination: { page: 1, limit: 10, total_records: 0, total_pages: 1 },
          filter_options: { companies: [], domains: [], retailers: [], categories: [], billers: [], statuses: [] },
          items: [],
        },
      });
    });

    await page.goto(`${resolvedBase}/admin/reports/transactions`, { waitUntil: 'domcontentloaded' });

    await page.getByText('Search all menus, reports, settings…', { exact: false }).click();
    const dialog = page.getByTestId('universal-search-dialog');
    await expect(dialog).toBeVisible();

    const searchInput = page.getByTestId('universal-search-input');
    await searchInput.fill('utility');
    await expect(dialog.locator('[data-path="/admin/reports/utility-transactions"]')).toBeVisible();
    await dialog.locator('[data-path="/admin/reports/utility-transactions"]').click();

    await page.waitForURL('**/admin/reports/utility-transactions');
  });
});
