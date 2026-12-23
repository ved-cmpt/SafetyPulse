/**
 * Captures the main screens at desktop and phone width for visual review (not part of the test suite).
 *   OUT=../.local/shots/before npx playwright test --config e2e/screenshots.config.ts review
 */
import { test } from "@playwright/test";
import { openByCode, startDemo, switchPersona } from "./helpers";

const OUT = process.env.OUT ?? "../.local/shots/review";
const PAGES: Array<[string, string]> = [
  ["dashboard", "/app/dashboard"], ["guide", "/app/guide"], ["programs", "/app/programs"], ["obligations", "/app/obligations"],
  ["documents", "/app/documents"], ["reviews", "/app/reviews"], ["committees", "/app/committees"], ["actions", "/app/actions"],
  ["changes", "/app/changes"], ["improvements", "/app/improvements"], ["reports", "/app/reports"], ["notifications", "/app/notifications"],
];
const RECORDS: Array<[string, string]> = [["program", "PRG-005"], ["obligation", "OBL-016"], ["document", "PRC-001"], ["change", "CHG-005"], ["meeting", "MTG-003"], ["action", "ACT-002"], ["improvement", "IMP-002"]];

for (const [size, width, height] of [["1440", 1440, 900], ["390", 390, 844]] as const) {
  test(`review ${size}`, async ({ page }) => {
    test.setTimeout(180_000);
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `${OUT}/landing-${size}.png`, fullPage: true });
    await startDemo(page);
    const shot = async (name: string) => {
      await page.waitForLoadState("networkidle");
      await page.waitForTimeout(400);
      await page.screenshot({ path: `${OUT}/${name}-${size}.png` });
    };
    for (const [name, path] of PAGES) {
      await page.goto(path);
      await shot(name);
    }
    for (const [name, code] of RECORDS) {
      await openByCode(page, code);
      await shot(`rec-${name}`);
    }
  });
}

/** Long pages: the viewport is made tall because the app scrolls inside its own frame. */
for (const [size, width, height] of [["1440", 1440, 3400], ["390", 390, 6200]] as const) {
  test(`case ${size}`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width: Math.max(width, 1100), height: 900 });
    await startDemo(page);
    await switchPersona(page, "Casey Brooks");
    const shot = async (name: string) => {
      await page.setViewportSize({ width, height });
      await page.waitForLoadState("networkidle");
      await page.waitForTimeout(400);
      await page.screenshot({ path: `${OUT}/${name}-${size}.png` });
    };
    for (const [name, path] of [["case", "/app/case"], ["case-done", "/app/case/completed"], ["queue", "/app/queue"]]) {
      await page.goto(path);
      await shot(name);
    }
    for (const [name, code] of [["c-action", "ACT-001"], ["c-action-done", "ACT-101"], ["c-document", "PROC-001"], ["c-change", "CHG-001"], ["c-improvement", "IMP-101"], ["c-improvement-open", "IMP-001"], ["c-meeting", "MTG-101"]]) {
      await openByCode(page, code);
      await shot(name);
    }
    await openByCode(page, "CHG-001");
    await page.getByRole("tab", { name: "Communications" }).click();
    await shot("c-communications");
  });
}
