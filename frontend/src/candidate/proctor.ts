import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";

/**
 * The candidate's half of being watched.
 *
 * It captures what the exam asks for, holds the handshake open, and publishes
 * to an invigilator who opens a live view. **Nothing is recorded.** There is no
 * MediaRecorder here and no upload: the pictures and the sound go browser to
 * browser, and when the attempt ends the tracks are stopped.
 *
 * Two things it deliberately does not do.
 *
 * It does not tell the candidate when somebody is looking. They agreed, before
 * the exam opened, that their camera can be viewed live — that consent is the
 * part that matters and it is asked for in plain words. A light saying "being
 * watched right now" only tells somebody when it is safe not to be.
 *
 * And it does not treat a missing camera as the end of the matter. Somebody
 * whose webcam will not open can say so, and an invigilator decides. The
 * alternative is an exam that turns people away at the door over hardware.
 */

export type Capture = {
  camera: MediaStream | null;
  mic: MediaStream | null;
  screens: MediaStream[];
};

export type Message = { from: "admin" | "candidate"; text: string; at: string };

export type ProctorState = {
  /** What this candidate must share, after anything an invigilator excused. */
  need: Need;
  /** What the exam asks for and has not got yet. */
  missing: string[];
  ready: boolean;
  /** How many displays this machine has, when the browser will say. */
  displays: number;
  /** What an invigilator said this candidate may sit without. */
  waived: string[];
  /** What they have asked to be excused, while nobody has answered yet. */
  request: string[] | null;
  messages: Message[];
  unread: number;
  call: "none" | "ringing" | "live";
  error: string;
};

export type Need = { camera: boolean; screen: boolean; mic: boolean };

const LABEL: Record<string, string> = {
  camera: "camera", mic: "microphone", screen: "screen",
};

export function describe(need: Need): string[] {
  return [need.camera && LABEL.camera, need.mic && LABEL.mic, need.screen && LABEL.screen]
    .filter(Boolean) as string[];
}

/** "your camera and microphone", for a sentence.
 *
 *  Built from what the exam actually asks of this candidate rather than written
 *  out, because a strip that says "camera and screen" to somebody whose screen
 *  is not being captured is telling them something untrue about their own
 *  machine — and somebody excused from the camera should stop being told it is
 *  on. */
export function phrase(need: Need): string {
  const parts = describe(need);
  if (parts.length === 0) return "nothing";
  const list = parts.length === 1 ? parts[0]
    : parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1];
  return `your ${list}`;
}

/** How many screens this machine has, as far as the browser will say.
 *
 *  `isExtended` is the only part of this that needs no permission, and it is
 *  all we need: the browser will not let a page enumerate displays or capture
 *  one without the person picking it, so a second screen has to be asked for
 *  rather than taken. */
export function displayCount(): number {
  const s = window.screen as Screen & { isExtended?: boolean };
  return s.isExtended ? 2 : 1;
}

/** Facts about the sitting, as opposed to handshake traffic.
 *
 *  A candidate granting permission a moment before the socket finished
 *  connecting used to lose the event entirely: the send was dropped and the
 *  "already announced" flag was set anyway, so nothing ever retried. These wait
 *  in an outbox instead and go out when there is a wire. Handshake traffic is
 *  deliberately not queued — an offer answered two seconds after the other side
 *  gave up is noise. */
const DURABLE = ["media-ready", "camera-stopped", "screen-stopped"];

/** What the exam asks for, minus what this candidate was excused. */
function effective(asked: Need, waived: string[]): Need {
  return {
    camera: asked.camera && !waived.includes("camera"),
    mic: asked.mic && !waived.includes("mic"),
    screen: asked.screen && !waived.includes("screen"),
  };
}

