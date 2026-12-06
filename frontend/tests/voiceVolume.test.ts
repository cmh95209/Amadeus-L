import assert from "node:assert/strict";
import {
  VOICE_VOLUME_TUNABLES,
  clampVolume,
  effectiveGain,
  loadVoiceMuted,
  loadVoiceVolume,
  saveVoiceMuted,
  saveVoiceVolume,
} from "../src/audio/voiceVolume";
import { SpeechPlayer } from "../src/audio/SpeechPlayer";
import { describePart } from "../src/systemStatus";

// Minimal localStorage stub for Node
const store = new Map<string, string>();
const prevStorage = globalThis.localStorage;
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: {
    getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
    setItem: (k: string, v: string) => store.set(k, String(v)),
    removeItem: (k: string) => store.delete(k),
  },
});

try {
  // 1. Clamping and persistence
  assert.equal(clampVolume(100), 100);
  assert.equal(clampVolume(-20), 0);
  assert.equal(clampVolume(250), VOICE_VOLUME_TUNABLES.max);
  assert.equal(clampVolume(Number.NaN), VOICE_VOLUME_TUNABLES.defaultVolume);
  assert.equal(clampVolume(124.6), 125);

  assert.equal(loadVoiceVolume(), 100);
  saveVoiceVolume(135);
  assert.equal(loadVoiceVolume(), 135);
  saveVoiceVolume(999);
  assert.equal(loadVoiceVolume(), 150);

  assert.equal(loadVoiceMuted(), false);
  saveVoiceMuted(true);
  assert.equal(loadVoiceMuted(), true);
  saveVoiceMuted(false);
  assert.equal(loadVoiceMuted(), false);

  assert.equal(effectiveGain(100, false), 1);
  assert.equal(effectiveGain(150, false), 1.5);
  assert.equal(effectiveGain(150, true), 0);
  assert.equal(effectiveGain(0, false), 0);

  // 2. System status "disabled" label
  assert.deepEqual(describePart("disabled"), { label: "Off", tone: "quiet" });

  // 3. SpeechPlayer audio graph (analyser -> gain -> limiter -> destination),
  //    live volume updates, mute skipping fetch, and voiceEnabled skipping /speech/
  const connections: [string, string][] = [];
  const gainTargets: number[] = [];
  let gainValue = 1;
  let fetchCalls: string[] = [];

  class MockAudioContext {
    state = "running";
    currentTime = 0;
    destination = { name: "destination" };
    createAnalyser() {
      return {
        name: "analyser",
        fftSize: 256,
        smoothingTimeConstant: 0,
        connect(target: { name?: string }) { connections.push(["analyser", target.name ?? "?"]); },
        disconnect() {},
        getByteTimeDomainData(arr: Uint8Array) { arr.fill(128); },
      };
    }
    createGain() {
      return {
        name: "gain",
        gain: {
          get value() { return gainValue; },
          set value(v: number) { gainValue = v; },
          setTargetAtTime(v: number) { gainValue = v; gainTargets.push(v); },
        },
        connect(target: { name?: string }) { connections.push(["gain", target.name ?? "?"]); },
        disconnect() {},
      };
    }
    createDynamicsCompressor() {
      return {
        name: "limiter",
        threshold: { value: 0 },
        knee: { value: 0 },
        ratio: { value: 1 },
        attack: { value: 0 },
        release: { value: 0 },
        connect(target: { name?: string }) { connections.push(["limiter", target.name ?? "?"]); },
        disconnect() {},
      };
    }
    async resume() { this.state = "running"; }
    async close() { this.state = "closed"; }
  }

  const prevAC = globalThis.AudioContext;
  const prevFetch = globalThis.fetch;
  const prevCAF = globalThis.cancelAnimationFrame;
  const prevRAF = globalThis.requestAnimationFrame;
  // @ts-expect-error test mock
  globalThis.AudioContext = MockAudioContext;
  globalThis.cancelAnimationFrame = () => {};
  globalThis.requestAnimationFrame = () => 0;
  // @ts-expect-error test mock
  globalThis.fetch = async (url: string) => {
    fetchCalls.push(String(url));
    return { ok: false, status: 503, body: null };
  };

  try {
    const player = new SpeechPlayer({
      onSpeakingChange: () => {},
      onAmplitude: () => {},
    });
    player.setVolume(75);
    await player.prepare();
    assert.deepEqual(connections, [
      ["analyser", "gain"],
      ["gain", "limiter"],
      ["limiter", "destination"],
    ]);
    assert.equal(gainValue, 0.75);

    player.setVolume(140);
    assert.equal(gainValue, 1.4);
    assert.equal(gainTargets.at(-1), 1.4);

    // Option 2A: muted skips fetching /speech/ entirely
    player.setMuted(true);
    assert.equal(gainValue, 0);
    const mutedRes = await player.play("http://127.0.0.1:5050/speech/abc");
    assert.equal(mutedRes, "stopped");
    assert.equal(fetchCalls.length, 0);

    // Unmute, then disable voice engine: skips /speech/ but allows /reaction_audio/
    player.setMuted(false);
    assert.equal(gainValue, 1.4);
    player.setVoiceEnabled(false);
    const disabledRes = await player.play("http://127.0.0.1:5050/speech/def");
    assert.equal(disabledRes, "stopped");
    assert.equal(fetchCalls.length, 0);

    // Pre-recorded reaction clip still attempts fetch when unmuted
    await player.play("http://127.0.0.1:5050/reaction_audio/hi.wav");
    assert.equal(fetchCalls.length, 1);

    player.destroy();
  } finally {
    globalThis.AudioContext = prevAC;
    globalThis.fetch = prevFetch;
    globalThis.cancelAnimationFrame = prevCAF;
    globalThis.requestAnimationFrame = prevRAF;
  }

  console.log("voiceVolume.test.ts: ok");
} finally {
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: prevStorage,
  });
}
