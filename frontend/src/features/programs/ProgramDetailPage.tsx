import { useState } from "react";
import { Link, useParams } from "react-router";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Pencil, Plus } from "lucide-react";
import { api } from "../../lib/api";
import { fmtDate, fmtDateTime, label } from "../../lib/format";
import { enumOptions, optionsFrom, useAction, useApi, usePage, useProgramOptions } from "../../lib/hooks";
import { applyServerErrors } from "../../lib/forms";
import { can, programTransitions } from "../../lib/permissions";
import type { ActionOut, ChangeOut, DashboardOut, DocumentOut, ObligationOut, ProgramOut, ProgramReviewOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { AuditTimeline } from "../../components/domain";
import { TransitionBar } from "../../components/TransitionBar";
import { MetricCard } from "../dashboard/DashboardPage";
import {
  Button,
  ButtonLink,
  Card,
  DataTable,
  DefinitionList,
  Dialog,
  EmptyState,
  ErrorState,
  LoadingBlock,
  Notice,
  PageHeader,
  RecordLink,
  Select,
  StatusBadge,
  TabPanel,
  Tabs,
  TextArea,
  TextInput,
} from "../../components/ui";

type Tab = "overview" | "obligations" | "documents" | "reviews" | "actions" | "changes" | "performance";

export default function ProgramDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<ProgramOut>(`/programs/${id}`);
  const [tab, setTab] = useState<Tab>("overview");
  const [transferTo, setTransferTo] = useState("");
  const programs = useProgramOptions();

  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const p = q.data;
  const canEdit = p.status !== "archived" && !!viewer && (p.owner?.id === viewer.id || ["hse_coordinator", "hse_manager"].includes(viewer.role));

  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Programs", to: "/app/programs" }, { label: p.code }]}
        title={
          <>
            <span className="mr-2 font-mono text-base text-slate-500">{p.code}</span>
            {p.name}
          </>
        }
        meta={
          <>
            <StatusBadge status={p.status} />
            {p.review_overdue ? <StatusBadge status="overdue" /> : null}
            {p.status === "draft" && p.activation_requested_at ? <span className="text-xs text-slate-600">Activation requested {fmtDateTime(p.activation_requested_at)}</span> : null}
          </>
        }
        actions={
          <>
            {canEdit ? (
              <ButtonLink to={`/app/programs/${p.id}/edit`} icon={<Pencil className="h-4 w-4" aria-hidden />}>
                Edit
              </ButtonLink>
            ) : null}
            <TransitionBar
              specs={programTransitions(viewer, p)}
              onSubmit={(payload) => api.post(`/programs/${p.id}/transitions`, { ...payload, expected_version: p.version })}
              extraFields={(t) =>
                t === "archive" ? (
                  <Select
                    label="Transfer open obligations and actions to"
                    value={transferTo}
                    onChange={(e) => setTransferTo(e.target.value)}
                    options={optionsFrom(
                      programs.data?.items.filter((x) => x.id !== p.id && ["active", "under_review"].includes(x.status)),
                      (x) => `${x.code} ${x.name}`,
                    )}
                    placeholder="No transfer (only if nothing is open)"
                    hint={`${p.open_obligations ?? 0} open obligations and ${p.open_actions ?? 0} open actions are linked to this program.`}
                  />
                ) : null
              }
              buildExtra={(t) => (t === "archive" && transferTo ? { transfer_to_program_id: transferTo } : null)}
            />
          </>
        }
      />
      <Tabs<Tab>
        label="Program sections"
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "overview", label: "Overview & objectives", count: p.objectives.length },
          { id: "obligations", label: "Obligations", count: p.open_obligations },
          { id: "documents", label: "Documents" },
          { id: "reviews", label: "Review history" },
          { id: "actions", label: "Actions", count: p.open_actions },
          { id: "changes", label: "Changes" },
          { id: "performance", label: "Performance" },
        ]}
      />
      <TabPanel id={tab}>
        {tab === "overview" ? (
          <div className="grid items-start gap-4 lg:grid-cols-3">
            <div className="space-y-4 lg:col-span-2">
              <Card title="Program details">
                <DefinitionList
                  items={[
                    ["Category", label(p.category)],
                    ["Department", p.department.name],
                    ["Owner", p.owner?.display_name ?? "Not assigned"],
                    ["Sponsor", p.sponsor?.display_name ?? "—"],
                    ["Start date", fmtDate(p.start_date)],
                    ["Review frequency", `${p.review_frequency_months} months`],
                    ["Next review", fmtDate(p.next_review_date)],
                    ["Activated", fmtDateTime(p.activated_at)],
                  ]}
                />
                {p.description ? <p className="mt-4 whitespace-pre-line text-sm text-slate-800">{p.description}</p> : null}
                {p.archive_reason ? <Notice tone="warning" title="Archived">{p.archive_reason}</Notice> : null}
              </Card>
              <Card title="Objectives">
                {p.objectives.length === 0 ? (
                  <p className="text-sm text-slate-600">No objectives yet — at least one is required before activation.</p>
                ) : (
                  <ol className="space-y-2">
                    {p.objectives.map((o, i) => (
                      <li key={o.id} className="rounded-md border border-slate-100 p-3 text-sm">
                        <p className="font-medium">
                          {i + 1}. {o.title}
                        </p>
                        {o.measure || o.target ? (
                          <p className="mt-0.5 text-slate-600">
                            {o.measure ? `Measure: ${o.measure}` : ""}
                            {o.measure && o.target ? " · " : ""}
                            {o.target ? `Target: ${o.target}` : ""}
                          </p>
                        ) : null}
                      </li>
                    ))}
                  </ol>
                )}
              </Card>
              <Card title="Success measures">
                <p className="whitespace-pre-line text-sm">{p.success_measures || "—"}</p>
              </Card>
            </div>
            <AuditTimeline type="program" id={p.id} />
          </div>
        ) : null}
        {tab === "obligations" ? <ProgramObligations programId={p.id} /> : null}
        {tab === "documents" ? <ProgramDocuments programId={p.id} /> : null}
        {tab === "reviews" ? <ProgramReviews program={p} canReview={can(viewer, "programs.review") && p.status !== "archived"} canAct={can(viewer, "actions.create")} /> : null}
        {tab === "actions" ? <ProgramActions programId={p.id} /> : null}
        {tab === "changes" ? <ProgramChanges programId={p.id} /> : null}
        {tab === "performance" ? <ProgramPerformance programId={p.id} /> : null}
      </TabPanel>
    </>
  );
}

