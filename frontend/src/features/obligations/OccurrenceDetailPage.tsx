import { useState } from "react";
import { Link, useParams } from "react-router";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus, Upload } from "lucide-react";
import { api } from "../../lib/api";
import { fmtDate, fmtDateTime, label } from "../../lib/format";
import { applyServerErrors } from "../../lib/forms";
import { useAction, useApi } from "../../lib/hooks";
import { can, canSubmitEvidence, occurrenceTransitions } from "../../lib/permissions";
import type { OccurrenceDetail } from "../../lib/types";
import { useSession } from "../../app/session";
import { AuditTimeline } from "../../components/domain";
import { TransitionBar } from "../../components/TransitionBar";
import { Button, ButtonLink, Card, DefinitionList, ErrorState, LoadingBlock, Notice, PageHeader, RecordLink, StatusBadge, TextArea, TextInput } from "../../components/ui";

export const evidenceSchema = z.object({
  summary: z.string().trim().min(3, "Summarize the evidence (at least 3 characters)").max(20000),
  reference: z.string().trim().min(3, "Give a fictional document link or reference").max(300),
  notes: z.string().max(20000),
});
type EvidenceValues = z.infer<typeof evidenceSchema>;

export default function OccurrenceDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<OccurrenceDetail>(`/obligation-occurrences/${id}`);
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const o = q.data;
  const terminal = ["accepted", "waived", "canceled"].includes(o.status);
  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Obligations", to: "/app/obligations?view=occurrences" },
          { label: o.obligation.code, to: `/app/obligations/${o.obligation.id}` },
          { label: o.code },
        ]}
        title={
          <>
            <span className="mr-2 font-mono text-base text-slate-500">{o.code}</span>
            {o.obligation.title}
          </>
        }
        meta={
          <>
            <StatusBadge status={o.status} overdue={o.is_overdue} />
            <span className="text-sm text-slate-700">Due {fmtDate(o.due_date)}</span>
            {!terminal && o.days_until_due !== null && o.days_until_due !== undefined ? (
              <span className="text-sm text-slate-600">({o.days_until_due < 0 ? `${-o.days_until_due} days overdue` : `${o.days_until_due} days left`})</span>
            ) : null}
          </>
        }
        actions={
          <TransitionBar
            specs={occurrenceTransitions(viewer, o)}
            onSubmit={(payload) => api.post(`/obligation-occurrences/${o.id}/transitions`, { ...payload, expected_version: o.version })}
          />
        }
      />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card title="Occurrence">
            <DefinitionList
              items={[
                ["Obligation", <RecordLink to={`/app/obligations/${o.obligation.id}`} code={o.obligation.code} title={o.obligation.title} />],
                ["Program", <RecordLink to={`/app/programs/${o.obligation.program.id}`} code={o.obligation.program.code} title={o.obligation.program.name} />],
                ["Owner", o.obligation.owner.display_name],
                ["Independent reviewer", o.reviewer.display_name],
                ["Cycle", `#${o.sequence} · ${label(o.obligation.recurrence)}`],
                ["Accepted", o.accepted_at ? `${fmtDateTime(o.accepted_at)}${o.accepted_on_time === false ? " (after due date)" : o.accepted_on_time ? " (on time)" : ""}` : "—"],
              ]}
            />
            <div className="mt-4">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Required evidence</p>
              <p className="mt-0.5 whitespace-pre-line text-sm">{o.obligation.required_evidence || "—"}</p>
            </div>
            {o.closed_reason ? (
              <div className="mt-3">
                <Notice tone="warning" title={`${label(o.status)} — reason`}>
                  {o.closed_reason}
                </Notice>
              </div>
            ) : null}
            {o.status === "waived" ? <p className="mt-2 text-xs text-slate-600">Waived occurrences are excluded from acceptance-rate denominators and are never counted as accepted.</p> : null}
          </Card>
          {canSubmitEvidence(viewer, o) ? <EvidenceForm occ={o} /> : null}
          <Card title={`Evidence submissions (${o.evidence?.length ?? 0})`}>
            {!o.evidence?.length ? (
              <p className="text-sm text-slate-600">No evidence has been submitted yet.</p>
            ) : (
              <ol className="space-y-3">
                {o.evidence
                  .slice()
                  .reverse()
                  .map((ev) => (
                    <li key={ev.id} className="rounded-md border border-slate-200 p-3 text-sm">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-medium">{ev.summary}</p>
                        <StatusBadge status={ev.decision} />
                      </div>
                      <p className="mt-1 text-slate-700">
                        Reference: <span className="font-mono text-xs">{ev.reference}</span>
                      </p>
                      {ev.notes ? <p className="mt-1 whitespace-pre-line text-slate-700">{ev.notes}</p> : null}
                      <p className="mt-1 text-xs text-slate-600">
                        Submitted by {ev.submitted_by.display_name} on {fmtDateTime(ev.submitted_at)}
                        {ev.decided_by ? ` · ${label(ev.decision)} by ${ev.decided_by.display_name} on ${fmtDateTime(ev.decided_at)}` : ""}
                      </p>
                      {ev.decision_reason ? <p className="mt-1 text-xs italic text-slate-700">“{ev.decision_reason}”</p> : null}
                    </li>
                  ))}
              </ol>
            )}
          </Card>
          {o.status === "returned" || o.is_overdue ? (
            can(viewer, "actions.create") ? (
              <p className="text-sm">
                Gap identified?{" "}
                <Link className="text-teal-800 underline" to={`/app/actions/new?source_type=obligation_occurrence&source_id=${o.id}&program_id=${o.obligation.program.id}`}>
                  Raise a corrective action from this occurrence
                </Link>
              </p>
            ) : null
          ) : null}
        </div>
        <AuditTimeline type="obligation_occurrence" id={o.id} />
      </div>
    </>
  );
}

