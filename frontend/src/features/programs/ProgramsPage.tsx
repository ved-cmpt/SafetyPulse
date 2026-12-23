import { Plus } from "lucide-react";
import { fmtDate, label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, usePage, useUrlFilters, useUsers } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { ProgramOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { FilterBar } from "../../components/domain";
import { ButtonLink, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination, RecordLink, Select, StatusBadge, TextInput } from "../../components/ui";

export const PROGRAM_CATEGORIES = ["occupational_safety", "health_wellbeing", "environment", "training_awareness", "emergency_preparedness", "continuous_improvement", "other"] as const;
export const PROGRAM_STATUSES = ["draft", "active", "under_review", "archived"] as const;
const KEYS = ["q", "status", "category", "department_id", "owner_id", "review_due"] as const;

export default function ProgramsPage() {
  const { viewer } = useSession();
  const f = useUrlFilters(KEYS);
  const depts = useDepartments();
  const users = useUsers();
  const q = usePage<ProgramOut>("/programs", { ...f.values, page: f.page, page_size: 25 });
  return (
    <>
      <PageHeader
        title="HSE program register"
        subtitle="Programs, owners, review cycles and lifecycle status within your department scope."
        actions={can(viewer, "programs.create") ? <ButtonLink to="/app/programs/new" variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />}>New program</ButtonLink> : null}
      />
      <FilterBar onClear={f.clear} active={KEYS.some((k) => f.values[k])}>
        <TextInput label="Keyword" type="search" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} placeholder="Code or name" />
        <Select label="Status" value={f.values.status} onChange={(e) => f.set("status", e.target.value)} options={enumOptions(PROGRAM_STATUSES, label)} placeholder="Any status" />
        <Select label="Category" value={f.values.category} onChange={(e) => f.set("category", e.target.value)} options={enumOptions(PROGRAM_CATEGORIES, label)} placeholder="Any category" />
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
        <Select label="Owner" value={f.values.owner_id} onChange={(e) => f.set("owner_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Any owner" />
        <Select
          label="Next review due"
          value={f.values.review_due}
          onChange={(e) => f.set("review_due", e.target.value)}
          options={[
            { value: "0", label: "Overdue" },
            { value: "30", label: "Within 30 days (or overdue)" },
            { value: "90", label: "Within 90 days (or overdue)" },
          ]}
          placeholder="Any date"
        />
      </FilterBar>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No programs match these filters">Try clearing filters{can(viewer, "programs.create") ? " or create a new program" : ""}.</EmptyState>
      ) : (
        <>
          <DataTable
            caption="HSE programs"
            rows={q.data.items}
            rowKey={(p) => p.id}
            columns={[
              { header: "Program", cell: (p) => <RecordLink to={`/app/programs/${p.id}`} code={p.code} title={p.name} /> },
              { header: "Category", cell: (p) => label(p.category), hideSm: true },
              { header: "Department", cell: (p) => p.department.name, hideSm: true },
              { header: "Owner", cell: (p) => p.owner?.display_name ?? "—", hideSm: true },
              { header: "Status", cell: (p) => <StatusBadge status={p.status} /> },
              {
                header: "Next review",
                cell: (p) => (
                  <span className={p.review_overdue ? "font-medium text-red-800" : undefined}>
                    {fmtDate(p.next_review_date)}
                    {p.review_overdue ? " (overdue)" : ""}
                  </span>
                ),
              },
              { header: "Open items", cell: (p) => `${p.open_obligations ?? 0} obligations · ${p.open_actions ?? 0} actions`, hideSm: true },
            ]}
          />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}
