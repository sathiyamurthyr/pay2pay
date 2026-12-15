import { test, expect } from "@playwright/test";

function makeRetailerJwt() {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString("base64url");
  const payload = Buffer.from(
    JSON.stringify({
      sub: "11111111-1111-1111-1111-111111111111",
      role: "RETAILER",
      user_type: "RETAILER",
      user_type_ref_id: 2,
      company_ref_id: 1,
      retailer_ref_id: 101,
      retailer_code: "N4U-R101",
      exp: Math.floor(Date.now() / 1000) + 3600,
    })
  ).toString("base64url");
  return `${header}.${payload}.sig`;
}

async function setupRetailerSessionMocks(page: any, context: any, baseUrl: string, mpinLength: 4 | 6, expectedPin: string) {
  const jwt = makeRetailerJwt();
  await context.addCookies([
    { name: "p2p_retailer_token", value: jwt, url: baseUrl },
    { name: "p2p_access_token", value: jwt, url: baseUrl },
    { name: "p2p_user_role", value: "RETAILER", url: baseUrl },
    { name: "p2p_user_type_ref_id", value: "2", url: baseUrl },
    { name: "p2p_remember_session", value: "true", url: baseUrl },
    { name: "p2p_account_access", value: "ALLOWED", url: baseUrl },
    { name: "p2p_destination", value: "DASHBOARD", url: baseUrl },
  ]);

  await page.addInitScript((token: string) => {
    const fakeUser = {
      id: "11111111-1111-1111-1111-111111111111",
      user_ref_id: 101,
      user_type_ref_id: 2,
      company_ref_id: 1,
      company_name: "Near4You",
      retailer_code: "N4U-R101",
      role: "RETAILER",
      user_type: "RETAILER",
      name: "Ramesh Kumar",
    };
    localStorage.setItem("p2p_retailer_token", token);
    localStorage.setItem("p2p_access_token", token);
    localStorage.setItem("p2p_user_role", "RETAILER");
    localStorage.setItem("p2p_user_type_ref_id", "2");
    localStorage.setItem("p2p_remember_session", "true");
    localStorage.setItem("p2p_retailer_user", JSON.stringify(fakeUser));
    localStorage.setItem("pay2pay_user_data", JSON.stringify(fakeUser));
    localStorage.setItem("token", token);
    localStorage.setItem("user", JSON.stringify(fakeUser));
    localStorage.setItem("p2p_session_locked", "true");
    localStorage.setItem("p2p_session_locked_at", String(Date.now() - 12000));
  }, jwt);

  let verifyCallCount = 0;
  const submittedPins: string[] = [];
  let lockedState = true;

  // Register catch-all first so specific mocks registered below take precedence (Playwright LIFO order)
  await page.route("**/api/v1/**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ success: true, data: {} }),
    });
  });

  await page.route("**/api/v1/auth/me**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: "11111111-1111-1111-1111-111111111111",
        user_ref_id: 101,
        user_type_ref_id: 2,
        company_ref_id: 1,
        company_name: "Near4You",
        retailer_code: "N4U-R101",
        role: "RETAILER",
        user_type: "RETAILER",
      }),
    });
  });

  await page.route("**/api/v1/company/branding**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        data: { company_code: "NEAR4YOU", display_name: "Near4You", primary_colour: "#A20A3A" },
      }),
    });
  });

  await page.route("**/api/v1/session/status**", async (route: any) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        success: true,
        is_locked: lockedState,
        status: lockedState ? "LOCKED" : "ACTIVE",
        mpin_locked: lockedState,
        mpin_length: mpinLength,
      }),
    });
  });

  await page.route("**/api/v1/auth/verify-pin**", async (route: any) => {
    verifyCallCount += 1;
    const body = route.request().postDataJSON();
    const received = String(body?.pin || body?.mpin || "");
    submittedPins.push(received);

    // Small delay so Playwright can observe the loading indicator & disabled input lock
    await new Promise((r) => setTimeout(r, 250));

    if (received === expectedPin) {
      lockedState = false;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          success: true,
          unlocked: true,
          status: "UNLOCKED",
          message: "Session unlocked successfully.",
        }),
      });
      return;
    }

    await route.fulfill({
      status: 400,
      contentType: "application/json",
      body: JSON.stringify({
        detail: `Incorrect Security PIN. Please enter your valid ${mpinLength}-digit PIN.`,
      }),
    });
  });

  await page.route("**/api/v1/retailer/**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true, data: {} }) });
  });

  await page.route("**/api/v1/users/me/security-settings**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ auto_lock_enabled: true }) });
  });

  await page.route("**/api/v1/compliance/audit-logs**", async (route: any) => {
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ success: true }) });
  });

  return {
    getStats: () => ({ verifyCallCount, submittedPins }),
  };
}

