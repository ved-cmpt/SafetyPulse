import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  CalendarCheck,
  ClipboardCheck,
  FileText,
  GitPullRequestArrow,
  HelpCircle,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu,
  RotateCcw,
  Search,
  Settings,
  ShieldCheck,
  TrendingUp,
  Users,
  X,
  History,
} from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { fmtDateTime, label } from "../lib/format";
import { can } from "../lib/permissions";
import type { SearchResult } from "../lib/types";
import { Button, cx, Dialog, ErrorState, LoadingBlock, Notice } from "../components/ui";
import { useToast } from "../components/Toast";
import { useMe, usePersonas, useSession } from "./session";
import { Logo } from "../pages/Landing";

// ---- session gate --------------------------------------------------------------------------------
export function SessionGate({ children }: { children: ReactNode }) {
  const { status, error, startDemo, refresh } = useSession();
  const [starting, setStarting] = useState(false);
  const toast = useToast();
  if (status === "loading") {
    return (
      <div className="mx-auto max-w-md p-10">
        <LoadingBlock label="Checking your demo session…" />
      </div>
    );
  }
  if (status === "error") {
    return (
      <div className="mx-auto max-w-md p-10">
        <ErrorState error={error} onRetry={() => void refresh()} />
      </div>
    );
  }
  if (status === "anonymous") {
    return (
      <main id="main" className="flex min-h-screen items-center justify-center bg-slate-100 p-6">
        <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <Logo />
          <h1 className="mt-4 text-lg font-semibold">Start a private demo workspace</h1>
          <p className="mt-2 text-sm text-slate-700">
            You don’t have an active demo session (it may have expired after inactivity). Starting a demo creates a fresh, private copy of the fictional sample organization just for this browser.
          </p>
          <Button
            variant="primary"
            className="mt-5 w-full"
            loading={starting}
            onClick={async () => {
              setStarting(true);
              try {
                await startDemo();
              } catch (e) {
                toast.error(e);
              } finally {
                setStarting(false);
              }
            }}
          >
            Start demo
          </Button>
          <p className="mt-3 text-xs text-slate-500">All people, records and documents are fictional. No sign-up or personal data required.</p>
          <Link to="/" className="mt-4 inline-block text-sm text-teal-800 underline">
            Back to the overview
          </Link>
        </div>
      </main>
    );
  }
  return <>{children}</>;
}

// ---- navigation ----------------------------------------------------------------------------------
interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  cap?: string;
}

