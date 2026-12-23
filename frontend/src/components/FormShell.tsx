import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import type { FieldValues, UseFormReturn } from "react-hook-form";
import { applyServerErrors } from "../lib/forms";
import { useToast } from "./Toast";
import { Button, Notice } from "./ui";

/** Common layout for create/edit forms: sections, form-level server errors and footer buttons. */
export function FormShell({
  onSubmit,
  children,
  submitting,
  submitLabel,
  formErrors,
  cancelTo,
}: {
  onSubmit: () => void;
  children: ReactNode;
  submitting: boolean;
  submitLabel: string;
  formErrors: string[];
  cancelTo: string;
}) {
  const navigate = useNavigate();
  return (
    <form
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
      className="space-y-5"
    >
      {formErrors.length ? (
        <Notice tone="danger" title="Please fix the following">
          <ul className="list-disc pl-5">
            {formErrors.map((m, i) => (
              <li key={i}>{m}</li>
            ))}
          </ul>
        </Notice>
      ) : null}
      {children}
      <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
        <Button onClick={() => navigate(cancelTo)}>Cancel</Button>
        <Button type="submit" variant="primary" loading={submitting}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}

export function FormSection({ title, description, children }: { title: string; description?: string; children: ReactNode }) {
  return (
    <fieldset className="rounded-lg border border-slate-200 bg-white p-4">
      <legend className="px-1 text-sm font-semibold text-slate-900">{title}</legend>
      {description ? <p className="mb-3 text-xs text-slate-600">{description}</p> : null}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">{children}</div>
    </fieldset>
  );
}

// ---- submit helper ----------------------------------------------------------------------------------
/**
 * Validate with the form's Zod schema, call the API, refresh cached data and map server field errors
 * back onto the inputs. Returns handlers for FormShell.
 */
export function useServerSubmit<T extends FieldValues, R>(
  form: UseFormReturn<T>,
  fields: readonly string[],
  submit: (values: T) => Promise<R>,
  onDone: (result: R) => void,
  successMessage: string,
) {
  const qc = useQueryClient();
  const toast = useToast();
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const onSubmit = form.handleSubmit(
    async (values) => {
      setFormErrors([]);
      setSubmitting(true);
      try {
        const r = await submit(values);
        await qc.invalidateQueries();
        toast.success(successMessage);
        onDone(r);
      } catch (e) {
        setFormErrors(applyServerErrors(e, form.setError, fields));
      } finally {
        setSubmitting(false);
      }
    },
    () => setFormErrors(["Some fields need attention — see the highlighted inputs."]),
  );
  return { onSubmit: () => void onSubmit(), formErrors, submitting };
}
