import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

import {
  SpeechPlayer,
  type PendingSpeech,
  type PlayMeta,
  type PlayResult,
} from "../audio/SpeechPlayer";
import type { AudioStateLabel, VoiceStopReason } from "../audio/voiceDiagnostics";
import type { VoicePlayback } from "../audio/voicePacing";
import { AvatarDirector, type AvatarSource, type SceneScope } from "../avatar/director";
import { MoodSource } from "../avatar/moodSource";
import { readAvatarPreferences } from "../avatar/preferences";
import { LiveCues } from "../avatar/liveCues";
import { fallBackTo04, observeAppearance, rigKey } from "../kurisu04/appearance";
import { AvatarSwitch } from "../kurisu04/AvatarSwitch";
import type { Mode } from "../kurisu04/view";

import type { PulseResult } from "../avatar/backend";
import type { Cue } from "../avatar/contract";

export type Live2DCharacterHandle = {
  director: AvatarDirector;
  playMotion: (group: string) => PulseResult;
  setScene: (scope: SceneScope) => void;
  refreshMood: () => void;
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
  /** Her newest line, in any language. She reacts to its feeling when the sound at
   *  `speechUrl` starts, or at once without one. `opening` is played first. */
  reactTo: (line?: string | null, speechUrl?: string | null, opening?: Cue) => void;
  /** You are typing: she listens. */
  noticeTyping: () => void;
};

// Redraws in a row before the "bring her back" button (a page reload) takes
// over: a phone that keeps losing the drawing area must not loop.
const REDRAW_LIMIT = 3;
const REDRAW_WINDOW_MS = 60_000;

