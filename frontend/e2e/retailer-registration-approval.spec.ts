import { expect, Page, Route, test } from '@playwright/test';

const BASE_ORIGIN = process.env.E2E_BASE_URL || 'http://127.0.0.1:3000';

test.describe('Retailer Progressive Registration & Admin Approval Flow', () => {
  test('1. Step 1 mobile validation, dynamic OTP fallback, Step 2 verification, and Sathus branding', async ({
    browser,
  }) => {
    const context = await browser.newContext();
    const regId = 'REG-E2E-N4U1';
    const generatedOtp = '492817';

    await context.route('**/api/v1/**', async (route: Route) => {
      const url = new URL(route.request().url());
      const pathname = url.pathname;
      const method = route.request().method();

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

      if (pathname.endsWith('/onboarding/validate-mobile') && method === 'POST') {
        const body = JSON.parse(route.request().postData() || '{}');
        if (!/^[6-9]\d{9}$/.test(String(body.mobile_number || ''))) {
          return route.fulfill({
            status: 400,
            contentType: 'application/json',
            body: JSON.stringify({ detail: 'Please enter a valid 10-digit Indian mobile number starting with 6-9.' }),
          });
        }
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'SUCCESS',
            state: 'NEW_USER',
            flow: 'NEW_ONBOARDING',
            can_register: true,
            can_resume: false,
            requires_otp: true,
            validation_token: 'valtok-e2e-1',
            current_step: 1,
            next_step: 1,
            total_steps: 13,
          }),
        });
      }

      if (pathname.endsWith('/onboarding/send-otp') && method === 'POST') {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'SUCCESS',
            registration_id: regId,
            whatsapp_status: 'DISABLED',
            otp_delivery_mode: 'IN_APP_FALLBACK',
            otp_fallback_code: generatedOtp,
            state: 'NEW_USER',
            flow: 'NEW_ONBOARDING',
            current_step: 1,
            next_route: '/register/mobile-otp',
          }),
        });
      }

      if (pathname.endsWith('/onboarding/verify-mobile-otp') && method === 'POST') {
        const body = JSON.parse(route.request().postData() || '{}');
        if (String(body.otp_code) !== generatedOtp) {
          return route.fulfill({
            status: 400,
            contentType: 'application/json',
            body: JSON.stringify({ detail: 'Invalid OTP code. 4 attempt(s) remaining.' }),
          });
        }
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'SUCCESS',
            success: true,
            registration_id: regId,
            registration_status: 'MOBILE_VERIFIED',
            onboarding_completed: false,
            is_existing: false,
            current_step: 3,
            next_step: 3,
            next_route: '/register/email',
          }),
        });
      }

      if (pathname.includes('/onboarding/resume/')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'SUCCESS',
            registration_id: regId,
            mobile_number: '9876543219',
            current_step: 2,
            completed_steps: [1],
            draft_data: {},
          }),
        });
      }

      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'SUCCESS' }) });
    });

    const page: Page = await context.newPage();
    await page.goto(`${BASE_ORIGIN}/register/mobile`, { waitUntil: 'domcontentloaded' });
    await expect(page.getByText('Create Your Retailer Account')).toBeVisible({ timeout: 15000 });

    // Invalid number blocked cleanly without 500
    await page.getByPlaceholder('9876543210').fill('1234567890');
    await page.getByRole('button', { name: 'Continue' }).click();
    await expect(page.getByText(/Indian mobile number starting with 6/i)).toBeVisible();

    // Valid Indian mobile proceeds to Step 2 with dynamic OTP fallback notice (no 778899)
    await page.getByPlaceholder('9876543210').fill('9876543219');
    await page.getByRole('button', { name: 'Continue' }).click();
    await page.waitForURL('**/register/mobile-otp', { timeout: 15000 });
    await expect(page.getByText('778899')).toHaveCount(0);
    await expect(page.getByRole('button', { name: generatedOtp })).toBeVisible();

    // Clicking the dynamic verification code populates all 6 boxes and verifies -> advances to Step 3 Email
    await page.getByRole('button', { name: generatedOtp }).click();
    await page.getByRole('button', { name: /Verify & Save Progress/i }).click();
    await page.waitForURL('**/register/email', { timeout: 15000 });
    await expect(page.getByText('Verify Email Address')).toBeVisible();

    await context.close();
  });

  test('2. Admin Verification Portal loads company requests and approves once cleanly', async ({ browser }) => {
    const context = await browser.newContext();
    const adminJwt =
      'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIzMzMzMzMzMy0zMzMzLTMzMzMtMzMzMy0zMzMzMzMzMzMzMzMiLCJ0ZW5hbnRfaWQiOiI5MzUzOGM5OC0wYjE5LTQ5M2MtYTI0Ny00Y2RiMDJhNDZjNjgiLCJyb2xlcyI6WyJQTEFURk9STV9BRE1JTiJdLCJ1c2VyX3R5cGVfcmVmX2lkIjoxLCJ1c2VyX3JlZl9pZCI6MjAxLCJleHAiOjk5OTk5OTk5OTl9.sig';

    await context.addCookies([
      { name: 'p2p_admin_token', value: adminJwt, url: BASE_ORIGIN },
      { name: 'p2p_access_token', value: adminJwt, url: BASE_ORIGIN },
      { name: 'p2p_user_role', value: 'PLATFORM_ADMIN', url: BASE_ORIGIN },
      { name: 'p2p_account_access', value: 'ALLOWED', url: BASE_ORIGIN },
      { name: 'p2p_destination', value: 'DASHBOARD', url: BASE_ORIGIN },
    ]);

    let verifStatus = 'PENDING';

    await context.route('**/api/v1/**', async (route: Route) => {
      const url = new URL(route.request().url());
      const pathname = url.pathname;
      const method = route.request().method();

      if (pathname.includes('/session/tab/claim') || pathname.includes('/session/tab/heartbeat')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ success: true, status: 'ACTIVE', tab_id: 'tab_e2e_admin' }),
        });
      }
      if (pathname.includes('/auth/me')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            authenticated: true,
            id: '33333333-3333-3333-3333-333333333333',
            user_ref_id: 201,
            user_type_ref_id: 1,
            company_ref_id: 1,
            role: 'PLATFORM_ADMIN',
            roles: ['PLATFORM_ADMIN', 'ADMIN'],
            user_type: 'ADMIN',
            full_name: 'Near4You Admin',
          }),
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
      if (pathname.endsWith('/admin/verification/requests') && method === 'GET') {
        const items =
          verifStatus === (url.searchParams.get('status_tab') || 'PENDING')
            ? [
                {
                  verification_id: '99999999-9999-9999-9999-999999999999',
                  registration_id: 'REG-N4U-E2E',
                  retailer_id: 'N4U-R543219',
                  retailer_name: 'Sathus Partner Store',
                  mobile_number: '9876543219',
                  email: 'partner@near4you.store',
                  shop_name: 'Near4You Point',
                  verification_status: verifStatus,
                  account_status: verifStatus === 'APPROVED' ? 'ACTIVE' : 'ONBOARDING',
                  retailer_status: verifStatus === 'APPROVED' ? 'ACTIVE' : 'UNDER_REVIEW',
                  is_business: false,
                  district: 'Chennai',
                  state: 'Tamil Nadu',
                  risk_score: 15,
                  priority: 'NORMAL',
                },
              ]
            : [];
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            total: items.length,
            page: 1,
            page_size: 20,
            unread_notifications: 1,
            status_counts: {
              PENDING: verifStatus === 'PENDING' ? 1 : 0,
              APPROVED: verifStatus === 'APPROVED' ? 1 : 0,
            },
            items,
          }),
        });
      }
      if (pathname.endsWith('/admin/verification/requests/99999999-9999-9999-9999-999999999999') && method === 'GET') {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            verification: {
              public_id: '99999999-9999-9999-9999-999999999999',
              registration_id: 'REG-N4U-E2E',
              retailer_id: 'N4U-R543219',
              retailer_name: 'Sathus Partner Store',
              mobile_number: '9876543219',
              email: 'partner@near4you.store',
              shop_name: 'Near4You Point',
              verification_status: verifStatus,
              is_business: false,
            },
            verifications_summary: { pan: { pan_number: 'ABCDE1234F', status: 'VERIFIED' } },
            shop_details: { shop_name: 'Near4You Point' },
            address: { city: 'Chennai', state: 'Tamil Nadu' },
            media: {},
            history: [],
            audits: [],
          }),
        });
      }
      if (pathname.endsWith('/admin/verification/requests/99999999-9999-9999-9999-999999999999/action') && method === 'POST') {
        verifStatus = 'APPROVED';
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'SUCCESS',
            verification_status: 'APPROVED',
            account_status: 'ACTIVE',
            retailer_status: 'ACTIVE',
          }),
        });
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ success: true, data: [] }) });
    });

    const page = await context.newPage();
    await page.goto(`${BASE_ORIGIN}/admin/retailer-verification`, { waitUntil: 'domcontentloaded' });
    await expect(page.getByText('Sathus Partner Store')).toBeVisible({ timeout: 15000 });
    await page.getByRole('button', { name: /Review 360/i }).click();
    await expect(page.getByRole('button', { name: /Approve Retailer/i })).toBeVisible({ timeout: 10000 });
    await page.getByRole('button', { name: /Approve Retailer/i }).click();
    await page.getByPlaceholder(/Enter detailed compliance review comments/i).fill('All KYC verified via NSDL.');
    await page.getByRole('button', { name: /Submit Decision & Notify Retailer/i }).click();

    await page.getByRole('button', { name: /Approved/i }).first().click();
    await expect(page.getByText('Sathus Partner Store')).toBeVisible({ timeout: 10000 });

    await context.close();
  });
});
