import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { CheckCircle2, AlertCircle, X } from "lucide-react";
import { ApiError } from "../lib/api";
import { cx } from "./ui";

interface Toast {
  id: number;
  kind: "success" | "error";
  message: string;
  detail?: string;
}

interface ToastApi {
  success: (message: string) => void;
  error: (err: unknown, fallback?: string) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

export function describeError(err: unknown, fallback = "Something went wrong."): { message: string; detail?: string } {
  if (err instanceof ApiError) {
    let message = err.message || fallback;
    if (err.isConflict) message = `${message} The record changed since you opened it — the latest version has been reloaded; review it and try again.`;
    const fields = Object.entries(err.fieldErrors)
      .map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`)
      .join("; ");
    const detail = [fields, err.requestId ? `Request ID ${err.requestId}` : ""].filter(Boolean).join(" · ");
    return { message, detail: detail || undefined };
  }
  if (err instanceof Error) return { message: err.message || fallback };
  return { message: fallback };
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const push = useCallback(
    (t: Omit<Toast, "id">) => {
      const id = Date.now() + Math.random();
      setToasts((list) => [...list.slice(-3), { ...t, id }]);
      setTimeout(() => dismiss(id), t.kind === "error" ? 9000 : 4500);
    },
    [dismiss],
  );
  const api = useMemo<ToastApi>(
    () => ({
      success: (message) => push({ kind: "success", message }),
      error: (err, fallback) => push({ kind: "error", ...describeError(err, fallback) }),
    }),
    [push],
  );
  return (
    <ToastContext.Provider value={api}>
      {children}
      <div aria-live="polite" aria-atomic="false" className="pointer-events-none fixed inset-x-0 bottom-4 z-50 flex flex-col items-center gap-2 px-4 sm:items-end">
        {toasts.map((t) => (
          <div
            key={t.id}
            role={t.kind === "error" ? "alert" : "status"}
            className={cx(
              "pointer-events-auto flex w-full max-w-md items-start gap-2 rounded-md border px-3 py-2 text-sm shadow-lg",
              t.kind === "error" ? "border-red-300 bg-red-50 text-red-950" : "border-emerald-300 bg-emerald-50 text-emerald-950",
            )}
          >
            {t.kind === "error" ? <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> : <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />}
            <div className="min-w-0 flex-1">
              <p>{t.message}</p>
              {t.detail ? <p className="mt-0.5 text-xs opacity-80">{t.detail}</p> : null}
            </div>
            <button type="button" onClick={() => dismiss(t.id)} aria-label="Dismiss notification" className="rounded p-0.5 hover:bg-black/5">
              <X className="h-4 w-4" aria-hidden />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used within ToastProvider");
  return ctx;
}
