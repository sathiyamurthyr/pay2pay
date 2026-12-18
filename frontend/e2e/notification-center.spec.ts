import { expect, Page, Route, test } from '@playwright/test';

const BASE_ORIGIN = process.env.E2E_BASE_URL || 'http://127.0.0.1:3000';

const MOCK_JWT =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMTExMTExMS0xMTExLTExMTEtMTExMS0xMTExMTExMTExMTEiLCJ0ZW5hbnRfaWQiOiIyMjIyMjIyMi0yMjIyLTIyMjItMjIyMi0yMjIyMjIyMjIyMjIiLCJyb2xlcyI6WyJSRVRBSUxFUiJdLCJ1c2VyX3R5cGVfcmVmX2lkIjoyLCJ1c2VyX3JlZl9pZCI6MTAxLCJleHAiOjk5OTk5OTk5OTl9.sig';

interface MockNotif {
  id: string;
  type: string;
  service_type: string;
  category: 'FINANCIAL' | 'SECURITY' | 'SYSTEM';
  title: string;
  message: string;
  amount: number | null;
  reference: string | null;
  status: string;
  status_badge: string;
  is_read: boolean;
  created_at: string;
  metadata?: Record<string, string>;
  target_url: string;
}

function buildSeedNotifications(): MockNotif[] {
  const now = Date.now();
  return [
    {
      id: '10000000-0000-0000-0000-000000000001',
      type: 'UTILITY',
      service_type: 'UTILITY',
      category: 'FINANCIAL',
      title: 'Utility Bill Payment Successful',
      message: 'TNEB - Tamil Nadu Electricity Board',
      amount: 2838,
      reference: 'N4YUTL2026121713084976FC2D',
      status: 'SUCCESS',
      status_badge: 'Success',
      is_read: false,
      created_at: new Date(now - 30 * 1000).toISOString(),
      target_url: '/retailer/reports/utility-transactions',
    },
    {
      id: '10000000-0000-0000-0000-000000000002',
      type: 'RECHARGE',
      service_type: 'RECHARGE',
      category: 'FINANCIAL',
      title: 'Recharge Completed',
      message: 'Airtel Prepaid Recharge',
      amount: 239,
      reference: 'RC2026121712456698',
      status: 'SUCCESS',
      status_badge: 'Success',
      is_read: false,
      created_at: new Date(now - 10 * 60 * 1000).toISOString(),
      target_url: '/retailer/reports/recharge',
    },
    {
      id: '10000000-0000-0000-0000-000000000003',
      type: 'SECURITY',
      service_type: 'SECURITY',
      category: 'SECURITY',
      title: 'New Login Detected',
      message: 'Your account was logged in from Chennai, Tamil Nadu, India',
      amount: null,
      reference: 'LOGIN-20261218',
      status: 'SECURITY',
      status_badge: 'Security',
      is_read: false,
      created_at: new Date(now - 25 * 60 * 1000).toISOString(),
      metadata: { device: 'Windows', browser: 'Chrome' },
      target_url: '/retailer/notifications',
    },
    {
      id: '10000000-0000-0000-0000-000000000004',
      type: 'WALLET',
      service_type: 'WALLET',
      category: 'FINANCIAL',
      title: 'Wallet Credit Successful',
      message: 'Credit from Settlement',
      amount: 10000,
      reference: 'SET202612170921345',
      status: 'CREDIT',
      status_badge: 'Credit',
      is_read: true,
      created_at: new Date(now - 180 * 60 * 1000).toISOString(),
      target_url: '/retailer/reports/ledger',
    },
    {
      id: '10000000-0000-0000-0000-000000000005',
      type: 'SYSTEM',
      service_type: 'SYSTEM',
      category: 'SYSTEM',
      title: 'System Maintenance Notice',
      message: 'Scheduled maintenance on 20 Dec 2026, 01:00 AM - 03:00 AM IST',
      amount: null,
      reference: null,
      status: 'SYSTEM',
      status_badge: 'System',
      is_read: true,
      created_at: new Date(now - 24 * 60 * 60 * 1000).toISOString(),
      target_url: '/retailer/notifications',
    },
  ];
}

function computeCounts(list: MockNotif[]) {
  return {
    all: list.length,
    unread: list.filter((n) => !n.is_read).length,
    read: list.filter((n) => n.is_read).length,
    financial: list.filter((n) => n.category === 'FINANCIAL').length,
    security: list.filter((n) => n.category === 'SECURITY').length,
    system: list.filter((n) => n.category === 'SYSTEM').length,
  };
}

