import type { ReactNode } from "react";
import { Link } from "react-router";
import { usePersonas, useSession } from "../../app/session";
import { CodeLink } from "../../components/domain";
import { Badge, ButtonLink, Card, Notice, PageHeader } from "../../components/ui";
import { label } from "../../lib/format";

function As({ persona }: { persona: string }) {
  return <Badge tone="accent">Switch to {persona}</Badge>;
}

function Journey({ n, title, intro, steps }: { n: number; title: string; intro: string; steps: ReactNode[] }) {
  return (
    <Card>
      <h2 className="text-base font-semibold text-ink">
        Journey {n}: {title}
      </h2>
      <p className="mt-1 text-sm text-slate-700">{intro}</p>
      <ol className="mt-3 list-decimal space-y-2 pl-5 text-sm">
        {steps.map((s, i) => (
          <li key={i}>{s}</li>
        ))}
      </ol>
    </Card>
  );
}

export default function GuidePage() {
  const { me } = useSession();
  const personas = usePersonas();
  return (
    <>
      <PageHeader title="Guided demo" subtitle="Start with the case study, or try one of four short journeys. Switch between people at the bottom left." />
      <Notice tone="info" title="Your private workspace">
        Everything here is fictional and private to this browser session{me ? ` (${me.workspace.name})` : ""}. Nothing you do affects other visitors. You can reset the workspace to the seeded data from the bottom left at any time.
      </Notice>
      <Card className="mt-4">
        <h2 className="text-base font-semibold text-ink">Start here: a finding marked “resolved” without evidence</h2>
        <p className="mt-1 max-w-3xl text-sm text-slate-700">
          The case page lists the next steps in order and switches you to the person who can take each one. The <Link className="underline" to="/app/case/completed">completed case</Link> shows the same trail finished, with a follow-up result.
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <ButtonLink to="/app/case" variant="primary">
            Open case study
          </ButtonLink>
          <ButtonLink to="/app/queue">Review queue</ButtonLink>
        </div>
      </Card>
      <section aria-labelledby="personas-h" className="mt-6">
        <h2 id="personas-h" className="mb-2 text-sm font-semibold">
          Personas
        </h2>
        <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-5">
          {(personas.data ?? []).map((p) => (
            <li key={p.id} className="rounded-md border border-slate-200 bg-white p-2 text-xs">
              <p className="font-semibold">{p.display_name}</p>
              <p className="text-slate-600">
                {label(p.role)} · {p.department.name}
              </p>
              <p className="mt-1 text-slate-700">{p.persona_summary}</p>
            </li>
          ))}
        </ul>
      </section>
      <div className="mt-6 grid gap-4 xl:grid-cols-2">
        <Journey
          n={1}
          title="Evidence for a recurring obligation"
          intro="Plan & Do: a program owner submits evidence; an independent coordinator accepts it, and the dashboard updates."
          steps={[
            <>
              <As persona="Sam Okafor (program owner)" /> Open <CodeLink code="OBL-016" /> and its current occurrence.
            </>,
            <>Start the occurrence, then submit evidence (summary, date performed, a fictional reference).</>,
            <>
              <As persona="Casey Brooks (coordinator)" /> Open <Link className="underline" to="/app/obligations?view=occurrences&status=evidence_submitted">occurrences awaiting acceptance</Link> and accept the evidence — or return it with a reason.
            </>,
            <>
              Check the <Link className="underline" to="/app/dashboard">dashboard</Link>: outstanding obligations and acceptance rate change.
            </>,
          ]}
        />
        <Journey
          n={2}
          title="Document review and publication"
          intro="Do & Check: a procedure revision goes through review, changes are requested, the author revises and the coordinator publishes."
          steps={[
            <>
              <As persona="Sam Okafor" /> Open <CodeLink code="PRC-003" />, start a new revision, edit the text and submit it with Robin Marsh as reviewer.
            </>,
            <>
              <As persona="Robin Marsh (reviewer)" /> In <Link className="underline" to="/app/reviews?status=awaiting_me">My reviews</Link>, compare the versions and request changes with a comment.
            </>,
            <>
              <As persona="Sam Okafor" /> Revise and resubmit. <As persona="Robin Marsh" /> Approve.
            </>,
            <>
              <As persona="Casey Brooks" /> Publish the approved revision. The previous version is superseded and stays in history. Also see <CodeLink code="CHK-001" /> (changes requested) and <CodeLink code="PRC-002" /> (in review).
            </>,
          ]}
        />
        <Journey
          n={3}
          title="Committee decision to verified action"
          intro="Check & Act: a held meeting records a decision; its follow-up action is completed and independently verified."
          steps={[
            <>
              <As persona="Casey Brooks" /> Open <CodeLink code="MTG-005" /> (held). Record attendance, draft minutes and record a decision with a follow-up action assigned to Sam Okafor.
            </>,
            <>
              <As persona="Sam Okafor" /> Open the action from notifications, start it and submit it with a completion summary.
            </>,
            <>
              <As persona="Casey Brooks" /> Verify the action. Then send the minutes for review; <As persona="Morgan Hale (manager)" /> reviews, and the coordinator finalizes.
            </>,
            <>
              Print the minutes from the meeting page. <CodeLink code="MTG-004" /> shows minutes in draft; <CodeLink code="MTG-002" /> shows finalized minutes.
            </>,
          ]}
        />
        <Journey
          n={4}
          title="Change request through effectiveness review"
          intro="Plan–Do–Check–Act: a change is assessed, reviewed by stakeholders, implemented through actions and checked for effectiveness."
          steps={[
            <>
              <As persona="Casey Brooks" /> Open <CodeLink code="CHG-002" /> (submitted), begin assessment, complete the impact assessment and send it for review.
            </>,
            <>
              <As persona="each reviewer" /> Approve in <Link className="underline" to="/app/reviews?status=awaiting_me">My reviews</Link>. The final approver (a manager) signs off last.
            </>,
            <>
              <As persona="Casey Brooks" /> Start implementation with required actions; complete and verify them, record the effectiveness result.
            </>,
            <>
              <As persona="Morgan Hale" /> Close the change. Compare <CodeLink code="CHG-005" />, whose closure is blocked by an incomplete action, and <CodeLink code="CHG-006" /> (closed).
            </>,
          ]}
        />
      </div>
      <Card className="mt-4">
        <h2 className="text-base font-semibold text-ink">Download the documents</h2>
        <p className="mt-1 text-sm text-slate-700">
          The case page offers the program proposal and committee packet in Word and PDF, briefing slides in PowerPoint and PDF, and the Excel workbook. The dashboard and <Link className="underline" to="/app/reports">Reports</Link> export the workbook with your current filters. Files contain only records you can open.
        </p>
      </Card>
      <Card className="mt-4">
        <h2 className="text-base font-semibold text-ink">Try the permission boundaries</h2>
        <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-slate-700">
          <li>
            <strong>Parker Lee (viewer)</strong> sees the dashboard, programs and effective documents but no create, approve or export buttons.
          </li>
          <li>
            <strong>Robin Marsh (reviewer)</strong> sees only assigned reviews and actions.
          </li>
          <li>
            Draft program <CodeLink code="PRG-007" /> needs a manager to activate it; archived <CodeLink code="PRG-008" /> is read-only.
          </li>
          <li>
            <strong>Riley Demo (demo admin)</strong> can manage synthetic users and run reminder jobs in <Link className="underline" to="/app/admin">Admin</Link>.
          </li>
        </ul>
      </Card>
    </>
  );
}
