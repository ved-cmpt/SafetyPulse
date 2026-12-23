import { useParams } from "react-router";
import { Printer } from "lucide-react";
import { fmtDate, fmtDateTime } from "../../lib/format";
import { useApi } from "../../lib/hooks";
import type { DocumentDetail, RevisionOut } from "../../lib/types";
import { Markdown } from "../../components/domain";
import { ButtonLink, Card, DefinitionList, ErrorState, LoadingBlock, Notice, PageHeader, StatusBadge } from "../../components/ui";

export const PUBLISHED = ["effective", "superseded", "archived"];

export default function DocumentVersionPage() {
  const { id = "", version = "" } = useParams();
  const doc = useApi<DocumentDetail>(`/documents/${id}`);
  const rev = useApi<RevisionOut>(`/documents/${id}/versions/${version}`);
  if (doc.isLoading || rev.isLoading) return <LoadingBlock rows={8} />;
  if (doc.isError || !doc.data) return <ErrorState error={doc.error} />;
  if (rev.isError || !rev.data) return <ErrorState error={rev.error} />;
  const d = doc.data;
  const r = rev.data;
  const published = PUBLISHED.includes(r.status);
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Documents", to: "/app/documents" }, { label: d.code, to: `/app/documents/${d.id}` }, { label: `v${r.version_label}` }]}
        title={`${d.title} — v${r.version_label}`}
        meta={
          <>
            <StatusBadge status={r.status} />
            <span className="text-sm text-slate-600">{published ? "Published version (read-only)" : "Proposed revision (not published)"}</span>
          </>
        }
        actions={<ButtonLink to={`/app/documents/${d.id}/print?version=${r.revision_number}`} icon={<Printer className="h-4 w-4" aria-hidden />}>Print view</ButtonLink>}
      />
      {r.status === "superseded" ? (
        <div className="mb-4">
          <Notice tone="warning">This version was superseded on {fmtDateTime(r.superseded_at)}. It is kept for history and must not be used as the current procedure.</Notice>
        </div>
      ) : null}
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Content">
          <Markdown source={r.body_markdown} />
        </Card>
        <Card title="Revision record">
          <DefinitionList
            columns={1}
            items={[
              ["Revision number", r.revision_number],
              ["Change summary", r.change_summary],
              ["Editor", r.editor.display_name],
              ["Submitted", fmtDateTime(r.submitted_at)],
              ["Approved", fmtDateTime(r.approved_at)],
              ["Published by", r.published_by?.display_name ?? "—"],
              ["Effective date", fmtDate(r.effective_date)],
              ["Superseded", fmtDateTime(r.superseded_at)],
              ["Withdrawn reason", r.withdrawn_reason ?? "—"],
              ["Content hash", <span className="font-mono text-xs">{r.content_hash.slice(0, 16)}</span>],
            ]}
          />
        </Card>
      </div>
    </>
  );
}
