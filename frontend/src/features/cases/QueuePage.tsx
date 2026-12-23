import { fmtDate, label } from "../../lib/format";
import { optionsFrom, useApi, useDepartments, useProgramOptions, useUrlFilters, useUsers } from "../../lib/hooks";
import type { QueueItem, ReviewQueue } from "../../lib/types";
import { FilterBar } from "../../components/domain";
import { Badge, cx, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, RecordLink, Select, StatusBadge } from "../../components/ui";

const KEYS = ["flag", "department_id", "program_id", "owner_id"] as const;
const FLAGS: Array<[string, string]> = [
  ["open", "Open"],
  ["overdue", "Overdue"],
  ["returned", "Returned"],
  ["missing_documentation", "Missing documentation"],
  ["reopened", "Reopened"],
];
const TONES: Record<string, "danger" | "warning" | "neutral"> = { overdue: "danger", returned: "warning", missing_documentation: "warning", reopened: "warning" };

export default function QueuePage() {
  const f = useUrlFilters(KEYS);
  const q = useApi<ReviewQueue>("/review-queue", { ...f.values }, { placeholderData: (prev) => prev });
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  return (
    <>
      <PageHeader title="Review queue" subtitle="Follow-up that needs attention: actions, obligations and historical notes with missing details." />
      {q.data ? (
        <div className="mb-4">
          <ul aria-label="Show records with this flag" className="flex flex-wrap gap-2">
            {[["", "All records", q.data.total_records] as const, ...FLAGS.map(([k, t]) => [k, t, q.data.counts[k] ?? 0] as const)].map(([k, t, n]) => (
              <li key={k}>
                <button
                  type="button"
                  aria-pressed={f.values.flag === k}
                  onClick={() => f.set("flag", k)}
                  className={cx("flex items-baseline gap-2 rounded border px-3 py-1.5 text-sm", f.values.flag === k ? "border-teal-700 bg-white font-medium" : "border-rule bg-white text-ink-soft hover:text-ink")}
                >
                  {t} <span className="font-semibold text-ink">{n}</span>
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-slate-600">{q.data.note} As of {fmtDate(q.data.as_of)}.</p>
        </div>
      ) : null}
      <FilterBar active={!!(f.values.department_id || f.values.program_id || f.values.owner_id)} onClear={f.clear}>
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
        <Select label="Program" value={f.values.program_id} onChange={(e) => f.set("program_id", e.target.value)} options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} placeholder="Any program" />
        <Select label="Owner" value={f.values.owner_id} onChange={(e) => f.set("owner_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Anyone" />
      </FilterBar>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="Nothing in the queue for this selection" />
      ) : (
        <DataTable<QueueItem>
          caption="Review queue"
          rows={q.data.items}
          rowKey={(r) => r.record_id}
          columns={[
            { header: "Record", cell: (r) => <RecordLink to={r.link} code={r.code} title={r.title} /> },
            { header: "Type", cell: (r) => r.kind, hideSm: true },
            { header: "Owner", cell: (r) => r.owner },
            { header: "Due", cell: (r) => (r.due_date ? fmtDate(r.due_date) : "Not recorded") },
            { header: "Status", cell: (r) => (r.status === "exception" ? <span className="text-amber-900">Exception</span> : <StatusBadge status={r.status} />) },
            {
              header: "Flags",
              cell: (r) => (
                <span className="flex flex-wrap gap-1">
                  {r.flags.filter((x) => x !== "open").map((x) => (
                    <Badge key={x} tone={TONES[x]}>
                      {label(x)}
                    </Badge>
                  ))}
                </span>
              ),
            },
            { header: "Evidence", cell: (r) => r.detail },
          ]}
        />
      )}
    </>
  );
}
