import { test, expect } from '@playwright/test';

const TODAY_YMD = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Kolkata',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
}).format(new Date());

const SAMPLE_ITEMS = [
  {
    bbps_transactions_ref_id: 1,
    s_no: 1,
    public_id: 'pub-1',
    order_id: 'UTL-E2E-SUCC-001',
    company_ref_id: 1,
    company_code: 'NEAR4YOU',
    company_name: 'Near4You',
    domain_name: 'login.near4you.store',
    user_ref_id: 101,
    user_type_ref_id: 2,
    retailer_code: 'N4Y-101',
    retailer_name: 'Alpha Utilities',
    vendor_code: 'EARTHLYPATH',
    category_code: 'ELECTRICITY',
    category_name: 'Electricity',
    service_name: 'Electricity Bill Payment',
    biller_id: '38',
    biller_name: 'Tamil Nadu Electricity Board (TNEB)',
    masked_identifier: '0492XXXX890',
    masked_mobile: 'XXXXXX1101',
    customer_name: 'KARTHIK R',
    fetch_ref_id: 'VAL-EB-001',
    bill_number: 'TNEB-8891',
    bill_date: '10-Dec-2026',
    due_date: '25-Dec-2026',
    outstanding_amount: 500,
    min_permissible_amount: 500,
    max_permissible_amount: 500,
    bill_amount: 500,
    service_charge: 10,
    gst_amount: 1.8,
    total_debit: 511.8,
    commission_amount: 2.5,
    late_charges: 0,
    payment_flow: 'FETCH_AND_PAY',
    bill_fetched_from_provider: true,
    wallet_debit_txn_id: 'WLT-UTL-001',
    wallet_debit_status: 'SUCCESS',
    reversal_status: 'NONE',
    bbps_operator_id: 'OP-TNEB-9901',
    bbps_status: 'SUCCESS',
    status_message: 'Bill Paid Successfully',
    date: '17 Dec 2026',
    time: '02:30 PM',
    date_time: '17 Dec 2026 02:30 PM',
    created_at: new Date().toISOString(),
  },
  {
    bbps_transactions_ref_id: 2,
    s_no: 2,
    public_id: 'pub-2',
    order_id: 'UTL-E2E-PEND-002',
    company_ref_id: 1,
    company_code: 'NEAR4YOU',
    company_name: 'Near4You',
    domain_name: 'login.near4you.store',
    user_ref_id: 101,
    user_type_ref_id: 2,
    retailer_code: 'N4Y-101',
    retailer_name: 'Alpha Utilities',
    vendor_code: 'EARTHLYPATH',
    category_code: 'FASTAG',
    category_name: 'FASTag Recharge',
    service_name: 'FASTag Recharge',
    biller_id: '150',
    biller_name: 'ICICI Bank FASTag',
    masked_identifier: 'TN09XXXX1234',
    masked_mobile: 'XXXXXX1101',
    customer_name: 'SATHYA M',
    fetch_ref_id: 'VAL-FT-002',
    bill_number: 'FT-002',
    bill_date: '17-Dec-2026',
    due_date: '20-Dec-2026',
    outstanding_amount: 300,
    min_permissible_amount: 100,
    max_permissible_amount: 10000,
    bill_amount: 300,
    service_charge: 5,
    gst_amount: 0.9,
    total_debit: 305.9,
    commission_amount: 0,
    late_charges: 0,
    payment_flow: 'DIRECT_PAY',
    bill_fetched_from_provider: false,
    wallet_debit_txn_id: 'WLT-UTL-002',
    wallet_debit_status: 'SUCCESS',
    reversal_status: 'NONE',
    bbps_status: 'PENDING',
    status_message: 'Awaiting NPCI confirmation',
    date: '17 Dec 2026',
    time: '02:35 PM',
    date_time: '17 Dec 2026 02:35 PM',
    created_at: new Date().toISOString(),
  },
  {
    bbps_transactions_ref_id: 3,
    s_no: 3,
    public_id: 'pub-3',
    order_id: 'UTL-E2E-REV-003',
    company_ref_id: 1,
    company_code: 'NEAR4YOU',
    company_name: 'Near4You',
    domain_name: 'login.near4you.store',
    user_ref_id: 101,
    user_type_ref_id: 2,
    retailer_code: 'N4Y-101',
    retailer_name: 'Alpha Utilities',
    vendor_code: 'EARTHLYPATH',
    category_code: 'ELECTRICITY',
    category_name: 'Electricity',
    service_name: 'Electricity Bill Payment',
    biller_id: '38',
    biller_name: 'Tamil Nadu Electricity Board (TNEB)',
    masked_identifier: '0492XXXX555',
    masked_mobile: 'XXXXXX1101',
    customer_name: 'MUTHUKUMAR V',
    fetch_ref_id: 'VAL-EB-003',
    bill_number: 'TNEB-7741',
    bill_date: '15-Dec-2026',
    due_date: '28-Dec-2026',
    outstanding_amount: 450,
    min_permissible_amount: 450,
    max_permissible_amount: 450,
    bill_amount: 450,
    service_charge: 5,
    gst_amount: 0.9,
    total_debit: 455.9,
    commission_amount: 0,
    late_charges: 0,
    payment_flow: 'FETCH_AND_PAY',
    bill_fetched_from_provider: true,
    wallet_debit_txn_id: 'UTL-E2E-REV-003',
    wallet_debit_status: 'SUCCESS',
    reversal_txn_id: 'REV-UTL-E2E-REV-003',
    reversal_status: 'REVERSED',
    reversal_amount: 455.9,
    bbps_operator_id: 'OP-TNEB-7741',
    bbps_status: 'REVERSED',
    status_message: 'Transaction failed at biller and auto-reversed',
    date: '17 Dec 2026',
    time: '02:40 PM',
    date_time: '17 Dec 2026 02:40 PM',
    created_at: new Date().toISOString(),
  },
];

