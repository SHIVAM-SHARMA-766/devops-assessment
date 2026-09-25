import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

/**
 * Pages that show something happening re-read it on their own.
 *
 * An exam page that says "Registered 13" is telling you what was true when you
 * opened it, and there is no way to tell from looking at it how old that is.
 * During registration or an exam that number moves every few seconds, so the
 * page fetches again and says when it last did.
 *
 * One clock for the whole console rather than a timer per page: the state is
 * shared so the topbar can show it, pause it, and force a refresh, and so a
 * page that is not on screen is not polling anything.
 */
interface LiveState {
  paused: boolean;
  setPaused: (v: boolean) => void;
  /** Bumped when anything refreshes, so the indicator can re-render. */
  lastAt: number;
  /** Registered by whichever page is mounted; the topbar's Refresh calls it. */
  refreshNow: () => void;
  register: (fn: (() => void) | null) => void;
}

const Ctx = createContext<LiveState>({
  paused: false, setPaused: () => {}, lastAt: 0, refreshNow: () => {}, register: () => {},
});

export const useLiveState = () => useContext(Ctx);

export function LiveProvider({ children }: { children: React.ReactNode }) {
  const [paused, setPaused] = useState(false);
  const [lastAt, setLastAt] = useState(0);
  const handler = useRef<(() => void) | null>(null);

  const register = useCallback((fn: (() => void) | null) => { handler.current = fn; }, []);
  const refreshNow = useCallback(() => { handler.current?.(); }, []);

  // Exposed through the context so a poller can report that it ran.
  const value: LiveState & { touch: () => void } = {
    paused, setPaused, lastAt, refreshNow, register,
    touch: () => setLastAt(Date.now()),
  };

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/**
 * Re-run `load` every `ms` while the page is visible and live updates are on.
 *
 * `load` is held in a ref, so a page can pass a fresh closure on every render
 * without restarting the interval — the usual way these turn into a request
 * per keystroke.
 */
export function useLive(load: () => void | Promise<void>, ms = 10000) {
  const ctx = useContext(Ctx) as LiveState & { touch?: () => void };
  const fn = useRef(load);
  fn.current = load;

  const run = useCallback(async () => {
    await fn.current();
    ctx.touch?.();
  }, [ctx]);

  useEffect(() => {
    ctx.register(() => { void run(); });
    // The page has just loaded its own data, so say so rather than showing
    // nothing until the first poll lands a whole interval later.
    ctx.touch?.();
    return () => ctx.register(null);
  }, [ctx, run]);

  useEffect(() => {
    if (ctx.paused || ms <= 0) return;
    let timer = 0;
    const tick = () => {
      // A background tab is not being watched, so polling it only costs the
      // server two hundred requests it did not need.
      if (!document.hidden) void run();
      timer = window.setTimeout(tick, ms);
    };
    timer = window.setTimeout(tick, ms);
    return () => window.clearTimeout(timer);
  }, [ctx.paused, ms, run]);
}

/** "just now", "12s ago", "3m ago" — enough to tell fresh from stale. */
export function ago(at: number, now: number): string {
  if (!at) return "";
  const seconds = Math.max(0, Math.round((now - at) / 1000));
  if (seconds < 5) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  return `${Math.round(seconds / 60)}m ago`;
}
