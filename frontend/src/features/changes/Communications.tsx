import { useState } from "react";
import { Pencil } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { fmtDateTime } from "../../lib/format";
import { useAction, useApi } from "../../lib/hooks";
import type { CommunicationOut } from "../../lib/types";
import { Button, Card, Dialog, ErrorState, LoadingBlock, TextArea, TextInput } from "../../components/ui";

const AUDIENCES = [
  ["supervisors", "Announcement for supervisors"],
  ["workers", "Briefing for workers"],
] as const;

export function Communications({ changeId, canEdit }: { changeId: string; canEdit: boolean }) {
  const q = useApi<CommunicationOut[]>(`/changes/${changeId}/communications`);
  const [editing, setEditing] = useState<string | null>(null);
  if (q.isLoading) return <LoadingBlock />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-700">Drafts for review. SafetyPulse does not send messages.</p>
      {AUDIENCES.map(([key, title]) => {
        const row = q.data?.find((c) => c.audience === key);
        return (
          <Card
            key={key}
            title={title}
            actions={
              canEdit ? (
                <Button size="sm" icon={<Pencil className="h-4 w-4" aria-hidden />} onClick={() => setEditing(key)}>
                  {row ? "Edit" : "Write"} draft
                </Button>
              ) : null
            }
          >
            {row ? (
              <>
                <p className="text-sm font-medium">{row.subject}</p>
                <p className="mt-2 max-w-prose whitespace-pre-line text-sm">{row.body}</p>
                <p className="mt-3 text-xs text-slate-600">
                  Draft {row.version}, updated by {row.updated_by.display_name}, {fmtDateTime(row.updated_at)}
                </p>
              </>
            ) : (
              <p className="text-sm text-slate-600">No draft yet.</p>
            )}
            {editing === key ? <EditDialog changeId={changeId} audience={key} title={title} row={row} onClose={() => setEditing(null)} /> : null}
          </Card>
        );
      })}
    </div>
  );
}

function EditDialog({ changeId, audience, title, row, onClose }: { changeId: string; audience: string; title: string; row?: CommunicationOut; onClose: () => void }) {
  const [subject, setSubject] = useState(row?.subject ?? "");
  const [body, setBody] = useState(row?.body ?? "");
  const m = useAction(() => api.put(`/changes/${changeId}/communications/${audience}`, { expected_version: row?.version ?? null, subject, body }), { success: "Draft saved", onSuccess: onClose });
  const fe = m.error instanceof ApiError ? m.error.fieldErrors : {};
  return (
    <Dialog
      open
      wide
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={m.isPending} disabled={subject.trim().length < 3 || body.trim().length < 3} onClick={() => m.mutate(undefined)}>
            Save draft
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <TextInput label="Subject" required value={subject} onChange={(e) => setSubject(e.target.value)} error={fe.subject} />
        <TextArea label="Message" required rows={12} value={body} onChange={(e) => setBody(e.target.value)} error={fe.body} hint="Say what changes, when, who to contact and what feedback you want." />
      </div>
    </Dialog>
  );
}
