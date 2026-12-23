import { useEffect } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "../../lib/api";
import { label } from "../../lib/format";
import { enumOptions, optionsFrom, useApi, useProgramOptions, useUsers } from "../../lib/hooks";
import type { ObligationOut } from "../../lib/types";
import { FormSection, FormShell, useServerSubmit } from "../../components/FormShell";
import { Checkbox, ErrorState, LoadingBlock, PageHeader, Select, TextArea, TextInput } from "../../components/ui";
import { PRIORITIES, RECURRENCES, SOURCE_TYPES } from "./ObligationsPage";

const schema = z
  .object({
    program_id: z.string().min(1, "Choose a program"),
    title: z.string().trim().min(3, "Title must be at least 3 characters").max(300),
    description: z.string().max(20000),
    source_type: z.enum(SOURCE_TYPES),
    source_reference: z.string().max(300),
    owner_id: z.string().min(1, "Choose an owner"),
    reviewer_id: z.string().min(1, "Choose an independent reviewer"),
    recurrence: z.enum(RECURRENCES),
    custom_interval_months: z.string(),
    first_due_date: z.string().min(1, "Choose the first due date"),
    required_evidence: z.string().max(20000),
    priority: z.enum(PRIORITIES),
    is_active: z.boolean(),
  })
  .refine((v) => v.owner_id !== v.reviewer_id, { path: ["reviewer_id"], message: "The reviewer must be independent of the owner" })
  .refine((v) => v.recurrence !== "custom" || /^\d+$/.test(v.custom_interval_months), { path: ["custom_interval_months"], message: "Enter the interval in months" });
type Values = z.infer<typeof schema>;
const FIELDS = ["program_id", "title", "description", "source_type", "source_reference", "owner_id", "reviewer_id", "recurrence", "custom_interval_months", "first_due_date", "required_evidence", "priority", "is_active"];

export default function ObligationFormPage() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const editing = !!id;
  const navigate = useNavigate();
  const existing = useApi<ObligationOut>(editing ? `/obligations/${id}` : null);
  const programs = useProgramOptions();
  const users = useUsers();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      program_id: sp.get("program_id") ?? "",
      title: "",
      description: "",
      source_type: "internal_policy",
      source_reference: "",
      owner_id: "",
      reviewer_id: "",
      recurrence: "quarterly",
      custom_interval_months: "",
      first_due_date: "",
      required_evidence: "",
      priority: "medium",
      is_active: true,
    },
  });
  const o = existing.data;
  useEffect(() => {
    if (o)
      form.reset({
        program_id: o.program.id,
        title: o.title,
        description: o.description,
        source_type: o.source_type,
        source_reference: o.source_reference,
        owner_id: o.owner.id,
        reviewer_id: o.reviewer.id,
        recurrence: o.recurrence,
        custom_interval_months: o.custom_interval_months ? String(o.custom_interval_months) : "",
        first_due_date: o.first_due_date,
        required_evidence: o.required_evidence,
        priority: o.priority,
        is_active: o.is_active,
      });
  }, [o, form]);
  const { onSubmit, formErrors, submitting } = useServerSubmit(
    form,
    FIELDS,
    (v) =>
      editing
        ? api.patch<ObligationOut>(`/obligations/${id}`, {
            expected_version: o?.version,
            title: v.title,
            description: v.description,
            source_reference: v.source_reference,
            owner_id: v.owner_id,
            reviewer_id: v.reviewer_id,
            required_evidence: v.required_evidence,
            priority: v.priority,
            is_active: v.is_active,
          })
        : api.post<ObligationOut>("/obligations", {
            program_id: v.program_id,
            title: v.title,
            description: v.description,
            source_type: v.source_type,
            source_reference: v.source_reference,
            owner_id: v.owner_id,
            reviewer_id: v.reviewer_id,
            recurrence: v.recurrence,
            custom_interval_months: v.recurrence === "custom" ? Number(v.custom_interval_months) : null,
            first_due_date: v.first_due_date,
            required_evidence: v.required_evidence,
            priority: v.priority,
          }),
    (r) => navigate(`/app/obligations/${r.id}`),
    editing ? "Obligation updated" : "Obligation created and occurrences scheduled",
  );
  if (editing && existing.isLoading) return <LoadingBlock />;
  if (editing && existing.isError) return <ErrorState error={existing.error} />;
  const e = form.formState.errors;
  const userOpts = optionsFrom(users.data, (u) => `${u.display_name} — ${label(u.role)}`);
  const recurrence = form.watch("recurrence");
  return (
    <>
      <PageHeader
        title={editing ? `Edit ${o?.code ?? "obligation"}` : "New internal obligation"}
        breadcrumbs={[{ label: "Obligations", to: "/app/obligations" }, { label: editing ? "Edit" : "New" }]}
        subtitle="Use fictional internal requirements or program commitments only — not real statutory obligations."
      />
      <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel={editing ? "Save changes" : "Create obligation"} formErrors={formErrors} cancelTo={editing ? `/app/obligations/${id}` : "/app/obligations"}>
        <FormSection title="Obligation">
          <Select label="Program" required disabled={editing} options={optionsFrom(programs.data?.items.filter((p) => p.status !== "archived"), (p) => `${p.code} ${p.name}`)} placeholder="Select a program" {...form.register("program_id")} error={e.program_id?.message} />
          <Select label="Source type" disabled={editing} options={enumOptions(SOURCE_TYPES, label)} {...form.register("source_type")} />
          <TextInput label="Title" required wrapperClassName="md:col-span-2" {...form.register("title")} error={e.title?.message} />
          <TextArea label="Description" wrapperClassName="md:col-span-2" {...form.register("description")} />
          <TextInput label="Source reference (fictional)" {...form.register("source_reference")} hint="e.g. HSE Governance Policy §4.2 (demo)" />
          <Select label="Priority" options={enumOptions(PRIORITIES, label)} {...form.register("priority")} />
          <Select label="Owner" required options={userOpts} placeholder="Select owner" {...form.register("owner_id")} error={e.owner_id?.message} />
          <Select label="Evidence reviewer" required options={userOpts} placeholder="Select an independent reviewer" {...form.register("reviewer_id")} error={e.reviewer_id?.message} hint="Accepts or returns evidence; cannot be the owner." />
          <TextArea label="Required evidence" wrapperClassName="md:col-span-2" {...form.register("required_evidence")} />
        </FormSection>
        <FormSection title="Schedule" description="Recurring obligations generate one occurrence per due date (month-end dates are clamped, e.g. Jan 31 → Feb 28/29). Occurrences are generated up to 60 days ahead.">
          <Select label="Recurrence" disabled={editing} options={enumOptions(RECURRENCES, label)} {...form.register("recurrence")} />
          {recurrence === "custom" ? <TextInput label="Custom interval (months)" inputMode="numeric" disabled={editing} {...form.register("custom_interval_months")} error={e.custom_interval_months?.message} /> : null}
          <TextInput label="First due date" type="date" required disabled={editing} {...form.register("first_due_date")} error={e.first_due_date?.message} />
          {editing ? <Checkbox label="Active (generates future occurrences)" checked={form.watch("is_active")} onChange={(v) => form.setValue("is_active", v)} /> : null}
        </FormSection>
      </FormShell>
    </>
  );
}
