import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { FilePlus2, GitCompare, Pencil, Printer } from "lucide-react";
import { api } from "../../lib/api";
import { addDays, fmtDate, fmtDateTime, label } from "../../lib/format";
import { useAction, useApi, usePage } from "../../lib/hooks";
import { can, revisionTransitions } from "../../lib/permissions";
import type { DiffOut, DocumentDetail, ReviewOut, RevisionOut, RevisionSummary } from "../../lib/types";
import { useMe, useSession } from "../../app/session";
import { ApprovalTrail, AuditTimeline, DiffView, signoff, trail, Markdown, MultiUserPicker, UserSelect } from "../../components/domain";
import { TransitionBar } from "../../components/TransitionBar";
import {
  Badge,
  Button,
  ButtonLink,
  Card,
  DataTable,
  DefinitionList,
  Dialog,
  EmptyState,
  ErrorState,
  LoadingBlock,
  Notice,
  PageHeader,
  RecordLink,
  Select,
  StatusBadge,
  TextArea,
  TextInput,
} from "../../components/ui";
import { FeedbackTable } from "./Feedback";
import { MarkdownEditor } from "./MarkdownEditor";

export default function DocumentDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<DocumentDetail>(`/documents/${id}`);
  const [newRev, setNewRev] = useState(false);
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  const revisions = d.revisions ?? [];
  const canRevise = can(viewer, "documents.create") && d.status !== "archived" && !d.open_revision;
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Documents", to: "/app/documents" }, { label: d.code }]}
        title={
          <>
            <span className="mr-2 font-mono text-base text-slate-500">{d.code}</span>
            {d.title}
          </>
        }
        meta={
          <>
            <StatusBadge status={d.status} />
            <Badge tone="neutral">{label(d.doc_type)}</Badge>
            {d.effective_revision ? <Badge tone="success">Effective v{d.effective_revision.version_label}</Badge> : <Badge tone="warning">No effective version yet</Badge>}
            {d.review_due_soon ? <Badge tone="warning">Review due soon</Badge> : null}
          </>
        }
        actions={
          <>
            {canRevise ? (
              <Button variant="primary" icon={<FilePlus2 className="h-4 w-4" aria-hidden />} onClick={() => setNewRev(true)}>
                Start new revision
              </Button>
            ) : null}
            <ButtonLink to={`/app/documents/${d.id}/print`} icon={<Printer className="h-4 w-4" aria-hidden />}>
              Print view
            </ButtonLink>
            <TransitionBar
              specs={can(viewer, "documents.archive") && d.status !== "archived" ? [{ transition: "archive", label: "Archive document", reason: "required", tone: "danger", help: "Archiving withdraws open revisions. Previous versions are retained and remain viewable." }] : []}
              onSubmit={(p) => api.post(`/documents/${d.id}/transitions`, { ...p, expected_version: d.version })}
            />
          </>
        }
      />
      {d.archive_reason ? (
        <div className="mb-4">
          <Notice tone="warning" title="Archived">
            {d.archive_reason}
          </Notice>
        </div>
      ) : null}
      <DocumentTrail doc={d} />
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {d.open_revision ? <OpenRevision doc={d} rev={d.open_revision} /> : null}
          <EffectiveContent doc={d} />
          <History doc={d} revisions={revisions} />
          <Compare doc={d} revisions={revisions} />
          <FeedbackTable documentId={d.id} revisions={revisions} />
          <DocReviews docId={d.id} />
        </div>
        <div className="space-y-4">
          <Card title="Document metadata">
            <DefinitionList
              columns={1}
              items={[
                ["Owner", d.owner.display_name],
                ["Department", d.department.name],
                ["Program", d.program ? <RecordLink to={`/app/programs/${d.program.id}`} code={d.program.code} title={d.program.name} /> : "—"],
                ["Classification", label(d.classification)],
                ["Review interval", `${d.review_interval_months} months`],
                ["Next review", fmtDate(d.next_review_date)],
                ["Manager sign-off required", d.requires_manager_signoff ? "Yes" : "No"],
              ]}
            />
          </Card>
          <AuditTimeline type="document" id={d.id} />
        </div>
      </div>
      <NewRevisionDialog open={newRev} onClose={() => setNewRev(false)} doc={d} />
    </>
  );
}

