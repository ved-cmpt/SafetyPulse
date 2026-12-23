import { useEffect } from "react";
import { useNavigate, useParams } from "react-router";
import { useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus, Trash2 } from "lucide-react";
import { api } from "../../lib/api";
import { label } from "../../lib/format";
import { enumOptions, optionsFrom, useApi, useDepartments, useUsers } from "../../lib/hooks";
import type { ProgramOut } from "../../lib/types";
import { FormSection, FormShell, useServerSubmit } from "../../components/FormShell";
import { Button, ErrorState, LoadingBlock, PageHeader, Select, TextArea, TextInput } from "../../components/ui";
import { PROGRAM_CATEGORIES } from "./ProgramsPage";

export const programSchema = z.object({
  name: z.string().trim().min(3, "Name must be at least 3 characters").max(300),
  description: z.string().max(20000),
  category: z.enum(PROGRAM_CATEGORIES, "Choose a category"),
  department_id: z.string().min(1, "Choose a department"),
  owner_id: z.string(),
  sponsor_id: z.string(),
  start_date: z.string(),
  review_frequency_months: z.string().regex(/^\d+$/, "Enter a whole number of months").refine((v) => Number(v) >= 1 && Number(v) <= 36, "Between 1 and 36 months"),
  next_review_date: z.string(),
  success_measures: z.string().max(20000),
  objectives: z.array(z.object({ title: z.string().trim().min(3, "Objective title is required"), measure: z.string(), target: z.string() })).max(20),
});
export type ProgramValues = z.infer<typeof programSchema>;
const FIELDS = Object.keys(programSchema.shape);

export default function ProgramFormPage() {
  const { id } = useParams();
  const editing = !!id;
  const navigate = useNavigate();
  const existing = useApi<ProgramOut>(editing ? `/programs/${id}` : null);
  const depts = useDepartments();
  const users = useUsers();
  const form = useForm<ProgramValues>({
    resolver: zodResolver(programSchema),
    defaultValues: {
      name: "",
      description: "",
      category: "occupational_safety",
      department_id: "",
      owner_id: "",
      sponsor_id: "",
      start_date: "",
      review_frequency_months: "12",
      next_review_date: "",
      success_measures: "",
      objectives: [{ title: "", measure: "", target: "" }],
    },
  });
  const objectives = useFieldArray({ control: form.control, name: "objectives" });
  const p = existing.data;
  useEffect(() => {
    if (p) {
      form.reset({
        name: p.name,
        description: p.description,
        category: p.category,
        department_id: p.department.id,
        owner_id: p.owner?.id ?? "",
        sponsor_id: p.sponsor?.id ?? "",
        start_date: p.start_date ?? "",
        review_frequency_months: String(p.review_frequency_months),
        next_review_date: p.next_review_date ?? "",
        success_measures: p.success_measures,
        objectives: p.objectives.map((o) => ({ title: o.title, measure: o.measure, target: o.target })),
      });
    }
  }, [p, form]);

  const { onSubmit, formErrors, submitting } = useServerSubmit(
    form,
    FIELDS,
    (v) => {
      const body = {
        name: v.name,
        description: v.description,
        category: v.category,
        owner_id: v.owner_id || null,
        sponsor_id: v.sponsor_id || null,
        start_date: v.start_date || null,
        review_frequency_months: Number(v.review_frequency_months),
        next_review_date: v.next_review_date || null,
        success_measures: v.success_measures,
        objectives: v.objectives.filter((o) => o.title.trim()),
      };
      return editing
        ? api.patch<ProgramOut>(`/programs/${id}`, { ...body, expected_version: p?.version })
        : api.post<ProgramOut>("/programs", { ...body, department_id: v.department_id });
    },
    (r) => navigate(`/app/programs/${r.id}`),
    editing ? "Program updated" : "Program created as a draft",
  );

  if (editing && existing.isLoading) return <LoadingBlock />;
  if (editing && existing.isError) return <ErrorState error={existing.error} />;
  const e = form.formState.errors;

  return (
    <>
      <PageHeader
        title={editing ? `Edit ${p?.code ?? "program"}` : "New HSE program"}
        breadcrumbs={[{ label: "Programs", to: "/app/programs" }, ...(editing && p ? [{ label: p.code, to: `/app/programs/${p.id}` }] : []), { label: editing ? "Edit" : "New" }]}
        subtitle={editing ? undefined : "New programs start as drafts. Activation requires an owner, at least one objective, a next review date and independent HSE manager approval."}
      />
      <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel={editing ? "Save changes" : "Create program"} formErrors={formErrors} cancelTo={editing ? `/app/programs/${id}` : "/app/programs"}>
        <FormSection title="Program details">
          <TextInput label="Program name" required {...form.register("name")} error={e.name?.message} wrapperClassName="md:col-span-2" />
          <TextArea label="Description" rows={3} {...form.register("description")} error={e.description?.message} wrapperClassName="md:col-span-2" />
          <Select label="Category" required options={enumOptions(PROGRAM_CATEGORIES, label)} {...form.register("category")} error={e.category?.message} />
          <Select label="Department" required disabled={editing} options={optionsFrom(depts.data, (d) => d.name)} placeholder="Select a department" {...form.register("department_id")} error={e.department_id?.message} hint={editing ? "Department cannot be changed after creation." : undefined} />
          <Select label="Program owner" options={optionsFrom(users.data, (u) => `${u.display_name} — ${label(u.role)}`)} placeholder="Not assigned" {...form.register("owner_id")} error={e.owner_id?.message} />
          <Select label="Sponsor" options={optionsFrom(users.data, (u) => `${u.display_name} — ${label(u.role)}`)} placeholder="Not assigned" {...form.register("sponsor_id")} error={e.sponsor_id?.message} />
          <TextInput label="Start / effective date" type="date" {...form.register("start_date")} error={e.start_date?.message} />
          <TextInput label="Review frequency (months)" inputMode="numeric" required {...form.register("review_frequency_months")} error={e.review_frequency_months?.message} />
          <TextInput label="Next review date" type="date" {...form.register("next_review_date")} error={e.next_review_date?.message} />
          <TextArea label="Success measures" rows={3} {...form.register("success_measures")} error={e.success_measures?.message} wrapperClassName="md:col-span-2" />
        </FormSection>
        <fieldset className="rounded-lg border border-slate-200 bg-white p-4">
          <legend className="px-1 text-sm font-semibold">Objectives</legend>
          <div className="space-y-3">
            {objectives.fields.map((field, i) => (
              <div key={field.id} className="grid grid-cols-1 gap-3 rounded-md border border-slate-100 p-3 md:grid-cols-[2fr_1.5fr_1fr_auto]">
                <TextInput label={`Objective ${i + 1}`} {...form.register(`objectives.${i}.title`)} error={e.objectives?.[i]?.title?.message} />
                <TextInput label="Measure" {...form.register(`objectives.${i}.measure`)} />
                <TextInput label="Target" {...form.register(`objectives.${i}.target`)} />
                <div className="flex items-end">
                  <Button variant="ghost" onClick={() => objectives.remove(i)} aria-label={`Remove objective ${i + 1}`} icon={<Trash2 className="h-4 w-4" aria-hidden />} />
                </div>
              </div>
            ))}
            <Button size="sm" onClick={() => objectives.append({ title: "", measure: "", target: "" })} icon={<Plus className="h-4 w-4" aria-hidden />}>
              Add objective
            </Button>
          </div>
        </fieldset>
      </FormShell>
    </>
  );
}