export function useProctor(attemptId: number, asked: Need, enabled: boolean) {
  const [state, setState] = useState<ProctorState>({
    need: asked, missing: [], ready: false, displays: displayCount(),
    waived: [], request: null, messages: [], unread: 0, call: "none", error: "",
  });

  const capture = useRef<Capture>({ camera: null, mic: null, screens: [] });
  const announced = useRef(false);
  const socket = useRef<WebSocket | null>(null);
  const peers = useRef<Map<string, RTCPeerConnection>>(new Map());
  const ice = useRef<RTCIceServer[]>([]);
  const labels = useRef<Record<string, string>>({});
  // The hook reads these inside callbacks that must not be rebuilt on every
  // change, so they are mirrored into refs alongside the rendered state.
  const need = useRef<Need>(asked);
  const open = useRef(false);

  const outbox = useRef<any[]>([]);

  const send = useCallback((payload: any) => {
    const ws = socket.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
      return true;
    }
    // Handshake traffic is worthless once it is late; an offer answered two
    // seconds after the other side gave up is noise.
    if (DURABLE.includes(payload?.type)) outbox.current.push(payload);
    return false;
  }, []);

  const flush = useCallback(() => {
    const waiting = outbox.current;
    outbox.current = [];
    waiting.forEach((payload) => send(payload));
  }, [send]);

  // ------------------------------------------------------------- capture --
  const recount = useCallback(() => {
    const held = capture.current;
    const want = need.current;
    const missing: string[] = [];
    if (want.camera && !held.camera?.getVideoTracks().some((t) => t.readyState === "live"))
      missing.push("camera");
    if (want.mic && !held.camera?.getAudioTracks().some((t) => t.readyState === "live"))
      missing.push("mic");
    if (want.screen) {
      const live = held.screens.filter((s) =>
        s.getVideoTracks().some((t) => t.readyState === "live"));
      for (let n = live.length; n < displayCount(); n++) missing.push("screen");
    }
    setState((s) => ({ ...s, missing, ready: missing.length === 0,
                       displays: displayCount() }));
  }, []);

  const ask = useCallback(async () => {
    setState((s) => ({ ...s, error: "" }));
    const want = need.current;
    // The browser only exposes camera, microphone and screen capture on a
    // secure origin. Over plain http `navigator.mediaDevices` is undefined, and
    // reaching for `.getUserMedia` on it throws a TypeError the candidate cannot
    // act on — and the gate would then tell them to fix it in the address bar,
    // which it is not. Say the true thing instead: this is the page, not them.
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setState((s) => ({ ...s, error:
        "This page is not on a secure (https) connection, so the browser will " +
        "not let it use your camera, microphone or screen. You cannot fix this " +
        "from here — tell the invigilator, who can let you sit without it or " +
        "send you a secure link." }));
      recount();
      return;
    }
    try {
      if ((want.camera || want.mic) && !capture.current.camera) {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: want.camera ? { width: 640, height: 480 } : false,
          audio: want.mic,
        });
        capture.current.camera = stream;
      }
      if (want.screen) {
        // One call per display: a browser will not hand over a screen the
        // person has not chosen, and will not say which one they chose. So a
        // second screen is a second ask, and the page says why.
        const wanted = displayCount();
        while (capture.current.screens.length < wanted) {
          const stream = await navigator.mediaDevices.getDisplayMedia({
            video: { displaySurface: "monitor" } as any, audio: false,
          });
          const track = stream.getVideoTracks()[0];
          // A window or a tab is not a screen. Sharing one of those while the
          // other display holds the answers is the whole thing this is for.
          if (track && (track.getSettings() as any).displaySurface !== "monitor") {
            track.stop();
            throw new Error("Share a whole screen, not a window or a tab.");
          }
          capture.current.screens.push(stream);
        }
      }
    } catch (e: any) {
      setState((s) => ({ ...s, error: e?.message || "Permission was refused." }));
    }
    recount();
  }, [recount]);

  // Keep the effective requirement in step with whatever an invigilator has
  // allowed, and re-check what is still outstanding when it changes.
  useEffect(() => {
    const want = effective(asked, state.waived);
    need.current = want;
    setState((s) => ({ ...s, need: want }));
    recount();
  }, [asked.camera, asked.mic, asked.screen, state.waived.join(","), recount]);

  // A track can end because the candidate pressed the browser's own "stop
  // sharing". That is a fact about the sitting, so it is reported.
  useEffect(() => {
    if (!enabled) return;
    const watch = (stream: MediaStream | null, kind: string) => {
      stream?.getTracks().forEach((t) => {
        t.onended = () => { send({ type: `${kind}-stopped` }); recount(); };
      });
    };
    watch(capture.current.camera, "camera");
    capture.current.screens.forEach((s) => watch(s, "screen"));

    // That the candidate allowed it, once. The matching "stopped" events are
    // only legible against a moment when everything asked for was running.
    if (state.ready && !announced.current) {
      // Only once it has actually gone out, or been queued to.
      announced.current = true;
      send({ type: "media-ready",
             detail: { camera: need.current.camera, mic: need.current.mic,
                       screens: capture.current.screens.length } });
    }
  }, [state.ready, enabled, send, recount]);

  // ------------------------------------------------------ what is on record --
  /** Messages, waivers and a pending request, from the server rather than from
   *  this tab's memory — so a reload does not lose a conversation. */
  const sync = useCallback(async () => {
    try {
      const d = await api.get<any>(`/proctor/${attemptId}/state`);
      setState((s) => ({
        ...s, waived: d.waived ?? [], request: d.request ?? null,
        messages: d.messages ?? [],
        unread: open.current ? 0 : (d.messages ?? [])
          .filter((m: any) => m.from === "admin" && !m.read).length,
      }));
    } catch { /* the exam matters more than the chat */ }
  }, [attemptId]);

  useEffect(() => { if (enabled) sync(); }, [enabled, sync]);

  /** Called by the strip when the candidate opens or closes the thread. */
  const seen = useCallback((isOpen: boolean) => {
    open.current = isOpen;
    if (isOpen) { setState((s) => ({ ...s, unread: 0 })); sync(); }
  }, [sync]);

  // ------------------------------------------------------------ the wire --
  useEffect(() => {
    if (!enabled) return;
    let closed = false;

    api.get<any>("/proctor/config")
      .then((c) => { ice.current = c.ice_servers ?? []; })
      .catch(() => { ice.current = []; });

    const connect = () => {
      const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}` +
                  `/api/v1/proctor/${attemptId}`;
      const ws = new WebSocket(url);
      socket.current = ws;

      ws.onopen = () => flush();

      ws.onmessage = async (event) => {
        const msg = JSON.parse(event.data);
        switch (msg.type) {
          // Nothing in the interface changes for these two. The candidate
          // agreed that a live view can be opened; being told the moment it is
          // would only tell them when it is not.
          case "watch-start":
            await publish(msg.to ?? "admin");
            break;
          case "watch-stop":
            peers.current.get("admin")?.close();
            peers.current.delete("admin");
            break;
          case "answer": {
            const pc = peers.current.get("admin");
            if (pc) await pc.setRemoteDescription(msg.sdp);
            break;
          }
          case "ice": {
            const pc = peers.current.get("admin");
            if (pc && msg.candidate) await pc.addIceCandidate(msg.candidate).catch(() => {});
            break;
          }
          case "message":
            if (msg.from === "admin") {
              setState((s) => ({
                ...s,
                messages: [...s.messages,
                           { from: "admin", text: msg.text, at: new Date().toISOString() }],
                unread: open.current ? 0 : s.unread + 1,
              }));
            }
            break;
          case "waiver":
            // An answer to "I cannot share my camera". Re-read rather than
            // trust the wire, so one source decides what this attempt needs.
            sync();
            break;
          case "call-offer":
            setState((s) => ({ ...s, call: "ringing" }));
            break;
          case "call-end":
            setState((s) => ({ ...s, call: "none" }));
            break;
        }
      };

      ws.onclose = () => {
        socket.current = null;
        // A view going quiet because a laptop slept is not a reason to stop
        // being watchable for the rest of the exam.
        if (!closed) setTimeout(connect, 2000);
      };
    };
    connect();

    return () => {
      closed = true;
      socket.current?.close();
      peers.current.forEach((pc) => pc.close());
      peers.current.clear();
    };
  }, [attemptId, enabled, sync, flush]);

  // ------------------------------------------------------------ publish --
  const publish = useCallback(async (to: string) => {
    const pc = new RTCPeerConnection({ iceServers: ice.current });
    peers.current.set("admin", pc);
    labels.current = {};

    const add = (stream: MediaStream | null, label: string) => {
      if (!stream) return;
      labels.current[stream.id] = label;
      stream.getTracks().forEach((t) => pc.addTrack(t, stream));
    };
    add(capture.current.camera, need.current.camera ? "camera" : "mic");
    capture.current.screens.forEach((s, n) => add(s, `screen ${n + 1}`));

    pc.onicecandidate = (e) => e.candidate && send({ type: "ice", candidate: e.candidate });
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    // The labels travel with the offer: a bare track tells the other side
    // nothing about whether it is a face or a second monitor.
    send({ type: "offer", sdp: offer, labels: labels.current, to });
  }, [send]);

  // --------------------------------------------------------------- talk --
  /** Posted rather than pushed down the socket: a message that only existed on
   *  a connection would be lost exactly when it mattered. */
  const say = useCallback(async (text: string) => {
    const body = text.trim();
    if (!body) return;
    setState((s) => ({ ...s,
      messages: [...s.messages, { from: "candidate", text: body, at: new Date().toISOString() }] }));
    try {
      await api.post(`/proctor/${attemptId}/messages`, { text: body });
    } catch { /* it is still on screen; the next sync reconciles */ }
  }, [attemptId]);

  /** "I cannot share my camera." */
  const askForHelp = useCallback(async (missing: string[], note: string) => {
    try {
      await api.post(`/proctor/${attemptId}/help`, { missing, note });
      setState((s) => ({ ...s, request: missing }));
      sync();
    } catch (e: any) {
      setState((s) => ({ ...s, error: e?.message || "Could not reach the invigilator" }));
    }
  }, [attemptId, sync]);

  const answerCall = useCallback((accept: boolean) => {
    send({ type: accept ? "call-accept" : "call-decline" });
    setState((s) => ({ ...s, call: accept ? "live" : "none" }));
  }, [send]);

  const stop = useCallback(() => {
    [capture.current.camera, ...capture.current.screens].forEach((s) =>
      s?.getTracks().forEach((t) => t.stop()));
    capture.current = { camera: null, mic: null, screens: [] };
  }, []);

  useEffect(() => () => stop(), [stop]);

  // While a request is outstanding the answer may arrive with nobody connected
  // — a slept laptop, a dropped socket — so the candidate is not left waiting
  // on a decision that was already made.
  useEffect(() => {
    if (!enabled || !state.request) return;
    const t = setInterval(sync, 5000);
    return () => clearInterval(t);
  }, [enabled, state.request, sync]);

  return { state, capture: capture.current, ask, say, askForHelp, answerCall,
           send, stop, recount, seen, sync };
}
