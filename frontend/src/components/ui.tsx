import React, { createContext, useContext, useEffect, useId, useRef, useState } from "react";

import { reportClientError } from "../lib/report";

/* ------------------------------------------------------------------ icons -- */
/** Inline strokes rather than an icon package: a dozen glyphs is not a
 *  dependency, and these all share one stroke weight so they sit together. */
export const ICONS: Record<string, string> = {
  dashboard: "M3 12h7V3H3v9zm0 9h7v-7H3v7zm11 0h7V12h-7v9zm0-18v7h7V3h-7z",
  exams: "M4 4h16v16H4zM8 9h8M8 13h8M8 17h5",
  bank: "M12 3l9 4.5-9 4.5-9-4.5L12 3zM3 12l9 4.5 9-4.5M3 16.5L12 21l9-4.5",
  audit: "M12 8v5l3 2M21 12a9 9 0 11-18 0 9 9 0 0118 0z",
  search: "M21 21l-4.3-4.3M17 10a7 7 0 11-14 0 7 7 0 0114 0z",
  plus: "M12 5v14M5 12h14",
  close: "M18 6L6 18M6 6l12 12",
  chevron: "M9 18l6-6-6-6",
  menu: "M4 6h16M4 12h16M4 18h16",
  sun: "M12 3v2M12 19v2M5 12H3M21 12h-2M6.3 6.3L4.9 4.9M19.1 19.1l-1.4-1.4M6.3 17.7l-1.4 1.4M19.1 4.9l-1.4 1.4M16 12a4 4 0 11-8 0 4 4 0 018 0z",
  moon: "M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z",
  users: "M16 19v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2M9 9a4 4 0 100-8 4 4 0 000 8z",
  check: "M20 6L9 17l-5-5",
  warning: "M12 9v4M12 17h.01M10.3 3.9L1.8 18a2 2 0 001.7 3h17a2 2 0 001.7-3L14.7 3.9a2 2 0 00-3.4 0z",
  trash: "M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6",
  play: "M5 3l14 9-14 9V3z",
  refresh: "M23 4v6h-6M1 20v-6h6M3.5 9a9 9 0 0114.8-3.4L23 10M1 14l4.7 4.4A9 9 0 0020.5 15",
  download: "M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M7 10l5 5 5-5M12 15V3",
  clock: "M12 7v5l3 2M21 12a9 9 0 11-18 0 9 9 0 0118 0z",
  flag: "M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1zM4 22v-7",
  copy: "M8 8h11v13H8zM16 8V3H5v13h3",
  form: "M8 3H6a2 2 0 00-2 2v14a2 2 0 002 2h12a2 2 0 002-2V5a2 2 0 00-2-2h-2M9 3h6v3H9zM9 12h6M9 16h4",
  back: "M19 12H5M12 19l-7-7 7-7",
  lock: "M5 11h14v10H5zM8 11V7a4 4 0 118 0v4",
  alert: "M12 9v4M12 17h.01M10.3 3.9L1.8 18a2 2 0 001.7 3h17a2 2 0 001.7-3L14.7 3.9a2 2 0 00-3.4 0z",
  filter: "M3 5h18M7 12h10M10 19h4",
  terminal: "M4 4h16v16H4zM8 9l3 3-3 3M13 15h4",
  code: "M9 18l-6-6 6-6M15 6l6 6-6 6",
  mail: "M3 6h18v12H3zM3 7l9 6 9-6",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7-10-7-10-7zM12 15a3 3 0 100-6 3 3 0 000 6z",
  chart: "M3 3v18h18M7 15l3-4 3 3 5-7",
};

export function Icon({ name, className = "h-[18px] w-[18px]" }: { name: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7}
         strokeLinecap="round" strokeLinejoin="round"
         className={`shrink-0 ${className}`} aria-hidden>
      <path d={ICONS[name] ?? ""} />
    </svg>
  );
}

/* ----------------------------------------------------------------- theme -- */
/**
 * One theme.
 *
 * A dark mode existed and followed the operating system, which meant a
 * candidate whose laptop was in dark mode sat a different-looking exam from the
 * person beside them — and every screenshot sent to support showed a different
 * application. An assessment is read once, in a hall, under someone else's
 * lighting: one set of colours is the feature.
 */
export function ThemeProvider({ children }: { children: React.ReactNode }) {
  useEffect(() => {
    document.documentElement.dataset.theme = "light";
    // Anyone who toggled the old switch still carries dark in their browser.
    try { localStorage.removeItem("theme"); } catch { /* private mode */ }
  }, []);
  return <>{children}</>;
}