/** The trail follows the revision in progress, or the effective version when nothing is open. */
function DocumentTrail({ doc }: { doc: DocumentDetail }) {
  const rev = doc.open_revision ?? doc.effective_revision;
  const full = useApi<RevisionOut>(rev ? (doc.open_revision ? `/document-revisions/${rev.id}` : `/documents/${doc.id}/versions/${rev.revision_number}`) : null);
  const reviews = usePage<ReviewOut>("/reviews", { document_id: doc.id, page_size: 50 });
  if (!rev) return null;
  const round = (reviews.data?.items ?? []).filter((r) => r.document_revision_id === rev.id).sort((a, b) => b.round_number - a.round_number)[0];
  const steps = [
    { label: "Drafted", who: rev.editor.display_name, at: rev.created_at },
    { label: "Submitted", who: rev.submitted_at ? (round?.requester.display_name ?? rev.editor.display_name) : null, at: rev.submitted_at },
    { label: "Reviewed", ...signoff(round, "reviewers") },
    ...(doc.requires_manager_signoff ? [{ label: "Approved", ...signoff(round, "final") }] : [{ label: "Approved", who: rev.approved_at ? "All required reviewers" : null, at: rev.approved_at }]),
    { label: "Published", who: full.data?.published_by?.display_name, at: rev.published_at },
  ];
  return <ApprovalTrail title={`Approval trail for ${doc.code} version ${rev.version_label}`} steps={trail(steps, !!doc.open_revision)} />;
}

function EffectiveContent({ doc }: { doc: DocumentDetail }) {
  const eff = doc.effective_revision;
  const q = useApi<RevisionOut>(eff ? `/documents/${doc.id}/versions/${eff.revision_number}` : null);
  if (!eff) return <EmptyState title="No published version yet">The first revision becomes effective once it is reviewed, approved and published.</EmptyState>;
  return (
    <Card
      title={
        <span>
          Published content — v{eff.version_label} <span className="font-normal text-slate-600">(effective {fmtDate(eff.effective_date)})</span>
        </span>
      }
      actions={<Badge tone="success">Published · read-only</Badge>}
    >
      {q.isLoading ? <LoadingBlock /> : q.isError ? <ErrorState error={q.error} /> : q.data ? <Markdown source={q.data.body_markdown} /> : null}
    </Card>
  );
}

