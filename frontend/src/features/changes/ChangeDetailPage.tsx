import { useState } from "react";
import { Link, useParams } from "react-router";
import { CheckCircle2, Circle, FilePlus2, Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "../../lib/api";
import { addDays, fmtDate, fmtDateTime, label } from "../../lib/format";
import { enumOptions, useApi } from "../../lib/hooks";
import { can, changeTransitions } from "../../lib/permissions";
import type { ChangeDetail, ReviewOut } from "../../lib/types";
import { useMe, useSession } from "../../app/session";
import { ApprovalTrail, AuditTimeline, MultiUserPicker, signoff, trail, UserSelect } from "../../components/domain";
import { TransitionBar } from "../../components/TransitionBar";
import { Button, ButtonLink, Card, Checkbox, DataTable, DefinitionList, ErrorState, LoadingBlock, Notice, PageHeader, RecordLink, Select, StatusBadge, TabPanel, Tabs, TextArea, TextInput } from "../../components/ui";
import { Downloads } from "../../components/Downloads";
import { Communications } from "./Communications";
import { ChangePipeline } from "./ChangesPage";
import { ChangeVersionView } from "./ChangeVersionView";

interface ImplAction {
  title: string;
  assignee_id: string;
  due_date: string;
  completion_criteria: string;
  priority: string;
  is_required: boolean;
}

type Tab = "proposal" | "versions" | "reviews" | "actions" | "communications" | "closure";

function ChangeTrail({ c }: { c: ChangeDetail }) {
  const version = c.versions?.[0];
  const latest = (c.reviews ?? []).filter((r) => r.version_number === version?.version_number).sort((a, b) => b.round_number - a.round_number)[0];
  const round = useApi<ReviewOut>(latest ? `/reviews/${latest.id}` : null).data;
  const steps = [
    { label: "Submitted", who: version?.frozen_at ? c.proposer.display_name : null, at: version?.frozen_at },
    { label: "Reviewed", ...signoff(round, "reviewers") },
    { label: "Approved", ...signoff(round, "final") },
    { label: "Implementation", who: c.implementation_started_at ? c.owner.display_name : null, at: c.implementation_started_at },
    { label: "Effectiveness", who: c.effectiveness_outcome ? label(c.effectiveness_outcome) : null, at: c.effectiveness_reviewed_at },
    { label: "Closed", at: c.closed_at },
  ];
  return <ApprovalTrail title={`Approval trail for proposal version ${version?.version_number ?? 1}`} steps={trail(steps, !["closed", "rejected", "withdrawn"].includes(c.status))} />;
}

export default function ChangeDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const me = useMe();
  const q = useApi<ChangeDetail>(`/changes/${id}`);
  const [tab, setTab] = useState<Tab>("proposal");
  // transition extras
  const [reviewers, setReviewers] = useState<string[]>([]);
  const [consulted, setConsulted] = useState<string[]>([]);
  const [finalApprover, setFinalApprover] = useState("");
  const [due, setDue] = useState(addDays(me.workspace.today, 10));
  const [effDue, setEffDue] = useState(addDays(me.workspace.today, 30));
  const [effResult, setEffResult] = useState("");
  const [effOutcome, setEffOutcome] = useState("");
  const [exception, setException] = useState("");
  const blank: ImplAction = { title: "", assignee_id: "", due_date: addDays(me.workspace.today, 21), completion_criteria: "", priority: "medium", is_required: true };
  const [actions, setActions] = useState<ImplAction[]>([blank]);

  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const c = q.data;
  const current = c.versions?.[0];
  const party = !!viewer && [c.proposer.id, c.owner.id].includes(viewer.id);
  const canEditDraft = c.status === "draft" && !!current && !current.frozen_at && (party || ["hse_coordinator", "hse_manager"].includes(viewer?.role ?? ""));
  const canRevise = ["draft", "impact_assessment", "rejected"].includes(c.status) && !!current?.frozen_at && (party || ["hse_coordinator", "hse_manager"].includes(viewer?.role ?? ""));

  const extraFields = (t: string) => {
    switch (t) {
      case "send_for_review":
        return (
          <div className="space-y-3">
            <MultiUserPicker legend="Required reviewers" value={reviewers} onChange={setReviewers} excludeIds={[c.proposer.id, c.owner.id]} hint="Each must approve this exact proposal version." />
            <MultiUserPicker legend="Consulted stakeholders (optional)" value={consulted} onChange={setConsulted} excludeIds={[...reviewers]} />
            <UserSelect label="HSE manager final approver" required value={finalApprover} onChange={setFinalApprover} roles={["hse_manager"]} excludeIds={[c.proposer.id, c.owner.id]} />
            <TextInput label="Review due date" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
          </div>
        );
      case "start_implementation":
        return (
          <div className="space-y-3">
            <p className="text-sm text-slate-700">Define the implementation actions. Required actions must be independently verified before the change can close. Draft revisions are created for documents marked “revision required”.</p>
            {actions.map((a, i) => (
              <fieldset key={i} className="space-y-2 rounded-md border border-slate-200 p-3">
                <legend className="px-1 text-xs font-semibold">Action {i + 1}</legend>
                <TextInput label="Title" value={a.title} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
                <div className="grid gap-2 sm:grid-cols-2">
                  <UserSelect label="Assignee" value={a.assignee_id} onChange={(v) => setActions(actions.map((x, j) => (j === i ? { ...x, assignee_id: v } : x)))} />
                  <TextInput label="Due date" type="date" value={a.due_date} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, due_date: e.target.value } : x)))} />
                  <Select label="Priority" value={a.priority} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, priority: e.target.value } : x)))} options={enumOptions(["low", "medium", "high", "critical"], label)} />
                  <div className="flex items-end pb-2">
                    <Checkbox label="Required for closure" checked={a.is_required} onChange={(v) => setActions(actions.map((x, j) => (j === i ? { ...x, is_required: v } : x)))} />
                  </div>
                </div>
                <TextArea label="Completion criteria" rows={2} value={a.completion_criteria} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, completion_criteria: e.target.value } : x)))} />
                {actions.length > 1 ? (
                  <Button size="sm" variant="ghost" icon={<Trash2 className="h-4 w-4" aria-hidden />} onClick={() => setActions(actions.filter((_, j) => j !== i))}>
                    Remove
                  </Button>
                ) : null}
              </fieldset>
            ))}
            <Button size="sm" icon={<Plus className="h-4 w-4" aria-hidden />} onClick={() => setActions([...actions, blank])}>
              Add another action
            </Button>
          </div>
        );
      case "begin_effectiveness_review":
        if (c.follow_up_end) return <p className="text-sm text-slate-700">The follow-up period runs from {fmtDate(c.follow_up_start)} to {fmtDate(c.follow_up_end)}. The outcome can be recorded after it ends.</p>;
        return <TextInput label="Effectiveness review due" type="date" value={effDue} onChange={(e) => setEffDue(e.target.value)} />;
      case "record_effectiveness":
        return (
          <div className="space-y-3">
            <TextArea label="Effectiveness result" required value={effResult} onChange={(e) => setEffResult(e.target.value)} hint="Compare against the success criteria. Do not infer causation from a before/after comparison alone." />
            <Select label="Outcome" required value={effOutcome} onChange={(e) => setEffOutcome(e.target.value)} options={enumOptions(["effective", "partially_effective", "not_effective"], label)} placeholder="Select outcome" />
          </div>
        );
      case "close":
        return (
          <div className="space-y-3">
            {c.closure ? <ClosureList c={c} /> : null}
            <TextArea
              label="Documented exception rationale (optional)"
              value={exception}
              onChange={(e) => setException(e.target.value)}
              hint="Only waives unpublished linked document revisions. Required actions must still be verified, or canceled by a manager with a reason."
            />
          </div>
        );
      default:
        return null;
    }
  };

  const buildExtra = (t: string): Record<string, unknown> | string | null => {
    switch (t) {
      case "send_for_review":
        if (!reviewers.length) return "Choose at least one required reviewer.";
        if (!finalApprover) return "Choose an HSE manager final approver.";
        return { reviewer_ids: reviewers, consulted_ids: consulted, final_approver_id: finalApprover, due_date: due };
      case "start_implementation": {
        const filled = actions.filter((a) => a.title.trim());
        if (!filled.length) return "Define at least one implementation action.";
        if (filled.some((a) => !a.assignee_id || !a.due_date || a.completion_criteria.trim().length < 3)) return "Each action needs an assignee, due date and completion criteria.";
        return { actions: filled };
      }
      case "begin_effectiveness_review":
        return c.follow_up_end ? null : { effectiveness_due_date: effDue };
      case "record_effectiveness":
        if (effResult.trim().length < 3) return "Describe the effectiveness result.";
        if (!effOutcome) return "Choose an outcome.";
        return { effectiveness_result: effResult, effectiveness_outcome: effOutcome };
      case "close":
        return exception.trim() ? { closure_exception_rationale: exception.trim() } : null;
      default:
        return null;
    }
  };

  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Changes", to: "/app/changes" }, { label: c.code }]}
        title={
          <>
            <span className="mr-2 font-mono text-base text-slate-500">{c.code}</span>
            {c.title}
          </>
        }
        meta={<ChangePipeline status={c.status} />}
        actions={
          <>
            {canEditDraft ? (
              <ButtonLink to={`/app/changes/${c.id}/edit`} icon={<Pencil className="h-4 w-4" aria-hidden />}>
                Edit draft
              </ButtonLink>
            ) : null}
            {canRevise ? (
              <ButtonLink to={`/app/changes/${c.id}/revise`} icon={<FilePlus2 className="h-4 w-4" aria-hidden />}>
                New proposal version
              </ButtonLink>
            ) : null}
            <TransitionBar specs={changeTransitions(viewer, c)} onSubmit={(p) => api.post(`/changes/${c.id}/transitions`, { ...p, expected_version: c.version })} extraFields={extraFields} buildExtra={buildExtra} />
          </>
        }
      />
      {c.decision_reason && ["rejected", "withdrawn", "draft"].includes(c.status) ? (
        <div className="mb-4">
          <Notice tone={c.status === "rejected" ? "danger" : "warning"} title={c.status === "draft" ? "Returned to draft" : label(c.status)}>
            {c.decision_reason}
            {c.status === "rejected" ? " — the proposal history is retained and a revised version may be resubmitted." : ""}
          </Notice>
        </div>
      ) : null}
      <ChangeTrail c={c} />
      <Tabs<Tab>
        label="Change sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "proposal", label: `Proposal v${current?.version_number ?? 1}` },
          { id: "versions", label: "Versions", count: c.versions?.length },
          { id: "reviews", label: "Reviews", count: c.reviews?.length },
          { id: "actions", label: "Actions", count: c.actions?.length },
          { id: "communications", label: "Communications" },
          { id: "closure", label: "Closure checklist" },
        ]}
      />
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <TabPanel id={tab}>
            {tab === "proposal" ? <Card>{current ? <ChangeVersionView v={current} /> : <p className="text-sm">No proposal content.</p>}</Card> : null}
            {tab === "versions" ? (
              <div className="space-y-3">
                {(c.versions ?? []).map((v) => (
                  <details key={v.id} className="rounded border border-rule bg-white p-4" open={v.id === current?.id}>
                    <summary className="cursor-pointer text-sm font-medium">
                      Version {v.version_number} · created {fmtDateTime(v.created_at)} {v.id === c.approved_version_id ? "· ✓ approved version" : ""}
                    </summary>
                    <div className="mt-3">
                      <ChangeVersionView v={v} />
                    </div>
                  </details>
                ))}
              </div>
            ) : null}
            {tab === "reviews" ? (
              c.reviews?.length ? (
                <DataTable
                  caption="Review rounds for this change"
                  rows={c.reviews}
                  rowKey={(r) => r.id}
                  columns={[
                    { header: "Review", cell: (r) => <RecordLink to={`/app/reviews/${r.id}`} code={r.code} title={`Round ${r.round_number}`} /> },
                    { header: "Proposal version", cell: (r) => (r.version_number ? `v${r.version_number}` : "—") },
                    { header: "Due", cell: (r) => fmtDate(r.due_date) },
                    { header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
                  ]}
                />
              ) : (
                <p className="text-sm text-slate-600">No stakeholder review yet. An HSE coordinator sends the change for review after impact assessment.</p>
              )
            ) : null}
            {tab === "actions" ? (
              <div className="space-y-3">
                {c.actions?.length ? (
                  <DataTable
                    caption="Change actions"
                    rows={c.actions}
                    rowKey={(a) => a.id}
                    columns={[
                      { header: "Action", cell: (a) => <RecordLink to={`/app/actions/${a.id}`} code={a.code} title={a.title} /> },
                      { header: "Assignee", cell: (a) => a.assignee.display_name },
                      { header: "Due", cell: (a) => fmtDate(a.due_date) },
                      { header: "Required", cell: (a) => (a.is_required ? "Yes" : "No") },
                      { header: "Status", cell: (a) => <StatusBadge status={a.status} /> },
                    ]}
                  />
                ) : (
                  <p className="text-sm text-slate-600">Actions are created when implementation starts.</p>
                )}
                {can(viewer, "actions.create") && ["approved", "implementation", "effectiveness_review"].includes(c.status) ? (
                  <Link className="text-sm text-teal-800 underline" to={`/app/actions/new?source_type=change_request&source_id=${c.id}`}>
                    Add another action for this change
                  </Link>
                ) : null}
              </div>
            ) : null}
            {tab === "communications" ? <Communications changeId={c.id} canEdit={!c.closed_at && (party || ["hse_coordinator", "hse_manager"].includes(viewer?.role ?? ""))} /> : null}
            {tab === "closure" ? <Card title="Closure readiness">{c.closure ? <ClosureList c={c} /> : <p className="text-sm text-slate-600">The closure checklist applies once implementation has started.</p>}</Card> : null}
          </TabPanel>
        </div>
        <div className="space-y-4">
          <Card title="Change details">
            <DefinitionList
              columns={1}
              items={[
                ["Proposer", c.proposer.display_name],
                ["Owner", c.owner.display_name],
                ["Department", c.department.name],
                ["Target date", fmtDate(c.target_date)],
                ["Approved", fmtDateTime(c.approved_at)],
                ["Implementation started", fmtDateTime(c.implementation_started_at)],
                ["Teams affected", c.affected_teams?.length ? c.affected_teams.join(", ") : (current?.affected_departments ?? []).map((d) => d.name).join(", ") || "—"],
                ["Related action (context only)", c.related_action ? <RecordLink to={`/app/actions/${c.related_action.id}`} code={c.related_action.code} title={c.related_action.title} /> : "—"],
                ...(c.follow_up_start ? [["Follow-up period", `${fmtDate(c.follow_up_start)} to ${fmtDate(c.follow_up_end)}`] as [string, string]] : []),
                ["Effectiveness review due", fmtDate(c.effectiveness_due_date)],
                ["Effectiveness outcome", c.effectiveness_outcome ? label(c.effectiveness_outcome) : "—"],
                ["Effectiveness result", c.effectiveness_result ?? "—"],
                ["Closure exception", c.closure_exception_rationale ?? "—"],
                ["Closed", fmtDateTime(c.closed_at)],
              ]}
            />
            <p className="mt-3 text-xs text-slate-500">Decisions are recorded by synthetic personas. SafetyPulse makes no automatic claim that a change is safe or suitable.</p>
          </Card>
          <Downloads title="Committee briefing" files={[{ name: "Four slides", path: `/changes/${c.id}/briefing`, formats: [["pptx", "PowerPoint"], ["pdf", "PDF"]] }]} />
          <AuditTimeline type="change_request" id={c.id} />
        </div>
      </div>
    </>
  );
}

