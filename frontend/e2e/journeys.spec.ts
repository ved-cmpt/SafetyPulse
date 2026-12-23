import { expect, test } from "@playwright/test";
import { decideReview, idFromUrl, openByCode, openReviewId, runTransition, selectByText, startDemo, switchPersona } from "./helpers";

test.describe.configure({ timeout: 180_000 });

test("journey 1: obligation evidence is submitted and independently accepted", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Casey Brooks");
  const before = Number(await page.getByTestId("metric-outstanding_obligations").innerText());

  await switchPersona(page, "Sam Okafor");
  await openByCode(page, "OBL-016");
  await page.getByRole("row").filter({ hasText: "Not started" }).getByRole("link").first().click();
  await expect(page).toHaveURL(/\/app\/occurrences\//);
  const occurrenceUrl = page.url();
  await page.getByRole("button", { name: "Submit evidence" }).click();
  await page.getByLabel("Evidence summary").fill("Quarterly documentation review completed; three procedures confirmed current.");
  await page.getByLabel("Document link or reference (fictional)").fill("DMS://demo/hse/q4-documentation-review");
  await page.getByRole("button", { name: "Submit evidence" }).click();
  await expect(page.getByText("Evidence submitted for independent review")).toBeVisible();
  // The owner cannot accept their own evidence.
  await expect(page.getByRole("button", { name: "Accept evidence" })).toHaveCount(0);

  await switchPersona(page, "Casey Brooks");
  await page.goto(occurrenceUrl);
  await runTransition(page, "Accept evidence");
  await expect(page.getByText("Accepted").first()).toBeVisible();

  await page.goto("/app/dashboard");
  await expect(page.getByTestId("metric-outstanding_obligations")).toHaveText(String(before - 1));
});

async function submitRevision(page: import("@playwright/test").Page, buttonLabel: string) {
  await runTransition(page, buttonLabel, {
    fill: async (dialog) => {
      await dialog.getByRole("group", { name: "Required reviewers" }).getByLabel(/Robin Marsh/).check();
      await selectByText(dialog.getByLabel("HSE manager final approver"), "Morgan Hale");
    },
  });
}

test("journey 2: document revision is reviewed, revised, approved and published", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Sam Okafor");
  const docUrl = await openByCode(page, "PRC-003");
  const docId = idFromUrl(docUrl);
  const effectiveBefore = await page.getByText(/^Effective v/).first().innerText();

  await page.getByRole("button", { name: "Start new revision" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Change summary").fill("Clarify record retention");
  await dialog.getByRole("button", { name: "Create draft" }).click();
  await expect(dialog).toBeHidden();
  await page.getByRole("button", { name: "Edit draft" }).click();
  const editor = page.getByLabel("Revision text (Markdown)");
  await editor.fill(`${await editor.inputValue()}\n\n## Retention\n\nControlled records are kept for a fictional period of three years.\n`);
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByRole("button", { name: "Edit draft" })).toBeVisible();
  await submitRevision(page, "Submit for review");

  await switchPersona(page, "Robin Marsh");
  const round1 = await openReviewId(page, { document_id: docId });
  await page.goto(`/app/reviews/${round1}`);
  await page.getByRole("tab", { name: /Changes|Compare|Differences/ }).first().click().catch(() => undefined);
  await decideReview(page, round1, "request_changes", "Please state who approves early disposal.");
  await expect(page.getByText("Changes requested").first()).toBeVisible();

  await switchPersona(page, "Sam Okafor");
  await page.goto(docUrl);
  await expect(page.getByText("Changes requested").first()).toBeVisible();
  await page.getByRole("button", { name: "Edit draft" }).click();
  await editor.fill(`${await editor.inputValue()}\nEarly disposal requires HSE manager approval.\n`);
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByRole("button", { name: "Edit draft" })).toBeVisible();
  await submitRevision(page, "Resubmit for review");

  await switchPersona(page, "Robin Marsh");
  const round2 = await openReviewId(page, { document_id: docId });
  expect(round2).not.toBe(round1);
  await decideReview(page, round2, "approve");

  await switchPersona(page, "Morgan Hale");
  await decideReview(page, round2, "approve", "Final sign-off.");

  await switchPersona(page, "Casey Brooks");
  await page.goto(docUrl);
  await runTransition(page, "Publish revision");
  await expect(page.getByText(/^Effective v/).first()).not.toHaveText(effectiveBefore);
  await expect(page.getByText("Superseded").first()).toBeVisible();
});

