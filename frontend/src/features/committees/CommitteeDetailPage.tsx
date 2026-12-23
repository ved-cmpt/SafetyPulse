import { Link, useParams } from "react-router";
import { Pencil, Plus } from "lucide-react";
import { label } from "../../lib/format";
import { useApi, usePage } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { ActionOut, CommitteeOut, MeetingOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { ButtonLink, Card, DefinitionList, EmptyState, ErrorState, LoadingBlock, PageHeader, StatusBadge } from "../../components/ui";
import { MeetingTable } from "./CommitteesPage";
import { ActionTable } from "../actions/ActionsPage";

export default function CommitteeDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<CommitteeOut>(`/committees/${id}`);
  const meetings = usePage<MeetingOut>("/meetings", { committee_id: id, sort: "-scheduled_start", page_size: 50 });
  const meetingIds = new Set((meetings.data?.items ?? []).map((m) => m.id));
  const followups = usePage<ActionOut>("/actions", { source_type: "meeting_decision", status: "open_all", page_size: 100 });
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const c = q.data;
  const committeeActions = (followups.data?.items ?? []).filter((a) => a.source?.link && [...meetingIds].some((mid) => a.source?.link.includes(mid)));
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Committees", to: "/app/committees" }, { label: c.code }]}
        title={c.name}
        meta={
          <>
            <StatusBadge status={c.status} />
            <span className="text-sm text-slate-600">{label(c.meeting_frequency)} meetings</span>
          </>
        }
        actions={
          <>
            {can(viewer, "committees.manage") ? <ButtonLink to={`/app/committees/${c.id}/edit`} icon={<Pencil className="h-4 w-4" aria-hidden />}>Edit</ButtonLink> : null}
            {can(viewer, "meetings.manage") ? <ButtonLink to={`/app/meetings/new?committee_id=${c.id}`} variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />}>Schedule meeting</ButtonLink> : null}
          </>
        }
      />
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card title="Purpose">
            <p className="whitespace-pre-line text-sm">{c.purpose || "—"}</p>
          </Card>
          <section aria-labelledby="m-h">
            <h2 id="m-h" className="mb-2 text-sm font-semibold">
              Meetings ({meetings.data?.total ?? 0})
            </h2>
            {meetings.isLoading ? <LoadingBlock /> : meetings.data?.items.length ? <MeetingTable rows={meetings.data.items} caption="Committee meetings" /> : <EmptyState title="No meetings scheduled" />}
          </section>
          <section aria-labelledby="a-h">
            <h2 id="a-h" className="mb-2 text-sm font-semibold">
              Open follow-up actions from decisions
            </h2>
            {committeeActions.length ? <ActionTable rows={committeeActions} caption="Open committee follow-up actions" /> : <p className="text-sm text-slate-600">No open follow-up actions.</p>}
          </section>
        </div>
        <div className="space-y-4">
          <Card title="Committee">
            <DefinitionList
              columns={1}
              items={[
                ["Department", c.department.name],
                ["Chair", c.chair.display_name],
                ["Coordinator", c.coordinator.display_name],
                ["Related programs", c.programs?.length ? c.programs.map((p) => <Link key={p.id} to={`/app/programs/${p.id}`} className="mr-2 text-teal-800 underline">{p.code}</Link>) : "—"],
              ]}
            />
          </Card>
          <Card title={`Members (${c.members.length})`}>
            <ul className="space-y-1 text-sm">
              {c.members.map((m) => (
                <li key={m.id} className="flex justify-between gap-2">
                  <span>{m.user.display_name}</span>
                  <span className="text-xs text-slate-600">{label(m.member_role)}</span>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}
