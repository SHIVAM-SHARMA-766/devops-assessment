import { useEffect, useRef, useState } from "react";
import { Button, Icon } from "../components/ui";
import { describe, phrase, useProctor } from "./proctor";

/**
 * What a watched candidate sees.
 *
 * A gate they cannot get past until the exam has what it asked for — or until
 * an invigilator says it may go without. A strip that says what is captured,
 * which they cannot dismiss. And a way to say something, because being watched
 * without being able to speak is a worse room than it needs to be.
 *
 * The gate is honest about what it takes and what it does not: nothing is
 * recorded, and it says so where somebody is deciding whether to allow it. What
 * it does not say is when an invigilator is looking — see `proctor.ts`.
 */
export function ProctorGate({ proctor }: { proctor: ReturnType<typeof useProctor> }) {
  const { state, ask, askForHelp } = proctor;
  const [tried, setTried] = useState(false);
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState("");
  if (state.ready) return null;

  const wanted = phrase(state.need);
  const screens = state.displays;
  const waiting = !!state.request;
  // On plain http the browser disables media capture outright, so "Allow and
  // start" can only fail. There is nothing the candidate can do from here —
  // the one way forward is the invigilator, so lead them straight to it.
  const insecure = typeof window !== "undefined" && !window.isSecureContext;

  return (
    /* Above the full-screen lockout on purpose. Permission comes first: an
       exam that wants both would otherwise cover its own permission gate with
       "go full screen", and the candidate could do neither. */
    <div className="fixed inset-0 z-[205] grid place-items-center bg-app/95 p-4 backdrop-blur">
      <div className="w-full max-w-lg rounded-xl border border-line bg-surface p-6">
        <Icon name="eye" className="h-6 w-6 text-ink-muted" />
        <h1 className="mt-3 text-xl font-semibold text-ink">
          {waiting ? "Waiting for the invigilator" : "This exam is invigilated"}
        </h1>

        {waiting ? (
          <>
            <p className="mt-2 text-sm text-ink-muted">
              You have told them you cannot share{" "}
              {state.request!.map((k) => k === "mic" ? "your microphone"
                : k === "screen" ? "your screen" : "your camera").join(" or ")}.
              They decide whether you can sit the exam without it. Your clock is
              not running yet if you have not started.
            </p>
            <Thread proctor={proctor} />
          </>
        ) : (
          <>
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
                It stops when you submit, and when you close this tab.
              </li>
              <li className="flex gap-2">
                <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-ok" />
                You can message the invigilator at any time during the exam.
              </li>
            </ul>

            {state.need.screen && screens > 1 && (
              <p className="mt-4 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">
                Your machine has more than one display, so you will be asked to
                share each one. Pick a whole screen each time — a single window is
                not enough, because the rest of that screen is where the answers
                would be.
              </p>
            )}

            {insecure ? (
              <p role="alert" className="mt-4 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
                This page is not on a secure (https) connection, so your browser
                will not let it use {wanted}. You cannot fix this from here — tell
                the invigilator below, and they can let you sit without it or send
                you a secure link.
              </p>
            ) : state.missing.length > 0 && tried && (
              <p role="alert" className="mt-4 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
                {state.error || `Still needed: ${state.missing.join(", ")}.`}
                {" "}You cannot start until this is allowed. If you refused by
                mistake, the browser's address bar has a way to allow it again.
              </p>
            )}

            {/* Over http the "allow" button can only fail, so it is not offered;
                the candidate is sent straight to the one way out, a person. */}
            {!insecure && (
              <Button className="mt-5 w-full" size="lg"
                      onClick={() => { setTried(true); ask(); }}>
                {tried ? "Try again" : "Allow and start"}
              </Button>
            )}

            {/* Hardware fails, and an exam that turns somebody away over a dead
                webcam has not protected anybody. The way out is a person, not a
                checkbox the candidate can tick for themselves. Over http that is
                the only way, so it is offered straight away rather than after a
                failed attempt. */}
            {(insecure || tried) && !asking && (
              <button onClick={() => setAsking(true)}
                      className={`w-full text-center text-sm underline underline-offset-2 ${
                        insecure ? "mt-5 text-ink" : "mt-3 text-ink-muted"}`}>
                {insecure
                  ? `Tell the invigilator you cannot share ${wanted.replace("your ", "my ")}`
                  : `I cannot share ${wanted.replace("your ", "my ")} on this machine`}
              </button>
            )}

            {asking && (
              <form className="mt-4 rounded-lg border border-line bg-raised p-3"
                    onSubmit={(e) => {
                      e.preventDefault();
                      askForHelp(state.missing.length ? [...new Set(state.missing)]
                                                      : describe(state.need).map(toKey), note);
                      setAsking(false);
                    }}>
                <p className="text-sm text-ink">
                  Tell the invigilator what is wrong. They will decide whether you
                  can sit the exam without it.
                </p>
                <textarea className="input mt-2 min-h-[70px]" value={note} autoFocus
                          placeholder="My laptop camera does not turn on."
                          onChange={(e) => setNote(e.target.value)} />
                <div className="mt-2 flex gap-2">
                  <Button size="sm" type="submit">Send to the invigilator</Button>
                  <Button size="sm" variant="secondary" type="button"
                          onClick={() => setAsking(false)}>Cancel</Button>
                </div>
              </form>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function toKey(label: string): string {
  return label === "microphone" ? "mic" : label === "screen" ? "screen" : "camera";
}

/** The conversation, wherever it is shown. */
function Thread({ proctor, compact }: {
  proctor: ReturnType<typeof useProctor>; compact?: boolean;
}) {
  const { state, say } = proctor;
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement | null>(null);

  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); },
            [state.messages.length]);

  return (
    <div className={compact ? "" : "mt-4 rounded-lg border border-line bg-raised p-3"}>
      <div className={`space-y-1.5 overflow-y-auto ${compact ? "max-h-40" : "max-h-48"}`}>
        {state.messages.length === 0 ? (
          <p className="text-sm text-ink-muted">
            Nothing yet. Say something if you need help — the invigilator can
            read it while you carry on.
          </p>
        ) : state.messages.map((m, n) => (
          <p key={n} className={`text-sm ${m.from === "admin" ? "text-ink" : "text-ink-muted"}`}>
            <span className="font-medium">
              {m.from === "admin" ? "Invigilator" : "You"}:
            </span>{" "}
            {m.text}
          </p>
        ))}
        <div ref={end} />
      </div>
      <form className="mt-2 flex gap-2"
            onSubmit={(e) => { e.preventDefault(); say(draft); setDraft(""); }}>
        <input className="input" value={draft} placeholder="Type a message"
               onChange={(e) => setDraft(e.target.value)} />
        <Button size="sm" type="submit" disabled={!draft.trim()}>Send</Button>
      </form>
    </div>
  );
}

/** Always on screen while the exam is: what is captured, and a way to speak.
 *
 *  It says what is being captured and never whether anybody is looking at it.
 *  The candidate agreed to the first before they started; the second would
 *  only tell them when to stop behaving. */
export function ProctorStrip({ proctor }: { proctor: ReturnType<typeof useProctor> }) {
  const { state, answerCall, seen } = proctor;
  const [open, setOpen] = useState(false);

  useEffect(() => { seen(open); }, [open, seen]);

  const what = phrase(state.need);
  const excused = state.waived.length > 0;

  return (
    <>
      <div className="flex flex-wrap items-center gap-2 border-b border-line bg-raised px-4 py-1.5
                      text-xs text-ink-muted">
        <Icon name="eye" className="h-3.5 w-3.5" />
        <span>
          {state.need.camera || state.need.mic || state.need.screen
            ? `Invigilated: ${what} can be viewed live. Nothing is recorded.`
              + (excused ? " The invigilator has excused you from the rest." : "")
            : "Invigilated. The invigilator has excused you from sharing anything,"
              + " and can message you at any time."}
        </span>
        <button onClick={() => setOpen((o) => !o)}
                className="ml-auto rounded px-2 py-0.5 underline underline-offset-2">
          Message the invigilator
          {state.unread > 0 && (
            <span className="ml-1 rounded-full bg-danger px-1.5 text-ink-inverse">
              {state.unread}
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
            <Thread proctor={proctor} compact />
          </div>
        </div>
      )}
    </>
  );
}
