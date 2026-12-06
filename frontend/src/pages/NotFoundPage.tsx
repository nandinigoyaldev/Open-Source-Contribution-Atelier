import { Link, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { suggestRoutes } from "../app/routeSuggestions";

export function NotFoundPage({ routes = [] }: { routes?: readonly string[] }) {
  const { pathname } = useLocation();
  const { t } = useTranslation();
  const suggestions = suggestRoutes(pathname, routes);
  return (
    <div className="min-h-[85vh] flex items-center justify-center p-4">
      <div className="w-full max-w-2xl mx-auto">
        <div className="text-center mb-6">
          <span className="font-black text-xs bg-accent text-black px-4 py-2 rounded-full border-2 border-black rotate-[-2deg] inline-block shadow-sm">
            ROUTE MISSING
          </span>
        </div>

        <div className="bg-white rounded-[2rem] border-4 border-black shadow-card-lg p-8 sm:p-12 relative overflow-hidden">
          <div className="absolute -top-10 -right-10 h-40 w-40 rounded-full bg-surface-high opacity-40 border-4 border-black"></div>
          <div className="absolute -bottom-12 -left-12 h-44 w-44 rounded-full bg-primary-container opacity-60 border-4 border-black"></div>

          <div className="relative">
            <p className="font-mono text-[11px] uppercase tracking-[0.3em] text-muted">
              Error 404
            </p>
            <h1 className="text-5xl sm:text-6xl font-black tracking-tight mt-3">
              This corridor doesn&apos;t exist.
            </h1>
            <p className="mt-4 text-muted text-lg">
              The page you requested isn&apos;t in the atelier. Let&apos;s get
              you back to the home base.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-4">
              {suggestions.length > 0 ? (
                <div className="w-full">
                  <h2 className="font-bold">
                    {t("notFound.suggestions", "Did you mean?")}
                  </h2>
                  <ul className="flex flex-wrap gap-4">
                    {suggestions.map((path) => (
                      <li key={path}>
                        <Link className="font-semibold underline" to={path}>
                          {path}
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : (
                <Link className="font-semibold underline" to="/search">
                  {t("notFound.search", "Search the atelier")}
                </Link>
              )}
              <Link
                to="/"
                className="inline-flex items-center justify-center rounded-2xl border-4 border-black bg-primary px-6 py-4 font-black text-black text-lg shadow-card hover:-translate-y-0.5 active:translate-y-0.5 active:shadow-card-sm transition-all uppercase tracking-wide"
              >
                Back to Home
              </Link>
              <div className="text-sm font-semibold text-muted">
                Tip: check your URL spelling.
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default NotFoundPage;
