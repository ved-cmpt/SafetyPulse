import { useState } from "react";
import { Play, Plus } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { fmtDateTime, label } from "../../lib/format";
import { enumOptions, optionsFrom, useAction, useApi, useDepartments } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { PersonaOut, SchedulerRun } from "../../lib/types";
import { useSession } from "../../app/session";
import { MultiCheck } from "../../components/domain";
import { Badge, Button, Card, DataTable, Dialog, ErrorState, LoadingBlock, Notice, PageHeader, Select, StatusBadge, TextArea, TextInput } from "../../components/ui";

const ROLES = ["hse_manager", "hse_coordinator", "program_owner", "stakeholder_reviewer", "viewer", "demo_admin"];
type AdminUser = PersonaOut & { is_active?: boolean };

export default function AdminPage() {
  const { viewer } = useSession();
  if (!can(viewer, "admin.manage")) return <Notice tone="warning">Demo administration is available to the demo administrator persona only.</Notice>;
  return (
    <>
      <PageHeader title="Demo administration" subtitle="Manage synthetic users and departments in this private demo workspace, and run the reminder jobs on demand. Changes affect only this workspace." />
      <div className="space-y-6">
        <JobsCard />
        <UsersCard />
        <DepartmentsCard />
      </div>
    </>
  );
}