function EvidenceForm({ occ }: { occ: OccurrenceDetail }) {
  const [open, setOpen] = useState(occ.status !== "not_started");
  const [errors, setErrors] = useState<string[]>([]);
  const form = useForm<EvidenceValues>({ resolver: zodResolver(evidenceSchema), defaultValues: { summary: "", reference: "", notes: "" } });
  const m = useAction((v: EvidenceValues) => api.post(`/obligation-occurrences/${occ.id}/evidence`, { ...v, expected_version: occ.version }), {
    success: "Evidence submitted for independent review",
    onSuccess: () => form.reset(),
  });
  const e = form.formState.errors;
  if (!open)
    return (
      <Button variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />} onClick={() => setOpen(true)}>
        Submit evidence
      </Button>
    );
  return (
    <Card title={occ.status === "returned" ? "Resubmit evidence" : "Submit evidence"}>
      <form
        noValidate
        className="space-y-3"
        onSubmit={form.handleSubmit(async (v) => {
          setErrors([]);
          try {
            await m.mutateAsync(v);
          } catch (err) {
            setErrors(applyServerErrors(err, form.setError, ["summary", "reference", "notes"]));
          }
        })}
      >
        <TextArea label="Evidence summary" required {...form.register("summary")} error={e.summary?.message} />
        <TextInput label="Document link or reference (fictional)" required placeholder="e.g. DMS://demo/hse/2026-Q4-doc-review.pdf" {...form.register("reference")} error={e.reference?.message} hint="Text reference only — no files are uploaded in this demo." />
        <TextArea label="Notes (optional)" rows={2} {...form.register("notes")} />
        {errors.length ? <Notice tone="danger">{errors.join(" ")}</Notice> : null}
        <div className="flex justify-end gap-2">
          <ButtonLink to={`/app/obligations/${occ.obligation.id}`}>Back to obligation</ButtonLink>
          <Button type="submit" variant="primary" loading={m.isPending} icon={<Upload className="h-4 w-4" aria-hidden />}>
            Submit evidence
          </Button>
        </div>
      </form>
    </Card>
  );
}
