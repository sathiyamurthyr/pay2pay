import { test, expect } from '@playwright/test';

const TEST_CATALOG = {
  company_ref_id: 1,
  user_ref_id: 101,
  vendor_code: 'EARTHLYPATH',
  credentials_configured: true,
  wallet_balance: 25000,
  mpin_config: { mpin_enabled: false, mpin_locked: false, mpin_length: 4 },
  categories: [
    {
      category_ref_id: 1,
      service_ref_id: 1,
      category_code: 'ELECTRICITY',
      category_name: 'Electricity',
      service_code: 'ELECTRICITY_BILL',
      service_name: 'Electricity Bill Payment',
      description: 'State electricity boards & smart meters',
      supports_bill_fetch: true,
      supports_direct_pay: true,
      supports_plan_fetch: false,
      fetch_endpoint: '/BbpsBillFetch',
      pay_endpoint: '/BbpsBillPayment',
      direct_pay_endpoint: '/BbpsDirectPay',
      default_mode: 'FETCH_AND_PAY',
      icon_key: 'zap',
      is_enabled: true,
    },
    {
      category_ref_id: 2,
      service_ref_id: 2,
      category_code: 'INSURANCE',
      category_name: 'Life Insurance',
      service_code: 'INSURANCE_PREMIUM',
      service_name: 'Life Insurance Premium',
      description: 'LIC & Life insurers',
      supports_bill_fetch: true,
      supports_direct_pay: true,
      supports_plan_fetch: false,
      fetch_endpoint: '/InsuranceBillFetch',
      pay_endpoint: '/InsuranceBillPayment',
      direct_pay_endpoint: '/InsuranceDirectPay',
      default_mode: 'FETCH_AND_PAY',
      icon_key: 'shield',
      is_enabled: true,
    },
    {
      category_ref_id: 3,
      service_ref_id: 3,
      category_code: 'DTH',
      category_name: 'DTH Recharge',
      service_code: 'DTH_RECHARGE',
      service_name: 'DTH Recharge',
      description: 'Direct DTH recharge & plans',
      supports_bill_fetch: false,
      supports_direct_pay: true,
      supports_plan_fetch: true,
      fetch_endpoint: '/PlanFetchApi',
      pay_endpoint: '/DoRecharge',
      direct_pay_endpoint: '/DoRecharge',
      default_mode: 'DIRECT_RECHARGE',
      icon_key: 'tv',
      is_enabled: true,
    },
  ],
  billers: [
    {
      biller_ref_id: 38,
      category_code: 'ELECTRICITY',
      service_ref_id: 1,
      biller_id: '38',
      biller_name: 'Tamil Nadu Electricity Board (TNEB)',
      input_schema: {
        category_code: 'ELECTRICITY',
        operator_code: '38',
        operator_name: 'Tamil Nadu Electricity Board (TNEB)',
        supports_bill_fetch: true,
        supports_direct_pay: true,
        supports_plan_fetch: false,
        fetch_endpoint: '/BbpsBillFetch',
        pay_endpoint: '/BbpsBillPayment',
        direct_pay_endpoint: '/BbpsDirectPay',
        default_mode: 'FETCH_AND_PAY',
        fields: [
          { name: 'consumerNo', label: 'Consumer / Account / CA Number', type: 'text', required: true, min_length: 4, max_length: 30, placeholder: 'Enter consumer number' },
          { name: 'consumerMobileNo', label: 'Customer Mobile Number (for SMS Receipt)', type: 'mobile', required: true, min_length: 10, max_length: 10, pattern: '^[6-9]\\d{9}$', placeholder: '10-digit mobile' },
        ],
      },
    },
    {
      biller_ref_id: 119,
      category_code: 'INSURANCE',
      service_ref_id: 2,
      biller_id: '119',
      biller_name: 'Life Insurance Corporation of India (LIC)',
      input_schema: {
        category_code: 'INSURANCE',
        operator_code: '119',
        operator_name: 'Life Insurance Corporation of India (LIC)',
        supports_bill_fetch: true,
        supports_direct_pay: true,
        supports_plan_fetch: false,
        fetch_endpoint: '/InsuranceBillFetch',
        pay_endpoint: '/InsuranceBillPayment',
        direct_pay_endpoint: '/InsuranceDirectPay',
        default_mode: 'FETCH_AND_PAY',
        fields: [
          { name: 'consumerNo', label: 'Insurance Policy Number', type: 'text', required: true, min_length: 4, max_length: 30, placeholder: 'Enter policy number' },
          { name: 'dob', label: 'Policyholder Date of Birth', type: 'date', required: true },
          { name: 'consumerMobileNo', label: 'Registered Mobile Number', type: 'mobile', required: true, min_length: 10, max_length: 10, pattern: '^[6-9]\\d{9}$' },
          { name: 'email', label: 'Policyholder Email ID (Receipt & Pay Param2)', type: 'email', required: true },
        ],
      },
    },
    {
      biller_ref_id: 187,
      category_code: 'DTH',
      service_ref_id: 3,
      biller_id: '187',
      biller_name: 'Tata Play (Tata Sky)',
      input_schema: {
        category_code: 'DTH',
        operator_code: '187',
        operator_name: 'Tata Play (Tata Sky)',
        supports_bill_fetch: false,
        supports_direct_pay: true,
        supports_plan_fetch: true,
        fetch_endpoint: '/PlanFetchApi',
        pay_endpoint: '/DoRecharge',
        direct_pay_endpoint: '/DoRecharge',
        default_mode: 'DIRECT_RECHARGE',
        fields: [
          { name: 'consumerNo', label: 'DTH Subscriber / Viewing Card (VC) Number', type: 'text', required: true, min_length: 6, max_length: 20 },
          { name: 'directAmount', label: 'Recharge Amount (INR)', type: 'numeric', required: true, min_value: 10, max_value: 50000 },
        ],
      },
    },
  ],
  unsupported_categories: [
    { category_code: 'EDUCATION', category_name: 'Education', reason: 'No documented endpoints or operator codes in EarthlyPath API v1.0.' },
  ],
  circles: [{ circle_id: '20', circle_name: 'Tamil Nadu' }],
};

