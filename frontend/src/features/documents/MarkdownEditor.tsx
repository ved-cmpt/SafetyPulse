import { useId, useState } from "react";
import { Markdown } from "../../components/domain";
import { cx } from "../../components/ui";

/** Plain Markdown textarea with a sanitized live preview (tabs on small screens, side by side on large). */
export function MarkdownEditor({ label, value, onChange, error, rows = 18 }: { label: string; value: string; onChange: (v: string) => void; error?: string; rows?: number }) {
  const id = useId();
  const [mode, setMode] = useState<"write" | "preview">("write");
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="mb-2 flex items-center justify-between">
        <label htmlFor={id} className="text-sm font-semibold">
          {label}
        </label>
        <div className="flex gap-1 lg:hidden" role="group" aria-label="Editor mode">
          {(["write", "preview"] as const).map((m) => (
            <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)} className={cx("rounded px-2 py-0.5 text-xs", mode === m ? "bg-slate-800 text-white" : "bg-slate-100")}>
              {m === "write" ? "Write" : "Preview"}
            </button>
          ))}
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className={cx(mode === "preview" && "hidden lg:block")}>
          <textarea
            id={id}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            rows={rows}
            spellCheck
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? `${id}-err` : `${id}-help`}
            className="block w-full rounded-md border border-slate-300 p-3 font-mono text-sm aria-[invalid=true]:border-red-500"
          />
          <p id={`${id}-help`} className="mt-1 text-xs text-slate-600">
            Markdown headings, lists, tables and links are supported. Raw HTML and scripts are removed when rendered.
          </p>
          {error ? (
            <p id={`${id}-err`} className="mt-1 text-xs font-medium text-red-700">
              {error}
            </p>
          ) : null}
        </div>
        <div className={cx("max-h-[34rem] overflow-y-auto rounded-md border border-dashed border-slate-300 p-3", mode === "write" && "hidden lg:block")} aria-label="Preview">
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">Preview</p>
          <Markdown source={value} />
        </div>
      </div>
    </div>
  );
}