test("journey 3: committee decision creates an action that is completed and verified; minutes finalized", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Casey Brooks");
  const meetingUrl = await openByCode(page, "MTG-005");

  await page.getByRole("button", { name: "Record decision" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Decision").fill("Add a pre-task briefing check to weekly site walks.");
  await dialog.getByLabel("Title").fill("Update the site walk checklist");
  await selectByText(dialog.getByLabel("Owner"), "Sam Okafor");
  await dialog.getByLabel("Completion criteria").fill("Checklist updated and shared with all crews.");
  await dialog.getByRole("button", { name: "Save decision" }).click();
  await expect(dialog).toBeHidden();
  const actionLink = page.getByRole("link", { name: /Update the site walk checklist/ });
  await expect(actionLink).toBeVisible();
  const actionUrl = (await actionLink.getAttribute("href"))!;

  await page.getByRole("button", { name: /Draft minutes|Edit draft minutes/ }).click();
  await page.getByRole("button", { name: "Save minutes" }).click();
  await expect(page.getByText("Minutes saved")).toBeVisible();

  await switchPersona(page, "Sam Okafor");
  await page.goto(actionUrl);
  await expect(page.getByText("Meeting decision").first()).toBeVisible();
  await runTransition(page, /^Start$/);
  await runTransition(page, "Submit for verification", {
    fill: async (d) => {
      await d.getByLabel("Completion summary").fill("Checklist v2 issued to crews on the fictional site.");
      await d.getByLabel("Evidence reference").fill("DMS-3301 checklist v2 (fictional)");
    },
  });
  await expect(page.getByText("Submitted").first()).toBeVisible();
  await expect(page.getByRole("button", { name: /^Verify$/ })).toHaveCount(0);

  await switchPersona(page, "Casey Brooks");
  await page.goto(actionUrl);
  await runTransition(page, /^Verify$/);
  await expect(page.getByText("Verified").first()).toBeVisible();

  await switchPersona(page, "Morgan Hale");
  await page.goto(meetingUrl);
  await runTransition(page, "Approve minutes review");
  await runTransition(page, "Finalize minutes");
  const trail = page.getByRole("region", { name: /Approval trail for minutes/ });
  await expect(trail.getByRole("listitem").filter({ hasText: "Finalized" })).toContainText("Morgan Hale");
  await expect(page.getByRole("button", { name: "Finalize minutes" })).toHaveCount(0);
});

test("journey 4: change request through review, implementation, effectiveness and closure", async ({ page }) => {
  await startDemo(page);
  await switchPersona(page, "Casey Brooks");
  const changeUrl = await openByCode(page, "CHG-002");
  const changeId = idFromUrl(changeUrl);

  await runTransition(page, "Begin impact assessment");
  await runTransition(page, "Send for stakeholder review", {
    fill: async (dialog) => {
      await dialog.getByRole("group", { name: "Required reviewers" }).getByLabel(/Robin Marsh/).check();
      await selectByText(dialog.getByLabel("HSE manager final approver"), "Morgan Hale");
    },
  });
  await expect(page.getByText("Stakeholder review", { exact: true }).first()).toBeVisible();

  await switchPersona(page, "Robin Marsh");
  const review = await openReviewId(page, { change_id: changeId });
  await decideReview(page, review, "approve");
  await switchPersona(page, "Morgan Hale");
  await decideReview(page, review, "approve", "Approved for pilot.");

  await switchPersona(page, "Casey Brooks");
  await page.goto(changeUrl);
  await expect(page.getByText("Approved", { exact: true }).first()).toBeVisible();
  await runTransition(page, "Start implementation", {
    fill: async (dialog) => {
      await dialog.getByLabel("Title").fill("Pilot the digital briefing form");
      await selectByText(dialog.getByLabel("Assignee"), "Sam Okafor");
      await dialog.getByLabel("Completion criteria").fill("One crew uses the form for two weeks.");
    },
  });
  const actionLink = page.getByRole("link", { name: /Pilot the digital briefing form/ }).first();
  await page.getByRole("tab", { name: /Actions/ }).click();
  const actionUrl = (await actionLink.getAttribute("href"))!;

  await switchPersona(page, "Sam Okafor");
  await page.goto(actionUrl);
  await runTransition(page, "Submit for verification", {
    fill: async (d) => {
      await d.getByLabel("Completion summary").fill("Pilot crew used the form for two weeks.");
      await d.getByLabel("Evidence reference").fill("DMS-3302 pilot log (fictional)");
    },
  });
  await switchPersona(page, "Casey Brooks");
  await page.goto(actionUrl);
  await runTransition(page, /^Verify$/);

  await page.goto(changeUrl);
  await runTransition(page, "Begin effectiveness review");
  await runTransition(page, "Record effectiveness result", {
    fill: async (dialog) => {
      await dialog.getByLabel("Effectiveness result").fill("Late records fell from 14% to 6% in the pilot window (fictional).");
      await dialog.getByLabel("Outcome").selectOption("effective");
    },
  });

  await switchPersona(page, "Morgan Hale");
  await page.goto(changeUrl);
  await runTransition(page, "Close change", {
    fill: async (dialog) => {
      await dialog.getByLabel(/exception rationale/).fill("Linked procedure update is tracked separately under the document review cycle.");
    },
  });
  await expect(page.getByText("Closed", { exact: true }).first()).toBeVisible();
});
