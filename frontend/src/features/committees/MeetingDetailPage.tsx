import { Downloads, type FileOffer } from "../../components/Downloads";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { Plus, Printer, Trash2 } from "lucide-react";
import { api } from "../../lib/api";
import { addDays, fmtDate, fmtDateTime, label } from "../../lib/format";
import { enumOptions, optionsFrom, useAction, useApi, useProgramOptions } from "../../lib/hooks";
import { meetingTransitions } from "../../lib/permissions";
import type { CommitteeOut, MeetingDetail } from "../../lib/types";
import { useMe, useSession } from "../../app/session";
import { ApprovalTrail, AuditTimeline, Markdown, trail, UserSelect } from "../../components/domain";
import { TransitionBar } from "../../components/TransitionBar";
import { Badge, Button, ButtonLink, Card, Dialog, ErrorState, LoadingBlock, Notice, PageHeader, RecordLink, Select, StatusBadge, TextArea, TextInput } from "../../components/ui";
import { MarkdownEditor } from "../documents/MarkdownEditor";

export default function MeetingDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<MeetingDetail>(`/meetings/${id}`);
  const committee = useApi<CommitteeOut>(q.data ? `/committees/${q.data.committee.id}` : null);
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const m = q.data;
  const officer = !!viewer && (viewer.id === m.committee.chair_id || viewer.id === m.committee.coordinator_id || ["hse_coordinator", "hse_manager"].includes(viewer.role));
  const readOnly = ["finalized", "canceled"].includes(m.status);
  const minutes = [...(m.minutes ?? [])].sort((a, b) => b.revision_number - a.revision_number)[0];
  const counts = (m.attendance_counts ?? {}) as Record<string, number>;
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Committees", to: "/app/committees" }, { label: m.committee.name, to: `/app/committees/${m.committee.id}` }, { label: m.code }]}
        title={m.title}
        meta={
          <>
            <StatusBadge status={m.status} />
            <span className="text-sm text-slate-600">{fmtDateTime(m.scheduled_start)}</span>
          </>
        }
        actions={
          <>
            <ButtonLink to={`/app/meetings/${m.id}/print`} icon={<Printer className="h-4 w-4" aria-hidden />}>
              Printable minutes
            </ButtonLink>
            <TransitionBar
              specs={meetingTransitions(viewer, m, m.committee.chair_id, m.committee.coordinator_id)}
              onSubmit={(p) => {
                const { transition, ...rest } = p;
                const body = transition.startsWith("review_") ? { ...rest, transition: "review", approve: transition === "review_approve" } : p;
                return api.post(`/meetings/${m.id}/transitions`, { ...body, expected_version: m.version });
              }}
            />
          </>
        }
      />
      {m.cancel_reason ? (
        <div className="mb-4">
          <Notice tone="warning" title="Canceled">
            {m.cancel_reason}
          </Notice>
        </div>
      ) : null}
      {m.status !== "canceled" ? (
        <ApprovalTrail
          title={minutes ? `Approval trail for minutes version ${minutes.revision_number}` : "Approval trail for the minutes"}
          steps={trail(
            [
              { label: "Held", at: m.held_at },
              { label: "Drafted", who: minutes?.author.display_name, at: minutes?.created_at },
              { label: "Reviewed", who: m.reviewed_by?.display_name, at: m.reviewed_at },
              { label: "Finalized", who: m.finalized_by?.display_name, at: m.finalized_at },
            ],
            m.status !== "finalized",
          )}
        />
      ) : null}
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Agenda meeting={m} canEdit={officer && !readOnly && m.status !== "reviewed"} />
          <Minutes meeting={m} canDraft={officer && !["planned", "canceled", "reviewed"].includes(m.status)} />
          <Decisions meeting={m} canRecord={officer && ["held", "minutes_draft"].includes(m.status)} />
        </div>
        <div className="space-y-4">
          <Card title="Meeting details">
            <dl className="space-y-2 text-sm">
              <div>
                <dt className="text-xs text-slate-500">When</dt>
                <dd>
                  {fmtDateTime(m.scheduled_start)} – {fmtDateTime(m.scheduled_end)}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Where</dt>
                <dd>{m.location || "—"}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Held</dt>
                <dd>{fmtDateTime(m.held_at)}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Minutes reviewed</dt>
                <dd>
                  {m.reviewed_by ? `${m.reviewed_by.display_name}, ${fmtDateTime(m.reviewed_at)}` : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Finalized</dt>
                <dd>
                  {m.finalized_by ? `${m.finalized_by.display_name}, ${fmtDateTime(m.finalized_at)}` : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Chair / coordinator</dt>
                <dd>
                  {committee.data ? `${committee.data.chair.display_name} / ${committee.data.coordinator.display_name}` : "…"}
                </dd>
              </div>
            </dl>
          </Card>
          <Downloads
            title="Meeting documents"
            files={[
              { name: "Agenda, minutes and follow-up", path: `/meetings/${m.id}/packet`, formats: [["docx", "Word"], ["pdf", "PDF"]] },
              ...((m.minutes?.length ?? 0) > 1 ? [{ name: "Minutes as first written", path: `/meetings/${m.id}/packet`, params: { revision: 1 }, formats: [["docx", "Word"], ["pdf", "PDF"]] as FileOffer["formats"] }] : []),
              { name: "Blank agenda and minutes", path: "/templates/meeting-minutes", formats: [["docx", "Word"], ["pdf", "PDF"]] },
            ]}
          />
          <Attendance meeting={m} canEdit={officer && !readOnly && m.status !== "planned"} counts={counts} />
          <AuditTimeline type="meeting" id={m.id} />
        </div>
      </div>
    </>
  );
}

