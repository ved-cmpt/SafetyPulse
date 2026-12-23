import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from "@tanstack/react-query";
import { api, ApiError, type QueryValue } from "./api";
import type { DeptRef, Page, PersonaOut, ProgramOut } from "./types";
import { useToast } from "../components/Toast";

/** GET a resource; key is derived from path + params so equal requests share the cache. */
export function useApi<T>(path: string | null, params?: Record<string, QueryValue>, options?: Partial<UseQueryOptions<T>>) {
  return useQuery<T>({
    queryKey: [path, params ?? {}],
    queryFn: ({ signal }) => api.get<T>(path as string, params, signal),
    enabled: path !== null,
    ...options,
  });
}

export function usePage<T>(path: string | null, params: Record<string, QueryValue>) {
  return useApi<Page<T>>(path, params, { placeholderData: (prev) => prev });
}

/**
 * Mutation that shows a toast, refreshes affected data (all queries — data is small and per-visitor), and
 * on 409 conflict reloads the latest server state so the user never acts on a stale record.
 */
export function useAction<TVars, TResult = unknown>(fn: (vars: TVars) => Promise<TResult>, opts?: { success?: string | ((r: TResult) => string); onSuccess?: (r: TResult) => void; silent?: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation<TResult, unknown, TVars>({
    mutationFn: fn,
    onSuccess: async (r) => {
      await qc.invalidateQueries();
      if (opts?.success && !opts.silent) toast.success(typeof opts.success === "function" ? opts.success(r) : opts.success);
      opts?.onSuccess?.(r);
    },
    onError: async (e) => {
      if (e instanceof ApiError && e.status === 409) await qc.invalidateQueries();
      if (!(e instanceof ApiError && Object.keys(e.fieldErrors).length > 0 && e.status === 422)) toast.error(e);
    },
  });
}

/** URL-backed filter state so filtered views are shareable. Changing a filter resets the page. */
export function useUrlFilters<K extends string>(keys: readonly K[]) {
  const [sp, setSp] = useSearchParams();
  const values = useMemo(() => {
    const v = {} as Record<K, string>;
    for (const k of keys) v[k] = sp.get(k) ?? "";
    return v;
  }, [sp, keys]);
  const page = Number(sp.get("page") ?? "1") || 1;
  const set = useCallback(
    (key: K | "page", value: string) => {
      setSp(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (value) next.set(key, value);
          else next.delete(key);
          if (key !== "page") next.delete("page");
          return next;
        },
        { replace: true },
      );
    },
    [setSp],
  );
  const clear = useCallback(() => setSp(new URLSearchParams(), { replace: true }), [setSp]);
  return { values, page, set, clear, raw: sp };
}

export function useDepartments() {
  return useApi<DeptRef[]>("/departments", undefined, { staleTime: 300_000 });
}

export function useUsers(params?: { role?: string; department_id?: string }) {
  return useApi<PersonaOut[]>("/users", params, { staleTime: 120_000 });
}

export function useProgramOptions() {
  return useApi<Page<ProgramOut>>("/programs", { page_size: 100, sort: "code" }, { staleTime: 60_000 });
}

export function optionsFrom<T extends { id: string }>(items: T[] | undefined, labelFn: (t: T) => string) {
  return (items ?? []).map((i) => ({ value: i.id, label: labelFn(i) }));
}

export function enumOptions(values: readonly string[], labelFn: (v: string) => string) {
  return values.map((v) => ({ value: v, label: labelFn(v) }));
}
