import { useEffect, useRef, useState } from "react";
import { FitAddon } from "@xterm/addon-fit";
import { Terminal as XTerm } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { api } from "../lib/api";
import { Button, Spinner } from "../components/ui";
import { useToast } from "../lib/toast";

// ttyd's wire protocol: one leading byte says what the frame is.
const CLIENT_INPUT = "0";
const CLIENT_RESIZE = "1";
const SERVER_OUTPUT = "0";

type State = "idle" | "starting" | "queued" | "ready" | "failed";

export function LabTerminal({ attemptId, questionId }: { attemptId: number; questionId: number }) {
  const host = useRef<HTMLDivElement | null>(null);
  const term = useRef<XTerm | null>(null);
  const fit = useRef<FitAddon | null>(null);
  const socket = useRef<WebSocket | null>(null);
  const [state, setState] = useState<State>("idle");
  const [error, setError] = useState("");
  const [sessionId, setSessionId] = useState<number | null>(null);
  const toast = useToast();

  // Poll until the worker reports the container is up.
  const provision = async (reset = false) => {
    setState("starting"); setError("");
    try {
      const path = `/execution/attempts/${attemptId}/sandbox/${questionId}`;
      await api.post(reset ? `${path}/reset` : path);
      // A machine that is ready in a third of a second should not be announced
      // two seconds later. Ask often at first and back off, so the common case
      // feels immediate and a slow one does not hammer the API for two minutes.
      let deadline = Date.now() + 120000;
      let wait = 250;
      while (Date.now() < deadline) {
        const s = await api.get<{ session_id?: number; state: string; error?: string }>(path);
        if (s.state === "ready" && s.session_id) { setSessionId(s.session_id); return; }
        if (s.state === "failed") {
          setState("failed");
          setError(s.error || "The environment could not be started.");
          return;
        }
        // Queued means the host is at capacity, not that anything is wrong:
        // the machine starts the moment one frees up. Waiting in line must not
        // count against the start deadline, so push it forward while queued.
        if (s.state === "queued") { setState("queued"); deadline = Date.now() + 120000; }
        else setState("starting");
        await new Promise((r) => setTimeout(r, wait));
        wait = Math.min(2000, Math.round(wait * 1.5));
      }
      setState("failed"); setError("The environment took too long to start.");
    } catch (e: any) {
      setState("failed"); setError(e.message || "Could not start the environment.");
    }
  };

  useEffect(() => {
    if (sessionId == null || !host.current) return;

    const xterm = new XTerm({
      fontFamily: "JetBrains Mono, ui-monospace, monospace",
      fontSize: 13, cursorBlink: true, convertEol: true,
      theme: { background: "#0b1120", foreground: "#e2e8f0", cursor: "#818cf8" },
    });
    const fitAddon = new FitAddon();
    xterm.loadAddon(fitAddon);
    xterm.open(host.current);
    fitAddon.fit();
    term.current = xterm; fit.current = fitAddon;

    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/api/v1/terminal/${sessionId}`, ["tty"]);
    ws.binaryType = "arraybuffer";
    socket.current = ws;

    ws.onopen = () => {
      setState("ready");
      ws.send(JSON.stringify({ AuthToken: "" }));
      ws.send(CLIENT_RESIZE + JSON.stringify({ columns: xterm.cols, rows: xterm.rows }));
      xterm.focus();
    };
    ws.onmessage = (event) => {
      const bytes = new Uint8Array(event.data as ArrayBuffer);
      if (bytes.length === 0) return;
      if (String.fromCharCode(bytes[0]) === SERVER_OUTPUT) {
        xterm.write(new TextDecoder().decode(bytes.slice(1)));
      }
    };
    ws.onerror = () => { setState("failed"); setError("The connection to the environment dropped."); };
    ws.onclose = () => { setState((s) => (s === "ready" ? "idle" : s)); };

    xterm.onData((data) => {
      if (ws.readyState === WebSocket.OPEN) ws.send(CLIENT_INPUT + data);
    });

    const onResize = () => {
      fitAddon.fit();
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(CLIENT_RESIZE + JSON.stringify({ columns: xterm.cols, rows: xterm.rows }));
      }
    };
    window.addEventListener("resize", onResize);

    return () => {
      window.removeEventListener("resize", onResize);
      ws.close(); xterm.dispose();
      term.current = null; socket.current = null;
    };
  }, [sessionId]);

  const reset = async () => {
    socket.current?.close();
    setSessionId(null);
    toast.info("Rebuilding your environment — your flag stays the same");
    await provision(true);
  };

  // The order here matters and cost a debugging cycle: the effect above needs
  // host.current to exist before it can open the socket, so once we have a
  // session the terminal element must be in the DOM. Rendering the "connecting"
  // message *instead of* the terminal deadlocks — the socket never opens, so
  // the state never becomes ready, so the element is never rendered.
  if (sessionId != null) {
    return (
      <div>
        <div className="flex items-center justify-between rounded-t-lg border border-b-0 border-slate-700 bg-slate-800 px-3 py-2">
          <div className="flex items-center gap-2 text-xs text-slate-300">
            <span className={`h-2 w-2 rounded-full ${state === "ready" ? "bg-emerald-400" : "bg-amber-400"}`} />
            candidate@lab — isolated, no internet
          </div>
          <Button variant="ghost" size="sm" className="text-slate-300 hover:bg-slate-700" onClick={reset}>
            Reset environment
          </Button>
        </div>
        <div className="relative">
          <div ref={host} className="h-[420px] overflow-hidden rounded-b-lg border border-slate-700 bg-[#0b1120]" />
          {state !== "ready" && (
            <div className="absolute inset-0 flex items-center justify-center gap-2 rounded-b-lg bg-slate-900/70 text-sm text-slate-200">
              <Spinner className="h-4 w-4" /> Connecting to your machine…
            </div>
          )}
        </div>
      </div>
    );
  }

  if (state === "idle") {
    return (
      <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-slate-300 bg-slate-50 py-14">
        <p className="text-sm text-slate-600">You need a Linux machine for this task.</p>
        <Button onClick={() => provision()}>Start environment</Button>
      </div>
    );
  }

  if (state === "starting") {
    return (
      <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-slate-200 bg-slate-50 py-14 text-slate-500">
        <Spinner className="h-6 w-6" />
        <p className="text-sm">Building your environment…</p>
        <p className="text-xs text-slate-400">This usually takes a few seconds.</p>
      </div>
    );
  }

  if (state === "queued") {
    return (
      <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-amber-200 bg-amber-50 py-14 text-amber-700">
        <Spinner className="h-6 w-6" />
        <p className="text-sm font-medium">Waiting for a free machine…</p>
        <p className="max-w-sm px-6 text-center text-xs text-amber-600">
          A lot of machines are starting at once. You are in line and yours
          will open on its own — no need to refresh or leave this question.
        </p>
      </div>
    );
  }

  if (state === "failed") {
    return (
      <div className="flex flex-col items-center gap-3 rounded-lg border border-rose-200 bg-rose-50 py-12 text-center">
        <p className="text-sm font-semibold text-rose-900">Environment unavailable</p>
        <p className="max-w-lg px-6 text-sm text-rose-700">{error}</p>
        <Button variant="secondary" size="sm" onClick={() => provision(true)}>Try again</Button>
      </div>
    );
  }

  return null;
}