async function setupRetailerMocks(page: Page, store: MockNotif[]) {
  await page.context().addCookies([
    { name: 'p2p_retailer_token', value: MOCK_JWT, url: BASE_ORIGIN },
    { name: 'p2p_access_token', value: MOCK_JWT, url: BASE_ORIGIN },
  ]);

  await page.addInitScript(() => {
    try {
      sessionStorage.setItem('p2p_retailer_role', 'RETAILER');
      sessionStorage.setItem('p2p_retailer_user_type_ref_id', '2');
      sessionStorage.setItem('p2p_retailer_user_ref_id', '101');
      sessionStorage.setItem('p2p_retailer_company_id', '1');
    } catch {}
  });

  await page.route('**/api/v1/**', async (route: Route) => {
    const reqUrl = new URL(route.request().url());
    const pathname = reqUrl.pathname;
    const method = route.request().method();

    if (pathname.includes('/notifications/stream')) {
      return route.fulfill({
        status: 200,
        headers: { 'content-type': 'text/event-stream' },
        body: 'data: {"type":"connected"}\n\n',
      });
    }

    if (pathname.endsWith('/notifications/recent') && method === 'GET') {
      const cat = (reqUrl.searchParams.get('category') || 'ALL').toUpperCase();
      const q = (reqUrl.searchParams.get('search') || '').toLowerCase();
      const limit = Number(reqUrl.searchParams.get('limit') || 15);
      const pageNum = Number(reqUrl.searchParams.get('page') || 1);

      let filtered = [...store];
      if (cat === 'UNREAD') filtered = filtered.filter((n) => !n.is_read);
      else if (cat === 'READ') filtered = filtered.filter((n) => n.is_read);
      else if (cat === 'FINANCIAL' || cat === 'SECURITY' || cat === 'SYSTEM') {
        filtered = filtered.filter((n) => n.category === cat);
      }
      if (q) {
        filtered = filtered.filter(
          (n) =>
            n.title.toLowerCase().includes(q) ||
            n.message.toLowerCase().includes(q) ||
            (n.reference || '').toLowerCase().includes(q)
        );
      }
      const counts = computeCounts(store);
      const slice = filtered.slice((pageNum - 1) * limit, pageNum * limit);
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'SUCCESS',
          data: slice,
          total: filtered.length,
          page: pageNum,
          limit,
          total_pages: Math.max(1, Math.ceil(filtered.length / limit)),
          unread_count: counts.unread,
          counts,
        }),
      });
    }

    if (pathname.endsWith('/notifications/mark-all-read')) {
      store.forEach((n) => {
        n.is_read = true;
      });
      const counts = computeCounts(store);
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ status: 'SUCCESS', unread_count: 0, counts }),
      });
    }

    const readMatch = pathname.match(/\/notifications\/([^/]+)\/read$/);
    if (readMatch) {
      const target = store.find((n) => n.id === readMatch[1]);
      if (target) target.is_read = true;
      const counts = computeCounts(store);
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ status: 'SUCCESS', id: readMatch[1], unread_count: counts.unread, counts }),
      });
    }

    if (pathname.includes('/company-branding') || pathname.includes('/companies/branding')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          company_ref_id: 1,
          company_code: 'NEAR4YOU',
          display_name: 'Near4You',
          company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
          primary_colour: '#A20A3A',
          secondary_colour: '#FF9933',
        }),
      });
    }

    if (pathname.includes('/auth/me')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          authenticated: true,
          user_ref_id: 101,
          user_type_ref_id: 2,
          company_ref_id: 1,
          role: 'RETAILER',
          full_name: 'Sathus Retailer',
        }),
      });
    }

    if (pathname.includes('/health/status')) {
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

    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ success: true, data: [] }) });
  });
}

