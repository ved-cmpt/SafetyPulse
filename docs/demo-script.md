# Demo script (about 10 minutes)

Every visitor gets a private, freshly seeded workspace. Dates in the seed are relative to the current
day, so "upcoming" and "overdue" items always look current. Reference codes such as `OBL-016` and
`PRC-003` are identical in every workspace. Switch personas at the bottom left (in the menu on a phone).
The in-app **Demo guide** (`/app/guide`) shows the same steps.

| Persona | Role | Departments |
|---|---|---|
| Morgan Hale | HSE Manager | all |
| Jordan Avery | HSE Manager | all |
| Casey Brooks | HSE Coordinator | all |
| Taylor Quinn | HSE Coordinator | Environment, Field Operations, Corporate HSE |
| Sam Okafor | Program Owner | Field Operations, Corporate HSE |
| Jamie Lindqvist | Program Owner | Landscaping, Environment, Corporate HSE |
| Robin Marsh | Stakeholder Reviewer | Field Operations, Corporate HSE |
| Avery Kim | Stakeholder Reviewer | Landscaping, Environment, Corporate HSE |
| Parker Lee | Read-only Viewer | Field Operations, Corporate HSE |
| Demo Administrator | Demo Administrator | all |

## 0. Start
Open the landing page and choose **Try the demo**. You arrive on the demo guide as Morgan Hale. Open
the dashboard and note the KPI definitions and the filter bar (department,
program, owner, period).

## The case study
1. On the landing page choose **Open case study** (or *Case study* in the app). Read the gap: `OBS-001` says "resolved" with no
   evidence, verifier or date.
2. *Work through the case* lists the next steps. **Continue as Sam Okafor** opens `ACT-001`. Resubmit it with a reference such as
   `DMS-9001 record list (fictional)`.
3. Switch to **Taylor Quinn** and verify it. Taylor also reviews `PROC-001` revision 3.0.
4. As **Morgan Hale**, review and finalize the minutes of `MTG-001`, approve `CHG-001` and give final approval to the procedure.
5. As **Sam Okafor**, start implementation; as **Casey Brooks**, publish the procedure. Complete the rollout actions.
6. The outcome stays blocked until the follow-up period ends. Open the completed case (`/app/case/completed`) to see a result.
7. Under *Documents*, download any file. Regenerate one after an edit: current status changes, finalized minutes do not.
8. Open the *Review queue* and filter by flag. A record with two flags is counted once in the total.

## 1. Program → obligation → evidence → independent acceptance → dashboard
1. Switch to **Sam Okafor**. Open *Programs* → `PRG-005 Procedure Review Program` → *Obligations*.
2. Open `OBL-016 Quarterly program documentation review`. Its next occurrence is due in the next few
   days. Open that occurrence and choose **Submit evidence** with a fictional reference (for example
   `DOC-REG-Q4`) and a summary.
3. Try to accept it yourself: the button is hidden. Calling the API directly returns
   `403 self_approval_forbidden`.
4. Switch to **Casey Brooks** (the assigned evidence reviewer). Open *Notifications*, follow the
   link, review the evidence and **Accept**. (Optionally **Return** it with a reason first to show
   the round trip.)
5. Return to the dashboard. *Evidence acceptance rate* and *Outstanding obligations* have changed.
   Each KPI shows its numerator and denominator.

## 2. Procedure revision → review → changes requested → resubmission → publication
1. As **Sam Okafor**, open *Documents* → `PRC-003 Document Control Procedure` → **New revision**.
   Edit the Markdown and **Submit for review**. Choose Robin Marsh as reviewer and Morgan Hale as
   final approver.
2. Switch to **Robin Marsh** → *Reviews* (awaiting me). Read the side-by-side diff against the
   effective version and choose **Request changes** with a comment.
3. Switch back to **Sam Okafor**. The revision shows *Changes requested*. Edit and resubmit; round 2
   starts and round 1 stays visible.
4. As **Robin Marsh**, approve. As **Morgan Hale**, give the final approval. Morgan cannot approve
   before Robin, and an approval against outdated content is rejected.
5. As **Casey Brooks**, **Publish**. The new revision becomes *Effective* and the previous one becomes
   *Superseded*. Open *Version history*, the *diff* view and the *print view*. Published content is
   read-only, and the database refuses edits.

## 3. Committee meeting → decision → action → completion → independent verification
1. As **Casey Brooks**, open *Committees* → `COM-02 Field Operations Safety Committee` →
   `MTG-005` (held). Record attendance, draft minutes, then **Record decision** with a follow-up
   action assigned to Sam Okafor.
2. As **Jordan Avery** (the chair), **Review** and **Finalize** the minutes. The minutes' author
   cannot review their own minutes. Amending finalized minutes later requires a reason and keeps
   both versions.
3. As **Sam Okafor**, open the new action from *Notifications*: **Start** → **Submit for
   verification** with a completion summary.
4. As **Casey Brooks**, **Verify** (or **Return** with a reason). The action timeline shows every
   step.

## 4. Change request → impact assessment → approval → implementation → effectiveness → closure
1. As **Casey Brooks**, open *Changes* → `CHG-002` (submitted) → **Begin assessment**. Complete
   the impact fields (people, processes, documentation, training, safety and environment, risk,
   implementation plan, success criteria, effectiveness plan).
2. **Send for review** with Robin Marsh as reviewer and Morgan Hale as final approver. The version is
   now frozen.
3. Approve as **Robin Marsh**, then as **Morgan Hale**. The change becomes *Approved*.
4. As **Sam Okafor** (owner), **Start implementation** with at least one action. A draft revision is
   created automatically for each document flagged "requires revision".
5. **Begin effectiveness review**, then **Record effectiveness**.
6. As **Morgan Hale**, try **Close**. The closure checklist lists the blockers: unverified actions and
   unpublished document revisions. Clear them, or record a documented exception for deferred document
   revisions only, then close.
   *Shortcut:* `CHG-005` is already in effectiveness review and shows a closure blocked by an
   incomplete action.

## 5. Excel workbook reflecting filtered records
1. As **Morgan Hale** (or Sam Okafor, to show scoped data), open the dashboard and pick a department
   and period. Choose **Export workbook**.
2. Open the `.xlsx`. The *Overview* sheet shows the organization, generated time and persona,
   timezone, period and filters, the same KPI values as the dashboard, and rows per sheet. The data
   sheets have frozen headers, filters and real date cells. *Quality Checks* recounts the figures with formulas.
3. As Sam Okafor the workbook contains only Field Operations and Corporate HSE records.

## Extras worth showing
* **Isolation:** open a private window, start a second demo, change something; the first window does
  not see it.
* **Read-only viewer:** Parker Lee sees effective documents and aggregate dashboards, no drafts and no
  buttons.
* **Program activation:** `PRG-007` is a draft. Sam can request activation; only a manager other than
  the owner can activate it.
* **Admin:** Demo Administrator → *Admin*: add a fictional user, **Run scheduled jobs now**, and view
  scheduler history.
* **Reset:** *Reset demo* at the bottom left replaces only your workspace.
