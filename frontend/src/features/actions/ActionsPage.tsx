import { Plus } from "lucide-react";
import { Link } from "react-router";
import { fmtDate, label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, usePage, useProgramOptions, useUrlFilters, useUsers } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { ActionOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { FilterBar } from "../../components/domain";
import { ButtonLink, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination, RecordLink, Select, StatusBadge, TextInput } from "../../components/ui";

export const ACTION_SOURCES = ["program_review", "obligation_occurrence", "meeting_decision", "review_request", "change_request", "improvement"] as const;
const STATUS_FILTERS = ["open_all", "overdue", "mine", "open", "in_progress", "submitted", "verified", "canceled"];
const KEYS = ["q", "status", "due", "source_type", "department_id", "program_id", "owner_id", "priority", "created_from", "created_to", "change_id", "improvement_id", "meeting_decision_id"] as const;

export function ActionTable({ rows, caption }: { rows: ActionOut[]; caption: string }) {
  return (
    <DataTable
      caption={caption}
      rows={rows}
      rowKey={(a) => a.id}
      rowClassName={(a) => (a.is_overdue ? "bg-red-50/40" : undefined)}
      columns={[
        { header: "Action", cell: (a) => <RecordLink to={`/app/actions/${a.id}`} code={a.code} title={a.title} /> },
        {
          header: "Origin",
          cell: (a) =>
            a.source ? (
              <Link to={a.source.link} className="text-xs text-teal-800 hover:underline">
                {label(a.source_type)} · {a.source.code}
              </Link>
            ) : (
              label(a.source_type)
            ),
          hideSm: true,
        },
        { header: "Assignee", cell: (a) => a.assignee.display_name, hideSm: true },
        { header: "Priority", cell: (a) => <StatusBadge status={a.priority} />, hideSm: true },
        { header: "Due", cell: (a) => fmtDate(a.due_date) },
        { header: "Status", cell: (a) => <StatusBadge status={a.status} overdue={a.is_overdue} /> },
      ]}
    />
  );
}

export default function ActionsPage() {
  const { viewer } = useSession();
  const f = useUrlFilters(KEYS);
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  const q = usePage<ActionOut>("/actions", { ...f.values, page: f.page, page_size: 25 });
  return (
    <>
      <PageHeader
        title="Action register"
        subtitle="Every corrective and follow-up action, whatever its origin. Overdue is derived from the due date for open, in-progress and submitted actions."
        actions={can(viewer, "actions.create") ? <ButtonLink to="/app/actions/new" variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />}>New action</ButtonLink> : null}
      />
      <FilterBar onClear={f.clear} active={KEYS.some((k) => f.values[k])}>
        <TextInput label="Keyword" type="search" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} placeholder="Code, title or reference" />
        <Select label="Status" value={f.values.status} onChange={(e) => f.set("status", e.target.value)} options={enumOptions(STATUS_FILTERS, (s) => (s === "open_all" ? "All open (not verified/canceled)" : s === "mine" ? "Assigned to me or verifying" : label(s)))} placeholder="Any status" />
        <Select label="Due" value={f.values.due} onChange={(e) => f.set("due", e.target.value)} options={[{ value: "upcoming", label: "Due in next 14 days" }, { value: "overdue", label: "Overdue" }]} placeholder="Any due date" />
        <Select label="Origin" value={f.values.source_type} onChange={(e) => f.set("source_type", e.target.value)} options={enumOptions(ACTION_SOURCES, label)} placeholder="Any origin" />
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
        <Select label="Program" value={f.values.program_id} onChange={(e) => f.set("program_id", e.target.value)} options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} placeholder="Any program" />
        <Select label="Assignee" value={f.values.owner_id} onChange={(e) => f.set("owner_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Anyone" />
        <Select label="Priority" value={f.values.priority} onChange={(e) => f.set("priority", e.target.value)} options={enumOptions(["low", "medium", "high", "critical"], label)} placeholder="Any" />
      </FilterBar>
      {f.values.created_from || f.values.created_to ? (
        <p className="mb-2 text-sm text-slate-700">
          Showing actions created {f.values.created_from ? `from ${fmtDate(f.values.created_from)}` : ""} {f.values.created_to ? `to ${fmtDate(f.values.created_to)}` : ""} (from the dashboard).
        </p>
      ) : null}
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No actions match these filters" />
      ) : (
        <>
          <ActionTable rows={q.data.items} caption="Actions" />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}