test.describe('Retailer Portal – Notification Center UI & Workflow', () => {
  test('1. Dropdown design, exact persisted unread count, single mark-read, details modal, and mark-all-read', async ({
    page,
  }) => {
    const store = buildSeedNotifications();
    await setupRetailerMocks(page, store);

    await page.goto(`${BASE_ORIGIN}/retailer/notifications`, { waitUntil: 'domcontentloaded' });

    const bell = page.getByTestId('notification-bell-button');
    await expect(bell).toBeVisible({ timeout: 15000 });
    await expect(bell.getByText('3')).toBeVisible({ timeout: 8000 });

    // Open dropdown
    await bell.click();
    const dropdown = page.getByTestId('notification-center-dropdown');
    await expect(dropdown).toBeVisible({ timeout: 5000 });
    await expect(dropdown.getByText('Notification Center')).toBeVisible();
    await expect(dropdown.getByTestId('notification-unread-pill')).toHaveText('3 Unread');
    await expect(dropdown.getByRole('button', { name: 'All (5)' })).toBeVisible();
    await expect(dropdown.getByRole('button', { name: 'Unread (3)' })).toBeVisible();
    await expect(dropdown.getByRole('button', { name: 'Financial (3)' })).toBeVisible();
    await expect(dropdown.getByRole('button', { name: 'Security (1)' })).toBeVisible();
    await expect(dropdown.getByRole('button', { name: 'System (1)' })).toBeVisible();

    // Filter to Security tab
    await dropdown.getByRole('button', { name: 'Security (1)' }).click();
    await expect(dropdown.getByText('New Login Detected')).toBeVisible();
    await expect(dropdown.getByText('Utility Bill Payment Successful')).toBeHidden();

    // Switch back to All and click an unread financial item -> marks read + opens details modal
    await dropdown.getByRole('button', { name: 'All (5)' }).click();
    await dropdown.getByText('Utility Bill Payment Successful').click();

    await expect(page.getByText('N4YUTL2026121713084976FC2D').first()).toBeVisible({ timeout: 5000 });
    await expect(page.getByRole('button', { name: 'View Transaction' })).toBeVisible();
    await page.getByRole('button', { name: 'Close', exact: true }).click();

    // Unread count should now be 2 everywhere
    await expect(bell.getByText('2')).toBeVisible({ timeout: 5000 });

    // Reopen dropdown & click Mark All as Read
    await bell.click();
    await expect(dropdown.getByTestId('notification-unread-pill')).toHaveText('2 Unread');
    await dropdown.getByRole('button', { name: 'Mark All as Read' }).click();
    await expect(dropdown.getByTestId('notification-unread-pill')).toHaveText('0 Unread');

    // Close and verify badge is hidden when unread is 0
    await page.keyboard.press('Escape');
    await expect(bell.locator('.MuiBadge-invisible')).toBeAttached();
  });

  test('2. Notification History filters, Soundbox navigation, and Mobile responsive layout', async ({ page }) => {
    const store = buildSeedNotifications();
    await setupRetailerMocks(page, store);

    // Mobile viewport check
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${BASE_ORIGIN}/retailer/notifications`, { waitUntil: 'domcontentloaded' });

    await expect(page.getByRole('main').getByText('Notification Center & Soundbox')).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole('main').getByText('Utility Bill Payment Successful').first()).toBeVisible();

    // Search filter works cleanly
    await page.getByPlaceholder('Search title, message, or Txn ID...').fill('Airtel');
    await expect(page.getByText('Recharge Completed')).toBeVisible({ timeout: 5000 });
    await expect(page.getByText('System Maintenance Notice')).toBeHidden();

    // Verify zero horizontal overflow on mobile viewport (390px)
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    expect(overflow).toBe(false);

    // Clear search and test Soundbox Settings footer button via Dropdown
    await page.getByPlaceholder('Search title, message, or Txn ID...').fill('');
    await page.getByTestId('notification-bell-button').click();
    const dropdown = page.getByTestId('notification-center-dropdown');
    await expect(dropdown).toBeVisible();
    await dropdown.getByRole('button', { name: 'Soundbox Settings' }).last().click();

    await expect(page).toHaveURL(/tab=soundbox/);
    await expect(page.getByText('Soundbox Voice Alerts')).toBeVisible({ timeout: 5000 });
    await expect(page.getByText('Select Notification Language')).toBeVisible();
  });

  test('3. Empty state, multi-page server pagination, and live notification refresh arrival', async ({ page }) => {
    const emptyStore: MockNotif[] = [];
    await setupRetailerMocks(page, emptyStore);
    await page.goto(`${BASE_ORIGIN}/retailer/notifications`, { waitUntil: 'domcontentloaded' });

    await expect(page.getByRole('main').getByText('No Notifications Found')).toBeVisible({ timeout: 15000 });

    // Open bell dropdown -> verify empty state + badge hidden
    const bell = page.getByTestId('notification-bell-button');
    await expect(bell.locator('.MuiBadge-invisible')).toBeAttached();
    await bell.click();
    await expect(page.getByTestId('notification-empty-state')).toBeVisible();
    await page.keyboard.press('Escape');

    // Push 18 notifications into server store and dispatch live notification refresh event
    const seed = buildSeedNotifications();
    for (let i = 1; i <= 18; i += 1) {
      emptyStore.push({
        ...seed[0],
        id: `20000000-0000-0000-0000-0000000000${String(i).padStart(2, '0')}`,
        title: `Live Alert #${i}`,
        reference: `LIVE-TXN-${i}`,
        is_read: i > 4,
      });
    }

    await page.evaluate(() => window.dispatchEvent(new CustomEvent('pay2pay:notification_refresh')));

    // Badge updates to 4 unread & Page 1 of 2 renders (18 items @ 15/page)
    await expect(bell.getByText('4')).toBeVisible({ timeout: 8000 });
    await expect(page.getByText('Showing page 1 of 2 (18 matching alerts)')).toBeVisible({ timeout: 8000 });
    await page.getByRole('button', { name: 'Next', exact: true }).click();
    await expect(page.getByText('Showing page 2 of 2 (18 matching alerts)')).toBeVisible({ timeout: 8000 });
    await expect(page.getByText('Live Alert #18')).toBeVisible();
  });
});