function ProgramObligations({ programId }: { programId: string }) {
  const q = usePage<ObligationOut>("/obligations", { program_id: programId, page_size: 100 });
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} />;
  if (!q.data?.items.length) return <EmptyState title="No obligations linked">Internal obligations for this program will appear here.</EmptyState>;
  return (
    <DataTable
      caption="Program obligations"
      rows={q.data.items}
      rowKey={(o) => o.id}
      columns={[
        { header: "Obligation", cell: (o) => <RecordLink to={`/app/obligations/${o.id}`} code={o.code} title={o.title} /> },
        { header: "Recurrence", cell: (o) => label(o.recurrence) },
        { header: "Owner", cell: (o) => o.owner.display_name, hideSm: true },
        { header: "Next due", cell: (o) => fmtDate(o.next_due_date) },
        { header: "Open / overdue", cell: (o) => `${o.open_occurrences ?? 0} / ${o.overdue_occurrences ?? 0}` },
      ]}
    />
  );
}

function ProgramDocuments({ programId }: { programId: string }) {
  const q = usePage<DocumentOut>("/documents", { program_id: programId, page_size: 100 });
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} />;
  if (!q.data?.items.length) return <EmptyState title="No linked documents" />;
  return (
    <DataTable
      caption="Program documents"
      rows={q.data.items}
      rowKey={(d) => d.id}
      columns={[
        { header: "Document", cell: (d) => <RecordLink to={`/app/documents/${d.id}`} code={d.code} title={d.title} /> },
        { header: "Type", cell: (d) => label(d.doc_type), hideSm: true },
        { header: "Effective version", cell: (d) => d.effective_revision?.version_label ?? "—" },
        { header: "Status", cell: (d) => <StatusBadge status={d.status} /> },
        { header: "Next review", cell: (d) => fmtDate(d.next_review_date) },
      ]}
    />
  );
}

