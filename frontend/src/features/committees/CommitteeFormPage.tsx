import { useEffect } from "react";
import { useNavigate, useParams } from "react-router";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { api } from "../../lib/api";
import { label } from "../../lib/format";
import { enumOptions, optionsFrom, useApi, useDepartments, useProgramOptions, useUsers } from "../../lib/hooks";
import type { CommitteeOut } from "../../lib/types";
import { MultiCheck } from "../../components/domain";
import { FormSection, FormShell, useServerSubmit } from "../../components/FormShell";
import { ErrorState, LoadingBlock, PageHeader, Select, TextArea, TextInput } from "../../components/ui";

const FREQ = ["monthly", "bimonthly", "quarterly", "as_needed"] as const;
const schema = z
  .object({
    name: z.string().trim().min(3, "Name must be at least 3 characters").max(300),
    purpose: z.string().max(20000),
    department_id: z.string().min(1, "Choose a department"),
    chair_id: z.string().min(1, "Choose a chair"),
    coordinator_id: z.string().min(1, "Choose a coordinator"),
    meeting_frequency: z.enum(FREQ),
    status: z.enum(["active", "inactive"]),
    member_ids: z.array(z.string()),
    program_ids: z.array(z.string()),
  })
  .refine((v) => v.chair_id !== v.coordinator_id, { path: ["coordinator_id"], message: "Chair and coordinator should be different people" });
type Values = z.infer<typeof schema>;

export default function CommitteeFormPage() {
  const { id } = useParams();
  const editing = !!id;
  const navigate = useNavigate();
  const existing = useApi<CommitteeOut>(editing ? `/committees/${id}` : null);
  const users = useUsers();
  const depts = useDepartments();
  const programs = useProgramOptions();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", purpose: "", department_id: "", chair_id: "", coordinator_id: "", meeting_frequency: "monthly", status: "active", member_ids: [], program_ids: [] },
  });
  const c = existing.data;
  useEffect(() => {
    if (c)
      form.reset({
        name: c.name,
        purpose: c.purpose,
        department_id: c.department.id,
        chair_id: c.chair.id,
        coordinator_id: c.coordinator.id,
        meeting_frequency: c.meeting_frequency,
        status: c.status,
        member_ids: c.members.map((m) => m.user.id),
        program_ids: c.programs?.map((p) => p.id) ?? [],
      });
  }, [c, form]);
  const { onSubmit, formErrors, submitting } = useServerSubmit(
    form,
    Object.keys(schema.shape),
    (v) =>
      editing
        ? api.patch<CommitteeOut>(`/committees/${id}`, { expected_version: c?.version, name: v.name, purpose: v.purpose, chair_id: v.chair_id, coordinator_id: v.coordinator_id, meeting_frequency: v.meeting_frequency, status: v.status, member_ids: v.member_ids, program_ids: v.program_ids })
        : api.post<CommitteeOut>("/committees", { name: v.name, purpose: v.purpose, department_id: v.department_id, chair_id: v.chair_id, coordinator_id: v.coordinator_id, meeting_frequency: v.meeting_frequency, member_ids: v.member_ids, program_ids: v.program_ids }),
    (r) => navigate(`/app/committees/${r.id}`),
    editing ? "Committee updated" : "Committee created",
  );
  if (editing && existing.isLoading) return <LoadingBlock />;
  if (editing && existing.isError) return <ErrorState error={existing.error} />;
  const e = form.formState.errors;
  const userOpts = optionsFrom(users.data, (u) => `${u.display_name} — ${label(u.role)}`);
  return (
    <>
      <PageHeader title={editing ? `Edit ${c?.name ?? "committee"}` : "New committee"} breadcrumbs={[{ label: "Committees", to: "/app/committees" }, { label: editing ? "Edit" : "New" }]} subtitle="Synthetic members only. Committee records do not imply any legal committee obligation." />
      <FormShell onSubmit={onSubmit} submitting={submitting} submitLabel={editing ? "Save changes" : "Create committee"} formErrors={formErrors} cancelTo={editing ? `/app/committees/${id}` : "/app/committees"}>
        <FormSection title="Committee">
          <TextInput label="Name" required wrapperClassName="md:col-span-2" {...form.register("name")} error={e.name?.message} />
          <TextArea label="Purpose" wrapperClassName="md:col-span-2" {...form.register("purpose")} />
          <Select label="Department" required disabled={editing} options={optionsFrom(depts.data, (d) => d.name)} placeholder="Select department" {...form.register("department_id")} error={e.department_id?.message} />
          <Select label="Meeting frequency" options={enumOptions(FREQ, label)} {...form.register("meeting_frequency")} />
          <Select label="Chair" required options={userOpts} placeholder="Select chair" {...form.register("chair_id")} error={e.chair_id?.message} />
          <Select label="Coordinator" required options={userOpts} placeholder="Select coordinator" {...form.register("coordinator_id")} error={e.coordinator_id?.message} />
          {editing ? <Select label="Status" options={enumOptions(["active", "inactive"], label)} {...form.register("status")} /> : null}
        </FormSection>
        <div className="grid gap-4 md:grid-cols-2">
          <MultiCheck legend="Members" options={userOpts} value={form.watch("member_ids")} onChange={(v) => form.setValue("member_ids", v)} />
          <MultiCheck legend="Related programs" options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} value={form.watch("program_ids")} onChange={(v) => form.setValue("program_ids", v)} />
        </div>
      </FormShell>
    </>
  );
}