/* ---------------------------------------------------------------- button -- */
type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "success" | "subtle";
  size?: "xs" | "sm" | "md" | "lg";
  loading?: boolean;
  icon?: string;
};

const VARIANTS: Record<string, string> = {
  primary: "bg-accent text-ink-inverse hover:bg-accent-hover disabled:opacity-50 shadow-sm",
  secondary: "surface text-ink hover:bg-hover disabled:opacity-50",
  subtle: "bg-sunken text-ink hover:bg-hover disabled:opacity-50",
  ghost: "text-ink-muted hover:bg-hover hover:text-ink disabled:opacity-40",
  danger: "bg-danger text-ink-inverse hover:opacity-90 disabled:opacity-50",
  success: "bg-ok text-ink-inverse hover:opacity-90 disabled:opacity-50",
};
const SIZES: Record<string, string> = {
  xs: "h-7 px-2 text-xs gap-1",
  sm: "h-8 px-2.5 text-[13px] gap-1.5",
  md: "h-9 px-3.5 text-sm gap-2",
  lg: "h-11 px-5 text-sm gap-2",
};

export function Button({ variant = "primary", size = "md", loading, icon,
                         children, className = "", disabled, ...rest }: ButtonProps) {
  return (
    <button {...rest} disabled={disabled || loading}
            className={`inline-flex items-center justify-center rounded-lg font-medium transition
                        disabled:cursor-not-allowed ${VARIANTS[variant]} ${SIZES[size]} ${className}`}>
      {loading ? <Spinner className="h-3.5 w-3.5" />
               : icon ? <Icon name={icon} className="h-4 w-4" /> : null}
      {children}
    </button>
  );
}

export function IconButton({ icon, label, ...rest }: ButtonProps & { icon: string; label: string }) {
  return (
    <button {...rest} aria-label={label} title={label}
            className={`grid h-8 w-8 place-items-center rounded-lg text-ink-muted transition
                        hover:bg-hover hover:text-ink disabled:pointer-events-none
                        disabled:opacity-30 ${rest.className ?? ""}`}>
      <Icon name={icon} className="h-4 w-4" />
    </button>
  );
}

export function Spinner({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg className={`animate-spin ${className}`} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle className="opacity-20" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-90" fill="currentColor" d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z" />
    </svg>
  );
}

/* ----------------------------------------------------------------- badge -- */
const TONES: Record<string, string> = {
  slate: "bg-sunken text-ink-muted ring-line",
  green: "bg-ok-soft text-ok ring-ok/25",
  red: "bg-danger-soft text-danger ring-danger/25",
  amber: "bg-warn-soft text-warn ring-warn/25",
  blue: "bg-info-soft text-info ring-info/25",
  indigo: "bg-accent-soft text-accent-text ring-accent/25",
};