function Attendance({ meeting, canEdit, counts }: { meeting: MeetingDetail; canEdit: boolean; counts: Record<string, number> }) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  useEffect(() => setDraft(Object.fromEntries((meeting.attendees ?? []).map((a) => [a.user.id, a.status]))), [meeting.attendees]);
  const changed = (meeting.attendees ?? []).some((a) => draft[a.user.id] && draft[a.user.id] !== a.status);
  const m = useAction(
    () => api.patch(`/meetings/${meeting.id}`, { expected_version: meeting.version, attendance: Object.entries(draft).map(([user_id, status]) => ({ user_id, status })) }),
    { success: "Attendance saved" },
  );
  return (
    <Card title="Attendance">
      <p className="mb-2 text-xs text-slate-600">
        Marked: {counts.present ?? 0} present · {counts.absent ?? 0} absent · {counts.apologies ?? 0} apologies · {counts.invited ?? 0} not yet marked. Counts use marked statuses only.
      </p>
      <ul className="space-y-2">
        {(meeting.attendees ?? []).map((a) => (
          <li key={a.id} className="flex items-center justify-between gap-2 text-sm">
            <span>{a.user.display_name}</span>
            {canEdit ? (
              <select aria-label={`Attendance for ${a.user.display_name}`} value={draft[a.user.id] ?? a.status} onChange={(e) => setDraft({ ...draft, [a.user.id]: e.target.value })} className="rounded border border-slate-300 px-1.5 py-1 text-xs">
                {["invited", "present", "absent", "apologies"].map((s) => (
                  <option key={s} value={s}>
                    {s === "invited" ? "Not marked" : label(s)}
                  </option>
                ))}
              </select>
            ) : (
              <StatusBadge status={a.status} />
            )}
          </li>
        ))}
      </ul>
      {canEdit ? (
        <div className="mt-3 flex justify-end">
          <Button size="sm" variant="primary" disabled={!changed} loading={m.isPending} onClick={() => m.mutate(undefined)}>
            Save attendance
          </Button>
        </div>
      ) : meeting.status === "planned" ? (
        <p className="mt-2 text-xs text-slate-500">Attendance is recorded after the meeting is marked as held.</p>
      ) : null}
    </Card>
  );
}

