import { expect, test, type Page } from "@playwright/test";

const API_URL = process.env.E2E_API_URL || "http://localhost:8000";

function buildFocusCsv(orgLabel: string): string {
  const header = [
    "BillingAccountId",
    "BillingAccountName",
    "SubAccountId",
    "SubAccountName",
    "ProviderName",
    "PublisherName",
    "ServiceName",
    "ServiceCategory",
    "ResourceId",
    "ResourceName",
    "RegionId",
    "BillingCurrency",
    "BillingPeriodStart",
    "BillingPeriodEnd",
    "ChargePeriodStart",
    "ChargePeriodEnd",
    "ChargeCategory",
    "BilledCost",
    "EffectiveCost",
    "PricingQuantity",
    "PricingUnit",
    "Tags",
  ].join(",");

  const rows: string[] = [];
  const baseDate = new Date();
  baseDate.setUTCHours(0, 0, 0, 0);
  // Seed 20 days so intelligence & forecasting thresholds also work smoothly on imported org
  for (let offset = 20; offset >= 1; offset--) {
    const d = new Date(baseDate.getTime() - offset * 86_400_000);
    const next = new Date(d.getTime() + 86_400_000);
    const monthStart = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1));
    const nextMonth = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1));
    const cost = offset === 1 ? "420.00" : "120.00";
    rows.push(
      [
        "111122223333",
        orgLabel,
        "444455556666",
        "e2e-prod",
        "AWS",
        "Amazon Web Services",
        "AmazonEC2",
        "Compute",
        "i-e2eprod001",
        "e2e-api-node",
        "us-east-1",
        "USD",
        monthStart.toISOString(),
        nextMonth.toISOString(),
        d.toISOString(),
        next.toISOString(),
        "Usage",
        cost,
        (Number(cost) * 0.9).toFixed(2),
        "24",
        "Hours",
        '"{""env"":""prod"",""cost_center"":""Engineering""}"',
      ].join(",")
    );
  }
  return [header, ...rows].join("\n");
}

async function assertNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => {
    return document.documentElement.scrollWidth - window.innerWidth;
  });
  expect(overflow).toBeLessThanOrEqual(2);
}

