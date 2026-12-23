import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { selectByText, startDemo } from "./helpers";
import { readWorkbook } from "./xlsx";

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

test("filtered workbook agrees with the figures and registers on screen", async ({ page }) => {
  await startDemo(page);
  await page.goto("/app/dashboard");
  const all = await page.getByTestId("metric-active_programs").innerText();
  await selectByText(page.getByLabel("Department"), "Field Operations");
  await expect(page).toHaveURL(/department_id=/);
  await expect(page.getByTestId("metric-active_programs")).not.toHaveText(all);
  const department = new URL(page.url()).searchParams.get("department_id")!;

  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export Excel workbook" }).click()]);
  const book = readWorkbook(await readFile(await download.path()));
  const overview = book.get("Overview")!;
  expect(overview.find((r) => r.A === "Department filter")?.B).toBe("Field Operations");

  // every figure on the dashboard is the figure in the workbook
  const from = overview.findIndex((r) => r.A === "KPI");
  const cards = page.locator('[data-testid^="metric-"]');
  const count = await cards.count();
  expect(count).toBeGreaterThan(10);
  for (let i = 0; i < count; i++) {
    const shown = (await cards.nth(i).innerText()).trim();
    const label = (await cards.nth(i).locator("xpath=preceding-sibling::span").innerText()).trim();
    const row = overview.slice(from + 1).find((r) => r.A === label)!;
    expect(row, label).toBeDefined();
    if (shown === "N/A") expect(row.B, row.A).toBe("N/A");
    else expect(Number(row.B), row.A).toBeCloseTo(Number.parseFloat(shown), 1);
  }

  // the registers list the same number of records as the matching sheets
  for (const [sheet, path] of [["Programs", "programs"], ["Changes", "changes"], ["Documents", "documents"]] as const) {
    await page.goto(`/app/${path}?department_id=${department}`);
    const total = Number(await page.getByRole("navigation", { name: "Pagination" }).locator("p span").nth(2).innerText());
    const rows = book.get(sheet)!.slice(1).filter((r) => /^[A-Z]+-\d+/.test(r.A ?? ""));
    expect(rows.length, sheet).toBe(total);
  }
});