const NAV: Array<{ heading: string; items: NavItem[] }> = [
  {
    heading: "Overview",
    items: [
      { to: "/app/dashboard", label: "Dashboard", icon: <LayoutDashboard className="h-4 w-4" />, cap: "dashboard.view" },
      { to: "/app/reports", label: "Reports & export", icon: <BarChart3 className="h-4 w-4" />, cap: "reports.view" },
    ],
  },
  {
    heading: "Governance",
    items: [
      { to: "/app/programs", label: "Programs", icon: <ShieldCheck className="h-4 w-4" />, cap: "programs.view" },
      { to: "/app/obligations", label: "Obligations", icon: <CalendarCheck className="h-4 w-4" />, cap: "obligations.view" },
      { to: "/app/documents", label: "Documents", icon: <FileText className="h-4 w-4" />, cap: "documents.view" },
      { to: "/app/reviews", label: "Reviews", icon: <ClipboardCheck className="h-4 w-4" />, cap: "reviews.view" },
      { to: "/app/committees", label: "Committees", icon: <Users className="h-4 w-4" />, cap: "committees.view" },
    ],
  },
  {
    heading: "Follow-up",
    items: [
      { to: "/app/actions", label: "Actions", icon: <ListChecks className="h-4 w-4" />, cap: "actions.view" },
      { to: "/app/changes", label: "Change management", icon: <GitPullRequestArrow className="h-4 w-4" />, cap: "changes.view" },
      { to: "/app/improvements", label: "Improvements", icon: <TrendingUp className="h-4 w-4" />, cap: "improvements.view" },
    ],
  },
  {
    heading: "Workspace",
    items: [
      { to: "/app/notifications", label: "Notifications", icon: <Bell className="h-4 w-4" /> },
      { to: "/app/audit", label: "Audit search", icon: <History className="h-4 w-4" />, cap: "audit.search" },
      { to: "/app/admin", label: "Demo administration", icon: <Settings className="h-4 w-4" />, cap: "admin.manage" },
      { to: "/app/guide", label: "Demo guide", icon: <BookOpen className="h-4 w-4" /> },
    ],
  },
];

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const me = useMe();
  const viewer = { id: me.user.id, role: me.user.role, capabilities: me.capabilities };
  return (
    <nav aria-label="Main" className="flex h-full flex-col bg-navy-900 text-slate-200">
      <div className="flex items-center gap-2 px-4 py-4">
        <Logo dark />
      </div>
      <div className="flex-1 space-y-5 overflow-y-auto px-3 pb-6">
        {NAV.map((g) => {
          const items = g.items.filter((i) => !i.cap || can(viewer, i.cap));
          if (!items.length) return null;
          return (
            <div key={g.heading}>
              <p className="px-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">{g.heading}</p>
              <ul className="mt-1 space-y-0.5">
                {items.map((i) => (
                  <li key={i.to}>
                    <NavLink
                      to={i.to}
                      onClick={onNavigate}
                      className={({ isActive }) =>
                        cx(
                          "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm",
                          isActive ? "bg-navy-700 font-medium text-white shadow-[inset_3px_0_0_#2dd4bf]" : "text-slate-300 hover:bg-navy-800 hover:text-white",
                        )
                      }
                    >
                      <span aria-hidden>{i.icon}</span>
                      {i.label}
                      {i.to === "/app/notifications" && me.unread_notifications > 0 ? (
                        <span className="ml-auto rounded-full bg-teal-400 px-1.5 text-xs font-semibold text-navy-950">{me.unread_notifications}</span>
                      ) : null}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
      <div className="border-t border-navy-800 px-4 py-3 text-xs text-slate-400">Fictional demo data · not a compliance system of record</div>
    </nav>
  );
}

// ---- header widgets ------------------------------------------------------------------------------
function GlobalSearch() {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [open, setOpen] = useState(false);
  const listId = useId();
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (timer.current) clearTimeout(timer.current);
    if (q.trim().length < 2) {
      setResults(null);
      return;
    }
    timer.current = setTimeout(async () => {
      try {
        const r = await api.get<{ results: SearchResult[] }>("/search", { q: q.trim() });
        setResults(r.results);
        setOpen(true);
      } catch {
        setResults([]);
      }
    }, 250);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [q]);

  return (
    <form
      role="search"
      className="relative w-full max-w-md"
      onSubmit={(e) => {
        e.preventDefault();
        if (q.trim().length >= 2) {
          setOpen(false);
          navigate(`/app/search?q=${encodeURIComponent(q.trim())}`);
        }
      }}
    >
      <label htmlFor="global-search" className="sr-only">
        Search records you can access
      </label>
      <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
      <input
        id="global-search"
        type="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onFocus={() => results && setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        placeholder="Search codes and titles…"
        aria-controls={listId}
        aria-expanded={open}
        aria-autocomplete="list"
        role="combobox"
        className="w-full rounded-md border border-slate-300 bg-white py-2 pl-8 pr-3 text-sm"
      />
      {open && results ? (
        <ul id={listId} role="listbox" aria-label="Search results" className="absolute z-30 mt-1 max-h-80 w-full overflow-y-auto rounded-md border border-slate-200 bg-white py-1 shadow-lg">
          {results.length === 0 ? <li className="px-3 py-2 text-sm text-slate-600">No matching records you can access.</li> : null}
          {results.map((r) => (
            <li key={`${r.type}-${r.id}`} role="option" aria-selected={false}>
              <Link to={r.link} onClick={() => setOpen(false)} className="block px-3 py-1.5 text-sm hover:bg-slate-50">
                <span className="mr-1.5 rounded bg-slate-100 px-1 text-[10px] uppercase text-slate-600">{label(r.type)}</span>
                <span className="font-mono text-xs text-slate-600">{r.code}</span> {r.title}
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </form>
  );
}

function PersonaSwitcher() {
  const me = useMe();
  const { switchPersona } = useSession();
  const personas = usePersonas();
  const toast = useToast();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  return (
    <div className="flex items-center gap-2">
      <label htmlFor="persona-select" className="hidden text-xs font-medium text-slate-600 lg:block">
        Acting as <span className="text-[10px] uppercase text-amber-800">(demo persona)</span>
      </label>
      <select
        id="persona-select"
        aria-label="Switch demo persona"
        value={me.user.id}
        disabled={busy || personas.isLoading}
        onChange={async (e) => {
          setBusy(true);
          try {
            await switchPersona(e.target.value);
            const p = personas.data?.find((x) => x.id === e.target.value);
            toast.success(`Now acting as ${p?.display_name ?? "selected persona"} (${label(p?.role)})`);
            navigate("/app/dashboard");
          } catch (err) {
            toast.error(err);
          } finally {
            setBusy(false);
          }
        }}
        className="max-w-[15rem] rounded-md border border-slate-300 bg-white py-1.5 pl-2 pr-7 text-sm"
      >
        {(personas.data ?? [me.user]).map((p) => (
          <option key={p.id} value={p.id}>
            {p.display_name} — {label(p.role)}
          </option>
        ))}
      </select>
    </div>
  );
}

function DemoBanner() {
  const me = useMe();
  const { resetDemo, logout } = useSession();
  const toast = useToast();
  const navigate = useNavigate();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <div className="no-print flex flex-wrap items-center justify-between gap-2 border-b border-amber-200 bg-amber-50 px-4 py-1.5 text-xs text-amber-950">
      <p>
        <strong>Demo workspace</strong> · {me.workspace.name} · fictional data · {me.workspace.added_records}/{me.demo_limits.max_records} added records · session ends after{" "}
        {me.demo_limits.inactivity_minutes} min inactivity (by {fmtDateTime(me.session_expires_at)})
      </p>
      <div className="flex items-center gap-2">
        <button type="button" className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-medium underline hover:bg-amber-100" onClick={() => setConfirm(true)}>
          <RotateCcw className="h-3.5 w-3.5" aria-hidden />
          Reset demo
        </button>
        <button
          type="button"
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-medium underline hover:bg-amber-100"
          onClick={async () => {
            await logout();
            navigate("/");
          }}
        >
          <LogOut className="h-3.5 w-3.5" aria-hidden />
          End session
        </button>
      </div>
      <Dialog
        open={confirm}
        onClose={() => setConfirm(false)}
        title="Reset this demo workspace?"
        footer={
          <>
            <Button onClick={() => setConfirm(false)}>Cancel</Button>
            <Button
              variant="danger"
              loading={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await resetDemo();
                  setConfirm(false);
                  toast.success("Demo workspace reset to the original sample data.");
                  navigate("/app/dashboard");
                } catch (e) {
                  toast.error(e);
                } finally {
                  setBusy(false);
                }
              }}
            >
              Reset workspace
            </Button>
          </>
        }
      >
        <p className="text-sm text-slate-700">
          All changes you made in this private workspace will be discarded and replaced with fresh fictional sample data. Other visitors are not affected.
        </p>
      </Dialog>
    </div>
  );
}

export function AppShell() {
  const me = useMe();
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const qc = useQueryClient();
  const mainRef = useRef<HTMLElement>(null);

  useEffect(() => {
    setMobileOpen(false);
    mainRef.current?.scrollTo?.({ top: 0 });
  }, [location.pathname]);

  // refresh unread badge when navigating
  useEffect(() => {
    void qc.invalidateQueries({ queryKey: ["me"] });
  }, [location.pathname, qc]);

  return (
    <div className="flex h-screen overflow-hidden">
      <a href="#main" className="skip-link">
        Skip to main content
      </a>
      <aside className="no-print hidden w-60 shrink-0 lg:block">
        <Sidebar />
      </aside>
      {mobileOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setMobileOpen(false)} aria-hidden />
          <div className="absolute inset-y-0 left-0 w-64">
            <Sidebar onNavigate={() => setMobileOpen(false)} />
            <button type="button" onClick={() => setMobileOpen(false)} className="absolute right-2 top-3 rounded p-1 text-white" aria-label="Close menu">
              <X className="h-5 w-5" aria-hidden />
            </button>
          </div>
        </div>
      ) : null}
      <div className="flex min-w-0 flex-1 flex-col">
        <DemoBanner />
        <header className="no-print flex items-center gap-2 border-b border-slate-200 bg-white px-3 py-2 sm:px-4">
          <button type="button" className="rounded p-1.5 text-slate-700 hover:bg-slate-100 lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation menu">
            <Menu className="h-5 w-5" aria-hidden />
          </button>
          <div className="hidden min-w-0 md:block">
            <p className="truncate text-sm font-semibold text-slate-900">{me.workspace.name}</p>
            <p className="truncate text-xs text-slate-600">
              {label(me.user.role)} · scope: {me.scope.map((d) => d.code).join(", ")}
            </p>
          </div>
          <div className="flex flex-1 justify-center px-1">
            <GlobalSearch />
          </div>
          <PersonaSwitcher />
          <Link to="/app/notifications" className="relative rounded p-1.5 text-slate-700 hover:bg-slate-100" aria-label={`Notifications, ${me.unread_notifications} unread`}>
            <Bell className="h-5 w-5" aria-hidden />
            {me.unread_notifications > 0 ? (
              <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-red-600 px-1 text-center text-[10px] font-bold leading-4 text-white" aria-hidden>
                {me.unread_notifications > 99 ? "99+" : me.unread_notifications}
              </span>
            ) : null}
          </Link>
          <Link to="/app/guide" className="hidden rounded p-1.5 text-slate-700 hover:bg-slate-100 sm:block" aria-label="Help and demo guide">
            <HelpCircle className="h-5 w-5" aria-hidden />
          </Link>
        </header>
        <main id="main" ref={mainRef} tabIndex={-1} className="flex-1 overflow-y-auto bg-slate-50 px-3 py-5 sm:px-6">
          <div className="mx-auto max-w-7xl">
            {!me.workspace.is_demo ? <Notice tone="info">Local sample workspace.</Notice> : null}
            <Outlet />
          </div>
          <footer className="mx-auto mt-10 max-w-7xl border-t border-slate-200 pt-4 text-xs text-slate-500">
            <p className="flex items-center gap-1">
              <Activity className="h-3.5 w-3.5" aria-hidden /> SafetyPulse demo. Workflow statuses and metrics describe fictional internal records only and are not legal compliance assessments.
            </p>
          </footer>
        </main>
      </div>
    </div>
  );
}
