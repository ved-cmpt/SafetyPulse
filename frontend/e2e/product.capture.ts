/**
 * Captures the product screens shown on the landing page (not part of the test suite).
 *   OUT=../.local/shots/product npx playwright test --config e2e/screenshots.config.ts product
 */
import { test, type Locator, type Page } from "@playwright/test";
import { openByCode, startDemo, switchPersona } from "./helpers";

const OUT = process.env.OUT ?? "../.local/shots/product";
const card = (page: Page, title: string | RegExp): Locator => page.locator("main section").filter({ has: page.getByRole("heading", { name: title }) }).last();

for (const [size, width, height, scale] of [["wide", 1280, 800, 1.5], ["phone", 390, 760, 2]] as const) {
  test(`product screens, ${size}`, async ({ browser }) => {
    test.setTimeout(120_000);
    const page = await browser.newPage({ deviceScaleFactor: scale, viewport: { width: 1280, height: 800 } });
    await startDemo(page);
    await switchPersona(page, "Casey Brooks");
    const settle = async (h: number = height) => {
      await page.setViewportSize({ width, height: h });
      await page.waitForLoadState("networkidle");
      await page.waitForTimeout(400);
    };
    const shot = async (name: string, target?: Locator) => {
      await settle(target ? 3000 : height);
      await (target ?? page).screenshot({ path: `${OUT}/${name}-${size}.png` });
    };
    await page.goto("/app/case");
    await shot("case");
    await openByCode(page, "PROC-101");
    await shot("compare", card(page, /Compare versions/));
    await openByCode(page, "ACT-101");
    await shot("submissions", card(page, "Completion submissions"));
    await openByCode(page, "MTG-101");
    await shot("decisions", card(page, /Decisions/));
    await page.goto("/app/obligations?view=occurrences");
    await shot("occurrences");
    await page.goto("/app/dashboard");
    await shot("dashboard");
    await page.close();
  });
}
