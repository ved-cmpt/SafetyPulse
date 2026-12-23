import { useNavigate, useSearchParams } from "react-router";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "../../lib/api";
import { addDays, fmtDate, label } from "../../lib/format";
import { enumOptions, optionsFrom, useApi, useProgramOptions, useUsers } from "../../lib/hooks";
import type { ActionDetail, ChangeOut, ImprovementOut, OccurrenceOut, Page, ProgramReviewOut, ReviewOut } from "../../lib/types";
import { useMe } from "../../app/session";
import { FormSection, FormShell, useServerSubmit } from "../../components/FormShell";
import { Checkbox, Notice, PageHeader, Select, TextArea, TextInput } from "../../components/ui";
import { ACTION_SOURCES } from "./ActionsPage";

export const actionSchema = z
  .object({
    title: z.string().trim().min(3, "Title must be at least 3 characters").max(300),
    description: z.string().max(20000),
    source_type: z.enum(ACTION_SOURCES, "Choose the origin type"),
    source_id: z.string().min(1, "Choose the origin record"),
    assignee_id: z.string().min(1, "Choose an assignee"),
    verifier_id: z.string(),
    priority: z.enum(["low", "medium", "high", "critical"]),
    due_date: z.string().min(1, "Choose a due date"),
    completion_criteria: z.string().trim().min(3, "Describe how completion will be judged"),
    category: z.string(),
    is_required: z.boolean(),
    external_reference: z.string().max(300),
  })
  .refine((v) => !v.verifier_id || v.verifier_id !== v.assignee_id, { path: ["verifier_id"], message: "The verifier must be independent of the assignee" });
export type ActionValues = z.infer<typeof actionSchema>;

function useSourceOptions(type: string, programId: string) {
  const occ = useApi<Page<OccurrenceOut>>(type === "obligation_occurrence" ? "/obligation-occurrences" : null, { page_size: 100, status: "outstanding" });
  const reviews = useApi<Page<ReviewOut>>(type === "review_request" ? "/reviews" : null, { page_size: 100 });
  const changes = useApi<Page<ChangeOut>>(type === "change_request" ? "/changes" : null, { page_size: 100 });
  const imps = useApi<Page<ImprovementOut>>(type === "improvement" ? "/improvements" : null, { page_size: 100 });
  const progReviews = useApi<ProgramReviewOut[]>(type === "program_review" && programId ? `/programs/${programId}/reviews` : null);
  switch (type) {
    case "obligation_occurrence":
      return optionsFrom(occ.data?.items, (o) => `${o.code} — ${o.obligation.title} (due ${fmtDate(o.due_date)})`);
    case "review_request":
      return optionsFrom(reviews.data?.items, (r) => `${r.code} — ${r.title}`);
    case "change_request":
      return optionsFrom(changes.data?.items.filter((c) => ["approved", "implementation", "effectiveness_review"].includes(c.status)), (c) => `${c.code} — ${c.title}`);
    case "improvement":
      return optionsFrom(imps.data?.items.filter((i) => !["proposed", "completed"].includes(i.status)), (i) => `${i.code} — ${i.title}`);
    case "program_review":
      return optionsFrom(progReviews.data, (r) => `${r.code} — review of ${fmtDate(r.period_start)}–${fmtDate(r.period_end)}`);
    default:
      return [];
  }
}

export default function ActionFormPage() {
  const [sp] = useSearchParams();
  const navigate = useNavigate();
  const me = useMe();
  const users = useUsers();
  const programs = useProgramOptions();
  const fixedType = sp.get("source_type") ?? "";
  const fixedId = sp.get("source_id") ?? "";
  const programParam = sp.get("program_id") ?? "";
  const form = useForm<ActionValues>({
    resolver: zodResolver(actionSchema),
    defaultValues: {
      title: "",
      description: "",
      source_type: (ACTION_SOURCES as readonly string[]).includes(fixedType) ? (fixedType as ActionValues["source_type"]) : "obligation_occurrence",
      source_id: fixedId,
      assignee_id: "",
      verifier_id: "",
      priority: "medium",
      due_date: addDays(me.workspace.today, 14),
      completion_criteria: "",
      category: "",
      is_required: true,
      external_reference: "",
    },
  });
  const type = form.watch("source_type");
  const sourceOptions = useSourceOptions(type, programParam);
  const { onSubmit, formErrors, submitting } = useServerSubmit(
    form,
    Object.keys(actionSchema.shape),
    (v) =>
      api.post<ActionDetail>("/actions", {
        ...v,
        verifier_id: v.verifier_id || null,
        category: v.category || null,
        external_reference: v.external_reference || null,
      }),
    (r) => navigate(`/app/actions/${r.id}`),
    "Action created and assignee notified",
  );
  const e = form.formState.errors;
  const userOpts = optionsFrom(users.data, (u) => `${u.display_name} — ${label(u.role)}`);
  return (
    <>
      <PageHeader title="New action" breadcrumbs={[{ label: "Actions", to: "/app/actions" }, { label: "New" }]} subtitle="Every action must trace to an origin record. Its program and department are taken from that origin." />
      <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel="Create action" formErrors={formErrors} cancelTo="/app/actions">
        <FormSection title="Origin">
          {fixedType && fixedId ? (
            <Notice tone="info">
              Linked to {label(fixedType)} record from the page you came from.
            </Notice>
          ) : (
            <>
              <Select label="Origin type" required options={enumOptions(ACTION_SOURCES.filter((s) => s !== "meeting_decision"), label)} {...form.register("source_type", { onChange: () => form.setValue("source_id", "") })} error={e.source_type?.message} hint="Meeting-decision actions are recorded from the meeting page." />
              {type === "program_review" && !programParam ? (
                <Select label="Program (to list its reviews)" options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} placeholder="Select a program" onChange={(ev) => navigate(`/app/actions/new?source_type=program_review&program_id=${ev.target.value}`, { replace: true })} />
              ) : null}
              <Select label="Origin record" required options={sourceOptions} placeholder={sourceOptions.length ? "Select origin record" : "No eligible records"} {...form.register("source_id")} error={e.source_id?.message} wrapperClassName="md:col-span-2" />
            </>
          )}
        </FormSection>
        <FormSection title="Action">
          <TextInput label="Title" required wrapperClassName="md:col-span-2" {...form.register("title")} error={e.title?.message} />
          <TextArea label="Description" wrapperClassName="md:col-span-2" {...form.register("description")} />
          <Select label="Assignee" required options={userOpts} placeholder="Select assignee" {...form.register("assignee_id")} error={e.assignee_id?.message} />
          <Select label="Named verifier (optional)" options={userOpts} placeholder="Any HSE coordinator or manager" {...form.register("verifier_id")} error={e.verifier_id?.message} hint="Must be independent of the assignee." />
          <Select label="Priority" options={enumOptions(["low", "medium", "high", "critical"], label)} {...form.register("priority")} />
          <TextInput label="Due date" type="date" required {...form.register("due_date")} error={e.due_date?.message} />
          <TextArea label="Completion criteria" required wrapperClassName="md:col-span-2" {...form.register("completion_criteria")} error={e.completion_criteria?.message} />
          <Select label="Category (optional)" options={enumOptions(["prevention", "correction"], label)} placeholder="None" {...form.register("category")} />
          <TextInput label="External reference (fictional, optional)" {...form.register("external_reference")} hint="e.g. a fictional incident reference" />
          <Checkbox label="Required to close the parent record" checked={form.watch("is_required")} onChange={(v) => form.setValue("is_required", v)} />
        </FormSection>
      </FormShell>
    </>
  );
}
