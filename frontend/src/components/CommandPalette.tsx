import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { Icon } from "./ui";

interface Item { id: string; label: string; sub?: string; icon: string; run: () => void }

/**
 * ⌘K / Ctrl-K.
 *
 * With a dozen exams and a few hundred questions, navigating by clicking
 * through lists is the slow path. Typing three letters of an exam title and
 * pressing Enter is the fast one, and it costs one keystroke to reach.
 */
export function CommandPalette() {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [cursor, setCursor] = useState(0);
  const [exams, setExams] = useState<any[]>([]);
  const [questions, setQuestions] = useState<any[]>([]);
  const input = useRef<HTMLInputElement | null>(null);
  const nav = useNavigate();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((v) => !v);
      }
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!open) { setQuery(""); setCursor(0); return; }
    setTimeout(() => input.current?.focus(), 10);
    // Loaded on open rather than on mount: the palette is not always used, and
    // two list calls on every page load would be waste.
    api.get<any[]>("/admin/exams").then(setExams).catch(() => {});
    api.get<any[]>("/admin/questions?limit=500").then(setQuestions).catch(() => {});
  }, [open]);

  const items: Item[] = useMemo(() => {
    const go = (to: string) => () => { setOpen(false); nav(to); };
    const base: Item[] = [
      { id: "n-dash", label: "Dashboard", icon: "dashboard", run: go("/admin") },
      { id: "n-exams", label: "Exams", icon: "exams", run: go("/admin/exams") },
      { id: "n-bank", label: "Question bank", icon: "bank", run: go("/admin/questions") },
      { id: "n-audit", label: "Audit log", icon: "audit", run: go("/admin/audit") },
    ];
    const examItems: Item[] = exams.map((e) => ({
      id: `e-${e.id}`, label: e.title, icon: "exams",
      sub: `${e.status} · ${e.duration_minutes} min${e.registration_code ? ` · ${e.registration_code}` : ""}`,
      run: go(`/admin/exams/${e.id}`),
    }));
    const monitorItems: Item[] = exams.filter((e) => e.status === "live").map((e) => ({
      id: `m-${e.id}`, label: `Monitor — ${e.title}`, icon: "play",
      sub: "live", run: go(`/admin/exams/${e.id}/monitor`),
    }));
    const questionItems: Item[] = questions.slice(0, 200).map((q) => ({
      id: `q-${q.id}`, label: q.title, icon: "bank",
      sub: `${q.code} · ${q.type} · ${q.difficulty}`,
      run: go(`/admin/questions?open=${q.id}`),
    }));
    return [...base, ...monitorItems, ...examItems, ...questionItems];
  }, [exams, questions, nav]);

  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items.slice(0, 8);
    return items
      .filter((i) => (i.label + " " + (i.sub ?? "")).toLowerCase().includes(needle))
      .slice(0, 12);
  }, [items, query]);

  useEffect(() => { setCursor(0); }, [query]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[80] flex items-start justify-center bg-slate-950/50 p-4 pt-[12vh] backdrop-blur-sm"
         onMouseDown={(e) => e.target === e.currentTarget && setOpen(false)}>
      <div role="dialog" aria-modal="true" aria-label="Command palette"
           className="w-full max-w-xl animate-pop overflow-hidden rounded-xl border border-line bg-surface shadow-pop">
        <div className="flex items-center gap-3 border-b border-line px-4">
          <Icon name="search" className="h-4 w-4 text-ink-faint" />
          <input ref={input} value={query} onChange={(e) => setQuery(e.target.value)}
                 placeholder="Jump to an exam, a question, or a page…"
                 className="h-12 flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-ink-faint"
                 onKeyDown={(e) => {
                   if (e.key === "ArrowDown") { e.preventDefault(); setCursor((c) => Math.min(c + 1, shown.length - 1)); }
                   if (e.key === "ArrowUp") { e.preventDefault(); setCursor((c) => Math.max(c - 1, 0)); }
                   if (e.key === "Enter") { e.preventDefault(); shown[cursor]?.run(); }
                 }} />
          <span className="kbd">esc</span>
        </div>

        {shown.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-ink-muted">Nothing matches “{query}”.</p>
        ) : (
          <ul className="max-h-[52vh] overflow-y-auto py-1.5">
            {shown.map((item, i) => (
              <li key={item.id}>
                <button onMouseEnter={() => setCursor(i)} onClick={item.run}
                        className={`flex w-full items-center gap-3 px-4 py-2.5 text-left transition
                                    ${i === cursor ? "bg-accent-soft" : ""}`}>
                  <Icon name={item.icon}
                        className={`h-4 w-4 ${i === cursor ? "text-accent-text" : "text-ink-faint"}`} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm text-ink">{item.label}</span>
                    {item.sub && <span className="block truncate text-xs text-ink-muted">{item.sub}</span>}
                  </span>
                  {i === cursor && <span className="kbd">↵</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
