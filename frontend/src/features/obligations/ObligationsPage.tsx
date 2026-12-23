import { useMemo } from "react";
import { Link } from "react-router";
import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { addDays, fmtDate, label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, usePage, useProgramOptions, useUrlFilters, useUsers } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { ObligationOut, OccurrenceOut } from "../../lib/types";
import { useMe, useSession } from "../../app/session";
import { FilterBar } from "../../components/domain";
import { Button, ButtonLink, cx, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination, RecordLink, Select, StatusBadge, Tabs, TextInput } from "../../components/ui";

export const RECURRENCES = ["one_time", "monthly", "quarterly", "annual", "custom"] as const;
export const PRIORITIES = ["low", "medium", "high", "critical"] as const;
export const SOURCE_TYPES = ["internal_policy", "program_commitment", "illustrative_requirement"] as const;
const OCC_STATUS = ["outstanding", "overdue", "upcoming", "missing_evidence", "not_started", "in_progress", "evidence_submitted", "returned", "accepted", "waived", "canceled"];

const KEYS = ["view", "q", "status", "department_id", "program_id", "owner_id", "recurrence", "priority", "due_from", "due_to", "month"] as const;
type View = "register" | "occurrences" | "calendar";

export default function ObligationsPage() {
  const { viewer } = useSession();
  const f = useUrlFilters(KEYS);
  const view = (f.values.view || "register") as View;
  return (
    <>
      <PageHeader
        title="Internal obligations & evidence"
        subtitle="Fictional internal requirements and program commitments. Each due occurrence is tracked separately; overdue is derived from the due date in the workspace timezone."
        actions={can(viewer, "obligations.create") ? <ButtonLink to="/app/obligations/new" variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />}>New obligation</ButtonLink> : null}
      />
      <Tabs<View>
        label="Obligation views"
        value={view}
        onChange={(v) => f.set("view", v === "register" ? "" : v)}
        tabs={[
          { id: "register", label: "Register" },
          { id: "occurrences", label: "Due occurrences" },
          { id: "calendar", label: "Calendar" },
        ]}
      />
      {view === "register" ? <Register f={f} /> : view === "occurrences" ? <Occurrences f={f} /> : <Calendar f={f} />}
    </>
  );
}

type Filters = ReturnType<typeof useUrlFilters<(typeof KEYS)[number]>>;

function CommonFilters({ f, children }: { f: Filters; children?: React.ReactNode }) {
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  return (
    <FilterBar onClear={() => { const v = f.values.view; f.clear(); if (v) f.set("view", v); }} active={KEYS.some((k) => k !== "view" && f.values[k])}>
      <TextInput label="Keyword" type="search" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} placeholder="Code or title" />
      <Select label="Program" value={f.values.program_id} onChange={(e) => f.set("program_id", e.target.value)} options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} placeholder="All programs" />
      <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
      <Select label="Owner" value={f.values.owner_id} onChange={(e) => f.set("owner_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Any owner" />
      {children}
    </FilterBar>
  );
}