function OpenRevision({ doc, rev }: { doc: DocumentDetail; rev: RevisionSummary }) {
  const { viewer } = useSession();
  const me = useMe();
  const q = useApi<RevisionOut>(`/document-revisions/${rev.id}`);
  const [editing, setEditing] = useState(false);
  const [body, setBody] = useState("");
  const [summary, setSummary] = useState("");
  const [reviewers, setReviewers] = useState<string[]>([]);
  const [consulted, setConsulted] = useState<string[]>([]);
  const [finalApprover, setFinalApprover] = useState("");
  const [due, setDue] = useState(addDays(me.workspace.today, 7));
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (q.data) {
      setBody(q.data.body_markdown);
      setSummary(q.data.change_summary);
    }
  }, [q.data]);
  const save = useAction(() => api.patch(`/document-revisions/${rev.id}`, { expected_version: q.data?.version ?? rev.version, body_markdown: body, change_summary: summary }), {
    success: "Draft saved — any earlier approvals for different content no longer apply",
    onSuccess: () => setEditing(false),
  });
  const canEdit = viewer?.id === rev.editor.id && ["draft", "changes_requested"].includes(rev.status);
  const specs = revisionTransitions(viewer, doc, rev);
  return (
    <Card
      title={
        <span>
          Proposed revision v{rev.version_label} <span className="font-normal text-slate-600">· editor {rev.editor.display_name}</span>
        </span>
      }
      actions={<StatusBadge status={rev.status} />}
      className="border-teal-300"
    >
      <Notice tone="info">This is a proposed (unpublished) revision. The published version above remains effective until this revision is approved and published.</Notice>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {canEdit && !editing ? (
          <Button icon={<Pencil className="h-4 w-4" aria-hidden />} onClick={() => setEditing(true)}>
            Edit draft
          </Button>
        ) : null}
        <TransitionBar
          specs={specs}
          onSubmit={(p) => api.post(`/document-revisions/${rev.id}/transitions`, { ...p, expected_version: q.data?.version ?? rev.version })}
          extraFields={(t) =>
            t === "submit" ? (
              <div className="space-y-3">
                <MultiUserPicker legend="Required reviewers" value={reviewers} onChange={setReviewers} excludeIds={[rev.editor.id]} roles={["stakeholder_reviewer", "hse_coordinator", "hse_manager", "program_owner"]} hint="Each required reviewer must approve this exact content. The editor cannot review their own revision." />
                <MultiUserPicker legend="Consulted (optional, non-blocking)" value={consulted} onChange={setConsulted} excludeIds={[rev.editor.id, ...reviewers]} />
                {doc.requires_manager_signoff ? (
                  <UserSelect label="HSE manager final approver" required value={finalApprover} onChange={setFinalApprover} roles={["hse_manager"]} excludeIds={[rev.editor.id]} hint="Signs off after all required reviewers approve." />
                ) : null}
                <TextInput label="Review due date" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
                <TextArea label="Message to reviewers (optional)" rows={2} value={message} onChange={(e) => setMessage(e.target.value)} />
              </div>
            ) : null
          }
          buildExtra={(t) => {
            if (t !== "submit") return null;
            if (reviewers.length === 0) return "Choose at least one required reviewer.";
            if (doc.requires_manager_signoff && !finalApprover) return "Choose an HSE manager final approver.";
            return { reviewer_ids: reviewers, consulted_ids: consulted, final_approver_id: finalApprover || null, due_date: due, message };
          }}
        />
        <ButtonLink to={`/app/documents/${doc.id}/versions/${rev.revision_number}`}>Open full view</ButtonLink>
      </div>
      <div className="mt-4">
        {q.isLoading ? (
          <LoadingBlock />
        ) : q.isError ? (
          <ErrorState error={q.error} />
        ) : editing ? (
          <div className="space-y-3">
            <TextInput label="Change summary" value={summary} onChange={(e) => setSummary(e.target.value)} />
            <MarkdownEditor label="Revision text (Markdown)" value={body} onChange={setBody} />
            <div className="flex justify-end gap-2">
              <Button
                onClick={() => {
                  setEditing(false);
                  setBody(q.data?.body_markdown ?? "");
                  setSummary(q.data?.change_summary ?? "");
                }}
              >
                Cancel
              </Button>
              <Button variant="primary" loading={save.isPending} onClick={() => save.mutate(undefined)}>
                Save draft
              </Button>
            </div>
          </div>
        ) : (
          <>
            <p className="mb-2 text-sm text-slate-700">
              <span className="font-medium">Change summary:</span> {q.data?.change_summary}
            </p>
            <div className="rounded-md border border-dashed border-slate-300 p-3">
              <Markdown source={q.data?.body_markdown ?? ""} />
            </div>
            <p className="mt-2 text-xs text-slate-500">Content hash {q.data?.content_hash.slice(0, 12)} · approvals are tied to this exact content.</p>
          </>
        )}
      </div>
    </Card>
  );
}

