import { Link } from "react-router";
import { CheckCheck } from "lucide-react";
import { api } from "../../lib/api";
import { fmtDateTime, label } from "../../lib/format";
import { useAction, usePage, useUrlFilters } from "../../lib/hooks";
import type { NotificationOut } from "../../lib/types";
import { Badge, Button, cx, EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination, Tabs } from "../../components/ui";

const KEYS = ["unread"] as const;

export default function NotificationsPage() {
  const f = useUrlFilters(KEYS);
  const q = usePage<NotificationOut>("/notifications", { unread: f.values.unread === "true" ? true : undefined, page: f.page, page_size: 25 });
  const readAll = useAction(() => api.post<{ updated: number }>("/notifications/read-all"), { success: (r) => `${r.updated} notifications marked as read` });
  const readOne = useAction((id: string) => api.post(`/notifications/${id}/read`), { silent: true });
  return (
    <>
      <PageHeader
        title="Notifications"
        subtitle="In-app notifications for the current persona. No email is sent in this demo."
        actions={
          <Button icon={<CheckCheck className="h-4 w-4" aria-hidden />} loading={readAll.isPending} onClick={() => readAll.mutate(undefined)}>
            Mark all as read
          </Button>
        }
      />
      <Tabs<"all" | "unread">
        label="Notification filter"
        value={f.values.unread === "true" ? "unread" : "all"}
        onChange={(v) => f.set("unread", v === "unread" ? "true" : "")}
        tabs={[
          { id: "all", label: "All" },
          { id: "unread", label: "Unread" },
        ]}
      />
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="You're all caught up">New review requests, reminders and decisions for this persona will appear here.</EmptyState>
      ) : (
        <>
          <ul className="divide-y divide-slate-200 overflow-hidden rounded-lg border border-slate-200 bg-white">
            {q.data.items.map((n) => (
              <li key={n.id} className={cx("flex flex-col gap-1 p-3 sm:flex-row sm:items-start sm:justify-between", !n.read_at && "bg-teal-50/50")}>
                <div className="min-w-0">
                  <p className="flex flex-wrap items-center gap-2 text-sm">
                    {!n.read_at ? <Badge tone="accent">Unread</Badge> : null}
                    <Badge tone={n.priority === "high" || n.priority === "critical" ? "warning" : "neutral"}>{label(n.event_type)}</Badge>
                    <Link to={n.link} onClick={() => !n.read_at && readOne.mutate(n.id)} className="font-medium text-teal-900 hover:underline">
                      {n.title}
                    </Link>
                  </p>
                  {n.body ? <p className="mt-0.5 text-sm text-slate-700">{n.body}</p> : null}
                  <p className="text-xs text-slate-500">{fmtDateTime(n.created_at)}</p>
                </div>
                {!n.read_at ? (
                  <Button size="sm" variant="ghost" onClick={() => readOne.mutate(n.id)}>
                    Mark read
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}
