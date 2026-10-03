import { useCallback, useEffect, useRef, useState } from "react";

/**
 * The candidate's half of being watched.
 *
 * It captures what the exam asks for, holds the handshake open, and publishes
 * to an invigilator who opens a live view. **Nothing is recorded.** There is no
 * MediaRecorder here and no upload: the pictures and the sound go browser to
 * browser, and when the attempt ends the tracks are stopped.
 *
 * The candidate is told, constantly, what is on and when somebody is looking —
 * `watching` drives a strip they cannot dismiss. Watching somebody through
 * their own camera without saying so is not something to build by accident.
 */

export type Capture = {
  camera: MediaStream | null;
  mic: MediaStream | null;
  screens: MediaStream[];
};

export type ProctorState = {
  /** What the exam asks for and has not got yet. */
  missing: string[];
  ready: boolean;
  watching: boolean;
  /** How many displays this machine has, when the browser will say. */
  displays: number;
  messages: { from: "admin" | "candidate"; text: string; at: number }[];
  call: "none" | "ringing" | "live";
  error: string;
};

type Need = { camera: boolean; screen: boolean; mic: boolean };

const LABEL: Record<string, string> = {
  camera: "your camera", mic: "your microphone", screen: "your screen",
};

export function describe(need: Need): string[] {
  return [need.camera && LABEL.camera, need.mic && LABEL.mic, need.screen && LABEL.screen]
    .filter(Boolean) as string[];
}

/** "your camera and microphone", for a sentence.
 *
 *  Built from what the exam actually asked for rather than written out, because
 *  a strip that says "camera and screen" to somebody whose screen is not being
 *  captured is telling them something untrue about their own machine. */
export function phrase(need: Need): string {
  const parts = describe(need).map((s, n) => (n === 0 ? s : s.replace("your ", "")));
  if (parts.length === 0) return "nothing";
  if (parts.length === 1) return parts[0];
  return parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1];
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

export function useProctor(attemptId: number, need: Need, enabled: boolean) {
  const [state, setState] = useState<ProctorState>({
    missing: [], ready: false, watching: false,
    displays: displayCount(), messages: [], call: "none", error: "",
  });

  const capture = useRef<Capture>({ camera: null, mic: null, screens: [] });
  const announced = useRef(false);
  const socket = useRef<WebSocket | null>(null);
  const peers = useRef<Map<string, RTCPeerConnection>>(new Map());
  const ice = useRef<RTCIceServer[]>([]);
  const labels = useRef<Record<string, string>>({});

  const send = useCallback((payload: any) => {
    const ws = socket.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
  }, []);

  // ------------------------------------------------------------- capture --
  const ask = useCallback(async () => {
    setState((s) => ({ ...s, error: "" }));
    try {
      if ((need.camera || need.mic) && !capture.current.camera) {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: need.camera ? { width: 640, height: 480 } : false,
          audio: need.mic,
        });
        capture.current.camera = stream;
      }
      if (need.screen) {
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
  }, [need.camera, need.mic, need.screen]);

  const recount = useCallback(() => {
    const held = capture.current;
    const missing: string[] = [];
    if (need.camera && !held.camera?.getVideoTracks().some((t) => t.readyState === "live"))
      missing.push("camera");
    if (need.mic && !held.camera?.getAudioTracks().some((t) => t.readyState === "live"))
      missing.push("mic");
    if (need.screen) {
      const live = held.screens.filter((s) =>
        s.getVideoTracks().some((t) => t.readyState === "live"));
      for (let n = live.length; n < displayCount(); n++) missing.push("screen");
    }
    setState((s) => ({ ...s, missing, ready: missing.length === 0,
                       displays: displayCount() }));
  }, [need.camera, need.mic, need.screen]);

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
      announced.current = true;
      send({ type: "media-ready",
             detail: { camera: need.camera, mic: need.mic,
                       screens: capture.current.screens.length } });
    }
  }, [state.ready, enabled, send, recount, need.camera, need.mic]);

  // ------------------------------------------------------------ the wire --
  useEffect(() => {
    if (!enabled) return;
    let closed = false;

    fetch("/api/v1/proctor/config", { credentials: "same-origin" })
      .then((r) => r.json()).then((c) => { ice.current = c.ice_servers ?? []; })
      .catch(() => { ice.current = []; });

    const open = () => {
      const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}` +
                  `/api/v1/proctor/${attemptId}`;
      const ws = new WebSocket(url);
      socket.current = ws;

      ws.onmessage = async (event) => {
        const msg = JSON.parse(event.data);
        switch (msg.type) {
          case "watch-start": {
            setState((s) => ({ ...s, watching: true }));
            await publish(msg.to ?? "admin");
            break;
          }
          case "watch-stop": {
            peers.current.get("admin")?.close();
            peers.current.delete("admin");
            setState((s) => ({ ...s, watching: false }));
            break;
          }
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
            setState((s) => ({ ...s,
              messages: [...s.messages, { from: "admin", text: msg.text, at: Date.now() }] }));
            break;
          case "call-offer":
            setState((s) => ({ ...s, call: "ringing" }));
            break;
          case "call-end":
            setState((s) => ({ ...s, call: "none" }));
            break;
          case "left":
            setState((s) => ({ ...s, watching: false }));
            break;
        }
      };

      ws.onclose = () => {
        socket.current = null;
        // An invigilator's view going quiet because a laptop slept is not a
        // reason to stop being watchable for the rest of the exam.
        if (!closed) setTimeout(open, 2000);
      };
    };
    open();

    return () => {
      closed = true;
      socket.current?.close();
      peers.current.forEach((pc) => pc.close());
      peers.current.clear();
    };
  }, [attemptId, enabled]);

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
    add(capture.current.camera, need.camera ? "camera" : "mic");
    capture.current.screens.forEach((s, n) => add(s, `screen ${n + 1}`));

    pc.onicecandidate = (e) => e.candidate && send({ type: "ice", candidate: e.candidate });
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    // The labels travel with the offer: a bare track tells the other side
    // nothing about whether it is a face or a second monitor.
    send({ type: "offer", sdp: offer, labels: labels.current, to });
  }, [need.camera, send]);

  // --------------------------------------------------------------- talk --
  const say = useCallback((text: string) => {
    if (!text.trim()) return;
    send({ type: "message", text: text.trim() });
    setState((s) => ({ ...s,
      messages: [...s.messages, { from: "candidate", text: text.trim(), at: Date.now() }] }));
  }, [send]);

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

  return { state, capture: capture.current, ask, say, answerCall, send, stop, recount };
}
