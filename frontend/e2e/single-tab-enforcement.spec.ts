import http from 'http';
import { expect, Page, test } from '@playwright/test';

const NEXT_ORIGIN = process.env.E2E_BASE_URL || 'http://127.0.0.1:3000';

const RETAILER_JWT =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMTExMTExMS0xMTExLTExMTEtMTExMS0xMTExMTExMTExMTEiLCJ0ZW5hbnRfaWQiOiIyMjIyMjIyMi0yMjIyLTIyMjItMjIyMi0yMjIyMjIyMjIyMjIiLCJyb2xlcyI6WyJSRVRBSUxFUiJdLCJ1c2VyX3R5cGVfcmVmX2lkIjoyLCJ1c2VyX3JlZl9pZCI6MTAxLCJleHAiOjk5OTk5OTk5OTl9.sig';

async function startSingleTabProxyServer() {
  const activeOwnerByPortal: Record<string, string | null> = {};
  const releaseCalls: string[] = [];

  const readJsonBody = (req: http.IncomingMessage): Promise<Record<string, unknown>> =>
    new Promise((resolve) => {
      const chunks: Buffer[] = [];
      req.on('data', (c) => chunks.push(Buffer.from(c)));
      req.on('end', () => {
        try {
          const text = Buffer.concat(chunks).toString('utf8').trim();
          resolve(text ? (JSON.parse(text) as Record<string, unknown>) : {});
        } catch {
          resolve({});
        }
      });
    });

  const targetUrl = new URL(NEXT_ORIGIN);

  const server = http.createServer(async (req, res) => {
    const reqUrl = new URL(req.url || '/', 'http://127.0.0.1');
    const pathname = reqUrl.pathname;
    const method = (req.method || 'GET').toUpperCase();

    if (pathname.startsWith('/api/v1/')) {
      if (pathname.endsWith('/session/tab/claim') && method === 'POST') {
        const body = await readJsonBody(req);
        const portal = String(body.portal || req.headers['x-portal-context'] || 'RETAILER').toUpperCase();
        const tabId = String(body.tab_id || req.headers['x-tab-id'] || '');
        if (!activeOwnerByPortal[portal] || activeOwnerByPortal[portal] === tabId) {
          activeOwnerByPortal[portal] = tabId;
          res.writeHead(200, { 'content-type': 'application/json' });
          res.end(JSON.stringify({ success: true, status: 'ACTIVE', tab_id: tabId, portal }));
          return;
        }
        res.writeHead(409, { 'content-type': 'application/json' });
        res.end(
          JSON.stringify({
            detail: {
              code: 'DUPLICATE_TAB_BLOCKED',
              title: 'Your account is already open in another browser tab.',
              message:
                'Please continue working in your existing tab. Close the other tab before opening a new session.',
            },
          })
        );
        return;
      }

      if (pathname.endsWith('/session/tab/heartbeat') && method === 'POST') {
        const body = await readJsonBody(req);
        const portal = String(body.portal || req.headers['x-portal-context'] || 'RETAILER').toUpperCase();
        const tabId = String(body.tab_id || req.headers['x-tab-id'] || '');
        if (activeOwnerByPortal[portal] === tabId) {
          res.writeHead(200, { 'content-type': 'application/json' });
          res.end(JSON.stringify({ success: true, status: 'ACTIVE' }));
          return;
        }
        res.writeHead(409, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ detail: { code: 'DUPLICATE_TAB_BLOCKED' } }));
        return;
      }

      if (pathname.endsWith('/session/tab/release') && method === 'POST') {
        const body = await readJsonBody(req);
        const portal = String(body.portal || req.headers['x-portal-context'] || 'RETAILER').toUpperCase();
        const tabId = String(body.tab_id || req.headers['x-tab-id'] || '');
        if (activeOwnerByPortal[portal] === tabId) {
          activeOwnerByPortal[portal] = null;
          releaseCalls.push(tabId);
        }
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(JSON.stringify({ success: true, released: true }));
        return;
      }

      if (pathname.includes('/company-branding') || pathname.includes('/companies/branding')) {
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(
          JSON.stringify({
            company_ref_id: 1,
            company_code: 'NEAR4YOU',
            display_name: 'Near4You',
            company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
            primary_colour: '#A20A3A',
            secondary_colour: '#FF9933',
          })
        );
        return;
      }

      if (pathname.includes('/auth/me')) {
        const isAdminPortal =
          String(req.headers['x-portal-context'] || '').toUpperCase() === 'ADMIN' ||
          String(req.headers['referer'] || '').includes('/admin');
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(
          JSON.stringify(
            isAdminPortal
              ? {
                  authenticated: true,
                  id: '33333333-3333-3333-3333-333333333333',
                  public_id: '33333333-3333-3333-3333-333333333333',
                  user_ref_id: 201,
                  user_type_ref_id: 1,
                  company_ref_id: 1,
                  role: 'PLATFORM_ADMIN',
                  roles: ['PLATFORM_ADMIN', 'ADMIN'],
                  user_type: 'ADMIN',
                  full_name: 'Sathus Admin',
                }
              : {
                  authenticated: true,
                  id: '11111111-1111-1111-1111-111111111111',
                  public_id: '11111111-1111-1111-1111-111111111111',
                  user_ref_id: 101,
                  user_type_ref_id: 2,
                  company_ref_id: 1,
                  role: 'RETAILER',
                  roles: ['RETAILER'],
                  user_type: 'RETAILER',
                  full_name: 'Sathus Retailer',
                }
          )
        );
        return;
      }

      if (pathname.includes('/notifications/stream')) {
        res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' });
        res.end('data: {"type":"connected"}\n\n');
        return;
      }

      if (pathname.includes('/notifications/recent')) {
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(
          JSON.stringify({
            status: 'SUCCESS',
            data: [],
            total: 0,
            page: 1,
            limit: 15,
            total_pages: 1,
            unread_count: 0,
            counts: { all: 0, unread: 0, read: 0, financial: 0, security: 0, system: 0 },
          })
        );
        return;
      }

      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ success: true, data: [] }));
      return;
    }

    const proxyReq = http.request(
      {
        hostname: targetUrl.hostname,
        port: Number(targetUrl.port || 80),
        path: req.url,
        method: req.method,
        headers: { ...req.headers, host: targetUrl.host },
      },
      (proxyRes) => {
        res.writeHead(proxyRes.statusCode || 200, proxyRes.headers);
        proxyRes.pipe(res, { end: true });
      }
    );
    proxyReq.on('error', (err) => {
      if (!res.headersSent) {
        res.writeHead(502);
        res.end(String(err));
      }
    });
    req.pipe(proxyReq, { end: true });
  });

  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', () => resolve()));
  const addr = server.address() as { port: number };
  const baseOrigin = `http://127.0.0.1:${addr.port}`;

  return {
    baseOrigin,
    getReleaseCount: () => releaseCalls.length,
    getOwner: (portal: string) => activeOwnerByPortal[portal] || null,
    close: () => new Promise<void>((resolve) => server.close(() => resolve())),
  };
}

