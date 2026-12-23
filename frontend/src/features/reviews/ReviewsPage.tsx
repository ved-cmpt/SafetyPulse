import { fmtDate, label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, usePage, useUrlFilters } from "../../lib/hooks";
import type { ReviewOut } from "../../lib/types";
import { FilterBar } from "../../components/domain";
import { Badge, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination, RecordLink, Select, StatusBadge, Tabs, TextInput } from "../../components/ui";

const KEYS = ["status", "target_type", "department_id", "q", "due_from", "due_to"] as const;
type Queue = "awaiting_me" | "open" | "all";

export default function ReviewsPage() {
  const f = useUrlFilters(KEYS);
  const depts = useDepartments();
  const queue: Queue = f.values.status === "awaiting_me" ? "awaiting_me" : f.values.status === "open" ? "open" : "all";
  const q = usePage<ReviewOut>("/reviews", { ...f.values, page: f.page, page_size: 25 });
  return (
    <>
      <PageHeader title="Stakeholder reviews" subtitle="Review rounds for document revisions and change proposals. Every decision is tied to the exact content version under review." />
      <Tabs<Queue>
        label="Review queues"
        value={queue}
        onChange={(v) => f.set("status", v === "all" ? "" : v)}
        tabs={[
          { id: "awaiting_me", label: "Awaiting my decision" },
          { id: "open", label: "All open" },
          { id: "all", label: "All rounds" },
        ]}
      />
      <FilterBar onClear={f.clear} active={KEYS.some((k) => k !== "status" && f.values[k])}>
        <TextInput label="Keyword" type="search" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} placeholder="Code or title" />
        <Select label="Target" value={f.values.target_type} onChange={(e) => f.set("target_type", e.target.value)} options={enumOptions(["document_revision", "change_version"], label)} placeholder="Any" />
        {queue === "all" ? (
          <Select label="Status" value={["requested", "in_review", "changes_requested", "approved", "canceled"].includes(f.values.status) ? f.values.status : ""} onChange={(e) => f.set("status", e.target.value)} options={enumOptions(["requested", "in_review", "changes_requested", "approved", "canceled"], label)} placeholder="Any status" />
        ) : null}
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
        <TextInput label="Due from" type="date" value={f.values.due_from} onChange={(e) => f.set("due_from", e.target.value)} />
        <TextInput label="Due to" type="date" value={f.values.due_to} onChange={(e) => f.set("due_to", e.target.value)} />
      </FilterBar>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title={queue === "awaiting_me" ? "Nothing is waiting for your decision" : "No review rounds match"}>{queue === "awaiting_me" ? "Review requests assigned to the current persona appear here." : null}</EmptyState>
      ) : (
        <>
          <DataTable
            caption="Review rounds"
            rows={q.data.items}
            rowKey={(r) => r.id}
            columns={[
              { header: "Review", cell: (r) => <RecordLink to={`/app/reviews/${r.id}`} code={r.code} title={r.title} /> },
              { header: "Target", cell: (r) => label(r.target_type), hideSm: true },
              { header: "Round", cell: (r) => r.round_number, hideSm: true },
              { header: "Requested by", cell: (r) => r.requester.display_name, hideSm: true },
              { header: "Due", cell: (r) => fmtDate(r.due_date) },
              {
                header: "Status",
                cell: (r) => (
                  <span className="inline-flex flex-wrap gap-1">
                    <StatusBadge status={r.status} overdue={r.is_overdue} />
                    {r.awaiting_me ? <Badge tone="accent">Your decision needed</Badge> : null}
                  </span>
                ),
              },
              { header: "Decisions", cell: (r) => `${r.decisions.length}/${r.assignments.filter((a) => a.kind !== "consulted").length}`, hideSm: true },
            ]}
          />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}
