import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Button, ErrorBoundary, Icon, IconButton } from "./ui";
import { CommandPalette } from "./CommandPalette";
import { ago, useLiveState } from "../lib/live";

const NAV = [
  { to: "/admin", label: "Dashboard", icon: "dashboard", end: true },
  { to: "/admin/exams", label: "Exams", icon: "exams" },
  { to: "/admin/questions", label: "Question bank", icon: "bank" },
  { to: "/admin/forms", label: "Forms", icon: "form" },
  { to: "/admin/settings/mail", label: "Email", icon: "mail" },
  { to: "/admin/audit", label: "Audit log", icon: "audit" },
];

/* ------------------------------------------------------------- breadcrumbs -- */
/**
 * The name of the thing an id in the path refers to.
 *
 * "Admin > Exams" was the trail on every exam, which is the same trail the list
 * of exams has — so it said where you could have been rather than where you
 * were, and the way back was a guess. A page that loads a named object calls
 * useCrumb with its name, and the id segment is replaced by it.
 */
const CrumbCtx = createContext<{ set: (v: Record<string, string>) => void }>({ set: () => {} });

/**
 * Name the ids in the current path.
 *
 * Keyed by the segment, because a path can hold more than one of them: a
 * candidate lives at /admin/exams/12/candidates/34, and naming "the id" got
 * both of those called the same thing.
 */
export function useCrumb(names: Record<string, string | null | undefined>) {
  const { set } = useContext(CrumbCtx);
  const key = JSON.stringify(names);
  useEffect(() => {
    const clean: Record<string, string> = {};
    for (const [id, label] of Object.entries(names)) {
      if (id && label) clean[String(id)] = label;
    }
    set(clean);
    return () => set({});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, set]);
}

export function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const [named, setNamed] = useState<Record<string, string>>({});
  const loc = useLocation();
  const isAdmin = user?.role === "admin";

  useEffect(() => { setOpen(false); }, [loc.pathname]);

  const signOut = async () => { await logout(); nav("/login", { replace: true }); };
  const initials = (user?.full_name ?? "?").split(" ").map((p) => p[0]).slice(0, 2).join("");

  const crumbs = useCrumbs(loc.pathname, named);
  const parent = crumbs.length > 1 ? crumbs[crumbs.length - 2] : null;
  const crumbApi = useMemo(() => ({ set: setNamed }), []);

  // A candidate has one destination, so a sidebar for it would be furniture.
  if (!isAdmin) {
    return (
      <div className="min-h-screen bg-app">
        <header className="sticky top-0 z-30 border-b border-line bg-surface/85 backdrop-blur">
          <div className="mx-auto flex h-14 max-w-5xl items-center gap-4 px-4">
            <Brand />
            <div className="ml-auto flex items-center gap-2">
              <div className="hidden text-right sm:block">
                <p className="text-[13px] font-medium leading-tight text-ink">{user?.full_name}</p>
                <p className="text-xs text-ink-muted">Candidate</p>
              </div>
              <Button variant="secondary" size="sm" onClick={signOut}>Sign out</Button>
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-5xl px-4 py-8">
          <ErrorBoundary key={loc.pathname}><Outlet /></ErrorBoundary>
        </main>
      </div>
    );
  }

  return (
    <CrumbCtx.Provider value={crumbApi}>
      <div className="min-h-screen bg-app">
        <CommandPalette />

        {/* ----------------------------------------------------- sidebar -- */}
        <aside className={`fixed inset-y-0 left-0 z-40 flex w-[236px] flex-col border-r border-line
                           bg-surface transition-transform lg:translate-x-0
                           ${open ? "translate-x-0" : "-translate-x-full"}`}>
          <div className="flex h-14 items-center border-b border-line px-5"><Brand /></div>

          <nav className="flex-1 space-y-0.5 overflow-y-auto p-3">
            <p className="px-3 pb-1.5 pt-2 text-2xs font-semibold uppercase tracking-wider text-ink-faint">
              Manage
            </p>
            {NAV.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end}
                       className={({ isActive }) =>
                         `group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13px]
                          font-medium transition ${isActive
                            ? "bg-accent-soft text-accent-text"
                            : "text-ink-muted hover:bg-hover hover:text-ink"}`}>
                {({ isActive }) => (
                  <>
                    {isActive && (
                      <span className="absolute inset-y-1.5 -left-3 w-0.5 rounded-r bg-accent" />
                    )}
                    <Icon name={item.icon} className="h-[17px] w-[17px]" />
                    {item.label}
                  </>
                )}
              </NavLink>
            ))}
          </nav>

          <div className="border-t border-line p-3">
            <div className="flex items-center gap-2.5 rounded-lg px-2 py-2">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-accent-soft
                               text-xs font-semibold text-accent-text">{initials}</span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-medium leading-tight text-ink">{user?.full_name}</p>
                <p className="truncate text-xs text-ink-muted">{user?.email}</p>
              </div>
            </div>
            <Button variant="secondary" size="sm" className="mt-1.5 w-full" onClick={signOut}>
              Sign out
            </Button>
          </div>
        </aside>

        {open && <div className="fixed inset-0 z-30 bg-slate-950/40 lg:hidden" onClick={() => setOpen(false)} />}

        {/* -------------------------------------------------------- body -- */}
        <div className="lg:pl-[236px]">
          <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-line
                             bg-app/85 px-4 backdrop-blur lg:px-8">
            <button onClick={() => setOpen(true)} aria-label="Open navigation"
                    className="grid h-8 w-8 place-items-center rounded-lg text-ink-muted hover:bg-hover lg:hidden">
              <Icon name="menu" className="h-4 w-4" />
            </button>

            {/* Up to the parent, not back through history: you may have arrived
                here from the command palette, where "back" is not a place. */}
            {parent && (
              <IconButton icon="back" label={`Back to ${parent.label}`}
                          onClick={() => nav(parent.to)} />
            )}

            <Breadcrumbs crumbs={crumbs} />

            <div className="ml-auto flex items-center gap-2">
              <LiveChip />
              <button
                onClick={() => window.dispatchEvent(new KeyboardEvent("keydown",
                  { key: "k", ctrlKey: true, bubbles: true }))}
                className="hidden items-center gap-2 rounded-lg border border-line bg-surface px-2.5
                           py-1.5 text-[13px] text-ink-faint transition hover:bg-hover sm:flex">
                <Icon name="search" className="h-3.5 w-3.5" />
                Search
                <span className="kbd ml-2">&#8984;K</span>
              </button>
            </div>
          </header>

          {/* clip, not hidden: hidden would make this a scroll container and the
            sticky rails and action bars inside it would stick to the wrong
            thing. A dense table scrolls inside its own card; it does not get
            to move the page. */}
        <main className="mx-auto min-w-0 max-w-[1440px] overflow-x-clip px-4 py-6
                         lg:px-8 2xl:max-w-[1800px]">
          <ErrorBoundary key={loc.pathname}><Outlet /></ErrorBoundary>
        </main>
        </div>
      </div>
    </CrumbCtx.Provider>
  );
}

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5">
      <span className="grid h-7 w-7 place-items-center rounded-lg bg-accent text-[13px]
                       font-bold text-white">A</span>
      <span className="text-[13px] font-semibold tracking-tight text-ink">Assessment</span>
    </Link>
  );
}

