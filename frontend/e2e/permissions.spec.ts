import { expect, test } from "@playwright/test";
import { openByCode, startDemo, switchPersona } from "./helpers";

test("viewer sees read-only pages without create, approve or export controls", async ({ page }) => {
  await startDemo(page);
  // Manager baseline: controls are present.
  await page.goto("/app/dashboard");
  await expect(page.getByRole("button", { name: "Export Excel workbook" })).toBeVisible();
  await page.goto("/app/programs");
  await expect(page.getByRole("link", { name: "New program" })).toBeVisible();

  await switchPersona(page, "Parker Lee");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: "Export Excel workbook" })).toHaveCount(0);
  const nav = page.getByRole("navigation", { name: "Main" }).first();
  await expect(nav.getByRole("link", { name: "Programs" })).toBeVisible();
  for (const hidden of ["Actions", "Change management", "Reports & export", "Audit search", "Obligations"]) {
    await expect(nav.getByRole("link", { name: hidden })).toHaveCount(0);
  }
  await page.goto("/app/programs");
  await expect(page.getByRole("link", { name: "New program" })).toHaveCount(0);
  await openByCode(page, "PRC-003");
  await expect(page.getByRole("button", { name: "Start new revision" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Archive document" })).toHaveCount(0);

  // The API also refuses: the UI is not the only control.
  const res = await page.request.get("/api/v1/actions");
  expect(res.status()).toBe(403);
});

test("reviewer and program owner see only the commands their role allows", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Robin Marsh");
  await page.goto("/app/programs");
  await expect(page.getByRole("link", { name: "New program" })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Main" }).first().getByRole("link", { name: "Reviews" })).toBeVisible();

  await switchPersona(page, "Sam Okafor");
  await openByCode(page, "PRG-007");
  // Owners may request activation of a draft but only an independent manager can approve it.
  await expect(page.getByRole("button", { name: "Approve activation" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Archive program" })).toHaveCount(0);

  await switchPersona(page, "Morgan Hale");
  await openByCode(page, "PRG-007");
  await expect(page.getByRole("button", { name: "Archive program" })).toBeVisible();
});

test("demo admin can reach administration; others cannot", async ({ page }) => {
  await startDemo(page);
  await page.goto("/app/admin");
  await expect(page.getByText("available to the demo administrator persona only")).toBeVisible();
  await switchPersona(page, "Riley Demo");
  await page.goto("/app/admin");
  await expect(page.getByRole("heading", { name: "Demo administration" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Run jobs now" })).toBeVisible();
});
