import { useState, type ReactNode } from "react";
import { ApiError } from "../lib/api";
import type { TransitionSpec } from "../lib/permissions";
import { Button, Dialog, Notice, TextArea } from "./ui";
import { useAction } from "../lib/hooks";

export interface TransitionPayload {
  transition: string;
  reason?: string;
  [key: string]: unknown;
}

/**
 * Renders the workflow commands permitted for the current persona. Each command opens a confirmation dialog
 * (with a reason field when the server requires or accepts one) and POSTs an explicit transition with the
 * record's expected version.
 */
export function TransitionBar({
  specs,
  onSubmit,
  extraFields,
  buildExtra,
  successMessage,
}: {
  specs: TransitionSpec[];
  onSubmit: (payload: TransitionPayload) => Promise<unknown>;
  /** Optional extra form fields for a specific transition. */
  extraFields?: (transition: string) => ReactNode;
  /** Collect extra payload values for a transition (read from controlled state owned by the parent). */
  buildExtra?: (transition: string) => Record<string, unknown> | string | null;
  successMessage?: (spec: TransitionSpec) => string;
}) {
  const [active, setActive] = useState<TransitionSpec | null>(null);
  const [reason, setReason] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);
  const mutation = useAction((p: TransitionPayload) => onSubmit(p), {
    success: () => (active ? (successMessage?.(active) ?? `${active.label} — done`) : "Done"),
    onSuccess: () => {
      setActive(null);
      setReason("");
    },
  });
  if (specs.length === 0) return null;

  const fieldErrors = mutation.error instanceof ApiError ? mutation.error.fieldErrors : {};

  const submit = () => {
    if (!active) return;
    setLocalError(null);
    if (active.reason === "required" && reason.trim().length < 3) {
      setLocalError("Please give a reason (at least 3 characters).");
      return;
    }
    const extra = buildExtra?.(active.transition);
    if (typeof extra === "string") {
      setLocalError(extra);
      return;
    }
    mutation.mutate({ transition: active.transition, reason: reason.trim() || undefined, ...(extra ?? {}) });
  };

  return (
    <>
      <div className="flex flex-wrap gap-2" aria-label="Available workflow actions">
        {specs.map((s) => (
          <Button
            key={s.transition}
            variant={s.tone === "primary" ? "primary" : s.tone === "danger" ? "danger" : "secondary"}
            onClick={() => {
              mutation.reset();
              setLocalError(null);
              setReason("");
              setActive(s);
            }}
          >
            {s.label}
          </Button>
        ))}
      </div>
      <Dialog
        open={active !== null}
        onClose={() => setActive(null)}
        title={active?.label ?? ""}
        wide={!!active && !!extraFields?.(active.transition)}
        footer={
          <>
            <Button onClick={() => setActive(null)}>Cancel</Button>
            <Button variant={active?.tone === "danger" ? "danger" : "primary"} loading={mutation.isPending} onClick={submit}>
              Confirm
            </Button>
          </>
        }
      >
        {active ? (
          <div className="space-y-4">
            {active.help ? <p className="text-sm text-slate-700">{active.help}</p> : null}
            {active ? extraFields?.(active.transition) : null}
            {active.reason ? (
              <TextArea
                label={active.reason === "required" ? "Reason" : "Comment (optional)"}
                required={active.reason === "required"}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                error={fieldErrors.reason}
                maxLength={2000}
              />
            ) : null}
            {localError ? <Notice tone="danger">{localError}</Notice> : null}
            {mutation.error instanceof ApiError && mutation.error.status === 422 && Object.keys(fieldErrors).length > 0 ? (
              <Notice tone="danger" title={mutation.error.message}>
                <ul className="list-disc pl-5">
                  {Object.entries(fieldErrors).map(([k, v]) => (
                    <li key={k}>
                      {k.replace(/_/g, " ")}: {v}
                    </li>
                  ))}
                </ul>
              </Notice>
            ) : null}
          </div>
        ) : null}
      </Dialog>
    </>
  );
}
