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
  await expect(page.getByText("Suspicious Transactions", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Cyber", exact: true }).click();
  await expect(page.getByText("Cyber risk · 0–100 scale")).toBeVisible();
  await page.getByLabel("Trend period").selectOption("7");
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
  await question.fill("Quantum livestock harvest greenhouse");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("Insufficient evidence in indexed sources.")).toBeVisible();
});

test("mobile navigation and logout", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "Compliance", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Compliance", exact: true })).toBeVisible();
  await page.getByLabel("Account menu").click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to your workspace" })).toBeVisible();
});