test.describe('Unified Utility Bill Payments E2E', () => {
  test('Retailer switches services dynamically, fetches live bill, confirms & pays, views receipt & report', async ({ page, baseURL }) => {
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

    let completedTxn: any = null;

    await page.route('**/api/v1/security/public-key**', async (route) => {
      await route.fulfill({ status: 404, json: { detail: 'No key in E2E mock' } });
    });
    await page.route('**/api/v1/company/branding**', async (route) => {
      await route.fulfill({ json: { company_ref_id: 1, company_name: 'Near4You', display_name: 'Near4You' } });
    });
    await page.route('**/api/v1/retailer/**', async (route) => {
      await route.fulfill({ json: { mainBalance: completedTxn ? 24500 : 25000, status: 'ACTIVE', approve_status: true, active_status: true, menus: [] } });
    });
    await page.route('**/api/v1/bbps/utility/catalog**', async (route) => {
      await route.fulfill({ json: { code: 200, success: true, ...TEST_CATALOG, wallet_balance: completedTxn ? 24500 : 25000 } });
    });
    await page.route('**/api/v1/bbps/utility/fetch-bill', async (route) => {
      await route.fulfill({
        json: {
          code: 200,
          success: true,
          bill: {
            bbps_transactions_ref_id: 1,
            public_id: 'pub-1',
            order_id: 'N4YUTL20261215001',
            company_ref_id: 1,
            user_ref_id: 101,
            user_type_ref_id: 2,
            vendor_code: 'EARTHLYPATH',
            category_name: 'Electricity',
            service_name: 'Electricity Bill Payment',
            biller_id: '38',
            biller_name: 'Tamil Nadu Electricity Board (TNEB)',
            masked_identifier: '0XXXXXXXX890',
            masked_mobile: 'XXXXXX1101',
            customer_name: 'KARTHIK R',
            fetch_ref_id: 'VAL-EB-001',
            bill_number: 'TNEB-8891',
            bill_date: '01-Dec-2026',
            due_date: '20-Dec-2026',
            outstanding_amount: 500,
            min_permissible_amount: 500,
            max_permissible_amount: 500,
            bill_amount: 500,
            service_charge: 0,
            gst_amount: 0,
            total_debit: 500,
            commission_amount: 0,
            late_charges: 0,
            payment_flow: 'FETCH_AND_PAY',
            bill_fetched_from_provider: true,
            available_wallet_balance: 25000,
            balance_after_debit: 24500,
            wallet_debit_status: 'NOT_STARTED',
            reversal_status: 'NONE',
            bbps_status: 'FETCHED',
          },
        },
      });
    });
    await page.route('**/api/v1/bbps/utility/pay', async (route) => {
      completedTxn = {
        bbps_transactions_ref_id: 1,
        public_id: 'pub-1',
        order_id: 'N4YUTL20261215001',
        company_ref_id: 1,
        company_name: 'Near4You',
        user_ref_id: 101,
        user_type_ref_id: 2,
        retailer_code: 'N4Y-101',
        retailer_name: 'Alpha Utilities',
        vendor_code: 'EARTHLYPATH',
        category_name: 'Electricity',
        service_name: 'Electricity Bill Payment',
        biller_id: '38',
        biller_name: 'Tamil Nadu Electricity Board (TNEB)',
        masked_identifier: '0XXXXXXXX890',
        masked_mobile: 'XXXXXX1101',
        customer_name: 'KARTHIK R',
        fetch_ref_id: 'VAL-EB-001',
        bill_number: 'TNEB-8891',
        bill_amount: 500,
        service_charge: 0,
        gst_amount: 0,
        total_debit: 500,
        commission_amount: 0,
        late_charges: 0,
        payment_flow: 'FETCH_AND_PAY',
        bill_fetched_from_provider: true,
        wallet_debit_status: 'SUCCESS',
        reversal_status: 'NONE',
        bbps_operator_id: 'OP123456',
        bbps_status: 'SUCCESS',
        status_message: 'Bill Paid Successfully..!',
        created_at: new Date().toISOString(),
      };
      await route.fulfill({ json: { code: 200, success: true, transaction: completedTxn } });
    });
    await page.route('**/api/v1/bbps/utility/transactions**', async (route) => {
      await route.fulfill({
        json: {
          code: 200,
          success: true,
          count: completedTxn ? 1 : 0,
          summary: {
            total_transactions: completedTxn ? 1 : 0,
            successful: completedTxn ? 1 : 0,
            failed: 0,
            pending: 0,
            reversed: 0,
            total_bill_amount: completedTxn ? 500 : 0,
            total_charges: 0,
            total_wallet_debit: completedTxn ? 500 : 0,
          },
          items: completedTxn ? [completedTxn] : [],
        },
      });
    });

    await page.goto(`${resolvedBase}/retailer/bbps`, { waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('heading', { name: 'Utility Bill Payments' })).toBeVisible();

    // Dynamic field switching test: Insurance shows DOB & Email
    await page.getByRole('button', { name: /Life Insurance/i }).click();
    await page.getByLabel('Select Utility Biller').selectOption('119');
    await expect(page.getByLabel(/Policyholder Date of Birth/i)).toBeVisible();
    await expect(page.getByLabel(/Policyholder Email ID/i)).toBeVisible();

    // Switch to DTH shows plan browse & Direct Recharge notice
    await page.getByRole('button', { name: /DTH Recharge/i }).click();
    await page.getByLabel('Select Utility Biller').selectOption('187');
    await expect(page.getByText(/Direct Recharge \/ Fixed-Amount workflow/i)).toBeVisible();

    // Switch back to Electricity, fetch bill, confirm & pay, inspect receipt & report
    await page.getByRole('button', { name: /Electricity/i }).click();
    await page.getByLabel('Select Utility Biller').selectOption('38');
    await page.getByLabel(/Consumer \/ Account/i).fill('0492819890');
    await page.getByLabel(/Customer Mobile Number/i).fill('9888811101');
    await page.getByRole('button', { name: 'Fetch Bill' }).click();

    await expect(page.getByText('KARTHIK R')).toBeVisible();
    await page.getByRole('button', { name: 'Proceed to Confirm & Pay' }).click();
    await expect(page.getByTestId('confirm-recharge-card')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Confirm Utility Payment' })).toBeVisible();
    await expect(page.getByTestId('confirm-recharge-card').getByText('01-Dec-2026')).toBeVisible();
    await expect(page.getByTestId('confirm-recharge-card').getByText('20-Dec-2026')).toBeVisible();

    // Confirm no separate CONFIRM & PAY button is rendered
    await expect(page.getByRole('button', { name: 'CONFIRM & PAY', exact: true })).toHaveCount(0);

    // Partial digits (1, 2, 3) trigger zero payment calls
    let payCalls = 0;
    let lastMpinPayload: string | undefined;
    await page.route('**/api/v1/bbps/utility/transactions/N4YUTL20261215001', async (route) => {
      await route.fulfill({ json: { code: 200, success: true, transaction: completedTxn } });
    });
    await page.unroute('**/api/v1/bbps/utility/pay');
    await page.route('**/api/v1/bbps/utility/pay', async (route) => {
      payCalls += 1;
      const post = route.request().postDataJSON();
      lastMpinPayload = post?.mpin;
      completedTxn = {
        bbps_transactions_ref_id: 1,
        public_id: 'pub-1',
        order_id: 'N4YUTL20261215001',
        company_ref_id: 1,
        company_name: 'Near4You',
        user_ref_id: 101,
        user_type_ref_id: 2,
        retailer_code: 'N4Y-101',
        retailer_name: 'Alpha Utilities',
        vendor_code: 'EARTHLYPATH',
        category_name: 'Electricity',
        service_name: 'Electricity Bill Payment',
        biller_id: '38',
        biller_name: 'Tamil Nadu Electricity Board (TNEB)',
        masked_identifier: '0XXXXXXXX890',
        masked_mobile: 'XXXXXX1101',
        customer_name: 'KARTHIK R',
        fetch_ref_id: 'VAL-EB-001',
        bill_number: 'TNEB-8891',
        bill_date: '01-Dec-2026',
        due_date: '20-Dec-2026',
        bill_amount: 500,
        service_charge: 0,
        gst_amount: 0,
        total_debit: 500,
        wallet_balance_before: 25000,
        wallet_balance_after: 24500,
        commission_amount: 0,
        late_charges: 0,
        payment_flow: 'FETCH_AND_PAY',
        bill_fetched_from_provider: true,
        wallet_debit_status: 'SUCCESS',
        reversal_status: 'NONE',
        bbps_operator_id: 'OP123456',
        bbps_status: 'SUCCESS',
        status_message: 'Bill Paid Successfully..!',
        created_at: new Date().toISOString(),
      };
      await route.fulfill({ json: { code: 200, success: true, transaction: completedTxn } });
    });

    await page.getByTestId('mpin-digit-0').pressSequentially('1');
    expect(payCalls).toBe(0);
    await page.getByTestId('mpin-digit-1').pressSequentially('2');
    expect(payCalls).toBe(0);
    await page.getByTestId('mpin-digit-2').pressSequentially('1');
    expect(payCalls).toBe(0);
    // 4th digit immediately triggers payment submission automatically without clicking another button
    await page.getByTestId('mpin-digit-3').pressSequentially('2');

    // Shared RechargeStatusModal displays verified outcome
    const statusModal = page.getByTestId('recharge-status-modal');
    await expect(statusModal).toBeVisible();
    await expect(statusModal.getByText('Utility Payment Successful')).toBeVisible();
    expect(payCalls).toBe(1);
    expect(lastMpinPayload).toBe('1212');
    await expect(statusModal.getByTestId('recharge-status-tid')).toHaveText('N4YUTL20261215001');

    // Verify MPIN and BBPS catalog application data never leaked/cached in localStorage / sessionStorage
    const storageDump = await page.evaluate(() => JSON.stringify({ ls: localStorage, ss: sessionStorage }));
    expect(storageDump).not.toContain('1212');
    expect(storageDump).not.toContain('sathus_bbps_dir');
    expect(storageDump).not.toContain('Tamil Nadu Electricity Board');
    expect(storageDump).not.toContain('input_schema');

    // Open shared Receipt Modal via Status Modal -> Print / PDF Download / Share
    await statusModal.getByRole('button', { name: 'View Receipt' }).click();
    const receiptCard = page.getByTestId('mobile-recharge-receipt-card');
    await expect(receiptCard).toBeVisible();
    await expect(receiptCard.getByText('UTILITY BILL PAYMENT RECEIPT')).toBeVisible();
    await expect(receiptCard.getByText('TNEB-8891')).toBeVisible();
    await expect(receiptCard.getByText('OP123456').first()).toBeVisible();
    await expect(receiptCard.getByTestId('receipt-share-btn')).toBeVisible();
    await expect(receiptCard.getByTestId('receipt-print-btn')).toBeVisible();
    await expect(receiptCard.getByTestId('receipt-download-pdf-btn')).toBeVisible();

    // Verify client-side PDF download triggers cleanly
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      receiptCard.getByTestId('receipt-download-pdf-btn').click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/Utility_Receipt_N4YUTL20261215001\.pdf$/);

    await page.getByRole('button', { name: 'Close receipt modal' }).click();

    // Switch to Utility Transaction Report tab, verify entry and open receipt from report row
    await page.getByRole('button', { name: 'Utility Transaction Report', exact: true }).click();
    await expect(page.getByText('N4YUTL20261215001').first()).toBeVisible();
    await expect(page.getByText('TNEB-8891').first()).toBeVisible();
    await page.getByRole('button', { name: 'Open Receipt' }).first().click();
    await expect(page.getByTestId('mobile-recharge-receipt-card')).toBeVisible();
    await expect(page.getByTestId('mobile-recharge-receipt-card').getByText('OP123456').first()).toBeVisible();
  });

  test('Auto-MPIN handles wrong PIN, fast typing guard, network timeout status check, and pending verification', async ({ page, baseURL }) => {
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

    await page.route('**/api/v1/security/public-key**', async (route) => {
      await route.fulfill({ status: 404, json: { detail: 'No key in E2E mock' } });
    });
    await page.route('**/api/v1/company/branding**', async (route) => {
      await route.fulfill({ json: { company_ref_id: 1, company_name: 'Near4You', display_name: 'Near4You' } });
    });
    await page.route('**/api/v1/retailer/**', async (route) => {
      await route.fulfill({ json: { mainBalance: 25000, status: 'ACTIVE', approve_status: true, active_status: true, menus: [] } });
    });
    await page.route('**/api/v1/bbps/utility/catalog**', async (route) => {
      await route.fulfill({ json: { code: 200, success: true, ...TEST_CATALOG, wallet_balance: 25000 } });
    });
    await page.route('**/api/v1/bbps/utility/transactions**', async (route) => {
      await route.fulfill({ json: { code: 200, success: true, count: 0, summary: {}, items: [] } });
    });

    const billPayload = {
      bbps_transactions_ref_id: 2,
      public_id: 'pub-2',
      order_id: 'N4YUTL20261215002',
      company_ref_id: 1,
      company_name: 'Near4You',
      user_ref_id: 101,
      user_type_ref_id: 2,
      vendor_code: 'EARTHLYPATH',
      category_name: 'Electricity',
      service_name: 'Electricity Bill Payment',
      biller_id: '38',
      biller_name: 'Tamil Nadu Electricity Board (TNEB)',
      masked_identifier: '0XXXXXXXX890',
      customer_name: 'KARTHIK R',
      bill_number: 'TNEB-8892',
      bill_amount: 500,
      service_charge: 0,
      gst_amount: 0,
      total_debit: 500,
      commission_amount: 0,
      late_charges: 0,
      payment_flow: 'FETCH_AND_PAY',
      bill_fetched_from_provider: true,
      available_wallet_balance: 25000,
      balance_after_debit: 24500,
      wallet_debit_status: 'NOT_STARTED',
      reversal_status: 'NONE',
      bbps_status: 'FETCHED',
    };

    await page.route('**/api/v1/bbps/utility/fetch-bill', async (route) => {
      await route.fulfill({ json: { code: 200, success: true, bill: billPayload } });
    });

    let payCalls = 0;
    let statusCalls = 0;
    await page.route('**/api/v1/bbps/utility/pay', async (route) => {
      payCalls += 1;
      const body = route.request().postDataJSON();
      if (body?.mpin === '0000') {
        return route.fulfill({ status: 400, json: { detail: 'Invalid MPIN. You have 4 attempts remaining.' } });
      }
      // Simulate processing latency + 504 timeout on first attempt of 1212 to test fast-typing guard & timeout status check
      await new Promise((r) => setTimeout(r, 200));
      return route.fulfill({ status: 504, json: { detail: 'Gateway timeout' } });
    });

    await page.route('**/api/v1/bbps/utility/status/N4YUTL20261215002', async (route) => {
      statusCalls += 1;
      await route.fulfill({
        json: {
          code: 200,
          success: true,
          transaction: {
            ...billPayload,
            bbps_status: statusCalls === 1 ? 'PENDING' : 'SUCCESS',
            wallet_debit_status: 'SUCCESS',
            bbps_operator_id: statusCalls === 1 ? undefined : 'OP-SETTLED-002',
            status_message: statusCalls === 1 ? 'Awaiting operator confirmation.' : 'Settled on status check.',
          },
        },
      });
    });

    await page.goto(`${resolvedBase}/retailer/bbps`, { waitUntil: 'domcontentloaded' });
    await page.getByLabel('Select Utility Biller').selectOption('38');
    await page.getByLabel(/Consumer \/ Account/i).fill('0492819890');
    await page.getByLabel(/Customer Mobile Number/i).fill('9888811101');
    await page.getByRole('button', { name: 'Fetch Bill' }).click();
    await expect(page.getByText('KARTHIK R')).toBeVisible();
    await page.getByRole('button', { name: 'Proceed to Confirm & Pay' }).click();

    // Case 6: Wrong MPIN -> shows safe backend error and clears segmented boxes for re-entry
    await page.getByTestId('mpin-digit-0').pressSequentially('0000', { delay: 15 });
    await expect(page.getByTestId('confirm-recharge-card').getByText(/Invalid MPIN\. You have 4 attempts remaining/i)).toBeVisible();
    await expect(page.getByTestId('mpin-digit-0')).toHaveValue('');
    await expect(page.getByTestId('mpin-digit-3')).toHaveValue('');
    expect(payCalls).toBe(1);

    // Case 5, 8, 9: Fast typing valid PIN with extra keystrokes triggers /pay ONLY ONCE, and on timeout checks status (Pending Verification) without duplicate debit or premature receipt
    await page.getByTestId('mpin-digit-0').pressSequentially('121299', { delay: 5 });
    const statusModal = page.getByTestId('recharge-status-modal');
    await expect(statusModal).toBeVisible();
    await expect(statusModal.getByText(/Pending Verification/i)).toBeVisible();
    await expect(statusModal.getByRole('button', { name: 'View Receipt' })).toHaveCount(0);
    expect(payCalls).toBe(2); // 1 for wrong PIN + 1 for valid PIN (no duplicate despite fast '99' extra keys)
    expect(statusCalls).toBe(1);

    // Clicking Check Final Status transitions PENDING -> SUCCESS cleanly and enables receipt access
    await statusModal.getByRole('button', { name: 'Check Final Status' }).click();
    await expect(statusModal.getByText('Utility Payment Successful')).toBeVisible();
    await expect(statusModal.getByRole('button', { name: 'View Receipt' })).toBeVisible();
    expect(payCalls).toBe(2);
    expect(statusCalls).toBe(2);
  });
});
