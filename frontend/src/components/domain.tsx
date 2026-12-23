import { useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { History, Search } from "lucide-react";
import { api } from "../lib/api";
import { fmtDateTime, label } from "../lib/format";
import { renderMarkdown } from "../lib/markdown";
import { useApi, useUsers } from "../lib/hooks";
import type { AuditEventOut, DiffLine, PersonaOut, SearchResult } from "../lib/types";
import { Badge, Button, Card, cx, EmptyState, ErrorState, LoadingBlock, Select } from "./ui";

// ---- markdown -------------------------------------------------------------------------------------
export function Markdown({ source, className }: { source: string; className?: string }) {
  const html = useMemo(() => renderMarkdown(source), [source]);
  return <div className={cx("prose-sp", className)} dangerouslySetInnerHTML={{ __html: html }} />;
}

// ---- diff -----------------------------------------------------------------------------------------
export function DiffView({ lines, fromLabel, toLabel }: { lines: DiffLine[]; fromLabel: string; toLabel: string }) {
  if (lines.length === 0) return <EmptyState title="No differences">The two versions have identical text.</EmptyState>;
  return (
    <div className="overflow-x-auto rounded-md border border-slate-200 bg-white">
      <table className="w-full font-mono text-xs">
        <caption className="sr-only">
          Line differences from {fromLabel} to {toLabel}. Removed lines are marked with a minus sign and added lines with a plus sign.
        </caption>
        <thead className="bg-slate-50 text-slate-600">
          <tr>
            <th scope="col" className="w-12 px-2 py-1 text-right font-medium">{fromLabel}</th>
            <th scope="col" className="w-12 px-2 py-1 text-right font-medium">{toLabel}</th>
            <th scope="col" className="w-6 px-1 py-1"><span className="sr-only">Change</span></th>
            <th scope="col" className="px-2 py-1 text-left font-medium">Text</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((l, i) => {
            const kind = l.kind === "added" || l.kind === "insert" || l.kind === "add" ? "added" : l.kind === "removed" || l.kind === "delete" || l.kind === "remove" ? "removed" : "same";
            return (
              <tr key={i} data-kind={kind} className={kind === "added" ? "bg-emerald-50" : kind === "removed" ? "bg-red-50" : undefined}>
                <td className="px-2 text-right text-slate-500">{l.old_number ?? ""}</td>
                <td className="px-2 text-right text-slate-500">{l.new_number ?? ""}</td>
                <td className={cx("px-1 text-center font-bold", kind === "added" ? "text-emerald-800" : kind === "removed" ? "text-red-800" : "text-slate-400")} aria-label={kind === "same" ? "unchanged" : kind}>
                  {kind === "added" ? "+" : kind === "removed" ? "−" : " "}
                </td>
                <td className={cx("whitespace-pre-wrap px-2 py-0.5", kind === "removed" && "line-through decoration-red-400")}>{l.text || " "}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ---- audit timeline -----------------------------------------------------------------------------
function summarize(obj: Record<string, unknown> | null): string {
  if (!obj) return "";
  return Object.entries(obj)
    .slice(0, 6)
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(", ");
}

export function AuditTimeline({ type, id }: { type: string; id: string }) {
  const q = useApi<AuditEventOut[]>(`/audit/${type}/${id}`);
  return (
    <Card title={<span className="inline-flex items-center gap-1.5"><History className="h-4 w-4" aria-hidden /> Audit history</span>}>
      {q.isLoading ? (
        <LoadingBlock rows={3} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data?.length ? (
        <p className="text-sm text-slate-600">No audit events recorded yet.</p>
      ) : (
        <ol className="relative space-y-3 border-l border-slate-200 pl-4">
          {q.data
            .slice()
            .reverse()
            .map((e) => (
              <li key={e.id} className="text-sm">
                <span className="absolute -left-1.5 mt-1.5 h-3 w-3 rounded-full border-2 border-white bg-teal-600" aria-hidden />
                <p>
                  <span className="font-medium">{label(e.action.replace("transition:", ""))}</span>
                  {e.resource_code ? <span className="ml-1 font-mono text-xs text-slate-500">{e.resource_code}</span> : null}
                  <span className="text-slate-600"> · {e.actor?.display_name ?? "System"}</span>
                </p>
                <p className="text-xs text-slate-500">
                  <time dateTime={e.created_at}>{fmtDateTime(e.created_at)}</time>
                  {e.request_id ? <span className="ml-2">req {e.request_id.slice(0, 8)}</span> : null}
                </p>
                {e.before || e.after ? (
                  <p className="mt-0.5 break-words text-xs text-slate-700">
                    {e.before ? <span>From {summarize(e.before)}</span> : null}
                    {e.before && e.after ? " → " : null}
                    {e.after ? <span>{e.before ? "" : "Set "}{summarize(e.after)}</span> : null}
                  </p>
                ) : null}
                {e.note ? <p className="mt-0.5 text-xs italic text-slate-700">“{e.note}”</p> : null}
              </li>
            ))}
        </ol>
      )}
      <p className="mt-3 text-xs text-slate-500">Application-level audit log for this demo; not a certified or tamper-proof record.</p>
    </Card>
  );
}

// ---- people pickers ------------------------------------------------------------------------------
export function personaLabel(u: { display_name: string; role: string }): string {
  return `${u.display_name} — ${label(u.role)}`;
}

export function UserSelect({
  label: text,
  value,
  onChange,
  roles,
  required,
  error,
  hint,
  placeholder = "Select a person",
  excludeIds = [],
  name,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  roles?: string[];
  required?: boolean;
  error?: string;
  hint?: ReactNode;
  placeholder?: string;
  excludeIds?: string[];
  name?: string;
}) {
  const users = useUsers();
  const opts = (users.data ?? []).filter((u) => (!roles || roles.includes(u.role)) && !excludeIds.includes(u.id));
  return (
    <Select
      label={text}
      name={name}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      options={opts.map((u) => ({ value: u.id, label: personaLabel(u) }))}
      placeholder={users.isLoading ? "Loading…" : placeholder}
      required={required}
      error={error}
      hint={hint}
    />
  );
}

export function MultiUserPicker({
  legend,
  value,
  onChange,
  roles,
  excludeIds = [],
  error,
  hint,
}: {
  legend: string;
  value: string[];
  onChange: (v: string[]) => void;
  roles?: string[];
  excludeIds?: string[];
  error?: string;
  hint?: string;
}) {
  const users = useUsers();
  const opts: PersonaOut[] = (users.data ?? []).filter((u) => (!roles || roles.includes(u.role)) && !excludeIds.includes(u.id));
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium text-slate-800">{legend}</legend>
      {hint ? <p className="mb-1 text-xs text-slate-600">{hint}</p> : null}
      <div className="max-h-48 space-y-1 overflow-y-auto rounded-md border border-slate-200 p-2">
        {users.isLoading ? <p className="text-sm text-slate-500">Loading…</p> : null}
        {opts.map((u) => (
          <label key={u.id} className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-slate-400"
              checked={value.includes(u.id)}
              onChange={(e) => onChange(e.target.checked ? [...value, u.id] : value.filter((x) => x !== u.id))}
            />
            {personaLabel(u)}
          </label>
        ))}
      </div>
      {error ? <p className="mt-1 text-xs font-medium text-red-700">{error}</p> : null}
    </fieldset>
  );
}

export function MultiCheck({
  legend,
  options,
  value,
  onChange,
  hint,
}: {
  legend: string;
  options: Array<{ value: string; label: string }>;
  value: string[];
  onChange: (v: string[]) => void;
  hint?: string;
}) {
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium text-slate-800">{legend}</legend>
      {hint ? <p className="mb-1 text-xs text-slate-600">{hint}</p> : null}
      <div className="max-h-44 space-y-1 overflow-y-auto rounded-md border border-slate-200 p-2">
        {options.length === 0 ? <p className="text-sm text-slate-500">None available.</p> : null}
        {options.map((o) => (
          <label key={o.value} className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4 rounded border-slate-400"
              checked={value.includes(o.value)}
              onChange={(e) => onChange(e.target.checked ? [...value, o.value] : value.filter((x) => x !== o.value))}
            />
            {o.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

// ---- filters --------------------------------------------------------------------------------------
export function FilterBar({ children, onClear, active }: { children: ReactNode; onClear?: () => void; active?: boolean }) {
  return (
    <form role="search" aria-label="Filters" onSubmit={(e) => e.preventDefault()} className="mb-4 rounded-lg border border-slate-200 bg-white p-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">{children}</div>
      {onClear && active ? (
        <div className="mt-2 flex justify-end">
          <Button size="sm" variant="ghost" onClick={onClear}>
            Clear filters
          </Button>
        </div>
      ) : null}
    </form>
  );
}

/** Link that resolves a stable reference code (e.g. PRC-003) inside the visitor's workspace and opens it. */
export function CodeLink({ code, children }: { code: string; children?: ReactNode }) {
  const navigate = useNavigate();
  const [state, setState] = useState<"idle" | "loading" | "missing">("idle");
  return (
    <button
      type="button"
      onClick={async () => {
        setState("loading");
        try {
          const res = await api.get<{ results: SearchResult[] }>("/search", { q: code });
          const hit = res.results.find((r) => r.code === code) ?? res.results[0];
          if (hit) navigate(hit.link);
          else setState("missing");
        } catch {
          setState("missing");
        }
      }}
      className="inline-flex items-center gap-1 rounded font-medium text-teal-800 underline decoration-teal-300 underline-offset-2 hover:decoration-teal-700"
    >
      <Search className="h-3.5 w-3.5" aria-hidden />
      {children ?? code}
      {state === "loading" ? <span className="sr-only">Opening…</span> : null}
      {state === "missing" ? <Badge tone="warning">not visible to this persona</Badge> : null}
    </button>
  );
}