async function attachAuthCookies(context: import('@playwright/test').BrowserContext, baseOrigin: string) {
  await context.addCookies([
    { name: 'p2p_retailer_token', value: RETAILER_JWT, url: baseOrigin },
    { name: 'p2p_access_token', value: RETAILER_JWT, url: baseOrigin },
  ]);

  await context.addInitScript(() => {
    try {
      sessionStorage.setItem('p2p_retailer_role', 'RETAILER');
      sessionStorage.setItem('p2p_retailer_user_type_ref_id', '2');
      sessionStorage.setItem('p2p_retailer_user_ref_id', '101');
      sessionStorage.setItem('p2p_retailer_company_id', '1');
    } catch {}
  });
}

test.describe('Enterprise Single Browser Tab Enforcement', () => {
  test('1. First tab stays active; second tab is blocked; closing first tab allows second tab to claim', async ({
    browser,
  }) => {
    test.setTimeout(60000);
    const serverCtrl = await startSingleTabProxyServer();
    const context = await browser.newContext();
    await attachAuthCookies(context, serverCtrl.baseOrigin);

    try {
      // 1. Open Tab 1 -> active owner
      const tab1: Page = await context.newPage();
      await tab1.goto(`${serverCtrl.baseOrigin}/retailer/notifications`, { waitUntil: 'domcontentloaded' });
      await expect(tab1.getByRole('main').getByText('Notification Center & Soundbox')).toBeVisible({ timeout: 15000 });
      await expect(tab1.getByTestId('single-tab-blocked-screen')).toBeHidden();
      await expect.poll(() => serverCtrl.getOwner('RETAILER'), { timeout: 5000 }).not.toBeNull();

      // Ensure tab_id is NOT stored in localStorage or sessionStorage
      const storageCheck = await tab1.evaluate(() => ({
        lsKeys: Object.keys(localStorage).filter((k) => /tab|lease/i.test(k)),
        ssKeys: Object.keys(sessionStorage).filter((k) => /tab|lease/i.test(k)),
      }));
      expect(storageCheck.lsKeys).toEqual([]);
      expect(storageCheck.ssKeys).toEqual([]);

      // 2. Open Tab 2 in same browser context -> immediately blocked with exact branded warning
      const tab2: Page = await context.newPage();
      await tab2.goto(`${serverCtrl.baseOrigin}/retailer/notifications`, { waitUntil: 'domcontentloaded' });
      await expect(tab2.getByTestId('single-tab-blocked-screen')).toBeVisible({ timeout: 15000 });
      await expect(tab2.getByText('Your account is already open in another browser tab.')).toBeVisible();
      await expect(
        tab2.getByText('Please continue working in your existing tab. Close the other tab before opening a new session.')
      ).toBeVisible();
      await expect(tab2.getByText('Single Tab Policy')).toBeVisible();

      // 3. Original Tab 1 MUST remain active and unblocked
      await expect(tab1.getByTestId('single-tab-blocked-screen')).toBeHidden();

      // 3b. Closing a blocked secondary tab must NOT trigger beforeunload confirmation (even after interaction)
      let blockedTabPromptCount = 0;
      tab2.on('dialog', async (dialog) => {
        if (dialog.type() === 'beforeunload') {
          blockedTabPromptCount += 1;
          await dialog.accept();
        }
      });
      await tab2.getByRole('button', { name: /Continue Here/i }).click();
      await expect(tab2.getByTestId('single-tab-blocked-screen')).toBeVisible();
      const tab2Duplicate = await context.newPage();
      await tab2Duplicate.goto(`${serverCtrl.baseOrigin}/retailer/notifications`, { waitUntil: 'domcontentloaded' });
      await expect(tab2Duplicate.getByTestId('single-tab-blocked-screen')).toBeVisible({ timeout: 15000 });
      await tab2Duplicate.locator('body').click().catch(() => {});
      await tab2Duplicate.close({ runBeforeUnload: true });
      expect(blockedTabPromptCount).toBe(0);

      // 4. Leave/close Tab 1 (accepting beforeunload if active) -> release hits server & BroadcastChannel notifies Tab 2
      tab1.on('dialog', async (dialog) => {
        if (dialog.type() === 'beforeunload') {
          await dialog.accept();
        }
      });
      await tab1.goto('about:blank', { waitUntil: 'domcontentloaded' });
      await expect.poll(() => serverCtrl.getReleaseCount(), { timeout: 5000 }).toBeGreaterThan(0);
      await tab1.close();

      await expect
        .poll(
          async () => {
            const visible = await tab2.getByTestId('single-tab-blocked-screen').isVisible().catch(() => false);
            if (visible) {
              const btn = tab2.getByRole('button', { name: /Continue Here/i });
              if (await btn.isVisible().catch(() => false)) {
                await btn.click().catch(() => {});
              }
            }
            return !(await tab2.getByTestId('single-tab-blocked-screen').isVisible().catch(() => false));
          },
          { timeout: 12000 }
        )
        .toBe(true);
      await expect(tab2.getByRole('main').getByText('Notification Center & Soundbox')).toBeVisible();
    } finally {
      await context.close();
      await serverCtrl.close();
    }
  });

  test('2. Separate Admin and Retailer portal tabs do NOT block each other', async ({ browser }) => {
    const serverCtrl = await startSingleTabProxyServer();
    const retailerContext = await browser.newContext();
    const adminContext = await browser.newContext();
    await attachAuthCookies(retailerContext, serverCtrl.baseOrigin);

    const adminJwt =
      'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIzMzMzMzMzMy0zMzMzLTMzMzMtMzMzMy0zMzMzMzMzMzMzMzMiLCJ0ZW5hbnRfaWQiOiIyMjIyMjIyMi0yMjIyLTIyMjItMjIyMi0yMjIyMjIyMjIyMjIiLCJyb2xlcyI6WyJQTEFURk9STV9BRE1JTiJdLCJ1c2VyX3R5cGVfcmVmX2lkIjoxLCJ1c2VyX3JlZl9pZCI6MjAxLCJleHAiOjk5OTk5OTk5OTl9.sig';
    await adminContext.addCookies([
      { name: 'p2p_admin_token', value: adminJwt, url: serverCtrl.baseOrigin },
      { name: 'p2p_access_token', value: adminJwt, url: serverCtrl.baseOrigin },
      { name: 'p2p_user_role', value: 'PLATFORM_ADMIN', url: serverCtrl.baseOrigin },
      { name: 'p2p_account_access', value: 'ALLOWED', url: serverCtrl.baseOrigin },
      { name: 'p2p_destination', value: 'DASHBOARD', url: serverCtrl.baseOrigin },
    ]);
    await adminContext.addInitScript(() => {
      try {
        sessionStorage.setItem('p2p_admin_role', 'PLATFORM_ADMIN');
        sessionStorage.setItem('p2p_admin_user_type_ref_id', '1');
        sessionStorage.setItem('p2p_admin_user_ref_id', '201');
        sessionStorage.setItem('p2p_admin_company_id', '1');
      } catch {}
    });

    try {
      // Tab 1 -> Retailer Portal
      const retailerTab = await retailerContext.newPage();
      await retailerTab.goto(`${serverCtrl.baseOrigin}/retailer/notifications`, { waitUntil: 'domcontentloaded' });
      await expect(retailerTab.getByRole('main').getByText('Notification Center & Soundbox')).toBeVisible({
        timeout: 15000,
      });
      await expect(retailerTab.getByTestId('single-tab-blocked-screen')).toBeHidden();

      // Tab 2 -> Admin Portal (distinct portal context)
      const adminTab = await adminContext.newPage();
      await adminTab.goto(`${serverCtrl.baseOrigin}/admin/reports/utility-transactions`, {
        waitUntil: 'domcontentloaded',
      });

      // Both tabs remain active and unblocked across distinct portals
      await expect(retailerTab.getByTestId('single-tab-blocked-screen')).toBeHidden();
      await expect(adminTab.getByTestId('single-tab-blocked-screen')).toBeHidden();
      await expect.poll(() => serverCtrl.getOwner('RETAILER'), { timeout: 5000 }).not.toBeNull();
      await expect.poll(() => serverCtrl.getOwner('ADMIN'), { timeout: 5000 }).not.toBeNull();

      // Interact with Admin tab -> closing Admin tab prompts beforeunload; Cancel keeps Admin open; Leave closes & releases
      await adminTab.locator('body').click({ position: { x: 10, y: 10 } });
      let adminPrompts = 0;
      let acceptAdminLeave = false;
      adminTab.on('dialog', async (dialog) => {
        if (dialog.type() === 'beforeunload') {
          adminPrompts += 1;
          if (acceptAdminLeave) {
            await dialog.accept();
          } else {
            await dialog.dismiss();
          }
        }
      });
      await adminTab.close({ runBeforeUnload: true }).catch(() => {});
      await expect.poll(() => adminPrompts, { timeout: 4000 }).toBe(1);
      expect(serverCtrl.getOwner('ADMIN')).not.toBeNull();

      acceptAdminLeave = true;
      await adminTab.close({ runBeforeUnload: true });
      await expect.poll(() => adminPrompts, { timeout: 4000 }).toBe(2);
      await expect.poll(() => serverCtrl.getOwner('ADMIN'), { timeout: 5000 }).toBeNull();

      // New Admin tab can acquire ownership cleanly after Leave
      const adminTab2 = await adminContext.newPage();
      await adminTab2.goto(`${serverCtrl.baseOrigin}/admin/reports/utility-transactions`, {
        waitUntil: 'domcontentloaded',
      });
      await expect(adminTab2.getByTestId('single-tab-blocked-screen')).toBeHidden();
      await expect.poll(() => serverCtrl.getOwner('ADMIN'), { timeout: 5000 }).not.toBeNull();
    } finally {
      await retailerContext.close();
      await adminContext.close();
      await serverCtrl.close();
    }
  });

  test('3. Active Retailer tab triggers beforeunload after user interaction, preserves lock on Cancel, releases on Leave, and allows new tab', async ({
    browser,
  }) => {
    const serverCtrl = await startSingleTabProxyServer();
    const context = await browser.newContext();
    await attachAuthCookies(context, serverCtrl.baseOrigin);

    try {
      const tab1 = await context.newPage();
      await tab1.goto(`${serverCtrl.baseOrigin}/retailer/notifications`, { waitUntil: 'domcontentloaded' });
      await expect(tab1.getByRole('main').getByText('Notification Center & Soundbox')).toBeVisible({ timeout: 15000 });
      await expect.poll(() => serverCtrl.getOwner('RETAILER'), { timeout: 5000 }).not.toBeNull();

      let beforeUnloadCount = 0;
      let shouldLeave = false;
      tab1.on('dialog', async (dialog) => {
        if (dialog.type() === 'beforeunload') {
          beforeUnloadCount += 1;
          if (shouldLeave) {
            await dialog.accept();
          } else {
            await dialog.dismiss();
          }
        }
      });

      // Interact with the Retailer application (satisfies browser user-activation requirement and normal SPA clicks don't prompt)
      await tab1.getByRole('button', { name: /All/i }).first().click();
      expect(beforeUnloadCount).toBe(0);

      // Simulate user clicking browser tab X -> native confirmation appears; Cancel keeps tab & lock active
      await tab1.close({ runBeforeUnload: true }).catch(() => {});
      await expect.poll(() => beforeUnloadCount, { timeout: 4000 }).toBe(1);
      expect(serverCtrl.getOwner('RETAILER')).not.toBeNull();
      expect(serverCtrl.getReleaseCount()).toBe(0);
      await expect(tab1.getByRole('main').getByText('Notification Center & Soundbox')).toBeVisible();

      // Click X again and select Leave -> listener still active after Cancel/re-renders, tab closes & releases lease
      shouldLeave = true;
      await tab1.close({ runBeforeUnload: true });
      await expect.poll(() => beforeUnloadCount, { timeout: 4000 }).toBe(2);
      await expect.poll(() => serverCtrl.getReleaseCount(), { timeout: 5000 }).toBeGreaterThan(0);
      expect(serverCtrl.getOwner('RETAILER')).toBeNull();

      // Open portal again -> new tab cleanly acquires ownership
      const newTab = await context.newPage();
      await newTab.goto(`${serverCtrl.baseOrigin}/retailer/notifications`, { waitUntil: 'domcontentloaded' });
      await expect(newTab.getByRole('main').getByText('Notification Center & Soundbox')).toBeVisible({ timeout: 15000 });
      await expect(newTab.getByTestId('single-tab-blocked-screen')).toBeHidden();
      await expect.poll(() => serverCtrl.getOwner('RETAILER'), { timeout: 5000 }).not.toBeNull();
    } finally {
      await context.close();
      await serverCtrl.close();
    }
  });
});
