import { Link, isRouteErrorResponse, useRouteError } from "react-router";

export function NotFoundPage({ standalone }: { standalone?: boolean }) {
  const body = (
    <div className="mx-auto max-w-lg py-16 text-center">
      <p className="text-sm font-semibold text-teal-700">404</p>
      <h1 className="mt-1 text-2xl font-semibold">Page not found</h1>
      <p className="mt-2 text-slate-600">The page does not exist, or the record is not visible to the current persona.</p>
      <Link to={standalone ? "/" : "/app/dashboard"} className="mt-5 inline-block rounded-md bg-teal-700 px-4 py-2 text-sm font-medium text-white">
        {standalone ? "Go to the overview" : "Back to the dashboard"}
      </Link>
    </div>
  );
  return standalone ? <main id="main">{body}</main> : body;
}

export function RouteError() {
  const err = useRouteError();
  const message = isRouteErrorResponse(err) ? `${err.status} ${err.statusText}` : err instanceof Error ? err.message : "Unknown error";
  return (
    <main id="main" className="mx-auto max-w-lg py-16 text-center">
      <h1 className="text-2xl font-semibold">Something went wrong</h1>
      <p className="mt-2 text-slate-600">{message}</p>
      <a href="/app/dashboard" className="mt-5 inline-block rounded-md bg-teal-700 px-4 py-2 text-sm font-medium text-white">
        Reload the app
      </a>
    </main>
  );
}
