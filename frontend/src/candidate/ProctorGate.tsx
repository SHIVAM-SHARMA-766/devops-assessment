import { useEffect, useRef, useState } from "react";
import { Button, Icon } from "../components/ui";
import { phrase, useProctor } from "./proctor";

/**
 * What a watched candidate sees.
 *
 * Three things, and the order matters. A gate they cannot get past until the
 * exam has what it asked for. A strip that says what is on and whether anybody
 * is looking, which they cannot dismiss. And a way to say something to the
 * invigilator, because being watched without being able to speak is a worse
 * room than it needs to be.
 *
 * The gate is honest about what it takes and what it does not: nothing is
 * recorded, and it says so where somebody is deciding whether to allow it.
 */
export function ProctorGate({ proctor, need }: {
  proctor: ReturnType<typeof useProctor>; need: { camera: boolean; screen: boolean; mic: boolean };
}) {
  const { state, ask } = proctor;
  const [tried, setTried] = useState(false);
  if (state.ready) return null;

  const wanted = phrase(need);
  const screens = state.displays;

  return (
    /* Above the full-screen lockout on purpose. Permission comes first: an
       exam that wants both would otherwise cover its own permission gate with
       "go full screen", and the candidate could do neither. */
    <div className="fixed inset-0 z-[205] grid place-items-center bg-app/95 p-4 backdrop-blur">
      <div className="w-full max-w-lg rounded-xl border border-line bg-surface p-6">
        <Icon name="eye" className="h-6 w-6 text-ink-muted" />
        <h1 className="mt-3 text-xl font-semibold text-ink">
          This exam is invigilated
        </h1>
        <p className="mt-2 text-sm text-ink-muted">
          It needs {wanted} for as long as you are sitting it. An invigilator
          can open a live view while you work.
        </p>

        <ul className="mt-4 space-y-1.5 text-sm text-ink">
          <li className="flex gap-2">
            <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-ok" />
            Nothing is recorded. No video, sound or picture of your screen is
            saved anywhere — it is live or it is nothing.
          </li>
          <li className="flex gap-2">
            <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-ok" />
            You will be told on screen whenever somebody is watching.
          </li>
          <li className="flex gap-2">
            <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-ok" />
            It stops when you submit, and when you close this tab.
          </li>
        </ul>

        {need.screen && screens > 1 && (
          <p className="mt-4 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">
            Your machine has more than one display, so you will be asked to
            share each one. Pick a whole screen each time — a single window is
            not enough, because the rest of that screen is where the answers
            would be.
          </p>
        )}

        {state.missing.length > 0 && tried && (
          <p role="alert" className="mt-4 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
            {state.error || `Still needed: ${state.missing.join(", ")}.`}
            {" "}You cannot start until this is allowed. If you refused by
            mistake, the browser's address bar has a way to allow it again.
          </p>
        )}

        <Button className="mt-5 w-full" size="lg"
                onClick={() => { setTried(true); ask(); }}>
          {tried ? "Try again" : "Allow and start"}
        </Button>
      </div>
    </div>
  );
}

/** Always on screen while the exam is: what is captured, and who is looking. */
export function ProctorStrip({ proctor, need }: {
  proctor: ReturnType<typeof useProctor>; need: { camera: boolean; screen: boolean; mic: boolean };
}) {
  const { state, say, answerCall } = proctor;
  const what = phrase(need);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const unread = useRef(0);
  const [bump, setBump] = useState(0);

  useEffect(() => {
    const last = state.messages[state.messages.length - 1];
    if (last?.from === "admin" && !open) { unread.current += 1; setBump((n) => n + 1); }
    if (open) unread.current = 0;
  }, [state.messages.length, open]);

  return (
    <>
      <div className={`flex flex-wrap items-center gap-2 border-b px-4 py-1.5 text-xs
                       ${state.watching ? "border-warn/30 bg-warn-soft text-warn"
                                        : "border-line bg-raised text-ink-muted"}`}>
        <Icon name="eye" className="h-3.5 w-3.5" />
        <span>
          {state.watching
            ? `An invigilator is watching ${what} right now.`
            : `Invigilated: ${what} can be viewed live. Nothing is recorded.`}
        </span>
        <button onClick={() => setOpen((o) => !o)}
                className="ml-auto rounded px-2 py-0.5 underline underline-offset-2">
          Message the invigilator
          {unread.current > 0 && (
            <span className="ml-1 rounded-full bg-danger px-1.5 text-ink-inverse">
              {unread.current}
            </span>
          )}
        </button>
      </div>

      {state.call === "ringing" && (
        <div role="alertdialog"
             className="flex flex-wrap items-center gap-3 border-b border-accent/30
                        bg-accent-soft px-4 py-2 text-sm">
          <Icon name="users" className="h-4 w-4 text-accent-text" />
          <span className="text-ink">The invigilator wants to talk to you.</span>
          <div className="ml-auto flex gap-2">
            <Button size="sm" onClick={() => answerCall(true)}>Answer</Button>
            <Button size="sm" variant="secondary" onClick={() => answerCall(false)}>
              Not now
            </Button>
          </div>
        </div>
      )}

      {open && (
        <div className="border-b border-line bg-surface px-4 py-3">
          <div className="mx-auto max-w-2xl">
            <div className="max-h-40 space-y-1.5 overflow-y-auto">
              {state.messages.length === 0 ? (
                <p className="text-sm text-ink-muted">
                  Nothing yet. Say something if you need help — the invigilator
                  can read it while you carry on.
                </p>
              ) : state.messages.map((m, n) => (
                <p key={n} className={`text-sm ${m.from === "admin" ? "text-ink" : "text-ink-muted"}`}>
                  <span className="font-medium">
                    {m.from === "admin" ? "Invigilator" : "You"}:
                  </span>{" "}
                  {m.text}
                </p>
              ))}
            </div>
            <form className="mt-2 flex gap-2"
                  onSubmit={(e) => { e.preventDefault(); say(draft); setDraft(""); }}>
              <input className="input" value={draft} placeholder="Type a message"
                     onChange={(e) => setDraft(e.target.value)} />
              <Button size="sm" type="submit" disabled={!draft.trim()}>Send</Button>
            </form>
          </div>
        </div>
      )}
    </>
  );
}
