import { useState } from "react";
import { Download } from "lucide-react";
import { downloadFile, type QueryValue } from "../lib/api";
import { useToast } from "./Toast";
import { Button, Card } from "./ui";

export interface FileOffer {
  name: string;
  path: string;
  formats: Array<["docx" | "pdf" | "pptx" | "xlsx", string]>;
  params?: Record<string, QueryValue>;
}

/** Files built on request from the saved records this persona may open. */
export function Downloads({ title, files, note }: { title: string; files: FileOffer[]; note?: string }) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const get = async (f: FileOffer, format: string) => {
    setBusy(f.name + format);
    try {
      const name = await downloadFile(f.path, format === "xlsx" ? f.params : { ...f.params, format });
      toast.success(`Downloaded ${name}`);
    } catch (e) {
      toast.error(e, "The file could not be created.");
    } finally {
      setBusy(null);
    }
  };
  return (
    <Card title={title} bodyClassName="p-0">
      <ul className="divide-y divide-slate-200">
        {files.map((f) => (
          <li key={f.name} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 text-sm">
            <span>{f.name}</span>
            <span className="flex gap-1.5">
              {f.formats.map(([format, text]) => (
                <Button key={format} size="sm" loading={busy === f.name + format} disabled={!!busy} icon={<Download className="h-3.5 w-3.5" aria-hidden />} aria-label={`${f.name}, ${text}`} onClick={() => void get(f, format)}>
                  {text}
                </Button>
              ))}
            </span>
          </li>
        ))}
      </ul>
      {note ? <p className="border-t border-slate-200 px-4 py-2 text-xs text-slate-600">{note}</p> : null}
    </Card>
  );
}
