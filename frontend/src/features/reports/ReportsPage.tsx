import { Downloads } from "../../components/Downloads";
import { useState } from "react";
import { Link } from "react-router";
import { FileDown } from "lucide-react";
import { downloadFile } from "../../lib/api";
import { fmtDate, fmtDateTime, label } from "../../lib/format";
import { useApi, useUrlFilters } from "../../lib/hooks";
import type { ReportOut } from "../../lib/types";
import { useToast } from "../../components/Toast";
import { Button, Card, EmptyState, ErrorState, LoadingBlock, Notice, PageHeader, Tabs } from "../../components/ui";
import { DashboardFilters, ExportButton, FILTER_KEYS } from "../dashboard/DashboardPage";

const KEYS = [...FILTER_KEYS, "report"] as const;

function cell(v: string | number | boolean | null): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T/.test(v)) return fmtDateTime(v);
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v)) return fmtDate(v);
  return String(v);
}

export default function ReportsPage() {
  const f = useUrlFilters(KEYS);
  const toast = useToast();
  const list = useApi<Array<{ key: string; title: string }>>("/reports");
  const key = f.values.report || list.data?.[0]?.key || "";
  const params = Object.fromEntries(FILTER_KEYS.map((k) => [k, f.values[k]]).filter(([, v]) => v)) as Record<string, string>;
  const rep = useApi<ReportOut>(key ? `/reports/${key}` : null, params);
  const [csvBusy, setCsvBusy] = useState(false);
  return (
    <>
      <PageHeader
        title="Reports & Excel export"
        subtitle="Standard management reports and the filtered management workbook. All figures are computed on the server from the records you can access."
        actions={<ExportButton params={params} />}
      />
      <Notice tone="info" title="About the management workbook">
        It uses the filters below. Case Summary traces both improvement cases, and Quality Checks recounts the server figures with formulas. Records you cannot open are left out, and the Overview sheet says so.
      </Notice>
      <div className="mt-4">
        <DashboardFilters f={f as unknown as Parameters<typeof DashboardFilters>[0]["f"]} />
      </div>
      <div className="mb-4 max-w-xl">
        <Downloads
          title="Blank templates"
          files={[
            { name: "Agenda and minutes", path: "/templates/meeting-minutes", formats: [["docx", "Word"], ["pdf", "PDF"]] },
            { name: "Inspection record and incident report", path: "/templates/inspection-record", formats: [["docx", "Word"], ["pdf", "PDF"]] },
          ]}
        />
      </div>
      {list.isLoading ? (
        <LoadingBlock />
      ) : list.isError ? (
        <ErrorState error={list.error} />
      ) : (
        <>
          <Tabs label="Reports" value={key} onChange={(v) => f.set("report", v)} tabs={(list.data ?? []).map((r) => ({ id: r.key, label: r.title }))} />
          {rep.isLoading ? (
            <LoadingBlock />
          ) : rep.isError ? (
            <ErrorState error={rep.error} />
          ) : rep.data ? (
            <Card
              title={rep.data.title}
              actions={
                <Button
                  size="sm"
                  icon={<FileDown className="h-4 w-4" aria-hidden />}
                  loading={csvBusy}
                  onClick={async () => {
                    setCsvBusy(true);
                    try {
                      await downloadFile(`/reports/${key}`, { ...params, format: "csv" });
                    } catch (e) {
                      toast.error(e);
                    } finally {
                      setCsvBusy(false);
                    }
                  }}
                >
                  Download CSV
                </Button>
              }
            >
              <p className="mb-3 text-sm text-slate-700">
                {rep.data.definition} Period {fmtDate(rep.data.period_from)} – {fmtDate(rep.data.period_to)} · generated {fmtDateTime(rep.data.generated_at)}.
              </p>
              {rep.data.rows.length === 0 ? (
                <EmptyState title="No rows for these filters" />
              ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full text-sm">
                    <caption className="sr-only">{rep.data.title}</caption>
                    <thead className="bg-slate-50">
                      <tr>
                        {Object.keys(rep.data.rows[0])
                          .filter((c) => c !== "link")
                          .map((c) => (
                            <th key={c} scope="col" className="px-2 py-1.5 text-left text-xs font-semibold text-slate-600">
                              {label(c)}
                            </th>
                          ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {rep.data.rows.map((r, i) => (
                        <tr key={i}>
                          {Object.entries(r)
                            .filter(([c]) => c !== "link")
                            .map(([c, v], j) => (
                              <td key={c} className="px-2 py-1.5">
                                {j === 0 && r.link ? (
                                  <Link to={String(r.link)} className="text-teal-800 hover:underline">
                                    {cell(v)}
                                  </Link>
                                ) : (
                                  cell(v)
                                )}
                              </td>
                            ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          ) : null}
        </>
      )}
    </>
  );
}
