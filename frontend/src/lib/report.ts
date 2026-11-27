// Front-end error reporting, kept deliberately small: a fire-and-forget POST to
// the backend, which logs it (searchable by the request id it already carries)
// and bumps a Prometheus counter so a spike shows on the dashboard. No
// third-party service, no bundle weight, nothing to run on a small host.
//
// Throttled hard, because a browser can emit the same error on every frame and
// a storm of reports must never become a second outage. We cap the total per
// page load and drop a message we have just seen. The endpoint itself is
// unauthenticated on purpose — a page often breaks precisely because its
// session went bad — so this sends no CSRF header and swallows every failure:
// reporting an error must never raise one.

const MAX_PER_SESSION = 20;
const DEDUPE_MS = 10_000;

let sent = 0;
const recent = new Map<string, number>();

export function reportClientError(
  message: string,
  ctx: { source?: string; stack?: string } = {},
): void {
  try {
    if (sent >= MAX_PER_SESSION) return;
    const msg = String(message || "unknown error").slice(0, 500);
    const now = Date.now();
    const last = recent.get(msg);
    if (last !== undefined && now - last < DEDUPE_MS) return;
    recent.set(msg, now);
    sent += 1;

    const body = JSON.stringify({
      message: msg,
      source: (ctx.source || "").slice(0, 120),
      url: location.pathname.slice(0, 300),
      stack: (ctx.stack || "").slice(0, 2000),
    });
    // keepalive lets a report fired during an unload or navigation still leave.
    void fetch("/api/v1/client-error", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      credentials: "same-origin",
      keepalive: true,
    }).catch(() => {});
  } catch {
    // Reporting an error must never throw one.
  }
}

let installed = false;

/** Catch what a React error boundary cannot: errors outside render — event
 *  handlers, timers, and rejected promises nobody awaited. Call once at boot. */
export function installErrorReporting(): void {
  if (installed) return;
  installed = true;

  window.addEventListener("error", (e) => {
    // A failed resource load (a missing image) also surfaces here, with no
    // message and no error object. That is not what this is for.
    if (!e.message && !e.error) return;
    reportClientError(e.message || "window.onerror", {
      source: "window.onerror",
      stack: e.error?.stack,
    });
  });

  window.addEventListener("unhandledrejection", (e) => {
    const reason = e.reason as { message?: string; stack?: string } | undefined;
    reportClientError(reason?.message || String(reason) || "unhandledrejection", {
      source: "unhandledrejection",
      stack: reason?.stack,
    });
  });
}
