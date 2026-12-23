import { useMemo, useState } from "react";
import { Link, useParams } from "react-router";
import { CheckCircle2, MessageSquare, XCircle } from "lucide-react";
import { api } from "../../lib/api";
import { lineDiff, diffStats } from "../../lib/diff";
import { fmtDate, fmtDateTime, label } from "../../lib/format";
import { useAction, useApi } from "../../lib/hooks";
import { can } from "../../lib/permissions";
import type { ChangeVersionOut, ReviewDetail } from "../../lib/types";
import { useSession } from "../../app/session";
import { DiffView, Markdown } from "../../components/domain";
import { TransitionBar } from "../../components/TransitionBar";
import { Badge, Button, Card, DefinitionList, ErrorState, LoadingBlock, Notice, PageHeader, RecordLink, StatusBadge, TabPanel, Tabs, TextArea } from "../../components/ui";
import { ChangeVersionView } from "../changes/ChangeVersionView";

/** Status of each reviewer in this round (pending / decision). */
export function reviewerRows(r: Pick<ReviewDetail, "assignments" | "decisions">) {
  return r.assignments.map((a) => {
    const d = r.decisions.find((x) => x.assignment_id === a.id);
    return { assignment: a, decision: d ?? null };
  });
}

export default function ReviewDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<ReviewDetail>(`/reviews/${id}`);
  const [view, setView] = useState<"content" | "changes">("content");
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const r = q.data;
  const open = ["requested", "in_review"].includes(r.status);
  const stale = !!r.target?.is_stale;
  const canCancel = open && !!viewer && (viewer.id === r.requester.id || viewer.role === "hse_manager");
  const cv = r.change_version as ChangeVersionOut | null | undefined;
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Reviews", to: "/app/reviews" }, { label: r.code }]}
        title={r.title}
        meta={
          <>
            <StatusBadge status={r.status} overdue={r.is_overdue} />
            <Badge tone="neutral">Round {r.round_number}</Badge>
            <span className="text-sm text-slate-600">Due {fmtDate(r.due_date)}</span>
            {r.awaiting_me ? <Badge tone="accent">Your decision needed</Badge> : null}
          </>
        }
        actions={
          <TransitionBar
            specs={canCancel ? [{ transition: "cancel", label: "Cancel review round", reason: "required", tone: "danger" }] : []}
            onSubmit={(p) => api.post(`/reviews/${r.id}/transitions`, { ...p, expected_version: r.version })}
          />
        }
      />
      {stale ? (
        <div className="mb-4">
          <Notice tone="danger" title="The target changed after this round was requested">
            Approvals recorded here apply only to the earlier content (hash {r.target_content_hash.slice(0, 10)}). The server rejects decisions on outdated content; a new round is needed.
          </Notice>
        </div>
      ) : null}
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {r.message ? (
            <Card title="Request message">
              <p className="whitespace-pre-line text-sm">{r.message}</p>
            </Card>
          ) : null}
          <Card
            title={
              r.target ? (
                <span>
                  Under review:{" "}
                  <Link to={r.target.link} className="text-teal-800 underline">
                    {r.target.label}
                  </Link>
                </span>
              ) : (
                "Under review"
              )
            }
          >
            {r.document_revision ? (
              <>
                {r.previous_effective ? (
                  <Tabs<"content" | "changes">
                    label="Review content view"
                    value={view}
                    onChange={setView}
                    tabs={[
                      { id: "content", label: `Proposed v${r.document_revision.version_label}` },
                      { id: "changes", label: `Changes vs published v${r.previous_effective.version_label}` },
                    ]}
                  />
                ) : null}
                <TabPanel id={view}>
                  {view === "changes" && r.previous_effective ? (
                    <RevisionDiff oldText={r.previous_effective.body_markdown} newText={r.document_revision.body_markdown} fromLabel={`v${r.previous_effective.version_label}`} toLabel={`v${r.document_revision.version_label}`} />
                  ) : (
                    <>
                      <p className="mb-2 text-sm text-slate-700">
                        <span className="font-medium">Change summary:</span> {r.document_revision.change_summary} · editor {r.document_revision.editor.display_name}
                      </p>
                      <div className="rounded-md border border-dashed border-slate-300 p-3">
                        <Markdown source={r.document_revision.body_markdown} />
                      </div>
                    </>
                  )}
                </TabPanel>
              </>
            ) : cv ? (
              <ChangeVersionView v={cv} />
            ) : (
              <p className="text-sm text-slate-600">Target content is not available.</p>
            )}
            <p className="mt-2 text-xs text-slate-500">Reviewing content hash {r.target_content_hash.slice(0, 12)}.</p>
          </Card>
          {r.awaiting_me && open ? <DecisionForm review={r} disabled={stale} /> : null}
          <Comments review={r} canComment={open && !!viewer && (r.assignments.some((a) => a.reviewer.id === viewer.id) || [r.requester.id, r.author.id].includes(viewer.id))} />
        </div>
        <div className="space-y-4">
          <Card title="Reviewers & decisions">
            <ul className="space-y-3">
              {reviewerRows(r).map(({ assignment: a, decision: d }) => (
                <li key={a.id} className="text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{a.reviewer.display_name}</span>
                    {d ? (
                      <Badge tone={d.decision === "approve" ? "success" : "warning"}>
                        {d.decision === "approve" ? <CheckCircle2 className="mr-1 h-3 w-3" aria-hidden /> : <XCircle className="mr-1 h-3 w-3" aria-hidden />}
                        {label(d.decision === "approve" ? "approved" : "changes_requested")}
                      </Badge>
                    ) : a.kind === "consulted" ? (
                      <Badge tone="muted">Consulted (non-blocking)</Badge>
                    ) : (
                      <Badge tone="neutral">Pending</Badge>
                    )}
                  </div>
                  <p className="text-xs text-slate-600">
                    {label(a.kind)} · {label(a.reviewer.role)}
                  </p>
                  {d ? (
                    <p className="mt-0.5 text-xs text-slate-700">
                      {fmtDateTime(d.decided_at)}
                      {d.comment ? ` — “${d.comment}”` : ""}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-slate-500">Required reviewers decide in parallel; the final approver (if any) decides only after all required approvals. Authors and requesters cannot approve their own submission.</p>
          </Card>
          <Card title="Round details">
            <DefinitionList
              columns={1}
              items={[
                ["Requested by", r.requester.display_name],
                ["Author", r.author.display_name],
                ["Requested", fmtDateTime(r.created_at)],
                ["Completed", fmtDateTime(r.completed_at)],
                ["Cancel reason", r.cancel_reason ?? "—"],
              ]}
            />
          </Card>
          {r.previous_rounds?.length ? (
            <Card title="Earlier rounds">
              <ul className="space-y-1 text-sm">
                {r.previous_rounds.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-2">
                    <RecordLink to={`/app/reviews/${p.id}`} code={p.code} title={`Round ${p.round_number}`} />
                    <StatusBadge status={p.status} />
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
        </div>
      </div>
    </>
  );
}

function RevisionDiff({ oldText, newText, fromLabel, toLabel }: { oldText: string; newText: string; fromLabel: string; toLabel: string }) {
  const lines = useMemo(() => lineDiff(oldText, newText), [oldText, newText]);
  const s = diffStats(lines);
  return (
    <>
      <p className="mb-2 text-sm text-slate-700">
        Proposed ({toLabel}) compared with the published version ({fromLabel}): <span className="text-teal-800">+{s.added}</span> / <span className="text-red-800">−{s.removed}</span> lines.
      </p>
      <DiffView lines={lines} fromLabel={fromLabel} toLabel={toLabel} />
    </>
  );
}

function DecisionForm({ review, disabled }: { review: ReviewDetail; disabled: boolean }) {
  const [decision, setDecision] = useState<"approve" | "request_changes">("approve");
  const [comment, setComment] = useState("");
  const [err, setErr] = useState("");
  const m = useAction(
    () => api.post(`/reviews/${review.id}/decisions`, { decision, comment, content_hash: review.target_content_hash, expected_version: review.version }),
    { success: decision === "approve" ? "Approval recorded" : "Changes requested — the author has been notified" },
  );
  return (
    <Card title={review.my_assignment_kind === "final_approver" ? "Your final approval decision" : "Your review decision"}>
      <fieldset disabled={disabled || m.isPending} className="space-y-3">
        <legend className="sr-only">Decision</legend>
        <div className="flex flex-wrap gap-4">
          <label className="flex items-center gap-2 text-sm">
            <input type="radio" name="decision" value="approve" checked={decision === "approve"} onChange={() => setDecision("approve")} />
            Approve this exact version
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="radio" name="decision" value="request_changes" checked={decision === "request_changes"} onChange={() => setDecision("request_changes")} />
            Request changes
          </label>
        </div>
        <TextArea
          label={decision === "request_changes" ? "What needs to change (required)" : "Comment (optional)"}
          required={decision === "request_changes"}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          error={err || undefined}
        />
        <div className="flex justify-end">
          <Button
            variant="primary"
            loading={m.isPending}
            onClick={() => {
              if (decision === "request_changes" && comment.trim().length < 3) {
                setErr("Explain what needs to change.");
                return;
              }
              setErr("");
              m.mutate(undefined);
            }}
          >
            Record decision
          </Button>
        </div>
      </fieldset>
    </Card>
  );
}

function Comments({ review, canComment }: { review: ReviewDetail; canComment: boolean }) {
  const { viewer } = useSession();
  const [body, setBody] = useState("");
  const m = useAction(() => api.post(`/reviews/${review.id}/comments`, { body }), { success: "Comment added", onSuccess: () => setBody("") });
  return (
    <Card title={<span className="inline-flex items-center gap-1.5"><MessageSquare className="h-4 w-4" aria-hidden /> Comments ({review.comments?.length ?? 0})</span>}>
      {review.comments?.length ? (
        <ol className="space-y-3">
          {review.comments.map((c) => (
            <li key={c.id} className="rounded-md bg-slate-50 p-3 text-sm">
              <p className="text-xs text-slate-600">
                <span className="font-medium text-slate-800">{c.author.display_name}</span> · {fmtDateTime(c.created_at)}
              </p>
              <p className="mt-1 whitespace-pre-line">{c.body}</p>
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-slate-600">No comments yet. Comments do not block approval.</p>
      )}
      {canComment && can(viewer, "reviews.view") ? (
        <div className="mt-3 space-y-2">
          <TextArea label="Add a comment" rows={2} value={body} onChange={(e) => setBody(e.target.value)} />
          <div className="flex justify-end">
            <Button size="sm" loading={m.isPending} disabled={body.trim().length < 1} onClick={() => m.mutate(undefined)}>
              Post comment
            </Button>
          </div>
        </div>
      ) : null}
    </Card>
  );
}
