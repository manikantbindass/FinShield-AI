import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  const password = process.env.DEMO_ADMIN_PASSWORD;
  if (!password) throw new Error("DEMO_ADMIN_PASSWORD is required");
  await page.goto("/");
  await page.getByLabel("Email").fill(process.env.DEMO_ADMIN_EMAIL || "analyst@example.invalid");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Risk Overview" })).toBeVisible();
});

test("renders live metrics, navigation and risk explanations", async ({ page }) => {
  const nav = page.getByRole("navigation", { name: "Workspace" });
  await expect(nav.getByRole("link")).toHaveText([
    "Dashboard", "Fraud Intelligence", "Risk Networks", "Investigations", "Regulatory Intelligence",
    "Compliance", "Cyber Risk", "AI Governance", "Models", "Alerts", "Audit Logs", "Reports", "Administration",
  ]);
  await expect(nav.getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
  const summary = await (await page.request.get("/api/v1/dashboard")).json();
  await expect(page.getByRole("region", { name: "Overall Risk Score" })).toContainText(String(summary.scores.overall));
  await expect(page.getByText("Suspicious Transactions", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Top Risk Networks" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Recent Incidents" })).toBeVisible();
  const period = page.getByLabel("Trend period");
  await period.selectOption("7");
  await expect(period).toHaveValue("7");
  for (const name of ["Risk Trend", "Fraud Trend", "Cyber Trend"]) {
    await expect(page.getByRole("region", { name, exact: true }).locator(".recharts-surface").first()).toBeVisible();
  }
  await page.getByRole("link", { name: "Fraud Intelligence" }).click();
  await expect(page.getByRole("heading", { name: "Transaction activity" })).toBeVisible();
  await page.getByRole("button", { name: "Explain", exact: true }).first().click();
  await expect(page.getByRole("heading", { name: "Risk explanation" })).toBeVisible();
  await page.getByRole("link", { name: "Risk Networks" }).click();
  await expect(page.getByRole("heading", { name: "Account relationships" })).toBeVisible();
  await expect(page.getByLabel("Account transfer network")).toBeVisible();
});

test("returns cited evidence and respects source abstention", async ({ page }) => {
  await page.getByRole("link", { name: "Regulatory Intelligence" }).click();
  const question = page.getByLabel("Regulatory question");
  await question.fill("What does the payment security standard say about privileged authentication?");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("Synthetic payment security standard · Synthetic")).toBeVisible();
  await expect(page.getByRole("link", { name: "Source citation 1" })).toHaveAttribute("href", /^#regulatory-source-/);
  await question.fill("Quantum livestock harvest greenhouse");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("Insufficient evidence in indexed sources.")).toBeVisible();
});

test("indexes HTML guidance and opens its cited passage", async ({ page }) => {
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Regulatory Intelligence", exact: true }).click();
  await page.locator("summary").filter({ hasText: /^Index a document$/ }).click();
  await page.getByLabel("Document category").selectOption("SYNTHETIC");
  await page.getByLabel("Public HTTPS source").fill("https://example.invalid/browser-fixture");
  await page.getByLabel("Document file").setInputFiles({ name: "guidance.html", mimeType: "text/html", buffer: Buffer.from(
    '<html><head><title>Browser guidance fixture</title><meta name="dc.publisher" content="FinShield Fixture"><meta name="dc.date.issued" content="2025-04-12"></head><body><p>Synthetic operators must verify signed processing receipts.</p></body></html>',
  ) });
  await page.locator("form").filter({ has: page.getByLabel("Document file") })
    .getByRole("button", { name: "Index a document", exact: true }).click();
  await expect(page.getByText("Document indexed.")).toBeVisible();
  await page.getByLabel("Filter source category").selectOption("SYNTHETIC");
  await page.getByLabel("Regulatory question").fill("Must synthetic operators verify signed processing receipts?");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("Browser guidance fixture · Synthetic")).toBeVisible();
  await page.getByRole("button", { name: "Read indexed passages" }).click();
  await expect(page.getByRole("heading", { name: "Requirement candidates" })).toBeVisible();
  await expect(page.getByText("Synthetic operators must verify signed processing receipts.", { exact: true }).first()).toBeVisible();
});