test.describe("Retailer Lock Screen Automatic MPIN Unlock", () => {
  test("auto-verifies on 4th digit without Unlock button, blocks input during verify, clears incorrect MPIN, and restores previous screen on valid MPIN", async ({
    page,
    context,
  }) => {
    const baseUrl = process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3100";
    const tracker = await setupRetailerSessionMocks(page, context, baseUrl, 4, "4829");

    await page.goto(`${baseUrl}/retailer/recharge`, { waitUntil: "domcontentloaded" });

    const lockRoot = page.locator("#pay2pay-session-lockscreen-root");
    await expect(lockRoot).toBeVisible();
    await expect(lockRoot.getByText("Workstation Locked")).toBeVisible();
    await expect(lockRoot.getByText(/4-digit MPIN/i)).toBeVisible();

    // No Unlock / Submit button present
    await expect(lockRoot.getByRole("button", { name: /unlock|submit/i })).toHaveCount(0);
    await expect(lockRoot.locator('[data-testid="lock-pin-dots"] > div')).toHaveCount(4);

    // Keypad backspace & clear actions
    await lockRoot.getByTestId("lock-key-1").click();
    await lockRoot.getByTestId("lock-key-2").click();
    await lockRoot.getByTestId("lock-key-backspace").click();
    await expect(lockRoot.locator("#screen-lock-pin-input")).toHaveValue("1");
    await lockRoot.getByTestId("lock-key-clear").click();
    await expect(lockRoot.locator("#screen-lock-pin-input")).toHaveValue("");

    // Incorrect 4-digit PIN triggers auto-verify ONCE -> error shown -> input cleared
    await lockRoot.getByTestId("lock-key-9").click();
    await lockRoot.getByTestId("lock-key-9").click();
    await lockRoot.getByTestId("lock-key-9").click();
    await lockRoot.getByTestId("lock-key-9").click();

    await expect(lockRoot.getByText("Verifying MPIN...")).toBeVisible();
    await expect(lockRoot.locator("#screen-lock-pin-input")).toBeDisabled();

    await expect(lockRoot.getByRole("alert")).toContainText("Incorrect Security PIN");
    await expect(lockRoot.locator("#screen-lock-pin-input")).toHaveValue("");
    await expect(lockRoot).toBeVisible();
    expect(tracker.getStats().verifyCallCount).toBe(1);

    // Valid 4-digit PIN via keypad -> unlocks automatically with zero extra click, preserves route & clears MPIN from storage
    await lockRoot.getByTestId("lock-key-4").click();
    await lockRoot.getByTestId("lock-key-8").click();
    await lockRoot.getByTestId("lock-key-2").click();
    await lockRoot.getByTestId("lock-key-9").click();
    // Try pressing an extra digit immediately while verifying -> must not trigger a 3rd request
    await lockRoot.locator("#screen-lock-pin-input").press("Enter").catch(() => {});

    await expect(lockRoot).toBeHidden();
    expect(tracker.getStats().verifyCallCount).toBe(2);
    expect(tracker.getStats().submittedPins).toEqual(["9999", "4829"]);
    expect(page.url()).toContain("/retailer/recharge");

    const storageDump = await page.evaluate(() => ({
      ls: JSON.stringify(localStorage),
      ss: JSON.stringify(sessionStorage),
    }));
    expect(storageDump.ls).not.toContain("4829");
    expect(storageDump.ss).not.toContain("4829");
    expect(page.url()).not.toContain("4829");
  });

  test("supports configured 6-digit MPIN automatically on 6th digit", async ({ page, context }) => {
    const baseUrl = process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3100";
    const tracker = await setupRetailerSessionMocks(page, context, baseUrl, 6, "654321");

    await page.goto(`${baseUrl}/retailer/dashboard`, { waitUntil: "domcontentloaded" });

    const lockRoot = page.locator("#pay2pay-session-lockscreen-root");
    await expect(lockRoot).toBeVisible();
    await expect(lockRoot.locator('[data-testid="lock-pin-dots"] > div')).toHaveCount(6);
    await expect(lockRoot.getByText(/6-digit MPIN/i)).toBeVisible();

    const pinInput = lockRoot.locator("#screen-lock-pin-input");
    await pinInput.fill("6543");
    // 4 digits must NOT trigger verification when 6 digits are configured
    await page.waitForTimeout(150);
    expect(tracker.getStats().verifyCallCount).toBe(0);

    // Entering remaining digits completes 6 digits and unlocks automatically once
    await lockRoot.getByTestId("lock-key-2").click();
    await lockRoot.getByTestId("lock-key-1").click();

    await expect(lockRoot).toBeHidden();
    expect(tracker.getStats().verifyCallCount).toBe(1);
    expect(tracker.getStats().submittedPins).toEqual(["654321"]);
    expect(page.url()).toContain("/retailer/dashboard");
  });
});