function Register({ f }: { f: Filters }) {
  const q = usePage<ObligationOut>("/obligations", {
    q: f.values.q,
    department_id: f.values.department_id,
    program_id: f.values.program_id,
    owner_id: f.values.owner_id,
    recurrence: f.values.recurrence,
    priority: f.values.priority,
    page: f.page,
    page_size: 25,
  });
  return (
    <>
      <CommonFilters f={f}>
        <Select label="Recurrence" value={f.values.recurrence} onChange={(e) => f.set("recurrence", e.target.value)} options={enumOptions(RECURRENCES, label)} placeholder="Any" />
        <Select label="Priority" value={f.values.priority} onChange={(e) => f.set("priority", e.target.value)} options={enumOptions(PRIORITIES, label)} placeholder="Any" />
      </CommonFilters>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No obligations match these filters" />
      ) : (
        <>
          <DataTable
            caption="Obligation register"
            rows={q.data.items}
            rowKey={(o) => o.id}
            columns={[
              { header: "Obligation", cell: (o) => <RecordLink to={`/app/obligations/${o.id}`} code={o.code} title={o.title} /> },
              { header: "Program", cell: (o) => o.program.code, hideSm: true },
              { header: "Source", cell: (o) => label(o.source_type), hideSm: true },
              { header: "Recurrence", cell: (o) => label(o.recurrence) },
              { header: "Owner", cell: (o) => o.owner.display_name, hideSm: true },
              { header: "Next due", cell: (o) => fmtDate(o.next_due_date) },
              {
                header: "Open / overdue",
                cell: (o) => (
                  <span>
                    {o.open_occurrences ?? 0} open{(o.overdue_occurrences ?? 0) > 0 ? <span className="ml-1 font-medium text-red-800">· {o.overdue_occurrences} overdue</span> : null}
                  </span>
                ),
              },
              { header: "Active", cell: (o) => (o.is_active ? "Yes" : "No"), hideSm: true },
            ]}
          />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}

export function OccurrenceTable({ rows, caption }: { rows: OccurrenceOut[]; caption: string }) {
  return (
    <DataTable
      caption={caption}
      rows={rows}
      rowKey={(o) => o.id}
      rowClassName={(o) => (o.is_overdue ? "bg-red-50/40" : undefined)}
      columns={[
        { header: "Occurrence", cell: (o) => <RecordLink to={`/app/occurrences/${o.id}`} code={o.code} title={o.obligation.title} /> },
        { header: "Program", cell: (o) => o.obligation.program.code, hideSm: true },
        { header: "Owner", cell: (o) => o.obligation.owner.display_name, hideSm: true },
        { header: "Reviewer", cell: (o) => o.reviewer.display_name, hideSm: true },
        {
          header: "Due",
          cell: (o) => (
            <span>
              {fmtDate(o.due_date)}
              {o.days_until_due !== null && o.days_until_due !== undefined && !["accepted", "waived", "canceled"].includes(o.status) ? (
                <span className="block text-xs text-slate-600">{o.days_until_due < 0 ? `${-o.days_until_due} days late` : o.days_until_due === 0 ? "due today" : `in ${o.days_until_due} days`}</span>
              ) : null}
            </span>
          ),
        },
        { header: "Status", cell: (o) => <StatusBadge status={o.status} overdue={o.is_overdue} /> },
        { header: "On time", cell: (o) => (o.accepted_on_time === null || o.accepted_on_time === undefined ? "—" : o.accepted_on_time ? "Yes" : "No"), hideSm: true },
      ]}
    />
  );
}

function Occurrences({ f }: { f: Filters }) {
  const q = usePage<OccurrenceOut>("/obligation-occurrences", {
    q: f.values.q,
    status: f.values.status,
    department_id: f.values.department_id,
    program_id: f.values.program_id,
    owner_id: f.values.owner_id,
    due_from: f.values.due_from,
    due_to: f.values.due_to,
    page: f.page,
    page_size: 25,
  });
  return (
    <>
      <CommonFilters f={f}>
        <Select label="Status" value={f.values.status} onChange={(e) => f.set("status", e.target.value)} options={enumOptions(OCC_STATUS, label)} placeholder="Any status" />
        <TextInput label="Due from" type="date" value={f.values.due_from} onChange={(e) => f.set("due_from", e.target.value)} />
        <TextInput label="Due to" type="date" value={f.values.due_to} onChange={(e) => f.set("due_to", e.target.value)} />
      </CommonFilters>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No occurrences match these filters" />
      ) : (
        <>
          <OccurrenceTable rows={q.data.items} caption="Obligation occurrences" />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function Calendar({ f }: { f: Filters }) {
  const me = useMe();
  const month = /^\d{4}-\d{2}$/.test(f.values.month) ? f.values.month : me.workspace.today.slice(0, 7);
  const first = `${month}-01`;
  const [y, m] = month.split("-").map(Number);
  const daysInMonth = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const last = `${month}-${String(daysInMonth).padStart(2, "0")}`;
  const q = usePage<OccurrenceOut>("/obligation-occurrences", {
    department_id: f.values.department_id,
    program_id: f.values.program_id,
    owner_id: f.values.owner_id,
    q: f.values.q,
    due_from: first,
    due_to: last,
    page_size: 100,
    sort: "due_date",
  });
  const byDay = useMemo(() => {
    const map = new Map<string, OccurrenceOut[]>();
    for (const o of q.data?.items ?? []) map.set(o.due_date, [...(map.get(o.due_date) ?? []), o]);
    return map;
  }, [q.data]);
  const startDow = (new Date(Date.UTC(y, m - 1, 1)).getUTCDay() + 6) % 7;
  const cells: Array<string | null> = [...Array(startDow).fill(null), ...Array.from({ length: daysInMonth }, (_, i) => addDays(first, i))];
  while (cells.length % 7) cells.push(null);
  const shift = (delta: number) => {
    const d = new Date(Date.UTC(y, m - 1 + delta, 1));
    f.set("month", d.toISOString().slice(0, 7));
  };
  const title = new Intl.DateTimeFormat("en-CA", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(y, m - 1, 1)));
  const today = me.workspace.today;
  return (
    <>
      <CommonFilters f={f} />
      <div className="mb-3 flex items-center justify-between">
        <Button size="sm" onClick={() => shift(-1)} icon={<ChevronLeft className="h-4 w-4" aria-hidden />}>
          Previous month
        </Button>
        <h2 className="text-lg font-semibold" aria-live="polite">
          {title}
        </h2>
        <Button size="sm" onClick={() => shift(1)}>
          Next month <ChevronRight className="h-4 w-4" aria-hidden />
        </Button>
      </div>
      {q.isError ? <ErrorState error={q.error} /> : null}
      <div className="hidden overflow-hidden rounded-lg border border-slate-200 bg-white md:block" aria-busy={q.isFetching}>
        <table className="w-full table-fixed text-sm">
          <caption className="sr-only">Obligation occurrences due in {title}</caption>
          <thead className="bg-slate-50">
            <tr>
              {WEEKDAYS.map((d) => (
                <th key={d} scope="col" className="px-2 py-1 text-left text-xs font-semibold text-slate-600">
                  {d}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: cells.length / 7 }).map((_, w) => (
              <tr key={w} className="border-t border-slate-100">
                {cells.slice(w * 7, w * 7 + 7).map((day, i) => (
                  <td key={i} className={cx("h-28 border-l border-slate-100 p-1 align-top first:border-l-0", !day && "bg-slate-50", day === today && "bg-teal-50/60")}>
                    {day ? (
                      <>
                        <p className={cx("text-xs", day === today ? "font-bold text-teal-900" : "text-slate-500")}>
                          {Number(day.slice(8))}
                          {day === today ? <span className="sr-only"> (today)</span> : null}
                        </p>
                        <ul className="mt-0.5 space-y-0.5">
                          {(byDay.get(day) ?? []).map((o) => (
                            <li key={o.id}>
                              <Link
                                to={`/app/occurrences/${o.id}`}
                                className={cx(
                                  "block truncate rounded px-1 py-0.5 text-[11px] ring-1 ring-inset",
                                  o.is_overdue ? "bg-red-50 text-red-900 ring-red-200" : o.status === "accepted" ? "bg-emerald-50 text-emerald-900 ring-emerald-200" : "bg-sky-50 text-sky-900 ring-sky-200",
                                )}
                                title={`${o.code} ${o.obligation.title} — ${label(o.status)}${o.is_overdue ? " (overdue)" : ""}`}
                              >
                                {o.is_overdue ? "! " : o.status === "accepted" ? "✓ " : ""}
                                {o.obligation.title}
                              </Link>
                            </li>
                          ))}
                        </ul>
                      </>
                    ) : null}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {/* list fallback for small screens */}
      <div className="md:hidden">
        {(q.data?.items ?? []).length === 0 ? <EmptyState title="Nothing due this month" /> : <OccurrenceTable rows={q.data?.items ?? []} caption={`Occurrences due in ${title}`} />}
      </div>
      <p className="mt-2 text-xs text-slate-600">Legend: “!” overdue · “✓” accepted · others outstanding, waived or canceled. Showing up to 100 occurrences for the month.</p>
    </>
  );
}
