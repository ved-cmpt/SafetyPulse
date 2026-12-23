import { useNavigate } from "react-router";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "../../lib/api";
import { label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, useProgramOptions, useUsers } from "../../lib/hooks";
import type { DocumentDetail } from "../../lib/types";
import { FormSection, FormShell, useServerSubmit } from "../../components/FormShell";
import { Checkbox, PageHeader, Select, TextInput } from "../../components/ui";
import { MarkdownEditor } from "./MarkdownEditor";
import { DOC_TYPES } from "./DocumentsPage";

const schema = z.object({
  title: z.string().trim().min(3, "Title must be at least 3 characters").max(300),
  doc_type: z.enum(DOC_TYPES),
  department_id: z.string().min(1, "Choose a department"),
  program_id: z.string(),
  owner_id: z.string().min(1, "Choose an owner"),
  classification: z.enum(["demo_internal", "public"]),
  review_interval_months: z.string().regex(/^\d+$/, "Whole months").refine((v) => Number(v) >= 1 && Number(v) <= 60, "Between 1 and 60"),
  requires_manager_signoff: z.boolean(),
  body_markdown: z.string().trim().min(10, "Add the document text (at least 10 characters)").max(20000),
  change_summary: z.string().max(300),
});
type Values = z.infer<typeof schema>;

const TEMPLATE = `# Purpose

_Fictional sample text for demonstration only — not for workplace use._

## Scope

## Responsibilities

## Procedure

1.
`;

export default function DocumentFormPage() {
  const navigate = useNavigate();
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      title: "",
      doc_type: "procedure",
      department_id: "",
      program_id: "",
      owner_id: "",
      classification: "demo_internal",
      review_interval_months: "12",
      requires_manager_signoff: true,
      body_markdown: TEMPLATE,
      change_summary: "Initial issue",
    },
  });
  const { onSubmit, formErrors, submitting } = useServerSubmit(
    form,
    Object.keys(schema.shape),
    (v) =>
      api.post<DocumentDetail>("/documents", {
        ...v,
        program_id: v.program_id || null,
        review_interval_months: Number(v.review_interval_months),
      }),
    (r) => navigate(`/app/documents/${r.id}`),
    "Document created with draft revision 1",
  );
  const e = form.formState.errors;
  return (
    <>
      <PageHeader title="New controlled document" breadcrumbs={[{ label: "Documents", to: "/app/documents" }, { label: "New" }]} subtitle="The document starts with a draft first revision that must be reviewed, approved and published before it becomes effective." />
      <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel="Create document" formErrors={formErrors} cancelTo="/app/documents">
        <FormSection title="Metadata">
          <TextInput label="Title" required wrapperClassName="md:col-span-2" {...form.register("title")} error={e.title?.message} />
          <Select label="Document type" options={enumOptions(DOC_TYPES, label)} {...form.register("doc_type")} />
          <Select label="Classification" options={enumOptions(["demo_internal", "public"], label)} {...form.register("classification")} />
          <Select label="Owning department" required options={optionsFrom(depts.data, (d) => d.name)} placeholder="Select a department" {...form.register("department_id")} error={e.department_id?.message} />
          <Select label="Owning program" options={optionsFrom(programs.data?.items.filter((p) => p.status !== "archived"), (p) => `${p.code} ${p.name}`)} placeholder="None" {...form.register("program_id")} />
          <Select label="Document owner" required options={optionsFrom(users.data, (u) => `${u.display_name} — ${label(u.role)}`)} placeholder="Select owner" {...form.register("owner_id")} error={e.owner_id?.message} />
          <TextInput label="Review interval (months)" inputMode="numeric" {...form.register("review_interval_months")} error={e.review_interval_months?.message} />
          <Checkbox label="Requires HSE manager final sign-off" hint="Adds a manager final approver after the required reviewers." checked={form.watch("requires_manager_signoff")} onChange={(v) => form.setValue("requires_manager_signoff", v)} />
          <TextInput label="Change summary" {...form.register("change_summary")} />
        </FormSection>
        <MarkdownEditor label="Document text (Markdown)" value={form.watch("body_markdown")} onChange={(v) => form.setValue("body_markdown", v, { shouldValidate: form.formState.isSubmitted })} error={e.body_markdown?.message} />
      </FormShell>
    </>
  );
}
