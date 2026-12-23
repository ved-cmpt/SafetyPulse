import { useState } from "react";
import { Link, useParams } from "react-router";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Plus } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { daysBetween, fmtDate, fmtDateTime } from "../../lib/format";
import { useAction, useApi } from "../../lib/hooks";
import { can, improvementTransitions } from "../../lib/permissions";
import type { ImprovementDetail } from "../../lib/types";
import { useSession } from "../../app/session";
import { AuditTimeline } from "../../components/domain";
import { TransitionBar } from "../../components/TransitionBar";
import { Button, Card, DataTable, DefinitionList, Dialog, ErrorState, LoadingBlock, Notice, PageHeader, RecordLink, StatusBadge, TextArea, TextInput } from "../../components/ui";

/** Client-side mirror of the server rule: same unit and a window within ±25% of the baseline window length. */
export function measurementWarnings(imp: Pick<ImprovementDetail, "unit" | "baseline_period_start" | "baseline_period_end">, unit: string, start: string, end: string): string[] {
  const out: string[] = [];
  if (unit.trim() && unit.trim() !== imp.unit.trim()) out.push(`Unit must match the baseline unit “${imp.unit}”.`);
  if (start && end) {
    if (start > end) out.push("Period end must be on or after the start.");
    else {
      const base = daysBetween(imp.baseline_period_start, imp.baseline_period_end) + 1;
      const len = daysBetween(start, end) + 1;
      if (Math.abs(len - base) > base * 0.25) out.push(`The measurement window (${len} days) is not comparable to the baseline window (${base} days, ±25%).`);
    }
  }
  return out;
}

