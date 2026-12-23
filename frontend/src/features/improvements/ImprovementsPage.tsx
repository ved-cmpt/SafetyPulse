import { Plus } from "lucide-react";
import { fmtDate, label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, usePage, useProgramOptions, useUrlFilters, useUsers } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { ImprovementOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { FilterBar } from "../../components/domain";
import { ButtonLink, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination, RecordLink, Select, StatusBadge, TextInput } from "../../components/ui";

export const IMPROVEMENT_STATUSES = ["proposed", "approved", "implementing", "effectiveness_review", "completed", "revise"] as const;
const KEYS = ["q", "status", "department_id", "program_id", "owner_id"] as const;

export default function ImprovementsPage() {
  const { viewer } = useSession();
  const f = useUrlFilters(KEYS);
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  const q = usePage<ImprovementOut>("/improvements", { ...f.values, page: f.page, page_size: 25 });
  return (
    <>
      <PageHeader
        title="Improvement initiatives"
        subtitle="Baseline, target and measured results on the same metric definition. Before/after comparisons alone do not prove causation."
        actions={can(viewer, "improvements.create") ? <ButtonLink to="/app/improvements/new" variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />}>New initiative</ButtonLink> : null}
      />
      <FilterBar onClear={f.clear} active={KEYS.some((k) => f.values[k])}>
        <TextInput label="Keyword" type="search" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} placeholder="Code or title" />
        <Select label="Status" value={f.values.status} onChange={(e) => f.set("status", e.target.value)} options={enumOptions(IMPROVEMENT_STATUSES, label)} placeholder="Any status" />
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
        <Select label="Program" value={f.values.program_id} onChange={(e) => f.set("program_id", e.target.value)} options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} placeholder="Any program" />
        <Select label="Owner" value={f.values.owner_id} onChange={(e) => f.set("owner_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Any owner" />
      </FilterBar>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No initiatives match these filters" />
      ) : (
        <>
          <DataTable
            caption="Improvement initiatives"
            rows={q.data.items}
            rowKey={(i) => i.id}
            columns={[
              { header: "Initiative", cell: (i) => <RecordLink to={`/app/improvements/${i.id}`} code={i.code} title={i.title} /> },
              { header: "Metric", cell: (i) => i.metric_name, hideSm: true },
              { header: "Baseline", cell: (i) => `${Number(i.baseline_value)} ${i.unit}` },
              { header: "Target", cell: (i) => `${Number(i.target_value)} ${i.target_unit}` },
              { header: "Latest result", cell: (i) => (i.latest_value !== null && i.latest_value !== undefined ? `${Number(i.latest_value)} ${i.unit} (${fmtDate(i.latest_period_end)})` : "—"), hideSm: true },
              { header: "Owner", cell: (i) => i.owner.display_name, hideSm: true },
              { header: "Status", cell: (i) => <StatusBadge status={i.status} /> },
            ]}
          />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}
