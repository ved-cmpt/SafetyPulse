import { Plus } from "lucide-react";
import { fmtDate, label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, usePage, useProgramOptions, useUrlFilters, useUsers } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { ChangeOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { FilterBar } from "../../components/domain";
import { ButtonLink, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination, RecordLink, Select, StatusBadge, TextInput } from "../../components/ui";

export const CHANGE_STATUSES = ["draft", "submitted", "impact_assessment", "stakeholder_review", "approved", "rejected", "implementation", "effectiveness_review", "closed", "withdrawn"] as const;
const KEYS = ["q", "status", "department_id", "program_id", "owner_id"] as const;

export function ChangePipeline({ status }: { status: string }) {
  const steps = ["draft", "submitted", "impact_assessment", "stakeholder_review", "approved", "implementation", "effectiveness_review", "closed"];
  const idx = steps.indexOf(status);
  return (
    <ol className="flex flex-wrap items-center gap-1 text-xs" aria-label="Change lifecycle">
      {steps.map((s, i) => (
        <li key={s} className="flex items-center gap-1">
          <span
            aria-current={s === status ? "step" : undefined}
            className={
              s === status ? "rounded bg-teal-700 px-1.5 py-0.5 font-semibold text-white" : idx >= 0 && i < idx ? "rounded bg-teal-50 px-1.5 py-0.5 text-teal-900" : "rounded bg-slate-100 px-1.5 py-0.5 text-slate-500"
            }
          >
            {idx >= 0 && i < idx ? "✓ " : ""}
            {label(s)}
          </span>
          {i < steps.length - 1 ? <span className="text-slate-300" aria-hidden>›</span> : null}
        </li>
      ))}
      {idx < 0 ? <li className="ml-2"><StatusBadge status={status} /></li> : null}
    </ol>
  );
}

export default function ChangesPage() {
  const { viewer } = useSession();
  const f = useUrlFilters(KEYS);
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  const q = usePage<ChangeOut>("/changes", { ...f.values, page: f.page, page_size: 25 });
  return (
    <>
      <PageHeader
        title="Change management"
        subtitle="Change requests from proposal through impact assessment, stakeholder approval, implementation and effectiveness review."
        actions={can(viewer, "changes.create") ? <ButtonLink to="/app/changes/new" variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />}>New change request</ButtonLink> : null}
      />
      <FilterBar onClear={f.clear} active={KEYS.some((k) => f.values[k])}>
        <TextInput label="Keyword" type="search" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} placeholder="Code or title" />
        <Select label="Status" value={f.values.status} onChange={(e) => f.set("status", e.target.value)} options={enumOptions(CHANGE_STATUSES, label)} placeholder="Any status" />
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
        <Select label="Affected program" value={f.values.program_id} onChange={(e) => f.set("program_id", e.target.value)} options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} placeholder="Any program" />
        <Select label="Owner" value={f.values.owner_id} onChange={(e) => f.set("owner_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Any owner" />
      </FilterBar>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No change requests match these filters" />
      ) : (
        <>
          <DataTable
            caption="Change requests"
            rows={q.data.items}
            rowKey={(c) => c.id}
            columns={[
              { header: "Change", cell: (c) => <RecordLink to={`/app/changes/${c.id}`} code={c.code} title={c.title} /> },
              { header: "Department", cell: (c) => c.department.name, hideSm: true },
              { header: "Proposer", cell: (c) => c.proposer.display_name, hideSm: true },
              { header: "Owner", cell: (c) => c.owner.display_name, hideSm: true },
              { header: "Target date", cell: (c) => fmtDate(c.target_date) },
              { header: "Status", cell: (c) => <StatusBadge status={c.status} /> },
              { header: "Version", cell: (c) => `v${c.current_version_number ?? 1}`, hideSm: true },
            ]}
          />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}
