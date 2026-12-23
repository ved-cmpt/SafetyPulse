import { fmtDateTime, label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, usePage, useUrlFilters, useUsers } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { AuditEventOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { FilterBar } from "../../components/domain";
import { DataTable, EmptyState, ErrorState, LoadingBlock, Notice, PageHeader, Pagination, Select, TextInput } from "../../components/ui";

const KEYS = ["resource_type", "action", "actor_id", "department_id", "q", "from", "to"] as const;
const TYPES = ["program", "obligation", "obligation_occurrence", "document", "document_revision", "review_request", "meeting", "action", "change_request", "improvement", "workspace", "user"];

const LINKS: Record<string, string> = {
  program: "/app/programs/",
  obligation: "/app/obligations/",
  obligation_occurrence: "/app/occurrences/",
  document: "/app/documents/",
  review_request: "/app/reviews/",
  meeting: "/app/meetings/",
  action: "/app/actions/",
  change_request: "/app/changes/",
  improvement: "/app/improvements/",
};

export default function AuditSearchPage() {
  const { viewer } = useSession();
  const f = useUrlFilters(KEYS);
  const depts = useDepartments();
  const users = useUsers();
  const allowed = can(viewer, "audit.search");
  const q = usePage<AuditEventOut>(allowed ? "/audit" : null, { ...f.values, page: f.page, page_size: 50 });
  if (!allowed) return <Notice tone="warning">Audit search is available to HSE managers. Record-level audit history is shown on each detail page.</Notice>;
  return (
    <>
      <PageHeader title="Audit search" subtitle="Scoped application audit events for records in your departments. Not a certified or tamper-proof log." />
      <FilterBar onClear={f.clear} active={KEYS.some((k) => f.values[k])}>
        <TextInput label="Reference code" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} placeholder="e.g. PRC-003" />
        <Select label="Record type" value={f.values.resource_type} onChange={(e) => f.set("resource_type", e.target.value)} options={enumOptions(TYPES, label)} placeholder="Any" />
        <TextInput label="Event" value={f.values.action} onChange={(e) => f.set("action", e.target.value)} placeholder="e.g. transition, publication, export" />
        <Select label="Actor" value={f.values.actor_id} onChange={(e) => f.set("actor_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Anyone" />
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
        <TextInput label="From" type="date" value={f.values.from} onChange={(e) => f.set("from", e.target.value)} />
        <TextInput label="To" type="date" value={f.values.to} onChange={(e) => f.set("to", e.target.value)} />
      </FilterBar>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No audit events match" />
      ) : (
        <>
          <DataTable
            caption="Audit events"
            rows={q.data.items}
            rowKey={(e) => e.id}
            columns={[
              { header: "When", cell: (e) => fmtDateTime(e.created_at) },
              { header: "Event", cell: (e) => label(e.action.replace("transition:", "transition: ")) },
              {
                header: "Record",
                cell: (e) =>
                  LINKS[e.resource_type] ? (
                    <a href={`${LINKS[e.resource_type]}${e.resource_id}`} className="text-teal-800 hover:underline">
                      {label(e.resource_type)} {e.resource_code ?? ""}
                    </a>
                  ) : (
                    `${label(e.resource_type)} ${e.resource_code ?? ""}`
                  ),
              },
              { header: "Actor", cell: (e) => e.actor?.display_name ?? "System" },
              { header: "Note", cell: (e) => e.note ?? "—", hideSm: true },
              { header: "Request", cell: (e) => <span className="font-mono text-xs">{e.request_id?.slice(0, 8) ?? "—"}</span>, hideSm: true },
            ]}
          />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}
