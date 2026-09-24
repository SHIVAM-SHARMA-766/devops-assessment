import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { Button, Field } from "../components/ui";
import { useToast } from "../lib/toast";
import { useAuth } from "./AuthContext";

function Shell({ title, subtitle, children, footer }: {
  title: string; subtitle: string; children: React.ReactNode; footer: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen">
      <div className="hidden w-1/2 flex-col justify-between bg-gradient-to-br from-brand-700 via-brand-600 to-brand-800 p-12 text-white lg:flex">
        <div className="flex items-center gap-2.5">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-white/15 font-bold">A</div>
          <span className="text-lg font-semibold">Assessment Platform</span>
        </div>
        <div>
          <h1 className="text-4xl font-semibold leading-tight">
            Technical hiring,<br />measured properly.
          </h1>
          <p className="mt-4 max-w-md text-brand-100">
            Multiple choice, short answers, real Linux terminals and code that
            actually runs — scored automatically, reviewed by a human when it matters.
          </p>
          <ul className="mt-8 space-y-2 text-sm text-brand-100">
            {["Isolated Linux environment per candidate",
              "Server-authoritative exam timer",
              "Automatic evaluation with manual override"].map((t) => (
              <li key={t} className="flex items-center gap-2">
                <span className="grid h-5 w-5 place-items-center rounded-full bg-white/20 text-xs">✓</span>{t}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-brand-200">Internal use only.</p>
      </div>

      <div className="flex w-full items-center justify-center p-6 lg:w-1/2">
        <div className="w-full max-w-sm">
          <h2 className="text-2xl font-semibold">{title}</h2>
          <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
          <div className="mt-8 space-y-4">{children}</div>
          <div className="mt-6 text-center text-sm text-slate-500">{footer}</div>
        </div>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { user, login } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (user) return <Navigate to={user.role === "admin" ? "/admin" : "/exams"} replace />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const u = await login(email.trim(), password);
      toast.success(`Welcome back, ${u.full_name.split(" ")[0]}`);
      nav(loc.state?.from ?? (u.role === "admin" ? "/admin" : "/exams"), { replace: true });
    } catch (err: any) {
      setError(err.message || "Could not sign in");
    } finally { setBusy(false); }
  };

  return (
    <Shell title="Sign in" subtitle="Use the account you registered with."
           footer={<>No account yet? <Link className="font-medium text-brand-600 hover:underline" to="/register">Register</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email">
          <input className="input" type="email" required autoFocus autoComplete="email"
                 value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
        </Field>
        <Field label="Password">
          <input className="input" type="password" required autoComplete="current-password"
                 value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
        <Button type="submit" size="lg" loading={busy} className="w-full">Sign in</Button>
      </form>
    </Shell>
  );
}

export function RegisterPage() {
  const { user, register } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const [form, setForm] = useState({ email: "", full_name: "", password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (user) return <Navigate to={user.role === "admin" ? "/admin" : "/exams"} replace />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (form.password.length < 8) { setError("Password must be at least 8 characters"); return; }
    setBusy(true); setError("");
    try {
      await register(form.email.trim(), form.full_name.trim(), form.password);
      toast.success("Account created");
      nav("/exams", { replace: true });
    } catch (err: any) {
      setError(err.message || "Could not register");
    } finally { setBusy(false); }
  };

  return (
    <Shell title="Create your account" subtitle="Register to take your assigned assessment."
           footer={<>Already registered? <Link className="font-medium text-brand-600 hover:underline" to="/login">Sign in</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Full name">
          <input className="input" required autoFocus value={form.full_name}
                 onChange={(e) => setForm({ ...form, full_name: e.target.value })} placeholder="Asha Verma" />
        </Field>
        <Field label="Email">
          <input className="input" type="email" required value={form.email}
                 onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="you@company.com" />
        </Field>
        <Field label="Password" hint="At least 8 characters.">
          <input className="input" type="password" required autoComplete="new-password" value={form.password}
                 onChange={(e) => setForm({ ...form, password: e.target.value })} placeholder="••••••••" />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
        <Button type="submit" size="lg" loading={busy} className="w-full">Create account</Button>
      </form>
    </Shell>
  );
}
