import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { useSession } from "../app/session";
import caseWide from "../assets/landing/case-wide.webp";
import casePhone from "../assets/landing/case-phone.webp";
import compareWide from "../assets/landing/compare-wide.webp";
import comparePhone from "../assets/landing/compare-phone.webp";
import dashboardWide from "../assets/landing/dashboard-wide.webp";
import dashboardPhone from "../assets/landing/dashboard-phone.webp";
import decisionsWide from "../assets/landing/decisions-wide.webp";
import decisionsPhone from "../assets/landing/decisions-phone.webp";
import occurrencesWide from "../assets/landing/occurrences-wide.webp";
import occurrencesPhone from "../assets/landing/occurrences-phone.webp";
import submissionsWide from "../assets/landing/submissions-wide.webp";
import submissionsPhone from "../assets/landing/submissions-phone.webp";
import { Logo, SIMULATION_LABEL } from "../components/Logo";
import { useToast } from "../components/Toast";
import { Button } from "../components/ui";

type Size = [width: number, height: number];

/** Pixel sizes of the captured images, so that the page does not move while they load. */
const SIZES: Record<string, [Size, Size]> = {
  compare: [[984, 1250], [732, 1985]],
  decisions: [[984, 927], [732, 1858]],
  submissions: [[984, 486], [732, 728]],
};

function Shot({ wide, phone, size, phoneSize, alt, eager }: { wide: string; phone: string; size: Size; phoneSize: Size; alt: string; eager?: boolean }) {
  return (
    <picture className="block">
      <source media="(max-width: 639px)" srcSet={phone} width={phoneSize[0]} height={phoneSize[1]} />
      <img src={wide} width={size[0]} height={size[1]} alt={alt} loading={eager ? "eager" : "lazy"} className="block h-auto w-full border border-rule bg-white" />
    </picture>
  );
}

function Feature({ title, text, children, wide }: { title: string; text: string; children: ReactNode; wide?: boolean }) {
  return (
    <section className={wide ? "border-t border-rule py-12" : "grid gap-6 border-t border-rule py-12 lg:grid-cols-[20rem_1fr] lg:gap-12"}>
      <div className={wide ? "mb-6 max-w-2xl" : ""}>
        <h3 className="text-xl font-semibold">{title}</h3>
        <p className="mt-2 text-ink-soft">{text}</p>
      </div>
      <div className="min-w-0 space-y-4">{children}</div>
    </section>
  );
}

const PROBLEMS = [
  ["Scattered lists", "Actions live in one spreadsheet, evidence in an inbox and decisions in last month's minutes."],
  ["Unclear ownership", "A finding says “resolved”. Nobody can say who checked it, or when."],
  ["Lost history", "The procedure changed, but the reason and the approval are hard to find."],
];

const ROLES = [
  ["HSE coordinator", "Runs reviews and meetings, checks evidence and publishes approved revisions."],
  ["HSE manager", "Approves changes, reviews minutes and sees every program in scope."],
  ["Program owner", "Keeps programs current, submits evidence and completes assigned actions."],
  ["Reviewer", "Comments on and approves the exact revisions sent to them."],
  ["Viewer", "Reads published procedures and the dashboard. Drafts stay hidden."],
];

const QUESTIONS = [
  ["Is any of this real?", "No. The organization, people, records and figures are fictional. The sample procedures cover recordkeeping and are not site safety instructions."],
  ["Do I need an account?", "No. The demo creates a private workspace for your browser. It expires on its own, and you can reset it at any time."],
  ["Can someone approve their own work?", "No. The server refuses it for every role, so evidence, actions, minutes and revisions are always checked by a second person."],
  ["What can I download?", "The management workbook in Excel, the program proposal and committee packet in Word or PDF, and briefing slides in PowerPoint or PDF. Each is built from the records you can open."],
  ["Does it show legal compliance?", "No. It tracks internal commitments and whether their records are complete."],
];