export default function ImprovementDetailPage() {
  const { id = "" } = useParams();
  const { viewer } = useSession();
  const q = useApi<ImprovementDetail>(`/improvements/${id}`);
  const [lessons, setLessons] = useState("");
  const [addOpen, setAddOpen] = useState(false);
  if (q.isLoading) return <LoadingBlock rows={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const i = q.data;
  const isEditor = !!viewer && (i.owner.id === viewer.id || ["hse_coordinator", "hse_manager"].includes(viewer.role));
  const canMeasure = isEditor && ["implementing", "effectiveness_review", "revise"].includes(i.status);
  const series = [
    { label: `Baseline (${fmtDate(i.baseline_period_end)})`, value: Number(i.baseline_value) },
    ...(i.measurements ?? [])
      .slice()
      .sort((a, b) => a.period_end.localeCompare(b.period_end))
      .map((m) => ({ label: fmtDate(m.period_end), value: Number(m.value) })),
  ];
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Improvements", to: "/app/improvements" }, { label: i.code }]}
        title={
          <>
            <span className="mr-2 font-mono text-base text-slate-500">{i.code}</span>
            {i.title}
          </>
        }
        meta={<StatusBadge status={i.status} />}
        actions={
          <>
            {canMeasure ? (
              <Button icon={<Plus className="h-4 w-4" aria-hidden />} onClick={() => setAddOpen(true)}>
                {i.metric_key ? "Calculate result" : "Record measurement"}
              </Button>
            ) : null}
            <TransitionBar
              specs={improvementTransitions(viewer, i)}
              onSubmit={(p) => api.post(`/improvements/${i.id}/transitions`, { ...p, expected_version: i.version })}
              extraFields={(t) => (t === "complete" ? <TextArea label="Lessons learned" required value={lessons || i.lessons_learned} onChange={(e) => setLessons(e.target.value)} /> : null)}
              buildExtra={(t) => {
                if (t !== "complete") return null;
                const text = (lessons || i.lessons_learned).trim();
                return text.length < 3 ? "Record the lessons learned." : { lessons_learned: text };
              }}
            />
          </>
        }
      />
      {i.revise_reason && i.status === "revise" ? (
        <div className="mb-4">
          <Notice tone="warning" title="Sent back for revision">
            {i.revise_reason}
          </Notice>
        </div>
      ) : null}
      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card title="Measured results">
            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="rounded-md bg-slate-50 p-3">
                <p className="text-xs text-slate-600">Baseline</p>
                <p className="text-xl font-semibold">{Number(i.baseline_value)}</p>
                <p className="text-xs text-slate-600">{i.unit}</p>
              </div>
              <div className="rounded-md bg-teal-50 p-3">
                <p className="text-xs text-slate-600">Target</p>
                <p className="text-xl font-semibold">{Number(i.target_value)}</p>
                <p className="text-xs text-slate-600">{i.target_unit}</p>
              </div>
              <div className="rounded-md bg-paper p-3">
                <p className="text-xs text-slate-600">Latest result</p>
                <p className="text-xl font-semibold">{i.latest_value !== null && i.latest_value !== undefined ? Number(i.latest_value) : "—"}</p>
                <p className="text-xs text-slate-600">{i.latest_period_end ? `period ending ${fmtDate(i.latest_period_end)}` : "no measurement yet"}</p>
              </div>
            </div>
            {series.length > 1 ? (
              <div className="mt-4 h-56" role="img" aria-label={`Metric values over time: ${series.map((s) => `${s.label} ${s.value}`).join(", ")}; target ${Number(i.target_value)}`}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={series} margin={{ left: 0, right: 16, top: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="label" fontSize={11} />
                    <YAxis fontSize={11} />
                    <Tooltip />
                    <ReferenceLine y={Number(i.target_value)} stroke="#0f766e" strokeDasharray="6 3" label={{ value: "Target", position: "insideBottomLeft", fontSize: 11, fill: "#0f766e" }} />
                    <Line type="monotone" dataKey="value" name={i.metric_name} stroke="#1f2937" strokeWidth={2} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            ) : null}
            <p className="mt-2 text-xs text-slate-600">
              Metric: <strong>{i.metric_name}</strong> — {i.metric_definition.replace(/\.$/, "")}. Baseline window {fmtDate(i.baseline_period_start)} – {fmtDate(i.baseline_period_end)}. A change in the metric does not by itself show that the intervention caused it.
            </p>
            {i.measurements?.length ? (
              <div className="mt-3">
                <DataTable
                  caption="Measurements"
                  rows={i.measurements}
                  rowKey={(m) => m.id}
                  columns={[
                    { header: "Period", cell: (m) => `${fmtDate(m.period_start)} – ${fmtDate(m.period_end)}` },
                    { header: "Value", cell: (m) => `${Number(m.value)} ${m.unit}` },
                    ...(i.metric_key ? [{ header: "Count", cell: (m: Measurement) => (m.denominator ? `${m.numerator} of ${m.denominator}` : "—") }] : []),
                    { header: "Evidence", cell: (m) => m.source || m.evidence },
                    { header: "Assessment", cell: (m) => m.assessment || "—", hideSm: true },
                    { header: "Recorded by", cell: (m) => `${m.recorded_by.display_name}, ${fmtDateTime(m.created_at)}`, hideSm: true },
                  ]}
                />
              </div>
            ) : null}
          </Card>
          <Card title="Initiative">
            <DefinitionList
              items={[
                ["Problem statement", <span className="whitespace-pre-line">{i.problem_statement}</span>],
                ["Intervention", <span className="whitespace-pre-line">{i.intervention}</span>],
                ["Owner", i.owner.display_name],
                ["Department", i.department.name],
                ["Program", i.program ? <RecordLink to={`/app/programs/${i.program.id}`} code={i.program.code} title={i.program.name} /> : "—"],
                ["Start date", fmtDate(i.start_date)],
                ["Target review date", fmtDate(i.target_review_date)],
                ["Approved", fmtDateTime(i.approved_at)],
                ["Completed", fmtDateTime(i.completed_at)],
                ["External reference (fictional)", i.external_reference ?? "—"],
                ["Lessons learned", i.lessons_learned || "—"],
              ]}
            />
          </Card>
          <Card title="Linked actions">
            {i.actions?.length ? (
              <ul className="space-y-1 text-sm">
                {i.actions.map((a) => (
                  <li key={a.id} className="flex items-center justify-between gap-2">
                    <RecordLink to={`/app/actions/${a.id}`} code={a.code} title={a.title} />
                    <StatusBadge status={a.status} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-slate-600">No actions linked.</p>
            )}
            {can(viewer, "actions.create") && !["proposed", "completed"].includes(i.status) ? (
              <Link className="mt-2 inline-block text-sm text-teal-800 underline" to={`/app/actions/new?source_type=improvement&source_id=${i.id}`}>
                Add an action for this initiative
              </Link>
            ) : null}
          </Card>
        </div>
        <AuditTimeline type="improvement" id={i.id} />
      </div>
      {addOpen && i.metric_key ? <CalculateDialog imp={i} onClose={() => setAddOpen(false)} /> : null}
      {addOpen && !i.metric_key ? <MeasurementDialog imp={i} onClose={() => setAddOpen(false)} /> : null}
    </>
  );
}

type Measurement = NonNullable<ImprovementDetail["measurements"]>[number];

/** The value is worked out on the server from reviewed submissions, so there is no value to type. */
function CalculateDialog({ imp, onClose }: { imp: ImprovementDetail; onClose: () => void }) {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [assessment, setAssessment] = useState("");
  const m = useAction(() => api.post(`/improvements/${imp.id}/measurements/calculated`, { expected_version: imp.version, period_start: start, period_end: end, assessment }), { success: "Result calculated", onSuccess: onClose });
  const fe = m.error instanceof ApiError ? m.error.fieldErrors : {};
  const warnings = measurementWarnings(imp, imp.unit, start, end);
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Calculate ${imp.metric_name.toLowerCase()}`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={m.isPending} disabled={!start || !end || warnings.length > 0} onClick={() => m.mutate(undefined)}>
            Calculate
          </Button>
        </>
      }
    >
      <p className="mb-3 text-sm text-slate-700">Choose a period that has ended and is about as long as the baseline. The rate is calculated from completion submissions reviewed in that period.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <TextInput label="Period start" type="date" required value={start} onChange={(e) => setStart(e.target.value)} error={fe.period_start} />
        <TextInput label="Period end" type="date" required value={end} onChange={(e) => setEnd(e.target.value)} error={fe.period_end} />
        <TextArea label="Assessment (optional)" wrapperClassName="sm:col-span-2" value={assessment} onChange={(e) => setAssessment(e.target.value)} />
      </div>
      {warnings.length ? (
        <div className="mt-3">
          <Notice tone="warning">{warnings.join(" ")}</Notice>
        </div>
      ) : null}
    </Dialog>
  );
}

function MeasurementDialog({ imp, onClose }: { imp: ImprovementDetail; onClose: () => void }) {
  const [value, setValue] = useState("");
  const [unit, setUnit] = useState(imp.unit);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [evidence, setEvidence] = useState("");
  const [assessment, setAssessment] = useState("");
  const m = useAction(() => api.post(`/improvements/${imp.id}/measurements`, { expected_version: imp.version, value, unit, period_start: start, period_end: end, evidence, assessment }), {
    success: "Measurement recorded",
    onSuccess: onClose,
  });
  const warnings = measurementWarnings(imp, unit, start, end);
  const fe = m.error instanceof ApiError ? m.error.fieldErrors : {};
  const valid = /^-?\d+(\.\d+)?$/.test(value.trim()) && start && end && evidence.trim().length >= 3 && warnings.length === 0;
  return (
    <Dialog
      open
      onClose={onClose}
      title={`Record a measurement — ${imp.metric_name}`}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={m.isPending} disabled={!valid} onClick={() => m.mutate(undefined)}>
            Save measurement
          </Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <TextInput label="Value" inputMode="decimal" required value={value} onChange={(e) => setValue(e.target.value)} error={fe.value} />
        <TextInput label="Unit" required value={unit} onChange={(e) => setUnit(e.target.value)} error={fe.unit} />
        <TextInput label="Period start" type="date" required value={start} onChange={(e) => setStart(e.target.value)} error={fe.period_start} />
        <TextInput label="Period end" type="date" required value={end} onChange={(e) => setEnd(e.target.value)} error={fe.period_end} />
        <TextArea label="Supporting evidence" required wrapperClassName="sm:col-span-2" value={evidence} onChange={(e) => setEvidence(e.target.value)} error={fe.evidence} />
        <TextArea label="Assessment (optional)" wrapperClassName="sm:col-span-2" value={assessment} onChange={(e) => setAssessment(e.target.value)} />
      </div>
      {warnings.length ? (
        <div className="mt-3">
          <Notice tone="warning">
            <ul className="list-disc pl-5">
              {warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </Notice>
        </div>
      ) : null}
    </Dialog>
  );
}
