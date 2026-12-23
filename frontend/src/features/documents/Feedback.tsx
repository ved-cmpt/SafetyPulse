import { useState } from "react";
import { MessageSquarePlus } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { fmtDate, label } from "../../lib/format";
import { enumOptions, useAction, useApi } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { FeedbackOut, RevisionSummary } from "../../lib/types";
import { useSession } from "../../app/session";
import { Button, Card, Dialog, ErrorState, LoadingBlock, Select, StatusBadge, TextArea, TextInput } from "../../components/ui";

/** Comments on one exact revision, with the answer and the section that changed because of it. */
export function FeedbackTable({ documentId, revisions = [], title = "Stakeholder feedback" }: { documentId: string; revisions?: RevisionSummary[]; title?: string }) {
  const { viewer } = useSession();
  const q = useApi<FeedbackOut[]>(viewer?.role === "viewer" ? null : `/documents/${documentId}/feedback`);
  const [answering, setAnswering] = useState<FeedbackOut | null>(null);
  const [adding, setAdding] = useState(false);
  if (viewer?.role === "viewer") return null;
  const open = revisions.find((r) => ["draft", "in_review", "changes_requested"].includes(r.status));
  const mayAnswer = (f: FeedbackOut) => {
    const editor = revisions.find((r) => r.id === f.revision_id)?.editor.id;
    return !!viewer && f.reviewer.id !== viewer.id && (editor === viewer.id || ["hse_coordinator", "hse_manager"].includes(viewer.role));
  };
  return (
    <Card
      title={title}
      actions={
        open && can(viewer, "reviews.decide") ? (
          <Button size="sm" icon={<MessageSquarePlus className="h-4 w-4" aria-hidden />} onClick={() => setAdding(true)}>
            Comment on {open.version_label}
          </Button>
        ) : null
      }
      bodyClassName="p-0"
    >
      {q.isLoading ? (
        <div className="p-4">
          <LoadingBlock rows={3} />
        </div>
      ) : q.isError ? (
        <div className="p-4">
          <ErrorState error={q.error} onRetry={() => q.refetch()} />
        </div>
      ) : !q.data?.length ? (
        <p className="p-4 text-sm text-slate-600">No comments on the revisions you can read.</p>
      ) : (
        <ul className="divide-y divide-slate-200">
          {q.data.map((f) => (
            <li key={f.id} className="grid gap-x-6 gap-y-2 px-4 py-3 text-sm md:grid-cols-2">
              <div>
                <p className="text-xs text-slate-600">
                  {f.reviewer_role}, on revision {f.revision_label}
                </p>
                <p className="mt-1">{f.comment}</p>
              </div>
              <div>
                <p className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                  <span>{f.responded_by ? `${f.responded_by.display_name}, ${fmtDate(f.responded_at)}` : "No answer yet"}</span>
                  <StatusBadge status={f.disposition} />
                </p>
                {f.response ? <p className="mt-1">{f.response}</p> : null}
                {f.resulting_section ? (
                  <p className="mt-1 text-xs text-slate-600">
                    Result: section {f.resulting_section}
                    {f.resolved_revision_label ? `, revision ${f.resolved_revision_label}` : ""}
                  </p>
                ) : null}
                {f.disposition === "open" && mayAnswer(f) ? (
                  <Button size="sm" className="mt-2" onClick={() => setAnswering(f)}>
                    Answer
                  </Button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
      <p className="border-t border-slate-200 px-4 py-2 text-xs text-slate-600">Simulated comments from fictional reviewers.</p>
      {answering ? <AnswerDialog item={answering} revisions={revisions} onClose={() => setAnswering(null)} /> : null}
      {adding && open ? <CommentDialog revision={open} onClose={() => setAdding(false)} /> : null}
    </Card>
  );
}

function CommentDialog({ revision, onClose }: { revision: RevisionSummary; onClose: () => void }) {
  const [comment, setComment] = useState("");
  const m = useAction(() => api.post(`/document-revisions/${revision.id}/feedback`, { comment }), { success: "Comment added", onSuccess: onClose });
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Comment on revision ${revision.version_label}`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={m.isPending} disabled={comment.trim().length < 3} onClick={() => m.mutate(undefined)}>
            Add comment
          </Button>
        </>
      }
    >
      <TextArea label="Comment" required value={comment} onChange={(e) => setComment(e.target.value)} hint="The comment stays with this revision, even after a newer one replaces it." />
    </Dialog>
  );
}

function AnswerDialog({ item, revisions, onClose }: { item: FeedbackOut; revisions: RevisionSummary[]; onClose: () => void }) {
  const [response, setResponse] = useState("");
  const [disposition, setDisposition] = useState("accepted");
  const [section, setSection] = useState("");
  const [resolved, setResolved] = useState("");
  const m = useAction(
    () => api.patch(`/feedback/${item.id}`, { expected_version: item.version, response, disposition, resulting_section: section, resolved_revision_id: resolved || null }),
    { success: "Answer recorded", onSuccess: onClose },
  );
  const fe = m.error instanceof ApiError ? m.error.fieldErrors : {};
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Answer ${item.reviewer.display_name}`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={m.isPending} disabled={response.trim().length < 3} onClick={() => m.mutate(undefined)}>
            Record answer
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="border-l-2 border-rule pl-3 text-sm text-slate-700">{item.comment}</p>
        <TextArea label="Response" required value={response} onChange={(e) => setResponse(e.target.value)} error={fe.response} />
        <Select label="Outcome" value={disposition} onChange={(e) => setDisposition(e.target.value)} options={enumOptions(["accepted", "accepted_in_part", "declined"], label)} />
        <TextInput label="Section changed" value={section} onChange={(e) => setSection(e.target.value)} />
        <Select label="Revision that holds the change" value={resolved} onChange={(e) => setResolved(e.target.value)} options={revisions.map((r) => ({ value: r.id, label: `Revision ${r.version_label}` }))} placeholder="Not changed" />
      </div>
    </Dialog>
  );
}