function ProgramActions({ programId }: { programId: string }) {
  const q = usePage<ActionOut>("/actions", { program_id: programId, page_size: 100 });
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} />;
  if (!q.data?.items.length) return <EmptyState title="No actions linked to this program" />;
  return (
    <DataTable
      caption="Program actions"
      rows={q.data.items}
      rowKey={(a) => a.id}
      columns={[
        { header: "Action", cell: (a) => <RecordLink to={`/app/actions/${a.id}`} code={a.code} title={a.title} /> },
        { header: "Origin", cell: (a) => a.source?.code ?? label(a.source_type), hideSm: true },
        { header: "Assignee", cell: (a) => a.assignee.display_name, hideSm: true },
        { header: "Due", cell: (a) => fmtDate(a.due_date) },
        { header: "Status", cell: (a) => <StatusBadge status={a.status} overdue={a.is_overdue} /> },
      ]}
    />
  );
}

function ProgramChanges({ programId }: { programId: string }) {
  const q = usePage<ChangeOut>("/changes", { program_id: programId, page_size: 100 });
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} />;
  if (!q.data?.items.length) return <EmptyState title="No change requests affect this program" />;
  return (
    <DataTable
      caption="Changes affecting this program"
      rows={q.data.items}
      rowKey={(c) => c.id}
      columns={[
        { header: "Change", cell: (c) => <RecordLink to={`/app/changes/${c.id}`} code={c.code} title={c.title} /> },
        { header: "Owner", cell: (c) => c.owner.display_name, hideSm: true },
        { header: "Target date", cell: (c) => fmtDate(c.target_date) },
        { header: "Status", cell: (c) => <StatusBadge status={c.status} /> },
      ]}
    />
  );
}

function ProgramPerformance({ programId }: { programId: string }) {
  const q = useApi<DashboardOut>("/dashboard", { program_id: programId });
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError || !q.data) return <ErrorState error={q.error} />;
  const keys = ["outstanding_obligations", "overdue_obligations", "acceptance_rate", "on_time_acceptance", "actions_due", "actions_overdue", "action_verification_rate", "avg_action_turnaround_days"];
  const ms = q.data.metrics.filter((m) => keys.includes(m.key));
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-600">
        Program-filtered metrics for {fmtDate(q.data.period_from)} – {fmtDate(q.data.period_to)}. Open the{" "}
        <Link className="text-teal-800 underline" to={`/app/dashboard?program_id=${programId}`}>
          dashboard
        </Link>{" "}
        for the full set.
      </p>
      <div className="divide-y divide-slate-200 rounded border border-rule">{(ms.length ? ms : q.data.metrics).map((m) => <MetricCard key={m.key} m={m} />)}</div>
    </div>
  );
}

const reviewSchema = z
  .object({
    period_start: z.string().min(1, "Required"),
    period_end: z.string().min(1, "Required"),
    progress_summary: z.string().trim().min(3, "Summarize progress"),
    evidence: z.string(),
    gaps: z.string(),
    recommendations: z.string(),
    next_review_date: z.string().min(1, "Required"),
    decision: z.enum(["continue", "continue_with_actions", "recommend_archive"]),
  })
  .refine((v) => !v.period_start || !v.period_end || v.period_start <= v.period_end, { path: ["period_end"], message: "Period end must be on or after the start" });
type ReviewValues = z.infer<typeof reviewSchema>;