type Live2DCharacterProps = {
  figureMode?: Mode;
  /** The chosen model cannot be shown on this device. Never called for Classic. */
  onFigureError?: () => void;
  /** She is writing a reply. */
  replying?: boolean;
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

function openSpeechSource(director: AvatarDirector): AvatarSource {
  const source = director.openSource("speech", director.scene);
  source.replace(0, [{ group: "speech", speaking: true, level: 0 }]);
  return source;
}

const Live2DCharacter = forwardRef<Live2DCharacterHandle, Live2DCharacterProps>(
  function Live2DCharacter(
    {
      figureMode = "classic",
      onFigureError,
      replying = false,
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
    const onFigureErrorRef = useRef(onFigureError);
    onFigureErrorRef.current = onFigureError;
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
    const selectedRig = useSyncExternalStore(observeAppearance, rigKey, rigKey);
    const surface = figureMode === "classic" ? "classic" : figureMode + ":" + selectedRig;
    const figureRef = useRef(figureMode);
    figureRef.current = figureMode;
    const replyingRef = useRef(replying);
    replyingRef.current = replying;
    const speechSource = useRef<AvatarSource | undefined>(undefined);
    const [{ backend, director, mood }] = useState(() => {
      const backend = new AvatarSwitch(figureMode);
      const director = new AvatarDirector(backend);
      director.setPreferences(readAvatarPreferences());
      return { backend, director, mood: new MoodSource(director) };
    });
    const cuesRef = useRef<LiveCues | null>(null);
    const speechPlayerRef = useRef<SpeechPlayer | null>(null);
    const pictureSource = useRef<AvatarSource | null>(null);
    const redraws = useRef<number[]>([]);
    const retried = useRef("");   // the model that already had its second try
    // Each drawing gets a fresh canvas: a lost one never comes back reliably.
    const [drawing, setDrawing] = useState(0);
    const [broken, setBroken] = useState(false);

    useImperativeHandle(ref, () => ({
      director,
      playMotion(group: string) {
        const source = director.openSource("greeting", director.scene);
        const result = source.pulse(0, { group: "reaction", id: "legacy motion", motionGroup: group });
        source.close();
        return result;
      },
      setScene(scope) {
        if (director.scene === scope) return;
        pictureSource.current = null;
        director.setScene(scope);
        if (speechSource.current) speechSource.current = openSpeechSource(director);
        mood.setScene();
        cuesRef.current?.setScene();
      },
      refreshMood() { mood.refresh(); },
      async prepareSpeech() {
        return (await speechPlayerRef.current?.prepare()) ?? false;
      },
      wakeSpeech(trigger: "visibility" | "gesture") {
        speechPlayerRef.current?.wake(trigger);
      },
      async playSpeech(url: string, meta?: PlayMeta) {
        let result: PlayResult = "stopped";
        try {
          result = (await speechPlayerRef.current?.play(url, meta)) ?? "stopped";
          return result;
        } finally {
          if (result === "blocked") cuesRef.current?.waitsForTap(url);
          else if (result !== "started") cuesRef.current?.staysSilent(url);
        }
      },
      async playPendingSpeech() {
        return (await speechPlayerRef.current?.playPending()) ?? "stopped";
      },
      stopSpeech(reason?: VoiceStopReason) {
        const cutOff = reason === "new_message" && !!speechSource.current;
        // "other" and "replay" only take the sound away. She still reacts to her line.
        if (reason && reason !== "other" && reason !== "replay") cuesRef.current?.dropLine();
        speechPlayerRef.current?.stop(reason);
        if (cutOff) cuesRef.current?.interrupted();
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
        pictureSource.current?.close();
        pictureSource.current = null;
        if (looking) {
          const source = director.openSource("chat", director.scene);
          source.replace(0, [{ group: "activity", id: "looking at your picture" }]);
          pictureSource.current = source;
          cuesRef.current?.looking();
        }
      },
      reactTo(line, speechUrl, opening) { void cuesRef.current?.reply(line, speechUrl, opening); },
      noticeTyping() { cuesRef.current?.typing(); },
    }), [director, mood]);

    useEffect(() => {
      const cues = new LiveCues(director, {
        enabled: () => figureRef.current !== "classic",
        speaking: () => !!speechSource.current,
        replying: () => replyingRef.current,
        progress: (url) => speechPlayerRef.current?.progress(url) ?? null,
      });
      cuesRef.current = cues;
      return () => {
        cues.close();
        cuesRef.current = null;
      };
    }, [director]);

    useEffect(() => { if (replying) cuesRef.current?.newTurn(); }, [replying]);

    // Her voice outlives a redraw of her picture.
    useEffect(() => {
      const speechPlayer = new SpeechPlayer({
        onSpeakingChange: (speaking) => {
          speechSource.current?.close();
          speechSource.current = speaking ? openSpeechSource(director) : undefined;
          backend.setSpeechLevel(speaking ? 0 : undefined);
        },
        onAmplitude: (level) => { if (speechSource.current) backend.setSpeechLevel(level); },
        onSoundStart: (url) => cuesRef.current?.soundStarted(url),
        onError: (message) => onErrorRef.current?.(message),
        onPreparing: (progress) => onPreparingRef.current?.(progress),
        onPendingChange: (pending) => {
          if (pending) cuesRef.current?.waitsForTap(pending.url);   // also a line whose audio clock froze
          onPendingRef.current?.(pending);
        },
      });
      speechPlayer.setPlayback(playbackRef.current);
      speechPlayer.setVolume(volumeRef.current);
      speechPlayer.setMuted(mutedRef.current);
      speechPlayer.setVoiceEnabled(voiceEnabledRef.current);
      speechPlayerRef.current = speechPlayer;
      return () => {
        speechPlayerRef.current = null;
        speechPlayer.destroy();
        speechSource.current?.close();
        speechSource.current = undefined;
        pictureSource.current?.close();
        mood.close();
      };
    }, [backend, director, mood]);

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

      let gone = false;
      let lost = false;
      let asked = false;
      // A model this device cannot draw gives way to the next one: 08, 04, Classic.
      // Only Classic itself ends at the "bring her back" button.
      const giveUp = () => {
        if (figureMode !== "classic" && fallBackTo04()) {   // changes `surface`: a fresh canvas follows
          redraws.current = [];
          return;
        }
        if (figureMode !== "classic" && onFigureErrorRef.current) {
          redraws.current = [];
          onFigureErrorRef.current();
        } else setBroken(true);
      };

      // Draw her again on a fresh canvas, once the page is in view.
      const redraw = () => {
        if (asked || document.visibilityState !== "visible") return;
        asked = true;
        const now = Date.now();
        redraws.current = redraws.current.filter((t) => now - t < REDRAW_WINDOW_MS);
        if (redraws.current.length >= REDRAW_LIMIT) {
          giveUp();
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
        if (lost || backend.isContextLost()) {
          lost = true;
          redraw();
        }
      };
      canvas.addEventListener("webglcontextlost", onLost);
      document.addEventListener("visibilitychange", onBack);
      window.addEventListener("pageshow", onBack);

      backend.choose(figureMode);
      void backend.init({ canvas, frame: (dt) => director.frame(dt) }).then(() => {
        if (gone) return;
        retried.current = "";
        setBroken(false);
      }).catch((error) => {
        console.error("Character initialization failed:", error);
        if (gone) return;
        // A phone can lose one download or the drawing area while it loads.
        // Try the same model once more before another takes over.
        if (figureMode !== "classic" && (lost || backend.isContextLost() || retried.current !== surface)) {
          retried.current = surface;
          lost = true;   // when the page is hidden, onBack() tries later
          redraw();
        } else giveUp();
      });

      return () => {
        gone = true;
        canvas.removeEventListener("webglcontextlost", onLost);
        document.removeEventListener("visibilitychange", onBack);
        window.removeEventListener("pageshow", onBack);
        backend.destroy();
      };
    }, [backend, director, drawing, figureMode, surface]);

    return (
      <>
        <canvas
          key={surface + ":" + drawing}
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
