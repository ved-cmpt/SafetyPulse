import { lazy, Suspense, type ReactNode } from "react";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "../lib/api";
import { SessionProvider } from "./session";
import { ToastProvider } from "../components/Toast";
import { LoadingBlock } from "../components/ui";
import { AppShell, SessionGate } from "./Shell";
import { LandingPage } from "../pages/Landing";
import { NotFoundPage, RouteError } from "../pages/NotFound";

const DashboardPage = lazy(() => import("../features/dashboard/DashboardPage"));
const ProgramsPage = lazy(() => import("../features/programs/ProgramsPage"));
const ProgramFormPage = lazy(() => import("../features/programs/ProgramFormPage"));
const ProgramDetailPage = lazy(() => import("../features/programs/ProgramDetailPage"));
const ObligationsPage = lazy(() => import("../features/obligations/ObligationsPage"));
const ObligationFormPage = lazy(() => import("../features/obligations/ObligationFormPage"));
const ObligationDetailPage = lazy(() => import("../features/obligations/ObligationDetailPage"));
const OccurrenceDetailPage = lazy(() => import("../features/obligations/OccurrenceDetailPage"));
const DocumentsPage = lazy(() => import("../features/documents/DocumentsPage"));
const DocumentFormPage = lazy(() => import("../features/documents/DocumentFormPage"));
const DocumentDetailPage = lazy(() => import("../features/documents/DocumentDetailPage"));
const DocumentVersionPage = lazy(() => import("../features/documents/DocumentVersionPage"));
const DocumentPrintPage = lazy(() => import("../features/documents/DocumentPrintPage"));
const ReviewsPage = lazy(() => import("../features/reviews/ReviewsPage"));
const ReviewDetailPage = lazy(() => import("../features/reviews/ReviewDetailPage"));
const CommitteesPage = lazy(() => import("../features/committees/CommitteesPage"));
const CommitteeFormPage = lazy(() => import("../features/committees/CommitteeFormPage"));
const CommitteeDetailPage = lazy(() => import("../features/committees/CommitteeDetailPage"));
const MeetingFormPage = lazy(() => import("../features/committees/MeetingFormPage"));
const MeetingDetailPage = lazy(() => import("../features/committees/MeetingDetailPage"));
const MeetingPrintPage = lazy(() => import("../features/committees/MeetingPrintPage"));
const ActionsPage = lazy(() => import("../features/actions/ActionsPage"));
const ActionFormPage = lazy(() => import("../features/actions/ActionFormPage"));
const ActionDetailPage = lazy(() => import("../features/actions/ActionDetailPage"));
const ChangesPage = lazy(() => import("../features/changes/ChangesPage"));
const ChangeFormPage = lazy(() => import("../features/changes/ChangeFormPage"));
const ChangeDetailPage = lazy(() => import("../features/changes/ChangeDetailPage"));
const ImprovementsPage = lazy(() => import("../features/improvements/ImprovementsPage"));
const ImprovementFormPage = lazy(() => import("../features/improvements/ImprovementFormPage"));
const ImprovementDetailPage = lazy(() => import("../features/improvements/ImprovementDetailPage"));
const ReportsPage = lazy(() => import("../features/reports/ReportsPage"));
const NotificationsPage = lazy(() => import("../features/notifications/NotificationsPage"));
const AuditSearchPage = lazy(() => import("../features/admin/AuditSearchPage"));
const AdminPage = lazy(() => import("../features/admin/AdminPage"));
const GuidePage = lazy(() => import("../features/guide/GuidePage"));
const CasePage = lazy(() => import("../features/cases/CasePage"));
const QueuePage = lazy(() => import("../features/cases/QueuePage"));
const SearchPage = lazy(() => import("../features/search/SearchPage"));

function Lazy({ children }: { children: ReactNode }) {
  return <Suspense fallback={<LoadingBlock label="Loading page…" rows={6} />}>{children}</Suspense>;
}

