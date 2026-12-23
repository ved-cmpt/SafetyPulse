import { useState } from "react";
import { Link } from "react-router";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Download, Info } from "lucide-react";
import { downloadFile } from "../../lib/api";
import { fmtDate, fmtDateTime, label } from "../../lib/format";
import { optionsFrom, useApi, useDepartments, useProgramOptions, useUrlFilters, useUsers } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { DashboardOut, MetricOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { useToast } from "../../components/Toast";
import { FilterBar } from "../../components/domain";
import { Badge, Button, Card, ErrorState, LoadingBlock, Notice, PageHeader, Select, StatusBadge, TextInput, cx } from "../../components/ui";

export const FILTER_KEYS = ["department_id", "program_id", "owner_id", "from", "to"] as const;

/** Convert an API metric link (/app/...) into a SPA route. */
function linkFor(m: MetricOut): string | null {
  return m.link ?? null;
}

export function MetricCard({ m }: { m: MetricOut }) {
  const [open, setOpen] = useState(false);
  const link = linkFor(m);
  const body = (
    <>
      <p className="text-xs font-medium text-slate-600">{m.label}</p>
      <p className={cx("mt-1 text-2xl font-semibold", m.value === null ? "text-slate-400" : "text-slate-900")} data-testid={`metric-${m.key}`}>
        {m.display}
      </p>
      {m.numerator !== null && m.denominator !== null ? (
        <p className="text-xs text-slate-600">
          {m.numerator} of {m.denominator}
        </p>
      ) : null}
    </>
  );
  return (
    <div className="flex flex-col rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <Badge tone={m.semantics === "as_of_now" ? "info" : "accent"}>{m.semantics === "as_of_now" ? "As of now" : "Reporting period"}</Badge>
        <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={`Definition of ${m.label}`} className="rounded p-0.5 text-slate-500 hover:bg-slate-100">
          <Info className="h-4 w-4" aria-hidden />
        </button>
      </div>
      <div className="mt-2 flex-1">
        {link ? (
          <Link to={link} className="block rounded hover:bg-slate-50" aria-label={`${m.label}: ${m.display}. Open the filtered register`}>
            {body}
          </Link>
        ) : (
          body
        )}
      </div>
      {m.value === null ? <p className="mt-1 text-xs text-slate-500">N/A — no eligible records in the denominator.</p> : null}
      {open ? (
        <p className="mt-2 border-t border-slate-100 pt-2 text-xs text-slate-700">
          {m.definition}
          {m.note ? <span className="mt-1 block italic">{m.note}</span> : null}
        </p>
      ) : null}
    </div>
  );
}

function StatusChart({ title, data, linkBase }: { title: string; data: Array<Record<string, string | number>>; linkBase?: string }) {
  const rows = data.filter((d) => Number(d.count) > 0);
  const [showTable, setShowTable] = useState(false);
  return (
    <Card
      title={title}
      actions={
        <Button size="sm" variant="ghost" onClick={() => setShowTable((s) => !s)} aria-pressed={showTable}>
          {showTable ? "Show chart" : "Show table"}
        </Button>
      }
    >
      {rows.length === 0 ? (
        <p className="text-sm text-slate-600">No records in scope.</p>
      ) : showTable ? (
        <table className="w-full text-sm">
          <caption className="sr-only">{title}</caption>
          <thead>
            <tr className="text-left text-xs uppercase text-slate-500">
              <th scope="col">Status</th>
              <th scope="col" className="text-right">Count</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={String(r.status)} className="border-t border-slate-100">
                <td className="py-1">
                  {linkBase ? <Link className="text-teal-800 underline" to={`${linkBase}${String(r.status)}`}>{label(String(r.status))}</Link> : label(String(r.status))}
                </td>
                <td className="py-1 text-right">{r.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="h-56" role="img" aria-label={`${title}: ${rows.map((r) => `${label(String(r.status))} ${r.count}`).join(", ")}`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={rows.map((r) => ({ ...r, name: label(String(r.status)) }))} layout="vertical" margin={{ left: 24, right: 16 }}>
              <CartesianGrid strokeDasharray="3 3" horizontal={false} />
              <XAxis type="number" allowDecimals={false} fontSize={11} />
              <YAxis type="category" dataKey="name" width={130} fontSize={11} />
              <Tooltip />
              <Bar dataKey="count" fill="#0f766e" radius={[0, 3, 3, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}

function TrendChart({ data }: { data: Array<Record<string, string | number>> }) {
  const [showTable, setShowTable] = useState(false);
  return (
    <Card
      title="Obligation acceptance by due month (last 6 months)"
      actions={
        <Button size="sm" variant="ghost" onClick={() => setShowTable((s) => !s)} aria-pressed={showTable}>
          {showTable ? "Show chart" : "Show table"}
        </Button>
      }
    >
      {showTable ? (
        <table className="w-full text-sm">
          <caption className="sr-only">Obligation acceptance by due month</caption>
          <thead>
            <tr className="text-left text-xs uppercase text-slate-500">
              <th scope="col">Month</th>
              <th scope="col" className="text-right">Due (eligible)</th>
              <th scope="col" className="text-right">Accepted</th>
              <th scope="col" className="text-right">On time</th>
            </tr>
          </thead>
          <tbody>
            {data.map((r) => (
              <tr key={String(r.month)} className="border-t border-slate-100">
                <td className="py-1">{r.month}</td>
                <td className="py-1 text-right">{r.due}</td>
                <td className="py-1 text-right">{r.accepted}</td>
                <td className="py-1 text-right">{r.on_time}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="h-56" role="img" aria-label={`Obligation trend: ${data.map((r) => `${r.month} due ${r.due}, accepted ${r.accepted}, on time ${r.on_time}`).join("; ")}`}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ left: 0, right: 16, top: 8 }}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="month" fontSize={11} />
              <YAxis allowDecimals={false} fontSize={11} />
              <Tooltip />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line type="monotone" dataKey="due" name="Due (eligible)" stroke="#475569" strokeWidth={2} />
              <Line type="monotone" dataKey="accepted" name="Accepted" stroke="#0f766e" strokeWidth={2} />
              <Line type="monotone" dataKey="on_time" name="Accepted on time" stroke="#2563eb" strokeWidth={2} strokeDasharray="5 3" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="mt-2 text-xs text-slate-500">Waived and canceled occurrences are excluded. Internal evidence review only — not a legal compliance rate.</p>
    </Card>
  );
}

export function DashboardFilters({ f }: { f: ReturnType<typeof useUrlFilters<(typeof FILTER_KEYS)[number]>> }) {
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  const active = FILTER_KEYS.some((k) => f.values[k]);
  return (
    <FilterBar onClear={f.clear} active={active}>
      <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
      <Select label="Program" value={f.values.program_id} onChange={(e) => f.set("program_id", e.target.value)} options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} placeholder="All in scope" />
      <Select label="Owner" value={f.values.owner_id} onChange={(e) => f.set("owner_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Any owner" />
      <div className="grid grid-cols-2 gap-2">
        <TextInput label="Period from" type="date" value={f.values.from} onChange={(e) => f.set("from", e.target.value)} />
        <TextInput label="Period to" type="date" value={f.values.to} onChange={(e) => f.set("to", e.target.value)} />
      </div>
    </FilterBar>
  );
}

export function ExportButton({ params }: { params: Record<string, string> }) {
  const { viewer } = useSession();
  const toast = useToast();
  const [state, setState] = useState<"idle" | "busy">("idle");
  if (!can(viewer, "exports.workbook")) return null;
  return (
    <Button
      variant="primary"
      icon={<Download className="h-4 w-4" aria-hidden />}
      loading={state === "busy"}
      onClick={async () => {
        setState("busy");
        try {
          const name = await downloadFile("/exports/management-workbook", params);
          toast.success(`Downloaded ${name}`);
        } catch (e) {
          toast.error(e, "The workbook could not be generated.");
        } finally {
          setState("idle");
        }
      }}
    >
      {state === "busy" ? "Generating workbook…" : "Export Excel workbook"}
    </Button>
  );
}

export default function DashboardPage() {
  const f = useUrlFilters(FILTER_KEYS);
  const params = Object.fromEntries(FILTER_KEYS.map((k) => [k, f.values[k]]).filter(([, v]) => v)) as Record<string, string>;
  const q = useApi<DashboardOut>("/dashboard", params, { placeholderData: (p) => p });
  const d = q.data;

  return (
    <>
      <PageHeader
        title="Management dashboard"
        subtitle={d ? `Reporting period ${fmtDate(d.period_from)} – ${fmtDate(d.period_to)} (inclusive, ${d.timezone}) · as of ${fmtDateTime(d.as_of)}` : "Live metrics computed from the records you can access"}
        actions={<ExportButton params={params} />}
      />
      <DashboardFilters f={f} />
      {q.isLoading ? (
        <LoadingBlock rows={8} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : d ? (
        <div className={cx("space-y-5", q.isFetching && "opacity-70")} aria-busy={q.isFetching}>
          <Notice tone="info">{d.notice} “As of now” cards count the current backlog; “Reporting period” cards use due, creation or event dates inside the selected period.</Notice>
          <section aria-label="Key metrics" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
            {d.metrics.map((m) => (
              <MetricCard key={m.key} m={m} />
            ))}
          </section>
          <div className="grid gap-4 lg:grid-cols-2">
            <TrendChart data={d.charts.obligation_trend ?? []} />
            <StatusChart title="Obligation occurrences by status (as of now)" data={d.charts.obligation_status ?? []} linkBase="/app/obligations?view=occurrences&status=" />
            <StatusChart title="Actions by status (as of now)" data={d.charts.action_status ?? []} linkBase="/app/actions?status=" />
            <StatusChart title="Change pipeline (as of now)" data={d.charts.change_pipeline ?? []} linkBase="/app/changes?status=" />
            <StatusChart title="Improvement initiatives (as of now)" data={d.charts.improvement_status ?? []} linkBase="/app/improvements?status=" />
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <AttentionList title="Obligations due or overdue (next 14 days)" rows={d.lists.obligations_attention ?? []} />
            <AttentionList title="Actions due or overdue (next 14 days)" rows={d.lists.actions_attention ?? []} />
            <Card title="Upcoming committee meetings">
              {(d.lists.upcoming_meetings ?? []).length === 0 ? (
                <p className="text-sm text-slate-600">No planned meetings.</p>
              ) : (
                <ul className="divide-y divide-slate-100 text-sm">
                  {(d.lists.upcoming_meetings ?? []).map((m) => (
                    <li key={String(m.id)} className="py-2">
                      <Link to={String(m.link)} className="font-medium text-teal-800 hover:underline">
                        {String(m.title)}
                      </Link>
                      <p className="text-xs text-slate-600">
                        {String(m.committee)} · {fmtDateTime(String(m.scheduled_start))}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      ) : null}
    </>
  );
}

function AttentionList({ title, rows }: { title: string; rows: Array<Record<string, string | number | boolean>> }) {
  return (
    <Card title={title}>
      {rows.length === 0 ? (
        <p className="text-sm text-slate-600">Nothing due in the next 14 days.</p>
      ) : (
        <ul className="divide-y divide-slate-100 text-sm">
          {rows.map((r) => (
            <li key={String(r.id)} className="py-2">
              <Link to={String(r.link)} className="font-medium text-teal-800 hover:underline">
                <span className="font-mono text-xs text-slate-600">{String(r.code)}</span> {String(r.title)}
              </Link>
              <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                <span>Due {fmtDate(String(r.due_date))}</span>
                {r.assignee ? <span>· {String(r.assignee)}</span> : null}
                <StatusBadge status={String(r.status)} overdue={Boolean(r.overdue)} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
