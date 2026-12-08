import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";

import {
  SpeechPlayer,
  type PendingSpeech,
  type PlayMeta,
  type PlayResult,
} from "../audio/SpeechPlayer";
import type { AudioStateLabel, VoiceStopReason } from "../audio/voiceDiagnostics";
import type { VoicePlayback } from "../audio/voicePacing";
import { KurisuController } from "../live2d/KurisuController";

import type { PlayMotionResult } from "../live2d/MotionPlayer";

export type Live2DCharacterHandle = {
  playMotion: (group: string) => PlayMotionResult;
  prepareSpeech: () => Promise<boolean>;
  wakeSpeech: (trigger: "visibility" | "gesture") => void;
  playSpeech: (url: string, meta?: PlayMeta) => Promise<PlayResult>;
  playPendingSpeech: () => Promise<PlayResult>;
  stopSpeech: (reason?: VoiceStopReason) => void;
  reportPageHide: () => void;
  contextState: () => AudioStateLabel;
  /** A line is loading or still being spoken. */
  isSpeechBusy: () => boolean;
  speechRevision: () => number;
  /** She looks at a picture you sent (eyes down, thinking pose) while on. */
  setLooking: (looking: boolean) => void;
};

// Redraws in a row before the "bring her back" button (a page reload) takes
// over: a phone that keeps losing the drawing area must not loop.
const REDRAW_LIMIT = 3;
const REDRAW_WINDOW_MS = 60_000;

type Live2DCharacterProps = {
  onSpeechError?: (message: string) => void;
  /** Settings -> Preferences -> Voice playback. */
  voicePlayback?: VoicePlayback;
  /** Settings -> Preferences -> Voice & sound -> Volume (0..150). */
  voiceVolume?: number;
  /** Settings -> Preferences -> Voice & sound -> Mute her voice. */
  voiceMuted?: boolean;
  /** Settings -> Preferences -> Voice & sound -> Voice engine enabled. */
  voiceEnabled?: boolean;
  /** 0..1 while her voice is prepared before it plays; null when not waiting. */
  onVoicePreparing?: (progress: number | null) => void;
  /** Non-null while a line waits for a "Tap to hear her" gesture. */
  onPendingSpeech?: (pending: PendingSpeech | null) => void;
};

