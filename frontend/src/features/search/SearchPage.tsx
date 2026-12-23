import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { label } from "../../lib/format";
import { useApi } from "../../lib/hooks";
import type { SearchResult } from "../../lib/types";
import { Badge, Button, EmptyState, ErrorState, LoadingBlock, PageHeader, TextInput } from "../../components/ui";

export default function SearchPage() {
  const [sp, setSp] = useSearchParams();
  const q = sp.get("q") ?? "";
  const [draft, setDraft] = useState(q);
  const res = useApi<{ results: SearchResult[] }>(q.trim().length >= 2 ? "/search" : null, { q: q.trim() });
  return (
    <>
      <PageHeader title="Search" subtitle="Search codes and titles across programs, obligations, documents, reviews, meetings, actions, changes and improvements you can access." />
      <form
        role="search"
        className="mb-4 flex max-w-xl items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setSp(draft.trim() ? { q: draft.trim() } : {});
        }}
      >
        <TextInput label="Search term" type="search" value={draft} onChange={(e) => setDraft(e.target.value)} wrapperClassName="flex-1" placeholder="e.g. PRC-003 or ladder" />
        <Button type="submit" variant="primary">
          Search
        </Button>
      </form>
      {q.trim().length < 2 ? (
        <p className="text-sm text-slate-600">Enter at least two characters.</p>
      ) : res.isLoading ? (
        <LoadingBlock />
      ) : res.isError ? (
        <ErrorState error={res.error} />
      ) : !res.data?.results.length ? (
        <EmptyState title={`No results for “${q}”`}>Records outside your departments are not shown.</EmptyState>
      ) : (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white" aria-label="Search results">
          {res.data.results.map((r) => (
            <li key={`${r.type}-${r.id}`} className="flex items-center gap-3 p-3">
              <Badge tone="neutral">{label(r.type)}</Badge>
              <Link to={r.link} className="text-sm text-teal-900 hover:underline">
                <span className="font-mono text-xs text-slate-600">{r.code}</span> {r.title}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