interface Crumb { label: string; to: string }

const LABELS: Record<string, string> = {
  admin: "Admin", exams: "Exams", questions: "Question bank",
  audit: "Audit log", attempts: "Submission", monitor: "Monitor", forms: "Forms",
  settings: "Settings", mail: "Email",
  candidates: "Candidates", new: "New",
  results: "Results", review: "Review queue",
};

/** Derived from the path, so no page has to remember to pass one. */
function useCrumbs(pathname: string, named: Record<string, string>): Crumb[] {
  return useMemo(() => {
    const parts = pathname.split("/").filter(Boolean);
    if (parts[0] !== "admin") return [];

    const crumbs: Crumb[] = [];
    let path = "";
    for (const part of parts) {
      path += `/${part}`;
      // An id is a thing, not a place: it is named by whatever page loaded it.
      crumbs.push(/^\d+$/.test(part)
        ? { label: named[part] ?? "…", to: path }
        : { label: LABELS[part] ?? part, to: path });
    }
    return crumbs;
  }, [pathname, named]);
}

function Breadcrumbs({ crumbs }: { crumbs: Crumb[] }) {
  if (crumbs.length === 0) return null;
  return (
    <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-[13px]">
      {crumbs.map((c, i) => (
        <span key={c.to} className="flex min-w-0 items-center gap-1.5">
          {i > 0 && <Icon name="chevron" className="h-3 w-3 shrink-0 text-ink-faint" />}
          {i === crumbs.length - 1 ? (
            <span className="truncate font-medium text-ink" aria-current="page">{c.label}</span>
          ) : (
            <Link to={c.to} className="truncate text-ink-muted transition hover:text-ink">{c.label}</Link>
          )}
        </span>
      ))}
    </nav>
  );
}

/** How fresh what you are looking at is, and a way to stop it moving. */
function LiveChip() {
  const { paused, setPaused, lastAt, refreshNow } = useLiveState();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(t);
  }, []);

  if (!lastAt && !paused) return null;

  return (
    <div className="hidden items-center gap-1 rounded-lg border border-line bg-surface pl-2 pr-1
                    text-xs text-ink-muted sm:flex">
      <button onClick={() => setPaused(!paused)}
              title={paused ? "Resume live updates" : "Pause live updates"}
              className="flex items-center gap-1.5 py-1.5 transition hover:text-ink">
        <span className={`h-1.5 w-1.5 rounded-full ${paused ? "bg-ink-faint" : "bg-ok"}`} />
        {paused ? "paused" : ago(lastAt, now) || "live"}
      </button>
      <IconButton icon="refresh" label="Refresh now" className="h-6 w-6"
                  onClick={() => refreshNow()} />
    </div>
  );
}

/** Standard page header, so every screen opens the same way. */
export function PageHeader({ title, subtitle, actions, meta }: {
  title: string; subtitle?: string; actions?: React.ReactNode; meta?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-[22px] font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-[13px] text-ink-muted">{subtitle}</p>}
        {meta && <div className="mt-2 flex flex-wrap items-center gap-2">{meta}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
