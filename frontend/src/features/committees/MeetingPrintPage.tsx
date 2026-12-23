import { SIMULATION_LABEL } from "../../components/Logo";
import { Link, useParams } from "react-router";
import { ArrowLeft, Printer } from "lucide-react";
import { fmtDate, fmtDateTime, label } from "../../lib/format";
import { useApi } from "../../lib/hooks";
import type { MeetingDetail } from "../../lib/types";
import { useMe } from "../../app/session";
import { Markdown } from "../../components/domain";
import { Button, ErrorState, LoadingBlock } from "../../components/ui";

export default function MeetingPrintPage() {
  const { id = "" } = useParams();
  const me = useMe();
  const q = useApi<MeetingDetail>(`/meetings/${id}`);
  if (q.isLoading) return <LoadingBlock rows={10} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} />;
  const m = q.data;
  const minutes = m.minutes?.find((x) => x.status === "finalized") ?? m.minutes?.[0];
  const counts = (m.attendance_counts ?? {}) as Record<string, number>;
  return (
    <div className="min-h-screen bg-slate-100 py-6 print:bg-white print:py-0">
      <div className="no-print mx-auto mb-4 flex max-w-3xl items-center justify-between px-4">
        <Link to={`/app/meetings/${m.id}`} className="inline-flex items-center gap-1 text-sm text-teal-800 underline">
          <ArrowLeft className="h-4 w-4" aria-hidden /> Back to meeting
        </Link>
        <Button variant="primary" icon={<Printer className="h-4 w-4" aria-hidden />} onClick={() => window.print()}>
          Print
        </Button>
      </div>
      <main id="main" className="print-page mx-auto max-w-3xl border border-slate-300 bg-white p-10">
        <p className="text-xs text-slate-600">{me.workspace.name} · fictional demo record</p>
        <h1 className="mt-1 text-2xl font-bold">{m.committee.name}</h1>
        <p className="text-lg">{m.title}</p>
        <p className="mt-1 text-sm text-slate-700">
          {fmtDateTime(m.scheduled_start)} · {m.location} · status: {label(m.status)}
          {minutes ? ` · minutes v${minutes.revision_number} (${label(minutes.status)})` : ""}
        </p>
        {minutes?.status !== "finalized" ? <p className="mt-2 text-sm font-semibold text-red-800">DRAFT — these minutes have not been finalized.</p> : null}
        <h2 className="mt-6 border-b border-slate-300 text-base font-semibold">Attendance (marked statuses)</h2>
        <p className="mt-1 text-sm">
          Present {counts.present ?? 0} · Absent {counts.absent ?? 0} · Apologies {counts.apologies ?? 0} · Not marked {counts.invited ?? 0}
        </p>
        <ul className="mt-1 columns-2 text-sm">
          {(m.attendees ?? []).map((a) => (
            <li key={a.id}>
              {a.user.display_name} — {a.status === "invited" ? "not marked" : label(a.status)}
            </li>
          ))}
        </ul>
        <h2 className="mt-6 border-b border-slate-300 text-base font-semibold">Agenda</h2>
        <ol className="mt-1 list-decimal pl-5 text-sm">
          {(m.agenda ?? []).map((a) => (
            <li key={a.id}>
              {a.title}
              {a.outcome ? <span className="block text-slate-700">Outcome: {a.outcome}</span> : null}
            </li>
          ))}
        </ol>
        <h2 className="mt-6 border-b border-slate-300 text-base font-semibold">Minutes</h2>
        <div className="mt-2">{minutes ? <Markdown source={minutes.body_markdown} /> : <p className="text-sm">No minutes recorded.</p>}</div>
        <h2 className="mt-6 border-b border-slate-300 text-base font-semibold">Decisions and follow-up actions</h2>
        <p className="mt-1 text-xs text-slate-600">Status on the day of printing. This table is not part of the minutes.</p>
        <table className="mt-2 w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-300">
              <th scope="col" className="py-1">Decision</th>
              <th scope="col">Action</th>
              <th scope="col">Owner</th>
              <th scope="col">Due</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {(m.decisions ?? []).flatMap((d) =>
              (d.actions?.length ? d.actions : [null]).map((a, i) => (
                <tr key={`${d.id}-${i}`} className="border-b border-slate-100 align-top">
                  <td className="py-1 pr-2">{i === 0 ? `${d.code}: ${d.decision_text}` : ""}</td>
                  <td className="pr-2">{a ? `${a.code} ${a.title}` : "—"}</td>
                  <td className="pr-2">{a?.assignee.display_name ?? ""}</td>
                  <td className="pr-2">{a ? fmtDate(a.due_date) : ""}</td>
                  <td>{a ? label(a.status) : ""}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
        <footer className="mt-8 border-t border-slate-300 pt-2 text-[11px] text-slate-600">
          <p>{SIMULATION_LABEL}</p>
          Printed {fmtDateTime(new Date().toISOString())} · fictional demo data · attendance shows marked statuses only and does not record actual employee attendance.
        </footer>
      </main>
    </div>
  );
}
