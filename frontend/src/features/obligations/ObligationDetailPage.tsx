import { useParams } from "react-router";
import { Pencil } from "lucide-react";
import { fmtDate, label } from "../../lib/format";
import { useApi, usePage } from "../../lib/hooks";
import type { ObligationOut, OccurrenceOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { AuditTimeline } from "../../components/domain";
import { Badge, ButtonLink, Card, DefinitionList, EmptyState, ErrorState, LoadingBlock, Notice, PageHeader, RecordLink, StatusBadge } from "../../components/ui";
import { OccurrenceTable } from "./ObligationsPage";

export default function ObligationDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<ObligationOut>(`/obligations/${id}`);
  const occ = usePage<OccurrenceOut>("/obligation-occurrences", { obligation_id: id, page_size: 100, sort: "-due_date" });
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const o = q.data;
  const canEdit = !!viewer && (viewer.capabilities.includes("obligations.manage") || o.owner.id === viewer.id);
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Obligations", to: "/app/obligations" }, { label: o.code }]}
        title={
          <>
            <span className="mr-2 font-mono text-base text-slate-500">{o.code}</span>
            {o.title}
          </>
        }
        meta={
          <>
            <Badge tone={o.is_active ? "success" : "muted"}>{o.is_active ? "Active" : "Inactive"}</Badge>
            <StatusBadge status={o.priority} />
            <Badge tone="neutral">{label(o.source_type)}</Badge>
          </>
        }
        actions={canEdit ? <ButtonLink to={`/app/obligations/${o.id}/edit`} icon={<Pencil className="h-4 w-4" aria-hidden />}>Edit</ButtonLink> : null}
      />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card title="Obligation details">
            <DefinitionList
              items={[
                ["Program", <RecordLink to={`/app/programs/${o.program.id}`} code={o.program.code} title={o.program.name} />],
                ["Department", o.department.name],
                ["Owner", o.owner.display_name],
                ["Evidence reviewer", o.reviewer.display_name],
                ["Recurrence", o.recurrence === "custom" ? `Every ${o.custom_interval_months} months` : label(o.recurrence)],
                ["First due", fmtDate(o.first_due_date)],
                ["Next due", fmtDate(o.next_due_date)],
                ["Source reference", o.source_reference || "—"],
              ]}
            />
            {o.description ? <p className="mt-4 whitespace-pre-line text-sm">{o.description}</p> : null}
            <div className="mt-4">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500">Required evidence</p>
              <p className="mt-0.5 whitespace-pre-line text-sm">{o.required_evidence || "—"}</p>
            </div>
          </Card>
          <Notice tone="info">This is a fictional internal requirement used for demonstration. Accepting evidence records an internal review decision only and does not establish legal compliance.</Notice>
          <section aria-labelledby="occ-h">
            <h2 id="occ-h" className="mb-2 text-sm font-semibold">
              Occurrences ({occ.data?.total ?? 0})
            </h2>
            {occ.isLoading ? <LoadingBlock /> : occ.isError ? <ErrorState error={occ.error} /> : occ.data?.items.length ? <OccurrenceTable rows={occ.data.items} caption="Occurrences of this obligation" /> : <EmptyState title="No occurrences generated yet" />}
          </section>
        </div>
        <AuditTimeline type="obligation" id={o.id} />
      </div>
    </>
  );
}
