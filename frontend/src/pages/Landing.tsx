import { useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  ArrowRight,
  BarChart3,
  CalendarCheck,
  ClipboardCheck,
  FileSpreadsheet,
  FileText,
  GitPullRequestArrow,
  ListChecks,
  ShieldCheck,
  TrendingUp,
  Users,
} from "lucide-react";
import { useSession } from "../app/session";
import { useToast } from "../components/Toast";
import { Button, cx } from "../components/ui";

export function Logo({ dark }: { dark?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2">
      <svg viewBox="0 0 32 32" className="h-7 w-7" aria-hidden>
        <rect width="32" height="32" rx="7" fill={dark ? "#17365a" : "#0f2742"} />
        <path d="M5 17h5l3-7 5 13 3-6h6" fill="none" stroke="#2dd4bf" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className={cx("text-lg font-semibold tracking-tight", dark ? "text-white" : "text-navy-900")}>SafetyPulse</span>
    </span>
  );
}

const MODULES = [
  { icon: ShieldCheck, title: "HSE program register", text: "Programs with objectives, owners, review cycles and an activation and archive lifecycle with independent manager approval." },
  { icon: CalendarCheck, title: "Internal obligations & evidence", text: "Recurring internal commitments generate dated occurrences. Owners submit evidence; an independent reviewer accepts or returns it." },
  { icon: FileText, title: "Controlled documents", text: "Procedure revisions with immutable published versions, line-by-line comparison, print view and one effective version at a time." },
  { icon: ClipboardCheck, title: "Stakeholder reviews", text: "Review rounds tied to the exact content version. Edits invalidate stale approvals; authors cannot approve their own work." },
  { icon: Users, title: "Committees & meetings", text: "Agendas, attendance, minutes review and finalization, amendments with reasons and decisions that create tracked actions." },
  { icon: ListChecks, title: "Action tracking", text: "One action register for every source — reviews, obligations, meetings, changes and improvements — with independent verification." },
  { icon: GitPullRequestArrow, title: "Change management", text: "Impact assessment, versioned proposals, stakeholder approval, implementation actions and an effectiveness review before closure." },
  { icon: TrendingUp, title: "Improvement initiatives", text: "Baseline and target on the same metric definition, comparable measurement windows and documented lessons learned." },
  { icon: BarChart3, title: "Dashboards & reports", text: "Metrics computed from the live records with definitions, denominators, reporting period and as-of time. N/A when there is no data." },
  { icon: FileSpreadsheet, title: "Excel management workbook", text: "A filtered .xlsx export with an overview and one sheet per register, generated server-side with formula-injection protection." },
];

const STEPS = [
  ["Plan", "Define a program, its objectives and the internal obligations that prove it is being run."],
  ["Do", "Owners complete occurrences, draft procedure revisions and take actions from committee decisions."],
  ["Check", "Independent reviewers accept evidence, approve revisions and verify actions — never their own."],
  ["Act", "Changes and improvement initiatives close the loop with measured, comparable results."],
];

