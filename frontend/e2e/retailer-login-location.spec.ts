import { test, expect, Page, Route } from '@playwright/test';

const MOCK_JWT =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMTExMTExMS0xMTExLTExMTEtMTExMS0xMTExMTExMTExMTEiLCJ0ZW5hbnRfaWQiOiIyMjIyMjIyMi0yMjIyLTIyMjItMjIyMi0yMjIyMjIyMjIyMjIiLCJyb2xlcyI6WyJSRVRBSUxFUiJdLCJleHAiOjk5OTk5OTk5OTl9.sig';

async function setupRetailerApiMocks(
  page: Page,
  options?: {
    onTelemetry?: (body: any, attempt: number) => 'ok' | 'abort';
  }
) {
  const telemetryCalls: any[] = [];
  let telemetryAttempt = 0;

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
          display_name: 'Near4You',
          company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
          primary_colour: '#A20A3A',
          secondary_colour: '#EDC11E',
        }),
      });
    }

    if (url.includes('/auth/enterprise/captcha')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          captcha_token: 'cap-tok-1',
          captcha_code: 'K7N8P2',
          captcha_svg: '<svg></svg>',
        }),
      });
    }

    if (url.includes('/auth/enterprise/login-password')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          success: true,
          status: 'SUCCESS',
          approve_status: true,
          active_status: true,
          message: 'Authentication successful',
          data: {
            session_id: 'SESS-E2E-1001',
            login_event_id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
            access_token: MOCK_JWT,
            token_type: 'Bearer',
            destination: 'DASHBOARD',
            approve_status: true,
            active_status: true,
            redirect_url: '/retailer/dashboard',
            user: {
              id: '11111111-1111-1111-1111-111111111111',
              public_id: '11111111-1111-1111-1111-111111111111',
              retailer_code: 'N4U-E2E-01',
              full_name: 'E2E Retailer',
              role: 'RETAILER',
              roles: ['RETAILER'],
              approve_status: true,
              active_status: true,
            },
          },
        }),
      });
    }

    if (url.includes('/auth/enterprise/telemetry')) {
      telemetryAttempt += 1;
      let parsed: any = {};
      try {
        parsed = route.request().postDataJSON();
      } catch {}
      telemetryCalls.push(parsed);

      const action = options?.onTelemetry?.(parsed, telemetryAttempt) || 'ok';
      if (action === 'abort') {
        return route.abort('failed');
      }
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'SUCCESS',
          already_recorded: false,
          session_id: parsed.session_id || 'SESS-E2E-1001',
          permission_status: parsed?.location?.permission_status || 'GRANTED',
          capture_source: parsed?.location?.latitude != null ? 'BROWSER_GPS' : 'NONE',
          location: parsed.location || {},
        }),
      });
    }

    if (url.includes('/auth/enterprise/login-history')) {
      const last = telemetryCalls[telemetryCalls.length - 1] || {};
      const loc = last.location || {};
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'SUCCESS',
          count: 1,
          items: [
            {
              login_event_id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
              session_id: 'SESS-E2E-1001',
              login_method: 'PASSWORD',
              success: true,
              logged_in_at: new Date().toISOString(),
              login_timezone: loc.timezone || 'Asia/Kolkata',
              ip_address: '49.205.120.11',
              device_type: last?.device?.type === 'MOBILE' ? 'Mobile' : last?.device?.type === 'TABLET' ? 'Tablet' : 'Desktop',
              device_model: last?.device?.model || 'Unknown',
              os_name: last?.device?.os_name || 'Windows',
              os_version: last?.device?.os_version || '10/11',
              browser: last?.browser?.name || 'Chrome',
              browser_version: last?.browser?.version || '131.0.0.0',
              location_permission_status: loc.permission_status || 'DENIED',
              capture_source: loc.latitude != null ? 'BROWSER_GPS' : 'NONE',
              location_source: loc.latitude != null ? 'GPS_VERIFIED' : 'UNAVAILABLE',
              latitude: loc.latitude ?? null,
              longitude: loc.longitude ?? null,
              google_maps_url:
                loc.latitude != null && loc.longitude != null
                  ? `https://www.google.com/maps?q=${Number(loc.latitude).toFixed(6)},${Number(loc.longitude).toFixed(6)}`
                  : null,
              accuracy_meters: loc.accuracy_meters ?? null,
              address: loc.latitude != null ? 'Anna Salai, Chennai, Tamil Nadu, India' : null,
              city: loc.latitude != null ? 'Chennai' : null,
              district: loc.latitude != null ? 'Chennai' : null,
              state: loc.latitude != null ? 'Tamil Nadu' : null,
              country: loc.latitude != null ? 'India' : null,
            },
          ],
        }),
      });
    }

    if (url.includes('/auth/enterprise/account-status')) {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'SUCCESS',
          approve_status: true,
          active_status: true,
          destination: 'DASHBOARD',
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
          pin_enabled: true,
          auto_lock_enabled: false,
          idle_timeout_minutes: 15,
          warning_seconds: 30,
          lock_on_minimize: false,
          lock_on_sleep: false,
          biometric_enabled: false,
        }),
      });
    }

    if (method === 'GET') {
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ status: 'SUCCESS', data: {}, items: [], menus: [], favorites: [] }),
      });
    }

    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ status: 'SUCCESS' }),
    });
  });

  return { telemetryCalls };
}

