import { Plus } from "lucide-react";
import { Link } from "react-router";
import { fmtDateTime, label } from "../../lib/format";
import { optionsFrom, useDepartments, usePage, useUrlFilters } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { CommitteeOut, MeetingOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { FilterBar } from "../../components/domain";
import { ButtonLink, Card, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, Select, StatusBadge, TextInput } from "../../components/ui";

const KEYS = ["q", "department_id"] as const;

export function MeetingTable({ rows, caption }: { rows: MeetingOut[]; caption: string }) {
  return (
    <DataTable
      caption={caption}
      rows={rows}
      rowKey={(m) => m.id}
      columns={[
        {
          header: "Meeting",
          cell: (m) => (
            <Link to={`/app/meetings/${m.id}`} className="font-medium text-teal-800 hover:underline">
              <span className="font-mono text-xs text-slate-600">{m.code}</span> {m.title}
            </Link>
          ),
        },
        { header: "Committee", cell: (m) => m.committee.name, hideSm: true },
        { header: "Scheduled", cell: (m) => fmtDateTime(m.scheduled_start) },
        { header: "Status", cell: (m) => <StatusBadge status={m.status} /> },
        { header: "Open actions", cell: (m) => m.open_actions ?? 0, hideSm: true },
      ]}
    />
  );
}

export default function CommitteesPage() {
  const { viewer } = useSession();
  const f = useUrlFilters(KEYS);
  const depts = useDepartments();
  const q = usePage<CommitteeOut>("/committees", { ...f.values, page_size: 50 });
  const upcoming = usePage<MeetingOut>("/meetings", { upcoming: true, sort: "scheduled_start", page_size: 10 });
  const recent = usePage<MeetingOut>("/meetings", { sort: "-scheduled_start", page_size: 10 });
  return (
    <>
      <PageHeader
        title="Safety committees & meetings"
        subtitle="Fictional committees, their meetings, minutes and decisions. Attendance reflects only statuses that were marked."
        actions={
          <>
            {can(viewer, "meetings.manage") ? <ButtonLink to="/app/meetings/new" icon={<Plus className="h-4 w-4" aria-hidden />}>Schedule meeting</ButtonLink> : null}
            {can(viewer, "committees.manage") ? <ButtonLink to="/app/committees/new" variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />}>New committee</ButtonLink> : null}
          </>
        }
      />
      <FilterBar onClear={f.clear} active={KEYS.some((k) => f.values[k])}>
        <TextInput label="Keyword" type="search" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} />
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
      </FilterBar>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No committees in your scope" />
      ) : (
        <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {q.data.items.map((c) => (
            <li key={c.id}>
              <Card>
                <div className="flex items-start justify-between gap-2">
                  <Link to={`/app/committees/${c.id}`} className="font-semibold text-teal-900 hover:underline">
                    <span className="block font-mono text-xs text-slate-500">{c.code}</span>
                    {c.name}
                  </Link>
                  <StatusBadge status={c.status} />
                </div>
                <p className="mt-2 line-clamp-2 text-sm text-slate-700">{c.purpose}</p>
                <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
                  <div>
                    <dt className="text-slate-500">Chair</dt>
                    <dd>{c.chair.display_name}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Frequency</dt>
                    <dd>{label(c.meeting_frequency)}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Next meeting</dt>
                    <dd>{fmtDateTime(c.next_meeting)}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Open follow-up actions</dt>
                    <dd>{c.open_actions ?? 0}</dd>
                  </div>
                </dl>
              </Card>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-6 grid gap-4 xl:grid-cols-2">
        <section aria-labelledby="up-h">
          <h2 id="up-h" className="mb-2 text-sm font-semibold">
            Upcoming meetings
          </h2>
          {upcoming.data?.items.length ? <MeetingTable rows={upcoming.data.items} caption="Upcoming meetings" /> : <p className="text-sm text-slate-600">No upcoming meetings.</p>}
        </section>
        <section aria-labelledby="rec-h">
          <h2 id="rec-h" className="mb-2 text-sm font-semibold">
            Meeting timeline (most recent first)
          </h2>
          {recent.data?.items.length ? <MeetingTable rows={recent.data.items} caption="Recent meetings" /> : <p className="text-sm text-slate-600">No meetings yet.</p>}
        </section>
      </div>
    </>
  );
}