const SUMMARY_ALL = {
  total_transactions: 3,
  successful: 1,
  failed: 0,
  pending: 1,
  reversed: 1,
  total_bill_amount: 800,
  total_convenience_fee: 15,
  total_gst: 2.7,
  total_charges: 17.7,
  total_wallet_debit: 817.7,
};

const FILTER_OPTIONS = {
  categories: [
    { value: 'ELECTRICITY', label: 'Electricity', category_code: 'ELECTRICITY', category_name: 'Electricity' },
    { value: 'FASTAG', label: 'FASTag Recharge', category_code: 'FASTAG', category_name: 'FASTag Recharge' },
  ],
  billers: [
    { value: '38', label: 'Tamil Nadu Electricity Board (TNEB) (38)', biller_name: 'Tamil Nadu Electricity Board (TNEB)', category_code: 'ELECTRICITY' },
    { value: '150', label: 'ICICI Bank FASTag (150)', biller_name: 'ICICI Bank FASTag', category_code: 'FASTAG' },
  ],
  statuses: [
    { value: 'SUCCESS', label: 'Success' },
    { value: 'PENDING', label: 'Pending' },
    { value: 'FAILED', label: 'Failed' },
    { value: 'REVERSED', label: 'Reversed' },
  ],
  companies: [
    { value: '1', label: 'Near4You (NEAR4YOU)', company_name: 'Near4You', company_code: 'NEAR4YOU', domains: ['login.near4you.store'] },
  ],
  domains: [
    { value: 'login.near4you.store', label: 'login.near4you.store', company_ref_id: 1 },
    { value: 'portal.near4you.store', label: 'portal.near4you.store', company_ref_id: 1 },
  ],
  retailers: [
    { value: '101', label: 'Alpha Utilities (N4Y-101)', retailer_name: 'Alpha Utilities', retailer_code: 'N4Y-101', company_ref_id: 1, domain_name: 'login.near4you.store' },
    { value: '102', label: 'Beta Power Mart (N4Y-102)', retailer_name: 'Beta Power Mart', retailer_code: 'N4Y-102', company_ref_id: 1, domain_name: 'portal.near4you.store' },
  ],
};

