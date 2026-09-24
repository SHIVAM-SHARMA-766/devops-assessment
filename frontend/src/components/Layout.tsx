import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Button } from "./ui";

/** Inline SVG rather than an icon package: five icons is not worth a dependency. */
const Icon = ({ path }: { path: string }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7}
       strokeLinecap="round" strokeLinejoin="round" className="h-[18px] w-[18px] shrink-0"
       aria-hidden>
    <path d={path} />
  </svg>
);

const NAV = [
  { to: "/admin", label: "Dashboard", end: true,
    icon: "M3 12h7V3H3v9zm0 9h7v-7H3v7zm11 0h7V12h-7v9zm0-18v7h7V3h-7z" },
  { to: "/admin/exams", label: "Exams",
    icon: "M4 4h16v16H4zM8 9h8M8 13h8M8 17h5" },
  { to: "/admin/questions", label: "Question bank",
    icon: "M12 3l9 4.5-9 4.5-9-4.5L12 3zM3 12l9 4.5 9-4.5M3 16.5L12 21l9-4.5" },
  { to: "/admin/candidates", label: "Candidates",
    icon: "M16 19v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2M9 9a4 4 0 100-8 4 4 0 000 8zm13 10v-2a4 4 0 00-3-3.87M16 1.13a4 4 0 010 7.75" },
  { to: "/admin/audit", label: "Audit log",
    icon: "M12 8v5l3 2M21 12a9 9 0 11-18 0 9 9 0 0118 0z" },
];

export function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const isAdmin = user?.role === "admin";

  const signOut = async () => { await logout(); nav("/login", { replace: true }); };
  const initials = (user?.full_name ?? "?").split(" ").map((p) => p[0]).slice(0, 2).join("");

  // Candidates get a single page; a sidebar for one destination is clutter.
  if (!isAdmin) {
    return (
      <div className="min-h-screen bg-slate-50">
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-5xl items-center gap-4 px-4 py-3">
            <Brand />
            <div className="ml-auto flex items-center gap-3">
              <UserChip name={user?.full_name} role={user?.role} initials={initials} />
              <Button variant="secondary" size="sm" onClick={signOut}>Sign out</Button>
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-5xl px-4 py-8"><Outlet /></main>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-100">
      {/* ------------------------------------------------------- sidebar -- */}
      <aside className={`fixed inset-y-0 left-0 z-40 w-60 border-r border-slate-200 bg-white
                         transition-transform lg:translate-x-0
                         ${open ? "translate-x-0" : "-translate-x-full"}`}>
        <div className="flex h-16 items-center border-b border-slate-200 px-5"><Brand /></div>
        <nav className="space-y-0.5 p-3">
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.end} onClick={() => setOpen(false)}
                     className={({ isActive }) =>
                       `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                         isActive
                           ? "bg-brand-50 text-brand-700"
                           : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"}`}>
              <Icon path={item.icon} />
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="absolute inset-x-0 bottom-0 border-t border-slate-200 p-3">
          <div className="flex items-center gap-3 rounded-lg px-2 py-2">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-brand-100 text-xs font-semibold text-brand-700">
              {initials}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-slate-900">{user?.full_name}</p>
              <p className="text-xs text-slate-500">Administrator</p>
            </div>
          </div>
          <Button variant="secondary" size="sm" className="mt-2 w-full" onClick={signOut}>
            Sign out
          </Button>
        </div>
      </aside>

      {open && <div className="fixed inset-0 z-30 bg-slate-900/40 lg:hidden"
                    onClick={() => setOpen(false)} />}

      {/* ---------------------------------------------------------- body -- */}
      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open navigation"
                  className="rounded-lg p-2 text-slate-600 hover:bg-slate-100">
            <Icon path="M4 6h16M4 12h16M4 18h16" />
          </button>
          <Brand />
        </header>
        <main className="mx-auto max-w-[1400px] px-4 py-8 lg:px-8"><Outlet /></main>
      </div>
    </div>
  );
}

function Brand() {
  return (
    <div className="flex items-center gap-2.5">
      <div className="grid h-8 w-8 place-items-center rounded-lg bg-brand-600 text-sm font-bold text-white">A</div>
      <span className="text-sm font-semibold text-slate-900">Assessment</span>
    </div>
  );
}

function UserChip({ name, role, initials }: { name?: string; role?: string; initials: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="hidden text-right sm:block">
        <p className="text-sm font-medium text-slate-900">{name}</p>
        <p className="text-xs capitalize text-slate-500">{role}</p>
      </div>
      <span className="grid h-8 w-8 place-items-center rounded-full bg-brand-100 text-xs font-semibold text-brand-700">
        {initials}
      </span>
    </div>
  );
}

/** Standard page header so every admin screen starts the same way. */
export function PageHeader({ title, subtitle, actions, breadcrumb }: {
  title: string; subtitle?: string; actions?: React.ReactNode; breadcrumb?: React.ReactNode;
}) {
  return (
    <div className="mb-6">
      {breadcrumb && <div className="mb-2 text-xs text-slate-500">{breadcrumb}</div>}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}
