import { Link } from "react-router";
import { fmtDateTime } from "../../lib/format";
import type { ChangeVersionOut } from "../../lib/types";
import { Badge, StatusBadge } from "../../components/ui";

export const CHANGE_SECTIONS: Array<{ key: keyof ChangeVersionOut & string; label: string; group: "proposal" | "impact" | "plan" }> = [
  { key: "reason", label: "Reason for change", group: "proposal" },
  { key: "current_state", label: "Current state", group: "proposal" },
  { key: "proposed_state", label: "Proposed state", group: "proposal" },
  { key: "impact_people", label: "Impact on people", group: "impact" },
  { key: "impact_processes", label: "Impact on processes", group: "impact" },
  { key: "impact_documentation", label: "Impact on documentation", group: "impact" },
  { key: "impact_training", label: "Impact on training", group: "impact" },
  { key: "impact_safety_environment", label: "Safety / environmental implications", group: "impact" },
  { key: "risk_summary", label: "Risks and concerns", group: "impact" },
  { key: "implementation_plan", label: "Implementation plan", group: "plan" },
  { key: "communication_training_needs", label: "Communication & training needs", group: "plan" },
  { key: "rollback_plan", label: "Rollback / contingency plan", group: "plan" },
  { key: "effectiveness_review_plan", label: "Effectiveness review plan", group: "plan" },
  { key: "success_criteria", label: "Success criteria", group: "plan" },
];

const GROUPS = { proposal: "Proposal", impact: "Impact assessment", plan: "Implementation & effectiveness" } as const;

export function ChangeVersionView({ v }: { v: ChangeVersionOut }) {
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="neutral">Proposal v{v.version_number}</Badge>
        {v.frozen_at ? <Badge tone="info">Frozen {fmtDateTime(v.frozen_at)}</Badge> : <Badge tone="warning">Editable draft</Badge>}
        <span className="font-mono text-xs text-slate-500">hash {v.content_hash.slice(0, 10)}</span>
      </div>
      {v.revision_note ? <p className="italic text-slate-700">Revision note: {v.revision_note}</p> : null}
      {(Object.keys(GROUPS) as Array<keyof typeof GROUPS>).map((g) => (
        <section key={g}>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{GROUPS[g]}</h3>
          <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
            {CHANGE_SECTIONS.filter((s) => s.group === g).map((s) => {
              const val = String(v[s.key] ?? "");
              return (
                <div key={s.key}>
                  <dt className="font-medium text-slate-800">{s.label}</dt>
                  <dd className={val.trim() ? "whitespace-pre-line text-slate-700" : "italic text-slate-400"}>{val.trim() || "Not provided"}</dd>
                </div>
              );
            })}
          </dl>
        </section>
      ))}
      <section>
        <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Affected records</h3>
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <p className="font-medium">Documents</p>
            {v.affected_documents?.length ? (
              <ul className="mt-1 space-y-1">
                {v.affected_documents.map((d) => (
                  <li key={d.document_id}>
                    <Link to={`/app/documents/${d.document_id}`} className="text-teal-800 underline">
                      {d.code}
                    </Link>{" "}
                    {d.title}
                    {d.requires_revision ? (
                      <span className="block text-xs text-slate-600">
                        Revision required{d.linked_revision_label ? <> — v{d.linked_revision_label} <StatusBadge status={d.linked_revision_status} /></> : " (not yet created)"}
                      </span>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-slate-500">None</p>
            )}
          </div>
          <div>
            <p className="font-medium">Programs</p>
            {v.affected_programs?.length ? (
              <ul className="mt-1 space-y-1">
                {v.affected_programs.map((p) => (
                  <li key={p.id}>
                    <Link to={`/app/programs/${p.id}`} className="text-teal-800 underline">
                      {p.code}
                    </Link>{" "}
                    {p.name}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-slate-500">None</p>
            )}
          </div>
          <div>
            <p className="font-medium">Departments</p>
            <p className="mt-1 text-slate-700">{v.affected_departments?.map((d) => d.name).join(", ") || "None"}</p>
          </div>
        </div>
      </section>
    </div>
  );
}
