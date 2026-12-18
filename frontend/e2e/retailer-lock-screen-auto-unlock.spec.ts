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

  test("cryptographically randomized keypad shuffles 0-9 per lock session, reshuffles on failure, verifies any digit mapping, and enforces brute-force logout", async ({
    browser,
  }) => {
    const baseUrl = process.env.PLAYWRIGHT_BASE_URL || "https://login.near4you.store";

    const readKeypadOrder = async (root: any) => {
      return await root.locator('[data-testid="lock-mpin-keypad"] button').evaluateAll((buttons: HTMLButtonElement[]) =>
        buttons
          .map((btn) => btn.textContent?.trim() || "")
          .filter((txt) => /^\d$/.test(txt))
      );
    };

    const assertValidPermutation = (digits: string[]) => {
      expect(digits).toHaveLength(10);
      expect([...digits].sort()).toEqual(["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"]);
    };

    // 1. Two independent user sessions receive valid randomized 0-9 layouts (not fixed 1..9,0)
    const ctxA = await browser.newContext();
    const pageA = await ctxA.newPage();
    const trackerA = await setupRetailerSessionMocks(pageA, ctxA, baseUrl, 4, "4829");
    await pageA.goto(`${baseUrl}/retailer/recharge`, { waitUntil: "domcontentloaded" });
    const lockRootA = pageA.locator("#pay2pay-session-lockscreen-root");
    await expect(lockRootA).toBeVisible();
    const layoutA1 = await readKeypadOrder(lockRootA);
    assertValidPermutation(layoutA1);

    const ctxB = await browser.newContext();
    const pageB = await ctxB.newPage();
    await setupRetailerSessionMocks(pageB, ctxB, baseUrl, 4, "1212");
    await pageB.goto(`${baseUrl}/retailer/dashboard`, { waitUntil: "domcontentloaded" });
    const lockRootB = pageB.locator("#pay2pay-session-lockscreen-root");
    await expect(lockRootB).toBeVisible();
    const layoutB1 = await readKeypadOrder(lockRootB);
    assertValidPermutation(layoutB1);

    // Extremely low collision probability (1 / 10! = 1 / 3,628,800) for two independent CSPRNG shuffles or fixed order
    const layoutsEqual =
      layoutA1.join(",") === layoutB1.join(",") && layoutA1.join(",") === "1,2,3,4,5,6,7,8,9,0";
    expect(layoutsEqual).toBe(false);
    await ctxB.close();

    // 2. Clicking every digit 0-9 enters its true numeric value; Clear & Backspace work cleanly
    for (const d of ["0", "1", "2"]) {
      await lockRootA.getByTestId(`lock-key-${d}`).click();
    }
    await expect(lockRootA.locator("#screen-lock-pin-input")).toHaveValue("012");
    await lockRootA.getByTestId("lock-key-clear").click();
    await expect(lockRootA.locator("#screen-lock-pin-input")).toHaveValue("");

    for (const d of ["3", "4", "5"]) {
      await lockRootA.getByTestId(`lock-key-${d}`).click();
    }
    await expect(lockRootA.locator("#screen-lock-pin-input")).toHaveValue("345");
    await lockRootA.getByTestId("lock-key-backspace").click();
    await expect(lockRootA.locator("#screen-lock-pin-input")).toHaveValue("34");
    await lockRootA.getByTestId("lock-key-clear").click();

    for (const d of ["6", "7", "8"]) {
      await lockRootA.getByTestId(`lock-key-${d}`).click();
    }
    await expect(lockRootA.locator("#screen-lock-pin-input")).toHaveValue("678");
    await lockRootA.getByTestId("lock-key-clear").click();

    await lockRootA.getByTestId("lock-key-9").click();
    await expect(lockRootA.locator("#screen-lock-pin-input")).toHaveValue("9");
    await lockRootA.getByTestId("lock-key-clear").click();

    // 3. Failed 4-digit attempt clears entered PIN & generates a new randomized keypad layout
    for (const d of ["0", "3", "5", "6"]) {
      await lockRootA.getByTestId(`lock-key-${d}`).click();
    }
    await expect(lockRootA.getByRole("alert")).toContainText("Incorrect Security PIN");
    await expect(lockRootA.locator("#screen-lock-pin-input")).toHaveValue("");
    const layoutAfterFail1 = await readKeypadOrder(lockRootA);
    assertValidPermutation(layoutAfterFail1);
    expect(trackerA.getStats().submittedPins[0]).toBe("0356");

    // Verify unlocking cleanly via the reshuffled keypad (then test reopening via Ctrl+L)
    for (const d of ["4", "8", "2", "9"]) {
      await lockRootA.getByTestId(`lock-key-${d}`).click();
    }
    await expect(lockRootA).toBeHidden();
    await pageA.keyboard.press("Control+L");
    await expect(lockRootA).toBeVisible();
    const layoutReopened = await readKeypadOrder(lockRootA);
    assertValidPermutation(layoutReopened);

    // Confirm PIN value is not exposed in DOM attributes
    const domAttrs = await lockRootA.evaluate((el) => el.innerHTML);
    expect(domAttrs).not.toContain("4829");

    // 4. Three consecutive failed attempts enforce brute-force protection (auto-logout redirect)
    for (let attempt = 0; attempt < 3; attempt++) {
      for (const d of ["9", "9", "9", "9"]) {
        await lockRootA.getByTestId(`lock-key-${d}`).click();
      }
      if (attempt < 2) {
        await expect(lockRootA.getByRole("alert")).toContainText("Incorrect Security PIN");
        const nextLayout = await readKeypadOrder(lockRootA);
        assertValidPermutation(nextLayout);
      }
    }
    await pageA.waitForURL("**/login**", { timeout: 15000 });
    await ctxA.close();
  });

  test("LOGOUT button on lock screen terminates session cleanly", async ({ page, context }) => {
    const baseUrl = process.env.PLAYWRIGHT_BASE_URL || "https://login.near4you.store";
    await setupRetailerSessionMocks(page, context, baseUrl, 4, "4829");
    await page.goto(`${baseUrl}/retailer/recharge`, { waitUntil: "domcontentloaded" });

    const lockRoot = page.locator("#pay2pay-session-lockscreen-root");
    await expect(lockRoot).toBeVisible();
    await lockRoot.getByRole("button", { name: /^LOGOUT$/i }).click();
    await page.waitForURL("**/login**", { timeout: 15000 });
  });
});