function NewRevisionDialog({ open, onClose, doc }: { open: boolean; onClose: () => void; doc: DocumentDetail }) {
  const [summary, setSummary] = useState("");
  const [err, setErr] = useState("");
  const m = useAction((s: string) => api.post<RevisionOut>(`/documents/${doc.id}/revisions`, { change_summary: s }), {
    success: "Draft revision created from the current published text",
    onSuccess: () => {
      onClose();
      setSummary("");
    },
  });
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Start a new revision of ${doc.code}`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            loading={m.isPending}
            onClick={() => {
              if (summary.trim().length < 3) {
                setErr("Describe what will change (at least 3 characters).");
                return;
              }
              setErr("");
              m.mutate(summary.trim());
            }}
          >
            Create draft
          </Button>
        </>
      }
    >
      <p className="mb-3 text-sm text-slate-700">The draft starts as a copy of the current published text. You will be its editor; someone else must review and approve it.</p>
      <TextArea label="Change summary" required value={summary} onChange={(e) => setSummary(e.target.value)} error={err || undefined} />
    </Dialog>
  );
}

function History({ doc, revisions }: { doc: DocumentDetail; revisions: RevisionSummary[] }) {
  return (
    <section aria-labelledby="hist-h">
      <h2 id="hist-h" className="mb-2 text-sm font-semibold">
        Revision history
      </h2>
      {revisions.length === 0 ? (
        <EmptyState title="No revisions" />
      ) : (
        <DataTable
          caption="Revision history"
          rows={[...revisions].sort((a, b) => b.revision_number - a.revision_number)}
          rowKey={(r) => r.id}
          columns={[
            {
              header: "Version",
              cell: (r) => (
                <Link to={`/app/documents/${doc.id}/versions/${r.revision_number}`} className="font-medium text-teal-800 hover:underline">
                  v{r.version_label}
                </Link>
              ),
            },
            { header: "Status", cell: (r) => <StatusBadge status={r.status} /> },
            { header: "Change summary", cell: (r) => r.change_summary },
            { header: "Editor", cell: (r) => r.editor.display_name, hideSm: true },
            { header: "Approved", cell: (r) => fmtDateTime(r.approved_at), hideSm: true },
            { header: "Effective", cell: (r) => fmtDate(r.effective_date) },
            { header: "Superseded", cell: (r) => fmtDateTime(r.superseded_at), hideSm: true },
          ]}
        />
      )}
    </section>
  );
}

export function Compare({ doc, revisions }: { doc: DocumentDetail; revisions: RevisionSummary[] }) {
  const sorted = [...revisions].sort((a, b) => a.revision_number - b.revision_number);
  const eff = doc.effective_revision?.revision_number;
  const latest = sorted.at(-1)?.revision_number;
  const [from, setFrom] = useState(String(eff && latest && eff !== latest ? eff : (sorted.at(-2)?.revision_number ?? "")));
  const [to, setTo] = useState(String(latest ?? ""));
  const q = useApi<DiffOut>(from && to && from !== to ? `/documents/${doc.id}/diff` : null, { from_version: from, to_version: to });
  if (sorted.length < 2) return null;
  const opts = sorted.map((r) => ({ value: String(r.revision_number), label: `v${r.version_label} — ${label(r.status)}` }));
  return (
    <Card title={<span className="inline-flex items-center gap-1.5"><GitCompare className="h-4 w-4" aria-hidden /> Compare versions</span>}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Select label="From (older)" value={from} onChange={(e) => setFrom(e.target.value)} options={opts} />
        <Select label="To (newer)" value={to} onChange={(e) => setTo(e.target.value)} options={opts} />
      </div>
      <div className="mt-3">
        {from === to ? (
          <p className="text-sm text-slate-600">Choose two different versions.</p>
        ) : q.isLoading ? (
          <LoadingBlock />
        ) : q.isError ? (
          <ErrorState error={q.error} />
        ) : q.data ? (
          <>
            <p className="mb-2 text-sm text-slate-700">
              v{q.data.from_version} <StatusBadge status={q.data.from_status} /> → v{q.data.to_version} <StatusBadge status={q.data.to_status} /> ·{" "}
              <span className="text-teal-800">+{q.data.added} added</span>, <span className="text-red-800">−{q.data.removed} removed</span>
            </p>
            <p className="mb-2 text-xs text-slate-600">
              {["effective", "superseded", "archived"].includes(q.data.to_status) ? "Both sides are published versions." : "The newer side is a proposed revision, not the published text."}
            </p>
            <DiffView lines={q.data.lines} fromLabel={`v${q.data.from_version}`} toLabel={`v${q.data.to_version}`} />
          </>
        ) : null}
      </div>
    </Card>
  );
}

function DocReviews({ docId }: { docId: string }) {
  const q = usePage<ReviewOut>("/reviews", { document_id: docId, page_size: 50 });
  if (q.isError) return null;
  const rows = q.data?.items ?? [];
  return (
    <section aria-labelledby="rev-h">
      <h2 id="rev-h" className="mb-2 text-sm font-semibold">
        Review rounds
      </h2>
      {q.isLoading ? (
        <LoadingBlock rows={2} />
      ) : rows.length === 0 ? (
        <p className="text-sm text-slate-600">No review rounds yet.</p>
      ) : (
        <DataTable
          caption="Review rounds for this document"
          rows={rows}
          rowKey={(r) => r.id}
          columns={[
            { header: "Review", cell: (r) => <RecordLink to={`/app/reviews/${r.id}`} code={r.code} title={`Round ${r.round_number}`} /> },
            { header: "Requested by", cell: (r) => r.requester.display_name, hideSm: true },
            { header: "Due", cell: (r) => fmtDate(r.due_date) },
            { header: "Status", cell: (r) => <StatusBadge status={r.status} overdue={r.is_overdue} /> },
            { header: "Decisions", cell: (r) => `${r.decisions.length} of ${r.assignments.filter((a) => a.kind !== "consulted").length}` },
          ]}
        />
      )}
    </section>
  );
}
