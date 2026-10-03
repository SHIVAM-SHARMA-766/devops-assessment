import { useCallback, useEffect, useRef, useState } from "react";
import { Badge, Button, Icon } from "../components/ui";

/**
 * The invigilator's live view of one candidate.
 *
 * It receives, it does not keep. There is no recorder here and no upload: the
 * tracks are attached to video elements and when the panel closes they are
 * dropped. Opening it tells the candidate it is open — that is not a courtesy,
 * it is the difference between invigilation and surveillance.
 *
 * One candidate at a time on purpose. Two hundred live streams into one
 * browser is not a thing a browser does, and an invigilator who is watching
 * everybody is watching nobody; the monitor's list is what covers the room,
 * and this is for looking closely at one person in it.
 */
export function ProctorPanel({ attemptId, name, onClose }: {
  attemptId: number; name: string; onClose: () => void;
}) {
  const [tiles, setTiles] = useState<{ id: string; label: string; stream: MediaStream }[]>([]);
  const [messages, setMessages] = useState<{ from: string; text: string; at: number }[]>([]);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState("connecting");
  const [call, setCall] = useState<"none" | "ringing" | "live">("none");
  const [big, setBig] = useState<string | null>(null);

  const socket = useRef<WebSocket | null>(null);
  const pc = useRef<RTCPeerConnection | null>(null);
  const labels = useRef<Record<string, string>>({});
  const ice = useRef<RTCIceServer[]>([]);

  const send = useCallback((payload: any) => {
    const ws = socket.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
  }, []);

  useEffect(() => {
    let closed = false;

    const start = async () => {
      try {
        const config = await fetch("/api/v1/proctor/config", { credentials: "same-origin" })
          .then((r) => r.json());
        ice.current = config.ice_servers ?? [];
      } catch { ice.current = []; }

      const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}` +
                  `/api/v1/proctor/${attemptId}`;
      const ws = new WebSocket(url);
      socket.current = ws;

      ws.onopen = () => { setStatus("asking"); send({ type: "watch-start" }); };

      ws.onmessage = async (event) => {
        const msg = JSON.parse(event.data);
        switch (msg.type) {
          case "offer": {
            labels.current = msg.labels ?? {};
            const peer = new RTCPeerConnection({ iceServers: ice.current });
            pc.current = peer;
            peer.ontrack = (e) => {
              const stream = e.streams[0];
              if (!stream) return;
              setTiles((current) => current.some((t) => t.id === stream.id) ? current
                : [...current, { id: stream.id,
                                 label: labels.current[stream.id] ?? "camera", stream }]);
            };
            peer.onicecandidate = (e) =>
              e.candidate && send({ type: "ice", candidate: e.candidate });
            peer.onconnectionstatechange = () => {
              if (peer.connectionState === "connected") setStatus("live");
              if (peer.connectionState === "failed") setStatus("no route");
            };
            await peer.setRemoteDescription(msg.sdp);
            const answer = await peer.createAnswer();
            await peer.setLocalDescription(answer);
            send({ type: "answer", sdp: answer });
            break;
          }
          case "ice":
            if (pc.current && msg.candidate)
              await pc.current.addIceCandidate(msg.candidate).catch(() => {});
            break;
          case "message":
            setMessages((m) => [...m, { from: "candidate", text: msg.text, at: Date.now() }]);
            break;
          case "call-accept": setCall("live"); break;
          case "call-decline": setCall("none"); break;
          case "camera-stopped":
          case "screen-stopped":
            setStatus(`${msg.type === "camera-stopped" ? "camera" : "screen"} stopped`);
            break;
          case "joined": setStatus("asking"); send({ type: "watch-start" }); break;
          case "left": setStatus("candidate is gone"); setTiles([]); break;
        }
      };

      ws.onclose = () => { if (!closed) setStatus("disconnected"); };
    };
    start();

    return () => {
      closed = true;
      send({ type: "watch-stop" });
      socket.current?.close();
      pc.current?.close();
    };
  }, [attemptId, send]);

  const shown = big ? tiles.filter((t) => t.id === big) : tiles;

  return (
    <div className="fixed inset-0 z-[95] flex flex-col bg-app">
      <header className="flex flex-wrap items-center gap-3 border-b border-line bg-surface px-4 py-2.5">
        <Button size="sm" variant="ghost" icon="back" onClick={onClose}>Back to the monitor</Button>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-ink">{name}</p>
          <p className="text-xs text-ink-muted">
            Live view · nothing is recorded · they can see that you are watching
          </p>
        </div>
        <Badge tone={status === "live" ? "green" : status === "no route" ? "red" : "amber"}>
          {status}
        </Badge>
        <div className="ml-auto flex items-center gap-2">
          {call === "none" ? (
            <Button size="sm" variant="secondary" icon="users"
                    title="Ask to talk. They have to accept."
                    onClick={() => { send({ type: "call-offer" }); setCall("ringing"); }}>
              Call
            </Button>
          ) : (
            <Button size="sm" variant="secondary"
                    onClick={() => { send({ type: "call-end" }); setCall("none"); }}>
              {call === "ringing" ? "Cancel the call" : "End the call"}
            </Button>
          )}
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <main className="flex min-w-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
          {tiles.length === 0 ? (
            <div className="grid flex-1 place-items-center text-center">
              <div>
                <Icon name="eye" className="mx-auto h-8 w-8 text-ink-faint" />
                <p className="mt-3 text-sm text-ink">
                  {status === "no route"
                    ? "The two browsers could not find a route to each other."
                    : "Waiting for the candidate's browser."}
                </p>
                <p className="mt-1 max-w-sm text-xs text-ink-muted">
                  {status === "no route"
                    ? "This works directly on one network. Across the internet it needs a relay, which this installation does not run."
                    : "Nothing appears until they have allowed it and are still in the exam."}
                </p>
              </div>
            </div>
          ) : (
            <div className={`grid gap-3 ${big ? "" : "lg:grid-cols-2"}`}>
              {shown.map((tile) => (
                <figure key={tile.id} className="overflow-hidden rounded-xl border border-line bg-slate-900">
                  <Tile stream={tile.stream} />
                  <figcaption className="flex items-center justify-between px-3 py-1.5 text-xs text-slate-300">
                    <span className="capitalize">{tile.label}</span>
                    <button onClick={() => setBig(big === tile.id ? null : tile.id)}
                            className="underline underline-offset-2">
                      {big === tile.id ? "show all" : "full size"}
                    </button>
                  </figcaption>
                </figure>
              ))}
            </div>
          )}
        </main>

        <aside className="flex w-80 shrink-0 flex-col border-l border-line bg-surface">
          <p className="border-b border-line px-4 py-2.5 text-[13px] font-medium text-ink">
            Messages
          </p>
          <div className="flex-1 space-y-2 overflow-y-auto p-4">
            {messages.length === 0 ? (
              <p className="text-sm text-ink-muted">
                Nothing yet. A message appears on their screen without taking
                them out of the paper.
              </p>
            ) : messages.map((m, n) => (
              <p key={n} className={`text-sm ${m.from === "candidate" ? "text-ink" : "text-ink-muted"}`}>
                <span className="font-medium">
                  {m.from === "candidate" ? name.split(" ")[0] : "You"}:
                </span>{" "}
                {m.text}
              </p>
            ))}
          </div>
          <form className="flex gap-2 border-t border-line p-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!draft.trim()) return;
                  send({ type: "message", text: draft.trim() });
                  setMessages((m) => [...m, { from: "admin", text: draft.trim(), at: Date.now() }]);
                  setDraft("");
                }}>
            <input className="input" value={draft} placeholder="Message this candidate"
                   onChange={(e) => setDraft(e.target.value)} />
            <Button size="sm" type="submit" disabled={!draft.trim()}>Send</Button>
          </form>
        </aside>
      </div>
    </div>
  );
}

function Tile({ stream }: { stream: MediaStream }) {
  const ref = useRef<HTMLVideoElement | null>(null);
  useEffect(() => { if (ref.current) ref.current.srcObject = stream; }, [stream]);
  // Muted: an invigilator watching four tiles does not want four rooms of
  // sound, and the call is where listening deliberately happens.
  return <video ref={ref} autoPlay playsInline muted className="aspect-video w-full bg-black" />;
}