const el = (node: ReactNode) => <Lazy>{node}</Lazy>;

export const routes = [
  { path: "/", element: <LandingPage />, errorElement: <RouteError /> },
  {
    path: "/app/documents/:id/print",
    element: <SessionGate>{el(<DocumentPrintPage />)}</SessionGate>,
    errorElement: <RouteError />,
  },
  {
    path: "/app/meetings/:id/print",
    element: <SessionGate>{el(<MeetingPrintPage />)}</SessionGate>,
    errorElement: <RouteError />,
  },
  {
    path: "/app",
    element: (
      <SessionGate>
        <AppShell />
      </SessionGate>
    ),
    errorElement: <RouteError />,
    children: [
      { index: true, element: <Navigate to="dashboard" replace /> },
      { path: "dashboard", element: el(<DashboardPage />) },
      { path: "programs", element: el(<ProgramsPage />) },
      { path: "programs/new", element: el(<ProgramFormPage />) },
      { path: "programs/:id", element: el(<ProgramDetailPage />) },
      { path: "programs/:id/edit", element: el(<ProgramFormPage />) },
      { path: "obligations", element: el(<ObligationsPage />) },
      { path: "obligations/new", element: el(<ObligationFormPage />) },
      { path: "obligations/:id", element: el(<ObligationDetailPage />) },
      { path: "obligations/:id/edit", element: el(<ObligationFormPage />) },
      { path: "occurrences/:id", element: el(<OccurrenceDetailPage />) },
      { path: "documents", element: el(<DocumentsPage />) },
      { path: "documents/new", element: el(<DocumentFormPage />) },
      { path: "documents/:id", element: el(<DocumentDetailPage />) },
      { path: "documents/:id/versions/:version", element: el(<DocumentVersionPage />) },
      { path: "reviews", element: el(<ReviewsPage />) },
      { path: "reviews/:id", element: el(<ReviewDetailPage />) },
      { path: "committees", element: el(<CommitteesPage />) },
      { path: "committees/new", element: el(<CommitteeFormPage />) },
      { path: "committees/:id", element: el(<CommitteeDetailPage />) },
      { path: "committees/:id/edit", element: el(<CommitteeFormPage />) },
      { path: "meetings/new", element: el(<MeetingFormPage />) },
      { path: "meetings/:id", element: el(<MeetingDetailPage />) },
      { path: "actions", element: el(<ActionsPage />) },
      { path: "actions/new", element: el(<ActionFormPage />) },
      { path: "actions/:id", element: el(<ActionDetailPage />) },
      { path: "changes", element: el(<ChangesPage />) },
      { path: "changes/new", element: el(<ChangeFormPage />) },
      { path: "changes/:id", element: el(<ChangeDetailPage />) },
      { path: "changes/:id/edit", element: el(<ChangeFormPage />) },
      { path: "changes/:id/revise", element: el(<ChangeFormPage />) },
      { path: "improvements", element: el(<ImprovementsPage />) },
      { path: "improvements/new", element: el(<ImprovementFormPage />) },
      { path: "improvements/:id", element: el(<ImprovementDetailPage />) },
      { path: "reports", element: el(<ReportsPage />) },
      { path: "notifications", element: el(<NotificationsPage />) },
      { path: "audit", element: el(<AuditSearchPage />) },
      { path: "admin", element: el(<AdminPage />) },
      { path: "case", element: el(<CasePage key="starting" kind="starting" />) },
      { path: "case/completed", element: el(<CasePage key="completed" kind="completed" />) },
      { path: "queue", element: el(<QueuePage />) },
      { path: "guide", element: el(<GuidePage />) },
      { path: "search", element: el(<SearchPage />) },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
  { path: "*", element: <NotFoundPage standalone /> },
];

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: false,
        retry: (count, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
      },
    },
  });
}

const queryClient = makeQueryClient();
const router = createBrowserRouter(routes);

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <SessionProvider>
          <RouterProvider router={router} />
        </SessionProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}