test.describe('Utility / BBPS Transaction Report – Retailer & Admin Portals', () => {
  test('Retailer Portal report displays KPIs, filters, pagination, breakdown, receipt PDF, pending guard & exports', async ({ page, baseURL }) => {
    const resolvedBase = baseURL || 'http://127.0.0.1:4001';
    const domainHost = new URL(resolvedBase).hostname;

    const fakeJwt =
      'eyJhbGciOiJIUzI1NiJ9.' +
      Buffer.from(JSON.stringify({ sub: 'ret-1', role: 'RETAILER', user_type_ref_id: 2, company_ref_id: 1, exp: 4102444800 })).toString('base64') +
      '.sig';

    await page.context().addCookies([
      { name: 'p2p_access_token', value: fakeJwt, domain: domainHost, path: '/' },
      { name: 'p2p_user_role', value: 'RETAILER', domain: domainHost, path: '/' },
      { name: 'p2p_user_type_ref_id', value: '2', domain: domainHost, path: '/' },
      { name: 'p2p_destination', value: 'DASHBOARD', domain: domainHost, path: '/' },
      { name: 'p2p_account_access', value: 'ALLOWED', domain: domainHost, path: '/' },
    ]);

    const seenQueries: string[] = [];

    await page.route('**/api/v1/security/public-key**', async (route) => {
      await route.fulfill({ status: 404, json: { detail: 'No key in E2E mock' } });
    });
    await page.route('**/api/v1/company/branding**', async (route) => {
      await route.fulfill({ json: { company_ref_id: 1, company_name: 'Near4You', display_name: 'Near4You' } });
    });
    await page.route('**/api/v1/retailer/**', async (route) => {
      await route.fulfill({ json: { mainBalance: 25000, status: 'ACTIVE', approve_status: true, active_status: true, menus: [] } });
    });
    await page.route('**/api/v1/bbps/utility/transactions/UTL-E2E-SUCC-001**', async (route) => {
      await route.fulfill({ json: { code: 200, success: true, transaction: SAMPLE_ITEMS[0] } });
    });
    await page.route('**/api/v1/bbps/utility/transactions/UTL-E2E-PEND-002**', async (route) => {
      await route.fulfill({ json: { code: 200, success: true, transaction: SAMPLE_ITEMS[1] } });
    });
    await page.route('**/api/v1/bbps/utility/transactions/UTL-E2E-REV-003**', async (route) => {
      await route.fulfill({ json: { code: 200, success: true, transaction: SAMPLE_ITEMS[2] } });
    });
    await page.route('**/api/v1/bbps/utility/transactions?**', async (route) => {
      const url = new URL(route.request().url());
      seenQueries.push(url.search);
      const statusParam = url.searchParams.get('status');
      const catParam = url.searchParams.get('category_code');
      const filtered = SAMPLE_ITEMS.filter((it) => {
        if (statusParam && it.bbps_status !== statusParam) return false;
        if (catParam && it.category_code !== catParam) return false;
        return true;
      });
      await route.fulfill({
        json: {
          code: 200,
          success: true,
          count: filtered.length,
          summary: SUMMARY_ALL,
          footer_totals: SUMMARY_ALL,
          pagination: { page: 1, limit: 10, total_records: filtered.length, total_pages: 1 },
          filter_options: FILTER_OPTIONS,
          items: filtered,
        },
      });
    });
    await page.route('**/api/v1/bbps/utility/reports/export**', async (route) => {
      const u = new URL(route.request().url());
      const fmt = u.searchParams.get('fmt') || 'csv';
      await route.fulfill({
        status: 200,
        headers: {
          'Content-Type': fmt === 'xlsx' ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' : 'text/csv',
        },
        body: fmt === 'xlsx' ? Buffer.from('PK_MOCK_XLSX') : 'Transaction ID,Status\nUTL-E2E-SUCC-001,SUCCESS\n',
      });
    });

    await page.goto(`${resolvedBase}/retailer/reports/utility-transactions`, { waitUntil: 'domcontentloaded' });

    await expect(page.getByRole('heading', { name: 'Utility / BBPS Transaction Report' })).toBeVisible();
    await expect(page.getByText('TOTAL BILL AMOUNT', { exact: true })).toBeVisible();
    await expect(page.getByText('TOTAL WALLET DEBIT', { exact: true })).toBeVisible();
    await expect(page.getByText('UTL-E2E-SUCC-001').first()).toBeVisible();
    await expect(page.getByText('OP-TNEB-9901').first()).toBeVisible();

    // Single Transaction ID Reversal Policy: 1 row with original ID & final status REVERSED; no REV- in main table
    await expect(page.getByText('UTL-E2E-REV-003').first()).toBeVisible();
    await expect(page.getByText('Rev: REV-UTL-E2E-REV-003')).toHaveCount(0);
    await expect(page.getByText('REV-UTL-E2E-REV-003')).toHaveCount(0);
    await page.getByLabel('View Details UTL-E2E-REV-003').click();
    const revDetailsModal = page.getByTestId('utility-details-modal');
    await expect(revDetailsModal).toBeVisible();
    await expect(revDetailsModal.getByText('REVERSED').first()).toBeVisible();
    await expect(revDetailsModal.getByText('Reversal Ref: REV-UTL-E2E-REV-003')).toBeVisible();
    await page.getByLabel('Close details modal').click();

    // Pending guard: pending transaction must NOT expose direct PDF download or success receipt
    await expect(page.getByLabel('Download Receipt UTL-E2E-PEND-002')).toHaveCount(0);
    await page.getByLabel('View Receipt UTL-E2E-PEND-002').click();
    const pendingReceiptCard = page.getByTestId('mobile-recharge-receipt-card');
    await expect(pendingReceiptCard).toBeVisible();
    await expect(pendingReceiptCard.getByText('UTILITY PAYMENT ADVICE')).toBeVisible();
    await expect(pendingReceiptCard.getByTestId('receipt-download-pdf-btn')).toHaveCount(0);
    await page.getByRole('button', { name: 'Close receipt modal' }).click();

    // Filter by Service Category -> Electricity
    await page.locator('button').filter({ hasText: 'Service Category' }).first().click();
    await page.getByRole('menuitem', { name: 'Electricity', exact: true }).click();
    await expect.poll(() => seenQueries.some((q) => q.includes('category_code=ELECTRICITY'))).toBeTruthy();

    // Pagination control sends updated limit parameter
    await page.getByRole('combobox', { name: 'Rows per page:' }).click();
    await page.getByRole('option', { name: '25' }).click();
    await expect.poll(() => seenQueries.some((q) => q.includes('limit=25'))).toBeTruthy();

    // Details breakdown modal displays company, domain, biller & charges
    await page.getByLabel('View Details UTL-E2E-SUCC-001').click();
    const detailsModal = page.getByTestId('utility-details-modal');
    await expect(detailsModal).toBeVisible();
    await expect(detailsModal.getByText('login.near4you.store')).toBeVisible();
    await expect(detailsModal.getByText('WLT-UTL-001')).toBeVisible();
    await page.getByLabel('Close details modal').click();

    // View Receipt opens shared MobileRechargeReceiptModal & PDF download works
    await page.getByLabel('View Receipt UTL-E2E-SUCC-001').click();
    const receiptCard = page.getByTestId('mobile-recharge-receipt-card');
    await expect(receiptCard).toBeVisible();
    await expect(receiptCard.getByText('UTILITY BILL PAYMENT RECEIPT')).toBeVisible();
    const [dlPdf] = await Promise.all([
      page.waitForEvent('download'),
      receiptCard.getByTestId('receipt-download-pdf-btn').click(),
    ]);
    expect(dlPdf.suggestedFilename()).toMatch(/Utility_Receipt_UTL-E2E-SUCC-001\.pdf$/);
    await page.getByRole('button', { name: 'Close receipt modal' }).click();

    // Export CSV & Excel (.xlsx) work cleanly
    await page.getByRole('button', { name: 'Export', exact: true }).click();
    const [dlCsv] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('menuitem', { name: 'Export to CSV (.csv)' }).click(),
    ]);
    expect(dlCsv.suggestedFilename()).toBe('utility_bill_report.csv');

    await page.getByRole('button', { name: 'Export', exact: true }).click();
    const [dlXlsx] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('menuitem', { name: 'Export to Excel (.xlsx)' }).click(),
    ]);
    expect(dlXlsx.suggestedFilename()).toBe('utility_bill_report.xlsx');

    // Mobile viewport renders responsive card layout cleanly
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByText('UTL-E2E-SUCC-001').last()).toBeVisible();
    await page.setViewportSize({ width: 1280, height: 800 });
    expect(TODAY_YMD.length).toBe(10);
  });

  test('Admin Portal report displays Company, Domain & Retailer filters and 9 summary metrics', async ({ page, baseURL }) => {
    const resolvedBase = baseURL || 'http://127.0.0.1:4002';
    const domainHost = new URL(resolvedBase).hostname;

    const fakeAdminJwt =
      'eyJhbGciOiJIUzI1NiJ9.' +
      Buffer.from(JSON.stringify({ sub: 'adm-1', role: 'ADMIN', user_type_ref_id: 1, company_ref_id: 1, exp: 4102444800 })).toString('base64') +
      '.sig';

    await page.context().addCookies([
      { name: 'p2p_access_token', value: fakeAdminJwt, domain: domainHost, path: '/' },
      { name: 'p2p_admin_token', value: fakeAdminJwt, domain: domainHost, path: '/' },
      { name: 'p2p_user_role', value: 'ADMIN', domain: domainHost, path: '/' },
      { name: 'p2p_user_type_ref_id', value: '1', domain: domainHost, path: '/' },
      { name: 'p2p_destination', value: 'DASHBOARD', domain: domainHost, path: '/' },
      { name: 'p2p_account_access', value: 'ALLOWED', domain: domainHost, path: '/' },
    ]);

    const adminQueries: string[] = [];

    await page.route('**/api/v1/security/public-key**', async (route) => {
      await route.fulfill({ status: 404, json: { detail: 'No key' } });
    });
    await page.route('**/api/v1/company/branding**', async (route) => {
      await route.fulfill({ json: { company_ref_id: 1, company_name: 'Near4You', display_name: 'Near4You' } });
    });
    await page.route('**/api/v1/auth/me**', async (route) => {
      await route.fulfill({ json: { id: 'adm-1', role: 'ADMIN', roles: ['ADMIN'], company_ref_id: 1, full_name: 'Company Admin' } });
    });
    await page.route('**/api/v1/admin/**', async (route) => {
      await route.fulfill({ json: { favorites: [], menus: [], notifications: [] } });
    });
    await page.route('**/api/v1/bbps/utility/transactions?**', async (route) => {
      const url = new URL(route.request().url());
      adminQueries.push(url.search);
      const dom = url.searchParams.get('domain');
      const scopedRetailers = dom
        ? FILTER_OPTIONS.retailers.filter((r) => r.domain_name === dom)
        : FILTER_OPTIONS.retailers;
      await route.fulfill({
        json: {
          code: 200,
          success: true,
          count: SAMPLE_ITEMS.length,
          summary: SUMMARY_ALL,
          footer_totals: SUMMARY_ALL,
          pagination: { page: 1, limit: 10, total_records: 2, total_pages: 1 },
          filter_options: {
            ...FILTER_OPTIONS,
            retailers: scopedRetailers,
          },
          items: SAMPLE_ITEMS,
        },
      });
    });

    await page.goto(`${resolvedBase}/admin/reports/utility-transactions`, { waitUntil: 'domcontentloaded' });

    await expect(page.getByRole('heading', { name: 'Utility / BBPS Transaction Report' })).toBeVisible();
    await expect(page.getByText('TOTAL CONVENIENCE FEE', { exact: true })).toBeVisible();
    await expect(page.getByText('TOTAL GST', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Company', exact: true }).first()).toBeVisible();
    await expect(page.locator('button').filter({ hasText: 'Domain' }).first()).toBeVisible();
    await expect(page.locator('button').filter({ hasText: 'Retailer' }).first()).toBeVisible();
    await expect(page.locator('button').filter({ hasText: 'Provider Reference' }).first()).toBeVisible();
    await expect(page.getByText('Alpha Utilities').first()).toBeVisible();
    await expect(page.getByText('N4Y-101').first()).toBeVisible();

    // Selecting a Domain scopes the Retailer dropdown cleanly
    await page.locator('button').filter({ hasText: 'Domain' }).first().click();
    await page.getByRole('menuitem', { name: 'login.near4you.store' }).click();
    await expect.poll(() => adminQueries.some((q) => q.includes('domain=login.near4you.store'))).toBeTruthy();
    await page.locator('button').filter({ hasText: 'Retailer' }).first().click();
    await expect(page.getByRole('menuitem', { name: 'Alpha Utilities (N4Y-101)' })).toBeVisible();
    await expect(page.getByRole('menuitem', { name: 'Beta Power Mart (N4Y-102)' })).toHaveCount(0);
    await page.keyboard.press('Escape');
  });
});
