import { createContext, useCallback, useContext, useMemo, useState } from "react";

type Kind = "success" | "error" | "info";
interface Toast { id: number; kind: Kind; message: string }

const ToastContext = createContext<{ push: (kind: Kind, message: string) => void }>({
  push: () => {},
});

export function useToast() {
  const { push } = useContext(ToastContext);
  return useMemo(() => ({
    success: (m: string) => push("success", m),
    error: (m: string) => push("error", m),
    info: (m: string) => push("info", m),
  }), [push]);
}

const STYLES: Record<Kind, string> = {
  success: "border-emerald-200 bg-emerald-50 text-emerald-900",
  error: "border-rose-200 bg-rose-50 text-rose-900",
  info: "border-slate-200 bg-white text-slate-900",
};
const ICONS: Record<Kind, string> = { success: "✓", error: "!", info: "i" };

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);

  const push = useCallback((kind: Kind, message: string) => {
    const id = Date.now() + Math.random();
    setItems((prev) => [...prev, { id, kind, message }]);
    setTimeout(() => setItems((prev) => prev.filter((t) => t.id !== id)), 5000);
  }, []);

  return (
    <ToastContext.Provider value={{ push }}>
      {children}
      {/* Toasts are never clickable — not the stack, not the toast itself.
          They carry no action, and every position tried collided with
          something: bottom-right with the exam's Next button, top-right with
          the question palette, bottom-left with a tall dialog's footer. Making
          them inert ends the game instead of moving the pieces around. */}
      <div className="pointer-events-none fixed bottom-5 left-5 z-[100] flex w-80 flex-col gap-2">
        {items.map((t) => (
          <div key={t.id}
               role="status"
               className={`pointer-events-none flex items-start gap-3 rounded-lg border px-4 py-3 text-sm shadow-lg animate-[fadeIn_.15s_ease-out] ${STYLES[t.kind]}`}>
            <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-white/70 text-xs font-bold">
              {ICONS[t.kind]}
            </span>
            <span className="leading-snug">{t.message}</span>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
