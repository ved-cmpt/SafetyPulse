import { useEffect } from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "../../lib/api";
import { label } from "../../lib/format";
import { optionsFrom, useApi, useDepartments, usePage, useProgramOptions, useUsers } from "../../lib/hooks";
import type { ChangeDetail, DocumentOut } from "../../lib/types";
import { MultiCheck } from "../../components/domain";
import { FormSection, FormShell, useServerSubmit } from "../../components/FormShell";
import { ErrorState, LoadingBlock, Notice, PageHeader, Select, TextArea, TextInput } from "../../components/ui";
import { CHANGE_SECTIONS } from "./ChangeVersionView";

const text = z.string().max(20000);
const schema = z.object({
  title: z.string().trim().min(3, "Title must be at least 3 characters").max(300),
  owner_id: z.string().min(1, "Choose an owner"),
  department_id: z.string().min(1, "Choose a department"),
  target_date: z.string(),
  external_reference: z.string().max(300),
  revision_note: z.string().max(2000),
  reason: text,
  current_state: text,
  proposed_state: text,
  impact_people: text,
  impact_processes: text,
  impact_documentation: text,
  impact_training: text,
  impact_safety_environment: text,
  risk_summary: text,
  implementation_plan: text,
  communication_training_needs: text,
  rollback_plan: text,
  effectiveness_review_plan: text,
  success_criteria: text,
  affected_document_ids: z.array(z.string()),
  documents_requiring_revision: z.array(z.string()),
  affected_program_ids: z.array(z.string()),
  affected_department_ids: z.array(z.string()),
});
type Values = z.infer<typeof schema>;
const CONTENT_KEYS = CHANGE_SECTIONS.map((s) => s.key);