export function Badge({ tone = "slate", children, dot }: {
  tone?: keyof typeof TONES; children: React.ReactNode; dot?: boolean;
}) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs
                      font-medium ring-1 ring-inset ${TONES[tone]}`}>
      {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ card -- */
export function Card({ title, subtitle, actions, children, className = "",
                       padded = true, dense }: {
  title?: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode;
  children: React.ReactNode; className?: string; padded?: boolean; dense?: boolean;
}) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className={`flex items-start justify-between gap-4 border-b border-line
                            ${dense ? "px-4 py-3" : "px-5 py-4"}`}>
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-semibold leading-6 text-ink">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-[13px] text-ink-muted">{subtitle}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={padded ? (dense ? "p-4" : "p-5") : ""}>{children}</div>
    </section>
  );
}

/** Compact metric. Reads left to right in a row without dominating the page. */
export function Stat({ label, value, tone = "slate", hint, icon }: {
  label: string; value: React.ReactNode; tone?: keyof typeof TONES;
  hint?: string; icon?: string;
}) {
  const accent: Record<string, string> = {
    slate: "text-ink", green: "text-ok", red: "text-danger",
    amber: "text-warn", blue: "text-info", indigo: "text-accent-text",
  };
  return (
    <div className="card px-4 py-3.5">
      <div className="flex items-center gap-2">
        {icon && (
          <span className={`grid h-7 w-7 place-items-center rounded-lg ${TONES[tone]} ring-1 ring-inset`}>
            <Icon name={icon} className="h-3.5 w-3.5" />
          </span>
        )}
        <p className="text-[13px] font-medium text-ink-muted">{label}</p>
      </div>
      <p className={`mt-2 text-2xl font-semibold tabular-nums tracking-tight ${accent[tone]}`}>
        {value}
      </p>
      {hint && <p className="mt-0.5 text-xs text-ink-faint">{hint}</p>}
    </div>
  );
}

/* ---------------------------------------------------------------- states -- */
export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-16 text-ink-faint">
      <Spinner className="h-6 w-6" />
      <p className="text-sm">{label}…</p>
    </div>
  );
}

export function EmptyState({ title, body, action, icon = "search" }: {
  title: string; body?: string; action?: React.ReactNode; icon?: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed
                    border-line-strong bg-raised/50 px-6 py-12 text-center">
      <span className="mb-1 grid h-10 w-10 place-items-center rounded-xl bg-sunken text-ink-faint">
        <Icon name={icon} className="h-5 w-5" />
      </span>
      <p className="text-sm font-semibold text-ink">{title}</p>
      {body && <p className="max-w-md text-[13px] text-ink-muted">{body}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-danger/30
                    bg-danger-soft px-6 py-12 text-center">
      <Icon name="warning" className="h-6 w-6 text-danger" />
      <p className="text-sm font-semibold text-danger">Something went wrong</p>
      <p className="max-w-lg text-[13px] text-ink-muted">{message}</p>
      {onRetry && <Button variant="secondary" size="sm" icon="refresh" onClick={onRetry}>Try again</Button>}
    </div>
  );
}

/* --------------------------------------------------------- error boundary -- */
/**
 * A thrown render error without this is a blank white page — and mid-exam a
 * blank page is indistinguishable from the exam being over. This catches it and
 * offers the one recovery that always works: reload, which re-fetches the
 * attempt and the answers autosave already persisted. `fullscreen` is for the
 * candidate runner and the paper preview, which own the whole window; the admin
 * console uses the inline card so the sidebar and the way out survive.
 */
export class ErrorBoundary extends React.Component<
  { children: React.ReactNode; fullscreen?: boolean },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown, info: unknown) {
    // Still to the console, where a developer with the tab open sees it first.
    console.error("Render error caught by ErrorBoundary", error, info);
    // And to the backend, so an error on a candidate's screen we never see
    // becomes a log line and a counter tick rather than a silent reload.
    const err = error as { message?: string; stack?: string } | undefined;
    reportClientError(err?.message || "render error", {
      source: "error-boundary",
      stack: err?.stack,
    });
  }

  render() {
    if (!this.state.failed) return this.props.children;

    const card = (
      <div className="mx-auto flex max-w-md flex-col items-center gap-3 rounded-xl border
                      border-danger/30 bg-danger-soft px-6 py-12 text-center">
        <Icon name="warning" className="h-6 w-6 text-danger" />
        <p className="text-sm font-semibold text-danger">This page hit an unexpected error</p>
        <p className="text-[13px] text-ink-muted">
          Nothing you have saved is lost. Reloading rebuilds the page from the server.
        </p>
        <Button variant="secondary" size="sm" icon="refresh"
                onClick={() => window.location.reload()}>Reload</Button>
      </div>
    );

    if (this.props.fullscreen) {
      return <div className="grid min-h-screen place-items-center bg-app px-4">{card}</div>;
    }
    return <div className="py-10">{card}</div>;
  }
}

/* ----------------------------------------------------------------- modal -- */
export function Modal({ open, onClose, title, subtitle, children, footer, wide, persistent }: {
  open: boolean; onClose: () => void; title: string; subtitle?: string;
  children: React.ReactNode; footer?: React.ReactNode; wide?: boolean;
  // A dialog that holds typed-in work, or an action that cannot be taken back,
  // should not vanish on a stray click outside it. `persistent` keeps the
  // explicit Close button and Escape — the deliberate ways out — but ignores
  // the backdrop, which is the one that loses a half-filled form by accident.
  persistent?: boolean;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const subtitleId = useId();

  // Whether the body is scrolled away from its top/bottom edge. A dialog whose
  // content is taller than the viewport scrolls, but with the footer pinned
  // below it there was nothing to say so — the content simply stopped at a hard
  // edge and looked complete. These drive a fade (and, at the bottom, a hint)
  // that appears only while there is more in that direction.
  const [more, setMore] = useState({ up: false, down: false });

  useEffect(() => {
    if (!open) return;
    const panel = panelRef.current;
    // Where focus was before the dialog took over, so it can go back there when
    // the dialog closes instead of jumping to the top of the page.
    const returnFocusTo = document.activeElement as HTMLElement | null;

    const focusable = () =>
      Array.from(
        panel?.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), textarea:not([disabled]), ' +
          'input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
        ) ?? []
      ).filter((el) => el.offsetParent !== null);

    // Land on the dialog itself: a screen reader reads its label, and the
    // keyboard is now inside it rather than still on the page behind.
    panel?.focus();

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { onClose(); return; }
      if (e.key !== "Tab") return;
      // Trap Tab inside the dialog: a modal you can tab out of, into the page
      // it is covering, is a modal a screen-reader user is lost behind.
      const items = focusable();
      if (!items.length) { e.preventDefault(); return; }
      const active = document.activeElement as HTMLElement;
      const i = items.indexOf(active);
      if (e.shiftKey && i <= 0) { e.preventDefault(); items[items.length - 1].focus(); }
      else if (!e.shiftKey && i === items.length - 1) { e.preventDefault(); items[0].focus(); }
      else if (i === -1) { e.preventDefault(); items[0].focus(); }
    };

    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
      returnFocusTo?.focus?.();
    };
  }, [open, onClose]);

  // Keep the overflow hints in step with where the body is scrolled. Measured
  // on open, on scroll, and on resize; a ResizeObserver also catches the body
  // or its content changing height while open (a form that grows an error row).
  useEffect(() => {
    if (!open) return;
    const el = bodyRef.current;
    if (!el) return;
    const measure = () => setMore({
      up: el.scrollTop > 1,
      down: el.scrollTop + el.clientHeight < el.scrollHeight - 1,
    });
    measure();
    const raf = requestAnimationFrame(measure);     // after first layout settles
    el.addEventListener("scroll", measure, { passive: true });
    window.addEventListener("resize", measure);
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => {
      cancelAnimationFrame(raf);
      el.removeEventListener("scroll", measure);
      window.removeEventListener("resize", measure);
      ro.disconnect();
    };
  }, [open, children]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto
                    bg-slate-950/50 p-4 pt-[6vh] backdrop-blur-sm"
         onMouseDown={(e) => { if (!persistent && e.target === e.currentTarget) onClose(); }}>
      <div ref={panelRef} role="dialog" aria-modal="true" tabIndex={-1}
           aria-labelledby={titleId} aria-describedby={subtitle ? subtitleId : undefined}
           className={`w-full animate-pop rounded-xl border border-line bg-surface shadow-pop
                       outline-none ${wide ? "max-w-4xl" : "max-w-lg"}`}>
        <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
          <div>
            <h3 id={titleId} className="text-[15px] font-semibold text-ink">{title}</h3>
            {subtitle && <p id={subtitleId} className="mt-0.5 text-[13px] text-ink-muted">{subtitle}</p>}
          </div>
          <IconButton icon="close" label="Close" onClick={onClose} />
        </header>
        <div className="relative">
          {/* A soft fade at an edge the content runs past, so a scrollable
              dialog does not look like it ends at the cut-off. Decorative and
              click-through — they never sit between a tap and a control. */}
          {more.up && (
            <div aria-hidden data-scroll-shadow="up"
                 className="pointer-events-none absolute inset-x-0 top-0 z-10 h-5
                            rounded-t-xl bg-gradient-to-b from-surface to-transparent" />
          )}
          <div ref={bodyRef} className="max-h-[68vh] overflow-y-auto px-5 py-4">{children}</div>
          {more.down && (
            <div aria-hidden data-scroll-shadow="down"
                 className="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex h-9
                            items-end justify-center bg-gradient-to-t from-surface to-transparent">
              <Icon name="chevron" className="mb-1.5 h-4 w-4 rotate-90 text-ink-faint" />
            </div>
          )}
        </div>
        {footer && (
          <footer className="flex items-center justify-end gap-2 border-t border-line px-5 py-3.5">
            {footer}
          </footer>
        )}
      </div>
    </div>
  );
}

/* --------------------------------------------------------------- confirm -- */
interface ConfirmRequest { title: string; body: string; confirmLabel?: string; danger?: boolean }
const ConfirmContext = createContext<(r: ConfirmRequest) => Promise<boolean>>(async () => false);
export const useConfirm = () => useContext(ConfirmContext);

export function ConfirmProvider({ children }: { children: React.ReactNode }) {
  const [request, setRequest] = useState<ConfirmRequest | null>(null);
  const [resolver, setResolver] = useState<((v: boolean) => void) | null>(null);

  const ask = (r: ConfirmRequest) =>
    new Promise<boolean>((resolve) => { setRequest(r); setResolver(() => resolve); });
  const finish = (value: boolean) => { resolver?.(value); setRequest(null); setResolver(null); };

  return (
    <ConfirmContext.Provider value={ask}>
      {children}
      <Modal open={!!request} onClose={() => finish(false)} title={request?.title ?? ""}
             footer={<>
               <Button variant="secondary" onClick={() => finish(false)}>Cancel</Button>
               <Button variant={request?.danger ? "danger" : "primary"} onClick={() => finish(true)}>
                 {request?.confirmLabel ?? "Confirm"}
               </Button>
             </>}>
        <p className="text-sm leading-relaxed text-ink-muted">{request?.body}</p>
      </Modal>
    </ConfirmContext.Provider>
  );
}

/* ----------------------------------------------------------------- table -- */
export function Table({ head, children }: { head: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full">
        {/* Sticky, because a column heading that has scrolled away takes the
            meaning of every cell under it with it. */}
        <thead className="sticky top-0 z-10 border-b border-line bg-raised">{head}</thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
    </div>
  );
}

export function Row({ children, flagged, onClick, className = "" }: {
  children: React.ReactNode; flagged?: boolean; onClick?: () => void; className?: string;
}) {
  return (
    <tr onClick={onClick}
        className={`transition ${onClick ? "cursor-pointer" : ""}
                    ${flagged ? "bg-danger-soft/40" : ""} ${className} hover:bg-hover`}>
      {children}
    </tr>
  );
}

export function ProgressBar({ value, tone = "accent" }: {
  value: number; tone?: "accent" | "ok" | "warn" | "danger";
}) {
  const colour = { accent: "bg-accent", ok: "bg-ok", warn: "bg-warn", danger: "bg-danger" }[tone];
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-sunken">
      <div className={`h-full rounded-full transition-all ${colour}`}
           style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
    </div>
  );
}

/**
 * A labelled control.
 *
 * The label is tied to the input with a generated id rather than sitting next
 * to it looking like a label. It used to be the latter, which reads correctly
 * and announces as nothing: a screen reader says "edit text, blank" for a field
 * whose visible label is a paragraph a few pixels above it. Most fields here
 * carry a placeholder, which hid the problem everywhere except the two password
 * boxes, which have none.
 *
 * The hint and the error are tied to it too, so the reason a field is refused is
 * read out with the field instead of being a red line somebody has to find.
 */
export function Field({ label, hint, error, children }: {
  label: string; hint?: string; error?: string; children: React.ReactNode;
}) {
  const id = React.useId();
  const described = [hint && `${id}-hint`, error && `${id}-error`]
    .filter(Boolean).join(" ") || undefined;
  // One child is the ordinary case: give it the id the label points at. Anything
  // more complicated is left alone rather than guessed at.
  const control = React.isValidElement(children) && !(children.props as any).id
    ? React.cloneElement(children as React.ReactElement<any>, {
        id, "aria-describedby": described,
        "aria-invalid": error ? true : undefined,
      })
    : children;
  return (
    <div>
      <label className="label" htmlFor={id}>{label}</label>
      {control}
      {error ? <p id={`${id}-error`} className="mt-1.5 text-xs text-danger">{error}</p>
             : hint ? <p id={`${id}-hint`} className="hint">{hint}</p> : null}
    </div>
  );
}

/** Horizontal tabs. The exam page has five distinct jobs; stacking them into
 *  one scroll made you hunt for the one you wanted. */
export function Tabs({ tabs, active, onChange }: {
  tabs: { key: string; label: string; count?: number; badge?: string }[];
  active: string; onChange: (key: string) => void;
}) {
  return (
    <div className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)}
                aria-current={active === t.key}
                className={`relative whitespace-nowrap px-3.5 py-2.5 text-[13px] font-medium transition
                            ${active === t.key
                              ? "text-accent-text"
                              : "text-ink-muted hover:text-ink"}`}>
          {t.label}
          {t.count !== undefined && (
            <span className={`ml-1.5 rounded px-1.5 py-0.5 text-2xs tabular-nums
                              ${active === t.key ? "bg-accent-soft text-accent-text" : "bg-sunken text-ink-muted"}`}>
              {t.count}
            </span>
          )}
          {t.badge && <span className="ml-1.5 inline-block h-1.5 w-1.5 rounded-full bg-warn" />}
          {active === t.key && (
            <span className="absolute inset-x-1 bottom-0 h-0.5 rounded-full bg-accent" />
          )}
        </button>
      ))}
    </div>
  );
}
