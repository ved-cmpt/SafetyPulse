import { Plus } from "lucide-react";
import { fmtDate, label } from "../../lib/format";
import { enumOptions, optionsFrom, useDepartments, usePage, useProgramOptions, useUrlFilters, useUsers } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { DocumentOut } from "../../lib/types";
import { useSession } from "../../app/session";
import { FilterBar } from "../../components/domain";
import { Badge, ButtonLink, DataTable, EmptyState, ErrorState, LoadingBlock, PageHeader, Pagination, RecordLink, Select, StatusBadge, TextInput } from "../../components/ui";

export const DOC_TYPES = ["policy", "procedure", "guideline", "checklist", "form", "training_reference"] as const;
const REVISION_STATUSES = ["draft", "in_review", "changes_requested", "approved"];
const KEYS = ["q", "status", "doc_type", "department_id", "program_id", "owner_id", "review_due", "revision_status"] as const;

export default function DocumentsPage() {
  const { viewer } = useSession();
  const f = useUrlFilters(KEYS);
  const depts = useDepartments();
  const programs = useProgramOptions();
  const users = useUsers();
  const q = usePage<DocumentOut>("/documents", { ...f.values, page: f.page, page_size: 25 });
  return (
    <>
      <PageHeader
        title="Controlled documents"
        subtitle="Policies, procedures and guidance with immutable published revisions. Sample text is fictional and not for workplace use."
        actions={can(viewer, "documents.create") ? <ButtonLink to="/app/documents/new" variant="primary" icon={<Plus className="h-4 w-4" aria-hidden />}>New document</ButtonLink> : null}
      />
      <FilterBar onClear={f.clear} active={KEYS.some((k) => f.values[k])}>
        <TextInput label="Keyword" type="search" value={f.values.q} onChange={(e) => f.set("q", e.target.value)} placeholder="Code or title" />
        <Select label="Type" value={f.values.doc_type} onChange={(e) => f.set("doc_type", e.target.value)} options={enumOptions(DOC_TYPES, label)} placeholder="Any type" />
        <Select label="Document status" value={f.values.status} onChange={(e) => f.set("status", e.target.value)} options={enumOptions(["draft", "effective", "archived"], label)} placeholder="Any status" />
        <Select label="Open revision" value={f.values.revision_status} onChange={(e) => f.set("revision_status", e.target.value)} options={enumOptions(REVISION_STATUSES, label)} placeholder="Any" />
        <Select label="Department" value={f.values.department_id} onChange={(e) => f.set("department_id", e.target.value)} options={optionsFrom(depts.data, (d) => d.name)} placeholder="All in scope" />
        <Select label="Program" value={f.values.program_id} onChange={(e) => f.set("program_id", e.target.value)} options={optionsFrom(programs.data?.items, (p) => `${p.code} ${p.name}`)} placeholder="All programs" />
        <Select label="Owner" value={f.values.owner_id} onChange={(e) => f.set("owner_id", e.target.value)} options={optionsFrom(users.data, (u) => u.display_name)} placeholder="Any owner" />
        <Select
          label="Review due"
          value={f.values.review_due}
          onChange={(e) => f.set("review_due", e.target.value)}
          options={[
            { value: "0", label: "Overdue" },
            { value: "30", label: "Within 30 days (or overdue)" },
            { value: "90", label: "Within 90 days (or overdue)" },
          ]}
          placeholder="Any date"
        />
      </FilterBar>
      {q.isLoading ? (
        <LoadingBlock />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.items.length ? (
        <EmptyState title="No documents match these filters" />
      ) : (
        <>
          <DataTable
            caption="Controlled documents"
            rows={q.data.items}
            rowKey={(d) => d.id}
            columns={[
              { header: "Document", cell: (d) => <RecordLink to={`/app/documents/${d.id}`} code={d.code} title={d.title} /> },
              { header: "Type", cell: (d) => label(d.doc_type), hideSm: true },
              { header: "Owner", cell: (d) => d.owner.display_name, hideSm: true },
              { header: "Status", cell: (d) => <StatusBadge status={d.status} /> },
              { header: "Effective", cell: (d) => (d.effective_revision ? `v${d.effective_revision.version_label} · ${fmtDate(d.effective_revision.effective_date)}` : "—") },
              { header: "Open revision", cell: (d) => (d.open_revision ? <span className="inline-flex flex-wrap items-center gap-1">v{d.open_revision.version_label} <StatusBadge status={d.open_revision.status} /></span> : "—"), hideSm: true },
              {
                header: "Next review",
                cell: (d) => (
                  <span>
                    {fmtDate(d.next_review_date)} {d.review_due_soon ? <Badge tone="warning">due soon</Badge> : null}
                  </span>
                ),
              },
            ]}
          />
          <Pagination page={q.data.page} pageSize={q.data.page_size} total={q.data.total} onPage={(p) => f.set("page", String(p))} />
        </>
      )}
    </>
  );
}
