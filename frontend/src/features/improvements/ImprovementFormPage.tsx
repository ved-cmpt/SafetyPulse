import { useNavigate } from "react-router";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "../../lib/api";
import { label } from "../../lib/format";
import { optionsFrom, useDepartments, useProgramOptions, useUsers } from "../../lib/hooks";
import type { ImprovementDetail } from "../../lib/types";
import { FormSection, FormShell, useServerSubmit } from "../../components/FormShell";
import { PageHeader, Select, TextArea, TextInput } from "../../components/ui";

const num = z.string().trim().regex(/^-?\d+(\.\d+)?$/, "Enter a number");
export const improvementSchema = z
  .object({
    title: z.string().trim().min(3, "Title must be at least 3 characters").max(300),
    problem_statement: z.string().trim().min(3, "Describe the problem"),
    program_id: z.string(),
    department_id: z.string().min(1, "Choose a department"),
    owner_id: z.string().min(1, "Choose an owner"),
    metric_name: z.string().trim().min(2, "Name the metric"),
    metric_definition: z.string().trim().min(3, "Define how the metric is calculated"),
    baseline_value: num,
    unit: z.string().trim().min(1, "Unit is required"),
    baseline_period_start: z.string().min(1, "Required"),
    baseline_period_end: z.string().min(1, "Required"),
    target_value: num,
    target_unit: z.string().trim().min(1, "Unit is required"),
    intervention: z.string().trim().min(3, "Describe the proposed intervention"),
    start_date: z.string(),
    target_review_date: z.string().min(1, "Required"),
    external_reference: z.string().max(300),
  })
  .refine((v) => v.unit.trim() === v.target_unit.trim(), { path: ["target_unit"], message: "Target must use the same unit as the baseline" })
  .refine((v) => !v.baseline_period_start || !v.baseline_period_end || v.baseline_period_start <= v.baseline_period_end, { path: ["baseline_period_end"], message: "End must be on or after start" });
type Values = z.infer<typeof improvementSchema>;

export default function ImprovementFormPage() {
  const navigate = useNavigate();
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  const form = useForm<Values>({
    resolver: zodResolver(improvementSchema),
    defaultValues: {
      title: "",
      problem_statement: "",
      program_id: "",
      department_id: "",
      owner_id: "",
      metric_name: "",
      metric_definition: "",
      baseline_value: "",
      unit: "",
      baseline_period_start: "",
      baseline_period_end: "",
      target_value: "",
      target_unit: "",
      intervention: "",
      start_date: "",
      target_review_date: "",
      external_reference: "",
    },
  });
  const { onSubmit, formErrors, submitting } = useServerSubmit(
    form,
    Object.keys(improvementSchema.shape),
    (v) =>
      api.post<ImprovementDetail>("/improvements", {
        ...v,
        program_id: v.program_id || null,
        start_date: v.start_date || null,
        external_reference: v.external_reference || null,
      }),
    (r) => navigate(`/app/improvements/${r.id}`),
    "Improvement initiative proposed",
  );
  const e = form.formState.errors;
  return (
    <>
      <PageHeader title="New improvement initiative" breadcrumbs={[{ label: "Improvements", to: "/app/improvements" }, { label: "New" }]} subtitle="Define the metric once; later results must use the same unit and a comparable time window." />
      <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel="Propose initiative" formErrors={formErrors} cancelTo="/app/improvements">
        <FormSection title="Initiative">
          <TextInput label="Title" required wrapperClassName="md:col-span-2" {...form.register("title")} error={e.title?.message} />
          <TextArea label="Problem statement" required wrapperClassName="md:col-span-2" {...form.register("problem_statement")} error={e.problem_statement?.message} />
          <Select label="Department" required options={optionsFrom(depts.data, (d) => d.name)} placeholder="Select department" {...form.register("department_id")} error={e.department_id?.message} />
          <Select label="Program (optional)" options={optionsFrom(programs.data?.items.filter((p) => p.status !== "archived"), (p) => `${p.code} ${p.name}`)} placeholder="None" {...form.register("program_id")} />
          <Select label="Owner" required options={optionsFrom(users.data, (u) => `${u.display_name} — ${label(u.role)}`)} placeholder="Select owner" {...form.register("owner_id")} error={e.owner_id?.message} />
          <TextArea label="Proposed intervention" required {...form.register("intervention")} error={e.intervention?.message} />
          <TextInput label="Start date" type="date" {...form.register("start_date")} />
          <TextInput label="Target review date" type="date" required {...form.register("target_review_date")} error={e.target_review_date?.message} />
          <TextInput label="External reference (fictional, optional)" {...form.register("external_reference")} hint="e.g. a fictional incident-system reference; no integration." />
        </FormSection>
        <FormSection title="Metric, baseline and target">
          <TextInput label="Metric name" required {...form.register("metric_name")} error={e.metric_name?.message} />
          <TextArea label="Metric definition" required {...form.register("metric_definition")} error={e.metric_definition?.message} />
          <TextInput label="Baseline value" inputMode="decimal" required {...form.register("baseline_value")} error={e.baseline_value?.message} />
          <TextInput label="Unit" required placeholder="e.g. % of records late" {...form.register("unit")} error={e.unit?.message} />
          <TextInput label="Baseline period start" type="date" required {...form.register("baseline_period_start")} error={e.baseline_period_start?.message} />
          <TextInput label="Baseline period end" type="date" required {...form.register("baseline_period_end")} error={e.baseline_period_end?.message} />
          <TextInput label="Target value" inputMode="decimal" required {...form.register("target_value")} error={e.target_value?.message} />
          <TextInput label="Target unit" required {...form.register("target_unit")} error={e.target_unit?.message} />
        </FormSection>
      </FormShell>
    </>
  );
}
