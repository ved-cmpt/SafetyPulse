import { expect, test } from "@playwright/test";
import { selectByText, startDemo, switchPersona } from "./helpers";

test("improvement initiative can be proposed through the form", async ({ page }) => {
  await startDemo(page);
  await page.goto("/app/improvements/new");
  await page.getByRole("button", { name: "Propose initiative" }).click();
  await expect(page.getByText("Title must be at least 3 characters")).toBeVisible();

  await page.getByLabel("Title").fill("Shorter turnaround for returned records");
  await page.getByLabel("Problem statement").fill("Returned records wait too long for a corrected submission.");
  await selectByText(page.getByLabel("Department", { exact: false }).first(), "Corporate HSE");
  await selectByText(page.getByLabel("Owner", { exact: false }).first(), "Sam Okafor");
  await page.getByLabel("Proposed intervention").fill("Name an owner and a date on every return.");
  await page.getByLabel("Target review date").fill("2027-12-01");
  await page.getByLabel("Metric name").fill("Days to resubmit");
  await page.getByLabel("Metric definition").fill("Average days from return to the next submission.");
  await page.getByLabel("Baseline value").fill("9");
  await page.getByLabel("Unit", { exact: false }).first().fill("days");
  await page.getByLabel("Baseline period start").fill("2026-07-01");
  await page.getByLabel("Baseline period end").fill("2026-09-30");
  await page.getByLabel("Target value").fill("5");
  await page.getByLabel("Target unit").fill("days");
  await page.getByRole("button", { name: "Propose initiative" }).click();
  await expect(page).toHaveURL(/\/app\/improvements\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Shorter turnaround for returned records");
});

test("committee and its first meeting can be created through the forms", async ({ page }) => {
  await startDemo(page);
  await page.goto("/app/committees/new");
  await page.getByLabel("Name").fill("Records Quality Working Group");
  await page.getByLabel("Purpose").fill("Reviews returned and incomplete records.");
  await selectByText(page.getByLabel("Department"), "Corporate HSE");
  await selectByText(page.getByRole("combobox", { name: "Chair" }), "Morgan Hale");
  await selectByText(page.getByRole("combobox", { name: "Coordinator" }), "Morgan Hale");
  await page.getByRole("button", { name: "Create committee" }).click();
  await expect(page.getByText("Chair and coordinator should be different people")).toBeVisible();
  await selectByText(page.getByRole("combobox", { name: "Coordinator" }), "Casey Brooks");
  await page.getByRole("group", { name: "Members" }).getByLabel(/Sam Okafor/).check();
  await page.getByRole("button", { name: "Create committee" }).click();
  await expect(page).toHaveURL(/\/app\/committees\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Records Quality Working Group");

  await page.goto("/app/meetings/new");
  await selectByText(page.getByLabel("Committee"), "Records Quality Working Group");
  await page.getByLabel("Title", { exact: false }).first().fill("First working session");
  await page.getByRole("textbox", { name: "Item 1" }).fill("Agree the review sequence");
  await page.getByRole("button", { name: "Add agenda item" }).click();
  await page.getByRole("textbox", { name: "Item 2" }).fill("Assign record owners");
  await page.getByRole("button", { name: "Schedule meeting" }).click();
  await expect(page).toHaveURL(/\/app\/meetings\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("First working session");
  await expect(page.getByText("Assign record owners").first()).toBeVisible();
});

test("demo administrator can add a user who then appears in the persona switcher", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Riley Demo");
  await page.goto("/app/admin");
  await page.getByRole("button", { name: "Add user" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Display name (fictional)").fill("Quinn Sample");
  await dialog.getByLabel("Job title").fill("Records Coordinator");
  await selectByText(dialog.getByLabel("Role"), "HSE Coordinator");
  await selectByText(dialog.getByLabel("Home department"), "Corporate HSE");
  await dialog.getByRole("button", { name: /Create|Add|Save/ }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("table", { name: "Users in this workspace" }).getByText("Quinn Sample")).toBeVisible();
  await page.reload();
  await expect(page.locator("#persona-select option", { hasText: "Quinn Sample" })).toHaveCount(1);
});
