import { expect, test } from "@playwright/test";
import { openByCode, startDemo, switchPersona } from "./helpers";

const LIST_PAGES = [
  "/app/dashboard",
  "/app/programs",
  "/app/obligations",
  "/app/obligations?view=occurrences",
  "/app/obligations?view=calendar",
  "/app/documents",
  "/app/reviews",
  "/app/committees",
  "/app/actions",
  "/app/changes",
  "/app/improvements",
  "/app/reports",
  "/app/notifications",
  "/app/audit",
  "/app/guide",
  "/app/search?q=PRC",
  "/app/programs/new",
  "/app/obligations/new",
  "/app/documents/new",
  "/app/committees/new",
  "/app/meetings/new",
  "/app/actions/new",
  "/app/changes/new",
  "/app/improvements/new",
];
const RECORDS = ["PRG-005", "OBL-016", "PRC-003", "CHK-001", "MTG-004", "MTG-001", "CHG-001", "CHG-004", "IMP-001", "COM-01"];

test("every main page and seeded record renders without errors (manager)", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error" && !/Failed to load resource/.test(m.text())) errors.push(`console: ${m.text()}`);
  });
  await startDemo(page);
  for (const path of LIST_PAGES) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    await expect(page.getByRole("status")).toHaveCount(0, { timeout: 15_000 });
    await expect(page.locator('[role="alert"]:has-text("Could not load")'), path).toHaveCount(0);
    await expect(page.getByText("Something went wrong"), path).toHaveCount(0);
  }
  for (const code of RECORDS) {
    await openByCode(page, code);
    await expect(page.getByRole("status")).toHaveCount(0, { timeout: 15_000 });
    await expect(page.locator('[role="alert"]:has-text("Could not load")'), code).toHaveCount(0);
    await expect(page.getByText("Something went wrong"), code).toHaveCount(0);
  }
  await switchPersona(page, "Riley Demo");
  await page.goto("/app/admin");
  await expect(page.getByRole("heading", { name: "Demo administration" })).toBeVisible();
  await expect(page.getByRole("status")).toHaveCount(0, { timeout: 15_000 });
  await expect(page.locator('[role="alert"]:has-text("Could not load")')).toHaveCount(0);
  expect(errors).toEqual([]);
});
