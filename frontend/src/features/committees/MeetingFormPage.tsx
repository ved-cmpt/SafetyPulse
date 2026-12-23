import { useNavigate, useSearchParams } from "react-router";
import { useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Plus, Trash2 } from "lucide-react";
import { api } from "../../lib/api";
import { addDays, fromLocalInput } from "../../lib/format";
import { optionsFrom, usePage } from "../../lib/hooks";
import type { CommitteeOut, MeetingDetail } from "../../lib/types";
import { useMe } from "../../app/session";
import { UserSelect } from "../../components/domain";
import { FormSection, FormShell, useServerSubmit } from "../../components/FormShell";
import { Button, PageHeader, Select, TextInput } from "../../components/ui";

const schema = z
  .object({
    committee_id: z.string().min(1, "Choose a committee"),
    title: z.string().trim().min(3, "Title must be at least 3 characters").max(300),
    scheduled_start: z.string().min(1, "Choose a start time"),
    scheduled_end: z.string().min(1, "Choose an end time"),
    location: z.string().max(300),
    agenda: z.array(z.object({ title: z.string().trim().min(3, "Agenda item title is required"), owner_id: z.string(), description: z.string() })),
  })
  .refine((v) => !v.scheduled_start || !v.scheduled_end || v.scheduled_end > v.scheduled_start, { path: ["scheduled_end"], message: "End must be after the start" });
type Values = z.infer<typeof schema>;

export default function MeetingFormPage() {
  const [sp] = useSearchParams();
  const navigate = useNavigate();
  const me = useMe();
  const committees = usePage<CommitteeOut>("/committees", { page_size: 100 });
  const day = addDays(me.workspace.today, 7);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { committee_id: sp.get("committee_id") ?? "", title: "", scheduled_start: `${day}T13:00`, scheduled_end: `${day}T14:00`, location: "Fictional HQ — Room 2 / video call", agenda: [{ title: "Review of open actions", owner_id: "", description: "" }] },
  });
  const agenda = useFieldArray({ control: form.control, name: "agenda" });
  const { onSubmit, formErrors, submitting } = useServerSubmit(
    form,
    Object.keys(schema.shape),
    (v) =>
      api.post<MeetingDetail>("/meetings", {
        committee_id: v.committee_id,
        title: v.title,
        scheduled_start: fromLocalInput(v.scheduled_start),
        scheduled_end: fromLocalInput(v.scheduled_end),
        location: v.location,
        agenda: v.agenda.map((a) => ({ title: a.title, owner_id: a.owner_id || null, description: a.description })),
      }),
    (r) => navigate(`/app/meetings/${r.id}`),
    "Meeting scheduled and attendees invited",
  );
  const e = form.formState.errors;
  return (
    <>
      <PageHeader title="Schedule a committee meeting" breadcrumbs={[{ label: "Committees", to: "/app/committees" }, { label: "New meeting" }]} subtitle={`Times are in the workspace timezone (${me.workspace.timezone}). Committee members are invited automatically.`} />
      <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel="Schedule meeting" formErrors={formErrors} cancelTo="/app/committees">
        <FormSection title="Meeting">
          <Select label="Committee" required options={optionsFrom(committees.data?.items.filter((c) => c.status === "active"), (c) => c.name)} placeholder="Select committee" {...form.register("committee_id")} error={e.committee_id?.message} />
          <TextInput label="Title" required {...form.register("title")} error={e.title?.message} />
          <TextInput label="Start" type="datetime-local" required {...form.register("scheduled_start")} error={e.scheduled_start?.message} />
          <TextInput label="End" type="datetime-local" required {...form.register("scheduled_end")} error={e.scheduled_end?.message} />
          <TextInput label="Location" wrapperClassName="md:col-span-2" {...form.register("location")} />
        </FormSection>
        <fieldset className="rounded-lg border border-slate-200 bg-white p-4">
          <legend className="px-1 text-sm font-semibold">Agenda</legend>
          <div className="space-y-3">
            {agenda.fields.map((f, i) => (
              <div key={f.id} className="grid gap-3 rounded-md border border-slate-100 p-3 md:grid-cols-[2fr_1.5fr_2fr_auto]">
                <TextInput label={`Item ${i + 1}`} {...form.register(`agenda.${i}.title`)} error={e.agenda?.[i]?.title?.message} />
                <UserSelect label="Owner" value={form.watch(`agenda.${i}.owner_id`)} onChange={(v) => form.setValue(`agenda.${i}.owner_id`, v)} placeholder="None" />
                <TextInput label="Description" {...form.register(`agenda.${i}.description`)} />
                <div className="flex items-end">
                  <Button variant="ghost" aria-label={`Remove agenda item ${i + 1}`} onClick={() => agenda.remove(i)} icon={<Trash2 className="h-4 w-4" aria-hidden />} />
                </div>
              </div>
            ))}
            <Button size="sm" icon={<Plus className="h-4 w-4" aria-hidden />} onClick={() => agenda.append({ title: "", owner_id: "", description: "" })}>
              Add agenda item
            </Button>
          </div>
        </fieldset>
      </FormShell>
    </>
  );
}
