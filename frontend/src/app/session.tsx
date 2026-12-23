import { createContext, useCallback, useContext, useMemo, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, setCsrfToken } from "../lib/api";
import { setWorkspaceTimezone } from "../lib/format";
import type { MeOut, PersonaOut, WorkspaceInfo } from "../lib/types";
import type { Viewer } from "../lib/permissions";

export type Me = Omit<MeOut, "workspace"> & { workspace: WorkspaceInfo };

interface SessionValue {
  me: Me | null;
  viewer: Viewer | null;
  status: "loading" | "anonymous" | "ready" | "error";
  error: unknown;
  startDemo: () => Promise<void>;
  switchPersona: (userId: string) => Promise<void>;
  resetDemo: () => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<unknown>;
}

const SessionContext = createContext<SessionValue | null>(null);

export const ME_KEY = ["me"] as const;

export function SessionProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const meQuery = useQuery<Me | null>({
    queryKey: ME_KEY,
    queryFn: async () => {
      try {
        const me = await api.get<Me>("/me");
        setCsrfToken(me.csrf_token);
        setWorkspaceTimezone(me.workspace.timezone);
        return me;
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: false,
  });

  const startDemo = useCallback(async () => {
    const res = await api.post<{ csrf_token: string }>("/demo/sessions");
    setCsrfToken(res.csrf_token);
    // Keep the "me" query object (its observer must be notified); drop everything else from the old session.
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    const me = await api.get<Me>("/me");
    setCsrfToken(me.csrf_token);
    setWorkspaceTimezone(me.workspace.timezone);
    qc.setQueryData(ME_KEY, me);
  }, [qc]);

  const switchPersona = useCallback(
    async (userId: string) => {
      const me = await api.post<Me>("/demo/persona", { user_id: userId });
      setCsrfToken(me.csrf_token);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      qc.setQueryData(ME_KEY, me);
    },
    [qc],
  );

  const resetDemo = useCallback(async () => {
    await api.post("/demo/reset", { confirm: true });
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    await qc.refetchQueries({ queryKey: ME_KEY });
  }, [qc]);

  const logout = useCallback(async () => {
    try {
      await api.post("/logout");
    } finally {
      setCsrfToken(null);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      qc.setQueryData(ME_KEY, null);
    }
  }, [qc]);

  const me = meQuery.data ?? null;
  const value = useMemo<SessionValue>(() => {
    const status: SessionValue["status"] = meQuery.isLoading ? "loading" : meQuery.isError ? "error" : me ? "ready" : "anonymous";
    return {
      me,
      viewer: me ? { id: me.user.id, role: me.user.role, capabilities: me.capabilities } : null,
      status,
      error: meQuery.error,
      startDemo,
      switchPersona,
      resetDemo,
      logout,
      refresh: () => meQuery.refetch(),
    };
  }, [me, meQuery, startDemo, switchPersona, resetDemo, logout]);

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionValue {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used within SessionProvider");
  return ctx;
}

/** The signed-in persona; only call inside the authenticated app shell. */
export function useMe(): Me {
  const { me } = useSession();
  if (!me) throw new Error("No active demo session");
  return me;
}

export function usePersonas() {
  return useQuery({ queryKey: ["personas"], queryFn: () => api.get<PersonaOut[]>("/demo/personas"), staleTime: 60_000 });
}
