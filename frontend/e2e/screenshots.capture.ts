/**
 * Captures documentation screenshots from a running instance (not part of the test suite).
 *   E2E_BASE_URL=http://localhost:8010 npx playwright test --config e2e/screenshots.config.ts
 */
import { expect, test } from "@playwright/test";
import { openByCode, startDemo, switchPersona } from "./helpers";

const OUT = "../docs/screenshots";

test("capture documentation screenshots", async ({ page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/01-landing.png` });

  await startDemo(page);
  await page.goto("/app/dashboard");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/02-dashboard.png`, fullPage: true });

  await switchPersona(page, "Sam Okafor");
  await openByCode(page, "PRG-005");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/03-program.png` });

  await openByCode(page, "OBL-016");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/04-obligation.png` });

  await switchPersona(page, "Robin Marsh");
  await page.goto("/app/reviews");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/05-review-queue.png` });

  await switchPersona(page, "Morgan Hale");
  await openByCode(page, "PRC-001");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/06-document.png` });

  await openByCode(page, "CHG-005");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/07-change-closure.png`, fullPage: true });

  await openByCode(page, "MTG-003");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/08-meeting.png` });

  await page.goto("/app/actions");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/09-actions.png` });

  await switchPersona(page, "Casey Brooks");
  await page.goto("/app/case");
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: `${OUT}/11-case-study.png` });

  await page.setViewportSize({ width: 1440, height: 2400 });
  await openByCode(page, "PROC-101");
  await page.waitForLoadState("networkidle");
  await page.locator("main section").filter({ has: page.getByRole("heading", { name: /Compare versions/ }) }).last().screenshot({ path: `${OUT}/12-revision-comparison.png` });
  await openByCode(page, "ACT-101");
  await page.waitForLoadState("networkidle");
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.screenshot({ path: `${OUT}/13-committee-action.png` });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/app/dashboard");
  await page.waitForLoadState("networkidle");
  await expect(page.locator("main")).toBeVisible();
  await page.screenshot({ path: `${OUT}/10-mobile-dashboard.png` });
});