export default function ChangeFormPage() {
  const { id } = useParams();
  const location = useLocation();
  const mode: "new" | "edit" | "revise" = !id ? "new" : location.pathname.endsWith("/revise") ? "revise" : "edit";
  const navigate = useNavigate();
  const existing = useApi<ChangeDetail>(id ? `/changes/${id}` : null);
  const users = useUsers();
  const depts = useDepartments();
  const programs = useProgramOptions();
  const docs = usePage<DocumentOut>("/documents", { page_size: 100 });
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      title: "",
      owner_id: "",
      department_id: "",
      target_date: "",
      external_reference: "",
      revision_note: "",
      ...Object.fromEntries(CONTENT_KEYS.map((k) => [k, ""])),
      affected_document_ids: [],
      documents_requiring_revision: [],
      affected_program_ids: [],
      affected_department_ids: [],
    } as unknown as Values,
  });
  const c = existing.data;
  useEffect(() => {
    if (!c) return;
    const v = c.versions?.[0];
    form.reset({
      title: c.title,
      owner_id: c.owner.id,
      department_id: c.department.id,
      target_date: c.target_date ?? "",
      external_reference: c.external_reference ?? "",
      revision_note: "",
      ...Object.fromEntries(CONTENT_KEYS.map((k) => [k, v ? String(v[k] ?? "") : ""])),
      affected_document_ids: v?.affected_documents?.map((d) => d.document_id) ?? [],
      documents_requiring_revision: v?.affected_documents?.filter((d) => d.requires_revision).map((d) => d.document_id) ?? [],
      affected_program_ids: v?.affected_programs?.map((p) => p.id) ?? [],
      affected_department_ids: v?.affected_departments?.map((d) => d.id) ?? [],
    } as Values);
  }, [c, form]);

  const { onSubmit, formErrors, submitting } = useServerSubmit(
    form,
    Object.keys(schema.shape),
    async (v) => {
      const content = {
        ...Object.fromEntries(CONTENT_KEYS.map((k) => [k, v[k as keyof Values]])),
        affected_document_ids: v.affected_document_ids,
        documents_requiring_revision: v.documents_requiring_revision.filter((d) => v.affected_document_ids.includes(d)),
        affected_program_ids: v.affected_program_ids,
        affected_department_ids: v.affected_department_ids,
      };
      if (mode === "new")
        return api.post<ChangeDetail>("/changes", { ...content, title: v.title, owner_id: v.owner_id, department_id: v.department_id, target_date: v.target_date || null, external_reference: v.external_reference || null });
      if (mode === "edit")
        return api.patch<ChangeDetail>(`/changes/${id}`, { ...content, expected_version: c?.version, title: v.title, owner_id: v.owner_id, target_date: v.target_date || null });
      if (v.revision_note.trim().length < 3) {
        form.setError("revision_note", { message: "Explain what changed in this version" });
        throw new Error("A revision note is required for a new proposal version.");
      }
      return api.post<ChangeDetail>(`/changes/${id}/versions`, { ...content, expected_version: c?.version, revision_note: v.revision_note });
    },
    (r) => navigate(`/app/changes/${r.id}`),
    mode === "new" ? "Change request created as a draft" : mode === "edit" ? "Draft change request saved" : "New proposal version created — earlier approvals do not carry over",
  );
  if (id && existing.isLoading) return <LoadingBlock />;
  if (id && existing.isError) return <ErrorState error={existing.error} />;
  const e = form.formState.errors;
  const affectedDocs = form.watch("affected_document_ids");
  const docOpts = optionsFrom(docs.data?.items.filter((d) => d.status !== "archived"), (d) => `${d.code} ${d.title}`);
  return (
    <>
      <PageHeader
        title={mode === "new" ? "New change request" : mode === "edit" ? `Edit draft ${c?.code ?? ""}` : `New proposal version for ${c?.code ?? ""}`}
        breadcrumbs={[{ label: "Changes", to: "/app/changes" }, ...(c ? [{ label: c.code, to: `/app/changes/${c.id}` }] : []), { label: mode === "new" ? "New" : mode === "edit" ? "Edit" : "New version" }]}
        subtitle="Reason, current and proposed state are required to submit. Impact assessment and success criteria are required before stakeholder review."
      />
      {mode === "revise" ? (
        <div className="mb-4">
          <Notice tone="warning">Creating a new version freezes the previous one. Reviewers approve an exact version, so any earlier approvals will not apply to the new content.</Notice>
        </div>
      ) : null}
      <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel={mode === "revise" ? "Create new version" : mode === "edit" ? "Save draft" : "Create draft"} formErrors={formErrors} cancelTo={id ? `/app/changes/${id}` : "/app/changes"}>
        <FormSection title="Request">
          <TextInput label="Title" required disabled={mode === "revise"} wrapperClassName="md:col-span-2" {...form.register("title")} error={e.title?.message} />
          <Select label="Change owner" required disabled={mode === "revise"} options={optionsFrom(users.data, (u) => `${u.display_name} — ${label(u.role)}`)} placeholder="Select owner" {...form.register("owner_id")} error={e.owner_id?.message} />
          <Select label="Department" required disabled={mode !== "new"} options={optionsFrom(depts.data, (d) => d.name)} placeholder="Select department" {...form.register("department_id")} error={e.department_id?.message} />
          <TextInput label="Target date" type="date" disabled={mode === "revise"} {...form.register("target_date")} />
          {mode === "new" ? <TextInput label="External reference (fictional, optional)" {...form.register("external_reference")} /> : null}
          {mode === "revise" ? <TextArea label="Revision note" required wrapperClassName="md:col-span-2" {...form.register("revision_note")} error={e.revision_note?.message} /> : null}
        </FormSection>
        {(["proposal", "impact", "plan"] as const).map((g) => (
          <FormSection key={g} title={g === "proposal" ? "Proposal" : g === "impact" ? "Impact assessment" : "Implementation & effectiveness"}>
            {CHANGE_SECTIONS.filter((s) => s.group === g).map((s) => (
              <TextArea key={s.key} label={s.label} rows={3} required={["reason", "current_state", "proposed_state"].includes(s.key)} {...form.register(s.key as keyof Values)} error={(e as Record<string, { message?: string }>)[s.key]?.message} />
            ))}
          </FormSection>
        ))}
        <fieldset className="grid gap-4 rounded-lg border border-slate-200 bg-white p-4 md:grid-cols-2">
          <legend className="px-1 text-sm font-semibold">Affected records</legend>
          <MultiCheck legend="Affected documents" options={docOpts} value={affectedDocs} onChange={(v) => form.setValue("affected_document_ids", v)} />
          <MultiCheck
            legend="Documents requiring a revision"
            hint="A draft revision is created for each when implementation starts; closure needs it published (or an approved exception)."
            options={docOpts.filter((o) => affectedDocs.includes(o.value))}
            value={form.watch("documents_requiring_revision")}
            onChange={(v) => form.setValue("documents_requiring_revision", v)}
          />
          <MultiCheck legend="Affected programs" options={optionsFrom(programs.data?.items.filter((p) => p.status !== "archived"), (p) => `${p.code} ${p.name}`)} value={form.watch("affected_program_ids")} onChange={(v) => form.setValue("affected_program_ids", v)} />
          <MultiCheck legend="Affected departments" options={optionsFrom(depts.data, (d) => d.name)} value={form.watch("affected_department_ids")} onChange={(v) => form.setValue("affected_department_ids", v)} />
        </fieldset>
      </FormShell>
    </>
  );
}
