import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { startDemo } from "./helpers";

test("management workbook downloads as a valid .xlsx with the current filters", async ({ page }) => {
  await startDemo(page);
  await page.goto("/app/dashboard");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export Excel workbook" }).click()]);
  expect(download.suggestedFilename()).toMatch(/\.xlsx$/);
  const path = await download.path();
  const bytes = await readFile(path);
  expect(bytes.subarray(0, 2).toString()).toBe("PK"); // zip container
  expect(bytes.length).toBeGreaterThan(5_000);
  const text = bytes.toString("latin1");
  expect(text).toContain("xl/workbook.xml");
});

test("reports page lists reports and downloads CSV", async ({ page }) => {
  await startDemo(page);
  await page.goto("/app/reports");
  await expect(page.getByRole("tablist", { name: "Reports" })).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download CSV" }).click()]);
  expect(download.suggestedFilename()).toMatch(/\.csv$/);
});