const Live2DCharacter = forwardRef<Live2DCharacterHandle, Live2DCharacterProps>(
  function Live2DCharacter(
    {
      onSpeechError,
      voicePlayback = "smooth",
      voiceVolume = 100,
      voiceMuted = false,
      voiceEnabled = true,
      onVoicePreparing,
      onPendingSpeech,
    },
    ref,
  ) {
    const onErrorRef = useRef(onSpeechError);
    onErrorRef.current = onSpeechError;
    const onPreparingRef = useRef(onVoicePreparing);
    onPreparingRef.current = onVoicePreparing;
    const onPendingRef = useRef(onPendingSpeech);
    onPendingRef.current = onPendingSpeech;
    const playbackRef = useRef(voicePlayback);
    playbackRef.current = voicePlayback;
    const volumeRef = useRef(voiceVolume);
    volumeRef.current = voiceVolume;
    const mutedRef = useRef(voiceMuted);
    mutedRef.current = voiceMuted;
    const voiceEnabledRef = useRef(voiceEnabled);
    voiceEnabledRef.current = voiceEnabled;
    const canvasRef = useRef<HTMLCanvasElement>(null);
    const controllerRef = useRef<KurisuController | null>(null);
    const speechPlayerRef = useRef<SpeechPlayer | null>(null);
    const lookingRef = useRef(false);
    const redraws = useRef<number[]>([]);
    // Each drawing gets a fresh canvas: a lost one never comes back reliably.
    const [drawing, setDrawing] = useState(0);
    const [broken, setBroken] = useState(false);

    useImperativeHandle(ref, () => ({
      playMotion(group: string) {
        return controllerRef.current?.playMotion(group) ?? "not-ready";
      },
      async prepareSpeech() {
        return (await speechPlayerRef.current?.prepare()) ?? false;
      },
      wakeSpeech(trigger: "visibility" | "gesture") {
        speechPlayerRef.current?.wake(trigger);
      },
      async playSpeech(url: string, meta?: PlayMeta) {
        return (await speechPlayerRef.current?.play(url, meta)) ?? "stopped";
      },
      async playPendingSpeech() {
        return (await speechPlayerRef.current?.playPending()) ?? "stopped";
      },
      stopSpeech(reason?: VoiceStopReason) {
        speechPlayerRef.current?.stop(reason);
      },
      reportPageHide() {
        speechPlayerRef.current?.reportPageHide();
      },
      contextState() {
        return speechPlayerRef.current?.contextState() ?? "none";
      },
      isSpeechBusy() {
        return speechPlayerRef.current?.isBusy() ?? false;
      },
      speechRevision() {
        return speechPlayerRef.current?.speechRevision() ?? 0;
      },
      setLooking(looking: boolean) {
        lookingRef.current = looking;
        controllerRef.current?.setLooking(looking);
      },
    }), []);

    // Her voice outlives a redraw of her picture.
    useEffect(() => {
      const speechPlayer = new SpeechPlayer({
        onSpeakingChange: (speaking) => controllerRef.current?.setSpeaking(speaking),
        onAmplitude: (value) => controllerRef.current?.setLipSyncValue(value),
        onError: (message) => onErrorRef.current?.(message),
        onPreparing: (progress) => onPreparingRef.current?.(progress),
        onPendingChange: (pending) => onPendingRef.current?.(pending),
      });
      speechPlayer.setPlayback(playbackRef.current);
      speechPlayer.setVolume(volumeRef.current);
      speechPlayer.setMuted(mutedRef.current);
      speechPlayer.setVoiceEnabled(voiceEnabledRef.current);
      speechPlayerRef.current = speechPlayer;
      return () => {
        speechPlayerRef.current = null;
        speechPlayer.destroy();
      };
    }, []);

    useEffect(() => {
      speechPlayerRef.current?.setPlayback(voicePlayback);
    }, [voicePlayback]);

    useEffect(() => {
      speechPlayerRef.current?.setVolume(voiceVolume);
    }, [voiceVolume]);

    useEffect(() => {
      speechPlayerRef.current?.setMuted(voiceMuted);
    }, [voiceMuted]);

    useEffect(() => {
      speechPlayerRef.current?.setVoiceEnabled(voiceEnabled);
    }, [voiceEnabled]);

    useEffect(() => {
      const canvas = canvasRef.current;
      if (!canvas) {
        return;
      }

      const controller = new KurisuController(
        canvas,
        "/live2d/kurisu/kurisu.model3.json"
      );

      controllerRef.current = controller;
      let gone = false;
      let lost = false;
      let asked = false;

      // Draw her again on a fresh canvas, once the page is in view.
      const redraw = () => {
        if (asked || document.visibilityState !== "visible") return;
        asked = true;
        const now = Date.now();
        redraws.current = redraws.current.filter((t) => now - t < REDRAW_WINDOW_MS);
        if (redraws.current.length >= REDRAW_LIMIT) {
          setBroken(true);
          return;
        }
        redraws.current.push(now);
        setDrawing((n) => n + 1);
      };
      const onLost = (event: Event) => {
        event.preventDefault();
        lost = true;
        redraw();
      };
      const onBack = () => {
        if (lost || controller.isContextLost()) {
          lost = true;
          redraw();
        }
      };
      canvas.addEventListener("webglcontextlost", onLost);
      document.addEventListener("visibilitychange", onBack);
      window.addEventListener("pageshow", onBack);

      void controller.initialize().then(() => {
        if (gone) return;
        setBroken(false);
        if (lookingRef.current) controller.setLooking(true);
      }).catch((error) => {
        console.error("Character initialization failed:", error);
        if (!gone) setBroken(true);
      });

      return () => {
        gone = true;
        canvas.removeEventListener("webglcontextlost", onLost);
        document.removeEventListener("visibilitychange", onBack);
        window.removeEventListener("pageshow", onBack);
        if (controllerRef.current === controller) controllerRef.current = null;
        controller.destroy();
      };
    }, [drawing]);

    return (
      <>
        <canvas
          key={drawing}
          ref={canvasRef}
          className="live2d-canvas"
          // A lost canvas shows the browser's white "sad page" box.
          style={broken ? { visibility: "hidden" } : undefined}
        />
        {broken && (
          <button
            type="button"
            className="ghost-button live2d-retry"
            // After several losses the browser refuses new drawings until the
            // page reloads (no greeting; the draft and tray come back).
            onClick={() => window.location.reload()}
          >
            Tap to bring her back
          </button>
        )}
      </>
    );
  }
);

export default Live2DCharacter;