function Agenda({ meeting, canEdit }: { meeting: MeetingDetail; canEdit: boolean }) {
  const [editing, setEditing] = useState(false);
  const [items, setItems] = useState<Array<{ title: string; owner_id: string; description: string; outcome: string }>>([]);
  const start = () => {
    setItems((meeting.agenda ?? []).map((a) => ({ title: a.title, owner_id: a.owner?.id ?? "", description: a.description, outcome: a.outcome })));
    setEditing(true);
  };
  const m = useAction(
    () => api.post(`/meetings/${meeting.id}/agenda`, { expected_version: meeting.version, items: items.filter((i) => i.title.trim()).map((i) => ({ ...i, owner_id: i.owner_id || null })) }),
    { success: "Agenda saved", onSuccess: () => setEditing(false) },
  );
  return (
    <Card title="Agenda" actions={canEdit && !editing ? <Button size="sm" onClick={start}>Edit agenda & outcomes</Button> : null}>
      {editing ? (
        <div className="space-y-3">
          {items.map((it, i) => (
            <fieldset key={i} className="grid gap-2 rounded-md border border-slate-200 p-3 md:grid-cols-2">
              <legend className="px-1 text-xs font-semibold">Item {i + 1}</legend>
              <TextInput label="Title" value={it.title} onChange={(e) => setItems(items.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} />
              <UserSelect label="Owner" value={it.owner_id} onChange={(v) => setItems(items.map((x, j) => (j === i ? { ...x, owner_id: v } : x)))} placeholder="None" />
              <TextArea label="Description" rows={2} value={it.description} onChange={(e) => setItems(items.map((x, j) => (j === i ? { ...x, description: e.target.value } : x)))} />
              <TextArea label="Discussion / outcome" rows={2} value={it.outcome} onChange={(e) => setItems(items.map((x, j) => (j === i ? { ...x, outcome: e.target.value } : x)))} />
              <div>
                <Button size="sm" variant="ghost" icon={<Trash2 className="h-4 w-4" aria-hidden />} onClick={() => setItems(items.filter((_, j) => j !== i))}>
                  Remove item
                </Button>
              </div>
            </fieldset>
          ))}
          <div className="flex flex-wrap justify-between gap-2">
            <Button size="sm" icon={<Plus className="h-4 w-4" aria-hidden />} onClick={() => setItems([...items, { title: "", owner_id: "", description: "", outcome: "" }])}>
              Add item
            </Button>
            <div className="flex gap-2">
              <Button onClick={() => setEditing(false)}>Cancel</Button>
              <Button variant="primary" loading={m.isPending} onClick={() => m.mutate(undefined)}>
                Save agenda
              </Button>
            </div>
          </div>
        </div>
      ) : meeting.agenda?.length ? (
        <ol className="space-y-3">
          {meeting.agenda.map((a) => (
            <li key={a.id} className="text-sm">
              <p className="font-medium">
                {a.sequence}. {a.title} {a.owner ? <span className="font-normal text-slate-600">— {a.owner.display_name}</span> : null}
              </p>
              {a.description ? <p className="text-slate-700">{a.description}</p> : null}
              {a.outcome ? <p className="mt-0.5 text-slate-800"><span className="font-medium">Outcome:</span> {a.outcome}</p> : null}
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-slate-600">No agenda items.</p>
      )}
    </Card>
  );
}

function Minutes({ meeting, canDraft }: { meeting: MeetingDetail; canDraft: boolean }) {
  const { viewer } = useSession();
  const all = meeting.minutes ?? [];
  const draft = all.find((x) => x.status === "draft");
  const finalized = all.find((x) => x.status === "finalized");
  const current = draft ?? finalized ?? all[0];
  const [editing, setEditing] = useState(false);
  const [body, setBody] = useState("");
  const [reason, setReason] = useState("");
  const isAmendment = meeting.status === "finalized";
  const canEditDraft = canDraft && (!draft || draft.author.id === viewer?.id);
  const m = useAction(
    () => api.post(`/meetings/${meeting.id}/minutes`, { expected_version: meeting.version, body_markdown: body, amendment_reason: isAmendment ? reason : null }),
    { success: isAmendment ? "Amendment drafted — it needs review and finalization" : "Minutes saved", onSuccess: () => setEditing(false) },
  );
  const begin = () => {
    setBody(current?.body_markdown ?? `## Attendance\n\n## Discussion\n\n## Decisions\n\n_Fictional demo minutes._\n`);
    setReason("");
    setEditing(true);
  };
  return (
    <Card
      title="Minutes"
      actions={
        canEditDraft && !editing ? (
          <Button size="sm" variant={draft ? "secondary" : "primary"} onClick={begin}>
            {isAmendment ? "Amend finalized minutes" : draft ? "Edit draft minutes" : "Draft minutes"}
          </Button>
        ) : null
      }
    >
      {editing ? (
        <div className="space-y-3">
          {isAmendment ? (
            <>
              <Notice tone="warning">Finalized minutes are read-only. An amendment creates a new minutes version that must be reviewed and finalized by someone other than its author.</Notice>
              <TextArea label="Amendment reason" required value={reason} onChange={(e) => setReason(e.target.value)} />
            </>
          ) : null}
          <MarkdownEditor label="Minutes (Markdown)" value={body} onChange={setBody} rows={12} />
          <div className="flex justify-end gap-2">
            <Button onClick={() => setEditing(false)}>Cancel</Button>
            <Button variant="primary" loading={m.isPending} disabled={isAmendment && reason.trim().length < 3} onClick={() => m.mutate(undefined)}>
              Save minutes
            </Button>
          </div>
        </div>
      ) : current ? (
        <>
          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-600">
            <Badge tone="neutral">Version {current.revision_number}</Badge>
            <StatusBadge status={current.status} />
            <span>
              by {current.author.display_name} · updated {fmtDateTime(current.updated_at)}
            </span>
            {current.amendment_reason ? <span>Amendment: {current.amendment_reason}</span> : null}
          </div>
          <div className="rounded-md border border-dashed border-slate-300 p-3">
            <Markdown source={current.body_markdown} />
          </div>
          {all.length > 1 ? (
            <details className="mt-3 text-sm">
              <summary className="cursor-pointer text-teal-800">Minutes history ({all.length} versions)</summary>
              <ul className="mt-2 space-y-1">
                {all.map((x) => (
                  <li key={x.id}>
                    v{x.revision_number} · {label(x.status)} · {x.author.display_name} · {fmtDateTime(x.finalized_at ?? x.updated_at)}
                    {x.amendment_reason ? ` · amendment: ${x.amendment_reason}` : ""}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </>
      ) : (
        <p className="text-sm text-slate-600">{meeting.status === "planned" ? "Minutes can be drafted after the meeting is held." : "No minutes drafted yet."}</p>
      )}
    </Card>
  );
}

interface DecAction {
  title: string;
  assignee_id: string;
  due_date: string;
  completion_criteria: string;
  priority: string;
}

function Decisions({ meeting, canRecord }: { meeting: MeetingDetail; canRecord: boolean }) {
  const me = useMe();
  const programs = useProgramOptions();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [agendaItem, setAgendaItem] = useState("");
  const [program, setProgram] = useState("");
  const blank: DecAction = { title: "", assignee_id: "", due_date: addDays(me.workspace.today, 21), completion_criteria: "", priority: "medium" };
  const [actions, setActions] = useState<DecAction[]>([]);
  const [err, setErr] = useState("");
  const m = useAction(
    () =>
      api.post(`/meetings/${meeting.id}/decisions`, {
        expected_version: meeting.version,
        decision_text: text,
        agenda_item_id: agendaItem || null,
        program_id: program || null,
        actions: actions.filter((a) => a.title.trim()),
      }),
    {
      success: "Decision recorded",
      onSuccess: () => {
        setOpen(false);
        setText("");
        setActions([]);
      },
    },
  );
  const submit = () => {
    if (text.trim().length < 3) return setErr("Describe the decision.");
    const filled = actions.filter((a) => a.title.trim());
    if (filled.some((a) => !a.assignee_id || !a.due_date || a.completion_criteria.trim().length < 3)) return setErr("Each action needs an owner, due date and completion criteria.");
    setErr("");
    m.mutate(undefined);
  };
  return (
    <Card
      title={`Decisions (${meeting.decisions?.length ?? 0})`}
      actions={
        canRecord ? (
          <Button
            size="sm"
            variant="primary"
            icon={<Plus className="h-4 w-4" aria-hidden />}
            onClick={() => {
              setActions([blank]);
              setOpen(true);
            }}
          >
            Record decision
          </Button>
        ) : null
      }
    >
      {meeting.decisions?.length ? (
        <ol className="space-y-3">
          {meeting.decisions.map((d) => (
            <li key={d.id} className="rounded-md border border-slate-200 p-3 text-sm">
              <p>
                <span className="font-mono text-xs text-slate-500">{d.code}</span> {d.decision_text}
              </p>
              <p className="text-xs text-slate-600">
                Recorded by {d.recorded_by.display_name}, {fmtDateTime(d.created_at)}
              </p>
              {d.actions?.length ? (
                <ul className="mt-2 space-y-1">
                  {d.actions.map((a) => (
                    <li key={a.id} className="flex flex-wrap items-center justify-between gap-2">
                      <RecordLink to={`/app/actions/${a.id}`} code={a.code} title={a.title} />
                      <span className="flex items-center gap-2 text-xs text-slate-600">
                        {a.assignee.display_name} · due {fmtDate(a.due_date)} <StatusBadge status={a.status} />
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-xs text-slate-500">No follow-up actions.</p>
              )}
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-slate-600">{canRecord ? "Record decisions made at this meeting; each can create tracked follow-up actions." : "No decisions recorded."}</p>
      )}
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Record a meeting decision"
        wide
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="primary" loading={m.isPending} onClick={submit}>
              Save decision
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <TextArea label="Decision" required value={text} onChange={(e) => setText(e.target.value)} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Select label="Agenda item (optional)" value={agendaItem} onChange={(e) => setAgendaItem(e.target.value)} options={(meeting.agenda ?? []).map((a) => ({ value: a.id, label: `${a.sequence}. ${a.title}` }))} placeholder="None" />
            <Select label="Program (optional, must be linked to this committee)" value={program} onChange={(e) => setProgram(e.target.value)} options={optionsFrom(programs.data?.items.filter((p) => ["active", "under_review"].includes(p.status)), (p) => `${p.code} ${p.name}`)} placeholder="None" />
          </div>
          <p className="text-sm font-medium">Follow-up actions</p>
          {actions.map((a, i) => (
            <fieldset key={i} className="grid gap-2 rounded-md border border-slate-200 p-3 sm:grid-cols-2">
              <legend className="px-1 text-xs font-semibold">Action {i + 1}</legend>
              <TextInput label="Title" value={a.title} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))} wrapperClassName="sm:col-span-2" />
              <UserSelect label="Owner" value={a.assignee_id} onChange={(v) => setActions(actions.map((x, j) => (j === i ? { ...x, assignee_id: v } : x)))} />
              <TextInput label="Due date" type="date" value={a.due_date} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, due_date: e.target.value } : x)))} />
              <Select label="Priority" value={a.priority} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, priority: e.target.value } : x)))} options={enumOptions(["low", "medium", "high", "critical"], label)} />
              <TextArea label="Completion criteria" rows={2} value={a.completion_criteria} onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, completion_criteria: e.target.value } : x)))} />
              <div>
                <Button size="sm" variant="ghost" icon={<Trash2 className="h-4 w-4" aria-hidden />} onClick={() => setActions(actions.filter((_, j) => j !== i))}>
                  Remove
                </Button>
              </div>
            </fieldset>
          ))}
          <Button size="sm" icon={<Plus className="h-4 w-4" aria-hidden />} onClick={() => setActions([...actions, blank])}>
            Add follow-up action
          </Button>
          {err ? <Notice tone="danger">{err}</Notice> : null}
          <p className="text-xs text-slate-500">
            Actions keep a traceable link to this decision. See the <Link className="underline" to="/app/actions?source_type=meeting_decision">committee follow-up register</Link>.
          </p>
        </div>
      </Dialog>
    </Card>
  );
}
