import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { decideReview, openByCode, openReviewId, idFromUrl, runTransition, selectByText, startDemo, switchPersona } from "./helpers";

const next = (page: Page) => page.getByRole("region", { name: "Next step" });
const steps = (page: Page) => page.getByRole("listitem").filter({ hasText: "(done)" });

test("the open case walks from a returned action to a waiting measure", async ({ page }) => {
  test.setTimeout(150_000);
  await startDemo(page);
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Case study" }).click();
  await expect(page.getByText("Building walkthrough: materials stored in the designated access route, level 2 east. Resolved.")).toBeVisible();
  await expect(page.getByText("Outcome pending")).toBeVisible();

  // 1. The next step names the persona, switches to it and opens the record.
  await next(page).getByRole("button", { name: /Continue as Sam Okafor/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("ACT-001");
  await expect(page.getByText("No evidence reference")).toBeVisible();
  await runTransition(page, "Submit for verification", {
    fill: async (d) => {
      await d.getByLabel("Completion summary").fill("Seven records reviewed. Three have no evidence reference.");
      await d.getByLabel("Evidence reference").fill("DMS-4201 follow-up record review (fictional)");
    },
  });
  await expect(page.getByText("Attempt 2")).toBeVisible();
  const actionUrl = page.url();

  // 2. Verified by someone else, reopened, then submitted and verified again. Every attempt stays.
  await switchPersona(page, "Taylor Quinn");
  await page.goto(actionUrl);
  await runTransition(page, /^Verify$/);
  await runTransition(page, "Reopen", { reason: "The list leaves out one record." });
  await expect(page.getByText("Reopened once")).toBeVisible();
  await page.goto("/app/queue?flag=reopened");
  await expect(page.getByRole("link", { name: /ACT-001/ })).toBeVisible();
  await switchPersona(page, "Sam Okafor");
  await page.goto(actionUrl);
  await runTransition(page, "Submit for verification", {
    fill: async (d) => {
      await d.getByLabel("Completion summary").fill("Eight records reviewed. Three have no evidence reference.");
      await d.getByLabel("Evidence reference").fill("DMS-4201 rev 2 (fictional)");
    },
  });
  await switchPersona(page, "Taylor Quinn");
  await page.goto(actionUrl);
  await runTransition(page, /^Verify$/);
  await expect(page.getByText("Attempt 1")).toBeVisible();
  await expect(page.getByText("Attempt 3")).toBeVisible();

  // 3. Procedure review and change decision.
  const docUrl = await openByCode(page, "PROC-001");
  await decideReview(page, await openReviewId(page, { document_id: idFromUrl(docUrl) }), "approve");
  await switchPersona(page, "Morgan Hale");
  await decideReview(page, await openReviewId(page, { document_id: idFromUrl(docUrl) }), "approve");
  const changeUrl = await openByCode(page, "CHG-001");
  await decideReview(page, await openReviewId(page, { change_id: idFromUrl(changeUrl) }), "approve");

  // 4. The minutes are reviewed and finalized by the chair, who did not write them.
  await openByCode(page, "MTG-001");
  await runTransition(page, "Approve minutes review");
  await runTransition(page, "Finalize minutes");

  // 5. Implementation creates the rollout work; the outcome stays pending until the follow-up period ends.
  await switchPersona(page, "Sam Okafor");
  await page.goto(changeUrl);
  await expect(page.getByRole("tab", { name: "Communications" })).toBeVisible();
  await runTransition(page, "Start implementation", {
    fill: async (d) => {
      await d.getByLabel("Title").fill("Brief supervisors on the revised record");
      await selectByText(d.getByLabel("Assignee"), "Sam Okafor");
      await d.getByLabel("Completion criteria").fill("Attendance list filed for each supervisor group.");
    },
  });
  await page.goto("/app/case");
  await expect(page.getByText("Outcome pending")).toBeVisible();
  await expect(steps(page)).toHaveCount(9);
  const summary = await page.request.get("/api/v1/cases");
  const id = ((await summary.json()) as Array<{ id: string; kind: string }>).find((c) => c.kind === "starting")!.id;
  const body = (await (await page.request.get(`/api/v1/cases/${id}`)).json()) as { measure: { result_display: string | null } };
  expect(body.measure.result_display).toBeNull();
});

test("the completed case traces one observation to its measure", async ({ page }) => {
  await startDemo(page);
  await page.goto("/app/case/completed");
  for (const code of ["MTG-101", "ACT-101", "CHG-101", "PROC-101", "IMP-101"]) await expect(page.getByRole("link", { name: code, exact: true }).first()).toBeVisible();
  await expect(page.getByText("7 of 8 reviewed submissions")).toBeVisible();
  await expect(page.getByText("5 of 8 reviewed submissions")).toBeVisible();
});

test("the landing page opens the case study and has no accessibility violations", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  const { default: Axe } = await import("@axe-core/playwright");
  expect((await new Axe({ page }).analyze()).violations.map((v) => v.id)).toEqual([]);
  await page.getByRole("button", { name: "Open case study" }).first().click();
  await expect(page).toHaveURL(/\/app\/case$/, { timeout: 30_000 });
  await expect(page.getByRole("heading", { name: /Findings marked/ })).toBeVisible();
});

test("the case documents download in every format", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Casey Brooks");
  await page.goto("/app/case");
  const wanted: Array<[string, RegExp, string]> = [
    ["Program proposal, Word", /^safetypulse-program-chg-001-.*\.docx$/, "PK"],
    ["Program proposal, PDF", /\.pdf$/, "%PDF"],
    ["Committee packet, Word", /^safetypulse-committee-mtg-001-.*\.docx$/, "PK"],
    ["Committee packet, PDF", /\.pdf$/, "%PDF"],
    ["Briefing slides, PowerPoint", /^safetypulse-briefing-chg-001-.*\.pptx$/, "PK"],
    ["Briefing slides, PDF", /\.pdf$/, "%PDF"],
    ["Management workbook, Excel", /\.xlsx$/, "PK"],
  ];
  for (const [button, name, magic] of wanted) {
    const waiting = page.waitForEvent("download");
    await page.getByRole("button", { name: button }).click();
    const file = await waiting;
    expect(file.suggestedFilename()).toMatch(name);
    const { readFile } = await import("node:fs/promises");
    expect((await readFile(await file.path())).subarray(0, magic.length).toString()).toBe(magic);
  }
});

test("a read-only persona sees published records only", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Parker Lee");
  await page.goto("/app/case");
  await expect(page.getByText("5 of 6 linked records are not available here.", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: "PROC-001", exact: true })).toBeVisible();
  await expect(page.getByText("3.0")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "CHG-001", exact: true })).toHaveCount(0);
});

test("queue flags overlap and the total counts each record once", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Casey Brooks");
  await page.goto("/app/queue");
  const flags = page.getByRole("list", { name: "Show records with this flag" });
  const total = Number((await flags.getByRole("button", { name: /All records/ }).innerText()).match(/\d+/)![0]);
  await expect(page.getByRole("table").locator("tbody tr")).toHaveCount(total);
  await flags.getByRole("button", { name: /Returned/ }).click();
  await expect(page).toHaveURL(/flag=returned/);
  await expect(page.getByRole("link", { name: /ACT-001/ })).toBeVisible();
});

test("case and queue pages have no accessibility violations", async ({ page }) => {
  await startDemo(page);
  for (const path of ["/app/case", "/app/case/completed", "/app/queue"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(r.violations.map((v) => `${path} ${v.id}: ${v.nodes[0].html}`)).toEqual([]);
  }
});
