import { useState } from "react";
import { Link, useParams } from "react-router";
import { Pencil } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { fmtDate, fmtDateTime, label } from "../../lib/format";
import { enumOptions, useAction, useApi } from "../../lib/hooks";
import { actionTransitions } from "../../lib/permissions";
import type { ActionDetail, ActionSubmissionOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { AuditTimeline, UserSelect } from "../../components/domain";
import { TransitionBar } from "../../components/TransitionBar";
import { Badge, Button, Card, DefinitionList, Dialog, ErrorState, LoadingBlock, Notice, PageHeader, RecordLink, Select, StatusBadge, TextArea, TextInput } from "../../components/ui";

export default function ActionDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<ActionDetail>(`/actions/${id}`);
  const [summary, setSummary] = useState("");
  const [evidence, setEvidence] = useState("");
  const [editOpen, setEditOpen] = useState(false);
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const a = q.data;
  const terminal = ["verified", "canceled"].includes(a.status);
  const canEdit = !terminal && !!viewer && (["hse_coordinator", "hse_manager"].includes(viewer.role) || viewer.capabilities.includes("actions.create"));
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Actions", to: "/app/actions" }, { label: a.code }]}
        title={
          <>
            <span className="mr-2 font-mono text-base text-slate-500">{a.code}</span>
            {a.title}
          </>
        }
        meta={
          <>
            <StatusBadge status={a.status} overdue={a.is_overdue} />
            <Badge>{`${label(a.priority)} priority`}</Badge>
            {a.is_required ? <Badge tone="info">Required for parent closure</Badge> : null}
            {a.reopened_count ? <Badge tone="warning">{a.reopened_count === 1 ? "Reopened once" : `Reopened ${a.reopened_count} times`}</Badge> : null}
          </>
        }
        actions={
          <>
            {canEdit ? (
              <Button icon={<Pencil className="h-4 w-4" aria-hidden />} onClick={() => setEditOpen(true)}>
                Edit
              </Button>
            ) : null}
            <TransitionBar
              specs={actionTransitions(viewer, a)}
              onSubmit={(p) => api.post(`/actions/${a.id}/transitions`, { ...p, expected_version: a.version })}
              extraFields={(t) =>
                t === "submit" ? (
                  <div className="space-y-3">
                    <TextArea label="Completion summary" required value={summary} onChange={(e) => setSummary(e.target.value)} hint={`Criteria: ${a.completion_criteria}`} />
                    <TextInput label="Evidence reference" value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="For example a document or form number" hint="A submission without one can be sent, but it cannot be verified." />
                  </div>
                ) : null
              }
              buildExtra={(t) => (t === "submit" ? (summary.trim().length < 3 ? "Describe what was done." : { completion_summary: summary.trim(), evidence_reference: evidence.trim() || null }) : null)}
            />
          </>
        }
      />
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card title="Action details">
            <DefinitionList
              items={[
                ["Origin", a.source ? <Link to={a.source.link} className="text-teal-800 underline">{label(a.source_type)} · {a.source.code} {a.source.label}</Link> : label(a.source_type)],
                ["Program", a.program ? <RecordLink to={`/app/programs/${a.program.id}`} code={a.program.code} title={a.program.name} /> : "—"],
                ["Department", a.department.name],
                ["Assignee", a.assignee.display_name],
                ["Named verifier", a.verifier?.display_name ?? "Any HSE coordinator or manager"],
                ["Due date", fmtDate(a.due_date)],
                ["Category", a.category ? label(a.category) : "—"],
                ["External reference (fictional)", a.external_reference ?? "—"],
              ]}
            />
            {a.description ? <p className="mt-4 whitespace-pre-line text-sm">{a.description}</p> : null}
            <div className="mt-4">
              <p className="text-xs font-medium text-slate-500">Completion criteria</p>
              <p className="mt-0.5 whitespace-pre-line text-sm">{a.completion_criteria}</p>
            </div>
            {a.verified_by ? <p className="mt-3 text-sm text-teal-900">Independently verified by {a.verified_by.display_name} on {fmtDateTime(a.verified_at)}.</p> : null}
            {a.cancel_reason ? (
              <div className="mt-3">
                <Notice tone="warning" title="Canceled">
                  {a.cancel_reason}
                </Notice>
              </div>
            ) : null}
          </Card>
          <Submissions rows={a.submissions ?? []} />
          <Card title="Activity timeline">
            {!a.events?.length ? (
              <p className="text-sm text-slate-600">No activity yet.</p>
            ) : (
              <ol className="space-y-3">
                {a.events.map((ev) => (
                  <li key={ev.id} className="border-l-2 border-teal-200 pl-3 text-sm">
                    <p>
                      <span className="font-medium">{label(ev.event_type)}</span>
                      {ev.from_status || ev.to_status ? (
                        <span className="text-slate-600">
                          {" "}
                          · {label(ev.from_status)} → {label(ev.to_status)}
                        </span>
                      ) : null}
                    </p>
                    <p className="text-xs text-slate-600">
                      {ev.actor.display_name} · {fmtDateTime(ev.created_at)}
                    </p>
                    {ev.note ? <p className="mt-0.5 text-xs text-slate-700">{ev.note}</p> : null}
                    {ev.details ? (
                      <p className="mt-0.5 break-words text-xs text-slate-700">
                        {Object.entries(ev.details)
                          .map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
                          .join(" · ")}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
        <AuditTimeline type="action" id={a.id} />
      </div>
      {editOpen ? <EditActionDialog action={a} onClose={() => setEditOpen(false)} /> : null}
    </>
  );
}

/** Every completion attempt with its own evidence and decision. Newest first. */
function Submissions({ rows }: { rows: ActionSubmissionOut[] }) {
  return (
    <Card title="Completion submissions" bodyClassName="p-0">
      {rows.length === 0 ? (
        <p className="p-4 text-sm text-slate-600">Nothing submitted yet.</p>
      ) : (
        <ol className="divide-y divide-slate-200">
          {rows
            .slice()
            .reverse()
            .map((s) => (
              <li key={s.id} className="px-4 py-3 text-sm">
                <p className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium">Attempt {s.attempt}</span>
                  <StatusBadge status={s.decision ?? "submitted"} />
                </p>
                <p className="mt-1 whitespace-pre-line">{s.summary}</p>
                <p className={s.evidence_reference ? "mt-1" : "mt-1 text-amber-900"}>{s.evidence_reference ? `Evidence: ${s.evidence_reference}` : "No evidence reference"}</p>
                <p className="mt-1 text-xs text-slate-600">
                  Submitted by {s.submitted_by.display_name}, {fmtDateTime(s.submitted_at)}
                </p>
                {s.reviewer ? (
                  <p className="text-xs text-slate-600">
                    {label(s.decision)} by {s.reviewer.display_name}, {fmtDateTime(s.reviewed_at)}
                  </p>
                ) : null}
                {s.decision_reason ? <p className="mt-1 border-l-2 border-amber-500 pl-3">{s.decision_reason}</p> : null}
              </li>
            ))}
        </ol>
      )}
    </Card>
  );
}

function EditActionDialog({ action, onClose }: { action: ActionDetail; onClose: () => void }) {
  const [title, setTitle] = useState(action.title);
  const [assignee, setAssignee] = useState(action.assignee.id);
  const [verifier, setVerifier] = useState(action.verifier?.id ?? "");
  const [due, setDue] = useState(action.due_date);
  const [priority, setPriority] = useState<string>(action.priority);
  const [criteria, setCriteria] = useState(action.completion_criteria);
  const [reason, setReason] = useState("");
  const needsReason = assignee !== action.assignee.id || due !== action.due_date;
  const m = useAction(
    () =>
      api.patch(`/actions/${action.id}`, {
        expected_version: action.version,
        title,
        assignee_id: assignee,
        verifier_id: verifier || null,
        due_date: due,
        priority,
        completion_criteria: criteria,
        change_reason: reason || null,
      }),
    { success: "Action updated", onSuccess: onClose },
  );
  const fe = m.error instanceof ApiError ? m.error.fieldErrors : {};
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Edit ${action.code}`}
      wide
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={m.isPending} disabled={needsReason && reason.trim().length < 3} onClick={() => m.mutate(undefined)}>
            Save changes
          </Button>
        </>
      }
    >
      <div className="grid gap-3 md:grid-cols-2">
        <TextInput label="Title" value={title} onChange={(e) => setTitle(e.target.value)} wrapperClassName="md:col-span-2" error={fe.title} />
        <UserSelect label="Assignee" value={assignee} onChange={setAssignee} error={fe.assignee_id} />
        <UserSelect label="Named verifier" value={verifier} onChange={setVerifier} placeholder="Any coordinator or manager" excludeIds={[assignee]} error={fe.verifier_id} />
        <TextInput label="Due date" type="date" value={due} onChange={(e) => setDue(e.target.value)} error={fe.due_date} />
        <Select label="Priority" value={priority} onChange={(e) => setPriority(e.target.value)} options={enumOptions(["low", "medium", "high", "critical"], label)} />
        <TextArea label="Completion criteria" value={criteria} onChange={(e) => setCriteria(e.target.value)} wrapperClassName="md:col-span-2" />
        {needsReason ? (
          <TextArea label="Reason for changing the assignee or due date" required value={reason} onChange={(e) => setReason(e.target.value)} wrapperClassName="md:col-span-2" error={fe.change_reason} hint="Owner and due-date changes are kept in the activity timeline." />
        ) : null}
      </div>
    </Dialog>
  );
}