export function LandingPage() {
  const { status, startDemo } = useSession();
  const navigate = useNavigate();
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  const tryDemo = async () => {
    if (status === "ready") {
      navigate("/app/dashboard");
      return;
    }
    setBusy(true);
    try {
      await startDemo();
      navigate("/app/guide");
    } catch (e) {
      toast.error(e, "Could not start the demo.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-white">
      <a href="#main" className="skip-link">
        Skip to main content
      </a>
      <header className="border-b border-slate-200">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <Logo />
          <nav aria-label="Primary" className="flex items-center gap-3 text-sm">
            <a href="#modules" className="hidden text-slate-700 hover:text-teal-800 sm:inline">
              Modules
            </a>
            <a href="#limitations" className="hidden text-slate-700 hover:text-teal-800 sm:inline">
              Demo limitations
            </a>
            <Button variant="primary" onClick={tryDemo} loading={busy}>
              {status === "ready" ? "Open demo" : "Try the demo"}
            </Button>
          </nav>
        </div>
      </header>
      <main id="main">
        <section className="bg-navy-900 text-white">
          <div className="mx-auto grid max-w-6xl gap-10 px-4 py-16 md:grid-cols-[1.2fr_1fr] md:py-20">
            <div>
              <p className="text-sm font-medium uppercase tracking-wider text-teal-300">Corporate HSE governance</p>
              <h1 className="mt-3 text-3xl font-semibold leading-tight sm:text-4xl">
                One traceable workspace for HSE programs, procedures, committee decisions and change.
              </h1>
              <p className="mt-4 max-w-xl text-slate-300">
                HSE teams often track programs, procedure revisions, meeting decisions, evidence and action lists across disconnected documents and spreadsheets — so ownership, deadlines and the history behind a change are hard to establish. SafetyPulse links them in one role-aware workflow with real persisted records.
              </p>
              <div className="mt-7 flex flex-wrap items-center gap-3">
                <Button variant="primary" className="bg-teal-500 text-navy-950 hover:bg-teal-400" onClick={tryDemo} loading={busy}>
                  {status === "ready" ? "Continue your demo" : "Try the demo"} <ArrowRight className="h-4 w-4" aria-hidden />
                </Button>
                <span className="text-sm text-slate-300">No sign-up. A private workspace with fictional data is created for you.</span>
              </div>
            </div>
            <div className="rounded-xl border border-navy-700 bg-navy-800 p-5">
              <h2 className="text-sm font-semibold text-teal-200">What you can do in five minutes</h2>
              <ol className="mt-3 space-y-3 text-sm text-slate-200">
                <li><strong className="text-white">1.</strong> Submit evidence for a quarterly internal obligation, then accept it as the independent reviewer.</li>
                <li><strong className="text-white">2.</strong> Revise a procedure, request changes, resubmit, approve and publish — the old version is superseded.</li>
                <li><strong className="text-white">3.</strong> Record a committee decision that creates an action, then verify it as someone else.</li>
                <li><strong className="text-white">4.</strong> Take a change request through impact assessment, approval and implementation.</li>
                <li><strong className="text-white">5.</strong> Download the Excel management workbook and watch the dashboard update.</li>
              </ol>
              <p className="mt-4 text-xs text-slate-400">Switch between ten fictional personas to see role-based permissions and independent approvals.</p>
            </div>
          </div>
        </section>

        <section id="modules" className="mx-auto max-w-6xl px-4 py-14" aria-labelledby="modules-title">
          <h2 id="modules-title" className="text-2xl font-semibold text-slate-900">Core modules</h2>
          <p className="mt-2 max-w-2xl text-slate-600">Every module below is backed by the database, enforces permissions on the server and appears in the audit history.</p>
          <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {MODULES.map((m) => (
              <li key={m.title} className="rounded-lg border border-slate-200 p-4">
                <m.icon className="h-5 w-5 text-teal-700" aria-hidden />
                <h3 className="mt-2 font-semibold text-slate-900">{m.title}</h3>
                <p className="mt-1 text-sm text-slate-600">{m.text}</p>
              </li>
            ))}
          </ul>
        </section>

        <section className="bg-slate-50" aria-labelledby="workflow-title">
          <div className="mx-auto max-w-6xl px-4 py-14">
            <h2 id="workflow-title" className="text-2xl font-semibold text-slate-900">How the workflow fits together</h2>
            <ol className="mt-8 grid gap-4 md:grid-cols-4">
              {STEPS.map(([t, d], i) => (
                <li key={t} className="rounded-lg border border-slate-200 bg-white p-4">
                  <p className="text-xs font-semibold uppercase tracking-wide text-teal-700">Step {i + 1}</p>
                  <h3 className="mt-1 font-semibold">{t}</h3>
                  <p className="mt-1 text-sm text-slate-600">{d}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="limitations" className="mx-auto max-w-6xl px-4 py-14" aria-labelledby="limits-title">
          <h2 id="limits-title" className="text-2xl font-semibold text-slate-900">Demo limitations</h2>
          <ul className="mt-4 max-w-3xl list-disc space-y-2 pl-5 text-slate-700">
            <li>All organizations, people, programs, procedures and obligations are fictional. Sample procedure text must not be used as workplace safety instructions.</li>
            <li>Obligations are illustrative internal requirements — not statutory obligations. Metrics describe internal workflow status and are not a legal compliance assessment or certification.</li>
            <li>Each visitor gets a private workspace that expires after inactivity. Added records and exports are rate limited. Notifications are in-app only; no email is sent.</li>
            <li>Approvals are recorded by synthetic personas and are not electronic signatures. The audit log is application-level, not a certified tamper-proof record.</li>
          </ul>
          <div className="mt-8">
            <Button variant="primary" onClick={tryDemo} loading={busy}>
              {status === "ready" ? "Open demo" : "Start your private demo"} <ArrowRight className="h-4 w-4" aria-hidden />
            </Button>
          </div>
        </section>
      </main>
      <footer className="border-t border-slate-200 bg-slate-50">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-sm text-slate-600 sm:flex-row sm:items-center sm:justify-between">
          <p>SafetyPulse — a demonstration using fictional data.</p>
          <p>
            <Link to="/app/guide" className="underline hover:text-teal-800">
              Demo guide
            </Link>
          </p>
        </div>
      </footer>
    </div>
  );
}