test.describe("CLOUDPULSE Stage 8 — Full Product, Auth, Demo & Responsive E2E", () => {
  test("Landing page communicates product positioning and dual entry paths", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");

    await expect(
      page.getByRole("heading", { name: /CLOUDPULSE — Cloud Cost Intelligence/i })
    ).toBeVisible();
    await expect(page.getByText(/OBSERVE/i).first()).toBeVisible();
    await expect(page.getByTestId("landing-explore-demo")).toBeVisible();
    await expect(page.getByTestId("landing-get-started")).toBeVisible();
    await assertNoHorizontalOverflow(page);
  });

  test("Journey C & D: Explore Demo catalog, 3 synthetic workspaces, all 7 modules, simulator & API isolation", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/");
    await page.getByTestId("landing-explore-demo").click();
    await expect(page).toHaveURL(/\/demo/);

    // Verify 3 synthetic demo workspaces are presented
    await expect(page.getByTestId("demo-card-startup-aws")).toBeVisible();
    await expect(page.getByTestId("demo-card-enterprise-multicloud")).toBeVisible();
    await expect(page.getByTestId("demo-card-ai-gpu-infra")).toBeVisible();

    // Launch Enterprise Multi-Cloud Demo Workspace
    await page.getByTestId("launch-demo-enterprise-multicloud").click();
    await expect(page).toHaveURL(/\/overview/);

    // Clear synthetic indicator & read-only protections in UI
    await expect(page.getByTestId("demo-mode-banner")).toBeVisible();
    await expect(page.locator("#org-switcher option:checked")).toContainText("Meridian Global Retail");

    // Overview: rendered KPI & charts, no scan/import mutation buttons in Demo Mode
    await expect(page.getByRole("button", { name: /Run Intelligence Scan/i })).toHaveCount(0);
    await expect(page.locator("canvas").first()).toBeVisible();

    // Cloud Explorer
    await page.getByRole("link", { name: "Cloud Explorer" }).click();
    await expect(page).toHaveURL(/\/explorer/);
    await expect(page.getByText(/AmazonEC2|Compute Engine|Virtual Machines/i).first()).toBeVisible();

    // Waste Intelligence
    await page.getByRole("link", { name: "Waste Intelligence" }).click();
    await expect(page).toHaveURL(/\/waste/);
    await expect(page.getByRole("button", { name: /Run Detection Scan/i })).toHaveCount(0);
    await expect(page.getByText("Optimization Evidence Cards")).toBeVisible();

    // Cost Forecasting & Budget Intelligence
    await page.getByRole("link", { name: "Forecasting" }).click();
    await expect(page).toHaveURL(/\/forecasting/);
    await expect(page.getByText("Pre-computed (Read-Only Demo)")).toBeVisible();
    await expect(page.locator("canvas").first()).toBeVisible();
    await page.getByRole("button", { name: /Budgets & Alerts/i }).click();
    await expect(page.getByText(/Monthly|Quarterly|Utilization/i).first()).toBeVisible();

    // Optimization Studio & Live What-If Scenario Simulator
    await page.getByRole("link", { name: "Optimization Studio" }).click();
    await expect(page).toHaveURL(/\/optimization/);
    await expect(page.getByRole("button", { name: /Run Optimization Scan/i })).toHaveCount(0);
    await page.getByRole("button", { name: /Scenario Simulator/i }).click();
    await expect(page.getByRole("button", { name: "Save" })).toHaveCount(0);
    await page.getByRole("button", { name: /Run What-If Simulation/i }).click();
    await expect(page.getByText(/Baseline Run-Rate \(Immutable\)/i)).toBeVisible();
    await expect(page.locator("canvas").first()).toBeVisible();

    // Savings Ledger inspection
    await page.getByRole("link", { name: "Savings Ledger" }).click();
    await expect(page).toHaveURL(/\/savings-ledger/);
    await expect(page.getByText(/Verified Realized To Date/i)).toBeVisible();
    await page.getByRole("button", { name: /Inspect/i }).first().click();
    await expect(page.getByText(/Counterfactual Verification Audit/i)).toBeVisible();

    // Journey D: HttpOnly cookie & CSRF security enforcement against Demo session
    const localTokens = await page.evaluate(() => ({
      access: window.localStorage.getItem("cp_access_token"),
      refresh: window.localStorage.getItem("cp_refresh_token"),
    }));
    expect(localTokens.access).toBeNull();
    expect(localTokens.refresh).toBeNull();

    const cookies = await page.context().cookies();
    const accessCookie = cookies.find((c) => c.name === "cp_access");
    const refreshCookie = cookies.find((c) => c.name === "cp_refresh");
    const csrfCookie = cookies.find((c) => c.name === "cp_csrf");
    expect(accessCookie?.httpOnly).toBe(true);
    expect(accessCookie?.sameSite).toBe("Lax");
    expect(refreshCookie).toBeUndefined();
    expect(csrfCookie?.value?.length).toBeGreaterThanOrEqual(32);

    const activeOrgId = await page.evaluate(() => {
      const s = document.querySelector("#org-switcher") as HTMLSelectElement | null;
      return s?.value || "";
    });
    expect(activeOrgId).toBeTruthy();

    // Missing CSRF header on BFF mutation must return 403 CSRF_VALIDATION_FAILED
    const csrfBlocked = await page.evaluate(async (oid) => {
      const r = await fetch("/api/bff/v1/connections", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-Organization-Id": oid },
        body: JSON.stringify({
          provider_key: "aws",
          display_name: "CSRF Probe",
          auth_mode: "upload_only",
        }),
      });
      return r.status;
    }, activeOrgId);
    expect(csrfBlocked).toBe(403);

    // Mutating endpoints with valid CSRF token still return 403 from backend for demo sessions
    const mutateStatus = await page.evaluate(
      async ({ oid, csrf }) => {
        const r = await fetch("/api/bff/v1/connections", {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-Organization-Id": oid,
            "X-CSRF-Token": csrf,
          },
          body: JSON.stringify({
            provider_key: "aws",
            display_name: "Demo Intrusion",
            auth_mode: "aws_iam_role",
            credentials: { role_arn: "arn:aws:iam::123456789012:role/test" },
          }),
        });
        return r.status;
      },
      { oid: activeOrgId, csrf: csrfCookie?.value || "" }
    );
    expect(mutateStatus).toBe(403);

    // Cross-tenant non-demo org must return 403
    const crossTenantStatus = await page.evaluate(async () => {
      const r = await fetch("/api/bff/v1/analytics/summary", {
        credentials: "same-origin",
        headers: { "X-Organization-Id": "00000000-0000-0000-0000-000000000001" },
      });
      return r.status;
    });
    expect(crossTenantStatus).toBe(403);

    // Switch to AI Infrastructure and Startup workspaces
    await page.getByRole("link", { name: /Switch Demo Workspace/i }).click();
    await expect(page).toHaveURL(/\/demo/);
    await page.getByTestId("launch-demo-ai-gpu-infra").click();
    await expect(page).toHaveURL(/\/overview/);
    await expect(page.locator("#org-switcher option:checked")).toContainText("SynapseAI Training Labs");

    await page.getByRole("link", { name: /Switch Demo Workspace/i }).click();
    await page.getByTestId("launch-demo-startup-aws").click();
    await expect(page).toHaveURL(/\/overview/);
    await expect(page.locator("#org-switcher option:checked")).toContainText("ApexPay Startup Cloud");
  });

  test("Journey A & B & Session Expiry: Register -> Onboarding -> Import Billing File -> Overview -> Logout -> Login -> Expired Session", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    const suffix = Date.now();
    const email = `e2e-founder-${suffix}@example.com`;
    const password = `PulseSec!${suffix}`;
    const orgName = `E2E Cloud ${suffix}`;

    // Journey A: Register
    await page.goto("/register");
    await page.getByLabel("Full Name").fill("Jordan Founder");
    await page.getByLabel("Work Email").fill(email);
    await page.getByLabel(/Password/i).fill(password);
    await page.getByLabel("Organization Name").fill(orgName);
    await page.getByRole("button", { name: /Create Account & Continue Onboarding/i }).click();

    await expect(page).toHaveURL(/\/onboarding/);
    await expect(page.getByRole("heading", { name: /Guided Organization Onboarding/i })).toBeVisible();
    await expect(page.getByTestId("demo-mode-banner")).toHaveCount(0);

    // Step through Onboarding Wizard
    await page.getByRole("button", { name: /Save & Continue to Size/i }).click();
    await page.getByRole("button", { name: /Save Tier & Continue to Cloud Providers/i }).click();
    await page.getByRole("button", { name: /Continue to Ingestion & Connections/i }).click();

    // Navigate to Billing Imports & upload real FOCUS CSV file
    await page.getByRole("link", { name: /Open Billing Imports/i }).click();
    await expect(page).toHaveURL(/\/imports/);

    const csvPayload = buildFocusCsv(orgName);
    await page.locator('input[type="file"]').setInputFiles({
      name: `focus-${suffix}.csv`,
      mimeType: "text/csv",
      buffer: Buffer.from(csvPayload, "utf-8"),
    });
    await page.getByRole("button", { name: /Upload & Ingest Export/i }).click();
    await expect(page.getByText(/Queued import job/i)).toBeVisible();

    // Wait for worker completion
    await expect(page.getByText("completed").first()).toBeVisible({ timeout: 30_000 });

    // Navigate to Overview and verify real ingested expenditure renders
    await page.getByRole("link", { name: "Overview" }).click();
    await expect(page).toHaveURL(/\/overview/);
    await expect(page.locator("canvas").first()).toBeVisible();
    await expect(page.getByText(/AmazonEC2/i).first()).toBeVisible();

    // Journey B: Sign Out -> Returning Sign In
    await page.getByRole("button", { name: /Sign out/i }).click();
    await expect(page).toHaveURL(/\/login/);

    await page.getByLabel("Work Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: /^Sign in$/i }).click();
    await expect(page).toHaveURL(/\/overview/);
    await expect(page.locator("#org-switcher option:checked")).toContainText(orgName);

    // Simulate expired/revoked cookies -> clears session cleanly and redirects back to /login
    await page.context().clearCookies();
    await page.reload();
    await expect(page).toHaveURL(/\/login/);
  });

  test("Responsive Layout & Mobile Drawer Verification (1440x900, 1280x800, 768x1024, 390x844)", async ({
    page,
  }) => {
    const viewports = [
      { name: "desktop", width: 1440, height: 900 },
      { name: "laptop", width: 1280, height: 800 },
      { name: "tablet", width: 768, height: 1024 },
      { name: "mobile", width: 390, height: 844 },
    ];

    // Check public landing & demo selector across viewports
    for (const vp of viewports) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/");
      await assertNoHorizontalOverflow(page);
      await page.goto("/demo");
      await assertNoHorizontalOverflow(page);
    }

    // Launch Startup Demo and verify authenticated shell & mobile drawer at 390x844
    await page.getByTestId("launch-demo-startup-aws").click();
    await expect(page).toHaveURL(/\/overview/);

    for (const vp of viewports) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/overview");
      await expect(page.getByTestId("demo-mode-banner")).toBeVisible();
      await assertNoHorizontalOverflow(page);
    }

    // Mobile drawer navigation test at 390x844
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: "Open navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Mobile Navigation" });
    await expect(drawer).toBeVisible();
    await drawer.getByRole("link", { name: "Forecasting" }).click();
    await expect(page).toHaveURL(/\/forecasting/);
    await assertNoHorizontalOverflow(page);
  });
});
