import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Button } from "./ui";

const ADMIN_NAV = [
  { to: "/admin", label: "Dashboard", end: true },
  { to: "/admin/exams", label: "Exams" },
  { to: "/admin/questions", label: "Question bank" },
  { to: "/admin/candidates", label: "Candidates" },
  { to: "/admin/audit", label: "Audit log" },
];

export function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const isAdmin = user?.role === "admin";

  const signOut = async () => { await logout(); nav("/login", { replace: true }); };

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center gap-6 px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="grid h-8 w-8 place-items-center rounded-lg bg-brand-600 text-sm font-bold text-white">A</div>
            <span className="text-sm font-semibold text-slate-900">Assessment Platform</span>
          </div>

          {isAdmin && (
            <nav className="hidden items-center gap-1 md:flex">
              {ADMIN_NAV.map((item) => (
                <NavLink key={item.to} to={item.to} end={item.end}
                         className={({ isActive }) =>
                           `rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                             isActive ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100"}`}>
                  {item.label}
                </NavLink>
              ))}
            </nav>
          )}

          <div className="ml-auto flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-medium text-slate-900">{user?.full_name}</p>
              <p className="text-xs capitalize text-slate-500">{user?.role}</p>
            </div>
            <Button variant="secondary" size="sm" onClick={signOut}>Sign out</Button>
          </div>
        </div>

        {isAdmin && (
          <nav className="flex gap-1 overflow-x-auto border-t border-slate-200 px-4 py-2 md:hidden">
            {ADMIN_NAV.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end}
                       className={({ isActive }) =>
                         `whitespace-nowrap rounded-lg px-3 py-1.5 text-sm ${
                           isActive ? "bg-brand-50 text-brand-700" : "text-slate-600"}`}>
                {item.label}
              </NavLink>
            ))}
          </nav>
        )}
      </header>

      <main className="mx-auto max-w-7xl px-4 py-8"><Outlet /></main>
    </div>
  );
}