async function performRetailerLogin(page: Page) {
  await page.goto('/retailer/login', { waitUntil: 'domcontentloaded' });
  await page.getByPlaceholder(/9876543210/i).fill('9811110001');
  await page.getByPlaceholder(/Enter your password/i).fill('StrongPassword!99');
  await page.locator('button[type="submit"]').first().click();
  await page.waitForURL('**/retailer/dashboard**', { timeout: 30000 });
}

test.describe('Retailer Login Location Capture & Device Detection E2E', () => {
  test('1 & 7. Desktop Windows Chrome with geolocation permission GRANTED navigates non-blocking and sends coordinates', async ({ browser }) => {
    const context = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
      permissions: ['geolocation'],
      geolocation: { latitude: 13.0827, longitude: 80.2707, accuracy: 12 },
    });
    const page = await context.newPage();
    const { telemetryCalls } = await setupRetailerApiMocks(page);

    await performRetailerLogin(page);
    await expect.poll(() => telemetryCalls.length, { timeout: 15000 }).toBe(1);

    const call = telemetryCalls[0];
    expect(call.session_id).toBe('SESS-E2E-1001');
    expect(call.location.permission_status).toBe('GRANTED');
    expect(call.location.capture_source).toBe('BROWSER_GPS');
    expect(call.location.latitude).toBeCloseTo(13.0827, 3);
    expect(call.location.longitude).toBeCloseTo(80.2707, 3);
    expect(call.browser.name).toBe('Chrome');
    expect(call.browser.version).toBe('131.0.0.0');
    expect(call.device.type).toBe('DESKTOP');
    expect(call.device.os_name).toBe('Windows');

    // Verify Recent Login Activity tab renders the stored location & clickable Google Maps link
    await page.goto('/retailer/security', { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: /Recent Login Activity/i }).click();
    await expect(page.getByText(/Anna Salai, Chennai/i)).toBeVisible();
    await expect(page.getByText(/Location: GRANTED/i)).toBeVisible();
    await expect(page.getByText(/GPS-Verified/i)).toBeVisible();
    const mapBtn = page.getByTestId('view-location-google-maps-btn');
    await expect(mapBtn).toBeVisible();
    await expect(mapBtn).toHaveAttribute('href', 'https://www.google.com/maps?q=13.082700,80.270700');
    await expect(mapBtn).toHaveAttribute('target', '_blank');
    await expect(page.getByTestId('login-location-map-link')).toHaveAttribute(
      'href',
      'https://www.google.com/maps?q=13.082700,80.270700'
    );

    await context.close();
  });

  test('2. Location permission DENIED allows login and sends DENIED without fake coordinates', async ({ browser }) => {
    const context = await browser.newContext({
      viewport: { width: 1280, height: 800 },
      permissions: [],
    });
    const page = await context.newPage();
    await page.addInitScript(() => {
      Object.defineProperty(navigator, 'geolocation', {
        configurable: true,
        value: {
          getCurrentPosition: (_ok: any, err: any) => err({ code: 1, message: 'User denied Geolocation' }),
        },
      });
    });

    const { telemetryCalls } = await setupRetailerApiMocks(page);
    await performRetailerLogin(page);
    await expect.poll(() => telemetryCalls.length, { timeout: 15000 }).toBe(1);

    const call = telemetryCalls[0];
    expect(call.location.permission_status).toBe('DENIED');
    expect(call.location.capture_source).toBe('NONE');
    expect(call.location.latitude).toBeNull();
    expect(call.location.longitude).toBeNull();

    // Verify Recent Login Activity gracefully shows Location unavailable without Google Maps link
    await page.goto('/retailer/security', { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: /Recent Login Activity/i }).click();
    await expect(page.getByText(/Location unavailable/i).first()).toBeVisible();
    await expect(page.getByTestId('view-location-google-maps-btn')).toHaveCount(0);

    await context.close();
  });

  test('3 & 4. Location UNAVAILABLE and TIMEOUT still allow login and record accurate statuses', async ({ browser }) => {
    for (const [code, expectedStatus] of [
      [2, 'UNAVAILABLE'],
      [3, 'TIMEOUT'],
    ] as const) {
      const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
      const page = await context.newPage();
      await page.addInitScript((errCode) => {
        Object.defineProperty(navigator, 'geolocation', {
          configurable: true,
          value: {
            getCurrentPosition: (_ok: any, err: any) => err({ code: errCode, message: 'Geo error' }),
          },
        });
      }, code);

      const { telemetryCalls } = await setupRetailerApiMocks(page);
      await performRetailerLogin(page);
      await expect.poll(() => telemetryCalls.length, { timeout: 15000 }).toBe(1);
      expect(telemetryCalls[0].location.permission_status).toBe(expectedStatus);
      expect(telemetryCalls[0].location.latitude).toBeNull();
      await context.close();
    }
  });

  test('5, 6, 8. Android Chrome, iPhone Safari, and Tablet device detection', async ({ browser }) => {
    const matrix = [
      {
        label: 'Android Chrome',
        viewport: { width: 390, height: 844 },
        ua: 'Mozilla/5.0 (Linux; Android 14; SM-S918B Build/UP1A.231005.007) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.6778.135 Mobile Safari/537.36',
        expectedType: 'MOBILE',
        expectedOs: 'Android',
        expectedBrowser: 'Chrome',
        expectedModel: 'SM-S918B',
      },
      {
        label: 'iPhone Safari',
        viewport: { width: 390, height: 844 },
        ua: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Mobile/15E148 Safari/604.1',
        expectedType: 'MOBILE',
        expectedOs: 'iOS',
        expectedBrowser: 'Safari',
        expectedModel: 'iPhone',
      },
      {
        label: 'iPad Tablet',
        viewport: { width: 820, height: 1180 },
        ua: 'Mozilla/5.0 (iPad; CPU OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1',
        expectedType: 'TABLET',
        expectedOs: 'iPadOS',
        expectedBrowser: 'Safari',
        expectedModel: 'iPad',
      },
    ];

    for (const item of matrix) {
      const context = await browser.newContext({
        viewport: item.viewport,
        userAgent: item.ua,
        permissions: ['geolocation'],
        geolocation: { latitude: 13.0827, longitude: 80.2707, accuracy: 20 },
      });
      const page = await context.newPage();
      const { telemetryCalls } = await setupRetailerApiMocks(page);

      await performRetailerLogin(page);
      await expect.poll(() => telemetryCalls.length, { timeout: 15000 }).toBe(1);

      const d = telemetryCalls[0];
      expect(d.device.type).toBe(item.expectedType);
      expect(d.device.os_name).toBe(item.expectedOs);
      expect(d.browser.name).toBe(item.expectedBrowser);
      expect(d.device.model).toBe(item.expectedModel);
      await context.close();
    }
  });

  test('14. Network failure during location persistence retries gracefully without blocking dashboard', async ({ browser }) => {
    const context = await browser.newContext({
      viewport: { width: 1280, height: 800 },
      permissions: ['geolocation'],
      geolocation: { latitude: 12.9716, longitude: 77.5946, accuracy: 18 },
    });
    const page = await context.newPage();
    const { telemetryCalls } = await setupRetailerApiMocks(page, {
      onTelemetry: (_body, attempt) => (attempt === 1 ? 'abort' : 'ok'),
    });

    await performRetailerLogin(page);
    await expect.poll(() => telemetryCalls.length, { timeout: 15000 }).toBe(2);
    expect(page.url()).toContain('/retailer/dashboard');

    await context.close();
  });

  test('15. Mobile Google Maps link & Approximate IP-based location distinction render accurately', async ({ browser }) => {
    const context = await browser.newContext({
      viewport: { width: 390, height: 844 },
      permissions: ['geolocation'],
      geolocation: { latitude: 13.082712, longitude: 80.270745, accuracy: 10 },
    });
    const page = await context.newPage();
    await setupRetailerApiMocks(page);

    // Override login-history to return both a GPS-verified mobile session and an IP-approximate denied session
    await page.route('**/api/v1/auth/enterprise/login-history**', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'SUCCESS',
          count: 2,
          items: [
            {
              login_event_id: 'gps-evt-1',
              session_id: 'SESS-GPS-1',
              login_method: 'PASSWORD',
              success: true,
              logged_in_at: '2026-12-18T10:45:00Z',
              login_timezone: 'Asia/Kolkata',
              ip_address: '49.205.120.11',
              device_type: 'Mobile',
              device_model: 'Pixel 8',
              os_name: 'Android',
              os_version: '14',
              browser: 'Chrome',
              browser_version: '131.0.0.0',
              location_permission_status: 'GRANTED',
              capture_source: 'BROWSER_GPS',
              location_source: 'GPS_VERIFIED',
              latitude: 13.082712,
              longitude: 80.270745,
              accuracy_meters: 10,
              address: 'Anna Salai, Chennai, Tamil Nadu, India',
              city: 'Chennai',
              district: 'Chennai',
              state: 'Tamil Nadu',
              country: 'India',
            },
            {
              login_event_id: 'ip-evt-2',
              session_id: 'SESS-IP-2',
              login_method: 'OTP',
              success: true,
              logged_in_at: '2026-12-18T09:15:00Z',
              login_timezone: 'Asia/Kolkata',
              ip_address: '49.205.120.22',
              device_type: 'Desktop',
              device_model: 'Unknown',
              os_name: 'Windows',
              os_version: '10/11',
              browser: 'Edge',
              browser_version: '131.0.0.0',
              location_permission_status: 'DENIED',
              capture_source: 'NONE',
              location_source: 'IP_APPROXIMATE',
              latitude: null,
              longitude: null,
              accuracy_meters: null,
              address: null,
              city: 'Madurai',
              district: 'Madurai',
              state: 'Tamil Nadu',
              country: 'India',
            },
          ],
        }),
      });
    });

    await performRetailerLogin(page);

    await page.goto('/retailer/security', { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: /Recent Login Activity/i }).click();

    await expect(page.getByText('Chennai, Tamil Nadu, India').first()).toBeVisible();
    const mapsBtn = page.getByTestId('view-location-google-maps-btn');
    await expect(mapsBtn).toHaveCount(1);
    await expect(mapsBtn).toHaveAttribute('href', 'https://www.google.com/maps?q=13.082712,80.270745');
    await expect(mapsBtn).toHaveAttribute('target', '_blank');

    // Approximate IP-based card renders cleanly without fake coordinates or Maps button
    await expect(page.getByText('Approximate Login Location (IP-Based)')).toBeVisible();
    await expect(page.getByText('Madurai, Tamil Nadu, India')).toBeVisible();

    await context.close();
  });
});