test("reports regulatory changes and their affected systems after upload", async ({ page }) => {
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Regulatory Intelligence", exact: true }).click();
  await page.locator("summary").filter({ hasText: /^Index a document$/ }).click();
  await page.getByLabel("Document category").selectOption("SYNTHETIC");
  await page.getByLabel("Public HTTPS source").fill("https://example.invalid/synthetic-controls-revision");
  await page.getByLabel("Document file").setInputFiles("../../regulatory/documents/synthetic-payment-controls-revision.txt");
  await page.locator("form").filter({ has: page.getByLabel("Document file") })
    .getByRole("button", { name: "Index a document", exact: true }).click();
  const report = page.getByRole("article", { name: "Compliance impact report" });
  await expect(report.getByRole("heading", { name: "Regulatory Change Detected" })).toBeVisible();
  await expect(report.getByText("HIGH", { exact: true })).toBeVisible();
  await expect(report.getByText("Payment Gateway", { exact: true })).toBeVisible();
  await expect(report.getByText("Mobile Banking", { exact: true })).toBeVisible();
  await expect(report.getByRole("heading", { name: "Recommended Actions" })).toBeVisible();
  await expect(report.locator("blockquote").filter({ hasText: "must use phishing-resistant multi-factor authentication" })).toBeVisible();
});

test("opens the control library and traces MFA evidence to its regulation", async ({ page }) => {
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Compliance", exact: true }).click();
  const library = page.locator("section").filter({ has: page.getByRole("heading", { name: "Control library", exact: true }) });
  await library.getByRole("button", { name: "Open AUTH-001" }).click();
  await expect(library.locator("dt").filter({ hasText: /^Implementation guidance$/ })).toBeVisible();
  await expect(library.locator("dd").filter({ hasText: "MFA configuration, enrollment export, and a privileged workflow test." })).toBeVisible();
  await page.getByRole("button", { name: "Trace AUTH-001" }).click();
  const trace = page.locator(".compliance-trace");
  await expect(trace.getByRole("heading", { level: 3 })).toHaveText([
    "Regulation", "Requirement", "Control", "Evidence", "Assessment", "Risk", "Remediation",
  ]);
  await expect(trace.getByText("PARTIALLY COMPLIANT", { exact: true })).toBeVisible();
  await expect(trace.getByText("HIGH", { exact: true })).toBeVisible();
  await expect(trace.getByText("Expand MFA coverage to identified privileged and high-risk workflows.")).toBeVisible();
  await trace.getByText("Read source passage", { exact: true }).click();
  await expect(trace.locator("blockquote")).toBeVisible();
});

test("traces graph signals to accounts and linked entities", async ({ page }) => {
  await page.getByRole("link", { name: "Risk Networks" }).click();
  await expect(page.getByLabel("Account transfer network")).toBeVisible();
  const overview = await (await page.request.get("/api/v1/graph")).json();
  if (process.env.CI) expect(overview.projection).toBe("neo4j");
  expect(overview.signal_counts["shared device"]).toBeGreaterThan(0);

  await page.getByLabel("Pattern type").selectOption("shared device");
  await page.getByRole("list", { name: "Fraud signals" }).getByRole("button").first().click();
  const pattern = page.getByLabel("Selected pattern");
  await expect(pattern).toBeVisible();
  await pattern.getByRole("button", { name: /^Explore / }).click();
  await expect(page.getByLabel("Account entity graph")).toBeVisible();
  await expect(page.getByLabel("Focused account metrics")).toContainText("Shared entity");
  const legend = page.getByRole("list", { name: "Entity types" });
  await expect(legend.getByText("Device", { exact: true })).toBeVisible();
  await expect(legend.getByText("IP address", { exact: true })).toBeVisible();
  const inspector = page.getByLabel("Inspect entity");
  const transfer = await inspector.locator('option[value^="transaction:"]').first().getAttribute("value");
  expect(transfer).toBeTruthy();
  await inspector.selectOption(transfer!);
  const relationships = page.getByRole("list", { name: "Selected entity relationships" });
  await expect(relationships.getByText("Outgoing · Paid")).toBeVisible();

  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth === window.innerWidth)).toBe(true);
  await page.getByRole("button", { name: "Back to overview" }).click();
  await expect(page.getByLabel("Account transfer network")).toBeVisible();
});

