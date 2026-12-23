import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { ArrowRight, Check } from "lucide-react";
import { fmtDate } from "../../lib/format";
import { useApi } from "../../lib/hooks";
import type { CaseOut, CaseStage, CaseStep, CaseSummary, DiffOut, DocumentDetail } from "../../lib/types";
import { useMe, useSession } from "../../app/session";
import { DiffView } from "../../components/domain";
import { Downloads, type FileOffer } from "../../components/Downloads";
import { can } from "../../lib/permissions";
import { useToast } from "../../components/Toast";
import { Button, Card, cx, EmptyState, ErrorState, LoadingBlock, Notice, PageHeader, StatusBadge } from "../../components/ui";
import { FeedbackTable } from "../documents/Feedback";

export default function CasePage({ kind }: { kind: "starting" | "completed" }) {
  const list = useApi<CaseOut[]>("/cases");
  const row = list.data?.find((c) => c.kind === kind);
  const q = useApi<CaseSummary>(row ? `/cases/${row.id}` : null);
  if (list.isLoading || (row && q.isLoading)) return <LoadingBlock rows={10} />;
  if (list.isError) return <ErrorState error={list.error} onRetry={() => list.refetch()} />;
  if (!row)
    return (
      <EmptyState title="No case in this workspace">
        Either this persona has no access to the program, or the workspace was created before the case was added. Reset the demo to load it.
      </EmptyState>
    );
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  return <CaseView c={q.data} />;
}

function CaseView({ c }: { c: CaseSummary }) {
  const starting = c.kind === "starting";
  return (
    <>
      <PageHeader
        title={c.title}
        subtitle={
          <>
            {starting ? "Open case" : "Completed case"} in the{" "}
            <Link className="text-teal-800 underline" to={`/app/programs/${c.program.id}`}>
              {c.program.name}
            </Link>
          </>
        }
        actions={
          c.other_case ? (
            <Link to={c.other_case.link} className="text-sm text-teal-800 underline">
              {starting ? "See a completed case" : "See the open case"}
            </Link>
          ) : null
        }
      />
      {c.restricted_records ? (
        <div className="mb-4">
          <Notice title="Some records are hidden from this persona">
            {c.restricted_records} of 6 linked records are not available here. Read-only personas see published procedures only. Switch persona to see the rest.
          </Notice>
        </div>
      ) : null}
      <NextStep steps={c.steps} />
      <div className="grid items-start gap-4 xl:grid-cols-3">
        <div className="min-w-0 space-y-4 xl:col-span-2">
          <Review c={c} />
          <section aria-label="Case timeline" className="rounded border border-rule bg-white">
            <h2 className="border-b border-rule px-4 py-2.5 text-sm font-semibold">Timeline</h2>
            <ol>
              {c.stages.map((s) => (
                <Stage key={s.key} s={s} />
              ))}
            </ol>
          </section>
          {c.document_id ? <ProcedureChange documentId={c.document_id} /> : null}
        </div>
        <div className="space-y-4">
          {c.steps.length ? <Steps steps={c.steps} /> : null}
          <Measure c={c} />
          <CaseFiles c={c} />
        </div>
      </div>
    </>
  );
}

// ---- next step ----------------------------------------------------------------------------------------
function useStepAction() {
  const me = useMe();
  const { switchPersona } = useSession();
  const navigate = useNavigate();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const go = async (s: CaseStep) => {
    if (s.persona && s.persona.id !== me.user.id) {
      setBusy(true);
      try {
        await switchPersona(s.persona.id);
        toast.success(`Now acting as ${s.persona.display_name}`);
      } catch (e) {
        toast.error(e);
        return;
      } finally {
        setBusy(false);
      }
    }
    navigate(s.link);
  };
  return { go, busy, me };
}

function NextStep({ steps }: { steps: CaseStep[] }) {
  const { go, busy, me } = useStepAction();
  if (!steps.length) return null;
  const next = steps.find((s) => !s.done && !s.blocked);
  const waiting = steps.find((s) => !s.done);
  if (!next)
    return waiting ? (
      <div className="mb-4">
        <Notice title={`Waiting: ${waiting.title.toLowerCase()}`}>{waiting.blocked}</Notice>
      </div>
    ) : null;
  const same = next.persona?.id === me.user.id;
  return (
    <section aria-label="Next step" className="mb-4 flex flex-col gap-3 rounded border border-teal-700 bg-white px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="font-medium">
          Next: {next.title.toLowerCase()} <span className="font-mono text-xs font-normal text-slate-600">{next.code}</span>
        </p>
        <p className="mt-0.5 text-sm text-slate-700">{next.detail}</p>
      </div>
      <Button variant="primary" loading={busy} onClick={() => void go(next)} className="shrink-0">
        {same ? "Open the record" : `Continue as ${next.persona?.display_name}`} <ArrowRight className="h-4 w-4" aria-hidden />
      </Button>
    </section>
  );
}

