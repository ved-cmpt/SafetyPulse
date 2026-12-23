import { expect, type Locator, type Page } from "@playwright/test";

/** Start a fresh private demo workspace from the landing page. */
export async function startDemo(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: /Try the demo|Open demo/ }).first().click();
  await expect(page).toHaveURL(/\/app\/guide/, { timeout: 30_000 });
  await expect(page.locator("#persona-select")).toBeEnabled();
}

/** Switch persona via the header switcher; `name` is part of the persona's display name. */
export async function switchPersona(page: Page, name: string) {
  const select = page.locator("#persona-select");
  await expect(select).toBeEnabled();
  const value = await select.locator("option", { hasText: name }).first().getAttribute("value");
  if (!value) throw new Error(`Persona ${name} not found`);
  await select.selectOption(value);
  await expect(page).toHaveURL(/\/app\/dashboard/);
  await expect(select).toHaveValue(value);
  await expect(select).toBeEnabled();
}

/** Resolve a seeded record code to its page via global search. */
export async function openByCode(page: Page, code: string) {
  const res = await page.request.get(`/api/v1/search?q=${encodeURIComponent(code)}`);
  expect(res.ok()).toBeTruthy();
  const items = ((await res.json()) as { results: Array<{ code: string; link: string }> }).results;
  const hit = items.find((i) => i.code === code);
  if (!hit) throw new Error(`${code} not visible to the current persona`);
  await page.goto(hit.link);
  await expect(page.getByText(code).first()).toBeVisible();
  return hit.link;
}

/** Click a workflow command in the TransitionBar, optionally filling the reason, and confirm. */
export async function runTransition(page: Page, label: string | RegExp, opts: { reason?: string; fill?: (dialog: ReturnType<Page["getByRole"]>) => Promise<void> } = {}) {
  await page.getByRole("button", { name: label }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  if (opts.fill) await opts.fill(dialog);
  if (opts.reason) await dialog.getByLabel(/Reason/).fill(opts.reason);
  await dialog.getByRole("button", { name: /Confirm/ }).click();
  await expect(dialog).toBeHidden({ timeout: 15_000 });
}

/** Choose the first <option> whose text contains `text`. */
export async function selectByText(select: Locator, text: string) {
  const value = await select.locator("option", { hasText: text }).first().getAttribute("value");
  if (!value) throw new Error(`Option ${text} not found`);
  await select.selectOption(value);
}

/** Find the id of the open review round for a document or change (uses the browser's session cookies). */
export async function openReviewId(page: Page, filter: { document_id?: string; change_id?: string }): Promise<string> {
  const qs = new URLSearchParams({ ...filter, status: "open" } as Record<string, string>).toString();
  const res = await page.request.get(`/api/v1/reviews?${qs}`);
  expect(res.ok()).toBeTruthy();
  const body = (await res.json()) as { items: Array<{ id: string }> };
  expect(body.items.length).toBeGreaterThan(0);
  return body.items[0].id;
}

/** Record a decision on a review page as the current persona. */
export async function decideReview(page: Page, reviewId: string, decision: "approve" | "request_changes", comment = "") {
  await page.goto(`/app/reviews/${reviewId}`);
  await expect(page.getByText("Your decision needed")).toBeVisible();
  if (decision === "request_changes") {
    await page.getByLabel("Request changes").check();
    await page.getByLabel("What needs to change").fill(comment);
  } else {
    await page.getByLabel("Approve this exact version").check();
    if (comment) await page.getByLabel("Comment (optional)").fill(comment);
  }
  await page.getByRole("button", { name: "Record decision" }).click();
  await expect(page.getByText("Your decision needed")).toBeHidden({ timeout: 15_000 });
}

export const idFromUrl = (url: string) => url.split("/").filter(Boolean).pop()!.split("?")[0];
