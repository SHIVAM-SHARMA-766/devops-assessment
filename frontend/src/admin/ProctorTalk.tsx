import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { Button, Icon, Spinner } from "../components/ui";
import { useToast } from "../lib/toast";

const LABEL: Record<string, string> = {
  camera: "camera", mic: "microphone", screen: "screen",
};

export type ProctorState = {
  waived: string[]; request: string[] | null;
  messages: { from: string; text: string; at: string }[];
};

/**
 * Talking to one candidate, and deciding what they may sit without.
 *
 * Deliberately not part of the live view. An invigilator answering "my camera
 * will not turn on" should not have to open a video panel to do it, and most
 * of what is said during an exam has nothing to do with watching anybody —
 * "your time is nearly up", "take the lab question last". So this stands on
 * its own and the live view embeds it.
 *
 * It polls rather than holding a socket, for the same reason the monitor does:
 * an invigilator has one of these open for a minute at a time, and a dropped
 * socket that silently stops delivering is worse than a request every three
 * seconds.
 */
export function ProctorTalk({ attemptId, name, asked, onChanged, compact }: {
  attemptId: number; name: string;
  /** What the exam asks of everybody, so a waiver can offer the right things. */
  asked: string[];
  onChanged?: () => void;
  compact?: boolean;
}) {
  const [state, setState] = useState<ProctorState | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement | null>(null);
  const toast = useToast();

  const load = useCallback(async () => {
    try { setState(await api.get<ProctorState>(`/proctor/${attemptId}/state`)); }
    catch { /* the monitor behind this will show the real problem */ }
  }, [attemptId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [load]);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); },
            [state?.messages.length]);

  const send = async () => {
    const text = draft.trim();
    if (!text) return;
    setDraft("");
    setState((s) => s && { ...s,
      messages: [...s.messages, { from: "admin", text, at: new Date().toISOString() }] });
    try { await api.post(`/proctor/${attemptId}/messages`, { text }); }
    catch (e: any) { toast.error(e.message); }
    load();
  };

  const decide = async (allow: string[], note: string) => {
    setBusy(true);
    try {
      await api.post(`/proctor/${attemptId}/waive`, { allow, note });
      toast.success(allow.length
        ? `Allowed to sit without ${allow.map((k) => LABEL[k] ?? k).join(" and ")}`
        : "Told they still have to share it");
      await load();
      onChanged?.();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  if (!state) return <div className="p-5"><Spinner /></div>;

  const request = state.request ?? [];
  const waived = state.waived ?? [];

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* ------------------------------------------- somebody is stuck at the door -- */}
      {request.length > 0 && (
        <div className="border-b border-warn/30 bg-warn-soft px-4 py-3">
          <p className="flex items-start gap-2 text-sm text-warn">
            <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              <strong className="font-semibold">{name.split(" ")[0]} cannot share their{" "}
                {request.map((k) => LABEL[k] ?? k).join(" or their ")}.</strong>{" "}
              They are waiting at the permission screen and cannot start until
              you answer.
            </span>
          </p>
          <div className="mt-2.5 flex flex-wrap gap-2">
            <Button size="sm" loading={busy}
                    onClick={() => decide([...new Set([...waived, ...request])],
                                          `You can sit the exam without the ${
                                            request.map((k) => LABEL[k] ?? k).join(" and ")}.`)}>
              Let them sit without it
            </Button>
            {/* No "use the address bar": over a plain-http connection the
                browser never offers that permission at all, so it is advice the
                candidate cannot act on (the same reason the gate itself stopped
                saying it). The invigilator cannot know the candidate's browser
                state from here, so point them at their own screen — which shows
                the right next step for their situation — and keep the human
                fallback open. */}
            <Button size="sm" variant="secondary" loading={busy}
                    onClick={() => decide(waived,
                                          "You still need to share it. Follow the instructions on your "
                                          + "screen to allow it, and tell me here if it still will not work.")}>
              They must share it
            </Button>
          </div>
        </div>
      )}

      {waived.length > 0 && request.length === 0 && (
        <p className="flex items-center gap-2 border-b border-line bg-raised px-4 py-2 text-xs text-ink-muted">
          <Icon name="check" className="h-3.5 w-3.5 text-ok" />
          Sitting without {waived.map((k) => LABEL[k] ?? k).join(" and ")}.
          <button className="underline underline-offset-2" disabled={busy}
                  onClick={() => decide([], "You need to share it after all.")}>
            undo
          </button>
        </p>
      )}

      {/* ------------------------------------------------------------- the talk -- */}
      <div className={`flex-1 space-y-2 overflow-y-auto p-4 ${compact ? "" : "min-h-[200px]"}`}>
        {state.messages.length === 0 ? (
          <p className="text-sm text-ink-muted">
            Nothing yet. A message appears on their screen without taking them
            out of the paper, and they can reply.
          </p>
        ) : state.messages.map((m, n) => (
          <p key={n} className={`text-sm ${m.from === "candidate" ? "text-ink" : "text-ink-muted"}`}>
            <span className="font-medium">
              {m.from === "candidate" ? name.split(" ")[0] : "You"}:
            </span>{" "}
            {m.text}
          </p>
        ))}
        <div ref={end} />
      </div>

      {asked.length > 0 && request.length === 0 && waived.length === 0 && (
        <details className="border-t border-line px-4 py-2 text-xs text-ink-muted">
          <summary className="cursor-pointer">Let them sit without something</summary>
          <div className="mt-2 flex flex-wrap gap-2">
            {asked.map((k) => (
              <Button key={k} size="xs" variant="secondary" loading={busy}
                      onClick={() => decide([k],
                                            `You can sit the exam without the ${LABEL[k] ?? k}.`)}>
                Excuse the {LABEL[k] ?? k}
              </Button>
            ))}
          </div>
        </details>
      )}

      <form className="flex gap-2 border-t border-line p-3"
            onSubmit={(e) => { e.preventDefault(); send(); }}>
        <input className="input" value={draft} placeholder={`Message ${name.split(" ")[0]}`}
               onChange={(e) => setDraft(e.target.value)} />
        <Button size="sm" type="submit" disabled={!draft.trim()}>Send</Button>
      </form>
    </div>
  );
}