function JobsCard() {
  const runs = useApi<SchedulerRun[]>("/admin/scheduler-runs", { limit: 15 });
  const run = useAction(() => api.post<{ occurrences_created: number; notifications_created: number }>("/demo/run-jobs"), {
    success: (r) => `Jobs finished: ${r.occurrences_created} occurrences and ${r.notifications_created} notifications created`,
  });
  return (
    <Card
      title="Scheduled jobs"
      actions={
        <Button variant="primary" size="sm" icon={<Play className="h-4 w-4" aria-hidden />} loading={run.isPending} onClick={() => run.mutate(undefined)}>
          Run jobs now
        </Button>
      }
    >
      <p className="mb-3 text-sm text-slate-700">The server runs recurrence generation, reminders and expired-workspace cleanup on a schedule. Each run is idempotent; running now only touches this workspace.</p>
      {runs.isLoading ? (
        <LoadingBlock rows={2} />
      ) : runs.isError ? (
        <ErrorState error={runs.error} />
      ) : !runs.data?.length ? (
        <p className="text-sm text-slate-600">No scheduler runs recorded yet.</p>
      ) : (
        <DataTable
          caption="Recent scheduler runs"
          rows={runs.data}
          rowKey={(r) => `${r.job}-${r.started_at}`}
          columns={[
            { header: "Job", cell: (r) => label(r.job) },
            { header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
            { header: "Started", cell: (r) => fmtDateTime(r.started_at) },
            { header: "Finished", cell: (r) => fmtDateTime(r.finished_at), hideSm: true },
            { header: "Details", cell: (r) => (r.error ? <span className="text-red-800">{r.error}</span> : r.details ? Object.entries(r.details).map(([k, v]) => `${label(k)}: ${String(v)}`).join(" · ") : "—"), hideSm: true },
          ]}
        />
      )}
    </Card>
  );
}

function UsersCard() {
  const { viewer } = useSession();
  const users = useApi<AdminUser[]>("/admin/users");
  const depts = useDepartments();
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [creating, setCreating] = useState(false);
  return (
    <Card
      title="Synthetic users"
      actions={
        <Button size="sm" icon={<Plus className="h-4 w-4" aria-hidden />} onClick={() => setCreating(true)}>
          Add user
        </Button>
      }
    >
      {users.isLoading ? (
        <LoadingBlock />
      ) : users.isError ? (
        <ErrorState error={users.error} />
      ) : (
        <DataTable
          caption="Users in this workspace"
          rows={users.data ?? []}
          rowKey={(u) => u.id}
          columns={[
            {
              header: "Name",
              cell: (u) => (
                <span>
                  {u.display_name} {u.is_active === false ? <Badge tone="neutral">Inactive</Badge> : null}
                  <span className="block text-xs text-slate-600">{u.job_title}</span>
                </span>
              ),
            },
            { header: "Role", cell: (u) => label(u.role) },
            { header: "Departments", cell: (u) => (depts.data ?? []).filter((d) => u.department_ids?.includes(d.id)).map((d) => d.code).join(", ") || u.department.name, hideSm: true },
            {
              header: "",
              cell: (u) => (
                <Button size="sm" variant="ghost" onClick={() => setEditing(u)} disabled={u.id === viewer?.id}>
                  Edit
                </Button>
              ),
            },
          ]}
        />
      )}
      {editing ? <UserDialog user={editing} onClose={() => setEditing(null)} /> : null}
      {creating ? <UserDialog onClose={() => setCreating(false)} /> : null}
    </Card>
  );
}

function UserDialog({ user, onClose }: { user?: AdminUser; onClose: () => void }) {
  const depts = useDepartments();
  const [name, setName] = useState(user?.display_name ?? "");
  const [job, setJob] = useState(user?.job_title ?? "");
  const [role, setRole] = useState<string>(user?.role ?? "stakeholder_reviewer");
  const [home, setHome] = useState(user?.department.id ?? "");
  const [extra, setExtra] = useState<string[]>(user?.department_ids ?? []);
  const [active, setActive] = useState(user?.is_active !== false);
  const m = useAction(
    () =>
      user
        ? api.patch(`/admin/users/${user.id}`, { job_title: job, role, is_active: active, department_ids: extra })
        : api.post("/admin/users", { display_name: name, job_title: job, role, department_id: home, department_ids: extra }),
    { success: user ? "User updated" : "Synthetic user created", onSuccess: onClose },
  );
  const fe = m.error instanceof ApiError ? m.error.fieldErrors : {};
  return (
    <Dialog
      open
      onClose={onClose}
      title={user ? `Edit ${user.display_name}` : "Add a synthetic user"}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={m.isPending} onClick={() => m.mutate(undefined)}>
            Save
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {!user ? <TextInput label="Display name (fictional)" required value={name} onChange={(e) => setName(e.target.value)} error={fe.display_name} /> : null}
        <TextInput label="Job title" required value={job} onChange={(e) => setJob(e.target.value)} error={fe.job_title} />
        <Select label="Role" value={role} onChange={(e) => setRole(e.target.value)} options={enumOptions(ROLES, label)} error={fe.role} />
        {!user ? <Select label="Home department" required value={home} onChange={(e) => setHome(e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="Select" error={fe.department_id} /> : null}
        <MultiCheck legend="Department access" options={optionsFrom(depts.data, (d) => d.name)} value={extra} onChange={setExtra} />
        {user ? (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Active (inactive users cannot be selected as personas or assignees)
          </label>
        ) : null}
      </div>
    </Dialog>
  );
}

function DepartmentsCard() {
  const depts = useDepartments();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const m = useAction(() => api.post("/admin/departments", { code, name, description: desc }), {
    success: "Department created",
    onSuccess: () => {
      setCode("");
      setName("");
      setDesc("");
    },
  });
  const fe = m.error instanceof ApiError ? m.error.fieldErrors : {};
  return (
    <Card title="Departments">
      <ul className="mb-4 flex flex-wrap gap-2">
        {(depts.data ?? []).map((d) => (
          <li key={d.id}>
            <Badge tone="neutral">
              {d.code} · {d.name}
            </Badge>
          </li>
        ))}
      </ul>
      <form
        className="grid gap-3 md:grid-cols-[8rem_1fr_2fr_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate(undefined);
        }}
      >
        <TextInput label="Code" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} error={fe.code} hint="2–10 letters/digits" />
        <TextInput label="Name" value={name} onChange={(e) => setName(e.target.value)} error={fe.name} />
        <TextArea label="Description" rows={1} value={desc} onChange={(e) => setDesc(e.target.value)} />
        <div className="flex items-end">
          <Button type="submit" variant="primary" loading={m.isPending} disabled={code.length < 2 || name.length < 2}>
            Add department
          </Button>
        </div>
      </form>
    </Card>
  );
}