function ProgramReviews({ program, canReview, canAct }: { program: ProgramOut; canReview: boolean; canAct: boolean }) {
  const q = useApi<ProgramReviewOut[] | { items: ProgramReviewOut[] }>(`/programs/${program.id}/reviews`);
  const [open, setOpen] = useState(false);
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const form = useForm<ReviewValues>({
    resolver: zodResolver(reviewSchema),
    defaultValues: { period_start: "", period_end: "", progress_summary: "", evidence: "", gaps: "", recommendations: "", next_review_date: "", decision: "continue" },
  });
  const m = useAction((v: ReviewValues) => api.post(`/programs/${program.id}/reviews`, { ...v, expected_version: program.version }), {
    success: "Program review recorded",
    onSuccess: () => {
      setOpen(false);
      form.reset();
    },
  });
  const rows = Array.isArray(q.data) ? q.data : (q.data?.items ?? []);
  const e = form.formState.errors;
  return (
    <div className="space-y-3">
      {canReview ? (
        <div className="flex justify-end">
          <Button variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />} onClick={() => setOpen(true)}>
            Record program review
          </Button>
        </div>
      ) : null}
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} />
      ) : rows.length === 0 ? (
        <EmptyState title="No program reviews yet">Each review cycle is kept as a separate record; earlier cycles are never overwritten.</EmptyState>
      ) : (
        <ol className="space-y-3">
          {rows.map((r) => (
            <li key={r.id}>
              <Card
                title={
                  <span>
                    <span className="font-mono text-xs text-slate-500">{r.code}</span> Review of {fmtDate(r.period_start)} – {fmtDate(r.period_end)}
                  </span>
                }
                actions={<StatusBadge status={r.decision} />}
              >
                <DefinitionList
                  items={[
                    ["Reviewer", r.reviewer.display_name],
                    ["Reviewed", fmtDateTime(r.reviewed_at)],
                    ["Progress summary", <span className="whitespace-pre-line">{r.progress_summary}</span>],
                    ["Evidence", r.evidence || "—"],
                    ["Gaps", r.gaps || "—"],
                    ["Recommendations", r.recommendations || "—"],
                    ["Next review date", fmtDate(r.next_review_date)],
                  ]}
                />
                {canAct ? (
                  <div className="mt-3">
                    <Link className="text-sm text-teal-800 underline" to={`/app/actions/new?source_type=program_review&source_id=${r.id}&program_id=${program.id}`}>
                      Raise an action from this review
                    </Link>
                  </div>
                ) : null}
              </Card>
            </li>
          ))}
        </ol>
      )}
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={`Program review — ${program.code}`}
        wide
        footer={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button
              variant="primary"
              loading={m.isPending}
              onClick={form.handleSubmit(async (v) => {
                setFormErrors([]);
                try {
                  await m.mutateAsync(v);
                } catch (err) {
                  setFormErrors(applyServerErrors(err, form.setError, Object.keys(v)));
                }
              })}
            >
              Save review
            </Button>
          </>
        }
      >
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <TextInput label="Period start" type="date" required {...form.register("period_start")} error={e.period_start?.message} />
          <TextInput label="Period end" type="date" required {...form.register("period_end")} error={e.period_end?.message} />
          <TextArea label="Progress summary" required wrapperClassName="md:col-span-2" {...form.register("progress_summary")} error={e.progress_summary?.message} />
          <TextArea label="Evidence reviewed" {...form.register("evidence")} />
          <TextArea label="Gaps" {...form.register("gaps")} />
          <TextArea label="Recommendations" wrapperClassName="md:col-span-2" {...form.register("recommendations")} />
          <TextInput label="Next review date" type="date" required {...form.register("next_review_date")} error={e.next_review_date?.message} />
          <Select label="Decision" options={enumOptions(["continue", "continue_with_actions", "recommend_archive"], label)} {...form.register("decision")} />
        </div>
        {formErrors.length ? (
          <div className="mt-3">
            <Notice tone="danger">{formErrors.join(" ")}</Notice>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
