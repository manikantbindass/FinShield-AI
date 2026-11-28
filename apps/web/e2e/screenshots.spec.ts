import { expect, test } from "@playwright/test";

test("captures the seeded dashboard and network", async ({ page }) => {
  const folder = process.env.FINSHIELD_SCREENSHOT_DIR;
  const password = process.env.DEMO_ADMIN_PASSWORD;
  test.skip(!folder || !password, "Screenshot capture requires a local seeded workspace");
  await page.setViewportSize({ width: 1440, height: 1060 });
  await page.goto("/");
  await page.getByLabel("Email").fill(process.env.DEMO_ADMIN_EMAIL || "analyst@example.invalid");
  await page.getByLabel("Password").fill(password!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Recent Incidents" })).toBeVisible();
  await page.getByRole("button", { name: "Overall", exact: true }).focus();
  await page.locator("body").click({ position: { x: 300, y: 30 } });
  await page.screenshot({ path: folder + "/dashboard.png", animations: "disabled" });
  await page.getByRole("link", { name: "Risk Networks" }).click();
  await expect(page.getByLabel("Account transfer network")).toBeVisible();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  await page.screenshot({ path: folder + "/risk-network.png", animations: "disabled" });
});