function Steps({ steps }: { steps: CaseStep[] }) {
  const { go, busy } = useStepAction();
  const current = steps.findIndex((s) => !s.done && !s.blocked);
  const done = steps.filter((s) => s.done).length;
  return (
    <Card title="Work through the case" actions={<span className="text-xs text-slate-600">{`${done} of ${steps.length} done`}</span>} bodyClassName="p-0">
      <ol className="divide-y divide-slate-200">
        {steps.map((s, i) => (
          <li key={s.key} aria-current={i === current ? "step" : undefined} className={cx("flex gap-3 px-4 py-2 text-sm", i === current && "bg-paper")}>
            <span aria-hidden className={cx("mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center border", s.done ? "border-teal-700 bg-teal-700 text-white" : "border-slate-400")}>
              {s.done ? <Check className="h-3 w-3" /> : null}
            </span>
            <div className="min-w-0">
              <button type="button" disabled={busy} onClick={() => void go(s)} className={cx("text-left hover:underline", s.done ? "text-slate-600" : "font-medium text-teal-800")}>
                {s.title}
                <span className="sr-only">{s.done ? " (done)" : ""}</span>
              </button>
              <p className="text-xs text-slate-600">
                {s.persona?.display_name} <span className="font-mono">{s.code}</span>
              </p>
              {s.blocked && !s.done ? <p className="mt-0.5 text-xs text-amber-900">{s.blocked}</p> : null}
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

// ---- program review ---------------------------------------------------------------------------------------
function Review({ c }: { c: CaseSummary }) {
  const rows: Array<[string, string | null]> = [
    [c.kind === "starting" ? "Decision needed" : "Decision", c.decision_needed],
    ["Gap", c.gap],
    ["Objective", c.objective],
    ["Recommendation", c.recommendation],
    ["Teams affected", c.affected_teams.join(", ")],
  ];
  return (
    <section aria-label="Program review" className="rounded border border-rule bg-white">
      <h2 className="border-b border-rule px-4 py-2.5 text-sm font-semibold">Program review</h2>
      <dl className="divide-y divide-slate-200">
        {rows
          .filter(([, v]) => v)
          .map(([k, v], i) => (
            <div key={k} className="grid gap-x-6 px-4 py-2.5 sm:grid-cols-[9rem_1fr]">
              <dt className="text-sm text-slate-600">{k}</dt>
              <dd className={cx("max-w-prose text-sm", i === 0 && c.decision_needed && "font-medium")}>{v}</dd>
            </div>
          ))}
      </dl>
      {c.original_note ? (
        <figure className="border-t border-rule bg-paper px-4 py-3">
          <blockquote className="max-w-prose text-sm">“{c.original_note}”</blockquote>
          <figcaption className="mt-1.5 text-xs text-slate-700">
            Original note, kept as an external reference. Not recorded: {c.missing_fields.join(", ")}.
          </figcaption>
          {c.open_questions.length ? (
            <div className="mt-2 text-sm">
              <p className="text-xs text-slate-700">Questions the note leaves open</p>
              <ul className="mt-0.5 list-disc pl-5">
                {c.open_questions.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </figure>
      ) : null}
    </section>
  );
}

// ---- timeline -----------------------------------------------------------------------------------------------
function Stage({ s }: { s: CaseStage }) {
  if (s.restricted)
    return (
      <li className="border-b border-slate-200 px-4 py-3 last:border-b-0">
        <p className="text-sm font-medium text-slate-600">{s.title}</p>
        <p className="text-sm text-slate-600">{s.next_step}</p>
      </li>
    );
  const details: Array<[string, string]> = [
    ["Decision", s.decision],
    ["Evidence", s.evidence],
    ["Review", s.review],
    ["Next step", s.next_step],
  ];
  return (
    <li className="grid gap-x-6 gap-y-2 border-b border-slate-200 px-4 py-4 last:border-b-0 md:grid-cols-[11rem_1fr]">
      <div>
        <h3 className="text-sm font-semibold">{s.title}</h3>
        <p className="mt-0.5 font-mono text-xs">
          {s.link ? (
            <Link to={s.link} className="text-teal-800 underline">
              {s.code}
            </Link>
          ) : (
            s.code
          )}
        </p>
        <p className="mt-1">
          {s.status_kind === "exception" ? <span className="text-sm text-amber-900">{s.status}</span> : s.status?.startsWith("revision") ? <span className="text-sm">{s.status}</span> : <StatusBadge status={s.status_kind} />}
        </p>
        <time dateTime={s.record_date ?? undefined} className="mt-0.5 block text-xs text-slate-600">
          {fmtDate(s.record_date)}
        </time>
      </div>
      <div className="min-w-0">
        <dl className="space-y-1.5 text-sm">
          {details.map(([k, v]) => (
            <div key={k} className="grid sm:grid-cols-[5.5rem_1fr]">
              <dt className="text-slate-600">{k}</dt>
              <dd className="max-w-prose break-words">{v}</dd>
            </div>
          ))}
          {s.facts.map((f) => (
            <div key={f.label} className="grid sm:grid-cols-[5.5rem_1fr]">
              <dt className="text-slate-600">{f.label}</dt>
              <dd>{f.value}</dd>
            </div>
          ))}
        </dl>
        {s.blocked.length ? (
          <ul className="mt-2 space-y-0.5 border-l-2 border-amber-500 pl-3 text-sm text-amber-950">
            {s.blocked.map((b) => (
              <li key={b}>{b}</li>
            ))}
          </ul>
        ) : null}
      </div>
    </li>
  );
}

// ---- measure -------------------------------------------------------------------------------------------------
function Measure({ c }: { c: CaseSummary }) {
  const m = c.measure;
  if (!m) return null;
  const count = (n?: number | null, d?: number | null) => (d ? `${n} of ${d} reviewed submissions` : "");
  return (
    <Card title={m.name}>
      <dl className="space-y-3 text-sm">
        <div>
          <dt className="text-slate-600">Baseline</dt>
          <dd>
            <span className="text-xl font-semibold">{m.baseline_display}</span> <span className="text-slate-700">{count(m.baseline_numerator, m.baseline_denominator)}</span>
            <span className="block text-xs text-slate-600">{m.baseline_period}</span>
          </dd>
        </div>
        <div>
          <dt className="text-slate-600">Follow-up</dt>
          <dd>
            {m.result_display ? (
              <>
                <span className="text-xl font-semibold">{m.result_display}</span> <span className="text-slate-700">{count(m.result_numerator, m.result_denominator)}</span>
              </>
            ) : (
              <span className="font-medium">Outcome pending</span>
            )}
            <span className="block text-xs text-slate-600">{m.follow_up_period}</span>
          </dd>
        </div>
        <div>
          <dt className="text-slate-600">Illustrative target</dt>
          <dd>{m.target_display}</dd>
        </div>
      </dl>
      <p className="mt-3 border-t border-slate-200 pt-3 text-xs text-slate-700">{m.definition}</p>
      <p className="mt-2 text-xs text-slate-700">{m.limits}</p>
    </Card>
  );
}

// ---- files ------------------------------------------------------------------------------------------------------
function CaseFiles({ c }: { c: CaseSummary }) {
  const { viewer } = useSession();
  const files: FileOffer[] = [];
  if (c.change_id && can(viewer, "exports.workbook")) files.push({ name: "Program proposal", path: `/programs/${c.program.id}/proposal`, formats: [["docx", "Word"], ["pdf", "PDF"]] });
  if (c.meeting_id) files.push({ name: "Committee packet", path: `/meetings/${c.meeting_id}/packet`, formats: [["docx", "Word"], ["pdf", "PDF"]] });
  if (c.change_id) files.push({ name: "Briefing slides", path: `/changes/${c.change_id}/briefing`, formats: [["pptx", "PowerPoint"], ["pdf", "PDF"]] });
  if (can(viewer, "exports.workbook")) files.push({ name: "Management workbook", path: "/exports/management-workbook", formats: [["xlsx", "Excel"]] });
  if (!files.length) return null;
  return <Downloads title="Documents" files={files} note="Built from the saved records when you download them." />;
}

// ---- procedure --------------------------------------------------------------------------------------------------
function ProcedureChange({ documentId }: { documentId: string }) {
  const { viewer } = useSession();
  const doc = useApi<DocumentDetail>(`/documents/${documentId}`);
  const revisions = (doc.data?.revisions ?? []).slice().sort((a, b) => a.revision_number - b.revision_number);
  const latest = revisions.filter((r) => r.status !== "withdrawn").at(-1);
  const first = revisions[0];
  const comparable = !!latest && !!first && latest.id !== first.id;
  const diff = useApi<DiffOut>(comparable ? `/documents/${documentId}/diff` : null, { from_version: first?.revision_number, to_version: latest?.revision_number });
  if (!doc.data) return null;
  return (
    <>
      {comparable ? (
        <Card
          title={`${doc.data.code}: revision ${first.version_label} compared with ${latest.version_label}`}
          actions={
            <Link to={`/app/documents/${documentId}`} className="text-sm text-teal-800 underline">
              Open the procedure
            </Link>
          }
          bodyClassName="p-0"
        >
          {diff.data ? <DiffView lines={diff.data.lines} fromLabel={first.version_label} toLabel={latest.version_label} /> : <LoadingBlock />}
        </Card>
      ) : null}
      {viewer?.role !== "viewer" ? <FeedbackTable documentId={documentId} revisions={revisions} title="How reviewer comments changed the text" /> : null}
    </>
  );
}
