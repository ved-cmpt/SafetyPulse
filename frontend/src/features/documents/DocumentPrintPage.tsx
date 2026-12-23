import { SIMULATION_LABEL } from "../../components/Logo";
import { Link, useParams, useSearchParams } from "react-router";
import { ArrowLeft, Printer } from "lucide-react";
import { fmtDate, fmtDateTime, label } from "../../lib/format";
import { useApi } from "../../lib/hooks";
import type { DocumentDetail, RevisionOut } from "../../lib/types";
import { useMe } from "../../app/session";
import { Markdown } from "../../components/domain";
import { Button, ErrorState, LoadingBlock } from "../../components/ui";

/** Print-friendly rendering of a document version with a status watermark for anything not currently effective. */
export default function DocumentPrintPage() {
  const { id = "" } = useParams();
  const [sp] = useSearchParams();
  const me = useMe();
  const doc = useApi<DocumentDetail>(`/documents/${id}`);
  const requested = sp.get("version");
  const number = requested ?? (doc.data?.effective_revision?.revision_number ? String(doc.data.effective_revision.revision_number) : doc.data?.open_revision ? String(doc.data.open_revision.revision_number) : null);
  const rev = useApi<RevisionOut>(number ? `/documents/${id}/versions/${number}` : null);
  if (doc.isLoading || rev.isLoading) return <LoadingBlock rows={10} />;
  if (doc.isError || !doc.data) return <ErrorState error={doc.error} />;
  if (!number) return <ErrorState error={new Error("This document has no versions to print.")} />;
  if (rev.isError || !rev.data) return <ErrorState error={rev.error} />;
  const d = doc.data;
  const r = rev.data;
  const watermark = r.status === "effective" ? null : r.status === "superseded" ? "SUPERSEDED" : r.status === "archived" ? "ARCHIVED" : "DRAFT — NOT EFFECTIVE";
  return (
    <div className="min-h-screen bg-slate-100 py-6 print:bg-white print:py-0">
      <div className="no-print mx-auto mb-4 flex max-w-3xl items-center justify-between px-4">
        <Link to={`/app/documents/${d.id}`} className="inline-flex items-center gap-1 text-sm text-teal-800 underline">
          <ArrowLeft className="h-4 w-4" aria-hidden /> Back to document
        </Link>
        <Button variant="primary" icon={<Printer className="h-4 w-4" aria-hidden />} onClick={() => window.print()}>
          Print
        </Button>
      </div>
      <main id="main" className="print-page relative mx-auto max-w-3xl overflow-hidden border border-slate-300 bg-white p-10">
        {watermark ? (
          <div aria-hidden className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <span className="-rotate-30 select-none text-6xl font-black text-red-600/15">{watermark}</span>
          </div>
        ) : null}
        <header className="border-b-2 border-slate-800 pb-3">
          <p className="text-xs text-slate-600">{me.workspace.name} · fictional demo document</p>
          <h1 className="mt-1 text-2xl font-bold">{d.title}</h1>
          <table className="mt-3 w-full text-xs">
            <tbody>
              <tr>
                <th scope="row" className="pr-2 text-left font-semibold">Document</th>
                <td>{d.code}</td>
                <th scope="row" className="pr-2 text-left font-semibold">Version</th>
                <td>
                  v{r.version_label} ({label(r.status)})
                </td>
              </tr>
              <tr>
                <th scope="row" className="pr-2 text-left font-semibold">Type</th>
                <td>{label(d.doc_type)}</td>
                <th scope="row" className="pr-2 text-left font-semibold">Effective date</th>
                <td>{fmtDate(r.effective_date)}</td>
              </tr>
              <tr>
                <th scope="row" className="pr-2 text-left font-semibold">Owner</th>
                <td>{d.owner.display_name}</td>
                <th scope="row" className="pr-2 text-left font-semibold">Next review</th>
                <td>{fmtDate(d.next_review_date)}</td>
              </tr>
            </tbody>
          </table>
          {watermark ? <p className="mt-2 text-sm font-semibold text-red-800">Status: {watermark}. Check the document register for the current effective version.</p> : null}
        </header>
        <article className="mt-5">
          <Markdown source={r.body_markdown} />
        </article>
        <footer className="mt-8 border-t border-slate-300 pt-2 text-[11px] text-slate-600">
          <p>{SIMULATION_LABEL}</p>
          Printed {fmtDateTime(new Date().toISOString())} · uncontrolled when printed · fictional sample text, not for workplace use · change summary: {r.change_summary}
        </footer>
      </main>
    </div>
  );
}
