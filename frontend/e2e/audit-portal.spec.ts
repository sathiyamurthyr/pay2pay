import { test, expect } from '@playwright/test';

const AUDIT_JWT =
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhdWQxMTExMS0xMTExLTExMTEtMTExMS0xMTExMTExMTExMTEiLCJ0ZW5hbnRfaWQiOiI5MzUzOGM5OC0wYjE5LTQ5M2MtYTI0Ny00Y2RiMDJhNDZjNjgiLCJyb2xlcyI6WyJBVURJVF9VU0VSIl0sInVzZXJfdHlwZSI6IkFVRElUX1VTRVIiLCJ1c2VyX3R5cGVfcmVmX2lkIjo1LCJhdWRpdF9wb3J0YWxfb25seSI6dHJ1ZSwiY29tcGFueV9yZWZfaWQiOjEsImV4cCI6OTk5OTk5OTk5OX0.sig';

test.describe('Enterprise Audit Management & Tax Compliance Portal E2E', () => {
  test('AUDIT_USER logs in to isolated Audit Portal, inspects service GST & TDS, and is blocked from operational routes', async ({
    page,
    baseURL,
  }) => {
    const resolvedBase = baseURL || 'http://127.0.0.1:4001';
    await page.route('**/api/v1/**', async (route) => {
      const url = route.request().url();

      if (url.includes('/audit-portal/auth/login')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 200,
            success: true,
            access_token: AUDIT_JWT,
            redirect_url: '/audit/dashboard',
            user: {
              public_id: 'aud11111-1111-1111-1111-111111111111',
              email: 'auditor@near4you.store',
              full_name: 'Statutory Auditor',
              role: 'AUDIT_USER',
              user_type: 'AUDIT_USER',
              user_type_ref_id: 5,
              company_ref_id: 1,
              company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
            },
          }),
        });
      }

      if (url.includes('/audit-portal/auth/me')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 200,
            success: true,
            user: {
              public_id: 'aud11111-1111-1111-1111-111111111111',
              email: 'auditor@near4you.store',
              full_name: 'Statutory Auditor',
              role: 'AUDIT_USER',
              is_audit_user: true,
              is_admin: false,
              company_ref_id: 1,
              company_name: 'SATHUS TECHNOLOGY PRIVATE LIMITED',
              gstin: '33AALCS4455F1Z5',
              domain_scope: 'audit.near4you.store',
              reporting_scope: 'FULL_COMPANY',
            },
            services: [
              { service_code: 'DMT', service_name: 'Domestic Money Transfer (DMT)', sac_code: '997159', gst_rate: 18 },
              { service_code: 'BBPS', service_name: 'BBPS Utility Bill Payments', sac_code: '997159', gst_rate: 18 },
            ],
          }),
        });
      }

      if (url.includes('/audit-portal/dashboard')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 200,
            success: true,
            financial_year: 'FY 2026-27',
            reporting_period: 'All Months (Full Financial Year)',
            data_freshness: new Date().toISOString(),
            kpis: {
              total_taxable_turnover: 12500.0,
              total_exempt_turnover: 500000.0,
              total_gst_collected: 2250.0,
              cgst: 1125.0,
              sgst: 1125.0,
              igst: 0.0,
              cess: 0.0,
              total_eligible_itc: 180.0,
              tds_deducted: 250.0,
              tds_deposited: 100.0,
              outstanding_tax_liabilities: 2220.0,
              unreconciled_transactions: 14,
              audit_discrepancies: 1,
            },
            status_indicators: { gst: 'PENDING', tds: 'PENDING', other_taxes: 'PENDING' },
            service_wise_comparison: [
              {
                service_code: 'DMT',
                service_name: 'Domestic Money Transfer (DMT)',
                sac_code: '997159',
                total_transactions: 10,
                gross_transaction_value: 500000,
                taxable_value: 12500,
                cgst: 1125,
                sgst: 1125,
                igst: 0,
                total_gst: 2250,
                tds_amount: 0,
                reconciliation_status: 'PENDING',
              },
            ],
          }),
        });
      }

      if (url.includes('/audit-portal/gst/service/DMT')) {
        return route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            code: 200,
            success: true,
            service: { service_code: 'DMT', service_name: 'Domestic Money Transfer (DMT)', sac_code: '997159' },
            financial_year: 'FY 2026-27',
            source_tables: ['dmt_transaction'],
            summary: {
              gross_transaction_value: 10000,
              taxable_value: 100,
              exempt_value: 10000,
              cgst: 9,
              sgst: 9,
              igst: 0,
              cess: 0,
              total_gst: 18,
              invoice_count: 1,
              successful_transactions: 1,
              reversed_transactions: 0,
              reconciliation_status: 'PENDING',
            },
            items: [
              {
                service_code: 'DMT',
                source_table: 'dmt_transaction',
                txn_ref: 'DMT-E2E-1',
                invoice_number: 'INV-DMT-E2E-1',
                txn_date: new Date().toISOString(),
                vendor_name: 'DMT Switch Partner',
                gstin: '33AALCS4455F1Z5',
                place_of_supply: 'State 33',
                status: 'SUCCESS',
                gross_amount: 10000,
                taxable_value: 100,
                exempt_value: 10000,
                cgst: 9,
                sgst: 9,
                igst: 0,
                total_gst: 18,
                reconciliation_status: 'PENDING',
              },
            ],
          }),
        });
      }

      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, success: true, items: [], summary: {} }) });
    });

    // 1. Login at dedicated Audit Portal login
    await page.goto(`${resolvedBase}/audit/login`, { waitUntil: 'domcontentloaded' });
    await page.getByPlaceholder('auditor@company.in').fill('auditor@near4you.store');
    await page.getByPlaceholder('Enter password').fill('AuditPassword!99');
    await page.getByRole('button', { name: /Sign In to Audit Portal/i }).click();

    await page.waitForURL('**/audit/dashboard**', { timeout: 20000 });
    await expect(page.getByText('Audit Executive Dashboard')).toBeVisible();
    await expect(page.getByText('READ-ONLY SOURCE')).toBeVisible();
    // Operational menus & Audit User Management must be hidden for AUDIT_USER
    expect(await page.getByText('Audit User Management').count()).toBe(0);
    expect(await page.getByText('Payment Gateways').count()).toBe(0);

    // 2. Direct access to unauthorized operational URLs must be denied & redirected to /audit/dashboard
    await page.goto(`${resolvedBase}/admin/dashboard`, { waitUntil: 'domcontentloaded' });
    await page.waitForURL('**/audit/dashboard**', { timeout: 15000 });
    await page.goto(`${resolvedBase}/financial-config/gst`, { waitUntil: 'domcontentloaded' });
    await page.waitForURL('**/audit/dashboard**', { timeout: 15000 });

    // 3. Independent service-wise GST page renders cleanly
    await page.getByRole('link', { name: 'Open Report' }).first().click();
    await page.waitForURL('**/audit/gst/services/DMT**', { timeout: 15000 });
    await expect(page.getByText('INV-DMT-E2E-1')).toBeVisible();
  });
});