export function LandingPage() {
  const { status, startDemo } = useSession();
  const navigate = useNavigate();
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);

  const open = async (target: string, whenStarted = target) => {
    if (status === "ready") {
      navigate(target);
      return;
    }
    setBusy(target);
    try {
      await startDemo();
      navigate(whenStarted);
    } catch (e) {
      toast.error(e, "Could not start the demo.");
    } finally {
      setBusy(null);
    }
  };
  const demoButton = (
    <Button variant="primary" onClick={() => void open("/app/dashboard", "/app/guide")} loading={busy === "/app/dashboard"} disabled={!!busy}>
      {status === "ready" ? "Open demo" : "Try the demo"}
    </Button>
  );
  const caseButton = (
    <Button onClick={() => void open("/app/case")} loading={busy === "/app/case"} disabled={!!busy}>
      Open case study
    </Button>
  );

  return (
    <div className="min-h-screen bg-white">
      <a href="#main" className="skip-link">
        Skip to main content
      </a>
      <header className="sticky top-0 z-20 border-b border-rule bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-2.5">
          <Logo />
          <nav aria-label="Primary" className="flex items-center gap-6 text-sm">
            {[["#features", "Features"], ["#roles", "Roles"], ["#questions", "Questions"]].map(([href, text]) => (
              <a key={href} href={href} className="hidden text-ink-soft hover:text-teal-800 hover:underline md:inline">
                {text}
              </a>
            ))}
            {demoButton}
          </nav>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-6xl px-4 [&_section]:scroll-mt-16">
        <section className="pt-12 pb-14 sm:pt-16">
          <h1 className="max-w-3xl text-3xl font-semibold leading-tight sm:text-[2.75rem]">Close a safety finding only when the record can prove it.</h1>
          <p className="mt-4 max-w-2xl text-lg text-ink-soft">
            SafetyPulse links HSE programs, procedure revisions, committee decisions and follow-up actions, each with an owner, evidence and an independent check.
          </p>
          <div className="mt-6 flex flex-wrap items-center gap-3">
            {demoButton}
            {caseButton}
            <span className="text-sm text-ink-soft">No sign-up. All records are fictional.</span>
          </div>
          <div className="mt-10">
            <Shot wide={caseWide} phone={casePhone} size={[1920, 1200]} phoneSize={[780, 1520]} eager alt="Case page for a finding marked resolved without evidence. It shows the decision needed, the gap in the record and a list of next steps with the person responsible for each." />
          </div>
        </section>

        <section className="border-t border-rule py-12" aria-labelledby="problem-title">
          <h2 id="problem-title" className="text-2xl font-semibold">
            Where follow-up gets lost
          </h2>
          <dl className="mt-6 grid gap-6 md:grid-cols-3 md:gap-10">
            {PROBLEMS.map(([title, text]) => (
              <div key={title}>
                <dt className="font-semibold">{title}</dt>
                <dd className="mt-1 text-ink-soft">{text}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="features" aria-labelledby="features-title">
          <h2 id="features-title" className="border-t border-rule pt-12 pb-8 text-2xl font-semibold">
            From decision to verified action
          </h2>
          <Feature title="Procedure revisions" text="Compare any two revisions line by line. An approval applies only to the exact text that was reviewed, and the published version stays in force until its replacement is approved.">
            <Shot wide={compareWide} phone={comparePhone} size={SIZES.compare[0]} phoneSize={SIZES.compare[1]} alt="Comparison of revisions 1.0 and 2.0 of a drill debrief procedure, with removed lines in red and added lines in green." />
          </Feature>
          <Feature wide title="Obligations and evidence" text="Recurring commitments create dated tasks. The owner submits evidence, and someone else accepts it or returns it with a reason.">
            <Shot wide={occurrencesWide} phone={occurrencesPhone} size={[1920, 1200]} phoneSize={[780, 1520]} alt="Register of due obligations with owner, reviewer, due date and status. Overdue items are marked." />
          </Feature>
          <Feature title="Decisions that get done" text="A committee decision creates an action with an owner and a due date. Each attempt stays on the record, including the ones that were returned.">
            <Shot wide={decisionsWide} phone={decisionsPhone} size={SIZES.decisions[0]} phoneSize={SIZES.decisions[1]} alt="Three committee decisions with their linked actions, owners, due dates and verified status." />
            <Shot wide={submissionsWide} phone={submissionsPhone} size={SIZES.submissions[0]} phoneSize={SIZES.submissions[1]} alt="Two completion attempts for action ACT-101. The first was returned because it had no evidence. The second was verified." />
          </Feature>
          <Feature wide title="Dashboard and Excel workbook" text="See what is due, overdue or waiting for a decision. The workbook uses the same filters and figures, and recounts them with formulas so you can check.">
            <Shot wide={dashboardWide} phone={dashboardPhone} size={[1920, 1200]} phoneSize={[780, 1520]} alt="Management dashboard with filters, lists of due and overdue work, upcoming meetings and the Export Excel workbook button." />
          </Feature>
        </section>

        <section id="roles" className="border-t border-rule py-12" aria-labelledby="roles-title">
          <h2 id="roles-title" className="text-2xl font-semibold">
            What each role sees
          </h2>
          <p className="mt-2 text-ink-soft">Switch between people in the demo to try each one.</p>
          <dl className="mt-6 border-t border-rule">
            {ROLES.map(([role, text]) => (
              <div key={role} className="grid gap-1 border-b border-rule py-3 sm:grid-cols-[14rem_1fr]">
                <dt className="font-semibold">{role}</dt>
                <dd className="text-ink-soft">{text}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="questions" className="border-t border-rule py-12" aria-labelledby="questions-title">
          <h2 id="questions-title" className="text-2xl font-semibold">
            Questions
          </h2>
          <dl className="mt-6 grid gap-x-12 gap-y-7 md:grid-cols-2">
            {QUESTIONS.map(([question, answer]) => (
              <div key={question}>
                <dt className="font-semibold">{question}</dt>
                <dd className="mt-1 text-ink-soft">{answer}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="border-t border-rule py-14" aria-labelledby="start-title">
          <h2 id="start-title" className="text-2xl font-semibold">
            Follow one finding from note to verified action
          </h2>
          <p className="mt-2 max-w-2xl text-ink-soft">The case study opens with a finding that says “resolved” and nothing to support it. Take the next step yourself, or read the completed case.</p>
          <div className="mt-6 flex flex-wrap gap-3">
            {demoButton}
            {caseButton}
          </div>
        </section>
      </main>
      <footer className="border-t border-rule bg-paper">
        <div className="mx-auto flex max-w-6xl flex-col gap-1 px-4 py-5 text-sm text-ink-soft sm:flex-row sm:justify-between">
          <p>{SIMULATION_LABEL}</p>
          <p>Not for workplace use.</p>
        </div>
      </footer>
    </div>
  );
}