test("generates an evidence-linked investigation from an incident ID", async ({ page }) => {
  const incidents: { id: string; state: string; severity: string }[] =
    await (await page.request.get("/api/v1/incidents")).json();
  const incident = incidents.find((item) => item.state === "OPEN" && item.severity === "CRITICAL");
  expect(incident).toBeTruthy();
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Investigations", exact: true }).click();
  await page.getByLabel("Incident ID", { exact: true }).fill(incident!.id);
  await page.getByRole("button", { name: "Generate report" }).click();
  const report = page.getByRole("article", { name: "Investigation report" });
  await expect(report).toBeVisible();
  await expect(report.getByRole("heading", { level: 3 })).toHaveText([
    "Executive Summary", "Incident Timeline", "Affected Entities", "Transaction Analysis", "Graph Analysis",
    "Risk Factors", "Evidence", "Recommended Actions", "Confidence", "Limitations",
  ]);
  await expect(report.getByText("Human approval required", { exact: true })).toBeVisible();
  await expect(report.getByRole("button", { name: "Approve report" })).toHaveCount(0);
  const citation = report.getByRole("link", { name: /^risk factor / }).first();
  await expect(citation).toHaveAttribute("href", /^#evidence-risk_factor:/);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth === window.innerWidth)).toBe(true);
});

test("saves and explains cyber risk for a registered asset", async ({ page }) => {
  await page.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Cyber Risk", exact: true }).click();
  const name = "Synthetic API " + Date.now();
  await page.getByRole("button", { name: "Register asset" }).click();
  await page.getByLabel("Asset name").fill(name);
  await page.getByLabel("Asset type").selectOption("API");
  await page.getByRole("button", { name: "Save asset" }).click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await page.getByLabel("Severity source").selectOption("nvd");
  await expect(page.getByLabel("CVE ID")).toBeVisible();
  await page.getByLabel("Severity source").selectOption("internal");
  for (const [label, value] of [
    ["Asset criticality", "90"], ["Exploitability", "60"], ["Exposure", "70"],
    ["Patch age in days", "45"], ["Incidents in 12 months", "2"], ["Dependency risk", "40"],
    ["Business impact", "90"], ["Vulnerability severity", "5"], ["Evidence reference", "Synthetic review fixture"],
  ]) await page.getByLabel(label, { exact: true }).fill(value);
  await page.getByRole("button", { name: "Calculate and save" }).click();
  const breakdown = page.getByRole("article", { name: "Cyber risk breakdown" });
  await expect(breakdown.getByText("62", { exact: true })).toBeVisible();
  await expect(breakdown.getByText("HIGH", { exact: true })).toBeVisible();
  await expect(breakdown.locator("tbody tr")).toHaveCount(8);
  await page.reload();
  await page.getByRole("group", { name: "Asset inventory" }).getByRole("button", { name: new RegExp(name) }).click();
  await expect(breakdown).toContainText("Synthetic review fixture");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth === window.innerWidth)).toBe(true);
});

test("mobile navigation and logout", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const openMenu = page.getByRole("button", { name: "Open menu" });
  const drawer = page.getByRole("dialog", { name: "Workspace navigation" });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth === window.innerWidth)).toBe(true);
  await openMenu.click();
  await expect(drawer).toBeVisible();
  await page.keyboard.press("Tab");
  await expect.poll(() => drawer.evaluate((element) => element.contains(document.activeElement))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(openMenu).toBeFocused();
  await openMenu.click();
  await drawer.getByRole("link", { name: "Compliance", exact: true }).click();
  await expect(drawer).toBeHidden();
  await expect(page.getByRole("heading", { name: "Compliance", exact: true })).toBeVisible();
  await page.getByLabel("Account menu").click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to your workspace" })).toBeVisible();
});
