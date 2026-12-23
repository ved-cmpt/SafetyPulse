import { expect, test } from "@playwright/test";
import { openByCode, startDemo } from "./helpers";

test("two visitors get isolated workspaces", async ({ browser }) => {
  const a = await browser.newContext();
  const b = await browser.newContext();
  const pa = await a.newPage();
  const pb = await b.newPage();
  await startDemo(pa);
  await startDemo(pb);

  // Visitor A changes a seeded record.
  await openByCode(pa, "OBL-016");
  await pa.getByRole("row").filter({ hasText: "Not started" }).getByRole("link").first().click();
  const occId = pa.url().split("/").pop()!;
  const csrf = (await a.cookies()).find((c) => c.name === "sp_csrf")!.value;
  const detail = await (await pa.request.get(`/api/v1/obligation-occurrences/${occId}`)).json();
  const post = await pa.request.post(`/api/v1/obligation-occurrences/${occId}/transitions`, {
    headers: { "X-CSRF-Token": csrf },
    data: { transition: "waive", reason: "Isolation test waiver", expected_version: detail.version },
  });
  expect(post.ok()).toBeTruthy();

  // Visitor B's copy is untouched and A's record id is not reachable from B.
  const fromB = await pb.request.get(`/api/v1/obligation-occurrences/${occId}`);
  expect(fromB.status()).toBe(404);
  await openByCode(pb, "OBL-016");
  await expect(pb.getByRole("row").filter({ hasText: "Not started" })).toHaveCount(1);
  await expect(pb.getByRole("row").filter({ hasText: "Waived" })).toHaveCount(0);

  // Unsafe requests without the CSRF header are rejected.
  const noCsrf = await pa.request.post("/api/v1/notifications/read-all", { data: {} });
  expect(noCsrf.status()).toBe(403);
  await a.close();
  await b.close();
});

test("mobile layout uses a navigation drawer and stays usable", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const page = await ctx.newPage();
  await startDemo(page);
  await page.goto("/app/dashboard");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.getByRole("button", { name: /Open navigation|Menu/ }).click();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Documents" }).click();
  await expect(page).toHaveURL(/\/app\/documents/);
  await expect(page.getByRole("heading", { level: 1, name: /documents/i })).toBeVisible();
  await ctx.close();
});

test("keyboard: skip link, focus order and dialog escape", async ({ page }) => {
  await startDemo(page);
  await page.goto("/app/dashboard");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("status")).toHaveCount(0);
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to main content" });
  await expect(skip).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/#main$/);

  await page.getByRole("button", { name: "Reset demo" }).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});