function ClosureList({ c }: { c: ChangeDetail }) {
  const cl = c.closure;
  if (!cl) return null;
  const items: Array<[boolean, string]> = [
    [cl.required_actions_verified >= cl.required_actions_total, `Required actions verified: ${cl.required_actions_verified} of ${cl.required_actions_total}`],
    [cl.published_document_revisions >= cl.required_document_revisions, `Linked document revisions published: ${cl.published_document_revisions} of ${cl.required_document_revisions}`],
    [cl.effectiveness_recorded, "Effectiveness review result recorded"],
  ];
  return (
    <div>
      <ul className="space-y-1 text-sm">
        {items.map(([ok, text]) => (
          <li key={text} className="flex items-center gap-2">
            {ok ? <CheckCircle2 className="h-4 w-4 text-teal-700" aria-hidden /> : <Circle className="h-4 w-4 text-slate-400" aria-hidden />}
            <span>
              <span className="sr-only">{ok ? "Done: " : "Not done: "}</span>
              {text}
            </span>
          </li>
        ))}
        <li className="flex items-center gap-2">
          <Circle className="h-4 w-4 text-slate-400" aria-hidden /> Independent HSE manager closure
        </li>
      </ul>
      {cl.blockers.length ? (
        <div className="mt-3">
          <Notice tone="warning" title={cl.ready ? "Ready to close" : "Closure is blocked"}>
            <ul className="list-disc pl-5">
              {cl.blockers.map((b) => (
                <li key={b}>{b}</li>
              ))}
            </ul>
          </Notice>
        </div>
      ) : (
        <p className="mt-2 text-sm font-medium text-teal-800">All closure conditions are met.</p>
      )}
    </div>
  );
}
